import csv
import math
import subprocess
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from yubi_bond import io
from yubi_bond.bond import BondTerms, TermSheetError
from yubi_bond.cashflows import build_plan
from yubi_bond.curve import ZeroCurve, curve_dirty_price, z_spread
from yubi_bond.daycount import DayCount
from yubi_bond.demand import OrderBook, fit_constant_elasticity, price_yield_elasticity

ROOT = Path(__file__).resolve().parent.parent


# ---------------- price elasticity of demand ----------------
def test_constant_elasticity_is_recovered_exactly_from_noise_free_data():
    prices = np.array([90.0, 95.0, 100.0, 105.0, 110.0])
    qty = 5e6 * prices ** -2.5
    fit = fit_constant_elasticity(prices, qty)
    assert fit.elasticity == pytest.approx(2.5, abs=1e-9)
    assert fit.r2 == pytest.approx(1.0, abs=1e-12)
    assert fit.demand(100.0) == pytest.approx(5e6 * 100 ** -2.5, rel=1e-9)
    assert fit.price_for_quantity(fit.demand(97.0)) == pytest.approx(97.0, rel=1e-9)
    assert "elastic" in fit.revenue_maximising()


def test_elasticity_recovery_under_noise_is_statistically_close():
    rng = np.random.default_rng(3)
    prices = np.linspace(80, 120, 200)
    qty = 1e7 * prices ** -1.8 * np.exp(rng.normal(0, 0.02, prices.size))
    assert fit_constant_elasticity(prices, qty).elasticity == pytest.approx(1.8, abs=0.05)


@pytest.mark.parametrize("p,q", [([1, 2], [1, 2]), ([1, 1, 1], [1, 2, 3]), ([1, 2, -3], [1, 2, 3]),
                                 ([1, 2, 3], [1, 0, 3]), ([1, 2, float("nan")], [1, 2, 3])])
def test_elasticity_input_validation(p, q):
    with pytest.raises(ValueError):
        fit_constant_elasticity(p, q)


def test_order_book_clearing_and_arc_elasticity():
    book = OrderBook((101.0, 100.0, 99.0, 98.0), (10.0, 20.0, 30.0, 40.0))
    assert book.demand(100.0) == 30.0
    assert book.clearing_price(25.0) == 100.0     # 10 + 20 >= 25 first reached at limit 100
    assert book.clearing_price(10.0) == 101.0
    assert book.clearing_price(100.0) == 98.0
    with pytest.raises(ValueError):
        book.clearing_price(101.0)                 # cannot be covered
    # demand 30 at 100, 60 at 99: arc elasticity = -((60-30)/45)/((99-100)/99.5)
    assert book.arc_elasticity(100.0, 99.0) == pytest.approx((30 / 45) / (1 / 99.5), rel=1e-12)


def test_price_yield_elasticity_sign():
    assert price_yield_elasticity(7.0, 0.05) == pytest.approx(-0.35)


# ---------------- market data curve ----------------
def test_flat_curve_matches_closed_form_and_extrapolates_flat():
    c = ZeroCurve((1.0, 5.0, 10.0), (0.04, 0.04, 0.04))
    assert c.df(np.array([0.5, 7.0, 40.0])) == pytest.approx(np.exp(-0.04 * np.array([0.5, 7.0, 40.0])))


def test_curve_pricing_and_zspread_round_trip():
    t = BondTerms("C", date(2020, 1, 15), date(2030, 1, 15), 0.05, 2, DayCount.THIRTY_360_US)
    settle = date(2022, 1, 15)
    plan = build_plan(t, settle)
    curve = ZeroCurve((0.5, 2.0, 5.0, 10.0), (0.02, 0.03, 0.04, 0.045))
    base = curve_dirty_price(plan, settle, curve)
    shifted = curve_dirty_price(plan, settle, curve, spread=0.01)
    assert shifted < base
    assert z_spread(plan, settle, curve, shifted) == pytest.approx(0.01, abs=1e-12)
    with pytest.raises(ValueError):
        z_spread(plan, settle, curve, 1e12)


