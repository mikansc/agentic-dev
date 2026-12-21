"""Local calendar day boundaries in UTC, shared by the usage dashboard and finalized cards (D5)."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.services.errors import ValidationFailed


class LocalDayOutOfRangeError(ValidationFailed):
    """A local calendar day cannot be converted to UTC within Python's datetime range (422)."""

    def __init__(self, field: str) -> None:
        self.field = field
        super().__init__(
            "Invalid local date range",
            errors=[{"loc": ["query", field], "msg": f"`{field}` is outside the supported date range"}],
        )


def load_timezone(tz_name: str) -> ZoneInfo | None:
    """The IANA time zone `tz_name`, or None when it is unknown or malformed."""
    try:
        return ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        return None


def start_of_local_day(day: date, tz: ZoneInfo, field: str = "from") -> datetime:
    """The instant, in UTC, when `day` starts in `tz` (DST-aware); raises a 422 error when it overflows."""
    try:
        return datetime.combine(day, time.min, tz).astimezone(UTC)
    except OverflowError:
        raise LocalDayOutOfRangeError(field) from None


def local_day_range(date_from: date, date_to: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """UTC `[start, end)` covering the inclusive local days `date_from`..`date_to` in `tz`.

    Raises `LocalDayOutOfRangeError` (422) for dates whose conversion or next-day boundary overflows.
    """
    start = start_of_local_day(date_from, tz, "from")
    try:
        next_day = date_to + timedelta(days=1)
    except OverflowError:
        raise LocalDayOutOfRangeError("to") from None
    end = start_of_local_day(next_day, tz, "to")
    return start, end
