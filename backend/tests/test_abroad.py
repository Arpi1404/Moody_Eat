"""Plans outside India: prices in the place's own money, and stops kept within
walking distance of each other in a busy city (here too)."""

import asyncio
import uuid
from datetime import time

import pytest
from fastapi.testclient import TestClient

from deps import get_nearby_places_service
from main import app
from models import (
    CostEstimate,
    DayPart,
    Occasion,
    PlaceItem,
    Quest,
    QuestGenerationRequest,
    Stop,
    StopCategory,
    TravelMode,
)
from price_inference import charges_in_rupees, estimate_cost_band, price_signal
from quest_generator import _WALK_THRESHOLD_M, assemble_quest, haversine_m
from services.google_places import GooglePlacesProvider
from services.nearby_places_service import NearbyPlacesService
from services.places_provider import PlaceHours, RawPlace, ResolvedLocation


@pytest.fixture(autouse=True)
def _no_narrative(monkeypatch) -> None:
    async def _narrative(**_) -> str:
        return "A test quest."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", _narrative)


# ── Prices ────────────────────────────────────────────────────────────────────

def _google(start: dict | None, end: dict | None, **extra) -> RawPlace:
    price = {k: v for k, v in (("startPrice", start), ("endPrice", end)) if v}
    return GooglePlacesProvider._raw_from_new_place({"id": "x", "priceRange": price, **extra})


def _item(**over) -> PlaceItem:
    return PlaceItem(**{
        "name": "Dishoom", "address": "7 Boundary St, London, UK", "lat": 51.5, "lng": -0.07,
        "distance_meters": 100, "provider_id": "x", **over,
    })


def test_googles_own_currency_and_country_are_kept() -> None:
    raw = _google(
        {"currencyCode": "GBP", "units": "20"}, {"currencyCode": "GBP", "units": "30"},
        postalAddress={"regionCode": "GB"},
    )
    assert raw.price_range_local == ("GBP", 20, 30)
    assert raw.country == "GB"
    assert raw.price_range_start_inr is None and raw.price_range_end_inr is None


@pytest.mark.parametrize(
    ("start", "end", "want"),
    [
        ({"currencyCode": "USD", "units": "100"}, None, ("USD", 100, None)),
        # Google leaves `units` out when it is nought.
        ({"currencyCode": "USD"}, {"currencyCode": "USD", "units": "10"}, ("USD", 0, 10)),
        ({"currencyCode": "INR", "units": "400"}, {"currencyCode": "INR", "units": "800"}, None),
        ({"currencyCode": "USD", "units": "1"}, {"currencyCode": "EUR", "units": "9"}, None),
        (None, None, None),
    ],
)
def test_local_range(start, end, want) -> None:
    assert _google(start, end).price_range_local == want


def test_a_place_abroad_never_gets_a_rupee_estimate() -> None:
    assert estimate_cost_band(_item(price_level=2)) is not None  # country unknown: as before
    assert estimate_cost_band(_item(price_level=2, country="IN")) is not None
    assert estimate_cost_band(_item(price_level=2, country="GB")) is None
    assert estimate_cost_band(_item(price_level=2, phone="+44 20 7420 9324")) is None
    assert estimate_cost_band(_item(price_level=2, phone="+91 80 4123 4567")) is not None
    local = {"currency": "GBP", "start": 20, "end": 30}
    assert estimate_cost_band(_item(price_level=2, price_range_local=local)) is None
    assert charges_in_rupees(_item(price_range_start_inr=400, country="NP"))


@pytest.mark.parametrize(
    ("currency", "start", "end", "level"),
    [("USD", 1, 10, 1), ("USD", 20, 30, 2), ("GBP", 50, 60, 3), ("USD", 100, None, 4),
     ("JPY", 1000, 2000, 1), ("XXX", 20, 30, None)],
)
def test_a_local_range_still_matches_a_place_to_the_budget(currency, start, end, level) -> None:
    local = {"currency": currency, "start": start, "end": end}
    assert price_signal(_item(price_range_local=local)).level == level


