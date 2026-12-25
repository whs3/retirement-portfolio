"""App settings helpers (key-value store in SQLite)."""

import math
from datetime import date, datetime

from portfolio.db import get_db
from portfolio.services.income_forecast import (
    DEFAULT_SS_START_AGE,
    MAX_SS_ANNUAL,
    MAX_SS_START_AGE,
    MIN_SS_START_AGE,
)
from portfolio.services.withdrawal import MAX_YEARS

PRICE_REFRESH_KEY = "price_refresh_minutes"
DEFAULT_PRICE_REFRESH_MINUTES = 15
MAX_PRICE_REFRESH_MINUTES = 1440  # 24 hours

# Owners are a fixed set hardcoded throughout the UI (Akiko/Bill/Joint); only
# the two individual owners can hold a birthdate for RMD purposes.
BIRTHDATE_KEYS = {"birthdate_bill", "birthdate_akiko"}

WITHDRAWAL_RATE_KEYS = {
    "withdrawal_rate",
    "withdrawal_return_rate",
    "withdrawal_inflation_rate",
}
WITHDRAWAL_YEARS_KEY = "withdrawal_years"

# Illustrative defaults. The Planning page shows them and the user can change them.
TAX_RATE_ORDINARY_KEY = "tax_rate_ordinary"
TAX_RATE_GAINS_KEY = "tax_rate_gains"
TAX_RATE_KEYS = {TAX_RATE_ORDINARY_KEY, TAX_RATE_GAINS_KEY}
DEFAULT_ORDINARY_TAX_PCT = 22.0
DEFAULT_GAINS_TAX_PCT = 15.0

DRIFT_THRESHOLD_KEY = "drift_threshold_pts"
DEFAULT_DRIFT_THRESHOLD_PTS = 5.0
MAX_DRIFT_THRESHOLD_PTS = 50.0

# Annual Social Security benefits in today's dollars, plus the age each
# person starts. Empty or unset means no benefit / the default claiming age.
SS_ANNUAL_KEYS = {"ss_annual_bill", "ss_annual_akiko"}
SS_START_AGE_KEYS = {"ss_start_age_bill", "ss_start_age_akiko"}

ALLOWED_SETTINGS = (
    {"fmp_api_key", PRICE_REFRESH_KEY}
    | BIRTHDATE_KEYS
    | WITHDRAWAL_RATE_KEYS
    | TAX_RATE_KEYS
    | SS_ANNUAL_KEYS
    | SS_START_AGE_KEYS
    | {WITHDRAWAL_YEARS_KEY, DRIFT_THRESHOLD_KEY}
)

_MIN_BIRTH_YEAR = 1900


def parse_birthdate(value) -> str:
    """Validate a YYYY-MM-DD birthdate string. Empty string clears the setting."""
    if not isinstance(value, str):
        raise ValueError("Birthdate must be a string in YYYY-MM-DD format")
    value = value.strip()
    if value == "":
        return value
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError("Birthdate must be in YYYY-MM-DD format") from None
    if parsed > date.today():
        raise ValueError("Birthdate cannot be in the future")
    if parsed.year < _MIN_BIRTH_YEAR:
        raise ValueError(f"Birthdate year must be {_MIN_BIRTH_YEAR} or later")
    return value


def parse_withdrawal_rate(value, field_name: str) -> str:
    """Percentage input (rate/return/inflation): 0-50, stored as a string."""
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field_name} must be a number") from None
    if math.isnan(n) or math.isinf(n):
        raise ValueError(f"{field_name} is not a valid number")
    if n < 0 or n > 50:
        raise ValueError(f"{field_name} must be between 0 and 50")
    return str(n)


def parse_withdrawal_years(value) -> str:
    try:
        as_float = float(value)
    except (TypeError, ValueError):
        raise ValueError("Projection years must be a number") from None
    if math.isnan(as_float) or math.isinf(as_float):
        raise ValueError("Projection years must be a number")
    years = int(as_float)
    if as_float != years:
        raise ValueError("Projection years must be a whole number")
    if years < 1 or years > MAX_YEARS:
        raise ValueError(f"Projection years must be between 1 and {MAX_YEARS}")
    return str(years)


