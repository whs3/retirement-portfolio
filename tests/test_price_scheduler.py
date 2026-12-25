"""Daily 9:00 PM Eastern price refresh. No network."""

from datetime import datetime, timedelta, timezone

from portfolio.services.price_scheduler import (
    EASTERN,
    daily_refresh_due,
    load_daily_refresh_at,
    most_recent_daily_slot,
    save_daily_refresh_at,
)


def _et(year, month, day, hour, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=EASTERN)


def test_slot_is_yesterday_before_9pm_and_today_at_9pm():
    assert most_recent_daily_slot(_et(2026, 12, 12, 20, 59)) == _et(2026, 12, 11, 21)
    assert most_recent_daily_slot(_et(2026, 12, 12, 21, 0)) == _et(2026, 12, 12, 21)
    assert most_recent_daily_slot(_et(2026, 12, 12, 23, 15)) == _et(2026, 12, 12, 21)


def test_december_slot_is_est_and_july_slot_is_edt():
    winter = most_recent_daily_slot(_et(2026, 12, 12, 22))
    assert winter.utcoffset() == timedelta(hours=-5)
    assert winter.astimezone(timezone.utc) == datetime(
        2026, 12, 13, 2, 0, tzinfo=timezone.utc
    )

    summer = most_recent_daily_slot(_et(2026, 7, 15, 22))
    assert summer.utcoffset() == timedelta(hours=-4)
    assert summer.astimezone(timezone.utc) == datetime(
        2026, 7, 16, 1, 0, tzinfo=timezone.utc
    )


def test_slot_stays_at_9pm_across_dst_changes():
    # 2026-03-08 spring forward, 2026-11-01 fall back. 9:00 PM exists both days.
    spring = most_recent_daily_slot(_et(2026, 3, 8, 21))
    assert spring == _et(2026, 3, 8, 21)
    assert spring.utcoffset() == timedelta(hours=-4)

    fall = most_recent_daily_slot(_et(2026, 11, 1, 21))
    assert fall == _et(2026, 11, 1, 21)
    assert fall.utcoffset() == timedelta(hours=-5)

    # Before 9pm on those days, yesterday's slot is still 9:00 PM local time.
    before_spring = most_recent_daily_slot(_et(2026, 3, 8, 20))
    assert before_spring == _et(2026, 3, 7, 21)
    assert before_spring.utcoffset() == timedelta(hours=-5)

    before_fall = most_recent_daily_slot(_et(2026, 11, 1, 20))
    assert before_fall == _et(2026, 10, 31, 21)
    assert before_fall.utcoffset() == timedelta(hours=-4)


def test_first_run_waits_until_tonights_9pm():
    assert daily_refresh_due(_et(2026, 12, 12, 15), None) is False
    assert daily_refresh_due(_et(2026, 12, 12, 21), None) is True
    assert daily_refresh_due(_et(2026, 12, 12, 21, 5), None) is True


def test_recorded_run_blocks_until_the_next_slot():
    ran = _et(2026, 12, 11, 21, 2)
    assert daily_refresh_due(_et(2026, 12, 12, 8), ran) is False
    assert daily_refresh_due(_et(2026, 12, 12, 20, 59), ran) is False
    assert daily_refresh_due(_et(2026, 12, 12, 21), ran) is True


def test_missed_night_is_due_the_next_morning():
    ran = _et(2026, 12, 10, 21)
    assert daily_refresh_due(_et(2026, 12, 12, 8), ran) is True


def test_naive_last_run_is_treated_as_eastern():
    ran = datetime(2026, 12, 12, 21, 5)
    assert daily_refresh_due(_et(2026, 12, 12, 22), ran) is False


def test_save_and_load_round_trip(app_ctx):
    when = _et(2026, 12, 12, 21, 4)
    save_daily_refresh_at(when)
    loaded = load_daily_refresh_at()
    assert loaded == _et(2026, 12, 12, 21, 4)
    assert daily_refresh_due(_et(2026, 12, 12, 22), loaded) is False
    assert daily_refresh_due(_et(2026, 12, 13, 21), loaded) is True


def test_invalid_stored_timestamp_counts_as_never_run(app_ctx):
    from portfolio.db import get_db

    get_db().execute(
        "INSERT INTO settings (key, value) VALUES ('daily_price_refresh_at', 'nope')"
    )
    get_db().commit()
    assert load_daily_refresh_at() is None
