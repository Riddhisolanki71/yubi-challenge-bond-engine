# Problem 1 – High-Precision Bond Pricing Engine

- **Candidate Name:** Riddhi Solanki
- **Institution & Roll Identifier:** VIT Vellore | 23BCT0240
- **GitHub Repository Link:** https://github.com/Riddhisolanki71/yubi-challenge-bond-engine
- **Target Commit Hash:** Refer to the frozen commit SHA provided in the coordinator submission form.

## 1. Problem Definition

Build a deterministic, high-throughput bond pricing engine supporting market conventions, coupon schedules, day-count fractions, accrued interest, price/yield conversion, risk measures and price elasticity of demand.

## 2. Solution Approach with Use Case

Users provide trade terms through CSV, specifying either yield or clean price. The engine calculates clean/dirty price, accrued interest, YTM, duration, convexity and DV01, returning row-level errors without aborting the batch.

A vectorised NumPy float64 engine provides throughput, while an independent 60-digit Decimal reference supports numerical verification. The standalone demand module implements log-log constant-elasticity fitting, order-book clearing price and arc elasticity.

Run end-to-end using `make run` with GNU Make and Docker. The Windows Docker build-and-run workflow was also verified separately.

## 3. User Interface Design

CSV-based command-line interface with input validation, structured output and per-row error reporting.

## 4. System Architecture & Technical Approach

The engine parses input, builds coupon schedules and cash-flow plans, flattens cash flows into CSR-style arrays, and performs vectorised pricing and safeguarded Newton yield solving with bisection fallback and analytic derivatives.

Supported conventions include 30/360 US, 30E/360, ACT/360, ACT/365F, ACT/ACT-ISDA and ACT/ACT-ICMA. Schedules are generated backwards from maturity to preserve month-end and leap-year anchors.

## 5. Invariants, Concurrency & Edge Conditions

The 63-test suite checks price monotonicity, clean + accrued = dirty, accrued-interest bounds, par pricing, duration and convexity against high-precision finite differences, deterministic reruns, row isolation and differential agreement with a reference implementation.

Edge cases include leap days, month ends, coupon-date settlement, negative yields, unreachable prices, malformed inputs and settlement at or after maturity. Processing is single-threaded and deterministic, with independent per-bond calculations.

## 6. Empirical Benchmarks & Performance Metrics

The benchmark suite ran on an Intel Xeon 2.1 GHz environment, 2 logical cores, single-threaded, Python 3.13.18 and NumPy 2.5.3, using seeded synthetic portfolios.

- Maximum relative price error against the 60-digit Decimal oracle: 2.47e-14 across 3,000 bonds.

- Maximum absolute yield error: 9.41e-14 across 60 bonds.

- Pricing-step throughput: 25,589 bonds/s at 100,000 bonds and 24,458 bonds/s at 250,000 bonds. These measurements exclude CSV I/O.

- Vectorised kernel: p50 40.3 ms and p99 74.6 ms for 100,000 bonds.

- Scalar comparison: 5.1x speedup over a pure-Python implementation using the same algorithm.

- Latest Docker end-to-end sample run: 49,995 of 50,000 trades priced successfully, 5 row-level rejections, total 12.20 seconds. This is a separate Windows-hosted Docker measurement, not the benchmark environment above.

## 7. Trade-Off Analysis & Scalability Limits

Float64 NumPy computation was selected for throughput, with Decimal reference calculations for verification. Date and schedule generation dominate runtime. Peak memory was measured at 570 MB for 100,000 bonds. Linear extrapolation to one million bonds is approximately 5.7 GB and 40 seconds; this is an estimate, not a measurement. Scaling options include chunked CSV processing, process-level sharding and compiled schedule generation.

Current limitations include long stubs, floating-rate bonds and callable bonds. Holiday handling shifts payment dates only.

## 8. AI Assistance Audit Log

AI tools used during development: **ChatGPT, Claude and Antigravity**. They assisted with engineering reasoning, implementation, debugging, tests and documentation. Outputs were checked through code inspection, pytest, numerical comparisons and Python Decimal calculations.



Eight documented incidents and corrections:

1. **Unverified problem selection:** the assignment PDF was not initially read before selecting Problem 1. The PDF was re-extracted and the problem requirements verified.

2. **Decimal oracle discount-factor sign bug:** the reference implementation used `cf / (base ** -(w+k))`, causing price to increase with yield. Comparison with the NumPy solver exposed an incorrect 5% result instead of 6.5%. Corrected to `cf * base ** (-(w+k))` and revalidated.

3. **Incorrect 30/360 test expectations:** expected day counts were independently re-derived and corrected.

4. **Incorrect schedule test assumptions:** an EOM test indexed the wrong period and a Saturday test used a date that correctly rolled within the same month. Test cases were corrected.

5. **ACT/360 accrual modelling flaw:** accrued interest exceeded the coupon under fixed `rate/f` coupons. Actual-day coupon calculations and accrual periods were corrected.

6. **Decimal precision loss:** float coercion reduced reference precision and affected convexity comparisons. Decimal inputs were preserved.

7. **Optimised schedule ordering bug:** differential testing exposed ACT/360 coupon ordering errors. The fast path was corrected.

8. **Existing API overwritten:** AI-assisted rewrites replaced existing module interfaces and caused import failures. The original API was restored and the full 63-test suite passed.

Detailed incident notes are available in `docs/AI_FLAW_NOTES.md`.