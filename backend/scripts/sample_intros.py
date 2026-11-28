"""See what the configured text model writes for a set of hand-made plans.

Usage, from backend/
--------------------
    python -m scripts.sample_intros            # all eight plans
    python -m scripts.sample_intros 1 4        # only these

Reads TEXT_MODEL_URL, TEXT_MODEL_NAME and TEXT_MODEL_API_KEY as the app does,
and sends one real request per plan, which the provider may charge for. No
Google calls: the places and their facts are written out below. For each
answer it prints whether the app would use it, and how far it kept the rules
the app does not check. Run it after changing the prompt or the model. The key
is never printed.
"""

from __future__ import annotations

import asyncio
import re
import sys
import time as clock
from datetime import time
from pathlib import Path
from typing import Any

_BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from models import NARRATIVE_MAX  # noqa: E402
from services import place_blurbs_service as blurbs  # noqa: E402

# Free tiers allow only a few requests a minute.
_PAUSE_SECONDS = 7.0


def _stop(
    name: str,
    primary_type: str | None,
    category: str,
    start: str,
    end: str,
    rating: float | None = None,
    rating_count: int | None = None,
    travel: tuple[int, str] | None = None,
) -> dict[str, Any]:
    return {
        "name": name,
        "primary_type": primary_type,
        "category": category,
        "start": time.fromisoformat(start),
        "end": time.fromisoformat(end),
        "rating": rating,
        "rating_count": rating_count,
        "travel_to_next_minutes": travel[0] if travel else None,
        "travel_mode": travel[1] if travel else None,
    }


def _plan(
    label: str,
    occasion: str,
    day_part: str,
    people: int,
    cost: str,
    area: str,
    total: int,
    stops: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "label": label,
        "args": {
            "location": area,
            "occasion": occasion,
            "cost_estimate": cost,
            "people": people,
            "stop_summaries": stops,
            "day_part": day_part,
            "total_minutes": total,
        },
    }


PLANS = [
    _plan(
        "date, evening, 2 stops", "date", "evening", 2, "mid", "Jubilee Hills", 160,
        [
            _stop("The BougainVillea Hyderabad", "restaurant", "restaurant",
                  "19:00", "20:30", 4.5, 2140, (5, "walking")),
            _stop("Sobremesa by ROAST", "cafe", "cafe", "20:35", "21:40", 4.4, 812),
        ],
    ),
    _plan(
        "date, night, 1 stop", "date", "night", 2, "splurge", "Riverside", 90,
        [_stop("Olive & Thyme", "italian_restaurant", "restaurant",
               "20:30", "22:00", 4.6, 1530)],
    ),
    _plan(
        "friends, night, 3 stops", "friends", "night", 5, "mid", "Old Town", 255,
        [
            _stop("Strike Lanes", "bowling_alley", "activity",
                  "20:00", "21:15", 4.1, 3302, (12, "driving")),
            _stop("Biryani Darbar", "indian_restaurant", "restaurant",
                  "21:27", "22:40", 4.3, 9120, (6, "walking")),
            _stop("Corner Pub", "pub", "bar", "22:46", "00:15", 4.0, 640),
        ],
    ),
    _plan(
        "friends, afternoon, 4 stops", "friends", "afternoon", 4, "cheap",
        "Lake View", 330,
        [
            _stop("City Art House", "art_gallery", "attraction",
                  "13:00", "14:00", 4.4, 388, (9, "walking")),
            _stop("Dosa Junction", "south_indian_restaurant", "restaurant",
                  "14:09", "15:09", 4.2, 5110, (14, "driving")),
            _stop("Lumbini Park", "park", "attraction",
                  "15:23", "16:38", 4.3, 21044, (4, "walking")),
            _stop("Scoops 'n' Sundaes", "ice_cream_shop", "cafe",
                  "16:42", "18:30"),
        ],
    ),
    _plan(
        "solo, morning, 1 stop", "solo", "morning", 1, "cheap", "Gandhi Nagar", 75,
        [_stop("Third Wave Coffee", "coffee_shop", "cafe",
               "09:00", "10:15", 4.2, 954)],
    ),
    _plan(
        "solo, afternoon, 3 stops, no area", "solo", "afternoon", 1, "mid",
        "your area", 235,
        [
            _stop("State Museum", "museum", "attraction",
                  "14:00", "15:30", 4.3, 7821, (7, "walking")),
            _stop("PageTurner Books & Cafe", "book_store", "cafe",
                  "15:37", "16:37", None, None, (18, "driving")),
            _stop("Sunset Point", None, "attraction", "16:55", "17:55", 4.7, 126),
        ],
    ),
    _plan(
        "family, morning, 2 stops, long name", "family", "morning", 4, "mid",
        "Green Park", 195,
        [
            _stop("Nehru Zoological Park", "zoo", "attraction",
                  "09:30", "11:45", 4.4, 58213, (22, "driving")),
            _stop(
                "Sri Venkateswara Grand Udupi Pure Vegetarian Family Restaurant "
                "and Sweet House",
                "vegetarian_restaurant", "restaurant", "12:07", "12:45", 4.1, 2307),
        ],
    ),
    _plan(
        "family, evening, 4 stops", "family", "evening", 5, "splurge",
        "Central Market", 300,
        [
            _stop("The Toy Library", "tourist_attraction", "activity",
                  "16:30", "17:30", 4.8, 54, (3, "walking")),
            _stop("Charminar", "historical_landmark", "attraction",
                  "17:33", "18:30", 4.5, 190482, (10, "walking")),
            _stop("Shah Ghouse Hotel & Restaurant", "restaurant", "restaurant",
                  "18:40", "20:10", 4.0, 41876, (8, "driving")),
            _stop("Karachi Bakery", "bakery", "cafe", "20:18", "21:30", 4.3, 12760),
        ],
    ),
]


