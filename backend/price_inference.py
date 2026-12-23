"""Price signals for places: Google data first, heuristics as fallback.

Resolution order (strongest signal wins):
1. Google `priceLevel`        -> source "google_price_level"
2. Google `priceRange`        -> source "google_price_range"
3. Type/name heuristics       -> source "heuristic"
4. Nothing                    -> source "unknown"
"""

from __future__ import annotations

import re
from typing import NamedTuple

from models import COURT_TYPES, PLAY_TYPES, LocalPriceRange, PlaceItem

PRICE_SOURCE_GOOGLE_LEVEL = "google_price_level"
PRICE_SOURCE_GOOGLE_RANGE = "google_price_range"
PRICE_SOURCE_HEURISTIC = "heuristic"
PRICE_SOURCE_UNKNOWN = "unknown"

# Per-person spend bands (INR) representative of each Google price level in
# Indian metros. Used to render an estimate when only a level (no range) is known.
PRICE_LEVEL_BANDS_INR: dict[int, tuple[int, int]] = {
    0: (0, 0),
    1: (100, 350),
    2: (350, 900),
    3: (900, 1800),
    4: (1800, 3500),
}

# Midpoint-of-range thresholds for deriving a level from an INR price range.
# Aligned with the band table above.
_RANGE_LEVEL_THRESHOLDS_INR: tuple[tuple[int, int], ...] = (
    (350, 1),
    (900, 2),
    (1800, 3),
)

# The same for a range in dollars, and what a dollar's worth of a meal costs in
# other money: roughly what eating out costs there, not an exchange rate. Only
# used to match a place to the chosen budget when Google gives a range and no
# level; the price shown is always Google's own. A currency that is not here
# leaves the level unknown.
_RANGE_LEVEL_THRESHOLDS_USD: tuple[tuple[int, int], ...] = (
    (18, 1),
    (40, 2),
    (80, 3),
)
_PER_DOLLAR_OF_MEAL: dict[str, float] = {
    "USD": 1.0, "EUR": 1.0, "GBP": 0.85, "CHF": 1.4, "CAD": 1.3, "AUD": 1.5,
    "NZD": 1.6, "SGD": 1.3, "AED": 4.0, "JPY": 110.0,
}

# Places API (New) types that carry a strong price connotation. Deliberately
# small and high-precision; anything ambiguous stays unknown.
_TYPE_PRICE_HINTS: dict[str, int] = {
    "fine_dining_restaurant": 3,
    "steak_house": 3,
    "wine_bar": 3,
    "night_club": 3,
    "pub": 2,
    "bar_and_grill": 2,
    "buffet_restaurant": 2,
    "fast_food_restaurant": 1,
    "food_court": 1,
    "dessert_shop": 1,
    "ice_cream_shop": 1,
    "tea_house": 1,
}

# Name tokens that reliably signal price in Indian cities. Word-boundary
# matches only; precision over recall (a wrong ₹ band is worse than none).
_NAME_CHEAP_RE = re.compile(
    r"\b(?:dhaba|tiffins?|mess|bandi|canteen|chaat|darshini|udupi)\b",
    re.IGNORECASE,
)
_NAME_PRICEY_RE = re.compile(
    r"\b(?:fine\s+din(?:e|ing)|sky\s?bar|lounge|brewery|brewhouse|brewworks|gastropub)\b",
    re.IGNORECASE,
)


class PriceSignal(NamedTuple):
    level: int | None
    source: str


def level_from_range_inr(start_inr: int | None, end_inr: int | None) -> int | None:
    """Derive a 0-4 price level from a per-person INR range."""
    if start_inr is None and end_inr is None:
        return None
    lo = start_inr if start_inr is not None else end_inr
    hi = end_inr if end_inr is not None else start_inr
    assert lo is not None and hi is not None
    mid = (lo + hi) / 2
    if mid <= 0:
        return 0
    for threshold, level in _RANGE_LEVEL_THRESHOLDS_INR:
        if mid < threshold:
            return level
    return 4


def level_from_range_local(price: LocalPriceRange | None) -> int | None:
    """Derive a 0-4 price level from a range in any other currency."""
    if price is None or price.currency not in _PER_DOLLAR_OF_MEAL:
        return None
    high = price.end if price.end is not None else price.start
    mid = (price.start + high) / 2 / _PER_DOLLAR_OF_MEAL[price.currency]
    if mid <= 0:
        return 0
    for threshold, level in _RANGE_LEVEL_THRESHOLDS_USD:
        if mid < threshold:
            return level
    return 4


def charges_in_rupees(place: PlaceItem) -> bool:
    """Whether a rupee estimate makes sense for this place.

    A place from before the country was asked for counts as Indian, as every
    place used to, unless its phone number says otherwise.
    """
    if place.price_range_start_inr is not None or place.price_range_end_inr is not None:
        return True
    if place.price_range_local is not None:
        return False
    if place.country is not None:
        return place.country == "IN"
    phone = place.phone or ""
    return not phone.startswith("+") or phone.startswith("+91")


def _heuristic_level(name: str, types: list[str] | None) -> int | None:
    place_types = {t.casefold() for t in (types or [])}
    for hint_type, level in _TYPE_PRICE_HINTS.items():
        if hint_type in place_types:
            return level
    if _NAME_CHEAP_RE.search(name):
        return 1
    if _NAME_PRICEY_RE.search(name):
        return 3
    return None


def price_signal(place: PlaceItem) -> PriceSignal:
    """The place's best available price level and where it came from."""
    if place.price_level is not None:
        return PriceSignal(max(0, min(4, place.price_level)), PRICE_SOURCE_GOOGLE_LEVEL)

    range_level = level_from_range_inr(place.price_range_start_inr, place.price_range_end_inr)
    if range_level is None:
        range_level = level_from_range_local(place.price_range_local)
    if range_level is not None:
        return PriceSignal(range_level, PRICE_SOURCE_GOOGLE_RANGE)

    # The hints are about food and drink. They say nothing about what a court
    # or a game costs, and "Pickleball Lounge" is not a lounge bar.
    if place.primary_type not in COURT_TYPES and place.primary_type not in PLAY_TYPES:
        heuristic = _heuristic_level(place.name, place.types)
        if heuristic is not None:
            return PriceSignal(heuristic, PRICE_SOURCE_HEURISTIC)

    return PriceSignal(None, PRICE_SOURCE_UNKNOWN)


class CostBand(NamedTuple):
    min_inr: int
    max_inr: int
    source: str


def estimate_cost_band(place: PlaceItem) -> CostBand | None:
    """Per-person INR spend estimate for display. None when there's no signal,
    and for a place that does not charge in rupees: the bands below are what
    things cost in Indian metros."""
    if not charges_in_rupees(place):
        return None
    if place.price_range_start_inr is not None or place.price_range_end_inr is not None:
        lo = place.price_range_start_inr
        hi = place.price_range_end_inr
        lo = lo if lo is not None else hi
        hi = hi if hi is not None else lo
        assert lo is not None and hi is not None
        return CostBand(lo, hi, PRICE_SOURCE_GOOGLE_RANGE)

    signal = price_signal(place)
    if signal.level is None:
        return None
    band = PRICE_LEVEL_BANDS_INR[signal.level]
    return CostBand(band[0], band[1], signal.source)
