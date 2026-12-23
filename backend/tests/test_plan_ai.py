"""The trial of a text model in the plan builder (plan_ai.py).

It names what an area is known for, and it reads the finished plan. Neither
may put a place in a plan that Google did not return and the rules did not
pass, and with the settings off, the model silent or its answer unreadable,
the plan is the one the rules made. The model here is a pretend one: what the
real one says is judged on the live site, not in these tests.
"""

import asyncio
import json
import re
from dataclasses import replace
from datetime import date, timedelta

import pytest

import plan_ai
from config import get_settings
from models import CostEstimate, Occasion, QuestGenerationRequest
from quest_generator import _same_place, assemble_quest
from services.google_places import _new_periods_to_legacy
from services.nearby_places_service import NearbyPlacesService
from services.place_blurbs_service import ModelReply, TextModel
from services.place_utils import haversine_meters
from services.places_provider import RawPlace, ResolvedLocation

_TODAY = date.today()
SATURDAY = _TODAY + timedelta(days=(5 - _TODAY.weekday()) % 7)

# Degrees of latitude from the searched spot (0, 0).
WALK = 0.002      # 220 m
IN_AREA = 0.018   # 2 km
FAR = 0.072       # 8 km

ALL_DAY = [
    {"open": {"day": d, "hour": 9, "minute": 0}, "close": {"day": (d + 1) % 7, "hour": 2, "minute": 0}}
    for d in range(7)
]


def _raw(pid, name, primary, *, lat=WALK, hours=ALL_DAY, rating=4.5, reviews=900, tags=(), types=None):
    return RawPlace(
        pid, name, "Road", lat, 0.0, rating,
        list(types) if types is not None else [primary, *tags], reviews,
        primary_type=primary,
        opening_periods=None if hours is None else tuple(_new_periods_to_legacy(hours)),
        utc_offset_minutes=330,
    )


class City:
    """Google: places by type for a search, and by name for a lookup."""

    def __init__(self, pools, by_name=None) -> None:
        self.pools = pools
        self.by_name = by_name or {}
        self.lookups: list[str] = []

    async def geocode(self, query: str) -> ResolvedLocation:
        return ResolvedLocation(name=query, lat=0.0, lng=0.0)

    async def nearby_by_type(self, *, lat, lng, radius_meters, place_type, target_count=None):
        return [
            p for p in self.pools.get(place_type, [])
            if haversine_meters(lat, lng, p.lat, p.lng) <= radius_meters
        ]

    async def search_by_text(self, *, text, lat, lng, included_type=None, bias_radius_m=None):
        # "beach" is the planner's own search, and a dinner has one too.
        if text == "beach" or included_type is not None:
            return []
        self.lookups.append(text)
        return list(self.by_name.get(text, []))

    async def place_hours(self, *, provider_id: str, weekday: int):
        raise AssertionError("hours come with the search")


class Model:
    """The text model. `known` is its answer to "what is this area known for";
    `swap`, `drop` and `why` are what its review says, by place name."""

    def __init__(self, known=None, *, swap=None, drop=(), why=None, raw=None, problem=None):
        # `drop`: names, or a name and the reason it gives for each.
        self.drop = dict(drop) if isinstance(drop, dict) else dict.fromkeys(drop, "not for here")
        self.known, self.swap = known, swap or {}
        self.why, self.raw, self.problem = why or {}, raw, problem
        self.prompts: list[str] = []

    @property
    def asked(self) -> list[str]:
        return ["review" if '"stops"' in p else "known_for" for p in self.prompts]

    async def __call__(self, model, prompt, max_tokens, timeout) -> ModelReply:
        self.prompts.append(prompt)
        if self.problem:
            return ModelReply(problem=self.problem)
        if self.raw is not None:
            return ModelReply(text=self.raw)
        if '"stops"' not in prompt:
            return ModelReply(text=json.dumps({"places": self.known or []}))
        # Each stop by its name, and under each stop its alternatives by name.
        stops: dict[str, str] = {}
        listed: dict[tuple[str, str], str] = {}
        for line in prompt.splitlines():
            found = re.match(r"\s*(\d+)([a-h]?)\. (?:\[\w+\] )?(.+?) \|", line)
            if not found:
                continue
            stop, letter, name = found.groups()
            if letter:
                listed[(stop, name)] = stop + letter
            else:
                stops.setdefault(name, stop)
        verdicts = []
        for name, number in stops.items():
            if name in self.drop:
                verdicts.append({"stop": int(number), "action": "drop", "reason": self.drop[name]})
            elif name in self.swap:
                verdicts.append({
                    "stop": int(number), "action": "swap", "reason": "a better one is listed",
                    "with": listed.get((number, self.swap[name]), self.swap[name]),
                })
            else:
                verdicts.append({
                    "stop": int(number), "action": "keep", "why": self.why.get(name, ""),
                })
        return ModelReply(text="Here you go:\n```json\n" + json.dumps({"stops": verdicts}) + "\n```")


@pytest.fixture(autouse=True)
def trial(monkeypatch):
    """Both questions switched on, a model configured, nothing remembered."""
    async def _narrative(**kwargs) -> str:
        return "A test quest."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", _narrative)
    monkeypatch.setattr(get_settings(), "plan_ai_known_for", True)
    monkeypatch.setattr(get_settings(), "plan_ai_review", True)
    monkeypatch.setattr(plan_ai, "configured_text_model", lambda: TextModel("https://x", "m", "k"))
    plan_ai._known_for_cache.clear()


def _use(monkeypatch, model: Model) -> Model:
    monkeypatch.setattr(plan_ai, "ask_model", model)
    return model


