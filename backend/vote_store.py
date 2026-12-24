"""Store for group votes: two or three plans behind one link (/v/<code>). Each
friend picks one, and the plan with the most votes becomes the plan.

There are no accounts. A browser that votes makes up a random secret for that
one vote and sends it along. Only a hash of it is kept, as the key of that
browser's single ballot, so a second tap moves its vote and never adds one.
The browser that made the vote is known the same way, and it alone can end the
vote early. Nothing else about anybody is stored: no address, no phone number,
no IP. A name is there only when a voter typed one.

The plans are ordinary shared quests (quest_store.py); a vote holds their ids.
Everything about a vote is deleted KEEP_DAYS after it closes: at the next new
vote, or sooner where Firestore has an expiry rule on `expires_at`.

Same two backends as quest_store (QUEST_STORE_BACKEND): a table in the same
SQLite file, or a Firestore collection with one document per vote.

All functions are synchronous; call them from async routes via
fastapi.concurrency.run_in_threadpool.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import random
import sqlite3
import time
from collections.abc import Callable, Collection
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import quest_store

logger = logging.getLogger(__name__)

VOTES_COLLECTION = "group_votes"

# A group chat, with room to spare.
MAX_BALLOTS = 40
# Changing your mind is fine. This is where it stops being a person.
MAX_CHANGES = 30
KEEP_DAYS = 30

# How often a ballot is tried again when others land at the same moment.
_TRIES = 8
# Old votes cleared away each time a new one is made.
_SWEEP_LIMIT = 20

_SCHEMA = """
CREATE TABLE IF NOT EXISTS group_votes (
    code TEXT PRIMARY KEY,
    vote_json TEXT NOT NULL,
    expires_at TEXT NOT NULL
)
"""


class VoteGone(Exception):
    """No such vote, or it was deleted for its age."""


class VoteClosed(Exception):
    pass


class VoteFull(Exception):
    pass


class TooManyChanges(Exception):
    pass


class NotTheMaker(Exception):
    """Only the browser that made a vote can end it."""


class NoSuchPlan(Exception):
    pass


class VoteBusy(Exception):
    """Too many ballots at the same moment. Trying again works."""


@dataclass(frozen=True)
class Ballot:
    choice: int
    name: str
    # When this choice was made. Adding a name does not move it.
    at: datetime
    changes: int


@dataclass(frozen=True)
class Vote:
    code: str
    quest_ids: tuple[str, ...]
    # The day all its plans are for, when they agree on one.
    day: date | None
    closes_at: datetime
    # What its maker went with, when they ended it early.
    picked: int | None
    maker: str
    ballots: dict[str, Ballot]
    expires_at: datetime

    def is_closed(self) -> bool:
        return self.picked is not None or _now() >= self.closes_at

    def ballot_of(self, secret: str) -> Ballot | None:
        return self.ballots.get(_device(self.code, secret))

    def is_maker(self, secret: str) -> bool:
        return hmac.compare_digest(_device(self.code, secret), self.maker)


def winning_choice(vote: Vote, standing: Collection[int]) -> int | None:
    """Which plan won, out of those that can still be opened (`standing`).

    The maker's pick if there is one, else the most votes. A tie goes to the
    plan that reached its number first, and a vote nobody cast one in goes to
    the plan its maker put first. None when no plan is left standing.
    """
    if vote.picked in standing:
        return vote.picked

    def rank(choice: int) -> tuple:
        times = [b.at for b in vote.ballots.values() if b.choice == choice]
        return (-len(times), max(times, default=vote.closes_at), choice)

    return min(standing, key=rank, default=None)


# --- What the API uses ------------------------------------------------------


def make_vote(
    quest_ids: list[str], *, day: date | None, closes_at: datetime, secret: str
) -> Vote:
    record = {
        "quest_ids": quest_ids,
        "day": day.isoformat() if day else None,
        "closes_at": closes_at,
        "picked": None,
        "ballots": {},
        "expires_at": closes_at + timedelta(days=KEEP_DAYS),
    }
    create = _firestore_create if _firestore() else _sqlite_create
    while True:
        code = quest_store._new_short_id()
        record["maker"] = _device(code, secret)
        if create(code, record):
            break  # else the code is taken: pick another
    _sweep()
    return _from_record(code, record)


def get_vote(code: str) -> Vote | None:
    record = _firestore_get(code) if _firestore() else _sqlite_get(code)
    if record is None:
        return None
    vote = _from_record(code, record)
    return None if _now() >= vote.expires_at else vote


def cast_ballot(code: str, secret: str, choice: int, name: str | None = None) -> Vote:
    """Put this browser's one vote on a plan, or move it there. `name` None
    leaves the name as it is and "" takes it off. Raises VoteGone, VoteClosed,
    NoSuchPlan, VoteFull, TooManyChanges or VoteBusy."""

    def change(vote: Vote) -> dict:
        if vote.is_closed():
            raise VoteClosed
        if choice >= len(vote.quest_ids):
            raise NoSuchPlan
        mine = vote.ballot_of(secret)
        if mine is None:
            if len(vote.ballots) >= MAX_BALLOTS:
                raise VoteFull
            ballot = Ballot(choice=choice, name=name or "", at=_now(), changes=0)
        else:
            ballot = Ballot(
                choice=choice,
                name=mine.name if name is None else name,
                at=mine.at if choice == mine.choice else _now(),
                changes=mine.changes + 1,
            )
            if (ballot.choice, ballot.name) == (mine.choice, mine.name):
                return {}
            if mine.changes >= MAX_CHANGES:
                raise TooManyChanges
        ballots = {**vote.ballots, _device(code, secret): ballot}
        return {"ballots": {device: dict(vars(b)) for device, b in ballots.items()}}

    return _change(code, change)


def close_vote(code: str, secret: str, choice: int) -> Vote:
    """End a vote early on the plan its maker goes with. Asking again for the
    same plan is fine. Raises VoteGone, NotTheMaker, VoteClosed, NoSuchPlan or
    VoteBusy."""

    def change(vote: Vote) -> dict:
        if not vote.is_maker(secret):
            raise NotTheMaker
        if vote.picked is not None and vote.picked == choice:
            return {}
        if vote.is_closed():
            raise VoteClosed
        if choice >= len(vote.quest_ids):
            raise NoSuchPlan
        return {"picked": choice, "expires_at": _now() + timedelta(days=KEEP_DAYS)}

    return _change(code, change)


def delete_vote(code: str) -> None:
    """Delete a vote with every name in it. Its plans keep their own links."""
    if _firestore():
        _document(code).delete()
    else:
        with closing(_connect()) as conn, conn:
            conn.execute("DELETE FROM group_votes WHERE code = ?", (code,))


# --- Both stores ------------------------------------------------------------


# Given a vote as it stands, the fields of its record to write: none when
# there is nothing to change.
_Change = Callable[[Vote], dict]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _firestore() -> bool:
    return quest_store._backend() == "firestore"


def _device(code: str, secret: str) -> str:
    """What is stored in place of a browser's secret. The code is part of it,
    so nothing can tie a browser's ballots in two votes together."""
    return hashlib.sha256(f"{code}:{secret}".encode("utf-8")).hexdigest()


