"""Slow, obviously-correct oracle in 60-digit ``decimal`` arithmetic.

Used only for parity testing and for the accuracy benchmark. It shares the
*cash-flow plan* (dates, weights) with the fast engine, but implements the
discounting, differentiation and root-finding with no numpy and no
floating-point, so it independently checks the kernel + solver.
"""

from __future__ import annotations

from decimal import Decimal, getcontext

from .cashflows import CashflowPlan

getcontext().prec = 60


def _d(x) -> Decimal:
    """Exact Decimal for a float's shortest repr; Decimals pass through untouched."""
    if isinstance(x, Decimal):
        return x
    return Decimal(repr(float(x)))


def dirty_from_yield(plan: CashflowPlan, y) -> Decimal:
    y = _d(y)
    f = Decimal(plan.freq)
    w = _d(plan.w)
    if plan.simple:
        return _d(plan.cashflows[0]) / (1 + w * y / f)
    base = 1 + y / f
    total = Decimal(0)
    for k, c in enumerate(plan.cashflows):
        total += _d(c) * (base ** (-(w + k)))
    return total


def clean_from_yield(plan: CashflowPlan, y) -> Decimal:
    return dirty_from_yield(plan, y) - _d(plan.accrued)


def yield_from_clean(plan: CashflowPlan, clean, lo="-0.9", hi="5") -> Decimal:
    target = _d(clean) + _d(plan.accrued)
    a, b = Decimal(lo), Decimal(hi)
    for _ in range(60):
        mid = (a + b) / 2
        if dirty_from_yield(plan, mid) > target:
            a = mid
        else:
            b = mid
    return (a + b) / 2