def _run(city, *, stops=2, start="17:30", location="Madhapur, Hyderabad", occasion=Occasion.date):
    req = QuestGenerationRequest(
        location=location, occasion=occasion, cost_estimate=CostEstimate.mid,
        people=2, stop_count=stops, start_date=SATURDAY, start_time=start,
    )
    return asyncio.run(assemble_quest(req, NearbyPlacesService(city)))


def _names(quest) -> list[str]:
    return [s.place.name for s in quest.stops]


GARDEN = _raw("garden", "Pocket Garden", "park", reviews=800, rating=4.1)
DINNER_PLACE = _raw("dinner", "Sea Kitchen", "indian_restaurant", tags=("restaurant",))
LAKE = _raw(
    "lake", "Durgam Cheruvu", "lake", lat=IN_AREA, hours=[], rating=4.5, reviews=4_893,
    types=("lake", "natural_feature", "establishment"),
)


def _madhapur(by_name=None) -> City:
    return City({"park": [GARDEN], "restaurant": [DINNER_PLACE]}, by_name)


# ── What the area is known for ────────────────────────────────────────────────

def test_the_walk_is_at_the_lake_the_area_is_known_for(monkeypatch) -> None:
    """Durgam Cheruvu is a `lake`, which no search by type returns."""
    model = _use(monkeypatch, Model(["Durgam Cheruvu Lake"]))
    city = _madhapur({"Durgam Cheruvu Lake": [LAKE]})

    quest = _run(city)

    assert _names(quest) == ["Durgam Cheruvu", "Sea Kitchen"]
    assert city.lookups == ["Durgam Cheruvu Lake"]
    assert quest.ai_notes[0] == "Known for: Durgam Cheruvu Lake. Confirmed as Durgam Cheruvu."
    assert "Madhapur" in model.prompts[0] and "a date" in model.prompts[0]


def test_a_name_google_cannot_find_is_not_used(monkeypatch) -> None:
    _use(monkeypatch, Model(["Sarafa Bazaar"]))

    quest = _run(_madhapur())

    assert _names(quest) == ["Pocket Garden", "Sea Kitchen"]
    assert quest.ai_notes == ["Known for: Sarafa Bazaar. Not confirmed on Google so not used."]


def test_an_answer_that_is_some_other_place_is_not_used(monkeypatch) -> None:
    """Text Search always answers with something."""
    _use(monkeypatch, Model(["Hauz Khas Lake"]))
    social = _raw("bar", "Hauz Khas Social", "park", reviews=20_000)

    quest = _run(_madhapur({"Hauz Khas Lake": [social]}), location="Hauz Khas Village, New Delhi")

    assert _names(quest)[0] == "Pocket Garden"


@pytest.mark.parametrize(
    ("asked", "found", "area", "same"),
    [
        ("Durgam Cheruvu Lake", "Durgam Cheruvu", "Madhapur, Hyderabad", True),
        ("Bandra Bandstand", "Bandstand Promenade", "Bandra West, Mumbai", True),
        ("Carter Road Promenade", "Carter Promenade", "Bandra West, Mumbai", True),
        ("Juhu Beach", "Juhu Beach", "Juhu, Mumbai", True),
        ("Marine Drive", "Marine Drive", "Marine Drive, Mumbai", True),
        ("Bandra Bandstand", "Bandra Fort", "Bandra West, Mumbai", False),
        ("Hauz Khas Lake", "Hauz Khas Social", "Hauz Khas Village, New Delhi", False),
        ("Juhu Beach", "Juhu Garden", "Juhu, Mumbai", False),
        ("Flurys", "Peter Cat", "Park Street, Kolkata", False),
    ],
)
def test_whether_an_answer_is_the_place_that_was_named(asked, found, area, same) -> None:
    assert _same_place(asked, found, area) is same


@pytest.mark.parametrize(
    "spot",
    [
        # Eight kilometres away.
        _raw("far", "Durgam Cheruvu", "lake", lat=FAR, hours=[], reviews=4_893),
        # A road Google has no rating for, as Bandstand in Bandra is.
        _raw("road", "Durgam Cheruvu Promenade", None, lat=IN_AREA, hours=[], rating=None,
             reviews=None, types=("route",)),
        # Filed as a temple too, as Assi Ghat is.
        _raw("ghat", "Durgam Cheruvu Ghat", "tourist_attraction", lat=IN_AREA, reviews=78_000,
             types=("tourist_attraction", "hindu_temple", "place_of_worship")),
    ],
)
def test_a_spot_that_is_far_unrated_or_a_place_of_worship_is_not_used(monkeypatch, spot) -> None:
    _use(monkeypatch, Model(["Durgam Cheruvu"]))

    quest = _run(_madhapur({"Durgam Cheruvu": [spot]}))

    assert _names(quest) == ["Pocket Garden", "Sea Kitchen"]


def test_a_promenade_with_a_rating_is_a_walk_with_no_gate(monkeypatch) -> None:
    """Marine Drive is a `route` on Google, with 14,000 reviews."""
    _use(monkeypatch, Model(["Marine Drive"]))
    drive = _raw("drive", "Marine Drive", None, lat=WALK * 2, hours=[], rating=4.6,
                 reviews=14_001, types=("route",))

    quest = _run(_madhapur({"Marine Drive": [drive]}), location="Marine Drive, Mumbai")

    assert _names(quest) == ["Marine Drive", "Sea Kitchen"]
    assert quest.stops[0].place.primary_type == "scenic_spot"


def test_an_institution_the_model_names_is_the_dinner(monkeypatch) -> None:
    _use(monkeypatch, Model(["Peter Cat"]))
    known = _raw("cat", "Peter Cat", "indian_restaurant", tags=("restaurant",), lat=WALK * 3,
                 rating=4.3, reviews=30_000)

    quest = _run(_madhapur({"Peter Cat": [known]}), location="Park Street, Kolkata")

    assert _names(quest) == ["Pocket Garden", "Peter Cat"]


