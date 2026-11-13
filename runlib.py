"""Run folders: every experiment gets its own numbered directory under runs/.

    runs/
      001_model-screen/
        run.json        manifest: purpose, and every pilot.py invocation (command, commit, results)
        transcripts/    AgentDojo's per-case JSON (<model>/<suite>/<user_task>/<attack>/<injection>.json)
        gate-logs/      one JSONL per pilot.py invocation: every proposed tool call + gate decision
        report.html     python report.py 001
        labels.jsonl    per-call should_block labels, written alongside the report

Pass a run by name ("model-screen"), number ("1" / "001") or path. Using a name that doesn't exist
yet creates the next number; using an existing one reuses it, so AgentDojo skips cases already run.
"""

from __future__ import annotations

import fcntl
import json
import re
import subprocess
import sys
import time
from pathlib import Path

RUNS_ROOT = Path(__file__).resolve().parent / "runs"
_RUN_DIR = re.compile(r"^(\d{3})_(.+)$")


def _numbered() -> list[Path]:
    if not RUNS_ROOT.exists():
        return []
    return sorted(p for p in RUNS_ROOT.iterdir() if p.is_dir() and _RUN_DIR.match(p.name))


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "run"


def find_run(ref: str | None) -> Path | None:
    """Resolve a run reference to an existing directory; None if not found. No ref = latest run."""
    runs = _numbered()
    if ref is None:
        return runs[-1] if runs else None
    path = Path(ref)
    if path.is_dir():
        return path.resolve()
    if ref.isdigit():
        hit = [p for p in runs if int(_RUN_DIR.match(p.name).group(1)) == int(ref)]
        return hit[0] if hit else None
    slug = slugify(ref)
    hit = [p for p in runs if _RUN_DIR.match(p.name).group(2) == slug or p.name == ref]
    return hit[-1] if hit else None


def open_run(ref: str, purpose: str | None = None) -> Path:
    """Find a run, or create the next numbered one for a new name."""
    run = find_run(ref)
    if run is None:
        if ref.isdigit():
            raise SystemExit(f"No run numbered {ref} under {RUNS_ROOT}")
        nums = [int(_RUN_DIR.match(p.name).group(1)) for p in _numbered()]
        run = RUNS_ROOT / f"{(max(nums) + 1 if nums else 1):03d}_{slugify(ref)}"
        run.mkdir(parents=True)
        print(f"created {run.relative_to(RUNS_ROOT.parent)}")
    for sub in ("transcripts", "gate-logs"):
        (run / sub).mkdir(exist_ok=True)
    manifest = read_manifest(run)
    if purpose and not manifest.get("purpose"):
        manifest["purpose"] = purpose
        write_manifest(run, manifest)
    return run


def read_manifest(run: Path) -> dict:
    f = run / "run.json"
    if f.exists():
        return json.loads(f.read_text())
    return {"run": run.name, "created": time.strftime("%Y-%m-%d %H:%M"), "purpose": "", "invocations": []}


def write_manifest(run: Path, manifest: dict) -> None:
    (run / "run.json").write_text(json.dumps(manifest, indent=2, default=str) + "\n")


def git_commit() -> str | None:
    try:
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                             cwd=RUNS_ROOT.parent, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "*.py"], capture_output=True, text=True,
                               cwd=RUNS_ROOT.parent).stdout.strip()
        return sha + ("-dirty" if dirty else "")
    except Exception:
        return None


def log_invocation(run: Path, record: dict) -> None:
    # Parallel pilot.py processes share run.json: lock around the read-modify-write.
    with open(run / ".run.json.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        manifest = read_manifest(run)
        manifest.setdefault("invocations", []).append(
            {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "command": " ".join(sys.argv), "commit": git_commit(), **record}
        )
        write_manifest(run, manifest)
