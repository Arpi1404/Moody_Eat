"""Swapping a stop for a different kind of place, and adding a stop."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import rate_limit
from config import get_settings
from deps import get_nearby_places_service
from main import app
from curated_quests import CURATED_CITIES
from models import (
    ALLOWED_NEARBY_TYPES,
    COURT_TYPES,
    FILM_MINUTES,
    PLAY_TYPES,
    STOP_KIND_SEARCHES,
    CostEstimate,
    PlaceItem,
    Quest,
    Stop,
    StopKind,
)
from quest_generator import _DWELL, _why
from services.nearby_places_service import NearbyPlacesService
from routes import _KIND_STOPS, _stop_category_for_places
from services.places_provider import RawPlace
from tests.test_nearby_places import FakeProvider, _quest_payload

QUEST_ID = "11111111-1111-4111-8111-111111111111"
FRONTEND_SRC = Path(__file__).resolve().parents[2] / "frontend" / "src"


@pytest.fixture(autouse=True)
def _fresh_rate_limits(monkeypatch):
    """These tests make more stop searches than one hour's allowance."""
    monkeypatch.setattr(rate_limit, "_limiters", {})


class KindProvider(FakeProvider):
    """Returns strong places of whatever type was asked for."""

    def __init__(self, *, empty: bool = False) -> None:
        super().__init__(empty_nearby=empty)

    async def nearby_by_type(self, *, lat, lng, radius_meters, place_type, target_count=None):
        self.nearby_types.append(place_type)
        self.centres.append((lat, lng))
        if self.empty_nearby:
            return []
        return [
            # Already stops in the quest: must never be offered.
            RawPlace("prev", "Previous Place", "Prev Road", 0.0, 0.0, 4.9, [place_type], 900),
            RawPlace("next", "Next Place", "Next Road", 0.002, 0.0, 4.9, [place_type], 900),
            RawPlace(f"{place_type}_a", "Alpha Spot", "A Road", 0.0005, 0.0, 4.8, [place_type], 800),
            RawPlace(f"{place_type}_b", "Beta Spot", "B Road", 0.004, 0.0, 4.5, [place_type], 500),
        ]


def _post(path: str, payload: dict, provider: FakeProvider):
    service = NearbyPlacesService(provider, get_settings())
    app.dependency_overrides[get_nearby_places_service] = lambda: service
    try:
        with TestClient(app) as client:
            return client.post(f"/api/quest/{QUEST_ID}/{path}", json=payload)
    finally:
        app.dependency_overrides.clear()


def _minutes(hhmm: str) -> int:
    hours, minutes = hhmm.split(":")[:2]
    return int(hours) * 60 + int(minutes)


def _dwell_of(stop: dict) -> int:
    return _minutes(stop["time_block_end"]) - _minutes(stop["time_block_start"])


def test_every_kind_searches_one_supported_type() -> None:
    assert set(STOP_KIND_SEARCHES) == set(StopKind)
    for places_type, category in STOP_KIND_SEARCHES.values():
        assert places_type in ALLOWED_NEARBY_TYPES
        assert category in _DWELL


# A court is found by a phrase, not by a nearby search: see "Courts" below.
@pytest.mark.parametrize("kind", [k for k in StopKind if k != StopKind.sport])
def test_swap_by_kind_searches_that_type_once(kind: StopKind) -> None:
    provider = KindProvider()
    res = _post(f"stop/1/alternatives?kind={kind.value}", _quest_payload(), provider)

    places_type, category = STOP_KIND_SEARCHES[kind]
    assert res.status_code == 200
    assert provider.nearby_types == [places_type]
    body = res.json()
    assert {s["place"]["provider_id"] for s in body} == {f"{places_type}_a", f"{places_type}_b"}
    assert all(s["category"] == category.value and s["kind"] == kind.value for s in body)


def test_swap_without_kind_keeps_type_category_and_dwell() -> None:
    provider = KindProvider()
    res = _post("stop/1/alternatives", _quest_payload(), provider)

    assert res.status_code == 200
    assert provider.nearby_types == ["restaurant"]
    for stop in res.json():
        assert stop["category"] == "restaurant"
        assert stop["kind"] is None
        assert _dwell_of(stop) == 60


