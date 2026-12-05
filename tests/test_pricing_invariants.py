import random
from datetime import date
from decimal import Decimal

import numpy as np
import pytest

from yubi_bond import engine, kernel, reference
from yubi_bond.bond import BondTerms
from yubi_bond.cashflows import build_plan
from yubi_bond.daycount import DayCount
from yubi_bond.engine import Trade
from helpers import ALL_DC, random_case

TOL = 1e-12


def _price(terms, settle, y):
    return engine.price_trades([Trade(terms, settle, "yield", y)])[0]


def _solve(terms, settle, clean):
    return engine.price_trades([Trade(terms, settle, "price", clean)])[0]


# ------------- external anchor: Microsoft Excel documentation examples -------------
def test_excel_price_documentation_example():
    t = BondTerms("X", date(2007, 11, 15), date(2017, 11, 15), 0.0575, 2, DayCount.THIRTY_360_US)
    r = _price(t, date(2008, 2, 15), 0.065)
    assert r["clean"] == pytest.approx(94.63436162, abs=5e-9)
    assert r["accrued"] == pytest.approx(1.4375, abs=1e-12)  # 90 days of 30/360 on a 2.875 coupon


def test_excel_yield_documentation_example():
    t = BondTerms("X", date(2007, 11, 15), date(2016, 11, 15), 0.0575, 2, DayCount.THIRTY_360_US)
    r = _solve(t, date(2008, 2, 15), 95.04287)
    assert r["ytm"] == pytest.approx(0.065, abs=2e-8)  # input price is rounded to 5 dp


# ------------- parity with the 60-digit Decimal oracle -------------
def test_decimal_oracle_parity_price_from_yield_2000_random_bonds():
    rng = random.Random(11)
    worst = 0.0
    for i in range(2000):
        t, settle = random_case(rng, i)
        y = rng.uniform(-0.01, 0.25)
        r = _price(t, settle, y)
        assert r["status"] == "ok"
        plan = build_plan(t, settle)
        oracle = reference.clean_from_yield(plan, y)
        rel = abs(Decimal(r["clean"]) - oracle) / abs(oracle)
        worst = max(worst, float(rel))
        assert rel < Decimal(TOL), (t, settle, y)
    assert worst < TOL


def test_decimal_oracle_parity_yield_from_price():
    rng = random.Random(12)
    checked = 0
    for i in range(60):
        t, settle = random_case(rng, i)
        y = rng.uniform(0.0, 0.2)
        clean = _price(t, settle, y)["clean"]
        r = _solve(t, settle, clean)
        assert r["status"] == "ok"
        oracle = reference.yield_from_clean(build_plan(t, settle), clean)
        assert abs(Decimal(r["ytm"]) - oracle) < Decimal("1e-9"), (t, settle, y)
        checked += 1
    assert checked == 60


def test_round_trip_yield_price_yield():
    rng = random.Random(13)
    for i in range(1000):
        t, settle = random_case(rng, i)
        y = rng.uniform(0.001, 0.2)
        p = _price(t, settle, y)
        back = _solve(t, settle, p["clean"])
        assert back["status"] == "ok"
        assert abs(back["dirty"] - p["dirty"]) <= 1e-11 * p["dirty"]
        assert abs(back["ytm"] - y) < 1e-8


# ------------- structural financial invariants -------------
def test_clean_plus_accrued_equals_dirty_and_accrued_within_one_coupon():
    rng = random.Random(14)
    for i in range(1500):
        t, settle = random_case(rng, i)
        r = _price(t, settle, rng.uniform(0.0, 0.2))
        assert r["clean"] + r["accrued"] == pytest.approx(r["dirty"], rel=1e-14, abs=1e-12)
        plan = build_plan(t, settle)
        coupon_now = plan.cashflows[0] - (t.redemption if plan.simple else 0.0)
        assert -1e-12 <= r["accrued"] <= coupon_now + 1e-9


def test_price_strictly_decreasing_in_yield():
    rng = random.Random(15)
    grid = np.linspace(-0.05, 0.5, 40)
    for i in range(200):
        t, settle = random_case(rng, i)
        b = kernel.Batch.from_plans([build_plan(t, settle)])
        prices = [kernel.dirty_from_yield(b, np.array([y]))[0] for y in grid]
        assert all(a > c for a, c in zip(prices, prices[1:])), (t, settle)


