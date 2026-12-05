# Problem 1 – High-Precision Bond Pricing Engine

**Candidate Name:** [FULL NAME – candidate to fill]
**Institution & Roll Identifier:** [COLLEGE NAME | ROLL NUMBER – candidate to fill]
**GitHub Repository Link:** [URL – candidate to fill]
**Target Commit Hash:** [SHA – candidate to fill after final commit]

## 1. Problem Definition
Price bonds deterministically and at high throughput from term sheets: coupon schedules, day counts, accrued interest, price⇄yield, risk (duration, convexity, DV01) and price elasticity of demand, with reproducible, defensible results.

## 2. Solution Approach with usecase
User flow: (1) provide a CSV of trades (terms, settlement, a yield or clean price); (2) run `make run`; (3) receive one row per trade: clean/dirty price, accrued, YTM, modified/Macaulay duration, convexity, DV01, or a precise error.
Trade-offs: a slow 60-digit `Decimal` oracle verifies the fast float64 numpy engine; float64 was chosen for throughput (measured error 2.5e-14 relative). Bad rows return errors and never abort the batch.

## 3. User Interface Design
CLI with CSV in/out; output is byte-identical across runs.

## 4. System Architecture & Technical Approach
Street convention: `P = Σ CF_k (1+y/f)^-(w+k)`, `w = DSC/E`, `clean = dirty − accrued`, simple interest in the final period (matches the Excel PRICE/YIELD documentation examples). Day counts: 30/360 US, 30E/360, ACT/360, ACT/365F, ACT/ACT ISDA and ICMA. Schedules are built backward from maturity, so month-end and leap-day dates never drift; short first stubs pay pro-rata.
Pipeline: parse → `build_plan` (all date logic, once per bond, shared per-(maturity, frequency, EOM) grid cache, bisect) → CSR-flattened arrays with `np.add.reduceat` → safeguarded Newton yield solver (bracketed, bisection fallback, analytic derivatives). Price elasticity of demand: log-log constant-elasticity fit, order-book clearing price and arc elasticity, price/yield elasticity (standalone module, not in the batch CLI).

## 5. Invariants, Concurrency & Edge Conditions
Tested (63 tests): price strictly decreasing in yield; clean + accrued = dirty; 0 ≤ accrued ≤ current coupon; par at coupon on coupon dates; zero-coupon Macaulay duration equals maturity; analytic risk equals 60-digit finite differences; bitwise-identical reruns; a bond's result is identical alone, batched or shuffled; fast path equals a slow reference on 4,000 random bonds.
Edge cases: Feb-28/29 and month-end anchors, settlement on a coupon date or issue, last-period simple interest, negative yields, unreachable prices, malformed inputs (bad dates, zero frequency, unknown day count, NaN), settlement at or after maturity. Single-threaded, pure per bond: no concurrency hazards.

## 6. Empirical Benchmarks & Performance Metrics
Environment: Intel Xeon 2.1 GHz, 2 logical cores, one thread, Python 3.13.18, numpy 2.5.3; seeded synthetic portfolios (mixed conventions, 1–30y, half yield→price, half price→yield). Medians of 3–5 runs (`BENCHMARKS.md`). Throughput times the pricing step (schedules + kernel + solve + risk), excluding CSV I/O.
- Accuracy vs 60-digit oracle: max relative price error 2.5e-14 (3,000 bonds); max yield error 9.4e-14 (60 bonds).
- Throughput: 25.6k bonds/s at 100k bonds (3.91 s; range 3.29–4.71 s); 24.5k/s at 250k (10.2 s). Full CLI on the 50k-trade sample: 2.8 s including I/O.
- Numeric kernel: 100k-bond price pass p50 40.3 ms, p99 74.6 ms.
- Single trade: p50 152 µs, p99 503 µs.
- 5.1× faster than a pure-Python scalar solver running the same algorithm (20k bonds).

## 7. Trade-Off Analysis & Scalability Limits
Date logic, not arithmetic, dominates (60–88% of runtime), so optimisation went there (2.9× from caching and bisect). Peak memory was 570 MB at 100k bonds (about 280 bytes per cash flow), the first wall. Extrapolated, not measured: 10× (1M bonds) ≈ 40 s and ≈ 5.7 GB. Remediation: shard by bond across processes, stream input, vectorise or compile schedule generation.
Limits: no long stubs, floaters or callables; holidays shift payment dates only; Excel parity is claimed for 30/360 only (ACT/360 and 365F pay actual-day coupons).

## 8. AI Assistance Audit Log
Tools: Claude (Sonnet 5.5, Claude Code harness) wrote design, code, tests and docs; pytest and Python `decimal` verified them. Flaws, in order (details: `docs/AI_FLAW_NOTES.md`):
1. **Oracle sign bug:** the Decimal oracle divided by the discount factor, so price rose with yield. A smoke test against the numpy solver returned 5.0 instead of 6.5%. Fixed.
2. **Inconsistent accrual:** ACT/360 accrued more than its coupon (2.689 vs 2.659) with a fixed `rate/f` coupon. The property test `accrued ≤ coupon` over 1,500 bonds caught it. Fix: actual-day coupons.
3. **Fast-path ordering bug:** the optimised builder emitted ACT/360 coupons in the wrong order. The bit-for-bit differential test caught it. Fixed.
4. **Oracle precision loss:** `float()` coercion corrupted the finite-difference step (convexity off by 7.6e-7). Fixed.
5. AI-written test expectations (30/360 counts, a month-end Saturday) were wrong; the engine was right.
6. **Overwrote working modules:** the AI rewrote `bond.py` and `kernel.py` without listing the repository. Its own smoke test passed; `pytest` then failed on `ImportError`. Rebuilt to the existing API; 63 tests pass; stale benchmark figures corrected.
