import asyncio
import random
from datetime import time

from models import CostEstimate, DayPart, Occasion, PlaceItem, QuestGenerationRequest
from quest_generator import (
    _hours_reject_rule,
    _mood_reject_rule,
    _pick,
    _score_breakdown,
    _variety_shuffle,
    _why,
    assemble_quest,
)
from services.nearby_places_service import NearbyPlacesService
from services.places_provider import PlaceHours, RawPlace, ResolvedLocation


def _place(
    provider_id: str,
    name: str,
    *,
    rating: float = 4.5,
    reviews: int = 400,
    price_level: int | None = None,
    range_start: int | None = None,
    range_end: int | None = None,
    lat: float = 0.0,
    lng: float = 0.0,
    types: list[str] | None = None,
) -> PlaceItem:
    return PlaceItem(
        name=name,
        address="Test Road",
        lat=lat,
        lng=lng,
        distance_meters=0,
        rating=rating,
        user_ratings_total=reviews,
        price_level=price_level,
        price_range_start_inr=range_start,
        price_range_end_inr=range_end,
        types=types or ["restaurant"],
        provider_id=provider_id,
    )


def test_budget_changes_pick_when_price_levels_differ() -> None:
    cheap_fit = _place(
        "cheap",
        "Budget Hero",
        rating=4.4,
        reviews=500,
        price_level=1,
    )
    splurge_fit = _place(
        "splurge",
        "Premium Room",
        rating=4.9,
        reviews=1000,
        price_level=3,
    )
    candidates = [cheap_fit, splurge_fit]

    cheap_pick = _pick(candidates, CostEstimate.cheap, None, None, set())
    splurge_pick = _pick(candidates, CostEstimate.splurge, None, None, set())

    assert cheap_pick == cheap_fit
    assert splurge_pick == splurge_fit


def test_unknown_price_has_lower_confidence_than_known_price() -> None:
    known = _place("known", "Known Mid", price_level=2)
    unknown = _place("unknown", "Unknown Price", price_level=None)

    known_score = _score_breakdown(known, CostEstimate.mid, None, None)
    unknown_score = _score_breakdown(unknown, CostEstimate.mid, None, None)

    assert known_score.price_source == "google_price_level"
    assert unknown_score.price_source == "unknown"
    assert known_score.confidence > unknown_score.confidence
    assert known_score.total > unknown_score.total


def test_price_mismatch_can_outweigh_nearby_high_rating_for_cheap_budget() -> None:
    nearby_expensive = _place(
        "nearby_expensive",
        "Nearby Premium",
        rating=5.0,
        reviews=1200,
        price_level=4,
        lat=0.0,
        lng=0.001,
    )
    farther_cheap = _place(
        "farther_cheap",
        "Farther Budget",
        rating=4.3,
        reviews=250,
        price_level=1,
        lat=0.0,
        lng=0.012,
    )

    picked = _pick(
        [nearby_expensive, farther_cheap],
        CostEstimate.cheap,
        0.0,
        0.0,
        set(),
    )

    assert picked == farther_cheap


def test_budget_changes_pick_with_only_inr_price_ranges() -> None:
    """Places API (New) often has priceRange but no priceLevel — budget must still bite."""
    cheap_eats = _place("cheap_eats", "Everyday Tiffin Room", rating=4.4, reviews=500,
                        range_start=150, range_end=300)
    pricey_room = _place("pricey_room", "Tasting Menu Room", rating=4.8, reviews=900,
                         range_start=1500, range_end=2500)
    candidates = [cheap_eats, pricey_room]

    assert _pick(candidates, CostEstimate.cheap, None, None, set()) == cheap_eats
    assert _pick(candidates, CostEstimate.splurge, None, None, set()) == pricey_room


def test_budget_changes_pick_with_only_name_heuristics() -> None:
    """With zero Google price data, the dhaba/lounge name signal still separates tiers."""
    dhaba = _place("dhaba", "National Highway Dhaba", rating=4.4, reviews=500)
    lounge = _place("lounge", "Altitude Lounge", rating=4.6, reviews=700)
    candidates = [dhaba, lounge]

    assert _pick(candidates, CostEstimate.cheap, None, None, set()) == dhaba
    assert _pick(candidates, CostEstimate.splurge, None, None, set()) == lounge


