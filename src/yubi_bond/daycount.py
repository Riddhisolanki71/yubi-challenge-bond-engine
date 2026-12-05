"""Day-count conventions.

All functions are pure and deterministic. Dates are ``datetime.date``.

Conventions implemented
-----------------------
ACT/360, ACT/365F, 30/360 US (NASD / SIA "bond basis", incl. February
end-of-month rules), 30E/360 (Eurobond), ACT/ACT ISDA, ACT/ACT ICMA.

ACT/ACT ICMA is defined relative to a reference (coupon) period, so
``year_fraction`` needs ``ref_start``, ``ref_end`` and ``freq`` for it.
"""

from __future__ import annotations

import calendar
from datetime import date
from enum import Enum


class DayCount(str, Enum):
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    THIRTY_360_US = "30/360US"
    THIRTY_E_360 = "30E/360"
    ACT_ACT_ISDA = "ACT/ACT-ISDA"
    ACT_ACT_ICMA = "ACT/ACT-ICMA"

    @classmethod
    def parse(cls, text: "str | DayCount") -> "DayCount":
        if isinstance(text, DayCount):
            return text
        key = str(text).strip().upper().replace(" ", "")
        aliases = {
            "ACT/360": cls.ACT_360,
            "ACTUAL/360": cls.ACT_360,
            "ACT/365": cls.ACT_365F,
            "ACT/365F": cls.ACT_365F,
            "ACT/365FIXED": cls.ACT_365F,
            "30/360": cls.THIRTY_360_US,
            "30/360US": cls.THIRTY_360_US,
            "30U/360": cls.THIRTY_360_US,
            "BONDBASIS": cls.THIRTY_360_US,
            "30E/360": cls.THIRTY_E_360,
            "30/360E": cls.THIRTY_E_360,
            "EUROBONDBASIS": cls.THIRTY_E_360,
            "ACT/ACT-ISDA": cls.ACT_ACT_ISDA,
            "ACT/ACTISDA": cls.ACT_ACT_ISDA,
            "ACT/ACT-ICMA": cls.ACT_ACT_ICMA,
            "ACT/ACTICMA": cls.ACT_ACT_ICMA,
            "ACT/ACT": cls.ACT_ACT_ICMA,  # bond-market default
        }
        if key not in aliases:
            raise ValueError(f"unknown day-count convention: {text!r}")
        return aliases[key]


def _is_last_day_of_month(d: date) -> bool:
    return d.day == calendar.monthrange(d.year, d.month)[1]


def _is_last_day_of_feb(d: date) -> bool:
    return d.month == 2 and _is_last_day_of_month(d)


def days_30_360_us(d1: date, d2: date) -> int:
    """30/360 US (NASD) day count, including February end-of-month rules."""
    y1, m1, dd1 = d1.year, d1.month, d1.day
    y2, m2, dd2 = d2.year, d2.month, d2.day
    if _is_last_day_of_feb(d1) and _is_last_day_of_feb(d2):
        dd2 = 30
    if _is_last_day_of_feb(d1):
        dd1 = 30
    if dd2 == 31 and dd1 >= 30:
        dd2 = 30
    if dd1 == 31:
        dd1 = 30
    return 360 * (y2 - y1) + 30 * (m2 - m1) + (dd2 - dd1)


def days_30e_360(d1: date, d2: date) -> int:
    """30E/360 (Eurobond basis) day count."""
    dd1 = min(d1.day, 30)
    dd2 = min(d2.day, 30)
    return 360 * (d2.year - d1.year) + 30 * (d2.month - d1.month) + (dd2 - dd1)


def _days_in_year(y: int) -> int:
    return 366 if calendar.isleap(y) else 365


def _act_act_isda(d1: date, d2: date) -> float:
    if d1.year == d2.year:
        return (d2 - d1).days / _days_in_year(d1.year)
    first = (date(d1.year + 1, 1, 1) - d1).days / _days_in_year(d1.year)
    middle = d2.year - d1.year - 1
    last = (d2 - date(d2.year, 1, 1)).days / _days_in_year(d2.year)
    return first + middle + last


def year_fraction(
    dc: DayCount,
    d1: date,
    d2: date,
    *,
    ref_start: date | None = None,
    ref_end: date | None = None,
    freq: int | None = None,
) -> float:
    """Year fraction from ``d1`` to ``d2`` (``d2 >= d1``) under ``dc``."""
    if d2 < d1:
        raise ValueError(f"d2 {d2} precedes d1 {d1}")
    if dc is DayCount.ACT_360:
        return (d2 - d1).days / 360.0
    if dc is DayCount.ACT_365F:
        return (d2 - d1).days / 365.0
    if dc is DayCount.THIRTY_360_US:
        return days_30_360_us(d1, d2) / 360.0
    if dc is DayCount.THIRTY_E_360:
        return days_30e_360(d1, d2) / 360.0
    if dc is DayCount.ACT_ACT_ISDA:
        return _act_act_isda(d1, d2)
    if dc is DayCount.ACT_ACT_ICMA:
        if ref_start is None or ref_end is None or not freq:
            raise ValueError("ACT/ACT-ICMA needs ref_start, ref_end and freq")
        ref_days = (ref_end - ref_start).days
        if ref_days <= 0:
            raise ValueError("ACT/ACT-ICMA reference period must be positive")
        return (d2 - d1).days / (freq * ref_days)
    raise ValueError(f"unsupported day count {dc}")
