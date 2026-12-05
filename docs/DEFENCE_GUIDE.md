# Technical defence guide

Read this the night before. Everything below is grounded in the code and the measured results in
`BENCHMARKS.md`. If you cannot explain a line of it, open the file and trace it; do not memorise.

## 60-second pitch

"I built a deterministic bond pricer. All date logic runs once per bond and is reduced to a plain cash-flow
plan; a numpy kernel prices and solves yields for the whole book from flat arrays. I trust it because a
60-digit Decimal oracle, the Excel documentation examples, financial invariants, a bit-for-bit differential
test and a determinism test all agree with it. Measured: about 27-30k bonds per second end to end on one core,
2.5e-14 relative price error, and I know the bottleneck is date logic, not arithmetic."

## Walk-through map (open these files in this order)

1. `cashflows.py::build_plan` — settlement → plan (`w`, accrued, cash flows). The heart of the domain logic.
2. `kernel.py` — `Batch.from_plans` (CSR layout), `_eval` (price + two derivatives in one pass), `yield_from_dirty`.
3. `engine.py::price_trades` — merges results, isolates bad rows.
4. `tests/test_pricing_invariants.py` — oracle parity, invariants, differential test, determinism.
5. `schedule.py` — backward-from-maturity grid, `add_months` (no day-of-month drift).

## Questions you must be able to answer

**Why discount with `(1+y/f)^-(w+k)`?** Street convention: `w` is the fraction of a period to the next coupon,
so the first cash flow is discounted `w` periods, each later one a whole period more. Same as Excel
PRICE/YIELD; my price for the documented example is 94.63436162.

**Why does the last period use simple interest?** With one cash flow left the market quotes simple-interest
yield (`P = CF/(1 + w·y/f)`). Compound discounting with fractional `w < 1` would give a different yield.
In code the same formula is reused with exponent 1 and scale `w/f`.

**What is clean vs dirty, and why does accrued never exceed the coupon?** Dirty = PV of all remaining cash flows;
clean = dirty − accrued. I measure accrued days against the *current period's own length* in the same
convention, so `A ≤ L` and accrued ≤ coupon holds by construction. (A property test found that my first version
broke this for ACT/360.)

**Why did you deviate from Excel for ACT/360 and ACT/365F?** Excel pays a fixed `rate/f` coupon but accrues on
actual days, so accrued can exceed the coupon actually paid. I pay `rate · days / basis` (what an ACT/360 term
sheet really pays). Consequence: those bonds are not exactly par at `y = rate`; the par test is restricted to
fixed-coupon conventions and says why.

**How does the yield solver work, and can it fail to converge?** Price is strictly decreasing and convex in `y`.
I keep a bracket `[-90%, 500%]`, take Newton steps, and replace any step that leaves the bracket with a
bisection step. If the target is outside `[P(500%), P(-90%)]` I report `no_solution` immediately. Convergence
test is `|P - target| ≤ 1e-13 · target`. Measured max yield error vs the oracle: 9.4e-14.

**How do you know the numbers are right?** Four independent anchors: (1) Excel documentation examples,
(2) 60-digit Decimal oracle, 3000 random bonds, max relative error 2.5e-14, (3) invariants, (4) analytic duration
and convexity vs 60-digit finite differences. Say honestly: the oracle shares the *cash-flow plan* with the
engine, so schedule/day-count bugs are guarded by the Excel examples and the differential test against the
reference plan builder, not by the oracle.

**Where is the time going, and what would you do at 10×?** Measured (pricing step, CSV I/O excluded): schedule/date
logic is 60-88% of the time; numeric kernel is 10-19%. Peak RSS was 570 MB for 100k bonds (~280 bytes per cash
flow), so 10× (1M bonds) is about 5.7 GB and ~40 s: memory is the first wall (extrapolated, not measured). Fix: shard by bond across processes (results are
independent per bond; tested), stream input in chunks, then vectorise or compile schedule generation.

**Why float64, not Decimal?** Throughput. Measured error is 2.5e-14 relative, far below any quoted price
precision. The Decimal oracle exists to prove that, not to run in production.

**What is price elasticity of demand in your design?** `demand.py`: constant-elasticity fit `Q = Q0·P^-e` by
log-log OLS; an order-book demand curve with clearing price for an issue size and midpoint arc elasticity;
and price/yield elasticity `-ModDur·y`. Be upfront: it is a standalone module, tested, but not called by the
batch CLI.

**Is it deterministic? How do you know?** No randomness; reductions are per-bond `np.add.reduceat` segments, so a
bond's floats do not depend on its neighbours. Tests: repeat run equality, alone-vs-batch-vs-shuffled equality,
byte-identical CSV from the CLI.

## Modified-constraint drills (practise these live)

* **Add a day count (e.g. ACT/365.25):** one branch in `daycount.year_fraction`, `_conv_days`, and `E`/`DSC`
  rules in `build_plan` (+ the reference path); add it to `ALL_DC` and the invariant tests pick it up.
* **Continuous compounding / different yield convention:** only `kernel._eval` changes (`base`, `df`); the plan
  is untouched. Update the oracle's `dirty_from_yield` and the finite-difference test follows.
* **Shift payments for holidays:** `Period.pay_date` already exists; feed `pay_date` rather than `acc_end`
  into the cash-flow timing. Pricing today accrues on unadjusted dates by design.
* **Long first stub / odd last coupon:** extend `_Grid`/`live_periods`; the stub pro-rata code in `build_plan`
  is the place; the differential test must be extended to cover it.
* **Parallelism:** `price_trades` over chunks with `multiprocessing`; no shared state besides the lru-cached
  grid, which is a pure cache.

## Weak spots to own before they find them

* Docker image was not built in the authoring sandbox (no Docker daemon). The same pinned dependency set was
  installed into a clean virtualenv, and tests and the sample run passed there. Run `make run` yourself first.
* Excel parity is shown for two documented 30/360 examples only; other conventions are anchored by invariants
  and the oracle, not by an external reference.
* Elasticity module is not integrated in the CLI. No floaters, callables, long stubs, ex-coupon periods.
* Benchmarks are on synthetic data on a 2-core sandbox machine; absolute numbers will differ on theirs.
