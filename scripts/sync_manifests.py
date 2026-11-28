#!/usr/bin/env python3
"""Generate and verify host manifests, openai.yaml files, and README catalogs.

Reads the canonical `marketplace.spec.json` and the skills/agents on disk, then
projects them onto:

1. `.claude-plugin/marketplace.json`
2. `.agents/plugins/marketplace.json`
3. `.agents/plugins.json`
4. `plugins/<plugin>/.claude-plugin/plugin.json`
5. `plugins/<plugin>/.codex-plugin/plugin.json`
6. `plugins/<plugin>/.antigravity-plugin/plugin.json`
7. `plugins/<plugin>/skills/<skill>/agents/openai.yaml`
8. `README.md` catalog counts and tables (between `BEGIN_CATALOG` / `END_CATALOG` markers)

Usage:
  python3 scripts/sync_manifests.py
  python3 scripts/sync_manifests.py --check
  python3 scripts/sync_manifests.py --build-antigravity-marketplace out.json --archive-spec archives.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent

CLAUDE_MARKETPLACE_SCHEMA = "https://json.schemastore.org/claude-code-marketplace.json"
CLAUDE_PLUGIN_SCHEMA = "https://json.schemastore.org/claude-code-plugin-manifest.json"
ANTIGRAVITY_PLUGIN_SCHEMA = "https://antigravity.google/schemas/v1/plugin.json"

ANTIGRAVITY_PLUGIN_ALLOWED_KEYS = frozenset({
    "$schema",
    "name",
    "displayName",
    "description",
    "version",
    "suggestedPrompts",
    "author",
    "homepage",
    "repository",
    "license",
    "keywords",
})
ANTIGRAVITY_AUTHOR_ALLOWED_KEYS = frozenset({"name", "email", "url"})
MAX_ANTIGRAVITY_SUGGESTED_PROMPTS = 3

_TITLE_ACRONYMS = {
    "api": "API",
    "apis": "APIs",
    "ios": "iOS",
    "ipados": "iPadOS",
    "macos": "macOS",
    "tvos": "tvOS",
    "watchos": "watchOS",
    "visionos": "visionOS",
    "ui": "UI",
    "uikit": "UIKit",
    "swiftui": "SwiftUI",
    "docc": "DocC",
    "mcp": "MCP",
    "pr": "PR",
    "ci": "CI",
    "sdk": "SDK",
}

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def _rel(path: Path, root: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except ValueError:
        return str(path)


def _format_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def load_spec(root: Path = REPO_ROOT) -> dict[str, Any]:
    spec_path = root / "marketplace.spec.json"
    if not spec_path.exists():
        raise ValueError(f"canonical spec does not exist: {_rel(spec_path, root)}")
    try:
        data = json.loads(spec_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"invalid JSON in {_rel(spec_path, root)}: {error}") from error
    if not isinstance(data, dict):
        raise ValueError(f"{_rel(spec_path, root)} must be a JSON object")
    plugins = data.get("plugins")
    if not isinstance(plugins, list) or not plugins:
        raise ValueError(f"{_rel(spec_path, root)} must define a non-empty 'plugins' list")
    return data


def _author_fields(author: dict[str, Any], *, include_url: bool) -> dict[str, str]:
    result: dict[str, str] = {}
    for key in ("name", "email", "url"):
        if key == "url" and not include_url:
            continue
        value = author.get(key)
        if isinstance(value, str) and value:
            result[key] = value
    return result


def render_claude_marketplace(spec: dict[str, Any]) -> dict[str, Any]:
    plugins_out: list[dict[str, Any]] = []
    for plugin in spec["plugins"]:
        entry: dict[str, Any] = {
            "name": plugin["name"],
            "source": plugin["source"],
            "displayName": plugin["displayName"],
            "description": plugin["description"],
            "version": plugin["version"],
            "author": _author_fields(plugin["author"], include_url=False),
            "homepage": plugin.get("homepage", spec.get("homepage", "")),
            "repository": plugin.get("repository", spec.get("repository", "")),
            "keywords": list(plugin.get("keywords", [])),
        }
        if "category" in plugin:
            entry["category"] = plugin["category"]
        license_id = plugin.get("license", spec.get("license", ""))
        if isinstance(license_id, str) and license_id:
            entry["license"] = license_id
        plugins_out.append(entry)
    return {
        "$schema": CLAUDE_MARKETPLACE_SCHEMA,
        "name": spec["name"],
        "owner": _author_fields(spec["owner"], include_url=False),
        "description": spec["description"],
        "plugins": plugins_out,
    }


def render_codex_marketplace(spec: dict[str, Any]) -> dict[str, Any]:
    plugins_out: list[dict[str, Any]] = []
    for plugin in spec["plugins"]:
        codex_cfg = plugin.get("codex", {})
        policy = codex_cfg.get(
            "policy",
            {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
        )
        category = codex_cfg.get(
            "category",
            str(plugin.get("category", "Productivity")).title(),
        )
        plugins_out.append({
            "name": plugin["name"],
            "source": {
                "source": "local",
                "path": plugin["source"],
            },
            "policy": dict(policy),
            "category": category,
        })
    return {
        "name": spec["name"],
        "interface": {
            "displayName": spec["displayName"],
        },
        "plugins": plugins_out,
    }


def render_antigravity_workspace_plugins(spec: dict[str, Any]) -> dict[str, Any]:
    entries = spec.get("antigravityWorkspaceEntries")
    if isinstance(entries, list) and entries:
        return {"entries": [dict(entry) for entry in entries]}
    return {"entries": [{"path": "plugins"}]}


def render_claude_plugin(plugin: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "$schema": CLAUDE_PLUGIN_SCHEMA,
        "name": plugin["name"],
        "displayName": plugin["displayName"],
        "version": plugin["version"],
        "description": plugin["description"],
        "author": _author_fields(plugin["author"], include_url=True),
        "homepage": plugin.get("homepage", spec.get("homepage", "")),
        "repository": plugin.get("repository", spec.get("repository", "")),
        "keywords": list(plugin.get("keywords", [])),
    }
    license_id = plugin.get("license", spec.get("license", ""))
    if isinstance(license_id, str) and license_id:
        out["license"] = license_id
    return out


def render_codex_plugin(plugin: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    codex_cfg = plugin.get("codex", {})
    category = codex_cfg.get(
        "category",
        str(plugin.get("category", "Productivity")).title(),
    )
    out: dict[str, Any] = {
        "name": plugin["name"],
        "version": plugin["version"],
        "description": plugin["description"],
        "author": _author_fields(plugin["author"], include_url=True),
        "homepage": plugin.get("homepage", spec.get("homepage", "")),
        "repository": plugin.get("repository", spec.get("repository", "")),
        "keywords": list(plugin.get("keywords", [])),
    }
    license_id = plugin.get("license", spec.get("license", ""))
    if isinstance(license_id, str) and license_id:
        out["license"] = license_id
    skills_path = codex_cfg.get("skills")
    if isinstance(skills_path, str) and skills_path:
        out["skills"] = skills_path
    out["interface"] = {
        "displayName": plugin["displayName"],
        "shortDescription": plugin["description"],
        "longDescription": plugin["description"],
        "developerName": plugin["author"]["name"],
        "category": category,
        "capabilities": list(codex_cfg.get("capabilities", ["Interactive", "Write"])),
        "defaultPrompt": list(codex_cfg.get("defaultPrompt", [])),
    }
    return out


def render_antigravity_plugin(plugin: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    antigravity_cfg = plugin.get("antigravity", {})
    suggested_prompts = list(antigravity_cfg.get("suggestedPrompts", []))
    if len(suggested_prompts) > MAX_ANTIGRAVITY_SUGGESTED_PROMPTS:
        raise ValueError(
            f"{plugin['name']}: antigravity.suggestedPrompts has {len(suggested_prompts)} "
            f"entries; maximum is {MAX_ANTIGRAVITY_SUGGESTED_PROMPTS}"
        )

    out: dict[str, Any] = {
        "$schema": ANTIGRAVITY_PLUGIN_SCHEMA,
        "name": plugin["name"],
        "displayName": plugin["displayName"],
        "description": plugin["description"],
        "version": plugin["version"],
    }
    if suggested_prompts:
        out["suggestedPrompts"] = suggested_prompts
    author = _author_fields(plugin["author"], include_url=True)
    if author:
        out["author"] = author
    homepage = plugin.get("homepage", spec.get("homepage", ""))
    if homepage:
        out["homepage"] = homepage
    repository = plugin.get("repository", spec.get("repository", ""))
    if repository:
        out["repository"] = repository
    license_id = plugin.get("license", spec.get("license", ""))
    if isinstance(license_id, str) and license_id:
        out["license"] = license_id
    keywords = list(plugin.get("keywords", []))
    if keywords:
        out["keywords"] = keywords

    unknown_keys = set(out) - ANTIGRAVITY_PLUGIN_ALLOWED_KEYS
    if unknown_keys:
        raise ValueError(
            f"{plugin['name']}: unexpected Antigravity plugin keys: {sorted(unknown_keys)}"
        )
    if "author" in out:
        unknown_author_keys = set(out["author"]) - ANTIGRAVITY_AUTHOR_ALLOWED_KEYS
        if unknown_author_keys:
            raise ValueError(
                f"{plugin['name']}: unexpected Antigravity author keys: "
                f"{sorted(unknown_author_keys)}"
            )
    return out


def build_antigravity_marketplace(
    spec: dict[str, Any], archive_spec: dict[str, Any]
) -> dict[str, Any]:
    """Build Antigravity's hosted archive marketplace.json schema."""
    if not isinstance(archive_spec, dict):
        raise ValueError("archive spec must be a JSON object")
    archives = archive_spec.get("plugins", archive_spec)
    if not isinstance(archives, dict):
        raise ValueError("archive spec 'plugins' must be a JSON object mapping plugin names")

    plugins_out: list[dict[str, Any]] = []
    for plugin in spec["plugins"]:
        name = plugin["name"]
        entry = archives.get(name)
        if not isinstance(entry, dict):
            raise ValueError(f"archive spec is missing plugin entry for {name!r}")
        url = entry.get("url")
        sha256 = entry.get("sha256")
        if not isinstance(url, str) or not url.startswith("https://"):
            raise ValueError(
                f"archive spec for {name!r} requires an https:// 'url', got {url!r}"
            )
        if not isinstance(sha256, str) or not _SHA256_RE.match(sha256):
            raise ValueError(
                f"archive spec for {name!r} requires a 64-hex-char 'sha256', got {sha256!r}"
            )
        plugins_out.append({
            "name": name,
            "source": {
                "type": "archive",
                "url": url,
                "sha256": sha256.lower(),
            },
        })

    return {
        "name": spec["name"],
        "plugins": plugins_out,
    }


