# DecimalAI Skill Intelligence — OpenAI submission

This is the ChatGPT/Codex edition, separate from the submitted Claude plugin.
It uses the public-catalog-only connector, not the installer MCP server.
No credentials, account access, local execution, skill downloads, or payments.
The five workflows produce conversation-native evidence tables and evaluation
plans; no embedded UI is required.

## Local package and tests

```sh
python -m pytest -q tests
python scripts/package_openai_plugin.py /tmp/decimalai-skill-intelligence-0.1.0.zip
```

The ZIP contains the portable manifest, MCP configuration, icons, five skills,
five positive and three negative reviewer cases, starter prompts, privacy and
terms links, release notes and business contact. Publisher name: DecimalAI LLC
(match against the verified OpenAI business identity).

## Deploy and test

1. Land the task via the normal worktree gate.
2. In the configured DecimalAI GCP project, create the dedicated service account
   `decimalai-registry-mcp` if absent, with no project data/secret grants.
   From the landed MCP repository run
   `direnv exec . bash scripts/deploy_directory_mcp.sh`.
   This creates or updates only the dedicated Cloud Run service, with zero
   minimum and three maximum instances; no changes to the existing installer
   or main API.
3. In Cloud Run custom domain mappings, map registry-mcp.decimal.ai to the
   dedicated service if not already mapped. Apply only the generated DNS
   record in the authoritative Cloudflare zone; wait for valid TLS.
4. Run `python scripts/smoke_directory_mcp.py` using the MCP SDK. This
   checks the real public TLS connection, all three tools, output schemas,
   card, discovery and support.
5. Connect the public MCP endpoint in ChatGPT developer mode and test in
   Codex. Run all eight manifest review cases plus the evaluation planning
   prompt below. Check tool calls and arguments. Do not treat fixtures as
   live evidence.
6. Record the actual ChatGPT/Codex walkthrough and obtain a reviewer-accessible
   recording URL.

## OpenAI portal

Use the verified DecimalAI identity. Upload the ZIP as **With MCP**; do not
create a skills-only listing expecting to add MCP later. Connect the production
HTTPS server with authentication None. The portal generates a domain proof
token. Configure the dedicated service environment variable
`OPENAI_APPS_CHALLENGE` with the exact token. The URL
`https://registry-mcp.decimal.ai/.well-known/openai-apps-challenge` returns 404
until configured, then exact plain text. The token is public domain proof,
not an API credential, and is not packaged. Verify Domain, connect, and scan.

Annotation justifications for all three tools:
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
