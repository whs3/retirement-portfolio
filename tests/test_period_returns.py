"""Dashboard period returns. Snapshots only — no network."""

from datetime import date, timedelta

from portfolio.db import get_db
from portfolio.services.period_returns import portfolio_period_returns
from portfolio.timezone_util import today_iso


def _snap(db, day, total):
    db.execute(
        """INSERT INTO portfolio_snapshots
               (date, total_value, total_cost_basis, category_json, holdings_json,
                untracked_value, created_at)
           VALUES (?, ?, 0, '{}', '{}', 0, ?)""",
        (day, total, day + "T00:00:00"),
    )


def _flow(db, day, amount):
    db.execute(
        """INSERT INTO cash_flows
               (flow_date, amount, owner, account_type, ticker, note, source,
                holding_id, created_at)
           VALUES (?, ?, '', '', '', '', 'manual', NULL, ?)""",
        (day, amount, day + "T00:00:00"),
    )


def _by_key(result):
    return {period["key"]: period for period in result["periods"]}


def _pct(start, end):
    return round((end / start - 1) * 100, 2)


def test_empty_history_marks_every_period_unavailable(app_ctx):
    result = portfolio_period_returns()
    assert result["as_of"] is None
    assert [p["key"] for p in result["periods"]] == ["day", "week", "month", "year", "ytd"]
    assert all(p["available"] is False for p in result["periods"])


def test_single_snapshot_has_no_comparison(app_ctx):
    db = get_db()
    _snap(db, "2026-12-12", 1000)
    db.commit()

    periods = _by_key(portfolio_period_returns())
    assert all(p["available"] is False for p in periods.values())
    assert all(p["end_date"] == "2026-12-12" for p in periods.values())


def test_lookbacks_use_the_snapshot_on_or_before_each_anchor(app_ctx):
    db = get_db()
    for day, total in (
        ("2025-12-12", 1000),  # one year before 2026-12-12
        ("2025-12-31", 1100),
        ("2026-01-01", 1110),
        ("2026-11-12", 1500),  # one calendar month before
        ("2026-12-05", 1600),  # seven days before
        ("2026-12-11", 1700),
        ("2026-12-12", 1800),
    ):
        _snap(db, day, total)
    db.commit()

    result = portfolio_period_returns()
    assert result["as_of"] == "2026-12-12"
    periods = _by_key(result)

    day = periods["day"]
    assert day["start_date"] == "2026-12-11"
    assert day["gain"] == 100
    assert day["gain_pct"] == _pct(1700, 1800)
    assert day["partial"] is False

    week = periods["week"]
    assert week["start_date"] == "2026-12-05"
    assert week["gain"] == 200
    assert week["gain_pct"] == _pct(1600, 1800)

    month = periods["month"]
    assert month["start_date"] == "2026-11-12"
    assert month["gain"] == 300
    assert month["gain_pct"] == _pct(1500, 1800)

    year = periods["year"]
    assert year["start_date"] == "2025-12-12"
    assert year["gain"] == 800
    assert year["gain_pct"] == _pct(1000, 1800)
    assert year["partial"] is False

    ytd = periods["ytd"]
    assert ytd["start_date"] == "2026-01-01"
    assert ytd["start_value"] == 1110
    assert ytd["gain"] == 690
    assert ytd["gain_pct"] == _pct(1110, 1800)
    assert ytd["partial"] is False


def test_ytd_does_not_start_at_the_prior_december_close(app_ctx):
    db = get_db()
    _snap(db, "2025-12-31", 500)
    _snap(db, "2026-01-02", 510)  # markets closed on Jan 1
    _snap(db, "2026-12-12", 800)
    db.commit()

    ytd = _by_key(portfolio_period_returns())["ytd"]
    assert ytd["start_date"] == "2026-01-02"
    assert ytd["gain"] == 290
    assert ytd["partial"] is False


