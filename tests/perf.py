"""Micro-benchmarks for blastwarren-tui hot paths."""

from __future__ import annotations

import time

from blastwarren_tui.engine import Game
from blastwarren_tui.app import BombermanApp


def bench_engine_tick() -> None:
    g = Game.new(seed=0, level_num=1)
    N = 10_000
    t0 = time.perf_counter()
    for _ in range(N):
        g.tick()
    dt = time.perf_counter() - t0
    print(f"engine.tick × {N}: {dt * 1000:.1f}ms  "
          f"({N / dt:.0f} tick/s, {dt / N * 1e6:.1f}us/tick)")


def bench_render_line() -> None:
    import asyncio

    async def go():
        app = BombermanApp(mode="1p", seed=0, level=1)
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            bv = app.board
            N = 5_000
            t0 = time.perf_counter()
            for _ in range(N):
                for y in range(bv.size.height):
                    bv.render_line(y)
            dt = time.perf_counter() - t0
            rows = bv.size.height
            print(f"render_line × {N * rows}: {dt * 1000:.1f}ms  "
                  f"({N * rows / dt:.0f} rows/s)")
    asyncio.run(go())


if __name__ == "__main__":
    bench_engine_tick()
    bench_render_line()
