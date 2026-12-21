"""What to look for when someone says what was wrong with a stop.

Swap used to answer with six more of the same. A reason ("quieter", "fancier")
says which way to move instead. Each one costs a single search, as before:
by phrase where the difference is one no place type can tell, by type where
the answer is another kind of place.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time

from models import Occasion, Stop, StopCategory, SwapReason
from quest_generator import _DAYLIGHT_LAST_START_MIN
from quest_ideas import GAMES, NEW_THING
from quest_templates import (
    CAFE,
    DESSERT,
    DRINKS,
    FAMILY_FUN,
    LATE_SHOW,
    MEAL,
    NIGHTCAP,
    QUIET,
    SIGHT,
    STROLL,
    SWEET_PRIMARY_TYPES,
    TREAT,
    TemplateStop,
)


@dataclass(frozen=True)
class ReasonSearch:
    places_type: str
    category: StopCategory
    # What belongs in the answer, so the right kind is listed first.
    wanted: TemplateStop
    phrase: str | None = None
    note: str | None = None
    # Leave out places that mainly are what the stop already was.
    other_types_only: bool = False
    # Leave out places that cost no more than the stop does.
    dearer_only: bool = False


_FOOD = {
    StopCategory.restaurant: ("restaurant", MEAL),
    StopCategory.cafe: ("cafe", CAFE),
    StopCategory.bar: ("bar", DRINKS),
}

# (reason, what the stop is) -> the phrase, and what to say of what it finds.
_PHRASES: dict[tuple[SwapReason, StopCategory], tuple[str, str]] = {
    (SwapReason.quieter, StopCategory.restaurant): (
        "quiet restaurant good for conversation", "comes up for quiet meals"),
    (SwapReason.quieter, StopCategory.cafe): (
        "quiet cozy cafe", "comes up for quiet coffee"),
    (SwapReason.quieter, StopCategory.bar): (
        "quiet bar good for conversation", "comes up for quiet drinks"),
    (SwapReason.livelier, StopCategory.restaurant): (
        "lively fun restaurant with a buzzing atmosphere", "comes up for a lively meal"),
    (SwapReason.livelier, StopCategory.cafe): (
        "fun cafe with board games or activities", "comes up for cafes with something to do"),
    (SwapReason.livelier, StopCategory.bar): (
        "lively bar with live music", "comes up for a lively night"),
    (SwapReason.fancier, StopCategory.restaurant): (
        "upscale fine dining restaurant", "comes up for a smarter meal"),
    (SwapReason.fancier, StopCategory.cafe): (
        "elegant upscale cafe", "comes up for a smarter coffee"),
    (SwapReason.fancier, StopCategory.bar): (
        "upscale cocktail bar", "comes up for smarter drinks"),
}


def _is_late(start: time) -> bool:
    minutes = start.hour * 60 + start.minute
    return minutes > _DAYLIGHT_LAST_START_MIN or minutes < 5 * 60


def reason_search(reason: SwapReason, stop: Stop, occasion: Occasion) -> ReasonSearch | None:
    """The search that answers a reason, or None when it makes no sense for
    the stop (there is no fancier park)."""
    category = stop.category
    primary = (stop.place.primary_type or "").casefold()

    if category in _FOOD:
        places_type, wanted = _FOOD[category]
        if reason != SwapReason.different:
            phrase, note = _PHRASES[(reason, category)]
            if category == StopCategory.bar and reason == SwapReason.quieter:
                wanted = NIGHTCAP
            return ReasonSearch(
                places_type, category, wanted, phrase, note,
                dearer_only=reason == SwapReason.fancier,
            )
        if category == StopCategory.cafe and primary not in SWEET_PRIMARY_TYPES:
            # Instead of another coffee: something sweet.
            sweet = TREAT if occasion == Occasion.family else DESSERT
            return ReasonSearch("bakery", category, sweet)
        return ReasonSearch(places_type, category, wanted, other_types_only=True)

    if reason == SwapReason.fancier:
        return None

    late = _is_late(stop.time_block_start)
    film = "movie_theater" in (primary, *(stop.place.types or [])) and (
        category == StopCategory.activity
    )
    arcade = primary in ("amusement_center", "video_arcade")

    if reason == SwapReason.quieter:
        if film or late:
            return ReasonSearch("cafe", StopCategory.cafe, CAFE)
        if primary == "art_gallery":
            return ReasonSearch("library", StopCategory.attraction, QUIET)
        return ReasonSearch("art_gallery", StopCategory.attraction, QUIET)

    if reason == SwapReason.livelier:
        if occasion == Occasion.family and category == StopCategory.activity and not late:
            # A family's activity is as likely a zoo as an arcade.
            zoo_or_park = "amusement_park" if arcade or primary == "bowling_alley" else "amusement_center"
            return ReasonSearch(zoo_or_park, StopCategory.activity, FAMILY_FUN)
        return ReasonSearch(
            "bowling_alley" if arcade else "amusement_center",
            StopCategory.activity,
            GAMES if arcade else NEW_THING,
            other_types_only=True,
        )

    # Something different leaves that sort of outing altogether: another game
    # is what "more fun" is for.
    if category == StopCategory.activity:
        if not film:
            return ReasonSearch("movie_theater", StopCategory.activity, LATE_SHOW)
        if late:
            return ReasonSearch("bowling_alley", StopCategory.activity, GAMES)
        return ReasonSearch("tourist_attraction", StopCategory.attraction, SIGHT)
    if late:
        return ReasonSearch("movie_theater", StopCategory.activity, LATE_SHOW)
    if primary in ("park", "city_park", "garden", "botanical_garden"):
        return ReasonSearch("tourist_attraction", StopCategory.attraction, SIGHT, other_types_only=True)
    return ReasonSearch("park", StopCategory.attraction, STROLL, other_types_only=True)