def test_heuristic_price_has_lower_confidence_than_google_data() -> None:
    google_priced = _place("google", "Known Mid", price_level=2)
    heuristic = _place("heuristic", "Midtown Pub", types=["pub", "bar"])

    google_score = _score_breakdown(google_priced, CostEstimate.mid, None, None)
    heuristic_score = _score_breakdown(heuristic, CostEstimate.mid, None, None)

    assert google_score.price_source == "google_price_level"
    assert heuristic_score.price_source == "heuristic"
    assert google_score.confidence > heuristic_score.confidence


def test_variety_shuffle_is_seeded_and_respects_quality_gaps() -> None:
    near_ties = [
        _place(f"tie_{i}", f"Tied Cafe {i}", rating=4.5, reviews=400)
        for i in range(4)
    ]
    clearly_worse = _place("worse", "Weak Cafe", rating=3.6, reviews=45)
    ranked = near_ties + [clearly_worse]

    shuffled_a = _variety_shuffle(list(ranked), CostEstimate.mid, None, None, random.Random(7))
    shuffled_b = _variety_shuffle(list(ranked), CostEstimate.mid, None, None, random.Random(7))
    shuffled_c = _variety_shuffle(list(ranked), CostEstimate.mid, None, None, random.Random(8))

    # Deterministic for a given seed; a different seed may reorder the ties.
    assert shuffled_a == shuffled_b
    # The clearly-worse candidate can never be promoted into the tie group.
    assert shuffled_a[-1] == clearly_worse
    assert shuffled_c[-1] == clearly_worse
    # Only the near-tied head is permuted.
    assert set(p.provider_id for p in shuffled_a[:4]) == {f"tie_{i}" for i in range(4)}


def test_why_does_not_prefix_first_word_of_place_name() -> None:
    place = _place(
        "escape_room",
        "Lock N Escape - Mystery Escape Room Games Hyderabad",
        rating=4.8,
        reviews=1200,
    )

    why = _why(place, CostEstimate.mid, 400)

    assert why == "Just a short walk away."
    assert not why.startswith("Lock —")


def test_why_says_nothing_when_there_is_nothing_to_add() -> None:
    # The rating is already on the page, right above this line.
    for rating in (4.0, 4.8, None):
        place = _place("plain", "Karachi Bakery", rating=rating, reviews=120)

        assert _why(place, CostEstimate.mid, None) == ""


def test_why_names_a_big_place_only_when_its_rating_does_not_speak_for_it() -> None:
    known = _place("known", "Shah Ghouse", rating=4.1, reviews=50_000)
    loved = _place("loved", "Shah Ghouse", rating=4.5, reviews=50_000)

    assert _why(known, CostEstimate.mid, None) == "One of the best-known places around here."
    assert _why(loved, CostEstimate.mid, None) == ""


def test_hours_reject_rule_requires_slot_to_fit_inside_opening_window() -> None:
    open_place = _place("open", "Open Cafe").model_copy(update={
        "opens_today": "18:00",
        "closes_today": "23:00",
    })
    closed_place = _place("closed", "Closed Cafe").model_copy(update={
        "opens_today": "09:00",
        "closes_today": "13:00",
    })
    unknown_place = _place("unknown", "Unknown Hours Cafe")

    assert _hours_reject_rule(open_place, time(19, 0), time(20, 0)) is None
    assert _hours_reject_rule(closed_place, time(19, 0), time(20, 0)) == "hours_closed"
    assert _hours_reject_rule(unknown_place, time(19, 0), time(20, 0)) == "hours_unknown"


def test_mood_reject_rule_blocks_evening_worship_and_date_escape_rooms() -> None:
    temple = _place(
        "temple",
        "Peace Temple",
        types=["tourist_attraction", "place_of_worship"],
    )
    escape_room = _place(
        "escape",
        "Lock N Escape - Mystery Escape Room Games Hyderabad",
        types=["tourist_attraction"],
    )

    assert _mood_reject_rule(temple, Occasion.date, time(20, 0)) == "mood_type"
    assert _mood_reject_rule(temple, Occasion.friends, time(20, 0)) == "mood_type"
    assert _mood_reject_rule(escape_room, Occasion.date, time(20, 0)) == "mood_name"
    assert _mood_reject_rule(escape_room, Occasion.friends, time(20, 0)) is None


