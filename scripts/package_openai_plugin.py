"""Build a deterministic ZIP containing only the reviewed distribution files."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1] / "openai-plugin" / "decimalai-skill-intelligence"
WORKFLOWS = ("search", "compare", "recommend", "leaderboard", "evaluation-plan")
FILES = (
    "plugin.json", "mcp.json", "README.md", "LICENSE", "assets/icon.png",
    *(f"skills/{name}/SKILL.md" for name in WORKFLOWS),
)


def build(destination: Path) -> Path:
    destination = destination.resolve()
    manifest = json.loads((ROOT / "plugin.json").read_text())
    assert manifest["name"] == "decimalai-skill-intelligence"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(destination, "w", compression=ZIP_DEFLATED) as archive:
        for relative in sorted(FILES):
            path = ROOT / relative
            if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(ROOT.resolve()):
                raise ValueError(f"Unexpected package file: {relative}")
            info = ZipInfo(relative, date_time=(2026, 12, 3, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes())
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(build(args.destination))