def test_convexity_positive_and_duration_bounded_by_maturity():
    rng = random.Random(16)
    for i in range(500):
        t, settle = random_case(rng, i)
        r = _price(t, settle, rng.uniform(0.0, 0.2))
        years = (t.maturity - settle).days / 365.0
        assert r["convexity"] > 0
        assert 0 < r["macaulay_duration"] <= years + 1.0 / t.freq + 1e-9
        assert 0 < r["mod_duration"] <= r["macaulay_duration"] + 1e-12


def test_duration_and_convexity_match_decimal_finite_differences():
    """Analytic kernel derivatives vs central differences of the 60-digit oracle (no roundoff noise)."""
    rng = random.Random(17)
    h = Decimal("1e-6")
    for i in range(60):
        t, settle = random_case(rng, i)
        plan = build_plan(t, settle)
        b = kernel.Batch.from_plans([plan])
        y = rng.uniform(0.01, 0.12)
        yd = Decimal(repr(y))
        p0 = reference.dirty_from_yield(plan, yd)
        pu = reference.dirty_from_yield(plan, yd + h)
        pd = reference.dirty_from_yield(plan, yd - h)
        d1 = (pu - pd) / (2 * h)
        d2 = (pu - 2 * p0 + pd) / (h * h)
        _, mod, _, conv, dv01 = kernel.risk_from_yield(b, np.array([y]))
        assert mod[0] == pytest.approx(float(-d1 / p0), rel=1e-9)
        assert conv[0] == pytest.approx(float(d2 / p0), rel=1e-7)
        assert dv01[0] == pytest.approx(float(-d1) * 1e-4, rel=1e-9)


FIXED_COUPON_DC = [DayCount.THIRTY_360_US, DayCount.THIRTY_E_360,
                   DayCount.ACT_ACT_ISDA, DayCount.ACT_ACT_ICMA]


@pytest.mark.parametrize("dc", FIXED_COUPON_DC)
def test_par_bond_prices_at_par_on_coupon_date(dc):
    # par-at-coupon holds for fixed rate/f coupons only. ACT/360 and ACT/365F pay on actual
    # days (rate*days/basis), so their par yield differs from the coupon rate by design.
    t = BondTerms("P", date(2020, 1, 15), date(2030, 1, 15), 0.06, 2, dc)
    r = _price(t, date(2022, 7, 15), 0.06)
    assert r["accrued"] == pytest.approx(0.0, abs=1e-12)
    assert r["clean"] == pytest.approx(100.0, abs=1e-9)


def test_zero_coupon_macaulay_duration_is_time_to_maturity():
    t = BondTerms("Z", date(2020, 1, 15), date(2030, 1, 15), 0.0, 2, DayCount.THIRTY_360_US)
    settle = date(2023, 1, 15)
    r = _price(t, settle, 0.05)
    assert r["macaulay_duration"] == pytest.approx(7.0, abs=1e-9)
    assert r["clean"] == pytest.approx(100 / (1.025) ** 14, rel=1e-12)


def test_last_period_uses_simple_interest():
    t = BondTerms("L", date(2020, 1, 15), date(2025, 1, 15), 0.06, 2, DayCount.THIRTY_360_US)
    settle = date(2024, 10, 15)  # 90 days to maturity, one cash flow left
    plan = build_plan(t, settle)
    assert plan.simple and len(plan.cashflows) == 1
    r = _price(t, settle, 0.08)
    expected_dirty = 103.0 / (1 + 0.5 * 0.08 / 2)   # w = 90/180 = 0.5
    assert r["dirty"] == pytest.approx(expected_dirty, rel=1e-14)
    back = _solve(t, settle, r["clean"])
    assert back["ytm"] == pytest.approx(0.08, abs=1e-10)


def test_settlement_on_coupon_date_excludes_that_coupon():
    t = BondTerms("C", date(2020, 1, 15), date(2022, 1, 15), 0.06, 2, DayCount.THIRTY_360_US)
    plan = build_plan(t, date(2021, 1, 15))
    assert plan.coupon_dates[0] == date(2021, 7, 15)
    assert plan.accrued == 0.0 and len(plan.cashflows) == 2


def test_stub_first_period_pays_prorata_and_accrues_sanely():
    t = BondTerms("S", date(2020, 3, 10), date(2022, 1, 15), 0.06, 2, DayCount.THIRTY_360_US)
    plan = build_plan(t, date(2020, 4, 10))
    full = 3.0
    assert 0 < plan.cashflows[0] < full                 # short stub coupon
    assert 0 < plan.accrued < plan.cashflows[0]
    r = _price(t, date(2020, 4, 10), 0.06)
    assert r["status"] == "ok" and 90 < r["clean"] < 110