def _decode_yaml_scalar(raw: str) -> str:
    value = raw.strip()
    if value.startswith('"'):
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError:
            decoded = value[1:-1] if value.endswith('"') else value[1:]
        return decoded if isinstance(decoded, str) else value
    if len(value) >= 2 and value[0] == "'" and value[-1] == "'":
        return value[1:-1].replace("''", "'")
    return re.split(r"(?:^|\s+)#", value, maxsplit=1)[0].rstrip()


def _read_markdown_frontmatter_description(path: Path) -> str:
    if not path.exists():
        return ""
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != "---":
        return ""
    for line in lines[1:]:
        if line.strip() == "---":
            break
        match = re.match(r"^description:\s*(.*)$", line)
        if match:
            return _decode_yaml_scalar(match.group(1))
    return ""


def _default_display_name(skill_name: str) -> str:
    words = []
    for part in skill_name.split("-"):
        lower = part.lower()
        words.append(_TITLE_ACRONYMS.get(lower, part.capitalize()))
    return " ".join(words)


def _first_sentence(text: str) -> str:
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return ""
    sentence = cleaned.split(". ", 1)[0].strip()
    if sentence and not sentence.endswith((".", "!", "?")):
        sentence += "."
    return sentence


def _default_short_description(skill_name: str, description: str) -> str:
    sentence = _first_sentence(description).rstrip(".")
    if sentence:
        if len(sentence) <= 68:
            return sentence
        truncated = sentence[:65].rsplit(" ", 1)[0].rstrip(",;:")
        return truncated or sentence[:65]
    return _default_display_name(skill_name)


