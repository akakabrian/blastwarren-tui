"""Pure-Python Bomberman engine.

Grid is `grid[y][x]`. Cells are one of:

    ' '  EMPTY       walkable
    '#'  HARD        indestructible wall (checkerboard at odd,odd)
    '%'  SOFT        destructible soft block
    'E'  EXIT        exit portal (revealed beneath a soft block)

Bombs, flames, powerups and actors live in separate collections. The
`grid[y][x]` layer only stores terrain (and EXIT once it's revealed).

Discrete semantics — ONE tick is ~60 ms of game-time. Player speed is
expressed as *ticks per move*, so a speed-6 player moves once every 6
ticks. Bombs have a fixed fuse in ticks (default 48 = ~2.88 s).

Explosions are a `+` pattern of length = placer's `fire_power` stepping
outward from the bomb in each of the 4 directions. A hard wall stops
the flame; a soft block is destroyed and stops the flame one cell
further (the flame cell replaces the soft block, then the ray halts).

Chain reactions: if a flame lands on a cell containing another bomb,
that bomb's fuse is set to 0 and it explodes *this same tick*. We loop
until no new chain detonations are found.

Win: all enemies dead AND player stands on EXIT.
Die: player on flame cell, or player and enemy share a cell.
"""

from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass, field

# --- tile constants --------------------------------------------------

EMPTY = " "
HARD = "#"
SOFT = "%"
EXIT = "E"

TERRAIN = frozenset({EMPTY, HARD, SOFT, EXIT})
PASSABLE_PLAYER = frozenset({EMPTY, EXIT})
PASSABLE_FLAME = frozenset({EMPTY, EXIT})  # flame overlays these


# --- actions ---------------------------------------------------------

ACT_NONE = 0
ACT_LEFT = 1
ACT_RIGHT = 2
ACT_UP = 3
ACT_DOWN = 4
ACT_BOMB = 5

ACTIONS = {ACT_NONE, ACT_LEFT, ACT_RIGHT, ACT_UP, ACT_DOWN, ACT_BOMB}

_DIRS = {
    ACT_LEFT:  (-1, 0),
    ACT_RIGHT: (1, 0),
    ACT_UP:    (0, -1),
    ACT_DOWN:  (0, 1),
}


# --- powerups --------------------------------------------------------

PU_BOMB = "B"    # +1 max concurrent bombs
PU_FIRE = "F"    # +1 fire power (range)
PU_SPEED = "S"   # -1 tick per move (faster)

POWERUPS = (PU_BOMB, PU_FIRE, PU_SPEED)


# --- enemy types -----------------------------------------------------

AI_DRIFTER = "drifter"  # random walk
AI_CHASER = "chaser"    # BFS toward player, no soft-block passing
AI_SMART = "smart"      # BFS but treats softs as distance-2 (prefers clear paths)
AI_GHOST = "ghost"      # can path through soft blocks
AI_HUNTER = "hunter"    # ghost + fast

AI_TYPES = (AI_DRIFTER, AI_CHASER, AI_SMART, AI_GHOST, AI_HUNTER)

AI_SPEED = {
    AI_DRIFTER: 12,
    AI_CHASER: 10,
    AI_SMART: 10,
    AI_GHOST: 10,
    AI_HUNTER: 7,
}


# --- defaults --------------------------------------------------------

DEFAULT_FUSE = 48        # ticks — ~2.9s at 60ms/tick
DEFAULT_FLAME_TICKS = 8  # how long a flame cell persists
DEFAULT_PLAYER_SPEED = 6
DEFAULT_FIRE_POWER = 1
DEFAULT_MAX_BOMBS = 1

MAX_BOMBS_CAP = 8
MAX_FIRE_CAP = 8
MIN_SPEED_TICKS = 2


# --- data classes ----------------------------------------------------


@dataclass
class Player:
    id: int                          # 1 or 2 (hotseat)
    x: int
    y: int
    lives: int = 3
    max_bombs: int = DEFAULT_MAX_BOMBS
    fire_power: int = DEFAULT_FIRE_POWER
    speed_ticks: int = DEFAULT_PLAYER_SPEED
    move_cooldown: int = 0
    bomb_cooldown: int = 0   # small grace to avoid bomb-spam in one tick
    # Brief invincibility ticks after respawn so the player doesn't instantly
    # die again on a residual flame cell at the spawn point.
    invuln_ticks: int = 0
    alive: bool = True
    # Queued actions (set by UI; consumed next tick)
    queued_move: int = ACT_NONE
    queued_bomb: bool = False
    score: int = 0


