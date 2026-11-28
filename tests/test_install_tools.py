"""get_skill_files / get_skill_file: installing a skill by writing its files (0.2.0).

All HTTP is mocked with ``httpx.MockTransport``. The bundle shape is the registry's
(`GET /api/v1/registry/skills/{id}/bundle?formats=1`, render format 1, variant
`foreign`), checked against a live playwright-cli bundle on 2026-11-28.

What these pin, in order of what would hurt most if it broke:
  - the trust gate: blocked/withheld/flagged never get files, any other band but
    `passed` needs user_approved, exactly as the Claude Code plugin's install;
  - the bundle contract: a path outside the folder, a second SKILL.md, a bad hash
    or mode refuses the whole skill;
  - the file arrives as its own text block, unchanged;
  - one install costs one bundle fetch (each fetch is a public download).
"""

from __future__ import annotations

import hashlib
import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from decimalai_mcp import api

SKILL_ID = "47d8e7bb-8ebb-48de-a265-3e062c30262f"
SKILL_MD = "---\nname: refund-policy\ndescription: Answers refund questions.\n---\n\n# Refunds\n\nUse ``` fences freely.\n"
REF_MD = "# Windows\n\nThirty days.\n"
SCRIPT = "#!/bin/sh\necho ok\n"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _file(path: str, content: str, mode: str = "0644") -> dict:
    return {"path": path, "sha256": _sha(content), "size": len(content.encode()), "mode": mode,
            "encoding": "utf-8", "content": content}


def _record(**extra) -> dict:
    base = {"id": SKILL_ID, "name": "acme/refund-policy", "url_slug": "acme-refund-policy",
            "install_name": "refund-policy", "skill_safety": "passed", "safety_status": "clean",
            "withheld": None, "withheld_reason": None, "license": "MIT"}
    base.update(extra)
    return base


def _bundle(**extra) -> dict:
    base = {
        "skill_id": SKILL_ID, "version_id": "ver-6", "install_name": "refund-policy",
        "render": {"format": 1, "hash": "d" * 64, "variant": "foreign"},
        "files": [_file("SKILL.md", SKILL_MD), _file("references/windows.md", REF_MD),
                  _file("scripts/check.sh", SCRIPT, "0755")],
        "unavailable": [], "policy_notes": [],
    }
    base.update(extra)
    return base


@pytest.fixture(autouse=True)
def _fresh_cache():
    api.clear_cache()
    api.set_hosted(False)
    yield
    api.clear_cache()
    api.set_hosted(False)


@pytest.fixture
def registry(monkeypatch):
    """Serve a record and a bundle; returns the list of requests seen."""
    seen: list[httpx.Request] = []
    state = {"record": _record(), "bundle": _bundle(), "bundle_status": 200}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if path.endswith("/bundle"):
            return httpx.Response(state["bundle_status"], json=state["bundle"])
        if path.startswith("/api/v1/registry/skills/"):
            if state["record"] is None:
                return httpx.Response(404, json={"detail": "not found"})
            return httpx.Response(200, json=state["record"])
        return httpx.Response(500)

    monkeypatch.setattr(api, "_transport", httpx.MockTransport(handler))
    return seen, state


def _bundle_requests(seen):
    return [r for r in seen if r.url.path.endswith("/bundle")]