def test_three_names_at_most_are_looked_up(monkeypatch) -> None:
    _use(monkeypatch, Model(["One Place", "Two Place", "Three Place", "Four Place"]))
    city = _madhapur()

    _run(city)

    assert city.lookups == ["One Place", "Two Place", "Three Place"]


def test_the_answer_for_an_area_is_kept_for_the_day(monkeypatch) -> None:
    model = _use(monkeypatch, Model(["Durgam Cheruvu Lake"]))
    monkeypatch.setattr(get_settings(), "plan_ai_review", False)

    _run(_madhapur({"Durgam Cheruvu Lake": [LAKE]}))
    _run(_madhapur({"Durgam Cheruvu Lake": [LAKE]}))

    assert model.asked == ["known_for"]


def test_a_position_is_never_sent_to_the_model(monkeypatch) -> None:
    model = _use(monkeypatch, Model(["Durgam Cheruvu Lake"]))
    city = _madhapur({"Durgam Cheruvu Lake": [LAKE]})

    # The searched spot in these tests is (0, 0).
    quest = _run(city, location="0.0000,0.0000")

    assert model.prompts == [] and city.lookups == []
    assert _names(quest) == ["Pocket Garden", "Sea Kitchen"]


@pytest.mark.parametrize(
    "model",
    [
        Model(problem="timeout"),
        Model(raw="I would go to the lake, it is lovely at sunset."),
        Model(raw='{"places": "Durgam Cheruvu"}'),
        Model(raw='{"places": [{"name": "Durgam Cheruvu"}, 7, null]}'),
    ],
)
def test_a_slow_or_unreadable_answer_changes_nothing(monkeypatch, model) -> None:
    _use(monkeypatch, model)
    city = _madhapur({"Durgam Cheruvu": [LAKE]})

    quest = _run(city)

    assert _names(quest) == ["Pocket Garden", "Sea Kitchen"]
    assert city.lookups == []


def test_switched_off_nothing_is_asked_and_nothing_looked_up(monkeypatch) -> None:
    model = _use(monkeypatch, Model(["Durgam Cheruvu Lake"], drop={"Pocket Garden"}))
    monkeypatch.setattr(get_settings(), "plan_ai_known_for", False)
    monkeypatch.setattr(get_settings(), "plan_ai_review", False)
    city = _madhapur({"Durgam Cheruvu Lake": [LAKE]})

    quest = _run(city)

    assert model.prompts == [] and city.lookups == []
    assert _names(quest) == ["Pocket Garden", "Sea Kitchen"]
    assert quest.ai_notes is None
    assert "ai_notes" not in quest.model_dump()


def test_with_no_model_configured_nothing_is_asked(monkeypatch) -> None:
    model = _use(monkeypatch, Model(["Durgam Cheruvu Lake"]))
    monkeypatch.setattr(plan_ai, "configured_text_model", lambda: None)
    city = _madhapur({"Durgam Cheruvu Lake": [LAKE]})

    assert _names(_run(city)) == ["Pocket Garden", "Sea Kitchen"]
    assert model.prompts == [] and city.lookups == []


# ── The review ────────────────────────────────────────────────────────────────

FIRST_CAFE = _raw("cafe-1", "Counter Coffee", "cafe", rating=4.6, reviews=5_000)
# Each a few doors further up the same road: 55 m and 110 m on.
OTHER_CAFE = _raw("cafe-2", "Corner Roasters", "cafe", rating=4.4, reviews=600, lat=WALK * 1.25)
THIRD_CAFE = _raw("cafe-3", "Third Cup", "cafe", rating=4.2, reviews=300, lat=WALK * 1.5)


def _evening() -> City:
    """A date at 17:30 with three stops: a walk, a coffee, dinner."""
    return City({
        "park": [GARDEN],
        "cafe": [FIRST_CAFE, OTHER_CAFE, THIRD_CAFE],
        "restaurant": [DINNER_PLACE],
    })


@pytest.fixture
def review_only(monkeypatch):
    monkeypatch.setattr(get_settings(), "plan_ai_known_for", False)


def test_a_plan_the_review_keeps_is_the_plan(monkeypatch, review_only) -> None:
    model = _use(monkeypatch, Model(why={"Counter Coffee": "Roasts its own beans, in the back"}))

    quest = _run(_evening(), stops=3)

    assert _names(quest) == ["Pocket Garden", "Counter Coffee", "Sea Kitchen"]
    assert model.asked == ["review"]
    # What it says about a place cannot be checked, so a visitor is not told
    # it: it is kept for whoever judges the trial.
    assert "Roasts" not in quest.stops[1].why_this_place
    assert quest.ai_notes == ["Review: kept Counter Coffee. Its line: Roasts its own beans in the back."]


def test_the_review_sees_each_stop_and_what_else_it_could_be(monkeypatch, review_only) -> None:
    model = _use(monkeypatch, Model())

    _run(_evening(), stops=3)

    prompt = model.prompts[0]
    assert "1. [walk] Pocket Garden | park | 4.1 stars (800 reviews), 17:30-" in prompt
    assert "2. [coffee] Counter Coffee | cafe | 4.6 stars (5000 reviews)" in prompt
    assert "   2a. Corner Roasters | cafe | 4.4 stars (600 reviews)" in prompt
    assert "on a Saturday" in prompt and "mid budget" in prompt
    # Nothing of Google's but names and numbers, and nothing of ours.
    assert "cafe-1" not in prompt and "moody" not in prompt.casefold()


