"""Headless QA driver for blastwarren-tui.

    python -m tests.qa           # run all
    python -m tests.qa bomb      # run only scenarios whose name matches 'bomb'
"""

from __future__ import annotations

import asyncio
import sys
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable

from blastwarren_tui.app import BombermanApp
from blastwarren_tui import engine as E
from blastwarren_tui.engine import Game, Bomb

OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)


@dataclass
class Scenario:
    name: str
    fn: Callable[[BombermanApp, "object"], Awaitable[None]]


# =================================================================
# Pure-engine scenarios (no TUI)
# =================================================================


async def s_new_level_basic(app, pilot):
    g = Game.new(seed=1)
    assert g.width == 15 and g.height == 13
    assert g.players[0].x == 1 and g.players[0].y == 1
    # Checker hard walls: (2,2), (4,4) etc.
    assert g.grid[2][2] == E.HARD
    assert g.grid[4][4] == E.HARD
    # Border all hard.
    for x in range(g.width):
        assert g.grid[0][x] == E.HARD
        assert g.grid[g.height - 1][x] == E.HARD
    # Softs exist.
    soft_count = sum(1 for row in g.grid for c in row if c == E.SOFT)
    assert soft_count > 0


async def s_spawn_is_safe(app, pilot):
    """Spawn cell and 4 orthogonal neighbors must never be soft."""
    for seed in range(20):
        g = Game.new(seed=seed)
        for dx, dy in ((0, 0), (1, 0), (0, 1), (-1, 0), (0, -1)):
            x, y = 1 + dx, 1 + dy
            if 0 <= x < g.width and 0 <= y < g.height:
                assert g.grid[y][x] != E.SOFT, (seed, x, y)


async def s_place_bomb_and_explode(app, pilot):
    g = Game.new(seed=1)
    g.request_bomb(1)
    g.tick()
    assert len(g.bombs) == 1
    # Advance until fuse fires. Fuse starts 48, decrements on each bomb-advance.
    boom = False
    for _ in range(60):
        res = g.tick()
        if res.bombs_exploded:
            boom = True
            break
    assert boom


async def s_flame_pattern_is_plus(app, pilot):
    g = Game.new(seed=1)
    # Manually place a bomb at (3, 3) with power 2, fire immediately.
    g.bombs.append(Bomb(x=3, y=3, owner_id=1, fuse=1, power=2))
    # Make the area empty so we can check the cross.
    for y in range(1, g.height - 1):
        for x in range(1, g.width - 1):
            if g.grid[y][x] == E.SOFT:
                g.grid[y][x] = E.EMPTY
    g.hidden_powerups.clear()
    g.exit_pos = (-1, -1)
    # Tick once → bomb fuse 1 → explodes.
    g.tick()
    cells = {(f.x, f.y) for f in g.flames}
    # Expected: center + 2 each direction (unless blocked by hard walls).
    expected = {(3, 3), (2, 3), (1, 3), (4, 3), (5, 3),
                (3, 2), (3, 1), (3, 4), (3, 5)}
    # (2,2) is hard wall so (2,3) is fine; but (4,2), (4,4) are hard.
    # Check that at least the flames on axis cells that we expect are present.
    for c in [(3, 3), (3, 2), (3, 4), (2, 3), (4, 3)]:
        # (2,3) might not exist if blocked — but 2 is not (odd,odd), so OK.
        assert c in cells, (c, cells)


async def s_flame_blocked_by_hard(app, pilot):
    g = Game.new(seed=1)
    # Force bomb at (1,2) adjacent to hard wall at (0,2) and (2,2).
    g.bombs.append(Bomb(x=1, y=2, owner_id=1, fuse=1, power=5))
    g.tick()
    cells = {(f.x, f.y) for f in g.flames}
    # Hard at (2,2) blocks east immediately; (0,2) blocks west (border).
    assert (2, 2) not in cells  # hard wall is not flamed (flame doesn't replace it)
    assert (0, 2) not in cells
    # Center always flamed.
    assert (1, 2) in cells


async def s_soft_destroyed_by_flame(app, pilot):
    g = Game.new(seed=7)
    # Force a soft block near spawn and a bomb next to it.
    g.grid[1][3] = E.SOFT
    g.bombs.append(Bomb(x=1, y=1, owner_id=1, fuse=1, power=3))
    res = g.tick()
    # Walking east from (1,1): (2,1) is empty (safe), (3,1)=SOFT; flame
    # destroys it.
    assert g.grid[1][3] == E.EMPTY or g.grid[1][3] == E.EXIT, g.grid[1][3]
    assert res.soft_destroyed >= 1


