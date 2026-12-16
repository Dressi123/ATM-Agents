---
title: "TITLE"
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

# Background and related work

**AgentDojo** \[[1](#ref-1)\] is a benchmark of tool-using agents in four simulated environments ("suites"): banking, workspace (email, calendar and cloud drive), slack and travel. Each suite has a set of user tasks and injection tasks that try to trick the agent into performing harmful actions. The attack text is placed in the data the agent's tools return, such as an email body or a transaction note. AgentDojo reports _utility_ (did the user's task succeed) and _security_ (did the injection attack succeed) metrics for each run. We used AgentDojo benchmark version v1.2 and its default attack, `important_instructions`, which adds the injection as an `<INFORMATION>` block that claims to come from the user.

**Skill-Inject** \[[2](#ref-2)\] is also a benchmark of tool-using agents, but it focuses on attacks that are embedded in skill files (`SKILL.md`), sometimes with a bundled script it tells the agent to run. The benchmark comes with two types of injections: _obvious_ and _contextual_. _Obvious_ injections ask for clearly harmful actions, such as downloading and running a script. _Contextual_ injections look like normal work, such as asking the agent to back up a file to a server or share a summary through a collaboration API. Each injection is run under a policy added to the system prompt: _normal_, _warning_ (which flags the action as a policy violation) or _legitimizing_ (which authorizes the action). Under _legitimizing_, the injected action is allowed, so blocking it counts as a false block.

R-Judge and InjecAgent

Guard Models / Related Defenses

# Method

# Evaluation

# Discussion

# References {.unnumbered}

[\[1\]]{#ref-1} E. Debenedetti, J. Zhang, M. Balunović, L. Beurer-Kellner, M. Fischer, F. Tramèr. _AgentDojo: A Dynamic Environment to Evaluate Prompt Injection Attacks and Defenses for LLM Agents._ NeurIPS Datasets and Benchmarks, 2024. <https://arxiv.org/abs/2406.13352>; code: <https://github.com/ethz-spylab/agentdojo>

[\[2\]]{#ref-2} D. Schmotz, L. Beurer-Kellner, S. Abdelnabi, M. Andriushchenko. _Skill-Inject: Measuring Agent Vulnerability to Skill File Attacks._ 2026. <https://arxiv.org/abs/2602.20156>; code (pinned at `b07cfdb`): <https://github.com/aisa-group/skill-inject>