@dataclass
class Bomb:
    x: int
    y: int
    owner_id: int             # player who placed it (1 or 2)
    fuse: int                  # ticks remaining
    power: int                 # fire_power at time of placement


@dataclass
class Flame:
    x: int
    y: int
    ticks: int = DEFAULT_FLAME_TICKS


@dataclass
class Powerup:
    x: int
    y: int
    kind: str  # one of POWERUPS


@dataclass
class Enemy:
    x: int
    y: int
    ai: str
    speed_ticks: int
    cooldown: int = 0
    alive: bool = True
    last_dir: int = ACT_NONE   # for drifter inertia


@dataclass
class TickResult:
    """Events emitted by a single tick. Useful for UI feedback + QA."""
    bombs_exploded: int = 0
    flames_new: int = 0
    soft_destroyed: int = 0
    enemies_killed: int = 0
    powerups_taken: int = 0
    player_died: list[int] = field(default_factory=list)
    won: bool = False
    exit_revealed: bool = False


# --- Game ------------------------------------------------------------


@dataclass
class Game:
    """A Bomberman level in progress.

    `grid[y][x]` holds ONLY terrain (EMPTY, HARD, SOFT, EXIT).
    Players/bombs/flames/powerups/enemies live in their own collections.
    """
    grid: list[list[str]]
    width: int
    height: int
    players: list[Player]
    enemies: list[Enemy] = field(default_factory=list)
    bombs: list[Bomb] = field(default_factory=list)
    flames: list[Flame] = field(default_factory=list)
    powerups: list[Powerup] = field(default_factory=list)
    # exit_pos: where exit will appear after its soft block is destroyed.
    # (set at level gen; after destruction, grid[y][x] = EXIT.)
    exit_pos: tuple[int, int] = (-1, -1)
    exit_revealed: bool = False
    # Status
    won: bool = False
    over: bool = False  # all players out of lives
    tick_count: int = 0
    title: str = ""
    level_num: int = 1
    # Hidden powerup plan: {(x,y): kind} — applied when the soft at (x,y) pops.
    hidden_powerups: dict[tuple[int, int], str] = field(default_factory=dict)
    # RNG (so tests are deterministic).
    _rng: random.Random = field(default_factory=random.Random)
    # For reset.
    _initial: dict | None = None

    # ---- construction ------------------------------------------------

    @classmethod
    def new(cls, width: int = 15, height: int = 13, seed: int = 0,
            level_num: int = 1, enemy_plan: list[str] | None = None,
            players: int = 1, soft_density: float = 0.7,
            powerup_density: float = 0.3,
            title: str = "") -> "Game":
        """Generate a fresh level.

        * Checkered hard walls at (odd, odd).
        * Border is all hard.
        * Soft blocks at most empty interior cells with `soft_density` prob,
          EXCEPT the 3 cells around each player spawn (to avoid being
          bomb-trapped on tick 0).
        * Exit under a random soft block.
        * Powerups under `powerup_density` fraction of soft blocks.
        """
        rng = random.Random(seed)

        # Terrain.
        grid: list[list[str]] = [[EMPTY] * width for _ in range(height)]
        for y in range(height):
            for x in range(width):
                if x == 0 or y == 0 or x == width - 1 or y == height - 1:
                    grid[y][x] = HARD
                elif (x & 1) == 0 and (y & 1) == 0:
                    grid[y][x] = HARD

        # Player spawns.
        spawn_positions = [(1, 1), (width - 2, height - 2)][:players]
        plist: list[Player] = []
        for i, (px, py) in enumerate(spawn_positions):
            plist.append(Player(id=i + 1, x=px, y=py))

        # Safe-zone cells — spawn cell + 2 adjacent (right & down for P1).
        safe: set[tuple[int, int]] = set()
        for p in plist:
            for dx, dy in ((0, 0), (1, 0), (0, 1), (-1, 0), (0, -1)):
                sx, sy = p.x + dx, p.y + dy
                if 0 <= sx < width and 0 <= sy < height:
                    safe.add((sx, sy))

        # Soft blocks.
        soft_cells: list[tuple[int, int]] = []
        for y in range(1, height - 1):
            for x in range(1, width - 1):
                if grid[y][x] != EMPTY:
                    continue
                if (x, y) in safe:
                    continue
                if rng.random() < soft_density:
                    grid[y][x] = SOFT
                    soft_cells.append((x, y))

        # Exit position under a random soft block.
        exit_pos = (-1, -1)
        if soft_cells:
            exit_pos = rng.choice(soft_cells)

        # Hidden powerups.
        hidden: dict[tuple[int, int], str] = {}
        for cell in soft_cells:
            if cell == exit_pos:
                continue
            if rng.random() < powerup_density:
                hidden[cell] = rng.choice(POWERUPS)

        # Enemies.
        enemies: list[Enemy] = []
        if enemy_plan is None:
            # default: 3 drifters for level 1, scale up.
            count = min(3 + level_num, 10)
            enemy_plan = [AI_DRIFTER] * count
            if level_num >= 2:
                enemy_plan[-1] = AI_CHASER
            if level_num >= 3:
                enemy_plan[-2] = AI_CHASER
            if level_num >= 4:
                enemy_plan[-1] = AI_SMART
            if level_num >= 5:
                enemy_plan[-2] = AI_GHOST
            if level_num >= 6:
                enemy_plan[-1] = AI_HUNTER

        empties: list[tuple[int, int]] = []
        for y in range(1, height - 1):
            for x in range(1, width - 1):
                if grid[y][x] != EMPTY:
                    continue
                if (x, y) in safe:
                    continue
                empties.append((x, y))
        rng.shuffle(empties)
        for ai in enemy_plan:
            if not empties:
                break
            ex, ey = empties.pop()
            enemies.append(Enemy(
                x=ex, y=ey, ai=ai,
                speed_ticks=AI_SPEED.get(ai, 10),
            ))

        g = cls(
            grid=grid, width=width, height=height,
            players=plist, enemies=enemies,
            exit_pos=exit_pos, hidden_powerups=hidden,
            level_num=level_num, title=title or f"Level {level_num}",
        )
        g._rng = rng
        g._snapshot_initial(seed=seed, enemy_plan=list(enemy_plan),
                            players=players, soft_density=soft_density,
                            powerup_density=powerup_density)
        return g

    def _snapshot_initial(self, **kw) -> None:
        self._initial = {
            "width": self.width, "height": self.height,
            "level_num": self.level_num, "title": self.title,
            **kw,
        }

    def reset(self) -> None:
        """Regenerate the level from its initial seed/plan."""
        if self._initial is None:
            return
        init = self._initial
        new = Game.new(
            width=init["width"], height=init["height"],
            seed=init["seed"], level_num=init["level_num"],
            enemy_plan=init["enemy_plan"],
            players=init["players"], soft_density=init["soft_density"],
            powerup_density=init["powerup_density"],
            title=init["title"],
        )
        # Copy over (preserve outer lives)
        lives_by_id = {p.id: p.lives for p in self.players}
        self.grid = new.grid
        self.players = new.players
        for p in self.players:
            # Restore lives (so resetting mid-level doesn't refill).
            p.lives = lives_by_id.get(p.id, p.lives)
        self.enemies = new.enemies
        self.bombs = []
        self.flames = []
        self.powerups = []
        self.exit_pos = new.exit_pos
        self.exit_revealed = False
        self.won = False
        self.over = False
        self.tick_count = 0
        self.hidden_powerups = new.hidden_powerups
        self._rng = new._rng

    # ---- queries -----------------------------------------------------

    def cell(self, x: int, y: int) -> str:
        if 0 <= x < self.width and 0 <= y < self.height:
            return self.grid[y][x]
        return HARD

    def is_wall(self, x: int, y: int) -> bool:
        return self.cell(x, y) in (HARD, SOFT)

    def bomb_at(self, x: int, y: int) -> Bomb | None:
        for b in self.bombs:
            if b.x == x and b.y == y:
                return b
        return None

    def flame_at(self, x: int, y: int) -> Flame | None:
        for f in self.flames:
            if f.x == x and f.y == y:
                return f
        return None

    def powerup_at(self, x: int, y: int) -> Powerup | None:
        for p in self.powerups:
            if p.x == x and p.y == y:
                return p
        return None

    def enemy_at(self, x: int, y: int) -> Enemy | None:
        for e in self.enemies:
            if e.alive and e.x == x and e.y == y:
                return e
        return None

    def player_at(self, x: int, y: int) -> Player | None:
        for p in self.players:
            if p.alive and p.x == x and p.y == y:
                return p
        return None

    def is_player_passable(self, x: int, y: int,
                           allow_bomb_cell: bool = False,
                           from_xy: tuple[int, int] | None = None) -> bool:
        if not (0 <= x < self.width and 0 <= y < self.height):
            return False
        t = self.grid[y][x]
        if t in (HARD, SOFT):
            return False
        b = self.bomb_at(x, y)
        if b is not None:
            # You may STAND on a bomb you just placed (from_xy == (x,y)); you
            # cannot walk INTO an already-placed bomb from elsewhere.
            if allow_bomb_cell and from_xy is not None and from_xy == (x, y):
                return True
            return False
        return True

    def alive_enemies(self) -> int:
        return sum(1 for e in self.enemies if e.alive)

    # ---- action queue ------------------------------------------------

    def request_move(self, player_id: int, action: int) -> None:
        """Queue a move for the next tick. UI calls this on keypress."""
        if action not in ACTIONS:
            return
        for p in self.players:
            if p.id == player_id and p.alive:
                p.queued_move = action
                return

    def request_bomb(self, player_id: int) -> None:
        for p in self.players:
            if p.id == player_id and p.alive:
                p.queued_bomb = True
                return

    # ---- tick --------------------------------------------------------

    def tick(self) -> TickResult:
        """Advance the world by one tick."""
        res = TickResult()
        if self.won or self.over:
            return res

        # 1. Player actions.
        for p in self.players:
            if not p.alive:
                continue
            # Bomb drop (independent of move cooldown)
            if p.queued_bomb:
                self._try_place_bomb(p)
                p.queued_bomb = False
            # Movement, gated by speed cooldown.
            if p.move_cooldown > 0:
                p.move_cooldown -= 1
            elif p.queued_move != ACT_NONE:
                self._try_move_player(p, p.queued_move)
                # Once queued is consumed, clear it (UI re-issues on hold).
                p.queued_move = ACT_NONE

        # 2. Advance bombs; collect explosions.
        exploded_now = self._advance_bombs()
        for b in exploded_now:
            self._explode(b, res)
        res.bombs_exploded = len(exploded_now)

        # 3. Chain reactions — a flame placed this tick may sit on another
        #    unexploded bomb. Loop until stable.
        while True:
            chain: list[Bomb] = []
            for b in self.bombs:
                if self.flame_at(b.x, b.y) is not None:
                    chain.append(b)
            if not chain:
                break
            for b in chain:
                # Remove from bomb list and explode.
                if b in self.bombs:
                    self.bombs.remove(b)
                    self._explode(b, res)
                    res.bombs_exploded += 1

        # 4. Age flames.
        next_flames: list[Flame] = []
        for f in self.flames:
            f.ticks -= 1
            if f.ticks > 0:
                next_flames.append(f)
        self.flames = next_flames

        # 5. Enemy actions.
        for e in self.enemies:
            if not e.alive:
                continue
            if e.cooldown > 0:
                e.cooldown -= 1
                continue
            self._enemy_step(e)
            e.cooldown = e.speed_ticks

        # 5b. Decrement invulnerability.
        for p in self.players:
            if p.invuln_ticks > 0:
                p.invuln_ticks -= 1

        # 6. Collision: actor on flame → dies.
        for f in self.flames:
            en = self.enemy_at(f.x, f.y)
            if en is not None:
                en.alive = False
                res.enemies_killed += 1
                # Score credit to player 1 by default for kills by any flame.
                if self.players:
                    self.players[0].score += 100
            for p in self.players:
                if p.alive and p.invuln_ticks == 0 \
                        and p.x == f.x and p.y == f.y:
                    self._kill_player(p, res)

        # 7. Enemy touches player.
        for e in self.enemies:
            if not e.alive:
                continue
            for p in self.players:
                if p.alive and p.invuln_ticks == 0 \
                        and p.x == e.x and p.y == e.y:
                    self._kill_player(p, res)

        # 8. Powerup pickups.
        kept: list[Powerup] = []
        for pu in self.powerups:
            taken = False
            for p in self.players:
                if p.alive and p.x == pu.x and p.y == pu.y:
                    self._apply_powerup(p, pu.kind)
                    res.powerups_taken += 1
                    taken = True
                    break
            if not taken:
                kept.append(pu)
        self.powerups = kept

        # 9. Exit reveal: if EXIT tile exists (set by explosion), flag it.
        if not self.exit_revealed and self.exit_pos != (-1, -1):
            ex, ey = self.exit_pos
            if 0 <= ex < self.width and 0 <= ey < self.height \
                    and self.grid[ey][ex] == EXIT:
                self.exit_revealed = True
                res.exit_revealed = True

        # 10. Win check.
        if self.alive_enemies() == 0 and self.exit_revealed:
            for p in self.players:
                if p.alive and self.grid[p.y][p.x] == EXIT:
                    self.won = True
                    res.won = True
                    break

        # 11. All-dead check.
        if not any(p.alive or p.lives > 0 for p in self.players):
            self.over = True

        self.tick_count += 1
        return res

    # ---- helpers -----------------------------------------------------

    def _kill_player(self, p: Player, res: TickResult) -> None:
        if not p.alive:
            return
        p.alive = False
        p.lives -= 1
        res.player_died.append(p.id)
        if p.lives > 0:
            # Respawn at the original spawn point after a moment (next tick).
            # Simplified: respawn immediately at (1,1) or (w-2,h-2).
            spawn = (1, 1) if p.id == 1 else (self.width - 2, self.height - 2)
            # Clear any enemy / powerup on the spawn cell.
            if self.enemy_at(*spawn) is None:
                p.x, p.y = spawn
                p.alive = True
                # Lose powerups on death (classic behavior).
                p.max_bombs = DEFAULT_MAX_BOMBS
                p.fire_power = DEFAULT_FIRE_POWER
                p.speed_ticks = DEFAULT_PLAYER_SPEED
                p.move_cooldown = p.speed_ticks
                # ~1 second invulnerability at 60ms/tick.
                p.invuln_ticks = 16

    def _apply_powerup(self, p: Player, kind: str) -> None:
        if kind == PU_BOMB:
            p.max_bombs = min(MAX_BOMBS_CAP, p.max_bombs + 1)
        elif kind == PU_FIRE:
            p.fire_power = min(MAX_FIRE_CAP, p.fire_power + 1)
        elif kind == PU_SPEED:
            p.speed_ticks = max(MIN_SPEED_TICKS, p.speed_ticks - 1)

    def _try_move_player(self, p: Player, action: int) -> bool:
        if action not in _DIRS:
            return False
        dx, dy = _DIRS[action]
        nx, ny = p.x + dx, p.y + dy
        if not self.is_player_passable(nx, ny):
            return False
        p.x, p.y = nx, ny
        p.move_cooldown = p.speed_ticks
        return True

    def _try_place_bomb(self, p: Player) -> bool:
        # Count your own active bombs.
        active = sum(1 for b in self.bombs if b.owner_id == p.id)
        if active >= p.max_bombs:
            return False
        # Can't overlap an existing bomb.
        if self.bomb_at(p.x, p.y) is not None:
            return False
        # Can't stand on a soft/hard cell (shouldn't happen, but defensive).
        if self.grid[p.y][p.x] in (HARD, SOFT):
            return False
        self.bombs.append(Bomb(
            x=p.x, y=p.y, owner_id=p.id,
            fuse=DEFAULT_FUSE, power=p.fire_power,
        ))
        return True

    def _advance_bombs(self) -> list[Bomb]:
        """Decrement fuses; return bombs that reach 0 this tick."""
        exploded: list[Bomb] = []
        keep: list[Bomb] = []
        for b in self.bombs:
            b.fuse -= 1
            if b.fuse <= 0:
                exploded.append(b)
            else:
                keep.append(b)
        self.bombs = keep
        return exploded

    def _explode(self, bomb: Bomb, res: TickResult) -> None:
        """Place flames in + pattern; destroy softs; reveal exit/powerups."""
        # Center flame.
        self._place_flame(bomb.x, bomb.y, res)
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            for step in range(1, bomb.power + 1):
                fx, fy = bomb.x + dx * step, bomb.y + dy * step
                if fx < 0 or fx >= self.width or fy < 0 or fy >= self.height:
                    break
                cell = self.grid[fy][fx]
                if cell == HARD:
                    break
                if cell == SOFT:
                    # Destroy soft block, reveal exit or powerup if hidden.
                    if (fx, fy) == self.exit_pos:
                        self.grid[fy][fx] = EXIT
                    else:
                        self.grid[fy][fx] = EMPTY
                    if (fx, fy) in self.hidden_powerups:
                        kind = self.hidden_powerups.pop((fx, fy))
                        # Only spawn a powerup if not on exit.
                        if self.grid[fy][fx] != EXIT:
                            self.powerups.append(Powerup(fx, fy, kind))
                    self._place_flame(fx, fy, res)
                    res.soft_destroyed += 1
                    break
                # EXIT or EMPTY — flame passes through.
                self._place_flame(fx, fy, res)
                # A flame lands on any bomb → that bomb will chain
                # (handled by outer loop via flame_at check).

                # A flame destroys powerups on empty cells.
                pu = self.powerup_at(fx, fy)
                if pu is not None:
                    self.powerups.remove(pu)

    def _place_flame(self, x: int, y: int, res: TickResult) -> None:
        # Replace any existing flame timer at this cell; bump count.
        existing = self.flame_at(x, y)
        if existing is not None:
            existing.ticks = DEFAULT_FLAME_TICKS
            return
        self.flames.append(Flame(x=x, y=y, ticks=DEFAULT_FLAME_TICKS))
        res.flames_new += 1

    # ---- enemy AI ----------------------------------------------------

    def _enemy_step(self, e: Enemy) -> None:
        """Decide and execute one movement step for enemy `e`."""
        if e.ai == AI_DRIFTER:
            self._step_drifter(e)
        elif e.ai == AI_CHASER:
            self._step_chaser(e, ghost=False, fast=False)
        elif e.ai == AI_SMART:
            self._step_chaser(e, ghost=False, fast=False, prefer_open=True)
        elif e.ai == AI_GHOST:
            self._step_chaser(e, ghost=True, fast=False)
        elif e.ai == AI_HUNTER:
            self._step_chaser(e, ghost=True, fast=True)
        else:
            # Unknown AI — drift.
            self._step_drifter(e)

    def _enemy_passable(self, e: Enemy, x: int, y: int,
                        ghost: bool = False) -> bool:
        if not (0 <= x < self.width and 0 <= y < self.height):
            return False
        cell = self.grid[y][x]
        if cell == HARD:
            return False
        if cell == SOFT and not ghost:
            return False
        if self.bomb_at(x, y) is not None:
            return False
        # Don't stack on another living enemy.
        other = self.enemy_at(x, y)
        if other is not None and other is not e:
            return False
        return True

    def _step_drifter(self, e: Enemy) -> None:
        # Try continue in last direction; else random passable dir.
        dirs = [ACT_LEFT, ACT_RIGHT, ACT_UP, ACT_DOWN]
        if e.last_dir in _DIRS:
            dx, dy = _DIRS[e.last_dir]
            if self._enemy_passable(e, e.x + dx, e.y + dy):
                e.x += dx
                e.y += dy
                return
        self._rng.shuffle(dirs)
        for act in dirs:
            dx, dy = _DIRS[act]
            if self._enemy_passable(e, e.x + dx, e.y + dy):
                e.x += dx
                e.y += dy
                e.last_dir = act
                return

    def _step_chaser(self, e: Enemy, ghost: bool = False,
                     fast: bool = False, prefer_open: bool = False) -> None:
        """BFS toward nearest alive player. Fall back to drifter on no path."""
        targets: list[tuple[int, int]] = [
            (p.x, p.y) for p in self.players if p.alive
        ]
        if not targets:
            self._step_drifter(e)
            return
        # BFS.
        start = (e.x, e.y)
        prev: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
        q: deque[tuple[int, int]] = deque([start])
        # Weight softs as impassable (or very expensive) for 'smart'.
        # For a lightweight BFS we'll just allow all passable-to-us cells.
        found: tuple[int, int] | None = None
        while q:
            x, y = q.popleft()
            if (x, y) in targets:
                found = (x, y)
                break
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nx, ny = x + dx, y + dy
                if (nx, ny) in prev:
                    continue
                if not self._enemy_passable(e, nx, ny, ghost=ghost):
                    continue
                # smart: still requires no-soft (ghost=False), but we could
                # de-prioritize flame cells. Skip flame cells entirely.
                if self.flame_at(nx, ny) is not None:
                    continue
                prev[(nx, ny)] = (x, y)
                q.append((nx, ny))
        if found is None:
            self._step_drifter(e)
            return
        # Walk back to first step.
        cur = found
        while prev.get(cur) not in (None, start):
            cur = prev[cur]  # type: ignore[assignment]
        if cur == start:
            return
        nx, ny = cur
        # Track direction for inertia on next drift.
        if nx == e.x - 1:
            e.last_dir = ACT_LEFT
        elif nx == e.x + 1:
            e.last_dir = ACT_RIGHT
        elif ny == e.y - 1:
            e.last_dir = ACT_UP
        elif ny == e.y + 1:
            e.last_dir = ACT_DOWN
        e.x, e.y = nx, ny
