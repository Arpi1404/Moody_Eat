"""Simple sliding-window rate limiter for protecting upstream quotas."""

from __future__ import annotations

import ipaddress
import math
import re
import time
from collections import deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from config import get_settings


# Callers with nothing left in their window are swept out once a table holds
# this many, so it cannot grow for as long as the process lives.
_SWEEP_AT = 5_000


class _SlidingWindowLimiter:
    def __init__(self, max_requests: int, window_seconds: float) -> None:
        self._max = max_requests
        self._window = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._sweep_at = _SWEEP_AT

    def retry_after(self, client_id: str) -> int:
        """Whole seconds until this caller has room again, 0 if it has some
        now. Counts nothing against the caller.
        """
        now = time.monotonic()
        dq = self._recent(client_id, now - self._window)
        if dq is None or len(dq) < self._max:
            return 0
        return max(1, math.ceil(dq[0] + self._window - now))

    def record(self, client_id: str) -> None:
        now = time.monotonic()
        cutoff = now - self._window
        dq = self._recent(client_id, cutoff)
        if dq is None:
            if len(self._hits) >= self._sweep_at:
                self._forget_idle(cutoff)
            dq = self._hits[client_id] = deque()
        dq.append(now)

    def is_allowed(self, client_id: str) -> bool:
        if self.retry_after(client_id):
            return False
        self.record(client_id)
        return True

    def _recent(self, client_id: str, cutoff: float) -> deque[float] | None:
        """The caller's hits still in the window. Forgets a caller with none."""
        dq = self._hits.get(client_id)
        if dq is not None:
            while dq and dq[0] < cutoff:
                dq.popleft()
            if not dq:
                del self._hits[client_id]
                return None
        return dq

    def _forget_idle(self, cutoff: float) -> None:
        idle = [c for c, hits in self._hits.items() if not hits or hits[-1] < cutoff]
        for client_id in idle:
            del self._hits[client_id]
        # If most callers are still active, wait for the table to double before
        # looking again, so that a busy minute is not spent sweeping.
        self._sweep_at = max(_SWEEP_AT, 2 * len(self._hits))


_limiters: dict[str, tuple[int, _SlidingWindowLimiter]] = {}


def _get_limiter(
    name: str, max_requests: int, window_seconds: float = 60.0
) -> _SlidingWindowLimiter:
    state = _limiters.get(name)
    if state is None or state[0] != max_requests:
        state = (max_requests, _SlidingWindowLimiter(max_requests, window_seconds))
        _limiters[name] = state
    return state[1]


# Swapping or adding a stop is a paid places search too. These paths carry a
# quest id and a stop number, so they are matched by shape, not listed below.
_STOP_SEARCH_PATH = re.compile(r"/api/quest/[^/]+/stop/[^/]+/(?:alternatives|additions)")


def _is_stop_search(method: str, path: str) -> bool:
    return method == "POST" and _STOP_SEARCH_PATH.fullmatch(path) is not None


# The creator's own routes, each opened with the key from their manage link,
# and the public page, which writes a view count to the store on every load.
_CREATOR_KEY_PREFIX = "/api/creator/"
_CREATOR_PAGE_PATH = re.compile(r"/api/creators/[^/]+")
# The team's feedback inbox, opened with the key in its private link. The
# visitor's own POST to /api/quest/feedback is not under this prefix.
_FEEDBACK_INBOX_PREFIX = "/api/feedback/"
# A group vote: looking at one, and voting in it or ending it.
_VOTE_PATH = re.compile(r"/api/vote/[^/]+(/ballot|/close)?")


