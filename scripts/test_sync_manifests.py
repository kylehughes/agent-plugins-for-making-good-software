import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import bump
import sync_manifests


def _make_fixture_repo(root: Path) -> None:
    """Create a minimal single-plugin repo fixture for manifest projection tests."""
    skill_dir = root / "plugins" / "demo" / "skills" / "checking-things"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        '---\nname: checking-things\ndescription: "Check things reliably across targets."\n---\n\n'
        "# Checking Things\n",
        encoding="utf-8",
    )

    extra_skill = root / "plugins" / "demo" / "skills" / "custom-skill"
    (extra_skill / "agents").mkdir(parents=True)
    (extra_skill / "SKILL.md").write_text(
        '---\nname: custom-skill\ndescription: "Custom skill with extra metadata."\n---\n\n'
        "# Custom Skill\n",
        encoding="utf-8",
    )
    (extra_skill / "agents" / "openai.yaml").write_text(
        'interface:\n'
        '  display_name: "Custom Skill"\n'
        '  short_description: "Custom short description"\n'
        '  default_prompt: "Use $custom-skill to run the custom check."\n'
        'policy:\n'
        '  allow_implicit_invocation: true\n'
        'dependencies:\n'
        '  tools:\n'
        '    - type: "mcp"\n'
        '      value: "demo-server"\n',
        encoding="utf-8",
    )

    agents_dir = root / "plugins" / "demo" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "demo-reviewer.md").write_text(
        '---\nname: demo-reviewer\ndescription: "Review demo changes. Use PROACTIVELY."\n'
        'tools: [Bash, Read]\nskills: [checking-things]\n---\n\nReviewer body.\n',
        encoding="utf-8",
    )

    spec = {
        "name": "demo-marketplace",
        "displayName": "Demo Marketplace",
        "description": "Demo plugins",
        "owner": {"name": "Test Owner", "email": "owner@example.com"},
        "homepage": "https://example.com/demo",
        "repository": "https://example.com/demo.git",
        "antigravityWorkspaceEntries": [{"path": "plugins"}],
        "plugins": [
            {
                "name": "demo",
                "displayName": "Demo",
                "source": "./plugins/demo",
                "version": "1.2.3",
                "description": "Demo plugin description.",
                "author": {
                    "name": "Test Owner",
                    "email": "owner@example.com",
                    "url": "https://example.com",
                },
                "homepage": "https://example.com/demo",
                "repository": "https://example.com/demo.git",
                "keywords": ["demo", "testing"],
                "category": "productivity",
                "codex": {
                    "category": "Productivity",
                    "capabilities": ["Interactive", "Write"],
                    "skills": "./skills/",
                    "policy": {
                        "installation": "AVAILABLE",
                        "authentication": "ON_INSTALL",
                    },
                    "defaultPrompt": ["Use $checking-things on this diff."],
                },
                "antigravity": {
                    "suggestedPrompts": [
                        "Check these changes.",
                        "Review the demo module.",
                    ]
                },
                "readme": {
                    "skills": {
                        "checking-things": "Check things with human-crafted wording."
                    },
                    "agents": {
                        "demo-reviewer": "Review demo modules for consistency."
                    },
                },
            }
        ],
    }
    (root / "marketplace.spec.json").write_text(
        json.dumps(spec, indent=2) + "\n", encoding="utf-8"
    )
    (root / "README.md").write_text(
        "# Demo\n\n"
        "Ships <!-- BEGIN_CATALOG:total:counts -->0 skills<!-- END_CATALOG:total:counts -->.\n\n"
        "<!-- BEGIN_CATALOG:demo:summary -->\nold summary\n<!-- END_CATALOG:demo:summary -->\n\n"
        "<!-- BEGIN_CATALOG:demo:skills -->\nold skills\n<!-- END_CATALOG:demo:skills -->\n\n"
        "<!-- BEGIN_CATALOG:demo:agents -->\nold agents\n<!-- END_CATALOG:demo:agents -->\n",
        encoding="utf-8",
    )


