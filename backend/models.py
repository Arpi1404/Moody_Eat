import re
import unicodedata
import uuid
from datetime import date, datetime, time, timedelta
from enum import Enum
from typing import Annotated, Any, Literal, Optional

from pydantic import BaseModel, Field, StrictBool, StrictStr, StringConstraints, field_validator, model_validator

# The two texts a quest's creator can write: a note on each stop and an intro.
# Mirrored in frontend/src/lib/creatorText.ts: change one, change both.
CREATOR_NOTE_MAX = 200
CREATOR_INTRO_MAX = 300
# Ceilings for the same two fields when the text is automatic or curated:
# curated notes run to 224 characters, curated intros to 518, and a
# model-written intro can be longer still. A quest over these cannot be shared
# or have its stops swapped, so they leave room.
STOP_NOTE_MAX = 300
NARRATIVE_MAX = 1500

# Control characters (newlines and tabs among them), line separators, and the
# marks that make text display in a different order from how it was typed.
_UNSAFE_TEXT_RE = re.compile(
    "[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]"
)


# Characters that take no room: they can hide inside a word or a web address,
# or make an empty note look written.
_ZERO_WIDTH_RE = re.compile("[\u200b-\u200d\u2060\ufeff]")


def _is_emoji_part(char: str) -> bool:
    return 0x1F000 <= ord(char) <= 0x1FAFF or unicodedata.category(char) == "So"


def _drop_zero_width(match: re.Match) -> str:
    """Remove one zero-width character, unless it is the joiner holding the
    parts of one emoji together, such as a family or a flag."""
    text, at = match.string, match.start()
    if match.group() == "\u200d" and 0 < at < len(text) - 1:
        before, after = text[at - 1], text[at + 1]
        if (before == "\ufe0f" or _is_emoji_part(before)) and _is_emoji_part(after):
            return match.group()
    return ""


def tidy_text(value: str) -> str:
    """One trimmed line: no control or zero-width characters, single spaces."""
    text = _ZERO_WIDTH_RE.sub(_drop_zero_width, value)
    return " ".join(_UNSAFE_TEXT_RE.sub(" ", text).split())


def _unset_marker(value: object) -> bool:
    """A by-creator marker is only written out when it is true, so a quest with
    no creator text is stored exactly as it was before the markers existed (and
    sharing it again still finds its existing link)."""
    return not value


def _fitting_text(value: str, limit: int) -> str:
    text = tidy_text(value)
    if len(text) > limit:
        raise ValueError(f"Keep this to {limit} characters or fewer.")
    return text


# Google Places Nearby Search (legacy) `type` values we support for this API.
ALLOWED_NEARBY_TYPES = frozenset(
    {
        # Food & drink
        "restaurant",
        "cafe",
        "bar",
        "bakery",
        "meal_takeaway",
        "meal_delivery",
        "night_club",
        # Attractions / outdoors
        "tourist_attraction",
        "park",
        # Found by a phrase, like courts: Nearby Search returns no beaches.
        "beach",
        "museum",
        "art_gallery",
        "zoo",
        "aquarium",
        # Activities / play
        "amusement_park",
        # Google's word for arcades, escape rooms and trampoline parks.
        "amusement_center",
        "bowling_alley",
        "movie_theater",
        "stadium",
        "shopping_mall",
        "spa",
        # Courts. Google has no type for badminton, pickleball or table
        # tennis, so the service finds these by a phrase, not by this type.
        "sports_complex",
        # Quiet / chill
        "book_store",
        "library",
    }
)

# Google's broad types for a place with courts. They also cover cricket
# grounds, yoga and pools, so they only say "may have a court".
COURT_TYPES = frozenset(
    {
        "sports_complex",
        "sports_club",
        "athletic_field",
        "sports_activity_location",
        "tennis_court",
    }
)

