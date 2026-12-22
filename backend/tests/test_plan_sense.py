"""Plans that hold up when someone follows them: a film lasts as long as a
film, the next stop is still open when you get there, no plan takes anyone to
a place of worship, and a plan is not a list of chain outlets."""

import asyncio
import uuid
from datetime import date, time, timedelta

import pytest

from curated.builders import CREATED_AT, place, stop
from models import (
    FILM_MINUTES,
    CostEstimate,
    Occasion,
    PlaceItem,
    Quest,
    QuestGenerationRequest,
    StopCategory,
)
from quest_generator import _mood_reject_rule, _score, assemble_quest
from quest_templates import NIGHT_PLAY, is_big_chain, is_place_of_worship
from routes import _not_in_quest
from services.google_places import _new_periods_to_legacy
from services.nearby_places_service import NearbyPlacesService
from services.places_provider import RawPlace, ResolvedLocation

# A Saturday in the coming week, whenever this runs.
_TODAY = date.today()
SATURDAY = _TODAY + timedelta(days=(5 - _TODAY.weekday()) % 7)


@pytest.fixture(autouse=True)
def fake_narrative(monkeypatch):
    async def _narrative(**kwargs) -> str:
        return "A test quest."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", _narrative)


def _hours(open_h: int, close_h: int, close_m: int = 0) -> list[dict]:
    """Every day, in Places API (New) shape; a close past 24 runs into the
    next day."""
    out = []
    for d in range(7):
        out.append({
            "open": {"day": d, "hour": open_h, "minute": 0},
            "close": {"day": (d + close_h // 24) % 7, "hour": close_h % 24, "minute": close_m},
        })
    return out


def _raw(pid, name, primary, *, hours, rating=4.5, reviews=900, lat=0.002, tags=()):
    return RawPlace(
        pid, name, "Road", lat, 0.0, rating, [primary, *tags], reviews,
        primary_type=primary,
        opening_periods=tuple(_new_periods_to_legacy(hours)),
        utc_offset_minutes=330,
    )


class Pools:
    def __init__(self, pools: dict[str, list[RawPlace]]) -> None:
        self.pools = pools

    async def geocode(self, query: str) -> ResolvedLocation:
        return ResolvedLocation(name=query, lat=0.0, lng=0.0)

    async def nearby_by_type(self, *, lat, lng, radius_meters, place_type, target_count=None):
        return list(self.pools.get(place_type, []))

    async def place_hours(self, *, provider_id: str, weekday: int):
        raise AssertionError("hours come with the search")


def _run(pools, occasion, stops, start_time, **extra):
    req = QuestGenerationRequest(
        location="Hauz Khas Village", occasion=occasion, cost_estimate=CostEstimate.mid,
        people=4, stop_count=stops, start_date=SATURDAY, start_time=start_time, **extra,
    )
    return asyncio.run(assemble_quest(req, NearbyPlacesService(Pools(pools))))


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute


# ── Films ─────────────────────────────────────────────────────────────────────

def _late_night_out() -> dict[str, list[RawPlace]]:
    late = _hours(11, 26)
    return {
        "restaurant": [_raw("dinner", "Village Kitchen", "indian_restaurant", hours=late,
                            tags=("restaurant",))],
        "bowling_alley": [],
        "movie_theater": [_raw("pvr", "PVR Cinema", "movie_theater", hours=_hours(9, 26))],
        # Closes at 23:45: fine after an hour-long "film", not after a real one.
        "bar": [
            _raw("piano", "Piano Man", "bar", hours=_hours(18, 23, 45), rating=4.8, reviews=5000),
            _raw("late", "Late Bar", "bar", hours=_hours(18, 25, 30), rating=4.2, reviews=900),
        ],
    }


def test_a_film_lasts_as_long_as_a_film_and_the_bar_after_it_is_still_open() -> None:
    quest = _run(_late_night_out(), Occasion.friends, 3, "20:00")

    by_name = {s.place.name: s for s in quest.stops}
    film = by_name["PVR Cinema"]
    assert (_minutes(film.time_block_end) - _minutes(film.time_block_start)) % 1440 == FILM_MINUTES
    assert "showtimes" in film.why_this_place
    # Piano Man would be reached after it shuts; the plan goes on to a bar
    # that is open.
    assert "Piano Man" not in by_name
    bar = by_name["Late Bar"]
    assert _minutes(bar.time_block_start) >= _minutes(film.time_block_end)


def test_a_cinema_stop_is_held_to_the_film_length_when_a_duration_is_asked() -> None:
    quest = _run(_late_night_out(), Occasion.friends, 3, "19:00", duration_hours=3)

    film = next(s for s in quest.stops if s.place.name == "PVR Cinema")
    assert (_minutes(film.time_block_end) - _minutes(film.time_block_start)) % 1440 == FILM_MINUTES


def test_film_stops_are_still_offered_at_night() -> None:
    assert "movie_theater" in NIGHT_PLAY.places_types


# ── Places of worship ─────────────────────────────────────────────────────────

def _item(pid, name, types, primary=None, rating=4.6, reviews=2000) -> PlaceItem:
    return PlaceItem(
        provider_id=pid, name=name, address="Road", lat=0.0, lng=0.0, distance_meters=0,
        rating=rating, user_ratings_total=reviews, types=types, primary_type=primary,
    )


@pytest.mark.parametrize(
    "name, types, primary",
    [
        ("ISKCON Temple", ["tourist_attraction", "place_of_worship"], None),
        ("Hauz Khas Mosque", ["mosque"], "mosque"),
        ("Jama Masjid", ["tourist_attraction"], "tourist_attraction"),
        ("Sri Bangla Sahib Gurudwara", ["tourist_attraction"], None),
        ("Birla Mandir", ["tourist_attraction", "hindu_temple"], "hindu_temple"),
        ("St. Mary's Church", ["church"], "church"),
        ("Nizamuddin Dargah", ["tourist_attraction"], None),
    ],
)
def test_places_of_worship_are_recognised(name, types, primary) -> None:
    assert is_place_of_worship(name, primary, types)


@pytest.mark.parametrize(
    "name, types, primary",
    [
        ("Temple Street Cafe", ["cafe", "restaurant"], "cafe"),
        ("Deer Park", ["park"], "park"),
        ("Hauz Khas Fort", ["historical_landmark", "tourist_attraction"], None),
        ("Lodhi Garden", ["park", "tourist_attraction"], "park"),
    ],
)
def test_other_places_are_not(name, types, primary) -> None:
    assert not is_place_of_worship(name, primary, types)


@pytest.mark.parametrize("occasion", list(Occasion))
@pytest.mark.parametrize("hour", [9, 13, 17, 21])
def test_no_outing_at_any_hour_is_sent_to_a_place_of_worship(occasion, hour) -> None:
    temple = _item("t", "Lotus Temple", ["tourist_attraction", "place_of_worship"])
    assert _mood_reject_rule(temple, occasion, time(hour, 0)) == "mood_type"


def test_a_morning_plan_walks_in_the_park_not_the_top_rated_temple() -> None:
    day = _hours(5, 22)
    pools = {
        "tourist_attraction": [
            _raw("temple", "Lotus Temple", "tourist_attraction", hours=day, rating=4.9,
                 reviews=90_000, tags=("place_of_worship",)),
            _raw("masjid", "Jama Masjid", "tourist_attraction", hours=day, rating=4.8,
                 reviews=60_000),
        ],
        "park": [_raw("deer", "Deer Park", "park", hours=day, rating=4.4, reviews=20_000)],
        "restaurant": [_raw("lunch", "Garden Bistro", "italian_restaurant", hours=_hours(8, 23),
                            tags=("restaurant",))],
        "cafe": [_raw("cafe", "Kunzum Travel Cafe", "cafe", hours=_hours(8, 22))],
    }
    for occasion in Occasion:
        quest = _run(pools, occasion, 3, "09:30")
        names = {s.place.name for s in quest.stops}
        assert not names & {"Lotus Temple", "Jama Masjid"}, (occasion, names)


def test_swaps_and_added_stops_offer_no_place_of_worship() -> None:
    dinner = place("d", "Village Kitchen", "Road", 0.0, 0.0, 4.5, ["restaurant"])
    quest = Quest(
        id=uuid.uuid4(), title="A Date", occasion=Occasion.date, total_duration_minutes=60,
        total_cost_estimate=CostEstimate.mid, narrative="A test quest.", created_at=CREATED_AT,
        stops=[stop(dinner, StopCategory.restaurant, time(19, 0), time(20, 0), "Good.")],
    )
    offered = _not_in_quest(
        [
            _item("t", "Lotus Temple", ["tourist_attraction", "place_of_worship"]),
            _item("m", "Jama Masjid", ["tourist_attraction"]),
            _item("p", "Deer Park", ["park"], "park"),
        ],
        quest,
    )
    assert [p.name for p in offered] == ["Deer Park"]


# ── Chains ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "name",
    [
        "Tim Hortons", "Tim Hortons - Hauz Khas", "Café Coffee Day", "CCD", "Starbucks Coffee",
        "McDonald's", "Domino's Pizza", "Haldiram's", "Baskin-Robbins", "Wow! Momo",
        "La Pino'z Pizza", "Häagen-Dazs", "The Belgian Waffle Co.", "KFC",
    ],
)
def test_national_chains_are_recognised(name) -> None:
    assert is_big_chain(name)


@pytest.mark.parametrize(
    "name",
    ["Kunzum Travel Cafe", "Coffee Day Market", "Barista's Corner", "Hauz Khas Social",
     "Subwayside Dhaba", "United Coffee House", ""],
)
def test_independent_places_are_not(name) -> None:
    assert not is_big_chain(name)


def test_a_chain_is_ranked_below_an_independent_place_of_the_same_standing() -> None:
    chain = _item("c", "Tim Hortons", ["cafe"], "cafe", rating=4.4, reviews=800)
    local = _item("l", "Kunzum Travel Cafe", ["cafe"], "cafe", rating=4.4, reviews=800)
    assert _score(local, CostEstimate.mid, None, None) > _score(chain, CostEstimate.mid, None, None)


def test_a_much_better_chain_still_wins() -> None:
    """A penalty, not a ban: in a thin area the chain is still the plan."""
    chain = _item("c", "Starbucks", ["cafe"], "cafe", rating=4.7, reviews=3000)
    local = _item("l", "Corner Cafe", ["cafe"], "cafe", rating=3.6, reviews=40)
    assert _score(chain, CostEstimate.mid, None, None) > _score(local, CostEstimate.mid, None, None)