def get_fmp_api_key() -> str:
    row = get_db().execute(
        "SELECT value FROM settings WHERE key='fmp_api_key'"
    ).fetchone()
    return row["value"] if row else ""


def get_owner_birthdates() -> dict[str, str | None]:
    """{"Bill": "1960-01-01" or None, "Akiko": ...}."""
    rows = get_db().execute(
        "SELECT key, value FROM settings WHERE key IN (?, ?)",
        tuple(BIRTHDATE_KEYS),
    ).fetchall()
    by_key = {r["key"]: r["value"] for r in rows if r["value"]}
    return {
        "Bill": by_key.get("birthdate_bill"),
        "Akiko": by_key.get("birthdate_akiko"),
    }


def parse_drift_threshold(value) -> str:
    """Percentage-point gap before a category is a Buy or a Sell. 0–50."""
    if isinstance(value, bool) or value is None:
        raise ValueError("Drift threshold must be a number of percentage points")
    if isinstance(value, str):
        value = value.strip()
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise ValueError("Drift threshold must be a number of percentage points") from None
    if math.isnan(n) or math.isinf(n):
        raise ValueError("Drift threshold is not a valid number")
    if n < 0 or n > MAX_DRIFT_THRESHOLD_PTS:
        raise ValueError(
            f"Drift threshold must be between 0 and {MAX_DRIFT_THRESHOLD_PTS:g}"
        )
    return str(n)


def get_drift_threshold_pts() -> float:
    row = get_db().execute(
        "SELECT value FROM settings WHERE key=?", (DRIFT_THRESHOLD_KEY,)
    ).fetchone()
    if not row or not row["value"]:
        return DEFAULT_DRIFT_THRESHOLD_PTS
    try:
        return float(parse_drift_threshold(row["value"]))
    except ValueError:
        return DEFAULT_DRIFT_THRESHOLD_PTS


def parse_ss_annual(value, field_name: str) -> str:
    """Annual Social Security benefit in dollars. 0 clears it."""
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{field_name} must be a dollar amount")
    if isinstance(value, str):
        value = value.strip().replace("$", "").replace(",", "")
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field_name} must be a dollar amount") from None
    if math.isnan(n) or math.isinf(n):
        raise ValueError(f"{field_name} is not a valid number")
    if n < 0 or n > MAX_SS_ANNUAL:
        raise ValueError(f"{field_name} must be between 0 and {MAX_SS_ANNUAL:,.0f}")
    return str(n)


def parse_ss_start_age(value, field_name: str) -> str:
    """Claiming age. Social Security's window is 62 through 70."""
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{field_name} must be a whole number of years")
    if isinstance(value, str):
        value = value.strip()
    try:
        as_float = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field_name} must be a whole number of years") from None
    if math.isnan(as_float) or math.isinf(as_float):
        raise ValueError(f"{field_name} must be a whole number of years")
    age = int(as_float)
    if as_float != age:
        raise ValueError(f"{field_name} must be a whole number of years")
    if age < MIN_SS_START_AGE or age > MAX_SS_START_AGE:
        raise ValueError(
            f"{field_name} must be between {MIN_SS_START_AGE} and {MAX_SS_START_AGE}"
        )
    return str(age)


