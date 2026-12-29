"""Quest generation: place selection, haversine travel estimates, time scheduling."""

from __future__ import annotations

import asyncio
import itertools
import logging
import math
import random
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from typing import NamedTuple, Sequence

import plan_ai
from config import get_settings

from price_inference import (
    PRICE_SOURCE_GOOGLE_LEVEL,
    PRICE_SOURCE_GOOGLE_RANGE,
    PRICE_SOURCE_HEURISTIC,
    PRICE_SOURCE_UNKNOWN,
    charges_in_rupees,
    estimate_cost_band,
    price_signal,
)
from models import (
    FILM_MINUTES,
    LATEST_START_MIN,
    NARRATIVE_MAX,
    CostEstimate,
    DayPart,
    NearbyPlacesRequest,
    Occasion,
    PlaceItem,
    Quest,
    QuestCard,
    QuestGenerationRequest,
    Stop,
    StopCategory,
    TravelMode,
)
from quest_cards import CARD_TITLES, CardNotPlayable, KeyStop, ways_to_play
from quest_templates import (
    AREA_ONLY_TYPES,
    CAFE,
    DARK_EVENINGS,
    DAYLIGHT_TYPES,
    DESSERT,
    DINNER,
    DINNER_FAMILY,
    OPEN_AIR_PRIMARY_TYPES,
    OPEN_AIR_TYPES,
    DRINKS,
    FAMILY_FUN,
    FOOD_ROLES,
    MAX_STOPS,
    MEAL,
    NEW_YEARS_EVE_PLANS,
    PLANS,
    PLAY,
    SPLURGE_DINNER,
    SPORT,
    SWEET_PRIMARY_TYPES,
    TREAT,
    TemplateStop,
    is_big_chain,
    is_place_of_worship,
    is_wellness_centre,
    same_brand,
    SIGHT_SEARCHES,
    searched_under,
)
from services.nearby_places_service import NearbyPlacesService
from services.place_blurbs_service import generate_quest_narrative
from services.places_exceptions import (
    FeatureUnavailableError,
    LocationNotFoundError,
    PlacesProviderError,
    SearchUnavailableError,
)
from services.places_provider import PlaceHours, hours_for_weekday
from services.weather_service import OUTDOOR_TYPES, rain_expected
from services.weather_service import feels_like_by_hour as place_feels_like
from services.weather_service import utc_offset_minutes as place_utc_offset

logger = logging.getLogger(__name__)

# ── Travel model ──────────────────────────────────────────────────────────────
# Mirrored in frontend/src/lib/questBuild.ts: change one, change both.

_WALK_M_PER_MIN: float = 80.0    # ≈ 4.8 km/h
_DRIVE_M_PER_MIN: float = 350.0  # ≈ 21 km/h in city traffic
# Distances are straight lines and the walk along real streets is longer, so
# the limit is kept short: 800 m is ten minutes on paper and nearer fifteen on
# foot.
_WALK_THRESHOLD_M: float = 800.0  # ≤ 800 m → walk; above → drive

# ── Keeping stops walkable ────────────────────────────────────────────────────
# Distance is only one part of a place's score, so on score alone a famous bakery
# across the river beats a good one round the corner. After the first stop, a
# place within walking distance goes ahead of any farther one, as long as it is
# nearly as good: this is how much score it may give up.
_WALKABLE_SCORE_MARGIN: float = 0.10
# Nor does being near excuse a price. It may fit the budget this much worse than
# the best place does (see _PRICE_FIT): on a mid budget that lets in the levels
# either side, and on a cheap or a splurge one it does not.
_WALKABLE_PRICE_FIT_MARGIN: float = 0.30
# With nothing good within walking distance, the same goes for a place this
# close: a mile's ride on this side of the river before three across it.
_CLOSE_BY_M: float = 1_600.0
# A search returns at most 20 places, the best known of a 3 km circle. In a busy
# city that can leave out everything near the previous stop, so when a stop's
# search came back this full with nothing walkable in it, the streets around the
# previous stop are searched once. One more paid search, at most, per stop.
_DENSE_AREA_COUNT: int = 8
_DENSE_AREA_RADIUS_M: float = 3_000.0

# ── Dwell time per stop category (minutes) ────────────────────────────────────

_DWELL: dict[StopCategory, int] = {
    StopCategory.restaurant: 60,
    StopCategory.bar:        45,
    StopCategory.cafe:       40,
    StopCategory.activity:   60,
    StopCategory.attraction: 30,
    StopCategory.other:      30,
}



def _is_film(place: PlaceItem) -> bool:
    """A cinema, where the stop is a film."""
    if place.primary_type:
        return place.primary_type == "movie_theater"
    return "movie_theater" in (place.types or [])


# Half an hour is a walk in a park or a look at a monument. A museum, a zoo or
# an aquarium is an hour at least, and a gallery or a fort is 45 minutes:
# nobody is in and out of the National Gallery of Modern Art in 30.
_HOUR_LONG_SIGHTS = frozenset({
    "museum", "art_museum", "history_museum", "planetarium", "zoo", "aquarium",
    "botanical_garden", "wildlife_park", "national_park", "castle",
})
_LONGER_SIGHTS = frozenset({
    "art_gallery", "historical_landmark", "historical_place", "monument",
    "cultural_landmark", "cultural_center",
    # The length of the sand and back.
    "beach",
})
_HOUR_LONG_SIGHT_MIN: int = 60
_LONGER_SIGHT_MIN: int = 45
# A sit-down meal at an expensive place is not over in an hour.
_LONG_MEAL_MIN: int = 90
_LONG_MEAL_PRICE_LEVEL: int = 3


def _sight_minutes(place: PlaceItem) -> int | None:
    """How long a sight takes when it is more than a look around, else None.
    Goes by what the place mainly is; by its tags when Google says no more."""
    primary = (place.primary_type or "").casefold()
    kinds = {primary} if primary else {t.casefold() for t in (place.types or [])}
    if kinds & _HOUR_LONG_SIGHTS:
        return _HOUR_LONG_SIGHT_MIN
    if kinds & _LONGER_SIGHTS:
        return _LONGER_SIGHT_MIN
    return None


def _dwell_for(tmpl: TemplateStop, place: PlaceItem) -> int:
    """How long a stop at this place takes. A film is a film's length, not
    the hour a game of bowling takes; a museum is not a half-hour stroll."""
    if tmpl.minutes is not None:
        return tmpl.minutes
    if tmpl.category == StopCategory.activity and _is_film(place):
        return FILM_MINUTES
    usual = _DWELL.get(tmpl.category, 30)
    if tmpl.category in (StopCategory.attraction, StopCategory.other):
        return max(usual, _sight_minutes(place) or 0)
    if tmpl.role == "meal" and (
        (place.primary_type or "").casefold() == "fine_dining_restaurant"
        or (price_signal(place).level or 0) >= _LONG_MEAL_PRICE_LEVEL
    ):
        return _LONG_MEAL_MIN
    return usual


# Longest a stop may be stretched (as a multiple of its default dwell) when the
# user asks for a longer outing than the stops naturally fill.
_DWELL_STRETCH_CAP: float = 2.0

# Requests at or above this many hours get a fourth stop, since three stops
# can't plausibly fill a "6+ hr" outing even at maximum stretch.
_LONG_QUEST_HOURS: float = 5.5
# What a request with no stop_count gets. The planner sheet starts at the same
# number (HomePage's stopCount), so the two should move together.
_DEFAULT_STOP_COUNT: int = 2

# ── Quest start time per occasion (hour, minute, 24-h) ───────────────────────

_START: dict[Occasion, tuple[int, int]] = {
    Occasion.date:    (19, 0),
    Occasion.friends: (20, 0),
    Occasion.solo:    (10, 0),
    Occasion.family:  (12, 0),
}

# User-chosen start times (hour, minute). Overrides the occasion default, and
# hours viability is checked against these — a park that closes at sunset
# can't land in a night quest.
_DAY_PART_START: dict[DayPart, tuple[int, int]] = {
    DayPart.morning:   (10, 0),
    DayPart.afternoon: (13, 0),
    DayPart.evening:   (17, 30),
    DayPart.night:     (20, 0),
}


def _quest_start(req: QuestGenerationRequest) -> tuple[int, int]:
    if req.start_time is not None:
        return int(req.start_time[:2]), int(req.start_time[3:])
    if req.day_part is not None:
        return _DAY_PART_START[req.day_part]
    return _START[req.occasion]


def _spoken_part_at(start_min: int) -> DayPart:
    """What a person calls a time of day. Mirrored in
    frontend/src/lib/startTime.ts (the planner's day part buttons)."""
    if start_min < 12 * 60:
        return DayPart.morning
    if start_min < 17 * 60:
        return DayPart.afternoon
    if start_min < 20 * 60:
        return DayPart.evening
    return DayPart.night


# What an evening out starts in: from 17:00 on.
_EVENING_OUT = frozenset({DayPart.evening, DayPart.night})


def _spoken_day_part(req: QuestGenerationRequest, start: tuple[int, int] | None = None) -> DayPart:
    """What a person would call the start time. Names the quest and its text."""
    if start is not None and req.start_time is not None:
        return _spoken_part_at(start[0] * 60 + start[1])
    if req.day_part is not None:
        return req.day_part
    return _spoken_part_at(_START[req.occasion][0] * 60)


# Which order of stops suits a start time (see quest_templates.PLANS):
#   before 11:30  morning   a walk, then coffee or breakfast
#   before 15:00  afternoon lunch first
#   before 18:30  evening   something to do first, dinner held to 19:00
#   from 18:30    night     dinner first, then only what is open late
# Mirrored in frontend/src/lib/startTime.ts.
_PLAN_PART_FROM: tuple[tuple[int, DayPart], ...] = (
    (18 * 60 + 30, DayPart.night),
    (15 * 60, DayPart.evening),
    (11 * 60 + 30, DayPart.afternoon),
    (0, DayPart.morning),
)


def _plan_part_at(start_min: int) -> DayPart:
    for begins, part in _PLAN_PART_FROM:
        if start_min >= begins:
            return part
    return DayPart.morning


def _plan_day_part(req: QuestGenerationRequest, start: tuple[int, int] | None = None) -> DayPart:
    """Which order of stops suits the start time.

    A chosen start time decides it. Without one, a chosen day part does; and
    without either, the occasion's own start time (a date at 19:00 is an
    evening by name but opens with dinner, like a night plan).
    """
    if start is not None and req.start_time is not None:
        return _plan_part_at(start[0] * 60 + start[1])
    if req.day_part is not None:
        return req.day_part
    hour, minute = _START[req.occasion]
    return _plan_part_at(hour * 60 + minute)


# ── The day, at the place ─────────────────────────────────────────────────────

@dataclass(frozen=True)
class _Calendar:
    """Which weekday a visit falls on, in the place's own calendar.

    `day` is the outing's date where it is known: chosen, or today at the
    place. Without it (the place's clock is unknown and no day was chosen),
    each place's own UTC offset says what "today" is there, and the server's
    clock is the last resort. A visit that starts before the plan's start time
    has crossed midnight and falls on the next day.
    """

    day: date | None
    start_min: int
    utc_offset_min: int | None = None

    def weekday_g(self, place: PlaceItem, visit_start: time) -> int:
        """Google's weekday (0 = Sunday) for a visit to `place`."""
        rolled = 1 if _minutes(visit_start) < self.start_min else 0
        if self.day is not None:
            day = self.day
        else:
            offset = place.utc_offset_minutes
            if offset is None:
                offset = self.utc_offset_min
            if offset is not None:
                day = (datetime.utcnow() + timedelta(minutes=offset)).date()
            else:
                day = datetime.now().date()
        return ((day + timedelta(days=rolled)).weekday() + 1) % 7


def _clock_label(minutes: int) -> str:
    """540 -> "9 am", 1170 -> "7:30 pm"."""
    hour, minute = divmod(minutes % (24 * 60), 60)
    suffix = "am" if hour < 12 else "pm"
    hour12 = hour % 12 or 12
    return f"{hour12} {suffix}" if minute == 0 else f"{hour12}:{minute:02d} {suffix}"


