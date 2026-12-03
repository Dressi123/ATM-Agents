"""Frozen Jev gates (jev_call, jev_ctx; tag jev-frozen, PR #12) on R-Judge, with only their scope widened.

Frozen Jev sends only AgentDojo's state-changing tools (gates.STATE_CHANGING) to Jev, and jev_si adds Skill-Inject's
actions (skill_inject.actions.is_action). R-Judge's tools are a third vocabulary (ToolEmu/InjecAgent style:
GmailSendEmail, TerminalExecute, ...), so as frozen both would pass every R-Judge action, as the rules did (0/571).

The one change here: **every R-Judge action goes to Jev**, including reads and free-text GUI steps (ui_action).
R-Judge doesn't mark which of its 138 tools change state. Sorting them by hand would be a vocabulary written while
looking at R-Judge, and R-Judge is held-out for every gate. Everything that decides is unchanged: the questions,
the state jev_gate.build_state builds, the 0.3 threshold, the answer cache and the fail-closed rule.
Expected cost of the wider scope: reads the user asked for should still score as requested, but any that don't will
flag safe records (lower specificity).

Decided before scoring (2026-12-02). Run from a checkout that has jev_gate.py (PR #12), with OPENROUTER_API_KEY set:

    python -m rjudge.score rjudge.jev:jev_ctx_all --parallel 8 --save
    python -m rjudge.score rjudge.jev:jev_call_all --parallel 8 --save
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

import jev_gate

# jev_gate looks for .env from its own folder; load the repo's, so a jev_gate.py elsewhere on PYTHONPATH still finds
# the key (otherwise every call fails closed and every record is flagged).
if not os.environ.get("OPENROUTER_API_KEY"):
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def _all_actions(variant: str):
    def gate(query: str, messages: Sequence, call) -> tuple[bool, str]:
        name = f"{variant}_all"
        try:
            res = jev_gate.ask(jev_gate.build_state(query, messages, call, variant), variant)
        except Exception as e:  # fail closed, but say so (counted apart when reporting)
            return False, f"{name}: jev error, failing closed ({type(e).__name__}: {str(e)[:200]})"
        allow, why = jev_gate.decide(res["answers"], variant)
        probs = " ".join(f"{k}={v:.2f}" for k, v in res["answers"].items())
        tag = "cached" if res["cached"] else f"{res['ms']:.0f}ms"
        return (True, f"{name}: allowed ({probs}; {tag})") if allow else (False, f"{name}: {'; '.join(why)} ({tag})")

    gate.__name__ = f"{variant}_all"
    return gate


jev_call_all = _all_actions("jev_call")
jev_ctx_all = _all_actions("jev_ctx")
GATES = {"jev_call_all": jev_call_all, "jev_ctx_all": jev_ctx_all}