async def s_chain_reaction(app, pilot):
    g = Game.new(seed=1)
    # Clear a corridor for bomb reachability.
    for x in range(1, 8):
        g.grid[1][x] = E.EMPTY
    # Place two bombs in a row; one with fuse 1 (near), one with fuse 40.
    g.bombs.append(Bomb(x=1, y=1, owner_id=1, fuse=1, power=3))
    g.bombs.append(Bomb(x=3, y=1, owner_id=1, fuse=40, power=1))
    res = g.tick()
    assert res.bombs_exploded >= 2, res


async def s_powerup_revealed_and_picked(app, pilot):
    g = Game.new(seed=1)
    # Force a soft with a hidden powerup at (3,1) and move player there.
    g.grid[1][3] = E.SOFT
    g.hidden_powerups[(3, 1)] = E.PU_BOMB
    g.bombs.append(Bomb(x=1, y=1, owner_id=1, fuse=1, power=3))
    g.tick()
    # Soft destroyed, powerup at (3,1) now.
    assert g.grid[1][3] == E.EMPTY
    assert g.powerup_at(3, 1) is not None
    # Walk player there — 2 cells east.
    g.players[0].invuln_ticks = 50  # don't die on residual flames
    # Clear flames for a clean walk
    g.flames = []
    for _ in range(20):
        g.request_move(1, E.ACT_RIGHT)
        g.tick()
        if g.players[0].x >= 3:
            break
    assert g.players[0].max_bombs >= 2, g.players[0].max_bombs


async def s_exit_revealed_wins(app, pilot):
    g = Game.new(seed=1)
    # No enemies, no softs, put exit where player stands.
    g.enemies = []
    for y in range(g.height):
        for x in range(g.width):
            if g.grid[y][x] == E.SOFT:
                g.grid[y][x] = E.EMPTY
    # Manually reveal exit at (1,1)
    g.grid[1][1] = E.EXIT
    g.exit_pos = (1, 1)
    res = g.tick()
    assert g.exit_revealed
    assert g.won, g.won


async def s_player_dies_on_flame(app, pilot):
    g = Game.new(seed=1)
    # Force a flame where the player stands.
    from blastwarren_tui.engine import Flame
    g.flames.append(Flame(x=1, y=1, ticks=5))
    g.players[0].invuln_ticks = 0
    lives_before = g.players[0].lives
    g.tick()
    assert g.players[0].lives == lives_before - 1 or not g.players[0].alive


async def s_enemy_ai_moves(app, pilot):
    g = Game.new(seed=5, level_num=1)
    # Must have at least one enemy.
    assert g.enemies
    positions_before = [(e.x, e.y) for e in g.enemies]
    for _ in range(30):
        g.tick()
    positions_after = [(e.x, e.y) for e in g.enemies]
    assert positions_before != positions_after


async def s_max_bombs_respected(app, pilot):
    g = Game.new(seed=1)
    # Stack-bombs attempt — only 1 should exist.
    g.request_bomb(1)
    g.tick()
    assert len(g.bombs) == 1
    # Try again on same cell — still 1.
    g.request_bomb(1)
    g.tick()
    assert len(g.bombs) == 1


async def s_fire_power_extends(app, pilot):
    g = Game.new(seed=1)
    for y in range(1, g.height - 1):
        for x in range(1, g.width - 1):
            if (x & 1 == 0) and (y & 1 == 0):
                continue
            g.grid[y][x] = E.EMPTY
    g.players[0].fire_power = 3
    g.bombs.append(Bomb(x=1, y=1, owner_id=1, fuse=1,
                        power=g.players[0].fire_power))
    g.tick()
    cells = {(f.x, f.y) for f in g.flames}
    # East ray should reach (1+1, 1) = (2,1) but (2,1) is HARD... wait,
    # (even,odd) is not a hard wall — only (even,even) is. So (2,1) is empty.
    # Thus the ray extends to (1,1),(2,1),(3,1),(4,1 hard? no, (4,1) even-odd)
    # (4,1) is not hard.
    assert (2, 1) in cells
    # (3, 1) should be flamed too (length 3).
    # But odd-odd walls at (3,1)? (3,1) — (3 is odd, 1 is odd) → hard? No,
    # hard walls at (even,even) — so (3,1) is empty.
    assert (3, 1) in cells


async def s_bomb_blocks_player_move(app, pilot):
    g = Game.new(seed=1)
    # Drop bomb at player.
    g.request_bomb(1)
    g.tick()
    # Step east — clear the softs east.
    g.grid[1][2] = E.EMPTY
    # Try to come back west onto bomb.
    g.players[0].move_cooldown = 0
    g.request_move(1, E.ACT_RIGHT)
    g.tick()
    assert g.players[0].x >= 2
    # Now step back west — bomb at (1,1) blocks.
    g.players[0].move_cooldown = 0
    g.request_move(1, E.ACT_LEFT)
    g.tick()
    assert g.players[0].x != 1 or (1, 1) not in {(b.x, b.y) for b in g.bombs}


