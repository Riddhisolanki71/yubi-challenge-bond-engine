# Raw notes on AI-generated flaws (source for the SUBMISSION.md audit log)
Kept in chronological order. Only things that actually happened in this build.

1. Process flaw (assistant): the assistant announced the PDF "came through" and chose
   Problem 1 before the PDF text had actually been read (the Read tool returned only a file
   confirmation). The choice happened to match the real assignment, but it was unverified.
   Detected by: re-extracting the PDF with pdftotext and reading it. Fix: verified the
   problem list and rules; adopted the "price elasticity of demand" requirement.
2. Code bug (assistant): Decimal oracle `reference.py` computed `cf / (base ** -(w+k))`, i.e.
   multiplied by the inverse discount factor, so the oracle price *rose* with yield and its
   bisection returned the search boundary (5.0). Detected by: smoke test comparing the oracle
   yield to the numpy solver (6.5% expected, oracle gave 5). Fix: `cf * base ** (-(w+k))`.
3. Test error (assistant): hand-written expected values for 30/360 US were wrong
   (expected 33 and 182 days; correct NASD results are 30 and 180). The engine was right.
   Detected by: failing test, then re-deriving the NASD rules (Feb-EOM d1 -> 30; d2 31 -> 30 when d1 >= 30).
   Fix: corrected the expectations. Lesson: AI-written expected values need independent derivation.
4. Test errors (assistant): (a) EOM schedule test indexed the wrong period (ps[0] instead of ps[1]);
   (b) "month-end Saturday" test used 2021-05-29, whose following business day (Mon 31 May) is still in May,
   so the engine's answer (31 May) was correct. Detected by failing tests + calendar check; fixed the tests
   (used 2021-07-31, a real month-end Saturday).
5. Modelling flaw (assistant): initial plan used a fixed coupon rate/f for every convention while accruing on
   actual days over 360/f for ACT/360 (copying Excel PRICE behaviour). In a 92-day quarter accrued interest
   (2.689) exceeded the coupon (2.659) -- economically inconsistent. Detected by the property test
   `accrued <= current coupon` on 1500 random bonds (seed 14, bond R113). Fix: ACT/360 and ACT/365F coupons
   are paid on actual days (rate*days/basis); accrued is measured against the current period's own length for
   all conventions, so the bound holds by construction. Excel parity retained for the documented 30/360 case.
6. Oracle precision bug (assistant): reference._d() forced every input through float(), so Decimal yields
   y+h / y-h lost their low digits; a second finite difference divides that error by h^2 and convexity
   disagreed with the analytic kernel at 7.6e-7 relative. Detected by the Decimal finite-difference
   convexity test. Fix: Decimal inputs pass through unchanged (test now agrees to 1e-7 or better).
7. Indexing bug (assistant): the optimised plan builder produced ACT/360 and ACT/365F coupons in the wrong
   order (it iterated the grid from the wrong end and counted the first period twice). Invisible to
   price-level tests on most bonds; caught by the differential test that requires the fast path to equal the
   slow Period-based reference bit-for-bit over 4000 random bonds. Fix: explicit derivation of period m's
   endpoints (grid[j-m] -> grid[j-m-1]) and a separate first period starting at acc_start.
8. Process flaw (assistant, final-stage session): while resuming the build, the assistant wrote new
   `bond.py`, `kernel.py` and `__init__.py` without first listing the directory, overwriting the existing
   `BondTerms`/`kernel.Batch` implementation (no git commit existed to restore from). The assistant's own
   smoke test passed against its replacement, which hid the damage; `ls` then showed nine modules it had not
   written and `pytest` failed with `ImportError: cannot import name 'BondTerms'`. Fix: rebuilt both files
   to the API contract that `engine`, `io`, `cashflows`, the tests and the benchmark use (CSR `Batch`,
   analytic derivatives, safeguarded Newton). All 63 tests pass again (including Excel examples, Decimal
   parity, batch-independence). Re-running the benchmarks exposed that the benchmark baseline used
   `Batch.offsets/expo/scale` (added as aliases) and that several documented numbers were stale
   (kernel pass 18 ms -> 40 ms measured; "3.8x" plan-builder speedup -> 2.9x measured); all were corrected.
   Lesson: run `git status`/`ls` and commit early before writing files in an existing repo.
