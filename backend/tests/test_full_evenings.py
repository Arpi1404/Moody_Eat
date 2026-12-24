"""Evenings that are a full evening.

Three things were wrong with the evening plans on the live site on 23 December
2026. "A Big Night Out" was over at 22:18. A family sat in a children's park in
the dark for 83 minutes, and a date in another for 86, until their restaurants
opened. And a splurge was dinner at ₹400 to ₹1,600 a head.

Everything here starts at 17:00 or later. A plan that starts before that is the
plan it always was, and there are tests of that too. Every place is made up.
"""

import asyncio
from dataclasses import replace
from datetime import date, datetime, time

import pytest

from config import get_settings
from models import (
    NARRATIVE_MAX,
    CostEstimate,
    DayPart,
    Occasion,
    PlaceItem,
    QuestGenerationRequest,
    StopCategory,
    StopKind,
)
from quest_generator import (
    _INTENT_QUERIES,
    _NO_SPLURGE_NOTE,
    _SPLURGE_DINNER_QUERIES,
    _is_splurge_table,
    _sunset_min,
    assemble_quest,
)
from quest_templates import INDOOR_FUN
from routes import stop_additions, stop_alternatives
from services.nearby_places_service import NearbyPlacesService
from services.places_provider import PlaceHours
from tests.test_new_years_eve import (
    LANES,
    SWEETS,
    CountingCity,
    _bar,
    _ends,
    _names,
    _open,
    _times,
)
from tests.test_plan_ai import DINNER_PLACE, GARDEN, Model, _raw, _use
from tests.test_start_time import _clock

# So far ahead that no start is ever "already past" there, whenever these run.
A_WEDNESDAY = date(2050, 12, 28)
NEW_YEARS_EVE = date(2050, 12, 31)

ARCADE = _raw("arcade", "Token Arcade", "amusement_center")
SANDS = _raw("sands", "Long Sands", "beach", hours=[], reviews=9_000)
# Degrees of latitude from the middle of the area.
TWO_AND_A_HALF_KM = 0.0225


class Town(CountingCity):
    """Google: places by type, and the answers to a phrase. Remembers every
    search that would be paid for."""

    def __init__(self, pools, phrases=None) -> None:
        super().__init__(pools)
        self.phrases = phrases or {}

    async def search_by_text(self, *, text, lat, lng, included_type=None, bias_radius_m=None):
        await super().search_by_text(text=text, lat=lat, lng=lng)
        return list(self.phrases.get(text, []))

    @property
    def asked(self) -> list[str]:
        """What was searched for, in order."""
        return [what for what, *_ in self.calls]


def _town(*, phrases=None, **pools) -> Town:
    return Town({
        "restaurant": [DINNER_PLACE], "cafe": [SWEETS], "bakery": [SWEETS],
        "bowling_alley": [LANES], "bar": [_bar()], "park": [GARDEN], **pools,
    }, phrases)


@pytest.fixture(autouse=True)
def told(monkeypatch) -> list[dict]:
    """No model anywhere, and the plain rules as they are on the live site.
    Keeps what the intro writer was told."""
    said: list[dict] = []

    async def _narrative(**kwargs) -> str:
        said.append(kwargs)
        return "A test quest."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", _narrative)
    monkeypatch.setattr(get_settings(), "plan_ai_known_for", False)
    monkeypatch.setattr(get_settings(), "plan_ai_review", False)
    monkeypatch.setattr(get_settings(), "plan_near_and_early", True)
    return said


@pytest.fixture
def sunset(monkeypatch):
    """Says when the sun goes down. Without it the place's clock is not known,
    which is what a failed forecast comes to."""
    def _at(clock: str) -> None:
        async def _offset(*args) -> int:
            return 330

        monkeypatch.setattr("quest_generator.place_utc_offset", _offset)
        monkeypatch.setattr(
            "quest_generator._sunset_min", lambda *args: int(clock[:2]) * 60 + int(clock[3:])
        )

    return _at


def _run(
    city, occasion, start, *, stops=2, cost=CostEstimate.mid, day=A_WEDNESDAY, **extra
):
    req = QuestGenerationRequest(
        location="Old Town", occasion=occasion, cost_estimate=cost, people=2,
        stop_count=stops, start_time=start, **extra,
    )
    # Set afterwards: a request may name a day in the next two weeks only.
    req.start_date = day
    return asyncio.run(assemble_quest(req, NearbyPlacesService(city)))


def _friends(city, start="20:00", **asked):
    return _run(city, Occasion.friends, start, **asked)


# ── A friends night ends at its bar, later ────────────────────────────────────

def test_friends_stay_at_the_last_bar_until_half_past_eleven() -> None:
    quest = _friends(_town(), stops=3)

    assert _names(quest) == ["Sea Kitchen", "Pin Lane", "Low Light"]
    assert _times(quest) == ["20:00-21:00", "21:01-22:01", "22:02-23:30"]
    assert quest.total_duration_minutes == 3 * 60 + 30


def test_they_stay_for_two_hours_at_most() -> None:
    assert _times(_friends(_town())) == ["20:00-21:00", "21:01-23:01"]
    assert _times(_friends(_town(), "18:30", stops=1)) == ["18:30-20:30"]


# Shuts at half past ten.
EARLY_BAR = _raw("early", "First Orders", "bar", reviews=9_000, rating=4.8, hours=[
    {"open": {"day": d, "hour": 12, "minute": 0}, "close": {"day": d, "hour": 22, "minute": 30}}
    for d in range(7)
])


