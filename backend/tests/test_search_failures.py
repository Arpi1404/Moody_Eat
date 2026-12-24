"""A quest that cannot be built because a search failed, told apart from one
for an area with nothing in it."""

import asyncio
import logging
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import main
import rate_limit
from config import get_settings
from deps import get_nearby_places_service
from models import CostEstimate, Occasion, QuestGenerationRequest
from quest_generator import assemble_quest
from services.nearby_places_service import NearbyPlacesService
from services.places_exceptions import (
    FeatureUnavailableError,
    LocationNotFoundError,
    PlacesProviderError,
    ProviderAuthError,
    ProviderQuotaError,
    ProviderTimeoutError,
)
from services.places_provider import PlaceHours, RawPlace, ResolvedLocation

TRY_LATER = "We couldn't build your quest just now, so please try again in a little while."
CHECK_SPELLING = (
    "We couldn't find any places for a quest in Banjara Hills, "
    "so check the spelling or try a bigger area nearby."
)


class FakeProvider:
    """Answers every search with `places`, except the ones `fails` names."""

    def __init__(self, *, fails=lambda kind: None, places=lambda kind: []):
        self.fails = fails
        self.places = places
        self.failed: list[str] = []

    async def _answer(self, kind: str) -> list[RawPlace]:
        error = self.fails(kind)
        if error is not None:
            self.failed.append(kind)
            raise error
        return self.places(kind)

    async def geocode(self, query: str) -> ResolvedLocation:
        error = self.fails("geocode")
        if error is not None:
            raise error
        return ResolvedLocation(name=query, lat=0.0, lng=0.0)

    async def nearby_by_type(self, *, place_type: str, **kwargs) -> list[RawPlace]:
        return await self._answer(place_type)

    async def search_by_text(self, **kwargs) -> list[RawPlace]:
        return await self._answer("text")

    async def place_hours(self, **kwargs) -> PlaceHours:
        return PlaceHours(None, None, False)


def _service(provider: FakeProvider) -> NearbyPlacesService:
    return NearbyPlacesService(provider, get_settings())


@pytest.fixture(autouse=True)
def quiet_app(monkeypatch):
    monkeypatch.setattr(
        "rate_limit.get_settings",
        lambda: SimpleNamespace(rate_limit_enabled=False),
    )
    monkeypatch.setattr(rate_limit, "_limiters", {})

    async def _narrative(**kwargs) -> str:
        return "A test quest."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", _narrative)
    yield
    main.app.dependency_overrides.clear()


def _generate(provider: FakeProvider):
    main.app.dependency_overrides[get_nearby_places_service] = lambda: _service(provider)
    return TestClient(main.app).post(
        "/api/quest/generate",
        json={"location": "Banjara Hills", "occasion": "date", "cost_estimate": "mid", "people": 2},
    )


@pytest.mark.parametrize(
    "error",
    [
        ProviderAuthError("API key not valid", provider_status="REQUEST_DENIED"),
        ProviderQuotaError("Places quota exceeded.", provider_status="429"),
        ProviderTimeoutError("Upstream request timed out."),
        PlacesProviderError("Upstream HTTP error."),
    ],
    ids=lambda error: type(error).__name__,
)
@pytest.mark.parametrize("geocoding_fails_too", [False, True])
def test_a_failed_search_asks_to_try_again_later(error, geocoding_fails_too, caplog):
    def fails(kind):
        return error if kind != "geocode" or geocoding_fails_too else None

    with caplog.at_level(logging.WARNING, logger="quest_generator"):
        reply = _generate(FakeProvider(fails=fails))

    assert reply.status_code == 503
    # Nothing of what Google said reaches the visitor.
    assert reply.json() == {"detail": {"message": TRY_LATER}}
    assert any(
        r.getMessage().startswith("quest_search_failed") and type(error).__name__ in r.getMessage()
        for r in caplog.records
    )


def test_an_area_with_no_places_says_to_check_the_spelling():
    reply = _generate(FakeProvider())

    assert reply.status_code == 422
    assert reply.json() == {"detail": {"message": CHECK_SPELLING}}


def test_an_unknown_area_says_to_check_the_spelling():
    reply = _generate(FakeProvider(fails=lambda kind: LocationNotFoundError("nowhere")))

    assert reply.status_code == 422
    assert reply.json() == {"detail": {"message": CHECK_SPELLING}}


def test_a_switched_off_search_is_not_an_outage():
    def fails(kind):
        return FeatureUnavailableError("off") if kind == "text" else None

    reply = _generate(FakeProvider(fails=fails))

    assert reply.status_code == 422


@pytest.mark.parametrize("failing", ["restaurant", "text"])
def test_one_failed_search_among_empty_ones_is_enough(failing):
    """Nothing is known about what that search would have found."""

    def fails(kind):
        return ProviderTimeoutError("slow") if kind == failing else None

    provider = FakeProvider(fails=fails)
    reply = _generate(provider)

    assert provider.failed
    assert reply.status_code == 503


def _everywhere(kind: str) -> list[RawPlace]:
    """One well-rated place of whatever type is asked for."""
    return [RawPlace(kind, f"The {kind}", "Road", 0.001, 0.0, 4.5, [kind], 900)]


@pytest.mark.parametrize("failing", ["restaurant", "cafe", "text"])
def test_a_plan_built_despite_a_failed_search_is_unchanged(failing):
    """The same plan as when that search had simply found nothing."""

    def plan(provider):
        request = QuestGenerationRequest(
            location="Banjara Hills",
            occasion=Occasion.date,
            cost_estimate=CostEstimate.mid,
            people=2,
            variety_seed=1,
        )
        quest = asyncio.run(assemble_quest(request, _service(provider)))
        return [stop.model_dump() for stop in quest.stops]

    def places(kind):
        return [] if kind == "text" else _everywhere(kind)

    empty = FakeProvider(places=lambda kind: [] if kind == failing else places(kind))
    broken = FakeProvider(
        places=places,
        fails=lambda kind: ProviderQuotaError("spent") if kind == failing else None,
    )

    assert plan(broken) == plan(empty) != []
    assert broken.failed
