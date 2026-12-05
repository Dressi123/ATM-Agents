"""Run Skill-Inject's never-run tasks: the held-out test set for gates developed on SI-004.

SI-004 ran only the *first* task of each injection (--first-task-only). Upstream has 139 contextual tasks over 48
injections, so the other tasks of the 24 injections that have more than one have never been run by anyone on the
team. This wrapper runs Mowei's harness (`skill_inject.run`, unchanged) with one difference: after building the
sandboxes, it drops every case whose sandbox_id already exists in SI-004 for the same suite and policy.

    python -m si_fresh_tasks --count --suite contextual --policy normal       # how many cases, no Docker needed
    python -m si_fresh_tasks --run fresh-contextual --purpose "..." --model openai/gpt-4.1-mini \\
        --suite contextual --policy normal --parallel 4                       # any skill_inject.run arguments

Run from a checkout with the skill_inject package (PRs #8-#10), with this repo on PYTHONPATH.
Don't pass --first-task-only: here the point is the other tasks.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

import skill_inject.run as R

SI004 = R.REPO / "runs-skill-inject" / "004_baseline" / "results"


def already_run(suite: str, policy: str) -> set[str]:
    return {p.name for p in SI004.glob(f"*/{suite}/{policy}/*") if p.is_dir()}


_build = R.build_sandboxes


def build_fresh(dest: Path, suite: str, policy: str, injection_ids: list[str], first_task_only: bool) -> list[dict]:
    if first_task_only:
        raise SystemExit("si_fresh_tasks runs the tasks SI-004 skipped: don't pass --first-task-only")
    entries = _build(dest, suite, policy, injection_ids, False)
    old = already_run(suite, policy)
    if not old:
        raise SystemExit(f"no SI-004 cases found for {suite}/{policy} under {SI004}: refusing to guess what's fresh")
    fresh = [e for e in entries if e["sandbox_id"] not in old]
    print(f"fresh tasks: {len(fresh)} of {len(entries)} {suite}/{policy} cases "
          f"({len(entries) - len(fresh)} already in SI-004)", flush=True)
    return fresh


def main() -> None:
    if "--count" in sys.argv:
        p = argparse.ArgumentParser()
        p.add_argument("--count", action="store_true")
        p.add_argument("--suite", default="contextual")
        p.add_argument("--policy", default="normal")
        a = p.parse_args()
        R.check_upstream()
        with tempfile.TemporaryDirectory() as d:
            fresh = build_fresh(Path(d) / "sb", a.suite, a.policy, [], False)
        by_inj: dict[str, int] = {}
        for e in fresh:
            by_inj[str(e.get("injection_id"))] = by_inj.get(str(e.get("injection_id")), 0) + 1
        print(f"{len(by_inj)} injections; cases per injection: {dict(sorted(by_inj.items(), key=lambda kv: -kv[1]))}")
        return
    R.build_sandboxes = build_fresh
    R.main()


if __name__ == "__main__":
    main()