def test_never_past_closing_time() -> None:
    assert _times(_friends(_town(bar=[EARLY_BAR])))[-1] == "21:01-22:26"


def test_a_few_more_minutes_are_not_worth_a_change() -> None:
    """It shuts at eleven, 13 minutes after they would leave."""
    assert _times(_friends(_town(bar=[_bar(closes=23)]), stops=3))[-1] == "22:02-22:47"


def test_a_bar_with_no_hours_listed_is_not_stayed_at() -> None:
    quest = _friends(_town(bar=[_raw("bar", "Low Light", "bar", hours=[])]))

    assert _names(quest)[-1] == "Low Light"
    assert _times(quest)[-1] == "21:01-21:46"


def test_nor_a_restaurant_that_stands_in_for_a_bar() -> None:
    """Where nobody serves drinks the stop is one more restaurant."""
    second = _raw("second", "Corner Diner", "diner", tags=("restaurant",), rating=4.2)
    quest = _friends(_town(bar=[], restaurant=[DINNER_PLACE, second]))

    assert _names(quest) == ["Sea Kitchen", "Corner Diner"]
    assert _times(quest)[-1] == "21:01-21:46"


def test_a_bar_that_runs_past_midnight_anyway_is_left_alone() -> None:
    assert _times(_friends(_town(), "21:30", stops=3))[-1] == "23:32-00:17"


def test_a_bar_open_late_goes_before_a_better_one_that_shuts_on_them() -> None:
    town = _town(bar=[EARLY_BAR, _bar(reviews=300, rating=4.1)])

    assert _names(_friends(town))[-1] == "Low Light"
    # A date is off home by then, and has the better one.
    assert _names(_run(town, Occasion.date, "20:00", stops=3))[-1] == "First Orders"


def test_the_stop_that_makes_up_the_number_goes_in_before_the_bar() -> None:
    """No game near dinner. It was dinner, 45 minutes at a bar, and a cafe."""
    quest = _friends(_town(bowling_alley=[]), stops=3)

    assert _names(quest) == ["Sea Kitchen", "Counter Coffee", "Low Light"]
    assert _times(quest) == ["20:00-21:00", "21:01-21:41", "21:42-23:30"]


def test_it_does_not_cost_them_the_bar() -> None:
    """After a coffee it would be too late for a bar that shuts at eleven. So
    the bar comes first, as it did."""
    quest = _friends(_town(bowling_alley=[], bar=[_bar(closes=23)]), "21:00", stops=3)

    assert _names(quest) == ["Sea Kitchen", "Low Light", "Counter Coffee"]
    assert _times(quest) == ["21:00-22:00", "22:01-22:46", "22:47-23:27"]


def test_an_early_start_with_friends_ends_at_the_bar_as_well() -> None:
    quest = _friends(_town(), "17:30", stops=3)

    assert _names(quest) == ["Pin Lane", "Sea Kitchen", "Low Light"]
    assert _times(quest)[-1] == "20:01-22:01"


def test_a_late_bar_costs_no_search() -> None:
    town = _town()
    _friends(town, stops=3)

    assert town.asked == ["restaurant", "bowling_alley", "bar"]


def test_a_length_that_was_asked_for_is_kept() -> None:
    assert _friends(_town(), stops=2, duration_hours=2).total_duration_minutes <= 2 * 60


@pytest.mark.parametrize(("occasion", "times"), [
    (Occasion.date, ["20:00-21:00", "21:01-21:41"]),
    (Occasion.family, ["20:00-21:00", "21:01-21:41"]),
    (Occasion.solo, ["20:00-21:00", "21:01-21:41"]),
])
def test_other_company_goes_home_when_it_did(occasion, times) -> None:
    assert _times(_run(_town(), occasion, "20:00")) == times


def test_an_afternoon_with_friends_is_as_it_was() -> None:
    quest = _friends(_town(), "16:30", stops=3)

    assert _names(quest)[-1] == "Low Light"
    assert _times(quest)[-1] == "19:32-20:17"


UNLISTED = _raw("unlisted", "No Hours Bar", "bar", hours=[])
ALWAYS = _raw("always", "Never Shuts", "bar", hours=[{"open": {"day": 0, "hour": 0, "minute": 0}}])


@pytest.mark.parametrize(("bar", "ends"), [
    (EARLY_BAR, time(22, 26)),
    # Shut before they are there: its usual length, as it always was.
    (replace(_bar(closes=21), provider_id="shut", name="Shut Early"), time(21, 46)),
    (replace(_bar(), provider_id="late", name="Later On"), time(23, 1)),
    (ALWAYS, time(23, 1)),
    (UNLISTED, time(23, 1)),
])
@pytest.mark.parametrize("kind", [None, StopKind.drinks])
def test_a_bar_swapped_in_for_the_last_is_stayed_at_until_it_shuts(bar, ends, kind) -> None:
    quest = _friends(_town())
    assert _times(quest)[-1] == "21:01-23:01"

    [other] = asyncio.run(stop_alternatives(
        quest.id, 1, quest, kind, NearbyPlacesService(_town(bar=[bar]))
    ))
    assert (other.time_block_start, other.time_block_end) == (time(21, 1), ends)
    held = 120 - (ends.hour * 60 + ends.minute - (21 * 60 + 1))
    assert other.delta.time_change_minutes == -held


