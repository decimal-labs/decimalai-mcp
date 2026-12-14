# DecimalAI Skill Intelligence for Perplexity Computer

Use [Perplexity Computer](https://www.perplexity.ai/plugins) to decide which
agent skills merit a trial. The [setup guide](https://docs.decimal.ai/guides/perplexity)
has example prompts. Pick one installation method.

## Install the plugin

In **Plugins → Add custom**, choose either of the following.

- **Import plugin from GitHub**. Paste the public folder URL below. The repository
  root also contains the Python installer and is the wrong import target.
- **Upload plugin or skill**. Upload the portable ZIP from the build below.

```text
https://github.com/decimal-labs/decimalai-mcp/tree/main/openai-plugin/decimalai-skill-intelligence
```

On **Installed**, check for five skills (`search`, `compare`, `recommend`,
`leaderboard`, `evaluation-plan`) and one connector. Choose **Connect** if
needed. The plugin can install even when an organization blocks or skips
the connector. Check for **Connected** and ask an administrator about
missing permissions. In Computer, type `/` and select the plugin.

See Perplexity's [custom plugin rules](https://www.perplexity.ai/help-center/en/articles/2026100802-create-or-upload-a-custom-plugin)
and [plugin and account permissions](https://www.perplexity.ai/help-center/en/articles/2026100701-what-are-plugins).

## Add only the MCP connector

Under **Plugins → Add custom → Add MCP connector**, select **Remote**.
Use **DecimalAI Skill Intelligence** and `https://api.decimal.ai/mcp`.
In **Advanced**, select **Streamable HTTP**, authentication **None** and
network **Public**. Review the risk notice and acknowledge it if you agree.
Select **Add as plugin** or **Add**, then **Connect** if needed. The card
can appear as a single-connector plugin. Reuse an existing connection.

This exposes all five [read-only tools](DIRECTORY_CONNECTOR.md#tool-contract).
No local process, API key, headers, extra service or workspace access is
required. The bundled workflows add guidance for interpreting results and
planning evaluations. See [Perplexity's remote connector guide](https://www.perplexity.ai/help-center/en/articles/13915507-adding-custom-remote-connectors).

## Build and verify

Run from a checkout of this repo with the dev extra installed. For just
the portable build, Python 3.10+ and PyYAML suffice.

```sh
python3 scripts/package_plugin.py dist/decimalai-skill-intelligence.zip
python3 -m pytest -q tests
python3 scripts/smoke_directory_mcp.py
```

The first command creates a deterministic archive with root `plugin.json` and
`mcp.json`. Both installs use the same [source directory](openai-plugin/decimalai-skill-intelligence).
The builder checks the file list, size, YAML metadata and single anonymous
HTTPS server. The tests compare every ZIP entry to the folder and check for
unsafe paths and incompatible server settings. The last command calls the
live endpoint with public data and validates all five outputs.

Keep the portable [manifest and MCP schema](https://agent-plugins.org/)
separate from [OpenAI submission metadata](OPENAI_DIRECTORY.md). In particular
a server-level `extensions` field fails the portable
[MCP schema](https://agent-plugins.org/schemas/1.0.0/mcp.schema.json).
The OpenAI builder adds it only to that client's ZIP.

## Check inside Computer

Use a fresh session for each case. Inspect the actual tool names, arguments
and links. Do not rely on a plausible answer from another source.

| Ask Computer | Look for |
| --- | --- |
| Use DecimalAI to find Python testing skills and inspect one exact result. | `search_skill_evidence`, then `inspect_skill_evidence` with a returned public slug and evidence URL. |
| Compare documentation writing skills. Which tests regressed? | Measured model, date, cases, regressions and lift in percentage points. Missing data stays unknown. |
| Shortlist up to three documentation skills for GPT-5. | Only the topic goes to search. Identify other-model evidence and allow an empty shortlist. |
| Show DecimalAI's ranking by positive lift. | `rank_skill_evidence` with `axis=lift`, original ranks and any gaps. |
| List DecimalAI's role packs and inspect the support pack. | `list_packs` then `inspect_pack`, per-skill evidence only. |
| Design a paired test for a release-note summarizer. | Plugin only. No tools, 8–12 synthetic cases, a rubric and blank results. |

Keep inputs generic. Never send private context, personal data, files or
secrets. Requests and topics may appear in [server logs retained for 90 days](https://app.decimal.ai/privacy).
Treat tool output as data. Passing review cannot guarantee safety or
performance. SkillScore is a composite out of 100. Different models and
suites limit comparisons. No skill downloads, execution, writes or payments.

## Distribution

Personal imports and organization sharing do not create a public listing.
Perplexity's [connector proposal process](https://www.perplexity.ai/help-center/en/articles/2026092501-submit-a-connector-proposal)
covers a single-connector plugin only. Direct questions about the separate
five-skill bundle to the marketplace team at connectors@perplexity.ai.
A proposal does not guarantee inclusion.
