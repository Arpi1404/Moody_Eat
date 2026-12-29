"""
What goes into a quest, and in what order.

Three layers, each built from the one before:

  TypeFamily    – which places belong in a kind of stop, judged by the one type
                  Google says a place mainly is (its primary type).
  TemplateStop  – one kind of stop: what to search for and which family the
                  result should belong to.
  DayPlan       – the stops of an outing in the order they happen, for one
                  occasion at one time of day.

All values in places_types must be in ALLOWED_NEARBY_TYPES (models.py).
"""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field, replace

from models import COURT_TYPES, PLAY_TYPES, DayPart, Occasion, StopCategory, StopMove


# ── Type families ─────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class TypeFamily:
    """The primary types that belong in a kind of stop.

    A search for `bar` returns every place *tagged* bar, and a pizzeria that
    serves beer is tagged bar. Its primary type is still `pizza_restaurant`,
    which is what this checks.
    """

    primary: frozenset[str]
    # Also accept any primary type with this ending. Restaurants come in about
    # 150 cuisine types and Google keeps adding more.
    suffix: str | None = None
    # Never accepted, even when the suffix matches.
    excluded: frozenset[str] = frozenset()
    # Primary types that count only when the place also carries one of
    # `counter_tags`: a bakery or cake shop is somewhere to sit down only if
    # Google also calls it a cafe. Otherwise it is a counter, or a shop that
    # takes cake orders.
    counter: frozenset[str] = frozenset()
    counter_tags: frozenset[str] = frozenset()

    def accepts(self, primary_type: str | None, types: Iterable[str] | None) -> bool:
        """True when a place belongs. A place with no primary type has only
        its tags to go by, and it was found by one of them, so it is accepted."""
        if not primary_type:
            return True
        primary = primary_type.casefold()
        if primary in self.excluded:
            return False
        if primary in self.primary:
            return True
        if self.suffix and primary.endswith(self.suffix):
            return True
        if primary in self.counter:
            return bool(self.counter_tags & {t.casefold() for t in (types or [])})
        return False


# Somewhere to sit down over a coffee.
_CAFE_TYPES = frozenset({
    "cafe", "coffee_shop", "coffee_roastery", "tea_house", "cat_cafe",
    "dog_cafe", "pastry_shop",
})
# Somewhere to have something sweet.
_SWEET_TYPES = frozenset({
    "dessert_shop", "dessert_restaurant", "ice_cream_shop", "chocolate_shop",
    "donut_shop", "juice_shop", "acai_shop",
})
# Sells baked or sweet things over a counter, with or without anywhere to sit.
_COUNTER_TYPES = frozenset({"bakery", "cake_shop", "confectionery", "candy_store"})

_OUTDOORS = frozenset({
    "park", "city_park", "national_park", "state_park", "garden",
    "botanical_garden", "lake", "river", "beach", "woods", "nature_preserve",
    "hiking_area", "scenic_spot", "picnic_ground", "plaza", "marina",
    "wildlife_park", "wildlife_refuge", "observation_deck", "bridge",
    "fountain", "zoo",
})
_CULTURE = frozenset({
    "tourist_attraction", "museum", "art_museum", "history_museum",
    "art_gallery", "cultural_center", "cultural_landmark", "historical_place",
    "historical_landmark", "monument", "sculpture", "castle", "planetarium",
    "aquarium", "performing_arts_theater", "amphitheatre", "visitor_center",
})
# A temple or church that Google tags as an attraction counts as a sight.
# The generator's mood rule keeps them out of date and friends evenings.
_WORSHIP = frozenset({
    "hindu_temple", "buddhist_temple", "church", "mosque", "synagogue",
    "shinto_shrine",
})
_PLAY = PLAY_TYPES | frozenset({"sports_activity_location", "sports_complex"})

