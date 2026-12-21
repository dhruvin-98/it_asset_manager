"""Fetch public holiday calendars with a bounded cache and safe fallback."""

import asyncio
import re
from collections import OrderedDict
from dataclasses import dataclass
from datetime import UTC, date as CalendarDate, datetime
from threading import Lock
from time import monotonic
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from app.utils.exceptions import ValidationError
from app.utils.logger import get_logger


NAGER_URL = "https://date.nager.at/api/v3/PublicHolidays"
DEFAULT_COUNTRY_CODE = "DE"
REQUEST_TIMEOUT_SECONDS = 3.0
CACHE_TTL_SECONDS = 24 * 60 * 60
FAILURE_TTL_SECONDS = 60
CACHE_MAX_ENTRIES = 128

HolidaySource = Literal["live", "fallback"]


class PublicHoliday(BaseModel):
    """Validate provider records and expose stable snake-case holiday metadata."""

    model_config = ConfigDict(frozen=True)

    date: CalendarDate
    local_name: str = Field(validation_alias="localName")
    name: str
    country_code: str = Field(validation_alias="countryCode")
    is_global: bool = Field(validation_alias="global")
    counties: tuple[str, ...] | None = None
    types: tuple[str, ...]


@dataclass(frozen=True)
class HolidayCalendar:
    """Return a calendar with its source and data-availability indicator."""

    year: int
    country_code: str
    holidays: tuple[PublicHoliday, ...]
    source: HolidaySource
    data_available: bool


@dataclass(frozen=True)
class HolidayCheck:
    """Describe nationwide public holidays on a UTC date."""

    date: CalendarDate
    country_code: str
    is_holiday: bool | None
    holidays: tuple[PublicHoliday, ...]
    source: HolidaySource


@dataclass(frozen=True)
class _CacheEntry:
    """Retain the most recent result and the next eligible fetch time."""

    calendar: HolidayCalendar
    expires_at: float


_holiday_adapter = TypeAdapter(tuple[PublicHoliday, ...])
_cache: OrderedDict[tuple[int, str], _CacheEntry] = OrderedDict()
_cache_lock = Lock()


async def _fetch_holidays(year: int, country_code: str) -> tuple[PublicHoliday, ...]:
    """Fetch and validate Nager.Date v3 data within an overall time limit."""
    async with asyncio.timeout(REQUEST_TIMEOUT_SECONDS):
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
            response = await client.get(f"{NAGER_URL}/{year}/{country_code}")
            response.raise_for_status()
            holidays = _holiday_adapter.validate_python(response.json())

    if any(
        holiday.date.year != year or holiday.country_code != country_code for holiday in holidays
    ):
        raise ValueError("Holiday response does not match the requested calendar.")
    return tuple(sorted(holidays, key=lambda holiday: holiday.date))


def _store_calendar(calendar: HolidayCalendar, ttl: int) -> None:
    """Save a result under the cache lock and evict the least recently used entry."""
    key = (calendar.year, calendar.country_code)
    _cache[key] = _CacheEntry(calendar, monotonic() + ttl)
    _cache.move_to_end(key)
    if len(_cache) > CACHE_MAX_ENTRIES:
        _cache.popitem(last=False)


async def get_public_holidays(
    year: int | None = None, country_code: str = DEFAULT_COUNTRY_CODE,
) -> HolidayCalendar:
    """Return fresh provider data, cached data, or an explicitly unavailable calendar."""
    year = datetime.now(UTC).year if year is None else year
    if not 1 <= year <= 9999:
        raise ValidationError("Holiday year must be between 1 and 9999.")
    if re.fullmatch(r"[A-Za-z]{2}", country_code) is None:
        raise ValidationError("Country code must contain two ASCII letters.")
    country_code = country_code.upper()
    key = (year, country_code)

    with _cache_lock:
        cached = _cache.get(key)
        if cached is not None and cached.expires_at > monotonic():
            _cache.move_to_end(key)
            return cached.calendar

    try:
        holidays = await _fetch_holidays(year, country_code)
    except (httpx.HTTPError, TimeoutError, ValueError) as exc:
        get_logger().warning("Public holiday provider unavailable (%s).", type(exc).__name__)
        with _cache_lock:
            # Another request may have refreshed the same calendar while this call was in flight.
            cached = _cache.get(key) or cached
            if cached is not None and cached.expires_at > monotonic():
                _cache.move_to_end(key)
                return cached.calendar
            calendar = HolidayCalendar(
                year, country_code, cached.calendar.holidays if cached else (),
                "fallback", cached is not None and cached.calendar.data_available,
            )
            _store_calendar(calendar, FAILURE_TTL_SECONDS)
        return calendar

    calendar = HolidayCalendar(year, country_code, holidays, "live", True)
    with _cache_lock:
        _store_calendar(calendar, CACHE_TTL_SECONDS)
    return calendar


async def check_public_holiday(
    utc_date: CalendarDate | datetime, country_code: str = DEFAULT_COUNTRY_CODE,
) -> HolidayCheck:
    """Check nationwide public holidays on a date, normalizing aware timestamps to UTC."""
    if isinstance(utc_date, datetime):
        if utc_date.utcoffset() is None:
            raise ValidationError("Holiday timestamps must be timezone-aware.")
        utc_date = utc_date.astimezone(UTC).date()

    calendar = await get_public_holidays(utc_date.year, country_code)
    holidays = tuple(
        holiday for holiday in calendar.holidays
        if holiday.date == utc_date and holiday.is_global and "Public" in holiday.types
    )
    return HolidayCheck(
        utc_date, calendar.country_code, bool(holidays) if calendar.data_available else None,
        holidays, calendar.source,
    )