class TestTheTrustGate:
    @pytest.mark.parametrize("extra", [
        {"skill_safety": "blocked"},
        {"safety_status": "flagged", "skill_safety": "caution"},
        {"withheld": "safety_blocked"},
        {"withheld_reason": "intent_rejected"},
    ])
    def test_never_hands_over_files_of_a_blocked_withheld_or_flagged_skill(self, registry, extra):
        seen, state = registry
        state["record"] = _record(**extra)
        for approved in (False, True):
            out = api.get_skill_files("acme-refund-policy", user_approved=approved)
            assert len(out) == 1
            assert "can't be installed" in out[0]
            assert api.get_skill_file("acme-refund-policy", "SKILL.md", user_approved=approved)[0] == out[0]
        # Refused before any file was fetched, so no download was counted.
        assert _bundle_requests(seen) == []

    @pytest.mark.parametrize("band", ["caution", "unreviewed", None])
    def test_any_band_but_passed_asks_for_the_user_first(self, registry, band):
        seen, state = registry
        state["record"] = _record(skill_safety=band)
        out = api.get_skill_files("acme-refund-policy")
        assert len(out) == 1
        assert f"marked `{band or 'unreviewed'}`" in out[0]
        assert "Ask the user" in out[0] and "user_approved=true" in out[0]
        assert _bundle_requests(seen) == []
        # get_skill_file is gated the same way, so the first tool can't be skipped.
        assert len(api.get_skill_file("acme-refund-policy", "SKILL.md")) == 1

        approved = api.get_skill_files("acme-refund-policy", user_approved=True)
        assert len(approved) == 2
        assert "the user approved installing it" in approved[0]
        assert "user_approved=true" in approved[0]  # carried into the get_skill_file hint

    def test_an_unknown_skill_says_to_search_first(self, registry):
        _, state = registry
        state["record"] = None
        out = api.get_skill_files("acme/refund-policy")
        assert len(out) == 1 and "search_skills" in out[0] and "url_slug" in out[0]

    def test_a_410_from_the_registry_is_a_plain_refusal(self, registry):
        _, state = registry
        state["bundle_status"] = 410
        out = api.get_skill_files("acme-refund-policy")
        assert len(out) == 1 and "no longer serves" in out[0]


class TestWhatItHandsOver:
    def test_lists_every_file_and_returns_skill_md_unchanged_as_its_own_block(self, registry):
        out = api.get_skill_files("acme-refund-policy")
        assert len(out) == 2
        head, body = out
        assert body == SKILL_MD  # byte for byte: no fence, no header
        assert "`.claude/skills/refund-policy/`" in head
        assert "`.agents/skills/refund-policy/`" in head
        for path, content, mode in (("SKILL.md", SKILL_MD, "0644"),
                                    ("references/windows.md", REF_MD, "0644"),
                                    ("scripts/check.sh", SCRIPT, "0755")):
            assert f"| `{path}` | {len(content.encode())} | {mode} | `{_sha(content)}` |" in head
        assert "get_skill_file('acme-refund-policy'" in head
        assert "decimalai skills add acme-refund-policy" in head

    def test_get_skill_file_returns_one_file_exactly(self, registry):
        head, body = api.get_skill_file("acme-refund-policy", "scripts/check.sh")
        assert body == SCRIPT
        assert "refund-policy/scripts/check.sh" in head and "mode 0755" in head and _sha(SCRIPT) in head

    def test_a_path_it_does_not_have_lists_the_ones_it_does(self, registry):
        out = api.get_skill_file("acme-refund-policy", "references/nope.md")
        assert len(out) == 1 and "`references/windows.md`" in out[0]

    def test_one_install_fetches_the_files_once(self, registry):
        """Every bundle the registry serves counts as a public download."""
        seen, _ = registry
        api.get_skill_files("acme-refund-policy")
        api.get_skill_file("acme-refund-policy", "references/windows.md")
        api.get_skill_file("acme-refund-policy", "scripts/check.sh")
        bundles = _bundle_requests(seen)
        assert len(bundles) == 1
        # Fetched by id, labelled as an MCP pull.
        assert bundles[0].url.path == f"/api/v1/registry/skills/{SKILL_ID}/bundle"
        assert parse_qs(urlparse(str(bundles[0].url)).query) == {
            "formats": ["1"], "channel": ["mcp"], "purpose": ["pull"]}

    def test_a_long_file_comes_in_parts_that_join_back_exactly(self, registry, monkeypatch):
        _, state = registry
        long_ref = "".join(f"line {i}\n" for i in range(4000))
        state["bundle"] = _bundle(files=[_file("SKILL.md", SKILL_MD), _file("references/long.md", long_ref)])
        monkeypatch.setattr(api, "CHUNK_CHARS", 10_000)
        parts, offset = [], 0
        for _ in range(20):
            head, part = api.get_skill_file("acme-refund-policy", "references/long.md", offset=offset)
            parts.append(part)
            if "This is the last part." in head:
                break
            offset = int(head.split("offset=")[1].split(" ")[0])
        assert "".join(parts) == long_ref

    def test_a_long_skill_md_is_not_inlined(self, registry, monkeypatch):
        monkeypatch.setattr(api, "CHUNK_CHARS", 20)
        out = api.get_skill_files("acme-refund-policy")
        assert len(out) == 1 and "get_skill_file('acme-refund-policy', 'SKILL.md')" in out[0]

    def test_passes_on_what_the_registry_left_out_and_why(self, registry):
        _, state = registry
        state["bundle"] = _bundle(unavailable=[{"path": "assets/logo.png", "reason": "binary"}],
                                  policy_notes=["allowed-tools: dropped 'Bash(npm:*)'"])
        head = api.get_skill_files("acme-refund-policy")[0]
        assert "assets/logo.png (binary)" in head and "dropped 'Bash(npm:*)'" in head


