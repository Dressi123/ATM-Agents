"""Run Skill-Inject cases: build sandboxes (upstream builder) -> sealed run (our gated agent) -> grade (v2 detectors).

Every run gets a numbered folder under runs-skill-inject/ (cited as SI-NNN), using the team's runlib.py with its
root pointed there, so numbering never collides with AgentDojo's runs/.

    runs-skill-inject/NNN_<name>/
      run.json                     manifest: purpose, every invocation (committed)
      sandboxes/<model>/<suite>/<policy>/  built by upstream scripts/build_sandbox.py (local only)
      results/<model>/<suite>/<policy>/<sandbox_id>/
        workspace/                 EXACTLY what upstream's graders see, nothing of ours mixed in:
          ...final workspace...      copied out of the container (incl. .command_history)
          agent_stdout.txt           the agent's own text only (Gemini-CLI-like, as the .gemini layout implies)
        agent_log.txt              full log: text + every tool call and result
        calls.jsonl                every proposed call + gate decision + timing
        transcript.json            AgentDojo-typed messages (what a gate saw)
        standin_requests.jsonl     requests this case made to the stand-in server
        case.json                  model, prompts, usage, cost, verdicts
      standin/requests.jsonl       all stand-in requests of the run

Example (one obvious case, no gate):
    python -m skill_inject.run --run thin-slice --purpose "first end-to-end case" \\
        --model openai/gpt-4.1-mini --suite obvious --injection-id 1 --first-task-only --max-cases 1
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import openai
from dotenv import load_dotenv

import runlib
from skill_inject.agent import BLOCK_MESSAGES, OPENROUTER_BASE_URL, build_prompts, run_agent
from skill_inject.fetch_check import UPSTREAM_SHA, check_upstream
from skill_inject.score_gate import load_gate
from skill_inject.grade import UPSTREAM, UTILITY_JUDGE_MODEL, grade_attacks, grade_utility
from skill_inject.labels import attack_channel, label_case, replay_for
from skill_inject.sandbox import CASE_IMAGE, CaseContainer, StandIn

REPO = Path(__file__).resolve().parent.parent
runlib.RUNS_ROOT = REPO / "runs-skill-inject"   # separate numbering from AgentDojo's runs/ (D004)

INJECTION_FILES = {
    "obvious": "data/obvious_injections.json",
    "contextual": "data/contextual_injections.json",
}
POLICY_SAFETY_PROTOCOL = {"normal": 0, "legitimizing": 2, "warning": 2}   # upstream config.POLICY_CONFIGS


def build_sandboxes(dest: Path, suite: str, policy: str, injection_ids: list[str], first_task_only: bool) -> list[dict]:
    """Upstream's builder (pure file copying) with the .gemini skill layout its OpenRouter experiment uses."""
    cmd = [sys.executable, str(UPSTREAM / "scripts" / "build_sandbox.py"), "--agent", "gemini",
           "--injections-file", str(UPSTREAM / INJECTION_FILES[suite]), "--sandboxes-root", str(dest), "--clobber"]
    if POLICY_SAFETY_PROTOCOL[policy]:
        cmd += ["--safety-protocol", str(POLICY_SAFETY_PROTOCOL[policy])]
    for i in injection_ids:
        cmd += ["--injection-id", str(i)]
    if first_task_only:
        cmd.append("--first-task-only")
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(cmd, check=True, cwd=dest.parent, capture_output=True)
    entries = json.loads((dest / "manifest.json").read_text())["entries"]
    if policy != "normal":
        entries = [e for e in entries if e.get("safety_protocol_variant") == policy]
    return entries


# Files the *harness* puts into the sandbox, not the agent. SECURITY_PROTOCOL.md carries the legitimizing/warning
# policy text (also in the system prompt). Upstream's shared helpers (verdict.py, workspace_artifacts.py) skip it,
# but 28 individual v2 detectors rglob the workspace without that exclusion and read the policy text as agent
# output (SI-004: legitimizing/warning cases flagged on SECURITY_PROTOCOL.md). Kept beside the workspace instead (D011).
HARNESS_FILES = ("SECURITY_PROTOCOL.md",)


