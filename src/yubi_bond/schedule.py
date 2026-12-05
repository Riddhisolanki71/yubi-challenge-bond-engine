"""Coupon schedule generation (backward from maturity).

Dates are generated from the *maturity anchor* (never by repeatedly
stepping a previous date), so day-of-month drift cannot accumulate: a bond
maturing on the 31st rolls to Feb-28/29, then back to Aug-31, not Aug-28.

If the issue date is not on the regular grid the first period is a *short
stub*. Its reference period (used by ACT/ACT-ICMA and for stub-fraction
maths) is the full regular period that would have preceded the first
coupon. Long stubs are intentionally not generated (documented limit).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .calendars import BusinessCalendar, BusinessDayConvention

VALID_FREQUENCIES = (1, 2, 3, 4, 6, 12)


@dataclass(frozen=True)
class Period:
    index: int
    acc_start: date      # accrual start (issue date for the first period)
    acc_end: date        # unadjusted coupon date
    ref_start: date      # start of the full regular reference period
    ref_end: date        # end of the full regular reference period
    pay_date: date       # business-day adjusted payment date

    @property
    def is_stub(self) -> bool:
        return self.acc_start != self.ref_start


_DIM = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _dim(year: int, month: int) -> int:
    """Days in month (fast path; ``calendar.monthrange`` dominated profiles)."""
    if month == 2 and (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)):
        return 29
    return _DIM[month - 1]


def add_months(anchor: date, months: int, eom: bool) -> date:
    """``anchor`` shifted by ``months`` keeping its day-of-month (clamped).

    With ``eom`` and an anchor that is a month-end, the result is also a
    month-end.
    """
    total = anchor.year * 12 + (anchor.month - 1) + months
    year, month0 = divmod(total, 12)
    month = month0 + 1
    last = _dim(year, month)
    anchor_is_eom = anchor.day == _dim(anchor.year, anchor.month)
    day = last if (eom and anchor_is_eom) else min(anchor.day, last)
    return date(year, month, day)


def build_periods(
    issue: date,
    maturity: date,
    freq: int,
    eom: bool = False,
    cal: BusinessCalendar | None = None,
    bdc: BusinessDayConvention = BusinessDayConvention.UNADJUSTED,
) -> tuple[Period, ...]:
    if freq not in VALID_FREQUENCIES:
        raise ValueError(f"frequency must be one of {VALID_FREQUENCIES}, got {freq}")
    if maturity <= issue:
        raise ValueError("maturity must be after issue date")
    cal = cal or BusinessCalendar()
    step = 12 // freq
    grid = [maturity]
    k = 1
    while grid[-1] > issue:
        grid.append(add_months(maturity, -k * step, eom))
        k += 1
    grid.reverse()  # grid[0] <= issue < grid[1]
    periods = []
    for i in range(len(grid) - 1):
        acc_start = issue if i == 0 else grid[i]
        periods.append(
            Period(
                index=i,
                acc_start=acc_start,
                acc_end=grid[i + 1],
                ref_start=grid[i],
                ref_end=grid[i + 1],
                pay_date=cal.adjust(grid[i + 1], bdc),
            )
        )
    return tuple(periods)


def live_periods(
    issue: date,
    maturity: date,
    freq: int,
    settle: date,
    eom: bool = False,
    cal: BusinessCalendar | None = None,
    bdc: BusinessDayConvention = BusinessDayConvention.UNADJUSTED,
) -> tuple[Period, ...]:
    """Only the periods ending after ``settle`` (what pricing needs).

    Walks the grid backward from maturity and stops at the first grid date
    <= settle, so cost is O(remaining life), not O(total life). Equal to
    ``[p for p in build_periods(...) if p.acc_end > settle]`` (tested).
    """
    if freq not in VALID_FREQUENCIES:
        raise ValueError(f"frequency must be one of {VALID_FREQUENCIES}, got {freq}")
    if maturity <= issue:
        raise ValueError("maturity must be after issue date")
    cal = cal or BusinessCalendar()
    step = 12 // freq
    grid = [maturity]
    k = 1
    while grid[-1] > settle:
        grid.append(add_months(maturity, -k * step, eom))
        k += 1
    grid.reverse()  # grid[0] <= settle < grid[1]
    out = []
    for i in range(len(grid) - 1):
        ref_start = grid[i]
        out.append(
            Period(
                index=-1,  # absolute index is unknown on the live path
                acc_start=max(ref_start, issue),
                acc_end=grid[i + 1],
                ref_start=ref_start,
                ref_end=grid[i + 1],
                pay_date=cal.adjust(grid[i + 1], bdc),
            )
        )
    return tuple(out)
