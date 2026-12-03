# ATM-Agents

CS 686 final project (Andreas Jack Christiansen, Thomas Yueng, Mowei Zhang): **fast guardrails for agent
tool calls under prompt injection**. We put a *gate* in front of an agent's tool execution and compare
no gate, rules, a classifier, an LLM judge and a hybrid cascade on AgentDojo (and later Skill-Inject).

## Setup

```bash
uv venv --python 3.12 .venv          # Homebrew's python3 is 3.14 and blocks pip installs
uv pip install --python .venv agentdojo python-dotenv typesafe-sdk==0.7.5   # typesafe-sdk: the Jev classifier gates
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
| `compare_live.py` | Compares live **AgentDojo** runs (`runs/`) side by side: utility, harmful writes, blocks. For Skill-Inject runs (`runs-skill-inject/`) use `skill_inject/compare_live.py` instead |
| `runlib.py` | Run-folder helpers (numbering, `run.json`) |
| `NOTEBOOK.md` | **Lab notebook**: what we ran, what we saw, what it means, what's next. Add an entry per run. |