def test_swap_to_another_kind_uses_that_kinds_dwell_and_counts_it_in_the_delta() -> None:
    res = _post("stop/1/alternatives?kind=coffee", _quest_payload(), KindProvider())

    best = res.json()[0]
    assert _dwell_of(best) == 40  # a coffee, not the dinner's hour
    # Travel barely changes this close in, so the stop ends up about 20 min shorter.
    assert -23 <= best["delta"]["time_change_minutes"] <= -17


def test_swap_within_the_same_category_keeps_the_stops_own_dwell() -> None:
    payload = _quest_payload()
    payload["stops"][1]["time_block_end"] = "21:11"  # a 90-minute dinner

    res = _post("stop/1/alternatives?kind=meal", payload, KindProvider())

    assert all(_dwell_of(stop) == 90 for stop in res.json())


def test_swap_by_kind_works_where_the_stops_own_type_is_unknown() -> None:
    payload = _quest_payload()
    payload["stops"][1]["category"] = "attraction"
    payload["stops"][1]["place"]["types"] = ["point_of_interest"]

    res = _post("stop/1/alternatives?kind=walk", payload, KindProvider())

    assert res.status_code == 200
    assert res.json()


def test_unknown_kind_is_rejected_before_any_search() -> None:
    provider = KindProvider()
    res = _post("stop/1/alternatives?kind=casino", _quest_payload(), provider)

    assert res.status_code == 422
    assert provider.nearby_types == []


def test_nothing_of_that_kind_nearby_is_an_empty_list() -> None:
    res = _post("stop/1/alternatives?kind=bowling", _quest_payload(), KindProvider(empty=True))

    assert res.status_code == 200
    assert res.json() == []


# ── The wanted sort of place comes first ──────────────────────────────────────


class MixedBakeries(FakeProvider):
    """A highly rated shop that takes cake orders, and weaker places to sit."""

    async def nearby_by_type(self, *, lat, lng, radius_meters, place_type, target_count=None):
        self.nearby_types.append(place_type)
        return [
            RawPlace("orders", "Cake Orders", "A Road", 0.0005, 0.0, 4.9, ["bakery"],
                     user_ratings_total=900, primary_type="cake_shop"),
            RawPlace("sweet", "Sweet Table", "B Road", 0.003, 0.0, 4.3, ["bakery"],
                     user_ratings_total=150, primary_type="dessert_shop"),
            RawPlace("seated", "Corner Bakery", "C Road", 0.004, 0.0, 4.1, ["bakery", "cafe"],
                     user_ratings_total=120, primary_type="bakery"),
        ]


@pytest.mark.parametrize("path", ["stop/1/alternatives?kind=dessert", "stop/1/additions?kind=dessert"])
@pytest.mark.parametrize("occasion", ["date", "family"])
def test_dessert_offers_places_to_sit_before_a_cake_order_shop(path: str, occasion: str) -> None:
    payload = {**_quest_payload(), "occasion": occasion}

    res = _post(path, payload, MixedBakeries())

    assert res.status_code == 200
    offered = [stop["place"]["provider_id"] for stop in res.json()]
    assert offered[-1] == "orders"  # last, but still offered
    assert set(offered[:2]) == {"sweet", "seated"}


def test_every_kind_is_ordered_by_a_stop_the_generator_knows() -> None:
    assert set(_KIND_STOPS) == set(StopKind)
    for kind, (places_type, category) in STOP_KIND_SEARCHES.items():
        template = _KIND_STOPS[kind]
        assert template.category == category, kind
        assert places_type in template.places_types, kind


# ── Films ──────────────────────────────────────────────────────────────────────


def _payload_with_middle_stop(category: str, types: list[str], end: str) -> dict:
    """The middle stop (it starts at 19:41) as something else, ending at `end`."""
    payload = _quest_payload()
    stop = payload["stops"][1]
    stop["category"] = category
    stop["place"]["types"] = types
    stop["time_block_end"] = end
    return payload


