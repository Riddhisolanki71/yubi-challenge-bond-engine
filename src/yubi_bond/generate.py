"""Seeded synthetic portfolio generator (also used as the out-of-sample stress source)."""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta

DAYCOUNTS = ["30/360US", "30E/360", "ACT/360", "ACT/365F", "ACT/ACT-ISDA", "ACT/ACT-ICMA"]
FREQS = [1, 2, 2, 2, 4, 12]


def generate(path: str, n: int, seed: int = 7, adversarial: bool = False) -> None:
    rng = random.Random(seed)
    base = date(2020, 1, 1)
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["bond_id", "issue", "maturity", "coupon", "freq", "daycount",
                    "settle", "mode", "value", "eom"])
        for i in range(n):
            issue = base + timedelta(days=rng.randrange(0, 2500))
            if adversarial and rng.random() < 0.3:  # month-end / leap-day anchored issues
                issue = rng.choice([date(2020, 2, 29), date(2021, 1, 31), date(2022, 8, 31), date(2023, 2, 28)])
            years = rng.choice([1, 2, 3, 5, 7, 10, 15, 20, 30])
            maturity = date(issue.year + years, issue.month, min(issue.day, 28))
            if adversarial and rng.random() < 0.3:
                maturity = date(issue.year + years, 2, 28)
            freq = rng.choice(FREQS)
            coupon = 0.0 if rng.random() < 0.05 else round(rng.uniform(0.005, 0.14), 5)
            span = (maturity - issue).days
            settle = issue + timedelta(days=rng.randrange(0, max(1, span - 1)))
            if adversarial and rng.random() < 0.2:
                settle = issue  # settle exactly on issue
            if rng.random() < 0.5:
                mode, value = "yield", round(rng.uniform(0.0, 0.18), 6)
            else:
                # realistic price band: it narrows as the bond approaches maturity
                years_left = (maturity - settle).days / 365.0
                spread = 35.0 * min(1.0, years_left / 3.0) + 1.0
                mode, value = "price", round(100.0 + rng.uniform(-spread, 0.8 * spread), 4)
            row = [f"B{i:07d}", issue, maturity, coupon, freq, rng.choice(DAYCOUNTS),
                   settle, mode, value, int(rng.random() < 0.2)]
            if adversarial and i % 97 == 13:  # ~1% deliberately corrupt rows (must be isolated, not fatal)
                kind = (i // 97) % 5
                if kind == 0:
                    row[1] = "2020-13-45"           # impossible date
                elif kind == 1:
                    row[4] = 0                      # zero coupon frequency
                elif kind == 2:
                    row[5] = "ACT/999"              # unknown day count
                elif kind == 3:
                    row[8] = "NaN"                  # non-finite value
                else:
                    row[6] = row[2]                 # settlement on maturity
            w.writerow(row)
