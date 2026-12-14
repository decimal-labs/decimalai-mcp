"""The Gemini bundle is a data-only extension of the public connector."""

import json
import re
import struct
from pathlib import Path

import pytest

from decimalai_mcp.directory_server import PUBLIC_ENDPOINT

REPO = Path(__file__).resolve().parents[1]
NAME = "decimalai-skill-intelligence"
ROOT = REPO / "gemini-extension" / NAME
OPENAI = REPO / "openai-plugin" / NAME
pytestmark = pytest.mark.skipif(not (REPO / "pyproject.toml").exists() or not (REPO / "scripts").exists(),
                                reason="Distribution assets are excluded from the Python sdist")
TOOLS = {"search_skill_evidence", "inspect_skill_evidence", "rank_skill_evidence", "list_packs", "inspect_pack"}


def test_extension_is_just_scoped_instructions_and_anonymous_public_http():
    manifest = json.loads((ROOT / "gemini-extension.json").read_text())
    assert set(manifest) == {"name", "version", "description", "contextFileName", "mcpServers"}
    assert manifest["name"] == NAME
    assert re.fullmatch(r"\d+\.\d+\.\d+", manifest["version"])
    assert manifest["contextFileName"] == "GEMINI.md"
    server = manifest["mcpServers"]["decimalai"]
    assert set(server["includeTools"]) == TOOLS
    assert manifest["mcpServers"] == {"decimalai": {"httpUrl": PUBLIC_ENDPOINT, "includeTools": server["includeTools"]}}
    context = (ROOT / "GEMINI.md").read_text()
    for guard in (PUBLIC_ENDPOINT, "non-confidential", "private", "Never download", "percentage points",
                  "regressions", "provisional", "evidence_url", "never fall back"):
        assert guard.lower() in context.lower()
    expected = {"gemini-extension.json", "README.md", "LICENSE", "GEMINI.md"}
    expected.update(f"skills/decimalai-{p.parent.name}/SKILL.md" for p in (OPENAI / "skills").glob("*/SKILL.md"))
    assert {p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*") if p.is_file()} == expected
    assert not any(p.is_symlink() for p in ROOT.rglob("*"))


def test_workflows_expose_all_five_tools_and_keep_planning_offline():
    uses = {
        "search": TOOLS - {"rank_skill_evidence"},
        "compare": {"search_skill_evidence", "inspect_skill_evidence"},
        "recommend": {"search_skill_evidence"},
        "leaderboard": {"rank_skill_evidence"},
        "evaluation-plan": set(),
    }
    for workflow, expected in uses.items():
        name = f"decimalai-{workflow}"
        skill = (ROOT / "skills" / name / "SKILL.md").read_text()
        assert re.match(rf"---\nname: {name}\ndescription: [^\n]+\n---\n", skill)
        assert {tool for tool in TOOLS if f"`{tool}`" in skill} == expected
    plan = (ROOT / "skills/decimalai-evaluation-plan/SKILL.md").read_text()
    assert "no tools, including MCP" in plan and "blank" in plan and "regressions" in plan


def test_google_listing_fields_and_icon():
    packet = (REPO / "GEMINI_DIRECTORY.md").read_text()
    description = packet.split("| Description | ")[1].split(" |")[0]
    assert 0 < len(description.split()) < 30
    capabilities, prompts = re.findall(r"```text\n(.*?)\n```", packet, re.S)
    assert len(capabilities.splitlines()) >= 3
    assert len(prompts.splitlines()) >= 3
    title = "DecimalAI Skill Intelligence"
    assert sum(p.startswith("@" + title) for p in prompts.splitlines()) >= 2
    assert any(title in p and not p.startswith("@") for p in prompts.splitlines())
    icon = (OPENAI / "assets/icon.png").read_bytes()
    assert icon[:8] == b"\x89PNG\r\n\x1a\n" and len(icon) < 1024**2
    assert struct.unpack(">II", icon[16:24]) == (512, 512)
