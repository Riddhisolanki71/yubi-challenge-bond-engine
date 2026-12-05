"""Reproducible benchmarks. Every figure printed/written comes from a real run on this machine.

    make bench                 # full run (about 2-3 minutes)
    python benchmarks/run_benchmarks.py --quick

Writes benchmarks/results/benchmark_results.json and BENCHMARKS.md.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import random
import resource
import statistics
import sys
import tempfile
import time
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import numpy as np  # noqa: E402

from yubi_bond import cashflows, engine, generate, io, kernel, reference  # noqa: E402
from yubi_bond.engine import Trade  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results")


def cpu_model() -> str:
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "unknown"


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(math.ceil(q / 100 * len(xs))) - 1)]


def timed(fn, repeats):
    runs = []
    for _ in range(repeats):
        t = time.perf_counter()
        fn()
        runs.append(time.perf_counter() - t)
    return runs


def summarise(runs):
    return {"median_s": statistics.median(runs), "min_s": min(runs), "max_s": max(runs), "runs": len(runs)}


# ---------------------------------------------------------------- accuracy
def bench_accuracy(n_price: int, n_yield: int) -> dict:
    sys.path.insert(0, os.path.join(HERE, "..", "tests"))
    from helpers import random_case

    rng = random.Random(2026)
    worst_rel, rel_sum = 0.0, 0.0
    for i in range(n_price):
        t, s = random_case(rng, i)
        y = rng.uniform(-0.01, 0.25)
        r = engine.price_trades([Trade(t, s, "yield", y)])[0]
        oracle = reference.clean_from_yield(cashflows.build_plan(t, s), y)
        rel = float(abs(Decimal(r["clean"]) - oracle) / abs(oracle))
        worst_rel, rel_sum = max(worst_rel, rel), rel_sum + rel
    worst_y = 0.0
    for i in range(n_yield):
        t, s = random_case(rng, 10_000 + i)
        y = rng.uniform(0.0, 0.2)
        clean = engine.price_trades([Trade(t, s, "yield", y)])[0]["clean"]
        r = engine.price_trades([Trade(t, s, "price", clean)])[0]
        oracle = reference.yield_from_clean(cashflows.build_plan(t, s), clean)
        worst_y = max(worst_y, float(abs(Decimal(r["ytm"]) - oracle)))
    return {"price_cases": n_price, "max_rel_price_error_vs_decimal60": worst_rel,
            "mean_rel_price_error": rel_sum / n_price, "yield_cases": n_yield,
            "max_abs_yield_error_vs_decimal60": worst_y}


# ---------------------------------------------------------------- throughput
def bench_throughput(sizes, repeats) -> list:
    results = []
    for n in sizes:
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "t.csv")
            generate.generate(path, n, seed=n)
            items = io.read_trades(path)
        rep = repeats if n <= 100_000 else max(2, repeats - 2)
        plans_runs, batch_runs, solve_runs, e2e_runs = [], [], [], []
        for _ in range(rep):
            cashflows._grid.cache_clear()  # cold grid cache: conservative
            t0 = time.perf_counter()
            plans = [cashflows.build_plan(i.terms, i.settle) for i in items]
            t1 = time.perf_counter()
            b = kernel.Batch.from_plans(plans)
            t2 = time.perf_counter()
            dirty = kernel.dirty_from_yield(b, np.full(b.n, 0.06))
            kernel.yield_from_dirty(b, dirty)
            kernel.risk_from_yield(b, np.full(b.n, 0.06))
            t3 = time.perf_counter()
            plans_runs.append(t1 - t0), batch_runs.append(t2 - t1), solve_runs.append(t3 - t2)
            cashflows._grid.cache_clear()
            t = time.perf_counter()
            engine.price_trades(items)
            e2e_runs.append(time.perf_counter() - t)
        flows = int(b.cf.size)
        med = statistics.median(e2e_runs)
        results.append({
            "bonds": n, "cashflows": flows, "avg_cashflows_per_bond": flows / n,
            "schedule_build": summarise(plans_runs), "batch_assembly": summarise(batch_runs),
            "price_solve_risk": summarise(solve_runs), "end_to_end_price_trades": summarise(e2e_runs),
            "end_to_end_bonds_per_sec_median": n / med,
            "peak_rss_mb_so_far": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
        })
        print(f"  n={n:>7,}: e2e median {med:6.2f}s  ({n / med:>9,.0f} bonds/s) "
              f"| schedules {statistics.median(plans_runs):.2f}s | numeric {statistics.median(solve_runs):.2f}s")
    return results


# ---------------------------------------------------------------- latency
def bench_latency(n_bonds: int, n_calls: int) -> dict:
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "t.csv")
        generate.generate(path, n_calls, seed=77)
        items = [i for i in io.read_trades(path) if not isinstance(i, Exception)]
    single = []
    for it in items:
        t = time.perf_counter()
        engine.price_trades([it])
        single.append((time.perf_counter() - t) * 1e6)
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "t.csv")
        generate.generate(path, n_bonds, seed=78)
        its = [i for i in io.read_trades(path) if not isinstance(i, Exception)]
    plans = [cashflows.build_plan(i.terms, i.settle) for i in its]
    b = kernel.Batch.from_plans(plans)
    y = np.full(b.n, 0.05)
    kern = [x * 1e3 for x in timed(lambda: kernel.dirty_from_yield(b, y), 30)]
    return {
        "single_trade_end_to_end_us": {"calls": len(single), "p50": pct(single, 50), "p95": pct(single, 95),
                                       "p99": pct(single, 99), "max": max(single)},
        "kernel_price_pass_ms": {"bonds": b.n, "cashflows": int(b.cf.size), "p50": pct(kern, 50),
                                 "p95": pct(kern, 95), "p99": pct(kern, 99),
                                 "bonds_per_sec_p50": b.n / (pct(kern, 50) / 1e3)},
    }


# ---------------------------------------------------------------- baseline
def _scalar_price(cf, expo, scale, y):
    p = d1 = 0.0
    for c, e, s in zip(cf, expo, scale):
        base = 1.0 + s * y
        t = c * base ** (-e)
        p += t
        d1 += -e * s * t / base
    return p, d1


def _scalar_yield(cf, expo, scale, target):
    lo, hi, y = kernel.Y_LO, kernel.Y_HI, 0.05
    for _ in range(200):
        p, d1 = _scalar_price(cf, expo, scale, y)
        err = p - target
        if abs(err) <= 1e-13 * target or hi - lo < 1e-16:
            return y
        if err > 0:
            lo = max(lo, y)
        else:
            hi = min(hi, y)
        y_new = y - err / d1 if d1 else float("nan")
        y = y_new if lo < y_new < hi else 0.5 * (lo + hi)
    return y


def bench_baseline(n: int) -> dict:
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "t.csv")
        generate.generate(path, n, seed=91)
        items = [i for i in io.read_trades(path) if not isinstance(i, Exception)]
    plans = [cashflows.build_plan(i.terms, i.settle) for i in items]
    b = kernel.Batch.from_plans(plans)
    target = kernel.dirty_from_yield(b, np.random.default_rng(5).uniform(0.02, 0.12, b.n))
    per = []
    for k in range(b.n):
        s = b.offsets[k]
        e = b.offsets[k + 1] if k + 1 < b.n else b.cf.size
        per.append((b.cf[s:e].tolist(), b.expo[s:e].tolist(), b.scale[s:e].tolist()))
    tl = time.perf_counter()
    ys_loop = [_scalar_yield(c, ex, sc, float(t)) for (c, ex, sc), t in zip(per, target)]
    t_loop = time.perf_counter() - tl
    tv = time.perf_counter()
    ys_vec, ok = kernel.yield_from_dirty(b, target)
    t_vec = time.perf_counter() - tv
    agree = float(np.nanmax(np.abs(np.array(ys_loop) - ys_vec)[ok]))
    return {"bonds": b.n, "python_loop_solve_s": t_loop, "vectorised_solve_s": t_vec,
            "speedup_x": t_loop / t_vec, "max_abs_yield_difference_between_implementations": agree}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    sizes = [5_000, 20_000] if a.quick else [10_000, 100_000, 250_000]
    reps = 3 if a.quick else 5
    env = {
        "cpu": cpu_model(), "logical_cores": os.cpu_count(), "python": platform.python_version(),
        "numpy": np.__version__, "os": platform.platform(), "threads_used": 1,
        "date_run": date.today().isoformat(), "mode": "quick" if a.quick else "full",
        "data": "synthetic seeded portfolios from yubi_bond.generate (mixed daycounts, freqs 1-12, "
                "coupons 0-14%, maturities 1-30y, ~50% price->yield / 50% yield->price)",
    }
    print("accuracy vs 60-digit Decimal oracle ...")
    acc = bench_accuracy(300 if a.quick else 3000, 15 if a.quick else 60)
    print(f"  max rel price error {acc['max_rel_price_error_vs_decimal60']:.2e}; "
          f"max abs yield error {acc['max_abs_yield_error_vs_decimal60']:.2e}")
    print("throughput ...")
    thr = bench_throughput(sizes, reps)
    print("latency ...")
    lat = bench_latency(20_000 if a.quick else 100_000, 1000 if a.quick else 5000)
    print(f"  single trade p50/p95/p99 = {lat['single_trade_end_to_end_us']['p50']:.0f}/"
          f"{lat['single_trade_end_to_end_us']['p95']:.0f}/{lat['single_trade_end_to_end_us']['p99']:.0f} us")
    print("baseline (pure-python scalar solver, same algorithm) ...")
    base = bench_baseline(3000 if a.quick else 20_000)
    print(f"  speedup {base['speedup_x']:.1f}x")
    res = {"environment": env, "accuracy": acc, "throughput": thr, "latency": lat, "baseline": base}
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "benchmark_results.json"), "w") as fh:
        json.dump(res, fh, indent=2)
    write_markdown(res)
    print("wrote benchmarks/results/benchmark_results.json and BENCHMARKS.md")


def write_markdown(r: dict) -> None:
    e, a, lat, b = r["environment"], r["accuracy"], r["latency"], r["baseline"]
    L = ["# Benchmark results (generated by `benchmarks/run_benchmarks.py`; not hand-edited)", "",
         f"Run mode: **{e['mode']}** on {e['date_run']} | CPU: {e['cpu']} ({e['logical_cores']} logical cores, "
         f"single-threaded) | Python {e['python']} | numpy {e['numpy']} | {e['os']}", "",
         f"Data: {e['data']}.", "", "## Accuracy vs 60-digit Decimal oracle", "",
         f"- price from yield: {a['price_cases']} random bonds, max relative error **{a['max_rel_price_error_vs_decimal60']:.2e}**, "
         f"mean {a['mean_rel_price_error']:.2e}",
         f"- yield from price: {a['yield_cases']} random bonds, max absolute yield error **{a['max_abs_yield_error_vs_decimal60']:.2e}**", "",
         "## Throughput (median of repeated runs; cold schedule cache)", "",
         "| bonds | cash flows | schedules s | numeric s (price+solve+risk) | end-to-end s | bonds/s | min-max e2e s |",
         "|---:|---:|---:|---:|---:|---:|---|"]
    for t in r["throughput"]:
        L.append(f"| {t['bonds']:,} | {t['cashflows']:,} | {t['schedule_build']['median_s']:.2f} | "
                 f"{t['price_solve_risk']['median_s']:.2f} | {t['end_to_end_price_trades']['median_s']:.2f} | "
                 f"{t['end_to_end_bonds_per_sec_median']:,.0f} | {t['end_to_end_price_trades']['min_s']:.2f}-"
                 f"{t['end_to_end_price_trades']['max_s']:.2f} ({t['end_to_end_price_trades']['runs']} runs) |")
    s, k = lat["single_trade_end_to_end_us"], lat["kernel_price_pass_ms"]
    L += ["", "## Latency", "",
          f"- single-trade end-to-end (`price_trades([trade])`, {s['calls']} calls): p50 **{s['p50']:.0f} us**, "
          f"p95 {s['p95']:.0f} us, p99 {s['p99']:.0f} us, max {s['max']:.0f} us",
          f"- vectorised kernel price pass over {k['bonds']:,} bonds / {k['cashflows']:,} cash flows: p50 **{k['p50']:.1f} ms**, "
          f"p95 {k['p95']:.1f} ms, p99 {k['p99']:.1f} ms ({k['bonds_per_sec_p50']:,.0f} bonds/s)", "",
          "## Baseline: vectorised solver vs pure-Python scalar solver (same safeguarded-Newton algorithm)", "",
          f"- {b['bonds']:,} bonds: Python loop {b['python_loop_solve_s']:.2f}s vs vectorised {b['vectorised_solve_s']:.2f}s "
          f"= **{b['speedup_x']:.1f}x**; max |yield difference| between implementations "
          f"{b['max_abs_yield_difference_between_implementations']:.1e}", ""]
    with open(os.path.join(HERE, "..", "BENCHMARKS.md"), "w") as fh:
        fh.write("\n".join(L))


if __name__ == "__main__":
    main()
