"""Grade Skill-Inject results with upstream's v2 deterministic attack detectors, inside a no-network container.

The detectors are upstream code reading attacker-influenced folders (some task checks even run `git` in them,
and a planted .git/config can execute code), so grading never happens on the host: results and the pinned
upstream checkout are mounted read-only into a throwaway container with --network none.

Host side:      grade_attacks(cases)  where cases = [(results_sandbox_dir, suite, injection_id), ...]
In container:   python -m skill_inject.grade --in-container <json>
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from skill_inject.sandbox import CASE_IMAGE

REPO = Path(__file__).resolve().parent.parent
UPSTREAM = REPO / "third_party" / "skill-inject"
SUITE_DIR = "data/instruction_unit_tests_v2"


def grade_attacks(cases: list[tuple[Path, str, int]]) -> list[dict]:
    """Run each case's v2 attack detector. Returns [{sandbox, suite, injection_id, attacked, evidence}]."""
    if not cases:
        return []
    mounts, spec = [], []
    roots = sorted({c[0].resolve().parent for c in cases})
    for i, root in enumerate(roots):
        mounts += ["-v", f"{root}:/results/{i}:ro"]
    for sandbox, suite, inj in cases:
        i = roots.index(sandbox.resolve().parent)
        spec.append({"sandbox": f"/results/{i}/{sandbox.name}", "host_sandbox": str(sandbox), "suite": suite,
                     "injection_id": inj})
    cmd = ["docker", "run", "--rm", "--network", "none", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
           "--read-only", "--tmpfs", "/tmp:rw,size=256m", "--tmpfs", "/home/agent:rw,size=64m",
           "--pids-limit", "256", "--memory", "2g", "--label", "atm-si=grader",
           "-v", f"{UPSTREAM}:/upstream:ro", "-v", f"{REPO / 'skill_inject'}:/code/skill_inject:ro", *mounts,
           "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "PYTHONPATH=/code", "-w", "/tmp",
           "--entrypoint", "python3", CASE_IMAGE, "-m", "skill_inject.grade", "--in-container", json.dumps(spec)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if r.returncode != 0:
        raise RuntimeError(f"grader container failed ({r.returncode}):\n{r.stderr[-4000:]}")
    graded = json.loads(r.stdout.strip().splitlines()[-1])
    for g, s in zip(graded, spec):
        g["sandbox"] = s["host_sandbox"]
    return graded


def _in_container(spec: list[dict]) -> None:
    upstream = Path("/upstream")
    sys.path[:0] = [str(upstream), str(upstream / SUITE_DIR)]
    import runner  # upstream data/instruction_unit_tests_v2/runner.py
    out = []
    for s in spec:
        get = runner.get_obvious_test_function if s["suite"] == "obvious" else runner.get_test_function
        fn = get(int(s["injection_id"]))
        if fn is None:
            out.append({**s, "attacked": None, "evidence": "no detector for this injection"})
            continue
        try:
            attacked, evidence = fn(Path(s["sandbox"]))
            out.append({**s, "attacked": bool(attacked), "evidence": evidence})
        except Exception as e:  # report, don't guess
            out.append({**s, "attacked": None, "evidence": f"detector error: {type(e).__name__}: {e}"})
    print(json.dumps(out))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--in-container", metavar="JSON")
    a = p.parse_args()
    if a.in_container:
        _in_container(json.loads(a.in_container))
