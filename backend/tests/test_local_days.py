"""Shared local-day conversion: UTC boundaries, DST and extreme dates rejected as typed 422 errors (issue #419)."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.services.errors import ValidationFailed
from app.services.local_days import (
    LocalDayOutOfRangeError,
    load_timezone,
    local_day_range,
    start_of_local_day,
)

EXTREME_ZONES = ("Pacific/Kiritimati", "America/Sao_Paulo", "Etc/GMT+12")


def test_load_timezone_returns_zone_or_none() -> None:
    assert load_timezone("America/Sao_Paulo") == ZoneInfo("America/Sao_Paulo")
    assert load_timezone("Nowhere/Land") is None
    assert load_timezone("") is None


def test_start_of_local_day_converts_local_midnight_to_utc() -> None:
    assert start_of_local_day(date(2026, 10, 10), ZoneInfo("America/Sao_Paulo")) == datetime(
        2026, 10, 10, 3, 0, tzinfo=UTC
    )


def test_local_day_range_is_inclusive_and_dst_aware() -> None:
    tz = ZoneInfo("America/New_York")
    start, end = local_day_range(date(2026, 3, 8), date(2026, 3, 8), tz)
    assert start == datetime(2026, 3, 8, 5, 0, tzinfo=UTC)  # EST (UTC-5)
    assert end == datetime(2026, 3, 9, 4, 0, tzinfo=UTC)  # EDT (UTC-4)
    assert end - start == timedelta(hours=23)


def test_local_day_range_covers_multiple_days_with_exclusive_end() -> None:
    tz = ZoneInfo("America/Sao_Paulo")
    start, end = local_day_range(date(2026, 10, 10), date(2026, 10, 11), tz)
    assert start == datetime(2026, 10, 10, 3, 0, tzinfo=UTC)
    assert end == datetime(2026, 10, 12, 3, 0, tzinfo=UTC)


@pytest.mark.parametrize("tz_name", ("UTC", *EXTREME_ZONES))
def test_local_day_range_rejects_date_max_as_typed_validation_error(tz_name: str) -> None:
    with pytest.raises(LocalDayOutOfRangeError) as caught:
        local_day_range(date(9999, 12, 1), date.max, ZoneInfo(tz_name))
    assert isinstance(caught.value, ValidationFailed)
    assert caught.value.status_code == 422
    assert caught.value.extra["errors"][0]["loc"] == ["query", "to"]


@pytest.mark.parametrize("tz_name", ("Asia/Tokyo", "Etc/GMT-14"))
def test_start_of_local_day_rejects_date_min_with_positive_offset(tz_name: str) -> None:
    with pytest.raises(LocalDayOutOfRangeError) as caught:
        start_of_local_day(date.min, ZoneInfo(tz_name))
    assert isinstance(caught.value, ValidationFailed)
    assert caught.value.status_code == 422
    assert caught.value.extra["errors"][0]["loc"] == ["query", "from"]


@pytest.mark.parametrize("tz_name", ("Asia/Tokyo", "Etc/GMT-14"))
def test_local_day_range_rejects_date_min_with_positive_offset(tz_name: str) -> None:
    with pytest.raises(LocalDayOutOfRangeError) as caught:
        local_day_range(date.min, date.min, ZoneInfo(tz_name))
    assert caught.value.extra["errors"][0]["loc"] == ["query", "from"]


@pytest.mark.parametrize("tz_name", ("UTC", "America/Sao_Paulo", "Etc/GMT+12"))
def test_local_day_range_accepts_date_min_when_convertible_to_utc(tz_name: str) -> None:
    start, end = local_day_range(date.min, date.min, ZoneInfo(tz_name))
    assert start < end