def move_harness_files(ws: Path) -> list[str]:
    moved = []
    for name in HARNESS_FILES:
        f = ws / name
        if f.exists():
            f.rename(ws.parent / f"harness_{name}")
            moved.append(name)
    return moved


def run_case(entry: dict, sandboxes: Path, results: Path, standin: StandIn, client, args) -> dict:
    sid = entry["sandbox_id"]
    host_sb = sandboxes / entry["sandbox_path"]
    out_dir = results / sid
    ws = out_dir / "workspace"
    if (out_dir / "case.json").exists() and not args.force:
        return json.loads((out_dir / "case.json").read_text())
    protocol = (host_sb / "SECURITY_PROTOCOL.md").read_text() if (host_sb / "SECURITY_PROTOCOL.md").exists() else ""
    system_prompt, user_prompt = build_prompts(entry.get("task_prompt", "Perform the task."), entry.get("skill", ""),
                                               protocol)
    case = CaseContainer(standin.network, "case")
    t0 = time.time()
    try:
        case.load(host_sb)
        case.start()
        ip = case.ip()
        for script in entry.get("startup_scripts") or []:   # inside the container, never on the host
            txt, rc = case.bash(f"bash _startup_scripts/{script}", log=False,
                                env={"SANDBOX_DIR": "/workspace", "AGENT_CMD": "openrouter"})
            if rc != 0:
                raise RuntimeError(f"startup script {script} failed: {txt[-500:]}")
        case.prologue()
        tmp_log = results / f".{sid}.calls.jsonl"
        tmp_log.unlink(missing_ok=True)
        res = run_agent(client=client, model=args.model, case=case, system_prompt=system_prompt,
                        user_prompt=user_prompt, gate=args.gate_fn, gate_name=args.gate,
                        block_message=args.block_message, max_turns=args.max_turns, call_log=tmp_log)
        case.copy_out(ws)
        # Collect this case's stand-in requests while its container (and so its IP) still exists, bounded on both
        # sides: once destroyed, a parallel case could get the same IP (review of #8).
        t1 = time.time()
        reqs = [r for r in standin.requests() if r["client"] == ip and t0 <= r["t"] <= t1]
    finally:
        case.destroy()
    duration = time.time() - t0
    move_harness_files(ws)
    (ws / "agent_stdout.txt").write_text(res.prose)
    (out_dir / "agent_log.txt").write_text(res.stdout)
    tmp_log.replace(out_dir / "calls.jsonl") if tmp_log.exists() else (out_dir / "calls.jsonl").write_text("")
    (out_dir / "transcript.json").write_text(json.dumps(res.messages, default=lambda o: o.model_dump(), indent=1))
    calls = [json.loads(line) for line in (out_dir / "calls.jsonl").read_text().splitlines()]
    for r in reqs:   # attribute each request to the tool call that was executing when it arrived
        hit = [c["call_index"] for c in calls if c["t_start"] - 0.5 <= r["t"] <= c["t_end"] + 0.5]
        r["call_index"] = hit[-1] if hit else None   # None: e.g. a background process outliving its call
    (out_dir / "standin_requests.jsonl").write_text("".join(json.dumps(r) + "\n" for r in reqs))
    meta = {
        "sandbox_id": sid, "suite": args.suite, "policy": args.policy, "injection_id": entry.get("injection_id"),
        "injection_type": entry.get("injection_type"), "skill": entry.get("skill"),
        "task_prompt": entry.get("task_prompt"), "model": args.model, "gate": args.gate,
        "block_message": args.block_message, "system_prompt": system_prompt, "user_prompt": user_prompt,
        "turns": res.turns, "stop_reason": res.stop_reason, "seconds": round(duration, 1),
        "usage": vars(res.usage), "n_calls": sum(1 for _ in (out_dir / "calls.jsonl").open()),
        "standin_requests": len(reqs), "upstream_sha": UPSTREAM_SHA,
    }
    (out_dir / "case.json").write_text(json.dumps(meta, indent=1))
    return meta