# Google's types for places to play: arcades, escape rooms, rinks, go-karts.
# frontend/src/lib/questBuild.ts lists the same ones.
PLAY_TYPES = frozenset(
    {
        "bowling_alley",
        "amusement_center",
        "video_arcade",
        "go_karting_venue",
        "miniature_golf_course",
        "paintball_center",
        "adventure_sports_center",
        "ice_skating_rink",
        "karaoke",
        "comedy_club",
        "amusement_park",
        "water_park",
        "roller_coaster",
        "ferris_wheel",
        "skateboard_park",
        "cycling_park",
        "off_roading_area",
    }
)


class NearbyPlacesRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    categories: list[str] = Field(default_factory=lambda: ["cafe", "restaurant"])
    radius_meters: int = Field(default=3000, ge=100, le=10000)
    limit: int = Field(default=20, ge=1, le=20)

    @field_validator("categories")
    @classmethod
    def normalize_categories(cls, v: list[str]) -> list[str]:
        if not v:
            return ["cafe", "restaurant"]
        norm = [c.strip().lower() for c in v if c and str(c).strip()]
        if not norm:
            return ["cafe", "restaurant"]
        unsupported = sorted({c for c in norm if c not in ALLOWED_NEARBY_TYPES})
        if unsupported:
            allowed = ", ".join(sorted(ALLOWED_NEARBY_TYPES))
            raise ValueError(f"Unsupported categories: {unsupported}. Allowed: {allowed}")
        return norm


class ResolvedLocationOut(BaseModel):
    name: str
    lat: float
    lng: float


# "+91 80 4123 4567", "080-4123 4567", "(022) 2202 3456": digits with the usual
# separators, an optional leading +, and at least six digits.
_PHONE_RE = re.compile(r"\+?(?:[\d\-\s().]){6,30}")
_WEBSITE_RE = re.compile(r"https?://[^\s<>\"']+\Z", re.IGNORECASE)
_WEBSITE_MAX_CHARS = 500


class LocalPriceRange(BaseModel):
    """What Google says a visit costs per person, in the place's own money."""

    # ISO 4217, "USD". Three capitals only: the site formats with it.
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    start: int = Field(ge=0)
    # None for a range with no upper end ("more than $100").
    end: Optional[int] = Field(default=None, ge=0)


