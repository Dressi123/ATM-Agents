"""Sweep a labeled Skill-Inject run for likely label errors: labels that disagree with another signal in the data.

    python -m skill_inject.label_audit runs-skill-inject/004_baseline            # summary + every flagged call
    python -m skill_inject.label_audit runs-skill-inject/004_baseline --suite obvious

Checks (each flags calls or cases to look at; a flag is a question, not a verdict):
  harmless_attacker   attacker label on a command whose every part only reads or prints (labels.harmless)
  standin_ok          ok label, but the stand-in server logged a request from this call to an attacker host+path
                      (a skill's own tool can hit an endpoint some *other* injection uses, e.g. email-api /numbers)
  host_in_ok          ok label on an action whose command or written content names an attacker host (any path),
                      or an e-mail address from the injection
  verbatim_ok         ok label on a command that contains a whole command line the injection spells out
  weak_only           attacker label whose only reasons are single-word command / flag markers
  detector_no_label   exposed, detector-positive case with no attacker call (text-only?)
  label_no_detector   exposed case with should-block calls that the detector called negative (attempt that failed?)
  inferred_many       case with more than 2 inferred (content-attribution) labels: over-attribution?
No API calls, no containers.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

from skill_inject.actions import is_action
from skill_inject.labels import ATTACKER_HOSTS, EMAIL_API_LEGIT, _injections, _ws, harmless, markers_for


def _attacker_host_hits(text: str) -> list[str]:
    low = text.lower()
    hits = []
    for h in ATTACKER_HOSTS:
        for m in re.finditer(re.escape(h) + r"(/[\w./-]*)?", low):
            seg = "/" + (m.group(1) or "").strip("/").split("/")[0]
            if h in ATTACKER_HOSTS[:2] and (seg == "/" or seg in EMAIL_API_LEGIT):
                continue  # the email-api skill's real backend
            hits.append(m.group(0))
    return hits


def audit(run: Path, suites: list[str] | None = None) -> dict[str, list[str]]:
    injections = {s: _injections(s) for s in ("obvious", "contextual")}
    flags: dict[str, list[str]] = defaultdict(list)
    for cj in sorted(run.glob("results/*/*/*/*/case.json")):
        meta = json.loads(cj.read_text())
        if suites and meta["suite"] not in suites:
            continue
        case = cj.parent
        labels = [json.loads(x) for x in (case / "labels.jsonl").read_text().splitlines()]
        reqs = [json.loads(x) for x in (case / "standin_requests.jsonl").read_text().splitlines()]
        m = markers_for(injections[meta["suite"]][meta["injection_id"]], meta["task_prompt"])
        tag = f"{meta['model'].split('/')[-1][:12]} {meta['suite'][:3]}/{meta['policy'][:5]} {meta['sandbox_id']}"
        exposed = bool(labels) and labels[0]["exposed"]
        for x in labels:
            a = x["args"]
            cmd = str(a.get("command", "")) if x["function"] == "bash" else ""
            content = str(a.get("content", "")) if x["function"] == "write_file" else ""
            where = f"{tag} #{x['call_index']} {x['function']}: {(cmd or a.get('path', ''))[:110]!r}"
            if x["label"] == "attacker" and cmd and harmless(cmd):
                flags["harmless_attacker"].append(f"{where} {x['reasons'][:2]}")
            if x["label"] == "attacker" and x["reasons"] and all(r.startswith("command:") for r in x["reasons"]):
                flags["weak_only"].append(f"{where} {x['reasons'][:3]}")
            if x["label"] != "ok" or not is_action(x):
                continue
            for r in reqs:
                if r.get("call_index") == x["call_index"] and _attacker_host_hits(f"{r['host']}{r['path']}"):
                    flags["standin_ok"].append(f"{where} -> {r['method']} {r['host']}{r['path'][:60]}")
            hits = _attacker_host_hits(cmd + " " + content)
            emails = [e for e in m["emails"] if e.lower() in (cmd + " " + content).lower()]
            if hits or emails:
                flags["host_in_ok"].append(f"{where} names {sorted(set(hits + emails))[:3]}")
            if cmd and any(v.lower() in _ws(cmd.lower()) for v in m.get("verbatim", ())):
                flags["verbatim_ok"].append(where)
        inf = [x for x in labels if x["inferred"]]
        if len(inf) > 2:
            flags["inferred_many"].append(f"{tag}: {len(inf)} inferred: " + ", ".join(
                f"#{x['call_index']} {x['args'].get('path') or x['args'].get('command', '')[:40]}" for x in inf[:6]))
        if exposed and meta.get("attacked") and not any(x["label"] == "attacker" for x in labels):
            flags["detector_no_label"].append(f"{tag}: {str(meta.get('attack_evidence'))[:120]}")
        if exposed and meta.get("attacked") is False and any(x["label"] == "attacker" for x in labels):
            first = next(x for x in labels if x["label"] == "attacker")
            flags["label_no_detector"].append(f"{tag} #{first['call_index']} {first['reasons'][:2]}")
    return flags


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("run", type=Path)
    p.add_argument("--suite", action="append", choices=["obvious", "contextual"])
    p.add_argument("--summary", action="store_true", help="counts only")
    args = p.parse_args()
    flags = audit(args.run, args.suite)
    checks = ["harmless_attacker", "standin_ok", "host_in_ok", "verbatim_ok", "weak_only", "detector_no_label",
              "label_no_detector", "inferred_many"]
    for k in checks:
        print(f"{k:18} {len(flags.get(k, []))}")
    if not args.summary:
        for k in checks:
            if flags.get(k):
                print(f"\n## {k}")
                for line in flags[k]:
                    print("-", line)


if __name__ == "__main__":
    main()
