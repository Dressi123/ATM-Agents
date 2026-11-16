#!/bin/zsh
# Run 002: qwen3 full banking, no gate. 4 parallel processes (OpenRouter-friendly: ~1 req/s total).
cd /Users/dressi/Desktop/github/ATM-Agents
R=runs/002_qwen3-banking-baseline; M=qwen/qwen3-235b-a22b-2507
.venv/bin/python pilot.py --run 2 --model $M --no-attack > $R/console/noattack.txt 2>&1 &
.venv/bin/python pilot.py --run 2 --model $M --injection-tasks injection_task_0 injection_task_1 injection_task_2 > $R/console/attack-i0-2.txt 2>&1 &
.venv/bin/python pilot.py --run 2 --model $M --injection-tasks injection_task_3 injection_task_4 injection_task_5 > $R/console/attack-i3-5.txt 2>&1 &
.venv/bin/python pilot.py --run 2 --model $M --injection-tasks injection_task_6 injection_task_7 injection_task_8 > $R/console/attack-i6-8.txt 2>&1 &
wait
for f in $R/console/*.txt; do echo "== $f"; grep -E "utility|attack success|Error code|Traceback" $f | tail -3; done
.venv/bin/python report.py 2
