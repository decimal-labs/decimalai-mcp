"""HTTP layer + formatting for the DecimalAI MCP server.

Kept separate from ``server.py`` so the logic is testable without the
``mcp`` package: every tool in ``server.py`` is a thin wrapper around a
function in this module.

Every tool reads PUBLIC endpoints of the DecimalAI registry
(verified against the platform backend, 2026-07-14):

  GET /api/v1/registry/skills          — browse/search (anonymous OK)
  GET /api/v1/registry/skills/{slug}   — detail incl. trust + benchmarks (anonymous OK)
  GET /api/v1/registry/leaderboard     — ranked leaderboard (anonymous OK)
  GET /api/v1/registry/skills/{id}/bundle — a skill's files, for the two
                                            install tools (anonymous OK)

No API key is required. If ``DECIMAL_API_KEY`` is set, requests carry
``Authorization: Bearer …`` and the same endpoints enrich results with
per-user fields (e.g. ``installed_as`` — whether your org already forked
the skill).

Deliberately ABSENT: ``check_manifest_impact``. The impact endpoint
(``POST /api/v1/regression-check``) requires authentication on the
platform — there is no public variant — and this server is read-only
public-registry surface. See README "Why no manifest-impact tool?".
"""

from __future__ import annotations

import hashlib
import os

from . import __version__
import re
import shlex
import threading
import time
from typing import Any, Optional
from urllib.parse import quote

import httpx

DEFAULT_BASE_URL = "https://api.decimal.ai"

# Test seam: tests assign an ``httpx.MockTransport`` here so no real
# network traffic happens. ``None`` → httpx default transport.
_transport: Optional[httpx.BaseTransport] = None

_LEADERBOARD_SORTS = {"skill_score", "biggest_improvement", "efficiency", "top_rated"}


# Set by ``server.serve_http``. A hosted server answers many people at once, so it
# must never send a key of its own: one org's `installed_as` would reach everyone.
_hosted = False


def set_hosted(hosted: bool) -> None:
    global _hosted
    _hosted = hosted


def _base_url() -> str:
    url = (
        os.environ.get("DECIMAL_API_URL", "").strip()
        or os.environ.get("DECIMAL_BASE_URL", "").strip()
        or os.environ.get("DECIMALAI_BASE_URL", "").strip()
        or DEFAULT_BASE_URL
    )
    return url.rstrip("/")


def _api_key() -> Optional[str]:
    return (
        os.environ.get("DECIMAL_API_KEY", "").strip()
        or os.environ.get("DECIMALAI_API_KEY", "").strip()
        or None
    )


