# DecimalAI Skill Intelligence for Gemini CLI

Ask which agent skills improved results on published benchmarks, check the
underlying evidence or plan a paired evaluation. The extension adds five
[Gemini CLI skills](https://geminicli.com/docs/cli/using-agent-skills/),
scoped guidance and one remote MCP connection. No local executable or hook.

## Install

Use Node.js 20+, Git and a [configured Gemini CLI](https://geminicli.com/docs/get-started/authentication/).
Use your own Gemini API key or authorized Vertex AI access for model calls.
Google's [consumer login retirement](https://developers.google.com/gemini-code-assist/docs/deprecations/code-assist-individuals)
also applies to CLI. Model usage can cost money.

```sh
npm install -g @google/gemini-cli
git clone --depth 1 https://github.com/decimal-labs/decimalai-mcp.git
gemini extensions install ./decimalai-mcp/gemini-extension/decimalai-skill-intelligence
gemini extensions list
gemini skills list
gemini mcp list
```

If you already have this directory, install it with `gemini extensions install .`
from here. Inspect the files before granting folder trust or approving the
extension. Confirm all five `decimalai-*` skills are enabled. Verify the server
named `decimalai` connects to `https://api.decimal.ai/mcp` via HTTP. A server
with that name in your own settings overrides the extension. Start a fresh
`gemini` session and check `/mcp` and `/skills list`.

| Skill | Try asking |
| --- | --- |
| decimalai-search | Find Python testing skills and inspect the first relevant result. |
| decimalai-search | List role packs and show the starter evidence for the AI engineer pack. |
| decimalai-compare | Compare documentation writing skills by lift and regressions. |
| decimalai-recommend | Shortlist summarization skills for Gemini 3.5 Flash and flag missing exact-model evidence. |
| decimalai-leaderboard | Show the first eligible ranks by token efficiency. |
| decimalai-evaluation-plan | Plan a paired test for a release note summarizer with synthetic cases and blank results. |

Review skill activations and tool arguments. The first four workflows use
public catalog data. Planning runs in conversation with no lookups. Evidence
links, sample sizes and limitations matter. A passed review never guarantees
safety. This extension cannot install or run catalog skills.

DecimalAI requires no credentials. Send generic topics and public slugs only.
Request logs can contain topics and IP addresses for up to 90 days. Your
Gemini conversation is subject to Google's own settings. Guidance cannot
restrict other tools you enable in the CLI.

[Privacy](https://app.decimal.ai/privacy) · [Terms](https://app.decimal.ai/terms) ·
[Support](mailto:hello@decimal.ai) · [Gemini guide](https://docs.decimal.ai/guides/gemini)

To remove it, run `gemini extensions uninstall decimalai-skill-intelligence`.
To refresh a local copy, pull the reviewed changes in the clone, uninstall,
then install from the same subdirectory again.