# ------------- determinism, independence, error isolation -------------
def _batch(n, seed):
    rng = random.Random(seed)
    items = []
    for i in range(n):
        t, s = random_case(rng, i)
        mode = "yield" if i % 2 else "price"
        items.append(Trade(t, s, mode, rng.uniform(0.0, 0.2) if mode == "yield" else rng.uniform(70, 120)))
    return items


def test_bitwise_deterministic_across_runs():
    items = _batch(400, 21)
    assert engine.price_trades(items) == engine.price_trades(items)


def test_result_is_independent_of_batch_composition_and_order():
    items = _batch(400, 22)
    full = {r["bond_id"]: r for r in engine.price_trades(items)}
    shuffled = items[:]
    random.Random(5).shuffle(shuffled)
    for r in engine.price_trades(shuffled):
        assert r == full[r["bond_id"]]
    for it in items[:25]:                       # each bond priced entirely alone
        assert engine.price_trades([it])[0] == full[it.terms.bond_id]


def test_bad_rows_do_not_poison_good_rows():
    good = _batch(50, 23)
    clean = engine.price_trades(good)
    t = good[0].terms
    bad = [
        Trade(t, t.maturity, "yield", 0.05),                       # settle == maturity
        Trade(t, date(1990, 1, 1), "yield", 0.05),                 # settle before issue
        Trade(t, good[0].settle, "yield", 9.0),                    # yield outside domain
        Trade(t, good[0].settle, "price", 1e9),                    # unattainable price
        Trade(t, good[0].settle, "price", -5.0),                   # non-positive price
        ValueError("row failed to parse upstream"),
    ]
    mixed = engine.price_trades(bad[:3] + good + bad[3:])
    assert [r["status"] for r in mixed[:3]] != ["ok"] * 3
    assert all(r["status"] != "ok" for r in mixed[:3] + mixed[-3:])
    assert mixed[3:3 + len(good)] == clean
    assert all(r["error"] for r in mixed if r["status"] != "ok")


def test_negative_yields_supported_and_unreachable_prices_rejected():
    t = BondTerms("N", date(2020, 1, 1), date(2030, 1, 1), 0.01, 1, DayCount.ACT_ACT_ISDA)
    r = _price(t, date(2021, 1, 1), -0.01)
    assert r["status"] == "ok" and r["clean"] > 100
    back = _solve(t, date(2021, 1, 1), r["clean"])
    assert back["ytm"] == pytest.approx(-0.01, abs=1e-9)
    assert _solve(t, date(2021, 1, 1), 1e15)["status"] == "no_solution"


def test_term_sheet_validation():
    from yubi_bond.bond import TermSheetError
    d1, d2 = date(2020, 1, 1), date(2025, 1, 1)
    for kwargs in (dict(freq=5), dict(coupon_rate=-0.01), dict(coupon_rate=float("nan")),
                   dict(face=0), dict(redemption=-1)):
        base = dict(bond_id="V", issue=d1, maturity=d2, coupon_rate=0.05, freq=2)
        base.update(kwargs)
        with pytest.raises(TermSheetError):
            BondTerms(**base)
    with pytest.raises(TermSheetError):
        BondTerms("V", d2, d1, 0.05, 2)

# ---- fast path must be bit-for-bit identical to the simple Period-based reference ----
def test_fast_plan_equals_reference_plan_exactly_randomised():
    from yubi_bond.cashflows import build_plan, build_plan_reference
    rng = random.Random(31)
    for i in range(4000):
        terms, settle = random_case(rng, i)
        assert build_plan(terms, settle) == build_plan_reference(terms, settle), (terms, settle)


def test_shared_grid_cache_is_safe_when_bonds_request_different_depths():
    from yubi_bond.cashflows import build_plan, build_plan_reference
    from datetime import timedelta
    t = BondTerms("G", date(2015, 3, 31), date(2035, 3, 31), 0.05, 4, DayCount.ACT_ACT_ICMA, eom=True)
    # late settle first (short grid), then early settle (forces extension), then late again
    for settle in (date(2034, 1, 1), date(2015, 4, 1), date(2034, 1, 1), date(2025, 6, 30)):
        assert build_plan(t, settle) == build_plan_reference(t, settle)
