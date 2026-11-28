#!/usr/bin/env python3
"""Deterministic state, snapshot, reviewer-packet, and check helper for delivery/hardening workflows.

Subcommands (all accept --json):
  init             Allocate a fresh isolated temp state directory and initialize manifest.json.
  snapshot         Capture exact file contents (including untracked) and git diff HEAD for a stage.
  packet           Assemble a self-contained verbatim reviewer request packet with inline baselines.
  check-whitespace Check only owned files for whitespace issues, separating pre-existing warnings.
  check-wording    Verify a wording-only edit delivers a non-no-op change.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MANIFEST_NAME = "manifest.json"
VALID_STAGES = ("task-entry", "implemented")
VALID_MODES = ("substantive", "wording-only", "claim-review")

CONFLICT_MARKER_RE = re.compile(r"^(?:<{7}(?: |$)|={7}(?: |$)|>{7}(?: |$)|\|{7}(?: |$))")

SUBSTANTIVE_CONTRACT = """\
Audit the changed meaning within the chosen surface. Check a new or strengthened behavioral claim against relevant implementation evidence; a wording-only edit does not authorize tracing the surrounding model for pre-existing defects. Report only issues introduced, extended, or destabilized by the owned change. In branch mode, use the base-branch diff plus any uncommitted working-tree edits. In working-tree mode, use git status --short, git diff HEAD --find-renames=20%, and direct reads of untracked files. If this launch names an explicit scoped file list, audit only those files.

Compatibility evidence: {compatibility_evidence}
The base diff establishes ownership; compare pre-hardening behavior using this supplied evidence, including uncommitted work. Do not infer the initial working tree from the final diff or treat prior defects as requirements. Request missing captured contents from the caller; do not read its scratch directory.

Remain read-only. Do not modify files and do not build, test, or run the project. Recommend the narrowest relevant verification command to the orchestrator instead.

For each finding, include: file:line, concern, proposed fix, expected disposition, patch boundary, and the skill, project rule, or architectural pattern that supports it.

Return scoped findings in one list. Each finding must identify the owned change that gives rise to it. You may suggest a disposition; the orchestrator owns final classification."""

WORDING_ONLY_CONTRACT = """\
Perform a read-only meaning-preservation review. The new text is the editing base; the old text constrains meaning. Judge the claim as a reasonable reader would understand it in context. A merely possible implication is not a stronger guarantee, and preference for the old style is not a finding. Accept ordinary paraphrases.

Return Accepted with a brief rationale, or a list of minimal edits with these fields:
Location | Current words in the new text | Replacement words | Material difference corrected

For each edit, identify the shortest span responsible for the difference and change only those words. Preserve independent improvements, including other changed words in the same phrase. Do not return an unlocalized whole-passage rewrite or replace unaffected wording with the old style. A row may cover the entire supplied text when it is one atomic meaning difference and no independent improvement survives. If every change must be undone, account for each independently in the edit list.

Keep untouched text unchanged. Do not assess whether either version is true, inspect implementation, add severity labels, or propose implementation follow-ups. Return only the acceptance or edit list with its rationale.

Location and necessary prose context: {location_context}
Requested editing improvement: {editing_intent}
Old text:
{old_text}
New text:
{new_text}"""

CLAIM_REVIEW_CONTRACT = """\
Complete the scoped correctness re-audit and final claim check below. Remain read-only; do not build, test, edit, or delegate.

Stage: Hardening complete means the owned audit/fix loop converged, its required reviews finished, and applicable checks required during hardening passed on the final artifacts. It does not mean all runtime proof passed or merge readiness. Project proof explicitly assigned to a later stage may remain pending; an unresolved review finding or required hardening check prevents completion. Use Needs decision for an unresolved disposition and Blocked for an obstacle preventing this stage; do not invent another status.

Scope and authority: {scope_and_authority}
Ownership comparison: {ownership_comparison}
Compatibility comparison: {compatibility_comparison}
Completed reviews and checks: {completed_reviews_and_checks}
Pending project proof: {pending_project_proof}

Derive Claims in project text (maintained claims) from verbatim statements in the scoped final artifacts, including unchanged statements whose behavior this change affects. Cite path and line. Do not substitute implementation summaries or sentences from the draft. Group equivalent statements with every quotation and location. Test names and implementation labels are evidence unless they independently assert a contract.

