"""Unit tests for validate.check_skill_freshness and validate.check_docs_links."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import validate


def _write_skill(root: Path, plugin: str, name: str, body: str) -> Path:
    skill_dir = root / "plugins" / plugin / "skills" / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    skill_md = skill_dir / "SKILL.md"
    skill_md.write_text(
        f'---\nname: {name}\ndescription: "Sample skill description."\n---\n\n# Sample\n\n{body}\n',
        encoding="utf-8",
    )
    return skill_dir


class SkillFreshnessTests(unittest.TestCase):
    def test_valid_freshness_block_passes_and_universal_is_exempt(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_skill(
                root,
                "apple-platform",
                "sample-ios",
                "## Freshness\n\n"
                "- **Verified as of:** 2026-11-27\n"
                "- **Baseline:** Swift 6.x / Xcode 27.x / iOS 26.x SDK\n"
                "- **Live check:** Verify symbol availability against the active Xcode SDK.\n",
            )
            _write_skill(
                root,
                "universal",
                "sample-universal",
                "No freshness block needed for platform-neutral skills.",
            )
            with patch.object(validate, "REPO_ROOT", root):
                findings = validate.check_skill_freshness()
        self.assertEqual(findings, [])

    def test_missing_freshness_section_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_skill(root, "apple-platform", "missing-freshness", "Just a body.")
            with patch.object(validate, "REPO_ROOT", root):
                findings = validate.check_skill_freshness()
        self.assertEqual(len(findings), 1)
        self.assertIn("missing '## Freshness' section", findings[0][1])

    def test_invalid_date_format_and_impossible_date_are_rejected(self):
        for bad_date in ("11/27/2026", "2026-11", "2026-02-30", ""):
            with self.subTest(bad_date=bad_date):
                body = (
                    "## Freshness\n\n"
                    f"- **Verified as of:** {bad_date}\n"
                    "- **Baseline:** Swift 6.x\n"
                    "- **Live check:** Check Apple docs.\n"
                )
                issues = validate._skill_freshness_issues(body)
                self.assertTrue(
                    any("Verified as of" in issue for issue in issues),
                    f"expected date error for {bad_date!r}, got {issues}",
                )

    def test_missing_baseline_and_live_check_are_rejected(self):
        body_missing_baseline = (
            "## Freshness\n\n"
            "- **Verified as of:** 2026-11-27\n"
            "- **Live check:** Check Apple docs.\n"
        )
        issues = validate._skill_freshness_issues(body_missing_baseline)
        self.assertTrue(any("Baseline" in issue for issue in issues))

        body_empty_live_check = (
            "## Freshness\n\n"
            "- **Verified as of:** 2026-11-27\n"
            "- **Baseline:** Swift 6.x\n"
            "- **Live check:**   \n"
        )
        issues = validate._skill_freshness_issues(body_empty_live_check)
        self.assertTrue(any("Live check" in issue for issue in issues))

    def test_real_repository_passes_check_skill_freshness(self):
        self.assertEqual(validate.check_skill_freshness(), [])


class DocsLinksTests(unittest.TestCase):
    def test_docs_links_checks_maintained_docs_and_skips_archive(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "docs" / "archive").mkdir(parents=True)
            (root / "docs" / "archive" / "old.md").write_text(
                "# Old\n\n[Broken historical](../does-not-exist.md)\n",
                encoding="utf-8",
            )
            (root / "docs" / "README.md").write_text(
                "# Docs\n\n[Archived](archive/old.md)\n[Broken](missing.md)\n",
                encoding="utf-8",
            )
            with patch.object(validate, "REPO_ROOT", root):
                findings = validate.check_docs_links()
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0][0], "docs/README.md")
        self.assertIn("missing.md", findings[0][1])

    def test_real_repository_passes_check_docs_links(self):
        self.assertEqual(validate.check_docs_links(), [])


if __name__ == "__main__":
    unittest.main()