def _default_prompt(skill_name: str, description: str) -> str:
    sentence = _first_sentence(description)
    if sentence:
        lead = sentence[0].lower() + sentence[1:] if len(sentence) > 1 else sentence.lower()
        return f"Use ${skill_name} to {lead}"
    return f"Use ${skill_name} for this task."


def _split_yaml_sections(text: str) -> tuple[list[str], list[tuple[str, list[str]]]]:
    preamble: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    current_key: str | None = None
    current_lines: list[str] = []
    for line in text.splitlines():
        match = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if match and not line.startswith((" ", "\t")):
            if current_key is not None:
                sections.append((current_key, current_lines))
            current_key = match.group(1)
            current_lines = [line]
        elif current_key is None:
            preamble.append(line)
        else:
            current_lines.append(line)
    if current_key is not None:
        sections.append((current_key, current_lines))
    return preamble, sections


def _parse_interface_section(section_lines: list[str]) -> tuple[dict[str, str], list[str]]:
    values: dict[str, str] = {}
    extra_lines: list[str] = []
    for line in section_lines[1:]:
        match = re.match(r"^\s+([A-Za-z0-9_-]+):\s*(.*)$", line)
        if match and match.group(1) in ("display_name", "short_description", "default_prompt"):
            values[match.group(1)] = _decode_yaml_scalar(match.group(2))
        elif line.strip():
            extra_lines.append(line)
    return values, extra_lines


