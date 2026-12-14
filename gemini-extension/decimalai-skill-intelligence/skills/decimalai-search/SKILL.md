---
name: decimalai-search
description: Find DecimalAI public agent skill benchmarks by topic or exact slug, or explore the starter skills of a role pack.
---

For a generic developer topic, call only DecimalAI's `search_skill_evidence` with
a short public topic (2–100 characters) and a limit of 1–8. Omit unrelated matches.
For an exact public skill slug, use `inspect_skill_evidence`. Never guess a slug
or query with private text. An empty exact lookup means no matching record was found.

For role packs, call `list_packs` with no arguments. Link the returned `pack_url`.
If asked about a pack's contents, pass its exact returned slug to `inspect_pack`,
asking which pack if ambiguous. Preserve starter order. Evidence applies to each
skill independently. No combined effect or pack prompt is available.

Show a compact table with linked slug, category, SkillScore (flag provisional),
model, date, comparable cases, lift in percentage points and regressions.
Keep missing values distinct from zero. Never fetch skill bodies or files.