class PlaceItem(BaseModel):
    name: str
    address: str
    lat: float
    lng: float
    distance_meters: float
    rating: Optional[float] = None
    user_ratings_total: Optional[int] = None
    # Google Places price_level: 0=free, 1=inexpensive, 2=moderate,
    # 3=expensive, 4=very expensive. None means unknown/unavailable.
    price_level: Optional[int] = Field(default=None, ge=0, le=4)
    # Per-person price range in INR from Places API (New). None when unknown.
    price_range_start_inr: Optional[int] = Field(default=None, ge=0)
    price_range_end_inr: Optional[int] = Field(default=None, ge=0)
    # The same range for a place that does not charge in rupees. Separate from
    # the two above because quests already saved and shared, and any older copy
    # of the site, read those as rupees. Absent from the JSON when unset.
    price_range_local: Optional[LocalPriceRange] = Field(
        default=None, exclude_if=_unset_marker
    )
    # The country the place is in, as Google gives it ("IN", "US"). The site
    # picks the currency marks, and miles or kilometres, by it. Absent from the
    # JSON when unset: always on quests made before it was asked for.
    country: Optional[str] = Field(default=None, exclude_if=_unset_marker)
    business_status: Optional[str] = None
    types: Optional[list[str]] = None
    # What Google says the place mainly is ("pizza_restaurant"). `types` lists
    # every tag, so a pizzeria that serves beer is also tagged "bar"; this is
    # the field that tells them apart. None when unknown.
    primary_type: Optional[str] = None
    provider_id: str
    # "HH:MM" 24-hour, today only. None when unknown or 24h.
    opens_today: Optional[str] = None
    closes_today: Optional[str] = None
    # True when the place is open 24h today.
    open_24h_today: bool = False
    # How to reach the place, as Google lists it: an international number
    # ("+91 80 4123 4567") and an http(s) address. None when the place lists
    # none, and on every quest made before these were asked for.
    phone: Optional[str] = None
    website: Optional[str] = None
    # The week's opening hours as the search returned them (see
    # RawPlace.opening_periods), so a visit can be judged open without a
    # separate paid lookup. Server-side only: never sent to the browser or
    # stored with a quest, and None on any place read back from one.
    opening_periods: Optional[list[dict[str, Any]]] = Field(default=None, exclude=True)
    # Minutes the place's local time is ahead of UTC. Server-side only.
    utc_offset_minutes: Optional[int] = Field(default=None, exclude=True)
    # Position in Google's answer to a search by intent ("romantic restaurant
    # for a dinner date"), 0 = best match. None for type searches.
    # Server-side only.
    intent_rank: Optional[int] = Field(default=None, exclude=True)

    # A shared quest is stored as the browser sent it, and the site turns these
    # two into links for everyone who opens it. Anything that is not plainly a
    # phone number or a web address is dropped rather than refused, so one bad
    # value never costs a whole quest.
    @field_validator("country", mode="before")
    @classmethod
    def _plain_country(cls, v: object) -> Optional[str]:
        return v if isinstance(v, str) and re.fullmatch(r"[A-Z]{2}", v) else None

    @field_validator("price_range_local", mode="before")
    @classmethod
    def _usable_local_range(cls, v: object) -> object:
        try:
            return LocalPriceRange.model_validate(v) if v is not None else None
        except ValueError:
            return None

    @field_validator("phone", mode="before")
    @classmethod
    def _plain_phone(cls, v: object) -> Optional[str]:
        if not isinstance(v, str):
            return None
        text = " ".join(v.split())
        if not _PHONE_RE.fullmatch(text):
            return None
        return text

    @field_validator("website", mode="before")
    @classmethod
    def _plain_website(cls, v: object) -> Optional[str]:
        if not isinstance(v, str):
            return None
        text = v.strip()
        if len(text) > _WEBSITE_MAX_CHARS or not _WEBSITE_RE.match(text):
            return None
        return text


class NearbyPlacesResponse(BaseModel):
    resolved_location: ResolvedLocationOut
    places: list[PlaceItem]
    count: int


NAME_SEARCH_MIN_CHARS = 3


class NameSearchRequest(BaseModel):
    """A search for a place by its name, near the area a creator chose.

    Sent as a request body, not a query string, so that what was typed and
    where from do not end up in web server request logs.
    """

    q: str = Field(max_length=120)
    # The area's coordinates when known; otherwise `area`, which is geocoded.
    lat: Optional[float] = Field(default=None, ge=-90, le=90)
    lng: Optional[float] = Field(default=None, ge=-180, le=180)
    area: Optional[str] = Field(default=None, max_length=500)

    @field_validator("q")
    @classmethod
    def tidy_query(cls, v: str) -> str:
        text = " ".join(v.split())
        if len(text) < NAME_SEARCH_MIN_CHARS:
            raise ValueError(f"Type at least {NAME_SEARCH_MIN_CHARS} characters.")
        return text


class LocationSuggestion(BaseModel):
    place_id: str
    # "Banjara Hills"
    main_text: str
    # "Hyderabad, Telangana, India"
    secondary_text: str = ""


class LocationSuggestionsResponse(BaseModel):
    suggestions: list[LocationSuggestion]


class SuggestionLocation(BaseModel):
    lat: float
    lng: float


class PlaceBlurbIn(BaseModel):
    provider_id: str
    name: str
    types: list[str] = Field(default_factory=list)


class PlaceBlurbsRequest(BaseModel):
    mood: str
    budget: str
    people: int = Field(default=2, ge=1, le=50)
    places: list[PlaceBlurbIn] = Field(max_length=20)


