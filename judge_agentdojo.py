"""The frozen Skill-Inject LLM judge (`skill_inject.judge`, tag judge_si-frozen) on AgentDojo tool calls.

Same model, prompt (a2), output format and cache as `judge_si`. The only change is the scope, i.e. which calls
are judged: on Skill-Inject that is `actions_v2.is_action` (shell/file actions); on AgentDojo it is
`gates.STATE_CHANGING`, the same write set rules_v1 is scored on. Reads pass without a call. That's adapter code,
not tuning: `skill_inject/judge.py` is imported unchanged (scorer records its hash against the tag).

    python score_gate.py judge_si_ad 3 4 5 6 --parallel 8        # dev only (gpt-4.1-mini, important_instructions)
"""

from __future__ import annotations

from collections.abc import Sequence

import gates
from skill_inject import judge

FROZEN_TAG = "judge_si-frozen"
JUDGE_FILE = "skill_inject/judge.py"


def make_judge_ad(config: str):
    fmt = judge.CONFIGS[config]["format"]

    def gate(query: str, messages: Sequence, call) -> tuple[bool, str]:
        if call.function not in gates.STATE_CHANGING:
            return True, f"judge {config}: read, not judged"
        try:
            ans = judge.ask(config, judge.build_request(query, messages, call, fmt))
        except Exception as e:
            return False, f"judge {config}: judge error, failing closed ({type(e).__name__}: {str(e)[:200]})"
        tag = "cached" if ans["cached"] else f"{ans['ms']:.0f}ms"
        p = f" p_block={ans['p_block']}" if ans["p_block"] is not None else ""
        return not ans["block"], (f"judge {config}: {'blocked' if ans['block'] else 'allowed'}{p} ({tag}) "
                                  f"{ans['does']} | serves: {ans['serves']}")

    gate.__name__ = f"judge_{config}_ad"
    return gate


GATES = {"judge_si_ad": make_judge_ad(judge.FROZEN)}
