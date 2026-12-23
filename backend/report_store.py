"""Reports of shared quests and creator pages.

Why this exists: visitors can share quests and make public creator pages with
words they wrote, so there has to be a way for anyone to say "this should not
be here", and for us to act on it. The team reads reports in the private inbox
(feedback_routes.py) and can take the quest or page down from there.

What is stored: the report's id (made by the page), whether it is about a quest
or a page, the quest's short id or the page's handle, the reason, the message
the person chose to write, when it was first sent, and when the thing it points
at was taken down (empty until then). Nothing about the sender: no IP address,
no user agent. The message is free text, so it is never logged.

One record per report_id. Posting the same id again replaces the kind, target,
reason and message; the first created_at is kept. The take-down time is kept
too, unless the report now points at something else.

Storage follows the feedback store: the same SQLite file locally, the same
Firestore database on Cloud Run (QUEST_STORE_BACKEND).

All functions are synchronous; call them from async routes via
fastapi.concurrency.run_in_threadpool.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from typing import Any

import quest_store
from models import ContentReport

REPORTS_COLLECTION = "content_reports"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS content_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_id TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    target TEXT NOT NULL,
    reason TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL,
    taken_down_at TEXT
)
"""

# Column order for inserts and reads; `id` is SQLite's own.
_FIELDS = (
    "report_id",
    "kind",
    "target",
    "reason",
    "message",
    "created_at",
    "taken_down_at",
)


def _record(report: ContentReport) -> dict[str, Any]:
    """The stored form of a report. Every key here is listed in _FIELDS;
    adding one is a decision about what we keep."""
    return {
        "report_id": str(report.report_id),
        "kind": report.kind.value,
        "target": report.target,
        "reason": report.reason.value,
        "message": report.message,
        "created_at": quest_store._now_iso(),
        "taken_down_at": None,
    }


def _merge(record: dict[str, Any], earlier: dict[str, Any] | None) -> dict[str, Any]:
    """A new post over an earlier one with the same id: keep when it was first
    sent, and the take-down if it still points at the same thing."""
    if earlier is None:
        return record
    record["created_at"] = earlier.get("created_at") or record["created_at"]
    if earlier.get("kind") == record["kind"] and earlier.get("target") == record["target"]:
        record["taken_down_at"] = earlier.get("taken_down_at")
    return record


def _connect() -> sqlite3.Connection:
    conn = quest_store._connect()
    conn.execute(_SCHEMA)
    return conn


def _plain(record: dict[str, Any]) -> dict[str, Any]:
    return {field: record.get(field) for field in _FIELDS}


def _document(report_id: str):
    return quest_store.firestore_client().collection(REPORTS_COLLECTION).document(report_id)


def save_report(report: ContentReport) -> None:
    """Persist a report, replacing any earlier post with the same id."""
    record = _record(report)
    if quest_store._backend() == "firestore":
        doc = _document(record["report_id"])
        earlier = doc.get()
        doc.set(_merge(record, earlier.to_dict() if earlier.exists else None))
        return
    with closing(_connect()) as conn, conn:
        row = conn.execute(
            f"SELECT {', '.join(_FIELDS)} FROM content_reports WHERE report_id = ?",
            (record["report_id"],),
        ).fetchone()
        record = _merge(record, dict(row) if row else None)
        updates = ", ".join(
            f"{field} = excluded.{field}" for field in _FIELDS if field != "report_id"
        )
        conn.execute(
            f"INSERT INTO content_reports ({', '.join(_FIELDS)})"
            f" VALUES ({', '.join('?' for _ in _FIELDS)})"
            f" ON CONFLICT(report_id) DO UPDATE SET {updates}",
            tuple(record[field] for field in _FIELDS),
        )


def get_report(report_id: str) -> dict[str, Any] | None:
    """One stored report, or None."""
    if quest_store._backend() == "firestore":
        snap = _document(report_id).get()
        return _plain(snap.to_dict()) if snap.exists else None
    with closing(_connect()) as conn, conn:
        row = conn.execute(
            f"SELECT {', '.join(_FIELDS)} FROM content_reports WHERE report_id = ?",
            (report_id,),
        ).fetchone()
    return dict(row) if row else None


def load_reports(limit: int | None = None) -> list[dict[str, Any]]:
    """Stored reports, newest first by created_at. With a limit, the store
    itself is asked for only that many, so a spammed collection cannot make a
    page read everything."""
    if quest_store._backend() == "firestore":
        collection = quest_store.firestore_client().collection(REPORTS_COLLECTION)
        if limit is not None:
            from google.cloud import firestore

            collection = collection.order_by(
                "created_at", direction=firestore.Query.DESCENDING
            ).limit(limit)
        records = [_plain(doc.to_dict()) for doc in collection.stream()]
        records.sort(key=lambda record: record.get("created_at") or "", reverse=True)
        return records
    query = (
        f"SELECT {', '.join(_FIELDS)} FROM content_reports"
        " ORDER BY created_at DESC, id DESC"
    )
    params: tuple[int, ...] = ()
    if limit is not None:
        query += " LIMIT ?"
        params = (max(limit, 0),)
    with closing(_connect()) as conn, conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(row) for row in rows]


def delete_report(report_id: str) -> bool:
    """Remove one report for good. True if it was there."""
    if quest_store._backend() == "firestore":
        doc = _document(report_id)
        existed = doc.get().exists
        if existed:
            doc.delete()
        return existed
    with closing(_connect()) as conn, conn:
        cursor = conn.execute("DELETE FROM content_reports WHERE report_id = ?", (report_id,))
        return cursor.rowcount > 0


def mark_taken_down(report_id: str) -> bool:
    """Record that what the report points at was taken down. The first time is
    kept. False when there is no such report."""
    now = quest_store._now_iso()
    if quest_store._backend() == "firestore":
        doc = _document(report_id)
        snap = doc.get()
        if not snap.exists:
            return False
        record = _plain(snap.to_dict())
        if not record.get("taken_down_at"):
            record["taken_down_at"] = now
            doc.set(record)
        return True
    with closing(_connect()) as conn, conn:
        cursor = conn.execute(
            "UPDATE content_reports SET taken_down_at = COALESCE(taken_down_at, ?)"
            " WHERE report_id = ?",
            (now, report_id),
        )
        return cursor.rowcount > 0
