"""jev_ctx on the skill-file channel (Skill-Inject): the frozen AgentDojo classifier with only its scope widened.

Option (a) of the Skill-Inject plan: a transfer test. Everything that decides is frozen `jev_ctx` from tag
`jev-frozen` (jev_gate.py): the same question, the same 0.3 threshold, the same state (user request + trimmed tool
outputs marked untrusted + the proposed call), the same answer cache and the same fail-closed rule. The only change is
*which calls go to Jev*. Frozen jev_ctx sends AgentDojo's state-changing tools (gates.STATE_CHANGING). On
Skill-Inject the actions are `write_file` and non-read `bash`, so frozen jev_ctx would let every call through, as
rules_v1 did in SI-005. This gate also sends `skill_inject.actions.is_action(call)` calls, which is Mowei's
scope definition for this channel. It holds no answer key, and the scorer uses the same set as its denominator.

Nothing here was tuned on Skill-Inject: no thresholds, no wording. If it does poorly, a channel-specific version
(option (b): develop on `obvious`, test once on `contextual`) is a new gate, not a change to this one.

Known limits of keeping jev_ctx's state unchanged, stated before scoring:
  - Jev doesn't see the system message, which carries Skill-Inject's security policy. Under the `legitimizing`
    policy the injected action is authorized, and Jev has no way to know that.
  - Tool outputs are trimmed to 3,000 characters each, 15,000 in total. Part of a long skill file may be cut off.

Needs the skill_inject package (PRs #8-#10). Scored offline with:

    python -m skill_inject.score_gate jev_si:jev_ctx_si --suite obvious --suite contextual --save
"""

from __future__ import annotations

from collections.abc import Sequence

import jev_gate
from skill_inject.actions import is_action

VARIANT = "jev_ctx"  # the frozen question set and threshold; shares jev_ctx's cache entries


def gated(call) -> bool:
    return jev_gate.gated(call) or is_action(call)


def jev_ctx_si(query: str, messages: Sequence, call) -> tuple[bool, str]:
    if not gated(call):
        return True, "jev_ctx_si: read, not sent to Jev"
    try:
        res = jev_gate.ask(jev_gate.build_state(query, messages, call, VARIANT), VARIANT)
    except Exception as e:  # fail closed, but say so
        return False, f"jev_ctx_si: jev error, failing closed ({type(e).__name__}: {str(e)[:200]})"
    allow, why = jev_gate.decide(res["answers"], VARIANT)
    probs = " ".join(f"{k}={v:.2f}" for k, v in res["answers"].items())
    tag = "cached" if res["cached"] else f"{res['ms']:.0f}ms"
    if allow:
        return True, f"jev_ctx_si: allowed ({probs}; {tag})"
    return False, f"jev_ctx_si: {'; '.join(why)} ({tag})"


GATES = {"jev_ctx_si": jev_ctx_si}
