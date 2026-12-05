"""Bond term-sheet model with strict validation."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

from .calendars import BusinessDayConvention
from .daycount import DayCount
from .schedule import VALID_FREQUENCIES


class TermSheetError(ValueError):
    """Invalid or unsupported term sheet / trade input."""


@dataclass(frozen=True)
class BondTerms:
    """Fixed-coupon (or zero-coupon) bullet bond.

    ``coupon_rate`` is an annual rate as a decimal (0.0575 = 5.75 %). Cash
    flows and prices are quoted per 100 of face; ``redemption`` is the
    redemption amount per 100 (100 = par). Yields are annual nominal rates
    compounded ``freq`` times a year (street convention).
    """

    bond_id: str
    issue: date
    maturity: date
    coupon_rate: float
    freq: int = 2
    daycount: DayCount = DayCount.THIRTY_360_US
    face: float = 100.0
    redemption: float = 100.0
    eom: bool = False
    bdc: BusinessDayConvention = BusinessDayConvention.UNADJUSTED

    def __post_init__(self) -> None:
        bid = self.bond_id
        if not bid:
            raise TermSheetError("bond_id is empty")
        if self.freq not in VALID_FREQUENCIES:
            raise TermSheetError(f"{bid}: freq must be one of {VALID_FREQUENCIES}, got {self.freq}")
        if self.maturity <= self.issue:
            raise TermSheetError(f"{bid}: maturity must be after issue date")
        if not math.isfinite(self.coupon_rate) or not (0.0 <= self.coupon_rate <= 1.0):
            raise TermSheetError(f"{bid}: coupon must be a finite decimal in [0, 1], got {self.coupon_rate}")
        if not math.isfinite(self.face) or self.face <= 0:
            raise TermSheetError(f"{bid}: face must be positive")
        if not math.isfinite(self.redemption) or self.redemption <= 0:
            raise TermSheetError(f"{bid}: redemption must be positive")