@pytest.mark.parametrize(
    ("category", "types", "end", "expected"),
    [
        ("restaurant", ["restaurant"], "20:41", FILM_MINUTES),
        ("activity", ["bowling_alley"], "20:41", FILM_MINUTES),
        # A generated quest gives a film the activity hour; asking for a film fixes it.
        ("activity", ["movie_theater"], "20:41", FILM_MINUTES),
        ("activity", ["movie_theater"], "22:41", 180),
    ],
)
def test_swapping_to_a_film_gives_it_a_films_length(category, types, end, expected) -> None:
    payload = _payload_with_middle_stop(category, types, end)

    res = _post("stop/1/alternatives?kind=movie", payload, KindProvider())

    assert res.status_code == 200
    assert {_dwell_of(stop) for stop in res.json()} == {expected}


def test_swapping_a_film_for_another_activity_does_not_keep_the_films_length() -> None:
    payload = _payload_with_middle_stop("activity", ["movie_theater"], "22:11")

    res = _post("stop/1/alternatives?kind=bowling", payload, KindProvider())

    assert {_dwell_of(stop) for stop in res.json()} == {60}


def test_a_similar_swap_of_a_film_keeps_its_length_as_before() -> None:
    payload = _payload_with_middle_stop("activity", ["movie_theater"], "20:41")

    res = _post("stop/1/alternatives", payload, KindProvider())

    assert {_dwell_of(stop) for stop in res.json()} == {60}


def test_an_added_film_gets_a_films_length() -> None:
    res = _post("stop/1/additions?kind=movie", _quest_payload(), KindProvider())

    best = res.json()[0]
    assert _dwell_of(best) == FILM_MINUTES
    assert best["delta"]["time_change_minutes"] >= FILM_MINUTES


# ── Adding a stop ──────────────────────────────────────────────────────────────


def test_addition_is_searched_around_the_stop_before_it() -> None:
    provider = KindProvider()
    res = _post("stop/1/additions?kind=coffee", _quest_payload(), provider)

    assert res.status_code == 200
    assert provider.geocode_queries == []
    assert provider.centres == [(0.001, 0.0)]
    assert provider.nearby_types == ["cafe"]
    body = res.json()
    assert {s["place"]["provider_id"] for s in body} == {"cafe_a", "cafe_b"}
    best = body[0]
    # Starts after the stop it follows ends (20:41) plus the walk there.
    assert _minutes(best["time_block_start"]) > _minutes("20:41")
    assert _dwell_of(best) == 40
    assert best["kind"] == "coffee"
    assert best["travel_to_next_minutes"] is not None
    # Adding it makes the quest longer by at least the time spent there.
    assert best["delta"]["time_change_minutes"] >= 40
    assert best["delta"]["distance_change_meters"] >= 0


def test_addition_is_measured_against_the_hop_the_quest_has() -> None:
    payload = _quest_payload()
    payload["stops"][1]["travel_to_next_minutes"] = 25  # written by hand

    res = _post("stop/1/additions?kind=coffee", payload, KindProvider())

    best = res.json()[0]
    there = _minutes(best["time_block_start"]) - _minutes("20:41")
    onward = best["travel_to_next_minutes"]
    assert best["delta"]["time_change_minutes"] == there + 40 + onward - 25


def test_addition_after_the_last_stop_has_no_onward_leg() -> None:
    res = _post("stop/2/additions?kind=dessert", _quest_payload(), KindProvider())

    assert res.status_code == 200
    best = res.json()[0]
    assert best["travel_to_next_minutes"] is None
    assert best["travel_mode"] is None
    # Dessert reads as a café (it showed as "Spot"), with a café's 40 minutes.
    assert best["category"] == "cafe"
    assert _dwell_of(best) == 40


def test_addition_needs_a_kind() -> None:
    provider = KindProvider()
    res = _post("stop/1/additions", _quest_payload(), provider)

    assert res.status_code == 422
    assert provider.nearby_types == []


def test_addition_is_refused_on_a_full_quest_without_spending_a_search() -> None:
    payload = _quest_payload()
    extra = {**payload["stops"][-1], "place": {**payload["stops"][-1]["place"], "provider_id": "fourth"}}
    payload["stops"].append(extra)
    provider = KindProvider()

    res = _post("stop/1/additions?kind=coffee", payload, provider)

    assert res.status_code == 422
    assert provider.nearby_types == []


@pytest.mark.parametrize("index", [-1, 3])
def test_addition_after_a_stop_that_does_not_exist(index: int) -> None:
    res = _post(f"stop/{index}/additions?kind=coffee", _quest_payload(), KindProvider())

    assert res.status_code == 404


