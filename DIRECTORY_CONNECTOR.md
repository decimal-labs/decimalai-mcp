# DecimalAI Skill Intelligence — directory connector

The directory connector is a separate HTTP server from the existing
`decimalai-mcp` local or hosted installer. It only provides structured public
benchmark evidence and never returns skill bodies, attachments, install
commands, private account records, or instructions from external sources.

## Status and endpoints

This is a deployment candidate; the proposed public hostname is **not
claimed live** until its Cloud Run service, TLS, DNS, and real MCP connection
have been verified. It does not change the existing local MCP experience.

| Purpose | Proposed URL |
|---|---|
| Streamable HTTP MCP | https://registry-mcp.decimal.ai/mcp |
| MCP Server Card | https://registry-mcp.decimal.ai/mcp/server-card |
| Discovery catalog | https://registry-mcp.decimal.ai/.well-known/ai-catalog.json |
| Health | https://registry-mcp.decimal.ai/health |
| Support | https://registry-mcp.decimal.ai/support |
| OpenAI domain proof (when configured) | https://registry-mcp.decimal.ai/.well-known/openai-apps-challenge |

The server card follows the MCP Server Card v1 schema and uses the
`application/mcp-server-card+json` media type. The discovery catalog references
that card. Anthropic may have additional requirements for its directory
verification form; do not assume the standard card itself is an approval.

## Tool contract

| Tool | Behavior |
|---|---|
| `search_skill_evidence` | Search one public catalog page by a short topic |
| `inspect_skill_evidence` | Find an exact slug using the public list endpoint; no skill-body detail request |
| `rank_skill_evidence` | Preserve public catalog ranks for quality, lift, or efficiency, optionally by category |

All calls use anonymous, read-only HTTPS GETs to
`https://api.decimal.ai/api/v1/registry/skills`. Input lengths, limits, host and
output fields are constrained. No environment-supplied credentials or base
URL are used. The tools return passed-review records only, with numeric
evidence, documented missing measurements, and links to DecimalAI's evidence
pages. They do not guarantee safety or effectiveness and do not perform
evaluations or installations. They declare titles and read-only annotations.

Only a short non-confidential topic, exact public slug, or public category
and ranking axis are required. The connector does not need a user account,
API key, session storage, or access to conversation history and project
files. Normal request metadata and the query can appear in DecimalAI
server logs; the published [Privacy Policy](https://app.decimal.ai/privacy)
describes the 90-day server-log retention. Support: hello@decimal.ai.

## Local testing

```bash
python -m pytest -q tests/test_directory_connector.py
python -m decimalai_mcp.directory_server
```

The MCP HTTP tests use the actual FastMCP ASGI application with mocked
public catalog responses and verify initialize, tool listing, structured
tool calls, the card, and public discovery routes. Local health is at
`http://localhost:8080/health`. For a local build:

```bash
docker build -f Dockerfile.directory -t decimalai-directory-mcp .
docker run --rm -p 8080:8080 decimalai-directory-mcp
```

## Deployment and submission

Deploy the directory image as its own Cloud Run service, without a shared
DecimalAI API key or any workspace credentials. Keep the existing
installer server separate. Configure the intended Cloud Run custom domain
mapping and its generated DNS record in the authoritative DNS provider.
After TLS is issued, verify public health, server card, and all three tools
through the actual HTTPS endpoint. The proposed hostname is part of the
card and strict allowed-host configuration; update both together if the
deployment uses a different hostname.

Add the HTTPS MCP URL to Claude as a custom connector first and test all
three tools. Submit it independently through the [Claude developer
portal](https://claude.ai/directory/manage), then pair it with the approved
plugin if desired. Use a directory connector listing only after the server
is publicly available; a local card or the existing PyPI registry entry
does not prove that the remote endpoint is live.

Listing title: **DecimalAI Skill Intelligence**. Support contact:
**hello@decimal.ai**. No authentication is needed to access public evidence.
Use the actual verified legal company name on Anthropic's form.

For the separate ChatGPT/Codex package, deployment, domain verification and
review walkthrough, see [OPENAI_DIRECTORY.md](OPENAI_DIRECTORY.md).