def render_openai_yaml(skill_dir: Path, existing_text: str | None = None) -> str:
    """Normalize or generate `agents/openai.yaml` while preserving custom sections."""
    skill_name = skill_dir.name
    description = _read_markdown_frontmatter_description(skill_dir / "SKILL.md")

    preamble: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    if existing_text is not None:
        preamble, sections = _split_yaml_sections(existing_text)

    interface_values: dict[str, str] = {}
    interface_extras: list[str] = []
    other_sections: list[tuple[str, list[str]]] = []
    interface_index: int | None = None

    for idx, (key, lines) in enumerate(sections):
        if key == "interface" and interface_index is None:
            interface_index = idx
            interface_values, interface_extras = _parse_interface_section(lines)
        else:
            other_sections.append((key, lines))

    display_name = interface_values.get("display_name") or _default_display_name(skill_name)
    short_description = interface_values.get("short_description") or _default_short_description(
        skill_name, description
    )
    default_prompt = interface_values.get("default_prompt") or _default_prompt(
        skill_name, description
    )
    if f"${skill_name}" not in default_prompt:
        default_prompt = f"Use ${skill_name}: {default_prompt}"

    interface_lines = [
        "interface:",
        f"  display_name: {json.dumps(display_name, ensure_ascii=False)}",
        f"  short_description: {json.dumps(short_description, ensure_ascii=False)}",
        f"  default_prompt: {json.dumps(default_prompt, ensure_ascii=False)}",
        *interface_extras,
    ]

    output_lines: list[str] = list(preamble)
    if interface_index is None:
        output_lines.extend(interface_lines)
        for _key, lines in other_sections:
            output_lines.extend(lines)
    else:
        other_iter = iter(other_sections)
        for idx in range(len(sections)):
            if idx == interface_index:
                output_lines.extend(interface_lines)
            else:
                _key, lines = next(other_iter)
                output_lines.extend(lines)

    while output_lines and output_lines[-1] == "":
        output_lines.pop()
    return "\n".join(output_lines) + "\n"


