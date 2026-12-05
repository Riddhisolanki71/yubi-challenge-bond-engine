"""Price elasticity of demand.

Two complementary estimators from market data:

1. ``fit_constant_elasticity``: log-log OLS of quantity on price,
   Q(P) = Q0 * P^(-e); returns e (>0 for a normal downward-sloping curve),
   Q0 and R^2.
2. ``OrderBook``: empirical demand from limit orders (uniform-price
   auction). ``clearing_price(size)`` is the highest price at which
   cumulative demand >= size; ``arc_elasticity`` measures the demand
   response around any price from the actual step curve.

Also ``price_yield_elasticity``: %dP / %dy = -ModDur * y, linking the
bond's own rate sensitivity to demand shifts.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class ElasticityFit:
    q0: float
    elasticity: float   # e in Q = q0 * P^-e
    r2: float

    def demand(self, price: float) -> float:
        return self.q0 * price ** (-self.elasticity)

    def price_for_quantity(self, qty: float) -> float:
        if qty <= 0:
            raise ValueError("quantity must be positive")
        if self.elasticity <= 0:
            raise ValueError("demand curve is not downward sloping")
        return (self.q0 / qty) ** (1.0 / self.elasticity)

    def revenue_maximising(self) -> str:
        """Revenue P*Q = q0*P^(1-e): rises with price iff e < 1 (inelastic)."""
        e = self.elasticity
        return "inelastic: raising price raises revenue" if e < 1 else (
            "unit-elastic: revenue flat in price" if e == 1 else "elastic: lowering price raises revenue")


def fit_constant_elasticity(prices, quantities) -> ElasticityFit:
    p = np.asarray(prices, dtype=float)
    q = np.asarray(quantities, dtype=float)
    if p.shape != q.shape or p.ndim != 1 or p.size < 3:
        raise ValueError("need >= 3 matching (price, quantity) observations")
    if np.any(p <= 0) or np.any(q <= 0) or not (np.all(np.isfinite(p)) and np.all(np.isfinite(q))):
        raise ValueError("prices and quantities must be positive and finite")
    if np.ptp(np.log(p)) == 0:
        raise ValueError("prices are all identical; elasticity is not identified")
    x, y = np.log(p), np.log(q)
    slope, intercept = np.polyfit(x, y, 1)
    resid = y - (slope * x + intercept)
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = 1.0 if ss_tot == 0 else 1.0 - float(np.sum(resid ** 2)) / ss_tot
    return ElasticityFit(q0=float(np.exp(intercept)), elasticity=float(-slope), r2=r2)


@dataclass(frozen=True)
class OrderBook:
    """Buy orders (limit_price, quantity)."""

    limits: tuple[float, ...]
    quantities: tuple[float, ...]

    def __post_init__(self) -> None:
        if len(self.limits) != len(self.quantities) or not self.limits:
            raise ValueError("order book needs equal-length non-empty arrays")
        if any(q <= 0 for q in self.quantities) or any(l <= 0 for l in self.limits):
            raise ValueError("limits and quantities must be positive")

    def demand(self, price: float) -> float:
        l = np.asarray(self.limits)
        q = np.asarray(self.quantities)
        return float(q[l >= price].sum())

    def clearing_price(self, size: float) -> float:
        """Highest price at which cumulative demand covers ``size``."""
        if size <= 0:
            raise ValueError("size must be positive")
        l = np.asarray(self.limits)
        q = np.asarray(self.quantities)
        order = np.argsort(-l, kind="stable")
        cum = np.cumsum(q[order])
        idx = int(np.searchsorted(cum, size, side="left"))
        if idx >= len(cum):
            raise ValueError("order book cannot cover requested size")
        return float(l[order][idx])

    def arc_elasticity(self, p1: float, p2: float) -> float:
        """Midpoint (arc) elasticity between two prices from the step curve."""
        if p1 <= 0 or p2 <= 0 or p1 == p2:
            raise ValueError("need two distinct positive prices")
        q1, q2 = self.demand(p1), self.demand(p2)
        if q1 + q2 == 0:
            raise ValueError("no demand at either price")
        return -((q2 - q1) / ((q1 + q2) / 2.0)) / ((p2 - p1) / ((p1 + p2) / 2.0))


def price_yield_elasticity(mod_duration: float, ytm: float) -> float:
    """%change in price per %change in yield (negative for plain bonds)."""
    return -mod_duration * ytm
