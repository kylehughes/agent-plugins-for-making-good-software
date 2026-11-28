"""Unit tests for plugins/universal/skills/hardening-changes/scripts/workflow_state.py."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "plugins/universal/skills/hardening-changes/scripts/workflow_state.py"


def _run_cli(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def _init_git_repo(root: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=root, check=True)


def _git_commit_all(root: Path, message: str = "initial") -> None:
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", message], cwd=root, check=True)


class WorkflowStateTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name) / "repo"
        self.repo.mkdir()
        _init_git_repo(self.repo)
        (self.repo / "tracked.txt").write_text("line one\nline two\n", encoding="utf-8")
        (self.repo / "shared.txt").write_text("keep trailing   \nclean line\n", encoding="utf-8")
        _git_commit_all(self.repo)
        self._allocated_dirs: list[Path] = []

    def tearDown(self) -> None:
        for d in self._allocated_dirs:
            shutil.rmtree(d, ignore_errors=True)
        self._tmp.cleanup()

    def _init_state(self, as_json: bool = False) -> Path:
        args = ["init", "--json"] if as_json else ["init"]
        res = _run_cli(args, cwd=self.repo)
        self.assertEqual(res.returncode, 0, res.stderr)
        if as_json:
            payload = json.loads(res.stdout)
            state_dir = Path(payload["state_dir"])
        else:
            state_dir = Path(res.stdout.strip())
        self._allocated_dirs.append(state_dir)
        return state_dir

    def test_script_is_executable(self) -> None:
        self.assertTrue(os.access(SCRIPT, os.X_OK))

    def test_init_allocates_distinct_isolated_dirs_with_manifest(self) -> None:
        d1 = self._init_state(as_json=True)
        d2 = self._init_state(as_json=False)
        self.assertNotEqual(d1, d2)
        self.assertTrue(d1.name.startswith("hardening-state-"))
        self.assertTrue(d2.name.startswith("hardening-state-"))
        manifest = json.loads((d1 / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(Path(manifest["repo_root"]).resolve(), self.repo.resolve())
        self.assertTrue(manifest["created_at"])
        self.assertTrue(manifest["is_git_repo"])

    def test_snapshot_captures_tracked_untracked_missing_and_blocks_overwrite(self) -> None:
        state_dir = self._init_state()
        (self.repo / "tracked.txt").write_text("dirty tracked\n", encoding="utf-8")
        (self.repo / "untracked.txt").write_text("new untracked\n", encoding="utf-8")

        res = _run_cli(
            [
                "snapshot",
                "--state-dir",
                str(state_dir),
                "--stage",
                "task-entry",
                "--files",
                "tracked.txt",
                "untracked.txt",
                "future.txt",
                "--json",
            ],
            cwd=self.repo,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        payload = json.loads(res.stdout)
        self.assertEqual(payload["stage"], "task-entry")
        self.assertEqual(payload["file_count"], 3)
        self.assertEqual(payload["missing_count"], 1)
        self.assertFalse(payload["files"]["tracked.txt"]["missing"])
        self.assertTrue(payload["files"]["untracked.txt"]["untracked"])
        self.assertTrue(payload["files"]["future.txt"]["missing"])
        self.assertIsNone(payload["files"]["future.txt"]["sha256"])

        diff_file = state_dir / payload["git_diff_head"]["path"]
        self.assertIn("dirty tracked", diff_file.read_text(encoding="utf-8"))

        # Second snapshot for the same stage must fail without --force
        dup = _run_cli(
            [
                "snapshot",
                "--state-dir",
                str(state_dir),
                "--stage",
                "task-entry",
                "--files",
                "tracked.txt",
            ],
            cwd=self.repo,
        )
        self.assertNotEqual(dup.returncode, 0)
        self.assertIn("--force", dup.stderr)

        # Overwrite succeeds with --force
        forced = _run_cli(
            [
                "snapshot",
                "--state-dir",
                str(state_dir),
                "--stage",
                "task-entry",
                "--files",
                "tracked.txt",
                "--force",
                "--json",
            ],
            cwd=self.repo,
        )
        self.assertEqual(forced.returncode, 0, forced.stderr)
        self.assertEqual(json.loads(forced.stdout)["file_count"], 1)

    def test_snapshot_rejects_path_outside_repo(self) -> None:
        state_dir = self._init_state()
        res = _run_cli(
            [
                "snapshot",
                "--state-dir",
                str(state_dir),
                "--stage",
                "task-entry",
                "--files",
                "../escape.txt",
            ],
            cwd=self.repo,
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("escapes repository root", res.stderr)

    def test_packet_substantive_wording_and_claim_review_happy_and_failure_paths(self) -> None:
        state_dir = self._init_state()

        # Fails when no snapshot exists
        no_snap = _run_cli(
            [
                "packet",
                "--state-dir",
                str(state_dir),
                "--mode",
                "substantive",
                "--files",
                "tracked.txt",
            ],
            cwd=self.repo,
        )
        self.assertNotEqual(no_snap.returncode, 0)

        # Capture task-entry and implemented snapshots
        _run_cli(
            [
                "snapshot",
                "--state-dir",
                str(state_dir),
                "--stage",
                "task-entry",
                "--files",
                "tracked.txt",
            ],
            cwd=self.repo,
        )
        (self.repo / "tracked.txt").write_text("line one\nimplemented line\n", encoding="utf-8")
        _run_cli(
            [
                "snapshot",
                "--state-dir",
                str(state_dir),
                "--stage",
                "implemented",
                "--files",
                "tracked.txt",
            ],
            cwd=self.repo,
        )
        (self.repo / "tracked.txt").write_text("line one\nrefined line\n", encoding="utf-8")

        out_file = state_dir / "substantive_packet.txt"
        sub = _run_cli(
            [
                "packet",
                "--state-dir",
                str(state_dir),
                "--mode",
                "substantive",
                "--files",
                "tracked.txt",
                "--out",
                str(out_file),
                "--json",
            ],
            cwd=self.repo,
        )
        self.assertEqual(sub.returncode, 0, sub.stderr)
        sub_data = json.loads(sub.stdout)
        self.assertEqual(sub_data["baseline_stage"], "implemented")
        self.assertIn("Audit the changed meaning within the chosen surface.", sub_data["packet"])
        self.assertIn("implemented line", sub_data["packet"])
        self.assertIn("refined line", sub_data["packet"])
        self.assertEqual(out_file.read_text(encoding="utf-8"), sub_data["packet"])

        # Wording-only packet
        word = _run_cli(
            [
                "packet",
                "--state-dir",
                str(state_dir),
                "--mode",
                "wording-only",
                "--files",
                "tracked.txt",
                "--stage",
                "task-entry",
                "--editing-intent",
                "Tighten wording without changing guarantees",
            ],
            cwd=self.repo,
        )
        self.assertEqual(word.returncode, 0, word.stderr)
        self.assertIn("Perform a read-only meaning-preservation review.", word.stdout)
        self.assertIn("Tighten wording without changing guarantees", word.stdout)
        self.assertIn("line two", word.stdout)
        self.assertIn("refined line", word.stdout)

        # Claim-review fails when --draft is missing
        missing_draft = _run_cli(
            [
                "packet",
                "--state-dir",
                str(state_dir),
                "--mode",
                "claim-review",
                "--files",
                "tracked.txt",
            ],
            cwd=self.repo,
        )
        self.assertNotEqual(missing_draft.returncode, 0)
        self.assertIn("--draft", missing_draft.stderr)

        # Claim-review succeeds when --draft is supplied
        draft_path = state_dir / "draft.md"
        draft_path.write_text(
            "Status: Hardening complete.\nNext: Run CI.\nChanged: Refined line.\nProof: Unit tests passed.\n",
            encoding="utf-8",
        )
        claim = _run_cli(
            [
                "packet",
                "--state-dir",
                str(state_dir),
                "--mode",
                "claim-review",
                "--files",
                "tracked.txt",
                "--draft",
                str(draft_path),
                "--json",
            ],
            cwd=self.repo,
        )
        self.assertEqual(claim.returncode, 0, claim.stderr)
        claim_data = json.loads(claim.stdout)
        self.assertIn("Complete the scoped correctness re-audit and final claim check below.", claim_data["packet"])
        self.assertIn("Status: Hardening complete.", claim_data["packet"])

    def test_check_whitespace_separates_preexisting_from_introduced(self) -> None:
        state_dir = self._init_state()
        # Unowned dirty file with whitespace error must be ignored
        (self.repo / "unowned.txt").write_text("bad trailing   ", encoding="utf-8")

        res = _run_cli(
            [
                "snapshot",
                "--state-dir",
                str(state_dir),
                "--stage",
                "task-entry",
                "--files",
                "shared.txt",
                "new_owned.txt",
            ],
            cwd=self.repo,
        )
        self.assertEqual(res.returncode, 0, res.stderr)

        # Make clean owned edit in shared.txt (keeping pre-existing trailing space on line 1 untouched)
        (self.repo / "shared.txt").write_text("keep trailing   \nclean line updated\n", encoding="utf-8")
        (self.repo / "new_owned.txt").write_text("clean new file\n", encoding="utf-8")

        ok_res = _run_cli(
            [
                "check-whitespace",
                "--state-dir",
                str(state_dir),
                "--files",
                "shared.txt",
                "new_owned.txt",
                "--json",
            ],
            cwd=self.repo,
        )
        self.assertEqual(ok_res.returncode, 0, ok_res.stdout + ok_res.stderr)
        ok_data = json.loads(ok_res.stdout)
        self.assertTrue(ok_data["ok"])
        self.assertEqual(ok_data["introduced_count"], 0)
        self.assertEqual(ok_data["preexisting_count"], 1)
        self.assertEqual(ok_data["preexisting"][0]["line"], 1)

        # Now introduce trailing whitespace, conflict marker, and missing final newline in owned edits
        (self.repo / "shared.txt").write_text(
            "keep trailing   \n<<<<<<< HEAD\nintroduced trailing   ",
            encoding="utf-8",
        )
        bad_res = _run_cli(
            [
                "check-whitespace",
                "--state-dir",
                str(state_dir),
                "--files",
                "shared.txt",
                "--json",
            ],
            cwd=self.repo,
        )
        self.assertEqual(bad_res.returncode, 1)
        bad_data = json.loads(bad_res.stdout)
        self.assertFalse(bad_data["ok"])
        kinds = {item["kind"] for item in bad_data["introduced"]}
        self.assertEqual(kinds, {"conflict-marker", "trailing-whitespace", "missing-final-newline"})
        self.assertEqual(bad_data["preexisting_count"], 1)

    def test_check_wording_detects_noop_and_accepts_real_change(self) -> None:
        state_dir = self._init_state()
        _run_cli(
            [
                "snapshot",
                "--state-dir",
                str(state_dir),
                "--stage",
                "task-entry",
                "--files",
                "tracked.txt",
            ],
            cwd=self.repo,
        )

        # Identical file via --state-dir --file must fail
        noop = _run_cli(
            [
                "check-wording",
                "--state-dir",
                str(state_dir),
                "--file",
                "tracked.txt",
                "--json",
            ],
            cwd=self.repo,
        )
        self.assertEqual(noop.returncode, 1)
        noop_data = json.loads(noop.stdout)
        self.assertFalse(noop_data["ok"])
        self.assertFalse(noop_data["changed"])
        self.assertIn("byte-identical", noop_data["diagnostic"])

        # Modified file passes
        (self.repo / "tracked.txt").write_text("line one\nline two revised\n", encoding="utf-8")
        changed = _run_cli(
            [
                "check-wording",
                "--state-dir",
                str(state_dir),
                "--file",
                "tracked.txt",
                "--json",
            ],
            cwd=self.repo,
        )
        self.assertEqual(changed.returncode, 0, changed.stderr)
        changed_data = json.loads(changed.stdout)
        self.assertTrue(changed_data["ok"])
        self.assertEqual(changed_data["added_lines"], 1)
        self.assertEqual(changed_data["removed_lines"], 1)

        # Direct --old / --new pair works for both identical and changed
        old_p = state_dir / "old.md"
        new_p = state_dir / "new.md"
        old_p.write_text("hello world\n", encoding="utf-8")
        new_p.write_text("hello world\n", encoding="utf-8")
        pair_noop = _run_cli(["check-wording", "--old", str(old_p), "--new", str(new_p)], cwd=self.repo)
        self.assertEqual(pair_noop.returncode, 1)

        new_p.write_text("hello, world\n", encoding="utf-8")
        pair_ok = _run_cli(["check-wording", "--old", str(old_p), "--new", str(new_p)], cwd=self.repo)
        self.assertEqual(pair_ok.returncode, 0)
        self.assertIn("+1/-1", pair_ok.stdout)

    def test_leading_json_flag_and_non_utf8_diff_in_snapshot(self) -> None:
        res_init = _run_cli(["--json", "init", "--repo", str(self.repo)], cwd=self.repo)
        self.assertEqual(res_init.returncode, 0, res_init.stderr)
        data_init = json.loads(res_init.stdout)
        state_dir = Path(data_init["state_dir"])
        self.addCleanup(shutil.rmtree, state_dir, True)

        # Introduce a tracked Latin-1 file modification in the repo
        latin = self.repo / "latin1.txt"
        latin.write_bytes(b"caf\xe9\n")
        _git_commit_all(self.repo, "Add latin1")
        latin.write_bytes(b"caf\xe9 au lait\n")

        res_snap = _run_cli(
            [
                "--json",
                "snapshot",
                "--state-dir",
                str(state_dir),
                "--stage",
                "task-entry",
                "--files",
                "tracked.txt",
            ],
            cwd=self.repo,
        )
        self.assertEqual(res_snap.returncode, 0, res_snap.stderr)
        snap_data = json.loads(res_snap.stdout)
        self.assertEqual(snap_data["stage"], "task-entry")


if __name__ == "__main__":
    unittest.main()
