"""Quests made from a card: an idea with a rule to play by.

What has to hold: the stop a card is about is really that (a bookshop with
novels in it, a museum nobody minds a joke in, somewhere with a score) or the
visitor is told it cannot be had; every stop has something to do; meals are at
meal hours; and a quest without a card is the quest it always was.

Every place here is made up, except in the lists of names.
"""

import asyncio
import json
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from config import get_settings
from deps import get_nearby_places_service
from main import app
from models import (
    CostEstimate,
    Occasion,
    PlaceItem,
    Quest,
    QuestCard,
    QuestGenerationRequest,
    StopCategory,
    StopKind,
    StopMove,
)
from quest_cards import (
    BOARD_GAMES,
    BOOKSHOP,
    CARD_PLANS,
    CARD_TITLES,
    GALLERY,
    MOVE_ALSO_AT,
    MUSEUM,
    SOMEWHERE_TO_PLAY,
    CardNotPlayable,
    KeyStop,
    move_after_swap,
    ways_to_play,
)
from quest_generator import assemble_quest
from quest_templates import DINNER_FAMILY, MEAL_FAMILY
from services.nearby_places_service import NearbyPlacesService
from services.places_exceptions import (
    LocationNotFoundError,
    ProviderTimeoutError,
    SearchUnavailableError,
)
from tests.test_new_years_eve import CountingCity, _names, _open, _times
from tests.test_plan_ai import DINNER_PLACE, _raw

# So far ahead that no start is ever "already past" there, whenever these run.
A_WEDNESDAY = date(2050, 12, 28)
A_MONDAY = date(2050, 12, 26)
NEW_YEARS_EVE = date(2050, 12, 31)

BOOKS = "bookstore for novels and fiction"
GAMES = "bowling alley or gaming arcade"
SWEET = "dessert cafe or ice cream parlour"
BOARDS = "cafe with board games"
MUSEUMS = "museum"
GALLERIES = "art gallery with exhibitions"

# Degrees of latitude.
KM = 1 / 111.2
SHOP = ("store", "service")

NOVELS = _raw("novels", "Dog Ear Books", "book_store", tags=SHOP, hours=_open(10, 21))
COFFEE = _raw("coffee", "Counter Coffee", "cafe")
SCOOPS = [
    _raw(f"scoops{i}", name, "ice_cream_shop", tags=("dessert_shop", "food_store", "store", "food"))
    for i, name in enumerate(("Cold Spoon", "Two Scoops", "Snow Day"))
]
LANES = _raw("lanes", "Pin Lane", "bowling_alley", hours=_open(11, 23))
OLD_THINGS = _raw("old", "Old Things Museum", "museum", hours=_open(10, 17), reviews=4_000)


class Town(CountingCity):
    """Google: places by type, and the answers to a phrase."""

    def __init__(self, pools, phrases) -> None:
        super().__init__(pools)
        self.phrases = phrases

    async def search_by_text(self, *, text, lat, lng, included_type=None, bias_radius_m=None):
        self.calls.append((text, included_type, lat, lng))
        return list(self.phrases.get(text, []))

    @property
    def asked(self) -> list[str]:
        return [what for what, *_ in self.calls]


def _town(phrases=None, **pools) -> Town:
    return Town(
        {"restaurant": [DINNER_PLACE], "cafe": [COFFEE], **pools},
        {BOOKS: [NOVELS], GAMES: [LANES], MUSEUMS: [OLD_THINGS], SWEET: SCOOPS, **(phrases or {})},
    )


@pytest.fixture(autouse=True)
def told(monkeypatch) -> list[dict]:
    """The plain rules as they are on the live site, and no model. Keeps what
    the intro writer was told."""
    said: list[dict] = []

    async def _narrative(**kwargs) -> str:
        said.append(kwargs)
        return "A test quest."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", _narrative)
    monkeypatch.setattr(get_settings(), "plan_ai_known_for", False)
    monkeypatch.setattr(get_settings(), "plan_ai_review", False)
    monkeypatch.setattr(get_settings(), "plan_near_and_early", True)
    return said


def _play(
    city, card, start="18:00", *, day=A_WEDNESDAY, occasion=Occasion.friends,
    cost=CostEstimate.mid, where="Old Town", **extra,
):
    req = QuestGenerationRequest(
        location=where, occasion=occasion, cost_estimate=cost, people=2,
        start_time=start, card=card, **extra,
    )
    # Set afterwards: a request may name a day in the next two weeks only.
    req.start_date = day
    return asyncio.run(assemble_quest(req, NearbyPlacesService(city)))


def _moves(quest) -> list[str]:
    return [s.move.value for s in quest.stops]


# ── The four of them ──────────────────────────────────────────────────────────

