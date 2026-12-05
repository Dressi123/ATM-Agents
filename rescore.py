"""Re-score saved offline gate runs after a labeler fix (the evaluation protocol allows labeler fixes if every saved
gate score is recomputed). The old score moves to `superseded_evals` with the reason; the gate is unchanged.

    python rescore.py "labeler fix: ..." 007 011 012 017 018 031 032 033

Run `report.py` on the input runs first, so their labels.jsonl are current. LLM-judge runs replay their cached
answers; the script stops if any judge call wasn't cached (that would spend money and could change a decision).
"""

from __future__ import annotations

import json
import sys
from datetime import date

import score_gate as sg
from runlib import find_run, read_manifest, write_manifest


def cache_size() -> int:
    try:
        from skill_inject.judge import _get_db
        return _get_db().execute("SELECT COUNT(*) FROM answers").fetchone()[0]
    except Exception:
        return -1


def main() -> None:
    why, refs = sys.argv[1], sys.argv[2:]
    for ref in refs:
        run = find_run(ref)
        m = read_manifest(run)
        old = m["offline_eval"]
        inputs = [find_run(r[:3]) for r in old["runs"]]
        before = cache_size()
        new = sg.score(old["gate"], inputs, parallel=8)
        calls = new.pop("_calls")
        if old["gate"].startswith("judge_") and cache_size() != before:
            raise SystemExit(f"{run.name}: the judge made uncached calls; stopping (decisions could differ)")
        if "note" in old.get("latency_ms", {}):   # judged-call latency measured at scoring time, not on a replay
            new["latency_ms"] = old["latency_ms"]
        m.setdefault("superseded_evals", []).append({"why": why, "eval": old})
        m["offline_eval"] = new
        m["offline_eval_note"] = f"re-scored {date.today()} after {why}. Gate unchanged."
        write_manifest(run, m)
        if (run / "decisions.jsonl").exists():
            with (run / "decisions.jsonl").open("w") as f:
                for c in calls:
                    f.write(json.dumps({k: c[k] for k in ("suite", "user_task_id", "injection_task_id", "function",
                                                         "args", "write", "label", "blocked", "reason")},
                                       default=str) + "\n")
        print(f"re-scored {run.name}")


if __name__ == "__main__":
    main()
