"""Unit tests for forecasted income (RMD + Social Security − federal tax)."""

from datetime import date

import pytest

from portfolio.services.income_forecast import forecast_income
from portfolio.services.settings import parse_ss_annual, parse_ss_start_age


def _years(*pairs):
    return [{"calendar_year": year, "rmd": rmd} for year, rmd in pairs]


def _forecast(**overrides):
    args = dict(
        ss_annual_bill=0,
        ss_annual_akiko=0,
        ss_start_age_bill=67,
        ss_start_age_akiko=67,
        birthdate_bill=None,
        birthdate_akiko=None,
        inflation_pct=0,
        ordinary_tax_pct=22,
        as_of=date(2026, 6, 1),
    )
    args.update(overrides)
    years = args.pop("years")
    return forecast_income(years, **args)


def test_rmd_is_taxed_at_the_full_ordinary_rate():
    row = _forecast(years=_years((2027, 10_000)), ordinary_tax_pct=22)["rows"][0]
    assert row["rmd"] == 10_000
    assert row["social_security"] == 0
    assert row["gross"] == 10_000
    assert row["rmd_tax"] == 2_200
    assert row["social_security_tax"] == 0
    assert row["federal_tax"] == 2_200
    assert row["net"] == 7_800


def test_social_security_taxes_85_percent_at_the_ordinary_rate():
    row = _forecast(
        years=_years((2027, 0)),
        ss_annual_bill=10_000,
        ordinary_tax_pct=20,
    )["rows"][0]
    assert row["social_security"] == 10_000
    assert row["social_security_bill"] == 10_000
    assert row["social_security_tax"] == 1_700
    assert row["federal_tax"] == 1_700
    assert row["net"] == 8_300


def test_both_people_are_added_before_tax():
    row = _forecast(
        years=_years((2027, 10_000)),
        ss_annual_bill=24_000,
        ss_annual_akiko=16_000,
        ordinary_tax_pct=22,
    )["rows"][0]
    assert row["social_security"] == 40_000
    assert row["gross"] == 50_000
    assert row["rmd_tax"] == 2_200
    assert row["social_security_tax"] == 7_480
    assert row["federal_tax"] == 9_680
    assert row["net"] == 40_320


def test_benefit_starts_the_year_claiming_age_is_reached_and_then_inflates():
    rows = _forecast(
        years=_years((2027, 0), (2028, 0), (2029, 0)),
        ss_annual_bill=10_000,
        ss_start_age_bill=67,
        birthdate_bill=date(1962, 1, 1),
        inflation_pct=10,
    )["rows"]
    # Dec 31 2027 age 65, 2028 age 66, 2029 age 67. Two years of inflation by then.
    assert [row["social_security_bill"] for row in rows] == [0.0, 0.0, 12_100.0]


def test_already_past_claiming_age_uses_todays_dollars_in_year_one():
    rows = _forecast(
        years=_years((2027, 0), (2028, 0)),
        ss_annual_akiko=20_000,
        ss_start_age_akiko=62,
        birthdate_akiko=date(1950, 1, 1),
        inflation_pct=3,
    )["rows"]
    assert rows[0]["social_security_akiko"] == 20_000
    assert rows[1]["social_security_akiko"] == 20_600


def test_missing_birthdate_includes_the_benefit_every_year():
    rows = _forecast(
        years=_years((2027, 0), (2028, 0)),
        ss_annual_bill=10_000,
        ss_start_age_bill=70,
        inflation_pct=0,
    )["rows"]
    assert rows[0]["social_security"] == 10_000
    assert rows[1]["social_security"] == 10_000


@pytest.mark.parametrize("raw, expected", [(0, "0.0"), (15000, "15000.0"), ("$24,000", "24000.0")])
def test_parse_ss_annual_valid(raw, expected):
    assert parse_ss_annual(raw, "Bill's Social Security") == expected


@pytest.mark.parametrize("raw", [None, True, "", "abc", -1, 250_001, float("nan")])
def test_parse_ss_annual_invalid(raw):
    with pytest.raises(ValueError):
        parse_ss_annual(raw, "Bill's Social Security")


@pytest.mark.parametrize("raw", [62, 67, "70", 70.0])
def test_parse_ss_start_age_valid(raw):
    assert parse_ss_start_age(raw, "Bill's claiming age") in {"62", "67", "70"}


@pytest.mark.parametrize("raw", [61, 71, 67.5, "nope", None])
def test_parse_ss_start_age_invalid(raw):
    with pytest.raises(ValueError):
        parse_ss_start_age(raw, "Bill's claiming age")
