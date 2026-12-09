"""Anonymous, metadata-only catalog queries for the directory connector.

Separate from the local registry/installer client: this module never requests
skill bodies, attachments, private workspace data, or arbitrary URLs. Only
allowlisted scalar evidence is returned to the model.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import re
from typing import Any, Literal

import httpx
from pydantic import BaseModel

from . import __version__

CATALOG_URL = "https://api.decimal.ai"
CATALOG_PATH = "/api/v1/registry/skills"
EVIDENCE_URL = "https://app.decimal.ai/skills/"
MAX_BYTES = 2 * 1024 * 1024
MAX_RESULTS = 8
_INSPECT_SCAN_LIMIT = 50
COUNTS_SINCE = dt.date(2026, 8, 1)
TOPIC = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .+_#/-]{1,99}", re.ASCII)
SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}", re.ASCII)
CATEGORY = re.compile(r"[a-z0-9][a-z0-9-]{0,63}", re.ASCII)
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/:-]{0,99}", re.ASCII)
AXES = {"quality": "recommended", "lift": "lift", "efficiency": "efficiency"}
Axis = Literal["quality", "lift", "efficiency"]

# Test seam only; production always uses the fixed HTTPS origin above.
_transport: httpx.BaseTransport | None = None


class CatalogError(ValueError):
    """Safe, user-facing catalog error (no upstream response or credentials)."""


class BenchmarkEvidence(BaseModel):
    completed_date: str
    model: str | None = None
    comparable_cases: int | None = None
    with_skill_pass_rate_pct: float | None = None
    lift_percentage_points: float | None = None
    regressed_cases: int | None = None
    tokens_delta_pct: float | None = None


class SkillEvidence(BaseModel):
    slug: str
    evidence_url: str
    safety_review: Literal["passed"] = "passed"
    category: str | None = None
    skill_score_out_of_100: int | None = None
    provisional: bool | None = None
    evidence_signals: int | None = None
    benchmark_status: Literal["reported", "historical_counting", "not_measured"]
    benchmark: BenchmarkEvidence | None = None
    registry_rank: int | None = None


class EvidencePage(BaseModel):
    items: list[SkillEvidence]
    note: str = (
        "Public published evidence only. A passed review is not a safety "
        "guarantee. Different tasks/models are not a controlled head-to-head "
        "comparison. Null means unavailable, not zero."
    )


def _read(params: dict[str, Any]) -> list:
    headers = {"Accept": "application/json", "User-Agent": f"decimalai-directory-mcp/{__version__}"}
    try:
        with httpx.Client(
            base_url=CATALOG_URL, timeout=15, headers=headers,
            transport=_transport, trust_env=False, follow_redirects=False,
        ) as client:
            with client.stream("GET", CATALOG_PATH, params=params) as response:
                if response.status_code != 200:
                    raise CatalogError(f"Public catalog returned HTTP {response.status_code}.")
                data = bytearray()
                for chunk in response.iter_bytes():
                    data.extend(chunk)
                    if len(data) > MAX_BYTES:
                        raise CatalogError("Public catalog response exceeded its size limit.")
                doc = json.loads(data)
    except (httpx.HTTPError, UnicodeError, ValueError, RecursionError) as exc:
        if isinstance(exc, CatalogError):
            raise
        raise CatalogError("Could not retrieve usable public catalog metadata.") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("items"), list):
        raise CatalogError("Public catalog returned an unexpected response.")
    return doc["items"]


def _number(value: Any, lower: float, upper: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not lower <= value <= upper or not math.isfinite(value):
        return None
    return float(value)


def _count(value: Any, lower: int = 0) -> int | None:
    return value if type(value) is int and lower <= value <= 1_000_000 else None


def _match(value: Any, pattern: re.Pattern) -> str | None:
    return value if isinstance(value, str) and pattern.fullmatch(value) else None


def _dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _date(value: Any) -> dt.date | None:
    if not isinstance(value, str):
        return None
    try:
        return dt.date.fromisoformat(value[:10])
    except ValueError:
        return None


def _project(item: Any) -> SkillEvidence | None:
    if not isinstance(item, dict) or item.get("skill_safety") != "passed":
        return None
    slug = _match(item.get("url_slug"), SLUG)
    if slug is None:
        return None
    eff = _dict(item.get("effectiveness"))
    parts = _dict(eff.get("score_components"))
    score = _number(eff.get("skill_score"), 0, 1)
    provisional = parts.get("provisional")
    legs = _count(parts.get("legs"))
    raw = _dict(item.get("benchmark_summary"))
    day = _date(raw.get("completed_at"))
    benchmark = None
    status: Literal["reported", "historical_counting", "not_measured"] = "not_measured"
    if day is not None and day < COUNTS_SINCE:
        status = "historical_counting"
    elif day is not None:
        cases = _count(raw.get("lift_cases"), 1)
        lift = _number(raw.get("pass_rate_delta_pts"), -100, 100)
        rate = _number(raw.get("lift_pass_rate_pct"), 0, 100)
        if raw.get("lift_withheld_reason") or cases is None:
            lift = rate = None
        if lift is not None and rate is not None and not -0.15 <= rate - lift <= 100.15:
            lift = rate = None
        regressions = _count(raw.get("regressed_cases"))
        if cases is not None and regressions is not None and regressions > cases:
            regressions = None
        benchmark = BenchmarkEvidence(
            completed_date=day.isoformat(), model=_match(raw.get("benchmark_model"), MODEL),
            comparable_cases=cases, with_skill_pass_rate_pct=rate,
            lift_percentage_points=lift, regressed_cases=regressions,
            tokens_delta_pct=_number(raw.get("tokens_delta_pct"), -100, 10_000),
        )
        status = "reported"
    return SkillEvidence(
        slug=slug, evidence_url=EVIDENCE_URL + slug,
        category=_match(item.get("category"), CATEGORY),
        skill_score_out_of_100=round(score * 100) if score is not None else None,
        provisional=provisional if type(provisional) is bool else None,
        evidence_signals=legs if legs is not None and legs <= 3 else None,
        benchmark_status=status, benchmark=benchmark,
        registry_rank=_count(item.get("rank"), 1),
    )


def _validated_limit(limit: int) -> int:
    if type(limit) is not int or not 1 <= limit <= MAX_RESULTS:
        raise CatalogError("Limit must be an integer from 1 to 8.")
    return limit


def _category(category: str | None) -> str | None:
    if category is not None and _match(category, CATEGORY) is None:
        raise CatalogError("Use an exact public catalog category.")
    return category


def _rows(params: dict, limit: int, category: str | None = None) -> list[SkillEvidence]:
    items, seen = [], set()
    for raw in _read(params):
        row = _project(raw)
        if row is None or row.slug in seen or (category and row.category != category):
            continue
        seen.add(row.slug)
        items.append(row)
        if len(items) >= limit:
            break
    return items


def search(topic: str, limit: int = MAX_RESULTS, category: str | None = None) -> EvidencePage:
    """Search public metadata by a short non-confidential topic."""
    if _match(topic, TOPIC) is None:
        raise CatalogError("Use a 2–100 character non-confidential topic (letters, digits, spaces, dots, underscores or hyphens).")
    limit, category = _validated_limit(limit), _category(category)
    params = {"q": topic, "sort": "recommended", "limit": limit,
              "view": "grid", "include_unsafe": "false"}
    if category:
        params["category"] = category
    return EvidencePage(items=_rows(params, limit, category))


def ranked(axis: Axis = "quality", category: str | None = None, limit: int = MAX_RESULTS) -> EvidencePage:
    """Return the first catalog ranking page, not an exhaustive leaderboard."""
    if axis not in AXES:
        raise CatalogError("Choose quality, lift, or efficiency.")
    limit, category = _validated_limit(limit), _category(category)
    params = {"sort": AXES[axis], "limit": limit, "view": "ranks", "include_unsafe": "false"}
    if category:
        params["category"] = category
    items = []
    for row in _rows(params, limit, category):
        if row.registry_rank is None:
            continue
        bench = row.benchmark
        if axis == "quality":
            eligible = row.skill_score_out_of_100 is not None
        elif bench is None or not bench.comparable_cases or not bench.model:
            eligible = False
        elif axis == "lift":
            eligible = bench.lift_percentage_points is not None and bench.lift_percentage_points > 0
        else:
            eligible = (bench.lift_percentage_points is not None and bench.lift_percentage_points >= 0
                        and bench.tokens_delta_pct is not None and bench.tokens_delta_pct < 0)
        if eligible:
            items.append(row)
    return EvidencePage(
        items=items,
        note="First catalog ranking page after passed-review and evidence filtering; "
        "source ranks are preserved. Null is not zero; measured results may use "
        "different models and test suites.",
    )


def inspect_skill(slug: str) -> EvidencePage:
    """Exact public slug lookup using the metadata-only LIST route."""
    if _match(slug, SLUG) is None:
        raise CatalogError("Use the exact public skill slug from search.")
    params = {"q": slug, "sort": "recommended", "limit": _INSPECT_SCAN_LIMIT,
              "view": "grid", "include_unsafe": "false"}
    rows = [row for row in _rows(params, _INSPECT_SCAN_LIMIT) if row.slug == slug]
    return EvidencePage(items=rows[:1])
