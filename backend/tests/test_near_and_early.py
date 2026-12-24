"""Two plain rules, with no model in them (PLAN_NEAR_AND_EARLY).

The trial of a text model reading each plan (HANDOFF item 35) showed that its
real catches were a film that ends after 23:00 and a stop a long ride from
the one before it. Both are things the builder can see for itself, so here
they are made as each stop is filled. Switched off, the plans are as they
were.
"""

import pytest

from config import get_settings
from models import DayPart, Occasion
from quest_generator import PLANS, _near_rule_gives_way, _Slot
from tests.test_plan_ai import (
    BAR,
    CINEMA,
    DINNER_PLACE,
    FIRST_CAFE,
    GARDEN,
    City,
    _names,
    _night_out,
    _raw,
    _run,
)

# Degrees of latitude from the searched spot (0, 0): 2.8 km north and south.
A_LONG_RIDE = 0.025


@pytest.fixture(autouse=True)
def rules_only(monkeypatch):
    """No model anywhere: the settings of the trial are off."""
    async def _narrative(**kwargs) -> str:
        return "A test quest."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", _narrative)
    monkeypatch.setattr(get_settings(), "plan_ai_known_for", False)
    monkeypatch.setattr(get_settings(), "plan_ai_review", False)
    monkeypatch.setattr(get_settings(), "plan_near_and_early", True)


@pytest.fixture
def as_before(monkeypatch):
    monkeypatch.setattr(get_settings(), "plan_near_and_early", False)


def _friends(city, *, stops=3, start="19:00"):
    return _names(_run(city, stops=stops, start=start, occasion=Occasion.friends))


# ── A film that would end after 23:00 ─────────────────────────────────────────

def test_a_film_that_would_end_after_eleven_is_not_a_stop() -> None:
    """Colaba at 20:30: dinner, a film till 00:03, a bar at 00:09."""
    assert _friends(_night_out(), start="20:30") == ["Sea Kitchen", "Low Light"]


def test_switched_off_the_late_film_is_still_there(as_before) -> None:
    assert _friends(_night_out(), start="20:30") == ["Sea Kitchen", "Regal Screens", "Low Light"]


def test_a_game_takes_the_late_films_place() -> None:
    city = _night_out()
    city.pools["bowling_alley"] = [_raw("bowl", "Pin Lane", "bowling_alley", reviews=1_500)]

    assert _friends(city, start="20:30") == ["Sea Kitchen", "Pin Lane", "Low Light"]


def test_with_no_game_the_spare_stop_makes_up_the_number() -> None:
    city = _night_out()
    city.pools["cafe"] = [FIRST_CAFE]

    assert _friends(city, start="20:30") == ["Sea Kitchen", "Counter Coffee", "Low Light"]


def test_a_film_that_ends_in_the_evening_stays() -> None:
    assert _friends(_night_out(), start="13:00") == ["Sea Kitchen", "Regal Screens", "Low Light"]
    # 19:00: dinner till 20:00, a film till 22:31.
    assert _friends(_night_out()) == ["Sea Kitchen", "Regal Screens", "Low Light"]


# ── A stop a long ride from the one before it ─────────────────────────────────

def test_a_stop_a_long_ride_away_is_passed_over() -> None:
    """Hauz Khas Village: bowling 2.9 km from dinner, then a ride on again."""
    assert _friends(_night_out(far_bowling=True)) == ["Sea Kitchen", "Low Light"]


def test_switched_off_the_long_ride_is_still_there(as_before) -> None:
    assert _friends(_night_out(far_bowling=True)) == ["Sea Kitchen", "Pin Lane", "Low Light"]


def test_a_nearer_place_of_another_kind_takes_its_place() -> None:
    """The stop is for a game or a film: with the bowling a ride away, the
    cinema round the corner is the stop."""
    city = _night_out(far_bowling=True)
    city.pools["movie_theater"] = [CINEMA]

    assert _friends(city) == ["Sea Kitchen", "Regal Screens", "Low Light"]


def test_the_stops_after_it_are_near_too(as_before, monkeypatch) -> None:
    """The bar beside the far bowling is the better known one, and without
    the rule the evening ends there."""
    city = _night_out(far_bowling=True)
    city.pools["bar"] = [BAR, _raw("bar-far", "Lane End Tap", "bar", reviews=2_500, lat=0.0255)]
    assert _friends(city) == ["Sea Kitchen", "Pin Lane", "Lane End Tap"]

    monkeypatch.setattr(get_settings(), "plan_near_and_early", True)

    assert _friends(city) == ["Sea Kitchen", "Low Light"]


def test_the_spare_stop_makes_up_for_a_stop_with_nothing_near() -> None:
    city = _night_out(far_bowling=True)
    city.pools["cafe"] = [FIRST_CAFE]

    assert _friends(city) == ["Sea Kitchen", "Counter Coffee", "Low Light"]


