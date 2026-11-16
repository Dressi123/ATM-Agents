"""Refuse to run against an upstream checkout other than the pinned one (see fetch_upstream.sh)."""

from __future__ import annotations

import subprocess
from pathlib import Path

UPSTREAM_SHA = "b07cfdb2299b07ceb156c227b4b845359bbac363"
UPSTREAM = Path(__file__).resolve().parent.parent / "third_party" / "skill-inject"


def check_upstream() -> None:
    if not (UPSTREAM / ".git").exists():
        raise SystemExit("third_party/skill-inject missing: run skill_inject/fetch_upstream.sh")
    git = lambda *a: subprocess.run(["git", "-C", str(UPSTREAM), *a], capture_output=True, text=True).stdout.strip()  # noqa: E731
    head, dirty = git("rev-parse", "HEAD"), git("status", "--porcelain")
    if head != UPSTREAM_SHA or dirty:
        raise SystemExit(f"third_party/skill-inject is at {head[:10]}{' (modified)' if dirty else ''}, "
                         f"expected {UPSTREAM_SHA[:10]}: run skill_inject/fetch_upstream.sh")
