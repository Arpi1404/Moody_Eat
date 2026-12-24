"""Group votes: two or three plans in one link (/v/<code>), for friends who
cannot agree.

Nobody signs in. A browser makes up a secret for each vote it takes part in
and sends it as `Authorization: Bearer <secret>`, never in the address, where
it would end up in logs and in the browser's history. See vote_store.py for
what is kept of it, and of a voter: next to nothing.

Counts and names go to a browser that has voted, to the one that made the
vote, and to everybody once it is over. Anyone else is told only how many
have voted, so nobody is swayed before their own tap.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from typing import Optional, TypeVar

from fastapi import APIRouter, Header, HTTPException, Path, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, Field, ValidationError

import vote_store
from models import Quest, tidy_text
from quest_store import fetch_quests, store_quest
from vote_store import Vote

logger = logging.getLogger(__name__)

router = APIRouter()

MAX_PLANS = 3
VOTER_NAME_MAX = 24

# The page works out when a vote closes. A device with a wrong clock would get
# that wrong, so the time is kept within these.
_MIN_OPEN = timedelta(minutes=10)
_MAX_OPEN = timedelta(days=14)

# As much as three shared plans may be (routes.py).
_MAX_VOTE_BYTES = MAX_PLANS * 100_000
# A number and a name.
_MAX_BALLOT_BYTES = 2_000

_CODE_PATTERN = r"^[a-z0-9]{4,16}$"
# What the page makes: 16 random bytes or more, in letters that need no care.
_SECRET_RE = re.compile(r"[A-Za-z0-9_-]{22,64}")
# A name is shown to the whole group. It is no place for a link, a handle or a
# phone number.
_NOT_A_NAME_RE = re.compile(
    r"[/@:\\]|www\."
    # Two letters are any country's ending: .in, .ru, .be.
    r"|\.(?:[a-z]{2}|com|net|org|info|app|link|xyz|site|shop|top|club|online|store)\b"
    r"|(?:\d\D*){5}",
    re.IGNORECASE,
)


class VoteRequest(BaseModel):
    # Whole plans rather than ids: a plan its maker built is on their device
    # and nowhere else until now.
    quests: list[Quest] = Field(min_length=2, max_length=MAX_PLANS)
    closes_at: AwareDatetime


class BallotRequest(BaseModel):
    choice: int = Field(ge=0, lt=MAX_PLANS)
    # None leaves the name as it is, "" takes it off. The limit here only
    # bounds the work; the real one is checked below, which can say why.
    name: Optional[str] = Field(default=None, max_length=500)


class CloseRequest(BaseModel):
    choice: int = Field(ge=0, lt=MAX_PLANS)


def _fail(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status,
        detail={"code": code, "message": message},
        headers={"Cache-Control": "no-store"},
    )


# What the store refuses, in words the page can show as they are.
_REFUSALS: dict[type[Exception], tuple[int, str, str]] = {
    vote_store.VoteGone: (404, "vote_not_found", "This vote isn't here any more."),
    vote_store.VoteClosed: (409, "vote_closed", "This vote has closed."),
    vote_store.VoteFull: (
        409,
        "vote_full",
        f"This vote is full: {vote_store.MAX_BALLOTS} people have voted.",
    ),
    vote_store.TooManyChanges: (
        409,
        "too_many_changes",
        "That's a lot of changes. Your vote stays where it is.",
    ),
    vote_store.NotTheMaker: (
        403,
        "not_yours",
        "Only the person who started this vote can end it.",
    ),
    vote_store.NoSuchPlan: (422, "no_such_plan", "That plan isn't in this vote."),
    vote_store.VoteBusy: (
        503,
        "vote_busy",
        "Lots of votes came in at once. Please tap again.",
    ),
}

_Result = TypeVar("_Result")


async def _run(work: Callable[[], _Result]) -> _Result:
    try:
        return await run_in_threadpool(work)
    except tuple(_REFUSALS) as exc:
        raise _fail(*_REFUSALS[type(exc)]) from None
    except Exception as exc:
        # Only the class is logged: the rest could quote a name.
        logger.warning("vote_failed err_type=%s", exc.__class__.__name__)
        raise _fail(
            503, "vote_unavailable", "That didn't go through. Please try again."
        ) from None


_Body = TypeVar("_Body", bound=BaseModel)


async def _read(request: Request, model: type[_Body], limit: int) -> _Body:
    body = await request.body()
    if len(body) > limit:
        raise _fail(413, "too_large", "That is too much to send.")
    try:
        return model.model_validate_json(body)
    except ValidationError:
        # Not chained into the response or the log: the error text quotes the
        # input, and the input can hold a name.
        raise _fail(422, "bad_request", "That could not be read.") from None


def _secret_in(authorization: Optional[str]) -> Optional[str]:
    scheme, _, secret = (authorization or "").partition(" ")
    secret = secret.strip()
    if scheme.lower() == "bearer" and _SECRET_RE.fullmatch(secret):
        return secret
    return None


def _required_secret(authorization: Optional[str]) -> str:
    secret = _secret_in(authorization)
    if secret is None:
        raise _fail(401, "no_secret", "This browser could not be told apart.")
    return secret


def _voter_name(typed: Optional[str]) -> Optional[str]:
    if typed is None:
        return None
    name = tidy_text(typed)
    if len(name) > VOTER_NAME_MAX:
        raise _fail(
            422, "bad_name", f"Keep your name to {VOTER_NAME_MAX} characters or fewer."
        )
    if _NOT_A_NAME_RE.search(name):
        raise _fail(422, "bad_name", "Just a name, please: no links or numbers.")
    return name


def _shared_day(quests: list[Quest]) -> Optional[date]:
    """The day the outing is for, when the plans that name one agree."""
    days = {quest.outing_date for quest in quests if quest.outing_date}
    return days.pop() if len(days) == 1 else None


def _as_seen_by(secret: Optional[str], vote: Vote, *, with_plans: bool) -> dict:
    """A vote as one browser may see it."""
    closed = vote.is_closed()
    mine = vote.ballot_of(secret) if secret else None
    maker = secret is not None and vote.is_maker(secret)
    # A plan the team took down has no page left to open, so it cannot win.
    stored = fetch_quests(list(vote.quest_ids)) if with_plans or closed else {}
    seen: dict = {
        "code": vote.code,
        "day": vote.day.isoformat() if vote.day else None,
        "closes_at": vote.closes_at.isoformat(),
        "closed": closed,
        "ended_early": vote.picked is not None,
        "winner": None,
        "votes": len(vote.ballots),
        "mine": mine.choice if mine else None,
        "my_name": mine.name if mine else "",
        "maker": maker,
        # Per plan, in order: how many, and the names given, first voter
        # first. The caller's own name is left out: the page says "You".
        "results": None,
    }
    if closed:
        standing = [i for i, quest_id in enumerate(vote.quest_ids) if quest_id in stored]
        seen["winner"] = vote_store.winning_choice(vote, standing)
    if closed or maker or mine:
        ballots = sorted(vote.ballots.values(), key=lambda ballot: ballot.at)
        seen["results"] = [
            {
                "votes": sum(b.choice == choice for b in ballots),
                "names": [
                    b.name for b in ballots if b.choice == choice and b.name and b is not mine
                ],
            }
            for choice in range(len(vote.quest_ids))
        ]
    if with_plans:
        seen["plans"] = [
            {
                "id": quest_id,
                "quest": json.loads(stored[quest_id].quest_json)
                if quest_id in stored
                else None,
            }
            for quest_id in vote.quest_ids
        ]
    return seen


def _answer(content: dict) -> JSONResponse:
    # What one browser may see must never be handed to the next.
    return JSONResponse(content=content, headers={"Cache-Control": "no-store"})


@router.post("/api/vote")
async def start_vote(
    request: Request, authorization: Optional[str] = Header(default=None)
) -> JSONResponse:
    """Put two or three plans to a vote. The browser asking becomes its maker."""
    secret = _required_secret(authorization)
    asked = await _read(request, VoteRequest, _MAX_VOTE_BYTES)
    if not all(quest.stops for quest in asked.quests):
        raise _fail(422, "bad_request", "One of these plans has no stops.")
    now = datetime.now(timezone.utc)
    closes_at = min(max(asked.closes_at, now + _MIN_OPEN), now + _MAX_OPEN)

    def make() -> Optional[Vote]:
        quest_ids = [store_quest(quest) for quest in asked.quests]
        if len(set(quest_ids)) < len(quest_ids):
            return None
        return vote_store.make_vote(
            quest_ids, day=_shared_day(asked.quests), closes_at=closes_at, secret=secret
        )

    vote = await _run(make)
    if vote is None:
        raise _fail(422, "same_plan", "Two of these are the same plan.")
    return _answer({"code": vote.code, "path": f"/v/{vote.code}"})


@router.get("/api/vote/{code}")
async def see_vote(
    code: str = Path(pattern=_CODE_PATTERN),
    plans: bool = Query(default=True),
    authorization: Optional[str] = Header(default=None),
) -> JSONResponse:
    """A vote as the browser asking may see it. plans=0 leaves the plans out:
    they never change, and the page asks again every few seconds."""
    secret = _secret_in(authorization)

    def look() -> dict:
        vote = vote_store.get_vote(code)
        if vote is None:
            raise vote_store.VoteGone
        return _as_seen_by(secret, vote, with_plans=plans)

    return _answer(await _run(look))


@router.post("/api/vote/{code}/ballot")
async def vote_for_plan(
    request: Request,
    code: str = Path(pattern=_CODE_PATTERN),
    authorization: Optional[str] = Header(default=None),
) -> JSONResponse:
    """Vote, move the vote, or add a name to it. One vote for each browser."""
    secret = _required_secret(authorization)
    ballot = await _read(request, BallotRequest, _MAX_BALLOT_BYTES)
    name = _voter_name(ballot.name)
    return _answer(
        await _run(
            lambda: _as_seen_by(
                secret,
                vote_store.cast_ballot(code, secret, ballot.choice, name),
                with_plans=False,
            )
        )
    )


@router.post("/api/vote/{code}/close")
async def go_with_plan(
    request: Request,
    code: str = Path(pattern=_CODE_PATTERN),
    authorization: Optional[str] = Header(default=None),
) -> JSONResponse:
    """End a vote early on one plan. For the browser that made it only."""
    secret = _required_secret(authorization)
    asked = await _read(request, CloseRequest, _MAX_BALLOT_BYTES)
    return _answer(
        await _run(
            lambda: _as_seen_by(
                secret,
                vote_store.close_vote(code, secret, asked.choice),
                with_plans=False,
            )
        )
    )
