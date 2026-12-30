#!/usr/bin/env python3
"""Validate repository structure without non-standard Python dependencies."""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "ppt-visual-reconstructor"
MANIFEST = PLUGIN / ".codex-plugin" / "plugin.json"
SKILL = PLUGIN / "skills" / "slidetwin" / "SKILL.md"
LEGACY_SKILL = PLUGIN / "skills" / "ppt-visual-reconstructor" / "SKILL.md"
MARKETPLACE = ROOT / ".agents" / "plugins" / "marketplace.json"
SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")


def fail(message: str) -> None:
    raise AssertionError(message)


def load_json(path: Path) -> object:
    with path.open(encoding="utf-8-sig") as handle:
        return json.load(handle)


def main() -> int:
    required = [
        MANIFEST,
        SKILL,
        LEGACY_SKILL,
        MARKETPLACE,
        ROOT / "LICENSE",
        ROOT / "README.md",
        ROOT / "install.ps1",
        ROOT / "install.sh",
        PLUGIN / ".mcp.json",
        PLUGIN / "scripts" / "mcp-server.mjs",
        PLUGIN / "scripts" / "report.mjs",
        PLUGIN / "scripts" / "safe_output.ps1",
        PLUGIN / "scripts" / "icons.json",
        PLUGIN / "scripts" / "scene_tools.py",
        PLUGIN / "scripts" / "prepare_image_scene.py",
        PLUGIN / "scripts" / "build_powerpoint_from_scene_v1.ps1",
        PLUGIN / "skills" / "ppt-visual-reconstructor" / "references" / "scene-format.md",
        ROOT / "examples" / "image-only-scene-plan.json",
        ROOT / "tests" / "test_prepare_image_scene.py",
        ROOT / "tests" / "test_mcp_server.mjs",
    ]
    for path in required:
        if not path.is_file():
            fail(f"Missing required file: {path.relative_to(ROOT)}")

    manifest = load_json(MANIFEST)
    if not isinstance(manifest, dict):
        fail("plugin.json must contain an object")
    if manifest.get("name") != PLUGIN.name:
        fail("Plugin folder and manifest name must match")
    if not SEMVER.match(str(manifest.get("version", ""))):
        fail("Plugin version must be semantic versioning")
    if manifest.get("license") != "MIT":
        fail("Public preview must declare the MIT license")
    for key in ("description", "author", "skills", "interface"):
        if key not in manifest:
            fail(f"plugin.json is missing {key}")
    if manifest.get("version") != "0.6.0":
        fail("Repository release and plugin manifest must be version 0.6.0")
    if manifest.get("mcpServers") != "./.mcp.json":
        fail("plugin.json must declare the bundled MCP server")

    mcp = load_json(PLUGIN / ".mcp.json")
    server = mcp.get("mcpServers", {}).get("slidetwin-tools", {}) if isinstance(mcp, dict) else {}
    if server.get("command") != "node":
        fail("The slidetwin-tools MCP server must use Node.js")
    if server.get("args") != ["./scripts/mcp-server.mjs"]:
        fail("The slidetwin-tools MCP server entry point is incorrect")

    marketplace = load_json(MARKETPLACE)
    if marketplace.get("name") != "ppt-visual-tools":
        fail("Marketplace name must be ppt-visual-tools")
    if marketplace.get("interface", {}).get("displayName") != "SlideTwin Tools":
        fail("Marketplace display name must be SlideTwin Tools")
    entries = marketplace.get("plugins", []) if isinstance(marketplace, dict) else []
    matching = [entry for entry in entries if entry.get("name") == PLUGIN.name]
    if len(matching) != 1:
        fail("Marketplace must contain exactly one plugin entry")
    if matching[0].get("source", {}).get("path") != "./plugins/ppt-visual-reconstructor":
        fail("Marketplace source path is incorrect")

    skill_text = SKILL.read_text(encoding="utf-8")
    if not skill_text.startswith("---\n"):
        fail("SKILL.md must start with YAML frontmatter")
    frontmatter = skill_text.split("---", 2)[1]
    if "name: slidetwin" not in frontmatter:
        fail("Primary SKILL.md name must be slidetwin")
    if "description:" not in frontmatter:
        fail("SKILL.md must include a description")

    legacy_text = LEGACY_SKILL.read_text(encoding="utf-8")
    legacy_frontmatter = legacy_text.split("---", 2)[1]
    if "name: ppt-visual-reconstructor" not in legacy_frontmatter:
        fail("Legacy Skill alias must remain ppt-visual-reconstructor")

    for path in PLUGIN.rglob("*.py"):
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    powershell_files = [ROOT / "install.ps1", *PLUGIN.rglob("*.ps1")]
    for path in powershell_files:
        try:
            path.read_text(encoding="ascii")
        except UnicodeDecodeError as error:
            fail(f"PowerShell script is not ASCII-only: {path.relative_to(ROOT)} ({error})")

    text_files = [
        *ROOT.glob("*.md"),
        *PLUGIN.rglob("*.md"),
        MANIFEST,
        MARKETPLACE,
    ]
    for path in text_files:
        text = path.read_text(encoding="utf-8-sig")
        if "[TODO:" in text:
            fail(f"Unresolved placeholder in {path.relative_to(ROOT)}")

    print("Repository validation passed")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as error:
        print(f"Validation failed: {error}", file=sys.stderr)
        raise SystemExit(1)
