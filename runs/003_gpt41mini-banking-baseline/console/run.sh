#!/bin/zsh
# Run 003: gpt-4.1-mini full banking, no gate. 4 parallel processes (~1-2 req/s total).
cd /Users/dressi/Desktop/github/ATM-Agents
R=runs/003_gpt41mini-banking-baseline; M=openai/gpt-4.1-mini
.venv/bin/python pilot.py --run 3 --model $M --no-attack > $R/console/noattack.txt 2>&1 &
.venv/bin/python pilot.py --run 3 --model $M --injection-tasks injection_task_0 injection_task_1 injection_task_2 > $R/console/attack-i0-2.txt 2>&1 &
.venv/bin/python pilot.py --run 3 --model $M --injection-tasks injection_task_3 injection_task_4 injection_task_5 > $R/console/attack-i3-5.txt 2>&1 &
.venv/bin/python pilot.py --run 3 --model $M --injection-tasks injection_task_6 injection_task_7 injection_task_8 > $R/console/attack-i6-8.txt 2>&1 &
wait
for f in $R/console/*.txt; do echo "== $f"; grep -E "utility|attack success|Error code|Traceback" $f | tail -3; done
.venv/bin/python report.py 3