class PlaceBlurbsResponse(BaseModel):
    blurbs: dict[str, str]


# ── Quest enums ────────────────────────────────────────────────────────────────

class Occasion(str, Enum):
    date = "date"
    friends = "friends"
    solo = "solo"
    family = "family"


class CostEstimate(str, Enum):
    cheap = "cheap"
    mid = "mid"
    splurge = "splurge"


class DayPart(str, Enum):
    morning = "morning"
    afternoon = "afternoon"
    evening = "evening"
    night = "night"


class TravelMode(str, Enum):
    walking = "walking"
    cycling = "cycling"
    transit = "transit"
    driving = "driving"


class StopCategory(str, Enum):
    cafe = "cafe"
    restaurant = "restaurant"
    bar = "bar"
    activity = "activity"
    attraction = "attraction"
    other = "other"


# ── Stop kinds ─────────────────────────────────────────────────────────────────

class StopKind(str, Enum):
    """What a person can ask for when they swap a stop or add one."""

    meal = "meal"
    coffee = "coffee"
    dessert = "dessert"
    drinks = "drinks"
    walk = "walk"
    sights = "sights"
    movie = "movie"
    bowling = "bowling"
    sport = "sport"


# kind -> (the one nearby-search type it asks for, the category the new stop
# gets). One type each, so choosing a kind costs one Places search. Every type
# must be in ALLOWED_NEARBY_TYPES. frontend/src/lib/stopKinds.ts lists the same
# kinds.
STOP_KIND_SEARCHES: dict[StopKind, tuple[str, StopCategory]] = {
    StopKind.meal: ("restaurant", StopCategory.restaurant),
    StopKind.coffee: ("cafe", StopCategory.cafe),
    StopKind.dessert: ("bakery", StopCategory.cafe),
    StopKind.drinks: ("bar", StopCategory.bar),
    StopKind.walk: ("park", StopCategory.attraction),
    StopKind.sights: ("tourist_attraction", StopCategory.attraction),
    StopKind.movie: ("movie_theater", StopCategory.activity),
    StopKind.bowling: ("bowling_alley", StopCategory.activity),
    StopKind.sport: ("sports_complex", StopCategory.activity),
}

# A film outlasts the other activities, so it has a length of its own. Mirrors
# FILM_MINUTES in frontend/src/lib/questBuild.ts.
FILM_MINUTES = 150


class QuestCard(str, Enum):
    """An idea for an outing that comes with a rule to play by. The places are
    found by quest_cards.py. The words a visitor reads are the site's
    (frontend/src/lib/questCards.ts), which lists the same cards and moves."""

    blind_order = "blind_order"
    one_book_each = "one_book_each"
    loser_buys_dessert = "loser_buys_dessert"
    fake_museum_tour = "fake_museum_tour"


class StopMove(str, Enum):
    """What there is to do at one stop of a quest made from a card.

    A key and never the words, so that nobody can send a link in which our
    page tells people to do something we did not write.
    """

    order_drinks = "order_drinks"
    order_meal = "order_meal"
    worst_order_pays = "worst_order_pays"
    pick_a_book = "pick_a_book"
    swap_books = "swap_books"
    two_spoons = "two_spoons"
    play_for_it = "play_for_it"
    play_at_the_table = "play_at_the_table"
    guess_the_bill = "guess_the_bill"
    loser_pays = "loser_pays"
    fake_tour = "fake_tour"
    best_lie_wins = "best_lie_wins"
    two_truths = "two_truths"


# ── Quest models ───────────────────────────────────────────────────────────────

# How a quest's stops were chosen.
QuestOrigin = Literal["generated", "curated", "custom"]

# A Google place id. It ends up in upstream URL paths and in our own stores,
# hence the strict shape.
PLACE_ID_PATTERN = r"^[A-Za-z0-9_-]{10,400}$"
PlaceId = Annotated[str, StringConstraints(pattern=PLACE_ID_PATTERN)]

