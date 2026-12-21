"""
Named plans for each mood, offered three at a time.

An Idea is an outing built around one lead stop: a game, a long lunch, a park.
It is only offered when that lead stop was really found, so "Game On" is never
a trip to a mall. The stops around it may be swapped for spares as usual.

A mood has several ideas; which ones are possible depends on who is going, the
time of day and the budget. quest_options.py picks and fills them.

A `name` must be true of the lead stop alone: the number of stops is the
visitor's choice, so "Coffee and a Walk" would be wrong for one stop.
"""

from dataclasses import dataclass, replace

from models import PLAY_TYPES, DayPart, Mood, Occasion, StopCategory
from quest_templates import (
    _FOR_CHILDREN_RE,
    _OUTDOORS,
    CAFE,
    DESSERT,
    DINNER,
    DRINKS,
    FAMILY_FUN,
    FAMILY_MORE,
    MEAL,
    NIGHTCAP,
    PLAY,
    QUIET,
    SIGHT,
    SIGHT_FAMILY,
    SOLO_SIGHT,
    STROLL,
    TREAT,
    DayPlan,
    TemplateStop,
    TypeFamily,
    _plan,
)

# ── Stops that say what a mood means ──────────────────────────────────────────

# Games open around 11, so a morning coffee before one is a longer sit.
LONG_CAFE = replace(CAFE, dwell_min=60)

_TALK = {
    "phrase": "quiet restaurant good for conversation",
    "splurge_phrase": "elegant quiet restaurant with good ambience",
    "phrase_note": "comes up for quiet places to talk",
    # A long lunch is not an hour.
    "dwell_min": 90,
}
TALK_MEAL = replace(MEAL, **_TALK)
TALK_DINNER = replace(DINNER, **_TALK)
TALK_CAFE = replace(
    CAFE,
    phrase="cozy cafe to sit and talk",
    phrase_note="comes up for cosy places to sit and talk",
    dwell_min=60,
)
TALK_BAR = replace(
    NIGHTCAP,
    phrase="quiet bar good for conversation",
    splurge_phrase="elegant cocktail lounge",
    phrase_note="comes up for quiet drinks",
    # The busiest bar nearby is the opposite of what was asked for.
    phrase_only=True,
)

_GREAT_FOOD = {
    "phrase": "must try local restaurant famous for its food",
    "splurge_phrase": "best fine dining restaurant",
    "phrase_note": "comes up for food worth going out for",
}
GREAT_MEAL = replace(MEAL, **_GREAT_FOOD)
GREAT_DINNER = replace(DINNER, **_GREAT_FOOD)
_UNUSUAL_FOOD = {
    "phrase": "restaurant with an unusual cuisine or theme",
    "splurge_phrase": "restaurant with a chef's tasting menu",
    "phrase_note": "comes up for something out of the ordinary",
    "phrase_only": True,
}
UNUSUAL_MEAL = replace(MEAL, **_UNUSUAL_FOOD)
UNUSUAL_DINNER = replace(DINNER, **_UNUSUAL_FOOD)
BREAKFAST = replace(
    CAFE,
    phrase="cafe known for a good breakfast",
    phrase_note="comes up for breakfast",
    dwell_min=60,
)

_OPEN_AIR = {
    "phrase": "restaurant with outdoor seating",
    "splurge_phrase": "rooftop fine dining restaurant with a view",
    "phrase_note": "comes up for outdoor seating",
    "phrase_only": True,
}
OPEN_MEAL = replace(MEAL, **_OPEN_AIR)
OPEN_DINNER = replace(DINNER, **_OPEN_AIR)
OPEN_CAFE = replace(
    CAFE,
    phrase="cafe with a garden or outdoor seating",
    phrase_note="comes up for outdoor seating",
    phrase_only=True,
)
OPEN_BAR = replace(
    NIGHTCAP,
    phrase="rooftop bar with a view",
    phrase_note="comes up for rooftops with a view",
    phrase_only=True,
)

