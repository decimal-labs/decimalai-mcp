---
name: decimalai-evaluation-plan
description: Design a paired with-skill versus no-skill evaluation plan for a benign agent task. Planning only, no tools or execution.
---

After activation use no tools, including MCP, file reads, shell or search. Work in
chat only. Ask for a non-confidential purpose, model and acceptance goals if needed.
Decline harmful or unauthorized tasks. Never include private material.

Design 8–12 representative synthetic cases covering routine and edge conditions.
Specify objective checks or a blinded rubric. Pair baseline and treatment with
identical model, fixtures, budget, tools and evaluator. Vary only the skill,
alternate run order and separate infrastructure errors from graded failures.

Define lift in percentage points as 100 × (treatment passes − baseline passes)
divided by comparably graded pairs. With no such pairs, lift is unavailable.
Count baseline passes that became failures as regressions. Compare tokens and
latency only on matched pairs. Propose decision criteria. Leave measurement cells
blank in a results table labeled “Not yet measured”. Never claim a run or supply
an execution harness.