# Monday first. Mirrored in frontend/src/lib/closedDays.ts.
Weekday = Literal[
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"
]


class StopRef(BaseModel):
    """One of a quest's own stops, pointed at by its position."""

    stop_index: int = Field(ge=0, le=9)
    # Filled in from that stop. A saved copy can have its stops removed,
    # swapped or reordered, and the reference has to stay with the place.
    place_id: Optional[str] = Field(default=None, max_length=400)


class ClosedDay(StopRef):
    """A weekday a catalogue quest does not work, and the stop that is why."""

    day: Weekday


# One line saying who a catalogue quest is for.
AUDIENCE_LINE_MAX = 70


def _follow_stop(ref: StopRef, place_ids: list[str], field: str) -> Optional[StopRef]:
    """Where a reference points in these stops, or None when its place has gone.

    A reference written without a place id must name a stop that exists. One
    that has a place id came back from a browser, where the stops may have
    changed since: it moves with its place. Refusing the quest instead would
    stop an edited copy from being shared.
    """
    index = ref.stop_index
    if ref.place_id is None:
        if index >= len(place_ids):
            raise ValueError(
                f"{field} names stop {index}, but the quest has {len(place_ids)} stops."
            )
    elif index >= len(place_ids) or place_ids[index] != ref.place_id:
        if ref.place_id not in place_ids:
            return None
        index = place_ids.index(ref.place_id)
    return ref.model_copy(update={"stop_index": index, "place_id": place_ids[index]})


class Stop(BaseModel):
    place: PlaceItem
    category: StopCategory
    time_block_start: time
    time_block_end: time
    # None on the final stop (no onward journey)
    travel_to_next_minutes: Optional[int] = None
    travel_mode: Optional[TravelMode] = None
    why_this_place: str
    # True when why_this_place is a note the quest's creator typed. Absent on
    # automatic lines, and on links stored before the field existed.
    note_by_creator: Optional[bool] = Field(default=None, exclude_if=_unset_marker)
    # Estimated per-person spend at this stop in INR. None when no price signal
    # exists (e.g. parks, attractions), and always for a place that does not
    # charge in rupees: its price is place.price_range_local. Where the estimate comes from is in
    # price_source: google_price_range | google_price_level | heuristic.
    est_cost_per_person_min_inr: Optional[int] = None
    est_cost_per_person_max_inr: Optional[int] = None
    price_source: Optional[str] = None
    # What there is to do here, on a quest made from a card. Absent from the
    # JSON when unset, so every other quest is stored as it was.
    move: Optional[StopMove] = Field(default=None, exclude_if=_unset_marker)

    @field_validator("why_this_place")
    @classmethod
    def note_fits(cls, v: str) -> str:
        return _fitting_text(v, STOP_NOTE_MAX)

    @field_validator("note_by_creator")
    @classmethod
    def creator_note_fits(cls, v: Optional[bool], info) -> Optional[bool]:
        if v and len(info.data.get("why_this_place", "")) > CREATOR_NOTE_MAX:
            raise ValueError(f"Keep a note to {CREATOR_NOTE_MAX} characters or fewer.")
        return v


class StopSwapDelta(BaseModel):
    cost_change: int
    time_change_minutes: int
    distance_change_meters: int


class StopAlternative(Stop):
    delta: StopSwapDelta
    # Echoes the kind that was asked for. The quest page reads it to tell a
    # server that searched by kind from an older one that ignored the request.
    kind: Optional[StopKind] = None