_GAMES_FAMILY = TypeFamily(primary=PLAY_TYPES)
# Bowling and arcades: no mall, sight or film will do instead.
GAMES = TemplateStop(
    category=StopCategory.activity,
    places_types=("bowling_alley", "amusement_center"),
    role="activity",
    family=_GAMES_FAMILY,
    avoid_names=_FOR_CHILDREN_RE,
)
NEW_THING = TemplateStop(
    category=StopCategory.activity,
    places_types=("amusement_center",),
    role="activity",
    family=TypeFamily(primary=PLAY_TYPES - {"bowling_alley"}),
    avoid_names=_FOR_CHILDREN_RE,
    phrase="escape room, go karting, trampoline park or VR games",
    phrase_note="comes up for things to try",
)
# Mirrors FILM_MINUTES (models.py): a film outlasts other activities.
FILM = TemplateStop(
    category=StopCategory.activity,
    places_types=("movie_theater",),
    role="activity",
    family=TypeFamily(primary=frozenset({"movie_theater"})),
    dwell_min=150,
)
MUSIC = replace(
    DRINKS,
    places_types=("bar",),
    phrase="bar with live music",
    phrase_note="comes up for live music",
    phrase_only=True,
)
PARK = TemplateStop(
    category=StopCategory.attraction,
    places_types=("park",),
    role="walk",
    family=TypeFamily(primary=_OUTDOORS),
    avoid_names=_FOR_CHILDREN_RE,
    dwell_min=45,
)
LANDMARK = TemplateStop(
    category=StopCategory.attraction,
    places_types=("tourist_attraction",),
    role="sight",
    family=SIGHT_FAMILY,
    avoid_names=_FOR_CHILDREN_RE,
    dwell_min=45,
)


# ── Who is going ──────────────────────────────────────────────────────────────

# Stops that differ by company. None leaves the stop out: a family plan has no
# bars in it.
_FOR_OCCASION: dict[Occasion, dict[TemplateStop, TemplateStop | None]] = {
    Occasion.date: {DRINKS: NIGHTCAP},
    Occasion.friends: {},
    Occasion.solo: {DRINKS: NIGHTCAP, SIGHT: SOLO_SIGHT},
    Occasion.family: {
        STROLL: FAMILY_FUN,
        PLAY: FAMILY_FUN,
        SIGHT: FAMILY_MORE,
        DESSERT: TREAT,
        DRINKS: None,
        NIGHTCAP: None,
        # A play area for children is the point here.
        GAMES: replace(GAMES, avoid_names=None),
        NEW_THING: replace(NEW_THING, avoid_names=None),
        PARK: replace(PARK, avoid_names=None),
    },
}


def _adapt(plan: DayPlan, occasion: Occasion) -> DayPlan:
    changes = _FOR_OCCASION[occasion]

    def swap(stops: tuple[TemplateStop, ...]) -> tuple[TemplateStop, ...]:
        out: list[TemplateStop] = []
        for stop in stops:
            changed = changes.get(stop, stop)
            if changed is not None and changed not in out:
                out.append(changed)
        return tuple(out)

    return DayPlan(sequence=swap(plan.sequence), keep=swap(plan.keep))


# ── The ideas ─────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Idea:
    key: str
    mood: Mood
    name: str
    line: str
    # The plan at each time of day it works. The first stop of `keep` is the
    # lead: the one the idea is named for.
    plans: dict[DayPart, DayPlan]
    # A different name at some times of day ("A Long Lunch", "A Long Dinner").
    names: dict[DayPart, str] | None = None
    adults_only: bool = False

    def name_at(self, part: DayPart) -> str:
        return (self.names or {}).get(part, self.name)

    def plan_for(self, occasion: Occasion, part: DayPart) -> DayPlan | None:
        """The plan for this company at this time, or None when it has none."""
        plan = self.plans.get(part)
        if plan is None or (self.adults_only and occasion == Occasion.family):
            return None
        return _adapt(plan, occasion)


_M, _A, _E, _N = DayPart.morning, DayPart.afternoon, DayPart.evening, DayPart.night