def _plural(count: int, singular: str, plural: str) -> str:
    return f"{count} {singular}" if count == 1 else f"{count} {plural}"


def _skill_purpose(plugin_spec: dict[str, Any], skill_dir: Path, openai_text: str) -> str:
    readme_cfg = plugin_spec.get("readme", {})
    configured = readme_cfg.get("skills", {}).get(skill_dir.name)
    if isinstance(configured, str) and configured.strip():
        return configured.strip()
    _, sections = _split_yaml_sections(openai_text)
    for key, lines in sections:
        if key == "interface":
            values, _ = _parse_interface_section(lines)
            short_desc = values.get("short_description", "").strip()
            if short_desc:
                return short_desc if short_desc.endswith((".", "!", "?")) else f"{short_desc}."
    description = _read_markdown_frontmatter_description(skill_dir / "SKILL.md")
    return _first_sentence(description) or _default_display_name(skill_dir.name)


def _agent_purpose(plugin_spec: dict[str, Any], agent_md: Path) -> str:
    readme_cfg = plugin_spec.get("readme", {})
    configured = readme_cfg.get("agents", {}).get(agent_md.stem)
    if isinstance(configured, str) and configured.strip():
        return configured.strip()
    description = _read_markdown_frontmatter_description(agent_md)
    return _first_sentence(description) or agent_md.stem


def _replace_marker_block(
    text: str, marker_id: str, replacement: str, *, inline: bool = False
) -> tuple[str, str | None]:
    begin = f"<!-- BEGIN_CATALOG:{marker_id} -->"
    end = f"<!-- END_CATALOG:{marker_id} -->"
    pattern = re.compile(re.escape(begin) + r".*?" + re.escape(end), re.DOTALL)
    matches = list(pattern.finditer(text))
    if len(matches) != 1:
        return text, f"README.md must contain exactly one {begin} ... {end} marker pair (found {len(matches)})"
    body = f"{begin}{replacement}{end}" if inline else f"{begin}\n{replacement}\n{end}"
    return pattern.sub(lambda _match: body, text, count=1), None


def _iter_plugin_skills(plugin_dir: Path) -> list[Path]:
    skills_dir = plugin_dir / "skills"
    if not skills_dir.is_dir():
        return []
    return [
        skill_dir
        for skill_dir in sorted(skills_dir.glob("*"))
        if skill_dir.is_dir() and any(skill_dir.iterdir())
    ]


def _iter_plugin_agents(plugin_dir: Path) -> list[Path]:
    agents_dir = plugin_dir / "agents"
    if not agents_dir.is_dir():
        return []
    return sorted(agents_dir.glob("*.md"))