# ── Courts ─────────────────────────────────────────────────────────────────────


def _court(pid, name, primary, types, *, lat=0.002, rating=4.6, reviews=300, status="OPERATIONAL"):
    return RawPlace(pid, name, "Court Road", lat, 0.0, rating, types, reviews, status,
                    primary_type=primary)


# Km to degrees of latitude, near the equator.
_KM = 1 / 111.0

COURTS = [
    # Google files real courts under gym, school, finance or store as well.
    _court("club", "Smash Club", "sports_club",
           ["sports_club", "gym", "cafe", "athletic_field"], lat=0.001),
    _court("hall", "Rally Hall", "sports_activity_location",
           ["sports_activity_location", "school", "finance"], lat=0.002),
    _court("arena", "Net Arena", "sports_complex",
           ["sports_complex", "store"], lat=0.003),
    _court("shop", "Racket Shop", "sporting_goods_store",
           ["sporting_goods_store", "store", "sports_activity_location"]),
    _court("coach", "Smash Court", "sports_school",
           ["sports_school", "school", "sports_activity_location"]),
    _court("academy", "Ace Badminton Academy", "sports_club", ["sports_club"]),
    _court("closed", "Shut Court", "sports_club", ["sports_club"], status="CLOSED_PERMANENTLY"),
    _court("quiet", "New Court", "sports_club", ["sports_club"], reviews=20),
    _court("cafe", "Court Cafe", "cafe", ["cafe", "restaurant"]),
    _court("away", "Far Court", "sports_club", ["sports_club"], lat=6 * _KM),
    # A pool and a park that also have a court: offered, but after real courts.
    _court("pool", "Blue Pool", "swimming_pool",
           ["swimming_pool", "sports_activity_location"], lat=0.0005, rating=4.9, reviews=3000),
    _court("park", "Green Park", "park",
           ["park", "sports_activity_location"], lat=0.0005, rating=4.9, reviews=3000),
]
REAL_COURTS = {"club", "hall", "arena"}


class CourtProvider(KindProvider):
    def __init__(self, found=None) -> None:
        super().__init__()
        self.found = COURTS if found is None else found
        self.texts: list[dict] = []

    async def search_by_text(self, *, text, lat, lng, included_type=None, bias_radius_m=None):
        self.texts.append({"text": text, "bias_radius_m": bias_radius_m, "included_type": included_type})
        self.centres.append((lat, lng))
        return list(self.found)


# Swap and Add already hold the stop's position, so no search looks it up.
@pytest.mark.parametrize(
    ("path", "centre"),
    [
        ("stop/1/alternatives", (0.0, 0.0)),  # around the stop before
        ("stop/1/alternatives?kind=coffee", (0.0, 0.0)),
        ("stop/1/additions?kind=coffee", (0.001, 0.0)),  # around the stop it follows
        ("stop/1/additions?kind=sport", (0.001, 0.0)),  # the phrase search
        ("stop/1/alternatives?kind=sport", (0.0, 0.0)),
    ],
)
def test_a_stop_search_is_centred_on_the_stop_with_no_geocode(path, centre) -> None:
    provider = CourtProvider()
    res = _post(path, _quest_payload(), provider)

    assert res.status_code == 200
    assert provider.geocode_queries == []
    assert provider.centres == [centre]


def _ids(res) -> list[str]:
    return [s["place"]["provider_id"] for s in res.json()]


@pytest.mark.parametrize("path", ["stop/1/alternatives?kind=sport", "stop/1/additions?kind=sport"])
def test_the_sport_kind_makes_one_text_search_and_no_nearby_search(path: str) -> None:
    provider = CourtProvider()
    res = _post(path, _quest_payload(), provider)

    assert res.status_code == 200
    assert provider.nearby_types == []
    assert [t["text"] for t in provider.texts] == ["badminton, pickleball or table tennis court"]
    assert provider.texts[0]["bias_radius_m"] == 5_000
    body = res.json()
    assert all(s["category"] == "activity" and s["kind"] == "sport" for s in body)
    assert {_dwell_of(s) for s in body} == {_DWELL[STOP_KIND_SEARCHES[StopKind.sport][1]]}


