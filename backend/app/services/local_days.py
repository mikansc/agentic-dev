"""Local calendar day boundaries in UTC, shared by the usage dashboard and finalized cards (D5)."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def load_timezone(tz_name: str) -> ZoneInfo | None:
    """The IANA time zone `tz_name`, or None when it is unknown or malformed."""
    try:
        return ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        return None


def start_of_local_day(day: date, tz: ZoneInfo) -> datetime:
    """The instant, in UTC, when `day` starts in `tz` (DST-aware)."""
    return datetime.combine(day, time.min, tz).astimezone(UTC)


def local_day_range(date_from: date, date_to: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """UTC `[start, end)` covering the inclusive local days `date_from`..`date_to` in `tz`."""
    return start_of_local_day(date_from, tz), start_of_local_day(date_to + timedelta(days=1), tz)