class QuestViabilityProvider:
    def __init__(self) -> None:
        self.hours_requested: list[str] = []

    async def geocode(self, query: str) -> ResolvedLocation:
        return ResolvedLocation(name=query, lat=0.0, lng=0.0)

    async def nearby_by_type(
        self,
        *,
        lat: float,
        lng: float,
        radius_meters: int,
        place_type: str,
        target_count: int | None = None,
    ) -> list[RawPlace]:
        by_type = {
            "restaurant": [
                RawPlace(
                    "closed_rest", "Closed Fancy Room", "Road", 0.001, 0.0, 5.0, ["restaurant"], 1200,
                    price_range_start_inr=400, price_range_end_inr=800,
                ),
                RawPlace(
                    "open_rest", "Open Date Bistro", "Road", 0.002, 0.0, 4.5, ["restaurant"], 600,
                    price_range_start_inr=400, price_range_end_inr=800,
                ),
            ],
            "bakery": [
                RawPlace(
                    "bakery", "Late Bakery", "Road", 0.003, 0.0, 4.4, ["bakery"], 600,
                    price_range_start_inr=100, price_range_end_inr=200,
                ),
            ],
            "tourist_attraction": [
                RawPlace("worship", "ISKCON Temple", "Road", 0.004, 0.0, 4.9, ["tourist_attraction", "place_of_worship"], 2000),
                RawPlace("escape", "Lock N Escape - Mystery Escape Room Games Hyderabad", "Road", 0.005, 0.0, 4.8, ["tourist_attraction"], 1400),
            ],
            "park": [
                RawPlace("park", "Open Garden", "Road", 0.006, 0.0, 4.4, ["park"], 700),
            ],
            "bar": [
                RawPlace("bar", "Late Bar", "Road", 0.007, 0.0, 4.4, ["bar"], 900),
            ],
        }
        return by_type.get(place_type, [])

    async def place_hours(
        self,
        *,
        provider_id: str,
        weekday: int,
    ) -> PlaceHours:
        self.hours_requested.append(provider_id)
        hours = {
            "closed_rest": PlaceHours("09:00", "13:00", False),
            "open_rest": PlaceHours("18:00", "23:00", False),
            "bakery": PlaceHours("08:00", "23:30", False),
            "worship": PlaceHours("04:30", "23:00", False),
            "escape": PlaceHours("10:00", "23:00", False),
            "park": PlaceHours("06:00", "22:30", False),
            "bar": PlaceHours("12:00", "01:00", False),
        }
        return hours[provider_id]


def test_assemble_quest_skips_closed_and_mood_wrong_candidates(monkeypatch) -> None:
    async def fake_narrative(**kwargs) -> str:
        return "A test date quest."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", fake_narrative)
    provider = QuestViabilityProvider()
    service = NearbyPlacesService(provider)
    req = QuestGenerationRequest(
        location="Govindpuram",
        occasion=Occasion.date,
        cost_estimate=CostEstimate.mid,
        people=2,
        duration_hours=3.0,
        stop_count=3,
    )

    quest = asyncio.run(assemble_quest(req, service))

    names = [stop.place.name for stop in quest.stops]
    # A date at 19:00 with no day part follows the night plan: dinner,
    # dessert, then a bar. No sight after dinner, so the temple and the escape
    # room are never even considered.
    assert names == ["Open Date Bistro", "Late Bakery", "Late Bar"]
    assert "closed_rest" in provider.hours_requested
    assert "worship" not in provider.hours_requested
    assert "escape" not in provider.hours_requested


