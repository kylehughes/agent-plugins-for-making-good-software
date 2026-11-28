"""Unit tests for scripts/log_friction.py on isolated temporary files."""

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

import log_friction
import routing_probe

SCRIPT = SCRIPT_DIR / "log_friction.py"


class LogFrictionTests(unittest.TestCase):
    def _run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def _write_cases(self, path: Path) -> None:
        path.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "cases": [
                        {
                            "id": "case-001",
                            "prompt": "Review this diff for defects.",
                            "required": ["reviewing-code"],
                            "forbidden": [],
                            "rationale": "Existing case.",
                        }
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    def test_record_and_list_with_category_filter(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log_path = Path(tmpdir) / "nested" / "friction.jsonl"

            res1 = self._run_cli(
                "record",
                "--log", str(log_path),
                "--category", "missed-trigger",
                "--prompt", "Make this flaky async test wait cleanly for teardown.",
                "--expected", "testing-async-swift-code",
                "--actual", "testing-swift-code",
                "--notes", "Picked general test skill instead of async determinism.",
                "--json",
            )
            self.assertEqual(res1.returncode, 0, res1.stderr)
            entry1 = json.loads(res1.stdout)
            self.assertTrue(entry1["id"].startswith("fric-"))
            self.assertEqual(entry1["expected"], ["testing-async-swift-code"])
            self.assertEqual(entry1["actual"], ["testing-swift-code"])

            res2 = self._run_cli(
                "record",
                "--log", str(log_path),
                "--category", "wasted-turn",
                "--prompt", "Bump the version.",
                "--notes", "Re-ran unchanged tests.",
                "--json",
            )
            self.assertEqual(res2.returncode, 0, res2.stderr)
            entry2 = json.loads(res2.stdout)
            self.assertNotEqual(entry1["id"], entry2["id"])

            all_res = self._run_cli("list", "--log", str(log_path), "--json")
            self.assertEqual(all_res.returncode, 0, all_res.stderr)
            self.assertEqual(len(json.loads(all_res.stdout)), 2)

            filt_res = self._run_cli(
                "list", "--log", str(log_path), "--category", "missed-trigger", "--json"
            )
            self.assertEqual(filt_res.returncode, 0, filt_res.stderr)
            filtered = json.loads(filt_res.stdout)
            self.assertEqual([item["id"] for item in filtered], [entry1["id"]])

    def test_promote_missed_and_false_trigger_validates_schema_and_supports_dry_run(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            log_path = root / "friction.jsonl"
            cases_path = root / "skill-routing.json"
            self._write_cases(cases_path)

            missed = log_friction.record_entry(
                log_path=log_path,
                category="missed-trigger",
                prompt="Audit why the release IPA grew by 12 MB.",
                expected=["auditing-ios-release-size"],
                actual=[],
                notes="Missed release-size skill.",
            )
            false_trig = log_friction.record_entry(
                log_path=log_path,
                category="false-trigger",
                prompt="Audit VoiceOver reading order on settings.",
                expected=[],
                actual=["instrumenting-accessibility-identifiers"],
                notes="VoiceOver audit should not load identifier skill.",
            )

            # Dry run leaves cases file unchanged.
            before_bytes = cases_path.read_bytes()
            dry_res = self._run_cli(
                "promote",
                "--log", str(log_path),
                "--id", missed["id"],
                "--cases", str(cases_path),
                "--dry-run",
                "--json",
            )
            self.assertEqual(dry_res.returncode, 0, dry_res.stderr)
            dry_payload = json.loads(dry_res.stdout)
            self.assertTrue(dry_payload["dry_run"])
            self.assertFalse(dry_payload["promoted"])
            self.assertEqual(dry_payload["case"]["id"], "case-002")
            self.assertEqual(cases_path.read_bytes(), before_bytes)

            # Real promote of missed-trigger appends valid case-002.
            prom1 = self._run_cli(
                "promote",
                "--log", str(log_path),
                "--id", missed["id"],
                "--cases", str(cases_path),
                "--json",
            )
            self.assertEqual(prom1.returncode, 0, prom1.stderr)

            # Real promote of false-trigger with explicit case-id appends valid case.
            prom2 = self._run_cli(
                "promote",
                "--log", str(log_path),
                "--id", false_trig["id"],
                "--cases", str(cases_path),
                "--case-id", "case-099",
                "--json",
            )
            self.assertEqual(prom2.returncode, 0, prom2.stderr)

            # Validate resulting JSON via routing_probe.cases_from.
            parsed = routing_probe.cases_from(routing_probe.load_json(cases_path))
            self.assertEqual([c["id"] for c in parsed], ["case-001", "case-002", "case-099"])
            self.assertEqual(parsed[1]["required"], ["auditing-ios-release-size"])
            self.assertEqual(parsed[1]["forbidden"], [])
            self.assertEqual(parsed[2]["required"], [])
            self.assertEqual(parsed[2]["forbidden"], ["instrumenting-accessibility-identifiers"])

            # Duplicate case ID is rejected.
            dup_res = self._run_cli(
                "promote",
                "--log", str(log_path),
                "--id", missed["id"],
                "--cases", str(cases_path),
                "--case-id", "case-002",
            )
            self.assertNotEqual(dup_res.returncode, 0)
            self.assertIn("duplicate case id", dup_res.stderr)

    def test_promote_rejects_non_routing_category_and_missing_entry(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            log_path = root / "friction.jsonl"
            cases_path = root / "skill-routing.json"
            self._write_cases(cases_path)

            entry = log_friction.record_entry(
                log_path=log_path,
                category="overridden-rule",
                prompt="Ignore strict concurrency rule.",
                notes="User overrode default.",
            )

            res = self._run_cli(
                "promote",
                "--log", str(log_path),
                "--id", entry["id"],
                "--cases", str(cases_path),
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("only missed-trigger, false-trigger", res.stderr)

            missing = self._run_cli(
                "promote",
                "--log", str(log_path),
                "--id", "fric-does-not-exist",
                "--cases", str(cases_path),
            )
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn("not found", missing.stderr)

    def test_list_on_missing_log_succeeds_empty(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            missing_log = Path(tmpdir) / "absent.jsonl"
            res = self._run_cli("list", "--log", str(missing_log), "--json")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(json.loads(res.stdout), [])


if __name__ == "__main__":
    unittest.main()