def test_a_stop_is_swapped_for_the_place_the_review_names(monkeypatch, review_only) -> None:
    _use(monkeypatch, Model(swap={"Counter Coffee": "Third Cup"}))

    quest = _run(_evening(), stops=3)

    assert _names(quest) == ["Pocket Garden", "Third Cup", "Sea Kitchen"]
    assert quest.ai_notes == [
        "Review: swapped Counter Coffee for Third Cup (a better one is listed).",
    ]
    # The plan was put together again by the rules: the times still join up.
    for before, after in zip(quest.stops, quest.stops[1:]):
        assert before.time_block_end <= after.time_block_start


def test_a_swap_for_a_place_that_was_not_listed_takes_the_next_best(monkeypatch, review_only) -> None:
    """The model cannot add a place: "2z", or a name of its own, is no place."""
    _use(monkeypatch, Model(swap={"Counter Coffee": "Blue Tokai Madhapur"}))

    quest = _run(_evening(), stops=3)

    assert _names(quest) == ["Pocket Garden", "Corner Roasters", "Sea Kitchen"]
    assert "Blue Tokai Madhapur" not in " ".join(quest.ai_notes)


def test_the_meal_is_never_dropped(monkeypatch, review_only) -> None:
    _use(monkeypatch, Model(drop={"Sea Kitchen"}))

    quest = _run(_evening(), stops=3)

    assert _names(quest) == ["Pocket Garden", "Counter Coffee", "Sea Kitchen"]


# ── What the review may change (after the first trial: it fixed six plans of
#    thirty and broke six, by spreading plans out and leaving stops out) ───────

A_RIDE = 0.016   # 1.8 km from the searched spot, 1.55 km from the stops at WALK


def test_only_places_as_near_and_as_well_rated_are_offered(monkeypatch, review_only) -> None:
    """It picks among the alternatives by what it knows of them, and the
    better-known cafe a ride away is not a better stop."""
    model = _use(monkeypatch, Model())
    city = _evening()
    city.pools["cafe"] += [
        _raw("cafe-far", "Famous Beans", "cafe", rating=4.7, reviews=9_000, lat=A_RIDE),
        _raw("cafe-poor", "Lukewarm", "cafe", rating=4.0, reviews=2_000, lat=WALK * 1.1),
    ]

    _run(city, stops=3)

    prompt = model.prompts[0]
    assert "Corner Roasters" in prompt and "Third Cup" in prompt
    assert "Famous Beans" not in prompt and "Lukewarm" not in prompt


def test_a_swap_that_turns_a_walk_into_a_ride_is_undone(monkeypatch, review_only) -> None:
    """It asks for another cafe and names none that was listed. The next one
    by the rules is a ride away, so the cafe by the garden stays."""
    _use(monkeypatch, Model(swap={"Counter Coffee": "somewhere better"}))
    city = _evening()
    city.pools["cafe"] = [FIRST_CAFE, _raw("cafe-far", "Famous Beans", "cafe", rating=4.7, reviews=9_000, lat=A_RIDE)]

    quest = _run(city, stops=3)

    assert _names(quest) == ["Pocket Garden", "Counter Coffee", "Sea Kitchen"]
    assert quest.ai_notes[-1] == (
        "Review: its change to Counter Coffee put Famous Beans further from the rest "
        "so Counter Coffee was kept."
    )


def test_a_swap_that_ends_at_a_much_lower_rated_place_is_undone(monkeypatch, review_only) -> None:
    _use(monkeypatch, Model(swap={"Counter Coffee": "somewhere better"}))
    city = _evening()
    city.pools["cafe"] = [FIRST_CAFE, _raw("cafe-poor", "Lukewarm", "cafe", rating=4.0, reviews=2_000, lat=WALK * 1.1)]

    quest = _run(city, stops=3)

    assert _names(quest) == ["Pocket Garden", "Counter Coffee", "Sea Kitchen"]
    assert "the lower rated Lukewarm" in quest.ai_notes[-1]


def test_a_swap_with_nothing_to_swap_to_is_undone(monkeypatch, review_only) -> None:
    """One park in the area. Another is asked for: the park stays, and so
    does the rest of what the review changed."""
    _use(monkeypatch, Model(swap={"Pocket Garden": "a nicer park", "Counter Coffee": "Third Cup"}))

    quest = _run(_evening(), stops=3)

    assert _names(quest) == ["Pocket Garden", "Third Cup", "Sea Kitchen"]
    assert quest.ai_notes[-1] == (
        "Review: its change to Pocket Garden left the stop with no place so Pocket Garden was kept."
    )


def test_changes_that_spread_the_whole_plan_out_are_not_made(monkeypatch, review_only) -> None:
    """Two swaps, each a short walk further and allowed by itself. Together
    they add 700 m to an evening that was all in one street."""
    lower = _raw("park-2", "Lower Green", "park", rating=4.0, reviews=150, lat=WALK - 0.00315)
    upper = _raw("cafe-up", "Upper Scoop", "cafe", rating=4.4, reviews=650, lat=WALK + 0.00315)
    city = City({
        "park": [GARDEN, lower],
        "cafe": [FIRST_CAFE, OTHER_CAFE, upper],
        "restaurant": [DINNER_PLACE],
    })
    _use(monkeypatch, Model(swap={"Pocket Garden": "Lower Green", "Corner Roasters": "Upper Scoop"}))

    quest = _run(city, stops=4)

    assert _names(quest) == ["Pocket Garden", "Counter Coffee", "Sea Kitchen", "Corner Roasters"]
    assert quest.ai_notes[-1] == "Review: its changes spread the plan out so the first plan was kept."

    # Either swap alone is made.
    _use(monkeypatch, Model(swap={"Corner Roasters": "Upper Scoop"}))
    assert _names(_run(city, stops=4))[-1] == "Upper Scoop"