def test_nearby_endpoint_finds_courts_by_phrase() -> None:
    provider = CourtProvider()
    service = NearbyPlacesService(provider, get_settings())
    app.dependency_overrides[get_nearby_places_service] = lambda: service
    try:
        with TestClient(app) as client:
            res = client.post(
                "/api/places/nearby",
                json={"query": "1.0,2.0", "categories": ["sports_complex"], "radius_meters": 3000},
            )
    finally:
        app.dependency_overrides.clear()

    assert res.status_code == 200
    assert provider.nearby_types == []
    assert len(provider.texts) == 1
    assert {p["provider_id"] for p in res.json()["places"]} >= REAL_COURTS


def test_only_real_courts_are_offered() -> None:
    res = _post("stop/1/alternatives?kind=sport", _quest_payload(), CourtProvider())

    offered = set(_ids(res))
    # Kept: the club tagged gym, the hall tagged school and finance, the arena tagged store.
    assert REAL_COURTS <= offered
    # Dropped: a shop, a coaching school, an academy, a closed place, too few
    # reviews, no court type, 6 km away.
    assert offered.isdisjoint({"shop", "coach", "academy", "closed", "quiet", "cafe", "away"})


def test_a_pool_or_park_with_a_court_comes_after_real_courts() -> None:
    res = _post("stop/1/alternatives?kind=sport", _quest_payload(), CourtProvider())

    ids = _ids(res)
    assert {"pool", "park"} <= set(ids)
    assert set(ids[:3]) == REAL_COURTS
    assert set(ids[3:]) == {"pool", "park"}


def test_a_search_with_the_new_places_api_off_is_unavailable() -> None:
    settings = get_settings().model_copy(update={"use_new_places_api": False})
    service = NearbyPlacesService(CourtProvider(), settings)
    app.dependency_overrides[get_nearby_places_service] = lambda: service
    try:
        with TestClient(app) as client:
            res = client.post(f"/api/quest/{QUEST_ID}/stop/1/alternatives?kind=sport", json=_quest_payload())
    finally:
        app.dependency_overrides.clear()

    assert res.status_code == 503


def _middle_stop_as(category: str, types: list[str], primary: str | None) -> dict:
    payload = _quest_payload()
    stop = payload["stops"][1]
    stop["category"] = category
    stop["place"]["types"] = types
    if primary is not None:
        stop["place"]["primary_type"] = primary
    return payload


@pytest.mark.parametrize(
    ("types", "primary"),
    [
        # A club Google files mainly as a gym-and-cafe: the primary type decides.
        (["gym", "cafe", "athletic_field"], "sports_club"),
        # A quest saved before primary types: the court tags are all there is.
        (["athletic_field", "sports_activity_location"], None),
    ],
)
def test_similar_on_a_court_searches_for_courts(types, primary) -> None:
    provider = CourtProvider()
    res = _post("stop/1/alternatives", _middle_stop_as("activity", types, primary), provider)

    assert res.status_code == 200
    assert provider.nearby_types == []
    assert len(provider.texts) == 1
    assert "call ahead to book a court" in res.json()[0]["why_this_place"].lower()


def test_similar_on_a_bowling_alley_still_searches_bowling_alleys() -> None:
    provider = CourtProvider()
    payload = _middle_stop_as("activity", ["bowling_alley", "sports_activity_location"], "bowling_alley")
    res = _post("stop/1/alternatives", payload, provider)

    assert res.status_code == 200
    assert provider.nearby_types == ["bowling_alley"]
    assert provider.texts == []


@pytest.mark.parametrize("path", ["stop/1/alternatives?kind=sport", "stop/1/additions?kind=sport"])
def test_a_court_note_tells_people_to_book(path: str) -> None:
    res = _post(path, _quest_payload(), CourtProvider())

    for stop in res.json():
        assert stop["why_this_place"].endswith("call ahead to book a court.")


@pytest.mark.parametrize("path", ["stop/1/alternatives?kind=coffee", "stop/1/additions?kind=bowling"])
def test_other_kinds_have_no_booking_note(path: str) -> None:
    res = _post(path, _quest_payload(), KindProvider())

    assert all("book" not in s["why_this_place"] for s in res.json())


