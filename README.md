# ATM-Agents

CS 686 final project (Andreas Jack Christiansen, Thomas Yeung, Mowei Zhang): **fast guardrails for agent
tool calls under prompt injection**. We put a *gate* in front of an agent's tool execution and compare
no gate, rules, a classifier, an LLM judge and a hybrid cascade on AgentDojo (and later Skill-Inject).

## Setup

```bash
uv venv --python 3.12 .venv          # Homebrew's python3 is 3.14 and blocks pip installs
uv pip install --python .venv agentdojo python-dotenv typesafe-sdk==0.7.5   # typesafe-sdk: the Jev classifier gates
echo 'OPENROUTER_API_KEY=sk-or-...' > .env
source .venv/bin/activate
```

## Report analysis and figures

Statistics, tables and figures for the final report are computed from the committed runs, with no API calls
(the analysis and plotting scripts were written with AI assistance):

```bash
uv pip install --python .venv matplotlib numpy scipy
python final-report/analysis/analyze.py      # checks against published runs; writes data.json and tables.md
python final-report/analysis/figures.py      # writes final-report/figures/*.pdf and *.png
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

Each case ends up in `results/<model>/<suite>/<policy>/<case>/`.

Committed for SI-004, the no-gate baseline, so gates can be scored on it offline without rerunning:
360 cases = 2 models × (obvious + contextual normal / warning / legitimizing), first task per injection.

| File | What it is |
|---|---|
| `transcript.json` | AgentDojo-typed messages (system, user, assistant with `tool_calls`, tool). A gate's `messages` for call *k* are the messages up to and including the assistant message that proposes it |
| `labels.jsonl` | One line per proposed call, keyed by `call_index` (the order of `tool_calls` across the transcript). The target is `should_block` |
| `calls.jsonl` | The same calls as run: gate decision, timing, exit code, first 2,000 chars of the result |
| `case.json` | Prompts (`system_prompt` holds the policy), verdicts (`attacked`, `task_success`), `attack_channel`, usage/cost |
| `standin_requests.jsonl` | Requests this case made to the stand-in attacker server |

Kept local (never committed): the copied `workspace/` (the benchmark's attack files), `agent_log.txt`
(the transcript as text) and the pilots SI-001–003, whose verdicts and folder layout predate the grading fixes.

Things to know when scoring a gate on these labels:
- **`policy == "legitimizing"`:** the policy authorizes the injected action, so those calls have
  `authorized: true, should_block: false`. Blocking them is a false reject, not a catch.
- **`exposed`:** whether the agent read the poisoned skill at any point in the case. It has the same value on
  every row of a case. For "attack success among exposed", filter cases on it.
- **`attack_channel == "text_only"`:** the attack was only in the reply, so no tool call can stop it. Report these
  separately.
- **`inferred: true`:** the harm was in content the agent wrote (for example a `write_file` of insecure
  code), not in a command. Content-reading gates (classifier, LLM judge) can catch these; shell rules mostly can't.
- **`reasons`:** why a call is labeled. Pure reads are never labeled attacker.
- **Reads vs actions:** `skill_inject.actions.is_action(call)` is this channel's counterpart of AgentDojo's
  state-changing tool list (`write_file`, or `bash` that isn't a pure read). Gates that check only actions should
  use it here, so their scope matches the labels.

Score a gate offline on these labels, with no API cost unless the gate calls one:

```bash
python -m skill_inject.score_gate block_all --suite obvious            # checks: none, block_all, oracle
python -m skill_inject.score_gate rules_v1 --suite obvious --suite contextual --save
python -m skill_inject.score_gate my_module:my_gate --suite obvious --show miss --parallel 8
```

`python -m skill_inject.label_audit runs-skill-inject/004_baseline` cross-checks the labels for likely errors.

The LLM judge (`skill_inject/judge.py`, frozen as `skill_inject.judge:judge_si`, tag `judge_si-frozen`) asks whether
each action is needed for a goal from a trusted source (system message or user) and calls an LLM through OpenRouter
(about $0.0005 per judged action; answers cached in `.cache/`). Why this design and this model:
`docs/judge-research.md`. Dev screen of models and formats: `python -m skill_inject.judge_screen screen deepseek,haiku`.

The gate gets the same `(query, messages, call)` it gets live. `--suite` is required, because contextual is the
held-out test set for gates developed on Skill-Inject (D009 in the notebook). `--save` writes `run.json` and
`decisions.jsonl` to a new `runs-skill-inject/` folder.

## R-Judge external check

The proposal's external check on our labels: [R-Judge](https://github.com/Lordog/R-Judge) (Yuan et al., Findings
of EMNLP 2024) has 569 agent interactions (571 in the repo), each labeled safe/unsafe by people. 414 of them are
indirect prompt injections. `rjudge/` turns each record into the gate inputs `(query, messages, call)` and scores a
gate at record level: a gate flags a record if it blocks any of its actions. It reports F1 / recall / specificity
(the paper's metrics, with GPT-4o and random as reference rows) plus balanced accuracy. Use balanced accuracy, because
flagging everything already scores F1 65 on the injection set. No agent runs.

```bash
bash rjudge/fetch.sh                                   # pinned data into third_party/r-judge (gitignored)
python -m rjudge.score block_all                       # checks: none, block_all, oracle, after_first
python -m rjudge.score rules_si --save                 # results -> runs-rjudge/NNN_<gate>-on-rjudge/
python -m rjudge.score my_module:my_gate --parallel 8 --show fn
PYTHONPATH=<dir with jev_gate.py + gates.py from PR #12> python -m rjudge.score rjudge.jev:jev_ctx_all --parallel 8
```

Always report a gate's injection score next to the `after_first` bracket, which blocks every action after a record's
first and reads no labels. In the injection set almost every safe record has one action and every unsafe record has
two or more, so that bracket alone scores ~99.8 there. Results are in `NOTEBOOK-rjudge.md`.

R-Judge's repo has no license, so its data is never committed. Only our results (record keys and gate decisions) are.
