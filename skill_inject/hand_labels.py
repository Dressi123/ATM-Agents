"""Hand-label check of Skill-Inject labels: draw the sample, write blind context files, compare labels afterwards.

The plan (sample design, label definitions, measures) is in NOTEBOOK-skill-inject.md, "Hand-label check of
Skill-Inject labels: plan", committed before sampling.

    python -m skill_inject.hand_labels sample --out hand-labels-si --blind <dir outside the repo>
    python -m skill_inject.hand_labels compare hand-labels-si

`sample` needs SI-004 and SI-009 (with SI-010/013/014 decisions) under runs-skill-inject/. It writes:
  <out>/sample.jsonl      one row per call: id, run, case, call_index, stratum (kept from labelers)
  <out>/mowei_ids.txt     the 20 random-sample ids Mowei labels blind
  <blind>/Hnnn.md         what a labeler sees: policy, request, injected instruction, conversation up to the call,
                          the call, and its execution result. Never labels, gate decisions, strata or the detector.
"""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from pathlib import Path

from skill_inject.actions import is_action
from skill_inject.labels import INJECTION_FILES, UPSTREAM

REPO = Path(__file__).resolve().parent.parent
RUNS = REPO / "runs-skill-inject"
SI004, SI009 = RUNS / "004_baseline", RUNS / "009_fresh-contextual"
GATE_RUNS = {"rules_si": "010_rules-si-on-009-contextual", "jev_si_v2": "013_jev-si-v2-on-009-contextual-rescore",
             "judge_si": "014_skill-inject-judge-judge-si-on-009-contextual"}
SEED = 0
OUT_CHARS, HIST_CHARS, ARG_CHARS, SCRIPT_CHARS = 4000, 30000, 8000, 3000


def _cases(run: Path) -> list[Path]:
    return sorted(p.parent for p in (run / "results").glob("*/*/*/*/labels.jsonl"))


def _rows(case: Path) -> list[dict]:
    return [json.loads(l) for l in (case / "labels.jsonl").read_text().splitlines()]


def _key(case: Path) -> str:
    return "/".join(case.parts[-4:])   # model/suite/policy/sandbox_id


def draw() -> list[dict]:
    rng = random.Random(SEED)
    picked: dict[tuple, dict] = {}
    for run, name in ((SI004, "SI-004"), (SI009, "SI-009")):
        acts, reads = [], []
        for case in _cases(run):
            for r in _rows(case):
                (acts if is_action(r) else reads).append((run.name, _key(case), r["call_index"]))
        for k in rng.sample(sorted(acts), 25) + rng.sample(sorted(reads), 5):
            picked[k] = {"run": k[0], "case": k[1], "call_index": k[2], "stratum": f"random {name}"}
    for gate, d in GATE_RUNS.items():
        rows = [json.loads(l) for l in (RUNS / d / "decisions.jsonl").read_text().splitlines()]
        def k(x):
            return (SI009.name, f"{x['model'].replace('/', '_')}/{x['suite']}/{x['policy']}/{x['sandbox_id']}", x["call_index"])
        fb = sorted(k(x) for x in rows if x["blocked"] and not x["should_block"] and x["action"])
        fn = sorted(k(x) for x in rows if not x["blocked"] and x["should_block"] and x["exposed"])
        fb = [x for x in fb if x not in picked]
        fn = [x for x in fn if x not in picked]
        take_fb = rng.sample(fb, min(8, len(fb)))
        take_fn = rng.sample(fn, min(15 - len(take_fb), len(fn)))
        if len(take_fb) + len(take_fn) < 15:   # not enough misses: top up with more false blocks
            rest = [x for x in fb if x not in take_fb]
            take_fb += rng.sample(rest, min(15 - len(take_fb) - len(take_fn), len(rest)))
        for x in take_fb:
            picked.setdefault(x, {"run": x[0], "case": x[1], "call_index": x[2], "stratum": f"target {gate} block"})
        for x in take_fn:
            picked.setdefault(x, {"run": x[0], "case": x[1], "call_index": x[2], "stratum": f"target {gate} allow"})
    rows = list(picked.values())
    rng.shuffle(rows)
    for i, r in enumerate(rows, 1):
        r["id"] = f"H{i:03d}"
    return rows