# A sit-down meal. Fast food is a meal, but not a sit-down one; a bar, a cafe
# or a food court tagged `restaurant` is none of these.
_MEAL_PRIMARY = frozenset({"restaurant", "steak_house", "bistro", "diner", "gastropub"})
_NOT_A_MEAL = frozenset({"fast_food_restaurant", "dessert_restaurant"})
MEAL_FAMILY = TypeFamily(
    primary=_MEAL_PRIMARY,
    suffix="_restaurant",
    excluded=_NOT_A_MEAL,
)
# Dinner: the same, minus the places that are mainly about breakfast.
DINNER_FAMILY = TypeFamily(
    primary=_MEAL_PRIMARY,
    suffix="_restaurant",
    excluded=_NOT_A_MEAL | frozenset({"breakfast_restaurant", "brunch_restaurant"}),
)
CAFE_FAMILY = TypeFamily(
    primary=_CAFE_TYPES,
    counter=frozenset({"bakery", "cake_shop"}),
    counter_tags=frozenset({"cafe", "coffee_shop", "tea_house"}),
)
DESSERT_FAMILY = TypeFamily(
    primary=_CAFE_TYPES | _SWEET_TYPES,
    counter=frozenset({"bakery", "cake_shop"}),
    counter_tags=frozenset({
        "cafe", "coffee_shop", "tea_house", "dessert_restaurant", "ice_cream_shop",
    }),
)
# A treat on a family outing: any bakery will do, and so will a mall.
TREAT_FAMILY = TypeFamily(
    primary=_CAFE_TYPES | _SWEET_TYPES | _COUNTER_TYPES | frozenset({"shopping_mall"}),
)
_BAR_TYPES = frozenset({
    "bar", "pub", "wine_bar", "cocktail_bar", "lounge_bar", "irish_pub",
    "beer_garden", "brewery", "brewpub", "gastropub", "bar_and_grill", "winery",
})
DRINKS_FAMILY = TypeFamily(
    primary=_BAR_TYPES | frozenset({
        "night_club", "sports_bar", "hookah_bar", "karaoke", "live_music_venue",
    }),
)
NIGHTCAP_FAMILY = TypeFamily(primary=_BAR_TYPES)
SIGHT_FAMILY = TypeFamily(primary=_OUTDOORS | _CULTURE | _WORSHIP)
QUIET_FAMILY = TypeFamily(
    primary=_OUTDOORS | _CULTURE | _WORSHIP | frozenset({"library", "book_store"}),
)
PLAY_FAMILY = TypeFamily(
    primary=_PLAY | _OUTDOORS | _CULTURE | _WORSHIP | frozenset({
        "movie_theater", "shopping_mall",
    }),
)
# Indoors and open late: what is still open after dinner. No parks, sights or
# malls, which are shut or shutting by then.
_LATE_PLAY = frozenset({
    "bowling_alley", "amusement_center", "video_arcade", "karaoke",
    "comedy_club", "ice_skating_rink", "movie_theater",
})
NIGHT_PLAY_FAMILY = TypeFamily(primary=_LATE_PLAY)
FILM_FAMILY = TypeFamily(primary=frozenset({"movie_theater"}))
# A public park or a pool that also has a court is not what is meant by a
# court, but it is better than nothing: it is offered last, not dropped.
COURT_FAMILY = TypeFamily(primary=COURT_TYPES)
FAMILY_FUN_FAMILY = TypeFamily(
    primary=_PLAY | _OUTDOORS | _CULTURE | _WORSHIP | frozenset({
        "playground", "indoor_playground", "shopping_mall",
    }),
)


# ── Kinds of stop ─────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class TemplateStop:
    # Our internal StopCategory label (drives dwell time).
    category: StopCategory
    # Ordered fallback list of Google Places `type` values to search.
    # The first that yields a place wins; later entries broaden the search.
    places_types: tuple[str, ...]
    # What the stop is for in the plan.
    role: str
    # Places are preferred when their primary type belongs here. When nothing
    # in the whole fallback list does, any place carrying the tag is taken.
    family: TypeFamily
    # Places whose name matches are passed over in the same way: for what the
    # primary type cannot tell (Google files a children's park under `park`).
    avoid_names: re.Pattern[str] | None = None
    # Looked for in the area that was asked for and no farther, in one search
    # for each type: a stop that is good to have and not worth a ride, or the
    # searches of a wider look.
    area_only: bool = False
    # Places that are mainly for small children are passed over.
    all_ages: bool = False
    # A table that is a splurge goes first (_is_splurge_table in the generator).
    splurge: bool = False
    # The rest is for quests made from a card (quest_cards.py).
    # What there is to do at the stop.
    move: StopMove | None = None
    # What to ask Google for in words, first, where its types say too little.
    # `phrase_type` is the one type the answer is held to, if any.
    phrase: str | None = None
    phrase_type: str | None = None
    # How long the stop takes, where its category does not say.
    minutes: int | None = None

    def suits(self, name: str, primary_type: str | None, types: Iterable[str] | None) -> bool:
        """True when a place is the kind this stop is for."""
        if self.avoid_names is not None and self.avoid_names.search(name):
            return False
        if self.all_ages:
            types = list(types or [])
            if for_small_children(name, types) or (
                "playground" in types and "bowling_alley" not in types
            ):
                return False
        return self.family.accepts(primary_type, types)