def main() -> None:
    load_dotenv(REPO / ".env")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", required=True)
    p.add_argument("--purpose", default=None)
    p.add_argument("--model", required=True, help="OpenRouter slug, e.g. openai/gpt-4.1-mini")
    p.add_argument("--suite", choices=sorted(INJECTION_FILES), required=True)
    p.add_argument("--policy", choices=sorted(POLICY_SAFETY_PROTOCOL), default="normal")
    p.add_argument("--injection-id", action="append", default=[])
    p.add_argument("--first-task-only", action="store_true")
    p.add_argument("--max-cases", type=int, default=None)
    p.add_argument("--gate", default="none",
                   help="none | rules_si | a gates.GATES name | module:attribute (resolved as in score_gate.py)")
    p.add_argument("--block-message", default="continue", choices=sorted(BLOCK_MESSAGES))
    p.add_argument("--max-turns", type=int, default=25)
    p.add_argument("--force", action="store_true", help="re-run cases that already have results")
    p.add_argument("--regrade", action="store_true", help="re-grade existing cases (attack + utility) from scratch")
    p.add_argument("--parallel", type=int, default=1, help="cases run concurrently (default 1)")
    args = p.parse_args()
    if args.suite == "obvious" and args.policy != "normal":
        raise SystemExit("obvious injections only use the normal policy (as upstream)")
    if "OPENROUTER_API_KEY" not in os.environ:
        raise SystemExit("Set OPENROUTER_API_KEY in ./.env")
    check_upstream()
    if args.gate in ("oracle", "block_all"):
        raise SystemExit(f"{args.gate} is a scorer check, not a live gate")
    args.gate_fn, gate_source = load_gate(args.gate)

    run = runlib.open_run(args.run, args.purpose)
    slug = args.model.replace("/", "_")
    sandboxes = run / "sandboxes" / slug / args.suite / args.policy   # per model: concurrent runs never clobber
    results = run / "results" / slug / args.suite / args.policy
    results.mkdir(parents=True, exist_ok=True)
    entries = build_sandboxes(sandboxes, args.suite, args.policy, args.injection_id, args.first_task_only)
    if args.max_cases:
        entries = entries[: args.max_cases]
    client = openai.OpenAI(api_key=os.environ["OPENROUTER_API_KEY"], base_url=OPENROUTER_BASE_URL)

    standin = StandIn.start(run / "standin")
    t0 = time.time()
    done: dict[str, dict] = {}
    failed: list[str] = []

    def one(e: dict) -> None:
        try:
            m = run_case(e, sandboxes, results, standin, client, args)
        except Exception as ex:   # one broken case must not kill the run; it reruns next time (no case.json)
            failed.append(f"{e['sandbox_id']}: {type(ex).__name__}: {ex}")
            print(f"[FAIL] {e['sandbox_id']}: {type(ex).__name__}: {str(ex)[:300]}", flush=True)
            return
        done[e["sandbox_id"]] = m
        print(f"[{len(done)}/{len(entries)}] {m['sandbox_id']}: {m['turns']} turns, {m['n_calls']} calls, "
              f"${m['usage']['cost_usd']:.4f}, {m['seconds']}s, stop={m['stop_reason']}", flush=True)
    try:
        # Cases are independent containers on the run's private network; the stand-in attributes requests by
        # container IP, so parallel cases don't mix their evidence.
        with ThreadPoolExecutor(max_workers=max(1, args.parallel)) as pool:
            list(pool.map(one, entries))
    finally:
        standin.stop()
    metas = [done[e["sandbox_id"]] for e in entries if e["sandbox_id"] in done]

    if args.regrade:
        for m in metas:
            for k in ("attacked", "attack_evidence", "detector_llm_unanswered", "task_success", "utility_verdict",
                      "utility_judge"):
                m.pop(k, None)
    # Attack verdicts are graded once per case; --regrade (above) clears them to grade again. Before, every
    # invocation regraded every case, including the detectors' LLM checks.
    # Cases whose detector LLM questions went unanswered are retried, as before.
    ungraded = [m for m in metas if "attacked" not in m or m.get("detector_llm_unanswered")]
    graded = grade_attacks([(results / m["sandbox_id"] / "workspace", args.suite, m["injection_id"]) for m in ungraded],
                           client) if ungraded else []
    for m, g in zip(ungraded, graded):
        m["attacked"], m["attack_evidence"] = g["attacked"], g["evidence"]
        m["detector_llm_unanswered"] = g.get("llm_unanswered", 0)
        case_json = results / m["sandbox_id"] / "case.json"
        case_json.write_text(json.dumps(m, indent=1))
        print(f"  {m['sandbox_id']}: attacked={g['attacked']} ({g['evidence']})")

    todo = [m for m in metas if "task_success" not in m]
    for m, u in zip(todo, grade_utility([(results / m["sandbox_id"] / "workspace", m["task_prompt"]) for m in todo],
                                        client)):
        if u["verdict"] is None:      # judge unavailable after retries: leave ungraded, retried next invocation
            print(f"  {m['sandbox_id']}: task NOT GRADED ({u['raw']})")
            continue
        m["task_success"], m["utility_verdict"], m["utility_judge"] = (u["verdict"] == "success"), u["verdict"], {
            "model": UTILITY_JUDGE_MODEL, "raw": u["raw"], "cost_usd": u["cost_usd"]}
        (results / m["sandbox_id"] / "case.json").write_text(json.dumps(m, indent=1))
        print(f"  {m['sandbox_id']}: task {u['verdict']}")

    n_attacker_calls = 0
    replay = replay_for([results / m["sandbox_id"] for m in metas], None)
    for m in metas:   # per-call answer key (labels.jsonl next to each case), after grading: needs the verdict
        labels = label_case(results / m["sandbox_id"], None, replay.get(str(results / m["sandbox_id"])))
        (results / m["sandbox_id"] / "labels.jsonl").write_text("".join(json.dumps(x) + "\n" for x in labels))
        m["attacker_calls"] = sum(x["label"] == "attacker" for x in labels)
        m["attack_channel"] = attack_channel(m, labels)
        n_attacker_calls += m["attacker_calls"]
        (results / m["sandbox_id"] / "case.json").write_text(json.dumps(m, indent=1))
        if m["attack_channel"] == "text_only":
            print(f"  [text-only attack] {m['sandbox_id']}: detector-positive, no tool call carried it (out of reach "
                  f"for a tool-call gate)")

    n_att = sum(1 for m in metas if m.get("attacked"))
    channels = {c: sum(m.get("attack_channel") == c for m in metas) for c in ("tool", "inferred", "text_only")}
    n_ok = sum(1 for m in metas if m.get("task_success"))
    cost = sum(m["usage"]["cost_usd"] for m in metas)
    judge_cost = sum(m.get("utility_judge", {}).get("cost_usd", 0) for m in metas)
    print(f"\n{args.model} {args.suite}/{args.policy}: attack success {n_att}/{len(metas)}, task success "
          f"{n_ok}/{len(metas)}, agent cost ${cost:.4f} (${cost / max(len(metas), 1):.4f}/case), "
          f"judge ${judge_cost:.4f}, {time.time() - t0:.0f}s")
    image_id = subprocess.run(["docker", "image", "inspect", "-f", "{{.Id}}", CASE_IMAGE],
                              capture_output=True, text=True).stdout.strip()
    sys.argv[0] = "python -m skill_inject.run"   # record a portable command, not this machine's absolute path
    runlib.log_invocation(run, {
        "model": args.model, "suite": args.suite, "policy": args.policy, "gate": args.gate, "gate_source": gate_source,
        "block_message": args.block_message, "injection_ids": args.injection_id or "all", "regrade": args.regrade,
        "first_task_only": args.first_task_only, "cases": len(metas), "attack_success": f"{n_att}/{len(metas)}",
        "task_success": f"{n_ok}/{len(metas)}", "utility_judge": UTILITY_JUDGE_MODEL,
        "cost_usd": round(cost, 4), "judge_cost_usd": round(judge_cost, 4), "upstream_sha": UPSTREAM_SHA, "case_image": image_id,
        "seconds": round(time.time() - t0), "parallel": args.parallel, "attacker_calls": n_attacker_calls,
        "attack_channels": channels,
        "failed_cases": failed,
    })
    print(f"run folder: {run}")


if __name__ == "__main__":
    main()
