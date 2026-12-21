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
    has_photo = {"value": True}

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        if request.url.path.endswith("/media"):
            return httpx.Response(200, content=b"x" * 1000, headers={"content-type": "image/jpeg"})
        found = [{"name": "places/a/photos/b"}] if has_photo["value"] else []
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
