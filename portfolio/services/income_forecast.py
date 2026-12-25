"""Forecasted retirement income.

Each year is the household required distribution plus Social Security, minus
an estimated federal income tax. Social Security is an annual benefit in
today's dollars. It is included once the person reaches the claiming age on
December 31 of that year, then grows with inflation. With no birthdate, the
benefit is included every year of the projection.

Federal tax is the ordinary rate on the entire RMD and on 85% of Social
Security. It does not model the IRS worksheet, credits, or state tax.
"""

from __future__ import annotations

from datetime import date

from portfolio.services.rmd import calculate_age

# Retirees with other taxable income usually have 85% of benefits included.
SS_TAXABLE_FRACTION = 0.85

MAX_SS_ANNUAL = 250_000
MIN_SS_START_AGE = 62
MAX_SS_START_AGE = 70
DEFAULT_SS_START_AGE = 67


def forecast_income(
    years: list[dict],
    *,
    ss_annual_bill: float,
    ss_annual_akiko: float,
    ss_start_age_bill: int,
    ss_start_age_akiko: int,
    birthdate_bill: date | None,
    birthdate_akiko: date | None,
    inflation_pct: float,
    ordinary_tax_pct: float,
    as_of: date,
) -> dict:
    """Build one income row per withdrawal-projection year.

    ``years`` supplies ``calendar_year`` and ``rmd`` so this stays aligned
    with the safe-withdrawal schedule. Social Security does not change the
    portfolio balance.
    """
    rows = []
    for index, source in enumerate(years, start=1):
        calendar_year = int(source["calendar_year"])
        rmd = round(max(0.0, float(source.get("rmd") or 0.0)), 2)
        bill = _benefit(
            ss_annual_bill, ss_start_age_bill, birthdate_bill,
            calendar_year, inflation_pct, as_of,
        )
        akiko = _benefit(
            ss_annual_akiko, ss_start_age_akiko, birthdate_akiko,
            calendar_year, inflation_pct, as_of,
        )
        social_security = round(bill + akiko, 2)
        gross = round(rmd + social_security, 2)
        rmd_tax = round(rmd * ordinary_tax_pct / 100.0, 2)
        ss_tax = round(social_security * SS_TAXABLE_FRACTION * ordinary_tax_pct / 100.0, 2)
        federal_tax = round(rmd_tax + ss_tax, 2)
        rows.append({
            "year": index,
            "calendar_year": calendar_year,
            "rmd": rmd,
            "social_security": social_security,
            "social_security_bill": bill,
            "social_security_akiko": akiko,
            "gross": gross,
            "rmd_tax": rmd_tax,
            "social_security_tax": ss_tax,
            "federal_tax": federal_tax,
            "net": round(gross - federal_tax, 2),
        })

    return {
        "rows": rows,
        "assumptions": {
            "ss_annual_bill": ss_annual_bill,
            "ss_annual_akiko": ss_annual_akiko,
            "ss_start_age_bill": ss_start_age_bill,
            "ss_start_age_akiko": ss_start_age_akiko,
            "inflation_pct": inflation_pct,
            "ordinary_tax_pct": ordinary_tax_pct,
            "ss_taxable_fraction": SS_TAXABLE_FRACTION,
        },
    }


def _benefit(
    annual: float,
    start_age: int,
    birthdate: date | None,
    calendar_year: int,
    inflation_pct: float,
    as_of: date,
) -> float:
    """Inflated annual benefit for one person, or 0 before claiming age."""
    elapsed = calendar_year - (as_of.year + 1)
    if elapsed < 0:
        elapsed = 0
    amount = float(annual) * (1 + inflation_pct / 100.0) ** elapsed
    if birthdate is not None:
        age = calculate_age(birthdate, date(calendar_year, 12, 31))
        if age < start_age:
            return 0.0
    return round(amount, 2)