def test_deposit_on_the_end_date_is_not_a_gain(app_ctx):
    db = get_db()
    _snap(db, "2026-12-11", 1000)
    _snap(db, "2026-12-12", 1110)
    _flow(db, "2026-12-12", 100)
    db.commit()

    day = _by_key(portfolio_period_returns())["day"]
    assert day["value_change"] == 110
    assert day["net_flow"] == 100
    assert day["gain"] == 10
    assert day["gain_pct"] == 1.0


def test_flow_on_the_start_date_is_already_in_the_starting_value(app_ctx):
    db = get_db()
    _snap(db, "2026-12-11", 1000)
    _snap(db, "2026-12-12", 1100)
    _flow(db, "2026-12-11", 500)
    db.commit()

    day = _by_key(portfolio_period_returns())["day"]
    assert day["net_flow"] == 0
    assert day["gain"] == 100


def test_last_day_uses_friday_when_the_weekend_has_no_snapshot(app_ctx):
    db = get_db()
    _snap(db, "2026-12-11", 1000)  # Friday
    _snap(db, "2026-12-14", 1030)  # Monday
    db.commit()

    day = _by_key(portfolio_period_returns())["day"]
    assert day["start_date"] == "2026-12-11"
    assert day["end_date"] == "2026-12-14"
    assert day["gain"] == 30
    assert day["partial"] is False


def test_missing_exact_day_steps_back_to_the_previous_snapshot(app_ctx):
    db = get_db()
    _snap(db, "2026-12-04", 900)  # Dec 5 (seven days before Dec 12) is missing
    _snap(db, "2026-12-12", 990)
    db.commit()

    week = _by_key(portfolio_period_returns())["week"]
    assert week["start_date"] == "2026-12-04"
    assert week["gain"] == 90
    assert week["partial"] is False


def test_short_history_is_partial_and_starts_at_the_earliest_snapshot(app_ctx):
    db = get_db()
    _snap(db, "2026-06-01", 1000)
    _snap(db, "2026-12-12", 1100)
    db.commit()

    periods = _by_key(portfolio_period_returns())
    assert periods["year"]["available"] is True
    assert periods["year"]["partial"] is True
    assert periods["year"]["start_date"] == "2026-06-01"
    assert periods["year"]["gain"] == 100
    assert periods["ytd"]["partial"] is True
    assert periods["ytd"]["start_date"] == "2026-06-01"
    # June 1 is the newest row on or before November 12, but it is months
    # early, so Last Month is the same dollars and is marked partial.
    assert periods["month"]["start_date"] == "2026-06-01"
    assert periods["month"]["partial"] is True
    assert periods["day"]["partial"] is True


def test_month_anchor_clamps_to_the_end_of_a_short_month(app_ctx):
    db = get_db()
    _snap(db, "2026-02-28", 1000)
    _snap(db, "2026-03-31", 1100)
    db.commit()

    month = _by_key(portfolio_period_returns())["month"]
    assert month["start_date"] == "2026-02-28"
    assert month["gain"] == 100


def test_leap_day_month_anchor(app_ctx):
    db = get_db()
    _snap(db, "2024-02-29", 1000)
    _snap(db, "2024-03-31", 1100)
    db.commit()

    month = _by_key(portfolio_period_returns())["month"]
    assert month["start_date"] == "2024-02-29"
    assert month["gain"] == 100


def test_returns_route_captures_today_and_reports_the_day_gain(client, app, insert_holding):
    insert_holding(ticker="AAPL", name="Apple Inc.", current_value=1500, cost_basis=1000, shares=10)
    yesterday = (date.fromisoformat(today_iso()) - timedelta(days=1)).isoformat()
    with app.app_context():
        db = get_db()
        _snap(db, yesterday, 1400)
        # A stale today row must be overwritten with the live holdings total.
        _snap(db, today_iso(), 1)
        db.commit()

    res = client.get("/api/portfolio/returns")
    assert res.status_code == 200
    data = res.get_json()
    assert data["as_of"] == today_iso()
    day = _by_key(data)["day"]
    assert day["available"] is True
    assert day["start_date"] == yesterday
    assert day["end_value"] == 1500
    assert day["gain"] == 100
    assert day["gain_pct"] == _pct(1400, 1500)