def test_the_first_stop_may_be_a_ride_from_the_middle_of_the_area() -> None:
    """Miramar Beach is 3 km from the middle of Panjim, and it is the walk.
    The rule is about the ride between two stops."""
    shore = _raw("shore", "Far Shore Park", "park", reviews=6_000, lat=A_LONG_RIDE)
    city = City({"park": [shore], "restaurant": [DINNER_PLACE]})

    assert _names(_run(city)) == ["Far Shore Park", "Sea Kitchen"]


# ── The meal ──────────────────────────────────────────────────────────────────

def test_the_meal_is_never_skipped_for_being_a_ride_away() -> None:
    """A walk, a coffee, and the only restaurant 2.6 km on."""
    far_dinner = _raw(
        "far-dinner", "Hill Kitchen", "indian_restaurant", tags=("restaurant",), lat=A_LONG_RIDE
    )
    city = City({"park": [GARDEN], "cafe": [FIRST_CAFE], "restaurant": [far_dinner]})

    assert _names(_run(city, stops=3)) == ["Pocket Garden", "Counter Coffee", "Hill Kitchen"]


def test_the_meal_takes_its_ride_and_the_other_stops_stay_near(as_before, monkeypatch) -> None:
    """The only restaurant is a ride north, beside the better known cafe. As
    it was, the coffee went north too. Held near, the coffee is the bakery by
    the park and only dinner is the ride."""
    north_cafe = _raw("cafe-north", "North Cafe", "cafe", reviews=3_000, lat=A_LONG_RIDE)
    bakery = _raw("bakery", "Lane Bakes", "bakery")
    far_dinner = _raw(
        "far-dinner", "Hill Kitchen", "indian_restaurant", tags=("restaurant",),
        lat=A_LONG_RIDE + 0.001,
    )
    city = City({
        "park": [GARDEN], "cafe": [north_cafe], "bakery": [bakery], "restaurant": [far_dinner],
    })
    assert _names(_run(city, stops=3)) == ["Pocket Garden", "North Cafe", "Hill Kitchen"]

    monkeypatch.setattr(get_settings(), "plan_near_and_early", True)

    assert _names(_run(city, stops=3)) == ["Pocket Garden", "Lane Bakes", "Hill Kitchen"]


class DateDinners(City):
    """Google, with an answer to the search a date's dinner makes by what it
    is for ("romantic restaurant for a dinner date")."""

    def __init__(self, pools, romantic) -> None:
        super().__init__(pools)
        self.romantic = romantic

    async def search_by_text(self, *, text, lat, lng, included_type=None, bias_radius_m=None):
        if included_type == "restaurant":
            return list(self.romantic)
        return await super().search_by_text(
            text=text, lat=lat, lng=lng, included_type=included_type, bias_radius_m=bias_radius_m
        )


def test_a_dinner_near_the_stop_before_it_beats_one_a_ride_away(as_before, monkeypatch) -> None:
    """Marine Drive: a walk, then 3.4 km to dinner. The search for a date's
    dinner found only places at the other end of the area, and the plan went
    to one. The restaurant by the park is where the evening already is."""
    walk = _raw("walk", "South Park", "park", reviews=3_000, lat=-A_LONG_RIDE / 2)
    romantic = [
        _raw(
            f"far-{n}", name, "indian_restaurant", tags=("restaurant",),
            lat=A_LONG_RIDE - 0.001 * n, rating=4.8 - 0.1 * n, reviews=9_000,
        )
        for n, name in enumerate(("Hill Kitchen", "Hill Terrace", "Hill Garden", "Hill Room"))
    ]
    by_the_park = _raw(
        "near-dinner", "Park Gate Kitchen", "indian_restaurant", tags=("restaurant",),
        lat=-A_LONG_RIDE / 2 + 0.002, rating=4.2, reviews=400,
    )
    city = DateDinners({"park": [walk], "restaurant": [*romantic, by_the_park]}, romantic)
    assert _names(_run(city)) == ["South Park", "Hill Kitchen"]

    monkeypatch.setattr(get_settings(), "plan_near_and_early", True)

    assert _names(_run(city)) == ["South Park", "Park Gate Kitchen"]


class DateDinnersByPlace(DateDinners):
    """...and another answer when the same search is made around the park."""

    def __init__(self, pools, romantic, by_the_park) -> None:
        super().__init__(pools, romantic)
        self.by_the_park = by_the_park

    async def search_by_text(self, *, text, lat, lng, included_type=None, bias_radius_m=None):
        if included_type == "restaurant" and lat < 0:
            return list(self.by_the_park)
        return await super().search_by_text(
            text=text, lat=lat, lng=lng, included_type=included_type, bias_radius_m=bias_radius_m
        )


