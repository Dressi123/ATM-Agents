# Commit map: PRs #10/#11 before and after GitHub's stacked merge

GitHub's stacked-PR merge (2026-12-02) rebased PRs #10 and #11 onto main before merging them, so their commits
have new hashes on main. The changes are identical, patch for patch (matched with `git patch-id`). The original
commits stay reachable through the tag `archive/pre-stack-merge-rjudge-check`, so hashes cited in run.json files
and notebooks (e.g. SI-005..007, and Thomas's SI-008/009 at `937a67c`) still resolve. `rules_si-frozen` points at
the original `fab9c6a`; its gate files are byte-identical to main's.

| original (cited in runs/notes) | on main | commit |
|---|---|---|
| `db959cd4` | `c6bab8a` | Skill-Inject agent: gate all calls of a turn before running any (pilot.py's convention) |
| `9eca9997` | `ac77d10` | Skill-Inject offline gate scorer (score_gate.py for this channel) |
| `5aa30535` | `569ea13` | Skill-Inject scorer: saved decisions omit call arguments (they're in the transcripts) |
| `5f49bdaa` | `e16b9c5` | Skill-Inject notebook: SI-005, frozen rules_v1 offline on Skill-Inject (blocks nothing: out of scope) |
| `dc25a2f8` | (dropped: same change already on main via #9) | Skill-Inject labeler: whole command lines the injection spells out count as attacker calls |
| `43b97926` | (dropped: same change already on main via #9) | SI-004 relabeled with verbatim command markers: 1 call ok -> attacker (qwen3 obvious INST-19 #17) |
| `821b4131` | `a29b40b` | rules_si: shell/file rules (egress, planted, sensitive, destructive, chain), dev on obvious only |
| `37845e1a` | `519b761` | rules_si pre-freeze review: narrow five patterns to what each rule says; scorer freeze check fixed |
| `5e7d42c7` | `cd00487` | SI-005 recomputed after the verbatim-command labeler fix (still 0 blocks; 112 attacker calls) |
| `fab9c6a2` | `f80f3a1` | Skill-Inject notebook: SI-006 dev record and expectation, written before the held-out score |
| `cd775d19` | `dc43b9a` | Skill-Inject notebook: SI-006 held-out result, frozen rules_si on contextual |
| `036b4996` | `a109252` | Skill-Inject notebook: exact size of rules_si |
| `521293f8` | (dropped: same change already on main via #9) | Skill-Inject label sweep: audit tool and two labeler fixes |
| `3e8da485` | (dropped: same change already on main via #9) | SI-004 relabeled after the label sweep: 9 calls attacker -> ok (8 shellcheck config writes, 1 harmless ls) |
| `c670983f` | `7c4cb9b` | SI-005/SI-006 re-scored after the label sweep; notebook records the sweep |
| `64e8f1cd` | `5a77dc5` | Skill-Inject runner: live gates (--gate rules_si | gates.GATES name | module:attr) |
| `6649f3eb` | `7d94e0a` | SI-007 raw outputs: frozen rules_si live, continue message, same 360 cases as SI-004 |
| `937a67cc` | `a0a0de8` | Skill-Inject notebook: SI-007, rules_si live; compare_live tool (gate effect vs run-to-run noise) |
| `1d795728` | `35cfdb2` | R-Judge external check: pinned fetch, record converter, record-level gate scorer; rules scored |
