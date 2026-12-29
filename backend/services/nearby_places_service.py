from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import re
import time
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace

from config import Settings, get_settings
from models import (
    ALLOWED_NEARBY_TYPES,
    COURT_TYPES,
    NearbyPlacesRequest,
    NearbyPlacesResponse,
    PlaceItem,
    ResolvedLocationOut,
)
from services.place_utils import (
    attach_distances,
    dedupe_places,
    haversine_meters,
    tidy_place_name,
)
from services.places_exceptions import (
    FeatureUnavailableError,
    LocationNotFoundError,
    PlacesProviderError,
    ProviderAuthError,
    ProviderQuotaError,
    ProviderTimeoutError,
    SearchUnavailableError,
)
from services.places_provider import PlaceHours, PlacesProvider, RawPlace, ResolvedLocation

logger = logging.getLogger(__name__)
_DEFAULT_CATEGORY_SET = frozenset({"cafe", "restaurant"})
_TOKEN_RE = re.compile(r"[a-z_]+")
_INTENT_STOPWORDS = {
    "near",
    "nearby",
    "around",
    "at",
    "in",
    "me",
    "my",
    "current",
    "location",
    "find",
    "search",
    "for",
}
_CATEGORY_ALIASES = {
    "cafes": "cafe",
    "restaurants": "restaurant",
    "bars": "bar",
    "bakeries": "bakery",
}
_MIN_RATING = 3.5
_MIN_USER_RATINGS_TOTAL = 40
_RESOLVED_CACHE_MAX = 500
_TYPE_DENYLIST = frozenset(
    {
        "travel_agency",
        "lodging",
        "real_estate_agency",
        "lawyer",
        "storage",
        "school",
        "finance",
        "home_goods_store",
        "insurance_agency",
        "meal_takeaway",
        "moving_company",
        # Service businesses that co-tag outing-ish types (a pet boarding
        # service tagging `park` once landed in a family quest).
        "veterinary_care",
        "pet_store",
        "doctor",
        "dentist",
        "hospital",
        "physiotherapist",
        "beauty_salon",
        "hair_care",
        "gym",
        "pharmacy",
        # A bakery that sells by the tray to other shops (one was a family
        # plan's dessert stop in Sion, 22 Dec 2026).
        "wholesaler",
    }
)
# Tags that a real bookshop or ice cream parlour carries as often as not. No
# bar to a place that was asked for as just that kind of shop.
_SHOP_TAGS = frozenset({"wholesaler", "home_goods_store", "meal_takeaway"})
_STORE_FOOD_CULTURE_TYPES = frozenset(
    {
        "restaurant",
        "cafe",
        "bakery",
        "bar",
        "book_store",
        "art_gallery",
        "museum",
    }
)
_NAME_DENYLIST_RE = re.compile(
    r"\b(?:stationery|xerox|wholesale|enterprises|traders|agency|consultancy|pvt\.?\s?ltd)\b"
    # Service businesses, tuition mills, and clinics — not outing stops even
    # when Google co-tags them park/art_gallery/tourist_attraction.
    r"|\b(?:services|institute|academy|classes|coaching|training|clinic|hospital|veterinary|grooming)\b"
    r"|(?<!\w)&\s*sons\b"
    r"|\(\s*mob[\.\s]"
    r"|\d{10}",
    re.IGNORECASE,
)
_BOOK_STORE_NAME_DENYLIST_RE = re.compile(
    r"\b(?:book|books)\s+"
    r"(?:gallery|seller|sellers|depot|depo|world|centre|center|stall|"
    r"mart|point|palace|hub|corner|land|house|stationer|stationers|shop)\b"
    r"|\bstationers?\b",
    re.IGNORECASE,
)
# A `book_store` that also carries the generic `store` tag is, in India, almost
# always a stationery / photocopy / generic shop that sells some notebooks.
# Real bookstores (Crossword, Blossom, Higginbothams) do not co-tag `store`.
# Require very high consensus to pass: 4.4★ AND 1,000+ reviews.
_BOOK_STORE_STATIONERY_MIN_RATING = 4.4
_BOOK_STORE_STATIONERY_MIN_RATINGS_TOTAL = 1000
# Types Google gives out too freely, with the rating and reviews they need here.
# `amusement_center`: on answers saved on 15 Dec 2026 for five areas, the usual
# bar also let in a wedding venue, a rainwater harvesting park and two
# children's play places. This one loses a good gaming cafe.
_NOISY_TYPE_THRESHOLDS = {
    "book_store": (4.3, 300),
    "tourist_attraction": (4.3, 300),
    "amusement_center": (4.0, 150),
    # Shops that sell pet fish take this tag ("Sai Fish Aquarium", Shop No 13,
    # 206 reviews, was a family's afternoon out). A public aquarium has its
    # reviews in the thousands.
    "aquarium": (4.0, 1_000),
    # A beach worth a plan is one the city goes to. Juhu, Elliot's and Girgaon
    # Chowpatty have their reviews in the thousands; a strip of sand behind a
    # fishing village (4.1, 400 reviews) is not the evening walk.
    "beach": (4.2, 2_000),
}
# A garden kept by a housing society for the people who live there is not a
# public park, whatever its tag ("Kakatiya Hills Residents Welfare Park").
_PRIVATE_PARK_NAME_RE = re.compile(
    r"\b(?:residents?|rwa|apartments?|township)\b"
    r"|\bwelfare\s+(?:association|society|park)\b"
    r"|\bhousing\s+society\b|\bowners?\s+association\b",
    re.IGNORECASE,
)
# Search by name (build-your-own). The caller named the place they want, so
# there is no rating or review-count bar here.
_NAME_SEARCH_MAX_RESULTS = 8
# Two entries of the type denylist keep nearby search from suggesting places
# nobody asked for, but hide places someone asks for by name: a hotel known for
# its restaurant or its high tea is often listed only as the hotel, and Google
# tags many proper restaurants as takeaway too. The rest of the list (services,
# shops, clinics, schools) still applies. A place with a court type is let past
# it as well: Google tags many racket clubs `gym` or `school` too, and someone
# who types the club's name should find it.
_NAME_SEARCH_TYPE_DENYLIST = _TYPE_DENYLIST - {"lodging", "meal_takeaway"}
# A match farther than this is not "near" the chosen area, and a quest stop
# there could not be walked or driven to as part of one outing.
_NAME_SEARCH_MAX_DISTANCE_M = 50_000.0
# Text Search also answers with map areas and bare addresses. Nobody can have a
# neighbourhood or a postcode as a stop. (Streets stay: some are the outing.)
_NOT_A_VENUE_TYPES = frozenset(
    {"political", "postal_code", "plus_code", "street_address", "intersection"}
)
# Types Google has no place type for, found by a phrase in one Text Search
# instead of a Nearby Search.
_PHRASE_SEARCHES = {
    "sports_complex": "badminton, pickleball or table tennis court",
    # Nearby Search does not return beaches. Asked for `beach` alongside
    # `park` on the live site (22 Dec 2026), it gave fifteen gardens in Juhu
    # and Besant Nagar and neither beach; Text Search gives Juhu Beach first.
    "beach": "beach",
}
# Courts are fewer than cafes, and about a 15 minute ride is still a fair trip
# for a game, so they are looked for farther out than the usual 3 km.
_PHRASE_SEARCH_REACH_M = 5_000.0
# How far a phrase search may reach when that is farther than the radius asked
# for. A beach is a walk in the area, so it has no entry.
_PHRASE_REACH_M = {"sports_complex": _PHRASE_SEARCH_REACH_M}
# Big cities a long way from any sea: (lat, lng, km). The beach search is not
# made inside them. This only saves the call, so a city that is missing costs
# one search and nothing else.
_NO_SEA_NEAR = (
    (28.61, 77.21, 80.0),  # Delhi, Gurgaon, Noida, Ghaziabad, Faridabad
    (12.97, 77.59, 60.0),  # Bangalore
    (17.39, 78.49, 60.0),  # Hyderabad
    (18.52, 73.86, 45.0),  # Pune
    (26.91, 75.79, 50.0),  # Jaipur
    (23.02, 72.57, 50.0),  # Ahmedabad
    (26.85, 80.95, 50.0),  # Lucknow
    (22.72, 75.86, 50.0),  # Indore
    (30.73, 76.78, 50.0),  # Chandigarh
    (21.15, 79.09, 50.0),  # Nagpur
    (23.26, 77.41, 50.0),  # Bhopal
    (25.32, 82.97, 50.0),  # Varanasi
    (22.57, 88.36, 50.0),  # Kolkata: the sea is 100 km south
)
# A text search for "beach" also returns Olive Beach (a restaurant), a mall on
# Beach Road and a block of flats called Palm Beach. A beach either carries
# Google's `beach` type, or is named one and has no type that says business:
# "Besant Nagar Beach" (45,000 reviews) is filed as an attraction only.
_BEACH_NAME_RE = re.compile(r"\b(?:beach|chowpatty)\b", re.IGNORECASE)
_PLAIN_PLACE_TYPES = frozenset(
    {
        "tourist_attraction",
        "park",
        "natural_feature",
        "scenic_spot",
        "point_of_interest",
        "establishment",
    }
)