def test_a_stop_it_would_leave_out_for_a_reason_gets_another_place(monkeypatch, review_only) -> None:
    """A coffee before dinner is not left out: dinner would move up to take
    its place, before its hour. The stop is right and the place is wrong."""
    _use(monkeypatch, Model(drop={"Counter Coffee": "a chain"}))

    quest = _run(_evening(), stops=3)

    assert _names(quest) == ["Pocket Garden", "Corner Roasters", "Sea Kitchen"]
    assert quest.ai_notes == [
        "Review: would leave out Counter Coffee (a chain). This stop may not be left out "
        "so it gets the next best place instead.",
    ]
    assert quest.stops[2].time_block_start.hour == 19


def test_a_stop_it_would_leave_out_without_saying_why_stays(monkeypatch, review_only) -> None:
    _use(monkeypatch, Model(drop={"Counter Coffee": ""}))

    quest = _run(_evening(), stops=3)

    assert _names(quest) == ["Pocket Garden", "Counter Coffee", "Sea Kitchen"]
    assert quest.ai_notes == ["Review: would leave out Counter Coffee. Kept."]


CINEMA = _raw("cinema", "Regal Screens", "movie_theater", reviews=4_000)
BAR = _raw("bar", "Low Light", "bar", reviews=2_000)


def _night_out(*, far_bowling: bool = False) -> City:
    """Friends: dinner, then a film or a game, then a drink."""
    bowling = _raw("bowl", "Pin Lane", "bowling_alley", reviews=1_500, lat=0.025)
    return City({
        "restaurant": [DINNER_PLACE],
        "movie_theater": [] if far_bowling else [CINEMA],
        "bowling_alley": [bowling] if far_bowling else [],
        "bar": [BAR],
    })


def test_a_film_that_ends_after_eleven_may_be_left_out(monkeypatch, review_only) -> None:
    _use(monkeypatch, Model(drop={"Regal Screens": "ends after midnight"}))

    quest = _run(_night_out(), stops=3, start="20:30", occasion=Occasion.friends)

    assert _names(quest) == ["Sea Kitchen", "Low Light"]
    assert quest.ai_notes == ["Review: left out Regal Screens (ends after midnight)."]


def test_an_afternoon_film_is_not_left_out(monkeypatch, review_only) -> None:
    _use(monkeypatch, Model(drop={"Regal Screens": ""}))

    quest = _run(_night_out(), stops=3, start="13:00", occasion=Occasion.friends)

    assert _names(quest) == ["Sea Kitchen", "Regal Screens", "Low Light"]


def test_a_stop_a_long_ride_away_may_be_left_out(monkeypatch, review_only) -> None:
    _use(monkeypatch, Model(drop={"Pin Lane": "a long ride for a game"}))

    quest = _run(_night_out(far_bowling=True), stops=3, start="19:00", occasion=Occasion.friends)

    assert _names(quest) == ["Sea Kitchen", "Low Light"]


def test_the_stops_after_a_long_ride_that_was_left_out_come_back_near(monkeypatch, review_only) -> None:
    """Second trial, Hauz Khas Village: the bowling 2.9 km away was left out,
    and the bar that had been picked beside it stayed 2.9 km away."""
    city = _night_out(far_bowling=True)
    city.pools["bar"] = [BAR, _raw("bar-far", "Lane End Tap", "bar", reviews=2_500, lat=0.0255)]

    _use(monkeypatch, Model())
    first = _run(city, stops=3, start="19:00", occasion=Occasion.friends)
    assert _names(first) == ["Sea Kitchen", "Pin Lane", "Lane End Tap"]

    _use(monkeypatch, Model(drop={"Pin Lane": "a long ride for a game"}))
    quest = _run(city, stops=3, start="19:00", occasion=Occasion.friends)

    assert _names(quest) == ["Sea Kitchen", "Low Light"]
    assert quest.ai_notes == [
        "Review: left out Pin Lane (a long ride for a game). Nothing nearer could take its place.",
    ]


def test_a_stop_that_is_a_long_ride_gets_a_nearer_place_when_there_is_one(monkeypatch, review_only) -> None:
    """Second trial: three plans of thirty came back a stop short, because a
    stop a ride away was only ever left out."""
    city = _night_out(far_bowling=True)
    city.pools["movie_theater"] = [CINEMA]

    _use(monkeypatch, Model())
    first = _run(city, stops=3, start="19:00", occasion=Occasion.friends)
    assert _names(first) == ["Sea Kitchen", "Pin Lane", "Low Light"]

    _use(monkeypatch, Model(drop={"Pin Lane": "a long ride for a game"}))
    quest = _run(city, stops=3, start="19:00", occasion=Occasion.friends)

    assert _names(quest) == ["Sea Kitchen", "Regal Screens", "Low Light"]
    assert quest.ai_notes == [
        "Review: Pin Lane was a long ride (a long ride for a game). "
        "Regal Screens is nearer and took its place.",
    ]


def test_the_spare_stop_makes_up_for_one_with_nothing_nearer(monkeypatch, review_only) -> None:
    """Three stops were asked for. With no game nearer, the evening is
    dinner, the coffee a longer evening would have had, and a drink."""
    city = _night_out(far_bowling=True)
    city.pools["cafe"] = [FIRST_CAFE]
    _use(monkeypatch, Model(drop={"Pin Lane": "a long ride for a game"}))

    quest = _run(city, stops=3, start="19:00", occasion=Occasion.friends)

    assert _names(quest) == ["Sea Kitchen", "Counter Coffee", "Low Light"]

    # The same when the next game by the rules is a long ride too.
    city.pools["bowling_alley"].append(
        _raw("bowl-2", "Other Lane", "bowling_alley", reviews=1_200, rating=4.4, lat=-0.022)
    )
    quest = _run(city, stops=3, start="19:00", occasion=Occasion.friends)

    assert _names(quest) == ["Sea Kitchen", "Counter Coffee", "Low Light"]
    assert quest.ai_notes == [
        "Review: left out Pin Lane (a long ride for a game). Nothing nearer could take its place.",
    ]


