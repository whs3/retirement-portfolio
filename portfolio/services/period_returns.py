"""Investment gain over the ranges shown at the top of the dashboard.

Each figure is the change in portfolio value minus deposits and withdrawals,
the same ``period_return`` the Performance page uses. The comparison point
is a stored daily snapshot:

- Last day, week, month, and year start at the latest snapshot on or before
  that date, so a weekend or holiday still compares with the previous close.
- Year to date starts at the first snapshot on or after January 1, matching
  the Performance page's YTD slice.
- When history does not reach the requested date, the earliest snapshot is
  used and ``partial`` is true. ``partial`` is also true when that snapshot
  is more than a few days older than the requested date (the app was not
  recording every day). A period with no earlier snapshot is
  ``available: false``.
"""

from __future__ import annotations

from datetime import date, timedelta

from portfolio.db import get_db
from portfolio.services.cash_flows import list_cash_flows, period_return

_PERIODS = (
    ("day", "Last Day"),
    ("week", "Last Week"),
    ("month", "Last Month"),
    ("year", "Last Year"),
    ("ytd", "Year to Date"),
)

# How many days before the anchor still counts as that period. A Monday
# compares with Friday (2 days before Sunday's anchor). A longer hole means
# the card is partial and shows the actual snapshot date.
_GAP_DAYS = {"day": 3, "week": 4, "month": 7, "year": 14}


def portfolio_period_returns() -> dict:
    """Gain and time-weighted percent for each dashboard period.

    The end of every period is the latest snapshot. ``GET /api/portfolio/returns``
    captures today's snapshot first so that end value matches the holdings total.
    """
    db = get_db()
    rows = db.execute(
        "SELECT date, total_value FROM portfolio_snapshots ORDER BY date ASC"
    ).fetchall()
    if not rows:
        return {
            "as_of": None,
            "periods": [_blank(key, label) for key, label in _PERIODS],
        }

    dates = [row["date"] for row in rows]
    values = [float(row["total_value"]) for row in rows]
    flows = list_cash_flows(db)
    as_of = date.fromisoformat(dates[-1])
    return {
        "as_of": dates[-1],
        "periods": [
            _one_period(key, label, dates, values, flows, as_of)
            for key, label in _PERIODS
        ],
    }


def _one_period(key, label, dates, values, flows, as_of: date) -> dict:
    anchor = _anchor(as_of, key).isoformat()
    start = _start_index(dates, anchor, ytd=(key == "ytd"))
    end = len(dates) - 1
    if start is None or dates[start] >= dates[end]:
        return _blank(key, label, end_date=dates[end])

    window_dates = dates[start:end + 1]
    window_values = values[start:end + 1]
    stats = period_return(window_dates, window_values, flows)
    return {
        "key": key,
        "label": label,
        "available": True,
        "partial": _is_partial(key, dates, anchor, window_dates[0]),
        "start_date": window_dates[0],
        "end_date": window_dates[-1],
        "start_value": round(window_values[0], 2),
        "end_value": round(window_values[-1], 2),
        **stats,
    }


def _start_index(dates: list[str], anchor: str, *, ytd: bool) -> int | None:
    if not dates:
        return None
    if ytd:
        for i, day in enumerate(dates):
            if day >= anchor:
                return i
        return None
    start = None
    for i, day in enumerate(dates):
        if day <= anchor:
            start = i
        else:
            break
    if start is not None:
        return start
    # Nothing on or before the anchor: the window begins at the first snapshot.
    return 0


def _is_partial(key: str, dates: list[str], anchor: str, start_date: str) -> bool:
    if dates[0] > anchor:
        return True
    if key == "ytd":
        return False
    gap_days = (date.fromisoformat(anchor) - date.fromisoformat(start_date)).days
    return gap_days > _GAP_DAYS[key]


def _anchor(as_of: date, key: str) -> date:
    if key == "day":
        return as_of - timedelta(days=1)
    if key == "week":
        return as_of - timedelta(days=7)
    if key == "month":
        return _shift_months(as_of, -1)
    if key == "year":
        return _shift_months(as_of, -12)
    if key == "ytd":
        return date(as_of.year, 1, 1)
    raise ValueError(key)


def _shift_months(day: date, months: int) -> date:
    """Move ``day`` by calendar months, clamping a short month (Jan 31 → Feb 28)."""
    month_index = day.month - 1 + months
    year = day.year + month_index // 12
    month = month_index % 12 + 1
    if month == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month + 1, 1)
    last_day = (next_month - timedelta(days=1)).day
    return date(year, month, min(day.day, last_day))


def _blank(key: str, label: str, end_date: str | None = None) -> dict:
    return {
        "key": key,
        "label": label,
        "available": False,
        "partial": False,
        "start_date": None,
        "end_date": end_date,
        "start_value": None,
        "end_value": None,
        "value_change": None,
        "net_flow": None,
        "gain": None,
        "gain_pct": None,
    }