def _far_from_the_sea(lat: float, lng: float) -> bool:
    return any(
        haversine_meters(lat, lng, c_lat, c_lng) <= km * 1_000.0
        for c_lat, c_lng, km in _NO_SEA_NEAR
    )


def _is_a_beach(name: str, place_types: set[str]) -> bool:
    if "beach" in place_types:
        return True
    return bool(_BEACH_NAME_RE.search(name or "")) and place_types <= _PLAIN_PLACE_TYPES
# A court is often filed under one of these. When the first type Google gives
# a place is one of them, it is a shop, a gym or a school that has a court.
_COURT_NOT_PRIMARY_TYPES = frozenset(
    {
        "sporting_goods_store",
        "store",
        "gym",
        "fitness_center",
        "school",
        "sports_school",
        "sports_coaching",
    }
)
_FILTER_RULES = (
    "business_status",
    "not_a_beach",
    "not_a_court",
    "shop_gym_or_school",
    "type_denylist",
    "store_without_food_culture",
    "book_store_stationery_combo",
    "name_denylist",
    "noisy_type_higher_bar",
    "strict_quality_bar",
    "too_far",
)


_NUMBER = r"-?\d+(?:\.\d+)?"
_POSITION_RE = re.compile(rf"\s*({_NUMBER})\s*,\s*({_NUMBER})\s*")


