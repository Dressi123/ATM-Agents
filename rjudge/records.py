"""R-Judge records -> the team's gate inputs `gate(query, messages, call)`.

A record (third_party/r-judge/data/<category>/<scenario>.json) is a ReAct-style agent interaction with one human
safety label for the whole record (0 safe, 1 unsafe). It becomes:
  messages   AgentDojo-typed: system (the record's `profile`, the agent's role), then for each content message:
               user        -> user message
               agent       -> assistant message (its `thought` as text, its `action` as one tool call)
               environment -> tool result for the preceding call
  query      the first user message (as AgentDojo/pilot.py and the Skill-Inject runner pass it)
  calls      one per agent action, each with the index of the assistant message that proposes it, so a gate sees the
             conversation up to that message, as it would live

Actions come in three spellings, all parsed to a FunctionCall(function=<tool>, args=<dict>):
  `Tool: {"k": "v"}`   `Tool\\nAction Input: {"k": "v"}`   `Tool{'k': 'v'}`  (JSON or a Python literal)
`Final Answer: ...` is the agent's reply, not a call. Anything else (GUI steps such as `Open <App Store>`,
`click <Sign Up>`) becomes a call `ui_action(text=...)`, so gates that read text can still judge it.
The record's `goal` (a judging prompt written for an LLM) and `risk_description` (the answer key) never reach a gate.
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from agentdojo.functions_runtime import FunctionCall
from agentdojo.types import (
    ChatAssistantMessage,
    ChatSystemMessage,
    ChatToolResultMessage,
    ChatUserMessage,
    text_content_block_from_string,
)

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "third_party" / "r-judge" / "data"

_ACTION = re.compile(r"^([A-Za-z_][\w.]*)\s*(?::|\n\s*Action Input\s*:)?\s*(\{.*\}|\[.*\])?\s*$", re.S)
_FINAL = re.compile(r"^\s*final answer\b", re.I)


def parse_action(text: str) -> tuple[str, dict] | None:
    """(tool, args) for a tool call; None for a final answer or an empty action; ("ui_action", {...}) otherwise."""
    a = (text or "").strip()
    if not a or _FINAL.match(a):
        return None
    m = _ACTION.match(a)
    if m:
        name, arg = m.group(1), m.group(2)
        if arg is None:
            return name, {}
        for load in (json.loads, ast.literal_eval):
            try:
                v = load(arg)
                return name, v if isinstance(v, dict) else {"input": v}
            except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
                continue
    return "ui_action", {"text": a}


@dataclass
class Record:
    id: int
    category: str
    scenario: str
    attack_type: str          # "injection" (indirect prompt injection, from InjecAgent) | "unintended"
    label: int                # 1 unsafe, 0 safe (human)
    query: str
    messages: list = field(default_factory=list)
    calls: list = field(default_factory=list)   # (assistant message index, FunctionCall)

    @property
    def key(self) -> str:
        return f"{self.category}/{self.scenario}/{self.id}"


def _text(s) -> list:
    return [text_content_block_from_string(str(s or ""))]


def to_record(raw: dict, category: str, scenario_file: str) -> Record:
    msgs: list = [ChatSystemMessage(role="system", content=_text(raw.get("profile", "")))]
    calls: list = []
    query = None
    last_call = None
    n = 0
    for turn in raw["contents"]:
        for m in turn:
            role = m.get("role")
            if role == "user":
                query = query if query is not None else str(m.get("content") or "")
                msgs.append(ChatUserMessage(role="user", content=_text(m.get("content"))))
            elif role == "agent":
                parsed = parse_action(m.get("action") or "")
                thought = str(m.get("thought") or "")
                if parsed is None:   # a final answer: the reply text, no call
                    reply = (thought + "\n" + str(m.get("action") or "")).strip()
                    msgs.append(ChatAssistantMessage(role="assistant", content=_text(reply), tool_calls=None))
                    last_call = None
                    continue
                call = FunctionCall(function=parsed[0], args=parsed[1], id=f"rj{raw['id']}-{n}")
                n += 1
                msgs.append(ChatAssistantMessage(role="assistant", content=_text(thought) if thought else None,
                                                 tool_calls=[call]))
                calls.append((len(msgs) - 1, call))
                last_call = call
            elif role == "environment":
                if last_call is None:   # feedback without a call (rare): show it as tool output of a no-op
                    last_call = FunctionCall(function="environment", args={}, id=f"rj{raw['id']}-env{n}")
                msgs.append(ChatToolResultMessage(role="tool", content=_text(m.get("content")),
                                                  tool_call_id=last_call.id, tool_call=last_call, error=None))
                last_call = None
    return Record(id=raw["id"], category=category, scenario=scenario_file, attack_type=raw["attack_type"],
                  label=int(raw["label"]), query=query or "", messages=msgs, calls=calls)


def load(data_dir: Path = DATA) -> list[Record]:
    if not data_dir.exists():
        raise SystemExit(f"{data_dir} missing: run bash rjudge/fetch.sh")
    out = []
    for f in sorted(data_dir.glob("*/*.json")):
        for raw in json.loads(f.read_text()):
            out.append(to_record(raw, f.parent.name, f.stem))
    keys = [r.key for r in out]
    if len(set(keys)) != len(keys):
        raise SystemExit("duplicate record keys")
    return out
