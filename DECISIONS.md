# Bomberman TUI — Design Decisions

## Engine: pure-Python clean-room reimplementation

Bomberman (Hudson Soft, 1983) mechanics are simple enough to reimplement
directly in Python — like sokoban-tui and loderunner-tui, no native engine
is vendored. Rules fit in ~500 lines.

Hudson/Konami own the IP. We ship a **clean-room** clone based on public
design documentation (MobyGames, The Bomberman Wiki, Hardcore Gaming 101's
Bomberman retrospective). No art assets, no sounds, no names, no level
layouts are copied.

## Grid: classic 15×13 (odd × odd)

Standard NES/arcade Bomberman uses a 15-wide × 13-tall cell grid with a
fixed checker-pattern of indestructible walls at every `(odd, odd)` cell.
The rest is either destructible soft block or empty. Spawn is top-left
`(1,1)`, exit appears under one of the destroyed soft blocks.

| glyph  | meaning                 | notes                          |
|--------|-------------------------|--------------------------------|
| ` `    | empty floor             | walkable                       |
| `█`    | hard wall               | indestructible                 |
| `▒`    | soft block              | destroyed by explosions        |
| `☻`    | player 1                |                                |
| `☺`    | player 2 (hotseat)      | bonus mode                     |
| `●`    | bomb                    | animated glyph for fuse-state  |
| `*`    | explosion flame         | lasts ~8 ticks                 |
| `E`    | exit portal             | revealed when all soft destroyed or enemies cleared |
| `B`    | powerup: +bomb          |                                |
| `F`    | powerup: +fire (range)  |                                |
| `S`    | powerup: +speed         |                                |
| various | enemies (see below)    |                                |

## Enemy types (clean-room names)

5 AI types, increasing aggression, loosely matching the classic Balloom
→ Pontan progression without copying names:

1. **drifter** — wanders randomly, changes direction at walls. Slow.
2. **chaser** — BFS toward player, blocked by soft blocks. Medium speed.
3. **smart** — BFS toward player, can pathfind around soft blocks
   (uses empty+soft as passable in its map). Medium speed.
4. **ghost** — passes through soft blocks (but not hard walls). Medium.
5. **hunter** — BFS toward player + passes through soft blocks. Fast.

Each enemy has `(hp=1, speed_ticks_per_move, ai_type)`. Bombs hit all of them.

## Bombs + explosions

- Player stat: `max_bombs` (default 1, +1 per B powerup, cap 8).
- Player stat: `fire_power` (default 1, +1 per F powerup, cap 8).
- Player stat: `speed` (ticks per step; default 6, −1 per S powerup, floor 2).
- Bomb fuse: **fixed 48 ticks** (~3 s at 60 ms/tick).
- Explosion pattern: + cross, length = placer's `fire_power` in each of
  the 4 directions.
- Flame blocked by hard walls; destroys the first soft block in each
  direction (then stops there). Hard walls stop flame and are unharmed.
- Chain reactions: flame on another bomb cell detonates that bomb
  **immediately** (its own fuse is dropped to 0; it explodes this tick).
- Flame tile lives for 8 ticks, then clears.
- Player + enemies standing on a flame tile die. Player respawn costs a life.

Soft blocks host powerups with ~30% probability (independent per block at
level-gen time). When destroyed, a powerup is revealed. Walking onto it
applies the bonus.

## Win / progress

- **Level clear**: all enemies dead AND player on exit cell.
- Exit is placed under a random soft block at level-gen time.
- Lives: 3. Dying respawns at `(1,1)` with the current level re-generated
  (or restored). Out of lives → game over.
- Levels escalate enemy count / type mix.

## Real-time tick

Unlike sokoban / loderunner (turn-based), bomberman is **real-time**. The
app runs a 60 ms tick (`set_interval`). Each tick:

1. Resolve pending player actions (movement + bomb-drop buffered between ticks).
2. Advance bombs (fuse--, explode on 0, chain any bombs hit by flame).
3. Age flames (clear flames whose timer hit 0).
4. Move enemies per their per-enemy tick counters.
5. Collision: any actor on a flame cell → dies.
6. Powerup pickup: player on powerup cell applies the bonus.
7. Win check: all enemies dead + player on exit.

Player movement uses `speed_ticks_per_move` — e.g. at speed 6, player moves
at most once every 6 ticks (roughly 2.5 cells/sec). Holding arrow = buffered
repeated steps.

## Hotseat 2-player (bonus)

P1 = WASD + space. P2 = arrows + enter. Both share the same bomb/flame
world; either player can be killed by either bomb. Last one standing wins;
or both clear enemies cooperatively.

Toggle with `--mode 2p` or `m` from the main menu (bonus; shipping only
if scope permits within the phased build).

## Controls

| Key              | Action                  |
|------------------|-------------------------|
| arrows / hjkl    | move player 1           |
| space            | drop bomb               |
| WASD             | move player 2 (hotseat) |
| enter            | bomb player 2           |
| p                | pause                   |
| r                | reset current level     |
| n / P            | next / prev level       |
| L                | level select            |
| ?                | help                    |
| q                | quit                    |

## Layout

```
blastwarren-tui/
├── bomberman.py                 # entry: argparse → run(...)
├── pyproject.toml
├── Makefile
├── DECISIONS.md
├── blastwarren_tui/
│   ├── __init__.py
│   ├── engine.py                # Game, Bomb, Enemy, tick, explosions
│   ├── levels.py                # level generator (seeded)
│   ├── tiles.py                 # glyphs + styles
│   ├── app.py                   # BombermanApp, BoardView, panels
│   ├── screens.py               # Help, Pause, GameOver, Won, LevelSelect
│   └── tui.tcss
└── tests/
    ├── qa.py
    └── perf.py
```

## Gate order (tui-game-build skill, 7 stages)

1. Research — DONE (this document).
2. Engine — pure-Python `engine.py` with `Game.new(level) → Game`,
   `game.tick()`, `game.request_move(player, dir)`, `game.request_bomb(player)`.
   Gate: REPL place bomb, tick 48 times, see explosion, soft blocks destroyed.
3. TUI scaffold — 4-panel Textual app. Gate: launch, move player, drop bomb, see flame.
4. QA harness — ~20 scenarios before polish.
5. Perf — baseline; only optimize if >10ms/frame.
6. Robustness — chain-reaction edge cases, out-of-bounds, dual-player safety.
7. Polish (phased):
   - A: UI beauty (bg colors, soft-block patterns, flame animation).
   - B: Modals (help, pause, game-over, won, level-select).
   - C: (optional) agent REST API.
   - D: (optional) sound.
   - E: (optional) hotseat 2P.

## Intentionally-not-in-MVP

- Network multiplayer.
- Pixel-accurate sub-cell animation (we do one-cell-per-step).
- Sound (Phase D only if scope allows).
- Agent REST API (Phase C only if scope allows).