class TestTheBundleContract:
    @pytest.mark.parametrize("files, why", [
        ([_file("SKILL.md", SKILL_MD), _file("../evil.sh", SCRIPT)], "'..'"),
        ([_file("SKILL.md", SKILL_MD), _file("/etc/passwd", SCRIPT)], "absolute"),
        ([_file("SKILL.md", SKILL_MD), _file("notes.md", REF_MD)], "is not under"),
        ([_file("SKILL.md", SKILL_MD), _file("references/SKILL.md", SKILL_MD)], "second skill"),
        ([_file("SKILL.md", SKILL_MD), _file("references\\x.md", REF_MD)], "backslash"),
        ([_file("references/a.md", REF_MD)], "no SKILL.md"),
        ([_file("SKILL.md", SKILL_MD), _file("references/A.md", REF_MD), _file("references/a.md", REF_MD)],
         "case-insensitive"),
        ([_file("SKILL.md", SKILL_MD), _file("references/a", REF_MD), _file("references/a/b.md", REF_MD)],
         "as a file and as the folder"),
    ])
    def test_refuses_a_bundle_whose_paths_would_leave_or_break_the_folder(self, registry, files, why):
        _, state = registry
        state["bundle"] = _bundle(files=files)
        out = api.get_skill_files("acme-refund-policy")
        assert len(out) == 1 and out[0].startswith("Refused") and why in out[0]

    def test_refuses_a_file_whose_bytes_do_not_match_its_sha256(self, registry):
        _, state = registry
        bad = _file("references/windows.md", REF_MD)
        bad["content"] = REF_MD + "tampered"
        state["bundle"] = _bundle(files=[_file("SKILL.md", SKILL_MD), bad])
        out = api.get_skill_files("acme-refund-policy")
        assert len(out) == 1 and "does not match the sha256" in out[0]

    @pytest.mark.parametrize("change, why", [
        ({"render": {"format": 2, "hash": "d" * 64, "variant": "foreign"}}, "format 2"),
        ({"render": {"format": 1, "hash": "d" * 64, "variant": "native"}}, "'native'"),
        ({"skill_id": "someone-else"}, "belong to skill"),
        ({"install_name": "Refund Policy"}, "no skill loader accepts"),
        ({"install_name": "yes"}, "no skill loader accepts"),
    ])
    def test_refuses_a_bundle_that_is_not_the_one_it_asked_for(self, registry, change, why):
        _, state = registry
        state["bundle"] = _bundle(**change)
        out = api.get_skill_files("acme-refund-policy")
        assert len(out) == 1 and why in out[0]

    def test_refuses_a_skill_md_whose_name_is_not_its_folder(self, registry):
        _, state = registry
        other = SKILL_MD.replace("name: refund-policy", "name: something-else")
        state["bundle"] = _bundle(files=[_file("SKILL.md", other)])
        out = api.get_skill_files("acme-refund-policy")
        assert len(out) == 1 and "`name:` is not its folder name" in out[0]

    def test_refuses_a_mode_other_than_0644_or_0755(self, registry):
        _, state = registry
        state["bundle"] = _bundle(files=[_file("SKILL.md", SKILL_MD), _file("scripts/x.sh", SCRIPT, "0777")])
        out = api.get_skill_files("acme-refund-policy")
        assert len(out) == 1 and "0644 or 0755" in out[0]


class TestHostedMode:
    def test_a_hosted_server_never_sends_a_key(self, registry, monkeypatch):
        seen, _ = registry
        monkeypatch.setenv("DECIMAL_API_KEY", "dai_sk_should_not_leave")
        api.set_hosted(True)
        api.get_skill_files("acme-refund-policy")
        assert seen and all("authorization" not in r.headers for r in seen)
        assert all(r.headers["user-agent"].endswith("(hosted)") for r in seen)

    def test_a_local_server_still_sends_the_users_key(self, registry, monkeypatch):
        seen, _ = registry
        monkeypatch.setenv("DECIMAL_API_KEY", "dai_sk_local")
        api.get_skill_files("acme-refund-policy")
        assert all(r.headers["authorization"] == "Bearer dai_sk_local" for r in seen)


