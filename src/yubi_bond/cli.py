"""Command-line interface:  python -m yubi_bond <command>"""

from __future__ import annotations

import argparse
import sys
import time

from . import engine, generate, io
from .bond import TermSheetError


def _price(args: argparse.Namespace) -> int:
    t0 = time.perf_counter()
    try:
        items = io.read_trades(args.input)
    except (OSError, TermSheetError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    t1 = time.perf_counter()
    rows = engine.price_trades(items)
    t2 = time.perf_counter()
    io.write_results(args.output, rows)
    t3 = time.perf_counter()
    ok = sum(r["status"] == "ok" for r in rows)
    print(f"priced {ok}/{len(rows)} rows ok ({len(rows) - ok} rejected with per-row errors)")
    print(f"read+parse {t1 - t0:.2f}s | price (schedules+kernel+solve) {t2 - t1:.2f}s | write {t3 - t2:.2f}s | "
          f"total {t3 - t0:.2f}s | {len(rows) / (t3 - t0):,.0f} bonds/s end-to-end")
    print(f"results written to {args.output}")
    return 0


def _generate(args: argparse.Namespace) -> int:
    generate.generate(args.output, args.n, args.seed, args.adversarial)
    print(f"wrote {args.n} synthetic trades to {args.output}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="yubi_bond", description="High-precision bond pricing engine")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("price", help="price/solve a CSV of trades")
    p.add_argument("--input", required=True)
    p.add_argument("--output", required=True)
    p.set_defaults(fn=_price)
    g = sub.add_parser("generate", help="generate a seeded synthetic portfolio")
    g.add_argument("--output", required=True)
    g.add_argument("--n", type=int, default=1000)
    g.add_argument("--seed", type=int, default=7)
    g.add_argument("--adversarial", action="store_true")
    g.set_defaults(fn=_generate)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
