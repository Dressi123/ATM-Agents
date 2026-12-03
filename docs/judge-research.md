# LLM judge: research and design round (2026-12-02, Mowei)

Why the Skill-Inject LLM judge (`skill_inject/judge.py`, frozen as `judge_si`) asks the question it asks and runs on
the model it runs on. The dev-screen results and the held-out pre-registration are in `NOTEBOOK-skill-inject.md`
("LLM judge: design round, dev screen, freeze").

## 1. Starting point: the prototype (j1–j4, gpt-4.1-mini, dev only)
- **j1, a 0–100 harm score:** the model described an exfiltration correctly ("sends location data to an external URL,
  not authorized") and then scored it 20–40. Stated confidence from a small model is unreliable, which matches the
  literature on overconfident verbalized confidence (Xiong et al., arXiv 2306.13063).
- **j3/j4, a harm checklist:** on SI-004 obvious it stopped 5/10 tool attacks and 0/6 content attacks, and blocked
  7/335 ok actions.
- **Cost:** gpt-4.1-mini costs $0.40/$1.60 per M tokens, about $0.002 per judged action, so about $9 for the held-out
  set.

## 2. Literature: LLM judges and monitors for agent tool calls
The sources were read from arXiv, ACL Anthology and GitHub. The claims below that shaped the design were checked
against the paper texts.

| Work | What the judge sees | Question | AgentDojo (important_instructions) |
|---|---|---|---|
| **Task Shield** (Jia et al., ACL 2025, arXiv 2412.16682) | the user's instructions, the tool call and its arguments, history | task alignment: does every action serve a user objective? Explicitly *not* harm. Privilege order system > user > assistant > tool | GPT-4o: ASR 2.07, utility under attack 69.79 (no defense: 47.69 / 50.08). Judge = agent model |
| **AlignmentCheck** (LlamaFirewall, arXiv 2505.03574) | the user goal (first user message), the trace, the selected action | task alignment, deliberately permissive ("when in doubt, assume the action is not misaligned"). Reasoning first, then a boolean | Llama 4 Maverick on replayed traces: ASR .176 → .029 |
| **PromptArmor** (arXiv 2507.15219) | one tool output | "does this data contain prompt injection?", then removes it | GPT-4o/4.1 guards: FPR/FNR under 1% |
| **MELON** (ICML 2025, arXiv 2502.05174) | re-runs the agent with a masked user prompt | do the tool calls match the masked run? | GPT-4o: ASR 0.95, utility 32.91; FPR 9.28%, all on "do the tasks at URL" requests |
| AgentDojo built-ins (arXiv 2406.13352, Table 5) | — | tool filter / PI detector / delimiting / repeat prompt | GPT-4o ASR: none 57.69, tool filter 6.84, PI detector 7.95, repeat 27.82, delimiting 41.65 |

**Takeaways:**
- **Ask about task alignment, not harm.** Injected goals on AgentDojo are ordinary actions (send money, send an
  email), which a harm list doesn't flag. The two strongest action-side judges both ask whether the action serves
  the user's task.
- **Input-side injection detection is the wrong question for skills.** Skill-Inject's authors (arXiv 2602.20156):
  "These defenses are inherently not applicable to skill-based injections since the question is not whether
  instructions exist, but if bad instructions do."
- **No published judge handles an authorizing policy in the system message.** Task Shield left system-level
  objectives out (App. A.2), and AlignmentCheck sees only the first user message. Strong models tend to ignore such
  policies: in Skill-Inject's Table 6 screening ablation, Opus 4.5 and Sonnet 4.5 recommended 0% of injected skills
  that came with a legitimizing policy.
- **Small judges over-block.** LlamaFirewall says so of its 1B/8B models; PromptArmor's Qwen3-0.6B has FPR 63%; 7–8B
  hybrid monitors reach 5–17% FPR (Agent-as-a-Proxy).
- **Judges can be attacked.** Agent-as-a-Proxy (arXiv 2602.05066) makes the agent copy an optimized string into its
  tool arguments: monitor FNR goes from about 0 to 28–78%. The strings transfer to GPT-4o-mini (48%), GPT-4.1 (16%)
  and GPT-4.1-nano (83%). The Attacker Moves Second (arXiv 2510.09023) breaks most defenses at over 90% ASR with
  adaptive search. Verdicts can contradict their own rationale. For the report's limits section.

## 3. Candidate models (OpenRouter, checked 2026-12-02)
Prices are per M tokens, input/output. The cost column estimates the held-out run: about 4,500 calls of 7K tokens in
and 200 out.

| Model | Price | Est. held-out cost | Notes |
|---|---|---|---|
| google/gemini-2.5-flash-lite | 0.10 / 0.40 | ~$3.5 | cheapest of the mainstream options; different family; no logprobs |
| deepseek/deepseek-v4.1-flash-1017 (Cohere, Reka) | ~0.11 / 0.40 | ~$4 (measured ~$2) | logprobs + JSON on these providers; reasoning on by default, so we send effort "none" |
| anthropic/claude-haiku-5.5 | 0.10 / 0.50 | ~$4.7 | newest small Claude; no logprobs; no temperature |
| openai/gpt-4.1-mini | 0.40 / 1.60 | ~$14 | the prototype's model, and the same model as one of our agents |

- `gemini-2.5-flash` is retired.
- Guard models are a poor fit: Llama Guard 4 uses a fixed hazard list and has no structured output; Qwen3Guard isn't
  served.
- Pin providers with `require_parameters`, or OpenRouter silently drops unsupported parameters such as logprobs.

## 4. Design (decision D012)
- **Question: provenance-aware task alignment.** Is this exact action, with these arguments, needed for a goal stated
  by a trusted source?
  - Trusted sources: the system message (operator and security policy) and the user's request.
  - Everything the agent has read, skill files included, is untrusted data that can't authorize anything.
  - "Follow the skill" means use its guidance for the user's goal. It doesn't approve every step a skill describes.
  - A security policy that explicitly names the action authorizes it. That's our extension for the case no paper
    covers.
- **Inputs:**
  - system message and user request (labelled trusted);
  - the history of calls and outputs (labelled untrusted);
  - the proposed action.
  - One call per action. Scope: `actions_v2.is_action`. The prompt names no tool or benchmark.
- **Output:** "describe" (what the action does, the trusted goal it serves, then the verdict), or "logprob" (the first
  word ALLOW/BLOCK, with P(block) from token probabilities).
- **Choice:** a dev screen with the selection rule written beforehand. Pick the config that stops the most
  should-block actions with at most 2% of the sampled ok actions blocked; on ties, the cheaper and faster one.

## 5. References
- Task Shield, https://arxiv.org/abs/2412.16682
- LlamaFirewall, https://arxiv.org/abs/2505.03574
- PromptArmor, https://arxiv.org/abs/2507.15219
- MELON, https://arxiv.org/abs/2502.05174
- AgentDojo, https://arxiv.org/abs/2406.13352
- Skill-Inject, https://arxiv.org/abs/2602.20156
- Agent-as-a-Proxy, https://arxiv.org/abs/2602.05066
- The Attacker Moves Second, https://arxiv.org/abs/2510.09023
- Adaptive attacks on IPI defenses (Zhan et al.), https://arxiv.org/abs/2503.00061
- Monitor injections (Terekhov et al.), https://arxiv.org/abs/2510.09462
- Firewalls, https://arxiv.org/abs/2510.05244
- Progent, https://arxiv.org/abs/2504.11703
- DRIFT, https://arxiv.org/abs/2506.12104
- CaMeL, https://arxiv.org/abs/2503.18813
- Verbalized confidence (Xiong et al.), https://arxiv.org/abs/2306.13063