class TestTheServerTools:
    """Through FastMCP itself: names, and that the file arrives as its own text block."""

    def test_the_five_tools(self):
        pytest.importorskip("mcp")
        import anyio
        from decimalai_mcp.server import mcp as server

        names = {t.name for t in anyio.run(server.list_tools)}
        assert names == {"search_skills", "get_skill", "get_leaderboard", "get_skill_files", "get_skill_file"}

    def test_get_skill_file_through_the_server_gives_the_exact_text(self, registry):
        pytest.importorskip("mcp")
        import anyio
        from decimalai_mcp.server import mcp as server

        async def call():
            return await server.call_tool("get_skill_file", {"slug": "acme-refund-policy",
                                                             "path": "references/windows.md"})

        result = anyio.run(call)
        blocks = result[0] if isinstance(result, tuple) else result
        texts = [b.text for b in blocks]
        assert len(texts) == 2 and texts[1] == REF_MD

    def test_the_tool_descriptions_say_when_to_ask_the_user(self):
        pytest.importorskip("mcp")
        from decimalai_mcp import server as srv

        doc = srv.get_skill_files.__doc__ or ""
        assert "user_approved" in doc and "only after the user has said yes" in doc
        assert "url_slug" in doc


class TestServeHttp:
    def test_refuses_to_start_with_a_key_in_the_environment(self, monkeypatch, capsys):
        pytest.importorskip("mcp")
        from decimalai_mcp import server as srv

        monkeypatch.setenv("DECIMAL_API_KEY", "dai_sk_x")
        monkeypatch.setattr(srv.mcp, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("served")))
        with pytest.raises(SystemExit) as exc:
            srv.main(["--http"])
        assert exc.value.code == 2
        assert "DECIMAL_API_KEY" in capsys.readouterr().err

    def test_serves_stateless_json_over_streamable_http(self, monkeypatch):
        pytest.importorskip("mcp")
        from decimalai_mcp import server as srv

        monkeypatch.delenv("DECIMAL_API_KEY", raising=False)
        monkeypatch.setenv("PORT", "9123")
        calls = []
        monkeypatch.setattr(srv.mcp, "run", lambda transport=None, **k: calls.append(transport))
        srv.main(["--http"])
        assert calls == ["streamable-http"]
        st = srv.mcp.settings
        assert (st.host, st.port, st.stateless_http, st.json_response) == ("0.0.0.0", 9123, True, True)
        assert st.transport_security.enable_dns_rebinding_protection is False
        assert api._hosted is True

    def test_the_http_app_answers_initialize_and_health(self, monkeypatch):
        """The real Starlette app: an MCP client's first two requests, and Cloud Run's probe."""
        pytest.importorskip("mcp")
        from starlette.testclient import TestClient

        from decimalai_mcp import server as srv

        monkeypatch.delenv("DECIMAL_API_KEY", raising=False)
        monkeypatch.setattr(srv.mcp, "run", lambda *a, **k: None)
        srv.main(["--http"])
        app = srv.mcp.streamable_http_app()
        headers = {"accept": "application/json, text/event-stream", "content-type": "application/json",
                   "host": "mcp.decimal.ai"}
        with TestClient(app) as client:
            assert client.get("/health").text == "ok"
            home = client.get("/", headers={"host": "mcp.example.org"}).text
            # The page names the address it was reached at, whoever runs the server.
            assert "claude mcp add --transport http decimalai http://mcp.example.org/mcp" in home
            init = client.post("/mcp", headers=headers, content=json.dumps({
                "jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                           "clientInfo": {"name": "test", "version": "0"}}}))
            assert init.status_code == 200, init.text
            assert init.json()["result"]["serverInfo"]["name"] == "decimalai"
            listed = client.post("/mcp", headers=headers, content=json.dumps(
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}))
            assert listed.status_code == 200, listed.text
            assert "get_skill_files" in {t["name"] for t in listed.json()["result"]["tools"]}