def get_ss_assumptions() -> dict:
    """Persisted Social Security inputs. Unset benefit is 0; unset age is 67."""
    rows = get_db().execute(
        "SELECT key, value FROM settings WHERE key IN (?, ?, ?, ?)",
        (*SS_ANNUAL_KEYS, *SS_START_AGE_KEYS),
    ).fetchall()
    by_key = {r["key"]: r["value"] for r in rows}

    def _amount(key: str) -> float:
        raw = by_key.get(key)
        if raw is None or raw == "":
            return 0.0
        try:
            return float(parse_ss_annual(raw, key))
        except ValueError:
            return 0.0

    def _age(key: str) -> int:
        raw = by_key.get(key)
        if raw is None or raw == "":
            return DEFAULT_SS_START_AGE
        try:
            return int(parse_ss_start_age(raw, key))
        except ValueError:
            return DEFAULT_SS_START_AGE

    return {
        "ss_annual_bill": _amount("ss_annual_bill"),
        "ss_annual_akiko": _amount("ss_annual_akiko"),
        "ss_start_age_bill": _age("ss_start_age_bill"),
        "ss_start_age_akiko": _age("ss_start_age_akiko"),
    }


def get_tax_assumptions() -> dict:
    """Ordinary and long-term-gains rates used to estimate spendable withdrawals."""
    rows = get_db().execute(
        "SELECT key, value FROM settings WHERE key IN (?, ?)",
        (TAX_RATE_ORDINARY_KEY, TAX_RATE_GAINS_KEY),
    ).fetchall()
    by_key = {r["key"]: r["value"] for r in rows}

    def _rate(key: str, default: float) -> float:
        raw = by_key.get(key)
        if raw is None or raw == "":
            return default
        try:
            return float(parse_withdrawal_rate(raw, key))
        except ValueError:
            return default

    return {
        "tax_rate_ordinary": _rate(TAX_RATE_ORDINARY_KEY, DEFAULT_ORDINARY_TAX_PCT),
        "tax_rate_gains": _rate(TAX_RATE_GAINS_KEY, DEFAULT_GAINS_TAX_PCT),
    }


def get_withdrawal_assumptions() -> dict:
    """Persisted calculator inputs, with sensible defaults when unset."""
    rows = get_db().execute(
        "SELECT key, value FROM settings WHERE key IN (?, ?, ?, ?)",
        (*WITHDRAWAL_RATE_KEYS, WITHDRAWAL_YEARS_KEY),
    ).fetchall()
    by_key = {r["key"]: r["value"] for r in rows}
    return {
        "withdrawal_rate": float(by_key.get("withdrawal_rate", 4)),
        "withdrawal_return_rate": float(by_key.get("withdrawal_return_rate", 6)),
        "withdrawal_inflation_rate": float(by_key.get("withdrawal_inflation_rate", 3)),
        "withdrawal_years": int(by_key.get(WITHDRAWAL_YEARS_KEY, 30)),
    }


def parse_price_refresh_minutes(value) -> int:
    """Return a whole-minute interval. 0 means auto-refresh is off."""
    if isinstance(value, bool) or value is None:
        raise ValueError("Refresh interval must be a number of minutes")
    if isinstance(value, str):
        value = value.strip()
    try:
        as_float = float(value)
    except (TypeError, ValueError):
        raise ValueError("Refresh interval must be a number of minutes") from None
    if math.isnan(as_float) or math.isinf(as_float):
        raise ValueError("Refresh interval must be a number of minutes")
    minutes = int(as_float)
    if as_float != minutes:
        raise ValueError("Refresh interval must be a whole number of minutes")
    if minutes < 0:
        raise ValueError("Refresh interval cannot be negative")
    if minutes > MAX_PRICE_REFRESH_MINUTES:
        raise ValueError(
            f"Refresh interval cannot exceed {MAX_PRICE_REFRESH_MINUTES} minutes"
        )
    return minutes


def get_price_refresh_minutes() -> int:
    """Stored interval, or the 15-minute default when unset/invalid."""
    row = get_db().execute(
        "SELECT value FROM settings WHERE key=?", (PRICE_REFRESH_KEY,)
    ).fetchone()
    if not row:
        return DEFAULT_PRICE_REFRESH_MINUTES
    try:
        return parse_price_refresh_minutes(row["value"])
    except ValueError:
        return DEFAULT_PRICE_REFRESH_MINUTES
