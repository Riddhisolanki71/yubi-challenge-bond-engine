"""Business-day calendars and adjustment conventions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum


class BusinessDayConvention(str, Enum):
    UNADJUSTED = "UNADJUSTED"
    FOLLOWING = "FOLLOWING"
    MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
    PRECEDING = "PRECEDING"

    @classmethod
    def parse(cls, text: "str | BusinessDayConvention") -> "BusinessDayConvention":
        if isinstance(text, BusinessDayConvention):
            return text
        key = str(text).strip().upper().replace(" ", "_")
        aliases = {"MOD_FOLLOWING": "MODIFIED_FOLLOWING", "MODFOLLOWING": "MODIFIED_FOLLOWING",
                   "NONE": "UNADJUSTED", "": "UNADJUSTED"}
        key = aliases.get(key, key)
        try:
            return cls(key)
        except ValueError as exc:
            raise ValueError(f"unknown business-day convention: {text!r}") from exc


@dataclass(frozen=True)
class BusinessCalendar:
    """Weekend days (Mon=0) plus an explicit holiday set."""

    holidays: frozenset[date] = frozenset()
    weekend: tuple[int, ...] = (5, 6)

    def __post_init__(self) -> None:
        if len(set(self.weekend)) >= 7:
            raise ValueError("calendar has no business days")

    def is_business_day(self, d: date) -> bool:
        return d.weekday() not in self.weekend and d not in self.holidays

    def _following(self, d: date) -> date:
        while not self.is_business_day(d):
            d += timedelta(days=1)
        return d

    def _preceding(self, d: date) -> date:
        while not self.is_business_day(d):
            d -= timedelta(days=1)
        return d

    def adjust(self, d: date, convention: BusinessDayConvention) -> date:
        if convention is BusinessDayConvention.UNADJUSTED:
            return d
        if convention is BusinessDayConvention.FOLLOWING:
            return self._following(d)
        if convention is BusinessDayConvention.PRECEDING:
            return self._preceding(d)
        if convention is BusinessDayConvention.MODIFIED_FOLLOWING:
            f = self._following(d)
            return f if f.month == d.month else self._preceding(d)
        raise ValueError(f"unsupported convention {convention}")
