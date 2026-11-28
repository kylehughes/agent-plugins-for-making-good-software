import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import validate


VALID_AGENT_FRONTMATTER = (
    '---\n'
    'name: sample-reviewer\n'
    'description: "Review sample changes. Use PROACTIVELY after edits. Defer style."\n'
    'tools: [Bash, Glob, Grep, Read, TaskCreate, TaskList]\n'
    'skills: [sample-skill]\n'
    'color: blue\n'
    '---\n'
)

VALID_AGENT_BODY = (
    "You are a specialist reviewer.\n\n"
    "Do not modify files.\n\n"
    "## Constraints\n\n"
    "- **Read-only**: Never modify code—only analyze and report.\n"
    "- **Access boundaries**: Respect access denials. Mark affected evidence unavailable "
    "instead of retrying the same access through another tool.\n\n"
    "## Process\n\n"
    "1. For a branch or PR, run `git diff --name-only <base>...HEAD`.\n"
    "2. For local work, run `git diff --name-only`, `git diff --cached --name-only`, "
    "and `git ls-files --others --exclude-standard`.\n\n"
    "## Severity\n\n"
    "- **CRITICAL**: High impact.\n"
    "- **WARNING**: Should fix.\n"
    "- **SUGGESTION**: Optional improvement.\n\n"
    "**Disposition mapping:** CRITICAL maps to Blocking; WARNING maps to Actionable; "
    "SUGGESTION maps to Advisory.\n"
)


class ParseListFieldTests(unittest.TestCase):
    def test_parses_yaml_inline_arrays_and_legacy_csv(self):
        self.assertEqual(
            validate._parse_list_field("[Bash, Glob, Grep, Read]"),
            ["Bash", "Glob", "Grep", "Read"],
        )
        self.assertEqual(
            validate._parse_list_field('["reviewing-code", "verifying-invariants"]'),
            ["reviewing-code", "verifying-invariants"],
        )
        self.assertEqual(
            validate._parse_list_field("['alpha', 'beta']"),
            ["alpha", "beta"],
        )
        self.assertEqual(validate._parse_list_field("[]"), [])
        self.assertEqual(validate._parse_list_field("a, b"), ["a", "b"])
        self.assertEqual(validate._parse_list_field("single"), ["single"])
        self.assertEqual(validate._parse_list_field(""), [])


class AgentContractsTests(unittest.TestCase):
    def _findings(self, content: str) -> list[tuple[str, str]]:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            agents_dir = root / "plugins" / "fixture" / "agents"
            agents_dir.mkdir(parents=True)
            (agents_dir / "sample-reviewer.md").write_text(content, encoding="utf-8")
            with patch.object(validate, "REPO_ROOT", root):
                return validate.check_agent_contracts()

    def test_valid_agent_passes(self):
        self.assertEqual(self._findings(VALID_AGENT_FRONTMATTER + VALID_AGENT_BODY), [])

    def test_omitted_skills_is_allowed(self):
        frontmatter = VALID_AGENT_FRONTMATTER.replace("skills: [sample-skill]\n", "")
        self.assertEqual(self._findings(frontmatter + VALID_AGENT_BODY), [])

    def test_non_array_tools_fails(self):
        frontmatter = VALID_AGENT_FRONTMATTER.replace(
            "tools: [Bash, Glob, Grep, Read, TaskCreate, TaskList]",
            "tools: Bash, Glob, Grep, Read, TaskCreate, TaskList",
        )
        findings = self._findings(frontmatter + VALID_AGENT_BODY)
        self.assertTrue(any("'tools'" in msg and "array" in msg for _, msg in findings), findings)

    def test_non_array_skills_fails(self):
        frontmatter = VALID_AGENT_FRONTMATTER.replace(
            "skills: [sample-skill]",
            "skills: sample-skill",
        )
        findings = self._findings(frontmatter + VALID_AGENT_BODY)
        self.assertTrue(any("'skills'" in msg and "array" in msg for _, msg in findings), findings)

    def test_missing_read_only_constraint_fails(self):
        body = (
            VALID_AGENT_BODY.replace("Do not modify files.\n\n", "")
            .replace("- **Read-only**: Never modify code—only analyze and report.\n", "")
        )
        findings = self._findings(VALID_AGENT_FRONTMATTER + body)
        self.assertTrue(any("read-only" in msg.lower() for _, msg in findings), findings)

    def test_missing_access_denial_constraint_fails(self):
        body = VALID_AGENT_BODY.replace(
            "- **Access boundaries**: Respect access denials. Mark affected evidence unavailable "
            "instead of retrying the same access through another tool.\n",
            "",
        )
        findings = self._findings(VALID_AGENT_FRONTMATTER + body)
        self.assertTrue(any("Access boundaries" in msg for _, msg in findings), findings)

    def test_missing_branch_or_untracked_scope_fails(self):
        missing_branch = VALID_AGENT_BODY.replace("...HEAD", "..MAIN")
        findings_branch = self._findings(VALID_AGENT_FRONTMATTER + missing_branch)
        self.assertTrue(any("...HEAD" in msg for _, msg in findings_branch), findings_branch)

        missing_untracked = VALID_AGENT_BODY.replace("ls-files --others", "status")
        findings_untracked = self._findings(VALID_AGENT_FRONTMATTER + missing_untracked)
        self.assertTrue(any("ls-files --others" in msg for _, msg in findings_untracked), findings_untracked)

    def test_missing_or_unmapped_disposition_mapping_fails(self):
        missing = VALID_AGENT_BODY.replace(
            "**Disposition mapping:** CRITICAL maps to Blocking; WARNING maps to Actionable; "
            "SUGGESTION maps to Advisory.\n",
            "",
        )
        findings_missing = self._findings(VALID_AGENT_FRONTMATTER + missing)
        self.assertTrue(any("Disposition mapping" in msg for _, msg in findings_missing), findings_missing)

        unmapped = VALID_AGENT_BODY.replace(
            "CRITICAL maps to Blocking; WARNING maps to Actionable; SUGGESTION maps to Advisory.",
            "CRITICAL is severe.",
        )
        findings_unmapped = self._findings(VALID_AGENT_FRONTMATTER + unmapped)
        self.assertTrue(any("canonical bands" in msg for _, msg in findings_unmapped), findings_unmapped)


if __name__ == "__main__":
    unittest.main()