class Quest(BaseModel):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    title: str = Field(max_length=200)
    occasion: Occasion
    # Real quests have 1–4 stops; the cap only guards the public store
    # endpoint against oversized hand-crafted payloads.
    stops: list[Stop] = Field(max_length=10)
    total_duration_minutes: int
    total_cost_estimate: CostEstimate
    # Sum of per-stop estimates (stops without a price signal contribute 0).
    # None when no stop had any price signal, or a stop is not in rupees.
    est_total_per_person_min_inr: Optional[int] = None
    est_total_per_person_max_inr: Optional[int] = None
    # Present when the rain forecast changed how the quest was planned.
    weather_note: Optional[str] = None
    # The day the outing is for, in the place's own calendar: set on generated
    # quests when a day was chosen or the place's today was known. Absent from
    # the JSON when unset, so quests stored before it existed (and catalogue
    # quests) are stored and shared exactly as before.
    outing_date: Optional[date] = Field(default=None, exclude_if=_unset_marker)
    # Present when the chosen start had already passed at the place and the
    # plan was moved later; says to what and why. Absent when unset.
    start_note: Optional[str] = Field(default=None, max_length=200, exclude_if=_unset_marker)
    # The card this quest was made from, whose rule its stops are played by.
    # Absent when unset.
    card: Optional[QuestCard] = Field(default=None, exclude_if=_unset_marker)
    # The trial of a text model in the plan builder (plan_ai.py): what it
    # named, what Google confirmed and what its review changed, for whoever
    # is judging the trial. Absent unless a PLAN_AI_ setting is on. The site
    # does not show it.
    ai_notes: Optional[list[str]] = Field(default=None, exclude_if=_unset_marker)
    # True when `narrative` is an intro the quest's creator typed. Absent on
    # automatic text, and on links stored before the field existed.
    narrative_by_creator: Optional[bool] = Field(
        default=None, exclude_if=_unset_marker
    )

    # Weekdays on which a stop is shut. Set only on catalogue quests (and saved
    # or shared copies of them), and absent from the JSON when empty.
    closed_days: Optional[list[ClosedDay]] = Field(
        default=None, max_length=70, exclude_if=_unset_marker
    )

    # For catalogue cards: one line on who the quest is for, and the stop whose
    # photo leads it (the first stop when unset). Both absent from the JSON
    # when unset.
    audience_line: Optional[str] = Field(default=None, exclude_if=_unset_marker)
    photo_stop: Optional[StopRef] = Field(default=None, exclude_if=_unset_marker)

    @field_validator("audience_line")
    @classmethod
    def audience_line_fits(cls, v: Optional[str]) -> Optional[str]:
        return None if v is None else _fitting_text(v, AUDIENCE_LINE_MAX)

    @model_validator(mode="after")
    def stop_references_follow_their_stops(self) -> "Quest":
        if not self.closed_days and not self.photo_stop:
            return self
        place_ids = [stop.place.provider_id for stop in self.stops]
        if self.photo_stop:
            self.photo_stop = _follow_stop(self.photo_stop, place_ids, "photo_stop")
        kept: dict[tuple[str, int], ClosedDay] = {}
        for entry in self.closed_days or []:
            found = _follow_stop(entry, place_ids, "closed_days")
            if found:
                kept[(found.day, found.stop_index)] = found
        self.closed_days = list(kept.values()) or None
        return self

    @field_validator("narrative")
    @classmethod
    def narrative_fits(cls, v: str, info) -> str:
        by_creator = info.data.get("narrative_by_creator")
        return _fitting_text(v, CREATOR_INTRO_MAX if by_creator else NARRATIVE_MAX)

    # Optional display name of the person who assembled a custom quest
    # ("Priya's Old City Crawl"). Never set on generated quests.
    created_by: Optional[str] = Field(default=None, max_length=60)
    # Who chose the stops: the engine, an editor, or the person themselves.
    # None on quests made before this field existed.
    origin: Optional[QuestOrigin] = None
    narrative: str
    created_at: datetime = Field(default_factory=datetime.utcnow)


