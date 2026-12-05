"""Shared seeded random-bond factory (no external property-testing dependency)."""

import random
from datetime import date, timedelta

from yubi_bond.bond import BondTerms
from yubi_bond.daycount import DayCount

ALL_DC = list(DayCount)


def random_case(rng: random.Random, i: int = 0):
    issue = date(2015, 1, 1) + timedelta(days=rng.randrange(0, 4000))
    if rng.random() < 0.25:
        issue = rng.choice([date(2020, 2, 29), date(2021, 1, 31), date(2022, 8, 31), date(2019, 2, 28)])
    years = rng.choice([1, 2, 3, 5, 7, 10, 20, 30])
    day = min(issue.day, 28) if rng.random() < 0.7 else issue.day
    try:
        maturity = date(issue.year + years, issue.month, day)
    except ValueError:
        maturity = date(issue.year + years, issue.month, 28)
    freq = rng.choice([1, 2, 4, 12])
    coupon = 0.0 if rng.random() < 0.1 else rng.uniform(0.005, 0.12)
    terms = BondTerms(f"R{i}", issue, maturity, coupon, freq, rng.choice(ALL_DC),
                      eom=rng.random() < 0.3)
    settle = issue + timedelta(days=rng.randrange(0, (maturity - issue).days))
    return terms, settle
