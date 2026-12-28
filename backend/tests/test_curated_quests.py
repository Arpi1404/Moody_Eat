"""Curated quests: the city registry, its endpoints, and content sanity checks.

The content checks need no network — they catch the mistakes a hand-written
quest can carry (a repeated venue, a schedule that doesn't add up, a stop in
the wrong city). Whether a venue is still open and well rated is the job of
`scripts/verify_curated.py`, which asks Google.
"""

import json
import math
import re
import uuid
from collections import Counter
from datetime import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from curated.photos import CHOSEN_PHOTOS
from curated_quests import (
    CURATED_CITIES,
    MIN_QUESTS_PER_CITY,
    CuratedCity,
    find_city,
    find_quest,
)
from main import app
from models import AUDIENCE_LINE_MAX, ClosedDay, Occasion, Quest

MINIMUM_MIX = {Occasion.date: 3, Occasion.friends: 3, Occasion.solo: 1, Occasion.family: 1}
MAX_KM_FROM_CENTRE = 40
MAX_WAIT_MINUTES = 30

per_city = pytest.mark.parametrize("city", CURATED_CITIES, ids=lambda c: c.key)


def _km(a_lat: float, a_lng: float, b_lat: float, b_lng: float) -> float:
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lng - a_lng)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute


# ── Registry ──


def test_three_cities_in_toggle_order() -> None:
    assert [c.key for c in CURATED_CITIES] == ["hyderabad", "bangalore", "gurgaon"]


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("Hyderabad", "hyderabad"),
        ("  bengaluru ", "bangalore"),
        ("GURUGRAM", "gurgaon"),
        ("Secunderabad", "hyderabad"),
    ],
)
def test_find_city_knows_keys_and_other_names(name: str, key: str) -> None:
    city = find_city(name)
    assert city is not None and city.key == key


def test_find_city_returns_none_elsewhere() -> None:
    assert find_city("Mumbai") is None


def test_quest_ids_are_unique_across_cities() -> None:
    ids = [q.id for c in CURATED_CITIES for q in c.quests]
    assert len(ids) == len(set(ids))
    assert find_quest(ids[0]) is CURATED_CITIES[0].quests[0]
    assert find_quest(uuid.uuid4()) is None


# ── Content ──


@per_city
def test_city_has_at_least_the_minimum_mix_of_quests(city: CuratedCity) -> None:
    assert len(city.quests) >= MIN_QUESTS_PER_CITY
    counts = Counter(q.occasion for q in city.quests)
    for occasion, minimum in MINIMUM_MIX.items():
        assert counts[occasion] >= minimum
    titles = [q.title for q in city.quests]
    assert len(titles) == len(set(titles))


@per_city
def test_no_venue_appears_twice_and_every_id_is_real(city: CuratedCity) -> None:
    ids = [s.place.provider_id for q in city.quests for s in q.stops]
    repeated = [pid for pid, n in Counter(ids).items() if n > 1]
    assert not repeated
    for pid in ids:
        # Google Place IDs for venues start "ChIJ"; "Ek…" is a street address
        # and "pending:" / "curated-" are unresolved placeholders.
        assert pid.startswith("ChIJ"), pid


@per_city
def test_stops_are_in_town_and_hold_no_google_rating(city: CuratedCity) -> None:
    for quest in city.quests:
        for s in quest.stops:
            away = _km(city.lat, city.lng, s.place.lat, s.place.lng)
            assert away <= MAX_KM_FROM_CENTRE, f"{s.place.name} is {away:.0f} km from {city.name}"
            # Google's rating may not be kept; verify_curated checks it live.
            assert s.place.rating is None, s.place.name
            assert s.place.user_ratings_total is None, s.place.name
            assert len(s.why_this_place) >= 40, s.place.name


