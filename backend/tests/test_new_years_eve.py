"""The days people call by name, and a night out that sees midnight.

A friends plan for 31 December used to end at 22:20 or so. That night a date
or a friends plan ends at a bar, and the bar is held until a quarter past
midnight when its usual hours say it is open. Every other day, and everybody
else's plan, is as it was.
"""

import asyncio
from datetime import date, datetime, time, timedelta

import pytest
from pydantic import ValidationError

from config import get_settings
from models import CostEstimate, DayPart, Occasion, QuestGenerationRequest
from quest_generator import _TITLES, _day_name, _quest_title, assemble_quest
from services.nearby_places_service import NearbyPlacesService
from tests.test_plan_ai import DINNER_PLACE, City, _raw

EVE = date(2026, 12, 31)
THE_30TH = date(2026, 12, 30)


def _open(opens: int, closes: int) -> list[dict]:
    """The same hours every day; a close past 24 runs into the next day."""
    return [
        {"open": {"day": d, "hour": opens, "minute": 0},
         "close": {"day": (d + closes // 24) % 7, "hour": closes % 24, "minute": 0}}
        for d in range(7)
    ]


def _bar(pid="bar", name="Low Light", closes=26, **extra):
    return _raw(pid, name, "bar", hours=_open(12, closes), **extra)


SWEETS = _raw("sweets", "Counter Coffee", "cafe", tags=("bakery",))
LANES = _raw("lanes", "Pin Lane", "bowling_alley")
SCREENS = _raw("screens", "Regal Screens", "movie_theater")


def _city(*bars, **pools) -> City:
    return CountingCity({
        "restaurant": [DINNER_PLACE], "cafe": [SWEETS], "bowling_alley": [LANES],
        "bar": list(bars) or [_bar()], **pools,
    })


class CountingCity(City):
    """Remembers every search that would be paid for."""

    def __init__(self, pools) -> None:
        super().__init__(pools)
        self.calls: list[tuple] = []

    async def nearby_by_type(self, *, lat, lng, radius_meters, place_type, target_count=None):
        self.calls.append((place_type, radius_meters, lat, lng))
        return await super().nearby_by_type(
            lat=lat, lng=lng, radius_meters=radius_meters, place_type=place_type
        )

    async def search_by_text(self, *, text, lat, lng, included_type=None, bias_radius_m=None):
        self.calls.append((text, lat, lng))
        return []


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


def _run(city, *, day=EVE, stops=3, start="20:00", occasion=Occasion.friends, **extra):
    req = QuestGenerationRequest(
        location="Old Town", occasion=occasion, cost_estimate=CostEstimate.mid,
        people=2, stop_count=stops, start_time=start, **extra,
    )
    # Set afterwards: these tests outlive the two weeks a request may name.
    req.start_date = day
    return asyncio.run(assemble_quest(req, NearbyPlacesService(city)))


def _names(quest) -> list[str]:
    return [s.place.name for s in quest.stops]


def _times(quest) -> list[str]:
    return [f"{s.time_block_start:%H:%M}-{s.time_block_end:%H:%M}" for s in quest.stops]


def _ends(quest) -> time:
    return quest.stops[-1].time_block_end


# ── Titles ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("day", "names"), [
    # In the order morning, afternoon, evening, night.
    (date(2026, 12, 24), (None, None, "Christmas Eve", "Christmas Eve")),
    (date(2026, 12, 25), ("Christmas Day", "Christmas Day", "Christmas Night", "Christmas Night")),
    (date(2026, 12, 31), (None, None, "New Year's Eve", "New Year's Eve")),
    (date(2027, 1, 1), ("New Year's Day",) * 4),
    (date(2026, 12, 23), (None,) * 4),
    (date(2026, 12, 26), (None,) * 4),
    (THE_30TH, (None,) * 4),
    (date(2027, 1, 2), (None,) * 4),
    (None, (None,) * 4),
])
def test_a_day_with_a_name_is_the_title(day, names) -> None:
    parts = (DayPart.morning, DayPart.afternoon, DayPart.evening, DayPart.night)
    for occasion in Occasion:
        for index, (part, name) in enumerate(zip(parts, names)):
            usual = _TITLES[occasion][CostEstimate.mid][index]
            title = _quest_title(occasion, CostEstimate.mid, "Connaught Place, New Delhi", part, day)
            assert title == f"{name or usual} in Connaught Place"
            assert _day_name(day, part) == name


def test_the_plan_and_its_intro_name_the_day(told) -> None:
    assert _run(_city()).title == "New Year's Eve in Old Town"
    assert told[-1]["day_name"] == "New Year's Eve"
    assert _run(_city(), day=THE_30TH).title == "A Night Out with Friends in Old Town"
    assert told[-1]["day_name"] is None


# ── Which days may be asked for ───────────────────────────────────────────────

def _asks_for(days_ahead: int) -> QuestGenerationRequest:
    return QuestGenerationRequest(
        location="Old Town", occasion=Occasion.friends, cost_estimate=CostEstimate.mid,
        start_date=datetime.utcnow().date() + timedelta(days=days_ahead),
    )


# 14: the thirteenth day on a phone where it is already tomorrow.
@pytest.mark.parametrize("days_ahead", [-1, 0, 7, 13, 14])
def test_a_day_in_the_next_two_weeks_is_taken(days_ahead) -> None:
    assert _asks_for(days_ahead).start_date is not None


@pytest.mark.parametrize("days_ahead", [-2, 15, 20])
def test_a_day_past_or_too_far_ahead_is_refused(days_ahead) -> None:
    with pytest.raises(ValidationError, match="Pick a day within the next two weeks."):
        _asks_for(days_ahead)


# ── The countdown ─────────────────────────────────────────────────────────────

def test_a_friends_night_ends_at_a_bar_after_midnight() -> None:
    quest = _run(_city())

    assert _names(quest) == ["Sea Kitchen", "Pin Lane", "Low Light"]
    assert _ends(quest) == time(0, 15)
    assert quest.total_duration_minutes == 4 * 60 + 15
    # Only the last stop is longer: nothing before it moved.
    usual = _run(_city(), day=THE_30TH)
    assert _names(usual) == _names(quest)
    assert _times(usual)[:-1] == _times(quest)[:-1]
    assert usual.stops[-1].time_block_start == quest.stops[-1].time_block_start


def test_a_two_stop_date_ends_at_a_bar_not_at_dessert() -> None:
    quest = _run(_city(), occasion=Occasion.date, stops=2)

    assert _names(quest) == ["Sea Kitchen", "Low Light"]
    assert [s.category.value for s in quest.stops] == ["restaurant", "bar"]
    assert _ends(quest) == time(0, 15)


@pytest.mark.parametrize("stops", [2, 3, 4])
@pytest.mark.parametrize("occasion", [Occasion.date, Occasion.friends])
def test_every_length_has_its_dinner_and_ends_at_the_bar(occasion, stops) -> None:
    quest = _run(_city(), occasion=occasion, stops=stops)

    assert len(quest.stops) == stops
    assert _names(quest)[0] == "Sea Kitchen"
    assert _names(quest)[-1] == "Low Light"
    assert _ends(quest) >= time(0, 15) and _ends(quest) < time(2, 0)


def test_the_same_request_the_night_before_is_as_it_was() -> None:
    date_night = _run(_city(), occasion=Occasion.date, stops=2, day=THE_30TH)
    assert _names(date_night) == ["Sea Kitchen", "Counter Coffee"]
    assert _times(date_night) == ["20:00-21:00", "21:01-21:41"]

    friends = _run(_city(), day=THE_30TH)
    assert _times(friends) == ["20:00-21:00", "21:01-22:01", "22:02-22:47"]


def test_an_evening_start_and_other_company_change_only_the_title() -> None:
    for occasion in (Occasion.family, Occasion.solo):
        eve = _run(_city(), occasion=occasion)
        usual = _run(_city(), occasion=occasion, day=THE_30TH)
        assert (_names(eve), _times(eve)) == (_names(usual), _times(usual))
        assert eve.title == "New Year's Eve in Old Town" != usual.title
    # Before 18:30 it is an evening plan, not a night out.
    eve = _run(_city(), start="18:00")
    usual = _run(_city(), start="18:00", day=THE_30TH)
    assert (_names(eve), _times(eve)) == (_names(usual), _times(usual))


def test_a_bar_is_not_held_past_its_closing_time() -> None:
    assert _ends(_run(_city(_bar(closes=23)))) == time(22, 47)
    assert _ends(_run(_city(_bar(closes=24)))) == time(0, 0)
    assert _run(_city(_bar(closes=24))).total_duration_minutes == 4 * 60
    # Shut at ten past, it is still open for midnight.
    ten_past = _raw("bar", "Low Light", "bar", hours=[
        {"open": {"day": d, "hour": 12, "minute": 0},
         "close": {"day": (d + 1) % 7, "hour": 0, "minute": 10}} for d in range(7)
    ])
    assert _ends(_run(_city(ten_past))) == time(0, 0)


def test_a_bar_with_no_hours_listed_is_not_held() -> None:
    """Nothing says it is open at midnight, so the plan does not either."""
    quest = _run(_city(_raw("bar", "Low Light", "bar", hours=[])))

    assert _names(quest)[-1] == "Low Light"
    assert _ends(quest) == time(22, 47)


def test_a_bar_that_already_runs_past_midnight_is_left_alone() -> None:
    quest = _run(_city(), start="21:30", stops=3)

    assert _names(quest)[-1] == "Low Light"
    assert _times(quest)[-1] == "23:32-00:17"


def test_a_bar_is_held_three_and_a_half_hours_at_most() -> None:
    """One stop at 20:00 is 45 minutes and 210 more. From 19:45 midnight
    itself is as far as that goes, and from 19:00 it is out of reach."""
    assert _times(_run(_city(), stops=1)) == ["20:00-00:15"]
    assert _times(_run(_city(), stops=1, start="19:45")) == ["19:45-00:00"]
    assert _times(_run(_city(), stops=1, start="19:00")) == ["19:00-19:45"]


@pytest.mark.parametrize("start", ["18:30", "19:00", "20:00", "21:00", "21:30", "22:00"])
@pytest.mark.parametrize("stops", [2, 3, 4])
@pytest.mark.parametrize("occasion", [Occasion.date, Occasion.friends])
def test_the_bar_is_reached_before_midnight_however_late_the_start(occasion, stops, start) -> None:
    quest = _run(_city(), occasion=occasion, stops=stops, start=start)

    bar = quest.stops[-1]
    assert bar.place.name == "Low Light"
    assert bar.time_block_start > time(19, 0)
    # From before eight midnight can be out of reach (see above).
    assert bar.time_block_end < time(2, 0) or start < "20:00"


def test_a_late_start_gives_up_a_stop_and_not_midnight() -> None:
    """Bowling at eleven is over at midnight: dessert is quicker, and with four
    stops one of them has to go."""
    three = _run(_city(), start="22:00", stops=3)
    assert _names(three) == ["Sea Kitchen", "Counter Coffee", "Low Light"]
    assert _times(three)[-1] == "23:42-00:27"

    four = _run(_city(), start="21:30", stops=4)
    assert _names(four) == ["Sea Kitchen", "Pin Lane", "Low Light"]
    assert _times(four)[-1] == "23:32-00:17"
    # The night before it is all four, the last two of them after midnight.
    assert len(_run(_city(), start="21:30", stops=4, day=THE_30TH).stops) == 4


def test_with_no_bar_a_late_start_keeps_its_stops() -> None:
    """Nowhere to be at midnight, so nothing is given up for it."""
    nowhere = {"bar": [], "night_club": []}
    eve = _run(_city(**nowhere), start="22:00")
    usual = _run(_city(**nowhere), start="22:00", day=THE_30TH)

    assert sorted(_names(eve)) == sorted(_names(usual)) == ["Counter Coffee", "Pin Lane", "Sea Kitchen"]


def test_an_outing_asked_for_by_length_still_sees_midnight() -> None:
    assert _ends(_run(_city(), duration_hours=3)) == time(0, 15)


# ── Which bar ─────────────────────────────────────────────────────────────────

def test_a_bar_open_at_midnight_goes_before_a_better_one_that_is_not() -> None:
    bars = (_bar(closes=26, reviews=300, rating=4.1),
            _bar("early", "First Orders", closes=23, reviews=9_000, rating=4.8))

    quest = _run(_city(*bars))
    assert _names(quest)[-1] == "Low Light"
    assert _ends(quest) == time(0, 15)
    # Any other night the better bar is the stop.
    assert _names(_run(_city(*bars), day=THE_30TH))[-1] == "First Orders"


CLUB = _raw("club", "Late Club", "night_club", hours=_open(18, 27))


def test_a_club_open_at_midnight_goes_before_a_bar_that_is_not() -> None:
    city = {"night_club": [CLUB]}

    quest = _run(_city(_bar(closes=23), **city))
    assert _names(quest) == ["Sea Kitchen", "Pin Lane", "Late Club"]
    assert _ends(quest) == time(0, 15)
    # Any other night the bar is the stop, and so it is when it stays open.
    assert _names(_run(_city(_bar(closes=23), **city), day=THE_30TH))[-1] == "Low Light"
    assert _names(_run(_city(_bar(closes=26), **city)))[-1] == "Low Light"
    # A date is somewhere to talk, on this night too.
    for_two = _run(_city(_bar(closes=23), **city), occasion=Occasion.date, stops=2)
    assert _names(for_two) == ["Sea Kitchen", "Low Light"]


@pytest.mark.parametrize("bars", [
    (_bar(closes=26),),
    (_bar(closes=26, reviews=300, rating=4.1),
     _bar("early", "First Orders", closes=23, reviews=9_000, rating=4.8)),
])
def test_looking_for_a_late_bar_costs_no_call(bars) -> None:
    eve, usual = _city(*bars), _city(*bars)
    _run(eve)
    _run(usual, day=THE_30TH)

    # Not the same searches in the same order: the same searches, each once.
    assert sorted(eve.calls) == sorted(usual.calls)
    assert len(set(eve.calls)) == len(eve.calls)


def test_with_no_late_bar_the_clubs_are_searched_once() -> None:
    def _calls(**asked) -> list[tuple]:
        city = _city(_bar(closes=23))
        _run(city, **asked)
        return city.calls

    eve, usual = _calls(), _calls(day=THE_30TH)
    assert [kind for kind, *_ in eve if kind == "night_club"] == ["night_club"]
    assert sorted(c for c in eve if c[0] != "night_club") == sorted(usual)

    # A date has no club to look for, so it costs what it did.
    for_two = {"occasion": Occasion.date, "stops": 3}
    assert sorted(_calls(**for_two)) == sorted(_calls(**for_two, day=THE_30TH))


def test_a_bar_whose_hours_would_cost_a_lookup_is_not_looked_up_for_it() -> None:
    """The older search brings no hours, and each look-up is paid for: the
    late bars are not hunted through them."""
    class NoHours(CountingCity):
        async def place_hours(self, *, provider_id: str, weekday: int):
            from services.places_provider import PlaceHours

            self.calls.append(("hours", provider_id))
            return PlaceHours("12:00", "23:00", False, (("12:00", "23:00"),))

    bars = [_raw(f"bar{i}", f"Bar {i}", "bar", hours=None) for i in range(5)]
    eve, usual = NoHours({"bar": bars}), NoHours({"bar": bars})
    _run(eve, stops=1)
    _run(usual, stops=1, day=THE_30TH)

    assert ("hours", "bar0") in eve.calls
    assert [call for call in eve.calls if call[0] != "night_club"] == usual.calls


def test_the_only_bar_is_worth_a_ride_that_night() -> None:
    """2.6 km from dinner: any other night it is passed over."""
    far = _bar(lat=0.025)

    assert _names(_run(_city(far), stops=2)) == ["Sea Kitchen", "Low Light"]
    assert "Low Light" not in _names(_run(_city(far), stops=2, day=THE_30TH))


# ── What comes before it ──────────────────────────────────────────────────────

def test_a_spare_stop_goes_in_before_the_bar() -> None:
    """No game and no film: the dessert makes up the number, and any other
    night it comes after the bar."""
    city = {"bowling_alley": []}

    assert _names(_run(_city(**city))) == ["Sea Kitchen", "Counter Coffee", "Low Light"]
    assert _names(_run(_city(**city), day=THE_30TH)) == ["Sea Kitchen", "Low Light", "Counter Coffee"]


def test_with_no_bar_at_all_the_dessert_is_the_first_spare() -> None:
    quest = _run(_city(bar=[], night_club=[]), occasion=Occasion.date, stops=2)

    assert _names(quest) == ["Sea Kitchen", "Counter Coffee"]
    assert _ends(quest) == time(21, 41)


def test_no_film_runs_into_midnight(monkeypatch) -> None:
    # Even with the plain rules off, which have their own limit for films.
    monkeypatch.setattr(get_settings(), "plan_near_and_early", False)
    films = {"bowling_alley": [], "movie_theater": [SCREENS]}

    assert _names(_run(_city(**films))) == ["Sea Kitchen", "Counter Coffee", "Low Light"]
    assert "Regal Screens" in _names(_run(_city(**films), day=THE_30TH))
    # From 18:30 a film is over by ten, and the bar comes after it.
    early = _run(_city(**films), start="18:30")
    assert _names(early) == ["Sea Kitchen", "Regal Screens", "Low Light"]
    assert _ends(early) == time(0, 15)
