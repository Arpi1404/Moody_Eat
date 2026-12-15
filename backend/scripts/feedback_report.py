"""What people said about their quests.

Reads the feedback store (see feedback_store.py) and prints the total, the
count per rating and the average, then each entry, newest first. Entries sent
from the journal after an outing say "after going" (what the person said; it
is not checked).

    python -m scripts.feedback_report                  # local SQLite store
    python -m scripts.feedback_report --low            # ratings 1 and 2 only
    python -m scripts.feedback_report --top 50
    QUEST_STORE_BACKEND=firestore FIRESTORE_PROJECT=<project-id> \\
        python -m scripts.feedback_report              # production

Production needs `gcloud auth application-default login` first.

Only place ids are stored, so each entry links to its places on Google Maps
instead of naming them. Messages are whatever the visitor typed, so they are
passed through tidy_text before printing. Anyone can post to the endpoint:
read small numbers as anecdotes.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from feedback_store import load_feedback, summarize  # noqa: E402,F401
from models import tidy_text  # noqa: E402

# Same faces as the quest page (frontend/src/lib/ratingFaces.ts).
FACES = {1: "😞", 2: "😕", 3: "🙂", 4: "😄", 5: "🤩"}


def maps_link(place_id: str) -> str:
    return f"https://www.google.com/maps/place/?q=place_id:{place_id}"


def format_entry(entry: dict[str, Any]) -> str:
    rating = entry["rating"]
    context = "/".join(
        str(part) for part in (entry.get("occasion"), entry.get("budget"), entry.get("quest_origin") or "unknown origin")
    )
    lines = [
        f"{entry.get('created_at', '?')}  {FACES.get(rating, '')} {rating}/5"
        f"{'  after going' if entry.get('visited') is True else ''}  {context}",
        f"  quest {entry.get('quest_id', '?')}",
    ]
    message = tidy_text(entry.get("message") or "")
    if message:
        lines.insert(1, f"  \"{message}\"")
    for place_id in entry.get("place_ids") or []:
        lines.append(f"  {maps_link(place_id)}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--low", action="store_true", help="only ratings 1 and 2")
    parser.add_argument("--top", type=int, default=20, help="entries to list (default 20)")
    args = parser.parse_args()

    entries = load_feedback()
    if args.low:
        entries = [entry for entry in entries if entry["rating"] <= 2]
    summary = summarize(entries)
    scope = " with a low rating" if args.low else ""
    print(f"{summary['total']} feedback entries recorded{scope}")
    if not summary["total"]:
        return
    print(
        f"average: {summary['average']}/5, {summary['with_message']} with a message,"
        f" {summary['visited']} after going"
    )
    for rating in range(5, 0, -1):
        print(f"  {FACES[rating]} {rating}: {summary['by_rating'][rating]}")
    print(f"\nNewest {min(args.top, summary['total'])}")
    for entry in entries[: args.top]:
        print(f"\n{format_entry(entry)}")


if __name__ == "__main__":
    main()