def test_unset_fields_stay_out_of_the_json_and_odd_values_are_dropped() -> None:
    # A quest saved before these existed must be stored exactly as it was.
    dumped = _item().model_dump(mode="json")
    assert "country" not in dumped and "price_range_local" not in dumped
    odd = _item(country="<b>", price_range_local={"currency": "dollars", "start": 1})
    assert odd.country is None and odd.price_range_local is None


# ── Walkable stops ────────────────────────────────────────────────────────────

LAT, LNG = 40.7081, -73.9571
METRE = 1 / 111_195  # degrees of latitude


def _raw(pid: str, kind: str, metres: float, *, rating=4.5, reviews=2000, level=2) -> RawPlace:
    return RawPlace(
        provider_id=pid, name=pid, address="Brooklyn, NY, USA", lat=LAT + metres * METRE, lng=LNG,
        rating=rating, types=[kind], user_ratings_total=reviews, business_status="OPERATIONAL",
        # A shop that is only a "bakery" may take cake orders and seat nobody.
        price_level=level, primary_type="dessert_shop" if kind == "bakery" else kind, opening_periods=(
            {"open": {"day": 0, "time": "0000"}},
        ),
        price_range_local=("USD", 20, 30) if level else None, country="US",
    )


class City:
    """Answers like Google: the best-known places inside the circle, up to 20."""

    def __init__(self, places: list[RawPlace], cap: int = 20) -> None:
        self.places, self.cap = places, cap
        self.searches: list[tuple[str, int]] = []

    async def geocode(self, query: str) -> ResolvedLocation:
        return ResolvedLocation(name=query, lat=LAT, lng=LNG)

    async def nearby_by_type(self, *, lat, lng, radius_meters, place_type, target_count=None):
        self.searches.append((place_type, radius_meters))
        inside = [
            p for p in self.places
            if place_type in (p.types or []) and haversine_m(lat, lng, p.lat, p.lng) <= radius_meters
        ]
        return sorted(inside, key=lambda p: -(p.user_ratings_total or 0))[: self.cap]

    async def place_hours(self, *, provider_id, weekday) -> PlaceHours:
        return PlaceHours(None, None, True)


def _plan(city: City, *, stops: int = 2, **over) -> Quest:
    req = QuestGenerationRequest(**{
        "location": "Williamsburg, Brooklyn", "occasion": Occasion.date,
        "cost_estimate": CostEstimate.mid, "people": 2, "stop_count": stops,
        "day_part": DayPart.evening, **over,
    })
    return asyncio.run(assemble_quest(req, NearbyPlacesService(city)))


# An evening date for two stops is dinner, then something sweet.
DINNER = _raw("Maison", "restaurant", 0, reviews=3000)


def _across_the_river(count: int) -> list[RawPlace]:
    return [
        _raw(f"Manhattan {i}", "bakery", 2700 + i, rating=4.7, reviews=9000) for i in range(count)
    ]


def test_a_good_place_nearby_beats_a_famous_one_across_the_river() -> None:
    city = City([DINNER, _raw("Corner", "bakery", 500, rating=4.3, reviews=900)]
                + _across_the_river(3))
    quest = _plan(city)
    assert [s.place.name for s in quest.stops] == ["Maison", "Corner"]
    assert quest.stops[0].travel_mode == TravelMode.walking
    assert all(radius != 800 for _, radius in city.searches)  # it was there already: no extra call


def test_with_nothing_walkable_the_near_side_still_beats_the_far_side() -> None:
    city = City([DINNER, _raw("Up the road", "bakery", 1400, rating=4.4, reviews=900)]
                + _across_the_river(3))
    assert _plan(city).stops[1].place.name == "Up the road"


def test_a_full_search_with_nothing_near_looks_around_the_previous_stop() -> None:
    city = City([DINNER, _raw("Corner", "bakery", 500, rating=4.3, reviews=900)]
                + _across_the_river(25))
    quest = _plan(city)
    assert quest.stops[1].place.name == "Corner"
    assert city.searches.count(("bakery", 800)) == 1


