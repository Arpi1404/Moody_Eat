"""Up to three plans to choose from, each a different sort of outing.

They are drawn one after another on one NearbyPlacesService, so a place is
never in two of them and a search one plan made is free for the next.
"""

from __future__ import annotations

import asyncio
import logging
import random

from models import DayPart, Mood, QuestGenerationRequest, QuestOption
from quest_generator import (
    PlanNotPossible,
    QuestDraft,
    _plan_day_part,
    _quest_start,
    draft_quest,
    finish_quest,
)
from quest_ideas import IDEAS, SURPRISE_ORDER, Idea, ideas_for
from services.nearby_places_service import NearbyPlacesService

logger = logging.getLogger(__name__)

OPTION_COUNT = 3
# Each idea tried may be several paid searches, so a thin area stops here with
# whatever it has.
_MAX_TRIES = 6


def candidate_ideas(req: QuestGenerationRequest, part: DayPart) -> list[Idea]:
    """Every idea worth trying, best first.

    For one mood: its own ideas, then the other moods' as a reserve. For
    "Surprise me": the first idea of each mood in turn, then the second.
    """
    def of(mood: Mood) -> list[Idea]:
        return ideas_for(mood, req.occasion, part)

    moods = list(SURPRISE_ORDER)
    if req.variety_seed is not None:
        random.Random(req.variety_seed).shuffle(moods)

    chosen = req.mood if req.mood not in (None, Mood.surprise) else None
    own = of(chosen) if chosen else []
    pools = [of(mood) for mood in moods if mood != chosen]
    rest = [
        pool[turn]
        for turn in range(max((len(pool) for pool in pools), default=0))
        for pool in pools
        if turn < len(pool)
    ]
    ordered = own + rest
    # The plan being drawn again goes first.
    again = IDEAS.get(req.idea or "")
    if again is not None and again.plan_for(req.occasion, part) is not None:
        ordered = [again] + [idea for idea in ordered if idea is not again]
    return ordered


async def _draft_ideas(
    req: QuestGenerationRequest,
    service: NearbyPlacesService,
    count: int,
) -> list[tuple[Idea, str, QuestDraft]]:
    """Up to `count` drafts, each from a different idea."""
    part = _plan_day_part(req, _quest_start(req))
    whole: list[tuple[Idea, str, QuestDraft]] = []
    # Plans that came out shorter than asked: used only to make up the number.
    thin: list[tuple[Idea, str, QuestDraft]] = []
    taken: set[str] = set()
    memo: dict = {}
    for idea in candidate_ideas(req, part)[:_MAX_TRIES]:
        names: list[str] = []

        def plan_for(at: DayPart, idea: Idea = idea, names: list[str] = names):
            # The draft may move a start that has passed, and the time of day
            # with it, so it asks rather than being told.
            plan = idea.plan_for(req.occasion, at)
            if plan is None:
                return None
            names.append(idea.name_at(at))
            return plan, names[-1]

        try:
            draft = await draft_quest(
                req, service, plan_for=plan_for, taken=frozenset(taken), intent_memo=memo
            )
        except PlanNotPossible as exc:
            logger.info("idea_not_possible idea=%s reason=%s", idea.key, exc)
            continue
        stops = draft.quest.stops
        plan = idea.plan_for(req.occasion, part)
        wanted = min(req.stop_count or 2, len(plan.keep) if plan else 2)
        (whole if len(stops) >= wanted else thin).append((idea, names[-1], draft))
        taken.update(stop.place.provider_id for stop in stops)
        if len(whole) >= count:
            break
    return (whole + thin)[:count]


async def quest_options(
    req: QuestGenerationRequest,
    service: NearbyPlacesService,
    count: int = OPTION_COUNT,
) -> list[QuestOption]:
    """Up to `count` named plans; the occasion's ordinary plan when none of
    them can be made. Raises as draft_quest does when there is nothing at all."""
    try:
        await service.resolve_location(req.location)
    except Exception as exc:
        # An area that cannot be found would fail every idea in turn. The
        # ordinary plan fails once, with the message people already get.
        logger.warning("options_anchor_failed err_type=%s", exc.__class__.__name__)
        drafts = []
    else:
        drafts = await _draft_ideas(req, service, count)
    if not drafts:
        quest = await finish_quest(await draft_quest(req, service))
        return [QuestOption(name="A Good Plan", line="What this area does best.", quest=quest)]
    quests = await asyncio.gather(*(finish_quest(draft) for _, _, draft in drafts))
    logger.info(
        "quest_options mood=%s ideas=%s",
        req.mood.value if req.mood else None,
        [idea.key for idea, _, _ in drafts],
    )
    return [
        QuestOption(mood=idea.mood, idea=idea.key, name=name, line=idea.line, quest=quest)
        for (idea, name, _), quest in zip(drafts, quests)
    ]