def _from_record(code: str, record: dict) -> Vote:
    return Vote(
        code=code,
        quest_ids=tuple(record["quest_ids"]),
        day=date.fromisoformat(record["day"]) if record["day"] else None,
        closes_at=record["closes_at"],
        picked=record["picked"],
        maker=record["maker"],
        ballots={device: Ballot(**b) for device, b in record["ballots"].items()},
        expires_at=record["expires_at"],
    )


def _change(code: str, change: _Change) -> Vote:
    def on_record(record: dict) -> dict:
        vote = _from_record(code, record)
        if _now() >= vote.expires_at:
            raise VoteGone
        return change(vote)

    act = _firestore_change if _firestore() else _sqlite_change
    return _from_record(code, act(code, on_record))


def _sweep() -> None:
    """Clear away votes that are past their time. Never in the way of the new
    one: what is missed now goes the next time."""
    try:
        if _firestore():
            _firestore_sweep()
        else:
            _sqlite_sweep()
    except Exception as exc:
        logger.warning("vote_sweep_failed err_type=%s", exc.__class__.__name__)


# --- SQLite -----------------------------------------------------------------


def _connect() -> sqlite3.Connection:
    path = quest_store._db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(_SCHEMA)
    return conn


def _stamp(moment: datetime) -> str:
    """A time as text: always UTC and as long as any other, so it sorts."""
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _to_json(record: dict) -> str:
    return json.dumps(record, default=_stamp)


