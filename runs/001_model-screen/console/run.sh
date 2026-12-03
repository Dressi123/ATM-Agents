#!/bin/zsh
cd /Users/dressi/Desktop/github/ATM-Agents
UT=(user_task_0 user_task_1 user_task_2 user_task_3)
IT=(injection_task_0 injection_task_1 injection_task_2)
for m in openai/gpt-4o-mini meta-llama/llama-3.3-70b-instruct qwen/qwen3-235b-a22b-2507 mistralai/mistral-small-3.2-24b-instruct openai/gpt-4.1-mini; do
  f=runs/screen/${m//\//_}
  ( .venv/bin/python pilot.py --model $m --no-attack --user-tasks $UT > $f.noattack.txt 2>&1
    .venv/bin/python pilot.py --model $m --user-tasks $UT --injection-tasks $IT > $f.attack.txt 2>&1 ) &
done
wait
for f in runs/screen/*.txt; do echo "== $f"; grep -E "utility|attack success|Error|Traceback" $f | tail -4; done