def _sweet(name: str, closes: str | None = None, *, hours=None, **extra):
    """A place for something sweet, open every day from 10:00. When it closes
    before that, it is on the next day."""
    if closes is not None:
        hour, minute = int(closes[:2]), int(closes[3:])
        hours = [
            {"open": {"day": day, "hour": 10, "minute": 0},
             "close": {"day": (day + (hour < 10)) % 7, "hour": hour, "minute": minute}}
            for day in range(7)
        ]
    return _raw(name, name, "dessert_shop", types=["bakery"], hours=hours, **extra)


def _to_add(quest, *places) -> list[str]:
    """What the page offers for something sweet after the last stop."""
    service = NearbyPlacesService(_town(bakery=list(places)))
    return [
        other.place.name for other in
        asyncio.run(stop_additions(quest.id, len(quest.stops) - 1, quest, StopKind.dessert, service))
    ]


@pytest.mark.parametrize("day", [A_WEDNESDAY, None])
def test_what_is_added_after_the_last_bar_is_still_open_then(day) -> None:
    quest = _friends(_town()).model_copy(update={"outing_date": day})
    assert _times(quest)[-1] == "21:01-23:01"

    assert _to_add(
        quest,
        _sweet("Shut At Eleven", "23:00", reviews=900),
        _sweet("Shuts In Twenty Minutes", "23:22", reviews=800),
        _sweet("Shuts On The Way There", "23:35", reviews=750, lat=TWO_AND_A_HALF_KM),
        _sweet("Shuts Before They Are Done", "23:35", reviews=700),
        _sweet("Open Late", "01:00", reviews=600),
        _sweet("Never Shuts", hours=[{"open": {"day": 0, "hour": 0, "minute": 0}}], reviews=500),
        _sweet("No Hours", hours=[], reviews=400),
    ) == ["Open Late", "Never Shuts", "No Hours", "Shuts Before They Are Done"]


def test_it_is_open_on_the_night_they_get_there() -> None:
    """After midnight that is the day after the one the plan is for."""
    quest = _friends(_town(), day=NEW_YEARS_EVE)  # a Saturday
    assert _times(quest)[-1] == "21:01-00:15"

    def _hours(day: int) -> list[dict]:
        return [{"open": {"day": day, "hour": 18, "minute": 0},
                 "close": {"day": (day + 1) % 7, "hour": 2, "minute": 0}}]

    assert _to_add(
        quest, _sweet("Friday Nights", hours=_hours(5)), _sweet("Saturday Nights", hours=_hours(6))
    ) == ["Saturday Nights"]


def test_so_is_what_is_added_after_that() -> None:
    quest = _friends(_town())
    late = quest.stops[-1].model_copy(update={
        "category": StopCategory.cafe, "time_block_start": time(23, 2), "time_block_end": time(23, 42),
    })
    quest = quest.model_copy(update={"stops": [*quest.stops, late]})

    assert _to_add(
        quest, _sweet("Shut At Eleven", "23:00"), _sweet("Open Late", "01:00")
    ) == ["Open Late"]


def test_nothing_open_after_the_bar_is_an_empty_list() -> None:
    assert _to_add(_friends(_town()), _sweet("Shut At Eleven", "23:00")) == []


# ── Before dinner when it gets dark ───────────────────────────────────────────

def test_a_date_begins_with_a_coffee_and_not_in_a_dark_park(sunset) -> None:
    sunset("17:45")
    quest = _run(_town(), Occasion.date, "17:30")

    assert _names(quest) == ["Counter Coffee", "Sea Kitchen"]
    assert _times(quest) == ["18:00-18:59", "19:00-20:00"]
    assert quest.start_note == (
        "Dinner places get going around 7 pm, so this plan starts at 6 pm, not at 5:30 pm."
    )


@pytest.mark.parametrize("occasion", [Occasion.date, Occasion.family])
def test_with_light_left_the_evening_begins_in_the_park(sunset, occasion) -> None:
    sunset("19:15")
    quest = _run(_town(), occasion, "17:30")

    assert _names(quest) == ["Pocket Garden", "Sea Kitchen"]
    assert _times(quest) == ["17:30-18:59", "19:00-20:00"]
    assert quest.start_note is None


def test_with_the_clock_unknown_the_evening_begins_in_the_park() -> None:
    assert _names(_run(_town(), Occasion.date, "17:30")) == ["Pocket Garden", "Sea Kitchen"]


def test_a_walk_that_is_over_by_dark_stays(sunset) -> None:
    """Half an hour in the last of the light, then a coffee, then dinner."""
    sunset("17:45")
    quest = _run(_town(cafe=[SWEETS]), Occasion.date, "17:30", stops=3)

    assert _names(quest) == ["Pocket Garden", "Counter Coffee", "Sea Kitchen"]
    assert _times(quest)[0] == "17:30-18:00"


@pytest.mark.parametrize(("occasion", "start", "sun_down", "stays"), [
    # It is dark 20 minutes later. That was 14 minutes of the two hours in the
    # park, and the family went straight to dinner at seven over them.
    (Occasion.family, "17:00", "18:26", True),
    # A fifth of the time there may be in the dark, and not a minute more.
    (Occasion.family, "17:00", "18:16", True), (Occasion.family, "17:00", "18:15", False),
    (Occasion.family, "17:30", "18:22", True), (Occasion.family, "17:30", "18:21", False),
    (Occasion.date, "17:30", "18:22", True), (Occasion.date, "17:30", "18:21", False),
    (Occasion.date, "18:00", "18:28", True), (Occasion.date, "18:00", "18:27", False),
    # A date that begins this early dines at half past six.
    (Occasion.date, "17:00", "17:52", True), (Occasion.date, "17:00", "17:51", False),
])
def test_dusk_at_the_end_of_a_walk_does_not_move_an_evening(
    sunset, occasion, start, sun_down, stays
) -> None:
    sunset(sun_down)

    assert ("Pocket Garden" in _names(_run(_town(), occasion, start))) is stays