class UnknownHoursProvider:
    """Restaurant: top-ranked has unknown hours, weaker one is verifiably open.
    Bakery: the only candidate has unknown hours. Park: verifiably open."""

    async def geocode(self, query: str) -> ResolvedLocation:
        return ResolvedLocation(name=query, lat=0.0, lng=0.0)

    async def nearby_by_type(
        self,
        *,
        lat: float,
        lng: float,
        radius_meters: int,
        place_type: str,
        target_count: int | None = None,
    ) -> list[RawPlace]:
        by_type = {
            "restaurant": [
                RawPlace("no_hours_rest", "Mystery Hours Bistro", "Road", 0.001, 0.0, 4.9, ["restaurant"], 2000),
                RawPlace("open_rest", "Verified Open Bistro", "Road", 0.002, 0.0, 4.4, ["restaurant"], 300),
            ],
            "bakery": [
                RawPlace("no_hours_bakery", "Mystery Hours Bakery", "Road", 0.003, 0.0, 4.5, ["bakery"], 400),
            ],
            "park": [
                RawPlace("park", "Open Garden", "Road", 0.004, 0.0, 4.4, ["park"], 700),
            ],
        }
        return by_type.get(place_type, [])

    async def place_hours(self, *, provider_id: str, weekday: int) -> PlaceHours:
        hours = {
            "open_rest": PlaceHours("18:00", "23:00", False),
            "park": PlaceHours("06:00", "23:30", False),
        }
        return hours.get(provider_id, PlaceHours(None, None, False))


def test_unknown_hours_place_is_last_resort_not_hard_reject(monkeypatch) -> None:
    async def fake_narrative(**kwargs) -> str:
        return "A test quest."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", fake_narrative)
    service = NearbyPlacesService(UnknownHoursProvider())
    req = QuestGenerationRequest(
        location="Govindpuram",
        occasion=Occasion.date,
        cost_estimate=CostEstimate.mid,
        people=2,
        duration_hours=3.0,
    )

    quest = asyncio.run(assemble_quest(req, service))

    names = [stop.place.name for stop in quest.stops]
    # A verifiably-open place beats a higher-ranked unknown-hours one...
    assert "Verified Open Bistro" in names
    assert "Mystery Hours Bistro" not in names
    # ...but when unknown hours is all there is, the stop is kept, not dropped.
    assert "Mystery Hours Bakery" in names


class DayPartProvider:
    """Family-occasion pools where the park closes at sunset but a funfair
    stays open late. The activity slot must respect the chosen day part."""

    async def geocode(self, query: str) -> ResolvedLocation:
        return ResolvedLocation(name=query, lat=0.0, lng=0.0)

    async def nearby_by_type(
        self,
        *,
        lat: float,
        lng: float,
        radius_meters: int,
        place_type: str,
        target_count: int | None = None,
    ) -> list[RawPlace]:
        by_type = {
            "restaurant": [RawPlace("rest", "Family Diner", "Road", 0.001, 0.0, 4.5, ["restaurant"], 600)],
            "park": [RawPlace("park", "Sunset Park", "Road", 0.002, 0.0, 4.6, ["park"], 900)],
            "amusement_park": [RawPlace("funfair", "Night Funfair", "Road", 0.003, 0.0, 4.4, ["amusement_park"], 500)],
            "museum": [RawPlace("museum", "Indoor Museum", "Road", 0.005, 0.0, 4.5, ["museum"], 800)],
            "bakery": [RawPlace("bakery", "Allday Bakery", "Road", 0.004, 0.0, 4.4, ["bakery"], 400)],
            "bowling_alley": [RawPlace("lanes", "Late Lanes", "Road", 0.006, 0.0, 4.5, ["bowling_alley"], 700)],
        }
        return by_type.get(place_type, [])

    async def place_hours(self, *, provider_id: str, weekday: int) -> PlaceHours:
        hours = {
            "rest": PlaceHours("08:00", "23:59", False),
            "park": PlaceHours("06:00", "19:00", False),
            "funfair": PlaceHours("10:00", "23:00", False),
            "museum": PlaceHours("09:00", "21:00", False),
            "bakery": PlaceHours("08:00", "23:59", False),
            "lanes": PlaceHours("11:00", "23:30", False),
        }
        return hours[provider_id]


