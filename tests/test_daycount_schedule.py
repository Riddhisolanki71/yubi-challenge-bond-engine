import random
from datetime import date

import pytest

from yubi_bond.calendars import BusinessCalendar, BusinessDayConvention
from yubi_bond.daycount import DayCount, days_30_360_us, days_30e_360, year_fraction
from yubi_bond.schedule import add_months, build_periods, live_periods
from helpers import random_case


# ---------------- day counts ----------------
def test_30_360_us_known_values():
    assert days_30_360_us(date(2020, 1, 31), date(2020, 3, 31)) == 60          # 31->30 both
    assert days_30_360_us(date(2021, 2, 28), date(2021, 3, 31)) == 30          # Feb EOM: d1->30, then d2 31->30
    assert days_30_360_us(date(2020, 2, 29), date(2020, 8, 31)) == 180
    assert days_30_360_us(date(2021, 2, 28), date(2021, 2, 28)) == 0
    assert days_30_360_us(date(2020, 1, 30), date(2020, 7, 30)) == 180


def test_30e_360_known_values():
    assert days_30e_360(date(2020, 1, 31), date(2020, 3, 31)) == 60
    assert days_30e_360(date(2020, 2, 29), date(2020, 3, 31)) == 31            # Feb 29 NOT forced to 30 in 30E


def test_act_conventions():
    d1, d2 = date(2020, 1, 1), date(2021, 1, 1)
    assert year_fraction(DayCount.ACT_360, d1, d2) == 366 / 360
    assert year_fraction(DayCount.ACT_365F, d1, d2) == 366 / 365
    assert year_fraction(DayCount.ACT_ACT_ISDA, d1, d2) == pytest.approx(1.0, abs=1e-15)


def test_act_act_isda_spans_leap_boundary():
    # 2019-07-01 -> 2020-07-01 : (184/365) + (182/366)
    yf = year_fraction(DayCount.ACT_ACT_ISDA, date(2019, 7, 1), date(2020, 7, 1))
    assert yf == pytest.approx(184 / 365 + 182 / 366, abs=1e-15)


def test_act_act_icma_needs_reference_period_and_is_half_for_regular_semiannual():
    yf = year_fraction(DayCount.ACT_ACT_ICMA, date(2020, 1, 15), date(2020, 7, 15),
                       ref_start=date(2020, 1, 15), ref_end=date(2020, 7, 15), freq=2)
    assert yf == pytest.approx(0.5)
    with pytest.raises(ValueError):
        year_fraction(DayCount.ACT_ACT_ICMA, date(2020, 1, 15), date(2020, 7, 15))


def test_reverse_dates_rejected_and_unknown_convention():
    with pytest.raises(ValueError):
        year_fraction(DayCount.ACT_360, date(2020, 2, 1), date(2020, 1, 1))
    with pytest.raises(ValueError):
        DayCount.parse("ACT/999")
    assert DayCount.parse("act/act") is DayCount.ACT_ACT_ICMA


# ---------------- schedules ----------------
def test_month_end_anchor_does_not_drift():
    ps = build_periods(date(2020, 8, 31), date(2022, 8, 31), 2)
    ends = [p.acc_end for p in ps]
    assert ends == [date(2021, 2, 28), date(2021, 8, 31), date(2022, 2, 28), date(2022, 8, 31)]


def test_leap_day_maturity():
    ps = build_periods(date(2019, 8, 29), date(2020, 2, 29), 2)
    assert [p.acc_end for p in ps] == [date(2020, 2, 29)]
    assert add_months(date(2020, 2, 29), -12, eom=False) == date(2019, 2, 28)


def test_eom_flag_pins_to_month_end():
    # maturity 2022-02-28 (month-end); with EOM the 6m-back date is Aug 31, without it Aug 28
    with_eom = build_periods(date(2021, 1, 1), date(2022, 2, 28), 2, eom=True)
    without = build_periods(date(2021, 1, 1), date(2022, 2, 28), 2, eom=False)
    assert with_eom[1].acc_end == date(2021, 8, 31)
    assert without[1].acc_end == date(2021, 8, 28)


def test_short_first_stub_flagged_and_reference_period_is_full():
    ps = build_periods(date(2020, 3, 10), date(2022, 1, 15), 2)
    first = ps[0]
    assert first.is_stub and first.acc_start == date(2020, 3, 10)
    assert (first.ref_start, first.ref_end) == (date(2019, 7, 15), date(2020, 1, 15)) or \
           first.ref_end == first.acc_end
    assert all(not p.is_stub for p in ps[1:])


def test_periods_are_contiguous_and_cover_issue_to_maturity():
    rng = random.Random(1)
    for i in range(300):
        t, _ = random_case(rng, i)
        ps = build_periods(t.issue, t.maturity, t.freq, t.eom)
        assert ps[0].acc_start == t.issue and ps[-1].acc_end == t.maturity
        for a, b in zip(ps, ps[1:]):
            assert a.acc_end == b.acc_start
            assert a.acc_start < a.acc_end


def test_live_periods_equal_filtered_full_schedule_randomised():
    rng = random.Random(2)
    for i in range(600):
        t, settle = random_case(rng, i)
        full = [p for p in build_periods(t.issue, t.maturity, t.freq, t.eom) if p.acc_end > settle]
        live = live_periods(t.issue, t.maturity, t.freq, settle, t.eom)
        strip = lambda ps: [(p.acc_start, p.acc_end, p.ref_start, p.ref_end, p.pay_date) for p in ps]
        assert strip(full) == strip(live), (t, settle)


@pytest.mark.parametrize("bad", [0, 5, 7, -1])
def test_invalid_frequency_rejected(bad):
    with pytest.raises(ValueError):
        build_periods(date(2020, 1, 1), date(2025, 1, 1), bad)


def test_maturity_not_after_issue_rejected():
    with pytest.raises(ValueError):
        build_periods(date(2020, 1, 1), date(2020, 1, 1), 2)


def test_business_day_adjustment():
    cal = BusinessCalendar(holidays=frozenset({date(2021, 3, 1)}))
    sat = date(2021, 2, 27)
    assert cal.adjust(sat, BusinessDayConvention.FOLLOWING) == date(2021, 3, 2)   # Mon is a holiday
    assert cal.adjust(sat, BusinessDayConvention.PRECEDING) == date(2021, 2, 26)
    # month-end Saturday: modified following must not roll into next month
    assert cal.adjust(date(2021, 7, 31), BusinessDayConvention.MODIFIED_FOLLOWING) == date(2021, 7, 30)  # Sat month-end
    assert cal.adjust(date(2021, 1, 30), BusinessDayConvention.MODIFIED_FOLLOWING) == date(2021, 1, 29)
    assert cal.adjust(sat, BusinessDayConvention.UNADJUSTED) == sat
