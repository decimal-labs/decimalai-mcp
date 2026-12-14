# decimalai-mcp

*Part of [DecimalAI](https://decimal.ai). Most users want the Python SDK → [decimal-labs/decimalai-python](https://github.com/decimal-labs/decimalai-python).*

MCP server for the [DecimalAI](https://decimal.ai) skills registry — the registry that ranks agent skills by **measured effectiveness** (verified A/B benchmarks, live pass rates, AI rater scores), not download counts.

[![PyPI](https://img.shields.io/pypi/v/decimalai-mcp)](https://pypi.org/project/decimalai-mcp/)
[![Downloads](https://static.pepy.tech/badge/decimalai-mcp/month)](https://pepy.tech/project/decimalai-mcp)
[![CI](https://img.shields.io/github/actions/workflow/status/decimal-labs/decimalai-mcp/ci.yml?branch=main)](https://github.com/decimal-labs/decimalai-mcp/actions/workflows/ci.yml)
[![Python](https://img.shields.io/pypi/pyversions/decimalai-mcp)](https://pypi.org/project/decimalai-mcp/)
[![License](https://img.shields.io/badge/License-MIT-blue.svg)](https://github.com/decimal-labs/decimalai-mcp/blob/main/LICENSE)

<!-- mcp-name: ai.decimal/registry -->

For the separate, directory-compatible, metadata-only HTTP connector design
and Server Card, see [DIRECTORY_CONNECTOR.md](DIRECTORY_CONNECTOR.md).
It is a distinct server and does not expose the tools below that return skill
instructions or installation files.

**[Perplexity Computer](PERPLEXITY.md)** can import the five Skill Intelligence
workflows from GitHub or a ZIP. For just the public lookup tools, add
`https://api.decimal.ai/mcp` with Streamable HTTP and authentication **None**.
No local server or DecimalAI key is needed.

For Google Gemini, install the [Gemini CLI extension](gemini-extension/decimalai-skill-intelligence)
or follow the [Gemini Apps and API guide](https://docs.decimal.ai/guides/gemini).
The [Connected Console review packet](GEMINI_DIRECTORY.md) covers verification and distribution.

## Local registry server

Gives any MCP client (Claude Desktop, Claude Code, Cursor, …) five read-only tools:

| Tool | What it does |
|---|---|
| `search_skills(query, category?, sort?, limit?)` | Hybrid keyword/semantic search over the public registry |
| `get_skill(slug)` | Full record: trust & safety-scan status, verified benchmark lift, SkillScore, ratings, SKILL.md body, and how to install it (`decimalai skills add <slug>`, the folder it lands in, and the Claude Code `--plugin-dir` line) |
| `get_leaderboard(sort?, category?, window_days?, limit?)` | Ranked leaderboard: `skill_score`, `biggest_improvement`, `efficiency`, `top_rated` |
| `get_skill_files(slug, user_approved?)` | Install a skill by writing its files, with no shell or Python: the folder name, where it goes (`.claude/skills/<name>/` or `.agents/skills/<name>/`), each file's path, size, mode and sha256, and SKILL.md's exact text |
| `get_skill_file(slug, path, user_approved?, offset?)` | One more of those files, exactly as the registry serves it |

The two install tools run the same checks as the Claude Code plugin's `/decimalai:install`: a blocked or withheld skill gets no files; a skill whose safety band isn't `passed` (`caution`, `unreviewed`) gets none until the agent has asked you and passes `user_approved=true`; every path stays inside the skill's folder; every file comes with the sha256 it was checked against. One install fetches the skill's files from the registry once.

**No API key required** — every tool reads public registry endpoints. If you set `DECIMAL_API_KEY` (from [app.decimal.ai/settings](https://app.decimal.ai/settings)), the same tools additionally show which skills your org has already installed (`installed_as`).

## Install

```bash
pip install decimalai-mcp
# or, no install needed at config time:
uvx decimalai-mcp
```

Requires Python 3.10+.

## Claude Code

```bash
claude mcp add decimalai -- uvx decimalai-mcp
# with an API key:
claude mcp add decimalai -e DECIMAL_API_KEY=dai_sk_... -- uvx decimalai-mcp
```

## Claude Desktop

Add to `claude_desktop_config.json` (Settings → Developer → Edit Config):

```json
{
  "mcpServers": {
    "decimalai": {
      "command": "uvx",
      "args": ["decimalai-mcp"],
      "env": {
        "DECIMAL_API_KEY": "dai_sk_optional"
      }
    }
  }
}
```

Omit the `env` block entirely for anonymous read-only access.

## Configuration

| Env var | Default | Purpose |
|---|---|---|
| `DECIMAL_API_KEY` | *(unset)* | Optional. Unlocks per-org enrichment (e.g. `installed_as`) on the same public endpoints. |
| `DECIMAL_API_URL` | `https://api.decimal.ai` | Point at a self-hosted / local backend. |

## Running it over HTTP

```bash
decimalai-mcp --http     # Streamable HTTP at http://0.0.0.0:$PORT/mcp (8080 if PORT is unset), /health for probes
```

Apps that add a server by URL (claude.ai connectors, ChatGPT) can then reach your copy. It answers statelessly with JSON, so any number of instances can serve one URL. It refuses to start with `DECIMAL_API_KEY` set: a shared server would show that key's org data to every caller.

## Why no `check_manifest_impact` tool?

The manifest-impact endpoint (`POST /api/v1/regression-check`) is authenticated on the platform — it analyzes **your org's** production traces against a candidate manifest, so there is no public variant to expose. This server is deliberately a read-only, key-optional public-registry surface. If demand shows up, an authed `check_manifest_impact` (requiring `DECIMAL_API_KEY`) is a natural v0.2 addition; the [regression-check GitHub Action](https://github.com/decimal-labs/regression-check) covers the CI use-case today.

## Endpoints used (all public)

- `GET /api/v1/registry/skills` — browse/search
- `GET /api/v1/registry/skills/{slug}` — detail
- `GET /api/v1/registry/leaderboard` — ranked leaderboard (`category` narrows it to one category and re-ranks inside it)
- `GET /api/v1/registry/skills/{id}/bundle?formats=1&channel=mcp&purpose=pull` — a skill's files, for the two install tools. Each one served counts as one download of that skill.

## Development

```bash
pip install -e ".[dev]"
pytest              # all HTTP mocked; no network
python -m decimalai_mcp.server   # run over stdio
```

Run `pytest` yourself before opening a PR. CI also asserts that the pinned `mcp<2` still provides `FastMCP`, which the mocked tests do not cover — run that one too:

```bash
python -c "from mcp.server.fastmcp import FastMCP; import decimalai_mcp.server"
```

Releases are cut from a published GitHub Release — see
[`RELEASING.md`](https://github.com/decimal-labs/decimalai-mcp/blob/main/RELEASING.md) for the gates a
change has to pass and the version strings that must move together.

## License

MIT