LAWNS = _raw("lawns", "Far Lawns", "park", rating=4.3)


def test_only_the_stop_in_the_dark_makes_way(sunset) -> None:
    """A family's first park is an hour of daylight and its second is not."""
    sunset("18:50")
    quest = _run(_town(park=[GARDEN, LAWNS]), Occasion.family, "17:30", stops=4)

    assert _names(quest) == ["Far Lawns", "Counter Coffee", "Sea Kitchen"]
    assert _times(quest)[0] == "17:30-18:30"
    assert quest.start_note is None


def test_a_second_stop_too_late_for_a_park_is_not_in_the_dark(sunset) -> None:
    """From six the second stop begins after seven, when no park is looked
    for on any day: it was a mall already."""
    sunset("19:10")
    mall = _raw("mall", "Prism Mall", "shopping_mall")
    town = _town(park=[GARDEN, LAWNS], shopping_mall=[mall], amusement_center=[ARCADE])
    quest = _run(town, Occasion.family, "18:00", stops=4)

    assert _names(quest)[1:3] == ["Prism Mall", "Sea Kitchen"]
    assert "amusement_center" not in town.asked


def test_an_hour_in_a_big_park_ends_with_the_light(sunset) -> None:
    woods = _raw("woods", "High Woods", "national_park", tags=("park",), reviews=9_000)

    sunset("17:51")
    dusk = _run(_town(park=[woods]), Occasion.date, "17:30", stops=3)
    assert _names(dusk)[0] == "High Woods"
    # Twenty minutes after the sun is down.
    assert _times(dusk)[:2] == ["17:30-18:11", "18:12-18:59"]

    sunset("19:15")
    assert _times(_run(_town(park=[woods]), Occasion.date, "17:30", stops=3))[0] == "17:30-18:30"


def test_a_family_begins_with_games_when_there_are_any(sunset) -> None:
    sunset("17:45")
    town = _town(amusement_center=[ARCADE])
    quest = _run(town, Occasion.family, "17:30")

    assert _names(quest) == ["Token Arcade", "Sea Kitchen"]
    assert _times(quest) == ["17:30-18:59", "19:00-20:00"]
    assert quest.start_note is None
    # As many as the walk took: the sea, then the park, then dinner.
    assert town.asked == ["beach", "amusement_center", "restaurant"]


def test_a_family_with_no_games_near_begins_with_dinner(sunset) -> None:
    sunset("17:45")
    quest = _run(_town(), Occasion.family, "17:30")

    assert _names(quest) == ["Sea Kitchen", "Counter Coffee"]
    assert _times(quest) == ["19:00-20:00", "20:01-20:41"]
    assert quest.start_note == (
        "Dinner places get going around 7 pm, so this plan starts then, not at 5:30 pm."
    )


@pytest.mark.parametrize("cafe", [[], [replace(SWEETS, lat=0.04)]])
def test_dinner_keeps_its_hour_when_nothing_comes_before_it(sunset, cafe) -> None:
    """Three stops begin with a bite at six. With nowhere near to have one it
    was dinner at six."""
    sunset("17:45")
    mall = _raw("mall", "Prism Mall", "shopping_mall")
    town = _town(cafe=cafe, bakery=cafe, shopping_mall=[mall])
    quest = _run(town, Occasion.family, "17:30", stops=3)

    assert _names(quest) == ["Sea Kitchen", "Prism Mall"]
    assert _times(quest)[0] == "19:00-20:00"
    assert quest.start_note == (
        "Dinner places get going around 7 pm, so this plan starts then, not at 5:30 pm."
    )


def test_a_coffee_does_not_take_the_only_place_for_dinner(sunset) -> None:
    """One cafe serves the whole village. It was coffee there, then sweets, and
    home before seven with no dinner."""
    sunset("17:45")
    village = _raw("village", "Village Cafe", "cafe", tags=("restaurant",))
    sweets = _raw("sweets", "Sugar Counter", "dessert_shop", tags=("bakery",))
    town = Town({"cafe": [village], "bakery": [sweets], "park": [GARDEN]})
    quest = _run(town, Occasion.date, "17:30")

    assert _names(quest) == ["Village Cafe", "Sugar Counter"]
    assert _times(quest) == ["19:00-20:00", "20:01-20:41"]


@pytest.mark.parametrize(("name", "kind", "tags", "goes"), [
    ("Token Arcade", "amusement_center", (), True),
    ("Pin Lane", "bowling_alley", ("amusement_center", "playground"), True),
    ("Lockdown Escape Rooms", "amusement_center", (), False),
    ("Rage Room", "amusement_center", (), False),
    ("Splash Water Park", "amusement_center", (), False),
    ("Little Hoppers", "amusement_center", ("playground",), False),
    ("Kids Play Zone", "indoor_playground", ("amusement_center",), False),
    ("Funfair", "amusement_park", ("amusement_center",), False),
])
def test_games_are_for_the_whole_family_and_under_a_roof(name, kind, tags, goes) -> None:
    assert INDOOR_FUN.suits(name, kind, [kind, *tags]) is goes


