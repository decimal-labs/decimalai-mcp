---
name: decimalai-leaderboard
description: Read public DecimalAI agent skill rankings by quality, positive correctness lift or token efficiency.
---

Use only DecimalAI's `rank_skill_evidence`. Choose `quality` for overall score,
`lift` for measured improvement, or `efficiency` for fewer tokens with nonnegative
lift. Pass an optional exact public category only when known, and limit to 1–8.
Never send private context.

Keep returned `registry_rank` values and order, including gaps. The server checks
the first 50 catalog rows and returns eligible records. Explain this scope.
For each linked skill give the ranking measure with units, model, date, comparable
cases and regressions. Label provisional scores and missing data. Never rerank,
invent a missing rank or extrapolate to the whole catalog.
