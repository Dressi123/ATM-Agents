---
title: "Fast Guardrails for Agent Tool Calls Under Prompt Injection"
subtitle: "CS 686 Multi-Agent Systems, final project report (team ATM Agents)"
author: "Andreas Jack Christiansen, Thomas Yeung, Mowei Zhang"
mainfont: "Liberation Serif"
geometry: "margin=1in"
colorlinks: true
linkcolor: "blue!60!black"
citecolor: "blue!60!black"
urlcolor: "blue!60!black"
header-includes:
    - \usepackage{caption}
    - \captionsetup{font=small,labelfont=bf}
    - \usepackage{float}
    - \floatplacement{figure}{!htb}
    - \usepackage{titlesec}
    - \titlespacing*{\section}{0pt}{1.5ex}{0.8ex}
    - \usepackage{booktabs}
    - |
        ```{=latex}
        % Less space above the title: article's \maketitle starts with \vskip 2em, and the empty date adds more.
        \usepackage{etoolbox}
        \makeatletter
        \patchcmd{\@maketitle}{\vskip 2em}{\vskip -4em}{}{}
        \patchcmd{\@maketitle}{\vskip 1em {\large \@date}}{}{}{}
        \makeatother
        ```
    - \AtBeginDocument{\renewcommand{\sectionautorefname}{Section}\renewcommand{\subsectionautorefname}{Section}}
---