@pytest.mark.parametrize(("card", "start", "names", "moves", "times"), [
    (QuestCard.blind_order, "18:00",
     ["Counter Coffee", "Olive Kitchen", "Cold Spoon"],
     ["order_drinks", "order_meal", "worst_order_pays"], "18:00-"),
    (QuestCard.one_book_each, "18:00",
     ["Dog Ear Books", "Olive Kitchen", "Cold Spoon"],
     ["pick_a_book", "swap_books", "two_spoons"], "18:00-"),
    (QuestCard.loser_buys_dessert, "18:00",
     ["Pin Lane", "Olive Kitchen", "Cold Spoon"],
     ["play_for_it", "guess_the_bill", "loser_pays"], "18:00-"),
    (QuestCard.fake_museum_tour, "11:00",
     ["Old Things Museum", "Olive Kitchen", "Cold Spoon"],
     ["fake_tour", "best_lie_wins", "two_truths"], "11:00-"),
])
def test_each_card_has_its_places_and_something_to_do_at_each(
    card, start, names, moves, times, told
) -> None:
    quest = _play(_town(), card, start)
    assert _names(quest)[0] == names[0]
    assert quest.stops[1].place.name == DINNER_PLACE.name
    assert quest.stops[2].place.primary_type == "ice_cream_shop"
    assert _moves(quest) == moves
    assert _times(quest)[0].startswith(times)
    assert quest.card is card
    assert quest.title == f"{CARD_TITLES[card]} in Old Town"
    assert quest.start_note is None
    # The rule introduces it, and the site has the rule: nothing to write.
    assert quest.narrative == ""
    assert told == []


def test_the_log_says_which_card_was_made_and_which_could_not_be(caplog) -> None:
    caplog.set_level("INFO", logger="quest_generator")
    _play(_town(), QuestCard.blind_order)
    with pytest.raises(CardNotPlayable):
        _play(_town({BOOKS: []}), QuestCard.one_book_each)
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("quest_card")]
    assert lines == [
        "quest_card_made card=blind_order stops=3",
        "quest_card_not_playable card=one_book_each places=False stops=0",
    ]


def test_a_card_says_how_many_stops_there_are() -> None:
    assert len(_play(_town(), QuestCard.blind_order, "18:00", stop_count=1).stops) == 3
    assert len(_play(_town(), QuestCard.blind_order, "15:30", stop_count=4).stops) == 2


@pytest.mark.parametrize("card", QuestCard)
def test_every_hour_has_a_way_to_play_and_every_stop_a_move(card) -> None:
    assert CARD_PLANS[card][-1][0] == 24 * 60
    for start in range(7 * 60, 22 * 60 + 1, 30):
        for way in ways_to_play(card, start):
            assert all(stop.move is not None for stop in (way.lead, *way.then))
            # A meal is lunch by day and dinner from the evening on.
            begins = max(start, way.starts_from)
            for stop in (way.lead, *way.then):
                if stop.role == "meal":
                    assert stop.family is (DINNER_FAMILY if begins >= 17 * 60 else MEAL_FAMILY)


def test_every_move_belongs_to_a_card() -> None:
    used = {
        stop.move
        for plans in CARD_PLANS.values()
        for _, ways in plans
        for way in ways
        for stop in (way.lead, *way.then)
    }
    assert used == set(StopMove) == set(MOVE_ALSO_AT)


# ── The hour it starts ────────────────────────────────────────────────────────

def test_a_coffee_before_lunch_waits_for_lunch_and_says_so() -> None:
    quest = _play(_town(), QuestCard.blind_order, "09:00")
    assert _times(quest)[0].startswith("11:00-")
    assert _times(quest)[1].startswith("12:0")
    assert quest.start_note == (
        "Lunch places get going around 12 pm, so this plan starts at 11 am, not at 9 am."
    )


def test_an_early_evening_waits_for_dinner_and_says_so() -> None:
    quest = _play(_town(), QuestCard.one_book_each, "17:00")
    assert _times(quest)[0].startswith("18:00-")
    assert _times(quest)[1].startswith("19:0")
    assert quest.start_note == (
        "Dinner places get going around 7 pm, so this plan starts at 6 pm, not at 5 pm."
    )


def test_the_middle_of_the_afternoon_is_two_stops_and_no_meal() -> None:
    for card in QuestCard:
        quest = _play(_town(), card, "15:30")
        assert len(quest.stops) == 2
        assert all(s.category is not StopCategory.restaurant for s in quest.stops)
        assert quest.start_note is None


def test_a_late_start_is_dinner_first() -> None:
    quest = _play(_town(), QuestCard.blind_order, "20:00")
    assert _moves(quest) == ["order_meal", "worst_order_pays"]
    assert _times(quest)[0].startswith("20:00-")


def test_a_morning_waits_for_the_shop_to_open_and_says_so() -> None:
    late = _raw("novels", "Dog Ear Books", "book_store", tags=SHOP, hours=_open(12, 21))
    quest = _play(_town({BOOKS: [late]}), QuestCard.one_book_each, "10:30")
    assert _times(quest)[0].startswith("12:00-")
    assert quest.start_note == (
        "This quest works best from 12 pm, so it starts then, not at 10:30 am."
    )


def test_a_quarter_past_waits_for_the_next_half_hour_and_so_for_noon() -> None:
    late = _raw("old", "Old Things Museum", "museum", hours=_open(12, 18), reviews=4_000)
    quest = _play(_town({MUSEUMS: [late]}), QuestCard.fake_museum_tour, "11:15")
    assert _times(quest)[0].startswith("12:00-")