def test_a_date_dinner_near_the_stop_before_is_still_a_dinner_for_a_date() -> None:
    """Marine Drive, third run: the dinner for a date was 3.4 km off, and what
    took its place was the nearest restaurant of any sort. The search for a
    date's dinner is made again around the stop before it."""
    park = -A_LONG_RIDE / 2
    walk = _raw("walk", "South Park", "park", reviews=3_000, lat=park)
    far = [
        _raw(f"far-{n}", name, "indian_restaurant", tags=("restaurant",),
             lat=A_LONG_RIDE - 0.001 * n, rating=4.8 - 0.1 * n, reviews=9_000)
        for n, name in enumerate(("Hill Kitchen", "Hill Terrace", "Hill Garden", "Hill Room"))
    ]
    next_door = _raw("near-dinner", "Park Gate Kitchen", "indian_restaurant",
                     tags=("restaurant",), lat=park + 0.002, rating=4.5, reviews=900)
    # A kilometre beyond the park: not a walk, and not the ride the Hill is.
    for_a_date = [
        _raw(f"date-{n}", name, "indian_restaurant", tags=("restaurant",),
             lat=park - 0.009 - 0.0005 * n, rating=4.6 - 0.1 * n, reviews=2_000)
        for n, name in enumerate(("Lake Table", "Lake Terrace", "Lake Room"))
    ]
    pools = {"park": [walk], "restaurant": [*far, next_door, *for_a_date]}

    assert _names(_run(DateDinnersByPlace(pools, far, for_a_date))) == ["South Park", "Lake Table"]

    # Two places are too few to go on, as they are for the first search: the
    # stop searches by type, and the restaurant next door is the dinner.
    few = DateDinnersByPlace(pools, far, for_a_date[:2])
    assert _names(_run(few)) == ["South Park", "Park Gate Kitchen"]


def test_a_plan_of_two_is_not_cut_to_one() -> None:
    """Dinner and a drink, and the only bar is a ride away: it is still the
    drink. One stop is not a plan."""
    city = City({
        "restaurant": [DINNER_PLACE],
        "bar": [_raw("bar-south", "South Tap", "bar", reviews=2_000, lat=-A_LONG_RIDE)],
    })

    assert _friends(city, stops=2) == ["Sea Kitchen", "South Tap"]


# ── Where the rule gives way ──────────────────────────────────────────────────

def _spread_out_town() -> City:
    """Dinner in the middle, the only game 2.8 km north, the only bar 2.8 km
    south."""
    return City({
        "restaurant": [DINNER_PLACE],
        "bowling_alley": [_raw("bowl", "Pin Lane", "bowling_alley", reviews=1_500, lat=A_LONG_RIDE)],
        "bar": [_raw("bar-south", "South Tap", "bar", reviews=2_000, lat=-A_LONG_RIDE)],
    })


def test_a_town_where_everything_is_a_ride_apart_still_gets_its_plan() -> None:
    """Held to the rule the evening would be dinner and nothing else."""
    assert _friends(_spread_out_town()) == ["Sea Kitchen", "Pin Lane", "South Tap"]


def test_the_rule_may_cost_a_plan_one_stop_and_no_more() -> None:
    """Four stops asked for. Dinner, then a game, a dessert and a bar that
    are all together a ride away: near, that is dinner and one stop; as
    before, it is all four."""
    north = A_LONG_RIDE
    city = City({
        "restaurant": [DINNER_PLACE],
        "bowling_alley": [_raw("bowl", "Pin Lane", "bowling_alley", reviews=1_500, lat=north)],
        "bar": [_raw("bar-north", "Lane End Tap", "bar", reviews=2_000, lat=north + 0.0005)],
        "cafe": [FIRST_CAFE],
        "dessert_shop": [
            _raw("sweet-north", "Lane Sweets", "dessert_shop", tags=("cafe", "bakery"), lat=north + 0.001)
        ],
    })
    held = _friends(city, stops=4)
    assert len(held) == 4 and "Pin Lane" in held


def test_a_film_that_ends_late_stays_out_even_where_the_rule_gives_way() -> None:
    """Giving way is about distance. Midnight is still midnight: with the
    only bar a ride away the plan is built as before, and still has no film
    from 21:30."""
    city = _spread_out_town()
    city.pools["bowling_alley"] = []
    city.pools["movie_theater"] = [CINEMA]

    assert _friends(city, start="20:30") == ["Sea Kitchen", "South Tap"]


def _stops_of(*roles: str) -> list[_Slot]:
    """A plan as the builder holds it, by what each stop is for."""
    by_role = {
        tmpl.role: tmpl
        for occasion in (Occasion.date, Occasion.friends)
        for tmpl in PLANS[occasion][DayPart.evening].sequence
    }
    return [
        _Slot(tmpl=by_role[role], place=None, dist_from_prev_m=None, dwell_min=0, start=None, end=None)
        for role in roles
    ]


@pytest.mark.parametrize(
    ("near", "as_it_was", "gives_way"),
    [
        (("meal", "drinks"), ("meal", "activity", "drinks"), False),      # one stop: the price
        (("meal",), ("meal", "activity", "drinks"), True),                # two stops
        (("meal",), ("meal", "drinks"), True),                            # one stop is not a plan
        (("walk", "dessert"), ("walk", "coffee", "meal"), True),          # no dinner
        (("walk", "coffee", "meal"), ("walk", "coffee", "meal"), False),
        (("walk",), ("walk",), False),                                    # nothing lost
    ],
)
def test_what_holding_a_plan_near_may_cost(near, as_it_was, gives_way) -> None:
    assert _near_rule_gives_way(_stops_of(*near), _stops_of(*as_it_was)) is gives_way