@per_city
def test_schedules_add_up(city: CuratedCity) -> None:
    for quest in city.quests:
        stops = quest.stops
        assert 2 <= len(stops) <= 4, quest.title
        assert len(quest.narrative) >= 120, quest.title

        for s in stops:
            assert _minutes(s.time_block_end) > _minutes(s.time_block_start), s.place.name

        for current, following in zip(stops, stops[1:]):
            assert current.travel_to_next_minutes, f"{current.place.name}: no travel time"
            assert current.travel_mode is not None
            arrives = _minutes(current.time_block_end) + current.travel_to_next_minutes
            wait = _minutes(following.time_block_start) - arrives
            assert 0 <= wait <= MAX_WAIT_MINUTES, (
                f"{quest.title}: {following.place.name} starts {wait} min after arrival"
            )

        assert stops[-1].travel_to_next_minutes is None, quest.title
        span = _minutes(stops[-1].time_block_end) - _minutes(stops[0].time_block_start)
        assert quest.total_duration_minutes == span, quest.title


_FLOOR = re.compile(
    r"^(?:\d+(?:st|nd|rd|th) Floor|Level \d+|Ground Floor|First Floor|Second Floor|Basement)\s*,\s*",
    re.IGNORECASE,
)


def _complex(address: str) -> str:
    """The building or complex an address names: the first part, after any
    leading floor ("6th Floor, Ambience Mall, NH 48" is "Ambience Mall")."""
    return _FLOOR.sub("", address.strip(), count=1).split(",")[0].strip().lower()


def test_the_complex_is_read_from_the_address() -> None:
    assert _complex("6th Floor, Ambience Mall, NH 48, Gurugram") == "ambience mall"
    assert _complex("Level 5, Inorbit Mall, HITEC City") == "inorbit mall"
    assert _complex("Ground Floor, DLF CyberHub, DLF Cyber City") == "dlf cyberhub"
    assert _complex("Road 14, Banjara Hills") == "road 14"


@per_city
def test_no_quest_keeps_all_its_stops_in_one_building(city: CuratedCity) -> None:
    shut_in = [
        q.title
        for q in city.quests
        if len({_complex(s.place.address) for s in q.stops}) == 1
    ]
    assert not shut_in


@per_city
def test_every_city_has_at_least_two_quests_with_two_stops(city: CuratedCity) -> None:
    short = [q.title for q in city.quests if len(q.stops) == 2]
    assert len(short) >= 2


# ── Who the catalogue serves ──

# Google's tags for a place that is somewhere to drink.
DRINKING_TYPES = {"bar", "pub", "brewpub", "brewery", "wine_bar", "night_club", "bar_and_grill"}


@per_city
def test_a_friends_quest_has_no_brewery_or_bar_stop(city: CuratedCity) -> None:
    dry = [
        q.title
        for q in city.quests
        if q.occasion == Occasion.friends
        and all(
            s.category != "bar" and not DRINKING_TYPES & set(s.place.types or [])
            for s in q.stops
        )
    ]
    assert dry


@per_city
def test_a_date_does_not_start_in_the_early_evening(city: CuratedCity) -> None:
    starts = [q.stops[0].time_block_start for q in city.quests if q.occasion == Occasion.date]
    assert any(start < time(16, 0) or start >= time(19, 0) for start in starts)


# ── Closed days ──

# What a check against Google found on 28 Nov 2026. `verify_curated` is what
# tells when this stops being true.
CLOSED_DAYS = {
    "Church Street, One Book Each": [("monday", "Bar Spirit Forward")],
    "Cubbon Park, Then a Bookshop": [
        ("monday", "Cubbon Park"),
        ("monday", "Champaca Bookstore"),
    ],
    "Basavanagudi: Bugle Rock to Butter Dosa": [("friday", "Vidyarthi Bhavan")],
    "Aravali Trails, Then Cameras": [("monday", "Museo Camera")],
    "White Marble to Noon Clock": [("friday", "Salar Jung Museum")],
    "Modern Art, Then a Long Lunch": [("monday", "National Gallery of Modern Art")],
}


def _quest(title: str) -> Quest:
    return next(q for c in CURATED_CITIES for q in c.quests if q.title == title)


def test_the_quests_that_do_not_work_every_day_say_which_stop_and_when() -> None:
    declared = {
        q.title: [(e.day, q.stops[e.stop_index].place.name) for e in q.closed_days]
        for c in CURATED_CITIES
        for q in c.quests
        if q.closed_days
    }
    assert declared == CLOSED_DAYS


