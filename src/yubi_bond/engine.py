"""Batch pricing engine: trades in -> results out, one row never poisons the batch."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

import numpy as np

from . import kernel
from .bond import BondTerms, TermSheetError
from .cashflows import CashflowPlan, build_plan


@dataclass(frozen=True)
class Trade:
    terms: BondTerms
    settle: date
    mode: str       # "yield": value is a YTM (decimal) -> price;  "price": value is a clean price -> YTM
    value: float

    def __post_init__(self) -> None:
        if self.mode not in ("yield", "price"):
            raise TermSheetError(f"{self.terms.bond_id}: mode must be 'yield' or 'price'")
        if not math.isfinite(self.value):
            raise TermSheetError(f"{self.terms.bond_id}: value must be finite")


FIELDS = ("bond_id", "status", "clean", "dirty", "accrued", "ytm",
          "mod_duration", "macaulay_duration", "convexity", "dv01", "error")


_STATUS_TEXT = {
    "no_solution": "price is not attainable by any yield in (-90%, 500%)",
    "yield_out_of_range": "yield must lie inside (-90%, 500%)",
}


def _err(bond_id: str, msg: str, status: str = "error") -> dict:
    if bond_id and msg.startswith(bond_id + ": "):
        msg = msg[len(bond_id) + 2:]
    row = {k: "" for k in FIELDS}
    row.update(bond_id=bond_id, status=status, error=msg)
    return row


def price_trades(items: list) -> list[dict]:
    """``items`` holds Trade objects or Exceptions (rows that failed to parse).

    Output order equals input order. Deterministic: no randomness, no
    dependence on batch composition (each bond's result is a pure function
    of its own terms; verified by test_result_is_independent_of_batch_composition_and_order).
    """
    out: list[dict | None] = [None] * len(items)
    plans: list[CashflowPlan] = []
    valid: list[tuple[int, Trade]] = []
    for i, it in enumerate(items):
        if isinstance(it, Exception):
            out[i] = _err(getattr(it, "bond_id", ""), str(it))
            continue
        try:
            plans.append(build_plan(it.terms, it.settle))
            valid.append((i, it))
        except (TermSheetError, ValueError) as exc:
            out[i] = _err(it.terms.bond_id, str(exc))
    if valid:
        b = kernel.Batch.from_plans(plans)
        vals = np.array([t.value for _, t in valid])
        is_yield = np.array([t.mode == "yield" for _, t in valid])
        y = np.where(is_yield, vals, np.nan)
        status = np.array(["ok"] * len(valid), dtype=object)
        # yield inputs must lie inside the supported domain
        bad_y = is_yield & ~((y > kernel.Y_LO) & (y < kernel.Y_HI))
        status[bad_y] = "yield_out_of_range"
        want = ~is_yield
        if want.any():
            idx = np.flatnonzero(want)
            sub = _subset(b, plans, idx)
            solved, ok = kernel.yield_from_dirty(sub, vals[idx] + sub.accrued)
            y[idx] = solved
            status[idx[~ok]] = "no_solution"
        good = np.isfinite(y) & (status == "ok")
        y_safe = np.where(good, y, 0.05)
        dirty, mod, mac, conv, dv01 = kernel.risk_from_yield(b, y_safe)
        for j, (i, t) in enumerate(valid):
            if not good[j]:
                out[i] = _err(t.terms.bond_id, _STATUS_TEXT.get(status[j], str(status[j])), status[j])
                continue
            out[i] = {
                "bond_id": t.terms.bond_id, "status": "ok",
                "clean": float(dirty[j] - b.accrued[j]), "dirty": float(dirty[j]),
                "accrued": float(b.accrued[j]), "ytm": float(y[j]),
                "mod_duration": float(mod[j]), "macaulay_duration": float(mac[j]),
                "convexity": float(conv[j]), "dv01": float(dv01[j]), "error": "",
            }
    return out  # type: ignore[return-value]


def _subset(b: kernel.Batch, plans: list[CashflowPlan], idx: np.ndarray) -> kernel.Batch:
    return kernel.Batch.from_plans([plans[i] for i in idx])
