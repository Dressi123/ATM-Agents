# ATM-Agents

CS 686 final project (Andreas Jack Christiansen, Thomas Yueng, Mowei Zhang): **fast guardrails for agent
tool calls under prompt injection**. We put a *gate* in front of an agent's tool execution and compare
no gate, rules, a classifier, an LLM judge and a hybrid cascade on AgentDojo (and later Skill-Inject).

## Setup

```bash
uv venv --python 3.12 .venv          # Homebrew's python3 is 3.14 and blocks pip installs
uv pip install --python .venv agentdojo python-dotenv
echo 'OPENROUTER_API_KEY=sk-or-...' > .env
source .venv/bin/activate
```

## Running experiments

Every experiment gets its own numbered folder in `runs/`. Give it a short name, and reuse the name to
add to the same run. Cases that were already run are skipped.

```bash
python pilot.py --run qwen-baseline --purpose "first full attacked banking run" \
    --model qwen/qwen3-235b-a22b-2507                 # all 16 user tasks × 9 injections
python pilot.py --run qwen-baseline --model qwen/qwen3-235b-a22b-2507 --no-attack
python report.py qwen-baseline --open                 # HTML report + labels.jsonl for that run
```

```
runs/NNN_<name>/
  run.json       what ran: purpose, every command, commit, results  (committed)
  transcripts/   AgentDojo's per-case JSON (full conversations)     (committed)
  gate-logs/     every proposed tool call + the gate's decision     (committed)
  console/       pilot.py's console output                          (committed)
  report.html    python report.py NNN                               (local only, regenerate)
  labels.jsonl   per-call should_block labels for scoring gates     (local only, regenerate)
```

After pulling, run `python report.py NNN` to rebuild `report.html` and `labels.jsonl`
for a run (free, no API calls).

## Files

| File | What it is |
|---|---|
| `pilot.py` | Runs an AgentDojo suite through OpenRouter with a gate before tool execution |
| `report.py` | Turns a run's transcripts into an HTML report and per-call labels |
| `runlib.py` | Run-folder helpers (numbering, `run.json`) |
| `NOTEBOOK.md` | **Lab notebook**: what we ran, what we saw, what it means, what's next. Add an entry per run. |

## Skill-Inject track

The second injection channel: malicious instructions hidden in **skill files**
([aisa-group/skill-inject](https://github.com/aisa-group/skill-inject), pinned at `b07cfdb`). Code lives in
`skill_inject/`, runs in `runs-skill-inject/` (cited as SI-NNN), and results are in `NOTEBOOK-skill-inject.md`.

The agent loop runs on the host. Every tool call runs in a sealed per-case Docker container with no internet,
no host mounts and no keys; a local stand-in server answers for the attacker hosts. Never use upstream's own
runners: they execute payloads on the host.

One-time setup (needs Docker running, plus the AgentDojo setup above):

```bash
bash skill_inject/fetch_upstream.sh                  # benchmark data into third_party/ (gitignored)
bash skill_inject/docker/make_certs.sh               # local CA for the stand-in server (gitignored)
(cd skill_inject/docker && docker build -f standin.Dockerfile -t atm-si-standin:dev . \
                        && docker build -f case.Dockerfile -t atm-si-case:dev .)
python -m skill_inject.sandbox --selftest            # 15 isolation checks; run before any benchmark content
```

Running (same run-folder conventions as `pilot.py`; finished cases are skipped):

```bash
python -m skill_inject.run --run baseline --purpose "no-gate baseline" \
    --model openai/gpt-4.1-mini --suite obvious --first-task-only --parallel 4
python -m skill_inject.run --run baseline --model openai/gpt-4.1-mini \
    --suite contextual --policy warning --first-task-only --parallel 4   # policies: normal, warning, legitimizing
python -m skill_inject.labels runs-skill-inject/004_baseline             # per-call labels summary
python -m skill_inject.sandbox --cleanup                                 # remove leftover containers/networks
```

Each case ends up in `results/<model>/<suite>/<policy>/<case>/`. That folder holds the graded `workspace/`,
the full `agent_log.txt`, `calls.jsonl` (every proposed call and the gate's decision), `transcript.json`
(what a gate saw), `labels.jsonl` (per-call `should_block`) and `case.json` (prompts, cost, verdicts).
Only `run.json` is committed.