def test_closed_days_are_served_and_left_out_when_there_are_none() -> None:
    with TestClient(app) as c:
        body = c.get("/api/quests/curated", params={"city": "bangalore"}).json()

    by_title = {q["title"]: q for q in body}
    church = _quest("Church Street, One Book Each")
    assert by_title[church.title]["closed_days"] == [
        {"day": "monday", "stop_index": 2, "place_id": church.stops[2].place.provider_id}
    ]
    assert "closed_days" not in by_title["Koramangala: Burgers, Locked Rooms, Beer"]


def _rebuilt(quest: Quest, **changes) -> Quest:
    """The quest as it comes back from a browser."""
    data = quest.model_dump(mode="json")
    data.update(changes)
    return Quest.model_validate(data)


def test_a_quest_with_no_closed_days_serialises_as_before() -> None:
    quest = _quest("Koramangala: Burgers, Locked Rooms, Beer")
    assert "closed_days" not in quest.model_dump(mode="json")
    assert "closed_days" not in _rebuilt(quest, closed_days=[]).model_dump_json()


def test_an_unknown_weekday_is_refused() -> None:
    with pytest.raises(ValueError):
        ClosedDay(day="funday", stop_index=0)


def test_a_written_entry_must_name_a_stop_that_exists() -> None:
    quest = _quest("Church Street, One Book Each")
    with pytest.raises(ValueError, match="names stop 3"):
        _rebuilt(quest, closed_days=[{"day": "monday", "stop_index": 3}])


def test_a_closed_day_stays_with_its_place_when_stops_move() -> None:
    quest = _quest("Church Street, One Book Each")
    stops = quest.model_dump(mode="json")["stops"]
    moved = _rebuilt(quest, stops=[stops[2], stops[1], stops[0]])
    assert [(e.day, e.stop_index) for e in moved.closed_days] == [("monday", 0)]


@pytest.mark.parametrize(
    ("title", "keep"),
    [
        ("Modern Art, Then a Long Lunch", [1]),
        ("Church Street, One Book Each", [0]),
    ],
    ids=["removed", "index now out of range"],
)
def test_a_closed_day_goes_with_its_place_instead_of_refusing_the_quest(title, keep) -> None:
    quest = _quest(title)
    stops = quest.model_dump(mode="json")["stops"]
    edited = _rebuilt(quest, stops=[stops[i] for i in keep])
    assert edited.closed_days is None


# ── What a catalogue card says ──


def test_every_quest_says_who_it_is_for_in_one_short_line_of_its_own() -> None:
    lines = [q.audience_line for c in CURATED_CITIES for q in c.quests]
    assert all(lines)
    assert all(len(line) <= AUDIENCE_LINE_MAX for line in lines)
    assert len(set(lines)) == len(lines)


def test_a_chosen_lead_photo_names_one_of_the_quests_stops() -> None:
    chosen = {
        q.title: q.stops[q.photo_stop.stop_index].place.name
        for c in CURATED_CITIES
        for q in c.quests
        if q.photo_stop
    }
    assert chosen == {
        "Jubilee Hills, Slow Burn": "Olive Bistro & Bar",
        "White Marble to Noon Clock": "Salar Jung Museum",
        "Paradise, Promenade, Repeat": "Lumbini Park",
        "Dosa, Lake, Ice Cream": "Sankey Tank",
        "Golf Course Road, Dressed Up": "Comorin",
    }


def test_the_photo_that_leads_a_quest_is_always_a_chosen_one() -> None:
    leads = {
        q.stops[q.photo_stop.stop_index if q.photo_stop else 0].place.provider_id
        for c in CURATED_CITIES
        for q in c.quests
    }
    # And none is kept for a place that no longer leads one.
    assert set(CHOSEN_PHOTOS) == leads
    marks = [mark for chosen in CHOSEN_PHOTOS.values() for mark in chosen]
    assert all(CHOSEN_PHOTOS.values())
    assert all(re.fullmatch(r"[0-9a-f]{12}", mark) for mark in marks)
    assert len(set(marks)) == len(marks)