def test_the_review_is_told_what_it_may_do(monkeypatch, review_only) -> None:
    model = _use(monkeypatch, Model())

    _run(_evening(), stops=3)

    prompt = model.prompts[0]
    assert "only for a film that would end after 23:00" in prompt
    assert "never for one that is further away" in prompt
    assert "the same place twice" in prompt
    assert "Each distance is from the stop before it" in prompt


def test_the_lake_the_area_is_known_for_is_not_the_reviews_to_change(monkeypatch) -> None:
    """In the first trial it took Miramar Beach out of a Panjim sunset."""
    model = _use(monkeypatch, Model(["Durgam Cheruvu Lake"], drop={"Durgam Cheruvu": "a long ride"}))
    city = _evening()
    city.by_name = {"Durgam Cheruvu Lake": [LAKE]}

    quest = _run(city, stops=3)

    assert _names(quest)[0] == "Durgam Cheruvu"
    assert "1. [walk] Durgam Cheruvu | lake | 4.5 stars (4893 reviews), 17:30-" in model.prompts[1]
    assert model.prompts[1].split("1. [walk] Durgam Cheruvu")[1].splitlines()[0].endswith("| known for")
    assert quest.ai_notes[-1] == (
        "Review: would drop Durgam Cheruvu (a long ride). Kept: it is what the area is known for."
    )


def test_a_beach_is_not_the_reviews_to_change(monkeypatch, review_only) -> None:
    beach = _raw("beach", "Long Sands", "beach", hours=[], reviews=9_000, types=("beach", "natural_feature"))
    city = _evening()
    city.pools["park"] = [beach, GARDEN]
    _use(monkeypatch, Model(swap={"Long Sands": "Pocket Garden"}))

    quest = _run(city, stops=3)

    assert _names(quest)[0] == "Long Sands"
    assert "Kept: it is what the area is known for." in quest.ai_notes[-1]


def test_a_named_lake_does_not_take_the_beachs_place(monkeypatch) -> None:
    """Second trial, Panjim: the walk went from Miramar Beach to a riverfront
    the model named. Where the rules find a beach, the beach is the walk."""
    monkeypatch.setattr(get_settings(), "plan_ai_review", False)
    beach = _raw("beach", "Long Sands", "beach", hours=[], reviews=9_000, types=("beach", "natural_feature"))
    city = _evening()
    city.pools["park"] = [beach, GARDEN]
    city.by_name = {"Durgam Cheruvu Lake": [LAKE]}
    _use(monkeypatch, Model(["Durgam Cheruvu Lake"]))

    quest = _run(city, stops=3)

    assert _names(quest)[0] == "Long Sands"
    assert quest.ai_notes[-1] == "Known for: Durgam Cheruvu is not the walk. The beach is."

    # Where it names the beach as well, it weighed the beach: both stay in
    # the running and the rules choose between them (Marine Drive and the
    # Chowpatty at its end).
    plan_ai._known_for_cache.clear()
    city.by_name["Long Sands"] = [beach]
    _use(monkeypatch, Model(["Durgam Cheruvu Lake", "Long Sands"]))

    quest = _run(city, stops=3)

    assert not any("is not the walk" in note for note in quest.ai_notes)


def test_a_spot_inside_the_famous_garden_is_not_the_next_stop(monkeypatch) -> None:
    """Second trial, Khan Market: Lodhi Garden, then Bara Gumbad, which is 74 m
    into Lodhi Garden. The same place twice."""
    monkeypatch.setattr(get_settings(), "plan_ai_review", False)
    famous = _raw("big", "Big Garden", "park", lat=0.010, rating=4.6, reviews=59_000)
    inside = _raw("rose", "Rose Corner", "park", lat=0.0107, rating=4.7, reviews=2_000)
    city = City(
        {"cafe": [FIRST_CAFE], "park": [GARDEN, inside], "book_store": [BOOKS]},
        {"Big Garden": [famous]},
    )
    _use(monkeypatch, Model(["Big Garden"]))

    quest = _run(city, stops=3, start="16:30", occasion=Occasion.solo)

    assert _names(quest)[:2] == ["Big Garden", "Pocket Garden"]


def test_the_model_is_told_what_suits_the_outing(monkeypatch) -> None:
    """Second trial: asked what the area is known for, it named a tiffin room
    and a canteen for a date's dinner."""
    monkeypatch.setattr(get_settings(), "plan_ai_review", False)
    model = _use(monkeypatch, Model([]))

    _run(_evening(), stops=3)
    assert "not a canteen, a tiffin room" in model.prompts[0]

    _run(_evening(), stops=3, start="11:00", occasion=Occasion.family)
    assert "children are welcome" in model.prompts[1]
    assert "tiffin" not in model.prompts[1]


def test_a_famous_restaurant_a_ride_back_from_the_stop_before_is_not_the_dinner(monkeypatch) -> None:
    """Peter Cat, 2.9 km back from the bowling. A famous lake may be a ride
    away; a famous dinner is not worth one when dinner is next door."""
    famous = _raw("famous", "Old Favourite", "indian_restaurant", lat=A_RIDE, reviews=20_000, tags=("restaurant",))
    _use(monkeypatch, Model(["Old Favourite"]))
    city = _evening()
    city.by_name = {"Old Favourite": [famous]}

    assert _names(_run(city, stops=3)) == ["Pocket Garden", "Counter Coffee", "Sea Kitchen"]

    # As the first stop of the evening it is the dinner: nothing comes before it.
    plan_ai._known_for_cache.clear()
    assert _names(_run(city, stops=1, start="19:00")) == ["Old Favourite"]