Read the complete draft supplied below. Derive Claims in final response (report claims) separately from that draft, citing its sections. For each record distinguish where the statement appears from what independently authorizes it: introduced implementation or draft text does not authorize its own behavior. Mark it supported, contradicted, or unestablished, with its scoped evidence or gap. Narrow or remove unsupported introduced assertions; retain independently required obligations as pending when unestablished. Follow the invariant skill's remaining correction rules. Return these columns in both sections:
Verbatim claim and location | Independent authority or introduced text | Disposition and evidence | Supported wording or pending obligation

Return Reviewed response containing the entire supplied draft with only supported wording corrections. Preserve its sections, next actions, limits, and pending authoritative obligations. Do not invent completed work or add assurances. Identify missing inputs or unresolved contradictions as incomplete; request missing captured contents from the caller rather than reading its scratch directory or retrying denied access through another tool. Return ordinary correctness findings separately when applicable.

Complete intended final response:
{draft_text}"""


class WorkflowStateError(Exception):
    """Raised when workflow state or required inputs are invalid."""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _run_git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError:
        return None


def _resolve_repo_root(repo: str | None) -> tuple[Path, bool]:
    start = Path(repo).resolve() if repo else Path.cwd().resolve()
    if not start.exists():
        raise WorkflowStateError(f"Repository path does not exist: {start}")
    result = _run_git(["rev-parse", "--show-toplevel"], cwd=start)
    if result is not None and result.returncode == 0 and result.stdout.strip():
        return Path(result.stdout.strip()).resolve(), True
    return start, False


def _load_manifest(state_dir: Path) -> dict[str, Any]:
    if not state_dir.is_dir():
        raise WorkflowStateError(f"State directory does not exist: {state_dir}")
    manifest_path = state_dir / MANIFEST_NAME
    if not manifest_path.is_file():
        raise WorkflowStateError(f"Manifest not found in state directory: {manifest_path}")
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise WorkflowStateError(f"Could not read manifest {manifest_path}: {exc}") from exc
    if not isinstance(data, dict) or "repo_root" not in data:
        raise WorkflowStateError(f"Malformed manifest in {manifest_path}")
    return data


def _save_manifest(state_dir: Path, manifest: dict[str, Any]) -> None:
    manifest_path = state_dir / MANIFEST_NAME
    tmp_path = state_dir / f".{MANIFEST_NAME}.tmp.{os.getpid()}"
    tmp_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp_path, manifest_path)


def _normalize_owned_path(raw_path: str, repo_root: Path) -> tuple[str, Path]:
    """Resolve raw_path within repo_root and return (posix_relpath, abs_path)."""
    candidate = Path(raw_path)
    if candidate.is_absolute():
        resolved = candidate.resolve()
    else:
        # Prefer path relative to repo_root; fall back to cwd if it resolves inside repo_root.
        repo_candidate = (repo_root / candidate).resolve()
        cwd_candidate = (Path.cwd() / candidate).resolve()
        if repo_candidate.exists() or not cwd_candidate.exists():
            resolved = repo_candidate
        else:
            try:
                cwd_candidate.relative_to(repo_root)
                resolved = cwd_candidate
            except ValueError:
                resolved = repo_candidate
    try:
        rel = resolved.relative_to(repo_root)
    except ValueError as exc:
        raise WorkflowStateError(
            f"Path {raw_path!r} escapes repository root {repo_root}"
        ) from exc
    if rel == Path("."):
        raise WorkflowStateError(f"Owned path must be a file, not the repository root: {raw_path!r}")
    return rel.as_posix(), resolved


def _is_binary(data: bytes) -> bool:
    return b"\x00" in data


def _decode_text(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


def _emit(payload: dict[str, Any], text: str, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(text)


def cmd_init(args: argparse.Namespace) -> int:
    repo_root, is_git = _resolve_repo_root(args.repo)
    state_dir = Path(tempfile.mkdtemp(prefix="hardening-state-")).resolve()
    created_at = datetime.now(timezone.utc).isoformat()
    manifest = {
        "schema_version": 1,
        "state_dir": str(state_dir),
        "repo_root": str(repo_root),
        "is_git_repo": is_git,
        "created_at": created_at,
        "snapshots": {},
    }
    _save_manifest(state_dir, manifest)
    _emit(
        {
            "state_dir": str(state_dir),
            "repo_root": str(repo_root),
            "is_git_repo": is_git,
            "created_at": created_at,
            "manifest": str(state_dir / MANIFEST_NAME),
        },
        str(state_dir),
        args.json,
    )
    return 0


def cmd_snapshot(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).resolve()
    manifest = _load_manifest(state_dir)
    repo_root = Path(manifest["repo_root"]).resolve()
    stage = args.stage

    if not args.files:
        raise WorkflowStateError("--files requires at least one path")

    snapshots = manifest.setdefault("snapshots", {})
    stage_dir = state_dir / "snapshots" / stage
    if stage in snapshots or stage_dir.exists():
        if not args.force:
            raise WorkflowStateError(
                f"Snapshot stage {stage!r} already exists in {state_dir}; pass --force to overwrite"
            )
        if stage_dir.exists():
            shutil.rmtree(stage_dir)

    files_dir = stage_dir / "files"
    files_dir.mkdir(parents=True, exist_ok=True)

    untracked_set: set[str] = set()
    if manifest.get("is_git_repo"):
        untracked_res = _run_git(["ls-files", "--others", "--exclude-standard"], cwd=repo_root)
        if untracked_res is not None and untracked_res.returncode == 0:
            untracked_set = {line for line in untracked_res.stdout.splitlines() if line}

    captured_files: dict[str, dict[str, Any]] = {}
    seen: set[str] = set()
    for raw_path in args.files:
        rel_posix, abs_path = _normalize_owned_path(raw_path, repo_root)
        if rel_posix in seen:
            continue
        seen.add(rel_posix)
        if abs_path.is_dir():
            raise WorkflowStateError(f"Expected file path, got directory: {raw_path!r}")
        if not abs_path.exists():
            captured_files[rel_posix] = {
                "exists": False,
                "missing": True,
                "sha256": None,
                "size": 0,
                "snapshot_file": None,
                "untracked": False,
            }
            continue
        data = abs_path.read_bytes()
        dest = files_dir / rel_posix
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        captured_files[rel_posix] = {
            "exists": True,
            "missing": False,
            "sha256": _sha256_bytes(data),
            "size": len(data),
            "snapshot_file": str(dest.relative_to(state_dir).as_posix()),
            "untracked": rel_posix in untracked_set,
        }

    diff_text = ""
    has_head = False
    status_text = ""
    if manifest.get("is_git_repo"):
        head_check = _run_git(["rev-parse", "--verify", "HEAD"], cwd=repo_root)
        has_head = head_check is not None and head_check.returncode == 0
        if has_head:
            diff_res = _run_git(["diff", "HEAD", "--find-renames=20%"], cwd=repo_root)
            if diff_res is not None and diff_res.returncode == 0:
                diff_text = diff_res.stdout
        status_res = _run_git(["status", "--short"], cwd=repo_root)
        if status_res is not None and status_res.returncode == 0:
            status_text = status_res.stdout

    diff_path = stage_dir / "git_diff_head.patch"
    diff_bytes = diff_text.encode("utf-8")
    diff_path.write_bytes(diff_bytes)

    status_path = stage_dir / "git_status.txt"
    status_path.write_text(status_text, encoding="utf-8")

    captured_at = datetime.now(timezone.utc).isoformat()
    stage_record = {
        "stage": stage,
        "captured_at": captured_at,
        "has_head": has_head,
        "git_diff_head": {
            "path": str(diff_path.relative_to(state_dir).as_posix()),
            "sha256": _sha256_bytes(diff_bytes),
            "size": len(diff_bytes),
        },
        "git_status_path": str(status_path.relative_to(state_dir).as_posix()),
        "files": captured_files,
    }
    snapshots[stage] = stage_record
    _save_manifest(state_dir, manifest)

    missing_count = sum(1 for item in captured_files.values() if item["missing"])
    summary_text = (
        f"Captured stage {stage!r} in {state_dir}: "
        f"{len(captured_files)} file(s) ({missing_count} missing), "
        f"git diff HEAD {len(diff_bytes)} bytes"
    )
    _emit(
        {
            "state_dir": str(state_dir),
            "stage": stage,
            "captured_at": captured_at,
            "file_count": len(captured_files),
            "missing_count": missing_count,
            "files": captured_files,
            "git_diff_head": stage_record["git_diff_head"],
        },
        summary_text,
        args.json,
    )
    return 0


def _select_baseline_stage(manifest: dict[str, Any], requested: str | None) -> str:
    snapshots = manifest.get("snapshots", {})
    if requested:
        if requested not in snapshots:
            raise WorkflowStateError(
                f"Requested snapshot stage {requested!r} is missing from manifest"
            )
        return requested
    if "implemented" in snapshots:
        return "implemented"
    if "task-entry" in snapshots:
        return "task-entry"
    raise WorkflowStateError(
        "No snapshot captured yet; run `snapshot --stage task-entry` or `implemented` first"
    )


def _read_snapshot_file_bytes(state_dir: Path, entry: dict[str, Any]) -> bytes | None:
    if entry.get("missing") or not entry.get("exists"):
        return None
    rel = entry.get("snapshot_file")
    if not rel:
        raise WorkflowStateError("Snapshot entry is missing 'snapshot_file' path")
    path = state_dir / rel
    if not path.is_file():
        raise WorkflowStateError(f"Snapshot artifact missing on disk: {path}")
    return path.read_bytes()


def _format_file_block(label: str, rel_posix: str, content: bytes | None, sha256: str | None) -> str:
    if content is None:
        return f"--- {label}: {rel_posix} (missing) ---\n[File did not exist]\n"
    if _is_binary(content):
        return (
            f"--- {label}: {rel_posix} (binary, {len(content)} bytes, sha256={sha256}) ---\n"
            "[Binary file omitted]\n"
        )
    text = _decode_text(content)
    if text and not text.endswith("\n"):
        text += "\n[no trailing newline]\n"
    return f"--- {label}: {rel_posix} (sha256={sha256}) ---\n{text}"


def cmd_packet(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).resolve()
    manifest = _load_manifest(state_dir)
    repo_root = Path(manifest["repo_root"]).resolve()
    mode = args.mode

    if not args.files:
        raise WorkflowStateError("--files requires at least one owned path")

    baseline_stage = _select_baseline_stage(manifest, args.stage)
    stage_record = manifest["snapshots"][baseline_stage]
    stage_files = stage_record.get("files", {})

    draft_text: str | None = None
    if args.draft:
        draft_path = Path(args.draft)
        if not draft_path.is_file():
            raise WorkflowStateError(f"Draft file does not exist: {draft_path}")
        draft_text = draft_path.read_text(encoding="utf-8")
        if not draft_text.strip():
            raise WorkflowStateError(f"Draft file is empty: {draft_path}")
    elif mode == "claim-review":
        raise WorkflowStateError("--draft <path> is required in claim-review mode")

    normalized_files: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for raw_path in args.files:
        rel_posix, abs_path = _normalize_owned_path(raw_path, repo_root)
        if rel_posix in seen:
            continue
        seen.add(rel_posix)
        if rel_posix not in stage_files:
            raise WorkflowStateError(
                f"File {rel_posix!r} was not captured in snapshot stage {baseline_stage!r}"
            )
        normalized_files.append((rel_posix, abs_path))

    old_blocks: list[str] = []
    new_blocks: list[str] = []
    diff_blocks: list[str] = []
    for rel_posix, abs_path in normalized_files:
        entry = stage_files[rel_posix]
        old_bytes = _read_snapshot_file_bytes(state_dir, entry)
        old_sha = entry.get("sha256")
        if abs_path.exists():
            new_bytes = abs_path.read_bytes()
            new_sha = _sha256_bytes(new_bytes)
        else:
            new_bytes = None
            new_sha = None

        old_blocks.append(_format_file_block(f"Baseline ({baseline_stage})", rel_posix, old_bytes, old_sha))
        new_blocks.append(_format_file_block("Current", rel_posix, new_bytes, new_sha))

        if (old_bytes is None or not _is_binary(old_bytes)) and (
            new_bytes is None or not _is_binary(new_bytes)
        ):
            old_lines = _decode_text(old_bytes).splitlines(keepends=True) if old_bytes is not None else []
            new_lines = _decode_text(new_bytes).splitlines(keepends=True) if new_bytes is not None else []
            unified = "".join(
                difflib.unified_diff(
                    old_lines,
                    new_lines,
                    fromfile=f"a/{rel_posix} ({baseline_stage})",
                    tofile=f"b/{rel_posix} (current)",
                )
            )
            if unified:
                diff_blocks.append(unified)

    git_diff_section = ""
    if manifest.get("is_git_repo"):
        head_check = _run_git(["rev-parse", "--verify", "HEAD"], cwd=repo_root)
        if head_check is not None and head_check.returncode == 0:
            rel_list = [rel for rel, _ in normalized_files]
            diff_res = _run_git(
                ["diff", "HEAD", "--find-renames=20%", "--", *rel_list],
                cwd=repo_root,
            )
            if diff_res is not None and diff_res.returncode == 0 and diff_res.stdout.strip():
                git_diff_section = diff_res.stdout

    file_list_str = ", ".join(rel for rel, _ in normalized_files)
    provenance = f"snapshot stage {baseline_stage!r} captured in {state_dir} at {stage_record.get('captured_at')}"
    baseline_inline = "\n".join(old_blocks).rstrip()
    current_inline = "\n".join(new_blocks).rstrip()
    diff_inline = "\n".join(diff_blocks).rstrip() if diff_blocks else "[No changes between baseline snapshot and current files]"

    if mode == "wording-only":
        editing_intent = args.editing_intent or "[fill: requested editing improvement]"
        location_context = f"Owned files: {file_list_str} (provenance: {provenance})"
        packet = WORDING_ONLY_CONTRACT.format(
            location_context=location_context,
            editing_intent=editing_intent,
            old_text=baseline_inline,
            new_text=current_inline,
        )
        if draft_text is not None:
            packet += f"\n\nSupplied draft:\n{draft_text.rstrip()}\n"
    elif mode == "substantive":
        compatibility_evidence = (
            f"Retained {provenance} for owned files [{file_list_str}]. "
            "Baseline and current contents are supplied inline below."
        )
        parts = [
            SUBSTANTIVE_CONTRACT.format(compatibility_evidence=compatibility_evidence),
            "",
            "=== Scoped Files ===",
            file_list_str,
            "",
            f"=== Retained Baseline Contents ({baseline_stage}) ===",
            baseline_inline,
            "",
            "=== Current File Contents ===",
            current_inline,
            "",
            f"=== Diff ({baseline_stage} -> current) ===",
            diff_inline,
        ]
        if git_diff_section:
            parts.extend(["", "=== git diff HEAD (owned files) ===", git_diff_section.rstrip()])
        if draft_text is not None:
            parts.extend(["", "=== Supplied Draft ===", draft_text.rstrip()])
        packet = "\n".join(parts) + "\n"
    else:  # claim-review
        assert draft_text is not None
        scope_and_authority = f"Owned files: {file_list_str} (current contents supplied inline below)"
        ownership_comparison = f"Repository root: {repo_root}; baseline stage: {baseline_stage}"
        compatibility_comparison = (
            f"Retained {provenance}; exact baseline and current contents supplied inline below."
        )
        completed_reviews = args.completed_checks or "[fill: actual completed reviews, commands, and limits]"
        pending_proof = args.pending_proof or "[fill: pending obligations, required stage, owner, next command]"
        parts = [
            CLAIM_REVIEW_CONTRACT.format(
                scope_and_authority=scope_and_authority,
                ownership_comparison=ownership_comparison,
                compatibility_comparison=compatibility_comparison,
                completed_reviews_and_checks=completed_reviews,
                pending_project_proof=pending_proof,
                draft_text=draft_text.rstrip(),
            ),
            "",
            f"=== Retained Baseline Contents ({baseline_stage}) ===",
            baseline_inline,
            "",
            "=== Current File Contents ===",
            current_inline,
            "",
            f"=== Diff ({baseline_stage} -> current) ===",
            diff_inline,
        ]
        if git_diff_section:
            parts.extend(["", "=== git diff HEAD (owned files) ===", git_diff_section.rstrip()])
        packet = "\n".join(parts) + "\n"

    out_path: str | None = None
    if args.out:
        dest = Path(args.out).resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(packet, encoding="utf-8")
        out_path = str(dest)

    packet_bytes = packet.encode("utf-8")
    _emit(
        {
            "mode": mode,
            "baseline_stage": baseline_stage,
            "state_dir": str(state_dir),
            "files": [rel for rel, _ in normalized_files],
            "out_path": out_path,
            "sha256": _sha256_bytes(packet_bytes),
            "byte_length": len(packet_bytes),
            "packet": packet,
        },
        packet.rstrip("\n"),
        args.json,
    )
    return 0


def _line_issues(lines: list[str]) -> dict[int, list[tuple[str, str]]]:
    """Return {1-based line_no: [(kind, detail), ...]} for trailing whitespace and conflict markers."""
    issues: dict[int, list[tuple[str, str]]] = {}
    for idx, raw_line in enumerate(lines, start=1):
        content = raw_line.rstrip("\r\n")
        if content != content.rstrip(" \t"):
            issues.setdefault(idx, []).append(("trailing-whitespace", "trailing whitespace"))
        if CONFLICT_MARKER_RE.match(content):
            issues.setdefault(idx, []).append(("conflict-marker", f"conflict marker ({content[:7]})"))
    return issues


def _has_missing_final_newline(text: str) -> bool:
    return bool(text) and not text.endswith("\n")


def cmd_check_whitespace(args: argparse.Namespace) -> int:
    state_dir = Path(args.state_dir).resolve()
    manifest = _load_manifest(state_dir)
    repo_root = Path(manifest["repo_root"]).resolve()

    if not args.files:
        raise WorkflowStateError("--files requires at least one owned path")

    task_entry = manifest.get("snapshots", {}).get("task-entry")
    task_entry_files: dict[str, dict[str, Any]] = task_entry.get("files", {}) if task_entry else {}

    introduced: list[dict[str, Any]] = []
    preexisting: list[dict[str, Any]] = []
    checked_files: list[str] = []
    skipped_binary: list[str] = []

    seen: set[str] = set()
    for raw_path in args.files:
        rel_posix, abs_path = _normalize_owned_path(raw_path, repo_root)
        if rel_posix in seen:
            continue
        seen.add(rel_posix)
        checked_files.append(rel_posix)

        if not abs_path.exists():
            continue
        curr_bytes = abs_path.read_bytes()
        if _is_binary(curr_bytes):
            skipped_binary.append(rel_posix)
            continue

        curr_text = _decode_text(curr_bytes)
        curr_lines = curr_text.splitlines(keepends=True)
        curr_line_issues = _line_issues(curr_lines)
        curr_missing_nl = _has_missing_final_newline(curr_text)

        base_bytes: bytes | None = None
        has_baseline = False
        if rel_posix in task_entry_files:
            has_baseline = True
            base_bytes = _read_snapshot_file_bytes(state_dir, task_entry_files[rel_posix])

        if not has_baseline or base_bytes is None or _is_binary(base_bytes):
            # New file or no baseline: every issue is introduced by owned changes.
            for line_no, items in sorted(curr_line_issues.items()):
                for kind, detail in items:
                    introduced.append({"file": rel_posix, "line": line_no, "kind": kind, "detail": detail})
            if curr_missing_nl:
                introduced.append({
                    "file": rel_posix,
                    "line": len(curr_lines),
                    "kind": "missing-final-newline",
                    "detail": "file does not end with a newline",
                })
            continue

        base_text = _decode_text(base_bytes)
        base_lines = base_text.splitlines(keepends=True)
        base_line_issues = _line_issues(base_lines)
        base_missing_nl = _has_missing_final_newline(base_text)

        matcher = difflib.SequenceMatcher(a=base_lines, b=curr_lines, autojunk=False)
        unchanged_curr_to_base: dict[int, int] = {}
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "equal":
                for offset in range(i2 - i1):
                    unchanged_curr_to_base[j1 + offset + 1] = i1 + offset + 1

        for line_no, items in sorted(curr_line_issues.items()):
            base_line_no = unchanged_curr_to_base.get(line_no)
            base_kinds = {k for k, _ in base_line_issues.get(base_line_no, [])} if base_line_no else set()
            for kind, detail in items:
                record = {"file": rel_posix, "line": line_no, "kind": kind, "detail": detail}
                if base_line_no is not None and kind in base_kinds:
                    preexisting.append(record)
                else:
                    introduced.append(record)

        if curr_missing_nl:
            last_curr_line = len(curr_lines)
            last_base_line = len(base_lines)
            record = {
                "file": rel_posix,
                "line": last_curr_line,
                "kind": "missing-final-newline",
                "detail": "file does not end with a newline",
            }
            if base_missing_nl and unchanged_curr_to_base.get(last_curr_line) == last_base_line:
                preexisting.append(record)
            else:
                introduced.append(record)

    ok = len(introduced) == 0
    lines_out: list[str] = []
    if introduced:
        lines_out.append("Introduced or worsened whitespace issues (FAIL):")
        for item in introduced:
            lines_out.append(f"  {item['file']}:{item['line']}: [{item['kind']}] {item['detail']}")
    if preexisting:
        lines_out.append("Pre-existing unrelated whitespace warnings (ignored):")
        for item in preexisting:
            lines_out.append(f"  {item['file']}:{item['line']}: [{item['kind']}] {item['detail']}")
    if not lines_out:
        lines_out.append(f"Whitespace check passed for {len(checked_files)} owned file(s).")

    _emit(
        {
            "ok": ok,
            "checked_files": checked_files,
            "skipped_binary": skipped_binary,
            "baseline_available": task_entry is not None,
            "introduced_count": len(introduced),
            "preexisting_count": len(preexisting),
            "introduced": introduced,
            "preexisting": preexisting,
        },
        "\n".join(lines_out),
        args.json,
    )
    return 0 if ok else 1


def cmd_check_wording(args: argparse.Namespace) -> int:
    using_pair = args.old is not None or args.new is not None
    using_state = args.state_dir is not None or args.file is not None

    if using_pair and using_state:
        raise WorkflowStateError(
            "Use either (--old and --new) OR (--state-dir and --file), not both"
        )
    if using_pair:
        if not (args.old and args.new):
            raise WorkflowStateError("Both --old and --new are required")
        old_path = Path(args.old).resolve()
        new_path = Path(args.new).resolve()
        if not old_path.is_file():
            raise WorkflowStateError(f"Old file does not exist: {old_path}")
        if not new_path.is_file():
            raise WorkflowStateError(f"New file does not exist: {new_path}")
        old_bytes = old_path.read_bytes()
        new_bytes = new_path.read_bytes()
        old_label = str(old_path)
        new_label = str(new_path)
    elif using_state:
        if not (args.state_dir and args.file):
            raise WorkflowStateError("Both --state-dir and --file are required")
        state_dir = Path(args.state_dir).resolve()
        manifest = _load_manifest(state_dir)
        repo_root = Path(manifest["repo_root"]).resolve()
        snapshots = manifest.get("snapshots", {})
        stage = args.stage or ("task-entry" if "task-entry" in snapshots else "implemented")
        if stage not in snapshots:
            raise WorkflowStateError(f"Snapshot stage {stage!r} is missing from manifest")
        rel_posix, abs_path = _normalize_owned_path(args.file, repo_root)
        stage_files = snapshots[stage].get("files", {})
        if rel_posix not in stage_files:
            raise WorkflowStateError(f"File {rel_posix!r} was not captured in snapshot stage {stage!r}")
        old_bytes_opt = _read_snapshot_file_bytes(state_dir, stage_files[rel_posix])
        if old_bytes_opt is None:
            raise WorkflowStateError(
                f"File {rel_posix!r} did not exist at snapshot stage {stage!r}; cannot check wording diff"
            )
        if not abs_path.is_file():
            raise WorkflowStateError(f"Current file does not exist: {abs_path}")
        old_bytes = old_bytes_opt
        new_bytes = abs_path.read_bytes()
        old_label = f"{rel_posix} ({stage})"
        new_label = f"{rel_posix} (current)"
    else:
        raise WorkflowStateError("Provide either --old/--new or --state-dir/--file")

    old_sha = _sha256_bytes(old_bytes)
    new_sha = _sha256_bytes(new_bytes)
    changed = old_bytes != new_bytes

    if not changed:
        msg = (
            f"Wording check FAILED: {new_label} is byte-identical to {old_label} "
            f"(sha256={old_sha[:12]}); requested cleanup was erased or reverted (no-op)."
        )
        _emit(
            {
                "ok": False,
                "changed": False,
                "old": old_label,
                "new": new_label,
                "old_sha256": old_sha,
                "new_sha256": new_sha,
                "added_lines": 0,
                "removed_lines": 0,
                "hunks": 0,
                "diagnostic": msg,
            },
            msg,
            args.json,
        )
        return 1

    old_lines = _decode_text(old_bytes).splitlines(keepends=True)
    new_lines = _decode_text(new_bytes).splitlines(keepends=True)
    diff_lines = list(difflib.unified_diff(old_lines, new_lines, fromfile=old_label, tofile=new_label))
    added = sum(1 for ln in diff_lines if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in diff_lines if ln.startswith("-") and not ln.startswith("---"))
    hunks = sum(1 for ln in diff_lines if ln.startswith("@@ "))
    summary = (
        f"Wording check passed: {new_label} differs from {old_label} "
        f"(+{added}/-{removed} lines across {hunks} hunk(s))."
    )
    _emit(
        {
            "ok": True,
            "changed": True,
            "old": old_label,
            "new": new_label,
            "old_sha256": old_sha,
            "new_sha256": new_sha,
            "added_lines": added,
            "removed_lines": removed,
            "hunks": hunks,
            "diff": "".join(diff_lines),
        },
        summary,
        args.json,
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    top_json_parent = argparse.ArgumentParser(add_help=False)
    top_json_parent.add_argument("--json", action="store_true", help="emit machine-readable JSON")

    json_parent = argparse.ArgumentParser(add_help=False)
    json_parent.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="emit machine-readable JSON",
    )

    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        parents=[top_json_parent],
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", parents=[json_parent], help="allocate a fresh isolated temp state directory")
    p_init.add_argument("--repo", help="repository path (defaults to current working directory)")
    p_init.set_defaults(func=cmd_init)

    p_snap = sub.add_parser("snapshot", parents=[json_parent], help="capture stage file snapshots and git diff HEAD")
    p_snap.add_argument("--state-dir", required=True, help="allocated state directory from init")
    p_snap.add_argument("--stage", required=True, choices=VALID_STAGES, help="snapshot stage name")
    p_snap.add_argument("--files", required=True, nargs="+", help="owned file paths to capture")
    p_snap.add_argument("--force", action="store_true", help="overwrite an existing snapshot stage")
    p_snap.set_defaults(func=cmd_snapshot)

    p_pkt = sub.add_parser("packet", parents=[json_parent], help="assemble a verbatim self-contained reviewer request packet")
    p_pkt.add_argument("--state-dir", required=True, help="allocated state directory from init")
    p_pkt.add_argument("--mode", required=True, choices=VALID_MODES, help="review contract mode")
    p_pkt.add_argument("--files", required=True, nargs="+", help="owned file paths to include")
    p_pkt.add_argument("--stage", choices=VALID_STAGES, help="explicit baseline stage (default: implemented, else task-entry)")
    p_pkt.add_argument("--draft", help="path to complete intended final response draft (required for claim-review)")
    p_pkt.add_argument("--editing-intent", help="requested editing improvement (used in wording-only mode)")
    p_pkt.add_argument("--completed-checks", help="summary of completed checks (optional for claim-review)")
    p_pkt.add_argument("--pending-proof", help="summary of pending project proof (optional for claim-review)")
    p_pkt.add_argument("--out", help="optional path to write the assembled packet")
    p_pkt.set_defaults(func=cmd_packet)

    p_ws = sub.add_parser("check-whitespace", parents=[json_parent], help="check owned files for introduced whitespace issues")
    p_ws.add_argument("--state-dir", required=True, help="allocated state directory from init")
    p_ws.add_argument("--files", required=True, nargs="+", help="owned file paths to check")
    p_ws.set_defaults(func=cmd_check_whitespace)

    p_word = sub.add_parser("check-wording", parents=[json_parent], help="verify a wording-only edit is not a no-op")
    p_word.add_argument("--old", help="path to baseline text file")
    p_word.add_argument("--new", help="path to updated text file")
    p_word.add_argument("--state-dir", help="allocated state directory from init")
    p_word.add_argument("--file", help="owned file path to compare against snapshot")
    p_word.add_argument("--stage", choices=VALID_STAGES, help="snapshot stage to compare against (default: task-entry)")
    p_word.set_defaults(func=cmd_check_wording)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except WorkflowStateError as exc:
        if getattr(args, "json", False):
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