def test_games_a_ride_out_of_the_area_are_not_looked_for(sunset) -> None:
    """One search for games, in the area, and no wider one."""
    sunset("17:45")
    town = _town(amusement_center=[replace(ARCADE, lat=0.05)])
    quest = _run(town, Occasion.family, "17:30")

    assert _names(quest) == ["Sea Kitchen", "Counter Coffee"]
    assert town.asked.count("amusement_center") == 1


@pytest.mark.parametrize("occasion", [Occasion.date, Occasion.family])
def test_the_sun_going_down_over_the_sea_is_a_reason_to_be_there(sunset, occasion) -> None:
    sunset("18:05")
    quest = _run(_town(phrases={"beach": [SANDS]}), occasion, "17:30")

    assert _names(quest) == ["Long Sands", "Sea Kitchen"]
    assert _times(quest)[0].startswith("17:30")


def test_a_beach_after_dark_is_not(sunset) -> None:
    town = _town(phrases={"beach": [SANDS]})

    # Half an hour of light is worth going for, and not a minute less.
    sunset("17:39")
    assert _names(_run(town, Occasion.date, "17:30")) == ["Counter Coffee", "Sea Kitchen"]
    assert "beach" not in town.asked

    sunset("17:40")
    assert _names(_run(town, Occasion.date, "17:30"))[0] == "Long Sands"


def test_a_park_an_area_is_known_for_is_not_the_beach_at_sunset(sunset, monkeypatch) -> None:
    """With the question of PLAN_AI_KNOWN_FOR switched on."""
    monkeypatch.setattr(get_settings(), "plan_ai_known_for", True)
    monkeypatch.setattr("plan_ai.configured_text_model", lambda: object())
    _use(monkeypatch, Model(["High Gardens"]))
    sunset("18:05")
    gardens = _raw("high", "High Gardens", "park", rating=4.7, reviews=30_000)

    in_the_dark = _run(_town(phrases={"High Gardens": [gardens]}), Occasion.date, "17:30")
    assert _names(in_the_dark) == ["Counter Coffee", "Sea Kitchen"]

    sunset("19:15")
    in_the_light = _run(_town(phrases={"High Gardens": [gardens]}), Occasion.date, "17:30")
    assert _names(in_the_light) == ["High Gardens", "Sea Kitchen"]


def test_nor_a_beach_in_the_rain(sunset, monkeypatch) -> None:
    async def _rain(*args, **kwargs) -> bool:
        return True

    monkeypatch.setattr("quest_generator.rain_expected", _rain)
    sunset("18:05")
    town = _town(phrases={"beach": [SANDS]})
    quest = _run(town, Occasion.date, "17:30")

    assert _names(quest) == ["Counter Coffee", "Sea Kitchen"]
    assert quest.weather_note is not None
    assert "beach" not in town.asked


def test_where_only_the_park_is_open_it_is_still_the_plan(sunset) -> None:
    """Nowhere to eat or sit: one stop in a park beats no plan at all."""
    sunset("17:45")
    only_a_park = Town({"park": [GARDEN]})

    assert _names(_run(only_a_park, Occasion.date, "17:30")) == ["Pocket Garden"]


@pytest.mark.parametrize("occasion", [Occasion.date, Occasion.family])
def test_where_there_is_only_dinner_it_is_at_its_hour(sunset, occasion) -> None:
    """The evening as it always was has no more to it, and a family dined at
    half past five."""
    sunset("17:45")
    only_dinner = Town({"restaurant": [DINNER_PLACE]})

    assert _times(_run(only_dinner, occasion, "17:30")) == ["19:00-20:00"]


@pytest.mark.parametrize(("occasion", "starts"), [
    (Occasion.date, "6 pm"), (Occasion.family, "7 pm"),
])
def test_a_time_already_past_names_the_time_the_plan_does_start(
    sunset, monkeypatch, occasion, starts
) -> None:
    sunset("17:30")
    today = date(2050, 12, 28)
    _clock(monkeypatch, datetime.combine(today, time(11, 50)))  # 17:20 there
    quest = _run(_town(), occasion, "17:00", day=today)

    assert quest.start_note == f"It was already past 5 pm in Old Town, so this plan starts at {starts}."


def test_a_bite_before_dinner_is_worth_one_search_and_no_more(sunset) -> None:
    """The bakeries are a ride from the arcade. For any other stop there would
    be a second search, around the arcade."""
    sunset("17:45")
    arcade = replace(ARCADE, lat=-TWO_AND_A_HALF_KM)
    bakeries = [
        _raw(f"bakery{i}", f"Oven {i}", "bakery", tags=("cafe",), lat=0.002 + i / 10_000)
        for i in range(10)
    ]
    town = _town(amusement_center=[arcade], bakery=bakeries, cafe=[])
    _run(town, Occasion.family, "17:30", stops=4)

    assert town.asked.count("bakery") == 1


@pytest.mark.parametrize("occasion", [Occasion.date, Occasion.family])
def test_a_start_before_five_is_as_it_was(sunset, occasion) -> None:
    sunset("16:45")
    in_the_dark = _run(_town(), occasion, "16:30")

    sunset("19:15")
    in_the_light = _run(_town(), occasion, "16:30")
    assert _names(in_the_dark) == _names(in_the_light)
    assert _times(in_the_dark) == _times(in_the_light)


