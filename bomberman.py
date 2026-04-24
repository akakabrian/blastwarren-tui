#!/usr/bin/env python3
"""Bomberman TUI entry point."""

from __future__ import annotations

import argparse

from blastwarren_tui.app import run


def main() -> None:
    p = argparse.ArgumentParser(description="Terminal Bomberman")
    p.add_argument("--mode", choices=("1p", "2p"), default="1p",
                   help="single player or hotseat 2P")
    p.add_argument("--seed", type=int, default=0,
                   help="RNG seed for level generation")
    p.add_argument("--level", type=int, default=1,
                   help="starting level")
    args = p.parse_args()
    run(mode=args.mode, seed=args.seed, level=args.level)


if __name__ == "__main__":
    main()