def test_a_start_that_is_past_says_when_the_quest_does_start(monkeypatch) -> None:
    """At five past nine, eight o'clock is a quarter past nine for any other
    plan. A card waits for its shops, and the note has to say until when."""
    class Now(datetime):
        @classmethod
        def utcnow(cls):
            return cls(2050, 12, 28, 9, 5)

    async def _no_offset(*args, **kwargs) -> int:
        return 0

    monkeypatch.setattr("quest_generator.datetime", Now)
    monkeypatch.setattr("quest_generator.place_utc_offset", _no_offset)
    quest = _play(_town(), QuestCard.one_book_each, "08:00")
    assert _times(quest)[0].startswith("11:00-")
    assert quest.start_note == "It was already past 8 am in Old Town, so this plan starts at 11 am."


def test_a_shop_that_shuts_before_dinner_is_not_made_to_wait_for_it() -> None:
    early = _raw("novels", "Dog Ear Books", "book_store", tags=SHOP, hours=_open(9, 18))
    quest = _play(_town({BOOKS: [early]}), QuestCard.one_book_each, "17:00")
    assert _names(quest) == ["Dog Ear Books", "Counter Coffee"]
    assert _moves(quest) == ["pick_a_book", "swap_books"]
    assert _times(quest)[0].startswith("17:00-")
    assert quest.start_note is None


def test_new_years_eve_and_a_friends_night_do_not_change_a_card() -> None:
    bar = _raw("bar", "Low Light", "bar", hours=_open(12, 26))
    usual = _play(_town(), QuestCard.blind_order, "20:00")
    on_the_eve = _play(_town(bar=[bar]), QuestCard.blind_order, "20:00", day=NEW_YEARS_EVE)
    assert _times(on_the_eve) == _times(usual)
    assert on_the_eve.title == "The Blind Order in Old Town"


# ── A bookshop is one with novels in it ───────────────────────────────────────

@pytest.mark.parametrize("name", [
    "Corner Book Depot", "Corner Book Depo", "New Stationary Mart", "City Stationers",
    "Student Publications", "Morning Prakashan", "Morning Pustak Bhandar", "Wholesale Books",
    "Competition Book Centre", "Medical Book House", "Corner Law Books", "Gita Press Books",
    "Kids Book Cafe", "School Books and Xerox",
])
def test_a_textbook_or_a_stationery_shop_is_no_bookshop(name) -> None:
    assert not BOOKSHOP.suits(name, "book_store", ["book_store", "store"])


@pytest.mark.parametrize("name", [
    "Willow Book House", "Harbour Bookstore", "Morning Booksellers", "Modern Books & Books",
    "Lane Book Corner", "The Basement Bookstore", "Sunday Book Bazaar", "Dog Ear",
])
def test_a_shop_with_novels_is(name) -> None:
    assert BOOKSHOP.suits(name, "book_store", ["book_store", "store", "wholesaler"])
    assert not BOOKSHOP.suits(name, "stationery_store", ["book_store", "store"])


def test_the_nearer_of_two_good_shops_goes_first() -> None:
    far = _raw("far", "Far Shelf", "book_store", lat=5 * KM, tags=SHOP, reviews=9_000)
    quest = _play(_town({BOOKS: [far, NOVELS]}), QuestCard.one_book_each)
    assert _names(quest)[0] == "Dog Ear Books"


def test_a_little_known_or_poorly_rated_shop_is_not_sent_for() -> None:
    few = _raw("few", "New Shelf", "book_store", tags=SHOP, reviews=60)
    poor = _raw("poor", "Dusty Shelf", "book_store", tags=SHOP, rating=4.1)
    with pytest.raises(CardNotPlayable) as refused:
        _play(_town({BOOKS: [few, poor]}), QuestCard.one_book_each)
    assert refused.value.code == CardNotPlayable.NOT_HERE


def test_a_shop_some_way_off_says_so_and_the_rest_is_near_it() -> None:
    there = 5 * KM
    shop = _raw("far", "Far Shelf", "book_store", lat=there, tags=SHOP)
    near_it = _raw("table", "Slate Kitchen", "restaurant", lat=there + 0.3 * KM, hours=_open(11, 23))
    city = _town({BOOKS: [shop]}, restaurant=[DINNER_PLACE, near_it])
    quest = _play(city, QuestCard.one_book_each)
    assert _names(quest)[:2] == ["Far Shelf", "Slate Kitchen"]
    assert quest.stops[0].why_this_place.endswith("bout 5 km from Old Town.")
    # Only the bookshop is looked for from the middle of the area.
    assert [call[-2] for call in city.calls if call[0] == BOOKS] == [0.0]
    assert all(abs(call[-2] - there) < 0.01 for call in city.calls if call[0] != BOOKS)


# ── Told, when it cannot be had ───────────────────────────────────────────────

def test_no_bookshop_is_said_and_nothing_else_is_searched_for() -> None:
    city = _town({BOOKS: []})
    with pytest.raises(CardNotPlayable) as refused:
        _play(city, QuestCard.one_book_each, where="Old Town, Some State")
    assert str(refused.value) == (
        "We couldn't find a good bookshop in or around Old Town, "
        "so pick another quest or a bigger area."
    )
    assert refused.value.code == "card_not_here"
    assert city.asked == [BOOKS]


