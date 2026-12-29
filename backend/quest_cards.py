"""
Quests made from a card: an idea with a rule to play by.

A plan from quest_templates.py is a list of places. A card gives every stop
something to do as well ("everyone orders for the person on their left"), and
this file says which places that takes, at which hours. The words a visitor
reads are the site's, in frontend/src/lib/questCards.ts: a stop only carries
the key of its move.

Three of the four cards are about their first stop. A bookshop, a museum or a
bowling alley is not on every corner, so it is looked for farther out than a
cafe is, and the rest of the outing is then found near it (KeyStop).
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace

from models import PlaceItem, QuestCard, Stop, StopCategory, StopKind, StopMove
from quest_templates import (
    CAFE,
    DESSERT,
    DINNER,
    MEAL,
    TemplateStop,
    TypeFamily,
    for_small_children,
)

CARD_TITLES: dict[QuestCard, str] = {
    QuestCard.blind_order: "The Blind Order",
    QuestCard.one_book_each: "One Book Each",
    QuestCard.loser_buys_dessert: "Loser Buys Dessert",
    QuestCard.fake_museum_tour: "The Fake Museum Tour",
}


class CardNotPlayable(ValueError):
    """A card cannot be played here, or not at that hour. The message is for
    the visitor; `code` tells the site which of the two it is, so that it can
    offer another card or another time."""

    NOT_HERE = "card_not_here"
    SHUT_THEN = "card_shut_then"

    def __init__(self, message: str, code: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class KeyStop(TemplateStop):
    """The stop a card is about.

    Looked for by its `phrase` alone, once, as far out as `reach_m`: near ones
    first, and the kind it likes best before any other (`first_choice`). It is
    never filled with another kind of place, and never with one that may be
    shut: a way to play that begins with it is not taken without it.
    """

    reach_m: float = 0.0
    min_rating: float = 4.0
    min_reviews: int = 100
    first_choice: Callable[[str, frozenset[str]], bool] | None = None
    # For the message when there is none: "a good bookshop".
    one: str = ""
    # Whether its move can be made nowhere else. A novel is not picked in a
    # cafe; a game is played at any table.
    only_there: bool = True


# ── A bookshop ────────────────────────────────────────────────────────────────
# Most of what Google files under `book_store` in a small city sells textbooks,
# exam guides or stationery: not one of 20 in the first such city we tried had
# a novel in the window. Their names give them away.
_NO_NOVELS_RE = re.compile(
    r"\bdep(?:ot|ots|o)\b|\bstation[ae]r\w*|\bpublish\w*|\bpublications?\b"
    r"|\bprakash(?:an|ak)\b|\bbhandaa?r\b|\bwholesal\w*|\bdistribut\w*|\bsuppliers?\b"
    r"|\bcreations?\b|\bmedic(?:al|o|os|ine)\b|\blaw\b|\bacadem\w*|\bschools?\b"
    r"|\bcolleges?\b|\buniversity\b|\bcompetiti\w*|\bexams?\b|\beducation\w*"
    r"|\bxerox\b|\bphoto\s?(?:copy|copies|stat)\w*|\bprint(?:s|er|ers|ing)\b"
    r"|\bgita\s+press\b|\bislamic\b|\bquran\b|\bgoodword\b|\bchristian\b|\bbible\b"
    r"|\bchildren'?s?\b|\bkids?\b",
    re.IGNORECASE,
)
BOOKSHOP = KeyStop(
    category=StopCategory.activity,
    places_types=("book_store",),
    role="activity",
    family=TypeFamily(primary=frozenset({"book_store"})),
    avoid_names=_NO_NOVELS_RE,
    move=StopMove.pick_a_book,
    phrase="bookstore for novels and fiction",
    phrase_type="book_store",
    minutes=60,
    reach_m=7_000.0,
    min_rating=4.2,
    one="a good bookshop",
)

# ── Something with a score ────────────────────────────────────────────────────
_GAME_TYPES = frozenset({
    "bowling_alley", "video_arcade", "amusement_center", "miniature_golf_course",
    "go_karting_venue", "paintball_center",
})
# A snooker club is filed under cafe, sports_complex or nothing much.
_GAME_NAME_RE = re.compile(
    r"\bsnooker\b|\bbilliards?\b|\bpool\s+(?:club|hall|lounge|parlou?r|tables?)\b|\bbowling\b",
    re.IGNORECASE,
)
# Nobody wins at an escape room or on a trampoline, a water park is a day out,
# and a gaming cafe is a row of computers.
_NO_SCORE_RE = re.compile(
    r"\bescape\b|\bmystery\b|\bresq\w*|\brage\s+rooms?\b|\btrampolin\w*"
    r"|\b(?:theme|water|adventure|snow)\s*park\b|\be-?sports?\b|\bgaming\s+caf[eé]\b"
    r"|\bcyber\b|\binternet\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class GameStop(KeyStop):
    """Somewhere to play a game with a score, by what Google says it mainly
    is, by its tags (a restaurant with bowling lanes) or by its name."""

    def suits(self, name: str, primary_type: str | None, types: Iterable[str] | None) -> bool:
        types = list(types or [])
        if _NO_SCORE_RE.search(name) or for_small_children(name, types):
            return False
        return (
            bool({"bowling_alley", "video_arcade"} & set(types))
            or (primary_type or "").casefold() in _GAME_TYPES
            or bool(_GAME_NAME_RE.search(name))
        )


SOMEWHERE_TO_PLAY = GameStop(
    category=StopCategory.activity,
    places_types=("bowling_alley",),
    role="activity",
    family=TypeFamily(primary=_GAME_TYPES | {"sports_complex", "sports_club"}),
    move=StopMove.play_for_it,
    phrase="bowling alley or gaming arcade",
    minutes=60,
    reach_m=6_000.0,
    # Lanes before machines: everyone knows how bowling is scored.
    first_choice=lambda name, types: "bowling_alley" in types,
    one="somewhere to play",
)
# Where there is none, or none open, the same quest is played at a table: in a
# cafe with board games, which Google puts first when asked for one, or else
# in any cafe.
BOARD_GAMES = KeyStop(
    category=CAFE.category,
    places_types=CAFE.places_types,
    role=CAFE.role,
    family=CAFE.family,
    move=StopMove.play_at_the_table,
    phrase="cafe with board games",
    phrase_type="cafe",
    minutes=60,
    reach_m=3_000.0,
    one="a cafe to play in",
    only_there=False,
)
TABLE_GAME = replace(CAFE, move=StopMove.play_at_the_table)

# ── A museum ──────────────────────────────────────────────────────────────────
# "Nothing you say can be true" is no joke where a museum remembers people who
# suffered or died, or somebody's faith or leader. Told by name, and leaving
# out one too many costs nothing.
_NOT_A_JOKE_RE = re.compile(
    # War and those who fought.
    r"\bwars?\b|\bmilitary\b|\barmy\b|\bnav(?:y|al)\b|\bair\s?force\b|\bregiment\w*|\bpolice\b"
    r"|\bsoldiers?\b|\bveterans?\b|\banzac\b|\bsainik\b|\bnausena\b|\bkargil\b|\bina\b"
    r"|\bazad\s+hind\b|\bmartyrs?\b|\bshah?eed\w*|\bshaurya\b|\bveer\b|\bvijay\b"
    # Crimes, and those they were done to.
    r"|\bgenocid\w*|\bholocaust\b|\bauschwitz\b|\bbirkenau\b|\b(?:concentration|death)\s+camp\b"
    r"|\byad\s+vashem\b|\banne\s+frank\b|\bmurder\w*|\btorture\b|\bkilling\b|\bchoeung\b"
    r"|\btuol\s+sleng\b|\bsrebrenica\b|\bmassacre\b|\bjallianwala\b|\bpartition\b|\boccupation\b"
    r"|\bgulag\b|\bkgb\b|\bstasi\b|\bterror\w*|\b9/11\b|\bslave\w*|\blynching\b|\bapartheid\b"
    r"|\brobben\b|\bdistrict\s+six\b|\bprisons?\b|\bjail\b|\bcellular\b|\bhiroshima\b"
    r"|\bnagasaki\b|\batomic\b|\bchernobyl\b|\bpeace\b|\btragedy\b|\bbhopal\s+gas\b"
    r"|\b(?:human|civil)\s+rights\b"
    # A nation's freedom and its leaders.
    r"|\bfreedom\b|\bliberation\b|\bindependence\b|\bkranti\b|\bmukti\w*|\b1857\b"
    r"|\bremember\w*|\bremembrance\b|\bsma+ra?k\b|\bsmriti\b|\bsamadhi\b|\bmausoleum\b"
    r"|\bashram\b|\bgandhi\w*|\bmahatma\b|\bbapu\b|\bindira\b|\bcharkha\b|\bambedkar\b"
    r"|\bnehru\b|\bteen\s+murti\b|\bshastri\b|\bpatel\b|\bsardar\s+sangrahalaya\b|\bbose\b"
    r"|\bnetaji\b|\bbhagat\s+singh\b|\bsavarkar\b|\btagore\b|\brabindra\b|\bvivekanand\w*"
    r"|\bbangabandhu\b|\bmujib\w*|\bprime\s+ministers?\b|\bprad?han\s?mantri\b|\bpresident\w*"
    # A faith.
    r"|\bsikh\b|\bkhalsa\b|\bguru?dwara\b|\bbuddh\w*|\bjain\b|\bislam\w*|\bmosque\b|\bmasjid\b"
    r"|\bjewish\b|\bbib(?:le|lical)\b|\bchrist\w*|\bchurch\b|\bcathedral\b|\bhindu\b"
    r"|\bmandir\b|\btemple\b"
    # Living people, illness and the body.
    r"|\btribal\b|\banatomy\b|\bbrain\b|\bcancer\b|\bmedical\b|\bhospital\b|\bred\s+cross\b"
    # Offices and halls that Google files as museums.
    r"|\bdirectorate\b|\bdepartment\b|\bconvention\b",
    re.IGNORECASE,
)
# "Memorial" on its own is the same, except where it is the name of a palace
# full of paintings.
_MEMORIAL_RE = re.compile(r"(?<!\bvictoria )\bmemorial\b", re.IGNORECASE)
# Rooms of optical tricks and science centres are a fine second choice: there
# is less on show to make up a story about.
_LESS_TO_TELL_RE = re.compile(
    r"\w*lusions?\b|\bselfie\b|\btrick\b|\b3d\b|\bupside\b|\bscience\b|\bplanetarium\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class MuseumStop(KeyStop):
    def suits(self, name: str, primary_type: str | None, types: Iterable[str] | None) -> bool:
        if _NOT_A_JOKE_RE.search(name) or _MEMORIAL_RE.search(name):
            return False
        return bool(primary_type) and super().suits(name, primary_type, types)


MUSEUM = MuseumStop(
    category=StopCategory.attraction,
    places_types=("museum",),
    role="sight",
    family=TypeFamily(primary=frozenset({"museum", "art_museum", "history_museum", "art_gallery"})),
    move=StopMove.fake_tour,
    phrase="museum",
    phrase_type="museum",
    minutes=60,
    # People cross a city for a museum.
    reach_m=12_000.0,
    first_choice=lambda name, types: not _LESS_TO_TELL_RE.search(name),
    one="a museum or gallery",
)
# Asked for only when no museum will do. Google calls framing shops and
# studios galleries too, so one has to be well known.
GALLERY = replace(
    MUSEUM,
    places_types=("art_gallery",),
    phrase="art gallery with exhibitions",
    phrase_type="art_gallery",
    reach_m=7_000.0,
    min_rating=4.3,
    min_reviews=300,
)

# ── The stops around them ─────────────────────────────────────────────────────
# Dessert, asked for by name. A search for Google's `bakery`, which every other
# plan makes, turns up counters that take cake orders; this one turns up ice
# cream, waffles and kunafa. What is not mainly sweet is the second choice.
_SWEET = replace(
    DESSERT,
    family=TypeFamily(
        primary=frozenset({
            "dessert_shop", "dessert_restaurant", "ice_cream_shop", "chocolate_shop",
            "donut_shop", "pastry_shop", "acai_shop",
        }),
        counter=DESSERT.family.counter,
        counter_tags=DESSERT.family.counter_tags,
    ),
    phrase="dessert cafe or ice cream parlour",
)

ORDER_DRINKS = replace(CAFE, move=StopMove.order_drinks)
ORDER_LUNCH = replace(MEAL, move=StopMove.order_meal)
ORDER_DINNER = replace(DINNER, move=StopMove.order_meal)
WORST_ORDER_PAYS = replace(_SWEET, move=StopMove.worst_order_pays)

SWAP_OVER_COFFEE = replace(CAFE, move=StopMove.swap_books)
SWAP_OVER_LUNCH = replace(MEAL, move=StopMove.swap_books)
SWAP_OVER_DINNER = replace(DINNER, move=StopMove.swap_books)
TWO_SPOONS = replace(_SWEET, move=StopMove.two_spoons)

GUESS_AT_LUNCH = replace(MEAL, move=StopMove.guess_the_bill)
GUESS_AT_DINNER = replace(DINNER, move=StopMove.guess_the_bill)
LOSER_PAYS = replace(_SWEET, move=StopMove.loser_pays)

LIE_OVER_COFFEE = replace(CAFE, move=StopMove.best_lie_wins)
LIE_OVER_LUNCH = replace(MEAL, move=StopMove.best_lie_wins)
LIE_OVER_DINNER = replace(DINNER, move=StopMove.best_lie_wins)
TWO_TRUTHS = replace(_SWEET, move=StopMove.two_truths)


# ── The shape of a card at each hour ──────────────────────────────────────────

@dataclass(frozen=True)
class CardWay:
    """One way to play a card: the stop it begins with, and those after it."""

    lead: TemplateStop
    then: tuple[TemplateStop, ...]
    # It begins no earlier than this, in minutes after midnight: when such
    # places open, or late enough to walk into dinner at dinner time.
    starts_from: int = 0


def _at(hour: int, minute: int = 0) -> int:
    return hour * 60 + minute


_ALL_DAY = _at(24)

# For each card: (starts before this minute of the day, the ways to play it
# then, best first). The first way that comes to two stops is the plan.
#
# Lunch and dinner are held to the same hours as in every other plan, so a
# coffee that comes before one begins an hour ahead of it. A start in the
# middle of the afternoon is too far from dinner to wait for it, and the quest
# is two stops.
CARD_PLANS: dict[QuestCard, tuple[tuple[int, tuple[CardWay, ...]], ...]] = {
    QuestCard.blind_order: (
        (_at(11, 30), (
            CardWay(ORDER_DRINKS, (ORDER_LUNCH, WORST_ORDER_PAYS), _at(11)),
            CardWay(ORDER_LUNCH, (WORST_ORDER_PAYS,), _at(12)),
        )),
        (_at(15), (
            CardWay(ORDER_LUNCH, (WORST_ORDER_PAYS,)),
            CardWay(ORDER_DRINKS, (WORST_ORDER_PAYS,)),
        )),
        (_at(17), (CardWay(ORDER_DRINKS, (WORST_ORDER_PAYS,)),)),
        (_at(18, 30), (
            CardWay(ORDER_DRINKS, (ORDER_DINNER, WORST_ORDER_PAYS), _at(18)),
            CardWay(ORDER_DINNER, (WORST_ORDER_PAYS,), _at(19)),
        )),
        (_ALL_DAY, (CardWay(ORDER_DINNER, (WORST_ORDER_PAYS,)),)),
    ),
    QuestCard.one_book_each: (
        (_at(14), (CardWay(BOOKSHOP, (SWAP_OVER_LUNCH, TWO_SPOONS), _at(11)),)),
        (_at(17), (CardWay(BOOKSHOP, (SWAP_OVER_COFFEE,)),)),
        (_ALL_DAY, (
            CardWay(BOOKSHOP, (SWAP_OVER_DINNER, TWO_SPOONS), _at(18)),
            # For a shop that shuts too early to wait for dinner.
            CardWay(BOOKSHOP, (SWAP_OVER_COFFEE,)),
        )),
    ),
    QuestCard.loser_buys_dessert: (
        (_at(14), (
            CardWay(SOMEWHERE_TO_PLAY, (GUESS_AT_LUNCH, LOSER_PAYS), _at(11)),
            CardWay(BOARD_GAMES, (GUESS_AT_LUNCH, LOSER_PAYS), _at(11)),
            CardWay(TABLE_GAME, (GUESS_AT_LUNCH, LOSER_PAYS), _at(11)),
        )),
        (_at(17), (
            CardWay(SOMEWHERE_TO_PLAY, (LOSER_PAYS,)),
            CardWay(BOARD_GAMES, (LOSER_PAYS,)),
            CardWay(TABLE_GAME, (LOSER_PAYS,)),
        )),
        (_at(20, 30), (
            CardWay(SOMEWHERE_TO_PLAY, (GUESS_AT_DINNER, LOSER_PAYS)),
            CardWay(BOARD_GAMES, (GUESS_AT_DINNER, LOSER_PAYS), _at(18)),
            CardWay(TABLE_GAME, (GUESS_AT_DINNER, LOSER_PAYS), _at(18)),
        )),
        (_ALL_DAY, (
            CardWay(SOMEWHERE_TO_PLAY, (LOSER_PAYS,)),
            CardWay(BOARD_GAMES, (LOSER_PAYS,)),
            CardWay(TABLE_GAME, (LOSER_PAYS,)),
        )),
    ),
    QuestCard.fake_museum_tour: (
        (_at(14), (
            CardWay(MUSEUM, (LIE_OVER_LUNCH, TWO_TRUTHS), _at(10)),
            CardWay(GALLERY, (LIE_OVER_LUNCH, TWO_TRUTHS), _at(10)),
        )),
        (_at(17), (
            CardWay(MUSEUM, (LIE_OVER_COFFEE,)),
            CardWay(GALLERY, (LIE_OVER_COFFEE,)),
        )),
        (_ALL_DAY, (
            CardWay(MUSEUM, (LIE_OVER_DINNER, TWO_TRUTHS)),
            CardWay(GALLERY, (LIE_OVER_DINNER, TWO_TRUTHS)),
        )),
    ),
}


def ways_to_play(card: QuestCard, start_min: int) -> tuple[CardWay, ...]:
    """How a card is played when it starts at this minute of the day."""
    return next(ways for until, ways in CARD_PLANS[card] if start_min < until)


# ── Swapping a stop ───────────────────────────────────────────────────────────

# The moves whose places are found by a phrase.
_FOUND_BY_PHRASE: dict[StopMove, TemplateStop] = {
    StopMove.pick_a_book: BOOKSHOP,
    StopMove.play_for_it: SOMEWHERE_TO_PLAY,
    StopMove.play_at_the_table: BOARD_GAMES,
    StopMove.fake_tour: MUSEUM,
    StopMove.worst_order_pays: WORST_ORDER_PAYS,
    StopMove.two_spoons: TWO_SPOONS,
    StopMove.loser_pays: LOSER_PAYS,
    StopMove.two_truths: TWO_TRUTHS,
}


def more_like(stop: Stop) -> TemplateStop | None:
    """What to look for when someone wants another place like the one at this
    stop, where a phrase finds them. None when it is swapped like any stop,
    which it also is once another kind of place was put there: a dessert that
    was swapped for dinner keeps its move, and more of it is more dinner."""
    wanted = _FOUND_BY_PHRASE.get(stop.move) if stop.move is not None else None
    place = stop.place
    if (
        wanted is None
        or stop.category is not wanted.category
        or not wanted.suits(place.name, place.primary_type, place.types)
    ):
        return None
    if wanted is MUSEUM and (place.primary_type or "").casefold() in GALLERY.places_types:
        return GALLERY
    return wanted


# The other kinds of place where a move can still be made: a bill can be
# guessed anywhere that brings one, a book is only picked in a bookshop.
_AT_ANY_TABLE = frozenset({StopKind.meal, StopKind.coffee, StopKind.dessert, StopKind.drinks})
MOVE_ALSO_AT: dict[StopMove, frozenset[StopKind]] = {
    StopMove.order_drinks: frozenset({StopKind.coffee, StopKind.drinks}),
    StopMove.order_meal: frozenset({StopKind.meal}),
    StopMove.worst_order_pays: _AT_ANY_TABLE,
    StopMove.pick_a_book: frozenset(),
    StopMove.swap_books: _AT_ANY_TABLE,
    StopMove.two_spoons: frozenset({StopKind.dessert}),
    StopMove.play_for_it: frozenset({StopKind.bowling, StopKind.sport}),
    StopMove.play_at_the_table: frozenset({StopKind.coffee, StopKind.drinks}),
    StopMove.guess_the_bill: _AT_ANY_TABLE,
    StopMove.loser_pays: _AT_ANY_TABLE,
    StopMove.fake_tour: frozenset(),
    StopMove.best_lie_wins: _AT_ANY_TABLE,
    StopMove.two_truths: _AT_ANY_TABLE,
}


def move_after_swap(
    move: StopMove | None, kind: StopKind | None, place: PlaceItem
) -> StopMove | None:
    """What there is to do at the place a stop is swapped for: the same, when
    it is more of the same (`kind` None) or a kind where that can be done.

    What can be done nowhere else is checked against the place itself. Someone
    may have typed in a museum that Google files as a sight, and more of those
    are war memorials."""
    if move is None:
        return None
    if kind is not None:
        return move if kind in MOVE_ALSO_AT[move] else None
    if MOVE_ALSO_AT[move]:
        return move
    there = _FOUND_BY_PHRASE[move].suits(place.name, place.primary_type, place.types)
    return move if there else None