def test_the_card_fields_are_left_out_when_unset() -> None:
    quest = _quest("HITEC City Game Night")
    assert "photo_stop" not in quest.model_dump(mode="json")
    bare = _rebuilt(quest, audience_line=None)
    assert "audience_line" not in bare.model_dump_json()


def test_a_lead_photo_follows_its_stop_and_goes_with_it() -> None:
    quest = _quest("Jubilee Hills, Slow Burn")
    stops = quest.model_dump(mode="json")["stops"]
    moved = _rebuilt(quest, stops=[stops[1], stops[0], stops[2]])
    assert moved.photo_stop.stop_index == 0
    assert _rebuilt(quest, stops=[stops[0]]).photo_stop is None
    with pytest.raises(ValueError, match="photo_stop names stop 5"):
        _rebuilt(quest, photo_stop={"stop_index": 5})


def test_an_overlong_audience_line_is_refused() -> None:
    with pytest.raises(ValueError):
        _rebuilt(_quest("HITEC City Game Night"), audience_line="x" * (AUDIENCE_LINE_MAX + 1))


# ── Endpoints ──


@pytest.mark.parametrize("name", ["Hyderabad", "bangalore", "Bengaluru", "gurugram"])
def test_curated_list_for_a_city(name: str) -> None:
    with TestClient(app) as c:
        res = c.get("/api/quests/curated", params={"city": name})

    assert res.status_code == 200
    body = res.json()
    assert len(body) == len(find_city(name).quests)
    first = body[0]
    assert set(first) >= {
        "id",
        "title",
        "occasion",
        "stops",
        "total_duration_minutes",
        "total_cost_estimate",
        "narrative",
        "created_at",
    }
    assert "place" in first["stops"][0]
    assert "why_this_place" in first["stops"][0]


def test_curated_list_for_an_unknown_city_names_the_ones_we_have() -> None:
    with TestClient(app) as c:
        res = c.get("/api/quests/curated", params={"city": "Mumbai"})

    assert res.status_code == 404
    assert res.json()["detail"]["available_cities"] == ["hyderabad", "bangalore", "gurgaon"]


def test_curated_quest_by_id() -> None:
    quest = CURATED_CITIES[1].quests[0]
    with TestClient(app) as c:
        res = c.get(f"/api/quests/curated/{quest.id}")

    assert res.status_code == 200
    assert res.json()["title"] == quest.title


def test_curated_quest_by_unknown_id_is_a_404() -> None:
    with TestClient(app) as c:
        missing = c.get(f"/api/quests/curated/{uuid.uuid4()}")
        malformed = c.get("/api/quests/curated/not-a-uuid")

    assert missing.status_code == 404
    assert malformed.status_code == 422


def test_guide_snapshot_matches_the_backend_quests() -> None:
    """Each guide page's button opens /quest/preview/<id>, which the backend
    answers from its own data, so the two lists must agree. The home page shows
    the snapshot until the backend answers, so all of it must, order included."""
    fix = "run `python -m scripts.export_curated` from backend/ and commit the result"
    path = Path(__file__).resolve().parents[2] / "frontend" / "scripts" / "curated-snapshot.json"
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    snap = [q for city in snapshot["cities"] for q in city["quests"]]

    backend_ids = {str(q.id) for city in CURATED_CITIES for q in city.quests}
    assert {q["id"] for q in snap} == backend_ids, f"Snapshot and backend differ: {fix}"

    for q in snap:
        live = find_quest(uuid.UUID(q["id"]))
        assert live is not None, f"{q['id']} missing from the backend: {fix}"
        assert live.title == q["title"], f"Title differs for {q['id']}: {fix}"
        assert [s.place.name for s in live.stops] == [
            s["place"]["name"] for s in q["stops"]
        ], f"Stops differ for {q['title']}: {fix}"

    with TestClient(app) as c:
        for city in snapshot["cities"]:
            sent = c.get("/api/quests/curated", params={"city": city["key"]}).json()
            assert city["quests"] == sent, f"{city['name']} differs: {fix}"