def test_day_part_changes_start_time_and_filters_closed_places(monkeypatch) -> None:
    async def fake_narrative(**kwargs) -> str:
        return "A test quest."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", fake_narrative)

    def _quest(day_part: DayPart | None):
        service = NearbyPlacesService(DayPartProvider())
        return asyncio.run(assemble_quest(
            QuestGenerationRequest(
                location="Govindpuram",
                occasion=Occasion.family,
                cost_estimate=CostEstimate.mid,
                people=4,
                duration_hours=3.0,
                stop_count=3,
                day_part=day_part,
            ),
            service,
        ))

    afternoon = _quest(DayPart.afternoon)
    night = _quest(DayPart.night)

    afternoon_names = [s.place.name for s in afternoon.stops]
    night_names = [s.place.name for s in night.stops]

    # Afternoon: the park is open, but at 14:00 it is kept out of the midday
    # heat; the funfair takes the activity slot.
    assert "Sunset Park" not in afternoon_names
    assert "Night Funfair" in afternoon_names
    assert afternoon.stops[0].time_block_start == time(13, 0)

    # Night: a family night is indoors after dinner (bowling or a film), so
    # neither the park (shut at 19:00) nor the funfair is planned.
    assert "Sunset Park" not in night_names
    assert night_names == ["Family Diner", "Allday Bakery", "Late Lanes"]
    assert night.stops[0].time_block_start == time(20, 0)


class TwoCafesProvider:
    """Two viable cafes so exclusion tests can check both soft-skip and the
    never-empty-a-stop fallback."""

    async def geocode(self, query: str) -> ResolvedLocation:
        return ResolvedLocation(name=query, lat=0.0, lng=0.0)

    async def nearby_by_type(
        self,
        *,
        lat: float,
        lng: float,
        radius_meters: int,
        place_type: str,
        target_count: int | None = None,
    ) -> list[RawPlace]:
        if place_type != "cafe":
            return []
        return [
            RawPlace("regular", "Usual Anchor Cafe", "Road", 0.001, 0.0, 4.7, ["cafe"], 4000),
            RawPlace("fresh", "Fresh Find Cafe", "Road", 0.002, 0.0, 4.3, ["cafe"], 300),
        ]

    async def place_hours(self, *, provider_id: str, weekday: int) -> PlaceHours:
        return PlaceHours("08:00", "23:59", False)


def test_recently_seen_places_are_avoided_but_never_cost_a_stop(monkeypatch) -> None:
    async def fake_narrative(**kwargs) -> str:
        return "A test quest."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", fake_narrative)

    def _quest(exclude: list[str]):
        service = NearbyPlacesService(TwoCafesProvider())
        return asyncio.run(assemble_quest(
            QuestGenerationRequest(
                location="Govindpuram",
                occasion=Occasion.solo,
                cost_estimate=CostEstimate.mid,
                people=1,
                stop_count=1,
                exclude_place_ids=exclude,
            ),
            service,
        ))

    # Baseline: the strong anchor wins.
    assert _quest([]).stops[0].place.name == "Usual Anchor Cafe"
    # Seen recently: the fresh alternative wins instead.
    assert _quest(["regular"]).stops[0].place.name == "Fresh Find Cafe"
    # Everything seen: variety yields — the stop is still filled.
    assert _quest(["regular", "fresh"]).stops[0].place.name == "Usual Anchor Cafe"


def test_rain_gating_swaps_outdoor_stop_for_indoor(monkeypatch) -> None:
    """Rainy forecast: the family activity slot must skip the park type and
    fall through to the (indoor-ish) funfair. Unknown weather changes nothing."""
    async def fake_narrative(**kwargs) -> str:
        return "A test quest."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", fake_narrative)

    def _quest(rainy: bool | None):
        async def fake_rain(lat: float, lng: float, start_hour: int) -> bool | None:
            return rainy

        monkeypatch.setattr("quest_generator.rain_expected", fake_rain)
        service = NearbyPlacesService(DayPartProvider())
        return asyncio.run(assemble_quest(
            QuestGenerationRequest(
                location="Govindpuram",
                occasion=Occasion.family,
                cost_estimate=CostEstimate.mid,
                people=4,
                duration_hours=3.0,
                day_part=DayPart.afternoon,
                # Late afternoon: a park is fair game when it is dry (at 13:00
                # it would be kept out of the midday heat whatever the sky).
                start_time="16:30",
            ),
            service,
        ))

    rainy_quest = _quest(True)
    rainy_names = [s.place.name for s in rainy_quest.stops]
    assert "Sunset Park" not in rainy_names
    # The funfair (amusement_park) is outdoor too — the indoor museum wins.
    assert "Night Funfair" not in rainy_names
    assert "Indoor Museum" in rainy_names
    assert rainy_quest.weather_note is not None

    clear_quest = _quest(False)
    assert "Sunset Park" in [s.place.name for s in clear_quest.stops]
    assert clear_quest.weather_note is None

    unknown_quest = _quest(None)
    assert "Sunset Park" in [s.place.name for s in unknown_quest.stops]
    assert unknown_quest.weather_note is None