def test_why_is_unchanged_without_an_extra_note() -> None:
    place = PlaceItem(name="X", address="A", lat=0, lng=0, distance_meters=0,
                      rating=4.5, user_ratings_total=100, types=["cafe"], provider_id="x")

    plain = _why(place, CostEstimate.cheap, 300)
    noted = _why(place, CostEstimate.cheap, 300, "call ahead to book a court")

    assert noted == plain[:-1] + ", call ahead to book a court."
    assert "book" not in plain


# ── Places to play ─────────────────────────────────────────────────────────────


def _stop_of(category: str, types: list[str] | None, primary: str | None = None) -> Stop:
    return Quest(**_middle_stop_as(category, types, primary)).stops[1]


def test_every_curated_stop_has_a_search_type() -> None:
    for city in CURATED_CITIES:
        for quest in city.quests:
            for stop in quest.stops:
                assert _stop_category_for_places(stop) in ALLOWED_NEARBY_TYPES, stop.place.name


def test_curated_play_places_search_for_play() -> None:
    wanted = {
        "Mystery Rooms",
        "Mystery Rooms Golf Course Road",
        "ISKATE by Roseate",
        "Potters' Hub",
        "Breakout Escape Rooms, Koramangala",
    }
    found = {
        stop.place.name: _stop_category_for_places(stop)
        for city in CURATED_CITIES
        for quest in city.quests
        for stop in quest.stops
        if stop.place.name in wanted
    }

    assert set(found) == wanted
    assert set(found.values()) == {"amusement_center"}


@pytest.mark.parametrize(
    ("category", "types", "primary", "expected"),
    [
        ("activity", ["ice_skating_rink"], None, "amusement_center"),
        ("activity", ["art_studio"], None, "amusement_center"),
        ("activity", None, None, "amusement_center"),
        ("other", ["go_karting_venue"], None, "amusement_center"),
        ("other", None, "go_karting_venue", "amusement_center"),
        ("activity", ["sports_complex", "adventure_sports_center", "amusement_center"], None, "amusement_center"),
        ("activity", ["cafe", "amusement_center"], None, "amusement_center"),
        ("activity", ["tourist_attraction", "amusement_center"], "amusement_center", "amusement_center"),
        ("activity", ["amusement_park", "amusement_center"], None, "amusement_park"),
        ("activity", ["bowling_alley", "sports_complex"], "bowling_alley", "bowling_alley"),
        ("attraction", ["hindu_temple", "place_of_worship"], None, "tourist_attraction"),
        ("attraction", ["garden", "cafe", "park"], None, "park"),
        ("other", ["market"], None, "tourist_attraction"),
        ("other", ["bakery", "cafe"], None, "bakery"),
        ("activity", ["athletic_field", "sports_activity_location"], None, "sports_complex"),
        ("activity", ["gym", "cafe", "athletic_field"], "sports_club", "sports_complex"),
        ("activity", ["gym", "cafe", "athletic_field"], None, "sports_complex"),
    ],
)
def test_every_stop_gets_a_search_type(category, types, primary, expected) -> None:
    assert _stop_category_for_places(_stop_of(category, types, primary)) == expected


def _play(pid, name, primary, types, *, lat=0.001, rating=4.6, reviews=500):
    return RawPlace(pid, name, "Play Road", lat, 0.0, rating, types, reviews, "OPERATIONAL",
                    primary_type=primary)


def test_similar_on_an_escape_room_searches_once_for_places_to_play() -> None:
    provider = KindProvider()
    payload = _middle_stop_as("activity", ["amusement_center"], None)

    res = _post("stop/1/alternatives", payload, provider)

    assert res.status_code == 200
    assert provider.nearby_types == ["amusement_center"]
    body = res.json()
    assert body
    for stop in body:
        assert stop["category"] == "activity"
        assert _dwell_of(stop) == 60  # the old stop's length


