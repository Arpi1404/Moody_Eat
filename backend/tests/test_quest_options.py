"""Moods, and the three plans offered to choose from."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import rate_limit
from config import get_settings
from deps import get_nearby_places_service
from main import app
from models import CostEstimate, DayPart, Mood, Occasion, QuestGenerationRequest, SwapReason
from quest_ideas import IDEAS, SURPRISE_ORDER, ideas_for
from quest_options import quest_options
from services.nearby_places_service import NearbyPlacesService
from services.places_exceptions import LocationNotFoundError, ProviderTimeoutError
from services.places_provider import PlaceHours, RawPlace, ResolvedLocation

from tests.test_plan_hours import TYPICAL_HOURS

HOURS = {**TYPICAL_HOURS, "amusement_center": (11 * 60, 22 * 60)}


def _periods(place_type: str) -> tuple[dict, ...]:
    opens, closes = HOURS[place_type]
    over = closes >= 24 * 60
    closes %= 24 * 60
    return tuple(
        {
            "open": {"day": day, "time": f"{opens // 60:02d}{opens % 60:02d}"},
            "close": {
                "day": (day + 1) % 7 if over else day,
                "time": f"{closes // 60:02d}{closes % 60:02d}",
            },
        }
        for day in range(7)
    )


class City:
    """Places of every type, each kind keeping its usual hours."""

    def __init__(self, *, without: tuple[str, ...] = (), phrases: bool = True, each: int = 12) -> None:
        self.without = without
        self.phrases = phrases
        self.each = each
        self.nearby: list[str] = []
        self.texts: list[str] = []

    async def geocode(self, query: str) -> ResolvedLocation:
        return ResolvedLocation(name=query, lat=0.0, lng=0.0)

    def _places(self, place_type: str, label: str, offset: float) -> list[RawPlace]:
        primary = {"restaurant": "italian_restaurant"}.get(place_type, place_type)
        tags = [place_type] + (["cafe"] if place_type == "bakery" else [])
        return [
            RawPlace(f"{label}{k}", f"{label} {k}", "Road", 0.001 * (k + 1), offset, 4.5, tags,
                     900, primary_type=primary, opening_periods=_periods(place_type))
            for k in range(self.each)
        ]

    async def nearby_by_type(self, *, lat, lng, radius_meters, place_type, target_count=None):
        self.nearby.append(place_type)
        if place_type in self.without or place_type not in HOURS:
            return []
        return self._places(place_type, place_type, 0.0)

    async def search_by_text(self, *, text, lat, lng, included_type=None, bias_radius_m=None):
        self.texts.append(text)
        if not self.phrases or included_type in self.without:
            return []
        return self._places(included_type, f"phrase_{included_type}_{len(text)}_", 0.001)

    async def place_hours(self, *, provider_id: str, weekday: int) -> PlaceHours:
        raise AssertionError("hours came with the search")


@pytest.fixture(autouse=True)
def fake_narrative(monkeypatch):
    async def _narrative(**kwargs) -> str:
        return f"{len(kwargs['stop_summaries'])} stops."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", _narrative)
    monkeypatch.setattr(rate_limit, "_limiters", {})


def _request(**extra) -> QuestGenerationRequest:
    fields = {
        "location": "Madhapur", "occasion": Occasion.friends, "cost_estimate": CostEstimate.mid,
        "stop_count": 2, "day_part": DayPart.afternoon, "mood": Mood.fun, **extra,
    }
    return QuestGenerationRequest(**fields)


def _options(city=None, **extra):
    return asyncio.run(quest_options(_request(**extra), NearbyPlacesService(city or City())))


def _types(option) -> list[str]:
    return [s.place.primary_type for s in option.quest.stops]


EVERY_REQUEST = [
    (occasion, part, mood, cost)
    for occasion in Occasion
    for part in DayPart
    for mood in Mood
    for cost in CostEstimate
]


@pytest.mark.parametrize("occasion, part, mood, cost", EVERY_REQUEST)
def test_every_mood_gets_three_different_plans_at_every_hour(occasion, part, mood, cost) -> None:
    options = _options(occasion=occasion, day_part=part, mood=mood, cost_estimate=cost)

    assert len(options) == 3
    assert len({o.idea for o in options}) == 3
    assert len({o.name for o in options}) == 3
    ids = [s.place.provider_id for o in options for s in o.quest.stops]
    assert len(ids) == len(set(ids)), "a place is in two plans"
    assert all(len(o.quest.stops) == 2 for o in options)
    if mood != Mood.surprise:
        # The first is always what was asked for.
        assert options[0].mood == mood


@pytest.mark.parametrize("count", [1, 2, 3, 4])
@pytest.mark.parametrize("occasion", list(Occasion))
@pytest.mark.parametrize("part", list(DayPart))
def test_the_lead_stop_is_always_there(occasion, part, count) -> None:
    for mood in Mood:
        for option in _options(occasion=occasion, day_part=part, mood=mood, stop_count=count):
            if option.idea is None:
                continue
            lead = IDEAS[option.idea].plan_for(occasion, part).keep[0]
            assert any(
                lead.suits(s.place.name, s.place.primary_type, s.place.types)
                and s.category == lead.category
                for s in option.quest.stops
            ), (option.idea, _types(option))


def test_no_bars_on_a_family_outing() -> None:
    for part in DayPart:
        for mood in Mood:
            for option in _options(occasion=Occasion.family, day_part=part, mood=mood, stop_count=4):
                assert "bar" not in _types(option)


def test_surprise_offers_three_different_moods() -> None:
    options = _options(mood=Mood.surprise)
    assert [o.mood for o in options] == list(SURPRISE_ORDER[:3])


def test_game_on_is_never_a_mall_or_a_sight() -> None:
    options = _options(City(without=("bowling_alley", "amusement_center")))
    assert "games" not in {o.idea for o in options}
    assert "new_thing" not in {o.idea for o in options}
    assert len(options) == 3


def test_a_rooftop_is_not_guessed_at_without_a_phrase_search() -> None:
    options = _options(City(phrases=False), mood=Mood.outside, day_part=DayPart.night)
    assert {o.idea for o in options}.isdisjoint({"open_table", "open_coffee", "rooftop"})


def test_a_quiet_drink_is_never_just_the_busiest_bar() -> None:
    options = _options(City(phrases=False), mood=Mood.talk, day_part=DayPart.night)
    assert "quiet_drink" not in {o.idea for o in options}


def test_one_place_that_fits_the_mood_is_enough() -> None:
    class OneAnswer(City):
        async def search_by_text(self, **kwargs):
            return (await super().search_by_text(**kwargs))[:1]

    first = _options(OneAnswer(), mood=Mood.talk)[0].quest.stops[0]
    assert first.place.name.startswith("phrase_restaurant")


def test_a_long_lunch_is_long() -> None:
    lunch = _options(mood=Mood.talk)[0].quest.stops[0]
    assert (lunch.time_block_start.hour, lunch.time_block_end.hour, lunch.time_block_end.minute) == (13, 14, 30)


def test_a_cheap_meal_is_not_searched_by_phrase() -> None:
    city = City()
    _options(city, mood=Mood.food, cost_estimate=CostEstimate.cheap)
    assert not [t for t in city.texts if "restaurant" in t]


def test_the_title_names_the_plan_and_the_area() -> None:
    first = _options()[0]
    assert (first.idea, first.name, first.quest.title) == ("games", "Game On", "Game On in Madhapur")
    assert first.quest.narrative == "2 stops."
    # Pictured by the game, not by the lunch before it.
    pictured = first.quest.stops[first.quest.photo_stop.stop_index]
    assert pictured.place.primary_type == "bowling_alley"


def test_only_a_place_found_by_phrase_is_said_to_come_up_for_it() -> None:
    by_phrase = _options(mood=Mood.talk)[0].quest.stops[0]
    assert "comes up for quiet places to talk" in by_phrase.why_this_place.lower()
    by_type = _options(City(phrases=False), mood=Mood.talk)[0].quest.stops[0]
    assert "comes up" not in by_type.why_this_place.lower()


def test_parks_are_not_offered_first_when_rain_is_likely(monkeypatch) -> None:
    async def _rain(*args, **kwargs):
        return True

    monkeypatch.setattr("quest_generator.rain_expected", _rain)
    options = _options(mood=Mood.outside, day_part=DayPart.evening)
    assert "green" not in {o.idea for o in options}


def test_a_kids_play_centre_is_never_picked_for_friends() -> None:
    class KidsFirst(City):
        async def nearby_by_type(self, *, place_type, **kwargs):
            found = await super().nearby_by_type(place_type=place_type, **kwargs)
            if place_type in ("bowling_alley", "amusement_center"):
                found.insert(0, RawPlace("kids", "Play N Learn", "Road", 0.0001, 0.0, 5.0,
                                         [place_type, "indoor_playground"], 9_000,
                                         primary_type="amusement_center",
                                         opening_periods=_periods("amusement_center")))
                if place_type == "bowling_alley":
                    found[0] = RawPlace("kids", "Play N Learn", "Road", 0.0001, 0.0, 5.0,
                                        ["amusement_center", "indoor_playground"], 9_000,
                                        primary_type="amusement_center",
                                        opening_periods=_periods("amusement_center"))
            return found

    for option in _options(KidsFirst()):
        assert "Play N Learn" not in [s.place.name for s in option.quest.stops]


def test_a_phrase_is_paid_for_once() -> None:
    city = City()
    for mood in Mood:
        city.texts.clear()
        _options(city, mood=mood)
        assert len(city.texts) == len(set(city.texts))


def test_three_plans_cost_about_two_quests() -> None:
    """What the rate limit counts them as (see _ENDPOINT_WEIGHTS)."""
    city = City()
    _options(city)
    assert len(city.nearby) + len(city.texts) <= 12


def test_the_same_idea_can_be_drawn_again() -> None:
    again = asyncio.run(quest_options(
        _request(idea="film", variety_seed=3), NearbyPlacesService(City()), count=1
    ))
    assert [o.idea for o in again] == ["film"]
    unknown = asyncio.run(quest_options(
        _request(idea="no_such_idea"), NearbyPlacesService(City()), count=1
    ))
    assert unknown[0].idea == "games"


def test_a_thin_area_gets_the_ordinary_plan() -> None:
    only_food = tuple(t for t in HOURS if t != "restaurant")
    options = _options(City(without=only_food, phrases=False, each=2), mood=Mood.outside)
    assert len(options) >= 1
    assert all(o.quest.stops for o in options)


def test_a_long_wait_for_dinner_is_not_offered_at_three() -> None:
    for option in _options(mood=Mood.talk, day_part=DayPart.evening, start_time="15:00"):
        assert option.quest.stops[0].time_block_start.hour == 15


def test_every_idea_is_reachable() -> None:
    seen = {
        idea.key
        for occasion in Occasion for part in DayPart for mood in Mood
        if mood != Mood.surprise
        for idea in ideas_for(mood, occasion, part)
    }
    assert seen == set(IDEAS)


FRONTEND_SRC = Path(__file__).resolve().parents[2] / "frontend" / "src"


def test_the_site_offers_the_same_moods_and_reasons() -> None:
    moods = (FRONTEND_SRC / "lib" / "moods.ts").read_text()
    listed = re.search(r"MOODS: readonly Mood\[\] = \[(.*?)\]", moods).group(1)
    assert set(re.findall(r"'(\w+)'", listed)) == {m.value for m in Mood}
    reasons = (FRONTEND_SRC / "lib" / "swapReasons.ts").read_text()
    assert set(re.findall(r"key: '(\w+)'", reasons)) == {r.value for r in SwapReason}


def test_every_named_plan_has_a_picture() -> None:
    source = (FRONTEND_SRC / "lib" / "pictures.ts").read_text()
    table = re.search(r"IDEA_PICTURES[^{]*\{(.*?)\n\}", source, re.S).group(1)
    pictures = dict(re.findall(r"(\w+): '([\w-]+)'", table))
    assert set(pictures) == set(IDEAS)
    # No two plans side by side may look the same.
    assert len(set(pictures.values())) == len(pictures)
    folder = FRONTEND_SRC.parent / "public" / "plans"
    used = set(re.findall(r"/, '([\w-]+)'\]", source)) | set(pictures.values())
    assert all((folder / f"{name}.webp").is_file() for name in used)


# ── Over HTTP ─────────────────────────────────────────────────────────────────

BODY = {"location": "Madhapur", "occasion": "friends", "cost_estimate": "mid",
        "stop_count": 2, "day_part": "afternoon"}


def _post(path: str, body: dict, provider=None):
    service = NearbyPlacesService(provider or City(), get_settings())
    app.dependency_overrides[get_nearby_places_service] = lambda: service
    try:
        with TestClient(app) as client:
            return client.post(path, json=body)
    finally:
        app.dependency_overrides.clear()


def test_the_endpoint_returns_three_options() -> None:
    res = _post("/api/quest/options", {**BODY, "mood": "food"})
    assert res.status_code == 200
    options = res.json()["options"]
    assert [o["mood"] for o in options] == ["food"] * 3
    assert all(o["name"] and o["line"] and o["quest"]["stops"] for o in options)


def test_no_mood_is_a_surprise_and_an_unknown_one_is_refused() -> None:
    assert len({o["mood"] for o in _post("/api/quest/options", BODY).json()["options"]}) == 3
    assert _post("/api/quest/options", {**BODY, "mood": "grumpy"}).status_code == 422


def test_generate_without_a_mood_is_unchanged() -> None:
    quest = _post("/api/quest/generate", BODY).json()
    assert quest["title"] == "An Afternoon with Friends in Madhapur"
    moody = _post("/api/quest/generate", {**BODY, "mood": "talk"}).json()
    assert moody["title"] == "A Long Lunch in Madhapur"


def test_an_unknown_area_says_so_once() -> None:
    class Nowhere(City):
        tries = 0

        async def geocode(self, query):
            Nowhere.tries += 1
            raise LocationNotFoundError("nowhere", provider_status="ZERO_RESULTS")

    res = _post("/api/quest/options", BODY, Nowhere())
    assert res.status_code == 422
    plain = Nowhere.tries
    Nowhere.tries = 0
    assert _post("/api/quest/generate", BODY, Nowhere()).json() == res.json()
    assert plain <= Nowhere.tries + 1


def test_a_failing_provider_is_an_error_not_an_empty_list() -> None:
    class Down(City):
        async def nearby_by_type(self, **kwargs):
            raise ProviderTimeoutError("slow")

        async def search_by_text(self, **kwargs):
            raise ProviderTimeoutError("slow")

    assert _post("/api/quest/options", BODY, Down()).status_code == 422


def test_three_plans_count_twice_against_the_limit() -> None:
    codes = [_post("/api/quest/options", BODY).status_code for _ in range(6)]
    assert codes == [200] * 5 + [429]
