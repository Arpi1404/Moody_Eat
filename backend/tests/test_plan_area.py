"""Plans a person who knows the city would make: they stay in the area that
was asked for, a stop lasts as long as the place takes, and nothing on them is
a shop, a banquet hall or a housing society's garden. Each test is a fault
found on 22 Dec 2026 in 24 plans built on the live site."""

import asyncio
from collections import Counter
from datetime import date, time, timedelta

import pytest

from models import CostEstimate, Occasion, PlaceItem, QuestGenerationRequest
from quest_generator import (
    _AREA_REACH_M,
    _dwell_for,
    _first_stop_fit,
    _why,
    assemble_quest,
)
from quest_templates import (
    DINNER,
    MEAL,
    OPEN_AIR_PRIMARY_TYPES,
    QUIET,
    SIGHT,
    STROLL,
    is_big_chain,
)
from services.google_places import _ALSO_SEARCHED_WITH, _new_periods_to_legacy
from services.nearby_places_service import NearbyPlacesService
from services.place_utils import haversine_meters
from services.places_provider import RawPlace, ResolvedLocation

_TODAY = date.today()
SATURDAY = _TODAY + timedelta(days=(5 - _TODAY.weekday()) % 7)

# Degrees of latitude from the searched spot (0, 0).
WALK = 0.002      # 220 m
IN_AREA = 0.018   # 2 km
FAR = 0.072       # 8 km


@pytest.fixture(autouse=True)
def fake_narrative(monkeypatch):
    async def _narrative(**kwargs) -> str:
        return "A test quest."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", _narrative)