def test_a_sparse_area_keeps_its_far_stop_and_pays_for_no_extra_search() -> None:
    city = City([DINNER, *_across_the_river(3)])
    quest = _plan(city)
    assert quest.stops[1].place.name.startswith("Manhattan")
    assert all(radius != 800 for _, radius in city.searches)


def test_a_far_stop_is_kept_when_the_extra_search_finds_nothing() -> None:
    city = City([DINNER, *_across_the_river(25)])
    quest = _plan(city)
    assert quest.stops[1].place.name.startswith("Manhattan")
    assert len(quest.stops) == 2


def test_a_near_place_at_the_wrong_end_of_the_budget_does_not_jump_the_queue() -> None:
    city = City([DINNER, _raw("Gilded", "bakery", 700, rating=4.0, reviews=150, level=4)]
                + _across_the_river(3))
    assert _plan(city).stops[1].place.name.startswith("Manhattan")


def test_being_near_does_not_make_a_cheap_plan_dearer() -> None:
    cheap_far = [
        _raw(f"Cheap {i}", "bakery", 1700 + i, rating=4.5, reviews=2000, level=1) for i in range(3)
    ]
    city = City([DINNER, _raw("Pricier", "bakery", 100, rating=4.5, reviews=2000), *cheap_far])
    assert _plan(city, cost_estimate=CostEstimate.cheap).stops[1].place.name.startswith("Cheap")
    assert _plan(city).stops[1].place.name == "Pricier"


@pytest.mark.parametrize("seed", range(12))
def test_shuffling_a_plan_never_brings_the_far_places_back(seed) -> None:
    near = [_raw(f"Near {i}", "bakery", 300 + i, rating=4.4, reviews=900) for i in range(3)]
    quest = _plan(City([DINNER, *near, *_across_the_river(3)]), variety_seed=seed)
    assert quest.stops[1].place.name.startswith("Near")


def test_no_rupee_total_abroad_and_the_country_reaches_the_page() -> None:
    city = City([DINNER, _raw("Corner", "bakery", 500)])
    quest = _plan(city)
    assert quest.est_total_per_person_min_inr is None and quest.est_total_per_person_max_inr is None
    body = quest.model_dump(mode="json")
    assert body["stops"][0]["place"]["country"] == "US"
    assert body["stops"][0]["place"]["price_range_local"] == {
        "currency": "USD", "start": 20, "end": 30,
    }


def test_swap_options_put_walkable_places_first() -> None:
    city = City([_raw("Corner", "bakery", 500, rating=4.3, reviews=900), *_across_the_river(3)])

    def stop(pid: str, kind: str, category: StopCategory, start: int, metres: float) -> Stop:
        raw = _raw(pid, kind, metres)
        return Stop(
            place=PlaceItem(
                name=pid, address=raw.address, lat=raw.lat, lng=raw.lng, distance_meters=0,
                provider_id=pid, types=[kind], primary_type=kind, price_level=2, country="US",
            ),
            category=category, time_block_start=time(start), time_block_end=time(start + 1),
            why_this_place="Nice.",
        )

    quest = Quest(
        id=uuid.uuid4(), title="T", occasion=Occasion.date, total_duration_minutes=120,
        total_cost_estimate=CostEstimate.mid, narrative="N",
        stops=[
            stop("Maison", "restaurant", StopCategory.restaurant, 19, 0),
            stop("Old", "bakery", StopCategory.cafe, 20, 100),
        ],
    )
    app.dependency_overrides[get_nearby_places_service] = lambda: NearbyPlacesService(city)
    try:
        answer = TestClient(app).post(
            f"/api/quest/{quest.id}/stop/1/alternatives?kind=dessert",
            json=quest.model_dump(mode="json"),
        )
    finally:
        app.dependency_overrides.pop(get_nearby_places_service)
    assert answer.status_code == 200
    options = answer.json()
    assert options[0]["place"]["name"] == "Corner"
    assert len(options) == 4
    assert options[0]["est_cost_per_person_min_inr"] is None
    assert options[0]["delta"]["cost_change"] == 0
    assert haversine_m(LAT, LNG, options[1]["place"]["lat"], LNG) > _WALK_THRESHOLD_M