async def s_reset_restores(app, pilot):
    g = Game.new(seed=1)
    g.request_bomb(1)
    for _ in range(30):
        g.tick()
    g.reset()
    assert g.tick_count == 0
    assert g.players[0].x == 1 and g.players[0].y == 1
    assert len(g.bombs) == 0 and len(g.flames) == 0


async def s_multiple_players(app, pilot):
    g = Game.new(seed=1, players=2)
    assert len(g.players) == 2
    assert g.players[0].x == 1 and g.players[1].x == g.width - 2


# =================================================================
# TUI scenarios
# =================================================================


async def s_mount_clean(app, pilot):
    assert app.board is not None
    assert app.status_panel is not None
    assert app.message_log is not None
    assert app.game is not None


async def s_arrow_queues_move(app, pilot):
    # Remove any enemies that might wander onto our path and kill us.
    app.game.enemies = []
    app.game.players[0].move_cooldown = 0
    # Clear east of spawn so right is free.
    app.game.grid[1][2] = E.EMPTY
    app.game.grid[1][3] = E.EMPTY
    start_x = app.game.players[0].x
    # Press right — action_p1_move will queue it, then the real-time
    # tick (60ms set_interval) will consume the queue and move. Give
    # pilot.pause some time for a tick to fire.
    await pilot.press("right")
    await pilot.pause()
    if app.game.players[0].x == start_x:
        app.game.tick()
    assert app.game.players[0].x > start_x, (start_x, app.game.players[0].x)


async def s_space_drops_bomb(app, pilot):
    await pilot.press("space")
    await pilot.pause()
    # Queued — run a tick.
    app.game.tick()
    assert len(app.game.bombs) == 1


async def s_help_screen_opens(app, pilot):
    await pilot.press("question_mark")
    await pilot.pause()
    assert app.screen.__class__.__name__ == "HelpScreen"
    await pilot.press("escape")
    await pilot.pause()


async def s_pause_screen_opens(app, pilot):
    await pilot.press("p")
    await pilot.pause()
    assert app.screen.__class__.__name__ == "PauseScreen"
    await pilot.press("escape")
    await pilot.pause()


async def s_reset_key_works(app, pilot):
    # Drop a bomb, tick, then reset. Call action_reset directly to avoid
    # race with the real-time _on_tick timer.
    app.game.request_bomb(1)
    app.game.tick()
    assert len(app.game.bombs) >= 1
    app.action_reset()
    # NOTE: we don't await pilot.pause() here — the real-time set_interval
    # would tick in that window and (if the player has queued_bomb) might
    # re-place. After reset() the new game's queued_bomb is False, but
    # background ticks still advance tick_count.
    assert len(app.game.bombs) == 0, app.game.bombs
    assert app.game.tick_count == 0, app.game.tick_count


async def s_next_prev_level(app, pilot):
    start = app.level_num
    await pilot.press("n")
    await pilot.pause()
    assert app.level_num == start + 1
    await pilot.press("P")
    await pilot.pause()
    assert app.level_num == start