# Endpoints that spend money (Google or the model API) or write to disk, and
# the allowance each one counts against. Location suggestions fire every few
# keystrokes, so they are counted apart from searches.
_SEARCH_BUCKET = "search"
_SUGGEST_BUCKET = "suggest"
_SWAP_LOG_BUCKET = "swap_log"
_FEEDBACK_BUCKET = "feedback"
_REPORT_BUCKET = "report"
_GENERATE_BUCKET = "generate"
_PHOTO_BUCKET = "photo"
_BLURBS_BUCKET = "blurbs"
_NAME_SEARCH_BUCKET = "name_search"
_CREATOR_KEY_BUCKET = "creator_key"
_CREATOR_PAGE_BUCKET = "creator_page"
_FEEDBACK_INBOX_BUCKET = "feedback_inbox"
_VOTE_START_BUCKET = "vote_start"
_VOTE_CAST_BUCKET = "vote_cast"
_VOTE_SEE_BUCKET = "vote_see"
_LIMITED_ENDPOINTS = {
    ("POST", "/api/quest/generate"): _GENERATE_BUCKET,
    ("GET", "/api/places/photo"): _PHOTO_BUCKET,
    ("POST", "/api/places/blurbs"): _BLURBS_BUCKET,
    ("POST", "/api/places/search"): _NAME_SEARCH_BUCKET,
    ("POST", "/api/places/nearby"): _SEARCH_BUCKET,
    ("POST", "/api/quest/store"): _SEARCH_BUCKET,
    ("GET", "/api/places/autocomplete"): _SUGGEST_BUCKET,
    ("GET", "/api/places/autocomplete/location"): _SUGGEST_BUCKET,
    ("POST", "/api/quest/swap-log"): _SWAP_LOG_BUCKET,
    ("POST", "/api/quest/feedback"): _FEEDBACK_BUCKET,
    ("POST", "/api/report"): _REPORT_BUCKET,
    ("POST", "/api/vote"): _VOTE_START_BUCKET,
}

# Nobody confirms more than a few swaps a minute, so the swap log gets a
# small allowance of its own: a script posting to it cannot fill the log
# quickly, and cannot use up a real person's allowance for searches either.
_SWAP_LOG_MAX_PER_MINUTE = 20

# Feedback is a rating, then perhaps a message, then perhaps a changed mind: a
# handful of posts for a quest. Twenty a minute is room for quick taps across
# the faces, and the hourly number keeps a script from filling the collection.
_FEEDBACK_MAX_PER_MINUTE = 20
_FEEDBACK_MAX_PER_HOUR = 60

# A person reports one thing, perhaps two. The hourly number keeps a script
# from filling the team's inbox, which shows only the newest 200.
_REPORT_MAX_PER_MINUTE = 10
_REPORT_MAX_PER_HOUR = 30

# One generated quest is 8 to 15 or more billed Google calls.
_GENERATE_MAX_PER_MINUTE = 10
# Each blurbs request is a call to the model API.
_BLURBS_MAX_PER_MINUTE = 20
# Every search by name is a billed Text Search (plus a geocode when the area
# was typed) and nobody needs many a minute.
_NAME_SEARCH_MAX_PER_MINUTE = 20
# Both bound the store reads and writes one caller can cause.
_CREATOR_KEY_MAX_PER_MINUTE = 60
_CREATOR_PAGE_MAX_PER_MINUTE = 60
_FEEDBACK_INBOX_MAX_PER_MINUTE = 60
# Each new vote stores up to three plans.
_VOTE_START_MAX_PER_MINUTE = 10
_VOTE_START_MAX_PER_HOUR = 30
# A phone network puts many phones behind one address, so a whole group can
# count as one caller here. What one browser may do in one vote is limited in
# vote_store.py.
_VOTE_CAST_MAX_PER_MINUTE = 60
_VOTE_CAST_MAX_PER_HOUR = 300
# A page asks for many photos at once (curated cards, stops, swap options), so
# this one is above the general allowance on purpose.
_PHOTO_MAX_PER_MINUTE = 120
# So is this one: an open vote asks again a few times a minute, on every phone
# in the group.
_VOTE_SEE_MAX_PER_MINUTE = 120