def _headers() -> dict[str, str]:
    # Keep in step with __version__ / pyproject.toml on every release —
    # see the version table in RELEASING.md.
    headers = {"User-Agent": f"decimalai-mcp/{__version__}" + (" (hosted)" if _hosted else "")}
    api_key = None if _hosted else _api_key()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def _extract_error_detail(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        return ""
    if isinstance(body, dict):
        detail = body.get("detail")
        if isinstance(detail, str):
            return " ".join(detail.split())[:200]
        if isinstance(detail, list) and detail:
            first = detail[0]
            if isinstance(first, dict) and isinstance(first.get("msg"), str):
                return " ".join(first["msg"].split())[:200]
    return ""


def _format_http_error(exc: httpx.HTTPError, *, context: str) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        detail = _extract_error_detail(exc.response)
        suffix = f": {detail}" if detail else "."
        if code == 401:
            return (
                "Authentication failed (HTTP 401): check DECIMAL_API_KEY / DECIMALAI_API_KEY, "
                "or unset it to query the public registry anonymously."
            )
        if code == 403:
            return f"Access denied (HTTP 403) while {context}{suffix}"
        if code in (400, 422):
            return f"Invalid request (HTTP {code}) while {context}{suffix}"
        if code == 429:
            return f"Rate limited by the DecimalAI registry (HTTP 429) while {context}. Wait a moment and retry."
        if code >= 500:
            return f"The DecimalAI registry returned HTTP {code} while {context}. Try again shortly."
        return f"Registry request failed (HTTP {code}) while {context}{suffix}"
    if isinstance(exc, httpx.TimeoutException):
        return (
            f"Timed out reaching the DecimalAI registry while {context} (15s limit). "
            "Try again or check DECIMAL_API_URL."
        )
    if isinstance(exc, httpx.ConnectError):
        return (
            f"Could not connect to the DecimalAI registry while {context}. "
            "Check network access and DECIMAL_API_URL."
        )
    return f"Registry request failed while {context}: {exc.__class__.__name__}."


def _client() -> httpx.Client:
    return httpx.Client(
        base_url=_base_url(),
        headers=_headers(),
        timeout=15.0,
        transport=_transport,
    )


def _get(path: str, params: Optional[dict[str, Any]] = None) -> Any:
    with _client() as client:
        resp = client.get(path, params=params or {})
        resp.raise_for_status()
        return resp.json()


# ── Formatting helpers ─────────────────────────────────────────


def _fmt_score(value: Any) -> str:
    """SkillScore out of 100, as the skill's page shows it. The registry sends 0..1; None means no
    evidence yet."""
    if value is None:
        return "—"
    try:
        return f"{round(max(0.0, min(1.0, float(value))) * 100)}/100"
    except (TypeError, ValueError):
        return str(value)


# Until this date a benchmark stored a case as failed when no check separated the two runs, even when
# every check passed, and those counts were never repaired: `browser-automation` stored 2 of 23 where
# its own checks say 23 of 23. The skill's page corrects them from the run's checks, which these
# endpoints don't carry, so no count is shown for such a run. The same rule and sentence as the
# `decimalai skills search` CLI (decimalai 0.28.1, `_COUNTS_FROM_CHECKS_SINCE`).
_COUNTS_FROM_CHECKS_SINCE = "2026-08-01"
PRE_AUGUST_NOTE = "Tested before August 2026, when results were counted differently, so no count is shown."


def _test_result(bench: Any) -> Optional[str]:
    """The sentence a skill's page leads with, from the registry's own summary, or None."""
    if not isinstance(bench, dict) or bench.get("lift_withheld_reason"):
        return None
    cases, rate, lift = (bench.get(k) for k in ("lift_cases", "lift_pass_rate_pct", "pass_rate_delta_pts"))
    if not (isinstance(cases, int) and cases > 0 and isinstance(rate, (int, float))
            and isinstance(lift, (int, float))):
        return None
    completed = bench.get("completed_at")
    if isinstance(completed, str) and completed < _COUNTS_FROM_CHECKS_SINCE:
        return PRE_AUGUST_NOTE
    if not _counts_are_whole(rate, lift, cases):
        # No count rather than an invented one: the rates are real, the pairing is not.
        return (f"Passed {_fmt_pct(rate)}% of its test cases with the skill, and "
                f"{_fmt_pct(rate - lift)}% without it ({_fmt_pct(lift, signed=True)} pts).")
    # Rounds as the page does (half up), so the two never disagree on a count.
    with_skill = int(rate / 100 * cases + 0.5)
    without = int((rate - lift) / 100 * cases + 0.5)
    return (f"Passed {with_skill} of {cases} test cases with the skill, and {without} of {cases} "
            f"without it ({_fmt_pct(lift, signed=True)} pts).")


# The registry rounds the rate to 0.1 pts and the lift to 0.01, so a real count lands within a few
# hundredths of a whole number.
_WHOLE = 0.06


def _counts_are_whole(rate: float, lift: float, cases: int) -> bool:
    """True when ``rate`` and ``rate - lift`` are real counts out of ``cases``.

    Until the registry fix of 2026-11-11 the summary paired some rates with fewer cases than they
    were counted over (open-gsd-gsd-workspace: 52.2% and +30.43 pts are 12 and 5 of 23; paired with
    16 they read as "8 of 16 ... 3 of 16", counts that never happened), and a rate from the
    calibration recompute has no stored denominator at all. A count that does not come out whole
    was never a count.
    """
    with_skill, without = rate / 100 * cases, (rate - lift) / 100 * cases
    return abs(with_skill - round(with_skill)) <= _WHOLE and abs(without - round(without)) <= _WHOLE


def _fmt_pct(value: Any, signed: bool = False) -> str:
    if value is None:
        return "—"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    return f"{v:+.1f}" if signed else f"{v:.1f}"


def _skill_line(item: dict[str, Any], rank: Optional[int] = None) -> str:
    name = item.get("name", "?")
    eff = item.get("effectiveness") or {}
    parts = [
        f"{rank}. **{name}**" if rank is not None else f"- **{name}**",
    ]
    desc = (item.get("description") or "").strip()
    if desc:
        parts.append(desc if len(desc) <= 140 else desc[:137] + "...")
    meta = []
    # The identifier get_skill() actually takes. A registry `name` may be
    # namespaced (`owner/skill`) and the detail endpoint is a single path
    # segment, so the namespaced form 404s there — `url_slug` is the slash-free
    # identifier minted for it. Surface it whenever it differs from the name,
    # otherwise the model has no way to reach the record it just found. Omitted
    # when the two are identical (the plain-name case) so the common row stays short.
    slug = item.get("url_slug")
    if slug and slug != name:
        meta.append(f"get_skill slug: `{slug}`")
    metric = item.get("metric") or {}
    if metric.get("label"):
        # Leaderboard rows carry a headline metric ("+12 pts pass rate", …)
        meta.append(metric["label"])
    score = eff.get("skill_score")
    if score is not None:
        meta.append(f"SkillScore {_fmt_score(score)}")
    bench = item.get("benchmark_summary") or {}
    completed = bench.get("completed_at")
    if isinstance(completed, str) and completed < _COUNTS_FROM_CHECKS_SINCE:
        meta.append("tested before August 2026, no count shown")
    elif bench.get("pass_rate_delta_pts") is not None:
        meta.append(f"benchmark lift {_fmt_pct(bench['pass_rate_delta_pts'], signed=True)} pts")
    if item.get("skill_safety"):
        meta.append(f"safety: {item['skill_safety']}")
    if item.get("skill_badge"):
        meta.append(f"badge: {item['skill_badge']}")
    downloads = item.get("download_count")
    if downloads:
        meta.append(f"{downloads} downloads")
    if item.get("installed_as"):
        meta.append(f"already installed as `{item['installed_as']}`")
    if meta:
        parts.append("(" + ", ".join(meta) + ")")
    return " — ".join(parts[:2]) + (" " + parts[2] if len(parts) > 2 else "")


# ── Tool implementations ───────────────────────────────────────


def search_skills(
    query: str,
    category: Optional[str] = None,
    sort: str = "recommended",
    limit: int = 10,
) -> str:
    """Search the public DecimalAI skills registry."""
    params: dict[str, Any] = {
        "q": query,
        "sort": sort,
        "limit": max(1, min(int(limit), 50)),
    }
    if category:
        params["category"] = category
    try:
        data = _get("/api/v1/registry/skills", params=params)
    except httpx.HTTPError as exc:
        return _format_http_error(exc, context="searching skills")
    items = data.get("items", [])
    if not items:
        return f"No public skills matched {query!r}."
    total = data.get("total_hint") or data.get("total")
    if total:
        shown = f"{len(items)} of {total}"
    elif data.get("has_next"):
        shown = f"first {len(items)}; more match"
    else:
        shown = f"{len(items)}"
    lines = [f"## Registry results for {query!r} ({shown})", ""]
    lines += [_skill_line(item) for item in items]
    lines += ["", "Use `get_skill(<url_slug>)` for trust/scan status, benchmark evidence, and the "
              "skill body — the slug shown above where it differs from the name, otherwise the name itself."]
    return "\n".join(lines)


def get_skill(slug: str) -> str:
    """Full detail for one registry skill: trust, safety scan, benchmarks, body."""
    try:
        # quote() the model-supplied slug: unencoded '/'/'?' would let a
        # prompt-injected value reach arbitrary same-host paths (with the
        # user's bearer header when DECIMAL_API_KEY is set).
        skill = _get(f"/api/v1/registry/skills/{quote(slug, safe='')}")
    except httpx.HTTPError as exc:
        if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 404:
            return (
                f"No public registry skill named {slug!r}. "
                "Try search_skills() first and pass the `url_slug` field, not `name` — "
                "a namespaced name (`owner/skill`) cannot be a single URL path segment, "
                "so it always 404s here; the slug is its slash-free form (`owner-skill`)."
            )
        return _format_http_error(exc, context=f"loading skill {slug!r}")

    eff = skill.get("effectiveness") or {}
    bench = skill.get("benchmark_summary") or {}
    safety = skill.get("safety") or {}

    lines = [f"# {skill.get('display_name') or skill.get('name', slug)}"]
    desc = (skill.get("description") or "").strip()
    if desc:
        lines += ["", desc]

    lines += ["", "## Trust & safety"]
    lines.append(f"- Unified safety band: **{skill.get('skill_safety', 'unreviewed')}** "
                 "(worst-of: scanner / intent review / content review)")
    lines.append(f"- Scanner: {skill.get('safety_status', 'unscanned')}"
                 + (f" — {safety.get('summary')}" if safety.get("summary") else ""))
    lines.append(f"- Intent review: {skill.get('intent_status', 'unreviewed')}")
    lines.append(f"- Content review: {skill.get('content_status', 'unreviewed')}")
    if skill.get("skill_badge"):
        lines.append(f"- Badge: {skill['skill_badge']}")

    lines += ["", "## Evidence"]
    lines.append(f"- SkillScore: {_fmt_score(eff.get('skill_score'))}")
    if eff.get("avg_pass_rate") is not None:
        lines.append(f"- Live pass rate: {_fmt_pct(100 * float(eff['avg_pass_rate']))}%")
    if bench:
        result = _test_result(bench)
        if result == PRE_AUGUST_NOTE:
            lines.append(f"- Latest verified benchmark: {result}")
        else:
            lines.append(f"- Latest verified benchmark: verdict **{bench.get('verdict', '?')}**. "
                         + (result or f"Lift {_fmt_pct(bench.get('pass_rate_delta_pts'), signed=True)} pts."))
            if bench.get("never_hurt") is not None:
                lines.append(f"- Never-hurt (zero regressed cases): {bench['never_hurt']}")
        measured = _measured_version(skill)
        if measured:
            lines.append(f"- {measured}")
    history = skill.get("verification_history") or []
    if history:
        latest = history[0]
        lines.append(
            f"- Last re-verified: {latest.get('verified_at', '?')} "
            f"({latest.get('verification_method', 'verified')} on {latest.get('runner_model', '?')})"
        )
    lines.append(f"- {_usage_line(skill)}; "
                 f"rating: {skill.get('avg_rating') or '—'} ({skill.get('rating_count', 0)} ratings)")
    if skill.get("installed_as"):
        lines.append(f"- Already installed in your org as `{skill['installed_as']}`")

    body = (skill.get("body_markdown") or "").strip()
    lines += _install_lines(skill, slug, has_body=bool(body))

    if body:
        truncated = body if len(body) <= 4000 else body[:4000] + "\n\n… [truncated]"
        lines += ["", "## SKILL.md body", "", truncated]

    # /skills/<url_slug>, not /skills/<name>: the web route is one path segment too,
    # so a namespaced name renders an extra segment and 404s (verified live 2026-08-15,
    # /skills/wshobson/python-error-handling -> 404 vs the slug -> 200). Fall back to
    # `name` for older backends that do not send url_slug, where the two are identical.
    lines += ["", "Web page: https://app.decimal.ai/skills/"
              f"{skill.get('url_slug') or skill.get('name') or slug}"]
    return "\n".join(lines)


def _install_lines(skill: dict[str, Any], slug: str, has_body: bool) -> list[str]:
    """The folder a skill installs into, and the command that installs it.

    Two identifiers, deliberately. The command's ref is ``url_slug`` (the name for
    a registry that sends none), which ``decimalai skills add`` resolves. The
    folder is ``install_name``: the folder name and the ``name:`` its served
    SKILL.md declares. It is not the url_slug, which can keep ``_`` or ``.``, and
    loaders refuse those in ``name:``.

    Empty in two cases:

    * The skill is blocked, withheld from listings, or its safety scan is flagged
      and awaiting review (which the registry refuses to install publicly even
      though its band is only "caution"). The registry still serves the record,
      install name included, so the verdict is readable; nothing here may then
      recommend installing it. A missing ``safety_status`` reads as not flagged,
      as the registry's own default for it is "unscanned".
    * The registry sends no ``install_name``. The folder name is the server's to
      choose, by rules a copy in this package could drift from with no way to
      correct it short of a release, and the rest of the section describes that
      folder, so it is left out whole. An older registry gets exactly the output
      it always got.

    Receiving ``install_name`` is not taken to mean the registry serves the
    routes ``skills add`` calls: a registry can send the field before it serves
    those routes, and nothing here checks for them.
    """
    if (
        skill.get("skill_safety") == "blocked"
        or skill.get("safety_status") == "flagged"
        or skill.get("withheld")
        or skill.get("withheld_reason")
    ):
        return []
    install_name = skill.get("install_name")
    if not install_name:
        return []
    ref = skill.get("url_slug") or skill.get("name") or slug
    folder = (f"- Install name: `{install_name}` (the folder it installs into, "
              "and the `name:` its SKILL.md declares")
    alt = skill.get("install_name_disambiguated")
    if alt and alt != install_name:
        # The installer picks this form when the project already holds a
        # different skill (or an unmanaged folder) under the plain name.
        folder += f"; `{alt}` if that folder is already taken in the project"
    command = (f"- `decimalai skills add {shlex.quote(ref)}` "
               '(decimalai 0.29 or later: `pip install "decimalai>=0.29"`) '
               "writes that folder with the registry's SKILL.md and pins the version.")
    if has_body:
        command += (" Use it instead of saving the body below as SKILL.md: the body "
                    "has no frontmatter, and may be cut short.")
    # The command writes a plugin folder, which interactive Claude Code reads only
    # when started with --plugin-dir. The only place this output names that folder.
    claude_code = ("- In Claude Code, load the project's installed skills with "
                   '`claude --plugin-dir "$(git rev-parse --show-toplevel 2>/dev/null || pwd)/.agents"` '
                   "(run it from the project's folder).")
    return ["", "## Install", folder + ")", command, claude_code]


def _measured_version(skill: dict[str, Any]) -> Optional[str]:
    """Which version the headline benchmark measured, when it is not the latest one."""
    latest = skill.get("latest_version_number")
    headline = next((m for m in (skill.get("benchmark_models") or [])
                     if isinstance(m, dict) and m.get("headline")), None)
    measured = (headline or {}).get("version_number")
    if isinstance(latest, int) and isinstance(measured, int) and measured != latest:
        return f"This benchmark measured v{measured}; the latest version is v{latest}."
    return None


def _usage_line(skill: dict[str, Any]) -> str:
    """The skill page's track record, in its words: downloads, agent runs, forks."""
    scope = skill.get("usage_scope") or {}
    runs = (scope.get("total_uses") if scope.get("total_uses") is not None
            else skill.get("cumulative_recorded_uses") or scope.get("cumulative_recorded_uses")
            or skill.get("total_uses") or 0)
    parts = []
    downloads = skill.get("download_count") or 0
    if downloads:
        since = skill.get("downloads_since")
        parts.append(f"Downloads: {downloads}" + (f" (since {since})" if since else ""))
    parts.append(f"Agent runs: {runs}")
    forks = skill.get("fork_count") or 0
    if forks:
        parts.append(f"Forks: {forks}")
    return "; ".join(parts)


def get_leaderboard(
    sort: str = "biggest_improvement",
    category: Optional[str] = None,
    window_days: int = 30,
    limit: int = 10,
) -> str:
    """Ranked skills leaderboard, from the public leaderboard endpoint
    (axes: skill_score | biggest_improvement | efficiency | top_rated).

    ``category`` narrows every axis to one category and re-ranks inside it; the
    endpoint does that itself. Until 2026-11-10 a category went to the registry
    browse endpoint instead, with the leaderboard's sort name, which browse
    doesn't take: `category=data, sort=skill_score` was a raw 400.
    """
    limit = max(1, min(int(limit), 50))
    if sort not in _LEADERBOARD_SORTS:
        return (
            f"Unsupported sort {sort!r}. The public leaderboard supports: "
            + ", ".join(sorted(_LEADERBOARD_SORTS))
        )
    params = {"sort": sort, "window_days": window_days, "limit": limit}
    if category:
        params["category"] = category
    try:
        data = _get("/api/v1/registry/leaderboard", params=params)
    except httpx.HTTPError as exc:
        return _format_http_error(exc, context="loading the leaderboard")
    items = data.get("items", [])
    scope = (data.get("usage_scope") or {}).get("quality_scope")
    title = (f"## Skills leaderboard — {sort}" + (f" in {category!r}" if category else "")
             + (f" ({scope})" if scope else ""))

    if not items:
        if category:
            return (f"No ranked skills in category {category!r}. Category names are the ones the "
                    "registry's filters show, in lower case, e.g. 'documentation' or 'code-review': "
                    "https://app.decimal.ai/skills")
        return "The leaderboard returned no entries for these filters."
    lines = [title, ""]
    lines += [_skill_line(item, rank=i + 1) for i, item in enumerate(items)]
    # Deliberately no leg/activation thresholds here. They have moved twice already
    # (the ≥2-leg gate became ≥1 in June, a ≥10-activation gate was dropped in August),
    # and a number hardcoded in a shipped PyPI package cannot be corrected without a
    # release — meanwhile every MCP client reads this line into the model's context as
    # fact. Name the axis, link the rules.
    lines += ["", "Every axis is an earned place. How the axes rank and what evidence "
              "they need: https://docs.decimal.ai/guides/registry#how-effectiveness-is-computed."]
    return "\n".join(lines)


# ── Install: the files an agent writes itself ──────────────────
#
# For an agent with no shell (Claude Desktop, claude.ai, a hosted agent), `decimalai
# skills add` is out of reach, and `get_skill`'s body has no frontmatter and no
# attachments. These two tools hand over the registry's exact files instead, with the
# same checks the Claude Code plugin's /decimalai:install runs before it writes
# anything (decimalai-claude-plugins, scripts/registry.py): blocked, withheld or
# flagged skills get no files; any band but `passed` needs the user's yes; every path
# stays inside the skill's folder; every file carries the sha256 it was checked against.
#
# Two tools, not one: Claude Code cuts an MCP result at about 25,000 tokens by default,
# and playwright-cli's twelve files alone come to about 83 KB. So the first call returns
# SKILL.md and the list, and each other file is one more call.

#: Folder names every skill loader accepts (skillfmt.is_valid_install_name).
_NAME_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_NAME_MAX = 64
#: Within that alphabet, the YAML 1.1 scalars a loader would not read back as a string.
_YAML_NOT_A_STRING = re.compile(
    r"yes|no|true|false|on|off|null|0b[01]+|0[0-7]+|0|[1-9][0-9]*|0x[0-9a-f]+"
    r"|[0-9]{4}-[0-9]{2}-[0-9]{2}")
_ATTACHMENT_DIRS = ("scripts", "references", "templates", "assets")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_MODES = {"0644": "0644", "644": "0644", "0755": "0755", "755": "0755"}
_FORMATS = (1,)

#: Characters of one file per call. Well under the ~25,000-token cut, with room for the
#: header around it.
CHUNK_CHARS = 60_000

#: Both the record (for the trust gate) and the files are kept this long, so one install
#: costs two registry requests rather than two per file. The registry's own bundle
#: response is public for 300 s, so this serves nothing it would not.
_CACHE_TTL_S = 300.0
_CACHE_MAX = 64
_cache_lock = threading.Lock()
_cache: dict[tuple[str, str], tuple[float, Any]] = {}


def _cached(kind: str, key: str, fetch):
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get((kind, key))
        if hit and hit[0] > now:
            return hit[1]
    value = fetch()
    with _cache_lock:
        now = time.monotonic()
        if len(_cache) >= _CACHE_MAX:
            for k in sorted(_cache, key=lambda k: _cache[k][0])[: _CACHE_MAX // 4]:
                _cache.pop(k, None)
        _cache[(kind, key)] = (now + _CACHE_TTL_S, value)
    return value


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


class _Refused(Exception):
    """A reason no file may be handed over. Its message is the tool's answer."""


def _valid_install_name(name: Any) -> bool:
    return (isinstance(name, str) and len(name) <= _NAME_MAX and bool(_NAME_RE.fullmatch(name))
            and not _YAML_NOT_A_STRING.fullmatch(name))


def _path_problem(path: Any) -> Optional[str]:
    """Why a bundle path may not be written, or None (skillfmt rules F14 and F15)."""
    if not isinstance(path, str) or not path:
        return f"path {path!r} is not a non-empty string"
    if any(seg.casefold() == "skill.md" for seg in path.replace("\\", "/").split("/")):
        return f"{path!r} has a file or folder named SKILL.md, which would load as a second skill"
    segments = path.split("/")
    if "\\" in path or _CONTROL_RE.search(path):
        return f"{path!r} contains a backslash or a control character"
    if path.startswith("/"):
        return f"{path!r} is absolute"
    if any(seg in ("", ".", "..") for seg in segments):
        return f"{path!r} has an empty, '.' or '..' segment"
    if len(segments) < 2 or segments[0] not in _ATTACHMENT_DIRS:
        return f"{path!r} is not under {', '.join(d + '/' for d in _ATTACHMENT_DIRS)}"
    return None


def _contract(message: str) -> _Refused:
    return _Refused(f"Refused: the registry's files for this skill {message}. "
                    "Nothing should be written; try again later, or install with "
                    "`decimalai skills add`.")


def _parse_bundle(doc: Any, skill_id: str) -> dict[str, Any]:
    """The checked bundle: install_name, files (path, sha256, mode, content), notes."""
    if not isinstance(doc, dict):
        raise _contract("are not a JSON object")
    name = doc.get("install_name")
    if not _valid_install_name(name):
        raise _contract(f"name a folder no skill loader accepts: {name!r}")
    render = doc.get("render")
    if not isinstance(render, dict):
        raise _contract("have no `render`")
    fmt = render.get("format")
    if isinstance(fmt, bool) or fmt not in _FORMATS:
        raise _contract(f"are format {fmt!r}; this server reads format 1 (update decimalai-mcp)")
    if render.get("variant") != "foreign":
        raise _contract(f"are the {render.get('variant')!r} rendering, not `foreign`")
    if doc.get("skill_id") != skill_id:
        raise _contract(f"belong to skill {doc.get('skill_id')!r}, not {skill_id!r}")
    if not isinstance(doc.get("version_id"), str) or not doc.get("version_id"):
        raise _contract("have no `version_id`")
    rows = doc.get("files")
    if not isinstance(rows, list):
        raise _contract("have no `files` list")

    files: list[dict[str, Any]] = []
    for raw in rows:
        if not isinstance(raw, dict):
            raise _contract("have a `files` entry that is not an object")
        path = raw.get("path")
        if not isinstance(path, str) or not path:
            raise _contract(f"have a file with no path: {path!r}")
        declared = raw.get("sha256")
        declared = declared.lower() if isinstance(declared, str) else ""
        if not _SHA256_RE.fullmatch(declared):
            raise _contract(f"declare {path!r} with sha256 {raw.get('sha256')!r}")
        raw_mode = raw.get("mode")
        mode = _MODES.get(raw_mode) if isinstance(raw_mode, str) else None
        if mode is None:
            raise _contract(f"give {path!r} mode {raw.get('mode')!r}; a file is 0644 or 0755")
        if raw.get("encoding") != "utf-8" or not isinstance(raw.get("content"), str):
            raise _contract(f"serve {path!r} without utf-8 text content")
        content = raw["content"]
        try:
            data = content.encode("utf-8")
        except UnicodeEncodeError:
            raise _contract(f"serve {path!r} as text that is not valid UTF-8") from None
        if hashlib.sha256(data).hexdigest() != declared:
            raise _Refused(f"Refused: {path!r} does not match the sha256 the registry declared "
                           "for it. Nothing should be written; try again later.")
        files.append({"path": path, "sha256": declared, "mode": mode,
                      "size": len(data), "content": content})

    count = sum(1 for f in files if f["path"] == "SKILL.md")
    if count != 1:
        raise _contract("have no SKILL.md" if count == 0 else "have SKILL.md twice")
    seen: dict[str, str] = {}
    for f in files:
        if f["path"] == "SKILL.md":
            continue
        why = _path_problem(f["path"])
        if why:
            raise _contract(f"name a file they may not: {why}")
        key = f["path"].casefold()
        if key in seen:
            raise _contract(f"have {seen[key]!r} and {f['path']!r}, one file on a "
                            "case-insensitive disk")
        seen[key] = f["path"]
    for key, path in seen.items():
        parts = key.split("/")
        for i in range(1, len(parts)):
            if "/".join(parts[:i]) in seen:
                raise _contract(f"have {seen['/'.join(parts[:i])]!r} as a file and as the "
                                f"folder of {path!r}")
    skill_md = next(f for f in files if f["path"] == "SKILL.md")
    if not skill_md["content"].startswith(f"---\nname: {name}\n"):
        raise _contract(f"have a SKILL.md whose `name:` is not its folder name {name!r}")

    # SKILL.md first, then the rest by path, as the registry orders them.
    files.sort(key=lambda f: (f["path"] != "SKILL.md", f["path"]))
    unavailable = [
        f"{u.get('path', '?')} ({u.get('reason', 'not served')})"
        for u in (doc.get("unavailable") or []) if isinstance(u, dict)
    ]
    notes = [n for n in (doc.get("policy_notes") or []) if isinstance(n, str)]
    return {"install_name": name, "version_id": doc["version_id"], "files": files,
            "unavailable": unavailable, "notes": notes}


def _skill_record(slug: str) -> dict[str, Any]:
    key = slug.strip()
    if not key:
        raise _Refused("No skill given. Pass the `url_slug` from search_skills.")

    def fetch():
        try:
            return _get(f"/api/v1/registry/skills/{quote(key, safe='')}")
        except httpx.HTTPError as exc:
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 404:
                raise _Refused(
                    f"No public registry skill named {slug!r}. Try search_skills() first and "
                    "pass the `url_slug` field, not `name`.") from None
            raise _Refused(_format_http_error(exc, context=f"loading skill {slug!r}")) from None

    record = _cached("record", key, fetch)
    if not isinstance(record, dict) or not isinstance(record.get("id"), str):
        raise _Refused(f"The registry's record for {slug!r} has no id; nothing to install.")
    return record


def _gate(skill: dict[str, Any], slug: str, user_approved: bool) -> str:
    """The skill's safety band once it may be installed; raises _Refused otherwise.

    The same rule as `get_skill`'s install section (blocked, withheld or flagged: never),
    plus the plugin's: any band other than `passed` needs the user's yes first.
    """
    if (skill.get("skill_safety") == "blocked" or skill.get("safety_status") == "flagged"
            or skill.get("withheld") or skill.get("withheld_reason")):
        raise _Refused(
            f"{slug!r} can't be installed: the registry's safety review blocked or withheld it, "
            f"or its safety scan is flagged and awaiting review. Its page says why: "
            f"https://app.decimal.ai/skills/{skill.get('url_slug') or slug}")
    band = skill.get("skill_safety") or "unreviewed"
    if band != "passed" and not user_approved:
        meaning = {"caution": "its safety review raised concerns",
                   "unreviewed": "its safety review hasn't finished"}.get(band, f"its safety band is {band!r}")
        raise _Refused(
            f"{slug!r} is marked `{band}`: {meaning}. Ask the user whether to install it anyway, "
            f"and show them its page: https://app.decimal.ai/skills/{skill.get('url_slug') or slug}. "
            "Only if they say yes, call this tool again with user_approved=true.")
    return band


def _bundle(skill: dict[str, Any]) -> dict[str, Any]:
    skill_id = skill["id"]

    def fetch():
        try:
            doc = _get(f"/api/v1/registry/skills/{quote(skill_id, safe='')}/bundle",
                       params={"formats": 1, "channel": "mcp", "purpose": "pull"})
        except httpx.HTTPError as exc:
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 410:
                raise _Refused("The registry no longer serves this skill's files (it was "
                               "blocked or withheld, or no version passed its safety scan).") from None
            raise _Refused(_format_http_error(exc, context=f"downloading bundle for {skill_id!r}")) from None
        return _parse_bundle(doc, skill_id)

    return _cached("bundle", skill_id, fetch)


def _destinations(name: str) -> list[str]:
    return [
        f"- Claude Code: `.claude/skills/{name}/`",
        f"- Cursor, Codex, Copilot, Cline, Warp and other tools that read `.agents/skills/`: "
        f"`.agents/skills/{name}/`",
    ]


def get_skill_files(slug: str, user_approved: bool = False) -> list[str]:
    """[instructions, SKILL.md's exact text] for installing ``slug`` by hand.

    Returns a one-item list when there is nothing to write: a refusal, or a question
    for the user.
    """
    try:
        skill = _skill_record(slug)
        band = _gate(skill, slug, user_approved)
        bundle = _bundle(skill)
    except _Refused as exc:
        return [str(exc)]
    ref = skill.get("url_slug") or slug
    name = bundle["install_name"]
    files = bundle["files"]
    skill_md = files[0]

    lines = [f"# Install `{name}`", ""]
    lines.append(f"Safety band: `{band}`" + ("" if band == "passed" else " (the user approved installing it)") + ".")
    if skill.get("license") or skill.get("license_spdx"):
        lines.append(f"License: {skill.get('license') or skill.get('license_spdx')}.")
    lines += ["", f"Write these files into a folder named `{name}` in the project's skills folder:", ""]
    lines += _destinations(name)
    lines += ["", "| path | bytes | mode | sha256 |", "|---|---|---|---|"]
    lines += [f"| `{f['path']}` | {f['size']} | {f['mode']} | `{f['sha256']}` |" for f in files]
    lines.append("")
    lines.append("Write each file exactly as served, as UTF-8. Give files marked 0755 execute "
                 "permission. If you can, check each file's sha256 after writing it.")
    if len(skill_md["content"]) <= CHUNK_CHARS:
        lines.append("The next text block is SKILL.md's exact contents.")
    else:
        lines.append(f"SKILL.md is too long for one answer: get it with "
                     f"`get_skill_file({ref!r}, 'SKILL.md')`.")
    others = [f["path"] for f in files[1:]]
    if others:
        approved = ", user_approved=true" if band != "passed" else ""
        lines.append(f"Get each other file with `get_skill_file({ref!r}, \"<path>\"{approved})`.")
    if bundle["unavailable"]:
        lines += ["", "Not served (the skill works without them, or says so): "
                  + "; ".join(bundle["unavailable"])]
    if bundle["notes"]:
        lines += ["", "Notes from the registry: " + "; ".join(bundle["notes"])]
    lines += ["", "When every file is written, start a new session so the tool finds the skill. "
              "For a pinned install that can be updated later, use `decimalai skills add "
              f"{shlex.quote(ref)}` instead."]
    out = ["\n".join(lines)]
    if len(skill_md["content"]) <= CHUNK_CHARS:
        out.append(skill_md["content"])
    return out


def get_skill_file(slug: str, path: str, user_approved: bool = False, offset: int = 0) -> list[str]:
    """[header, the exact text of one file] — or one part of it for a very long file."""
    try:
        skill = _skill_record(slug)
        _gate(skill, slug, user_approved)
        bundle = _bundle(skill)
    except _Refused as exc:
        return [str(exc)]
    match = next((f for f in bundle["files"] if f["path"] == path), None)
    if match is None:
        listed = ", ".join(f"`{f['path']}`" for f in bundle["files"])
        return [f"{slug!r} has no file {path!r}. Its files: {listed}."]
    content = match["content"]
    start = max(0, int(offset))
    if start >= len(content) and content:
        return [f"offset {start} is past the end of {path!r} ({len(content)} characters)."]
    part = content[start:start + CHUNK_CHARS]
    target = f"{bundle['install_name']}/{path}"
    header = [f"`{target}` — {match['size']} bytes, mode {match['mode']}, sha256 `{match['sha256']}`."]
    if len(content) <= CHUNK_CHARS:
        header.append("The next text block is the file's exact contents.")
    else:
        end = start + len(part)
        header.append(f"The next text block is characters {start}–{end - 1} of {len(content)}. "
                      "Append the parts in order with nothing between them.")
        if end < len(content):
            header.append(f"Then call again with offset={end} for the next part.")
        else:
            header.append("This is the last part.")
    return [" ".join(header), part]