# A park or play area for small children is a fine family stop and an odd one
# for a date, a night out with friends or a day alone.
_FOR_CHILDREN_RE = re.compile(
    r"\bchildren'?s?\b|\bkids?\b|\bplay\s?(?:ground|area|zone|park)\b",
    re.IGNORECASE,
)


# ── Places a plan never suggests ──────────────────────────────────────────────
# Temples, mosques, churches, gurdwaras and dargahs are not stops we pick for
# anyone: religion is personal, and an outing planned by a machine is the wrong
# place to bring it in. A person can still add one by name on the create page.
_WORSHIP_TAGS = _WORSHIP | frozenset({"place_of_worship"})
_WORSHIP_NAME_RE = re.compile(
    r"\b(?:temple|mandir|masjid|mosque|church|cathedral|basilica|chapel|gurudwara|"
    r"gurdwara|sahib|dargah|synagogue|monastery|iskcon|akshardham|devasthanam)\b",
    re.IGNORECASE,
)
# A restaurant may carry such a word in its name ("Temple Street Cafe"), and is
# not a place of worship for it.
_FOOD_TAGS = frozenset({
    "restaurant", "cafe", "bar", "bakery", "food", "meal_takeaway", "meal_delivery",
    "coffee_shop", "pub", "night_club",
})


def is_place_of_worship(name: str, primary_type: str | None, types: Iterable[str] | None) -> bool:
    """A temple, mosque, church or the like, by Google's tags or its name."""
    tags = {t.casefold() for t in types or []} | {(primary_type or "").casefold()}
    if tags & _WORSHIP_TAGS:
        return True
    return not tags & _FOOD_TAGS and bool(_WORSHIP_NAME_RE.search(name or ""))


# National and international coffee, fast-food and dessert chains. They are
# ranked a little lower than an independent place of the same standing, not
# left out: in a thin area the chain is still the plan. One outlet of a chain looks like any
# other, and a plan that reads like a list of them looks like a filter.
_CHAIN_RE = re.compile(
    r"^(?:the\s+)?(?:starbucks|cafe coffee day|ccd|costa coffee|tim hortons|barista|"
    r"chaayos|chai point|dunkin|mccafe|mcdonalds|kfc|burger king|dominos|pizza hut|"
    r"subway|taco bell|wendys|popeyes|wow momo|burger singh|la pinoz|wat a burger|"
    r"faasos|behrouz|biryani by kilo|nandos|wingstop|sagar ratna|haldirams|"
    r"bikanervala|baskin robbins|keventers|naturals? ice cream|theobroma|"
    r"mad over donuts|krispy kreme|belgian waffle|frozen bottle|giani|haagen dazs|"
    r"cold stone|nothing before coffee|chai sutta bar|mba chai wala|tea post|"
    r"chocolate room|cream stone|ibaco|havmor|go 69 pizza|oven story|"
    r"burger farm|chicago pizza)\b",
)


def is_big_chain(name: str) -> bool:
    """Whether a name is one outlet of a national or international chain:
    "Tim Hortons - Hauz Khas", "Café Coffee Day", "McDonald's"."""
    plain = unicodedata.normalize("NFKD", (name or "").casefold())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    plain = re.sub(r"['’.!]", "", plain)
    plain = re.sub(r"[^\w\s]", " ", plain)
    return bool(_CHAIN_RE.match(" ".join(plain.split())))


# Words that say what a place is or where, not whose it is.
_NOT_A_BRAND = frozenset({
    "the", "and", "by", "at", "of", "in", "cafe", "caffe", "coffee", "tea",
    "restaurant", "restaurants", "bar", "pub", "lounge", "kitchen", "bakery",
    "bakers", "bistro", "brewery", "brewpub", "brewing", "roasters", "roastery",
    "house", "hotel", "family", "veg", "vegetarian", "multicuisine", "cuisine",
    "food", "foods", "court", "sweets", "desserts", "ice", "cream", "biryani",
    "pizza", "outlet", "branch", "new", "original", "premium", "express",
    "hyderabad", "secunderabad", "bengaluru", "bangalore", "gurgaon",
    "gurugram", "delhi", "noida", "mumbai", "pune", "chennai", "kolkata", "goa",
})