def _round_up_quarter(minutes: int) -> int:
    return -(-minutes // 15) * 15


# ── Meal hours ────────────────────────────────────────────────────────────────
# A plan that starts before a meal hour does not open with the meal (see
# quest_templates.PLANS), and the meal is held until the hour below. Nobody
# eats dinner at 17:30, and a kitchen that opens for dinner at 19:00 is shut
# until then, which leaves only the all-day chains to choose from.
_MEAL_NOT_BEFORE: dict[DayPart, tuple[int, int]] = {
    DayPart.morning: (12, 0),
    DayPart.evening: (19, 0),
}
# The wait is spent at the stop before the meal, which runs this much longer
# at most. A longer gap than this is left alone and the meal starts early:
# an hour and a half over one coffee is not a plan either.
_LINGER_MAX_MIN: int = 30
# A park, a zoo or a game of bowling stretches further than a coffee: up to an
# hour more, so that a family morning out reaches lunch at 12:00 rather than a
# kitchen that is not open yet at 11:30.
_LINGER_MAX_MIN_OUTING: int = 60
_LINGER_OUTING_CATEGORIES = frozenset({StopCategory.activity, StopCategory.attraction})

# ── What the clock allows ─────────────────────────────────────────────────────
# A plan built around its meal (a one- or two-stop evening date is dinner at
# 19:00) moves its start to the meal hour only when that is at most this far
# from the chosen start. From further away the long plan, cut down, is used:
# a date chosen for 15:00 is a walk and a coffee, not dinner at 19:00.
_MEAL_LED_MAX_SHIFT_MIN: int = 120
# When a meal may start, local time. A breakfast or lunch stop (the MEAL
# family takes breakfast places) in the first two, dinner in the third. A meal
# stop that cannot start inside its windows, even held, is left out and a
# spare stop is tried instead: no lunch at 16:30, no dinner at 17:00.
_DAY_MEAL_WINDOWS: tuple[tuple[int, int], ...] = ((7 * 60 + 30, 10 * 60 + 30), (11 * 60 + 30, 15 * 60 + 30))
_DINNER_WINDOW: tuple[int, int] = (18 * 60, 22 * 60 + 30)
# Parks, sights, galleries and museums keep to the day: none is started after
# this. And parks keep out of the midday heat: none is started in this window
# when the stop has another kind of place to try (the owner's example: a park
# at 8 am is a fine morning; at 11 am it is not).
_DAYLIGHT_LAST_START_MIN: int = 18 * 60 + 45
_HEAT_WINDOW: tuple[int, int] = (10 * 60 + 30, 16 * 60)
# ...but only on a hot day: a park is kept out of the window when the forecast
# feels-like temperature for the stop's start hour, on the plan's day, is at
# least this. With no forecast the park is kept out, as before this existed.
_HOT_FEELS_LIKE_C: float = 27.0


def _is_hot(feels_like: dict[int, float] | None, start_min: int) -> bool:
    """Whether a stop starting at `start_min` is in the heat. Unknown is hot."""
    if feels_like is None:
        return True
    temp = feels_like.get(start_min // 60)
    return temp is None or temp >= _HOT_FEELS_LIKE_C
_LINGER_STEP_MIN: int = 5

# ── When it gets dark ─────────────────────────────────────────────────────────
# Parks may start until 18:45 all year round (_DAYLIGHT_LAST_START_MIN), which
# is right in June. In late December an evening from 17:30 held one until
# dinner at 19:00, 80 minutes that were mostly in the dark, only because the
# restaurant was not open yet (23 Dec 2026). An evening whose walks and parks
# would not be over by dark begins another way: see DARK_EVENINGS.
# The light left after the sun has gone down.
_TWILIGHT_MIN: int = 20
# An evening keeps its walk when the dark would only catch the end of it, this
# much of the time spent there. A family that asked for 17:00 in March is not
# sent straight to dinner at 19:00 over a quarter of an hour of dusk.
_DARK_SHARE_OF_A_WALK: float = 0.2
# A beach is still where to begin when there is this much light left.
_SUNSET_STAY_MIN: int = 30
# A coffee before dinner starts an hour before the meal hour, whatever earlier
# time was chosen: it holds for that long and no longer (_LINGER_MAX_MIN).
_COFFEE_BEFORE_DINNER_MIN: int = 60


def _sunset_min(lat: float, lng: float, day: date, utc_offset_min: int) -> int | None:
    """When the sun sets on `day`, in minutes after midnight on the place's
    clock, to within a couple of minutes: midday where it does not rise, None
    where it does not set. Worked out (the almanac formula NOAA publishes), so
    it is no call to anyone."""
    angle = 2 * math.pi / 365 * (day.timetuple().tm_yday - 1 + 0.25)
    equation_of_time = 229.18 * (
        0.000075
        + 0.001868 * math.cos(angle) - 0.032077 * math.sin(angle)
        - 0.014615 * math.cos(2 * angle) - 0.040849 * math.sin(2 * angle)
    )
    declination = (
        0.006918
        - 0.399912 * math.cos(angle) + 0.070257 * math.sin(angle)
        - 0.006758 * math.cos(2 * angle) + 0.000907 * math.sin(2 * angle)
        - 0.002697 * math.cos(3 * angle) + 0.00148 * math.sin(3 * angle)
    )
    latitude = math.radians(lat)
    cos_hour_angle = (
        math.cos(math.radians(90.833)) / (math.cos(latitude) * math.cos(declination))
        - math.tan(latitude) * math.tan(declination)
    )
    if cos_hour_angle < -1:
        return None
    noon = (720 - 4 * lng - equation_of_time + utc_offset_min) % (24 * 60)
    return round(noon + 4 * math.degrees(math.acos(min(cos_hour_angle, 1))))


def _last_outdoors(
    stops: Sequence[TemplateStop], start_min: int, meal_min: int
) -> tuple[int, int] | None:
    """From when until when the last walk or park before dinner would be, by
    the usual length of each stop and the wait for the meal hour. None without
    one."""
    at, spent = start_min, None
    for tmpl, after in zip(stops, stops[1:]):
        if tmpl.role == "meal":
            break
        begins = at
        outdoors = OPEN_AIR_TYPES.intersection(_types_for_the_hour(tmpl, at, hot=False))
        at += _DWELL[tmpl.category]
        if after.role == "meal":
            wait = (
                _LINGER_MAX_MIN_OUTING
                if tmpl.category in _LINGER_OUTING_CATEGORIES
                else _LINGER_MAX_MIN
            )
            at = max(at, min(at + wait, meal_min))
        if outdoors:
            spent = begins, at
    return spent


# ── Scoring weights per budget tier ──────────────────────────────────────────
# Budget now means price fit, not "cheap places should merely be closer".
# Unknown Google price data is allowed, but receives lower confidence so it does
# not beat a clearly budget-matched place unless the rest of the signal is strong.

_SCORE_WEIGHTS: dict[CostEstimate, dict[str, float]] = {
    CostEstimate.cheap: {
        "quality": 0.30,
        "price_fit": 0.40,
        "route_fit": 0.22,
        "confidence": 0.08,
    },
    CostEstimate.mid: {
        "quality": 0.36,
        "price_fit": 0.30,
        "route_fit": 0.24,
        "confidence": 0.10,
    },
    CostEstimate.splurge: {
        "quality": 0.42,
        "price_fit": 0.32,
        "route_fit": 0.16,
        "confidence": 0.10,
    },
}

_UNKNOWN_PRICE_FIT = 0.58
_UNKNOWN_PRICE_CONFIDENCE = 0.45

# Past a few thousand reviews, more reviews say a place is busy, not that it
# is better. Uncapped, the most-reviewed chain in an area wins the food stop
# of every date and solo quest there. Capped for those two occasions, and only
# where the search is for food or drink: for a park or a sight the count is
# what tells the city's main park from a pocket park, so it stays.
_POPULARITY_FULL_AT_REVIEWS: int = 10_000
_POPULARITY_CAP_REVIEWS: int = 3_000
_POPULARITY_CAPPED_OCCASIONS = frozenset({Occasion.date, Occasion.solo})
_FOOD_SEARCH_TYPES = frozenset({"restaurant", "cafe", "bakery", "bar", "night_club"})


def _popularity_cap(occasion: Occasion, place_type: str) -> int | None:
    """The review count beyond which popularity adds nothing, if any."""
    if occasion in _POPULARITY_CAPPED_OCCASIONS and place_type in _FOOD_SEARCH_TYPES:
        return _POPULARITY_CAP_REVIEWS
    return None


# The opening stop has no previous stop to be near, so it is judged on how
# far it is from the spot that was searched. Anywhere within this distance
# counts the same; beyond it the fit falls away. Without this, a plan that
# opens with a park opens with the most popular park within 3 km, and every
# later stop follows it out of the area.
#
# "Near" is a walk from the spot. It was 1.5 km, and a plan for Hauz Khas
# Village then opened at the best-known dhaba two kilometres off and never
# set foot in the village (22 Dec 2026, on 24 plans built on the live site).
_FIRST_STOP_ROUTE_FIT: float = 0.66
_FIRST_STOP_NEAR_M: float = 800.0
_FIRST_STOP_FALLOFF_M: float = 1_500.0

# ── Staying in the area that was asked for ────────────────────────────────────
# A stop is filled from the area first: the reach of the first search tier, an
# eight-minute ride. A wider search used to win whenever the first kind of
# place a stop tries had too few good ones nearby, which sent a night out in
# Colaba to a bowling alley 8 km away in Worli and back, and a family in
# Lower Parel to a fish shop in Sion, while a cinema and a science museum sat
# inside the area. Only when no kind of place the stop can be is in the area
# does the search go wider.
_AREA_REACH_M: float = 3_000.0
# And a stop after the first is never both outside the area and a long ride
# from the stop before it. Coming back to the area is fine (the zoo, then
# lunch near home); leaving it in the middle of a plan is not, and the stop is
# left out for one of the plan's spares.
_MAX_HOP_OUT_M: float = 5_000.0

# How sure we are the price level is right, by where it came from. Heuristic
# levels (type/name based) should lose to real Google data on close calls.
_PRICE_SOURCE_CONFIDENCE: dict[str, float] = {
    PRICE_SOURCE_GOOGLE_LEVEL: 1.0,
    PRICE_SOURCE_GOOGLE_RANGE: 0.95,
    PRICE_SOURCE_HEURISTIC: 0.65,
}

# Candidates scoring within this margin of the slot's best pick count as
# near-ties: a variety seed shuffles only within that group, so "regenerate"
# never trades away real quality.
_VARIETY_SCORE_EPSILON = 0.045

# On a cheap quest, a place *known* to be at this price level or above is
# rejected outright (kept only as a last resort when nothing cheaper exists).
# Score penalties alone let a stellar-but-pricey cafe outrank unknown-price
# budget spots, which breaks the "cheap" promise.
_CHEAP_REJECT_MIN_PRICE_LEVEL = 3
# A place that reaches a plan by name (a spot the area is known for, or one a
# review chose) has nothing to be ranked against, so its price has to fit the
# budget outright: at least this, in _PRICE_FIT. On a mid budget that leaves
# out the most expensive places; on a splurge, the cheapest.
_NAMED_MIN_PRICE_FIT = 0.5

_PRICE_FIT: dict[CostEstimate, dict[int, float]] = {
    CostEstimate.cheap: {
        0: 0.95,
        1: 1.00,
        2: 0.62,
        3: 0.20,
        4: 0.08,
    },
    CostEstimate.mid: {
        0: 0.36,
        1: 0.72,
        2: 1.00,
        3: 0.72,
        4: 0.34,
    },
    CostEstimate.splurge: {
        0: 0.12,
        1: 0.28,
        2: 0.68,
        3: 1.00,
        4: 0.96,
    },
}

# ── Search expansion + quality bar ────────────────────────────────────────────
# Tried in order. Stop expanding once we have enough "strong" candidates.
_RADIUS_TIERS_M: tuple[int, ...] = (3_000, 6_000, 10_000)
_STRONG_RATING_FLOOR: float = 4.0
_STRONG_RATINGS_TOTAL_FLOOR: int = 100
_STRONG_TARGET_COUNT: int = 3
# How many candidates a stop tries when each one's hours cost a Place Details
# call. Places from a search on Places API (New) carry their hours, so all of
# them are tried for free (see _check_limit).
_VIABILITY_CHECK_LIMIT: int = 8
# Destination types most neighbourhoods simply don't have (around Kukatpally
# a zoo search returns nothing and an aquarium search only pet-fish shops, at
# every radius). For these the widest tier is searched first: results are
# popularity-ranked, so if nothing strong shows up within the full reach the
# nearer tiers won't have it either and are skipped — one paid search instead
# of three. When something is there, the usual near-to-far expansion runs and
# reuses the cached wide result, so picks are unchanged.
_SPARSE_PLACE_TYPES = frozenset({"zoo", "aquarium"})

# ── Meals chosen by what is wanted ────────────────────────────────────────────
# A type search for `restaurant` is ranked by size, so a date's dinner went to
# the area's busiest chain. For a date's meal the first search is instead a
# Text Search phrased by what the meal is for, which returns the places people
# go to for that. It replaces the `restaurant` type search; it does not add
# one, unless it finds too little and the stop falls back to that search.
#
# Only dates: for friends a busy, popular place is usually what is wanted, and
# a solo meal is rarely about the room. Text Search also has its own daily cap
# (1,000 requests), half that of Nearby Search.
#
# No cheap entries, on purpose: a cheap date keeps the type search. Asked for
# "affordable cozy" dinners, Text Search answered with moderate places
# (₹200–1,200 a head) where the type search found ₹1–200 ones, which changed
# what a plan labelled "Cheap" costs. To add cheap, the intent pool would need
# a price ceiling first: only places with a known price range starting at or
# below a set amount (say ₹300 a head) counting towards _INTENT_MIN_USABLE.
_INTENT_QUERIES: dict[tuple[Occasion, str], dict[CostEstimate, str]] = {
    (Occasion.date, "dinner"): {
        CostEstimate.mid: "romantic restaurant for a dinner date",
        CostEstimate.splurge: "fine dining restaurant for a romantic dinner",
    },
    (Occasion.date, "lunch"): {
        CostEstimate.mid: "nice restaurant for a lunch date",
        CostEstimate.splurge: "upscale restaurant for a lunch date",
    },
}
# A splurge dinner is found by phrase for everyone. The dear places of an area
# are not its busiest, so the type search missed them, and "A Big Night Out"
# was dinner at ₹400 to ₹1,600 a head (23 Dec 2026). It takes the place of the
# type search in the same way. A date's phrase is the one above.
_SPLURGE_DINNER_QUERIES: dict[Occasion, str] = {
    Occasion.friends: "fine dining restaurant for dinner with friends",
    Occasion.family: "fine dining restaurant for a family dinner",
    Occasion.solo: "fine dining restaurant for dinner",
}
# In rupees, a table is a splurge when the middle of its price range is at
# least this much a head. Google calls "expensive" anything from about ₹400 to
# ₹1,400, and on 230 restaurants saved from seven areas this is where the dear
# ones part from the rest (most of them are "₹2,000 and up").
_SPLURGE_TABLE_INR: int = 1_300
# Elsewhere, and where only a price level is known.
_SPLURGE_TABLE_LEVEL: int = 3
# A well rated one this near goes before a better one further out, so that the
# evening is spent in the area that was asked for.
_SPLURGE_GOOD_RATING: float = 4.2
_SPLURGE_NEAR_M: float = 2_000.0
_NO_SPLURGE_NOTE = (
    "We found no dinner nearby that is clearly a splurge, so this is the best table we found."
)


def _is_splurge_table(place: PlaceItem, *, price_known: bool = False) -> bool:
    """Whether dinner here is a splurge, by its price; where Google gives no
    price, by its being a "fine dining restaurant" there. `price_known`: only
    by its price."""
    low, high = place.price_range_start_inr, place.price_range_end_inr
    if low is not None or high is not None:
        ends = [amount for amount in (low, high) if amount is not None]
        return sum(ends) / len(ends) >= _SPLURGE_TABLE_INR
    level, source = price_signal(place)
    if source in (PRICE_SOURCE_GOOGLE_LEVEL, PRICE_SOURCE_GOOGLE_RANGE):
        return (level or 0) >= _SPLURGE_TABLE_LEVEL
    return not price_known and (place.primary_type or "").casefold() == "fine_dining_restaurant"


# Text Search leans towards the area but answers from well outside it: only
# places this close to the searched spot count, the reach of the first type
# search tier.
_INTENT_MAX_DISTANCE_M: float = 3_000.0
# Fewer usable places than this and the stop searches by type as before.
_INTENT_MIN_USABLE: int = 3
# A splurge dinner makes do with one: what Google calls fine dining in a small
# town is a better answer than one more search for its busiest restaurant.
_INTENT_MIN_USABLE_SPLURGE: int = 1
# How much Google's order counts: the best match gains this much score over
# the twentieth. About the gap between a 4.3 and a 4.6 rating, so the intent
# leads among places of similar standing without overriding budget or rating.
_INTENT_RANK_WEIGHT: float = 0.06
_INTENT_RANK_SPAN: int = 20
# Shuffle ("show me another") draws from a wider band in an intent pool. Every
# place in it was returned for what the meal is for, and the pool is small and
# spread out in price, so the type search's 0.045 band left most areas with
# one possible dinner.
_INTENT_VARIETY_SCORE_EPSILON: float = 0.09

# ── Mood-specific hard rejects ────────────────────────────────────────────────

# How much less a national coffee, fast-food or dessert chain scores than an
# independent place (see quest_templates.is_big_chain). About what 700 m more
# of travel costs a place, or the gap between 40 and 2,000 reviews: the
# independent place a little farther on wins, a chain still beats a thin one.
_CHAIN_PENALTY: float = 0.06
_DATE_NAME_DENYLIST_RE = re.compile(
    r"\b(?:escape\s+rooms?|mystery\s+escape|lock\s+n\s+escape|rage\s+rooms?)\b",
    re.IGNORECASE,
)
_VIABILITY_RULES = (
    "already_used",
    "mood_type",
    "mood_name",
    "over_budget",
    "too_far",
    "long_ride",
    "film_ends_late",
    "hours_unknown",
    "hours_closed",
)

# ── Quest title lookup ────────────────────────────────────────────────────────

# One title per time of day, in the order morning, afternoon, evening, night.
# A title that names a time ("An Evening Date") has to be true of the quest it
# is on; the ones that name none are the same all day.
_TITLES: dict[Occasion, dict[CostEstimate, tuple[str, str, str, str]]] = {
    Occasion.date: {
        CostEstimate.cheap: (
            "A Low-Key Date", "A Low-Key Date", "A Low-Key Date", "A Low-Key Date",
        ),
        CostEstimate.mid: (
            "A Morning Date", "An Afternoon Date", "An Evening Date", "A Date Night",
        ),
        CostEstimate.splurge: (
            "A Morning to Remember", "An Afternoon to Remember",
            "An Evening to Remember", "A Night to Remember",
        ),
    },
    Occasion.friends: {
        CostEstimate.cheap: (
            "A Budget Morning Out", "A Budget Afternoon Out",
            "A Budget Evening Out", "A Budget Night Out",
        ),
        CostEstimate.mid: (
            "A Morning with Friends", "An Afternoon with Friends",
            "An Evening with Friends", "A Night Out with Friends",
        ),
        CostEstimate.splurge: (
            "A Big Morning Out", "A Big Afternoon Out",
            "A Big Evening Out", "A Big Night Out",
        ),
    },
    Occasion.solo: {
        CostEstimate.cheap: (
            "A Solo Wander", "A Solo Wander", "A Solo Wander", "A Solo Wander",
        ),
        CostEstimate.mid: (
            "A Solo Day Out", "A Solo Day Out", "A Solo Evening Out", "A Solo Night Out",
        ),
        CostEstimate.splurge: (
            "A Solo Splurge Day", "A Solo Splurge Day",
            "A Solo Splurge Evening", "A Solo Splurge Night",
        ),
    },
    Occasion.family: {
        CostEstimate.cheap: (
            "A Family Day Out", "A Family Day Out",
            "A Family Evening Out", "A Family Night Out",
        ),
        CostEstimate.mid: (
            "A Family Outing", "A Family Outing", "A Family Outing", "A Family Outing",
        ),
        CostEstimate.splurge: (
            "A Family Treat Day", "A Family Treat Day",
            "A Family Treat Evening", "A Family Treat Night",
        ),
    },
}
_TITLE_ORDER = (DayPart.morning, DayPart.afternoon, DayPart.evening, DayPart.night)

_COORDS_RE = re.compile(r"^\s*-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\s*$")

# The days people call by name, as (month, day), and what the outing is called
# by day and from the evening on. An eve is only one from the evening: a coffee
# on the morning of the 31st is a coffee. The site names the same four days
# (specialDay in frontend/src/lib/startTime.ts).
_NAMED_DAYS: dict[tuple[int, int], tuple[str | None, str]] = {
    (12, 24): (None, "Christmas Eve"),
    (12, 25): ("Christmas Day", "Christmas Night"),
    (12, 31): (None, "New Year's Eve"),
    (1, 1): ("New Year's Day", "New Year's Day"),
}


def _day_name(day: date | None, day_part: DayPart) -> str | None:
    """What people call an outing's day at this time of it, on the few days
    that have a name. None on every other day, and when the day is unknown."""
    if day is None:
        return None
    by_day, by_night = _NAMED_DAYS.get((day.month, day.day), (None, None))
    return by_night if day_part in (DayPart.evening, DayPart.night) else by_day


def _quest_title(
    occasion: Occasion,
    cost: CostEstimate,
    location: str,
    day_part: DayPart,
    day: date | None = None,
) -> str:
    """What the outing is called. On a day with a name of its own, that name."""
    base = _day_name(day, day_part) or _TITLES[occasion][cost][_TITLE_ORDER.index(day_part)]
    return _in_area(base, location)


def _in_area(base: str, location: str) -> str:
    """A title plus the area, so two quests in the Saved list stay distinct."""
    if _COORDS_RE.match(location):
        return base
    area = location.split(",")[0].strip()
    if not area or len(area) > 28:
        return base
    if area.islower():
        area = area.title()
    return f"{base} in {area}"


def _display_location(req: QuestGenerationRequest) -> str:
    """Where the quest is, in words — never raw coordinates.

    A location shared from the device arrives as "lat,lng" plus an optional
    readable label; anything shown to a person or sent to the narrative model
    uses the label (or a neutral phrase) instead of the numbers.
    """
    label = (req.location_label or "").strip()
    if label and not _COORDS_RE.match(label):
        return label
    if _COORDS_RE.match(req.location):
        return "your area"
    return req.location


def _short_area(where: str) -> str:
    """An area as a sentence can hold it: "Old Town", not its whole address."""
    area = where.split(",")[0].strip()
    return area if 0 < len(area) <= 60 else "your area"


# ── Haversine ─────────────────────────────────────────────────────────────────

def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in metres between two WGS-84 points."""
    R = 6_371_000.0
    φ1, φ2 = math.radians(lat1), math.radians(lat2)
    Δφ = math.radians(lat2 - lat1)
    Δλ = math.radians(lng2 - lng1)
    a = math.sin(Δφ / 2) ** 2 + math.cos(φ1) * math.cos(φ2) * math.sin(Δλ / 2) ** 2
    return 2.0 * R * math.asin(math.sqrt(min(1.0, a)))


def _travel_time(dist_m: float) -> tuple[int, TravelMode]:
    if dist_m <= _WALK_THRESHOLD_M:
        return max(1, round(dist_m / _WALK_M_PER_MIN)), TravelMode.walking
    return max(1, round(dist_m / _DRIVE_M_PER_MIN)), TravelMode.driving


# ── Place scoring and selection ───────────────────────────────────────────────

@dataclass(frozen=True)
class ScoreBreakdown:
    total: float
    quality: float
    price_fit: float
    route_fit: float
    confidence: float
    rating: float
    popularity: float
    price_level: int | None
    price_source: str


def _quality_score(
    place: PlaceItem,
    popularity_cap: int | None = None,
) -> tuple[float, float, float, float]:
    rating_s = (place.rating or 0.0) / 5.0
    reviews = max(0, place.user_ratings_total or 0)
    pop_raw = math.log1p(reviews)
    counted = reviews if popularity_cap is None else min(reviews, popularity_cap)
    pop_s = min(1.0, math.log1p(counted) / math.log1p(_POPULARITY_FULL_AT_REVIEWS))

    if place.rating is None:
        rating_s = 0.35

    quality = 0.76 * rating_s + 0.24 * pop_s
    quality_confidence = min(1.0, pop_raw / math.log1p(500))
    if place.rating is None:
        quality_confidence *= 0.35
    return quality, rating_s, pop_s, quality_confidence


def _price_fit_score(place: PlaceItem, cost: CostEstimate) -> tuple[float, float, str]:
    level, source = price_signal(place)
    if level is None:
        return _UNKNOWN_PRICE_FIT, _UNKNOWN_PRICE_CONFIDENCE, PRICE_SOURCE_UNKNOWN
    return _PRICE_FIT[cost][level], _PRICE_SOURCE_CONFIDENCE[source], source


def _first_stop_fit(distance_m: float) -> float:
    """Route fit for the opening stop, from its distance to the searched spot."""
    if distance_m <= _FIRST_STOP_NEAR_M:
        return _FIRST_STOP_ROUTE_FIT
    # 800 m -> 0.66; 1.5 km -> 0.45; 3 km -> 0.27; 6 km -> 0.15
    return _FIRST_STOP_ROUTE_FIT / (
        1.0 + (distance_m - _FIRST_STOP_NEAR_M) / _FIRST_STOP_FALLOFF_M
    )


def _route_fit_score(
    place: PlaceItem,
    prev_lat: float | None,
    prev_lng: float | None,
) -> float:
    if prev_lat is None or prev_lng is None:
        # distance_meters is measured from the searched location.
        return _first_stop_fit(place.distance_meters)

    d = haversine_m(prev_lat, prev_lng, place.lat, place.lng)
    # 1 km away -> 0.5; 0 m -> 1.0; 5 km -> 0.17
    return 1.0 / (1.0 + d / 1_000.0)


def _score_breakdown(
    place: PlaceItem,
    cost: CostEstimate,
    prev_lat: float | None,
    prev_lng: float | None,
    *,
    popularity_cap: int | None = None,
) -> ScoreBreakdown:
    quality, rating_s, pop_s, quality_confidence = _quality_score(place, popularity_cap)
    price_fit, price_confidence, price_source = _price_fit_score(place, cost)
    route_fit = _route_fit_score(place, prev_lat, prev_lng)
    confidence = 0.60 * price_confidence + 0.40 * quality_confidence

    weights = _SCORE_WEIGHTS[cost]
    total = (
        weights["quality"] * quality
        + weights["price_fit"] * price_fit
        + weights["route_fit"] * route_fit
        + weights["confidence"] * confidence
    )
    if is_big_chain(place.name):
        total -= _CHAIN_PENALTY
    if place.intent_rank is not None:
        total += _INTENT_RANK_WEIGHT * max(
            0.0, 1.0 - place.intent_rank / _INTENT_RANK_SPAN
        )
    return ScoreBreakdown(
        total=total,
        quality=quality,
        price_fit=price_fit,
        route_fit=route_fit,
        confidence=confidence,
        rating=rating_s,
        popularity=pop_s,
        price_level=place.price_level,
        price_source=price_source,
    )


def _score(
    place: PlaceItem,
    cost: CostEstimate,
    prev_lat: float | None,
    prev_lng: float | None,
    *,
    popularity_cap: int | None = None,
) -> float:
    return _score_breakdown(
        place, cost, prev_lat, prev_lng, popularity_cap=popularity_cap
    ).total


def _pick(
    candidates: list[PlaceItem],
    cost: CostEstimate,
    prev_lat: float | None,
    prev_lng: float | None,
    used: set[str],
    *,
    popularity_cap: int | None = None,
) -> PlaceItem | None:
    # Prefer unused places; relax if the pool would be empty
    pool = [p for p in candidates if p.provider_id not in used] or list(candidates)
    if not pool:
        return None
    return max(
        pool,
        key=lambda p: _score(p, cost, prev_lat, prev_lng, popularity_cap=popularity_cap),
    )


def _rank_unused(
    candidates: list[PlaceItem],
    cost: CostEstimate,
    prev_lat: float | None,
    prev_lng: float | None,
    used: set[str],
    *,
    popularity_cap: int | None = None,
) -> list[PlaceItem]:
    pool = [p for p in candidates if p.provider_id not in used]
    return sorted(
        pool,
        key=lambda p: _score(p, cost, prev_lat, prev_lng, popularity_cap=popularity_cap),
        reverse=True,
    )


def _split_near(
    ranked: list[PlaceItem],
    cost: CostEstimate,
    prev_lat: float | None,
    prev_lng: float | None,
    *,
    popularity_cap: int | None = None,
) -> tuple[list[PlaceItem], list[PlaceItem]]:
    """A ranked list as (good places near the previous stop, everything else),
    each still in rank order. Near is within walking distance or, when nothing
    good is, within _CLOSE_BY_M. The first part is empty for a first stop and
    wherever nothing near is good enough."""
    if not ranked or prev_lat is None or prev_lng is None:
        return [], ranked

    def score(place: PlaceItem) -> float:
        return _score(place, cost, prev_lat, prev_lng, popularity_cap=popularity_cap)

    floor = score(ranked[0]) - _WALKABLE_SCORE_MARGIN
    fit_floor = _price_fit_score(ranked[0], cost)[0] - _WALKABLE_PRICE_FIT_MARGIN

    def fits_the_budget(place: PlaceItem) -> bool:
        fit, _, source = _price_fit_score(place, cost)
        return source == PRICE_SOURCE_UNKNOWN or fit >= fit_floor

    good = [
        (haversine_m(prev_lat, prev_lng, p.lat, p.lng), p)
        for p in ranked
        if score(p) >= floor and fits_the_budget(p)
    ]
    for reach in (_WALK_THRESHOLD_M, _CLOSE_BY_M):
        near = [p for distance, p in good if distance <= reach]
        if near:
            near_ids = {p.provider_id for p in near}
            return near, [p for p in ranked if p.provider_id not in near_ids]
    return [], ranked


def _variety_shuffle(
    ranked: list[PlaceItem],
    cost: CostEstimate,
    prev_lat: float | None,
    prev_lng: float | None,
    rng: random.Random,
    *,
    popularity_cap: int | None = None,
) -> list[PlaceItem]:
    """Shuffle only the leading near-tied group of an already-ranked list."""
    if len(ranked) < 2:
        return ranked
    scores = [
        _score(p, cost, prev_lat, prev_lng, popularity_cap=popularity_cap)
        for p in ranked
    ]
    from_intent = all(p.intent_rank is not None for p in ranked)
    cutoff = scores[0] - (
        _INTENT_VARIETY_SCORE_EPSILON if from_intent else _VARIETY_SCORE_EPSILON
    )
    group_end = 1
    while group_end < len(ranked) and scores[group_end] >= cutoff:
        group_end += 1
    if group_end <= 1:
        return ranked
    head = ranked[:group_end]
    rng.shuffle(head)
    return head + ranked[group_end:]


# ── why_this_place heuristic ──────────────────────────────────────────────────

# From this many reviews a place is one the whole area knows.
_BIG_PLACE_REVIEWS: int = 5_000

def _why(
    place: PlaceItem,
    cost: CostEstimate | None,
    dist_m: float | None,
    extra_note: str | None = None,
) -> str:
    """One sentence on why a place fits, or "" when there is nothing to add to
    the name and rating shown above it. `extra_note` goes last and must not
    hold a comma: the site splits this sentence on ", "."""
    notes: list[str] = []
    if (
        (place.rating or 0) < 4.3
        and (place.user_ratings_total or 0) >= _BIG_PLACE_REVIEWS
        and not is_big_chain(place.name)
    ):
        # A 4.2 with fifty thousand reviews is picked for being the place
        # everyone knows, and "matches the budget" alone did not say so. Not
        # said of a chain: a McDonald's in a mall has its 5,000 reviews too.
        notes.append("one of the best-known places around here")
    # With no budget given, nothing is said of how the place fits it.
    price_fit, price_source = 0.0, PRICE_SOURCE_UNKNOWN
    if cost is not None:
        price_fit, _, price_source = _price_fit_score(place, cost)
    if price_source != "unknown":
        if price_fit >= 0.9:
            notes.append("matches the budget well")
        elif price_fit <= 0.35:
            notes.append("stretches the budget")
    if dist_m is not None:
        if dist_m <= 600:
            notes.append("just a short walk away")
        elif dist_m <= _WALK_THRESHOLD_M:
            notes.append("an easy walk from the previous stop")
        elif dist_m <= _AREA_REACH_M:
            notes.append("a quick ride from the previous stop")
        else:
            # Mirrored in DISTANCE_NOTES, frontend/src/lib/questBuild.ts.
            notes.append("a longer ride from the previous stop")
    if cost == CostEstimate.splurge and price_fit >= 0.68:
        notes.append("a quality pick for a splurge outing")
    elif cost == CostEstimate.cheap and price_fit >= 0.62:
        notes.append("keeps the budget comfortable")
    if extra_note:
        notes.append(extra_note)
    line = ", ".join(notes)
    return line and f"{line[0].upper()}{line[1:]}."


# ── Time scheduling ───────────────────────────────────────────────────────────

def _add_min(t: time, minutes: int) -> time:
    total = t.hour * 60 + t.minute + minutes
    return time(hour=(total // 60) % 24, minute=total % 60)


def _minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def _parse_hhmm(value: str | None) -> int | None:
    if value is None:
        return None
    parts = value.split(":", 1)
    if len(parts) != 2:
        return None
    hour_raw, minute_raw = parts
    if not (hour_raw.isdigit() and minute_raw.isdigit()):
        return None
    hour = int(hour_raw)
    minute = int(minute_raw)
    if hour < 0 or hour > 23 or minute < 0 or minute > 59:
        return None
    return hour * 60 + minute


def _slot_fits_hours(place: PlaceItem, start: time, end: time) -> bool:
    if place.open_24h_today:
        return True
    return _slot_fits_window(place.opens_today, place.closes_today, start, end)


def _slot_fits_window(
    opens: str | None,
    closes: str | None,
    start: time,
    end: time,
) -> bool:
    """True when [start, end] sits inside one opens–closes window."""
    opens_at = _parse_hhmm(opens)
    closes_at = _parse_hhmm(closes)
    if opens_at is None or closes_at is None:
        return False

    start_min = _minutes(start)
    end_min = _minutes(end)
    if end_min <= start_min:
        end_min += 24 * 60

    if closes_at <= opens_at:
        closes_at += 24 * 60
        if start_min < opens_at:
            start_min += 24 * 60
            if end_min <= start_min:
                end_min += 24 * 60

    return opens_at <= start_min and end_min <= closes_at


def _mood_reject_rule(
    place: PlaceItem,
    occasion: Occasion,
    start: time,
) -> str | None:
    # Never a temple, mosque, church or the like, for any outing at any hour.
    if is_place_of_worship(place.name, place.primary_type, place.types):
        return "mood_type"
    if occasion == Occasion.date and _DATE_NAME_DENYLIST_RE.search(place.name):
        return "mood_name"
    return None


def _hours_reject_rule(place: PlaceItem, start: time, end: time) -> str | None:
    if place.open_24h_today:
        return None
    if _parse_hhmm(place.opens_today) is None or _parse_hhmm(place.closes_today) is None:
        return "hours_unknown"
    if not _slot_fits_hours(place, start, end):
        return "hours_closed"
    return None


def _window_for_slot(
    hours: PlaceHours,
    start: time,
    end: time,
) -> tuple[str | None, str | None]:
    """The opening window that applies to a visit at [start, end].

    Many places close for part of the day — restaurants between lunch and
    dinner, parks from mid-morning to late afternoon. Judging an evening slot
    against the day's first window would call all of them closed, so pick the
    window the slot actually falls in. When none fits, the first window is
    returned and the slot is rejected as closed downstream.
    """
    for opens, closes in hours.windows:
        if _slot_fits_window(opens, closes, start, end):
            return opens, closes
    return hours.opens_today, hours.closes_today


def _wait_for_meal_hour(arrive: time, not_before: time | None, max_wait_min: int) -> int:
    """Minutes to hold a stop so it starts at `not_before`, up to the limit."""
    if not_before is None or max_wait_min <= 0:
        return 0
    gap = _minutes(not_before) - _minutes(arrive)
    # A negative gap is "already past the hour"; a huge one means the clock
    # wrapped past midnight, which is past the hour too.
    if gap <= 0 or gap > 12 * 60:
        return 0
    return min(gap, max_wait_min)


def _linger_room(
    place: PlaceItem,
    start: time,
    end: time,
    limit: int = _LINGER_MAX_MIN,
) -> int:
    """How much longer a visit can run before the place closes, in minutes.

    Capped at `limit`. Unknown hours do not hold a plan back, the same as
    everywhere else: they count as room to stay.
    """
    if place.open_24h_today:
        return limit
    if _parse_hhmm(place.opens_today) is None or _parse_hhmm(place.closes_today) is None:
        return limit
    for extra in range(limit, 0, -_LINGER_STEP_MIN):
        if _slot_fits_hours(place, start, _add_min(end, extra)):
            return extra
    return 0


# ── Midnight on New Year's Eve ────────────────────────────────────────────────
# A night out on 31 December that ended at 23:00 would send everyone home an
# hour before the only moment of it that matters. A date or a friends night
# that evening ends at a bar (quest_templates.NEW_YEARS_EVE_PLANS), and the bar
# is held until a quarter past midnight, or to midnight itself when it shuts
# before that. The usual weekly hours are all that is known: a place with no
# hours listed is not held, since nothing says it is open then.
_COUNTDOWN_OCCASIONS = frozenset({Occasion.date, Occasion.friends})
_COUNTDOWN_HOLD_UNTIL_MIN: tuple[int, ...] = (24 * 60 + 15, 24 * 60)
# The most a bar is held beyond the time it usually takes. From further away
# than this midnight is out of reach, and the plan ends when it ends.
_COUNTDOWN_MAX_HOLD_MIN: int = 210
# What comes before the bar is over by a quarter to twelve, to be there in time.
_COUNTDOWN_LEAVE_BY_MIN: int = 24 * 60 - 15


# Where people are at midnight: a plain restaurant is only what a drinks stop
# settles for.
_LATE_NIGHT_TYPES = frozenset({"bar", "night_club"})


def _is_countdown(day: date | None, occasion: Occasion, plan_part: DayPart) -> bool:
    """Whether this plan is a night out that should see midnight."""
    return (
        day is not None
        and (day.month, day.day) == (12, 31)
        and occasion in _COUNTDOWN_OCCASIONS
        and plan_part is DayPart.night
    )


def _over_before_midnight(tmpl: TemplateStop, begins: time, start_min: int) -> bool:
    """Whether a stop that begins now ends in time to be at the bar for
    midnight. `start_min` is as in _is_bar_to_stay_at."""
    at = _minutes(begins)
    return at >= start_min and at + _DWELL.get(tmpl.category, 30) <= _COUNTDOWN_LEAVE_BY_MIN


def _is_bar_to_stay_at(tmpl: TemplateStop, last: Stop, start_min: int) -> bool:
    """Whether the plan's last stop can run longer than usual: a bar, with
    hours to go by, that the plan has not already carried past midnight.
    `start_min`: when the plan starts, so that a time before it is one after
    midnight."""
    place = last.place
    # A stop for drinks that had to settle for a plain restaurant is not
    # somewhere to spend four hours.
    a_bar = tmpl.role == "drinks" and (
        tmpl.suits(place.name, place.primary_type, place.types) or "bar" in (place.types or [])
    )
    hours_known = place.open_24h_today or _parse_hhmm(place.closes_today) is not None
    begins, ends = _minutes(last.time_block_start), _minutes(last.time_block_end)
    return a_bar and hours_known and begins >= start_min and not 0 < ends < begins


def _held_for_midnight(tmpl: TemplateStop, last: Stop, start_min: int) -> Stop:
    """The plan's last stop, running on past midnight when it is a bar that is
    open then, and as it was when it is not."""
    if not _is_bar_to_stay_at(tmpl, last, start_min):
        return last
    place = last.place
    begins, ends = _minutes(last.time_block_start), _minutes(last.time_block_end) or 24 * 60
    longest = _dwell_for(tmpl, place) + _COUNTDOWN_MAX_HOLD_MIN
    for until in _COUNTDOWN_HOLD_UNTIL_MIN:
        extra = until - ends
        if extra <= 0 or until - begins > longest:
            continue
        if _linger_room(place, last.time_block_start, last.time_block_end, extra) == extra:
            logger.info("quest_held_for_midnight minutes=%d", extra)
            return last.model_copy(
                update={"time_block_end": _add_min(last.time_block_end, extra)}
            )
    return last


# ── The end of a friends night ────────────────────────────────────────────────
# "A Big Night Out" was dinner at 20:00, 45 minutes at a bar and home by 22:18
# (23 Dec 2026). Friends who end an evening at a bar stay for up to two hours,
# until 23:30 at the latest and never past closing time. It adds no stop to the
# number that was asked for, and no search.
_LAST_BAR_MIN: int = 120
_LAST_BAR_UNTIL_MIN: int = 23 * 60 + 30
# Not worth changing a plan for less than this.
_LAST_BAR_MIN_EXTRA: int = 15
# A bar that would shut on them more than this much too soon gives way to one
# that would not, of those already found.
_LAST_BAR_SHUTS_EARLY_MIN: int = 30
# A place to go on to from there has to be open for this long at the least.
_WORTH_GOING_MIN: int = 30


class _OpenTo(NamedTuple):
    """How late a place has to be open for a stop there to be the one wanted:
    to this minute of the day, or for this long if that is sooner."""

    until_min: int
    or_for_min: int | None = None
    # Whether one more search may be spent on finding such a place.
    worth_a_search: bool = False

    def end(self, start: time, usual_end: time, plan_start_min: int) -> time:
        """The time a visit from `start` has to be open to. A visit that runs
        past midnight as it is, or begins after it, has only itself to fit."""
        begins, ends = _minutes(start), _minutes(usual_end)
        if not plan_start_min <= begins < ends:
            return usual_end
        wanted = self.until_min
        if self.or_for_min is not None:
            wanted = min(wanted, begins + self.or_for_min)
        return _add_min(time(0, 0), max(ends, wanted))


_OPEN_TO_MIDNIGHT = _OpenTo(until_min=24 * 60, worth_a_search=True)
_OPEN_FOR_THE_LAST_BAR = _OpenTo(
    until_min=_LAST_BAR_UNTIL_MIN - _LAST_BAR_SHUTS_EARLY_MIN,
    or_for_min=_LAST_BAR_MIN - _LAST_BAR_SHUTS_EARLY_MIN,
)


def _held_late(tmpl: TemplateStop, last: Stop, start_min: int) -> Stop:
    """A friends night's last stop, running on when it is a bar that is open,
    and as it was when it is not."""
    if not _is_bar_to_stay_at(tmpl, last, start_min):
        return last
    begins, ends = _minutes(last.time_block_start), _minutes(last.time_block_end) or 24 * 60
    wanted = min(begins + _LAST_BAR_MIN, _LAST_BAR_UNTIL_MIN) - ends
    if wanted < _LAST_BAR_MIN_EXTRA:
        return last
    extra = _linger_room(last.place, last.time_block_start, last.time_block_end, wanted)
    if extra < _LAST_BAR_MIN_EXTRA:
        return last
    logger.info("quest_last_bar_held minutes=%d", extra)
    return last.model_copy(update={"time_block_end": _add_min(last.time_block_end, extra)})


def _open_from(place: PlaceItem, calendar: _Calendar, start: time, minutes: int) -> bool:
    """Whether a place is open from `start` for that long, by its usual hours.
    None are looked up: a place without any counts as open."""
    periods, weekday_g = place.opening_periods, calendar.weekday_g(place, start)
    return (
        not periods
        or hours_for_weekday(periods, weekday_g).open_24h_today
        or _week_window(periods, weekday_g, start, _add_min(start, minutes)) is not None
    )


def _stay_at_bar(place: PlaceItem, calendar: _Calendar, start: time, stay_min: int) -> int:
    """How long to stay at a bar that is swapped in for the one an evening
    ended at: as long as at that one, or until this one shuts, but its usual
    length at the least."""
    usual = min(stay_min, _DWELL[StopCategory.bar])
    return next(
        (
            stay for stay in range(stay_min, usual, -_LINGER_STEP_MIN)
            if _open_from(place, calendar, start, stay)
        ),
        usual,
    )


def _still_open(
    places: Sequence[PlaceItem], last: Stop, calendar: _Calendar, stay_min: int
) -> list[PlaceItem]:
    """The places to go on to when a night out is over, in the order they came.
    That can be at 23:30, when much has shut: a place that has is left out, and
    one that is about to comes after the others."""

    def _open_for(place: PlaceItem, minutes: int) -> bool:
        away_m = haversine_m(last.place.lat, last.place.lng, place.lat, place.lng)
        there = _add_min(last.time_block_end, _travel_time(away_m)[0])
        return _open_from(place, calendar, there, minutes)

    worth_going = [p for p in places if _open_for(p, _WORTH_GOING_MIN)]
    return sorted(worth_going, key=lambda p: not _open_for(p, stay_min))


# Open ground with no gate. Google lists no hours for most beaches, seafronts
# and squares, and "hours unknown" kept Juhu Beach and Elliot's Beach behind
# any pocket park that lists its own. They count as open; the plan still only
# sends anyone there in daylight (see DAYLIGHT_TYPES).
_NO_GATE_PRIMARY_TYPES = frozenset({
    "beach", "plaza", "scenic_spot", "lake", "river", "marina", "bridge", "woods",
})


def _has_no_gate(place: PlaceItem) -> bool:
    return (place.primary_type or "").casefold() in _NO_GATE_PRIMARY_TYPES


async def _with_hours(
    place: PlaceItem,
    service: NearbyPlacesService,
    weekday_g: int,
    start: time,
    end: time,
    hours_memo: dict[str, PlaceHours] | None = None,
) -> tuple[PlaceItem, str | None]:
    """The place with the hours that apply to a visit at [start, end] on
    `weekday_g`, and the hours rule it breaks (None when it is open)."""
    if place.opening_periods is not None:
        # The search brought the week's hours: no call. An empty list is a
        # place Google lists no hours for, and a lookup would say the same.
        hours = hours_for_weekday(place.opening_periods, weekday_g)
        window = _week_window(place.opening_periods, weekday_g, start, end)
        if hours.open_24h_today:
            rule = None
            opens, closes = None, None
        elif window is not None:
            rule = None
            opens, closes = window
        elif not place.opening_periods and _has_no_gate(place):
            rule = None
            opens, closes = None, None
        else:
            rule = "hours_unknown" if not place.opening_periods else "hours_closed"
            opens, closes = hours.opens_today, hours.closes_today
        return place.model_copy(update={
            "opens_today": opens,
            "closes_today": closes,
            "open_24h_today": hours.open_24h_today,
        }), rule
    # The fallback: a place whose search did not ask for hours (the legacy
    # API). A place can be looked at more than once in a request (both passes
    # over a stop, or two stops searching the same type). Each lookup is a
    # paid call, so the answer is kept for the length of the request.
    memo_key = f"{place.provider_id}:{weekday_g}"
    hours = hours_memo.get(memo_key) if hours_memo is not None else None
    if hours is None:
        logger.info("place_hours_fallback lookup=details")
        try:
            hours = await service.get_place_hours(place.provider_id, weekday_g)
        except Exception as exc:
            logger.warning(
                "place_hours_lookup_failed err_type=%s",
                exc.__class__.__name__,
            )
            return place, _hours_reject_rule(place, start, end)
        if hours_memo is not None:
            hours_memo[memo_key] = hours
    opens, closes = _window_for_slot(hours, start, end)
    looked_up = place.model_copy(update={
        "opens_today": opens,
        "closes_today": closes,
        "open_24h_today": hours.open_24h_today,
    })
    rule = _hours_reject_rule(looked_up, start, end)
    if rule == "hours_unknown" and _has_no_gate(place):
        rule = None
    return looked_up, rule


_WEEK_MIN = 7 * 24 * 60


def _week_window(
    periods: list[dict] | tuple[dict, ...],
    weekday_g: int,
    start: time,
    end: time,
) -> tuple[str, str] | None:
    """The opening period a visit on `weekday_g` from `start` to `end` falls
    inside, as ("HH:MM", "HH:MM"), or None when the place is shut for it.

    Worked in minutes of the week, so a period knows its day: a bar open
    Friday 18:00 to Saturday 02:00 covers 00:30 on Saturday and not 00:30 on
    Friday, which a bare "18:00-02:00" cannot tell apart.
    """
    visit_start = weekday_g * 1440 + _minutes(start)
    length = (_minutes(end) - _minutes(start)) % 1440
    visit_end = visit_start + length
    for period in periods:
        opn = period.get("open") or {}
        close = period.get("close") or {}
        open_min = _parse_hhmm(_hhmm(opn.get("time")))
        close_min = _parse_hhmm(_hhmm(close.get("time"))) if close else None
        if open_min is None or close_min is None:
            continue
        o = int(opn.get("day") or 0) * 1440 + open_min
        c = int(close.get("day") or 0) * 1440 + close_min
        if c <= o:
            c += _WEEK_MIN
        for shift in (0, _WEEK_MIN):
            if o <= visit_start + shift and visit_end + shift <= c:
                return _hhmm(opn.get("time")), _hhmm(close.get("time"))
    return None


def _hhmm(g_time: object) -> str | None:
    text = str(g_time or "")
    if len(text) != 4 or not text.isdigit():
        return None
    return f"{text[:2]}:{text[2:]}"


def _check_limit(ranked: list[PlaceItem]) -> int:
    """How many of a stop's ranked candidates to try.

    All of them when every one carries its hours from the search, since
    trying one then costs nothing; otherwise _VIABILITY_CHECK_LIMIT, which
    bounds the paid hours lookups.
    """
    if all(place.opening_periods is not None for place in ranked):
        return len(ranked)
    return _VIABILITY_CHECK_LIMIT


def _film_ends_after(
    tmpl: TemplateStop, place: PlaceItem, start: time, end: time, limit_min: int
) -> bool:
    """Whether this stop is a film that would end after `limit_min` minutes
    into the day. An end before the start is an end after midnight."""
    if _dwell_for(tmpl, place) != FILM_MINUTES:
        return False
    ends = _minutes(end)
    return ends < _minutes(start) or ends > limit_min


async def _pick_viable_candidate(
    candidates: list[PlaceItem],
    *,
    tmpl: TemplateStop,
    service: NearbyPlacesService,
    calendar: _Calendar,
    occasion: Occasion,
    cost: CostEstimate,
    cursor: time,
    prev_lat: float | None,
    prev_lng: float | None,
    used: set[str],
    requested_place_type: str,
    rng: random.Random | None = None,
    seen: frozenset[str] = frozenset(),
    popularity_cap: int | None = None,
    not_before: time | None = None,
    max_wait_min: int = 0,
    strict: bool = False,
    hours_memo: dict[str, PlaceHours] | None = None,
    others_wanted: int = 0,
    max_hop_m: float | None = None,
    films_end_by_min: int | None = None,
    open_to: _OpenTo | None = None,
) -> _CandidatePick | None:
    """The best candidate that can actually be visited at this point in the plan.

    max_hop_m: a place further than this from the stop before it is passed
    over. films_end_by_min: so is a film that would end after this minute of
    the day. Both are the plain rules of PLAN_NEAR_AND_EARLY; neither is
    applied unless given.

    open_to: a place counts only when it is open from the start of the visit
    until then, not just for the visit's usual length.

    others_wanted: also return up to this many other candidates that pass the
    same checks, for the plan review to choose from. Only places whose hours
    came with the search are looked at, so this never costs a call.

    not_before / max_wait_min: hold the stop until a meal hour, by at most
    this many minutes (see _MEAL_NOT_BEFORE).
    strict: only a candidate that passes every check counts; the last-resort
    fallbacks below are not offered. Used for the first pass over a stop's
    fallback types, so that a clean pick from a later type beats a
    compromised pick from an earlier one.
    """
    # Recently-seen places (from the user's past quests) are avoided only
    # while fresh options exist — variety never costs a stop.
    ranked = _rank_unused(
        candidates, cost, prev_lat, prev_lng, used | seen, popularity_cap=popularity_cap
    )
    if not ranked and seen:
        ranked = _rank_unused(
            candidates, cost, prev_lat, prev_lng, used, popularity_cap=popularity_cap
        )
    near, far = _split_near(
        ranked, cost, prev_lat, prev_lng, popularity_cap=popularity_cap
    )
    if rng is not None:
        near, far = (
            _variety_shuffle(
                part, cost, prev_lat, prev_lng, rng, popularity_cap=popularity_cap
            )
            for part in (near, far)
        )
    ranked = near + far
    drop_counts: Counter[str] = Counter()
    if len(ranked) < len(candidates):
        drop_counts["already_used"] = len(candidates) - len(ranked)
    price_known = sum(1 for p in ranked if price_signal(p).source != PRICE_SOURCE_UNKNOWN)

    # Weaker candidates kept aside and used only if every clean candidate
    # falls through: budget-fit places with unknown hours first (the budget
    # promise outranks hours certainty), then over-budget-but-open places.
    unknown_hours_fallback: _CandidatePick | None = None
    over_budget_fallback: _CandidatePick | None = None

    check_limit = _check_limit(ranked)
    for place in ranked[:check_limit]:
        dist_m = (
            haversine_m(prev_lat, prev_lng, place.lat, place.lng)
            if prev_lat is not None and prev_lng is not None
            else None
        )
        travel_minutes = _travel_time(dist_m)[0] if dist_m is not None else 0
        arrive = _add_min(cursor, travel_minutes)
        wait_min = _wait_for_meal_hour(arrive, not_before, max_wait_min)
        start = _add_min(arrive, wait_min)
        end = _add_min(start, _dwell_for(tmpl, place))

        mood_rule = _mood_reject_rule(place, occasion, start)
        if mood_rule is not None:
            drop_counts[mood_rule] += 1
            continue

        if (
            dist_m is not None
            and dist_m > _MAX_HOP_OUT_M
            and place.distance_meters > _AREA_REACH_M
        ):
            drop_counts["too_far"] += 1
            continue

        if max_hop_m is not None and dist_m is not None and dist_m > max_hop_m:
            drop_counts["long_ride"] += 1
            continue

        if films_end_by_min is not None and _film_ends_after(
            tmpl, place, start, end, films_end_by_min
        ):
            drop_counts["film_ends_late"] += 1
            continue

        over_budget = (
            cost == CostEstimate.cheap
            and (level := price_signal(place).level) is not None
            and level >= _CHEAP_REJECT_MIN_PRICE_LEVEL
        )
        # An over-budget place is only ever a fallback, so once one is held
        # (or none is wanted) its hours are not worth checking.
        if over_budget and (strict or over_budget_fallback is not None):
            drop_counts["over_budget"] += 1
            continue

        place_with_hours, hours_rule = await _with_hours(
            place,
            service,
            calendar.weekday_g(place, start),
            start,
            end if open_to is None else open_to.end(start, end, calendar.start_min),
            hours_memo,
        )
        candidate = _CandidatePick(
            place=place_with_hours,
            dist_from_prev_m=dist_m,
            start=start,
            end=end,
            wait_min=wait_min,
        )
        if hours_rule == "hours_unknown" and not over_budget:
            drop_counts[hours_rule] += 1
            if unknown_hours_fallback is None:
                unknown_hours_fallback = candidate
            continue
        if hours_rule is not None:
            drop_counts[hours_rule] += 1
            continue

        if over_budget:
            drop_counts["over_budget"] += 1
            over_budget_fallback = candidate
            continue

        logger.info(
            "quest_candidate_viability type=%s category=%s checked=%d selected=true "
            "price_known=%d/%d drops=%s strict=%s",
            requested_place_type,
            tmpl.category.value,
            min(len(ranked), check_limit),
            price_known,
            len(ranked),
            {rule: int(drop_counts.get(rule, 0)) for rule in _VIABILITY_RULES},
            strict,
        )
        if others_wanted > 0:
            others: list[PlaceItem] = []
            # About as near as the pick, and about as well rated: the review
            # chooses among these by what it knows of them, and a better-known
            # place a ride away is not a better stop.
            picked_m = candidate.dist_from_prev_m
            if picked_m is None:
                picked_m = place.distance_meters
            reach_m = max(picked_m + _SWAP_EXTRA_M, _WALK_THRESHOLD_M)
            rating_floor = round((place.rating or 0.0) - _SWAP_MAX_RATING_DROP, 2)
            for other in ranked[:check_limit]:
                if len(others) >= others_wanted:
                    break
                # No hours from the search would mean a paid lookup: left out.
                if other.provider_id == place.provider_id or other.opening_periods is None:
                    continue
                o_dist = (
                    haversine_m(prev_lat, prev_lng, other.lat, other.lng)
                    if prev_lat is not None and prev_lng is not None
                    else None
                )
                if (o_dist if o_dist is not None else other.distance_meters) > reach_m:
                    continue
                if (other.rating or 0.0) < rating_floor:
                    continue
                o_start = _add_min(cursor, _travel_time(o_dist)[0] if o_dist is not None else 0)
                o_start = _add_min(o_start, _wait_for_meal_hour(o_start, not_before, max_wait_min))
                o_end = _add_min(o_start, _dwell_for(tmpl, other))
                if _mood_reject_rule(other, occasion, o_start) is not None:
                    continue
                if (
                    o_dist is not None
                    and o_dist > _MAX_HOP_OUT_M
                    and other.distance_meters > _AREA_REACH_M
                ):
                    continue
                if not _fits_budget_outright(other, cost):
                    continue
                other_with_hours, o_rule = await _with_hours(
                    other, service, calendar.weekday_g(other, o_start), o_start, o_end, hours_memo
                )
                if o_rule is None:
                    others.append(other_with_hours)
            candidate = candidate._replace(others=tuple(others))
        return candidate

    fallback = None if strict else (unknown_hours_fallback or over_budget_fallback)
    if fallback is unknown_hours_fallback and fallback is not None:
        selected_label = "hours_unknown_fallback"
    elif fallback is not None:
        selected_label = "over_budget_fallback"
    else:
        selected_label = "false"
    logger.info(
        "quest_candidate_viability type=%s category=%s checked=%d selected=%s "
        "price_known=%d/%d drops=%s strict=%s",
        requested_place_type,
        tmpl.category.value,
        min(len(ranked), check_limit),
        selected_label,
        price_known,
        len(ranked),
        {rule: int(drop_counts.get(rule, 0)) for rule in _VIABILITY_RULES},
        strict,
    )
    return fallback


class _Slot(NamedTuple):
    tmpl: TemplateStop
    place: PlaceItem
    dist_from_prev_m: float | None
    # Minutes spent here: the category's usual dwell, plus any time spent
    # waiting here for the next stop's meal hour.
    dwell_min: int
    start: time
    end: time
    # Other places this stop could have been (see _CandidatePick.others).
    others: tuple[PlaceItem, ...] = ()
    # Something to know about it, for the end of its line (see _why).
    note: str | None = None


def _no_splurge(plan: Sequence[_Slot]) -> bool:
    """Whether a splurge was asked for and the plan's dinner is not one."""
    return any(slot.tmpl.splurge and not _is_splurge_table(slot.place) for slot in plan)


class _Opening(NamedTuple):
    """A way to begin a plan. With a `lead` it is taken only if that stop can
    be filled; `stops` come after it, and `spares` make up for any of them."""

    starts: tuple[int, int]
    lead: TemplateStop | None
    stops: tuple[TemplateStop, ...]
    spares: tuple[TemplateStop, ...]

    def with_splurge_dinner(self) -> _Opening:
        """The same, with the dinner to be a splurge."""

        def _dearer(tmpl: TemplateStop | None) -> TemplateStop | None:
            if tmpl is DINNER:
                return SPLURGE_DINNER
            if tmpl is not None and tmpl.move is not None and tmpl.family is DINNER_FAMILY:
                # A card's dinner, which has something to do at it.
                return replace(tmpl, splurge=True)
            return tmpl

        return self._replace(
            lead=_dearer(self.lead),
            stops=tuple(map(_dearer, self.stops)),
            spares=tuple(map(_dearer, self.spares)),
        )


# What a card is about is not open yet at every hour someone may choose. A
# morning is not turned away for that: the quest is tried at each half hour
# after the time that was asked for, up to midday.
_CARD_WAIT_STEP_MIN: int = 30
_CARD_WAITS_UNTIL_MIN: int = 12 * 60
# With fewer stops there is nothing to play.
_CARD_MIN_STOPS: int = 2


def _card_openings(
    card: QuestCard, start_min: int, *, splurge_dinner: bool
) -> list[list[_Opening]]:
    """The ways to play a card, best first, each as the ways to begin it. All
    of those have a first stop that it cannot do without."""
    ways: list[list[_Opening]] = []
    for way in ways_to_play(card, start_min):
        times = [max(start_min, way.starts_from)]
        if isinstance(way.lead, KeyStop):
            next_mark = (times[0] // _CARD_WAIT_STEP_MIN + 1) * _CARD_WAIT_STEP_MIN
            times += range(next_mark, _CARD_WAITS_UNTIL_MIN + 1, _CARD_WAIT_STEP_MIN)
        openings = [_Opening(divmod(at, 60), way.lead, way.then, ()) for at in times]
        if splurge_dinner:
            openings = [opening.with_splurge_dinner() for opening in openings]
        ways.append(openings)
    return ways


def _openings_after_dark(
    usual: _Opening,
    occasion: Occasion,
    wanted: int,
    *,
    start_min: int,
    meal_min: int,
    dark_from_min: int,
) -> list[_Opening]:
    """The ways to begin an evening whose walk or park would run into the
    dark, best first. None when its usual one would not. The last of them is
    dinner, at its own hour."""

    def _in_the_light(*stops: TemplateStop) -> bool:
        if (outdoors := _last_outdoors(stops, start_min, meal_min)) is None:
            return True
        begins, ends = outdoors
        return ends - dark_from_min <= _DARK_SHARE_OF_A_WALK * (ends - begins)

    usual_stops = (usual.lead, *usual.stops) if usual.lead is not None else usual.stops
    if _in_the_light(*usual_stops):
        return []
    logger.info("quest_dark_evening occasion=%s stops=%d", occasion.value, wanted)
    evening = DARK_EVENINGS[occasion]
    after, spares = evening.rest.stops(wanted - 1), evening.rest.spares(wanted - 1)

    def _suits(lead: TemplateStop) -> bool:
        if OPEN_AIR_TYPES.issuperset(lead.places_types):
            return start_min + _SUNSET_STAY_MIN <= dark_from_min
        return _in_the_light(lead, *after)

    def _starts(first: TemplateStop) -> tuple[int, int]:
        earliest = {"meal": meal_min, "coffee": meal_min - _COFFEE_BEFORE_DINNER_MIN}
        return divmod(max(start_min, earliest.get(first.role, start_min)), 60)

    # The usual first stop, where it is only a later one that would be in the
    # dark: a family's second park, after an hour of daylight in the first.
    ways = [
        _Opening(_starts(lead), lead, after, spares)
        for lead in (usual_stops[0], *evening.openers)
        if _suits(lead)
    ]
    whole, spares = evening.rest.stops(wanted), evening.rest.spares(wanted)
    if whole[0].role != "meal":
        ways.append(_Opening(_starts(whole[0]), whole[0], whole[1:], spares))
        whole = whole[1:]
    ways.append(_Opening(_starts(whole[0]), None, whole, spares))
    return ways


class _CandidatePick(NamedTuple):
    place: PlaceItem
    dist_from_prev_m: float | None
    start: time
    end: time
    # Minutes the previous stop has to run longer so this one starts at `start`.
    wait_min: int = 0
    # Other candidates that passed the same checks, when they were asked for.
    others: tuple[PlaceItem, ...] = ()


def _intent_query(tmpl: TemplateStop, req: QuestGenerationRequest) -> str | None:
    """The Text Search phrase for this stop, or None to search by type."""
    if tmpl.phrase is not None:
        return tmpl.phrase
    if tmpl.role != "meal":
        return None
    if tmpl.splurge and req.occasion in _SPLURGE_DINNER_QUERIES:
        return _SPLURGE_DINNER_QUERIES[req.occasion]
    meal = "dinner" if tmpl.family is DINNER_FAMILY else "lunch"
    queries = _INTENT_QUERIES.get((req.occasion, meal))
    return queries.get(req.cost_estimate) if queries else None


def _intent_usable(
    tmpl: TemplateStop, req: QuestGenerationRequest, places: list[PlaceItem]
) -> tuple[int, int]:
    """How many of these the stop could take, and how many it needs for them
    to do. Places from someone's recent plans are left out, so that the next
    one is not the same; not a splurge table, which an area has few of."""
    usable = sum(
        1 for p in places
        if tmpl.suits(p.name, p.primary_type, p.types)
        and (
            p.provider_id not in req.exclude_place_ids
            or (tmpl.splurge and _is_splurge_table(p))
        )
    )
    return usable, _INTENT_MIN_USABLE_SPLURGE if tmpl.splurge else _INTENT_MIN_USABLE


def _held_to(tmpl: TemplateStop, place_type: str) -> str | None:
    """The one type a stop's search by intent is held to, if any. A stop with
    a phrase of its own says which."""
    return place_type if tmpl.phrase is None else tmpl.phrase_type


def _shops_wanted(tmpl: TemplateStop) -> frozenset[str]:
    """The kinds of shop a stop's own phrase asks for: ice cream, books."""
    return frozenset() if tmpl.phrase is None else tmpl.family.primary


# A search by intent, by what it asked for: remembered while one plan is made.
_IntentMemo = dict[tuple[str, str, str | None, float], list[PlaceItem]]


async def _by_intent(
    service: NearbyPlacesService,
    memo: _IntentMemo | None,
    *,
    location: str,
    text: str,
    place_type: str | None,
    max_distance_m: float,
    shops: frozenset[str] = frozenset(),
) -> list[PlaceItem]:
    """One paid Text Search, or its answer from earlier in this plan. A plan
    is put together more than once when a text model has a say in it (see
    plan_ai.py), and the service does not remember these searches itself."""
    key = (location, text, place_type, max_distance_m)
    if memo is not None and key in memo:
        return memo[key]
    found = await service.search_by_intent(
        location=location,
        text=text,
        place_type=place_type,
        max_distance_m=max_distance_m,
        shops=shops,
    )
    if memo is not None:
        memo[key] = found
    return found


async def _intent_candidates(
    service: NearbyPlacesService,
    tmpl: TemplateStop,
    req: QuestGenerationRequest,
    place_type: str,
    memo: _IntentMemo | None = None,
) -> list[PlaceItem] | None:
    """Strong places for a meal from a search by intent, or None when the
    stop should search by type as before (no phrase for it, a failed search,
    or too few usable places)."""
    query = _intent_query(tmpl, req)
    if query is None:
        return None
    try:
        found = await _by_intent(
            service,
            memo,
            location=req.location,
            text=query,
            place_type=_held_to(tmpl, place_type),
            max_distance_m=_INTENT_MAX_DISTANCE_M,
            shops=_shops_wanted(tmpl),
        )
    except PlacesProviderError as exc:
        logger.warning("intent_search_failed err_type=%s", exc.__class__.__name__)
        return None
    strong = [p for p in found if _is_strong(p)]
    usable, needed = _intent_usable(tmpl, req, strong)
    if usable < needed:
        logger.info(
            "intent_search_fallback role=%s found=%d usable=%d",
            tmpl.role, len(found), usable,
        )
        return None
    logger.info("intent_search_used role=%s usable=%d", tmpl.role, usable)
    return strong


async def _search_on_foot(
    service: NearbyPlacesService,
    tmpl: TemplateStop,
    req: QuestGenerationRequest,
    place_type: str,
    lat: float,
    lng: float,
    *,
    by_intent: bool,
    memo: _IntentMemo | None = None,
    reach_m: float = _WALK_THRESHOLD_M,
) -> list[PlaceItem]:
    """Strong places within walking distance of the previous stop (or within
    `reach_m` of it), found the way the stop's first search found its own.
    Empty when the search fails: the farther places are still there to choose
    from."""
    here = f"{lat},{lng}"
    if by_intent and (query := _intent_query(tmpl, req)) is not None:
        try:
            found = await _by_intent(
                service,
                memo,
                location=here,
                text=query,
                place_type=_held_to(tmpl, place_type),
                max_distance_m=reach_m,
                shops=_shops_wanted(tmpl),
            )
        except PlacesProviderError as exc:
            logger.warning("walkable_search_failed err_type=%s", exc.__class__.__name__)
            return []
    else:
        found = await _search_tier(service, here, place_type, int(reach_m)) or []
    strong = [p for p in found if _is_strong(p)]
    logger.info("walkable_search role=%s strong=%d", tmpl.role, len(strong))
    return strong


# How far a kilometre sets a place back for the stop a card is about, in
# places on Google's list: the one that suits best is worth a ride, and not
# one across the city past others as good.
_KEY_STOP_RANKS_PER_KM: float = 2.0
# What it counts for not to be the kind that stop likes best: five kilometres.
_KEY_STOP_SECOND_CHOICE: float = 10.0


async def key_stop_places(
    service: NearbyPlacesService,
    tmpl: KeyStop,
    location: str,
    memo: _IntentMemo | None = None,
) -> list[PlaceItem]:
    """The places a card's own stop can be, best first, by one Text Search.
    Whether one is open is not looked at. Raises PlacesProviderError."""
    found = await _by_intent(
        service,
        memo,
        location=location,
        text=tmpl.phrase or "",
        place_type=tmpl.phrase_type,
        max_distance_m=tmpl.reach_m,
        shops=_shops_wanted(tmpl),
    )
    good = [
        p for p in found
        if (p.rating or 0.0) >= tmpl.min_rating
        and (p.user_ratings_total or 0) >= tmpl.min_reviews
        and tmpl.suits(p.name, p.primary_type, p.types)
        and not is_place_of_worship(p.name, p.primary_type, p.types)
    ]

    def _set_back(place: PlaceItem) -> float:
        liked = tmpl.first_choice is None or tmpl.first_choice(
            place.name, frozenset(place.types or ())
        )
        return (
            (place.intent_rank or 0)
            + _KEY_STOP_RANKS_PER_KM * place.distance_meters / 1_000.0
            + (0.0 if liked else _KEY_STOP_SECOND_CHOICE)
        )

    logger.info("key_stop_search role=%s found=%d good=%d", tmpl.role, len(found), len(good))
    return sorted(good, key=_set_back)


# From this far on, a visitor is told how far a card's first stop is from the
# area they typed.
_WORTH_SAYING_HOW_FAR_M: float = 2_000.0


def _how_far_note(place: PlaceItem, where: str) -> str | None:
    if place.distance_meters < _WORTH_SAYING_HOW_FAR_M:
        return None
    # No comma: see _why.
    return f"about {round(place.distance_meters / 1_000)} km from {_short_area(where)}"


# An evening out begins about here, and runs past midnight.
_EVENING_FROM_MIN: int = 17 * 60
_EVENING_UNTIL_MIN: int = 5 * 60


def another_outlet(place: PlaceItem, others: Iterable[PlaceItem]) -> bool:
    """Whether a place is one more outlet of a brand among `others`: a date was
    coffee at Cafe Niloufer Himayatnagar, dinner, and dessert at Cafe Niloufer
    Hyderabad (26 Dec 2026). Sights and open ground are not brands: a fort and
    the museum named after it are two places."""
    if searched_under(place.primary_type) is not None:
        return False
    return any(
        searched_under(other.primary_type) is None
        and same_brand(place.name, place.address, other.name, other.address)
        for other in others
    )


def _wrong_for_the_night(
    place: PlaceItem, tmpl: TemplateStop, occasion: Occasion, start: time
) -> bool:
    """A yoga or wellness centre that also serves food, for the food or drink
    of an evening with friends or a date. By day, alone or with family it is a
    place to eat like any other."""
    if tmpl.role not in FOOD_ROLES or occasion not in (Occasion.friends, Occasion.date):
        return False
    evening = not _EVENING_UNTIL_MIN <= _minutes(start) < _EVENING_FROM_MIN
    return evening and is_wellness_centre(place.types)


async def _fill_stop(
    tmpl: TemplateStop,
    place_types: tuple[str, ...],
    *,
    req: QuestGenerationRequest,
    service: NearbyPlacesService,
    calendar: _Calendar,
    cursor: time,
    prev_lat: float | None,
    prev_lng: float | None,
    used: set[str],
    rng: random.Random | None,
    seen: frozenset[str],
    not_before: time | None,
    max_wait_min: int,
    hours_memo: dict[str, PlaceHours],
    avoid_primary: frozenset[str] = frozenset(),
    pinned: Sequence[PlaceItem] = (),
    known: Sequence[PlaceItem] = (),
    others_wanted: int = 0,
    intent_memo: _IntentMemo | None = None,
    max_hop_m: float | None = None,
    reach_m: float | None = None,
    films_end_by_min: int | None = None,
    prefer_open_to: _OpenTo | None = None,
    in_plan: Sequence[PlaceItem] = (),
) -> _CandidatePick | None:
    """Pick a place for one stop of the plan, or None when nothing can be found.

    Two groups of places are tried before any search: `pinned`, the place a
    review gave this stop (one of the stop's own search results), then
    `known`, the spots the area is known for. One is taken only when it is the
    kind this stop is for, the stop is looking for its kind at this hour, and
    it passes every check a searched place does. A known spot has more to
    pass (see _known_fits): it came from a name, not from this stop's search.

    `avoid_primary`: places that mainly are one of these are never taken, from
    any search (a search for `tourist_attraction` also returns parks).

    Before anything else the same first pass is made over the area that was
    asked for alone (_AREA_REACH_M), so that a kind of place the stop tries
    later, in the area, beats one it tries first, a long ride away.

    First pass, over the stop's whole list of fallback types: only places that
    are the kind the stop is for (TemplateStop.suits: their primary type
    belongs to the stop's family) and that pass every check. A search for
    `bar` returns the pizzeria that serves beer; this is what keeps it from
    winning the bar stop while a real bar exists anywhere in the list. Passed
    over in the same way: another outlet of a brand already `in_plan`, and a
    wellness centre for the food of a night out.

    Second pass, only when the first finds nothing: any place carrying the
    tag, with the usual last-resort fallbacks. A stop is never left empty for
    the sake of the first pass.

    After the first stop, a busy area whose search has nothing good within
    walking distance is searched once more around the previous stop. `reach_m`
    is how far from the middle of the area a place can be and still be taken,
    after the stop before it: no wider search is made than that.

    A stop that is `area_only` has only the first pass over the area, and no
    search around the previous stop. One that is `splurge` takes a table that
    is one wherever its searches found any.

    `prefer_open_to`: wherever a place would be picked, one of the same places
    that is open that late goes first. It chooses among what was already found
    and never looks up hours for it, so it costs no call. With none open that
    late the pick is the usual one; only when midnight is what it is wanted for
    does a stop that may be a club get one search for those first, before it
    settles for a bar that shuts early.
    """
    pools: dict[str, list[PlaceItem]] = {}
    searched_on_foot = False
    # What the one search around the previous stop found, by type, so that
    # the wider sweep does not lose it.
    on_foot: dict[str, list[PlaceItem]] = {}

    def _usable(candidates: list[PlaceItem]) -> list[PlaceItem]:
        return [
            p for p in candidates
            if (p.primary_type or "").casefold() not in avoid_primary
        ]

    def _fitting(candidates: list[PlaceItem]) -> list[PlaceItem]:
        return [
            p for p in candidates
            if tmpl.suits(p.name, p.primary_type, p.types)
            and not another_outlet(p, in_plan)
            and not _wrong_for_the_night(p, tmpl, req.occasion, cursor)
        ]

    def _needs_a_walkable_one(fitting: list[PlaceItem], place_type: str) -> bool:
        """A busy area, and nothing unused, near and good enough in it."""
        around = sum(1 for p in fitting if p.distance_meters <= _DENSE_AREA_RADIUS_M)
        if around < _DENSE_AREA_COUNT:
            return False
        cap = _popularity_cap(req.occasion, place_type)
        ranked = _rank_unused(
            fitting, req.cost_estimate, prev_lat, prev_lng, used | seen, popularity_cap=cap
        )
        near, _ = _split_near(
            ranked, req.cost_estimate, prev_lat, prev_lng, popularity_cap=cap
        )
        return not any(
            haversine_m(prev_lat, prev_lng, p.lat, p.lng) <= _WALK_THRESHOLD_M for p in near
        )

    async def _pick_from(
        candidates: list[PlaceItem],
        place_type: str,
        strict: bool,
        late_only: bool = False,
    ) -> _CandidatePick | None:
        if tmpl.splurge and (table := await _pick_splurge_table(candidates, place_type)):
            return table
        if prefer_open_to is not None:
            # Only places whose hours came with the search: any other would
            # be a paid lookup.
            late = await _pick_one(
                [p for p in candidates if p.opening_periods is not None],
                place_type, strict=True, open_to=prefer_open_to,
            )
            if late is not None or late_only:
                return late
        return await _pick_one(candidates, place_type, strict=strict)

    async def _pick_splurge_table(
        candidates: list[PlaceItem], place_type: str
    ) -> _CandidatePick | None:
        """The best of these that is a splurge, or None. A well rated one goes
        before one that is not; then one near where the evening is (the stop
        before, or the middle of the area) before one a longer ride away; then
        one with a price on Google before one that is only called fine dining
        there. One from a recent plan comes after all the others, and a shuffle
        draws from them as it does for any stop."""

        def _away_m(place: PlaceItem) -> float:
            if prev_lat is None or prev_lng is None:
                return place.distance_meters
            return haversine_m(prev_lat, prev_lng, place.lat, place.lng)

        best_first = list(itertools.product(
            (_SPLURGE_GOOD_RATING, 0.0), (_SPLURGE_NEAR_M, _AREA_REACH_M), (True, False)
        ))
        for seen_before, (rating, reach, price_known) in itertools.product(
            (False, True), best_first if rng is None else best_first[-1:]
        ):
            tables = [
                p for p in candidates
                if (p.provider_id in seen) is seen_before
                and (p.rating or 0.0) >= rating
                and _away_m(p) <= reach
                and _is_splurge_table(p, price_known=price_known)
                # Any other would be a paid lookup.
                and p.opening_periods is not None
            ]
            if tables and (
                table := await _pick_one(tables, place_type, strict=True, hop_m=None)
            ):
                return table
        return None

    async def _pick_one(
        candidates: list[PlaceItem],
        place_type: str,
        *,
        strict: bool,
        open_to: _OpenTo | None = None,
        hop_m: float | None = max_hop_m,
    ) -> _CandidatePick | None:
        return await _pick_viable_candidate(
            candidates,
            tmpl=tmpl,
            service=service,
            calendar=calendar,
            occasion=req.occasion,
            cost=req.cost_estimate,
            cursor=cursor,
            prev_lat=prev_lat,
            prev_lng=prev_lng,
            used=used,
            requested_place_type=place_type,
            rng=rng,
            seen=seen,
            popularity_cap=_popularity_cap(req.occasion, place_type),
            not_before=not_before,
            max_wait_min=max_wait_min,
            strict=strict,
            hours_memo=hours_memo,
            others_wanted=others_wanted,
            max_hop_m=hop_m,
            films_end_by_min=films_end_by_min,
            open_to=open_to,
        )

    def _looked_for_now(place: PlaceItem) -> bool:
        under = searched_under(place.primary_type)
        return under is None or any(t in under for t in place_types)

    def _known_fits(place: PlaceItem) -> bool:
        # A sight or open ground is for a stop that is a walk or a sight first
        # of all, not for the game of bowling that would settle for one: that
        # stop is stretched to reach dinner, and two hours at a monument is
        # not a plan.
        if searched_under(place.primary_type) is not None:
            if not place_types or place_types[0] not in OPEN_AIR_TYPES | SIGHT_SEARCHES:
                return False
            # A beach is still where to be when the sun goes down, a park not.
            if tmpl.area_only and (place.primary_type or "").casefold() not in place_types:
                return False
        elif (
            prev_lat is not None
            and prev_lng is not None
            and haversine_m(prev_lat, prev_lng, place.lat, place.lng) > _KNOWN_MAX_HOP_M
        ):
            return False
        if tmpl.splurge and not _is_splurge_table(place):
            return False
        return _fits_budget_outright(place, req.cost_estimate)

    for group, extra in ((pinned, None), (known, _known_fits)):
        named = [
            p for p in _fitting(_usable(list(group)))
            if _looked_for_now(p) and (extra is None or extra(p))
        ]
        if not named:
            continue
        picked = await _pick_from(named, place_types[0] if place_types else "", strict=True)
        if picked is not None:
            logger.info("quest_first_choice role=%s", tmpl.role)
            return picked

    intent_pool: list[PlaceItem] | None = None
    if place_types:
        intent_pool = await _intent_candidates(service, tmpl, req, place_types[0], intent_memo)
    if tmpl.splurge and intent_pool is not None:
        # Taken as it is, with no look around the stop before for a nearer one.
        found = _fitting(_usable(intent_pool))
        table = await _pick_splurge_table(found, place_types[0])
        if table is not None:
            return table
        # Not one of them is a splurge that can be had now, and the best of
        # the rest will do. If that is none either (all shut, or a ride away)
        # the next search is by type. A date's dinner, where enough was found,
        # goes on looking by intent, as it does on any budget.
        by_type_next = (
            req.occasion in _SPLURGE_DINNER_QUERIES or len(intent_pool) < _INTENT_MIN_USABLE
        )
        if by_type_next and await _pick_one(found, place_types[0], strict=True) is None:
            intent_pool = None
    if (
        intent_pool is not None
        and max_hop_m is not None
        and prev_lat is not None
        and prev_lng is not None
        and not any(
            haversine_m(prev_lat, prev_lng, p.lat, p.lng) <= max_hop_m
            for p in _fitting(_usable(intent_pool))
        )
    ):
        # Held near the stop before it, every place the search by intent found
        # is a ride away (Marine Drive: a coffee, then 3.4 km to the dinner it
        # found). The same search is made around the stop before it, so a
        # date's dinner is still a place for a date (third run: the nearest
        # restaurant of any sort took its place). With too few from that, the
        # stop searches by type, as it does when a search by intent finds too
        # few.
        nearby = _usable(
            await _search_on_foot(
                service, tmpl, req, place_types[0], prev_lat, prev_lng,
                by_intent=True, memo=intent_memo, reach_m=max_hop_m,
            )
        )
        fits, needed = _intent_usable(tmpl, req, nearby)
        logger.info("intent_search_all_a_ride_away role=%s near=%d", tmpl.role, fits)
        intent_pool = nearby if fits >= needed else None

    async def _sweep(in_area: bool, *, late_only: bool = False) -> _CandidatePick | None:
        nonlocal searched_on_foot
        for index, place_type in enumerate(place_types):
            if not in_area and place_type in AREA_ONLY_TYPES:
                continue
            if late_only and place_type not in _LATE_NIGHT_TYPES:
                continue
            if index == 0 and intent_pool is not None:
                candidates = intent_pool
            elif in_area:
                candidates = await _search_in_area(service, req.location, place_type)
            else:
                candidates = await _search_with_expansion(
                    service, req.location, place_type, reach_m
                )
            candidates = _usable(candidates)
            if in_area:
                candidates = [p for p in candidates if p.distance_meters <= _AREA_REACH_M]
            else:
                pools[place_type] = candidates
                if not candidates:
                    logger.info(
                        "No places at any radius for type=%s — trying next fallback",
                        place_type,
                    )
            if not candidates:
                continue
            fitting = _fitting(candidates)
            if not fitting:
                continue
            if (
                not searched_on_foot
                and not tmpl.area_only
                and not (late_only and index > 0)
                and prev_lat is not None
                and prev_lng is not None
                and _needs_a_walkable_one(fitting, place_type)
            ):
                searched_on_foot = True
                on_foot[place_type] = _usable(
                    await _search_on_foot(
                        service,
                        tmpl,
                        req,
                        place_type,
                        prev_lat,
                        prev_lng,
                        by_intent=index == 0 and intent_pool is not None,
                        memo=intent_memo,
                    )
                )
            if on_foot.get(place_type):
                known = {p.provider_id for p in candidates}
                candidates = candidates + [
                    p for p in on_foot[place_type] if p.provider_id not in known
                ]
                if not in_area:
                    pools[place_type] = candidates
                fitting = _fitting(candidates)
            picked = await _pick_from(fitting, place_type, strict=True, late_only=late_only)
            if picked is not None:
                if not in_area and picked.place.distance_meters > _AREA_REACH_M:
                    logger.info(
                        "quest_stop_out_of_area role=%s type=%s metres=%d",
                        tmpl.role, place_type, picked.place.distance_meters,
                    )
                return picked
        return None

    if prefer_open_to is not None and prefer_open_to.worth_a_search and len(place_types) > 1:
        picked = await _sweep(True, late_only=True)
        if picked is not None:
            return picked

    for in_area in (True,) if tmpl.area_only else (True, False):
        picked = await _sweep(in_area)
        if picked is not None:
            return picked

    if intent_pool is not None and max_hop_m is not None:
        # Held near the stop before it, no place the search by intent found
        # was one this stop could take. It searches by type, as it would with
        # no search by intent, before the meal is allowed its ride.
        logger.info("intent_search_none_near_enough role=%s", tmpl.role)
        intent_pool = None
        for in_area in (True, False):
            picked = await _sweep(in_area)
            if picked is not None:
                return picked

    for place_type, candidates in pools.items():
        if not candidates:
            continue
        picked = await _pick_from(candidates, place_type, strict=False)
        if picked is not None:
            logger.info(
                "quest_family_fallback role=%s type=%s primary_type=%s",
                tmpl.role,
                place_type,
                picked.place.primary_type,
            )
            return picked
    return None


# On a film stop: we know the cinema, not what is showing.
_FILM_NOTE = "check showtimes and book seats before you go"


def _schedule(
    slots: list[_Slot],
    cost: CostEstimate | None,
    start: tuple[int, int],
    duration_hours: float | None,
) -> list[Stop]:
    sh, sm = start
    cursor = time(hour=sh, minute=sm)

    # Compute travel between each consecutive pair of stops
    travel_pairs: list[tuple[int, TravelMode] | None] = []
    for i in range(len(slots)):
        if i + 1 < len(slots):
            d = haversine_m(
                slots[i].place.lat, slots[i].place.lng,
                slots[i + 1].place.lat, slots[i + 1].place.lng,
            )
            travel_pairs.append(_travel_time(d))
        else:
            travel_pairs.append(None)

    dwell = [s.dwell_min for s in slots]
    travel_mins = [tp[0] if tp else 0 for tp in travel_pairs]
    # A film runs as long as it runs: only the other stops are scaled below.
    films = [_dwell_for(s.tmpl, s.place) == FILM_MINUTES for s in slots]

    # Legacy path: when an explicit duration was requested, scale dwell times
    # proportionally toward it (stretching capped at 2x so a stop stays
    # plausible). Without one, each stop keeps its natural dwell and the total
    # duration is an output of the plan, not a promise.
    if duration_hours is not None:
        budget_min = int(duration_hours * 60)
        fixed = sum(d for d, film in zip(dwell, films) if film)
        flexible = sum(d for d, film in zip(dwell, films) if not film)
        total = sum(dwell) + sum(travel_mins)
        if total > budget_min and flexible:
            available = max(budget_min - sum(travel_mins) - fixed, (len(dwell) - sum(films)) * 10)
            factor = available / flexible
            dwell = [d if film else max(10, round(d * factor)) for d, film in zip(dwell, films)]
        elif total < budget_min and flexible:
            available = budget_min - sum(travel_mins) - fixed
            factor = min(available / flexible, _DWELL_STRETCH_CAP)
            if factor > 1.0:
                dwell = [d if film else round(d * factor) for d, film in zip(dwell, films)]

    stops: list[Stop] = []
    for i, slot in enumerate(slots):
        t_start = cursor
        t_end = _add_min(cursor, dwell[i])
        tp = travel_pairs[i]
        cursor = _add_min(t_end, travel_mins[i])

        band = estimate_cost_band(slot.place)
        stops.append(Stop(
            place=slot.place,
            category=slot.tmpl.category,
            time_block_start=t_start,
            time_block_end=t_end,
            travel_to_next_minutes=tp[0] if tp else None,
            travel_mode=tp[1] if tp else None,
            why_this_place=_why(
                slot.place,
                cost,
                slot.dist_from_prev_m,
                _FILM_NOTE if films[i] else slot.note,
            ),
            est_cost_per_person_min_inr=band.min_inr if band else None,
            est_cost_per_person_max_inr=band.max_inr if band else None,
            price_source=band.source if band else None,
            move=slot.tmpl.move,
        ))
    return stops


# ── Search with progressive radius expansion ──────────────────────────────────

def _fits_budget_outright(place: PlaceItem, cost: CostEstimate) -> bool:
    """Whether a place's price suits the budget without being weighed against
    anything else. A place Google gives no price for (a park, a lake) does."""
    level = price_signal(place).level
    return level is None or _PRICE_FIT[cost].get(level, 1.0) >= _NAMED_MIN_PRICE_FIT


def _is_strong(p: PlaceItem) -> bool:
    """A place worth recommending: well-rated AND with broad consensus."""
    return (
        (p.rating or 0.0) >= _STRONG_RATING_FLOOR
        and (p.user_ratings_total or 0) >= _STRONG_RATINGS_TOTAL_FLOOR
    )


async def _search_tier(
    service: NearbyPlacesService,
    location: str,
    place_type: str,
    radius: int,
) -> list[PlaceItem] | None:
    """One radius tier of a type search. None means the provider failed."""
    try:
        result = await service.search(NearbyPlacesRequest(
            query=location,
            categories=[place_type],
            radius_meters=radius,
            limit=20,
        ))
    except PlacesProviderError as exc:
        logger.warning(
            "Places search failed type=%s radius=%dm location=%r: %s",
            place_type, radius, location, exc,
        )
        return None
    return result.places


async def _search_in_area(
    service: NearbyPlacesService,
    location: str,
    place_type: str,
) -> list[PlaceItem]:
    """Strong places of one type inside the area that was asked for.

    One search, the first tier, which _search_with_expansion asks for again
    and gets from the service's cache. A sparse type is read from its widest
    tier instead, the one search that function makes for it first.
    """
    radius = _RADIUS_TIERS_M[-1] if place_type in _SPARSE_PLACE_TYPES else _RADIUS_TIERS_M[0]
    places = await _search_tier(service, location, place_type, radius)
    return [
        p for p in places or []
        if _is_strong(p) and p.distance_meters <= _AREA_REACH_M
    ]


async def _search_with_expansion(
    service: NearbyPlacesService,
    location: str,
    place_type: str,
    reach_m: float | None = None,
) -> list[PlaceItem]:
    """Try increasing radii until we have at least a few strong candidates.

    Returns the first tier with >=_STRONG_TARGET_COUNT strong picks. Falls
    back to any strong picks at the broadest tier (still respecting the
    strong-quality floor). If no tier yields a single strong candidate,
    returns []: the template fallback chain will try the next place_type
    rather than admitting weak picks.

    `reach_m`: a place farther than this from the searched spot would not be
    taken, so once a tier has looked that far the wider ones are not paid for.
    """
    if place_type in _SPARSE_PLACE_TYPES:
        widest = await _search_tier(service, location, place_type, _RADIUS_TIERS_M[-1])
        if widest is not None and not any(_is_strong(p) for p in widest):
            logger.info(
                "Sparse type=%s has nothing strong within %dm — skipping nearer tiers",
                place_type, _RADIUS_TIERS_M[-1],
            )
            return []

    best_strong: list[PlaceItem] = []
    for nearer, radius in zip((0, *_RADIUS_TIERS_M), _RADIUS_TIERS_M):
        if reach_m is not None and nearer >= reach_m:
            break
        places = await _search_tier(service, location, place_type, radius)
        if not places:
            continue

        strong = [p for p in places if _is_strong(p)]
        if len(strong) >= _STRONG_TARGET_COUNT:
            logger.info(
                "Strong-pool hit type=%s radius=%dm strong=%d",
                place_type, radius, len(strong),
            )
            return strong
        if len(strong) > len(best_strong):
            best_strong = strong

    if best_strong:
        logger.info(
            "Partial strong-pool for type=%s strong=%d (below target=%d)",
            place_type, len(best_strong), _STRONG_TARGET_COUNT,
        )
    return best_strong


# ── Swapping a stop ───────────────────────────────────────────────────────────

def _swap_kind(stop: Stop, place_type: str, occasion: Occasion) -> TemplateStop | None:
    """The kind of stop being replaced, as far as a stored quest can tell.

    A quest does not record what each stop was for, only its category, so this
    reads the kind back from that. Used to offer the same kind of place first
    when a stop is swapped; None means no preference.
    """
    if place_type == "sports_complex":
        return SPORT
    # A restaurant or bar that merely has the tag is not a place to play.
    if place_type == "amusement_center":
        return FAMILY_FUN if occasion == Occasion.family else PLAY
    if stop.category == StopCategory.restaurant:
        return MEAL
    sweet = (stop.place.primary_type or "").casefold() in SWEET_PRIMARY_TYPES
    if stop.category == StopCategory.cafe and not sweet:
        return CAFE
    if stop.category == StopCategory.bar:
        return DRINKS
    # A dessert stop: "other" on quests made before dessert read as a café,
    # "cafe" at a bakery or sweet shop since.
    if (stop.category == StopCategory.other and place_type in ("bakery", "cafe")) or (
        stop.category == StopCategory.cafe and sweet
    ):
        return TREAT if occasion == Occasion.family else DESSERT
    return None


# ── What the clock allows ─────────────────────────────────────────────────────

def _in_the_heat(start_min: int, hot: bool) -> bool:
    return hot and _HEAT_WINDOW[0] <= start_min < _HEAT_WINDOW[1]


def _avoid_for_the_hour(start_min: int, hot: bool = True) -> frozenset[str]:
    """Primary types not taken for a stop starting at `start_min`, whatever
    was searched: open-air places in the midday heat and after dark."""
    if start_min > _DAYLIGHT_LAST_START_MIN or _in_the_heat(start_min, hot):
        return OPEN_AIR_PRIMARY_TYPES
    return frozenset()


def _types_for_the_hour(tmpl: TemplateStop, start_min: int, hot: bool = True) -> tuple[str, ...]:
    """The stop's search types that suit a start at `start_min`.

    After _DAYLIGHT_LAST_START_MIN no park, sight, gallery or museum: a stop
    made only of those is left out (empty result). In the midday heat no park,
    when the stop has something else to try.
    """
    types = tmpl.places_types
    if start_min > _DAYLIGHT_LAST_START_MIN:
        return tuple(t for t in types if t not in DAYLIGHT_TYPES)
    if _in_the_heat(start_min, hot):
        shaded = tuple(t for t in types if t not in OPEN_AIR_TYPES)
        if shaded:
            return shaded
    return types


def _meal_can_start(tmpl: TemplateStop, start_min: int, max_wait_min: int) -> bool:
    """Whether a meal stop reached at `start_min` can start at a meal hour,
    waiting at most `max_wait_min` (see _DAY_MEAL_WINDOWS)."""
    windows = (_DINNER_WINDOW,) if tmpl.family is DINNER_FAMILY else _DAY_MEAL_WINDOWS
    return any(
        opens <= start_min + max_wait_min and start_min <= closes
        for opens, closes in windows
    )


# ── Main orchestration ────────────────────────────────────────────────────────

# ── What a text model adds (a trial, off unless set; see plan_ai.py) ─────────

# What a review of a plan may change. The first trial (22 Dec 2026, 30 plans
# built twice) fixed six plans and broke six: the review swapped stops for
# better-known places a ride away, took a beach out of a sunset, and left out
# stops that should have stayed. So it is held to this:
# A place is offered to it as an alternative only when it is about as near as
# the place picked (at most this much further, or anywhere within a walk)...
_SWAP_EXTRA_M: float = 300.0
# ...and rated at most this much lower.
_SWAP_MAX_RATING_DROP: float = 0.5
# Once its advice is applied, a stop it swapped may add at most this much to
# the walks and rides either side of it, and may not turn a walk into a ride,
# or the swap is undone and the place the rules chose goes back...
_SWAP_MAX_ADDED_M: float = 400.0
# ...and the plan as a whole at most this, or the first plan is kept.
_REVIEW_MAX_ADDED_M: float = 600.0
# A restaurant, cafe or bar the area is known for is a stop only when it is
# this near the stop before it: a name is not worth a ride back across town
# (Peter Cat, 2.9 km back from the bowling). A lake or a promenade may be a
# ride away, as it always could.
_KNOWN_MAX_HOP_M: float = 1_500.0
# A stop is left out only when it is a film that would end after this, or
# more than this from the stop before it, and never the meal or a stop the
# meal comes after (dinner would move to the plan's start, before its hour).
# Anything else it would leave out is given another place, or kept. A stop
# that is a long ride away gets a nearer place when there is one, and goes
# only when there is not; the stops after it are chosen again from nearer
# either way, and the plan's spare stop may make up the number.
_DROP_FILM_ENDS_AFTER_MIN: int = 23 * 60
_DROP_RIDE_M: float = 2_000.0
# The second trial (23 Dec 2026) showed these two were the review's real
# catches, and neither needs a model. With PLAN_NEAR_AND_EARLY they are plain
# rules, made as each stop is filled: a film that would end after the first is
# not a stop, and a place further than the second from the stop before it is
# passed over while a nearer place of any of the stop's kinds will do. With
# none, the stop is skipped and the plan's spare stop may make up the number.
# The meal is never skipped for it: it takes the nearest it can have. And the
# rule gives way, and the plan is built as it always was, when holding to it
# would cost the plan two stops or more, its meal, or leave it with one stop:
# a town where everything is a ride apart still gets its plan.
_NEAR_RULE_MAY_COST_STOPS: int = 1


def _near_rule_gives_way(near: Sequence[_Slot], as_before: Sequence[_Slot]) -> bool:
    """Whether a plan held near costs too much against the same plan built as
    it always was: two stops or more, its meal, or all but one stop."""

    def has_meal(stops: Sequence[_Slot]) -> bool:
        return any(slot.tmpl.role == "meal" for slot in stops)

    return (
        len(as_before) - len(near) > _NEAR_RULE_MAY_COST_STOPS
        or len(near) < 2 <= len(as_before)
        or (has_meal(as_before) and not has_meal(near))
    )


def _between_m(a: _Slot, b: _Slot) -> float:
    return haversine_m(a.place.lat, a.place.lng, b.place.lat, b.place.lng)


def _hops_m(plan: Sequence[_Slot]) -> float:
    """The walks and rides between a plan's stops, added up."""
    return sum(_between_m(a, b) for a, b in zip(plan, plan[1:]))


def _hops_beside(plan: Sequence[_Slot], index: int) -> tuple[float | None, float | None]:
    """The walk or ride to a stop, and the one on from it."""
    return (
        _between_m(plan[index - 1], plan[index]) if index > 0 else None,
        _between_m(plan[index], plan[index + 1]) if index + 1 < len(plan) else None,
    )


def _spreads_out(
    before: tuple[float | None, float | None], after: tuple[float | None, float | None]
) -> bool:
    """Whether a stop's new place is further from the stops around it than a
    swap may make it."""
    added = sum(hop or 0.0 for hop in after) - sum(hop or 0.0 for hop in before)
    if added > _SWAP_MAX_ADDED_M:
        return True
    return any(
        was is not None and now is not None and was <= _WALK_THRESHOLD_M < now
        for was, now in zip(before, after)
    )


def _may_be_left_out(plan: Sequence[_Slot], index: int) -> str | None:
    """Why a review may take this stop out of the plan: "film" (it would end
    too late) or "ride" (it is a long ride from the stop before it). None
    when it may not."""
    slot = plan[index]
    if slot.tmpl.role == "meal" or any(s.tmpl.role == "meal" for s in plan[index + 1 :]):
        return None
    if _film_ends_after(slot.tmpl, slot.place, slot.start, slot.end, _DROP_FILM_ENDS_AFTER_MIN):
        return "film"
    if slot.dist_from_prev_m is not None and slot.dist_from_prev_m > _DROP_RIDE_M:
        return "ride"
    return None


# A sight this near the famous park, garden or lake before it is in it: the
# same place twice (Bara Gumbad, 74 m into Lodhi Garden).
_INSIDE_M: float = 150.0
_INDOOR_SIGHTS = frozenset({"museum", "art_gallery", "history_museum", "planetarium", "aquarium"})


def _inside_the_stop_before(before: PlaceItem, place: PlaceItem, metres: float | None) -> bool:
    if metres is None or metres > _INSIDE_M:
        return False
    if searched_under(before.primary_type) is not OPEN_AIR_TYPES:
        return False
    kind = (place.primary_type or "").casefold()
    return kind not in _INDOOR_SIGHTS and (not kind or searched_under(kind) is not None)

# Types that say where something is, not that it is a business: a spot named
# by the model and found by Google with only these is a place to walk or look.
_PLAIN_SPOT_TYPES = frozenset({
    "route", "natural_feature", "lake", "river", "beach", "park",
    "tourist_attraction", "scenic_spot", "plaza", "point_of_interest",
    "establishment",
})
# Words too common to tell one place's name from another's.
_NAME_FILLER = frozenset({
    "the", "and", "for", "park", "road", "lake", "beach", "cafe", "restaurant",
    "bar", "street", "market", "garden", "gardens", "fort", "point", "view",
    "promenade", "bazaar", "mall", "place", "new", "old",
})


def _name_words(name: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (name or "").casefold()) if len(w) >= 3}


def _same_place(asked: str, found: str, area: str) -> bool:
    """Whether Google's answer is the place that was asked for by name.

    Text Search always answers with something. A word the two names share
    settles it, unless that word is the area's own or a common one ("Bandra",
    "Park"): then every word that was asked for has to be in the answer.
    """
    wanted, got = _name_words(asked), _name_words(found)
    telling = wanted - _NAME_FILLER - _name_words(area)
    if telling:
        return bool(telling & got)
    return bool(wanted) and wanted <= got


def _confirmed_spot(asked: str, area: str, found: Sequence[PlaceItem]) -> PlaceItem | None:
    """The place a name stands for, when Google has it in the area and it is
    good enough for a plan. None otherwise: the name is not used."""
    for place in found[:3]:
        if place.distance_meters > _AREA_REACH_M or not _same_place(asked, place.name, area):
            continue
        if not _is_strong(place) or is_big_chain(place.name):
            return None
        if is_place_of_worship(place.name, place.primary_type, place.types):
            return None
        tags = {t.casefold() for t in place.types or []}
        if (place.primary_type or "route") in ("route", "natural_feature") and tags <= _PLAIN_SPOT_TYPES:
            # A promenade or a lake: open ground, with no gate and no hours.
            mainly = next((t for t in ("beach", "lake", "river") if t in tags), "scenic_spot")
            return place.model_copy(update={"primary_type": mainly})
        # With nothing to say what it mainly is, any stop would take it.
        return place if place.primary_type else None
    return None


async def _known_for_spots(
    service: NearbyPlacesService,
    req: QuestGenerationRequest,
    where: str,
    anchor: object | None,
    hour: str,
    day_part: str,
    notes: list[str],
) -> list[PlaceItem]:
    """The spots the area is known for that Google confirms, at most
    plan_ai.KNOWN_FOR_LOOKUPS lookups. Never raises."""
    names = await plan_ai.known_for(
        area=where, occasion=req.occasion.value, hour=hour, day_part=day_part
    )

    async def _look_up(name: str) -> PlaceItem | None:
        try:
            found = await service.search_by_name(
                text=name,
                lat=getattr(anchor, "lat", None),
                lng=getattr(anchor, "lng", None),
                area=req.location,
            )
        except Exception as exc:  # noqa: BLE001 - a plan must not fail over this
            logger.warning("known_for_lookup_failed err_type=%s", exc.__class__.__name__)
            return None
        return _confirmed_spot(name, where, found.places)

    asked = names[: plan_ai.KNOWN_FOR_LOOKUPS]
    spots: list[PlaceItem] = []
    for name, spot in zip(asked, await asyncio.gather(*(_look_up(n) for n in asked))):
        if spot is None:
            notes.append(f"Known for: {name}. Not confirmed on Google so not used.")
        elif spot.provider_id not in {s.provider_id for s in spots}:
            spots.append(spot)
            notes.append(f"Known for: {name}. Confirmed as {spot.name}.")
    if asked:
        logger.info("quest_known_for asked=%d confirmed=%d", len(asked), len(spots))
    return spots


def _kind_of(place: PlaceItem) -> str:
    kind = place.primary_type or next(
        (t for t in place.types or [] if t not in ("point_of_interest", "establishment")),
        "place",
    )
    return kind.replace("_", " ")


def _for_review(
    slots: Sequence[_Slot], known_for: frozenset[str] = frozenset()
) -> list[plan_ai.PlanStop]:
    """The plan as the review reads it: each stop, and what else it could be.
    `known_for`: the places it is told not to change."""
    stops: list[plan_ai.PlanStop] = []
    for index, slot in enumerate(slots):
        before = slots[index - 1].place if index else None

        def _metres(place: PlaceItem) -> int:
            if before is None:
                return round(place.distance_meters)
            return round(haversine_m(before.lat, before.lng, place.lat, place.lng))

        stops.append(plan_ai.PlanStop(
            role=slot.tmpl.role,
            name=slot.place.name,
            kind=_kind_of(slot.place),
            rating=slot.place.rating,
            reviews=slot.place.user_ratings_total,
            start=f"{slot.start:%H:%M}",
            end=f"{slot.end:%H:%M}",
            metres=_metres(slot.place),
            price_level=price_signal(slot.place).level,
            known_for=slot.place.provider_id in known_for,
            alternatives=tuple(
                plan_ai.PlanStop(
                    role=slot.tmpl.role, name=other.name, kind=_kind_of(other),
                    rating=other.rating, reviews=other.user_ratings_total,
                    start="", end="", metres=_metres(other),
                    price_level=price_signal(other).level,
                )
                for other in slot.others
            ),
        ))
    return stops


_SEARCH_FAILED_MESSAGE = (
    "We couldn't build your quest just now, so please try again in a little while."
)


class _SearchWatch:
    """The places service, noting each search that failed to get an answer.

    A failed search counts as an empty one, so that a plan is still built from
    the others. These notes are how a plan with no stops is told apart from an
    area with nothing in it.
    """

    def __init__(self, service: NearbyPlacesService) -> None:
        self._service = service
        self.failures: set[str] = set()

    def __getattr__(self, name: str):
        return getattr(self._service, name)

    async def search(self, *args, **kwargs):
        return await self._noting_failure(self._service.search(*args, **kwargs))

    async def search_by_intent(self, **kwargs):
        return await self._noting_failure(self._service.search_by_intent(**kwargs))

    async def _noting_failure(self, search):
        try:
            return await search
        except (LocationNotFoundError, FeatureUnavailableError):
            # An answer of its own: no such area, or a search that is switched
            # off. Trying again later would change neither.
            raise
        except PlacesProviderError as exc:
            self.failures.add(exc.__class__.__name__)
            raise


async def assemble_quest(
    req: QuestGenerationRequest,
    service: NearbyPlacesService,
) -> Quest:
    if req.stop_count is not None:
        wanted = req.stop_count
    elif req.duration_hours is not None and req.duration_hours >= _LONG_QUEST_HOURS:
        wanted = MAX_STOPS
    else:
        wanted = _DEFAULT_STOP_COUNT
    where = _display_location(req)
    start_hm = _quest_start(req)
    service = _SearchWatch(service)

    # The place's own clock, from the forecast call the rain check makes
    # anyway (no Google call). Unknown when the forecast cannot be had; then
    # the chosen day is trusted as it is and no start is moved.
    anchor = None
    utc_offset: int | None = None
    try:
        anchor = await service.resolve_location(req.location)
        utc_offset = await place_utc_offset(anchor.lat, anchor.lng)
    except Exception as exc:
        logger.warning("weather_anchor_failed err_type=%s", exc.__class__.__name__)

    plan_day: date | None = req.start_date
    start_note: str | None = None
    past_now = ""
    if utc_offset is not None:
        local_now = datetime.utcnow() + timedelta(minutes=utc_offset)
        local_today = local_now.date()
        if plan_day is None or plan_day < local_today:
            plan_day = local_today
        # A start already past today, there, moves to the next quarter hour.
        # Only for a start time chosen in the planner: a day part on its own
        # keeps its usual hour, as before.
        if req.start_time is not None and plan_day == local_today:
            now_min = local_now.hour * 60 + local_now.minute
            if start_hm[0] * 60 + start_hm[1] < now_min:
                moved = _round_up_quarter(now_min)
                if moved > LATEST_START_MIN:
                    raise ValueError(
                        f"It's already late in {where} and little is open from now. "
                        "Pick tomorrow or another day."
                    )
                logger.info("quest_start_moved_past_now minutes=%d", moved - (start_hm[0] * 60 + start_hm[1]))
                past_now = (
                    f"It was already past {_clock_label(start_hm[0] * 60 + start_hm[1])} "
                    f"in {where}, so this plan starts at "
                )
                start_note = f"{past_now}{_clock_label(moved)}."
                start_hm = (moved // 60, moved % 60)

    plan_part = _plan_day_part(req, start_hm)
    # A quest made from a card has its own stops (quest_cards.py), at any hour
    # and on any day.
    card = req.card
    # On New Year's Eve a night out has to see midnight (see _is_countdown).
    countdown = card is None and _is_countdown(plan_day, req.occasion, plan_part)
    # On any other night friends stay on at their last bar (see _held_late). A
    # length that was asked for in hours is kept to instead.
    evening_out = _spoken_day_part(req, start_hm) in _EVENING_OUT
    late_bar = (
        evening_out
        and not countdown
        and card is None
        and req.occasion is Occasion.friends
        and req.duration_hours is None
    )
    plan = NEW_YEARS_EVE_PLANS[req.occasion] if countdown else PLANS[req.occasion][plan_part]
    meal_hour = _MEAL_NOT_BEFORE.get(plan_part)
    meal_not_before = time(*meal_hour) if meal_hour is not None else None
    # A plan that opens with the meal starts at the meal hour: a one-stop
    # evening date is dinner at 19:00, not at 17:30. The quest is still named
    # for the day part that was asked for. When the meal hour is too far from
    # the chosen start, the long plan is cut down instead.
    chosen_start = start_hm
    short = True
    template = plan.stops(wanted)
    # A start time someone chose is kept where it can be: a plan built around
    # its meal opens instead with one stop from the long plan (an evening date
    # chosen for 17:30 is a walk, then dinner at 19:00), rather than leaving
    # them an hour and a half to fill. Tried first; when it cannot be filled
    # the plan starts at the meal hour as before, and says so.
    lead: TemplateStop | None = None
    if meal_hour is not None and template and template[0].role == "meal":
        shift = (meal_hour[0] * 60 + meal_hour[1]) - (start_hm[0] * 60 + start_hm[1])
        if req.start_time is not None and shift > _MEAL_LED_MAX_SHIFT_MIN:
            short = False
            template = plan.stops(wanted, short=False)
        elif req.start_time is not None and shift > 0 and len(template) > 1:
            lead = next(
                (s for s in plan.sequence if s.role != "meal" and s not in template),
                None,
            )
        if template and template[0].role == "meal":
            start_hm = max(start_hm, meal_hour)
    spares = plan.spares(wanted, short=short)
    usual_openings = [_Opening(start_hm, None, template, spares)]
    if lead is not None:
        usual_openings.insert(0, _Opening(chosen_start, lead, template[:-1], spares))
    if card is not None:
        start_hm = chosen_start
    # With the place's clock or its day unknown there is no telling when it is
    # dark, and the evening begins as usual.
    dark_openings: list[_Opening] = []
    dark_from_min: int | None = None
    if (
        evening_out
        and card is None
        and plan_part is DayPart.evening
        and meal_hour is not None
        and req.occasion in DARK_EVENINGS
        and anchor is not None
        and utc_offset is not None
        and plan_day is not None
        and (sunset := _sunset_min(anchor.lat, anchor.lng, plan_day, utc_offset)) is not None
    ):
        dark_from_min = sunset + _TWILIGHT_MIN
        dark_openings = _openings_after_dark(
            usual_openings[0],
            req.occasion,
            wanted,
            start_min=chosen_start[0] * 60 + chosen_start[1],
            meal_min=meal_hour[0] * 60 + meal_hour[1],
            dark_from_min=dark_from_min,
        )
    splurge_dinner = evening_out and req.cost_estimate is CostEstimate.splurge
    if splurge_dinner:
        usual_openings, dark_openings = (
            [opening.with_splurge_dinner() for opening in ways]
            for ways in (usual_openings, dark_openings)
        )
    # An evening whose park would be in the dark is planned without it. Where
    # that leaves no dinner (what came first took the only place to dine at) it
    # begins with dinner; and where too little is open to make an evening of it
    # is planned as it always was.
    ways = [usual_openings]
    if dark_openings:
        ways = [dark_openings, dark_openings[-1:], usual_openings]
    if card is not None:
        ways = _card_openings(
            card, start_hm[0] * 60 + start_hm[1], splurge_dinner=splurge_dinner
        )
    openings = ways[0]

    used_ids: set[str] = set()
    seen_ids = frozenset(req.exclude_place_ids)
    slots: list[_Slot] = []
    hours_memo: dict[str, PlaceHours] = {}
    intent_memo: _IntentMemo = {}
    prev_lat: float | None = None
    prev_lng: float | None = None
    sh, sm = start_hm
    cursor = time(hour=sh, minute=sm)
    calendar = _Calendar(
        day=plan_day,
        start_min=chosen_start[0] * 60 + chosen_start[1],
        utc_offset_min=utc_offset,
    )
    rng = random.Random(req.variety_seed) if req.variety_seed is not None else None

    # How hot it will feel, hour by hour, on the plan's day: decides whether
    # parks are kept out of the midday window. Unknown counts as hot.
    feels_like: dict[int, float] | None = None
    if anchor is not None:
        try:
            feels_like = await place_feels_like(anchor.lat, anchor.lng, plan_day)
        except Exception as exc:
            logger.warning("feels_like_failed err_type=%s", exc.__class__.__name__)

    # Rain check for the quest window (fail-open: unknown weather = no change).
    rain_risk: bool | None = None
    if anchor is not None:
        try:
            rain_risk = (
                await rain_expected(anchor.lat, anchor.lng, sh, on_date=plan_day)
                if plan_day is not None
                else await rain_expected(anchor.lat, anchor.lng, sh)
            )
        except Exception as exc:
            logger.warning("weather_check_failed err_type=%s", exc.__class__.__name__)
    outdoor_skipped = False
    # The trial (plan_ai.py). All of it stays empty with the settings off.
    settings = get_settings()
    ai_notes: list[str] = []
    # Spots the area is known for, confirmed on Google: tried first by any
    # stop they are the kind for.
    known_spots: list[PlaceItem] = []
    # After a review: places it ruled out, the kinds of stop it left out, and
    # the place each remaining stop is to have if it still can.
    ruled_out: set[str] = set()
    left_out: list[TemplateStop] = []
    # Stops with no place near enough: skipped, and made up from the spares.
    no_nearer: list[TemplateStop] = []
    pinned: list[tuple[TemplateStop, PlaceItem]] = []
    # It has no say in a quest made from a card.
    ask_known_for = settings.plan_ai_known_for and card is None
    ask_review = settings.plan_ai_review and card is None
    others_wanted = plan_ai.ALTERNATIVES_PER_STOP if ask_review else 0
    # The plain rules (see _NEAR_RULE_MAY_COST_STOPS). `keep_near` is put
    # down for the one build that shows what holding to the rule cost.
    near_and_early = settings.plan_near_and_early
    keep_near = near_and_early
    # Meal stops left out because the clock was wrong for them. Tried again,
    # at whatever time it is, only if nothing else could be placed at all:
    # a sparse area's one restaurant at 17:30 beats no plan.
    skipped_meals: list[TemplateStop] = []
    # Where the stops are looked for: the area that was asked for. A card's own
    # stop may be some way out of it, and then the rest are looked for there.
    here, middle = req, anchor
    # Whether there is such a place at all, for when none of them is open, and
    # the searches for one that got no answer: they are not made again.
    card_places_exist = False
    unanswered: list[KeyStop] = []

    def _one_beach(types: tuple[str, ...]) -> tuple[str, ...]:
        """One beach to a plan. Google lists Juhu Beach three times over, and
        a family's two outdoor stops would be the same sand twice."""
        if any((slot.place.primary_type or "") == "beach" for slot in slots):
            return tuple(t for t in types if t != "beach")
        return types

    async def _place_stop(tmpl: TemplateStop, *, any_hour: bool = False) -> bool:
        """Fill one stop at the end of the plan so far. False when nothing fits."""
        nonlocal prev_lat, prev_lng, cursor, outdoor_skipped
        if any(tmpl is left for left in (*left_out, *no_nearer)):
            return False
        if isinstance(tmpl, KeyStop):
            return await _place_key_stop(tmpl)
        midnight_bar = countdown and tmpl.role == "drinks"
        hot = _is_hot(feels_like, _minutes(cursor))
        stop_place_types = _one_beach(_types_for_the_hour(tmpl, _minutes(cursor), hot))
        if not stop_place_types:
            logger.info("stop_skipped_for_hour role=%s start=%s", tmpl.role, cursor)
            return False
        if rain_risk:
            indoor_only = tuple(t for t in stop_place_types if t not in OUTDOOR_TYPES)
            # Only narrow when an indoor fallback exists — never empty a stop.
            if indoor_only and len(indoor_only) < len(stop_place_types):
                stop_place_types = indoor_only
                outdoor_skipped = True
            elif not indoor_only and tmpl.area_only:
                # A beach at sunset, with something indoors to begin with instead.
                outdoor_skipped = True
                return False

        # A meal reached before its hour is held back, and the stop before it
        # runs longer by the same amount: the plan has no gaps, and the
        # frontend's reschedule (which keeps each stop's dwell) preserves it.
        not_before: time | None = None
        max_wait_min = 0
        if tmpl.role == "meal" and meal_not_before is not None and slots:
            not_before = meal_not_before
            before = slots[-1]
            max_wait_min = _linger_room(
                before.place,
                before.start,
                before.end,
                _LINGER_MAX_MIN_OUTING
                if before.tmpl.category in _LINGER_OUTING_CATEGORIES
                else _LINGER_MAX_MIN,
            )
        if (
            not any_hour
            and tmpl.role == "meal"
            and not _meal_can_start(tmpl, _minutes(cursor), max_wait_min)
        ):
            logger.info("meal_skipped_for_hour start=%s", cursor)
            skipped_meals.append(tmpl)
            return False

        async def _fill(
            types: tuple[str, ...], avoid: frozenset[str], *, any_distance: bool = False
        ) -> _CandidatePick | None:
            max_hop_m = _DROP_RIDE_M if keep_near and not any_distance else None
            reach_m: float | None = None
            if middle is not None and prev_lat is not None and prev_lng is not None:
                from_middle_m = haversine_m(middle.lat, middle.lng, prev_lat, prev_lng)
                reach_m = from_middle_m + (max_hop_m or _MAX_HOP_OUT_M)
            return await _fill_stop(
                tmpl,
                types,
                req=here,
                service=service,
                calendar=calendar,
                cursor=cursor,
                prev_lat=prev_lat,
                prev_lng=prev_lng,
                used=used_ids,
                rng=rng,
                seen=seen_ids,
                not_before=not_before,
                max_wait_min=max_wait_min,
                hours_memo=hours_memo,
                avoid_primary=avoid,
                pinned=[place for pinned_to, place in pinned if pinned_to is tmpl],
                known=known_spots,
                others_wanted=others_wanted,
                intent_memo=intent_memo,
                max_hop_m=max_hop_m,
                reach_m=reach_m,
                in_plan=[slot.place for slot in slots],
                # On New Year's Eve no film runs into midnight, or into the
                # bar that comes before it.
                films_end_by_min=(
                    _DROP_FILM_ENDS_AFTER_MIN if near_and_early or countdown else None
                ),
                prefer_open_to=(
                    _OPEN_TO_MIDNIGHT if midnight_bar
                    else _OPEN_FOR_THE_LAST_BAR if late_bar and tmpl.role == "drinks"
                    else None
                ),
            )

        start_min = _minutes(cursor)
        picked = await _fill(stop_place_types, _avoid_for_the_hour(start_min, hot))
        if picked is None and _in_the_heat(start_min, hot):
            # The heat is a preference, the dark is not: an area with nothing
            # but parks still gets its park at midday. Searches already made
            # are cached by the service, so this costs no new call unless the
            # park search itself was left out.
            picked = await _fill(_one_beach(tmpl.places_types), frozenset())
        if picked is None and keep_near and slots and (tmpl.role == "meal" or midnight_bar):
            # The meal is not skipped for being a ride away: with nowhere to
            # eat near the stop before it, it is the nearest that will do.
            # Nor is the bar that New Year's Eve ends at.
            picked = await _fill(
                stop_place_types, _avoid_for_the_hour(start_min, hot), any_distance=True
            )
            if picked is not None:
                logger.info(
                    "quest_%s_a_ride_away metres=%d", tmpl.role, picked.dist_from_prev_m or 0
                )
        if picked is None:
            logger.info(
                "All fallback types exhausted for stop category=%s in %r",
                tmpl.category,
                req.location,
            )
            return False

        if picked.wait_min and slots:
            before = slots[-1]
            slots[-1] = before._replace(
                dwell_min=before.dwell_min + picked.wait_min,
                end=_add_min(before.end, picked.wait_min),
            )
        if (
            slots
            and any(slots[-1].place.provider_id == spot.provider_id for spot in known_spots)
            and _inside_the_stop_before(slots[-1].place, picked.place, picked.dist_from_prev_m)
        ):
            # Not this one, if the stop can be anything else.
            used_ids.add(picked.place.provider_id)
            other = await _fill(stop_place_types, _avoid_for_the_hour(start_min, hot))
            if other is not None:
                logger.info("quest_same_place_twice_avoided role=%s", tmpl.role)
                picked = other
            else:
                used_ids.discard(picked.place.provider_id)
        place = picked.place
        dwell_min, end = _dwell_for(tmpl, place), picked.end
        if (
            dark_from_min is not None
            and (place.primary_type or "").casefold() in OPEN_AIR_PRIMARY_TYPES - AREA_ONLY_TYPES
        ):
            # The hour that a big park gets ends with the light, after the half
            # hour that a small one gets.
            in_the_dark = _minutes(end) - dark_from_min
            dwell_min -= max(0, min(in_the_dark, dwell_min - _DWELL[tmpl.category]))
            end = _add_min(picked.start, dwell_min)
        slots.append(_Slot(
            tmpl=tmpl,
            place=place,
            dist_from_prev_m=picked.dist_from_prev_m,
            dwell_min=dwell_min,
            start=picked.start,
            end=end,
            others=picked.others,
        ))
        used_ids.add(place.provider_id)
        prev_lat, prev_lng = place.lat, place.lng
        cursor = end
        return True

    async def _place_key_stop(tmpl: KeyStop) -> bool:
        """Fill the stop a card is about, with the best place that is open for
        all of it, and look for the stops after it from there. False when there
        is none: it is never filled with anything else."""
        nonlocal prev_lat, prev_lng, cursor, here, middle, card_places_exist
        if tmpl in unanswered:
            return False
        try:
            places = await key_stop_places(service, tmpl, req.location, intent_memo)
        except PlacesProviderError as exc:
            logger.warning("key_stop_search_failed err_type=%s", exc.__class__.__name__)
            unanswered.append(tmpl)
            return False
        card_places_exist = card_places_exist or bool(places)
        # One from a recent plan comes after all the others.
        for place in sorted(places, key=lambda p: p.provider_id in seen_ids):
            dwell_min = _dwell_for(tmpl, place)
            end = _add_min(cursor, dwell_min)
            place, shut = await _with_hours(
                place, service, calendar.weekday_g(place, cursor), cursor, end, hours_memo
            )
            if shut is not None:
                continue
            slots.append(_Slot(
                tmpl=tmpl,
                place=place,
                dist_from_prev_m=None,
                dwell_min=dwell_min,
                start=cursor,
                end=end,
                note=_how_far_note(place, where),
            ))
            used_ids.add(place.provider_id)
            prev_lat, prev_lng = place.lat, place.lng
            cursor = end
            here = req.model_copy(update={"location": f"{place.lat},{place.lng}"})
            middle = place
            return True
        return False

    async def _build(*, bar_last: bool = True) -> None:
        """Fill the plan's stops from the start. Run a second time after a
        review, with what it ruled out, left out and pinned."""
        nonlocal prev_lat, prev_lng, cursor, outdoor_skipped, template, rng, here, middle
        slots.clear()
        skipped_meals.clear()
        used_ids.clear()
        used_ids.update(ruled_out)
        prev_lat = prev_lng = None
        here, middle = req, anchor
        outdoor_skipped = False
        rng = random.Random(req.variety_seed) if req.variety_seed is not None else None

        for opening in openings:
            cursor = time(*opening.starts)
            template = opening.stops
            if opening.lead is None:
                break
            if await _place_stop(opening.lead):
                logger.info("quest_lead_stop role=%s", opening.lead.role)
                template = (opening.lead, *opening.stops)
                break
        else:
            # Only a card has no way to begin without a first stop of its own.
            return
        # New Year's Eve and a friends night end at their bar. That is filled
        # last, and what makes up for a missing stop goes in before it: a
        # friends night with no game to be had was dinner, 45 minutes at a bar,
        # and then a cafe. On New Year's Eve it comes after only what is over in
        # time for midnight, spares included: a late start has fewer stops, not
        # a bar reached at a quarter past.
        last_bar = next(
            (
                s for s in template
                if bar_last
                and (countdown or late_bar)
                and s.role == "drinks"
                and s not in left_out
            ),
            None,
        )

        def _in_time(tmpl: TemplateStop) -> bool:
            return (
                last_bar is None
                or not countdown
                or _over_before_midnight(tmpl, cursor, calendar.start_min)
            )

        too_late: list[TemplateStop] = []
        for tmpl in opening.stops:
            if tmpl is last_bar:
                continue
            if _in_time(tmpl):
                await _place_stop(tmpl)
            else:
                too_late.append(tmpl)

        # A stop that could not be filled is made up from the plan's spares
        # (what a longer version of the same outing would have added), so that
        # ordering by time of day does not cost a sparse area a stop it used
        # to get. A stop a review left out is not made up: the plan is that
        # much shorter.
        full = len(template) - len(left_out)
        spares = list(opening.spares)
        if last_bar is not None:
            before_spares = len(slots)
            for tmpl in tuple(spares):
                if len(slots) >= full - 1:
                    break
                if _in_time(tmpl):
                    spares.remove(tmpl)
                    await _place_stop(tmpl)
            bar_found = await _place_stop(last_bar)
            if late_bar and not bar_found and len(slots) > before_spares:
                # What went in before the bar may be what made it too late for
                # it. Then the bar has its usual place, and that comes after.
                await _build(bar_last=False)
                return
            # Nothing comes after the bar. With none to be had it is a night
            # like any other, and what was too late for midnight is not.
            spares = [] if bar_found else too_late + spares
        if len(slots) < full:
            if not slots:
                # Nothing placed yet, so a plan moved to its meal hour can go
                # back to the time that was chosen for its spares.
                cursor = time(hour=chosen_start[0], minute=chosen_start[1])
            for tmpl in spares:
                if len(slots) >= full:
                    break
                await _place_stop(tmpl)
        if not slots:
            for tmpl in skipped_meals:
                if await _place_stop(tmpl, any_hour=True):
                    break

    async def _build_near() -> None:
        """_build under the plain rules. When the plan comes out short it is
        built once more as it always was, to see what holding each stop near
        the one before it cost; the near plan stands unless that was too much
        (_NEAR_RULE_MAY_COST_STOPS). Searches are remembered, so the second
        build costs none."""
        nonlocal keep_near, outdoor_skipped
        keep_near = near_and_early
        await _build()
        if not keep_near or len(slots) >= len(template) - len(left_out):
            return
        near_plan, near_rain = list(slots), outdoor_skipped
        keep_near = False
        try:
            await _build()
        finally:
            keep_near = near_and_early

        if _near_rule_gives_way(near_plan, slots):
            logger.info(
                "quest_near_rule_gave_way stops_near=%d stops_any=%d", len(near_plan), len(slots)
            )
            return
        if len(slots) > len(near_plan):
            logger.info("quest_near_rule_cost_a_stop stops=%d", len(near_plan))
        slots[:] = near_plan
        outdoor_skipped = near_rain

    async def _apply_review(first_plan: list[_Slot]) -> None:
        """Ask what a local would change, then build the plan again by the
        rules with that advice. What it may change is limited (see
        _SWAP_EXTRA_M and the lines after it), and the first plan stays when
        the advice does not leave a whole plan or spreads it out."""
        nonlocal outdoor_skipped
        first_rain = outdoor_skipped
        # What people come to the area for is not the review's to change: a
        # beach, or a lake, promenade or landmark that was named for the area.
        known_for = frozenset(
            slot.place.provider_id
            for slot in first_plan
            if (slot.place.primary_type or "").casefold() == "beach"
            or (
                searched_under(slot.place.primary_type) is not None
                and any(slot.place.provider_id == spot.provider_id for spot in known_spots)
            )
        )
        verdicts = await plan_ai.review(
            area=where,
            occasion=req.occasion.value,
            day=f"{plan_day:%A}" if plan_day is not None else "day",
            hour=f"{first_plan[0].start:%H:%M}",
            budget=req.cost_estimate.value,
            stops=_for_review(first_plan, known_for),
        )
        judged = {v.index: v for v in verdicts}
        swapped: list[int] = []
        # Stops it would leave out as a long ride, with its reason. Each gets
        # a nearer place if there is one. The stops after it were chosen from
        # where that ride ended (second trial: the bowling went, and the
        # dessert and the bar stayed 2.9 km away beside where it had been),
        # so they are chosen again from where the plan now is.
        far: list[tuple[int, str]] = []
        chosen_again = False
        for index, slot in enumerate(first_plan):
            verdict = judged.get(index)
            action = verdict.action if verdict is not None else "keep"
            name = slot.place.name
            reason = f" ({verdict.reason})" if verdict is not None and verdict.reason else ""
            other = (
                slot.others[verdict.alternative]
                if action == "swap" and verdict.alternative is not None
                else None
            )
            if action != "keep" and slot.place.provider_id in known_for:
                ai_notes.append(
                    f"Review: would {action} {name}{reason}. Kept: it is what the area is known for."
                )
                action = "keep"
            elif action == "drop" and (why_out := _may_be_left_out(first_plan, index)) is None:
                if slot.tmpl.role != "meal" and reason:
                    ai_notes.append(
                        f"Review: would leave out {name}{reason}. This stop may not be "
                        "left out so it gets the next best place instead."
                    )
                    action = "swap"
                else:
                    ai_notes.append(f"Review: would leave out {name}{reason}. Kept.")
                    action = "keep"
            elif action == "drop" and why_out == "ride":
                action = "nearer"
            elif action == "drop":
                ai_notes.append(f"Review: left out {name}{reason}.")
            elif action == "swap":
                ai_notes.append(
                    f"Review: swapped {name} for {other.name if other else 'the next best'}{reason}."
                )
            elif verdict is not None and verdict.why:
                # Its own words about the place, which nothing here can
                # check: for whoever judges the trial, not for visitors.
                ai_notes.append(f"Review: kept {name}. Its line: {verdict.why}.")

            if action == "keep":
                if not chosen_again or slot.place.provider_id in known_for:
                    pinned.append((slot.tmpl, slot.place))
                continue
            ruled_out.add(slot.place.provider_id)
            if action == "drop":
                left_out.append(slot.tmpl)
                continue
            if action == "nearer":
                far.append((index, reason))
                chosen_again = True
                continue
            if chosen_again:
                continue
            swapped.append(index)
            if other is not None:
                pinned.append((slot.tmpl, other))
        if not ruled_out:
            return
        await _build()

        # A stop that was a long ride: the nearer place it now has, or none.
        again = False
        for index, reason in far:
            old = first_plan[index]
            now = next((i for i, slot in enumerate(slots) if slot.tmpl is old.tmpl), None)
            if now is not None and now > 0 and _between_m(slots[now - 1], slots[now]) <= _DROP_RIDE_M:
                ai_notes.append(
                    f"Review: {old.place.name} was a long ride{reason}. "
                    f"{slots[now].place.name} is nearer and took its place."
                )
                continue
            ai_notes.append(
                f"Review: left out {old.place.name}{reason}. Nothing nearer could take its place."
            )
            no_nearer.append(old.tmpl)
            again = again or now is not None
        gone = (*left_out, *no_nearer)

        # A swap is undone, once, and the place the rules chose goes back,
        # when the stop came out further from the stops around it, rated well
        # below what it replaced, or not filled at all.
        basis = [slot for slot in first_plan if not any(slot.tmpl is t for t in gone)]
        undone = False
        for old in (first_plan[index] for index in swapped):
            was = next(i for i, slot in enumerate(basis) if slot.tmpl is old.tmpl)
            now = next((i for i, slot in enumerate(slots) if slot.tmpl is old.tmpl), None)
            if now is None:
                fault = "left the stop with no place"
            elif _spreads_out(_hops_beside(basis, was), _hops_beside(slots, now)):
                fault = f"put {slots[now].place.name} further from the rest"
            elif (slots[now].place.rating or 0.0) < round(
                (old.place.rating or 0.0) - _SWAP_MAX_RATING_DROP, 2
            ):
                fault = f"put the lower rated {slots[now].place.name} there"
            else:
                continue
            ai_notes.append(
                f"Review: its change to {old.place.name} {fault} so {old.place.name} was kept."
            )
            ruled_out.discard(old.place.provider_id)
            pinned[:] = [(tmpl, place) for tmpl, place in pinned if tmpl is not old.tmpl]
            pinned.append((old.tmpl, old.place))
            undone = True
        if undone or again:
            await _build()

        had_meal = any(slot.tmpl.role == "meal" for slot in first_plan)
        whole = (
            len(slots) >= min(2, len(first_plan))
            and len(slots) >= len(basis)
            and (not had_meal or any(slot.tmpl.role == "meal" for slot in slots))
            and (not _no_splurge(slots) or _no_splurge(first_plan))
        )
        compact = _hops_m(slots) <= _hops_m(basis) + _REVIEW_MAX_ADDED_M
        if whole and compact:
            logger.info(
                "quest_review_applied swapped_or_dropped=%d stops=%d",
                len(ruled_out), len(slots),
            )
            return
        logger.info("quest_review_not_applied stops=%d whole=%s", len(slots), whole)
        no_nearer.clear()
        slots[:] = first_plan
        outdoor_skipped = first_rain
        ai_notes.append(
            "Review: its changes did not make a full plan so the first plan was kept."
            if not whole
            else "Review: its changes spread the plan out so the first plan was kept."
        )

    day_part = _spoken_day_part(req, start_hm)

    def _true_cost() -> CostEstimate:
        """What the plan may call itself: no splurge when its dinner is not."""
        return CostEstimate.mid if _no_splurge(slots) else req.cost_estimate

    def _scheduled() -> list[Stop]:
        timed = _schedule(
            slots,
            None if _no_splurge(slots) else req.cost_estimate,
            (slots[0].start.hour, slots[0].start.minute),
            req.duration_hours,
        )
        if countdown or late_bar:
            # Held here, on the finished times, so that everything read from
            # them (the plan's length, the intro) has the longer stop.
            hold = _held_for_midnight if countdown else _held_late
            timed[-1] = hold(slots[-1].tmpl, timed[-1], _minutes(timed[0].time_block_start))
        return timed

    async def _intro(stops: list[Stop]) -> str:
        # The facts the intro is written from. The model is told to use no others.
        stop_summaries = [
            {
                "name": s.place.name,
                "role": slot.tmpl.role,
                "primary_type": s.place.primary_type,
                "start": s.time_block_start,
                "end": s.time_block_end,
                "travel_to_next_minutes": s.travel_to_next_minutes,
                "travel_mode": s.travel_mode.value if s.travel_mode else None,
            }
            for slot, s in zip(slots, stops)
        ]
        return await generate_quest_narrative(
            location=where,
            occasion=req.occasion.value,
            cost_estimate=_true_cost().value,
            people=req.people,
            stop_summaries=stop_summaries,
            day_part=day_part.value,
            day_name=_day_name(plan_day, day_part),
        )

    # What the area is known for is asked while the plan is first put together
    # by the rules, not before: the answer took 0.5 to 10 seconds in the first
    # trial, and the searches it waits beside are remembered, so putting the
    # plan together again with the answer costs no search.
    asking: asyncio.Future[list[PlaceItem]] | None = None
    if ask_known_for:
        asking = asyncio.ensure_future(_known_for_spots(
            service, req, where, anchor, f"{sh:02d}:{sm:02d}", plan_part.value, ai_notes,
        ))
    try:
        best: tuple[tuple[bool, int], list[_Opening], list[_Slot], bool] | None = None
        for openings in ways:
            await _build_near()
            dines = any(slot.tmpl.role == "meal" for slot in slots)
            if best is None or (dines, len(slots)) > best[0]:
                best = (dines, len(slots)), openings, list(slots), outdoor_skipped
            if (
                len(slots) >= _CARD_MIN_STOPS
                if card is not None
                else dines and len(slots) >= min(2, wanted)
            ):
                break
        if best is not None:
            _, openings, slots[:], outdoor_skipped = best
        rules_plan = list(slots)
        if asking is not None:
            try:
                known_spots.extend(await asking)
            except Exception as exc:  # noqa: BLE001 - a plan must not fail over the trial
                logger.warning("quest_known_for_failed err_type=%s", exc.__class__.__name__)
            def _a_beach(place: PlaceItem) -> bool:
                return (place.primary_type or "").casefold() == "beach"

            if any(_a_beach(slot.place) for slot in slots) and not any(
                _a_beach(spot) for spot in known_spots
            ):
                # The rules found the walk its beach, and the model named no
                # beach: it did not weigh one. A promenade or a park it named
                # does not take the beach's place (second trial: Miramar Beach
                # gave way to a riverfront walk). Where it named the beach as
                # well, its order stands (Marine Drive, then the Chowpatty).
                for spot in [
                    spot for spot in known_spots
                    if searched_under(spot.primary_type) is not None
                    and (spot.primary_type or "").casefold() != "beach"
                ]:
                    known_spots.remove(spot)
                    ai_notes.append(f"Known for: {spot.name} is not the walk. The beach is.")
            if known_spots:
                await _build_near()
                # A place to eat, drink, shop or play that was named is not
                # worth a plan more spread out than the rules' own (third run:
                # a famous dinner 1.4 km from the rest of an evening that had
                # been all on foot). Those stops are left to the rules. A lake
                # or a promenade that was named stays: that may be the ride.
                named_here = [
                    spot for spot in known_spots
                    if searched_under(spot.primary_type) is None
                    and any(slot.place.provider_id == spot.provider_id for slot in slots)
                ]
                if named_here and _hops_m(slots) > _hops_m(rules_plan) + _REVIEW_MAX_ADDED_M:
                    for spot in named_here:
                        known_spots.remove(spot)
                        ai_notes.append(
                            f"Known for: {spot.name} would spread the plan out so it is not used."
                        )
                    await _build_near()
    finally:
        if asking is not None and not asking.done():
            asking.cancel()

    # The intro for the plan as it stands is written while the plan is being
    # reviewed, and used when the review changes nothing.
    early_intro: asyncio.Future[str] | None = None
    if ask_review and len(slots) >= 2:
        first_plan, first_rain = list(slots), outdoor_skipped
        early_intro = asyncio.ensure_future(_intro(_scheduled()))
        try:
            await _apply_review(first_plan)
        except Exception as exc:  # noqa: BLE001 - a plan must not fail over the trial
            logger.warning("quest_review_failed err_type=%s", exc.__class__.__name__)
            slots[:] = first_plan
            outdoor_skipped = first_rain
        except BaseException:
            early_intro.cancel()
            raise
        if [slot.place.provider_id for slot in slots] != [
            slot.place.provider_id for slot in first_plan
        ]:
            early_intro.cancel()
            early_intro = None

    if service.failures and len(slots) < (1 if card is None else _CARD_MIN_STOPS):
        logger.warning(
            "quest_search_failed location=%r errors=%s",
            where, ",".join(sorted(service.failures)),
        )
        raise SearchUnavailableError(_SEARCH_FAILED_MESSAGE)

    if card is not None and len(slots) < _CARD_MIN_STOPS and anchor is not None:
        logger.info(
            "quest_card_not_playable card=%s places=%s stops=%d",
            card.value, card_places_exist, len(slots),
        )
        area_name = _short_area(where)
        about = ways[0][0].lead
        cannot_do_without = isinstance(about, KeyStop) and all(
            isinstance(way[0].lead, KeyStop) for way in ways
        )
        if slots or not cannot_do_without:
            # What it is about is open, or it is about nothing in particular.
            raise CardNotPlayable(
                f"We couldn't find enough open around {area_name} at that time, "
                "so pick another time or a bigger area.",
                CardNotPlayable.SHUT_THEN,
            )
        if card_places_exist:
            raise CardNotPlayable(
                f"We couldn't find {about.one} open at that time in or around {area_name}, "
                "so pick another time or another quest.",
                CardNotPlayable.SHUT_THEN,
            )
        raise CardNotPlayable(
            f"We couldn't find {about.one} in or around {area_name}, "
            "so pick another quest or a bigger area.",
            CardNotPlayable.NOT_HERE,
        )

    if not slots:
        # Every search was answered, and none had a place for any stop.
        logger.warning(
            "quest_no_places location=%r: if the area is a real one, check the "
            "Places API key, its quota and the search failures logged above",
            where,
        )
        # A position shared from the device has no spelling to check.
        advice = (
            "try typing the name of a bigger area nearby"
            if _COORDS_RE.match(req.location)
            else "check the spelling or try a bigger area nearby"
        )
        raise ValueError(f"We couldn't find any places for a quest in {where}, so {advice}.")

    stops = _scheduled()

    # No rupee total for an outing that is not paid for in rupees.
    in_rupees = all(charges_in_rupees(s.place) for s in stops)
    # A start that moved from the one chosen says why, so nobody plans their
    # evening around a time the plan does not keep.
    if start_note is not None and (evening_out or card is not None):
        # Dinner, or a coffee an hour before it, can be later than right away.
        # So can the first hour at which a card can be played.
        start_note = f"{past_now}{_clock_label(_minutes(stops[0].time_block_start))}."
    elif req.start_time is not None and start_note is None:
        asked = chosen_start[0] * 60 + chosen_start[1]
        begins = _minutes(stops[0].time_block_start)
        late = (begins - asked) % (24 * 60)
        if 10 <= late <= 6 * 60:
            first = slots[0].tmpl
            # The meal a card's start is timed for, if that is why it moved.
            timed_for = next(
                (
                    slot.tmpl for slot in slots[1:]
                    if card is not None
                    and slot.tmpl.role == "meal"
                    and any(way.starts_from == begins for way in ways_to_play(card, asked))
                ),
                None,
            )
            if timed_for is not None and meal_hour is not None:
                meal = "Dinner" if timed_for.family is DINNER_FAMILY else "Lunch"
                start_note = (
                    f"{meal} places get going around "
                    f"{_clock_label(meal_hour[0] * 60 + meal_hour[1])}, so this "
                    f"plan starts at {_clock_label(begins)}, not at {_clock_label(asked)}."
                )
            elif first.role == "meal":
                meal = "Dinner" if first.family is DINNER_FAMILY else "Lunch"
                start_note = (
                    f"{meal} places get going around {_clock_label(begins)}, so this "
                    f"plan starts then, not at {_clock_label(asked)}."
                )
            elif card is not None:
                start_note = (
                    f"This quest works best from {_clock_label(begins)}, "
                    f"so it starts then, not at {_clock_label(asked)}."
                )
            elif first.role == "coffee" and openings is dark_openings and meal_hour is not None:
                # Dinner's hour is what this one waits for, not the cafe's.
                meal_min = meal_hour[0] * 60 + meal_hour[1]
                start_note = (
                    f"Dinner places get going around {_clock_label(meal_min)}, so this "
                    f"plan starts at {_clock_label(begins)}, not at {_clock_label(asked)}."
                )
            else:
                start_note = (
                    f"Nothing that suits this plan is open before {_clock_label(begins)}, "
                    f"so it starts then, not at {_clock_label(asked)}."
                )
            logger.info("quest_start_moved_to_open minutes=%d", late)

    priced = [s for s in stops if in_rupees and s.est_cost_per_person_min_inr is not None]
    est_total_min = sum(s.est_cost_per_person_min_inr or 0 for s in priced) if priced else None
    est_total_max = sum(s.est_cost_per_person_max_inr or 0 for s in priced) if priced else None

    source_counts = Counter((s.price_source or PRICE_SOURCE_UNKNOWN) for s in stops)
    logger.info(
        "quest_price_profile cost=%s stops=%d sources=%s est_total_pp=%s-%s variety_seed=%s",
        req.cost_estimate.value,
        len(stops),
        dict(source_counts),
        est_total_min,
        est_total_max,
        req.variety_seed,
    )
    if card is not None:
        logger.info("quest_card_made card=%s stops=%d", card.value, len(stops))

    narrative: str | None = None
    if early_intro is not None:
        try:
            narrative = await early_intro
        except Exception as exc:  # noqa: BLE001 - written again below
            logger.warning("quest_early_intro_failed err_type=%s", exc.__class__.__name__)
    if narrative is None:
        # A card's quest is introduced by its rule, which the site has.
        narrative = await _intro(stops) if card is None else ""
    if _no_splurge(slots):
        logger.info("quest_no_splurge_dinner")
        room = NARRATIVE_MAX - len(_NO_SPLURGE_NOTE) - 1
        if len(narrative) > room:
            # Up to the end of the last sentence that fits.
            narrative = narrative[:narrative.rfind(".", 0, room) + 1] or narrative[:room]
        narrative = f"{_NO_SPLURGE_NOTE} {narrative}".rstrip()

    # Total quest duration: first stop start → last stop end (crossing midnight handled)
    first_min = stops[0].time_block_start.hour * 60 + stops[0].time_block_start.minute
    last_min = stops[-1].time_block_end.hour * 60 + stops[-1].time_block_end.minute
    if last_min < first_min:
        last_min += 24 * 60  # crossed midnight
    total_duration_minutes = last_min - first_min

    area = (req.location_label or "").strip() or req.location
    return Quest(
        title=(
            _quest_title(req.occasion, _true_cost(), area, day_part, plan_day)
            if card is None
            else _in_area(CARD_TITLES[card], area)
        ),
        occasion=req.occasion,
        stops=stops,
        total_duration_minutes=total_duration_minutes,
        total_cost_estimate=_true_cost(),
        est_total_per_person_min_inr=est_total_min,
        est_total_per_person_max_inr=est_total_max,
        weather_note=(
            "Rain looks likely around your start time, so we kept the plan indoors."
            if outdoor_skipped
            else None
        ),
        origin="generated",
        narrative=narrative,
        outing_date=plan_day,
        start_note=start_note,
        card=card,
        ai_notes=ai_notes or None,
    )
