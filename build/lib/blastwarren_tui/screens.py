"""Modal screens: Help, Pause, GameOver, Won, LevelSelect."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Static

if TYPE_CHECKING:
    from .app import BombermanApp


class HelpScreen(ModalScreen):
    BINDINGS = [
        Binding("escape", "app.pop_screen", "close"),
        Binding("question_mark", "app.pop_screen", "close"),
        Binding("q", "app.pop_screen", "close"),
    ]

    def compose(self) -> ComposeResult:
        t = Text()
        t.append("Bomberman TUI — Controls\n\n", style="bold rgb(255,220,80)")
        rows = [
            ("Move",                "←→↑↓  /  hjkl"),
            ("Drop bomb",           "space"),
            ("Move P2 (hotseat)",   "WASD"),
            ("Bomb P2",             "enter"),
            ("Pause",               "p"),
            ("Reset level",         "r"),
            ("Next / prev level",   "n  /  P"),
            ("Help",                "?"),
            ("Quit",                "q"),
        ]
        for desc, keys in rows:
            t.append(f"  {desc:<22}", style="rgb(200,200,220)")
            t.append(f"{keys}\n", style="bold rgb(255,255,255)")
        t.append("\nGlyphs\n", style="bold rgb(180,200,240)")
        t.append("  ☻ player 1   ☺ player 2\n", style="rgb(220,220,235)")
        t.append("  █ hard wall  ▒ soft block  Ω exit\n",
                 style="rgb(220,220,235)")
        t.append("  ● bomb       ✦ flame\n", style="rgb(220,220,235)")
        t.append("  B +bomb  F +fire  S +speed\n", style="rgb(220,220,235)")
        t.append("  o ө ʘ Ж ☢  enemies (drifter→hunter)\n",
                 style="rgb(220,220,235)")
        t.append("\nClear all enemies, then step on the exit Ω.\n",
                 style="rgb(200,200,220)")
        t.append("Bombs chain-detonate other bombs. Flames block line-of-fire.\n",
                 style="rgb(200,200,220)")
        t.append("\nesc / ? to close", style="rgb(150,150,170)")
        yield Vertical(Static(t), id="help-panel")


class PauseScreen(ModalScreen):
    BINDINGS = [
        Binding("escape", "app.pop_screen", "resume"),
        Binding("p", "app.pop_screen", "resume"),
        Binding("q", "quit", "quit"),
    ]

    def compose(self) -> ComposeResult:
        t = Text()
        t.append("⏸  PAUSED\n\n", style="bold rgb(255,220,80)")
        t.append("p / esc  resume\n", style="rgb(200,200,220)")
        t.append("q        quit\n", style="rgb(200,200,220)")
        yield Vertical(Static(t), id="pause-panel")

    def action_quit(self) -> None:
        self.app.exit()


class GameOverScreen(ModalScreen):
    BINDINGS = [
        Binding("r", "retry", "retry"),
        Binding("escape", "close", "close"),
        Binding("q", "quit", "quit"),
    ]

    def __init__(self, score: int, level: int) -> None:
        super().__init__()
        self.score = score
        self.level = level

    def compose(self) -> ComposeResult:
        t = Text()
        t.append("✗ GAME OVER ✗\n\n", style="bold rgb(255,120,120)")
        t.append(f"Level {self.level}   Score {self.score}\n\n",
                 style="rgb(230,230,240)")
        t.append("r retry · esc close · q quit",
                 style="rgb(180,200,240)")
        yield Vertical(Static(t), id="over-panel")

    def _bm_app(self) -> "BombermanApp":
        from .app import BombermanApp
        return cast(BombermanApp, self.app)

    def action_retry(self) -> None:
        a = self._bm_app()
        a.pop_screen()
        a.action_new_game()

    def action_close(self) -> None:
        self.app.pop_screen()

    def action_quit(self) -> None:
        self.app.exit()


class WonScreen(ModalScreen):
    BINDINGS = [
        Binding("n", "next", "next"),
        Binding("r", "retry", "retry"),
        Binding("escape", "close", "close"),
    ]

    def __init__(self, level: int, score: int, ticks: int) -> None:
        super().__init__()
        self.level = level
        self.score = score
        self.ticks = ticks

    def compose(self) -> ComposeResult:
        t = Text()
        t.append("★ LEVEL CLEAR ★\n\n", style="bold rgb(120,230,120)")
        t.append(f"Level {self.level}   {self.ticks} ticks   "
                 f"score {self.score}\n\n",
                 style="bold rgb(230,230,240)")
        t.append("n next · r retry · esc close",
                 style="rgb(180,200,240)")
        yield Vertical(Static(t), id="won-panel")

    def _bm_app(self) -> "BombermanApp":
        from .app import BombermanApp
        return cast(BombermanApp, self.app)

    def action_next(self) -> None:
        a = self._bm_app()
        a.pop_screen()
        a.action_next_level()

    def action_retry(self) -> None:
        a = self._bm_app()
        a.pop_screen()
        a.action_reset()

    def action_close(self) -> None:
        self.app.pop_screen()