class PriceyPoolProvider:
    """Restaurant pool for cheap-budget tests: one known-expensive star and,
    optionally, a modest budget-fit spot. Everything is verifiably open."""

    def __init__(self, include_cheap: bool) -> None:
        self.include_cheap = include_cheap

    async def geocode(self, query: str) -> ResolvedLocation:
        return ResolvedLocation(name=query, lat=0.0, lng=0.0)

    async def nearby_by_type(
        self,
        *,
        lat: float,
        lng: float,
        radius_meters: int,
        place_type: str,
        target_count: int | None = None,
    ) -> list[RawPlace]:
        if place_type != "restaurant":
            return []
        pool = [
            RawPlace(
                "pricey", "Tasting Room", "Road", 0.001, 0.0, 4.9, ["restaurant"], 9000,
                price_level=3,
            ),
        ]
        if self.include_cheap:
            pool.append(
                RawPlace(
                    "budget", "Everyday Mess", "Road", 0.002, 0.0, 4.1, ["restaurant"], 150,
                    price_level=1,
                ),
            )
        return pool

    async def place_hours(self, *, provider_id: str, weekday: int) -> PlaceHours:
        return PlaceHours("08:00", "23:59", False)


def test_cheap_quest_rejects_known_expensive_when_cheaper_exists(monkeypatch) -> None:
    async def fake_narrative(**kwargs) -> str:
        return "A test quest."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", fake_narrative)
    service = NearbyPlacesService(PriceyPoolProvider(include_cheap=True))
    quest = asyncio.run(assemble_quest(
        QuestGenerationRequest(
            location="Govindpuram",
            occasion=Occasion.date,
            cost_estimate=CostEstimate.cheap,
            people=2,
            stop_count=1,
        ),
        service,
    ))

    assert [s.place.name for s in quest.stops] == ["Everyday Mess"]


def test_cheap_quest_keeps_expensive_place_as_last_resort(monkeypatch) -> None:
    """When the whole pool is pricey, the stop is filled, not dropped."""
    async def fake_narrative(**kwargs) -> str:
        return "A test quest."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", fake_narrative)
    service = NearbyPlacesService(PriceyPoolProvider(include_cheap=False))
    quest = asyncio.run(assemble_quest(
        QuestGenerationRequest(
            location="Govindpuram",
            occasion=Occasion.date,
            cost_estimate=CostEstimate.cheap,
            people=2,
            stop_count=1,
        ),
        service,
    ))

    assert [s.place.name for s in quest.stops] == ["Tasting Room"]


class StopCountProvider:
    """One good, always-open place per category the date template can ask for."""

    async def geocode(self, query: str) -> ResolvedLocation:
        return ResolvedLocation(name=query, lat=0.0, lng=0.0)

    async def nearby_by_type(
        self,
        *,
        lat: float,
        lng: float,
        radius_meters: int,
        place_type: str,
        target_count: int | None = None,
    ) -> list[RawPlace]:
        by_type = {
            "restaurant": [RawPlace("rest", "Dinner Spot", "Road", 0.001, 0.0, 4.5, ["restaurant"], 600)],
            "bakery": [RawPlace("bakery", "Dessert Spot", "Road", 0.002, 0.0, 4.4, ["bakery"], 400)],
            "cafe": [RawPlace("cafe", "Coffee Spot", "Road", 0.003, 0.0, 4.6, ["cafe"], 500)],
            "tourist_attraction": [RawPlace("sight", "City Sight", "Road", 0.004, 0.0, 4.5, ["tourist_attraction"], 900)],
            "bar": [RawPlace("bar", "Nightcap Spot", "Road", 0.005, 0.0, 4.4, ["bar"], 700)],
            "bowling_alley": [RawPlace("lanes", "Lanes Spot", "Road", 0.006, 0.0, 4.5, ["bowling_alley"], 700)],
        }
        return by_type.get(place_type, [])

    async def place_hours(self, *, provider_id: str, weekday: int) -> PlaceHours:
        return PlaceHours(None, None, True)