@pytest.mark.parametrize("times,rates", [((), ()), ((1, 1), (0.1, 0.1)), ((2, 1), (0.1, 0.1)),
                                         ((1,), (0.1, 0.2)), ((-1,), (0.1,)), ((1,), (float("nan"),))])
def test_curve_validation(times, rates):
    with pytest.raises(ValueError):
        ZeroCurve(times, rates)


# ---------------- I/O + CLI ----------------
HEADER = ["bond_id", "issue", "maturity", "coupon", "freq", "daycount", "settle", "mode", "value"]


def _write(path, rows, header=HEADER):
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def test_malformed_rows_become_row_errors_not_crashes(tmp_path):
    p = tmp_path / "in.csv"
    _write(p, [
        ["OK1", "2020-01-15", "2030-01-15", "0.06", "2", "30/360US", "2022-07-15", "yield", "0.06"],
        ["BAD_DATE", "2020-13-45", "2030-01-15", "0.06", "2", "30/360US", "2022-07-15", "yield", "0.06"],
        ["BAD_DC", "2020-01-15", "2030-01-15", "0.06", "2", "ACT/999", "2022-07-15", "yield", "0.06"],
        ["BAD_FREQ", "2020-01-15", "2030-01-15", "0.06", "2.5", "30/360US", "2022-07-15", "yield", "0.06"],
        ["BAD_NUM", "2020-01-15", "2030-01-15", "abc", "2", "30/360US", "2022-07-15", "yield", "0.06"],
        ["BAD_MODE", "2020-01-15", "2030-01-15", "0.06", "2", "30/360US", "2022-07-15", "foo", "0.06"],
        ["", "2020-01-15", "2030-01-15", "0.06", "2", "30/360US", "2022-07-15", "yield", "0.06"],
        ["INF", "2020-01-15", "2030-01-15", "0.06", "2", "30/360US", "2022-07-15", "yield", "inf"],
    ])
    from yubi_bond import engine
    rows = engine.price_trades(io.read_trades(str(p)))
    assert len(rows) == 8
    assert rows[0]["status"] == "ok" and rows[0]["clean"] == pytest.approx(100.0, abs=1e-9)
    assert all(r["status"] != "ok" and r["error"] for r in rows[1:])


def test_missing_required_columns_is_a_file_level_error(tmp_path):
    p = tmp_path / "in.csv"
    _write(p, [["A", "2020-01-15"]], header=["bond_id", "issue"])
    with pytest.raises(TermSheetError):
        io.read_trades(str(p))


def test_cli_end_to_end_on_generated_adversarial_data(tmp_path):
    inp, out = tmp_path / "t.csv", tmp_path / "o.csv"
    env = {"PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin:/usr/local/bin"}
    subprocess.run([sys.executable, "-m", "yubi_bond", "generate", "--output", str(inp), "--n", "3000",
                    "--seed", "99", "--adversarial"], check=True, env=env, capture_output=True)
    r = subprocess.run([sys.executable, "-m", "yubi_bond", "price", "--input", str(inp), "--output", str(out)],
                       check=True, env=env, capture_output=True, text=True)
    assert "priced" in r.stdout
    rows = list(csv.DictReader(open(out)))
    assert len(rows) == 3000
    oks = [x for x in rows if x["status"] == "ok"]
    assert len(oks) > 2500
    for x in oks:
        assert math.isfinite(float(x["clean"])) and float(x["clean"]) > 0
        assert float(x["mod_duration"]) > 0 and float(x["convexity"]) > 0
    # same input -> byte-identical output (determinism at the file level)
    out2 = tmp_path / "o2.csv"
    subprocess.run([sys.executable, "-m", "yubi_bond", "price", "--input", str(inp), "--output", str(out2)],
                   check=True, env=env, capture_output=True)
    assert out.read_bytes() == out2.read_bytes()


def test_cli_missing_input_returns_nonzero(tmp_path):
    env = {"PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin:/usr/local/bin"}
    r = subprocess.run([sys.executable, "-m", "yubi_bond", "price", "--input", str(tmp_path / "nope.csv"),
                        "--output", str(tmp_path / "o.csv")], env=env, capture_output=True, text=True)
    assert r.returncode == 2 and "error" in r.stderr
