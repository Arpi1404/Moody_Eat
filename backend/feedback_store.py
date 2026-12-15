"""Ratings and messages people leave on a quest.

Why this exists: the thumbs vote on the quest page only ever reached the
analytics tool, so an ad blocker or Do Not Track lost it while the visitor was
still told thanks. This is our own copy, and it also carries the few words
someone chose to write, which a count never can.

What is stored: the rating (1 to 5), the message, when it was first and last
sent, the quest's id, the occasion and budget, how the quest was made, the
Google place ids in stop order, and whether the person said they had been
(`visited`: the rating came after an outing, from the "Also send this to
MoodyEat" box in their journal; we do not check it). Nothing about the person:
no IP address, no title, no place names, no coordinates. The message is free
text and can hold whatever its writer typed, so it is never logged and never
sent to error reporting.

Records written before `visited` existed have no such field and read as
false everywhere. SQLite tables made by the earlier version gain the column
the first time they are opened.

One record per feedback_id. The browser sends the rating on the first tap and
the whole state again, with the same id, when a message is added or the rating
changes: each post replaces the last, and the first created_at is kept.

What it is not, yet: an input to ranking. Anyone can post to the endpoint, so
before these ratings influence what people are shown they need a guard against
one source rating many times (see HANDOFF.md).

Storage follows the swap log: the same SQLite file locally, the same Firestore
database on Cloud Run (QUEST_STORE_BACKEND).

All functions are synchronous; call them from async routes via
fastapi.concurrency.run_in_threadpool.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections import Counter
from contextlib import closing
from typing import Any

import quest_store
from models import QuestFeedback

FEEDBACK_COLLECTION = "quest_feedback"
SCHEMA_VERSION = 2

_SCHEMA = """
CREATE TABLE IF NOT EXISTS quest_feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    feedback_id TEXT NOT NULL UNIQUE,
    v INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    rating INTEGER NOT NULL,
    message TEXT NOT NULL,
    quest_id TEXT NOT NULL,
    occasion TEXT NOT NULL,
    budget TEXT NOT NULL,
    quest_origin TEXT,
    place_ids TEXT NOT NULL,
    visited INTEGER NOT NULL DEFAULT 0
)
"""

# Column order for inserts and reads; `id` is SQLite's own.
_FIELDS = (
    "v",
    "feedback_id",
    "created_at",
    "updated_at",
    "rating",
    "message",
    "quest_id",
    "occasion",
    "budget",
    "quest_origin",
    "place_ids",
    "visited",
)

# What a later post for the same feedback_id replaces. Not created_at.
_REPLACED = tuple(f for f in _FIELDS if f not in ("feedback_id", "created_at"))


def _record(feedback: QuestFeedback) -> dict[str, Any]:
    """The stored form of a piece of feedback. Every key here is listed in
    _FIELDS; adding one is a decision about what we keep, so the tests pin the
    exact set."""
    now = quest_store._now_iso()
    return {
        "v": SCHEMA_VERSION,
        "feedback_id": str(feedback.feedback_id),
        "created_at": now,
        "updated_at": now,
        "rating": feedback.rating,
        "message": feedback.message,
        "quest_id": str(feedback.quest_id),
        "occasion": feedback.occasion.value,
        "budget": feedback.budget.value,
        "quest_origin": feedback.quest_origin,
        "place_ids": list(feedback.place_ids),
        "visited": feedback.visited,
    }


_migrate_lock = threading.Lock()


def _ensure_table(conn: sqlite3.Connection) -> None:
    """Create the table, or bring one made by an earlier version up to date
    (the `visited` column, false for the rows already there). Safe when two
    threads or processes get here at once: the one that loses the race to add
    the column finds it already there."""
    conn.execute(_SCHEMA)
    with _migrate_lock:
        if _has_visited(conn):
            return
        try:
            conn.execute(
                "ALTER TABLE quest_feedback ADD COLUMN visited INTEGER NOT NULL DEFAULT 0"
            )
        except sqlite3.OperationalError:
            # Another connection added it between the check and now.
            if not _has_visited(conn):
                raise


def _has_visited(conn: sqlite3.Connection) -> bool:
    return any(row[1] == "visited" for row in conn.execute("PRAGMA table_info(quest_feedback)"))


def save_feedback(feedback: QuestFeedback) -> None:
    """Persist feedback, replacing any earlier post with the same id. The
    original created_at is kept."""
    record = _record(feedback)
    if quest_store._backend() == "firestore":
        doc = (
            quest_store.firestore_client()
            .collection(FEEDBACK_COLLECTION)
            .document(record["feedback_id"])
        )
        earlier = doc.get()
        if earlier.exists:
            record["created_at"] = (earlier.to_dict() or {}).get("created_at") or record["created_at"]
        doc.set(record)
        return
    row = {**record, "place_ids": json.dumps(record["place_ids"]), "visited": int(record["visited"])}
    updates = ", ".join(f"{field} = excluded.{field}" for field in _REPLACED)
    with closing(quest_store._connect()) as conn, conn:
        _ensure_table(conn)
        conn.execute(
            f"INSERT INTO quest_feedback ({', '.join(_FIELDS)})"
            f" VALUES ({', '.join('?' for _ in _FIELDS)})"
            f" ON CONFLICT(feedback_id) DO UPDATE SET {updates}",
            tuple(row[field] for field in _FIELDS),
        )


def summarize(entries: list[dict[str, Any]], low_only: bool = False) -> dict[str, Any]:
    """Counts over the feedback, optionally for ratings 1 and 2 only. `visited`
    counts the entries that came after an outing; an entry with no such field
    does not."""
    if low_only:
        entries = [entry for entry in entries if entry["rating"] <= 2]
    ratings = [entry["rating"] for entry in entries]
    return {
        "total": len(entries),
        "by_rating": {rating: Counter(ratings).get(rating, 0) for rating in range(1, 6)},
        "average": round(sum(ratings) / len(ratings), 2) if ratings else None,
        "with_message": sum(1 for entry in entries if entry.get("message")),
        "visited": sum(1 for entry in entries if entry.get("visited") is True),
    }


def _read_visited(record: dict[str, Any]) -> dict[str, Any]:
    """A Firestore record as a bool-valued `visited`: absent (written before
    the field existed) or anything but a stored true is false."""
    record["visited"] = record.get("visited") is True
    return record


def load_feedback(limit: int | None = None) -> list[dict[str, Any]]:
    """Stored records, newest first by created_at. Without a limit that is
    every record, which is for reports and not for request paths. With one, the
    store itself is asked for only that many, so a spammed collection cannot
    make a page read everything."""
    if quest_store._backend() == "firestore":
        collection = quest_store.firestore_client().collection(FEEDBACK_COLLECTION)
        if limit is not None:
            from google.cloud import firestore

            collection = collection.order_by(
                "created_at", direction=firestore.Query.DESCENDING
            ).limit(limit)
        records = [_read_visited(doc.to_dict()) for doc in collection.stream()]
        records.sort(key=lambda record: record.get("created_at") or "", reverse=True)
        return records
    query = (
        f"SELECT {', '.join(_FIELDS)} FROM quest_feedback"
        " ORDER BY created_at DESC, id DESC"
    )
    params: tuple[int, ...] = ()
    if limit is not None:
        query += " LIMIT ?"
        params = (max(limit, 0),)
    with closing(quest_store._connect()) as conn, conn:
        _ensure_table(conn)
        rows = conn.execute(query, params).fetchall()
    return [
        {**dict(row), "place_ids": json.loads(row["place_ids"]), "visited": bool(row["visited"])}
        for row in rows
    ]


def delete_feedback(feedback_id: str) -> bool:
    """Remove one piece of feedback for good. True if it was there."""
    if quest_store._backend() == "firestore":
        doc = (
            quest_store.firestore_client()
            .collection(FEEDBACK_COLLECTION)
            .document(feedback_id)
        )
        existed = doc.get().exists
        if existed:
            doc.delete()
        return existed
    with closing(quest_store._connect()) as conn, conn:
        _ensure_table(conn)
        cursor = conn.execute(
            "DELETE FROM quest_feedback WHERE feedback_id = ?", (feedback_id,)
        )
        return cursor.rowcount > 0