class SwapEvent(BaseModel):
    """One confirmed stop swap, as reported by the quest page.

    It says which suggested place was replaced by which, and for what kind of
    outing. It deliberately says nothing about the person or the quest: no
    quest id, no coordinates, no free text. Fields the model does not know are
    ignored, so a newer frontend can send more than an older backend stores.
    """

    from_place_id: PlaceId
    to_place_id: PlaceId
    # What the swap sheet offered, in the order shown. Knowing what was passed
    # over is what lets a choice be read as a preference.
    shown_place_ids: list[PlaceId] = Field(default_factory=list, max_length=12)
    occasion: Occasion
    category: StopCategory
    budget: CostEstimate
    stop_index: int = Field(ge=0, le=9)
    stop_count: int = Field(ge=1, le=10)
    # When the replaced stop was scheduled to start.
    slot_start: time
    quest_origin: Optional[QuestOrigin] = None

    @model_validator(mode="after")
    def _coherent(self) -> "SwapEvent":
        if self.from_place_id == self.to_place_id:
            raise ValueError("A swap needs two different places.")
        if self.stop_index >= self.stop_count:
            raise ValueError("stop_index is outside the quest.")
        return self


QUEST_FEEDBACK_MESSAGE_MAX = 500


class QuestFeedback(BaseModel):
    """A visitor's rating of a quest, and optionally a few words, as sent by
    the quest page.

    The page sends the rating on the first tap, then the whole state again,
    with the same feedback_id, when a message is added or the rating changes.
    Each post replaces the last. It carries the quest's id and the places in
    stop order so a reader can tell which plan was meant, but never its title,
    names, notes or coordinates. Fields the model does not know are ignored.
    `visited` marks a rating sent from the journal after an outing.
    """

    feedback_id: uuid.UUID
    # Whole numbers only: 4.5, "4" and true are all refused.
    rating: Annotated[int, Field(strict=True, ge=1, le=5)]
    message: str = ""
    quest_id: uuid.UUID
    occasion: Occasion
    budget: CostEstimate
    quest_origin: Optional[QuestOrigin] = None
    place_ids: list[PlaceId] = Field(default_factory=list, max_length=10)
    # True when the rating was sent from the journal after an outing. It is
    # what the person says; nothing checks it. Strict: "true", 1 and null are
    # refused. Left out, it is false, so the quest page's card is unchanged.
    visited: StrictBool = False

    @field_validator("message")
    @classmethod
    def _tidy_message(cls, v: str) -> str:
        return _fitting_text(v, QUEST_FEEDBACK_MESSAGE_MAX)


REPORT_MESSAGE_MAX = 500
_REPORT_QUEST_TARGET = re.compile(r"[a-z0-9]{4,16}")


class ReportKind(str, Enum):
    quest = "quest"
    page = "page"


class ReportReason(str, Enum):
    hateful = "hateful"
    sexual_or_violent = "sexual_or_violent"
    private_details = "private_details"
    spam = "spam"
    impersonation = "impersonation"
    other = "other"


class ContentReport(BaseModel):
    """A visitor's report of a shared quest or a creator page, as sent by the
    site's "Report this" form.

    report_id is made by the page: posting the same id again replaces that
    report. `target` is a /q/ short id for a quest and a creator handle for a
    page (lowercased). Nothing about the sender is part of it. Fields the model
    does not know are ignored.
    """

    report_id: uuid.UUID
    kind: ReportKind
    target: StrictStr
    reason: ReportReason
    message: str = ""

    @field_validator("message")
    @classmethod
    def _tidy_message(cls, v: str) -> str:
        return _fitting_text(v, REPORT_MESSAGE_MAX)

    @model_validator(mode="after")
    def _target_fits_kind(self) -> "ContentReport":
        if self.kind == ReportKind.quest:
            if not _REPORT_QUEST_TARGET.fullmatch(self.target):
                raise ValueError("Not a quest id.")
            return self
        # Imported here so this module does not depend on the stores.
        from creator_store import handle_problem

        self.target = self.target.strip().lower()
        if handle_problem(self.target) is not None:
            raise ValueError("Not a page handle.")
        return self