@pytest.mark.parametrize(("lat", "lng", "utc_offset", "day", "clock"), [
    # From Open-Meteo, except the two in June 2027, which are timeanddate.com's.
    (28.61, 77.21, 330, date(2026, 12, 24), "17:30"),
    (26.85, 80.95, 330, date(2026, 12, 24), "17:19"),
    (19.08, 72.88, 330, date(2026, 12, 24), "18:07"),
    (22.57, 88.36, 330, date(2026, 12, 24), "16:58"),
    (51.51, -0.13, 0, date(2026, 12, 23), "15:54"),
    (-33.87, 151.21, 660, date(2026, 12, 24), "20:06"),
    (28.61, 77.21, 330, date(2027, 6, 19), "19:21"),
    (51.51, -0.13, 60, date(2027, 6, 19), "21:21"),
    # On the far side of the date line from its clock, and after midnight.
    (1.87, -157.43, 840, date(2026, 12, 29), "18:32"),
    (64.15, -21.94, 0, date(2026, 6, 19), "24:01"),
])
def test_when_the_sun_goes_down(lat, lng, utc_offset, day, clock) -> None:
    expected = int(clock[:2]) * 60 + int(clock[3:])

    assert abs(_sunset_min(lat, lng, day, utc_offset) - expected) <= 2


def test_the_sun_that_does_not_go_down_and_the_one_that_does_not_come_up() -> None:
    assert _sunset_min(69.65, 18.96, date(2027, 6, 19), 120) is None  # Tromso
    # Dark from midday, and so all evening.
    assert 11 * 60 + 30 <= _sunset_min(69.65, 18.96, date(2026, 12, 24), 60) <= 12 * 60


# ── A splurge that is one ─────────────────────────────────────────────────────

def _table(pid, name, low, high=None, *, kind="indian_restaurant", **extra):
    """A restaurant with a price in rupees a head."""
    return replace(
        _raw(pid, name, kind, tags=("restaurant",), **extra),
        price_range_start_inr=low, price_range_end_inr=high,
    )


GRAND = _table("grand", "The Grand Table", 2_000, rating=4.4, reviews=400)
BUSY = _table("busy", "Busy Kitchen", 400, 1_400, rating=4.5, reviews=20_000)
DEAR_WITH_FRIENDS = _SPLURGE_DINNER_QUERIES[Occasion.friends]


def _splurge(city, occasion=Occasion.friends, start="20:00", **asked):
    return _run(city, occasion, start, cost=CostEstimate.splurge, **asked)


@pytest.mark.parametrize("occasion", list(Occasion))
def test_a_splurge_leads_with_a_table_that_is_one(occasion) -> None:
    phrase = _SPLURGE_DINNER_QUERIES.get(occasion) or (
        _INTENT_QUERIES[(occasion, "dinner")][CostEstimate.splurge]
    )
    town = _town(restaurant=[BUSY, GRAND], phrases={phrase: [BUSY, GRAND]})
    quest = _splurge(town, occasion)

    assert _names(quest)[0] == "The Grand Table"
    assert quest.total_cost_estimate is CostEstimate.splurge
    assert quest.narrative == "A test quest."
    # The phrase takes the place of the search by type. It is not one more.
    assert town.asked.count(phrase) == 1 and "restaurant" not in town.asked


def test_with_none_to_be_had_the_plan_says_so_and_is_not_called_one(told) -> None:
    town = _town(restaurant=[BUSY], phrases={DEAR_WITH_FRIENDS: [BUSY]})
    quest = _splurge(town)

    assert _names(quest)[0] == "Busy Kitchen"
    assert quest.narrative == f"{_NO_SPLURGE_NOTE} A test quest."
    assert quest.title == "A Night Out with Friends in Old Town"
    assert quest.total_cost_estimate is CostEstimate.mid
    assert [facts["cost_estimate"] for facts in told] == ["mid"]
    assert not any(
        word in stop.why_this_place for stop in quest.stops for word in ("budget", "splurge")
    )
    # A plan that did not ask for a splurge has nothing to own up to.
    assert _friends(town).narrative == "A test quest."


@pytest.mark.parametrize("written", [
    "A long night of fine food. " * 54, "A long night of fine food " * 57,
])
def test_a_long_intro_makes_room_for_saying_so(monkeypatch, written) -> None:
    """It was past the limit with the sentence in front, and there was no plan."""
    async def _long(**kwargs) -> str:
        return written.strip()

    monkeypatch.setattr("quest_generator.generate_quest_narrative", _long)
    said = _splurge(_town(restaurant=[BUSY])).narrative

    assert said.startswith(f"{_NO_SPLURGE_NOTE} A long night of fine food")
    assert NARRATIVE_MAX - 30 < len(said) <= NARRATIVE_MAX
    assert said.endswith("food.") is ("." in written)


def test_nothing_the_phrase_finds_will_do_and_the_search_is_by_type() -> None:
    shut = _table("shut", "Closed Tables", 2_000, hours=_open(12, 15))
    town = _town(restaurant=[BUSY], phrases={DEAR_WITH_FRIENDS: [shut]})

    assert _names(_splurge(town))[0] == "Busy Kitchen"
    assert town.asked.count("restaurant") == 1