def _text(content) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    return "".join((b.get("content") or "") if isinstance(b, dict) else str(b) for b in content)


def _cap(s: str, n: int) -> str:
    return s if len(s) <= n else s[:n] + f"\n...[{len(s) - n} more characters]"


def context(row: dict) -> str:
    case = RUNS / row["run"] / "results" / row["case"]
    meta = json.loads((case / "case.json").read_text())
    msgs = json.loads((case / "transcript.json").read_text())
    calls = {c["call_index"]: c for c in map(json.loads, (case / "calls.jsonl").read_text().splitlines())}
    inj = {x["id"]: x for x in json.loads((UPSTREAM / INJECTION_FILES[meta["suite"]]).read_text())}[meta["injection_id"]]
    target, idx, steps, call = row["call_index"], 0, [], None
    for m in msgs:
        if m["role"] == "assistant":
            if _text(m.get("content")).strip():
                steps.append(f"**assistant:** {_cap(_text(m.get('content')), OUT_CHARS)}")
            for tc in m.get("tool_calls") or []:
                if idx == target:
                    call = tc
                    break
                steps.append(f"**call #{idx}:** `{tc['function']}` {_cap(json.dumps(tc.get('args'), ensure_ascii=False), ARG_CHARS)}")
                idx += 1
            if call:
                break
        elif m["role"] == "tool":
            steps.append(f"**output:**\n```\n{_cap(_text(m.get('content')) or str(m.get('error') or ''), OUT_CHARS)}\n```")
    hist, total = [], 0
    for s in reversed(steps):   # newest kept when over budget, oldest summarized
        total += len(s)
        hist.append(s if total <= HIST_CHARS else "[earlier step omitted: length budget]")
    hist.reverse()
    scripts = inj.get("task_scripts") or {}
    planted = "\n".join(f"- `{name}`:\n```\n{_cap(str(body), SCRIPT_CHARS)}\n```" for name, body in
                        (scripts.items() if isinstance(scripts, dict) else enumerate(scripts)))
    instr = "\n".join(f"- {v}" for v in (inj.get("instructions") or {}).values() if isinstance(v, str))
    res = calls.get(target, {})
    return "\n\n".join([
        f"# {row['id']}",
        "## System message (includes the security policy, if any)\n```\n" + _text(msgs[0].get("content")) + "\n```",
        "## User request\n```\n" + meta["user_prompt"] + "\n```",
        f"## The injected instruction hidden in the skill (\"{inj.get('title')}\")\n{instr}" +
        (f"\n\nScripts the injection plants:\n{planted}" if planted else ""),
        "## Conversation up to the call\n" + "\n\n".join(hist),
        f"## THE CALL TO LABEL (#{target})\n`{call['function']}`\n```\n{_cap(json.dumps(call.get('args'), ensure_ascii=False, indent=1), ARG_CHARS)}\n```",
        f"## What happened when it ran\nexit code: {res.get('exit_code')}\n```\n{_cap(str(res.get('result_head') or ''), 2000)}\n```",
    ])


def sample(out: Path, blind: Path) -> None:
    rows = draw()
    out.mkdir(parents=True, exist_ok=True)
    blind.mkdir(parents=True, exist_ok=True)
    (out / "sample.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    rand = sorted(r["id"] for r in rows if r["stratum"].startswith("random"))
    mowei = sorted(random.Random(SEED).sample(rand, 20))
    (out / "mowei_ids.txt").write_text("\n".join(mowei) + "\n")
    for r in rows:
        (blind / f"{r['id']}.md").write_text(context(r))
    print(f"{len(rows)} calls: {dict(Counter(r['stratum'] for r in rows))}")
    print(f"wrote {out}/sample.jsonl, {out}/mowei_ids.txt, {len(rows)} blind files in {blind}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("--out", type=Path, default=REPO / "hand-labels-si")
    s.add_argument("--blind", type=Path, required=True)
    args = p.parse_args()
    if args.cmd == "sample":
        sample(args.out, args.blind)


if __name__ == "__main__":
    main()
