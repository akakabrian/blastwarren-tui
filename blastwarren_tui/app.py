"""Textual TUI for Bomberman — real-time 60ms tick.

4 panels: BoardView / StatusPanel / ControlsPanel / RichLog.
"""

from __future__ import annotations

from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.geometry import Size
from textual.strip import Strip
from textual.widget import Widget
from textual.widgets import Footer, Header, RichLog, Static

from . import engine as E
from . import rl_hooks
from . import tiles
from .engine import Game, TickResult
from .screens import GameOverScreen, HelpScreen, PauseScreen, WonScreen


TICK_MS = 60  # game tick rate

# --- key → action tables --------------------------------------------

# Player 1 — arrows + hjkl + space
_P1_MOVES = {
    "left":  E.ACT_LEFT,  "h": E.ACT_LEFT,
    "right": E.ACT_RIGHT, "l": E.ACT_RIGHT,
    "up":    E.ACT_UP,    "k": E.ACT_UP,
    "down":  E.ACT_DOWN,  "j": E.ACT_DOWN,
}

# Player 2 — WASD + enter (hotseat)
_P2_MOVES = {
    "a": E.ACT_LEFT,
    "d": E.ACT_RIGHT,
    "w": E.ACT_UP,
    "s": E.ACT_DOWN,
}


# --------------------------------------------------------------------
# BoardView — strip-based renderer
# --------------------------------------------------------------------