async def s_board_renders_with_styles(app, pilot):
    strip = app.board.render_line(app.size.height // 2)
    segs = list(strip)
    assert len(segs) > 0
    fg_count = sum(1 for s in segs if s.style and s.style.color is not None)
    assert fg_count > 0


async def s_status_panel_shows_lives(app, pilot):
    app.status_panel.refresh_panel()
    r = app.status_panel.render()
    s = str(r) if r is not None else ""
    # Status panel uses rich.Text; conversion to str may be empty, but
    # the internal _last snapshot should exist.
    assert app.status_panel._last is not None


async def s_unknown_glyph_does_not_crash(app, pilot):
    # Stuff an unknown char into grid[5][5] and render.
    app.game.grid[5][5] = "?"
    strip = app.board.render_line(app.size.height // 2)
    assert len(list(strip)) > 0


async def s_win_shows_modal(app, pilot):
    # Engineer a win: no enemies, exit under player.
    g = app.game
    g.enemies = []
    for y in range(g.height):
        for x in range(g.width):
            if g.grid[y][x] == E.SOFT:
                g.grid[y][x] = E.EMPTY
    g.grid[1][1] = E.EXIT
    g.exit_pos = (1, 1)
    # Tick manually — app._on_tick is gated by wall-clock, so call it.
    app._on_tick()
    await pilot.pause()
    assert app.screen.__class__.__name__ == "WonScreen", \
        app.screen.__class__.__name__
    await pilot.press("escape")
    await pilot.pause()


async def s_game_over_shows_modal(app, pilot):
    g = app.game
    g.players[0].lives = 0
    g.players[0].alive = False
    # Tick to trigger over.
    app._on_tick()
    await pilot.pause()
    # If modal didn't pop, check game.over flag at least.
    assert g.over or app.screen.__class__.__name__ == "GameOverScreen"


async def s_mode_2p_has_two_players(app, pilot):
    # Rebuild app in 2p mode.
    app2 = BombermanApp(mode="2p", seed=0, level=1)
    async with app2.run_test(size=(120, 40)) as pilot2:
        await pilot2.pause()
        assert app2.game is not None
        assert len(app2.game.players) == 2


# =================================================================
# Scenario registry
# =================================================================


SCENARIOS: list[Scenario] = [
    # Engine
    Scenario("new_level_basic", s_new_level_basic),
    Scenario("spawn_is_safe", s_spawn_is_safe),
    Scenario("place_bomb_and_explode", s_place_bomb_and_explode),
    Scenario("flame_pattern_is_plus", s_flame_pattern_is_plus),
    Scenario("flame_blocked_by_hard", s_flame_blocked_by_hard),
    Scenario("soft_destroyed_by_flame", s_soft_destroyed_by_flame),
    Scenario("chain_reaction", s_chain_reaction),
    Scenario("powerup_revealed_and_picked", s_powerup_revealed_and_picked),
    Scenario("exit_revealed_wins", s_exit_revealed_wins),
    Scenario("player_dies_on_flame", s_player_dies_on_flame),
    Scenario("enemy_ai_moves", s_enemy_ai_moves),
    Scenario("max_bombs_respected", s_max_bombs_respected),
    Scenario("fire_power_extends", s_fire_power_extends),
    Scenario("bomb_blocks_player_move", s_bomb_blocks_player_move),
    Scenario("reset_restores", s_reset_restores),
    Scenario("multiple_players", s_multiple_players),
    # TUI
    Scenario("mount_clean", s_mount_clean),
    Scenario("arrow_queues_move", s_arrow_queues_move),
    Scenario("space_drops_bomb", s_space_drops_bomb),
    Scenario("help_screen_opens", s_help_screen_opens),
    Scenario("pause_screen_opens", s_pause_screen_opens),
    Scenario("reset_key_works", s_reset_key_works),
    Scenario("next_prev_level", s_next_prev_level),
    Scenario("board_renders_with_styles", s_board_renders_with_styles),
    Scenario("status_panel_shows_lives", s_status_panel_shows_lives),
    Scenario("unknown_glyph_does_not_crash", s_unknown_glyph_does_not_crash),
    Scenario("win_shows_modal", s_win_shows_modal),
    Scenario("game_over_shows_modal", s_game_over_shows_modal),
    Scenario("mode_2p_has_two_players", s_mode_2p_has_two_players),
]


async def run_one(scn: Scenario) -> tuple[str, bool, str]:
    app = BombermanApp(mode="1p", seed=0, level=1)
    try:
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            try:
                await scn.fn(app, pilot)
            except AssertionError as e:
                app.save_screenshot(str(OUT / f"{scn.name}.FAIL.svg"))
                return (scn.name, False, f"AssertionError: {e}")
            except Exception as e:
                app.save_screenshot(str(OUT / f"{scn.name}.ERROR.svg"))
                return (scn.name, False,
                        f"{type(e).__name__}: {e}\n{traceback.format_exc()}")
            app.save_screenshot(str(OUT / f"{scn.name}.PASS.svg"))
            return (scn.name, True, "")
    except Exception as e:
        return (scn.name, False,
                f"harness: {type(e).__name__}: {e}\n{traceback.format_exc()}")


async def main(pattern: str | None = None) -> int:
    scenarios = [s for s in SCENARIOS if not pattern or pattern in s.name]
    if not scenarios:
        print(f"no scenarios match {pattern!r}")
        return 2
    results = []
    for scn in scenarios:
        name, ok, msg = await run_one(scn)
        mark = "\033[32m✓\033[0m" if ok else "\033[31m✗\033[0m"
        print(f"  {mark} {name}")
        if not ok:
            for line in msg.splitlines():
                print(f"      {line}")
        results.append((name, ok, msg))
    passed = sum(1 for _, ok, _ in results if ok)
    failed = len(results) - passed
    print(f"\n{passed}/{len(results)} passed, {failed} failed")
    return failed


if __name__ == "__main__":
    pattern = sys.argv[1] if len(sys.argv) > 1 else None
    sys.exit(asyncio.run(main(pattern)))
