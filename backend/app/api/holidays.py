"""Expose authenticated public holiday calendar lookups."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.services.holiday_client import DEFAULT_COUNTRY_CODE, HolidayCalendar, get_public_holidays
from app.utils.auth_deps import get_current_user


router = APIRouter(prefix="/holidays", tags=["Holidays"])


@router.get("", dependencies=[Depends(get_current_user)])
async def list_holidays(
    year: Annotated[int | None, Query(ge=1, le=9999)] = None,
    country_code: Annotated[str, Query(pattern=r"^[A-Za-z]{2}$")] = DEFAULT_COUNTRY_CODE,
) -> HolidayCalendar:
    """Return the requested public holiday calendar and its availability status."""
    return await get_public_holidays(year, country_code)
