"""Cash-flow plan: everything date-dependent, resolved once per (bond, settlement).

The numeric kernel never touches dates; it consumes ``CashflowPlan`` only.
This split keeps the hot loop pure array maths and the calendar logic
unit-testable in isolation.

Pricing convention (street convention, matches Excel PRICE/YIELD):

    P_dirty = sum_k CF_k / (1 + y/f)^(w + k)        k = 0..N-1
    w       = DSC / E          (fraction of a period to the next coupon)
    accrued = coupon_per_period * A / E
    clean   = dirty - accrued

with  A = accrued days, E = days in the reference period, DSC = days from
settlement to the next coupon. 30/360 bases use DSC = E - A; ACT bases use
actual days. If exactly one cash flow remains the market uses simple
interest in the final period:  P = CF / (1 + w*y/f).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from functools import lru_cache

from .bond import BondTerms, TermSheetError
from .calendars import BusinessCalendar
from .daycount import DayCount, days_30_360_us, days_30e_360
from bisect import bisect_left

from .schedule import Period, add_months, live_periods

_DEFAULT_CAL = BusinessCalendar()


@lru_cache(maxsize=65536)
def _periods(issue, maturity, freq, eom, bdc, settle):
    return live_periods(issue, maturity, freq, settle, eom, _DEFAULT_CAL, bdc)


@dataclass(frozen=True)
class CashflowPlan:
    bond_id: str
    freq: int
    w: float                      # DSC / E
    accrued: float                # per 100 face
    coupon_dates: tuple[date, ...]
    cashflows: tuple[float, ...]  # per 100 face, last includes redemption
    simple: bool                  # one cash flow left -> simple-interest discounting
    accrued_days: int
    period_days: int


def _conv_days(dc: DayCount, a: date, b: date) -> int:
    if dc is DayCount.THIRTY_360_US:
        return days_30_360_us(a, b)
    if dc is DayCount.THIRTY_E_360:
        return days_30e_360(a, b)
    return (b - a).days


def _period_days(dc: DayCount, p: Period, freq: int) -> float:
    """E: days in the (full regular) reference period, in convention units."""
    if dc in (DayCount.THIRTY_360_US, DayCount.THIRTY_E_360, DayCount.ACT_360):
        return 360.0 / freq
    if dc is DayCount.ACT_365F:
        return 365.0 / freq
    return float((p.ref_end - p.ref_start).days)  # ACT/ACT ISDA & ICMA


def build_plan_reference(terms: BondTerms, settle: date) -> CashflowPlan:
    """Slow, Period-object based implementation. Kept as the in-repo oracle for ``build_plan``."""
    if settle >= terms.maturity:
        raise TermSheetError(f"{terms.bond_id}: settlement must be before maturity")
    if settle < terms.issue:
        raise TermSheetError(f"{terms.bond_id}: settlement precedes issue date")
    live = list(_periods(terms.issue, terms.maturity, terms.freq, terms.eom, terms.bdc, settle))
    cur = live[0]
    dc = terms.daycount
    E = _period_days(dc, cur, terms.freq)
    A = _conv_days(dc, cur.acc_start, settle)
    if dc in (DayCount.THIRTY_360_US, DayCount.THIRTY_E_360):
        DSC = E - A if not cur.is_stub else _conv_days(dc, settle, cur.acc_end)
    else:
        DSC = float((cur.acc_end - settle).days)
    w = DSC / E

    rate100 = terms.coupon_rate * 100.0
    per_coupon = rate100 / terms.freq
    actual_basis = {DayCount.ACT_360: 360.0, DayCount.ACT_365F: 365.0}.get(dc)
    flows = []
    for p in live:
        if actual_basis:
            # money-market style bases pay on actual days: rate * days / basis
            c = rate100 * (p.acc_end - p.acc_start).days / actual_basis
        elif p.is_stub:
            # short first period pays pro-rata to its full reference period
            c = per_coupon * _conv_days(dc, p.acc_start, p.acc_end) / _conv_days(dc, p.ref_start, p.ref_end)
        else:
            c = per_coupon
        flows.append(c)
    coupon_now = flows[0]                     # current period's coupon (before redemption)
    flows[-1] += terms.redemption
    # accrued is measured against the current period's own length, so
    # 0 <= accrued <= coupon_now holds for every convention (tested invariant)
    if actual_basis:
        accrued = rate100 * A / actual_basis
    else:
        accrued = coupon_now * A / _conv_days(dc, cur.acc_start, cur.acc_end)
    return CashflowPlan(
        bond_id=terms.bond_id,
        freq=terms.freq,
        w=w,
        accrued=accrued,
        coupon_dates=tuple(p.acc_end for p in live),
        cashflows=tuple(flows),
        simple=len(flows) == 1,
        accrued_days=int(A),
        period_days=int(E),
    )


class _Grid:
    """Backward coupon grid anchored at maturity, shared by every bond with the same
    (maturity, frequency, eom). It depends on nothing else, so it is cached and
    only ever extended (never rebuilt) when an earlier date is requested."""

    __slots__ = ("anchor", "step", "eom", "dates", "neg_ord")

    def __init__(self, maturity: date, freq: int, eom: bool) -> None:
        self.anchor, self.step, self.eom = maturity, 12 // freq, eom
        self.dates = [maturity]
        self.neg_ord = [-maturity.toordinal()]

    def extend_to(self, d: date) -> None:
        k = len(self.dates)
        while self.dates[-1] > d:
            nd = add_months(self.anchor, -k * self.step, self.eom)
            self.dates.append(nd)
            self.neg_ord.append(-nd.toordinal())
            k += 1


@lru_cache(maxsize=262144)
def _grid(maturity: date, freq: int, eom: bool) -> _Grid:
    return _Grid(maturity, freq, eom)


def build_plan(terms: BondTerms, settle: date) -> CashflowPlan:
    """Fast path: bisect into the shared grid, no per-period objects.

    Bit-for-bit equal to ``build_plan_reference`` (tested on thousands of random bonds).
    """
    if settle >= terms.maturity:
        raise TermSheetError(f"{terms.bond_id}: settlement must be before maturity")
    if settle < terms.issue:
        raise TermSheetError(f"{terms.bond_id}: settlement precedes issue date")
    freq, dc = terms.freq, terms.daycount
    g = _grid(terms.maturity, freq, terms.eom)
    g.extend_to(settle)
    j = bisect_left(g.neg_ord, -settle.toordinal())   # first grid date <= settle
    dates = g.dates
    ref_start, cur_end = dates[j], dates[j - 1]
    acc_start = terms.issue if terms.issue > ref_start else ref_start
    is_stub = acc_start != ref_start

    if dc in (DayCount.THIRTY_360_US, DayCount.THIRTY_E_360, DayCount.ACT_360):
        E = 360.0 / freq
    elif dc is DayCount.ACT_365F:
        E = 365.0 / freq
    else:
        E = float((cur_end - ref_start).days)
    A = _conv_days(dc, acc_start, settle)
    if dc in (DayCount.THIRTY_360_US, DayCount.THIRTY_E_360):
        DSC = _conv_days(dc, settle, cur_end) if is_stub else E - A
    else:
        DSC = float((cur_end - settle).days)
    w = DSC / E

    rate100 = terms.coupon_rate * 100.0
    per_coupon = rate100 / freq
    actual_basis = 360.0 if dc is DayCount.ACT_360 else (365.0 if dc is DayCount.ACT_365F else None)
    live_desc = dates[:j]                       # maturity ... first live coupon (descending)
    n = j
    if actual_basis:
        ords = [-x for x in g.neg_ord[:j + 1]]  # descending ordinals incl. ref_start
        # period m>=1 spans grid[j-m] -> grid[j-m-1]; period 0 spans acc_start -> grid[j-1]
        flows = [rate100 * (ords[n - 1] - acc_start.toordinal()) / actual_basis]
        flows += [rate100 * (ords[i] - ords[i + 1]) / actual_basis for i in range(n - 2, -1, -1)]
    else:
        flows = [per_coupon] * n
        if is_stub:
            flows[0] = per_coupon * _conv_days(dc, acc_start, cur_end) / _conv_days(dc, ref_start, cur_end)
    coupon_now = flows[0]
    flows[-1] += terms.redemption
    if actual_basis:
        accrued = rate100 * A / actual_basis
    else:
        accrued = coupon_now * A / _conv_days(dc, acc_start, cur_end)
    return CashflowPlan(
        bond_id=terms.bond_id, freq=freq, w=w, accrued=accrued,
        coupon_dates=tuple(reversed(live_desc)), cashflows=tuple(flows),
        simple=n == 1, accrued_days=int(A), period_days=int(E),
    )
