"""Rain check for quest planning via Open-Meteo (free, no API key).

Fail-open by design: any error, timeout, or missing data returns None
("unknown"), and the generator plans exactly as before. Weather may only
ever *improve* a plan, never block one.

A failed try logs `weather_check_failed` with the status and the service's
reason. One that failed quickly, in a way that may not repeat, is tried once
more.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import date

import httpx

logger = logging.getLogger(__name__)

_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
# Each limit covers a whole try, so with the pause the most a failing service
# can add to a quest's wait is _RETRY_WITHIN_S + _RETRY_PAUSE_S +
# _RETRY_TIMEOUT_S: 4.3 s. (A quest's lookups are all for one spot, and share
# one answer.)
_REQUEST_TIMEOUT_S = 4.0
# A second try is made only after a connection error, a 429 or a 5xx that came
# back within this long.
_RETRY_WITHIN_S = 1.5
_RETRY_PAUSE_S = 0.3
_RETRY_TIMEOUT_S = 2.5

# How much of the service's reason goes into a log line.
_REASON_MAX = 120

# Precipitation probability (%) at or above which we call the window rainy.
RAIN_PROB_THRESHOLD = 60

# How many hours of the outing to check, from the quest start hour.
_WINDOW_HOURS = 4

# Stop types that are no fun in the rain. Deliberately only the certain ones —
# tourist_attraction is often indoors, so it stays.
OUTDOOR_TYPES = frozenset({"park", "beach", "zoo", "amusement_park"})

_CACHE_TTL_S = 1800.0
# A failure is asked again much sooner: it may be over in a moment.
_FAILURE_TTL_S = 120.0
# Two weeks of forecast: today plus the 13 days a quest can be planned for.
# Open-Meteo counts up to two weeks at one place as one call, so no further.
_FORECAST_DAYS = 14
# How far ahead of the forecast's first day its rain is believed. A chance of
# rain further out is a guess, and a guess must not move a plan indoors. The
# temperature is used for every day: it only has to tell a hot midday from a
# mild one.
_RAIN_BELIEVED_DAYS = 7
_cache: dict[tuple[float, float], tuple[float, dict | None]] = {}


def _window_max_probability(
    hourly: dict,
    start_hour: int,
    window_hours: int = _WINDOW_HOURS,
    on_date: date | None = None,
) -> int | None:
    """Max precipitation probability across [start_hour, start_hour+window)
    on `on_date` (the forecast's first day when None). Times are local."""
    times = hourly.get("time") or []
    probs = hourly.get("precipitation_probability") or []
    day = on_date.isoformat() if on_date is not None else (str(times[0])[:10] if times else "")
    max_p: int | None = None
    for t, p in zip(times, probs):
        if p is None or str(t)[:10] != day:
            continue
        try:
            hour = int(str(t)[11:13])
        except (ValueError, IndexError):
            continue
        if start_hour <= hour < start_hour + window_hours:
            max_p = int(p) if max_p is None else max(max_p, int(p))
    return max_p


def _too_far_ahead_for_rain(hourly: dict, on_date: date | None) -> bool:
    """Whether `on_date` is further past the forecast's first day than its
    rain is believed (_RAIN_BELIEVED_DAYS)."""
    times = hourly.get("time") or []
    if on_date is None or not times:
        return False
    try:
        first = date.fromisoformat(str(times[0])[:10])
    except ValueError:
        return False
    return (on_date - first).days > _RAIN_BELIEVED_DAYS


def _reason(reply: httpx.Response) -> str:
    """The service's own words for a failure, safe to log. A reason can quote
    what was sent, and a device's position must never reach the log: every run
    of digits is masked, and so is any address."""
    try:
        try:
            said = reply.json()["reason"]
        except Exception:  # noqa: BLE001 - not JSON, or no reason in it
            said = None
        if not isinstance(said, str):
            said = reply.text
        said = re.sub(r"https?://\S+", "[url]", " ".join(said.split()))
        # Masked before it is cut, so a cut cannot leave digits unmasked.
        return re.sub(r"\d+", "#", said)[:_REASON_MAX]
    except Exception:  # noqa: BLE001 - a log line is never worth a failure
        return ""


async def _ask(params: dict, timeout: float) -> httpx.Response:
    # A new client for every try: a new connection, which may leave by a
    # different address.
    async with httpx.AsyncClient(timeout=httpx.Timeout(timeout)) as client:
        # httpx times each connect and read separately; this limits the whole.
        return await asyncio.wait_for(client.get(_FORECAST_URL, params=params), timeout)


async def _fetch(params: dict) -> dict | None:
    """One forecast from the service, in two tries at most. None on any
    failure."""
    first_status: int | str | None = None
    timeout = _REQUEST_TIMEOUT_S
    for attempt in (1, 2):
        began = time.monotonic()
        reply: httpx.Response | None = None
        try:
            reply = await _ask(params, timeout)
            reply.raise_for_status()
            data = reply.json()
            if not isinstance(data, dict):
                raise ValueError("the forecast is not an object")
        except Exception as exc:  # noqa: BLE001 - weather must never fail a quest
            status = reply.status_code if reply is not None else None
            # The address and the parameters are never logged, and an
            # exception's own message can hold both: only its type goes in.
            logger.warning(
                "weather_check_failed err_type=%s status=%s reason=%r attempt=%d",
                exc.__class__.__name__,
                status if status is not None else "none",
                _reason(reply) if reply is not None else "",
                attempt,
            )
            may_pass = isinstance(
                exc, (httpx.NetworkError, httpx.RemoteProtocolError)
            ) or (status is not None and (status == 429 or 500 <= status < 600))
            if attempt == 2 or not may_pass or time.monotonic() - began > _RETRY_WITHIN_S:
                return None
            first_status = status if status is not None else "none"
            await asyncio.sleep(_RETRY_PAUSE_S)
            timeout = _RETRY_TIMEOUT_S
        else:
            if attempt == 2:
                logger.info("weather_check_retry_ok first_status=%s", first_status)
            return data
    return None


async def _forecast(lat: float, lng: float) -> dict | None:
    """The hourly forecast for a spot, in its own time zone. Cached; None on
    any failure."""
    key = (round(lat, 1), round(lng, 1))
    hit = _cache.get(key)
    if hit is not None and time.monotonic() < hit[0]:
        return hit[1]
    data = await _fetch(
        {
            "latitude": lat,
            "longitude": lng,
            "hourly": "precipitation_probability,apparent_temperature",
            "forecast_days": _FORECAST_DAYS,
            "timezone": "auto",
        }
    )
    if len(_cache) > 500:
        _cache.clear()
    kept_for = _CACHE_TTL_S if data is not None else _FAILURE_TTL_S
    _cache[key] = (time.monotonic() + kept_for, data)
    return data


async def rain_expected(
    lat: float, lng: float, start_hour: int, on_date: date | None = None
) -> bool | None:
    """True/False when the forecast is conclusive, None when unknown.

    `on_date` is the outing's day in the place's own calendar (today when
    None). A day too far ahead for its rain to be believed is unknown."""
    data = await _forecast(lat, lng)
    if data is None:
        return None
    hourly = data.get("hourly") or {}
    if _too_far_ahead_for_rain(hourly, on_date):
        return None
    max_p = _window_max_probability(hourly, start_hour, on_date=on_date)
    result = None if max_p is None else max_p >= RAIN_PROB_THRESHOLD
    logger.info(
        "weather_check lat=%.1f lng=%.1f start_hour=%d max_precip_prob=%s rainy=%s",
        lat, lng, start_hour, max_p, result,
    )
    return result


async def utc_offset_minutes(lat: float, lng: float) -> int | None:
    """How far the spot's local time is ahead of UTC, from the same (cached)
    forecast call. None when the forecast could not be had."""
    data = await _forecast(lat, lng)
    if not data:
        return None
    seconds = data.get("utc_offset_seconds")
    if not isinstance(seconds, (int, float)):
        return None
    return int(seconds) // 60


async def feels_like_by_hour(
    lat: float, lng: float, on_date: date | None = None
) -> dict[int, float] | None:
    """The forecast feels-like temperature (°C) for each local hour of
    `on_date` (the forecast's first day when None), from the same cached call.
    None when the forecast could not be had."""
    data = await _forecast(lat, lng)
    if not data:
        return None
    hourly = data.get("hourly") or {}
    times = hourly.get("time") or []
    temps = hourly.get("apparent_temperature") or []
    day = on_date.isoformat() if on_date is not None else (str(times[0])[:10] if times else "")
    out: dict[int, float] = {}
    for t, v in zip(times, temps):
        if v is None or str(t)[:10] != day:
            continue
        try:
            out[int(str(t)[11:13])] = float(v)
        except (ValueError, IndexError):
            continue
    return out or None
