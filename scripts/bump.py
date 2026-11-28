#!/usr/bin/env python3
"""Bump a plugin's version in marketplace.spec.json and sync all host manifests.

Usage: `python3 scripts/bump.py <plugin> <patch|minor|major>`

Updates `marketplace.spec.json`, runs `sync_manifests.sync()` atomically, and
verifies that all five version-bearing manifests agree:

- `marketplace.spec.json`
- `.claude-plugin/marketplace.json`
- `plugins/<plugin>/.claude-plugin/plugin.json`
- `plugins/<plugin>/.codex-plugin/plugin.json`
- `plugins/<plugin>/.antigravity-plugin/plugin.json`

Run `python3 scripts/validate.py` after bumping to confirm consistency.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import sync_manifests

REPO_ROOT = Path(__file__).resolve().parent.parent


def _valid_plugin_names(root: Path = REPO_ROOT) -> list[str]:
    plugins_dir = root / "plugins"
    return sorted(p.name for p in plugins_dir.glob("*") if p.is_dir())


def _parse_version(version: str) -> tuple[int, int, int]:
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", version)
    if not match:
        raise ValueError(f"version {version!r} is not in X.Y.Z form")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def _bump(version: tuple[int, int, int], part: str) -> tuple[int, int, int]:
    major, minor, patch = version
    if part == "patch":
        return major, minor, patch + 1
    if part == "minor":
        return major, minor + 1, 0
    if part == "major":
        return major + 1, 0, 0
    raise ValueError(f"unknown bump part {part!r}")


def _rel(path: Path, root: Path = REPO_ROOT) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except ValueError:
        return str(path)


def _entry_version(data: dict, plugin: str) -> str | None:
    for entry in data.get("plugins", []):
        if isinstance(entry, dict) and entry.get("name") == plugin:
            version = entry.get("version")
            return version if isinstance(version, str) else None
    return None


def bump_plugin(plugin: str, part: str, root: Path = REPO_ROOT) -> tuple[str, str, list[Path]]:
    """Bump `plugin` in `marketplace.spec.json`, sync manifests, and verify agreement."""
    root = root.resolve()
    spec_path = root / "marketplace.spec.json"
    if not spec_path.exists():
        raise ValueError(f"canonical spec not found: {_rel(spec_path, root)}")

    original_spec_text = spec_path.read_text(encoding="utf-8")
    try:
        spec_data = json.loads(original_spec_text)
    except json.JSONDecodeError as error:
        raise ValueError(f"could not parse {_rel(spec_path, root)}: {error}") from error

    target_entry = None
    for entry in spec_data.get("plugins", []):
        if isinstance(entry, dict) and entry.get("name") == plugin:
            target_entry = entry
            break
    if target_entry is None:
        raise ValueError(f"plugin {plugin!r} not found in {_rel(spec_path, root)}")

    old_version = target_entry.get("version")
    if not isinstance(old_version, str):
        raise ValueError(f"{_rel(spec_path, root)} has no string 'version' for {plugin!r}")

    old_tuple = _parse_version(old_version)
    new_tuple = _bump(old_tuple, part)
    new_version = f"{new_tuple[0]}.{new_tuple[1]}.{new_tuple[2]}"

    target_entry["version"] = new_version
    updated_spec_text = json.dumps(spec_data, ensure_ascii=False, indent=2) + "\n"

    # Snapshot files before mutating so any failure leaves the repository untouched.
    spec_path.write_text(updated_spec_text, encoding="utf-8")
    try:
        outputs, errors = sync_manifests.planned_outputs(root)
        if errors:
            formatted = "; ".join(f"{path}: {msg}" for path, msg in errors)
            raise ValueError(f"manifest sync failed: {formatted}")

        backups: dict[Path, str | None] = {}
        for path in outputs:
            backups[path] = path.read_text(encoding="utf-8") if path.exists() else None

        try:
            written = sync_manifests.sync(root)
        except Exception:
            for path, prior in backups.items():
                if prior is None:
                    if path.exists():
                        path.unlink()
                else:
                    path.write_text(prior, encoding="utf-8")
            raise
    except Exception:
        spec_path.write_text(original_spec_text, encoding="utf-8")
        raise

    # Verify all five version-bearing manifests agree and are valid JSON.
    claude_marketplace_path = root / ".claude-plugin" / "marketplace.json"
    claude_plugin_path = root / "plugins" / plugin / ".claude-plugin" / "plugin.json"
    codex_plugin_path = root / "plugins" / plugin / ".codex-plugin" / "plugin.json"
    antigravity_plugin_path = root / "plugins" / plugin / ".antigravity-plugin" / "plugin.json"

    verified_paths = [
        spec_path,
        claude_marketplace_path,
        claude_plugin_path,
        codex_plugin_path,
        antigravity_plugin_path,
    ]
    parsed: dict[Path, dict] = {}
    for path in verified_paths:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(f"{_rel(path, root)} is not valid JSON after bump: {error}") from error
        parsed[path] = data

    versions = {
        _rel(spec_path, root): _entry_version(parsed[spec_path], plugin),
        _rel(claude_marketplace_path, root): _entry_version(parsed[claude_marketplace_path], plugin),
        _rel(claude_plugin_path, root): parsed[claude_plugin_path].get("version"),
        _rel(codex_plugin_path, root): parsed[codex_plugin_path].get("version"),
        _rel(antigravity_plugin_path, root): parsed[antigravity_plugin_path].get("version"),
    }
    if any(version != new_version for version in versions.values()):
        raise ValueError(f"version mismatch after bump: {versions}")

    touched = [spec_path, *[p for p in written if p != spec_path]]
    return old_version, new_version, touched


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print("usage: python3 scripts/bump.py <plugin> <patch|minor|major>", file=sys.stderr)
        return 2

    plugin, part = args[0], args[1]
    valid_names = _valid_plugin_names(REPO_ROOT)
    if plugin not in valid_names:
        print(
            f"error: unknown plugin {plugin!r}. Valid plugins: {', '.join(valid_names)}",
            file=sys.stderr,
        )
        return 2
    if part not in ("patch", "minor", "major"):
        print(
            f"error: unknown bump part {part!r}. Expected patch, minor, or major.",
            file=sys.stderr,
        )
        return 2

    try:
        old_version, new_version, touched = bump_plugin(plugin, part, root=REPO_ROOT)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    print(f"{plugin}: {old_version} -> {new_version}")
    for path in touched:
        print(f"  updated {_rel(path, REPO_ROOT)}")
    print("Run python3 scripts/validate.py to confirm consistency.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
