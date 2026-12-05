"""Numeric kernel: pure array maths over a CSR-flattened batch of cash-flow plans.

Every bond is reduced to ``M_i`` cash flows ``CF_k`` discounted as

    t_k = CF_k * (1 + c*y)^(-e_k)

with ``c = 1/f`` and ``e_k = w + k`` for ordinary bonds, and the single
simple-interest cash flow of a final-period bond folded into the same form
with ``c = w/f`` and ``e = 1``. Price and its first two derivatives therefore
come from one pass (``b = 1 + c*y``):

    P   = sum t_k
    P'  = sum -e c t_k / b
    P'' = sum  e (e+1) c^2 t_k / b^2

Segment sums use ``np.add.reduceat`` over the flat array (CSR layout), so a
book of 100k bonds is a handful of O(total cash flows) numpy passes. Each
bond's result depends only on its own cash flows (no cross-bond reductions),
which makes results independent of batch composition and order.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import chain
from typing import Sequence

import numpy as np

from .cashflows import CashflowPlan

Y_LO = -0.90   # lowest supported annual yield (-90 %)
Y_HI = 5.00    # highest supported annual yield (500 %)

_MAX_ITER = 100


@dataclass(frozen=True)
class Batch:
    n: int                 # number of bonds
    counts: np.ndarray     # cash flows per bond
    starts: np.ndarray     # offset of each bond in the flat arrays
    cf: np.ndarray         # flat cash flows
    e: np.ndarray          # flat discount exponents
    c: np.ndarray          # per-bond rate multiplier (1/f, or w/f for simple)
    c_flat: np.ndarray     # c repeated per cash flow
    accrued: np.ndarray    # per-bond accrued interest

    # Read-only aliases used by the benchmark's scalar baseline.
    @property
    def offsets(self) -> np.ndarray:
        return self.starts

    @property
    def expo(self) -> np.ndarray:
        return self.e

    @property
    def scale(self) -> np.ndarray:
        return self.c_flat

    @staticmethod
    def from_plans(plans: Sequence[CashflowPlan]) -> "Batch":
        n = len(plans)
        counts = np.fromiter((len(p.cashflows) for p in plans), dtype=np.int64, count=n)
        total = int(counts.sum())
        starts = np.cumsum(counts) - counts
        cf = np.fromiter(chain.from_iterable(p.cashflows for p in plans), dtype=float, count=total)
        w = np.fromiter((p.w for p in plans), dtype=float, count=n)
        f = np.fromiter((p.freq for p in plans), dtype=float, count=n)
        simple = np.fromiter((p.simple for p in plans), dtype=bool, count=n)
        accrued = np.fromiter((p.accrued for p in plans), dtype=float, count=n)
        k = np.arange(total, dtype=float) - np.repeat(starts, counts)
        e = np.where(np.repeat(simple, counts), 1.0, np.repeat(w, counts) + k)
        c = np.where(simple, w / f, 1.0 / f)
        return Batch(n, counts, starts, cf, e, c, np.repeat(c, counts), accrued)

    def select(self, mask: np.ndarray) -> "Batch":
        """Sub-batch of the bonds where ``mask`` is True (used to compact the solver's active set)."""
        fm = np.repeat(mask, self.counts)
        counts = self.counts[mask]
        starts = np.cumsum(counts) - counts
        return Batch(int(mask.sum()), counts, starts, self.cf[fm], self.e[fm],
                     self.c[mask], self.c_flat[fm], self.accrued[mask])


def _eval(b: Batch, y: np.ndarray, deriv: int = 2):
    """Return (P, P', P'', sum e*c*t) per bond. ``deriv`` < 2 skips the second derivative."""
    yb = np.repeat(y, b.counts)
    base = 1.0 + b.c_flat * yb
    with np.errstate(all="ignore"):
        t = b.cf * np.exp(-b.e * np.log(base))
        ect = b.e * b.c_flat * t
        p = np.add.reduceat(t, b.starts)
        a1 = np.add.reduceat(ect, b.starts)
        p1 = -np.add.reduceat(ect / base, b.starts)
        p2 = np.add.reduceat(ect * (b.e + 1.0) * b.c_flat / (base * base), b.starts) if deriv >= 2 else None
    return p, p1, p2, a1


def dirty_from_yield(b: Batch, y: np.ndarray) -> np.ndarray:
    """Dirty price per 100 face for annual yields ``y`` (decimal)."""
    if b.n == 0:
        return np.empty(0)
    return _eval(b, np.asarray(y, dtype=float), deriv=0)[0]


def risk_from_yield(b: Batch, y: np.ndarray):
    """Return (dirty, modified duration, Macaulay duration, convexity, DV01 per 100 face per 1 bp)."""
    if b.n == 0:
        z = np.empty(0)
        return z, z, z, z, z
    y = np.asarray(y, dtype=float)
    p, p1, p2, a1 = _eval(b, y)
    with np.errstate(all="ignore"):
        mac = a1 / p
        mod = mac / (1.0 + b.c * y)
        conv = p2 / p
    dv01 = -p1 * 1e-4
    return p, mod, mac, conv, dv01


def yield_from_dirty(b: Batch, target: np.ndarray, tol: float = 1e-13):
    """Solve P(y) = target for every bond. Returns (yield, ok).

    Price is strictly decreasing and convex in y, so the root is unique and
    bracketed by [Y_LO, Y_HI]. Newton steps that leave the current bracket
    are replaced by bisection (guaranteed convergence); converged bonds are
    compacted out of the active set. ``ok`` is False when the target price is
    unattainable inside the bracket or not a positive finite number.
    """
    target = np.asarray(target, dtype=float)
    out = np.full(b.n, np.nan)
    ok = np.zeros(b.n, dtype=bool)
    if b.n == 0:
        return out, ok
    ones = np.ones(b.n)
    with np.errstate(all="ignore"):
        p_lo = _eval(b, ones * Y_LO, deriv=0)[0]
        p_hi = _eval(b, ones * Y_HI, deriv=0)[0]
        feasible = np.isfinite(target) & (target > 0) & (target <= p_lo) & (target >= p_hi)
    if not feasible.any():
        return out, ok
    idx = np.flatnonzero(feasible)
    sub = b.select(feasible)
    tgt = target[idx]
    lo = np.full(sub.n, Y_LO)
    hi = np.full(sub.n, Y_HI)
    y = np.full(sub.n, 0.05)
    solved = np.full(sub.n, np.nan)
    live = np.arange(sub.n)               # positions in `sub` still iterating
    cur = sub
    for _ in range(_MAX_ITER):
        p, p1, _p2, _a = _eval(cur, y[live], deriv=1)
        diff = p - tgt[live]
        # price decreasing in y: p > target -> yield too low
        lo_l = np.where(diff > 0, y[live], lo[live])
        hi_l = np.where(diff < 0, y[live], hi[live])
        lo[live], hi[live] = lo_l, hi_l
        done = (np.abs(diff) <= tol * np.maximum(1.0, tgt[live])) | ((hi_l - lo_l) <= 1e-15)
        if done.any():
            solved[live[done]] = y[live[done]]
        keep = ~done
        if not keep.any():
            live = live[:0]
            break
        with np.errstate(all="ignore"):
            newton = y[live] - diff / p1
        use = keep & np.isfinite(newton) & (newton > lo_l) & (newton < hi_l) & (p1 < 0)
        y_next = np.where(use, newton, 0.5 * (lo_l + hi_l))
        y[live] = np.where(keep, y_next, y[live])
        if not done.all() and done.any():
            live = live[keep]
            cur = sub.select(np.isin(np.arange(sub.n), live))
    good = np.isfinite(solved)
    out[idx[good]] = solved[good]
    ok[idx[good]] = True
    return out, ok