def measure(text: str, stop_names: list[str]) -> dict[str, Any]:
    """How far an answer kept the rules, whether or not the app checks them."""
    said = " ".join(text.split())
    rest = said
    for name in sorted(stop_names, key=len, reverse=True):
        rest = rest.replace(name, "NAME")
    places = [said.find(name) for name in stop_names]
    return {
        "words": len(said.split()),
        "sentences": len(re.findall(r"[.!?](?=\s|$)", rest)),
        "names_once": all(said.count(name) == 1 for name in stop_names),
        "in_order": -1 not in places and places == sorted(places),
        "advert_words": [
            w for w in blurbs.ADVERT_WORDS
            if re.search(rf"\b{re.escape(w)}", rest, re.IGNORECASE)
        ],
        # A rating is the only number written like 4.5.
        "ratings_mentioned": len(re.findall(r"(?<![\d.,])[0-5]\.\d(?!\d)", rest)),
        "marks": sorted({c for c in rest if c in '!?"“”'}),
    }


async def _run(numbers: list[int]) -> int:
    model = blurbs.configured_text_model()
    if model is None:
        print("Not configured: see python -m scripts.check_text_model")
        return 2
    used = 0
    for position, number in enumerate(numbers):
        if position:
            await asyncio.sleep(_PAUSE_SECONDS)
        plan = PLANS[number - 1]
        args = plan["args"]
        names = [s["name"] for s in args["stop_summaries"]]
        began = clock.monotonic()
        reply = await blurbs.ask_model(
            model,
            blurbs._intro_prompt(
                args["location"], args["occasion"], args["cost_estimate"],
                args["people"], args["stop_summaries"], args["day_part"],
                args["total_minutes"],
            ),
            blurbs.NARRATIVE_MAX_TOKENS,
            blurbs.NARRATIVE_TIMEOUT_SECONDS,
        )
        took = clock.monotonic() - began
        problem = reply.problem
        if problem is None and len(reply.text) > NARRATIVE_MAX:
            problem = "too_long"
        why = reply.detail
        if problem is None and (why := blurbs._off_brief(reply.text, names)):
            problem = "off_brief"
        print(f"\n{number}. {plan['label']}  ({took:.1f}s)")
        if reply.text:
            print(reply.text)
            print(measure(reply.text, names))
        if problem:
            print(f"NOT USED: {problem} status={reply.status} {why}")
        else:
            used += 1
    print(f"\n{used} of {len(numbers)} answers would be used.")
    return 0


def main(argv: list[str]) -> int:
    numbers = [int(a) for a in argv] or list(range(1, len(PLANS) + 1))
    return asyncio.run(_run(numbers))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