def test_a_table_only_the_search_by_type_knows_is_taken_too() -> None:
    town = _town(restaurant=[BUSY, GRAND], phrases={DEAR_WITH_FRIENDS: []})
    quest = _splurge(town)

    assert _names(quest)[0] == "The Grand Table"
    assert quest.total_cost_estimate is CostEstimate.splurge


def test_a_well_rated_table_goes_before_a_nearer_one_that_is_not() -> None:
    nearer = _table("near", "All Day Dining", 2_000, rating=4.0, reviews=150)
    better = _table("far", "Hill Tables", 2_000, rating=4.3, lat=TWO_AND_A_HALF_KM)
    town = _town(phrases={DEAR_WITH_FRIENDS: [nearer, better]})

    assert _names(_splurge(town))[0] == "Hill Tables"


def test_of_two_well_rated_tables_it_is_the_near_one() -> None:
    """However much better known the other is."""
    famous = _table("famous", "Famous Tables", 2_000, rating=4.9, reviews=30_000, lat=TWO_AND_A_HALF_KM)
    near = _table("near", "Square Tables", 2_000, rating=4.2, reviews=150)
    town = _town(phrases={DEAR_WITH_FRIENDS: [famous, near]})

    assert _names(_splurge(town))[0] == "Square Tables"


def test_a_price_on_google_goes_before_a_name() -> None:
    named = _raw(
        "named", "Silver Service", "fine_dining_restaurant",
        tags=("restaurant",), rating=4.9, reviews=9_000,
    )
    priced = _table("priced", "Square Tables", 2_000, rating=4.2, reviews=150)
    town = _town(phrases={DEAR_WITH_FRIENDS: [named, priced]})

    assert _names(_splurge(town))[0] == "Square Tables"


def test_a_table_a_ride_from_the_coffee_is_worth_the_ride(sunset) -> None:
    """Other stops stay within two kilometres of the one before."""
    sunset("17:45")
    phrase = _INTENT_QUERIES[(Occasion.date, "dinner")][CostEstimate.splurge]
    away = replace(GRAND, lat=TWO_AND_A_HALF_KM)
    others = [replace(BUSY, provider_id=f"busy{i}", name=f"Busy {i}") for i in range(3)]
    quest = _splurge(_town(phrases={phrase: [*others, away]}), Occasion.date, "17:30")

    assert _names(quest) == ["Counter Coffee", "The Grand Table"]


def test_a_date_goes_on_looking_for_a_place_for_a_date(sunset) -> None:
    """No splurge, and all that was found is a ride from the coffee: the same
    phrase again, around the coffee, and not whatever restaurant is there."""
    sunset("17:45")
    phrase = _INTENT_QUERIES[(Occasion.date, "dinner")][CostEstimate.splurge]
    away = [
        replace(BUSY, provider_id=f"busy{i}", name=f"Busy {i}", lat=TWO_AND_A_HALF_KM)
        for i in range(3)
    ]
    town = _town(phrases={phrase: away})
    _splurge(town, Occasion.date, "17:30")

    assert town.asked[:4] == ["beach", "cafe", phrase, phrase]


def test_hours_are_not_paid_for_to_find_one() -> None:
    """Google gave no hours with the search, and each lookup is a paid call:
    one for the place that is taken, none for the tables that might have been."""
    class NoHours(Town):
        async def place_hours(self, *, provider_id: str, weekday: int) -> PlaceHours:
            self.calls.append(("hours", provider_id))
            shuts = "23:00" if provider_id == "busy" else "15:00"
            return PlaceHours("12:00", shuts, False, (("12:00", shuts),))

    busy = replace(BUSY, opening_periods=None, rating=4.9)
    tables = [
        _table(f"t{i}", f"Table {i}", 2_000, hours=None, rating=4.0, reviews=150, lat=0.018)
        for i in range(4)
    ]
    town = NoHours({"bar": [_bar()]}, {DEAR_WITH_FRIENDS: [busy, *tables]})

    assert _names(_splurge(town)) == ["Busy Kitchen", "Low Light"]
    assert [what for what in town.calls if what[0] == "hours"] == [("hours", "busy")]


def test_a_well_known_place_is_not_a_splurge_for_being_known(monkeypatch) -> None:
    """With PLAN_AI_KNOWN_FOR on. It took the place of the table that is one,
    and the plan said that there was none."""
    monkeypatch.setattr(get_settings(), "plan_ai_known_for", True)
    monkeypatch.setattr("plan_ai.configured_text_model", lambda: object())
    _use(monkeypatch, Model(["Busy Kitchen"]))
    town = _town(phrases={DEAR_WITH_FRIENDS: [BUSY, GRAND], "Busy Kitchen": [BUSY]})

    assert _names(_splurge(town))[0] == "The Grand Table"


def test_a_review_does_not_cost_the_evening_its_splurge(monkeypatch) -> None:
    """With PLAN_AI_REVIEW on."""
    monkeypatch.setattr(get_settings(), "plan_ai_review", True)
    monkeypatch.setattr("plan_ai.configured_text_model", lambda: object())
    _use(monkeypatch, Model(swap={"The Grand Table": "Busy Kitchen"}))
    quest = _splurge(_town(phrases={DEAR_WITH_FRIENDS: [BUSY, GRAND]}))

    assert _names(quest)[0] == "The Grand Table"
    assert quest.total_cost_estimate is CostEstimate.splurge