def render_readme(
    readme_text: str,
    spec: dict[str, Any],
    root: Path = REPO_ROOT,
    openai_by_skill: dict[Path, str] | None = None,
) -> tuple[str, list[str]]:
    """Update README catalog count lines and tables between marker comments."""
    errors: list[str] = []
    updated = readme_text
    total_skills = 0
    total_agents = 0

    for plugin in spec["plugins"]:
        plugin_name = plugin["name"]
        plugin_dir = (root / plugin["source"]).resolve()
        skills = _iter_plugin_skills(plugin_dir)
        agents = _iter_plugin_agents(plugin_dir)
        total_skills += len(skills)
        total_agents += len(agents)

        if agents:
            summary_line = (
                f"The `{plugin_name}` plugin contains "
                f"{_plural(len(skills), 'skill', 'skills')} and "
                f"{_plural(len(agents), 'reviewer definition', 'reviewer definitions')}."
            )
        else:
            summary_line = (
                f"The `{plugin_name}` plugin contains "
                f"{_plural(len(skills), 'skill', 'skills')}."
            )
        updated, err = _replace_marker_block(
            updated, f"{plugin_name}:summary", summary_line, inline=False
        )
        if err:
            errors.append(err)

        skill_rows = ["| Skill | Purpose |", "| :---- | :------ |"]
        for skill_dir in skills:
            openai_path = skill_dir / "agents" / "openai.yaml"
            openai_text = (
                openai_by_skill[openai_path]
                if openai_by_skill and openai_path in openai_by_skill
                else (openai_path.read_text(encoding="utf-8") if openai_path.exists() else "")
            )
            purpose = _skill_purpose(plugin, skill_dir, openai_text)
            rel_link = f"plugins/{plugin_name}/skills/{skill_dir.name}/SKILL.md"
            skill_rows.append(f"| `{skill_dir.name}` | [{purpose}]({rel_link}) |")
        updated, err = _replace_marker_block(
            updated, f"{plugin_name}:skills", "\n".join(skill_rows), inline=False
        )
        if err:
            errors.append(err)

        agents_marker = f"<!-- BEGIN_CATALOG:{plugin_name}:agents -->"
        if agents or agents_marker in updated:
            agent_rows = ["| Agent | Purpose |", "| :---- | :------ |"]
            for agent_md in agents:
                purpose = _agent_purpose(plugin, agent_md)
                rel_link = f"plugins/{plugin_name}/agents/{agent_md.name}"
                agent_rows.append(f"| `{agent_md.stem}` | [{purpose}]({rel_link}) |")
            updated, err = _replace_marker_block(
                updated, f"{plugin_name}:agents", "\n".join(agent_rows), inline=False
            )
            if err:
                errors.append(err)

    total_text = (
        f"{_plural(total_skills, 'skill', 'skills')} and "
        f"{_plural(total_agents, 'reviewer definition', 'reviewer definitions')}"
    )
    updated, err = _replace_marker_block(
        updated, "total:counts", total_text, inline=True
    )
    if err:
        errors.append(err)

    return updated, errors


def planned_outputs(root: Path = REPO_ROOT) -> tuple[dict[Path, str], list[tuple[str, str]]]:
    """Compute all canonical projected outputs without writing to disk."""
    root = root.resolve()
    errors: list[tuple[str, str]] = []
    try:
        spec = load_spec(root)
    except ValueError as error:
        return {}, [("marketplace.spec.json", str(error))]

    outputs: dict[Path, str] = {
        root / ".claude-plugin" / "marketplace.json": _format_json(
            render_claude_marketplace(spec)
        ),
        root / ".agents" / "plugins" / "marketplace.json": _format_json(
            render_codex_marketplace(spec)
        ),
        root / ".agents" / "plugins.json": _format_json(
            render_antigravity_workspace_plugins(spec)
        ),
    }

    openai_by_skill: dict[Path, str] = {}
    for plugin in spec["plugins"]:
        source_dir = (root / plugin["source"]).resolve()
        if not source_dir.is_dir():
            errors.append((
                "marketplace.spec.json",
                f"{plugin['name']}: source directory {plugin['source']!r} does not exist",
            ))
            continue

        outputs[source_dir / ".claude-plugin" / "plugin.json"] = _format_json(
            render_claude_plugin(plugin, spec)
        )
        outputs[source_dir / ".codex-plugin" / "plugin.json"] = _format_json(
            render_codex_plugin(plugin, spec)
        )
        try:
            outputs[source_dir / ".antigravity-plugin" / "plugin.json"] = _format_json(
                render_antigravity_plugin(plugin, spec)
            )
        except ValueError as error:
            errors.append(("marketplace.spec.json", str(error)))

        for skill_dir in _iter_plugin_skills(source_dir):
            openai_path = skill_dir / "agents" / "openai.yaml"
            existing = openai_path.read_text(encoding="utf-8") if openai_path.exists() else None
            rendered = render_openai_yaml(skill_dir, existing)
            outputs[openai_path] = rendered
            openai_by_skill[openai_path] = rendered

    readme_path = root / "README.md"
    if not readme_path.exists():
        errors.append(("README.md", "README.md does not exist"))
    else:
        readme_text = readme_path.read_text(encoding="utf-8")
        rendered_readme, readme_errors = render_readme(
            readme_text, spec, root, openai_by_skill=openai_by_skill
        )
        for message in readme_errors:
            errors.append(("README.md", message))
        if not readme_errors:
            outputs[readme_path] = rendered_readme

    return outputs, errors


