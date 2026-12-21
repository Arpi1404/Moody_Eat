"""Swapping a stop by saying what was wrong with it."""

from __future__ import annotations

import pytest

import rate_limit
from models import ALLOWED_NEARBY_TYPES, Occasion, PlaceItem, Stop, StopCategory, SwapReason
from services.places_provider import RawPlace
from swap_reasons import reason_search
from tests.test_nearby_places import FakeProvider, _quest_payload
from tests.test_stop_kinds import KindProvider, _post


@pytest.fixture(autouse=True)
def _fresh_rate_limits(monkeypatch):
    monkeypatch.setattr(rate_limit, "_limiters", {})


def _stop(category: StopCategory, primary: str, start: str = "14:00") -> Stop:
    place = PlaceItem(name="X", address="Y", lat=0, lng=0, distance_meters=0, provider_id="x",
                      primary_type=primary, types=[primary])
    return Stop(place=place, category=category, time_block_start=start,
                time_block_end="15:00", why_this_place="Good.")


STOPS = [
    (StopCategory.restaurant, "indian_restaurant"), (StopCategory.cafe, "coffee_shop"),
    (StopCategory.cafe, "bakery"), (StopCategory.bar, "pub"),
    (StopCategory.activity, "bowling_alley"), (StopCategory.activity, "amusement_center"),
    (StopCategory.activity, "movie_theater"), (StopCategory.activity, "sports_complex"),
    (StopCategory.attraction, "park"), (StopCategory.attraction, "museum"),
    (StopCategory.other, "art_gallery"),
]


@pytest.mark.parametrize("category, primary", STOPS)
@pytest.mark.parametrize("reason", list(SwapReason))
@pytest.mark.parametrize("occasion", list(Occasion))
@pytest.mark.parametrize("start", ["14:00", "21:00"])
def test_every_stop_has_an_answer_to_every_reason(category, primary, reason, occasion, start) -> None:
    found = reason_search(reason, _stop(category, primary, start), occasion)
    food = category in (StopCategory.restaurant, StopCategory.cafe, StopCategory.bar)
    if reason == SwapReason.fancier and not food:
        assert found is None
        return
    assert found is not None
    assert found.places_type in ALLOWED_NEARBY_TYPES
    if start == "21:00":
        assert found.places_type not in {"park", "art_gallery", "tourist_attraction"}
    if food:
        # A meal stays a meal: dinner is not swapped for a bowling alley.
        assert found.category == category


@pytest.mark.parametrize("category, primary", STOPS)
@pytest.mark.parametrize("occasion", list(Occasion))
@pytest.mark.parametrize("start", ["14:00", "21:00"])
def test_no_two_reasons_give_the_same_list(category, primary, occasion, start) -> None:
    found = [reason_search(r, _stop(category, primary, start), occasion) for r in SwapReason]
    searched = [(f.places_type, f.phrase) for f in found if f]
    assert len(searched) == len(set(searched))


class PhraseProvider(KindProvider):
    def __init__(self, found: list[RawPlace]) -> None:
        super().__init__()
        self.found = found
        self.texts: list[str] = []

    async def search_by_text(self, *, text, lat, lng, included_type=None, bias_radius_m=None):
        self.texts.append(text)
        return self.found


def _restaurant(pid: str, level: int, primary: str = "italian_restaurant") -> RawPlace:
    return RawPlace(pid, pid.title(), "Road", 0.001, 0.0, 4.5, ["restaurant"], 800,
                    price_level=level, primary_type=primary)


def _payload(**stop) -> dict:
    payload = _quest_payload()
    payload["stops"][1]["place"].update(stop)
    return payload


def test_quieter_is_one_phrase_search_and_echoes_the_reason() -> None:
    provider = PhraseProvider([_restaurant("calm", 2)])
    res = _post("stop/1/alternatives?reason=quieter", _payload(), provider)

    assert res.status_code == 200
    assert provider.texts == ["quiet restaurant good for conversation"]
    assert provider.nearby_types == []
    [only] = res.json()
    assert only["reason"] == "quieter" and only["kind"] is None
    assert "comes up for quiet meals" in only["why_this_place"].lower()


def test_fancier_never_offers_something_cheaper() -> None:
    provider = PhraseProvider([_restaurant("cheap", 1), _restaurant("grand", 4)])
    res = _post("stop/1/alternatives?reason=fancier", _payload(price_level=2), provider)
    assert [s["place"]["provider_id"] for s in res.json()] == ["grand"]


def test_different_leaves_out_more_of_the_same() -> None:
    class Cuisines(FakeProvider):
        async def nearby_by_type(self, *, place_type, **kwargs):
            return [_restaurant("same", 2, "south_indian_restaurant"),
                    _restaurant("other", 2, "thai_restaurant")]

    res = _post("stop/1/alternatives?reason=different",
                _payload(primary_type="south_indian_restaurant"), Cuisines())
    assert [s["place"]["provider_id"] for s in res.json()] == ["other"]


def test_plain_similar_has_no_reason_in_it() -> None:
    res = _post("stop/1/alternatives", _quest_payload(), KindProvider())
    assert all("reason" not in s for s in res.json())


def test_a_reason_that_does_not_apply_is_refused() -> None:
    payload = _payload()
    payload["stops"][1]["category"] = "attraction"
    res = _post("stop/1/alternatives?reason=fancier", payload, KindProvider())
    assert res.status_code == 422
    both = _post("stop/1/alternatives?reason=quieter&kind=meal", _payload(), KindProvider())
    assert both.status_code == 422


class PlayCentre(FakeProvider):
    async def nearby_by_type(self, *, place_type, **kwargs):
        return [
            RawPlace("kids", "Play N Learn", "Road", 0.001, 0.0, 4.9,
                     ["indoor_playground", "amusement_center"], 900,
                     primary_type="indoor_playground"),
            RawPlace("lanes", "Strike Lanes", "Road", 0.001, 0.0, 4.5,
                     ["bowling_alley"], 900, primary_type="bowling_alley"),
        ]


@pytest.mark.parametrize("query", ["", "?kind=bowling"])
@pytest.mark.parametrize("occasion, offered", [("friends", False), ("family", True)])
def test_a_kids_play_centre_is_only_offered_to_families(query, occasion, offered) -> None:
    payload = _payload(primary_type="bowling_alley", types=["bowling_alley"])
    payload["occasion"] = occasion
    payload["stops"][1]["category"] = "activity"
    res = _post(f"stop/1/alternatives{query}", payload, PlayCentre())
    ids = {s["place"]["provider_id"] for s in res.json()}
    assert "lanes" in ids
    assert ("kids" in ids) is offered