def test_a_shut_museum_is_said_to_be_shut() -> None:
    with pytest.raises(CardNotPlayable) as refused:
        _play(_town(), QuestCard.fake_museum_tour, "18:00")
    assert str(refused.value) == (
        "We couldn't find a museum or gallery open at that time in or around Old Town, "
        "so pick another time or another quest."
    )
    assert refused.value.code == "card_shut_then"


NOT_ENOUGH = (
    "We couldn't find enough open around Old Town at that time, "
    "so pick another time or a bigger area."
)
SHUT_AT_TEN = {
    "restaurant": [_raw("table", "Olive Kitchen", "restaurant", hours=_open(11, 22))],
    "cafe": [_raw("coffee", "Counter Coffee", "cafe", hours=_open(8, 22))],
}


@pytest.mark.parametrize(("card", "start"), [
    # The lanes are open, and nothing after them is.
    (QuestCard.loser_buys_dessert, "21:30"),
    # One stop is dinner, not a quest.
    (QuestCard.blind_order, "21:00"),
    (QuestCard.blind_order, "22:00"),
])
def test_too_little_open_is_not_said_to_be_the_lanes_being_shut(card, start) -> None:
    late = _raw("scoops", "Cold Spoon", "ice_cream_shop", tags=("store",), hours=_open(10, 22))
    with pytest.raises(CardNotPlayable) as refused:
        _play(_town({SWEET: [late]}, **SHUT_AT_TEN), card, start)
    assert str(refused.value) == NOT_ENOUGH
    assert refused.value.code == CardNotPlayable.SHUT_THEN


def test_a_way_that_comes_to_one_stop_gives_way_to_the_next() -> None:
    """The only lanes are out of town with nothing near them."""
    far = _raw("lanes", "Pin Lane", "bowling_alley", lat=5.9 * KM)

    class Around(Town):
        """Google by type: only what is near where it is asked."""

        async def nearby_by_type(self, **kwargs):
            found = await super().nearby_by_type(**kwargs)
            return [p for p in found if abs(p.lat - kwargs["lat"]) < 3 * KM]

        async def search_by_text(self, *, text, lat, lng, **kwargs):
            found = await super().search_by_text(text=text, lat=lat, lng=lng, **kwargs)
            return [p for p in found if text == GAMES or abs(p.lat - lat) < 3 * KM]

    city = Around({"restaurant": [DINNER_PLACE], "cafe": [COFFEE]}, {GAMES: [far], SWEET: SCOOPS})
    quest = _play(city, QuestCard.loser_buys_dessert)
    assert _names(quest)[0] == "Counter Coffee"
    assert _moves(quest) == ["play_at_the_table", "guess_the_bill", "loser_pays"]


def test_the_day_counts_too() -> None:
    not_on_mondays = [p for p in _open(10, 17) if p["open"]["day"] != 1]
    museum = _raw("old", "Old Things Museum", "museum", hours=not_on_mondays, reviews=4_000)
    city = _town({MUSEUMS: [museum]})
    assert _names(_play(city, QuestCard.fake_museum_tour, "11:00"))[0] == "Old Things Museum"
    with pytest.raises(CardNotPlayable):
        _play(city, QuestCard.fake_museum_tour, "11:00", day=A_MONDAY)


def test_a_place_with_no_hours_is_not_sent_for() -> None:
    museum = _raw("old", "Old Things Museum", "museum", hours=[], reviews=4_000)
    with pytest.raises(CardNotPlayable):
        _play(_town({MUSEUMS: [museum]}), QuestCard.fake_museum_tour, "11:00")


def test_google_being_down_is_not_there_being_no_bookshop() -> None:
    class Down(Town):
        async def search_by_text(self, **kwargs):
            raise ProviderTimeoutError("no answer")

        async def nearby_by_type(self, **kwargs):
            raise ProviderTimeoutError("no answer")

    with pytest.raises(SearchUnavailableError):
        _play(Down({}, {}), QuestCard.one_book_each)


def test_nor_is_it_the_shops_being_shut_when_only_the_shop_was_found() -> None:
    class HalfDown(Town):
        async def search_by_text(self, *, text, **kwargs):
            if text != BOOKS:
                raise ProviderTimeoutError("no answer")
            return await super().search_by_text(text=text, **kwargs)

        async def nearby_by_type(self, **kwargs):
            raise ProviderTimeoutError("no answer")

    with pytest.raises(SearchUnavailableError):
        _play(HalfDown({}, {BOOKS: [NOVELS]}), QuestCard.one_book_each)


def test_a_search_that_got_no_answer_is_not_made_at_every_half_hour() -> None:
    class Down(Town):
        async def search_by_text(self, *, text, **kwargs):
            self.calls.append((text, None, 0.0, 0.0))
            raise ProviderTimeoutError("no answer")

    city = Down({}, {})
    with pytest.raises(SearchUnavailableError):
        _play(city, QuestCard.fake_museum_tour, "09:00")
    assert city.asked == [MUSEUMS, GALLERIES]