class BoardView(Widget):
    """Fixed-size 15×13 grid, centered inside the widget."""

    DEFAULT_CSS = ""

    def __init__(self, app_ref: "BombermanApp", **kw) -> None:
        super().__init__(**kw)
        self._app = app_ref
        # 2 Hz animation frame for flame/bomb blinking.
        self._frame = 0

    def get_content_width(self, container: Size, viewport: Size) -> int:
        g = self._app.game
        return max((g.width if g else 15) + 4, 20)

    def get_content_height(
        self, container: Size, viewport: Size, width: int
    ) -> int:
        g = self._app.game
        return max((g.height if g else 13) + 2, 15)

    def render_line(self, y: int) -> Strip:
        g = self._app.game
        if g is None:
            return Strip.blank(self.size.width)

        widget_w = self.size.width
        widget_h = self.size.height
        pad_x = max(0, (widget_w - g.width) // 2)
        pad_y = max(0, (widget_h - g.height) // 2)

        board_y = y - pad_y
        if board_y < 0 or board_y >= g.height:
            return Strip.blank(widget_w, tiles.S_EMPTY)

        segments: list[Segment] = []
        if pad_x > 0:
            segments.append(Segment(" " * pad_x, tiles.S_EMPTY))

        row_segs: list[Segment] = []
        for x in range(g.width):
            glyph, style = _compose_cell(g, x, board_y, self._frame)
            row_segs.append(Segment(glyph, style))
        segments.extend(_rle(row_segs))

        used = pad_x + g.width
        if used < widget_w:
            segments.append(Segment(" " * (widget_w - used), tiles.S_EMPTY))
        return Strip(segments)


def _compose_cell(g: Game, x: int, y: int, frame: int) -> tuple[str, Style]:
    # Flame on top of everything.
    f = g.flame_at(x, y)
    if f is not None:
        return tiles.flame_glyph(frame), tiles.flame_style(frame)
    # Player.
    p = g.player_at(x, y)
    if p is not None:
        invuln = p.invuln_ticks > 0 and (frame & 1)
        return tiles.player_glyph(p.id), tiles.player_style(p.id, invuln)
    # Enemy.
    en = g.enemy_at(x, y)
    if en is not None:
        return tiles.enemy_glyph(en.ai), tiles.enemy_style(en.ai)
    # Bomb.
    b = g.bomb_at(x, y)
    if b is not None:
        return tiles.bomb_glyph(b.fuse), tiles.bomb_style(b.fuse)
    # Powerup.
    pu = g.powerup_at(x, y)
    if pu is not None:
        return tiles.powerup_glyph(pu.kind), tiles.powerup_style(pu.kind)
    # Terrain.
    t = g.grid[y][x]
    return tiles.terrain_glyph(t, x, y), tiles.terrain_style(t, x, y)


def _rle(segs: list[Segment]) -> list[Segment]:
    if not segs:
        return segs
    out = [segs[0]]
    for s in segs[1:]:
        last = out[-1]
        if s.style == last.style:
            out[-1] = Segment(last.text + s.text, last.style)
        else:
            out.append(s)
    return out


# --------------------------------------------------------------------
# Side panels
# --------------------------------------------------------------------


class StatusPanel(Static):
    def __init__(self, app_ref: "BombermanApp") -> None:
        super().__init__("", id="status")
        self._app = app_ref
        self._last: tuple | None = None

    def refresh_panel(self) -> None:
        a = self._app
        g = a.game
        if g is None:
            return
        p1 = g.players[0] if g.players else None
        p2 = g.players[1] if len(g.players) > 1 else None
        snap = (g.level_num, g.tick_count, g.alive_enemies(),
                g.exit_revealed, g.won, g.over,
                (p1.x, p1.y, p1.lives, p1.max_bombs, p1.fire_power,
                 p1.speed_ticks, p1.alive, p1.score) if p1 else None,
                (p2.x, p2.y, p2.lives, p2.max_bombs, p2.fire_power,
                 p2.speed_ticks, p2.alive) if p2 else None,
                len(g.bombs), len(g.flames), len(g.powerups))
        if snap == self._last:
            return
        self._last = snap

        t = Text()
        t.append(f"Level  {g.level_num}\n",
                 style="bold rgb(180,200,240)")
        t.append(f"       {g.title}\n", style="rgb(150,150,170)")
        t.append("\n")

        if p1:
            t.append("P1  ", style="bold rgb(120,230,255)")
            hearts = "♥" * max(0, p1.lives) + "·" * max(0, 3 - p1.lives)
            t.append(f"{hearts}\n", style="rgb(255,120,120)")
            t.append("  bombs  ", style="rgb(150,150,170)")
            t.append(f"{p1.max_bombs}", style="bold rgb(255,220,80)")
            t.append("   fire  ", style="rgb(150,150,170)")
            t.append(f"{p1.fire_power}\n", style="bold rgb(255,180,60)")
            t.append("  speed  ", style="rgb(150,150,170)")
            t.append(f"{p1.speed_ticks}", style="bold rgb(120,255,180)")
            t.append("   score ", style="rgb(150,150,170)")
            t.append(f"{p1.score}\n", style="bold rgb(230,230,240)")
        if p2:
            t.append("\nP2  ", style="bold rgb(255,200,100)")
            hearts = "♥" * max(0, p2.lives) + "·" * max(0, 3 - p2.lives)
            t.append(f"{hearts}\n", style="rgb(255,120,120)")
            t.append("  bombs  ", style="rgb(150,150,170)")
            t.append(f"{p2.max_bombs}", style="bold rgb(255,220,80)")
            t.append("   fire  ", style="rgb(150,150,170)")
            t.append(f"{p2.fire_power}\n", style="bold rgb(255,180,60)")

        t.append("\nEnemies ", style="rgb(150,150,170)")
        t.append(f"{g.alive_enemies()}\n", style="bold rgb(230,90,90)")
        t.append("Bombs   ", style="rgb(150,150,170)")
        t.append(f"{len(g.bombs)}\n", style="rgb(220,220,235)")
        t.append("Tick    ", style="rgb(150,150,170)")
        t.append(f"{g.tick_count}\n", style="rgb(220,220,235)")
        if g.exit_revealed:
            t.append("\nΩ EXIT OPEN", style="bold rgb(120,230,255)")
        elif g.alive_enemies() == 0:
            t.append("\n(break more blocks!)",
                     style="rgb(255,220,80)")

        if g.won:
            t.append("\n★ LEVEL CLEAR",
                     style="bold rgb(120,230,120)")
        elif g.over:
            t.append("\n✗ GAME OVER",
                     style="bold rgb(255,120,120)")
        elif a.paused:
            t.append("\n⏸  PAUSED", style="bold rgb(255,220,80)")
        self.update(t)


class ControlsPanel(Static):
    def __init__(self, two_player: bool = False) -> None:
        t = Text()
        t.append("Controls\n", style="bold rgb(180,200,240)")
        rows = [
            ("←→↑↓ / hjkl",  "P1 move"),
            ("space",          "P1 bomb"),
        ]
        if two_player:
            rows += [
                ("WASD",          "P2 move"),
                ("enter",         "P2 bomb"),
            ]
        rows += [
            ("p",             "pause"),
            ("r",             "reset"),
            ("n / P",         "next / prev"),
            ("?",             "help"),
            ("q",             "quit"),
        ]
        for k, desc in rows:
            t.append(f"  {k:<14}", style="bold rgb(255,220,80)")
            t.append(f"{desc}\n", style="rgb(200,200,215)")
        super().__init__(t, id="controls")


# --------------------------------------------------------------------
# The App
# --------------------------------------------------------------------


class BombermanApp(App):
    CSS_PATH = "tui.tcss"
    TITLE = "Bomberman TUI"
    SUB_TITLE = ""

    BINDINGS = [
        # Player 1 movement — priority to beat widget scroll bindings.
        *[Binding(k, f"p1_move('{k}')", show=False, priority=True)
          for k in _P1_MOVES.keys()],
        Binding("space", "p1_bomb", show=False, priority=True),
        # Player 2 (hotseat).
        *[Binding(k, f"p2_move('{k}')", show=False, priority=True)
          for k in _P2_MOVES.keys()],
        Binding("enter", "p2_bomb", show=False, priority=True),
        # Game.
        Binding("p", "pause", "pause"),
        Binding("r", "reset", "reset"),
        Binding("n", "next_level", "next"),
        Binding("P", "prev_level", "prev"),
        Binding("question_mark", "help", "help"),
        Binding("q", "quit", "quit"),
    ]

    def __init__(self, mode: str = "1p", seed: int = 0,
                 level: int = 1) -> None:
        super().__init__()
        self.mode = mode
        self.seed = seed
        self.level_num = level
        self.game: Game | None = None
        self.paused = False
        # widgets
        self.board: BoardView | None = None
        self.status_panel: StatusPanel | None = None
        self.flash_bar: Static | None = None
        self.message_log: RichLog | None = None
        # anim frame
        self._frame = 0

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        self.board = BoardView(self, id="board")
        self.status_panel = StatusPanel(self)
        self.flash_bar = Static("", id="flash")
        self.message_log = RichLog(id="log", max_lines=500, wrap=True,
                                   markup=True)
        with Vertical(id="left"):
            yield self.board
            yield self.flash_bar
        with Vertical(id="right"):
            yield self.status_panel
            yield ControlsPanel(two_player=(self.mode == "2p"))
            yield self.message_log
        yield Footer()

    def on_mount(self) -> None:
        self._new_level()
        self.set_interval(TICK_MS / 1000, self._on_tick)
        self.set_interval(0.25, self._on_anim_frame)

    # ---- level mgmt -------------------------------------------------

    def _new_level(self) -> None:
        players = 2 if self.mode == "2p" else 1
        self.game = Game.new(
            seed=self.seed + self.level_num * 1000,
            level_num=self.level_num,
            players=players,
            title=f"Level {self.level_num}",
        )
        self.sub_title = f"Level {self.level_num}"
        self.paused = False
        if self.board:
            self.board.refresh()
        if self.status_panel:
            self.status_panel.refresh_panel()
        if self.message_log:
            self.message_log.write(
                f"[bold rgb(180,200,240)]▶ {self.game.title}[/] "
                f"— {self.game.alive_enemies()} enemies"
            )
        self._flash(self.game.title)

    def _flash(self, msg: str) -> None:
        if self.flash_bar:
            self.flash_bar.update(msg)

    # ---- main loop --------------------------------------------------

    def _on_tick(self) -> None:
        if self.game is None or self.paused:
            return
        if self.game.won or self.game.over:
            return
        res: TickResult = self.game.tick()
        self._on_tick_result(res)
        if self.board:
            self.board.refresh()
        if self.status_panel:
            self.status_panel.refresh_panel()

    def _on_anim_frame(self) -> None:
        self._frame ^= 1
        if self.board:
            self.board._frame = self._frame
            # Refresh only if there are flames or bombs to animate.
            g = self.game
            if g is not None and (g.flames or g.bombs
                                  or any(p.invuln_ticks > 0
                                         for p in g.players)):
                self.board.refresh()

    def _on_tick_result(self, res: TickResult) -> None:
        if res.bombs_exploded:
            self._flash(f"💥 {res.bombs_exploded} bomb(s) exploded")
        if res.soft_destroyed:
            if self.message_log:
                self.message_log.write(
                    f"[rgb(220,180,90)]✸ {res.soft_destroyed} block(s) "
                    f"destroyed[/]"
                )
        if res.powerups_taken:
            if self.message_log:
                self.message_log.write(
                    f"[bold rgb(120,230,180)]+ powerup[/]"
                )
        if res.enemies_killed:
            if self.message_log:
                self.message_log.write(
                    f"[bold rgb(230,90,90)]✗ {res.enemies_killed} enemy "
                    f"killed[/]"
                )
        if res.exit_revealed:
            if self.message_log:
                self.message_log.write(
                    "[bold rgb(120,230,255)]Ω exit revealed[/]"
                )
            self._flash("Ω exit revealed!")
        for pid in res.player_died:
            if self.message_log:
                self.message_log.write(
                    f"[bold rgb(255,120,120)]✗ P{pid} died[/]"
                )
        if res.won:
            self._on_win()
        elif self.game and self.game.over:
            self._on_over()

    # ---- key actions ------------------------------------------------

    def action_p1_move(self, key: str) -> None:
        if self.game is None or self.paused:
            return
        act = _P1_MOVES.get(key, E.ACT_NONE)
        self.game.request_move(1, act)

    def action_p1_bomb(self) -> None:
        if self.game is None or self.paused:
            return
        self.game.request_bomb(1)

    def action_p2_move(self, key: str) -> None:
        if self.game is None or self.paused or self.mode != "2p":
            return
        act = _P2_MOVES.get(key, E.ACT_NONE)
        self.game.request_move(2, act)

    def action_p2_bomb(self) -> None:
        if self.game is None or self.paused or self.mode != "2p":
            return
        self.game.request_bomb(2)

    def action_pause(self) -> None:
        if self.game is None:
            return
        self.paused = not self.paused
        if self.paused:
            self.push_screen(PauseScreen())
        # Unpause happens when PauseScreen closes.

    def on_screen_resume(self) -> None:
        # Called when a modal is popped; clear pause state.
        self.paused = False
        if self.status_panel:
            self.status_panel.refresh_panel()

    def action_reset(self) -> None:
        if self.game is None:
            return
        self.game.reset()
        if self.board:
            self.board.refresh()
        if self.status_panel:
            self.status_panel.refresh_panel()
        if self.message_log:
            self.message_log.write("[rgb(220,180,90)]↺ reset[/]")

    def action_next_level(self) -> None:
        self.level_num += 1
        self._new_level()

    def action_prev_level(self) -> None:
        if self.level_num > 1:
            self.level_num -= 1
            self._new_level()
        else:
            self._flash("already on level 1")

    def action_new_game(self) -> None:
        self.level_num = 1
        self._new_level()

    def action_help(self) -> None:
        self.push_screen(HelpScreen())

    # ---- win / over -------------------------------------------------

    def _on_win(self) -> None:
        g = self.game
        if g is None:
            return
        score = g.players[0].score if g.players else 0
        self.push_screen(WonScreen(level=g.level_num, score=score,
                                   ticks=g.tick_count))

    def _on_over(self) -> None:
        g = self.game
        if g is None:
            return
        score = g.players[0].score if g.players else 0
        self.push_screen(GameOverScreen(score=score, level=g.level_num))


    # --- RL exposure (side-effect-free) -------------------------------

    def game_state_vector(self):
        return rl_hooks.state_vector(self.game)

    def game_reward(self, prev_score: int, prev_alive: bool) -> float:
        return rl_hooks.compute_reward(prev_score, prev_alive, self.game)

    def is_terminal(self) -> bool:
        return rl_hooks.is_terminal(self.game)

    def reset_game(self) -> None:
        """Reset the underlying engine to a fresh episode."""
        if self.game is not None:
            self.game.reset()


def run(mode: str = "1p", seed: int = 0, level: int = 1) -> None:
    BombermanApp(mode=mode, seed=seed, level=level).run()