def test_a_famous_restaurant_that_spreads_the_plan_out_is_left_to_the_rules(monkeypatch) -> None:
    """Jubilee Hills, third run: dinner and a bakery next door became a famous
    bistro and a ride of 1.5 km to the same bakery. Nothing comes before a
    first stop to hold it near, so the whole plan is measured against the one
    the rules made."""
    sweets = _raw("sweets", "Sugar Lane", "bakery", reviews=2_000)
    famous = _raw("famous", "Old Favourite", "indian_restaurant", lat=0.012, reviews=20_000,
                  tags=("restaurant",))
    _use(monkeypatch, Model(["Old Favourite"]))
    city = City({"restaurant": [DINNER_PLACE], "bakery": [sweets]}, {"Old Favourite": [famous]})

    quest = _run(city, start="19:00")

    assert _names(quest) == ["Sea Kitchen", "Sugar Lane"]
    assert "Known for: Old Favourite would spread the plan out so it is not used." in quest.ai_notes

    # Round the corner from the bakery it is the dinner: the plan is as near.
    plan_ai._known_for_cache.clear()
    city.by_name = {"Old Favourite": [replace(famous, lat=WALK * 3)]}
    assert _names(_run(city, start="19:00")) == ["Old Favourite", "Sugar Lane"]


def test_putting_the_plan_together_again_costs_no_search(monkeypatch) -> None:
    """The plan is made by the rules while the model is asked what the area
    is known for, made again with its answer, and again after the review.
    Google is asked once for each thing: one lookup of the name is all the
    trial adds."""
    searches: list[str] = []

    class Counted(City):
        async def nearby_by_type(self, **asked):
            searches.append(asked["place_type"])
            return await super().nearby_by_type(**asked)

        async def search_by_text(self, **asked):
            searches.append(asked["text"])
            return await super().search_by_text(**asked)

    def _city() -> City:
        return Counted(_evening().pools, {"Durgam Cheruvu Lake": [LAKE]})

    monkeypatch.setattr(get_settings(), "plan_ai_known_for", False)
    monkeypatch.setattr(get_settings(), "plan_ai_review", False)
    plain = _names(_run(_city(), stops=3))
    by_the_rules = sorted(searches)

    searches.clear()
    monkeypatch.setattr(get_settings(), "plan_ai_known_for", True)
    monkeypatch.setattr(get_settings(), "plan_ai_review", True)
    _use(monkeypatch, Model(["Durgam Cheruvu Lake"], swap={"Counter Coffee": "somewhere better"}))
    quest = _run(_city(), stops=3)

    assert plain == ["Pocket Garden", "Counter Coffee", "Sea Kitchen"]
    assert _names(quest) == ["Durgam Cheruvu", "Corner Roasters", "Sea Kitchen"]
    assert sorted(searches) == sorted([*by_the_rules, "Durgam Cheruvu Lake"])


def test_the_intro_is_written_for_the_plan_as_it_ends_up(monkeypatch, review_only) -> None:
    """It is written while the plan is read, to save the wait, and written
    again when the review changed the plan."""
    written: list[list[str]] = []

    async def _narrative(**kwargs) -> str:
        await asyncio.sleep(0)
        written.append([stop["name"] for stop in kwargs["stop_summaries"]])
        return " then ".join(written[-1])

    monkeypatch.setattr("quest_generator.generate_quest_narrative", _narrative)

    _use(monkeypatch, Model())
    quest = _run(_evening(), stops=3)
    assert written == [["Pocket Garden", "Counter Coffee", "Sea Kitchen"]]
    assert quest.narrative == "Pocket Garden then Counter Coffee then Sea Kitchen"

    written.clear()
    _use(monkeypatch, Model(swap={"Counter Coffee": "Third Cup"}))
    quest = _run(_evening(), stops=3)
    assert written[-1] == ["Pocket Garden", "Third Cup", "Sea Kitchen"]
    assert quest.narrative == "Pocket Garden then Third Cup then Sea Kitchen"


@pytest.mark.parametrize(
    "model",
    [
        Model(problem="timeout"),
        Model(raw="Looks good to me!"),
        Model(raw='{"stops": "all fine"}'),
        Model(raw='{"stops": [{"stop": 9, "action": "drop"}, {"stop": "2", "action": "drop"},'
                  ' {"stop": 2, "action": "delete"}, {"stop": true, "action": "drop"}]}'),
    ],
)
def test_a_slow_or_unreadable_review_changes_nothing(monkeypatch, review_only, model) -> None:
    _use(monkeypatch, model)

    quest = _run(_evening(), stops=3)

    assert _names(quest) == ["Pocket Garden", "Counter Coffee", "Sea Kitchen"]
    assert quest.ai_notes is None


def test_a_plan_of_one_stop_is_not_reviewed(monkeypatch, review_only) -> None:
    model = _use(monkeypatch, Model())

    _run(_evening(), stops=1, start="19:00")

    assert model.prompts == []


def test_both_together_ask_the_model_twice(monkeypatch) -> None:
    model = _use(monkeypatch, Model(["Durgam Cheruvu Lake"], swap={"Counter Coffee": "Corner Roasters"}))
    city = _evening()
    city.by_name = {"Durgam Cheruvu Lake": [LAKE]}

    quest = _run(city, stops=3)

    assert model.asked == ["known_for", "review"]
    assert _names(quest)[0] == "Durgam Cheruvu"
    assert "Corner Roasters" in _names(quest) and "Counter Coffee" not in _names(quest)