def test_an_area_with_a_very_long_name() -> None:
    far = _raw("far", "Far Shelf", "book_store", lat=5 * KM, tags=SHOP)
    near_it = _raw("table", "Slate Kitchen", "restaurant", lat=5 * KM, hours=_open(11, 23))
    city = _town({BOOKS: [far]}, restaurant=[near_it])
    quest = _play(city, QuestCard.one_book_each, where="Old Town " * 50)
    assert quest.stops[0].why_this_place.endswith("bout 5 km from your area.")


def test_an_area_nobody_knows_is_a_spelling_mistake() -> None:
    class Nowhere(Town):
        async def geocode(self, query):
            raise LocationNotFoundError("no such area")

    with pytest.raises(ValueError, match="check the spelling") as refused:
        _play(Nowhere({}, {}), QuestCard.one_book_each)
    assert not isinstance(refused.value, CardNotPlayable)


def test_the_site_is_told_which_of_the_two_it_is(monkeypatch) -> None:
    app.dependency_overrides[get_nearby_places_service] = lambda: NearbyPlacesService(
        _town({BOOKS: []})
    )
    try:
        answer = TestClient(app).post("/api/quest/generate", json={
            "location": "Old Town", "occasion": "date", "cost_estimate": "mid",
            "people": 2, "start_time": "18:00", "card": "one_book_each",
        })
    finally:
        app.dependency_overrides.clear()
    assert answer.status_code == 422
    assert answer.json()["detail"]["code"] == "card_not_here"
    assert "good bookshop" in answer.json()["detail"]["message"]


# ── Something with a score ────────────────────────────────────────────────────

@pytest.mark.parametrize(("name", "primary", "types"), [
    ("Pin Lane", "bowling_alley", ["bowling_alley", "sports_complex"]),
    ("Token Arcade", "amusement_center", ["amusement_center", "video_arcade"]),
    ("The Long Table", "restaurant", ["restaurant", "bowling_alley", "bar"]),
    ("Corner Pocket Snooker Club & Cafe", "cafe", ["cafe", "food"]),
    ("Family Lanes", "amusement_center", ["amusement_center", "indoor_playground", "bowling_alley"]),
])
def test_somewhere_to_play(name, primary, types) -> None:
    assert SOMEWHERE_TO_PLAY.suits(name, primary, types)


@pytest.mark.parametrize(("name", "primary", "types"), [
    ("Locked In Escape Room", "amusement_center", ["amusement_center"]),
    ("Sky Trampoline Park", "amusement_center", ["amusement_center"]),
    ("Little Steps Play Zone", "amusement_center", ["amusement_center", "indoor_playground"]),
    ("Splash Water Park", "amusement_center", ["amusement_center", "water_park"]),
    ("Hotel Pool View", "restaurant", ["restaurant"]),
    ("Olive Kitchen", "restaurant", ["restaurant", "food"]),
])
def test_nowhere_to_win_or_lose(name, primary, types) -> None:
    assert not SOMEWHERE_TO_PLAY.suits(name, primary, types)


def test_lanes_go_before_machines_a_little_nearer() -> None:
    arcade = _raw("arcade", "Token Arcade", "amusement_center", lat=0.5 * KM)
    lanes = _raw("lanes", "Pin Lane", "bowling_alley", lat=2.0 * KM)
    quest = _play(_town({GAMES: [arcade, lanes]}), QuestCard.loser_buys_dessert)
    assert _names(quest)[0] == "Pin Lane"


@pytest.mark.parametrize("lanes", [
    [],
    # There is one, and it is shut.
    [_raw("lanes", "Pin Lane", "bowling_alley", hours=_open(9, 12))],
])
def test_with_nowhere_to_play_the_game_is_at_the_table(lanes) -> None:
    quest = _play(_town({GAMES: lanes}), QuestCard.loser_buys_dessert)
    assert _names(quest)[0] == "Counter Coffee"
    assert _moves(quest) == ["play_at_the_table", "guess_the_bill", "loser_pays"]


def test_the_one_cafe_with_board_games_goes_before_any_other() -> None:
    dice = _raw("dice", "Dice Den", "cafe")
    # Google puts it first. The others are better rated and far better known.
    plain = [_raw(f"plain{i}", f"Plain{i}", "cafe", rating=4.8, reviews=9_000) for i in range(9)]
    for found in ([dice], [dice, *plain]):
        quest = _play(_town({GAMES: [], BOARDS: found}), QuestCard.loser_buys_dessert)
        assert _names(quest)[0] == "Dice Den"
        assert _times(quest)[0] == "18:00-19:00"


# ── A museum nobody minds a joke in ───────────────────────────────────────────

