"""Perplexity must get the same reviewed files from GitHub and ZIP upload."""
import importlib.util
import json
import shutil
from pathlib import Path
from zipfile import ZipFile

import pytest

REPO = Path(__file__).resolve().parents[1]
ROOT = REPO / "openai-plugin" / "decimalai-skill-intelligence"
pytestmark = pytest.mark.skipif(not ROOT.is_dir(), reason="Plugins are not part of the Python sdist")


@pytest.fixture
def package():
    spec = importlib.util.spec_from_file_location("pack", REPO / "scripts/package_plugin.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_upload_matches_github_folder(package, tmp_path):
    from decimalai_mcp.directory_server import PUBLIC_ENDPOINT

    first = package.build(tmp_path / "perplexity.zip")
    assert first.read_bytes() == package.build(tmp_path / "repeat.zip").read_bytes()
    with ZipFile(first) as archive:
        assert archive.testzip() is None
        assert sorted(archive.namelist()) == sorted(
            p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*") if p.is_file()
        )
        for name in archive.namelist():
            assert archive.read(name) == (ROOT / name).read_bytes()
        manifest = json.loads(archive.read("plugin.json"))
        assert manifest["$schema"] == "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
        assert manifest["name"] == "decimalai-skill-intelligence"
        assert "extensions" not in manifest
        assert json.loads(archive.read("mcp.json"))["mcpServers"] == {
            "decimalai": {"type": "streamable-http", "url": PUBLIC_ENDPOINT}
        }
        assert {p.split("/")[1] for p in archive.namelist() if p.startswith("skills/")} == {
            "search", "compare", "recommend", "leaderboard", "evaluation-plan",
        }


@pytest.mark.parametrize("change", [
    {"headers": {"X-Example": "fixed"}}, {"type": "stdio"}, {"url": "https://${HOST}/mcp"},
    {"extensions": {"com.openai": {"auth": {"type": "none"}}}},
])
def test_rejects_skipped_or_nonportable_servers(package, change):
    files = package.read_package()
    config = json.loads(files["mcp.json"])
    config["mcpServers"]["decimalai"].update(change)
    files["mcp.json"] = json.dumps(config).encode()
    with pytest.raises(ValueError, match="connector"):
        package.validate_perplexity(files)


@pytest.mark.parametrize("name,content", [
    ("plugin.json", json.dumps({"name": ROOT.name, "description": "x" * 1025}).encode()),
    ("skills/search/SKILL.md", b"---\nname: search\n---\nBody"),
    ("skills/search/SKILL.md", b"---\nname: wrong\ndescription: Example\n---\nBody"),
    ("README.md", b"x" * 20_000_001),
])
def test_rejects_invalid_upload(package, name, content):
    files = package.read_package()
    files[name] = content
    with pytest.raises(ValueError):
        package.validate_perplexity(files)


def test_rejects_github_only_files_and_symlinks(package, tmp_path):
    root = tmp_path / ROOT.name
    shutil.copytree(ROOT, root)
    package.ROOT = root
    extra = root / ".env"
    extra.write_text("example")
    destination = tmp_path / "upload.zip"
    with pytest.raises(ValueError, match="Unexpected package file"):
        package.build(destination)
    extra.unlink()
    (root / "assets").rename(tmp_path / "assets")
    (root / "assets").symlink_to(tmp_path / "assets", target_is_directory=True)
    with pytest.raises(ValueError, match="symlink"):
        package.build(destination)
    assert not destination.exists()
