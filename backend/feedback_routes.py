"""The team's feedback inbox: what visitors rated and wrote, behind /inbox.

One inbox and one key, shared by the founders. The server holds only the
SHA-256 of the key, in FEEDBACK_INBOX_KEY_HASH; scripts/feedback_key.py makes a
key and its hash. There are no accounts, cookies or passwords.

The key arrives as `Authorization: Bearer <key>`. It must not reach logs or
error reports (main.py turns off the capture of local variables for the
second). With no hash set, nobody gets in.

Messages are whatever visitors typed. They are returned to the people holding
the key and nowhere else, and never logged.

Names come from our own catalogue when the quest is one of ours. Nothing here
calls Google.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import uuid
from typing import Any, Callable, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

import feedback_store
from config import get_settings
from curated_quests import find_quest

router = APIRouter()
logger = logging.getLogger(__name__)

# The most entries one page load reads. One more is asked for, to know whether
# there were others.
INBOX_LIMIT = 500
_MESSAGE_SHOWN_MAX = 2_000

_HASH = re.compile(r"[0-9a-f]{64}")
_NO_STORE = {"Cache-Control": "no-store"}


class InboxPlace(BaseModel):
    place_id: str
    # Only for places in a catalogue quest as we made it; null otherwise.
    name: Optional[str] = None


class InboxEntry(BaseModel):
    feedback_id: str
    created_at: str
    updated_at: str
    rating: int
    message: str
    quest_id: Optional[str] = None
    occasion: Optional[str] = None
    budget: Optional[str] = None
    quest_origin: Optional[str] = None
    quest_title: Optional[str] = None
    # True when it was sent from the journal after an outing. What the person
    # said; not checked. Anything but a stored true, or no field, is false.
    visited: bool = False
    places: list[InboxPlace]


class Inbox(BaseModel):
    total: int
    average: Optional[float] = None
    by_rating: dict[str, int]
    with_message: int
    # How many entries came after an outing.
    visited: int = 0
    # True when there is more feedback than the 500 newest shown here.
    more: bool
    entries: list[InboxEntry]


def _fail(status: int, code: str, message: str, **headers: str) -> HTTPException:
    return HTTPException(
        status_code=status,
        detail={"code": code, "message": message},
        headers={**_NO_STORE, **headers},
    )


def _key_matches(key: str) -> bool:
    """Whether `key` is the one the configured hash was made from. Always does
    the same work, and an unset hash matches nothing, the empty key included."""
    wanted = get_settings().feedback_inbox_key_hash.strip().lower()
    configured = bool(_HASH.fullmatch(wanted))
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    same = hmac.compare_digest(digest, wanted if configured else "0" * 64)
    return configured and same


async def inbox_reader(
    response: Response,
    authorization: Optional[str] = Header(default=None),
) -> None:
    scheme, _, key = (authorization or "").partition(" ")
    key = key.strip()
    if not (scheme.lower() == "bearer" and key and _key_matches(key)):
        raise _fail(
            401,
            "bad_key",
            "This link doesn't work. It may have been replaced with a new one.",
            **{"WWW-Authenticate": "Bearer"},
        )
    response.headers["Cache-Control"] = "no-store"


async def _store_call(function: Callable[..., Any], *args: Any) -> Any:
    """Run a store call off the event loop. A failure is a 503 that logs only
    the kind of error: its text could hold a record."""
    try:
        return await run_in_threadpool(function, *args)
    except Exception as exc:
        logger.error("feedback inbox store failed: %s", type(exc).__name__)
        # Not chained: an error report would carry the original text with it.
        raise _fail(
            503, "unavailable", "The feedback can't be read right now. Try again."
        ) from None


def _text(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value else None


def _entry(
    record: dict[str, Any],
    catalogue: Callable[[str], tuple[Optional[str], dict[str, str]]],
) -> InboxEntry:
    """One stored record as the page shows it. Raises on a record that cannot
    be shown; the caller leaves that one out."""
    rating = record["rating"]
    if isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5:
        raise ValueError("rating")
    quest_id = _text(record.get("quest_id"))
    title, known = catalogue(quest_id) if quest_id else (None, {})
    raw_places = record.get("place_ids")
    place_ids = [p for p in raw_places if isinstance(p, str) and p] if isinstance(raw_places, list) else []
    message = record.get("message")
    return InboxEntry(
        feedback_id=str(record["feedback_id"]),
        created_at=_text(record.get("created_at")) or "",
        updated_at=_text(record.get("updated_at")) or _text(record.get("created_at")) or "",
        rating=rating,
        message=message[:_MESSAGE_SHOWN_MAX] if isinstance(message, str) else "",
        quest_id=quest_id,
        occasion=_text(record.get("occasion")),
        budget=_text(record.get("budget")),
        quest_origin=_text(record.get("quest_origin")),
        quest_title=title,
        visited=record.get("visited") is True,
        places=[InboxPlace(place_id=p, name=known.get(p)) for p in place_ids],
    )


def _catalogue_names(quest_id: str) -> tuple[Optional[str], dict[str, str]]:
    """Our own catalogue's title and place names (by place id) for a quest id,
    or nothing if it is not one of ours."""
    try:
        quest = find_quest(uuid.UUID(quest_id))
    except ValueError:
        return None, {}
    if quest is None:
        return None, {}
    return quest.title, {stop.place.provider_id: stop.place.name for stop in quest.stops}


def _build(records: list[dict[str, Any]]) -> Inbox:
    shown = records[:INBOX_LIMIT]
    cache: dict[str, tuple[Optional[str], dict[str, str]]] = {}

    def catalogue(quest_id: str) -> tuple[Optional[str], dict[str, str]]:
        if quest_id not in cache:
            cache[quest_id] = _catalogue_names(quest_id)
        return cache[quest_id]

    entries: list[InboxEntry] = []
    for record in shown:
        try:
            entries.append(_entry(record, catalogue))
        except Exception:
            # One odd record must not break the page. Nothing from it is logged.
            continue
    summary = feedback_store.summarize([e.model_dump() for e in entries])
    return Inbox(
        total=summary["total"],
        average=summary["average"],
        by_rating={str(rating): count for rating, count in summary["by_rating"].items()},
        with_message=summary["with_message"],
        visited=summary["visited"],
        more=len(records) > INBOX_LIMIT,
        entries=entries,
    )


@router.get(
    "/api/feedback/inbox",
    response_model=Inbox,
    dependencies=[Depends(inbox_reader)],
)
async def get_inbox() -> Inbox:
    records = await _store_call(feedback_store.load_feedback, INBOX_LIMIT + 1)
    return await run_in_threadpool(_build, records)


@router.delete(
    "/api/feedback/inbox/{feedback_id}",
    status_code=204,
    dependencies=[Depends(inbox_reader)],
)
async def delete_inbox_entry(feedback_id: str = Path(max_length=64)) -> Response:
    """Deletes one entry for good. 204 also when it was already gone, so two
    people deleting the same one see no error."""
    try:
        wanted = str(uuid.UUID(feedback_id))
    except ValueError:
        raise _fail(422, "bad_id", "That isn't a feedback id.") from None
    await _store_call(feedback_store.delete_feedback, wanted)
    return Response(status_code=204, headers=_NO_STORE)
