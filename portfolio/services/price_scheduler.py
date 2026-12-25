"""Background loop that refreshes holding prices.

Two schedules share one thread. The dashboard interval (``price_refresh_minutes``,
``0`` = off) repeats through the day. A daily refresh runs at 9:00 PM Eastern
(``America/New_York``, so 9:00 PM EDT in summer) even when the interval is off.
The daily run is recorded in settings and is not repeated until the next 9:00 PM.
If that night was missed because the app was down, the next startup catches up
once. The first night after this is installed waits for 9:00 PM rather than
refreshing at startup.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from portfolio.db import get_db
from portfolio.services.prices import refresh_all_prices
from portfolio.services.settings import get_price_refresh_minutes

log = logging.getLogger("portfolio.app")

EASTERN = ZoneInfo("America/New_York")
DAILY_REFRESH_HOUR = 21
DAILY_REFRESH_KEY = "daily_price_refresh_at"

_POLL_SECONDS = 5
_STARTUP_DELAY_SECONDS = 15
_DAILY_RETRY_SECONDS = 15 * 60


def most_recent_daily_slot(now: datetime) -> datetime:
    """Latest 9:00 PM Eastern at or before ``now``.

    Steps back a calendar day, not 24 hours, so the slot stays at 9:00 PM
    across the start and end of daylight saving time.
    """
    now = _as_eastern(now)
    slot = _nine_pm_on(now.date())
    if now < slot:
        slot = _nine_pm_on(now.date() - timedelta(days=1))
    return slot


def daily_refresh_due(now: datetime, last_run: datetime | None) -> bool:
    """Whether the 9:00 PM Eastern refresh still needs to run.

    With no recorded run, only today's 9:00 PM counts, so installing this
    during the day waits until that night. After a run has been recorded, a
    slot that passed while the app was down is still due.
    """
    now = _as_eastern(now)
    if last_run is None:
        return now >= _nine_pm_on(now.date())
    return _as_eastern(last_run) < most_recent_daily_slot(now)


def _nine_pm_on(day) -> datetime:
    return datetime(day.year, day.month, day.day, DAILY_REFRESH_HOUR, 0, tzinfo=EASTERN)


def load_daily_refresh_at() -> datetime | None:
    """When the daily refresh last succeeded, or None if it never has."""
    row = get_db().execute(
        "SELECT value FROM settings WHERE key = ?", (DAILY_REFRESH_KEY,)
    ).fetchone()
    if not row or not row["value"]:
        return None
    try:
        parsed = datetime.fromisoformat(row["value"])
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=EASTERN)
    return parsed.astimezone(EASTERN)


def save_daily_refresh_at(when: datetime) -> None:
    """Remember a successful daily refresh. ``when`` is stored in Eastern time."""
    stamp = _as_eastern(when).replace(microsecond=0).isoformat()
    get_db().execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (DAILY_REFRESH_KEY, stamp),
    )
    get_db().commit()


def _as_eastern(when: datetime) -> datetime:
    if when.tzinfo is None:
        return when.replace(tzinfo=EASTERN)
    return when.astimezone(EASTERN)


def start_price_refresh_scheduler(app) -> None:
    """Start a daemon thread that auto-refreshes prices.

    Skipped in tests, when explicitly disabled, and in the Flask debug
    reloader's parent process so only one worker actually polls yfinance.
    """
    if app.config.get("TESTING"):
        return
    if app.config.get("PRICE_REFRESH_SCHEDULER") is False:
        return
    if app.debug and os.environ.get("WERKZEUG_RUN_MAIN") == "false":
        return
    if app.extensions.get("price_refresh_thread"):
        return

    stop = threading.Event()

    def loop() -> None:
        if stop.wait(_STARTUP_DELAY_SECONDS):
            return
        log.info(
            "price refresh scheduler started; daily refresh at %02d:00 America/New_York",
            DAILY_REFRESH_HOUR,
        )
        last_interval = 0.0
        next_daily_attempt = 0.0
        while not stop.is_set():
            interval_due = False
            daily_ready = False
            try:
                with app.app_context():
                    minutes = get_price_refresh_minutes()
                    last_daily = load_daily_refresh_at()
                now_mono = time.monotonic()
                interval_due = minutes > 0 and (
                    last_interval == 0.0
                    or now_mono - last_interval >= minutes * 60
                )
                daily_due = daily_refresh_due(datetime.now(EASTERN), last_daily)
                daily_ready = daily_due and now_mono >= next_daily_attempt
                if interval_due or daily_ready:
                    with app.app_context():
                        result = refresh_all_prices()
                        if daily_ready:
                            save_daily_refresh_at(datetime.now(EASTERN))
                    if interval_due:
                        last_interval = time.monotonic()
                    if daily_ready and interval_due:
                        reason = "daily+interval"
                    elif daily_ready:
                        reason = "daily"
                    else:
                        reason = "interval"
                    log.info(
                        "%s price refresh: updated=%s skipped=%s errors=%s",
                        reason,
                        len(result["updated"]),
                        len(result["skipped"]),
                        len(result["errors"]),
                    )
            except Exception:
                log.exception("auto price refresh failed")
                if interval_due:
                    last_interval = time.monotonic()
                if daily_ready:
                    next_daily_attempt = time.monotonic() + _DAILY_RETRY_SECONDS
            if stop.wait(_POLL_SECONDS):
                return

    thread = threading.Thread(target=loop, name="price-refresh", daemon=True)
    app.extensions["price_refresh_stop"] = stop
    app.extensions["price_refresh_thread"] = thread
    thread.start()
