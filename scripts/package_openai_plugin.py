"""Build the OpenAI submission ZIP by adding its review metadata to the portable plugin."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from package_plugin import ROOT, read_package, write_zip


def build(destination: Path) -> Path:
    files = read_package()
    manifest = json.loads(files["plugin.json"])
    if manifest["name"] != "decimalai-skill-intelligence":
        raise ValueError("Unexpected plugin name")
    metadata = ROOT.parent / "com.openai.json"
    if metadata.is_symlink():
        raise ValueError("Unexpected symlink for OpenAI metadata")
    manifest["extensions"] = {"com.openai": json.loads(metadata.read_bytes())}
    # OpenAI requires explicit auth on the server. The portable MCP schema
    # disallows extensions there, so add it only to the submission archive.
    mcp = json.loads(files["mcp.json"])
    mcp["mcpServers"]["decimalai"]["extensions"] = {"com.openai": {"auth": {"type": "none"}}}
    for filename, data in (("plugin.json", manifest), ("mcp.json", mcp)):
        files[filename] = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode()
    return write_zip(destination, files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(build(args.destination))
