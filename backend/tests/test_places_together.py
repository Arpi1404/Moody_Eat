"""The places of a plan make sense together: no brand twice, and no yoga centre
for the food of a night out."""

import asyncio
from datetime import date

import pytest

from models import CostEstimate, Occasion, PlaceItem, QuestGenerationRequest
from quest_generator import another_outlet, assemble_quest
from quest_templates import is_wellness_centre, same_brand
from routes import _new_brands_first
from services.nearby_places_service import NearbyPlacesService
from tests.test_plan_sense import Pools, _hours, _raw, _run

LATE = _hours(8, 26)


@pytest.fixture(autouse=True)
def fake_narrative(monkeypatch):
    async def _narrative(**kwargs) -> str:
        return "A test quest."

    monkeypatch.setattr("quest_generator.generate_quest_narrative", _narrative)


def _place(name="Somewhere", primary="cafe", address="Road", pid="p", **extra) -> PlaceItem:
    return PlaceItem(
        name=name, address=address, lat=0, lng=0, distance_meters=0, rating=4.5,
        user_ratings_total=900, types=[primary], primary_type=primary, provider_id=pid, **extra,
    )


# ── One brand once ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("one, other", [
    (("Cafe Niloufer Himayatnagar", "Hyderguda, Himayatnagar, Hyderabad"),
     ("Cafe Niloufer Hyderabad", "Red Hills, Lakdikapul, Hyderabad")),
    # The first one stands beside a hospital of the same name.
    (("Cafe Niloufer Himayatnagar", "Himayatnagar"),
     ("Cafe Niloufer Hyderabad", "Niloufer Hospital Road, Red Hills")),
    (("Cafe Niloufer", "Banjara Hills"), ("Niloufer Cafe Premium Lounge", "HITEC City")),
    (("Third Wave Coffee", "Indiranagar"), ("Third Wave Coffee Roasters - HSR", "HSR Layout")),
    (("Hauz Khas Social", "Hauz Khas Village"), ("Social", "Connaught Place")),
    (("Karachi Bakery", "Road 1"), ("Karachi Cafe", "Road 2")),
    # Neither address names the area, but the names set it apart.
    (("Blue Tokai Coffee Roasters | Bandra", "Hill Road"), ("Blue Tokai - Khar", "Linking Road")),
    (("Conçu", "Jubilee Hills"), ("Concu Kondapur", "Kondapur")),
])
def test_two_outlets_are_one_brand(one, other) -> None:
    assert same_brand(*one, *other)
    assert same_brand(*other, *one)


@pytest.mark.parametrize("one, other", [
    (("Blue Tokai", "Road 1"), ("Blue Door Cafe", "Road 2")),
    (("Bandra Bakery", "Hill Road, Bandra West"), ("Bandra Cafe", "Hill Road, Bandra West")),
    (("The Coffee House", "Road 1"), ("Coffee House Restaurant", "Road 2")),
    (("Royal Enfield Garage Cafe", "Road 1"), ("Royal Spice", "Road 2")),
    (("Cafe 1", "Road"), ("Bar 1", "Road")),
    (("", ""), ("", "")),
])
def test_two_places_that_share_a_word_are_not(one, other) -> None:
    assert not same_brand(*one, *other)


def test_a_fort_and_the_museum_named_after_it_are_two_places() -> None:
    fort = _place("Golconda Fort", "historical_landmark")
    museum = _place("Golconda Fort Museum", "museum")
    assert not another_outlet(museum, [fort])


def _cafes(*more):
    niloufer = [
        _raw("n1", "Cafe Niloufer Himayatnagar", "cafe", hours=LATE, rating=4.8, reviews=9000),
        _raw("n2", "Cafe Niloufer Hyderabad", "cafe", hours=LATE, rating=4.8, reviews=9000,
             lat=0.003),
    ]
    return {
        "cafe": [*niloufer, *more],
        "restaurant": [_raw("dinner", "Village Kitchen", "thai_restaurant", hours=LATE,
                            tags=("restaurant",))],
    }


def test_a_date_does_not_go_to_two_outlets_of_one_cafe() -> None:
    other = _raw("other", "Autumn Leaf", "cafe", hours=LATE, rating=4.1, reviews=300)
    quest = _run(_cafes(other), Occasion.date, 4, "17:00")
    ids = [s.place.provider_id for s in quest.stops]

    assert "dinner" in ids and "other" in ids
    assert len({"n1", "n2"} & set(ids)) == 1


def test_a_second_outlet_is_better_than_no_stop() -> None:
    quest = _run(_cafes(), Occasion.date, 4, "17:00")
    assert {"n1", "n2", "dinner"} == {s.place.provider_id for s in quest.stops}


def test_a_swap_offers_other_brands_first() -> None:
    quest = _run(_cafes(), Occasion.date, 2, "19:00")
    planned = next(s for s in quest.stops if s.place.provider_id in ("n1", "n2"))
    same = _place("Cafe Niloufer Premium Lounge", pid="n3")
    offered = [same, _place("Autumn Leaf", pid="a"), _place("Blue Tokai", pid="b")]

    assert [p.provider_id for p in _new_brands_first(offered, [planned])] == ["a", "b", "n3"]
    assert _new_brands_first(offered, []) == offered


# ── A yoga centre is not a night out ──────────────────────────────────────────

ISHA_TAGS = ("yoga_studio", "event_venue", "clothing_store", "health", "restaurant")


def _dinners(*more):
    isha = _raw("isha", "Isha Life", "vegetarian_restaurant", hours=LATE, rating=4.8,
                reviews=9000, tags=ISHA_TAGS)
    return {
        "restaurant": [isha, *more],
        "bar": [_raw("bar", "Forefathers", "bar", hours=LATE)],
    }


KITCHEN = _raw("kitchen", "Village Kitchen", "indian_restaurant", hours=LATE, rating=4.1,
               reviews=300, tags=("restaurant",))


@pytest.mark.parametrize("occasion", [Occasion.friends, Occasion.date])
@pytest.mark.parametrize("day", [date(2050, 12, 28), date(2050, 12, 31)])
def test_a_night_out_does_not_dine_at_a_yoga_centre(occasion, day) -> None:
    req = QuestGenerationRequest(
        location="Jubilee Hills", occasion=occasion, cost_estimate=CostEstimate.mid,
        people=4, stop_count=2, start_time="20:00",
    )
    req.start_date = day
    pools = Pools(_dinners(KITCHEN))
    quest = asyncio.run(assemble_quest(req, NearbyPlacesService(pools)))
    ids = [s.place.provider_id for s in quest.stops]
    assert "kitchen" in ids and "isha" not in ids


def test_with_nowhere_else_to_eat_it_still_does() -> None:
    quest = _run(_dinners(), Occasion.friends, 2, "20:00")
    assert "isha" in [s.place.provider_id for s in quest.stops]


@pytest.mark.parametrize("occasion, start", [
    (Occasion.family, "20:00"), (Occasion.solo, "20:00"), (Occasion.friends, "12:30"),
])
def test_by_day_with_family_or_alone_it_is_a_place_to_eat(occasion, start) -> None:
    quest = _run(_dinners(KITCHEN), occasion, 1 if occasion is not Occasion.friends else 2, start)
    assert "isha" in [s.place.provider_id for s in quest.stops]


def test_a_vegetarian_restaurant_is_not_a_wellness_centre() -> None:
    assert is_wellness_centre(["vegetarian_restaurant", "yoga_studio"])
    assert not is_wellness_centre(["vegetarian_restaurant", "health", "restaurant"])
    assert not is_wellness_centre(None)
