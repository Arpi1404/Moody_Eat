"""Proxy Google Places photos so the API key is never exposed to the client."""

from __future__ import annotations

import hashlib
import logging
import re
import time
from collections import OrderedDict
from typing import Any

import httpx

from config import get_settings
from curated.photos import CHOSEN_PHOTOS

logger = logging.getLogger(__name__)

# Photos already fetched, oldest first, up to a total size: without one, asking
# for enough different places would fill the server's memory. An entry without
# bytes is a place that has no photo, so that it is not looked up (and billed)
# again on every visit.
_CACHE: OrderedDict[str, tuple[bytes | None, str, float]] = OrderedDict()
_CACHE_TTL = 3600
_CACHE_MAX_BYTES = 48 * 1024 * 1024
_CACHE_MAX_ENTRIES = 2000

# The only sizes asked of Google. Each one is billed, so "799 px" must not be a
# different photo from "800 px".
_WIDTHS = (400, 800, 1600)


def snap_width(max_width: int) -> int:
    return next((w for w in _WIDTHS if max_width <= w), _WIDTHS[-1])


def _remember(key: str, data: bytes | None, content_type: str, now: float) -> None:
    _CACHE.pop(key, None)
    _CACHE[key] = (data, content_type, now + _CACHE_TTL)
    size = sum(len(entry[0] or b"") for entry in _CACHE.values())
    while _CACHE and (size > _CACHE_MAX_BYTES or len(_CACHE) > _CACHE_MAX_ENTRIES):
        _, (dropped, _, _) = _CACHE.popitem(last=False)
        size -= len(dropped or b"")

_DETAILS_URL_NEW = "https://places.googleapis.com/v1/places/{place_id}"
_MEDIA_URL_NEW = "https://places.googleapis.com/v1/{photo_name}/media"
_DETAILS_URL_LEGACY = "https://maps.googleapis.com/maps/api/place/details/json"
_PHOTO_URL_LEGACY = "https://maps.googleapis.com/maps/api/place/photo"


class NoPhoto(Exception):
    """Google answered, and the place has no photo."""


def photo_mark(photo: dict[str, Any]) -> str | None:
    """A short mark by which one of Google's photos is known again.

    Its `name` is a new one in every answer. The id inside its link to Google
    Maps stays, and the mark is made from that. None when there is no such id.
    """
    link = re.search(r"!1s([^!]+)!2e10", photo.get("googleMapsUri") or "")
    return hashlib.sha256(link[1].encode()).hexdigest()[:12] if link else None


def best_photo(place_id: str, photos: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The photo chosen for this place (curated/photos.py), or else Google's first."""
    chosen = CHOSEN_PHOTOS.get(place_id, ())
    for mark in chosen:
        for photo in photos:
            if photo_mark(photo) == mark:
                return photo
    if chosen and photos:
        logger.warning("place_photo_choice_gone place_id=%s", place_id)
    return photos[0] if photos else None


async def _fetch_new(client: httpx.AsyncClient, api_key: str, place_id: str, max_width: int) -> httpx.Response | None:
    headers = {"X-Goog-Api-Key": api_key}
    details_res = await client.get(
        _DETAILS_URL_NEW.format(place_id=place_id),
        headers={**headers, "X-Goog-FieldMask": "photos"},
    )
    if details_res.status_code >= 400:
        logger.warning(
            "place_photo_details_failed status=%s place_id=%s body=%s",
            details_res.status_code,
            place_id,
            details_res.text[:300],
        )
        return None
    photo = best_photo(place_id, details_res.json().get("photos") or [])
    photo_name = photo.get("name") if photo else None
    if not photo_name:
        raise NoPhoto
    return await client.get(
        _MEDIA_URL_NEW.format(photo_name=photo_name),
        params={"maxWidthPx": str(max(1, min(4800, max_width)))},
        headers=headers,
        follow_redirects=True,
    )


async def _fetch_legacy(client: httpx.AsyncClient, api_key: str, place_id: str, max_width: int) -> httpx.Response | None:
    details_res = await client.get(
        _DETAILS_URL_LEGACY,
        params={"place_id": place_id, "fields": "photos", "key": api_key},
    )
    details_res.raise_for_status()
    payload = details_res.json()
    if payload.get("status") not in ("OK", None):
        logger.warning("place_photo_details_failed status=%s place_id=%s", payload.get("status"), place_id)
        return None
    photos = (payload.get("result") or {}).get("photos")
    photo_ref = photos[0].get("photo_reference") if photos else None
    if not photo_ref:
        raise NoPhoto
    return await client.get(
        _PHOTO_URL_LEGACY,
        params={"photoreference": photo_ref, "maxwidth": str(max_width), "key": api_key},
        follow_redirects=True,
    )


async def fetch_place_photo(
    place_id: str,
    max_width: int = 800,
) -> tuple[bytes, str] | None:
    """Return (image_bytes, content_type) for a photo of a Google Place, or None."""
    max_width = snap_width(max_width)
    cache_key = f"{place_id}:{max_width}"
    now = time.monotonic()
    if cache_key in _CACHE:
        data, ct, exp = _CACHE[cache_key]
        if now < exp:
            return (data, ct) if data is not None else None

    settings = get_settings()
    api_key = (settings.google_places_api_key or "").strip()
    if not api_key:
        return None

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            if settings.use_new_places_api:
                photo_res = await _fetch_new(client, api_key, place_id, max_width)
            else:
                photo_res = await _fetch_legacy(client, api_key, place_id, max_width)
            if photo_res is None:
                return None
            photo_res.raise_for_status()
            content_type = photo_res.headers.get("content-type", "image/jpeg")
            if not content_type.startswith("image/"):
                logger.warning("place_photo_not_image content_type=%s place_id=%s", content_type, place_id)
                return None
            data = photo_res.content
            _remember(cache_key, data, content_type, now)
            return data, content_type

    except NoPhoto:
        _remember(cache_key, None, "", now)
        return None
    except httpx.HTTPError as exc:
        logger.warning("place_photo_failed place_id=%s err=%s", place_id, type(exc).__name__)
        return None
