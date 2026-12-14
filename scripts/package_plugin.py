"""Build the portable Agent Plugin for Perplexity Computer from its GitHub folder."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

# Keep the existing public folder URL. Client-specific files live outside it.
ROOT = Path(__file__).resolve().parents[1] / "openai-plugin" / "decimalai-skill-intelligence"
WORKFLOWS = ("search", "compare", "recommend", "leaderboard", "evaluation-plan")
FILES = (
    "plugin.json", "mcp.json", "README.md", "LICENSE", "assets/icon.png",
    *(f"skills/{name}/SKILL.md" for name in WORKFLOWS),
)


def read_package() -> dict[str, bytes]:
    # GitHub imports the whole folder. Don't silently omit an extra file from
    # the ZIP, or follow a symlink that an importer may handle differently.
    if ROOT.is_symlink() or ROOT.parent.is_symlink():
        raise ValueError("Symlinked plugin root")
    files = {}
    for path in ROOT.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"Unexpected symlink: {path}")
        if path.is_dir():
            continue
        relative = path.relative_to(ROOT).as_posix()
        if relative not in FILES or not path.is_file():
            raise ValueError(f"Unexpected package file: {relative}")
        files[relative] = path.read_bytes()
    if missing := set(FILES) - files.keys():
        raise ValueError(f"Missing package files: {sorted(missing)}")
    return files


def validate_perplexity(files: dict[str, bytes]) -> None:
    """Check the upload limits and reject configurations Computer can silently skip."""
    import yaml  # PyYAML from the dev extra, never a plugin runtime dependency

    if len(files) > 1000 or sum(map(len, files.values())) > 20_000_000 or len(WORKFLOWS) > 32:
        raise ValueError("Perplexity plugin size or count limit exceeded")
    manifest = json.loads(files["plugin.json"])
    description = manifest.get("description", "")
    if (manifest.get("name") != ROOT.name or not isinstance(description, str)
            or len(description) > 1024 or "mcpServers" in manifest or "extensions" in manifest):
        raise ValueError("Invalid portable plugin manifest")
    # Exactly one public remote. In particular, no fixed headers, variable
    # placeholders, local commands or OpenAI-only authentication extension.
    if json.loads(files["mcp.json"]) != {
        "$schema": "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json",
        "mcpServers": {"decimalai": {"type": "streamable-http", "url": "https://api.decimal.ai/mcp"}},
    }:
        raise ValueError("Expected only the anonymous DecimalAI Streamable HTTP connector")
    for name in WORKFLOWS:
        text = files[f"skills/{name}/SKILL.md"].decode("utf-8")
        header, _, body = text.removeprefix("---\n").partition("\n---\n")
        frontmatter = yaml.safe_load(header)
        if (not text.startswith("---\n") or not body.strip() or not isinstance(frontmatter, dict)
                or frontmatter.get("name") != name or not isinstance(frontmatter.get("description"), str)
                or not frontmatter["description"].strip()):
            raise ValueError(f"Invalid SKILL.md for {name}")


def write_zip(destination: Path, files: dict[str, bytes]) -> Path:
    destination = destination.resolve()
    if destination.is_relative_to(ROOT) or destination.suffix.lower() != ".zip":
        raise ValueError("Choose a .zip destination outside the plugin folder")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(destination, "w", compression=ZIP_DEFLATED) as archive:
        for relative in sorted(FILES):
            info = ZipInfo(relative, date_time=(2026, 12, 3, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, files[relative])
    return destination


def build(destination: Path) -> Path:
    files = read_package()
    validate_perplexity(files)
    return write_zip(destination, files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(build(args.destination))