# Buckets held below the general allowance (PLACES_RATE_LIMIT_PER_MINUTE).
_CEILINGS = {
    _SWAP_LOG_BUCKET: _SWAP_LOG_MAX_PER_MINUTE,
    _FEEDBACK_BUCKET: _FEEDBACK_MAX_PER_MINUTE,
    _REPORT_BUCKET: _REPORT_MAX_PER_MINUTE,
    _GENERATE_BUCKET: _GENERATE_MAX_PER_MINUTE,
    _BLURBS_BUCKET: _BLURBS_MAX_PER_MINUTE,
    _NAME_SEARCH_BUCKET: _NAME_SEARCH_MAX_PER_MINUTE,
    _CREATOR_KEY_BUCKET: _CREATOR_KEY_MAX_PER_MINUTE,
    _CREATOR_PAGE_BUCKET: _CREATOR_PAGE_MAX_PER_MINUTE,
    _FEEDBACK_INBOX_BUCKET: _FEEDBACK_INBOX_MAX_PER_MINUTE,
    _VOTE_START_BUCKET: _VOTE_START_MAX_PER_MINUTE,
    _VOTE_CAST_BUCKET: _VOTE_CAST_MAX_PER_MINUTE,
}

# A per-minute number alone still lets one address make 14,400 quests a day,
# so these buckets have an hourly ceiling as well. A request must pass both.
_HOURLY_CEILINGS = {
    _GENERATE_BUCKET: 40,
    _FEEDBACK_BUCKET: _FEEDBACK_MAX_PER_HOUR,
    _REPORT_BUCKET: _REPORT_MAX_PER_HOUR,
    _VOTE_START_BUCKET: _VOTE_START_MAX_PER_HOUR,
    _VOTE_CAST_BUCKET: _VOTE_CAST_MAX_PER_HOUR,
}

# Wrong creator keys, and wrong inbox keys, each counted on its own. A key is
# always checked first, so a working one is never refused for them: only a
# caller's further wrong ones get a different answer.
_BAD_KEYS_MAX = 10
_BAD_KEYS_WINDOW_SECONDS = 600.0


def _allowance(bucket: str, settings) -> int:
    """Requests per minute one client may make against `bucket`."""
    if bucket == _SUGGEST_BUCKET:
        return settings.suggest_rate_limit_per_minute
    if bucket == _PHOTO_BUCKET:
        return _PHOTO_MAX_PER_MINUTE
    if bucket == _VOTE_SEE_BUCKET:
        return _VOTE_SEE_MAX_PER_MINUTE
    general = settings.rate_limit_per_minute
    return min(general, _CEILINGS.get(bucket, general))


_UNPARSABLE = "unparsable"


