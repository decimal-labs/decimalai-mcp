---
name: decimalai-compare
description: Compare published DecimalAI agent skill measurements for a topic or selected public slugs without running benchmarks.
---

Use one DecimalAI `search_skill_evidence` call for a generic public topic or
`inspect_skill_evidence` once per explicitly selected public slug. Ask the user
to narrow requests over eight skills. Never send private context. Exclude unrelated
results. If fewer than two candidates have evidence, explain what is missing.

Put up to eight linked skills side by side with provisional status, SkillScore
out of 100, benchmark model and date, comparable cases, lift in percentage points,
with-skill pass rate, regressions and token delta when reported. Mark missing
metrics unavailable. Identify differences in task, model and test set that limit
comparison. Avoid declaring a winner across incompatible tests.
