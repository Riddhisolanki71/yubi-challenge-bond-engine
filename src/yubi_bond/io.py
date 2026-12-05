"""CSV input/output. Bad rows become per-row errors; bad files raise."""

from __future__ import annotations

import csv
from datetime import date
from typing import Iterable

from .bond import BondTerms, TermSheetError
from .calendars import BusinessDayConvention
from .daycount import DayCount
from .engine import FIELDS, Trade

REQUIRED = ("bond_id", "issue", "maturity", "coupon", "freq", "daycount", "settle", "mode", "value")


def _date(s: str, name: str) -> date:
    try:
        return date.fromisoformat(s.strip())
    except ValueError as exc:
        raise TermSheetError(f"{name}: invalid ISO date {s!r}") from exc


def _float(s: str, name: str) -> float:
    try:
        return float(s)
    except (TypeError, ValueError) as exc:
        raise TermSheetError(f"{name}: invalid number {s!r}") from exc


class RowError(TermSheetError):
    """A row that could not be parsed/validated; keeps the bond id so the output row stays attributable."""

    def __init__(self, bond_id: str, message: str) -> None:
        super().__init__(message)
        self.bond_id = bond_id


def _strip_id(bid: str, msg: str) -> str:
    return msg[len(bid) + 2:] if bid and msg.startswith(bid + ": ") else msg


def parse_row(row: dict) -> Trade:
    bid = (row.get("bond_id") or "").strip()
    if not bid:
        raise RowError("", "bond_id is empty")
    try:
        freq_f = _float(row["freq"], "freq")
        if freq_f != int(freq_f):
            raise TermSheetError(f"{bid}: freq must be an integer")
        terms = BondTerms(
            bond_id=bid,
            issue=_date(row["issue"], "issue"),
            maturity=_date(row["maturity"], "maturity"),
            coupon_rate=_float(row["coupon"], "coupon"),
            freq=int(freq_f),
            daycount=DayCount.parse(row["daycount"]),
            face=_float(row.get("face") or "100", "face"),
            redemption=_float(row.get("redemption") or "100", "redemption"),
            eom=(row.get("eom") or "").strip().lower() in ("1", "true", "yes", "y"),
            bdc=BusinessDayConvention.parse(row.get("bdc") or "UNADJUSTED"),
        )
        return Trade(terms, _date(row["settle"], "settle"),
                     (row["mode"] or "").strip().lower(), _float(row["value"], "value"))
    except ValueError as exc:  # TermSheetError is a ValueError; DayCount/bdc parse errors too
        raise RowError(bid, _strip_id(bid, str(exc))) from exc


def read_trades(path: str) -> list:
    """Return Trade objects, with an Exception object in place of unparseable rows."""
    with open(path, newline="") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in REQUIRED if c not in (reader.fieldnames or [])]
        if missing:
            raise TermSheetError(f"input file is missing required columns: {missing}")
        items = []
        for row in reader:
            try:
                items.append(parse_row(row))
            except RowError as exc:
                items.append(exc)
            except (TermSheetError, KeyError) as exc:
                bid = (row.get("bond_id") or "").strip()
                items.append(RowError(bid, f"missing or invalid field: {exc}"))
        return items


def write_results(path: str, rows: Iterable[dict]) -> None:
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: (repr(r[k]) if isinstance(r[k], float) else r[k]) for k in FIELDS})
