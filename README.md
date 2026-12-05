# Yubi Challenge — Problem 1: High-Precision Bond Pricing Engine

A deterministic, vectorised bond pricing engine: term sheets in, clean/dirty price, accrued interest, yield,
duration, convexity and DV01 out — for tens of thousands of bonds per second on one core, verified against a
60-digit `Decimal` oracle and the Excel `PRICE`/`YIELD` documentation examples.

## Run it (one command, well under 3 minutes)

```bash
make run
```

Builds the Docker image (pinned base image and dependencies), prices `data/sample_trades.csv` (50,000 mixed
bonds) and writes `out/sample_results.csv`. Typical run time after the image is built: a few seconds.

No Docker? `make setup && make run-local PY=.venv/bin/python` does the same in a pinned virtualenv.

| Command | What it does |
|---|---|
| `make run` | build container + price the sample portfolio |
| `make test` | full automated suite (63 tests, ~15 s) |
| `make bench` | real benchmarks → `BENCHMARKS.md`, `benchmarks/results/benchmark_results.json` |
| `make sample` | regenerate the seeded sample/stress data |

## Input / output

Input CSV columns: `bond_id, issue, maturity, coupon, freq, daycount, settle, mode, value` (optional: `face,
redemption, eom, bdc`). Dates are ISO `YYYY-MM-DD`; `coupon` and yields are decimals (`0.0575` = 5.75 %).

* `mode=yield`: `value` is a yield-to-maturity → the engine returns the price.
* `mode=price`: `value` is a clean price → the engine solves the yield.
* Day counts: `30/360US, 30E/360, ACT/360, ACT/365F, ACT/ACT-ISDA, ACT/ACT-ICMA`. Frequencies 1, 2, 3, 4, 6, 12.

Output columns: `bond_id, status, clean, dirty, accrued, ytm, mod_duration, macaulay_duration, convexity, dv01,
error`. A bad row yields `status=error` with a reason (and `no_solution` for prices no yield can reach); it never
aborts the batch or changes any other row. Output is byte-identical across runs.

`data/excel_examples.csv` holds the two Microsoft-documented examples (`PRICE → 94.63436162`,
`YIELD → 6.5 %`) plus par, zero-coupon, last-period and month-end cases.

## Layout

```
src/yubi_bond/   daycount, calendars, schedule, bond, cashflows, kernel, engine, curve, demand, reference, io, cli
tests/           63 tests: unit, edge case, invariant, differential and oracle-parity
benchmarks/      run_benchmarks.py (+ results/)
data/            sample_trades.csv, stress_adversarial.csv (with ~1% corrupt rows), excel_examples.csv
docs/            ARCHITECTURE.md, DEFENCE_GUIDE.md, AI_FLAW_NOTES.md, CHECKLIST.md
```

## Execution flow

`io` (parse, validate) → `cashflows.build_plan` (all date logic, once per bond) → `kernel` (flat arrays, numpy:
price, risk, safeguarded-Newton yield solve) → `engine` (merge results, isolate bad rows) → CSV.
See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the maths, data-structure choices and known limits.

## What the tests prove

* **Exact parity:** Excel doc examples; price within ~2.5e-14 relative of a 60-digit oracle on 3000 random bonds (see `BENCHMARKS.md`).
* **Invariants:** price strictly decreasing in yield; `clean + accrued = dirty`; `0 ≤ accrued ≤ coupon`; par at
  coupon on coupon dates (fixed-coupon conventions); convexity > 0; duration ≤ maturity; zero-coupon Macaulay
  duration equals time to maturity; analytic duration/convexity/DV01 match 60-digit finite differences.
* **Determinism & isolation:** bitwise-identical repeat runs; a bond's result is identical alone, in a batch,
  or shuffled; corrupt rows never affect good rows.
* **Differential:** the optimised schedule/plan path equals the simple reference path on thousands of random
  bonds, including month-end, leap-day and stub cases.

## Scaling beyond 10×

Measured (`BENCHMARKS.md`, pricing step only, CSV I/O excluded): date/schedule logic is 60-88 % of the time
(88 % at 10k bonds, 60 % at 250k), the numeric kernel 10-19 %; throughput is 24-30k bonds/s from 10k to 250k
bonds. Peak memory of a full CLI run on 100k bonds (2.0M cash flows) was 570 MB RSS, about 280 bytes per cash
flow. Extrapolating linearly (not measured) 10× = 1M bonds ≈ 40 s and ≈ 5.7 GB on one process, so memory is
the first wall. Remediation: shard by bond across processes (each bond's
result is a pure function of its own terms, so results are shard-independent: tested), stream CSV in chunks,
then move schedule generation to vectorised integer-day arithmetic or a compiled extension; the numpy kernel
stays unchanged.