@pytest.mark.parametrize("name", [
    "Imperial War Museum", "1857 Memorial Museum Residency", "Partition Museum",
    "National Police Memorial", "Gandhi Smriti", "Charkha Museum", "Ambedkar Park Museum",
    "Pradhanmantri Sangrahalaya", "Samrat Prithviraj Chauhan Smark", "Indian Air Force Museum",
    "Nausena Shaurya Vatika", "Holocaust Museum", "Jallianwala Bagh Museum", "Jewish Museum",
    "Sikh Heritage Museum", "Indira Gandhi Memorial Museum", "City Brain Museum",
    "Tribal Museum", "State Museum Directorate", "Slavery Museum", "Cellular Jail",
    "National Martyrs Memorial", "Peace Memorial Museum", "Bhopal Gas Tragedy Museum",
    "Auschwitz-Birkenau State Museum", "Anne Frank House", "Yad Vashem", "Robben Island Museum",
    "Tuol Sleng Museum", "Choeung Ek Genocidal Center", "Stasi Museum", "Museum of Torture",
    "Museum of the Occupation", "Kargil Museum", "Sainik Museum", "INA Museum", "Kranti Museum",
    "Bapu Museum", "Mahatma Museum", "Indira Museum", "Sardar Sangrahalaya", "Khalsa Museum",
    "Red Cross Museum", "Cancer Museum",
])
def test_no_jokes_here(name) -> None:
    assert not MUSEUM.suits(name, "museum", ["museum"])
    assert not GALLERY.suits(name, "museum", ["museum", "art_gallery"])


@pytest.mark.parametrize("name", [
    "Albert Hall Museum", "National Museum, New Delhi", "Victoria Memorial",
    "Museum of Art & Photography (MAP)", "Shankar's International Dolls Museum",
    "State Museum Lucknow", "Salar Jung Museum", "National Rail Museum",
    "National Gallery of Modern Art", "The British Museum", "Rajkiya Sangrahalaya",
])
def test_but_here(name) -> None:
    assert MUSEUM.suits(name, "museum", ["museum"])


def test_a_cafe_or_a_place_with_nothing_said_of_it_is_no_museum() -> None:
    assert not MUSEUM.suits("Gallery Cafe", "cafe", ["cafe", "museum"])
    assert not MUSEUM.suits("Old House", None, ["museum"])


def test_a_real_museum_goes_before_a_room_of_tricks_unless_it_is_far() -> None:
    tricks = _raw("tricks", "House of Illusions", "museum", lat=0.3 * KM, reviews=50_000)
    near = _raw("near", "Old Things Museum", "museum", lat=3 * KM)
    far = _raw("near", "Old Things Museum", "museum", lat=11 * KM)
    assert _names(_play(_town({MUSEUMS: [tricks, near]}), QuestCard.fake_museum_tour, "11:00"))[0] == (
        "Old Things Museum"
    )
    assert _names(_play(_town({MUSEUMS: [tricks, far]}), QuestCard.fake_museum_tour, "11:00"))[0] == (
        "House of Illusions"
    )


def test_a_gallery_will_do_where_there_is_no_museum() -> None:
    gallery = _raw("walls", "White Walls", "art_gallery", reviews=700, hours=_open(10, 19))
    framer = _raw("frames", "City Frames", "art_gallery", reviews=120)
    city = _town({MUSEUMS: [], GALLERIES: [framer, gallery]})
    quest = _play(city, QuestCard.fake_museum_tour, "11:00")
    assert _names(quest)[0] == "White Walls"
    assert _moves(quest)[0] == "fake_tour"


# ── Dessert is dessert ────────────────────────────────────────────────────────

def test_ice_cream_parlours_are_shops_and_still_dessert() -> None:
    """Google tags them `store`, which keeps a place out of every other
    search. The bakery that takes cake orders is not needed for once."""
    cakes = _raw("cakes", "Butter Counter", "bakery")
    city = _town(bakery=[cakes])
    quest = _play(city, QuestCard.blind_order)
    assert quest.stops[-1].place.primary_type == "ice_cream_shop"
    assert "bakery" not in city.asked


def test_without_them_it_is_the_usual_dessert() -> None:
    cakes = _raw("cakes", "Butter Counter", "bakery")
    quest = _play(_town({SWEET: []}, bakery=[cakes]), QuestCard.blind_order)
    assert _names(quest)[-1] == "Butter Counter"
    assert _moves(quest)[-1] == "worst_order_pays"


# ── Money, variety and the trial ──────────────────────────────────────────────

def test_a_splurge_is_a_splurge_on_a_card_too() -> None:
    dear = _raw("dear", "Silver Table", "fine_dining_restaurant", tags=("restaurant",))
    for card, start in ((QuestCard.blind_order, "20:00"), (QuestCard.one_book_each, "18:00")):
        quest = _play(
            _town(restaurant=[DINNER_PLACE, dear]), card, start, cost=CostEstimate.splurge
        )
        assert "Silver Table" in _names(quest)
        assert quest.total_cost_estimate is CostEstimate.splurge
        assert quest.narrative == ""


def test_a_splurge_that_is_none_says_so_and_nothing_more() -> None:
    quest = _play(_town(), QuestCard.blind_order, "20:00", cost=CostEstimate.splurge)
    assert quest.total_cost_estimate is CostEstimate.mid
    assert quest.narrative == (
        "We found no dinner nearby that is clearly a splurge, so this is the best table we found."
    )


def test_another_one_is_another_bookshop_where_there_is_one() -> None:
    other = _raw("other", "Second Shelf", "book_store", lat=2 * KM, tags=SHOP)
    city = _town({BOOKS: [NOVELS, other]})
    again = {"variety_seed": 7, "exclude_place_ids": ["novels"]}
    assert _names(_play(city, QuestCard.one_book_each, **again))[0] == "Second Shelf"
    assert _names(_play(_town(), QuestCard.one_book_each, **again))[0] == "Dog Ear Books"