def _caller_key(address: str) -> str | None:
    """An address as the limits count it, or None if it is not an address."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return None
    if ip.version == 4:
        return str(ip)
    if ip.ipv4_mapped is not None:
        return str(ip.ipv4_mapped)
    # One phone or home line holds a whole /64, so a limit on single addresses
    # is evaded by moving to the next one.
    return str(ipaddress.IPv6Network((int(ip) >> 64 << 64, 64)))


def _client_id(request: Request) -> str:
    """Who a request counts against. Every limit uses this.

    Production is Cloud Run, called directly on its run.app address. Google's
    front end keeps whatever X-Forwarded-For the caller sent and appends the
    address it saw, so the LAST entry is the only one a caller cannot write.
    With a load balancer in front, the balancer appends an address too, and
    the caller becomes the second entry from the end.

    request.client is used only when there is no such header at all (local
    runs and tests). The Dockerfile starts uvicorn with --proxy-headers
    --forwarded-allow-ips='*', which fills it from the FIRST entry, the one
    the caller writes. So a header whose last entry is not an address counts
    against one fixed id.
    """
    values = request.headers.getlist("x-forwarded-for")
    if values:
        entries = [entry.strip() for entry in ",".join(values).split(",")]
        last = next((entry for entry in reversed(entries) if entry), "")
        return _caller_key(last) or _UNPARSABLE
    peer = request.client.host if request.client else ""
    if not peer:
        return "unknown"
    return _caller_key(peer) or peer


def _limiters_for(bucket: str, max_rpm: int) -> list[_SlidingWindowLimiter]:
    limiters = [_get_limiter(bucket, max_rpm)]
    if bucket in _HOURLY_CEILINGS:
        limiters.append(
            _get_limiter(f"{bucket}_hour", _HOURLY_CEILINGS[bucket], 3600.0)
        )
    return limiters


def _bucket_for(method: str, path: str) -> str | None:
    if _is_stop_search(method, path):
        return _SEARCH_BUCKET
    if path.startswith(_CREATOR_KEY_PREFIX):
        return _CREATOR_KEY_BUCKET
    if path.startswith(_FEEDBACK_INBOX_PREFIX):
        return _FEEDBACK_INBOX_BUCKET
    if method == "GET" and _CREATOR_PAGE_PATH.fullmatch(path):
        return _CREATOR_PAGE_BUCKET
    vote = _VOTE_PATH.fullmatch(path)
    if vote and method == ("POST" if vote[1] else "GET"):
        return _VOTE_CAST_BUCKET if vote[1] else _VOTE_SEE_BUCKET
    return _LIMITED_ENDPOINTS.get((method, path))


def _count_bad_key(
    caller: str, refused: Response, counter: str = "bad_creator_key"
) -> Response:
    """Count a key the route turned away (401). Once a caller has sent too
    many, its further wrong keys are told to wait. Nothing else changes.
    """
    failures = _get_limiter(counter, _BAD_KEYS_MAX, _BAD_KEYS_WINDOW_SECONDS)
    wait = failures.retry_after(caller)
    if not wait:
        failures.record(caller)
        return refused
    return JSONResponse(
        status_code=429,
        content={
            "detail": {
                "code": "too_many",
                "message": "Too many tries with a link that doesn't work. "
                "Wait a few minutes.",
            },
            "retry_after_seconds": wait,
        },
        # Harmless on a creator route, and wanted on the inbox's.
        headers={"Cache-Control": "no-store"},
    )


class NearbyPlacesRateLimitMiddleware(BaseHTTPMiddleware):
    """Apply per-client rate limiting to quota- and disk-spending endpoints."""

    async def dispatch(self, request: Request, call_next) -> Response:
        settings = get_settings()
        if not settings.rate_limit_enabled or settings.rate_limit_per_minute <= 0:
            return await call_next(request)
        bucket = _bucket_for(request.method, request.url.path)
        if bucket is None:
            return await call_next(request)
        max_rpm = _allowance(bucket, settings)
        if max_rpm <= 0:
            return await call_next(request)

        caller = _client_id(request)
        limiters = _limiters_for(bucket, max_rpm)
        # Every ceiling is asked before any of them counts the request, so a
        # refused request uses up nothing and trying again never lengthens the
        # wait. Nothing is awaited in between.
        wait = max(limiter.retry_after(caller) for limiter in limiters)
        if wait:
            return JSONResponse(
                status_code=429,
                content={
                    "detail": "Rate limit exceeded. Try again later.",
                    "retry_after_seconds": wait,
                },
                headers=(
                    {"Cache-Control": "no-store"}
                    if bucket == _FEEDBACK_INBOX_BUCKET
                    else None
                ),
            )
        for limiter in limiters:
            limiter.record(caller)
        response = await call_next(request)
        if bucket == _CREATOR_KEY_BUCKET and response.status_code == 401:
            return _count_bad_key(caller, response)
        if bucket == _FEEDBACK_INBOX_BUCKET and response.status_code == 401:
            return _count_bad_key(caller, response, "bad_inbox_key")
        return response
