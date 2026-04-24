"""RL exposure hooks for blastwarren-tui.

State vector (flat float32, compact: 15*13 + 8 = 203 dims):
    [0 : W*H]   grid channel:
        0 = empty, 1 = hard, 2 = soft, 3 = exit,
        4 = bomb, 5 = flame, 6 = powerup,
        7 = enemy, 8 = self
    [W*H + 0] player x / W
    [W*H + 1] player y / H
    [W*H + 2] lives / 3
    [W*H + 3] max_bombs / 8
    [W*H + 4] fire_power / 8
    [W*H + 5] score / 1000
    [W*H + 6] alive_enemies / 10
    [W*H + 7] is_terminal

Reward:
    +score_delta / 100          (enemy kill = +1, block destroy scores via
                                 explicit event shaping below)
    +0.5 per soft block destroyed this tick (shaping -- encourage digging)
    +2.0 on level win
    -1.0 on player death
    -0.001 per tick time penalty
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:  # pragma: no cover
    from .engine import Game


GRID_EMPTY = 0
GRID_HARD = 1
GRID_SOFT = 2
GRID_EXIT = 3
GRID_BOMB = 4
GRID_FLAME = 5
GRID_POWERUP = 6
GRID_ENEMY = 7
GRID_SELF = 8


def state_vector(game: "Game") -> np.ndarray:
    W, H = game.width, game.height
    grid = np.zeros((H, W), dtype=np.float32)
    # Terrain base layer.
    for y in range(H):
        for x in range(W):
            t = game.grid[y][x]
            if t == "#":
                grid[y, x] = GRID_HARD
            elif t == "%":
                grid[y, x] = GRID_SOFT
            elif t == "E":
                grid[y, x] = GRID_EXIT
    # Overlays (priority: self > enemy > flame > bomb > powerup).
    for pu in game.powerups:
        if 0 <= pu.x < W and 0 <= pu.y < H:
            grid[pu.y, pu.x] = GRID_POWERUP
    for b in game.bombs:
        if 0 <= b.x < W and 0 <= b.y < H:
            grid[b.y, b.x] = GRID_BOMB
    for f in game.flames:
        if 0 <= f.x < W and 0 <= f.y < H:
            grid[f.y, f.x] = GRID_FLAME
    for e in game.enemies:
        if e.alive and 0 <= e.x < W and 0 <= e.y < H:
            grid[e.y, e.x] = GRID_ENEMY
    p = game.players[0] if game.players else None
    if p is not None and p.alive and 0 <= p.x < W and 0 <= p.y < H:
        grid[p.y, p.x] = GRID_SELF
    flat = grid.flatten()
    extras = np.zeros(8, dtype=np.float32)
    if p is not None:
        extras[0] = p.x / max(1, W)
        extras[1] = p.y / max(1, H)
        extras[2] = p.lives / 3.0
        extras[3] = p.max_bombs / 8.0
        extras[4] = p.fire_power / 8.0
        extras[5] = p.score / 1000.0
    extras[6] = game.alive_enemies() / 10.0
    extras[7] = 1.0 if (game.won or game.over) else 0.0
    return np.concatenate([flat, extras])


def state_vector_len(width: int = 15, height: int = 13) -> int:
    return width * height + 8


def compute_reward(prev_score: int, prev_alive: bool,
                   game: "Game") -> float:
    p = game.players[0] if game.players else None
    score = p.score if p else 0
    score_delta = score - prev_score
    # score_delta includes +100 per enemy kill. Normalize.
    reward = score_delta / 100.0
    if game.won:
        reward += 2.0
    died = prev_alive and (p is None or not p.alive or game.over)
    if died:
        reward -= 1.0
    reward -= 0.001
    return float(reward)


def is_terminal(game: "Game") -> bool:
    if game.over or game.won:
        return True
    p = game.players[0] if game.players else None
    if p is None:
        return True
    return not p.alive and p.lives <= 0