def test_stop_count_selector_trims_and_extends_template(monkeypatch) -> None:
    async def fake_narrative(**kwargs) -> str:
        return "A test quest."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", fake_narrative)

    def _quest(stop_count: int | None):
        service = NearbyPlacesService(StopCountProvider())
        return asyncio.run(assemble_quest(
            QuestGenerationRequest(
                location="Govindpuram",
                occasion=Occasion.date,
                cost_estimate=CostEstimate.mid,
                people=2,
                stop_count=stop_count,
            ),
            service,
        ))

    assert len(_quest(1).stops) == 1
    assert len(_quest(2).stops) == 2
    # No count asked for: the default is two stops.
    assert len(_quest(None).stops) == 2
    assert len(_quest(3).stops) == 3
    assert len(_quest(4).stops) == 4
    # 1 stop is the occasion's anchor; 2 keeps the core pair (dinner + dessert).
    assert [s.place.name for s in _quest(1).stops] == ["Dinner Spot"]
    assert [s.place.name for s in _quest(2).stops] == ["Dinner Spot", "Dessert Spot"]
    # Three stops end at a bar; the fourth is bowling before it, not a sight
    # that shut hours ago.
    assert [s.place.name for s in _quest(3).stops] == [
        "Dinner Spot", "Dessert Spot", "Nightcap Spot",
    ]
    assert [s.place.name for s in _quest(4).stops] == [
        "Dinner Spot", "Dessert Spot", "Lanes Spot", "Nightcap Spot",
    ]


def test_natural_dwell_when_no_duration_requested(monkeypatch) -> None:
    """Without duration_hours, stops keep category dwell (no stretching)."""
    async def fake_narrative(**kwargs) -> str:
        return "A test quest."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", fake_narrative)
    service = NearbyPlacesService(StopCountProvider())
    quest = asyncio.run(assemble_quest(
        QuestGenerationRequest(
            location="Govindpuram",
            occasion=Occasion.date,
            cost_estimate=CostEstimate.mid,
            people=2,
            stop_count=2,
        ),
        service,
    ))

    first = quest.stops[0]
    start_min = first.time_block_start.hour * 60 + first.time_block_start.minute
    end_min = first.time_block_end.hour * 60 + first.time_block_end.minute
    # Restaurant dwell default is 60 minutes — untouched by any scaling.
    assert end_min - start_min == 60


def test_assemble_quest_surfaces_inr_estimates_and_totals(monkeypatch) -> None:
    async def fake_narrative(**kwargs) -> str:
        return "A test date quest."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", fake_narrative)
    provider = QuestViabilityProvider()
    service = NearbyPlacesService(provider)
    req = QuestGenerationRequest(
        location="Govindpuram",
        occasion=Occasion.date,
        cost_estimate=CostEstimate.mid,
        people=2,
        duration_hours=3.0,
        stop_count=3,
    )

    quest = asyncio.run(assemble_quest(req, service))

    bistro, bakery, bar = quest.stops
    assert bistro.est_cost_per_person_min_inr == 400
    assert bistro.est_cost_per_person_max_inr == 800
    assert bistro.price_source == "google_price_range"
    assert bakery.est_cost_per_person_min_inr == 100
    # The bar has no price signal and must not fabricate one.
    assert bar.est_cost_per_person_min_inr is None
    assert bar.price_source is None
    # Quest totals sum only the priced stops.
    assert quest.est_total_per_person_min_inr == 500
    assert quest.est_total_per_person_max_inr == 1000
    # The engine chose these stops, and the quest says so.
    assert quest.origin == "generated"