class SyncManifestsTests(unittest.TestCase):
    def test_sync_generates_all_hosts_openai_yaml_and_readme_markers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _make_fixture_repo(root)

            written = sync_manifests.sync(root)
            self.assertTrue(written)
            self.assertEqual(sync_manifests.sync_issues(root), [])
            self.assertEqual(sync_manifests.main(["--check", "--root", str(root)]), 0)

            claude_mp = json.loads((root / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
            self.assertEqual(claude_mp["name"], "demo-marketplace")
            self.assertEqual(claude_mp["plugins"][0]["version"], "1.2.3")
            self.assertEqual(claude_mp["plugins"][0]["category"], "productivity")

            codex_mp = json.loads((root / ".agents" / "plugins" / "marketplace.json").read_text(encoding="utf-8"))
            self.assertEqual(codex_mp["interface"]["displayName"], "Demo Marketplace")
            self.assertEqual(codex_mp["plugins"][0]["source"]["path"], "./plugins/demo")

            ag_workspace = json.loads((root / ".agents" / "plugins.json").read_text(encoding="utf-8"))
            self.assertEqual(ag_workspace, {"entries": [{"path": "plugins"}]})

            claude_plugin = json.loads((root / "plugins" / "demo" / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
            self.assertEqual(claude_plugin["version"], "1.2.3")

            codex_plugin = json.loads((root / "plugins" / "demo" / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8"))
            self.assertEqual(codex_plugin["skills"], "./skills/")
            self.assertEqual(codex_plugin["interface"]["capabilities"], ["Interactive", "Write"])

            ag_plugin = json.loads((root / "plugins" / "demo" / ".antigravity-plugin" / "plugin.json").read_text(encoding="utf-8"))
            self.assertEqual(ag_plugin["$schema"], sync_manifests.ANTIGRAVITY_PLUGIN_SCHEMA)
            self.assertTrue(set(ag_plugin).issubset(sync_manifests.ANTIGRAVITY_PLUGIN_ALLOWED_KEYS))
            self.assertNotIn("category", ag_plugin)
            self.assertEqual(len(ag_plugin["suggestedPrompts"]), 2)

            generated_openai = (root / "plugins" / "demo" / "skills" / "checking-things" / "agents" / "openai.yaml").read_text(encoding="utf-8")
            self.assertIn('display_name: "Checking Things"', generated_openai)
            self.assertIn("$checking-things", generated_openai)

            preserved_openai = (root / "plugins" / "demo" / "skills" / "custom-skill" / "agents" / "openai.yaml").read_text(encoding="utf-8")
            self.assertIn("policy:\n  allow_implicit_invocation: true", preserved_openai)
            self.assertIn("dependencies:\n  tools:\n    - type: \"mcp\"\n      value: \"demo-server\"", preserved_openai)

            readme = (root / "README.md").read_text(encoding="utf-8")
            self.assertIn("2 skills and 1 reviewer definition", readme)
            self.assertIn("The `demo` plugin contains 2 skills and 1 reviewer definition.", readme)
            self.assertIn(
                "| `checking-things` | [Check things with human-crafted wording.](plugins/demo/skills/checking-things/SKILL.md) |",
                readme,
            )
            self.assertIn(
                "| `custom-skill` | [Custom short description.](plugins/demo/skills/custom-skill/SKILL.md) |",
                readme,
            )
            self.assertIn(
                "| `demo-reviewer` | [Review demo modules for consistency.](plugins/demo/agents/demo-reviewer.md) |",
                readme,
            )

    def test_check_reports_drift_for_any_generated_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _make_fixture_repo(root)
            sync_manifests.sync(root)

            ag_plugin_path = root / "plugins" / "demo" / ".antigravity-plugin" / "plugin.json"
            ag_plugin_path.write_text('{"name": "drifted"}\n', encoding="utf-8")

            issues = sync_manifests.sync_issues(root)
            self.assertEqual(len(issues), 1)
            self.assertEqual(issues[0][0], "plugins/demo/.antigravity-plugin/plugin.json")
            self.assertEqual(sync_manifests.main(["--check", "--root", str(root)]), 1)

    def test_antigravity_suggested_prompts_limit_is_enforced(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _make_fixture_repo(root)
            spec_path = root / "marketplace.spec.json"
            spec = json.loads(spec_path.read_text(encoding="utf-8"))
            spec["plugins"][0]["antigravity"]["suggestedPrompts"] = ["1", "2", "3", "4"]
            spec_path.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")

            with self.assertRaises(ValueError):
                sync_manifests.sync(root)

    def test_bump_updates_spec_and_all_host_manifests_atomically(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _make_fixture_repo(root)
            sync_manifests.sync(root)

            old_ver, new_ver, touched = bump.bump_plugin("demo", "minor", root=root)
            self.assertEqual((old_ver, new_ver), ("1.2.3", "1.3.0"))
            self.assertTrue(touched)
            self.assertEqual(sync_manifests.sync_issues(root), [])

            spec = json.loads((root / "marketplace.spec.json").read_text(encoding="utf-8"))
            claude_mp = json.loads((root / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
            claude_pl = json.loads((root / "plugins" / "demo" / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
            codex_pl = json.loads((root / "plugins" / "demo" / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8"))
            ag_pl = json.loads((root / "plugins" / "demo" / ".antigravity-plugin" / "plugin.json").read_text(encoding="utf-8"))

            for version in (
                spec["plugins"][0]["version"],
                claude_mp["plugins"][0]["version"],
                claude_pl["version"],
                codex_pl["version"],
                ag_pl["version"],
            ):
                self.assertEqual(version, "1.3.0")

    def test_build_antigravity_marketplace_archive_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _make_fixture_repo(root)
            digest = "a" * 64
            archive_spec_path = root / "archives.json"
            archive_spec_path.write_text(
                json.dumps({
                    "demo": {
                        "url": "https://github.com/example/repo/releases/download/demo/v1.2.3/demo.zip",
                        "sha256": digest.upper(),
                    }
                }),
                encoding="utf-8",
            )
            out_path = root / "out" / "marketplace.json"

            code = sync_manifests.main([
                "--root",
                str(root),
                "--build-antigravity-marketplace",
                str(out_path),
                "--archive-spec",
                str(archive_spec_path),
            ])
            self.assertEqual(code, 0)

            built = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(
                built,
                {
                    "name": "demo-marketplace",
                    "plugins": [
                        {
                            "name": "demo",
                            "source": {
                                "type": "archive",
                                "url": "https://github.com/example/repo/releases/download/demo/v1.2.3/demo.zip",
                                "sha256": digest,
                            },
                        }
                    ],
                },
            )

    def test_build_antigravity_marketplace_rejects_http_and_bad_sha256(self):
        spec = {"name": "demo-marketplace", "plugins": [{"name": "demo"}]}
        with self.assertRaises(ValueError):
            sync_manifests.build_antigravity_marketplace(
                spec,
                {"demo": {"url": "http://example.com/demo.zip", "sha256": "a" * 64}},
            )
        with self.assertRaises(ValueError):
            sync_manifests.build_antigravity_marketplace(
                spec,
                {"demo": {"url": "https://example.com/demo.zip", "sha256": "not-a-sha"}},
            )
        with self.assertRaises(ValueError):
            sync_manifests.build_antigravity_marketplace(spec, {})


if __name__ == "__main__":
    unittest.main()
