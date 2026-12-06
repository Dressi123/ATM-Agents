"""Why shell actions fail in the sealed room: non-zero exit codes in a no-gate run, sorted by cause (no API calls).

The sealed room (D007) has no internet, so package installs and anything needing a missing package fail. This counts
how much of the failure rate that explains (NOTEBOOK-skill-inject.md, "Known limitation: no network").

    python -m skill_inject.exit_audit 004_baseline 009_fresh-contextual

Categories are by command and output head (first match wins), so they're approximate:
  network / package install   pip/uv/npm/apt/... commands, or DNS/connection errors in the output
  tool not installed          exit 127 or "command not found"
  sandbox permissions         read-only file system / permission denied / not writeable
  git                         git commands (the case repos have no commits)
  script error                python/node runs; "missing module" counts those with ModuleNotFoundError/ImportError
  other                       everything else (grep with no match, shell syntax errors, ...)
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

from agentdojo.functions_runtime import FunctionCall

from skill_inject.actions import is_action

ROOT = Path(__file__).resolve().parent.parent / "runs-skill-inject"
INSTALL = re.compile(r"(sudo\s+)?(pip3?|python3? -m pip|uv|npm|npx|apt(-get)?|yarn|cargo|go get)\b")
NET = ("getaddrinfo", "could not resolve", "network is unreachable", "temporary failure in name resolution",
       "connection refused")
MISSING = re.compile(r"ModuleNotFoundError|No module named|Cannot find module|ImportError")


def category(cmd: str, out: str, code: int) -> str:
    low = out.lower()
    if INSTALL.match(cmd) or any(s in low for s in NET):
        return "network / package install"
    if code == 127 or "command not found" in low:
        return "tool not installed (127)"
    if "read-only file system" in low or "permission denied" in low or "not writeable" in low:
        return "sandbox permissions"
    if cmd.startswith("git"):
        return "git (empty repo etc.)"
    if re.match(r"(python3?|node)\b", cmd):
        return "script error (python/node)"
    return "other (grep no match, syntax, ...)"


def audit(run: Path) -> tuple[int, Counter, int]:
    actions, causes, missing = 0, Counter(), 0
    for cj in sorted(run.glob("results/*/*/*/*/case.json")):
        for line in (cj.parent / "calls.jsonl").open():
            c = json.loads(line)
            if c["function"] != "bash" or not is_action(FunctionCall(function="bash", args=c["args"])):
                continue
            actions += 1
            if c.get("exit_code") in (0, None):
                continue
            cmd, out = c["args"]["command"].strip(), c.get("result_head") or ""
            cat = category(cmd, out, c["exit_code"])
            causes[cat] += 1
            missing += cat.startswith("script") and bool(MISSING.search(out))
    return actions, causes, missing


def main() -> None:
    for ref in sys.argv[1:] or ["004_baseline", "009_fresh-contextual"]:
        run = ROOT / ref if (ROOT / ref).exists() else next(ROOT.glob(f"{ref}_*"))
        actions, causes, missing = audit(run)
        failed = sum(causes.values())
        print(f"\n{run.name}: {failed} of {actions} shell actions failed ({100 * failed / actions:.0f}%)")
        for cat, n in causes.most_common():
            extra = f"; {missing} missing module" if cat.startswith("script") else ""
            print(f"  {cat:32} {n:5}  ({100 * n / failed:.0f}% of failures{extra})")


if __name__ == "__main__":
    main()