class PlayProvider(KindProvider):
    async def nearby_by_type(self, *, lat, lng, radius_meters, place_type, target_count=None):
        self.nearby_types.append(place_type)
        return [
            _play("room", "Escape Room", "amusement_center", ["amusement_center"], lat=0.0005),
            _play("soft_tag", "Tumble Town", "amusement_center",
                  ["amusement_center", "indoor_playground"], lat=0.0006),
            _play("soft_name", "Kids Fun Zone", "amusement_center", ["amusement_center"], lat=0.0007),
            _play("lanes", "Strike Arcade", "amusement_center",
                  ["amusement_center", "indoor_playground", "bowling_alley"], lat=0.0008),
            _play("diner", "Grand Diner", "european_restaurant",
                  ["european_restaurant", "amusement_center"], lat=0.0004, rating=4.9, reviews=2000),
            _play("quiet", "Quiet Room", "amusement_center", ["amusement_center"], reviews=120),
            _play("meh", "Meh Room", "amusement_center", ["amusement_center"], rating=3.9),
        ]


@pytest.mark.parametrize(
    ("occasion", "kept_soft"),
    [("friends", False), ("family", True)],
)
def test_similar_on_a_play_place_leaves_out_soft_play_unless_a_family_quest(occasion, kept_soft) -> None:
    payload = _middle_stop_as("activity", ["amusement_center"], None)
    payload["occasion"] = occasion

    res = _post("stop/1/alternatives", payload, PlayProvider())

    ids = _ids(res)
    assert res.status_code == 200
    assert ("soft_tag" in ids) is kept_soft
    assert ("soft_name" in ids) is kept_soft
    assert {"room", "lanes", "diner"} <= set(ids)
    assert "quiet" not in ids
    assert "meh" not in ids
    assert ids[-1] == "diner"  # has the tag, but is not a place to play


class SpreadProvider(KindProvider):
    """One place a short walk away, one a longer walk and one a ride."""

    async def nearby_by_type(self, *, lat, lng, radius_meters, place_type, target_count=None):
        return [
            _play(f"{km}km", f"{km} km", place_type, [place_type], lat=lat + km * _KM)
            for km in (0.3, 0.7, 2)
        ]


def test_a_first_stop_says_nothing_about_the_way_from_a_previous_stop() -> None:
    first = _post("stop/0/alternatives", _quest_payload(), SpreadProvider()).json()
    middle = _post("stop/1/alternatives", _quest_payload(), SpreadProvider()).json()

    assert len(first) == len(middle) == 3
    assert not any(re.search("walk|ride|previous", s["why_this_place"]) for s in first)
    assert all(re.search("walk|ride", s["why_this_place"]) for s in middle)


# ── Frontend mirrors ───────────────────────────────────────────────────────────


def test_frontend_offers_exactly_these_kinds_with_matching_types() -> None:
    source = (FRONTEND_SRC / "lib" / "stopKinds.ts").read_text()
    offered = dict(re.findall(r"key: '(\w+)',[^}]*?placeType: '(\w+)'", source, re.S))

    assert offered == {kind.value: search[0] for kind, search in STOP_KIND_SEARCHES.items()}


def _ts_set(name: str) -> set[str]:
    source = (FRONTEND_SRC / "lib" / "questBuild.ts").read_text()
    body = re.search(rf"const {name} = new Set\(\[(.*?)\]\)", source, re.S).group(1)
    return set(re.findall(r"'(\w+)'", body))


def test_frontend_knows_the_same_courts_and_places_to_play() -> None:
    assert _ts_set("COURT_TYPES") == COURT_TYPES
    assert _ts_set("PLAY_TYPES") == PLAY_TYPES


def test_frontend_gives_a_film_the_same_length() -> None:
    source = (FRONTEND_SRC / "lib" / "questBuild.ts").read_text()

    assert f"export const FILM_MINUTES = {FILM_MINUTES}\n" in source


def test_frontend_knows_every_distance_note_the_engine_writes() -> None:
    """The quest page drops these notes once the stop before has changed."""
    place_kwargs = dict(name="x", address="y", lat=0.0, lng=0.0, distance_meters=0, provider_id="p")

    # 700 m reads as an easy walk whether the walking limit is 800 m or more.
    notes = {
        _why(PlaceItem(**place_kwargs), CostEstimate.mid, dist).rstrip(".").lower()
        for dist in (100.0, 700.0, 2000.0, 5000.0)
    }
    source = (FRONTEND_SRC / "lib" / "questBuild.ts").read_text().lower()

    assert len(notes) == 4
    for note in notes:
        assert f"'{note}'" in source