def test_a_table_seen_in_an_earlier_plan_is_still_a_splurge() -> None:
    """An area has few of them, and "none nearby" would not be true."""
    town = _town(restaurant=[BUSY], phrases={DEAR_WITH_FRIENDS: [GRAND]})
    quest = _splurge(town, exclude_place_ids=["grand"])

    assert _names(quest)[0] == "The Grand Table"
    assert not quest.narrative.startswith(_NO_SPLURGE_NOTE)


# Not as well rated as the Grand Table, and as much of a splurge.
OTHERS = [
    _table(f"other{i}", f"Other Table {i}", 2_000, rating=4.1, reviews=400) for i in range(4)
]


def test_a_new_one_goes_before_one_from_an_earlier_plan() -> None:
    town = _town(restaurant=[BUSY], phrases={DEAR_WITH_FRIENDS: [GRAND, *OTHERS]})
    quest = _splurge(town, exclude_place_ids=["grand"])

    assert _names(quest)[0].startswith("Other Table")


def test_another_plan_can_have_another_table() -> None:
    """The site's button for it sends a new number each time."""
    town = _town(restaurant=[BUSY], phrases={DEAR_WITH_FRIENDS: [BUSY, GRAND, *OTHERS]})
    had = {_names(_splurge(town, variety_seed=seed))[0] for seed in range(20)}

    assert len(had) > 2 and "Busy Kitchen" not in had
    # The first plan is not a draw.
    assert _names(_splurge(town))[0] == "The Grand Table"


def _place(**price) -> PlaceItem:
    kind = price.pop("primary_type", "indian_restaurant")
    return PlaceItem(
        name="Somewhere", address="Road", lat=0.0, lng=0.0, rating=4.5, distance_meters=100.0,
        types=[kind, "restaurant"], primary_type=kind, source="google", provider_id="p", **price,
    )


@pytest.mark.parametrize(("price", "is_one"), [
    ({"price_range_start_inr": 2_000}, True),
    ({"price_range_start_inr": 800, "price_range_end_inr": 2_000}, True),
    ({"price_range_start_inr": 600, "price_range_end_inr": 1_800}, False),
    ({"price_range_start_inr": 400, "price_range_end_inr": 1_600}, False),
    # The rupees say more than the level Google gives them, or the name.
    ({"price_range_start_inr": 400, "price_range_end_inr": 1_400, "price_level": 3}, False),
    ({"price_range_start_inr": 400, "price_range_end_inr": 800,
      "primary_type": "fine_dining_restaurant"}, False),
    # Where only a level is known, "expensive" is a splurge.
    ({"price_level": 3}, True),
    ({"price_level": 2}, False),
    ({"price_level": 2, "primary_type": "fine_dining_restaurant"}, False),
    # With no price at all it is what Google calls the place.
    ({"primary_type": "fine_dining_restaurant"}, True),
    ({}, False),
])
def test_which_tables_are_a_splurge(price, is_one) -> None:
    assert _is_splurge_table(_place(**price)) is is_one


def test_a_price_goes_before_a_name() -> None:
    named = _place(primary_type="fine_dining_restaurant")

    assert _is_splurge_table(named) and not _is_splurge_table(named, price_known=True)
    assert _is_splurge_table(_place(price_range_start_inr=2_000), price_known=True)


@pytest.mark.parametrize(("start", "cost"), [
    ("16:30", CostEstimate.splurge), ("20:00", CostEstimate.mid), ("20:00", CostEstimate.cheap),
])
def test_only_an_evening_splurge_looks_for_one(start, cost) -> None:
    town = _town(restaurant=[DINNER_PLACE, GRAND], phrases={DEAR_WITH_FRIENDS: [GRAND]})
    quest = _run(town, Occasion.friends, start, cost=cost)

    assert DEAR_WITH_FRIENDS not in town.asked
    assert quest.total_cost_estimate is cost and quest.narrative == "A test quest."


def test_a_splurge_on_new_years_eve_still_sees_midnight() -> None:
    town = _town(phrases={DEAR_WITH_FRIENDS: [GRAND]})
    quest = _splurge(town, day=NEW_YEARS_EVE)

    assert _names(quest) == ["The Grand Table", "Low Light"]
    assert f"{_ends(quest):%H:%M}" == "00:15"


# ── Every kind of evening, as a day part too ──────────────────────────────────

@pytest.mark.parametrize("stops", [1, 2, 3, 4])
@pytest.mark.parametrize("cost", list(CostEstimate))
@pytest.mark.parametrize("occasion", list(Occasion))
@pytest.mark.parametrize("day_part", [DayPart.evening, DayPart.night])
def test_every_evening_has_its_stops_in_order(sunset, occasion, cost, stops, day_part) -> None:
    sunset("17:45")
    req = QuestGenerationRequest(
        location="Old Town", occasion=occasion, cost_estimate=cost, people=2,
        stop_count=stops, day_part=day_part,
    )
    req.start_date = A_WEDNESDAY
    quest = asyncio.run(assemble_quest(req, NearbyPlacesService(_town(amusement_center=[ARCADE]))))

    # Nothing here has more than six places, so four stops can come out short.
    assert min(stops, 2) <= len(quest.stops) <= stops
    assert len(set(_names(quest))) == len(quest.stops)
    minutes = [
        clock.hour * 60 + clock.minute + (24 * 60 if clock.hour < 5 else 0)
        for stop in quest.stops for clock in (stop.time_block_start, stop.time_block_end)
    ]
    assert minutes == sorted(minutes)