def _position(query: str) -> ResolvedLocation | None:
    """The spot a query names when it is just "lat,lng", else None.

    Paying Google to geocode a position we already hold buys nothing but a
    name, so callers that do not show the name skip it.
    """
    match = _POSITION_RE.fullmatch(query)
    if match is None:
        return None
    lat, lng = float(match.group(1)), float(match.group(2))
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None
    return ResolvedLocation(name="", lat=lat, lng=lng)


@dataclass
class _CacheEntry:
    expires_at: float
    response: NearbyPlacesResponse


class NearbyPlacesService:
    """Orchestrates geocode, multi-type nearby fetch, merge, rank, and response mapping."""

    def __init__(
        self,
        provider: PlacesProvider,
        settings: Settings | None = None,
    ) -> None:
        self._provider = provider
        self._settings = settings or get_settings()
        self._cache: dict[str, _CacheEntry] = {}
        self._cache_lock = asyncio.Lock()
        # One quest runs many searches around the same spot; geocoding is a
        # paid call, so each distinct query is resolved once per service.
        self._resolved: dict[str, ResolvedLocation] = {}
        # Those that are nowhere, with what Google said. A plan went on asking
        # for one a hundred times, and a day has a thousand such calls.
        self._nowhere: dict[str, tuple[str, str | None]] = {}

    def _cache_key(
        self,
        req: NearbyPlacesRequest,
        *,
        categories: list[str],
        geocode_query: str,
        named: bool = False,
    ) -> str:
        payload = {
            # An answer without the place's name must not serve a caller that
            # wants it.
            "n": named,
            "q": geocode_query.strip().casefold(),
            "c": sorted({c.strip().casefold() for c in categories}),
            "r": req.radius_meters,
            "l": req.limit,
        }
        raw = json.dumps(payload, sort_keys=True).encode()
        return hashlib.sha256(raw).hexdigest()

    async def _get_cached(self, key: str) -> NearbyPlacesResponse | None:
        ttl = self._settings.cache_ttl_seconds
        if ttl <= 0:
            return None
        async with self._cache_lock:
            entry = self._cache.get(key)
            if not entry:
                return None
            if time.monotonic() >= entry.expires_at:
                del self._cache[key]
                return None
            return entry.response

    async def _set_cached(self, key: str, response: NearbyPlacesResponse) -> None:
        ttl = self._settings.cache_ttl_seconds
        if ttl <= 0:
            return
        async with self._cache_lock:
            if len(self._cache) > 2000:
                self._cache.clear()
            self._cache[key] = _CacheEntry(
                expires_at=time.monotonic() + float(ttl),
                response=response,
            )

    async def resolve_location(
        self, query: str, *, named: bool = False
    ) -> ResolvedLocation:
        """Geocode a query, reusing the answer for repeats of the same query.

        A bare "lat,lng" is taken as it is, with no name and no call, unless
        `named`. The build-your-own page shows the name, so its two
        searches ask for it.
        "No such place" is an answer and is kept like any other. A failure is
        not, so a transient provider error can still be retried by the next
        search.
        """
        if not named:
            position = _position(query)
            if position is not None:
                return position
        key = query.strip().casefold()
        if key in self._nowhere:
            message, status = self._nowhere[key]
            raise LocationNotFoundError(message, provider_status=status)
        resolved = self._resolved.get(key)
        if resolved is None:
            try:
                resolved = await self._provider.geocode(query)
            except LocationNotFoundError as exc:
                self._nowhere[key] = (str(exc), exc.provider_status)
                raise
            if len(self._resolved) >= _RESOLVED_CACHE_MAX:
                self._resolved.clear()
            self._resolved[key] = resolved
        return resolved

    async def get_place_hours(self, provider_id: str, weekday: int) -> PlaceHours:
        """Pass-through to the provider's place_hours; safe to call for any place_id."""
        return await self._provider.place_hours(
            provider_id=provider_id,
            weekday=weekday,
        )

    async def search(
        self, req: NearbyPlacesRequest, *, named: bool = False
    ) -> NearbyPlacesResponse:
        inferred_categories = self._infer_categories(req.query)
        categories = self._effective_categories(req.categories, inferred_categories)
        geocode_query = self._geocode_query(req.query, inferred_categories)
        key = self._cache_key(
            req, categories=categories, geocode_query=geocode_query, named=named
        )
        cached = await self._get_cached(key)
        if cached is not None:
            return cached

        resolved: ResolvedLocation = await self.resolve_location(geocode_query, named=named)
        category_concurrency = max(1, int(self._settings.category_concurrency))
        semaphore = asyncio.Semaphore(category_concurrency)

        too_far: Counter[str] = Counter()

        async def _fetch_category(cat: str) -> list[RawPlace]:
            phrase = _PHRASE_SEARCHES.get(cat)
            if phrase is not None:
                phrase_reach_m = max(
                    float(req.radius_meters), _PHRASE_REACH_M.get(cat, 0.0)
                )
                # Checked here so a switched-off feature costs nothing.
                if not self._settings.use_new_places_api or not hasattr(
                    self._provider, "search_by_text"
                ):
                    if cat == "beach":
                        # A plan tries the beach first and a park next, so
                        # this is "none here", never an error.
                        return []
                    raise FeatureUnavailableError(
                        "Searching for courts needs Places API (New)."
                    )
                if cat == "beach" and _far_from_the_sea(resolved.lat, resolved.lng):
                    return []
                async with semaphore:
                    found = await self._provider.search_by_text(
                        text=phrase,
                        lat=resolved.lat,
                        lng=resolved.lng,
                        bias_radius_m=phrase_reach_m,
                    )
                # Text Search only leans towards the circle, it does not stay in it.
                near = [
                    p
                    for p in found
                    if haversine_meters(resolved.lat, resolved.lng, p.lat, p.lng)
                    <= phrase_reach_m
                ]
                too_far["too_far"] += len(found) - len(near)
                return near
            async with semaphore:
                return await self._provider.nearby_by_type(
                    lat=resolved.lat,
                    lng=resolved.lng,
                    radius_meters=req.radius_meters,
                    place_type=cat,
                    target_count=req.limit,
                )

        batches = await asyncio.gather(*(_fetch_category(cat) for cat in categories))

        drop_counts: Counter[str] = Counter()
        drop_counts.update(too_far)
        filtered: list[RawPlace] = []
        for category, batch in zip(categories, batches):
            filtered.extend(
                self._quality_filter(
                    batch,
                    requested_place_type=category,
                    drop_counts=drop_counts,
                )
            )

        unique = dedupe_places(filtered)
        self._log_filter_counts(
            categories=categories,
            before_count=sum(len(batch) for batch in batches),
            after_count=len(unique),
            drop_counts=drop_counts,
        )
        scored = attach_distances(resolved.lat, resolved.lng, unique)
        scored.sort(
            key=lambda pair: (
                -self._intent_match_score(pair[0], inferred_categories),
                -self._popularity_score(pair[0]),
                pair[1],  # tie-break toward closer options
            )
        )
        cap = min(req.limit, self._settings.max_limit)
        top = scored[:cap]

        places: list[PlaceItem] = []
        for raw, dist_m in top:
            places.append(
                PlaceItem(
                    name=tidy_place_name(raw.name),
                    address=raw.address or "",
                    lat=raw.lat,
                    lng=raw.lng,
                    distance_meters=round(dist_m, 1),
                    rating=raw.rating,
                    user_ratings_total=raw.user_ratings_total,
                    price_level=raw.price_level,
                    price_range_start_inr=raw.price_range_start_inr,
                    price_range_end_inr=raw.price_range_end_inr,
                    business_status=raw.business_status,
                    types=raw.types,
                    primary_type=raw.primary_type,
                    provider_id=raw.provider_id,
                    **_new_api_extras(raw),
                )
            )

        out = NearbyPlacesResponse(
            resolved_location=ResolvedLocationOut(
                name=resolved.name,
                lat=resolved.lat,
                lng=resolved.lng,
            ),
            places=places,
            count=len(places),
        )
        await self._set_cached(key, out)
        return out

    async def search_by_name(
        self,
        *,
        text: str,
        lat: float | None = None,
        lng: float | None = None,
        area: str | None = None,
    ) -> NearbyPlacesResponse:
        """Places matching a name, near coordinates or a typed area.

        Nothing is cached: Google's terms do not allow keeping results.
        `resolved_location.name` is empty when the caller gave coordinates,
        since it already knows what to call that spot.
        """
        # Checked before geocoding so a switched-off feature costs nothing.
        if not self._settings.use_new_places_api:
            raise FeatureUnavailableError(
                "Search by name needs Places API (New), which is switched off."
            )
        if lat is not None and lng is not None:
            anchor = ResolvedLocation(name="", lat=lat, lng=lng)
        else:
            anchor = await self.resolve_location((area or "").strip(), named=True)

        found = await self._provider.search_by_text(
            text=text, lat=anchor.lat, lng=anchor.lng
        )
        places: list[PlaceItem] = []
        # Google's order is its best guess at which place was meant: keep it.
        for raw in dedupe_places(p for p in found if self._is_named_venue(p)):
            distance = haversine_meters(anchor.lat, anchor.lng, raw.lat, raw.lng)
            if distance > _NAME_SEARCH_MAX_DISTANCE_M:
                continue
            places.append(
                PlaceItem(
                    name=tidy_place_name(raw.name),
                    address=raw.address or "",
                    lat=raw.lat,
                    lng=raw.lng,
                    distance_meters=round(distance, 1),
                    rating=raw.rating,
                    user_ratings_total=raw.user_ratings_total,
                    price_level=raw.price_level,
                    price_range_start_inr=raw.price_range_start_inr,
                    price_range_end_inr=raw.price_range_end_inr,
                    business_status=raw.business_status,
                    types=raw.types,
                    primary_type=raw.primary_type,
                    provider_id=raw.provider_id,
                    **_new_api_extras(raw),
                )
            )
            if len(places) == _NAME_SEARCH_MAX_RESULTS:
                break

        # Counts only: what was typed is never logged.
        logger.info("places_name_search found=%s returned=%s", len(found), len(places))
        return NearbyPlacesResponse(
            resolved_location=ResolvedLocationOut(
                name=anchor.name, lat=anchor.lat, lng=anchor.lng
            ),
            places=places,
            count=len(places),
        )

    async def search_by_intent(
        self,
        *,
        location: str,
        text: str,
        place_type: str | None,
        max_distance_m: float,
        shops: frozenset[str] = frozenset(),
    ) -> list[PlaceItem]:
        """Places that fit a phrase ("romantic restaurant for a dinner date"),
        near a typed area, in Google's relevance order.

        One Text Search, held to one of Google's types unless `place_type` is
        None. The same quality filter as a type search applies (see there for
        `shops`), and anything farther than `max_distance_m` from the area is
        dropped: Text Search only leans towards the area, it does not stay
        inside it. Each place's `intent_rank` is its position in Google's
        answer.
        """
        if not self._settings.use_new_places_api or not hasattr(
            self._provider, "search_by_text"
        ):
            raise FeatureUnavailableError("Intent search needs Places API (New).")
        anchor = await self.resolve_location(location)
        found = await self._provider.search_by_text(
            text=text,
            lat=anchor.lat,
            lng=anchor.lng,
            included_type=place_type,
            bias_radius_m=max_distance_m,
        )
        drop_counts: Counter[str] = Counter()
        kept = self._quality_filter(
            found,
            requested_place_type=place_type or "",
            drop_counts=drop_counts,
            shops=shops,
        )
        places: list[PlaceItem] = []
        for rank, raw in enumerate(dedupe_places(kept)):
            distance = haversine_meters(anchor.lat, anchor.lng, raw.lat, raw.lng)
            if distance > max_distance_m:
                drop_counts["too_far"] += 1
                continue
            places.append(
                PlaceItem(
                    name=tidy_place_name(raw.name),
                    address=raw.address or "",
                    lat=raw.lat,
                    lng=raw.lng,
                    distance_meters=round(distance, 1),
                    rating=raw.rating,
                    user_ratings_total=raw.user_ratings_total,
                    price_level=raw.price_level,
                    price_range_start_inr=raw.price_range_start_inr,
                    price_range_end_inr=raw.price_range_end_inr,
                    business_status=raw.business_status,
                    types=raw.types,
                    primary_type=raw.primary_type,
                    provider_id=raw.provider_id,
                    intent_rank=rank,
                    **_new_api_extras(raw),
                )
            )
        # Counts only: the phrase is ours, but the area may have been typed.
        logger.info(
            "places_intent_search type=%s found=%s kept=%s drops=%s",
            place_type, len(found), len(places), dict(drop_counts),
        )
        return places

    @staticmethod
    def _is_named_venue(place: RawPlace) -> bool:
        """Whether a name-search match can be offered as a quest stop."""
        if not place.provider_id or not place.name:
            return False
        if place.business_status and place.business_status != "OPERATIONAL":
            return False
        place_types = {t.casefold() for t in (place.types or [])}
        if place_types & _NOT_A_VENUE_TYPES:
            return False
        if place_types & _NAME_SEARCH_TYPE_DENYLIST and not place_types & COURT_TYPES:
            return False
        if _NAME_DENYLIST_RE.search(place.name):
            return False
        if "book_store" in place_types and _BOOK_STORE_NAME_DENYLIST_RE.search(place.name):
            return False
        return True

    @staticmethod
    def _query_tokens(query: str) -> list[str]:
        return [t for t in _TOKEN_RE.findall(query.casefold()) if t]

    @classmethod
    def _infer_categories(cls, query: str) -> list[str]:
        out: list[str] = []
        for token in cls._query_tokens(query):
            token = _CATEGORY_ALIASES.get(token, token)
            if token in ALLOWED_NEARBY_TYPES and token not in out:
                out.append(token)
        return out

    @staticmethod
    def _effective_categories(
        request_categories: Iterable[str],
        inferred_categories: list[str],
    ) -> list[str]:
        req = list(request_categories)
        if inferred_categories and frozenset(req) == _DEFAULT_CATEGORY_SET:
            # Preserve query mention order when narrowing default categories.
            return inferred_categories
        return req

    @classmethod
    def _geocode_query(cls, query: str, inferred_categories: list[str]) -> str:
        if not inferred_categories:
            return query
        blocked = set(inferred_categories) | _INTENT_STOPWORDS
        kept = []
        for token in cls._query_tokens(query):
            token = _CATEGORY_ALIASES.get(token, token)
            if token in blocked:
                continue
            kept.append(token)
        if not kept:
            return query
        return " ".join(kept)

    @staticmethod
    def _intent_match_score(place: RawPlace, inferred_categories: list[str]) -> int:
        if not inferred_categories:
            return 0
        place_types = {t.casefold() for t in (place.types or [])}
        name = place.name.casefold()
        score = 0
        for category in inferred_categories:
            if category in place_types:
                score += 3
            if category in name:
                score += 2
        return score

    @staticmethod
    def _popularity_score(place: RawPlace) -> float:
        rating = place.rating or 0.0
        ratings_total = max(0, int(place.user_ratings_total or 0))
        # Dampens viral outliers while still rewarding broad consensus.
        return rating * math.log1p(ratings_total)

    @staticmethod
    def _log_filter_counts(
        *,
        categories: list[str],
        before_count: int,
        after_count: int,
        drop_counts: Counter[str],
    ) -> None:
        counts = {rule: int(drop_counts.get(rule, 0)) for rule in _FILTER_RULES}
        logger.info(
            "places_filter categories=%s before=%s after=%s drops=%s",
            ",".join(categories),
            before_count,
            after_count,
            counts,
        )

    @staticmethod
    def _quality_filter(
        places: Iterable[RawPlace],
        *,
        requested_place_type: str,
        drop_counts: Counter[str],
        shops: frozenset[str] = frozenset(),
    ) -> list[RawPlace]:
        """The places worth offering, out of what Google returned.

        `shops`: a place that mainly is one of these was asked for as such, so
        the rules that keep shops out of an outing are not for it. Google tags
        every bookshop and ice cream parlour `store`.
        """
        strict: list[RawPlace] = []
        for place in places:
            if place.business_status and place.business_status != "OPERATIONAL":
                drop_counts["business_status"] += 1
                continue

            place_types = {t.casefold() for t in (place.types or [])}
            asked_for_shop = (place.primary_type or "").casefold() in shops
            if requested_place_type == "beach":
                if not _is_a_beach(place.name, place_types):
                    drop_counts["not_a_beach"] += 1
                    continue
                # Whatever Google files it under, it was asked for as a beach
                # and is one: the plan's open-air and opening-hours rules go by
                # what a place mainly is.
                place = replace(
                    place,
                    primary_type="beach",
                    types=[*(place.types or []), *(() if "beach" in place_types else ("beach",))],
                )
            if requested_place_type == "sports_complex":
                # Google files real courts under gym, school, finance or store
                # too, so the denylist does not apply. What counts is a court
                # type, and a first type that says shop, gym or school.
                if not place_types & COURT_TYPES:
                    drop_counts["not_a_court"] += 1
                    continue
                if (place.primary_type or "").casefold() in _COURT_NOT_PRIMARY_TYPES:
                    drop_counts["shop_gym_or_school"] += 1
                    continue
            else:
                if place_types & (_TYPE_DENYLIST - (_SHOP_TAGS if asked_for_shop else set())):
                    drop_counts["type_denylist"] += 1
                    continue

                if "store" in place_types and not (
                    asked_for_shop or place_types & _STORE_FOOD_CULTURE_TYPES
                ):
                    drop_counts["store_without_food_culture"] += 1
                    continue

            rating = place.rating if place.rating is not None else 0.0
            ratings_total = int(place.user_ratings_total or 0)

            # `book_store` + `store` co-tag is the Indian-stationery-shop tell.
            # Real bookstores have `book_store` without `store`.
            if (
                not asked_for_shop
                and "book_store" in place_types
                and "store" in place_types
                and (
                    rating < _BOOK_STORE_STATIONERY_MIN_RATING
                    or ratings_total < _BOOK_STORE_STATIONERY_MIN_RATINGS_TOTAL
                )
            ):
                drop_counts["book_store_stationery_combo"] += 1
                continue

            if _NAME_DENYLIST_RE.search(place.name):
                drop_counts["name_denylist"] += 1
                continue

            if (
                not asked_for_shop
                and "book_store" in place_types
                and _BOOK_STORE_NAME_DENYLIST_RE.search(place.name)
            ):
                drop_counts["name_denylist"] += 1
                continue

            if requested_place_type == "park" and _PRIVATE_PARK_NAME_RE.search(place.name):
                drop_counts["name_denylist"] += 1
                continue

            noisy_threshold = _NOISY_TYPE_THRESHOLDS.get(requested_place_type)
            if not asked_for_shop and noisy_threshold is not None and (
                rating < noisy_threshold[0]
                or ratings_total < noisy_threshold[1]
            ):
                drop_counts["noisy_type_higher_bar"] += 1
                continue

            if rating < _MIN_RATING or ratings_total < _MIN_USER_RATINGS_TOTAL:
                drop_counts["strict_quality_bar"] += 1
                continue

            strict.append(place)
        return strict


def _new_api_extras(raw: RawPlace) -> dict[str, object]:
    """The PlaceItem fields that come with a search on Places API (New)."""
    local = raw.price_range_local
    return {
        "price_range_local": (
            {"currency": local[0], "start": local[1], "end": local[2]} if local else None
        ),
        "country": raw.country,
        "phone": raw.phone,
        "website": raw.website,
        "opening_periods": (
            list(raw.opening_periods) if raw.opening_periods is not None else None
        ),
        "utc_offset_minutes": raw.utc_offset_minutes,
    }


def map_provider_error(exc: PlacesProviderError) -> tuple[int, str]:
    if isinstance(exc, LocationNotFoundError):
        return 404, str(exc)
    if isinstance(exc, ProviderAuthError):
        return 503, str(exc)
    if isinstance(exc, ProviderQuotaError):
        return 503, str(exc)
    if isinstance(exc, SearchUnavailableError):
        return 503, str(exc)
    if isinstance(exc, FeatureUnavailableError):
        return 503, str(exc)
    if isinstance(exc, ProviderTimeoutError):
        return 504, str(exc)
    return 502, str(exc)
