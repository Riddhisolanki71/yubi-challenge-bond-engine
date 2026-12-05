"""Market-data layer: zero curve, curve pricing and z-spread."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np

from .cashflows import CashflowPlan


@dataclass(frozen=True)
class ZeroCurve:
    """Continuously-compounded zero rates, ACT/365F times.

    Interpolation is linear in zero rate (equivalently log-DF is piecewise
    smooth in t); flat zero-rate extrapolation outside the pillar range.
    """

    times: tuple[float, ...]
    rates: tuple[float, ...]

    def __post_init__(self) -> None:
        if len(self.times) != len(self.rates) or len(self.times) == 0:
            raise ValueError("curve needs equal-length, non-empty times and rates")
        if any(t <= 0 for t in self.times):
            raise ValueError("pillar times must be positive")
        if any(b <= a for a, b in zip(self.times, self.times[1:])):
            raise ValueError("pillar times must be strictly increasing")
        if not all(np.isfinite(self.rates)):
            raise ValueError("curve rates must be finite")

    def zero(self, t: np.ndarray) -> np.ndarray:
        return np.interp(t, self.times, self.rates)

    def df(self, t: np.ndarray, spread: float = 0.0) -> np.ndarray:
        t = np.asarray(t, dtype=float)
        return np.exp(-(self.zero(t) + spread) * t)


def curve_dirty_price(plan: CashflowPlan, settle: date, curve: ZeroCurve, spread: float = 0.0) -> float:
    t = np.array([(d - settle).days / 365.0 for d in plan.coupon_dates])
    return float(np.dot(plan.cashflows, curve.df(t, spread)))


def z_spread(plan: CashflowPlan, settle: date, curve: ZeroCurve, dirty_price: float) -> float:
    """Constant continuous spread s with PV(curve + s) = dirty_price (bisection)."""
    lo, hi = -0.5, 5.0
    if not (curve_dirty_price(plan, settle, curve, hi) <= dirty_price <= curve_dirty_price(plan, settle, curve, lo)):
        raise ValueError("price outside the range reachable by a z-spread in [-50%, 500%]")
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if curve_dirty_price(plan, settle, curve, mid) > dirty_price:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-15:
            break
    return 0.5 * (lo + hi)