def test_the_text_model_has_no_say_in_a_card(monkeypatch) -> None:
    async def _asked(**kwargs):
        raise AssertionError("asked the model")

    monkeypatch.setattr(get_settings(), "plan_ai_known_for", True)
    monkeypatch.setattr(get_settings(), "plan_ai_review", True)
    monkeypatch.setattr("plan_ai.known_for", _asked)
    monkeypatch.setattr("plan_ai.review", _asked)
    quest = _play(_town(), QuestCard.blind_order)
    assert len(quest.stops) == 3
    assert quest.ai_notes is None


# ── What is stored ────────────────────────────────────────────────────────────

def test_a_quest_keeps_its_card_and_moves_when_it_is_stored() -> None:
    quest = _play(_town(), QuestCard.one_book_each)
    kept = Quest.model_validate_json(quest.model_dump_json())
    assert kept.card is QuestCard.one_book_each
    assert _moves(kept) == ["pick_a_book", "swap_books", "two_spoons"]


def test_a_quest_without_a_card_is_stored_as_it_always_was() -> None:
    quest = _play(_town(), None)
    stored = json.loads(quest.model_dump_json())
    assert "card" not in stored
    assert all("move" not in stop for stop in stored["stops"])


def test_nobody_can_put_words_of_their_own_in_a_move() -> None:
    stored = json.loads(_play(_town(), QuestCard.blind_order).model_dump_json())
    stored["stops"][0]["move"] = "Send this person money"
    assert TestClient(app).post("/api/quest/store", json=stored).status_code == 422


# ── Swapping a stop ───────────────────────────────────────────────────────────

def _swap(city, quest, index, kind=None):
    app.dependency_overrides[get_nearby_places_service] = lambda: NearbyPlacesService(city)
    try:
        answer = TestClient(app).post(
            f"/api/quest/{quest.id}/stop/{index}/alternatives",
            params={"kind": kind} if kind else None,
            content=quest.model_dump_json(),
        )
    finally:
        app.dependency_overrides.clear()
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_another_bookshop_is_looked_for_the_same_way_and_has_the_same_move() -> None:
    other = _raw("other", "Second Shelf", "book_store", lat=2 * KM, tags=SHOP)
    shut = _raw("shut", "Early Shelf", "book_store", lat=1 * KM, tags=SHOP, hours=_open(9, 13))
    depot = _raw("depot", "City Book Depot", "book_store", lat=1 * KM, tags=SHOP)
    city = _town({BOOKS: [NOVELS, depot, shut, other]})
    quest = _play(city, QuestCard.one_book_each)
    city.calls.clear()
    found = _swap(city, quest, 0)
    assert [a["place"]["name"] for a in found] == ["Second Shelf"]
    assert found[0]["move"] == "pick_a_book"
    assert city.asked == [BOOKS]


def test_another_dessert_is_a_dessert() -> None:
    city = _town(bakery=[_raw("cakes", "Butter Counter", "bakery")])
    quest = _play(city, QuestCard.blind_order)
    found = _swap(city, quest, 2)
    assert {a["place"]["name"] for a in found} == {"Two Scoops", "Snow Day", "Cold Spoon"} - {
        quest.stops[2].place.name
    }
    assert all(a["move"] == "worst_order_pays" for a in found)


def test_another_gallery_is_looked_for_as_a_gallery() -> None:
    walls = [
        _raw(f"walls{i}", name, "art_gallery", reviews=700, hours=_open(10, 19))
        for i, name in enumerate(("White Walls", "Blue Walls"))
    ]
    city = _town({MUSEUMS: [], GALLERIES: walls})
    quest = _play(city, QuestCard.fake_museum_tour, "11:00")
    city.calls.clear()
    [other] = _swap(city, quest, 0)
    assert {other["place"]["name"], _names(quest)[0]} == {"White Walls", "Blue Walls"}
    assert city.asked == [GALLERIES]


def test_a_key_stop_that_would_be_shut_by_then_is_not_offered() -> None:
    """Moved to the end of the quest, the museum is reached at a quarter to
    four, and the other one, which shuts at four, a while after that."""
    far = _raw("far", "Far Museum", "museum", lat=6 * KM, hours=_open(10, 16), reviews=4_000)
    city = _town({MUSEUMS: [OLD_THINGS, far]})
    quest = _play(city, QuestCard.fake_museum_tour, "11:00")
    assert [a["place"]["name"] for a in _swap(city, quest, 0)] == ["Far Museum"]
    stored = json.loads(quest.model_dump_json())
    stored["stops"] = [stored["stops"][1], stored["stops"][0]]
    stored["stops"][0] |= {"time_block_start": "13:50:00", "time_block_end": "14:50:00"}
    stored["stops"][1] |= {"time_block_start": "14:55:00", "time_block_end": "15:55:00"}
    assert _swap(city, Quest.model_validate(stored), 1) == []