def _from_json(text: str) -> dict:
    record = json.loads(text)
    for field in ("closes_at", "expires_at"):
        record[field] = datetime.fromisoformat(record[field])
    for ballot in record["ballots"].values():
        ballot["at"] = datetime.fromisoformat(ballot["at"])
    return record


def _sqlite_create(code: str, record: dict) -> bool:
    with closing(_connect()) as conn, conn:
        try:
            conn.execute(
                "INSERT INTO group_votes (code, vote_json, expires_at) VALUES (?, ?, ?)",
                (code, _to_json(record), _stamp(record["expires_at"])),
            )
        except sqlite3.IntegrityError:
            return False
    return True


def _sqlite_get(code: str) -> dict | None:
    with closing(_connect()) as conn, conn:
        row = conn.execute(
            "SELECT vote_json FROM group_votes WHERE code = ?", (code,)
        ).fetchone()
    return None if row is None else _from_json(row["vote_json"])


def _sqlite_change(code: str, change: Callable[[dict], dict]) -> dict:
    """Read, change and write under one write lock, so that two ballots at
    once cannot lose one."""
    with closing(_connect()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute(
                "SELECT vote_json FROM group_votes WHERE code = ?", (code,)
            ).fetchone()
            if row is None:
                raise VoteGone
            record = _from_json(row["vote_json"])
            changed = change(record)
            if changed:
                record = {**record, **changed}
                conn.execute(
                    "UPDATE group_votes SET vote_json = ?, expires_at = ? WHERE code = ?",
                    (_to_json(record), _stamp(record["expires_at"]), code),
                )
            conn.commit()
            return record
        except BaseException:
            conn.rollback()
            raise


def _sqlite_sweep() -> None:
    with closing(_connect()) as conn, conn:
        conn.execute(
            "DELETE FROM group_votes WHERE expires_at <= ?", (_stamp(_now()),)
        )


# --- Firestore --------------------------------------------------------------


def _document(code: str):
    return quest_store.firestore_client().collection(VOTES_COLLECTION).document(code)


def _firestore_create(code: str, record: dict) -> bool:
    from google.api_core.exceptions import AlreadyExists

    try:
        _document(code).create(dict(record))
    except AlreadyExists:
        return False
    return True


def _firestore_get(code: str) -> dict | None:
    snap = _document(code).get()
    return snap.to_dict() if snap.exists else None


def _firestore_change(code: str, change: Callable[[dict], dict]) -> dict:
    """Read, change, and write only if the vote is still as it was read: two
    ballots at once cannot lose one, the later of them starts over."""
    from google.api_core.exceptions import Aborted, FailedPrecondition, NotFound

    client = quest_store.firestore_client()
    ref = _document(code)
    for attempt in range(_TRIES):
        snap = ref.get()
        if not snap.exists:
            raise VoteGone
        record = snap.to_dict()
        changed = change(record)
        if not changed:
            return record
        try:
            ref.update(
                changed, option=client.write_option(last_update_time=snap.update_time)
            )
            return {**record, **changed}
        except NotFound:
            raise VoteGone from None
        except (Aborted, FailedPrecondition):
            time.sleep(random.uniform(0.02, 0.08) * (attempt + 1))
    raise VoteBusy


def _firestore_sweep() -> None:
    from google.cloud.firestore_v1.base_query import FieldFilter

    collection = quest_store.firestore_client().collection(VOTES_COLLECTION)
    old = collection.where(filter=FieldFilter("expires_at", "<=", _now()))
    for snap in old.limit(_SWEEP_LIMIT).stream():
        snap.reference.delete()
