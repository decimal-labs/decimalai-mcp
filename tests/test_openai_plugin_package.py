"""Contract tests for the OpenAI portable package and review metadata."""
import importlib.util
import json
import re
import struct
from pathlib import Path
from zipfile import ZipFile

import pytest

REPO = Path(__file__).resolve().parents[1]
ROOT = REPO / "openai-plugin" / "decimalai-skill-intelligence"
pytestmark = pytest.mark.skipif(not ROOT.is_dir(), reason="OpenAI package is not part of the Python sdist")


def test_manifest_and_connector_contract():
    from decimalai_mcp.directory_server import PUBLIC_ENDPOINT

    manifest = json.loads((ROOT / "plugin.json").read_text())
    listing = manifest["extensions"]["com.openai"]["interface"]
    review = manifest["extensions"]["com.openai"]["review"]
    assert manifest["$schema"].endswith("/plugin.schema.json")
    assert re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", manifest["name"])
    assert re.fullmatch(r"\d+\.\d+\.\d+", manifest["version"])
    assert 0 < len(listing["displayName"]) <= 30
    assert 0 < len(listing["shortDescription"]) <= 30
    assert 0 < len(listing["longDescription"]) <= 4000
    assert len(listing["developerName"]) <= 80
    assert len(listing["defaultPrompt"]) <= 3
    assert all(len(p) <= 128 and "@" not in p for p in listing["defaultPrompt"])
    assert all(len(c) <= 120 for c in listing["capabilities"])
    assert all(listing[k].startswith("https://") for k in (
        "websiteURL", "supportURL", "privacyPolicyURL", "termsOfServiceURL"))
    for k in ("composerIcon", "logo"):
        icon = (ROOT / listing[k]).read_bytes()
        assert icon[:8] == b"\x89PNG\r\n\x1a\n"
        width, height = struct.unpack(">II", icon[16:24])
        assert 48 <= width == height <= 4096 and len(icon) < 5 * 1024**2
    assert len(review["test_cases"]["positive"]) == 5
    assert len(review["test_cases"]["negative"]) == 3
    assert review["commerce"] is False
    for case in review["test_cases"]["positive"]:
        assert case["description"] and case["prompt"] and case["expected_behavior"]
        assert set(case["tools_triggered"].split(", ")) <= {
            "search_skill_evidence", "inspect_skill_evidence", "rank_skill_evidence"}
    mcp = json.loads((ROOT / "mcp.json").read_text())
    assert mcp["mcpServers"] == {"decimalai": {
        "type": "streamable-http", "url": PUBLIC_ENDPOINT,
        "extensions": {"com.openai": {"auth": {"type": "none"}}},
    }}


def test_skills_and_deterministic_zip(tmp_path):
    names = {"search", "compare", "recommend", "leaderboard", "evaluation-plan"}
    assert {p.parent.name for p in (ROOT / "skills").glob("*/SKILL.md")} == names
    for name in names:
        skill = (ROOT / "skills" / name / "SKILL.md").read_text()
        assert skill.startswith(f"---\nname: {name}\ndescription: ")
        assert "WebFetch" not in skill and "Claude Code" not in skill
        assert "never send" in skill
    assert "Do not call any tool" in (ROOT / "skills/evaluation-plan/SKILL.md").read_text()
    spec = importlib.util.spec_from_file_location("pack", REPO / "scripts/package_openai_plugin.py")
    pack = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pack)
    first = pack.build(tmp_path / "first.zip")
    second = pack.build(tmp_path / "second.zip")
    assert first.read_bytes() == second.read_bytes()
    with ZipFile(first) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == set(pack.FILES)
        assert all(not p.startswith(".") and ".." not in p.split("/") for p in archive.namelist())