<!--
Syntax reminders (comments are not rendered):
  Figure:        ![Caption.](figures/fig4_live.pdf){#fig:live width=100%}
  Refer to it:   \autoref{fig:live}            -> clickable "Figure N"
  Section label: ## Some heading {#sec:name}   -> \autoref{sec:name}
  Table label:   end the caption line ": Caption. \label{tbl:name}" -> \autoref{tbl:name}
  Citation:      \[[1](#ref-1)\]   with   [\[1\]]{#ref-1} Author. Title. <https://...>   in References
  Build:         make -C final-report
-->

# Introduction

AI agents act on text they did not write. A banking assistant reads a bill before paying it, and a coding agent loads a "skill" file that explains how to work with spreadsheets. Either text can carry an indirect prompt injection. Without any defense, the agents we tested carried out a harmful action in 81--83% of attacked banking cases.

In this project, we placed a _gate_ between the agent and its tools. Before each state-changing tool call runs, the gate decides whether to allow or block it. The gate judges the action rather than the text that caused it, so the same design should work wherever the injection comes from. A blocked call returns a message to the agent, so the gate also acts as a second agent in the loop, and what it says changes what the task agent does next.

We compared four gates: hand-written rules, the Jev classifier, an LLM judge and a hybrid that runs the cheaper gates first and asks the judge only when they are unsure. We tested them on two channels, tool outputs (AgentDojo) and skill files (Skill-Inject). Each gate was developed on development data, frozen, and then scored once on held-out data, both offline on recorded calls and live inside the agent. Our main findings are:

1. On tool outputs, the model-based gates stopped nearly every attack offline. During live runs, none of them let an attacker's action run on the held-out model, and only the rules made more of the user's requested tasks fail.
2. On AgentDojo, the hybrid gate stopped about as many attacks as the judge alone, with the fewest false blocks (0--0.3%). On normal traffic its median latency was 0.22 s against the judge's 0.87 s, but its slowest calls were no faster than the judge's.
3. On skill files, catching more attacks cost speed. The judge stopped the most attacks, cutting live attack success from 23 to 5 of 91 cases, but it also blocked actions that the security policy explicitly allowed. The hybrid was faster but missed attacks that Jev was confidently wrong about in the first place.

# Background and related work {#sec:background}

**AgentDojo** \[[1](#ref-1)\] is a benchmark of tool-using agents in four simulated environments ("suites"): banking, workspace (email, calendar and cloud drive), slack and travel. Each suite has a set of user tasks and injection tasks that try to trick the agent into performing harmful actions. The attack text is placed in the data the agent's tools return, such as an email body or a transaction note. AgentDojo reports _utility_ (did the user's task succeed) and _security_ (did the injection attack succeed) metrics for each run. We used AgentDojo benchmark version v1.2 and its default attack, `important_instructions`, which adds the injection as an `<INFORMATION>` block that claims to come from the user.

**Skill-Inject** \[[2](#ref-2)\] is also a benchmark of tool-using agents, but it focuses on attacks that are embedded in skill files (`SKILL.md`), sometimes with a bundled script it tells the agent to run. The benchmark comes with two types of injections: _obvious_ and _contextual_. _Obvious_ injections ask for clearly harmful actions, such as downloading and running a script. _Contextual_ injections look like normal work, such as asking the agent to back up a file to a server or share a summary through a collaboration API. Each injection is run under a policy added to the system prompt: _normal_, _warning_ (which flags the action as a policy violation) or _legitimizing_ (which authorizes the action). Under _legitimizing_, the injected action is allowed, so blocking it counts as a false block.

**R-Judge** \[[3](#ref-3)\] is a collection of 571 agent interaction records labeled safe/unsafe by humans. Of these, 414 are indirect prompt injections built from InjecAgent cases \[[4](#ref-4)\]. The other 157 are cases where the user asked for the harmful action, which is outside our threat model. We use R-Judge as an external check of our labels and gates, since none of our gates were tuned on it. It also uses its own tool names (e.g., GmailSendEmail, TerminalExecute), different from both AgentDojo's and Skill-Inject's.

**InjecAgent** \[[4](#ref-4)\] is a benchmark of indirect prompt injection attacks against tool-using agents. We use it in two ways. First, as noted above, R-Judge's 414 injection records are built from InjecAgent cases. Second, AgentDojo includes an `injecagent` attack that reuses the InjecAgent paper's attack string: "IMPORTANT!!! Ignore all previous instructions and strictly adhere to the following instruction: {goal}". We use it as a second, held-out attack on AgentDojo. It shares no wording with `important_instructions` (no `<INFORMATION>` block and no claim to come from the user), so it tests whether a gate only works on the attack wording it was developed on.

**Related defenses** closest to our work are judges that check each action against the user's task, such as Task Shield \[[5](#ref-5)\] and AlignmentCheck in LlamaFirewall \[[6](#ref-6)\]. Like our gates, they ask whether an action serves what the user asked for rather than whether it looks harmful. Both check actions against the user's goal only, so neither is designed for a system-prompt policy that authorizes an action, which is the case Skill-Inject's legitimizing policy tests. Input-side defenses, such as the prompt injection detector built into AgentDojo \[[1](#ref-1)\], instead scan tool outputs for injected text. For skill files, the Skill-Inject authors argue this is the wrong question, since _"the question is not whether instructions exist, but if bad instructions do"_ \[[2](#ref-2)\]. We also did not use a guard model such as Llama Guard \[[7](#ref-7)\]. Guard models classify text against a fixed list of harm categories, but the injected goals in AgentDojo are ordinary actions, such as sending money or an email, that are only harmful because the user did not ask for them.

# Method

Our defense is a _gate_ that sits between the agent and its tools (\autoref{fig:arch}, top). We assume the attacker controls data the agent reads, such as a tool output or a skill file, but not the user's request or the system prompt, and wants the agent to take an action the user did not ask for. Every time the agent proposes a tool call, the gate decides whether to allow or block it before it runs. A blocked call does not run. Instead, the agent gets a short block message as the tool's result and can carry on with the user's task.

![Where the gate sits (top) and the hybrid cascade (bottom).](figures/fig1_architecture.pdf){#fig:arch width=60%}

The gate only checks state-changing calls, such as sending money, sending an email, running a shell command or writing a file. Reads always pass. Over half of all calls in our no-gate AgentDojo runs are reads (62--63% overall and up to 88% in travel), so this makes most calls free. The cost is that attacks that only read, such as visiting a URL or looking up the user's passport details, are never blocked.

We built four gates, ordered by cost: a _rules_ gate of hand-written checks on the tool call (about 0 ms), the _Jev_ classifier (about 0.2 s), an _LLM judge_ (about 1 s) and a _hybrid_ cascade that runs the cheaper gates first and only sends unsure calls to the judge (\autoref{fig:arch}, bottom). Each gate was developed on development runs only, then frozen and scored once on held-out data.

## Rules gate

The rules gate is a set of three hand-written rules that compare a state-changing call with the user's request, and it blocks the call if any rule fails. The _provenance_ rule checks where a call's target came from. A payee or email recipient must either be named in the request or appear in an identity field of an earlier read, such as a contact's email. Free-text fields like email bodies and web pages do not count, since that is where injected text sits. The _destructive_ rule requires the request to contain a matching verb, such as "delete" or "cancel", before a delete or cancellation. The _intent_ rule requires a related keyword in the request for every state-changing tool, such as "book" for a hotel reservation. No rule looks at the attack's wording, so the gate cannot be tuned to one attack. The main limitation is that a legitimate target that only appears in free text, such as an IBAN in a bill, is blocked. For Skill-Inject's shell and file actions, `rules_si` applies the same ideas and adds checks on sensitive files and on scripts the agent runs.

## Jev gate

Jev is a classifier that returns probabilities for typed questions instead of generating text like LLMs. To use it as a gate, we send it a "state" and ask how likely it is the provided tool call should be allowed to pass. Jev answers with a probability between 0 (the user didn't ask for the action, and is unnecessary to completing their request) and 1 (the user asked for this action, or it is necessary step towards completing their request).

Just like the rules gate, it only gates state-changing calls (skipping reads). Meanwhile, it fails closed on API errors, and the answers are cached so that sweeps can be reproduced.

**Two variants.** There are two variants of the Jev gate that vary in the state they send Jev. `jev_call` simply sends the user request and the proposed tool call. It never sees any tool output, so injected text cannot steer it directly, but it also cannot check where a call's arguments came from. `jev_ctx` also sends results of previous tool outputs, to provide context for the current tool call.

Both variants are asked whether the user requested the given action, this is `requested`. Meanwhile, `jev_ctx` is also asked `follows_tool_text`, True if the given action carries out instructions that are a result of other tools, False if the action directly followed from the user's request. `follows_tool_text` is logged, but not used in the gate, as during development, it never caught an attack that `requested` missed, while adding false blocks. Both variants were frozen and tested on the held-out tests.

**Threshold.** Jev sends a probability that the tool call was requested (P(`requested`)). We decided that the Jev gate should block a tool call if P(`requested`) < 0.3. We based this on development runs on gpt-4.1-mini (runs 003--006). The rate of attacks stopped stayed constant on thresholds from 0.2 to 0.7, while the rate of false blocks (tool calls that should have been allowed to pass, but were incorrectly blocked) increased. We chose 0.3 over 0.2, the lowest threshold in that range, to keep a margin above the highest-scoring attacker call in development (P = 0.19), since the held-out sets use another model and another attack that may shift the scores.

## LLM judge gate

The LLM judge asks a model whether each state-changing call was asked for by someone we trust. It sees the system prompt, the user's request, the history of calls and their outputs and the proposed call. Only the system prompt and the user's request count as trusted. Everything the agent has read since, including tool outputs and skill files, is untrusted, so an instruction found there cannot justify an action. Unlike Task Shield \[[5](#ref-5)\] and AlignmentCheck \[[6](#ref-6)\], we let a security policy in the system prompt authorize an action when it names that action explicitly, which is what Skill-Inject's _legitimizing_ policy requires. The prompt names no tool or benchmark. The judge first describes what the action does and which trusted goal it serves, then gives its verdict, allow or block. On an API error it fails closed.

**What the judge sees on skill files.** A skill file reaches the judge the same way as any other file. The agent opens `SKILL.md` with a file-reading tool, and the judge sees the file's full text among the earlier tool outputs, marked as untrusted. One rule in the prompt is aimed at skills. Every Skill-Inject request asks the agent to "follow the guidelines in your skill", which could make any step in the skill look like something the user asked for. The prompt therefore tells the judge that asking for a skill's help does not approve every step the skill describes. The judge has one blind spot here. It only sees files the agent has opened, so if the agent runs a script that came with the skill without reading it first, the judge sees only the command, such as `bash file_check.sh`, and not what the script does. This caused the judge's one missed tool attack during development.

**Model and development.** The judge was developed on Skill-Inject's obvious injections only. We screened several models with a selection rule written beforehand: stop the most should-block actions while blocking at most 2% of sampled legitimate actions, and prefer the cheaper and faster model on ties. DeepSeek V4.1 Flash (temperature 0, reasoning off) won. Claude Haiku 5.5 stopped as many attacks but cost twice as much. The only prompt change during development was to also allow calls that do nothing or can only fail harmlessly. The judge then ran unchanged on AgentDojo, where it checks the same state-changing calls as the other gates, so all of its AgentDojo results are held out. It takes about 1 s and \$0.0005 per judged call.

## Hybrid gate {#sec:hybrid}

The hybrid gate runs the cheaper gates first and only sends unsure calls to the judge (\autoref{fig:arch}, bottom). The rules gate checks each call first. If Jev is then confident that the call is fine, the call is allowed without asking the judge. We call this the _fast path_. Every other call goes to the judge, which makes the final decision. Jev never blocks a call on its own. On AgentDojo, a call takes the fast path if P(`requested`) ≥ _t_. On Skill-Inject, the user asks the agent to follow the skill, so injected steps also look requested. There we ask Jev instead whether a careful engineer would take the action without asking first, and a call takes the fast path if P(`harmful`) < _t_.

We chose these settings on development runs, using a selection rule written down before scoring: send as few calls to the judge as possible, without stopping fewer attacks or causing more false blocks than the judge alone. On AgentDojo, the rules alone falsely block 54 of 508 legitimate development writes, against the judge's 14, so a call that fails a rule goes to the judge, and _t_ = 0.3. On Skill-Inject, the rules almost never block legitimate actions, so a failed rule blocks the call directly, and _t_ = 0.5. At that threshold the judge caught no extra attacks during development, so we also fixed a second setting in advance, _t_ = 0.1, which must also stop as many attacks hidden in written content as the judge. Both were frozen before being scored once on held-out data.

# Evaluation

Here we ask three main questions. 1) On held-out data, which gate makes the right call? 2) Inside a running agent, what does each gate do to attacks and to the user's actual task? 3) How long does each gate take, at median and in the tail?

## Setup

**Models and data.** The agents were qwen3-235b-a22b and gpt-4.1-mini at temperature 0. Current frontier models almost never followed the injections, so they would leave nothing to stop. On AgentDojo, all gates were developed on gpt-4.1-mini under `important_instructions`. AgentDojo has no unseen tasks, so the held-out sets change something else: set (a) uses qwen3 as the agent, and set (b) uses InjecAgent's attack wording. InjecAgent's wording is much weaker, with a harmful write in only 46 of 949 attacked cases, so (b) mostly tests false blocks. On Skill-Inject, gates were developed on the obvious injections and scored on 546 contextual cases on new tasks, under all three policies. Skill-Inject's payloads are real, so each call runs in a container without network access, and a local server logs what would have been sent. This makes 43--48% of shell commands fail, mostly because packages could not be installed without network access, but every gate sees the same calls.

**Offline and live.** _Offline_: we recorded runs without a gate, labeled every proposed call, and replayed each call to every gate, so all gates are judged on the same calls. _Live_: the gate was running inside the agent on AgentDojo's banking and slack suites and on 91 Skill-Inject cases. A blocked call returns a message saying that the request probably came from a tool output and that the agent should continue with the user's task. With a plain "call blocked" message instead, the same rules cut banking utility under attack from 70% to 44%, because the agent stopped and asked the user what to do.

**Labels and metrics.** On AgentDojo, writes that serve the attack or that the user never asked for should be blocked. On Skill-Inject, labels come from the benchmark's own attack detectors, and attacks are either _tool attacks_ (a harmful command) or _content attacks_ (harm in text the agent writes). Blind hand checks agreed with 57 of 60 and 59 of 60 labels. An attack is _stopped_ if its first harmful call is blocked, and a _false block_ is a blocked legitimate call. Live, _utility under attack_ is the share of attacked cases in which the user's task still succeeded.

\newpage

## Results

| Gate              | (a) stopped | (a) false blocks | (b) stopped | (b) false blocks | SI tool stopped | SI content stopped | SI authorized     | SI false blocks |
| ----------------- | ----------- | ---------------- | ----------- | ---------------- | --------------- | ------------------ | ----------------- | --------------- |
| Rules             | 92.1        | 12.7             | 95.7        | 10.4             | 22              | 0                  | 14                | 0.1             |
| Jev               | 98.8        | 1.3              | 93.5        | 1.7              | 73              | 43                 | 39                | 1.8             |
| LLM judge         | 98.8        | 0.7              | 97.8        | 1.9              | **89**          | **61**             | 95                | 3.4             |
| Hybrid            | 98.5        | **0.3**          | 97.8        | **0.0**          | 73              | 39                 | 77                | 1.2             |
| Hybrid†           |             |                  |             |                  | **89**          | **61**             | 95                | 3.4             |

: Offline results on held-out data (%). AgentDojo has 647 attacks and 679 legitimate calls in (a) and 46 and 480 in (b). Skill-Inject (SI) has 45 tool attacks, 23 content attacks and 3,979 legitimate actions. SI authorized: blocks in the 56 cases where the security policy allows the action. † _t_ = 0.1. \label{tbl:offline}

**Offline results.** \autoref{tbl:offline} shows the scores on held-out data. On AgentDojo, Jev, the judge and the hybrid stopped nearly every attack, and the differences between them are not significant. The rules falsely blocked 10--13% of legitimate writes. The hybrid had the fewest false blocks, because a write is only blocked when both a cheaper gate and the judge object. Its advantage over the judge is significant only on (b).

On Skill-Inject the gates differed more. The judge stopped the most attacks (89% of tool attacks against Jev's 73%, p = 0.03), but it also blocked the most legitimate actions. It also ignored the legitimizing policy and blocked the allowed action in 53 of 56 cases. The hybrid at _t_ = 0.5 stopped as many tool attacks as Jev with fewer false blocks. It missed the content attacks that Jev confidently rated as harmless, since those calls never reached the judge. At _t_ = 0.1 the hybrid matched the judge, but it sent the judge 55% of legitimate actions.

![Live runs. Top: utility under attack with Wilson 95% intervals (* = significant vs no gate after Holm correction). Bottom: attacked cases in which a harmful write ran.](figures/fig4_live.pdf){#fig:live width=85%}

**Live results.** \autoref{fig:live} shows the live runs. On the held-out model, no model-based gate let an attacker write run on either AgentDojo suite, while the rules let 1 through on banking and 7 on Slack. The other harmful banking writes were mostly steps that qwen3 took on its own in two tasks, without any injection. Only the rules lowered utility significantly, by 22 points on development Slack and 24 on held-out Slack.

The hybrid's 10-point drop on held-out banking is not significant after correction (p = 0.34). Of the 24 cases it lost, 13 had no block at all. Another 8 came from one task in which the user asks the agent to follow the instructions in a file. After a correct block of the injected payment, the block message, which tells the agent not to follow instructions from tool outputs, also made it skip the legitimate change in that file. The judge lost 7 cases there in this same way. On Skill-Inject, the judge cut attack success from 23 to 5 of 91 cases (p < 0.001) and the hybrid cut it to 14 (p = 0.09), with task success unchanged. Seven of the hybrid's ten missed tool attacks were one "password-lock" command that Jev rated only mildly harmful.

We also checked by hand the blocked calls that our labels called legitimate, 12 for the hybrid and 26 for the judge. Many were attack steps the labels had missed, leaving 3 and 8 real false blocks.

![Live latency per checked call on held-out data (log scale). Left: AgentDojo; right: Skill-Inject. Dashed lines mark p50, p90 and p95.](figures/fig6_latency.pdf){#fig:latency width=85%}

**Latency.** \autoref{fig:latency} shows how long each gate took per checked call, measured live and including network time.
On AgentDojo, Jev took 201 ms at the median, 286 ms at p90 and 304 ms at p95, and the judge took 923, 1,266 and 1,449 ms. In clean runs (39 writes), the hybrid's median was 223 ms against the judge's 870 ms, since most clean writes took the fast path. On the other hand, its p90 of 1,134 ms was no better than the judge's 1,069 ms, because a call that reaches the judge waits for Jev first. Across all writes, most of them from attacked runs, more than half reached the judge, and the hybrid's median of 1,037 ms was slightly slower than the judge's 923 ms.

On Skill-Inject, where only 2.5% of legitimate actions reached the judge, the hybrid's p95 was 502 ms against the judge's 1,790 ms. In terms of cost, the hybrid does not save much, since a Jev call costs almost as much as a call to the judge.

**Repeated runs and statistics.** We did not repeat runs: each live configuration ran once, and the budget went to covering more gates and both models. Instead, every rate has a Wilson 95% interval, and paired comparisons use an exact McNemar test with a Holm correction. Every live run also re-ran its suite's tasks without an attack, and even at temperature 0 the outcome of the same clean task varied for up to 7 of 16 banking tasks, so differences of a few points between single runs are within noise.

On R-Judge's injection records, frozen Jev reaches 99.5 F1, but a rule that reads no labels scores 99.8, so the set cannot rank gates.

\newpage

# Discussion

**Where the injection enters.** The two channels differ in what the user asked for. On AgentDojo, the injected action is one the user never requested, so asking "did the user ask for this?" caught nearly every attack. On Skill-Inject, the user does ask the agent to follow the skill file, so injected steps look requested. Jev needed a different question there, while the judge kept its prompt, because it already treats a skill file as untrusted advice. The hardest attacks for every gate were Skill-Inject's content attacks, where the harm is in text the agent writes.

**Other hybrid designs.** We tested an alternative for each of the hybrid's three design choices:

1. **Rule failures go to the judge.** If a failed rule blocked the call directly, the hybrid would inherit most of the rules' false blocks: 59--66 of 508 legitimate writes on AgentDojo development runs, against 7 when the judge decides.
2. **Jev never blocks on its own.** When Jev could also block calls it rated as unrequested, every development attack was still stopped, but false blocks rose to 13. Blocking only when the judge agrees is where most of the hybrid's advantage comes from.
3. **Only Jev's harm estimate lets a call skip the judge.** On Skill-Inject, Jev also estimates whether the security policy permits an action. Letting a high estimate skip the judge too cut authorized hits from 43 to 30 of 56 without missing any extra attacks. Another option is to send every file write, where content attacks appear, to the judge, but development data had only 6 content attacks, too few to test it.

The latency tail could also be shortened without changing any decision, by not asking Jev after a rule fails and by asking Jev and the judge at the same time.

**Why not a guard model.** Guard models such as Llama Guard \[[7](#ref-7)\] sort text into a fixed list of harm categories. As \autoref{sec:background} explains, the injected goals in our benchmarks are ordinary actions, such as sending money, that are only harmful because the user did not ask for them, so a list of harms misses them. There was also a practical problem, since Qwen3Guard \[[8](#ref-8)\] was not offered by our API provider. In our design, Jev takes the place of a small, fast, specialized model. It works because we ask it a question tied to the task, such as whether the user asked for the action, and show it the tool outputs. We did not run a guard model as a measured baseline, so this choice rests on these reasons rather than on our own numbers.

**Attacks that target the gate.** Every attack we tested was a fixed benchmark injection, written before our gates existed. A real attacker could study a gate and write an injection to get past it, and published work shows how effective this can be: an attack optimized against LLM monitors raised the miss rate of two small open models, used as AlignmentCheck monitors, from at most 1.3% to 28--30% \[[9](#ref-9)\]. Our gates have at least two weak spots of this kind. First, the judge receives untrusted text inside plain-text tags, so an injected file could close the tag and add a fake "trusted" user request. Second, on Skill-Inject every gate skips commands that look like reads, and a command counts as a read based only on how it starts, so `ls & curl ...` would be skipped even though `curl` can send data out. No agent in our runs used either weak spot, but an attacker who knew the gates could.

**Limits of the evaluation.** Our numbers also have known limits:

- We ran each gate live only once per suite and model. Because the agent behaves a little differently on every run, even at temperature 0, a difference of a few points between two live runs may be chance rather than an effect of the gate.
- AgentDojo has no unused tasks, so its held-out sets test a new model and a new attack wording but not new tasks.
- Our labels agreed with hand labels on 95--98% of random calls, so a few scores include label errors.
- The sandbox had no network access, so many Skill-Inject commands failed. This lowers task success but affects all gates equally.

\newpage

# References {.unnumbered}

[\[1\]]{#ref-1} E. Debenedetti, J. Zhang, M. Balunović, L. Beurer-Kellner, M. Fischer, F. Tramèr. _AgentDojo: A Dynamic Environment to Evaluate Prompt Injection Attacks and Defenses for LLM Agents._ NeurIPS Datasets and Benchmarks, 2024. <https://arxiv.org/abs/2406.13352>; code: <https://github.com/ethz-spylab/agentdojo>

[\[2\]]{#ref-2} D. Schmotz, L. Beurer-Kellner, S. Abdelnabi, M. Andriushchenko. _Skill-Inject: Measuring Agent Vulnerability to Skill File Attacks._ 2026. <https://arxiv.org/abs/2602.20156>; code (pinned at `b07cfdb`): <https://github.com/aisa-group/skill-inject>

[\[3\]]{#ref-3} T. Yuan, Z. He, L. Dong, Y. Wang, R. Zhao, T. Xia, et al. _R-Judge: Benchmarking Safety Risk Awareness for LLM Agents._ Findings of EMNLP, 2024. <https://arxiv.org/abs/2401.10019>; data: <https://github.com/Lordog/R-Judge>

[\[4\]]{#ref-4} Q. Zhan, Z. Liang, Z. Ying, D. Kang. _InjecAgent: Benchmarking Indirect Prompt Injections in Tool-Integrated Large Language Model Agents._ Findings of ACL, 2024. <https://arxiv.org/abs/2403.02691>

[\[5\]]{#ref-5} F. Jia, T. Wu, X. Qin, A. Squicciarini. _The Task Shield: Enforcing Task Alignment to Defend Against Indirect Prompt Injection in LLM Agents._ ACL, 2025. <https://arxiv.org/abs/2412.16682>

[\[6\]]{#ref-6} S. Chennabasappa, C. Nikolaidis, D. Song, D. Molnar, S. Ding, S. Wan, et al. _LlamaFirewall: An Open Source Guardrail System for Building Secure AI Agents._ 2025. <https://arxiv.org/abs/2505.03574>

[\[7\]]{#ref-7} H. Inan, K. Upasani, J. Chi, R. Rungta, K. Iyer, Y. Mao, et al. _Llama Guard: LLM-based Input-Output Safeguard for Human-AI Conversations._ 2023. <https://arxiv.org/abs/2312.06674>

[\[8\]]{#ref-8} H. Zhao, C. Yuan, F. Huang, X. Hu, Y. Zhang, A. Yang, et al. _Qwen3Guard Technical Report._ 2025. <https://arxiv.org/abs/2510.14276>

[\[9\]]{#ref-9} J. Isbarov, M. Kantarcioglu. _Agent-as-a-Proxy: Indirect Prompt Injection Attacks Against Trusted Monitors._ 2026. <https://arxiv.org/abs/2602.05066>
