"""The photo proxy: what it will ask Google for, and what it keeps."""

from __future__ import annotations

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from config import get_settings
from main import app
from services import place_photo_service as photos

PLACE = "ChIJabcdefghij"


@pytest.fixture(autouse=True)
def _google(monkeypatch):
    """A pretend Google that counts what it is asked."""
    asked: list[str] = []
    has_photo = {"value": True, "photos": [{"name": "places/a/photos/b"}]}

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        if request.url.path.endswith("/media"):
            return httpx.Response(200, content=b"x" * 1000, headers={"content-type": "image/jpeg"})
        found = has_photo["photos"] if has_photo["value"] else []
        return httpx.Response(200, json={"photos": found})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        photos.httpx, "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(answer), **kw),
    )
    monkeypatch.setattr(get_settings(), "google_places_api_key", "test-key")
    monkeypatch.setattr(get_settings(), "use_new_places_api", True)
    photos._CACHE.clear()
    yield asked, has_photo
    photos._CACHE.clear()


def _fetch(place_id: str = PLACE, width: int = 800):
    return asyncio.run(photos.fetch_place_photo(place_id, width))


@pytest.mark.parametrize("place_id", [
    "../../v1/places", "abcdefghij?key=1", "abcdefghij/../x", "abcdefghij#", "short", "a" * 401, "",
])
def test_only_a_place_id_reaches_google(place_id, _google) -> None:
    asked, _ = _google
    res = TestClient(app).get("/api/places/photo", params={"place_id": place_id})
    assert res.status_code == 422
    assert asked == []


def test_a_photo_is_served() -> None:
    res = TestClient(app).get("/api/places/photo", params={"place_id": PLACE})
    assert res.status_code == 200
    assert res.headers["content-type"] == "image/jpeg"
    assert res.headers["x-content-type-options"] == "nosniff"


def test_nearly_the_same_size_is_the_same_photo(_google) -> None:
    asked, _ = _google
    for width in (600, 799, 800, 401):
        assert _fetch(width=width)
    assert len(asked) == 2  # one look-up and one photo
    assert [photos.snap_width(w) for w in (100, 400, 1200, 5000)] == [400, 400, 1600, 1600]


def test_a_place_without_a_photo_is_looked_up_once(_google) -> None:
    asked, has_photo = _google
    has_photo["value"] = False
    assert _fetch() is None
    assert _fetch() is None
    assert len(asked) == 1


def test_the_cache_has_a_size(monkeypatch) -> None:
    monkeypatch.setattr(photos, "_CACHE_MAX_BYTES", 3500)
    for i in range(10):
        assert _fetch(f"{PLACE}{i}")
    assert len(photos._CACHE) == 3
    assert f"{PLACE}9:800" in photos._CACHE


# ── Which photo ──


def _photo(name: str, maps_id: str) -> dict:
    """One of Google's photos, with the parts of it that matter here."""
    link = f"https://www.google.com/maps/place//data=!3m4!1e2!3m2!1s{maps_id}!2e10!4m2!3m1!1s0x3b:0xcb"
    return {"name": f"places/a/photos/{name}", "googleMapsUri": link}


def _choose(monkeypatch, *maps_ids: str) -> None:
    marks = tuple(photos.photo_mark(_photo("any", maps_id)) for maps_id in maps_ids)
    monkeypatch.setattr(photos, "CHOSEN_PHOTOS", {PLACE: marks})


def test_a_place_nobody_chose_for_shows_googles_first(_google) -> None:
    asked, has_photo = _google
    has_photo["photos"] = [_photo("one", "ADVERT"), _photo("two", "COURTS")]
    assert _fetch()
    assert "/photos/one/media" in asked[-1]


def test_the_chosen_photo_is_the_one_shown(monkeypatch, _google) -> None:
    asked, has_photo = _google
    _choose(monkeypatch, "COURTS", "FRONT")
    # Google gives every photo a new name each time, and may change the order.
    for listed in (
        [_photo("one", "ADVERT"), _photo("two", "FRONT"), _photo("three", "COURTS")],
        [_photo("six", "COURTS"), _photo("five", "ADVERT"), _photo("four", "FRONT")],
    ):
        photos._CACHE.clear()
        has_photo["photos"] = listed
        assert _fetch()
        wanted = next(p["name"] for p in listed if "COURTS" in p["googleMapsUri"])
        assert f"/{wanted}/media" in asked[-1]


def test_a_choice_that_has_gone_gives_way(monkeypatch, _google, caplog) -> None:
    asked, has_photo = _google
    has_photo["photos"] = [_photo("one", "ADVERT"), _photo("two", "FRONT"), {"name": "places/a/photos/bare"}]
    _choose(monkeypatch, "COURTS", "FRONT")
    assert _fetch()
    assert "/photos/two/media" in asked[-1]
    assert "place_photo_choice_gone" not in caplog.text

    photos._CACHE.clear()
    _choose(monkeypatch, "COURTS")
    assert _fetch()
    assert "/photos/one/media" in asked[-1]
    assert f"place_photo_choice_gone place_id={PLACE}" in caplog.text
