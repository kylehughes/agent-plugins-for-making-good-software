"""Unit tests for scripts/eval_runner.py (no recursive unittest execution)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import eval_runner

REPO_ROOT = SCRIPT_DIR.parent


def _write_skill(root: Path, plugin: str, name: str, description: str, body: str = "# Skill\n\nBody.\n") -> Path:
    skill_dir = root / "plugins" / plugin / "skills" / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    skill_md = skill_dir / "SKILL.md"
    skill_md.write_text(
        f"---\nname: {name}\ndescription: {json.dumps(description)}\n---\n\n{body}",
        encoding="utf-8",
    )
    return skill_md


def _write_agent(root: Path, plugin: str, name: str, description: str) -> Path:
    agents_dir = root / "plugins" / plugin / "agents"
    agents_dir.mkdir(parents=True, exist_ok=True)
    agent_md = agents_dir / f"{name}.md"
    agent_md.write_text(
        f"---\nname: {name}\ndescription: {json.dumps(description)}\n---\n\n# Agent\n",
        encoding="utf-8",
    )
    return agent_md


class Tier0Tests(unittest.TestCase):
    def _build_fixture_repo(self, root: Path, *, with_sync_script: bool = False) -> None:
        (root / "scripts").mkdir(parents=True, exist_ok=True)
        (root / "scripts" / "validate.py").write_text("print('ok')\n", encoding="utf-8")
        if with_sync_script:
            (root / "scripts" / "sync_manifests.py").write_text("print('synced')\n", encoding="utf-8")
        _write_skill(root, "universal", "alpha-skill", "Build alpha widgets with clear boundaries.")
        _write_agent(root, "universal", "alpha-reviewer", "Review alpha widgets for structural clarity.")
        helper_dir = root / "plugins" / "universal" / "skills" / "alpha-skill" / "scripts"
        helper_dir.mkdir(parents=True, exist_ok=True)
        (helper_dir / "lint_goal.py").write_text("import sys; sys.exit(0)\n", encoding="utf-8")
        (helper_dir / "helper_tool.py").write_text("import sys; sys.exit(0)\n", encoding="utf-8")

    def test_tier0_passes_with_mocked_subprocesses_and_skips_absent_sync(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._build_fixture_repo(root, with_sync_script=False)
            seen_commands: list[list[str]] = []

            def fake_runner(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
                seen_commands.append(command)
                return subprocess.CompletedProcess(command, 0, "ok\n", "")

            report = eval_runner.run_tier0(repo_root=root, run_cmd=fake_runner)

        self.assertTrue(report["ok"], report)
        self.assertEqual(report["failed_steps"], [])
        by_name = {step["name"]: step for step in report["steps"]}
        self.assertEqual(by_name["unittest"]["status"], "pass")
        self.assertEqual(by_name["validate"]["status"], "pass")
        self.assertEqual(by_name["sync_manifests"]["status"], "skipped")
        self.assertEqual(by_name["catalog_budgets"]["status"], "pass")
        self.assertEqual(by_name["plugin_scripts"]["status"], "pass")
        self.assertTrue(any("--self-test" in cmd for cmd in seen_commands))
        self.assertTrue(any("--help" in cmd for cmd in seen_commands))

    def test_tier0_runs_sync_manifests_when_present_and_reports_all_failures(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            self._build_fixture_repo(root, with_sync_script=True)
            # Add a skill exceeding the 320-char budget and a broken syntax script.
            _write_skill(root, "universal", "too-long", "x" * 325)
            bad_script = root / "plugins" / "universal" / "skills" / "too-long" / "scripts" / "broken.py"
            bad_script.parent.mkdir(parents=True, exist_ok=True)
            bad_script.write_text("def broken(:\n", encoding="utf-8")

            def fake_runner(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
                if any("sync_manifests.py" in part for part in command):
                    return subprocess.CompletedProcess(command, 1, "", "manifests out of sync")
                return subprocess.CompletedProcess(command, 0, "ok\n", "")

            report = eval_runner.run_tier0(repo_root=root, run_cmd=fake_runner)

        self.assertFalse(report["ok"])
        self.assertEqual(report["failed_steps"], ["sync_manifests", "catalog_budgets", "plugin_scripts"])


class Tier1Tests(unittest.TestCase):
    def test_tier1_dry_run_passes_on_clean_catalog_and_reports_coverage(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            out_dir = root / "out"
            _write_skill(root, "universal", "review-code", "Inspect diffs for concrete correctness and security defects.")
            _write_skill(root, "universal", "format-docs", "Edit technical README guides and reference documentation.")
            _write_skill(root, "universal", "unused-skill", "Manage release tags and changelog archives.")
            cases_path = root / "cases.json"
            cases_path.write_text(
                json.dumps({
                    "schema_version": 1,
                    "cases": [
                        {
                            "id": "case-001",
                            "prompt": "Review this diff for bugs.",
                            "required": ["review-code"],
                            "forbidden": ["format-docs"],
                        },
                        {
                            "id": "case-002",
                            "prompt": "Polish this README guide.",
                            "required": ["format-docs"],
                            "forbidden": [],
                        },
                    ],
                }),
                encoding="utf-8",
            )

            report = eval_runner.run_tier1(
                repo_root=root,
                cases_path=cases_path,
                output_dir=out_dir,
                dry_run=True,
            )

            self.assertTrue(report["ok"])
            self.assertTrue((out_dir / "routing-prompt.txt").is_file())
            self.assertTrue((out_dir / "collision-audit.json").is_file())
            cov = report["audit"]["coverage"]
            self.assertEqual(cov["total_skills"], 3)
            self.assertEqual(cov["covered_skills"], ["format-docs", "review-code"])
            self.assertEqual(cov["uncovered_skills"], ["unused-skill"])
            self.assertEqual(report["audit"]["collisions"], [])

    def test_tier1_flags_colliding_descriptions_and_unknown_skills(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            out_dir = root / "out"
            _write_skill(
                root,
                "universal",
                "audit-alpha",
                "Audit Swift concurrency actors tasks isolation Sendable cancellation bugs.",
            )
            _write_skill(
                root,
                "universal",
                "audit-beta",
                "Audit Swift concurrency actors tasks isolation Sendable cancellation issues.",
            )
            cases_path = root / "cases.json"
            cases_path.write_text(
                json.dumps({
                    "schema_version": 1,
                    "cases": [
                        {
                            "id": "case-001",
                            "prompt": "Fix actor bug.",
                            "required": ["audit-alpha", "nonexistent-skill"],
                            "forbidden": [],
                        }
                    ],
                }),
                encoding="utf-8",
            )

            report = eval_runner.run_tier1(
                repo_root=root,
                cases_path=cases_path,
                output_dir=out_dir,
                dry_run=True,
                threshold=0.65,
            )

            self.assertFalse(report["ok"])
            self.assertEqual(len(report["audit"]["collisions"]), 1)
            collision = report["audit"]["collisions"][0]
            self.assertEqual((collision["skill_a"], collision["skill_b"]), ("audit-alpha", "audit-beta"))
            self.assertGreaterEqual(collision["jaccard"], 0.65)
            self.assertEqual(len(report["audit"]["unknown_skills"]), 1)
            self.assertEqual(report["audit"]["unknown_skills"][0]["skill"], "nonexistent-skill")

    def test_tier1_dry_run_cli_on_real_repository(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT_DIR / "eval_runner.py"),
                    "--tier",
                    "1",
                    "--dry-run",
                    "--output-dir",
                    tmpdir,
                    "--json",
                ],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            payload = json.loads(result.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["audit"]["unknown_skills"], [])
            self.assertEqual(payload["audit"]["collisions"], [])
            self.assertTrue((Path(tmpdir) / "routing-prompt.txt").is_file())


class AblateTests(unittest.TestCase):
    def test_ablate_compares_explicit_baseline_and_candidate_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            baseline = root / "baseline.md"
            candidate = root / "candidate.md"
            out_dir = root / "bundle"
            baseline.write_text(
                "---\nname: sample\ndescription: \"Sample\"\n---\n\n# Sample\n\n"
                "- Rule one. Extra detail.\n- Rule two.\n- Rule three.\n",
                encoding="utf-8",
            )
            candidate.write_text(
                "---\nname: sample\ndescription: \"Sample\"\n---\n\n# Sample\n\n"
                "- Rule one.\n- Rule two.\n",
                encoding="utf-8",
            )

            report = eval_runner.run_ablate(
                target_file=baseline,
                candidate_path=candidate,
                output_dir=out_dir,
                repo_root=root,
            )

            self.assertTrue(report["ok"])
            self.assertTrue(report["has_diff"])
            self.assertEqual(report["baseline"]["clauses"], 4)
            self.assertEqual(report["candidate"]["clauses"], 2)
            self.assertEqual(report["delta"]["clauses"], -2)
            self.assertEqual(report["delta"]["lines"], -1)
            self.assertLess(report["delta"]["chars"], 0)
            for key in ("baseline", "candidate", "diff", "comparison_prompt", "summary"):
                self.assertTrue(Path(report["files"][key]).is_file())
            prompt_text = Path(report["files"]["comparison_prompt"]).read_text(encoding="utf-8")
            self.assertIn("Variant A (Baseline)", prompt_text)
            self.assertIn("Variant B (Candidate)", prompt_text)
            self.assertIn("- Rule three.", prompt_text)

    def test_ablate_compares_working_tree_against_git_head(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            skill = root / "SKILL.md"
            skill.write_text("# Skill\n\nFirst rule.\nSecond rule.\n", encoding="utf-8")
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
            subprocess.run(["git", "add", "SKILL.md"], cwd=root, check=True)
            subprocess.run(["git", "commit", "-qm", "initial"], cwd=root, check=True)
            skill.write_text("# Skill\n\nFirst rule.\n", encoding="utf-8")

            out_dir = root / "ablate-out"
            report = eval_runner.run_ablate(
                target_file=Path("SKILL.md"),
                output_dir=out_dir,
                repo_root=root,
            )
            self.assertEqual(report["baseline_label"], "HEAD:SKILL.md")
            self.assertEqual(report["delta"]["lines"], -1)
            self.assertEqual(report["delta"]["clauses"], -1)
            self.assertIn("-Second rule.", Path(report["files"]["diff"]).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