_ALL_IDEAS = (
    # ── Just talk ──
    Idea(
        "long_table", Mood.talk, "A Long Lunch",
        "One good table and no rush to leave it.",
        {
            _A: _plan(TALK_MEAL, TALK_CAFE, SIGHT, STROLL,
                      keep=(TALK_MEAL, TALK_CAFE, STROLL, SIGHT)),
            _E: _plan(STROLL, TALK_DINNER, DESSERT, NIGHTCAP,
                      keep=(TALK_DINNER, DESSERT, STROLL, NIGHTCAP)),
            _N: _plan(TALK_DINNER, DESSERT, NIGHTCAP),
        },
        names={_E: "A Long Dinner", _N: "A Long Dinner"},
    ),
    Idea(
        "slow_coffee", Mood.talk, "An Unhurried Coffee",
        "Somewhere comfortable to sit, with nothing to hurry for.",
        {
            _M: _plan(STROLL, TALK_CAFE, SIGHT, MEAL,
                      keep=(TALK_CAFE, STROLL, SIGHT, MEAL)),
            _A: _plan(TALK_CAFE, SIGHT, DESSERT, STROLL),
            _E: _plan(STROLL, TALK_CAFE, DINNER, DESSERT,
                      keep=(TALK_CAFE, STROLL, DINNER, DESSERT)),
            _N: _plan(TALK_CAFE, DESSERT),
        },
        names={_N: "A Late Coffee"},
    ),
    Idea(
        "quiet_corner", Mood.talk, "Somewhere Quiet",
        "A gallery, a park or a bookshop: easy company, no noise.",
        {
            _M: _plan(TALK_CAFE, QUIET, MEAL, keep=(QUIET, TALK_CAFE, MEAL)),
            _A: _plan(QUIET, TALK_CAFE, SIGHT, STROLL),
            _E: _plan(QUIET, TALK_CAFE, DINNER, DESSERT),
        },
    ),
    Idea(
        "quiet_drink", Mood.talk, "A Quiet Drink",
        "A bar you can hear each other in.",
        {
            _E: _plan(DINNER, TALK_BAR, DESSERT, keep=(TALK_BAR, DINNER, DESSERT)),
            _N: _plan(DINNER, TALK_BAR, DESSERT, keep=(TALK_BAR, DINNER, DESSERT)),
        },
        adults_only=True,
    ),
    # ── Do something fun ──
    Idea(
        "games", Mood.fun, "Game On",
        "Bowling or an arcade, and someone has to lose.",
        {
            _M: _plan(LONG_CAFE, GAMES, MEAL, DESSERT,
                      keep=(GAMES, LONG_CAFE, MEAL, DESSERT)),
            _A: _plan(MEAL, GAMES, DESSERT, DRINKS,
                      keep=(GAMES, MEAL, DRINKS, DESSERT)),
            _E: _plan(GAMES, DINNER, DESSERT, DRINKS,
                      keep=(GAMES, DINNER, DRINKS, DESSERT)),
            _N: _plan(DINNER, GAMES, DESSERT, DRINKS,
                      keep=(GAMES, DINNER, DRINKS, DESSERT)),
        },
    ),
    Idea(
        "new_thing", Mood.fun, "Something New to Try",
        "The kind of place you have walked past and never gone into.",
        {
            _M: _plan(LONG_CAFE, NEW_THING, MEAL, DESSERT,
                      keep=(NEW_THING, LONG_CAFE, MEAL, DESSERT)),
            _A: _plan(NEW_THING, MEAL, DESSERT, DRINKS),
            _E: _plan(NEW_THING, DINNER, DRINKS, DESSERT),
            _N: _plan(NEW_THING, DINNER, DRINKS, DESSERT),
        },
    ),
    Idea(
        "film", Mood.fun, "Catch a Film",
        "Two hours in the dark, and plenty to argue about after.",
        {
            _M: _plan(FILM, MEAL, DESSERT),
            _A: _plan(FILM, DESSERT, DRINKS),
            _E: _plan(FILM, DINNER, DRINKS, DESSERT),
            _N: _plan(DINNER, DESSERT, FILM, keep=(FILM, DINNER, DESSERT)),
        },
    ),
    Idea(
        "music", Mood.fun, "Somewhere with Music",
        "A bar that comes up for live music. Check what is on before you go.",
        {
            _E: _plan(DINNER, MUSIC, DESSERT, keep=(MUSIC, DINNER, DESSERT)),
            _N: _plan(DINNER, MUSIC, DESSERT, keep=(MUSIC, DINNER, DESSERT)),
        },
        adults_only=True,
    ),
    # ── Eat really well ──
    Idea(
        "feast", Mood.food, "One Great Lunch",
        "Everything else is planned around the meal.",
        {
            _M: _plan(LONG_CAFE, STROLL, GREAT_MEAL, DESSERT,
                      keep=(GREAT_MEAL, STROLL, LONG_CAFE, DESSERT)),
            _A: _plan(GREAT_MEAL, DESSERT, SIGHT, STROLL),
            _E: _plan(STROLL, GREAT_DINNER, DESSERT, DRINKS,
                      keep=(GREAT_DINNER, DESSERT, DRINKS, STROLL)),
            _N: _plan(GREAT_DINNER, DESSERT, DRINKS),
        },
        names={_E: "One Great Dinner", _N: "One Great Dinner"},
    ),
    Idea(
        "breakfast", Mood.food, "A Proper Breakfast",
        "A sit-down start to the day, not a coffee in a hurry.",
        {_M: _plan(BREAKFAST, SIGHT, STROLL, MEAL)},
    ),
    Idea(
        "unusual", Mood.food, "Something Different to Eat",
        "Not the place you always end up at.",
        {
            _A: _plan(UNUSUAL_MEAL, SIGHT, DESSERT, STROLL),
            _E: _plan(STROLL, UNUSUAL_DINNER, DRINKS, DESSERT,
                      keep=(UNUSUAL_DINNER, DRINKS, DESSERT, STROLL)),
            _N: _plan(UNUSUAL_DINNER, DRINKS, DESSERT),
        },
    ),
    Idea(
        "sweet", Mood.food, "Something Sweet",
        "Skip the big meal and go straight to the good part.",
        {
            _M: _plan(DESSERT, STROLL, SIGHT, MEAL),
            _A: _plan(DESSERT, SIGHT, STROLL),
            _E: _plan(DESSERT, STROLL, DINNER, DRINKS),
            _N: _plan(DESSERT, DRINKS, CAFE),
        },
    ),
    Idea(
        "bites", Mood.food, "Bites and Drinks",
        "Order for the table and stay for another round.",
        {
            _A: _plan(MEAL, DRINKS, DESSERT, keep=(DRINKS, MEAL, DESSERT)),
            _E: _plan(DINNER, DRINKS, DESSERT, keep=(DRINKS, DINNER, DESSERT)),
            _N: _plan(DINNER, DRINKS, DESSERT, keep=(DRINKS, DINNER, DESSERT)),
        },
        adults_only=True,
    ),
    # ── Get outside ──
    Idea(
        "green", Mood.outside, "Out in the Green",
        "Trees, open sky and a proper walk.",
        {
            _M: _plan(PARK, CAFE, SIGHT, MEAL),
            _A: _plan(MEAL, DESSERT, PARK, keep=(PARK, MEAL, DESSERT)),
            _E: _plan(PARK, DINNER, DESSERT, DRINKS),
        },
    ),
    Idea(
        "open_table", Mood.outside, "A Table Outdoors",
        "Eat somewhere with air and a bit of sky.",
        {
            _A: _plan(OPEN_MEAL, SIGHT, DESSERT, STROLL),
            _E: _plan(STROLL, OPEN_DINNER, DESSERT, DRINKS,
                      keep=(OPEN_DINNER, DESSERT, DRINKS, STROLL)),
            _N: _plan(OPEN_DINNER, DESSERT, DRINKS),
        },
    ),
    Idea(
        "landmark", Mood.outside, "See the Sights",
        "Be a visitor in your own city for a bit.",
        {
            _M: _plan(CAFE, LANDMARK, STROLL, MEAL,
                      keep=(LANDMARK, CAFE, STROLL, MEAL)),
            _A: _plan(MEAL, LANDMARK, DESSERT, STROLL,
                      keep=(LANDMARK, MEAL, DESSERT, STROLL)),
        },
    ),
    Idea(
        "open_coffee", Mood.outside, "Coffee in the Open",
        "A garden or a terrace, and no walls for a while.",
        {
            _M: _plan(OPEN_CAFE, STROLL, SIGHT, MEAL),
            _A: _plan(OPEN_CAFE, SIGHT, DESSERT, STROLL),
            _E: _plan(OPEN_CAFE, DINNER, DESSERT, DRINKS),
            _N: _plan(OPEN_CAFE, DESSERT),
        },
    ),
    Idea(
        "rooftop", Mood.outside, "Drinks with a View",
        "Up high, with the city lights doing the work.",
        {
            _E: _plan(DINNER, OPEN_BAR, DESSERT, keep=(OPEN_BAR, DINNER, DESSERT)),
            _N: _plan(DINNER, OPEN_BAR, DESSERT, keep=(OPEN_BAR, DINNER, DESSERT)),
        },
        adults_only=True,
    ),
)

IDEAS: dict[str, Idea] = {idea.key: idea for idea in _ALL_IDEAS}

# Moods in the order "Surprise me" draws from them, so its three plans are
# three different sorts of outing.
SURPRISE_ORDER = (Mood.fun, Mood.outside, Mood.talk, Mood.food)

# The order to try a mood's ideas in, where it is not the order above.
_ORDER: dict[tuple[Occasion, Mood], tuple[str, ...]] = {
    (Occasion.solo, Mood.talk): ("slow_coffee", "quiet_corner", "long_table", "quiet_drink"),
    (Occasion.solo, Mood.fun): ("film", "new_thing", "games", "music"),
    (Occasion.date, Mood.fun): ("games", "film", "new_thing", "music"),
}


def ideas_for(mood: Mood, occasion: Occasion, part: DayPart) -> list[Idea]:
    """A mood's ideas that have a plan for this company at this time."""
    keys = _ORDER.get((occasion, mood))
    ideas = (
        [IDEAS[key] for key in keys]
        if keys
        else [idea for idea in _ALL_IDEAS if idea.mood == mood]
    )
    return [idea for idea in ideas if idea.plan_for(occasion, part) is not None]
