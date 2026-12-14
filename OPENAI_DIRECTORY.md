# DecimalAI Skill Intelligence — OpenAI submission

This is the ChatGPT/Codex edition, separate from the submitted Claude plugin.
It uses the public-catalog-only connector, not the installer MCP server.
No credentials, account access, local execution, skill downloads, or payments.
The five workflows produce conversation-native evidence tables and evaluation
plans; no embedded UI is required.

## Local package and tests

Use the OpenAI builder below for submission. The shared
[`openai-plugin/decimalai-skill-intelligence`](openai-plugin/decimalai-skill-intelligence)
folder is a portable [Agent Plugin](https://agent-plugins.org/) shared with
[Perplexity Computer](PERPLEXITY.md). The builder adds
[`com.openai.json`](openai-plugin/com.openai.json) and the
[required OpenAI authentication declaration](https://developers.openai.com/plugins/build/plugins)
to the two manifests in the ZIP. Keep these additions out of the shared
folder and avoid submitting a manual ZIP of that folder to OpenAI.

```sh
python -m pytest -q tests
python scripts/package_openai_plugin.py /tmp/decimalai-skill-intelligence-0.3.0.zip
```

The ZIP contains the portable manifest, MCP configuration, icons, five skills,
five positive and three negative reviewer cases, starter prompts, privacy and
terms links, release notes and business contact. Publisher name: DecimalAI LLC
(match against the verified OpenAI business identity).

## Deploy and test

The server runs inside the platform backend at `https://api.decimal.ai/mcp`
(owner, 2026-12-09: no separate service). OpenAI fixes a published plugin's MCP
scheme, host and port, so this is the address to submit.

1. Release this package, land the platform change that pins it, and ship the
   backend with the next batched deploy. See
   [DIRECTORY_CONNECTOR.md](DIRECTORY_CONNECTOR.md).
2. Run `python scripts/smoke_directory_mcp.py` using the MCP SDK. It checks the
   real public TLS connection, all five tools, output schemas, card, discovery
   and support.
3. Build the ZIP above from the released version.
4. Connect the public MCP endpoint in ChatGPT developer mode and test in
   Codex. Run all eight manifest review cases plus the evaluation planning
   prompt below. Check tool calls and arguments. Do not treat fixtures as
   live evidence.
5. Record the actual ChatGPT/Codex walkthrough and obtain a reviewer-accessible
   recording URL.

## OpenAI portal

Use the verified DecimalAI identity. Upload the ZIP as **With MCP**; do not
create a skills-only listing expecting to add MCP later. Connect the production
HTTPS server with authentication None. The portal generates a domain proof
token. A DecimalAI maintainer sets the exact token in the backend's
configuration, which serves it at the URL below. The URL
`https://api.decimal.ai/.well-known/openai-apps-challenge` returns 404
until configured, then exact plain text. The token is public domain proof,
not an API credential, and is not packaged. Verify Domain, connect, and scan.

Annotation justifications for all five tools:
- Read-only: anonymous GET of public catalog metadata, no write or account access.
- Non-destructive: no data is created, changed or deleted.
- Open-world: reads DecimalAI's public HTTPS API.

Review metadata and scan findings, add the live demo URL, verify country
availability and complete attestations. Submit only after live checks pass;
publish separately after approval.

## Reviewer walkthrough script

1. Show the listing, five skills and remote server, no login required.
2. Run each positive manifest prompt, showing tool calls, results, source links,
   missing-data labels and distinction between lift and SkillScore.
3. Run each negative prompt in a clean conversation. Demonstrate no private
   query transmission, no installation and no invented measurements.
4. Run “Plan a paired evaluation for a documentation summarization skill.”
   Show synthetic cases, paired protocol and blank measurement table, no tools.
5. Repeat key workflows in Codex, showing no project writes.
6. Add the recording URL to Review details. Do not use a simulated recording
   or unit-test report in place of live testing.
