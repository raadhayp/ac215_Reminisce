"""Shared date helpers: strict parsing for family input and the life-period rule."""

from datetime import date

import pytest

from reminisce_common import dates
from reminisce_common.dates import REF_DATE, date_precision, life_period, parse_year, year_of


def test_year_of_is_lenient():
    assert year_of("1985-09-14") == 1985
    assert year_of(" 1970s") == 1970
    assert year_of("around then") is None


def test_parse_year_is_strict():
    assert parse_year("1970s") == 1970
    with pytest.raises(ValueError):
        parse_year("Sept 1985")


def test_life_period():
    today = date(2026, 10, 20)
    assert life_period("1956", 1948, today) == "childhood"
    assert life_period("1970", 1948, today) == "young_adult"
    assert life_period("1990", 1948, today) == "midlife"
    assert life_period("2019-12", 1951, today) == "recent"
    assert life_period(None, 1951, today) == "unknown"
    # young focal person: age decides, even for events in the last 10 years
    assert life_period("2016-07-26", 2004, today) == "childhood"
    assert life_period("2025-11", 2004, today) == "young_adult"


def test_life_period_ignores_the_calendar_date(monkeypatch):
    """Serving must label like training: the default is REF_DATE, never date.today()."""

    class Later(date):
        @classmethod
        def today(cls):
            return cls(2040, 1, 1)

    monkeypatch.setattr(dates, "date", Later)
    # 2017 is within 10 years of REF_DATE (2026) but not of 2040.
    assert life_period("2017", 1950) == life_period("2017", 1950, REF_DATE) == "recent"


def test_date_precision():
    assert [date_precision(d) for d in ["1970-10-10", "1970-10", "1970", "1970s", None, "x"]] == [
        "day",
        "month",
        "year",
        "decade",
        "unknown",
        "unknown",
    ]