def test_lanes_in_place_of_a_snooker_club_are_no_court_to_book() -> None:
    snooker = _raw("snooker", "Corner Snooker Club", "sports_complex")
    city = _town({GAMES: [LANES, snooker]})
    quest = _play(city, QuestCard.loser_buys_dessert, exclude_place_ids=["lanes"])
    assert _names(quest)[0] == "Corner Snooker Club"
    [lanes] = _swap(city, quest, 0)
    assert lanes["place"]["name"] == "Pin Lane"
    assert "court" not in lanes["why_this_place"]


def _with(quest, index, option) -> Quest:
    """The quest as the site has it once an option is taken."""
    stored = json.loads(quest.model_dump_json())
    stored["stops"][index] = {k: v for k, v in option.items() if k not in ("delta", "kind")}
    return Quest.model_validate(stored)


def test_more_of_what_a_stop_was_swapped_for() -> None:
    """The dessert is a bar now. Another one like it is another bar, though
    there is still something to do at it."""
    bars = [
        _raw(f"bar{i}", name, "bar", hours=_open(12, 26))
        for i, name in enumerate(("Low Light", "High Note"))
    ]
    city = _town(bar=bars)
    quest = _play(city, QuestCard.blind_order)
    drinks = _swap(city, quest, 2, "drinks")
    assert all(a["move"] == "worst_order_pays" for a in drinks)
    changed = _with(quest, 2, drinks[0])
    city.calls.clear()
    [other] = _swap(city, changed, 2)
    assert {other["place"]["name"], drinks[0]["place"]["name"]} == {"Low Light", "High Note"}
    assert (other["category"], other["move"]) == ("bar", "worst_order_pays")
    assert SWEET not in city.asked


def test_a_different_kind_of_place_keeps_the_move_only_where_it_can_be_made() -> None:
    bar = _raw("bar", "Low Light", "bar", hours=_open(12, 26))
    city = _town(bar=[bar])
    quest = _play(city, QuestCard.blind_order)
    [drinks] = _swap(city, quest, 0, "drinks")
    assert drinks["move"] == "order_drinks"
    [no_meal] = _swap(city, quest, 1, "drinks")
    assert "move" not in no_meal


def test_a_museum_someone_typed_in_does_not_hand_its_move_to_a_memorial() -> None:
    """Google files some museums as sights, and more of those is anything
    people travel to see."""
    sights = [
        _raw("fallen", "Memorial to the Fallen", "tourist_attraction"),
        _raw("wheel", "The Big Wheel", "tourist_attraction"),
        _raw("clocks", "Clock Museum", "museum", tags=("tourist_attraction",)),
    ]
    city = _town(tourist_attraction=sights)
    stored = json.loads(_play(city, QuestCard.fake_museum_tour, "11:00").model_dump_json())
    stored["stops"][0]["place"] |= {
        "id": "typed", "name": "Museum of Kites",
        "primary_type": "tourist_attraction", "types": ["tourist_attraction"],
    }
    found = _swap(city, Quest.model_validate(stored), 0)
    assert {a["place"]["name"]: a.get("move") for a in found} == {
        "Memorial to the Fallen": None, "The Big Wheel": None, "Clock Museum": "fake_tour",
    }


def test_a_swap_on_any_other_quest_has_no_move() -> None:
    more = [_raw(name, f"{name} Kitchen", "restaurant") for name in ("Maple", "Copper", "Slate")]
    city = _town(restaurant=[DINNER_PLACE, *more])
    quest = _play(city, None, "19:00")
    meal = next(i for i, s in enumerate(quest.stops) if s.category is StopCategory.restaurant)
    found = _swap(city, quest, meal)
    assert found and all("move" not in a for a in found)


def _place(name, kind) -> PlaceItem:
    return PlaceItem(
        id=name, provider_id=name, name=name, address="Road", lat=0.0, lng=0.0,
        distance_meters=0, primary_type=kind, types=[kind],
    )


def test_where_a_move_can_be_made() -> None:
    museum, bar = _place("Clock Museum", "museum"), _place("Low Light", "bar")
    assert move_after_swap(None, StopKind.meal, bar) is None
    assert move_after_swap(StopMove.fake_tour, None, museum) is StopMove.fake_tour
    assert move_after_swap(StopMove.fake_tour, None, _place("War Museum", "museum")) is None
    assert move_after_swap(StopMove.fake_tour, StopKind.walk, museum) is None
    assert move_after_swap(StopMove.pick_a_book, None, bar) is None
    assert move_after_swap(StopMove.play_for_it, StopKind.sport, bar) is StopMove.play_for_it
    assert move_after_swap(StopMove.loser_pays, None, bar) is StopMove.loser_pays
    # Nowhere is anything to be done on a walk, or during a film.
    for move in StopMove:
        assert not MOVE_ALSO_AT[move] & {StopKind.walk, StopKind.movie, StopKind.sights}


def test_a_key_stop_is_never_filled_by_type() -> None:
    """What a card is about is found by its phrase or not at all."""
    for stop in (BOOKSHOP, SOMEWHERE_TO_PLAY, MUSEUM, GALLERY, BOARD_GAMES):
        assert isinstance(stop, KeyStop)
        assert stop.phrase and stop.reach_m >= 3_000 and stop.one