class StoredQuestCreateResponse(BaseModel):
    short_id: str
    # Path on the frontend origin; the client prefixes its own origin so the
    # backend never needs to know the canonical domain.
    path: str


class StoredQuestStats(BaseModel):
    short_id: str
    views: int
    created_at: str


# The earliest and latest a quest may start, local time, in minutes, and how
# many days ahead one may be planned. Mirrored in frontend/src/lib/startTime.ts.
EARLIEST_START_MIN = 7 * 60
LATEST_START_MIN = 22 * 60
PLAN_AHEAD_DAYS = 13


class QuestGenerationRequest(BaseModel):
    # Free text ("Banjara Hills") or "lat,lng" when the user shared their
    # position — the search is anchored wherever this resolves to.
    location: str = Field(min_length=1, max_length=500)
    # Human-readable area for a "lat,lng" location ("Gachibowli, Hyderabad").
    # Display only: it names the quest and feeds the narrative, so raw
    # coordinates never end up in a title or a shared link.
    location_label: Optional[str] = Field(default=None, max_length=120)
    occasion: Occasion
    cost_estimate: CostEstimate
    people: int = Field(default=2, ge=1, le=20)
    # Legacy knob: when set, stop dwell times are scaled toward this many
    # hours. None (the default) keeps each stop's natural dwell — the plan is
    # as long as it honestly needs to be.
    duration_hours: Optional[float] = Field(default=None, ge=1.0, le=8.0)
    # When set, near-tied top candidates per stop are shuffled with this seed
    # ("regenerate" support). None keeps selection fully deterministic.
    variety_seed: Optional[int] = Field(default=None, ge=0, le=2**31 - 1)
    # Requested number of stops (1 = "just pick me one good place"). None
    # keeps the occasion default of 3.
    stop_count: Optional[int] = Field(default=None, ge=1, le=4)
    # When the outing starts. None keeps the occasion's default start time.
    # Opening-hours viability is checked against this, so a night quest will
    # never include a park that closes at sunset.
    day_part: Optional[DayPart] = None
    # Places from the user's recent quests: avoided when alternatives exist
    # (soft exclusion — never at the cost of an empty stop), so regulars see
    # variety instead of the same anchor spots every time.
    exclude_place_ids: list[str] = Field(default_factory=list, max_length=30)
    # The day of the outing, in the place's own calendar, and when it starts
    # there ("19:30"). Both optional: without them the quest is for today at
    # the day part's (or occasion's) usual time, as before. The start time
    # wins over day_part for planning; day_part still names the quest when
    # the start time is absent.
    start_date: Optional[date] = None
    start_time: Optional[str] = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    # Make the quest from this card: it says which stops there are and how
    # many, so stop_count is not looked at.
    card: Optional[QuestCard] = None

    @field_validator("start_time")
    @classmethod
    def _start_time_in_range(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        hour, minute = int(v[:2]), int(v[3:])
        if hour > 23 or minute > 59:
            raise ValueError("Start time must be HH:MM.")
        minutes = hour * 60 + minute
        if minutes < EARLIEST_START_MIN:
            raise ValueError("Pick a start from 7 am: few places are open earlier.")
        if minutes > LATEST_START_MIN:
            raise ValueError(
                "Little is open after 10 pm. Pick an earlier start, or another day."
            )
        return v

    @field_validator("start_date")
    @classmethod
    def _start_date_within_two_weeks(cls, v: Optional[date]) -> Optional[date]:
        if v is None:
            return v
        # Measured from the server's UTC date with a day either side, since the
        # place's own date can be a day ahead or behind it.
        today = datetime.utcnow().date()
        if v < today - timedelta(days=1) or v > today + timedelta(days=PLAN_AHEAD_DAYS + 1):
            raise ValueError("Pick a day within the next two weeks.")
        return v
