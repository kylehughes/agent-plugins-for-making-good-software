"""Unit tests for plugins/apple-apps/skills/localizing-strings/scripts/lint_localization.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "plugins/apple-apps/skills/localizing-strings/scripts/lint_localization.py"


def _run_linter(paths: list[Path], as_json: bool = True) -> subprocess.CompletedProcess[str]:
    args = [sys.executable, str(SCRIPT), *(str(p) for p in paths)]
    if as_json:
        args.append("--json")
    return subprocess.run(args, capture_output=True, text=True, check=False)


class LocalizationLinterTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write_swift(self, name: str, content: str) -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_script_is_executable(self) -> None:
        self.assertTrue(os.access(SCRIPT, os.X_OK))

    def test_catches_hardcoded_uikit_and_accessibility_strings(self) -> None:
        path = self._write_swift(
            "HardcodedViewController.swift",
            """\
final class SettingsViewController {
    func configure() {
        titleLabel.text = "Account Settings"
        self.title = "Preferences"
        emailField.placeholder = "Enter email address"
        saveButton.setTitle("Save Changes", for: .normal)
        closeButton.accessibilityLabel = "Close settings"
        closeButton.accessibilityHint = "Dismisses this screen"
        countLabel.text = "\\(count) items left"
    }
}
""",
        )
        res = _run_linter([path])
        self.assertEqual(res.returncode, 1)
        data = json.loads(res.stdout)
        self.assertFalse(data["ok"])
        self.assertEqual(data["violation_count"], 7)
        rules = {v["rule"] for v in data["violations"]}
        self.assertEqual(
            rules,
            {
                "hardcoded-text",
                "hardcoded-title",
                "hardcoded-placeholder",
                "hardcoded-set-title",
                "hardcoded-accessibility-label",
                "hardcoded-accessibility-hint",
            },
        )

    def test_ignores_localized_swiftui_identifiers_logs_symbols_and_comments(self) -> None:
        path = self._write_swift(
            "CleanView.swift",
            """\
import SwiftUI
import OSLog

struct CleanView: View {
    let logger = Logger(subsystem: "app", category: "ui")

    var body: some View {
        VStack {
            Text("Delete Message")
            Button("Save") {}
        }
    }

    func configureUIKit() {
        label.text = String(localized: "Welcome", comment: "Greeting")
        otherLabel.text = NSLocalizedString("welcome_key", comment: "")
        button.setTitle(String(localized: "Continue"), for: .normal)
        button.accessibilityIdentifier = "continue_button"
        separatorLabel.text = "—"
        emptyLabel.text = ""
        spaceLabel.text = "   "
        newlineLabel.text = "\\n"
        interpOnlyLabel.text = "\\(count)"
        logger.info("label.text = \\"Not a UI assignment\\"")
        print("self.title = \\"Debug\\"")
        fatalError("Unreachable state")
        precondition(true, "Must hold")
        // titleLabel.text = "Commented out"
        /*
         saveButton.setTitle("Also commented", for: .normal)
        */
    }
}
""",
        )
        res = _run_linter([path])
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        data = json.loads(res.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["violation_count"], 0)

    def test_directory_scan_plain_output(self) -> None:
        self._write_swift(
            "UI/Row.swift",
            """\
func setup() {
    row.text = "Hardcoded Row"
}
""",
        )
        res = _run_linter([self.root / "UI"], as_json=False)
        self.assertEqual(res.returncode, 1)
        self.assertIn("hardcoded-text", res.stdout)
        self.assertIn("Hardcoded Row", res.stdout)

    def test_terminates_on_regex_nested_interpolation_and_unterminated_string(self) -> None:
        samples = {
            "RegexQuote.swift": 'let r = /"/\nlabel.text = "Hello"\n',
            "NestedParen.swift": 'let s = "a \\(g("(")) b"\nlabel.text = "World"\n',
            "Unterminated.swift": 'let broken = "unterminated\nlabel.text = "After"\n',
        }
        for name, content in samples.items():
            path = self._write_swift(name, content)
            res = subprocess.run(
                [sys.executable, str(SCRIPT), str(path), "--json"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            self.assertEqual(res.returncode, 1, f"{name}: {res.stdout}{res.stderr}")
            data = json.loads(res.stdout)
            self.assertEqual(data["violation_count"], 1, name)


if __name__ == "__main__":
    unittest.main()
