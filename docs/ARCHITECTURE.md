# Architecture

```
CSV trades ──► io.read_trades ──► Trade | RowError          (parse + validate; bad rows never abort a batch)
                                   │
                                   ▼
                     cashflows.build_plan                   (ALL date logic, once per bond)
                       ├─ _Grid cache: backward coupon grid per (maturity, freq, eom)
                       ├─ daycount.*   30/360US, 30E/360, ACT/360, ACT/365F, ACT/ACT ISDA & ICMA
                       └─ CashflowPlan: w, accrued, cash flows, coupon dates, simple-interest flag
                                   │
                                   ▼
                     kernel.Batch.from_plans                (CSR layout: one array entry per cash flow)
                       ├─ dirty_from_yield   O(M) numpy
                       ├─ risk_from_yield    price, modified & Macaulay duration, convexity, DV01
                       └─ yield_from_dirty   safeguarded Newton (bracketed, falls back to bisection)
                                   │
                                   ▼
                     engine.price_trades ──► result rows ──► io.write_results
```

Side modules: `schedule` (full + live schedule generation, month-end anchoring), `calendars` (business-day
conventions), `curve` (zero curve, curve pricing, z-spread), `demand` (price elasticity of demand),
`reference` (60-digit Decimal oracle used only for verification).

## Mathematical formulation

Street (Excel `PRICE`/`YIELD`) convention, per 100 face, for `N` remaining cash flows `CF_k`:

    P_dirty(y) = Σ_{k=0}^{N-1} CF_k · (1 + y/f)^-(w + k)          w = DSC / E
    accrued    = coupon_now · A / L                               clean = dirty − accrued
    N = 1 (final period): simple interest,  P_dirty = CF / (1 + w·y/f)

* `A` accrued days, `E` reference period length, `DSC` days to next coupon. 30/360 bases use `DSC = E − A`
  (as Excel does); ACT bases use actual days.
* `L` is the length of the *current* accrual period in the same convention, so `0 ≤ accrued ≤ coupon_now` for
  every convention by construction.
* ACT/360 and ACT/365F pay `rate · days / basis` per period (the actual term-sheet amount). This deliberately
  differs from Excel, whose fixed `rate/f` coupon with actual-day accrual can accrue more than the coupon.
* A short first period (issue date off the regular grid) pays pro-rata to its full reference period.
* Derivatives are analytic: `dP/dy = Σ −e_k·c·t_k/b_k`, `d²P/dy² = Σ e_k(e_k+1)·c²·t_k/b_k²`
  (`t_k` discounted cash flow, `b_k = 1 + c·y`), so duration, convexity and DV01 cost one extra pass.
* The simple-interest last period is folded into the same code path with `e = 1`, `c = w/f`.

## Why these data structures / algorithms

* **CSR flattening + `np.add.reduceat`:** pricing 100k bonds (2M cash flows) is a few O(M) array passes;
  no Python loop per bond in the numeric core. The measured bottleneck is *date logic*, not arithmetic, so
  that is where the optimisation effort went (shared grid cache, bisect, no per-period objects: measured 2.9× faster than the Period-based reference builder, 20k plans, cold caches).
* **Safeguarded Newton:** price is strictly monotone decreasing and convex in `y`, so a bracket `[−90%, 500%]`
  is always valid; Newton gives quadratic convergence, and any step leaving the bracket is replaced by a
  bisection step, so convergence is guaranteed whenever a root exists and unreachable prices are reported
  (`no_solution`) rather than looping forever. Converged bonds are compacted out of the active set.
* **Plan / kernel split:** dates are resolved once and the kernel sees only floats. The slow, simple
  `build_plan_reference` stays in the repo and a test requires bit-for-bit equality with the fast path.

## Price elasticity of demand (`demand.py`)

Interpreted as how investor demand responds to price, from market data:
1. `fit_constant_elasticity`: log-log OLS, `Q = Q0·P^-e` → elasticity `e`, R², demand at a price, and the price
   that clears a given size.
2. `OrderBook`: empirical uniform-price-auction demand curve from limit orders: `clearing_price(size)` and
   midpoint `arc_elasticity(p1, p2)` from the actual step curve.
3. `price_yield_elasticity = −ModDur · y` links the bond's own rate sensitivity to demand shifts.

This is a standalone analytic module; the CLI batch pricer does not call it. That is a stated scope limit.

## Known limits (honest list)

* Business-day adjustment affects *payment dates* only (`Period.pay_date`); pricing accrues on unadjusted
  dates (standard unadjusted-accrual practice) and does not shift cash-flow timing for weekends/holidays.
* Long first stubs, odd last coupons, ex-dividend periods, floating-rate and callable/putable bonds are
  not implemented. Yields are annual-nominal compounded `f` times a year; no continuous/other compounding.
* Single process, single thread (see README for the 10× plan).