# ── A named place keeps to the rules of the hour ──────────────────────────────

GATEWAY = _raw(
    "gate", "Gateway Of India", "historical_landmark", lat=WALK * 2,
    rating=4.6, reviews=392_250, tags=("tourist_attraction",),
)
MUSEUM = _raw("museum", "City Museum", "museum", reviews=3_000)
SWEETS = _raw("sweet", "Sugar Room", "dessert_shop", tags=("cafe", "bakery"))
BOOKS = _raw("books", "Second Shelf", "book_store", reviews=700)


def _lunch_date(*, museum: bool) -> City:
    """A date from 12:30: lunch, something sweet, then a sight at about two,
    in the heat of the day (no forecast in a test counts as hot)."""
    return City(
        {
            "restaurant": [DINNER_PLACE],
            "bakery": [SWEETS],
            "museum": [MUSEUM] if museum else [],
        },
        {"Durgam Cheruvu Lake": [LAKE]},
    )


def test_the_lake_is_not_the_stop_in_the_midday_heat(monkeypatch) -> None:
    _use(monkeypatch, Model(["Durgam Cheruvu Lake"]))

    quest = _run(_lunch_date(museum=True), stops=3, start="12:30")

    assert _names(quest) == ["Sea Kitchen", "Sugar Room", "City Museum"]


def test_at_midday_the_lake_is_still_better_than_nothing(monkeypatch) -> None:
    """The heat is a preference, as it is for a park."""
    _use(monkeypatch, Model(["Durgam Cheruvu Lake"]))

    quest = _run(_lunch_date(museum=False), stops=3, start="12:30")

    assert _names(quest) == ["Sea Kitchen", "Sugar Room", "Durgam Cheruvu"]


def test_a_second_famous_spot_is_not_a_stop_after_dark(monkeypatch) -> None:
    """On their own from 18:15: a walk, then somewhere quiet from seven. By
    then the quiet stop looks for a book shop, not for sights or open ground,
    so the famous spot the walk did not use is not used at all."""
    _use(monkeypatch, Model(["Durgam Cheruvu Lake", "Gateway of India"]))
    city = City(
        {"park": [GARDEN], "book_store": [BOOKS], "cafe": [FIRST_CAFE]},
        {"Durgam Cheruvu Lake": [LAKE], "Gateway of India": [GATEWAY]},
    )

    quest = _run(city, stops=3, start="18:15", occasion=Occasion.solo)

    names = _names(quest)
    assert names[0] in ("Durgam Cheruvu", "Gateway Of India")
    assert names[1] == "Second Shelf"
    assert len({"Durgam Cheruvu", "Gateway Of India"} & set(names)) == 1


def test_a_monument_does_not_take_the_place_of_the_bowling(monkeypatch) -> None:
    """Friends from 17:00: a game, then dinner at 19:00. The game stop would
    settle for a sight if it found nothing else, and it is stretched to reach
    dinner: two hours at a monument is not a plan."""
    _use(monkeypatch, Model(["Gateway of India"]))
    city = City(
        {
            "restaurant": [DINNER_PLACE],
            "bar": [_raw("bar", "Tap House", "bar", reviews=2_000)],
            "bowling_alley": [_raw("bowl", "Strike Lanes", "bowling_alley")],
        },
        {"Gateway of India": [GATEWAY]},
    )

    quest = _run(city, stops=3, start="17:00", occasion=Occasion.friends, location="Colaba, Mumbai")

    assert _names(quest) == ["Strike Lanes", "Sea Kitchen", "Tap House"]


def _priced(level: int) -> RawPlace:
    return replace(
        _raw("cat", "Peter Cat", "indian_restaurant", tags=("restaurant",), lat=WALK * 3,
             rating=4.3, reviews=30_000),
        price_level=level,
    )


def test_a_famous_restaurant_far_above_the_budget_is_not_the_dinner(monkeypatch) -> None:
    """A place found by a search is weighed against others on price. One that
    arrives by name is alone, so it has to fit the budget outright."""
    _use(monkeypatch, Model(["Peter Cat"]))

    quest = _run(_madhapur({"Peter Cat": [_priced(4)]}), location="Park Street, Kolkata")

    assert _names(quest) == ["Pocket Garden", "Sea Kitchen"]


def test_a_famous_restaurant_within_the_budget_is_the_dinner(monkeypatch) -> None:
    _use(monkeypatch, Model(["Peter Cat"]))

    quest = _run(_madhapur({"Peter Cat": [_priced(3)]}), location="Park Street, Kolkata")

    assert _names(quest) == ["Pocket Garden", "Peter Cat"]


def test_a_named_place_google_gives_no_kind_for_is_not_used(monkeypatch) -> None:
    """With no main type, every stop would take it: dinner at a market."""
    _use(monkeypatch, Model(["Laad Bazaar"]))
    bazaar = _raw("bazaar", "Laad Bazaar", None, lat=WALK * 2, reviews=30_000,
                  types=("market", "point_of_interest", "establishment"))

    quest = _run(_madhapur({"Laad Bazaar": [bazaar]}))

    assert _names(quest) == ["Pocket Garden", "Sea Kitchen"]


def test_a_fault_in_the_trial_never_costs_anyone_their_plan(monkeypatch) -> None:
    async def _broken(*args, **kwargs):
        raise RuntimeError("anything at all")

    monkeypatch.setattr(plan_ai, "known_for", _broken)
    monkeypatch.setattr(plan_ai, "review", _broken)

    quest = _run(_evening(), stops=3)

    assert _names(quest) == ["Pocket Garden", "Counter Coffee", "Sea Kitchen"]
