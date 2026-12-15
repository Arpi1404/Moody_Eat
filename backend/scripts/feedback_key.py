"""Make a key for the private feedback inbox (/inbox).

Usage
-----
    cd backend
    python -m scripts.feedback_key
    python -m scripts.feedback_key --site http://localhost:5173

It prints the private link once, then the command that makes it live. It runs
nothing itself and stores nothing.

The link is the only key, and it cannot be shown again: the server keeps only
its hash. Anyone holding it can read and delete feedback, so share it only
with the founders, privately. Running the printed command replaces the old
link: the old one stops working as soon as the new revision is live.

`--site` (or SITE_URL) sets the address the link is printed for.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import secrets

_DEFAULT_SITE = "https://www.moodyeat.in"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make a key for the feedback inbox.")
    parser.add_argument(
        "--site", default=os.environ.get("SITE_URL", "").strip() or _DEFAULT_SITE
    )
    site = parser.parse_args(argv).site.rstrip("/")

    key = secrets.token_urlsafe(32)
    key_hash = hashlib.sha256(key.encode("utf-8")).hexdigest()

    print(
        "Private inbox link. It is the only key to the inbox and is shown only now."
        "\nAnyone who holds it can read and delete feedback. Keep it private:\n"
        f"  {site}/inbox#k={key}"
    )
    print(
        "\nTo make it live, run this. It replaces the old link, which stops"
        "\nworking as soon as the new revision is serving:\n"
        "  gcloud run services update moodyeat-api --region asia-south1 "
        f"--update-env-vars FEEDBACK_INBOX_KEY_HASH={key_hash}"
    )
    print(f"\nFor a local run, put this in backend/.env:\n  FEEDBACK_INBOX_KEY_HASH={key_hash}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