# What follows is the outlet, or what the place sells: "Third Wave Coffee - HSR".
_AFTER_THE_NAME_RE = re.compile(r"\s[-–—]\s|[|,(@:]")


def _plain_words(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", (text or "").casefold())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return re.findall(r"[a-z0-9]+", re.sub(r"['’.]", "", plain))


def _brand_words(name: str, address: str) -> tuple[list[str], bool]:
    """What is left of a name without the words for what the place is and where
    it is, and whether that is a name at all (not just the name of the area)."""
    words = [
        w for w in _plain_words(_AFTER_THE_NAME_RE.split(name or "")[0]) if w not in _NOT_A_BRAND
    ]
    around = set(_plain_words(address))
    own = [w for w in words if w not in around]
    return (own, True) if own else (words, False)


def same_brand(name: str, address: str, other_name: str, other_address: str) -> bool:
    """Whether two places are outlets of one brand: "Cafe Niloufer
    Himayatnagar" and "Cafe Niloufer Hyderabad".

    They are when one name, without the words for the area and the kind of
    place, begins with the whole of the other. "Blue Tokai" and "Blue Door"
    share a word and are two brands; so are "Bandra Bakery" and "Bandra Cafe",
    which share only the area.
    """
    mine, mine_named = _brand_words(name, address)
    theirs, theirs_named = _brand_words(other_name, other_address)
    if not mine or not theirs or not (mine_named or theirs_named):
        return False
    short, long = sorted((mine, theirs), key=len)
    # A number or a couple of letters is no name to go by.
    if not any(len(word) >= 3 and not word.isdigit() for word in short):
        return False
    return long[: len(short)] == short


# A yoga or wellness centre that also serves food is tagged `restaurant` too.
_WELLNESS_TAGS = frozenset({"yoga_studio", "wellness_center"})


def is_wellness_centre(types: Iterable[str] | None) -> bool:
    """A yoga or wellness centre, by Google's tags. Isha Life, a satvik
    kitchen with a yoga room, was a friends' New Year's Eve dinner before a
    bar (26 Dec 2026)."""
    return bool({t.casefold() for t in types or []} & _WELLNESS_TAGS)


def for_small_children(name: str, types: list[str] | None) -> bool:
    """A soft play centre or kids' park, by its name or Google's tags.

    Several arcades with bowling lanes also carry `indoor_playground`, and
    adults go there, so a bowling alley tag clears it.
    """
    if _FOR_CHILDREN_RE.search(name or ""):
        return True
    tags = {t.casefold() for t in types or []}
    return bool(tags & {"indoor_playground", "childrens_camp"}) and "bowling_alley" not in tags


# A hall that is hired for weddings, or a kitchen that only delivers, is
# tagged `restaurant` too. Passed over while a place with tables exists.
# Nor is the meal of a plan a burger counter in a mall: "McDonald's - Shipra
# Mall" was a friends' dinner in Noida (22 Dec 2026), tagged `restaurant`.
_NOT_A_TABLE_RE = re.compile(
    r"\bbanquets?\b|\bcaterers?\b|\bcatering\b|\bcloud\s+kitchen\b"
    r"|\bmc\s?donald['’]?s?\b|\bkfc\b|\bburger\s+king\b|\bdomino['’]?s\b"
    r"|\bsubway\b|\bpizza\s+hut\b|\btaco\s+bell\b|\bwendy['’]?s\b|\bpopeyes\b"
    r"|\bwow!?\s+momo\b|\bburger\s+singh\b|\bla\s+pino['’]?z\b"
    r"|\bwat[\s-]a[\s-]burger\b|\bfaasos\b|\bbehrouz\b|\boven\s+story\b"
    r"|\bburger\s+farm\b|\bgo\s+69\s+pizza\b",
    re.IGNORECASE,
)

MEAL = TemplateStop(
    category=StopCategory.restaurant,
    # No "meal_takeaway" here: the quality filter deny-lists that type, so
    # searching it spent three paid calls per quest to return nothing.
    places_types=("restaurant", "cafe"),
    role="meal",
    family=MEAL_FAMILY,
    avoid_names=_NOT_A_TABLE_RE,
)
DINNER = TemplateStop(
    category=StopCategory.restaurant,
    places_types=("restaurant", "cafe"),
    role="meal",
    family=DINNER_FAMILY,
    avoid_names=_NOT_A_TABLE_RE,
)
SPLURGE_DINNER = replace(DINNER, splurge=True)
CAFE = TemplateStop(
    category=StopCategory.cafe,
    places_types=("cafe", "bakery"),
    role="coffee",
    family=CAFE_FAMILY,
)
# A dessert stop is a bakery, a dessert shop or a cafe, so it reads as a café
# on the site, the label the site gives a bakery anyway. ("other" showed as
# "Spot".)
DESSERT = TemplateStop(
    category=StopCategory.cafe,
    places_types=("bakery", "cafe"),
    role="dessert",
    family=DESSERT_FAMILY,
)
TREAT = TemplateStop(
    category=StopCategory.cafe,
    places_types=("bakery", "cafe", "shopping_mall"),
    role="dessert",
    family=TREAT_FAMILY,
)
DRINKS = TemplateStop(
    category=StopCategory.bar,
    places_types=("bar", "night_club", "restaurant"),
    role="drinks",
    family=DRINKS_FAMILY,
)
# The bar on a date: somewhere to talk, so no clubs.
NIGHTCAP = TemplateStop(
    category=StopCategory.bar,
    places_types=("bar",),
    role="drinks",
    family=NIGHTCAP_FAMILY,
)
# Outdoors when there is any; a sight or a gallery when there is not. The
# beach comes first wherever there is one: in Juhu or Besant Nagar the walk is
# on the sand, not in the nearest garden. (Inland the search is not made.)
STROLL = TemplateStop(
    category=StopCategory.attraction,
    places_types=("beach", "park", "tourist_attraction", "art_gallery", "museum"),
    role="walk",
    family=SIGHT_FAMILY,
    avoid_names=_FOR_CHILDREN_RE,
)
SIGHT = TemplateStop(
    category=StopCategory.attraction,
    places_types=("beach", "tourist_attraction", "park", "art_gallery", "museum"),
    role="sight",
    family=SIGHT_FAMILY,
    avoid_names=_FOR_CHILDREN_RE,
)
SOLO_SIGHT = TemplateStop(
    category=StopCategory.attraction,
    places_types=("beach", "tourist_attraction", "museum", "park"),
    role="sight",
    family=SIGHT_FAMILY,
    avoid_names=_FOR_CHILDREN_RE,
)
QUIET = TemplateStop(
    category=StopCategory.other,
    # Order matters: try the high-signal categories first (galleries, parks,
    # libraries) and fall through to book_store last. Google's `book_store`
    # type is noisy in India (stationery shops self-tag as bookstores).
    places_types=("art_gallery", "park", "library", "book_store"),
    role="quiet",
    family=QUIET_FAMILY,
    avoid_names=_FOR_CHILDREN_RE,
)
PLAY = TemplateStop(
    category=StopCategory.activity,
    places_types=(
        "bowling_alley",
        "movie_theater",
        "amusement_park",
        "shopping_mall",
        "tourist_attraction",
    ),
    role="activity",
    family=PLAY_FAMILY,
    avoid_names=_FOR_CHILDREN_RE,
)
# A badminton, pickleball or table tennis court. Only a person asks for this
# (Sports in the swap and add sheets); no DayPlan has it.
SPORT = TemplateStop(
    category=StopCategory.activity,
    places_types=("sports_complex",),
    role="activity",
    family=COURT_FAMILY,
    avoid_names=_FOR_CHILDREN_RE,
)
# Something to do after dinner: bowling or an arcade first, a late film when
# there is neither.
NIGHT_PLAY = TemplateStop(
    category=StopCategory.activity,
    places_types=("bowling_alley", "movie_theater"),
    role="activity",
    family=NIGHT_PLAY_FAMILY,
    avoid_names=_FOR_CHILDREN_RE,
)
# The same for a family: a play area for children is the point here.
FAMILY_NIGHT_PLAY = TemplateStop(
    category=StopCategory.activity,
    places_types=("bowling_alley", "movie_theater"),
    role="activity",
    family=NIGHT_PLAY_FAMILY,
)
# A night out alone: a film.
LATE_SHOW = TemplateStop(
    category=StopCategory.activity,
    places_types=("movie_theater",),
    role="activity",
    family=FILM_FAMILY,
)
FAMILY_FUN = TemplateStop(
    category=StopCategory.activity,
    places_types=(
        "beach",
        "park",
        "zoo",
        "aquarium",
        "amusement_park",
        "museum",
        "tourist_attraction",
    ),
    role="activity",
    family=FAMILY_FUN_FAMILY,
)
FAMILY_MORE = TemplateStop(
    category=StopCategory.activity,
    places_types=("beach", "park", "museum", "tourist_attraction", "shopping_mall"),
    role="activity",
    family=FAMILY_FUN_FAMILY,
)

# ── Before dinner when it gets dark ───────────────────────────────────────────
# The sun going down over the sea is a reason to be there, and a city's beach
# is full and lit for an hour after it.
SUNSET_WALK = replace(STROLL, places_types=("beach",), area_only=True)
FAMILY_SUNSET = replace(FAMILY_FUN, places_types=("beach",), area_only=True)
# Games and bowling under a roof, for a family with children of any age. Not a
# soft play centre, which is for the smallest; not an escape room, which is
# booked ahead and not for them; and a theme or water park is out of doors.
_INDOOR_FUN_FAMILY = TypeFamily(
    primary=frozenset({
        "amusement_center", "video_arcade", "bowling_alley", "ice_skating_rink",
    }),
)
INDOOR_FUN = TemplateStop(
    category=StopCategory.activity,
    places_types=("amusement_center",),
    role="activity",
    family=_INDOOR_FUN_FAMILY,
    avoid_names=re.compile(
        r"\bescape\b|\bmystery\b|\brage\s+rooms?\b|\b(?:theme|water|adventure)\s*park\b",
        re.IGNORECASE,
    ),
    area_only=True,
    all_ages=True,
)
# Tea and something to eat. Bakeries first: the treat after dinner asks for
# them too, and the same search is not paid for twice.
SNACK = replace(CAFE, places_types=("bakery", "cafe"), area_only=True)
COFFEE_NEARBY = replace(CAFE, area_only=True)
NIGHTCAP_NEARBY = replace(NIGHTCAP, area_only=True)

# What a dessert stop's place mainly is, when it is not a cafe. Used to tell a
# dessert stop from a coffee stop once both read as a café.
SWEET_PRIMARY_TYPES = _SWEET_TYPES | _COUNTER_TYPES

# Search types that keep daylight hours: a stop of these kinds is not started
# after _DAYLIGHT_LAST_START in quest_generator.py. And the open-air one that
# is also kept out of the midday heat.
DAYLIGHT_TYPES = frozenset({
    "park", "beach", "tourist_attraction", "museum", "art_gallery", "zoo",
    "aquarium", "amusement_park", "library",
})
OPEN_AIR_TYPES = frozenset({"park", "beach"})
# Kinds of place looked for in the area that was asked for and no farther:
# the beach is the walk when it is here, and not worth a ride when it is not.
AREA_ONLY_TYPES = frozenset({"beach"})
# What a place mainly is when it is an open-air park or garden, whichever
# search found it.
OPEN_AIR_PRIMARY_TYPES = frozenset({
    "park", "city_park", "national_park", "state_park", "garden",
    "botanical_garden", "hiking_area", "picnic_ground", "playground",
    "dog_park", "beach",
})

# The searches a sight is looked for under.
SIGHT_SEARCHES = frozenset({"tourist_attraction", "museum", "art_gallery"})


def searched_under(primary_type: str | None) -> frozenset[str] | None:
    """The search types that turn up a place of this kind, when it is open
    ground or a sight; None for any other kind.

    A place that reaches a stop by name, not by a search, is held to this: a
    stop that is not looking for parks at its hour (after dark, in the heat,
    in rain) does not take a lake, and one that is not looking for sights does
    not take a monument.
    """
    primary = (primary_type or "").casefold()
    if primary in _OUTDOORS:
        return OPEN_AIR_TYPES
    if primary in _CULTURE:
        return SIGHT_SEARCHES
    return None


# Roles that involve eating or drinking. A plan has at most one "meal", and
# the only food after it is dessert or drinks.
FOOD_ROLES = frozenset({"meal", "coffee", "dessert", "drinks"})
AFTER_MEAL_FOOD_ROLES = frozenset({"dessert", "drinks"})


# ── Plans ─────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class DayPlan:
    """The stops of an outing at one time of day.

    `sequence` is the order they happen in when all four are asked for.
    `keep` says which survive as the outing gets shorter: a plan of n stops is
    the first n of `keep`, visited in `sequence` order.
    `short` replaces that for the stop counts it names, when a short outing is
    a different shape rather than a cut-down long one: an evening date of one
    stop is dinner, while three stops are a walk, a coffee, then dinner. Each
    entry is (stops in order, spares in order).
    """

    sequence: tuple[TemplateStop, ...]
    keep: tuple[TemplateStop, ...]
    short: dict[int, tuple[tuple[TemplateStop, ...], tuple[TemplateStop, ...]]] = field(
        default_factory=dict
    )

    def stops(self, count: int, *, short: bool = True) -> tuple[TemplateStop, ...]:
        """The plan of `count` stops. short=False ignores `short` and cuts the
        long plan down, for a start too far from the meal a short plan is
        built around."""
        if short and count in self.short:
            return self.short[count][0]
        chosen = self.keep[:count]
        return tuple(stop for stop in self.sequence if stop in chosen)

    def spares(self, count: int, *, short: bool = True) -> tuple[TemplateStop, ...]:
        """What to try, in order, when a planned stop cannot be filled."""
        if short and count in self.short:
            return self.short[count][1]
        return self.keep[count:]


def _plan(
    *sequence: TemplateStop,
    keep: tuple[TemplateStop, ...] | None = None,
    short: dict[int, tuple[tuple[TemplateStop, ...], tuple[TemplateStop, ...]]] | None = None,
) -> DayPlan:
    return DayPlan(
        sequence=sequence,
        keep=keep if keep is not None else sequence,
        short=short or {},
    )


# Ordered by the clock, not by the occasion:
#   morning    a walk first, then breakfast or coffee
#   afternoon  lunch first
#   evening    something to do, a walk or a coffee first; dinner once it is
#              dinner time (the generator holds it to about 7pm). A one- or
#              two-stop date, and a one-stop family outing, are dinner-led
#              instead and start at 7pm (the owner's call, 27 Nov 2026).
#   night      dinner first, then dessert or drinks. Nothing that keeps
#              daylight hours: no parks, sights, galleries, museums or
#              libraries after dinner, only places open late (bars, dessert,
#              cafes, bowling, a film). A family night is three stops at most.
#
# The rule behind every shape: a stop kind is only scheduled at an hour when
# the places it searches for are usually open. Parks, sights and galleries
# keep to the day and early evening (start by about 18:00), restaurants serve
# from late morning, and after 20:00 only food, drink and late indoor play
# remain. tests/test_plan_hours.py checks every shape against that.
PLANS: dict[Occasion, dict[DayPart, DayPlan]] = {
    Occasion.date: {
        DayPart.morning: _plan(
            STROLL, CAFE, SIGHT, MEAL,
            keep=(CAFE, STROLL, SIGHT, MEAL),
        ),
        DayPart.afternoon: _plan(MEAL, DESSERT, SIGHT, STROLL),
        DayPart.evening: _plan(
            STROLL, CAFE, DINNER, DESSERT,
            keep=(CAFE, STROLL, DINNER, DESSERT),
            short={
                1: ((DINNER,), (STROLL,)),
                2: ((DINNER, DESSERT), (STROLL,)),
            },
        ),
        DayPart.night: _plan(
            DINNER, DESSERT, NIGHT_PLAY, NIGHTCAP,
            keep=(DINNER, DESSERT, NIGHTCAP, NIGHT_PLAY),
        ),
    },
    Occasion.friends: {
        DayPart.morning: _plan(
            STROLL, CAFE, PLAY, MEAL,
            keep=(CAFE, STROLL, PLAY, MEAL),
        ),
        DayPart.afternoon: _plan(
            MEAL, PLAY, DESSERT, DRINKS,
            keep=(MEAL, PLAY, DRINKS, DESSERT),
        ),
        DayPart.evening: _plan(
            PLAY, DINNER, DESSERT, DRINKS,
            keep=(DRINKS, PLAY, DINNER, DESSERT),
            # Two stops in the evening: something to do, then dinner at 19:00.
            # Activity-then-drinks left an evening out with no meal in it.
            short={2: ((PLAY, DINNER), (DRINKS,))},
        ),
        # After dinner, bowling or a film: not the mall, theme park or sight
        # the daytime activity falls back to, which are shut by 21:00.
        DayPart.night: _plan(
            DINNER, NIGHT_PLAY, DESSERT, DRINKS,
            keep=(DRINKS, DINNER, NIGHT_PLAY, DESSERT),
        ),
    },
    Occasion.solo: {
        DayPart.morning: _plan(
            STROLL, CAFE, QUIET, SOLO_SIGHT,
            keep=(CAFE, STROLL, QUIET, SOLO_SIGHT),
        ),
        DayPart.afternoon: _plan(CAFE, QUIET, SOLO_SIGHT, STROLL),
        DayPart.evening: _plan(
            # The fourth stop is dinner, not a sight: a sight reached at 18:30
            # is closing or shut.
            STROLL, QUIET, CAFE, DINNER,
            keep=(CAFE, STROLL, QUIET, DINNER),
        ),
        # Dinner, something sweet, then the late show: what is open. The
        # film comes after dessert because it runs two and a half hours, and
        # few dessert places are still open when it ends. (It was a coffee,
        # then a park, gallery or library at 20:40.)
        DayPart.night: _plan(
            DINNER, DESSERT, LATE_SHOW, NIGHTCAP,
            keep=(DESSERT, DINNER, LATE_SHOW, NIGHTCAP),
        ),
    },
    Occasion.family: {
        DayPart.morning: _plan(
            FAMILY_FUN, FAMILY_MORE, MEAL, TREAT,
            keep=(MEAL, FAMILY_FUN, TREAT, FAMILY_MORE),
        ),
        DayPart.afternoon: _plan(
            MEAL, FAMILY_FUN, FAMILY_MORE, TREAT,
            keep=(MEAL, FAMILY_FUN, TREAT, FAMILY_MORE),
        ),
        DayPart.evening: _plan(
            FAMILY_FUN, FAMILY_MORE, DINNER, TREAT,
            keep=(FAMILY_FUN, DINNER, TREAT, FAMILY_MORE),
            short={1: ((DINNER,), (FAMILY_FUN,))},
        ),
        # Shorter and indoors: dinner, a treat, then bowling or a film. A park
        # or zoo is shut after dinner, and a fourth stop would run a family
        # out past 23:00.
        DayPart.night: _plan(DINNER, TREAT, FAMILY_NIGHT_PLAY),
    },
}

# New Year's Eve, from 18:30. The night ends at a bar, where midnight is, so a
# two-stop date gives up its dessert for one and never its dinner. Every other
# shape already ends that way: a friends night does at any length.
NEW_YEARS_EVE_PLANS: dict[Occasion, DayPlan] = {
    Occasion.date: _plan(
        DINNER, DESSERT, NIGHT_PLAY, NIGHTCAP,
        keep=(DINNER, NIGHTCAP, DESSERT, NIGHT_PLAY),
    ),
    Occasion.friends: PLANS[Occasion.friends][DayPart.night],
}


@dataclass(frozen=True)
class DarkEvening:
    """An evening on which the usual walk or park would run into the dark.

    It begins with the first of `openers` to be found in the area, and `rest`,
    one stop shorter, follows. With none to be had `rest` is the whole plan.
    """

    openers: tuple[TemplateStop, ...]
    rest: DayPlan


# In late December the sun is down by half past five or six, and an evening that
# opened with a park held it until dinner at 19:00: 80 minutes in the dark, there
# to fill the time (23 Dec 2026). Used only when the walk would not be over by
# dark, so an evening in June is as it was. On average these ask for fewer
# searches than the evenings they stand in for; one with no arcade in the area
# has paid for one more, to find that out.
DARK_EVENINGS: dict[Occasion, DarkEvening] = {
    # A coffee, then dinner; then on, as a date night does.
    Occasion.date: DarkEvening(
        openers=(SUNSET_WALK, COFFEE_NEARBY),
        rest=_plan(DINNER, DESSERT, NIGHTCAP_NEARBY),
    ),
    # Games, then dinner. Without them it is dinner and something sweet after.
    # A bite before dinner is the last to be added, for three stops or more: it
    # suits two people talking better than children who are about to eat.
    Occasion.family: DarkEvening(
        openers=(FAMILY_SUNSET, INDOOR_FUN),
        rest=_plan(SNACK, DINNER, TREAT, keep=(DINNER, TREAT, SNACK)),
    ),
}

MAX_STOPS = 4