def sync_issues(root: Path = REPO_ROOT) -> list[tuple[str, str]]:
    """Return `(relative_path, reason)` findings for any missing or drifted generated file."""
    outputs, errors = planned_outputs(root)
    findings: list[tuple[str, str]] = list(errors)
    for path, expected in sorted(outputs.items()):
        rel = _rel(path, root)
        if not path.exists():
            findings.append((
                rel,
                "generated file is missing (run python3 scripts/sync_manifests.py)",
            ))
            continue
        actual = path.read_text(encoding="utf-8")
        if actual != expected:
            findings.append((
                rel,
                "generated file is out of sync with marketplace.spec.json "
                "(run python3 scripts/sync_manifests.py)",
            ))
    return findings


def sync(root: Path = REPO_ROOT) -> list[Path]:
    """Write all missing or drifted generated files under `root`."""
    outputs, errors = planned_outputs(root)
    if errors:
        formatted = "; ".join(f"{path}: {msg}" for path, msg in errors)
        raise ValueError(f"cannot sync manifests: {formatted}")

    written: list[Path] = []
    for path, content in sorted(outputs.items()):
        if path.exists() and path.read_text(encoding="utf-8") == content:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        written.append(path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify generated files are up to date without writing",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO_ROOT,
        help="repository root directory (defaults to parent of scripts/)",
    )
    parser.add_argument(
        "--build-antigravity-marketplace",
        type=Path,
        metavar="OUT_JSON",
        help="write Antigravity hosted archive marketplace.json to OUT_JSON",
    )
    parser.add_argument(
        "--archive-spec",
        type=Path,
        metavar="ARCHIVE_JSON",
        help="JSON file mapping plugin names to archive {url, sha256} records",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()

    if args.build_antigravity_marketplace or args.archive_spec:
        if not (args.build_antigravity_marketplace and args.archive_spec):
            parser.error(
                "--build-antigravity-marketplace and --archive-spec must be used together"
            )
        try:
            spec = load_spec(root)
            archive_data = json.loads(args.archive_spec.read_text(encoding="utf-8"))
            marketplace = build_antigravity_marketplace(spec, archive_data)
        except (OSError, json.JSONDecodeError, ValueError) as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        args.build_antigravity_marketplace.parent.mkdir(parents=True, exist_ok=True)
        args.build_antigravity_marketplace.write_text(
            _format_json(marketplace), encoding="utf-8"
        )
        print(f"Wrote {args.build_antigravity_marketplace}")
        return 0

    if args.check:
        findings = sync_issues(root)
        if findings:
            for rel, message in findings:
                print(f"{rel}: {message}")
            print(f"\n{len(findings)} out-of-sync file(s).")
            return 1
        print("All generated manifests and catalogs are up to date.")
        return 0

    try:
        written = sync(root)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    if not written:
        print("All generated manifests and catalogs are already up to date.")
    else:
        for path in written:
            print(f"updated {_rel(path, root)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