def _hours(open_h: int, close_h: int) -> list[dict]:
    return [
        {
            "open": {"day": d, "hour": open_h, "minute": 0},
            "close": {"day": (d + close_h // 24) % 7, "hour": close_h % 24, "minute": 0},
        }
        for d in range(7)
    ]


ALL_DAY = _hours(9, 26)


def _raw(pid, name, primary, *, lat=WALK, hours=ALL_DAY, rating=4.5, reviews=900, tags=()):
    return RawPlace(
        pid, name, "Road", lat, 0.0, rating, [primary, *tags], reviews,
        primary_type=primary,
        opening_periods=None if hours is None else tuple(_new_periods_to_legacy(hours)),
        utc_offset_minutes=330,
    )


class City:
    """Places by type, each returned only to a search wide enough to reach it,
    as Google does."""

    def __init__(self, pools: dict[str, list[RawPlace]]) -> None:
        self.pools = pools
        self.searches: list[tuple[str, int]] = []

    async def geocode(self, query: str) -> ResolvedLocation:
        return ResolvedLocation(name=query, lat=0.0, lng=0.0)

    async def nearby_by_type(self, *, lat, lng, radius_meters, place_type, target_count=None):
        self.searches.append((place_type, radius_meters))
        return [
            p for p in self.pools.get(place_type, [])
            if haversine_meters(lat, lng, p.lat, p.lng) <= radius_meters
        ]

    async def place_hours(self, *, provider_id: str, weekday: int):
        raise AssertionError("hours come with the search")


def _run(city, occasion, stops, start_time):
    req = QuestGenerationRequest(
        location="Colaba, Mumbai", occasion=occasion, cost_estimate=CostEstimate.mid,
        people=4, stop_count=stops, start_date=SATURDAY, start_time=start_time,
    )
    return asyncio.run(assemble_quest(req, NearbyPlacesService(city)))


def _names(quest) -> list[str]:
    return [s.place.name for s in quest.stops]


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def _length(stop) -> int:
    return (_minutes(stop.time_block_end) - _minutes(stop.time_block_start)) % 1440


# ── Staying in the area ───────────────────────────────────────────────────────

def _colaba(*, cinema: bool) -> City:
    return City({
        "restaurant": [_raw("dinner", "Colaba Kitchen", "indian_restaurant", tags=("restaurant",))],
        # The only bowling is 8 km away, as The Game in Worli is from Colaba.
        "bowling_alley": [
            _raw(f"bowl{i}", f"Far Bowling {i}", "bowling_alley", lat=FAR + i * 0.0001, rating=4.8)
            for i in range(3)
        ],
        "movie_theater": (
            [_raw("regal", "Regal Cinema", "movie_theater", lat=WALK * 2)] if cinema else []
        ),
        "bakery": [_raw("sweet", "Colaba Sweets", "dessert_shop", tags=("bakery",))],
        "bar": [_raw("bar", "Colaba Bar", "bar", hours=_hours(12, 27))],
    })


def test_a_kind_of_place_in_the_area_beats_an_earlier_kind_far_away() -> None:
    """Bowling is tried before a film. With the only bowling 8 km off and a
    cinema round the corner, the night stays in Colaba."""
    quest = _run(_colaba(cinema=True), Occasion.friends, 3, "20:00")

    assert _names(quest) == ["Colaba Kitchen", "Regal Cinema", "Colaba Bar"]
    assert all(s.place.distance_meters <= _AREA_REACH_M for s in quest.stops)


def test_a_plan_does_not_leave_the_area_in_the_middle_and_come_back() -> None:
    """Nothing to do in the area at all: the stop is left out for a spare,
    not filled 8 km away with a ride back for the bar."""
    quest = _run(_colaba(cinema=False), Occasion.friends, 3, "20:00")

    assert not any(name.startswith("Far Bowling") for name in _names(quest))
    assert set(_names(quest)) == {"Colaba Kitchen", "Colaba Bar", "Colaba Sweets"}
    for stop in quest.stops[:-1]:
        assert stop.travel_to_next_minutes <= 5


def test_an_area_with_nothing_still_gets_a_plan_from_farther_out() -> None:
    """Going wider is the fallback, not gone: a first stop may be far when
    the area has no kind of place the stop can be."""
    city = City({
        "bowling_alley": [
            _raw(f"bowl{i}", f"Far Bowling {i}", "bowling_alley", lat=FAR + i * 0.0001)
            for i in range(3)
        ],
        "restaurant": [
            _raw("near_bowling", "Mall Kitchen", "indian_restaurant", lat=FAR + 0.001,
                 tags=("restaurant",)),
        ],
    })

    quest = _run(city, Occasion.friends, 2, "17:30")

    assert _names(quest)[0].startswith("Far Bowling")
    assert "Mall Kitchen" in _names(quest)


def test_the_area_sweep_costs_no_search_where_the_area_has_the_place() -> None:
    """One search per kind of stop in a busy area, as before."""
    plenty = lambda kind, primary, tags=(): [  # noqa: E731
        _raw(f"{kind}{i}", f"{kind} {i}", primary, lat=WALK + i * 0.0005, tags=tags)
        for i in range(4)
    ]
    city = City({
        "restaurant": plenty("kitchen", "indian_restaurant", ("restaurant",)),
        "bakery": plenty("sweet", "dessert_shop", ("bakery",)),
    })

    _run(city, Occasion.date, 2, "19:00")

    counts = Counter(place_type for place_type, _ in city.searches)
    assert counts["restaurant"] == 1
    assert counts["bakery"] == 1


def test_the_first_stop_is_a_walk_from_the_spot_before_a_better_known_place_a_ride_away() -> None:
    """Hauz Khas Village opened at Rajinder Da Dhaba, 2 km off: 51,689
    reviews against a village restaurant's few thousand."""
    city = City({
        "restaurant": [
            _raw("famous", "Famous Dhaba", "north_indian_restaurant", lat=IN_AREA,
                 rating=4.2, reviews=51_689, tags=("restaurant",)),
            _raw("village", "Village Kitchen", "indian_restaurant", lat=WALK,
                 rating=4.3, reviews=3_000, tags=("restaurant",)),
            _raw("other", "Other Kitchen", "indian_restaurant", lat=IN_AREA * 1.2,
                 rating=4.1, reviews=900, tags=("restaurant",)),
        ],
    })

    quest = _run(city, Occasion.friends, 1, "20:30")

    assert _names(quest) == ["Village Kitchen"]


def test_first_stop_fit_counts_a_walk_as_near_and_a_ride_as_less() -> None:
    assert _first_stop_fit(700.0) == _first_stop_fit(0.0)
    assert _first_stop_fit(2_000.0) < _first_stop_fit(1_200.0) < _first_stop_fit(800.0)


# ── How long a stop takes ─────────────────────────────────────────────────────

def _item(name, primary, types=(), *, reviews=900, rating=4.5, level=None) -> PlaceItem:
    return PlaceItem(
        provider_id=name, name=name, address="Road", lat=0.0, lng=0.0, distance_meters=0,
        rating=rating, user_ratings_total=reviews, types=[*(types or (primary,))],
        primary_type=primary, price_level=level,
    )


@pytest.mark.parametrize(
    "tmpl, place, minutes",
    [
        (STROLL, _item("Lodhi Garden", "park"), 30),
        (QUIET, _item("National Gallery of Modern Art", "art_gallery"), 45),
        (SIGHT, _item("Darshan Museum", "museum"), 60),
        (SIGHT, _item("Nehru Planetarium", "planetarium"), 60),
        (SIGHT, _item("Agrasen ki Baoli", "historical_landmark"), 45),
        # No primary type: Google's tags say it is a museum.
        (SIGHT, _item("Memorial House", None, ("tourist_attraction", "museum")), 60),
        (DINNER, _item("Corner Kitchen", "indian_restaurant", level=2), 60),
        (DINNER, _item("Olive Bar and Kitchen", "restaurant", level=4), 90),
        (MEAL, _item("The Table", "fine_dining_restaurant"), 90),
    ],
)
def test_a_stop_lasts_as_long_as_the_place_takes(tmpl, place, minutes) -> None:
    assert _dwell_for(tmpl, place) == minutes


def test_a_museum_on_a_plan_gets_its_hour() -> None:
    city = City({
        "cafe": [_raw("cafe", "Corner Cafe", "cafe")],
        "art_gallery": [],
        "park": [],
        "library": [],
        "book_store": [],
        "tourist_attraction": [],
        "museum": [_raw("museum", "City Museum", "museum", lat=WALK * 2, hours=_hours(10, 18))],
    })

    quest = _run(city, Occasion.solo, 3, "14:00")

    museum = next(s for s in quest.stops if s.place.name == "City Museum")
    assert _length(museum) == 60


# ── Why this place ────────────────────────────────────────────────────────────

def test_a_long_ride_is_not_called_a_quick_one() -> None:
    place = _item("The Game", "bowling_alley")

    assert "a quick ride" in _why(place, CostEstimate.mid, 2_000.0)
    far = _why(place, CostEstimate.mid, 8_234.0)
    assert "quick" not in far
    assert "a longer ride from the previous stop" in far


def test_a_famous_place_is_said_to_be_one() -> None:
    dhaba = _item("Rajinder Da Dhaba", "north_indian_restaurant", rating=4.2, reviews=51_689)
    small = _item("Corner Kitchen", "indian_restaurant", rating=4.2, reviews=600)

    assert "best-known" in _why(dhaba, CostEstimate.mid, None)
    assert "best-known" not in _why(small, CostEstimate.mid, None)
    # The site splits the line on ", ": no note may hold a comma of its own.
    assert all("," not in part for part in _why(dhaba, CostEstimate.mid, 400.0).split(", "))


# ── What is never a stop ──────────────────────────────────────────────────────

def _found(place_type: str, places: list[RawPlace]) -> list[str]:
    drops: Counter[str] = Counter()
    kept = NearbyPlacesService._quality_filter(
        places, requested_place_type=place_type, drop_counts=drops
    )
    return [p.name for p in kept]


def test_a_shop_that_sells_pet_fish_is_not_an_aquarium() -> None:
    shop = RawPlace("a", "Sai Fish Aquarium", "Shop No 13", 0.0, 0.0, 4.0, ["aquarium"], 206)
    real = RawPlace("b", "City Aquarium", "Marine Drive", 0.0, 0.0, 4.2,
                    ["aquarium", "tourist_attraction"], 18_000)

    assert _found("aquarium", [shop, real]) == ["City Aquarium"]


def test_a_housing_society_garden_is_not_a_park() -> None:
    private = RawPlace("a", "Kakatiya Hills Residents Welfare Park", "Road", 0.0, 0.0, 4.5,
                       ["park"], 214)
    public = RawPlace("b", "KBR National Park", "Road", 0.0, 0.0, 4.5, ["park"], 30_000)
    colony = RawPlace("c", "Defence Colony Park", "Road", 0.0, 0.0, 4.4, ["park"], 2_000)
    garden = RawPlace("d", "Agri-Horticultural Society of India", "Road", 0.0, 0.0, 4.4,
                      ["park"], 9_000)

    assert _found("park", [private, public, colony, garden]) == [
        "KBR National Park", "Defence Colony Park", "Agri-Horticultural Society of India",
    ]


def test_a_bakery_that_sells_to_other_shops_is_not_a_dessert_stop() -> None:
    wholesale = RawPlace("a", "Sweet County", "Road", 0.0, 0.0, 4.6,
                         ["cake_shop", "bakery", "wholesaler", "manufacturer"], 282)
    cafe = RawPlace("b", "Theos", "Road", 0.0, 0.0, 4.4, ["bakery", "cafe"], 900)

    assert _found("bakery", [wholesale, cafe]) == ["Theos"]


@pytest.mark.parametrize(
    "name", ["Canto - Restaurant and Banquet", "Royal Banquets", "Sharma Caterers", "Bowl Cloud Kitchen"],
)
def test_a_banquet_hall_is_passed_over_for_a_meal(name) -> None:
    assert not DINNER.suits(name, "restaurant", ["restaurant"])
    assert not MEAL.suits(name, "restaurant", ["restaurant"])
    assert DINNER.suits("Olive Bar and Kitchen", "restaurant", ["restaurant"])


@pytest.mark.parametrize(
    "name",
    [
        "Nothing Before Coffee Cafe - Malviya Nagar, New Delhi",
        "Nothing Before Coffee Cafe - C - Scheme, Jaipur",
        "The Chocolate Room",
        "Chai Sutta Bar",
    ],
)
def test_more_chains_are_known(name) -> None:
    assert is_big_chain(name)


@pytest.mark.parametrize("name", ["Third Wave Coffee - Khan Market", "Colaba SOCIAL", "German Bakery"])
def test_local_names_are_not_called_chains(name) -> None:
    assert not is_big_chain(name)


# ── The sea ───────────────────────────────────────────────────────────────────

def test_a_park_search_asks_for_the_beach_in_the_same_request() -> None:
    assert _ALSO_SEARCHED_WITH["park"] == ("beach",)


def test_a_beach_with_no_hours_listed_is_the_walk_before_a_small_park() -> None:
    """Juhu and Besant Nagar: Google lists no hours for the beach, and that
    used to put it behind any garden that lists its own."""
    city = City({
        "park": [
            _raw("garden", "Pocket Garden", "park", reviews=800, rating=4.1),
            _raw("beach", "Juhu Beach", "beach", lat=WALK * 2, hours=[], reviews=90_000, rating=4.4),
        ],
        "restaurant": [_raw("dinner", "Sea Kitchen", "indian_restaurant", tags=("restaurant",))],
    })

    quest = _run(city, Occasion.date, 2, "17:30")

    assert _names(quest) == ["Juhu Beach", "Sea Kitchen"]


def test_a_beach_is_kept_out_of_the_midday_heat_like_a_park() -> None:
    assert "beach" in OPEN_AIR_PRIMARY_TYPES
