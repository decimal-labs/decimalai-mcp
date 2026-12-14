---
name: decimalai-recommend
description: Shortlist up to three agent skills for a target model using public DecimalAI benchmark evidence.
---

Ask for the generic task and target model if missing. Call DecimalAI's
`search_skill_evidence` once with only the generic topic. Keep the target model
and all private context out of the query. Filter for relevance. Prefer exact model
matches, positive lift on known comparable cases and fewer regressions. Use
SkillScore as a secondary signal. State clearly if the requested model is absent.

Give at most three linked candidates with a reason, observed model, date, cases,
lift in percentage points and regressions. Distinguish missing measurements from
zero. Zero lift with lower token use supports an efficiency claim only. When the
evidence is too weak, explain why no selection is justified yet.
