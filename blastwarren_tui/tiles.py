"""Glyph + style tables for rendering the Bomberman board."""

from __future__ import annotations

from rich.style import Style

from . import engine as E

# --- glyphs ---------------------------------------------------------

# Terrain
GLYPH_EMPTY = " "
GLYPH_HARD = "█"
# Soft has a two-glyph pattern so walls don't read as one flat strip.
GLYPH_SOFT_A = "▒"
GLYPH_SOFT_B = "▓"
GLYPH_EXIT = "Ω"

# Entities
GLYPH_P1 = "☻"
GLYPH_P2 = "☺"
# Bomb cycles through fuse-state glyphs for tactile feedback
GLYPH_BOMB_FAR = "●"
GLYPH_BOMB_MID = "◉"
GLYPH_BOMB_NEAR = "◎"
# Flame animation 2-glyph swap
GLYPH_FLAME_A = "✦"
GLYPH_FLAME_B = "✧"

# Powerups
GLYPH_PU_BOMB = "B"
GLYPH_PU_FIRE = "F"
GLYPH_PU_SPEED = "S"

# Enemies
GLYPH_DRIFTER = "o"
GLYPH_CHASER = "ө"
GLYPH_SMART = "ʘ"
GLYPH_GHOST = "Ж"
GLYPH_HUNTER = "☢"

# --- backgrounds ----------------------------------------------------
BG_DEFAULT = "rgb(8,12,8)"
BG_HARD = "rgb(22,22,30)"
BG_SOFT = "rgb(32,22,16)"
BG_EXIT = "rgb(20,30,40)"
BG_FLAME = "rgb(60,18,10)"

# --- styles ---------------------------------------------------------
S_EMPTY = Style.parse(f"on {BG_DEFAULT}")
S_HARD_A = Style.parse(f"rgb(120,120,140) on {BG_HARD}")
S_HARD_B = Style.parse(f"rgb(100,100,120) on {BG_HARD}")
S_SOFT_A = Style.parse(f"rgb(180,120,70) on {BG_SOFT}")
S_SOFT_B = Style.parse(f"rgb(160,100,50) on {BG_SOFT}")
S_EXIT = Style.parse(f"bold rgb(120,230,255) on {BG_EXIT}")

S_P1 = Style.parse(f"bold rgb(120,230,255) on {BG_DEFAULT}")
S_P2 = Style.parse(f"bold rgb(255,200,100) on {BG_DEFAULT}")

S_BOMB_FAR = Style.parse(f"bold rgb(90,90,120) on {BG_DEFAULT}")
S_BOMB_MID = Style.parse(f"bold rgb(230,180,60) on {BG_DEFAULT}")
S_BOMB_NEAR = Style.parse(f"bold rgb(255,90,60) on {BG_DEFAULT}")

S_FLAME_A = Style.parse(f"bold rgb(255,220,80) on {BG_FLAME}")
S_FLAME_B = Style.parse(f"bold rgb(255,140,40) on {BG_FLAME}")

S_PU_BOMB = Style.parse(f"bold rgb(255,120,120) on {BG_DEFAULT}")
S_PU_FIRE = Style.parse(f"bold rgb(255,200,60) on {BG_DEFAULT}")
S_PU_SPEED = Style.parse(f"bold rgb(120,255,180) on {BG_DEFAULT}")

S_DRIFTER = Style.parse(f"bold rgb(200,140,230) on {BG_DEFAULT}")
S_CHASER = Style.parse(f"bold rgb(230,90,90) on {BG_DEFAULT}")
S_SMART = Style.parse(f"bold rgb(230,180,60) on {BG_DEFAULT}")
S_GHOST = Style.parse(f"bold rgb(180,180,230) on {BG_DEFAULT}")
S_HUNTER = Style.parse(f"bold rgb(255,60,60) on {BG_DEFAULT}")


def terrain_glyph(tile: str, x: int, y: int) -> str:
    if tile == E.HARD:
        return GLYPH_HARD
    if tile == E.SOFT:
        return GLYPH_SOFT_A if (x + y) & 1 else GLYPH_SOFT_B
    if tile == E.EXIT:
        return GLYPH_EXIT
    return GLYPH_EMPTY


def terrain_style(tile: str, x: int, y: int) -> Style:
    if tile == E.HARD:
        return S_HARD_A if (x + y) & 1 else S_HARD_B
    if tile == E.SOFT:
        return S_SOFT_A if (x + y) & 1 else S_SOFT_B
    if tile == E.EXIT:
        return S_EXIT
    return S_EMPTY


def bomb_glyph(fuse: int) -> str:
    if fuse <= 8:
        return GLYPH_BOMB_NEAR
    if fuse <= 24:
        return GLYPH_BOMB_MID
    return GLYPH_BOMB_FAR


def bomb_style(fuse: int) -> Style:
    if fuse <= 8:
        return S_BOMB_NEAR
    if fuse <= 24:
        return S_BOMB_MID
    return S_BOMB_FAR


def flame_glyph(frame: int) -> str:
    return GLYPH_FLAME_A if frame & 1 else GLYPH_FLAME_B


def flame_style(frame: int) -> Style:
    return S_FLAME_A if frame & 1 else S_FLAME_B


def powerup_glyph(kind: str) -> str:
    return {E.PU_BOMB: GLYPH_PU_BOMB, E.PU_FIRE: GLYPH_PU_FIRE,
            E.PU_SPEED: GLYPH_PU_SPEED}.get(kind, "?")


def powerup_style(kind: str) -> Style:
    return {E.PU_BOMB: S_PU_BOMB, E.PU_FIRE: S_PU_FIRE,
            E.PU_SPEED: S_PU_SPEED}.get(kind, S_EMPTY)


def enemy_glyph(ai: str) -> str:
    return {
        E.AI_DRIFTER: GLYPH_DRIFTER,
        E.AI_CHASER: GLYPH_CHASER,
        E.AI_SMART: GLYPH_SMART,
        E.AI_GHOST: GLYPH_GHOST,
        E.AI_HUNTER: GLYPH_HUNTER,
    }.get(ai, "x")


def enemy_style(ai: str) -> Style:
    return {
        E.AI_DRIFTER: S_DRIFTER,
        E.AI_CHASER: S_CHASER,
        E.AI_SMART: S_SMART,
        E.AI_GHOST: S_GHOST,
        E.AI_HUNTER: S_HUNTER,
    }.get(ai, S_EMPTY)


def player_glyph(player_id: int) -> str:
    return GLYPH_P1 if player_id == 1 else GLYPH_P2


def player_style(player_id: int, invuln: bool = False) -> Style:
    base = S_P1 if player_id == 1 else S_P2
    if invuln:
        # Dim the player style as a blink effect — use a dim version.
        return Style.parse(f"rgb(120,230,255) on {BG_DEFAULT}") if player_id == 1 \
            else Style.parse(f"rgb(255,200,100) on {BG_DEFAULT}")
    return base
