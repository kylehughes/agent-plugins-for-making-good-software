#!/usr/bin/env python3
"""Tiered evaluation runner for repository gates, routing collision audits, and ablations.

Stdlib-only Python 3.9+ CLI:
- --tier 0: deterministic repository verification gates (unit tests, validator,
  manifest sync check when present, catalog description budgets, shipped helper
  script syntax/self-checks).
- --tier 1: cross-skill routing prompt export and deterministic description
  collision and coverage audit.
- --ablate <file>: baseline vs candidate diff, char/line/clause deltas, and A/B
  comparison prompt bundle export.
"""

from __future__ import annotations

import argparse
import difflib
import json
import py_compile
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import routing_probe
import skill_catalog
import validate

REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_CASES_PATH = REPO_ROOT / "evals" / "skill-routing.json"
DEFAULT_COLLISION_THRESHOLD = 0.65

STOP_WORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in",
    "into", "is", "it", "not", "of", "on", "or", "that", "the", "this", "to",
    "use", "when", "with",
})

CommandRunner = Callable[[list[str], Path], subprocess.CompletedProcess[str]]


def _default_run_cmd(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def _summarize_output(stdout: str, stderr: str, limit: int = 800) -> str:
    combined = "\n".join(part.strip() for part in (stdout, stderr) if part and part.strip())
    if len(combined) <= limit:
        return combined
    return combined[:limit] + "\n... (truncated)"


def check_catalog_budgets(repo_root: Path = REPO_ROOT) -> tuple[bool, dict[str, Any]]:
    """Verify per-item and aggregate discovery description character budgets."""
    catalog = skill_catalog._catalog(repo_root)
    violations: list[str] = []

    for skill in catalog["skills"]:
        chars = skill["description_chars"]
        if chars > validate.MAX_SKILL_DESCRIPTION_CHARS:
            violations.append(
                f"{skill['path']}: description is {chars} chars "
                f"(limit {validate.MAX_SKILL_DESCRIPTION_CHARS})"
            )

    for agent in catalog["agents"]:
        chars = agent["description_chars"]
        if chars > validate.MAX_AGENT_DESCRIPTION_CHARS:
            violations.append(
                f"{agent['path']}: description is {chars} chars "
                f"(limit {validate.MAX_AGENT_DESCRIPTION_CHARS})"
            )

    totals = catalog["totals"]
    if totals["skill_description_chars"] > validate.MAX_TOTAL_SKILL_DESCRIPTION_CHARS:
        violations.append(
            f"total skill descriptions: {totals['skill_description_chars']} chars "
            f"(limit {validate.MAX_TOTAL_SKILL_DESCRIPTION_CHARS})"
        )
    if totals["agent_description_chars"] > validate.MAX_TOTAL_AGENT_DESCRIPTION_CHARS:
        violations.append(
            f"total agent descriptions: {totals['agent_description_chars']} chars "
            f"(limit {validate.MAX_TOTAL_AGENT_DESCRIPTION_CHARS})"
        )

    details = {
        "skill_count": totals["skill_count"],
        "skill_description_chars": totals["skill_description_chars"],
        "max_skill_description_chars": validate.MAX_SKILL_DESCRIPTION_CHARS,
        "max_total_skill_description_chars": validate.MAX_TOTAL_SKILL_DESCRIPTION_CHARS,
        "agent_count": totals["agent_count"],
        "agent_description_chars": totals["agent_description_chars"],
        "max_agent_description_chars": validate.MAX_AGENT_DESCRIPTION_CHARS,
        "max_total_agent_description_chars": validate.MAX_TOTAL_AGENT_DESCRIPTION_CHARS,
        "violations": violations,
    }
    return len(violations) == 0, details


def check_plugin_scripts(
    repo_root: Path = REPO_ROOT,
    python_executable: str = sys.executable,
    run_cmd: CommandRunner | None = None,
) -> tuple[bool, dict[str, Any]]:
    """Compile and self-check every shipped Python helper under plugins/*/skills/*/scripts/."""
    runner = run_cmd or _default_run_cmd
    scripts = sorted((repo_root / "plugins").glob("*/skills/*/scripts/*.py"))
    checked: list[dict[str, Any]] = []
    failures: list[str] = []

    with tempfile.TemporaryDirectory(prefix="eval-pycompile-") as tmpdir:
        tmp_path = Path(tmpdir)
        for index, script in enumerate(scripts):
            rel = str(script.relative_to(repo_root))
            entry: dict[str, Any] = {"path": rel, "syntax_ok": True, "self_check": None, "ok": True}
            cfile = tmp_path / f"mod_{index}.pyc"
            try:
                py_compile.compile(str(script), cfile=str(cfile), doraise=True)
            except py_compile.PyCompileError as error:
                entry["syntax_ok"] = False
                entry["ok"] = False
                entry["error"] = str(error)
                failures.append(f"{rel}: syntax error: {error}")
                checked.append(entry)
                continue

            if script.name == "lint_goal.py":
                cmd = [python_executable, str(script), "--self-test"]
                mode = "--self-test"
            elif script.name == "validate_skill.py":
                cmd = [python_executable, str(script), "--skip-swift", "--skip-official"]
                mode = "--skip-swift --skip-official"
            else:
                cmd = [python_executable, str(script), "--help"]
                mode = "--help"

            result = runner(cmd, repo_root)
            entry["self_check"] = mode
            entry["returncode"] = result.returncode
            if result.returncode != 0:
                entry["ok"] = False
                summary = _summarize_output(result.stdout, result.stderr)
                entry["error"] = summary
                failures.append(f"{rel} ({mode}): exit {result.returncode}: {summary}")
            checked.append(entry)

    return len(failures) == 0, {
        "script_count": len(scripts),
        "scripts": checked,
        "failures": failures,
    }


def run_tier0(
    repo_root: Path = REPO_ROOT,
    python_executable: str = sys.executable,
    run_cmd: CommandRunner | None = None,
) -> dict[str, Any]:
    """Run deterministic Tier 0 repository verification gates in sequence."""
    runner = run_cmd or _default_run_cmd
    steps: list[dict[str, Any]] = []

    def record_subprocess_step(name: str, command: list[str]) -> None:
        started = time.monotonic()
        result = runner(command, repo_root)
        elapsed = round(time.monotonic() - started, 3)
        ok = result.returncode == 0
        step: dict[str, Any] = {
            "name": name,
            "status": "pass" if ok else "fail",
            "command": command,
            "returncode": result.returncode,
            "duration_seconds": elapsed,
        }
        if not ok:
            step["output"] = _summarize_output(result.stdout, result.stderr)
        steps.append(step)

    # 1. Unit tests
    record_subprocess_step(
        "unittest",
        [python_executable, "-m", "unittest", "discover", "-s", "scripts", "-p", "test_*.py"],
    )

    # 2. Repository validator
    record_subprocess_step(
        "validate",
        [python_executable, str(repo_root / "scripts" / "validate.py")],
    )

    # 3. Manifest sync check (when present)
    sync_script = repo_root / "scripts" / "sync_manifests.py"
    if sync_script.is_file():
        record_subprocess_step(
            "sync_manifests",
            [python_executable, str(sync_script), "--check"],
        )
    else:
        steps.append({
            "name": "sync_manifests",
            "status": "skipped",
            "reason": "scripts/sync_manifests.py not present in this checkout",
            "duration_seconds": 0.0,
        })

    # 4. Catalog description budgets
    started = time.monotonic()
    budgets_ok, budget_details = check_catalog_budgets(repo_root)
    steps.append({
        "name": "catalog_budgets",
        "status": "pass" if budgets_ok else "fail",
        "duration_seconds": round(time.monotonic() - started, 3),
        "details": budget_details,
    })

    # 5. Shipped plugin helper scripts
    started = time.monotonic()
    scripts_ok, script_details = check_plugin_scripts(
        repo_root=repo_root,
        python_executable=python_executable,
        run_cmd=runner,
    )
    steps.append({
        "name": "plugin_scripts",
        "status": "pass" if scripts_ok else "fail",
        "duration_seconds": round(time.monotonic() - started, 3),
        "details": script_details,
    })

    failed_steps = [step["name"] for step in steps if step["status"] == "fail"]
    return {
        "tier": 0,
        "ok": len(failed_steps) == 0,
        "steps": steps,
        "failed_steps": failed_steps,
    }


def _description_tokens(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", text.lower())
        if token not in STOP_WORDS and len(token) > 1
    }


def audit_collisions(
    skills: dict[str, str],
    cases: list[dict[str, Any]],
    threshold: float = DEFAULT_COLLISION_THRESHOLD,
) -> dict[str, Any]:
    """Perform deterministic routing coverage and description collision checks."""
    known = set(skills)
    unknown_skills: list[dict[str, str]] = []
    required_skills: set[str] = set()
    forbidden_skills: set[str] = set()

    for case in cases:
        case_id = case["id"]
        for field_name, bucket in (("required", required_skills), ("forbidden", forbidden_skills)):
            for skill_name in case[field_name]:
                if skill_name not in known:
                    unknown_skills.append({
                        "case_id": case_id,
                        "field": field_name,
                        "skill": skill_name,
                    })
                else:
                    bucket.add(skill_name)

    exact_duplicates: list[list[str]] = []
    collisions: list[dict[str, Any]] = []
    names = sorted(skills)
    normalized = {name: " ".join(skills[name].lower().split()) for name in names}
    tokens = {name: _description_tokens(skills[name]) for name in names}

    for i, name_a in enumerate(names):
        for name_b in names[i + 1 :]:
            if normalized[name_a] == normalized[name_b]:
                exact_duplicates.append([name_a, name_b])
            union = tokens[name_a] | tokens[name_b]
            shared = tokens[name_a] & tokens[name_b]
            jaccard = (len(shared) / len(union)) if union else 0.0
            if jaccard >= threshold:
                collisions.append({
                    "skill_a": name_a,
                    "skill_b": name_b,
                    "jaccard": round(jaccard, 4),
                    "shared_tokens": sorted(shared),
                })

    collisions.sort(key=lambda item: (-item["jaccard"], item["skill_a"], item["skill_b"]))

    covered = sorted(required_skills)
    uncovered = sorted(known - required_skills)
    forbidden_only = sorted(forbidden_skills - required_skills)

    return {
        "threshold": threshold,
        "unknown_skills": unknown_skills,
        "exact_duplicates": exact_duplicates,
        "collisions": collisions,
        "coverage": {
            "total_skills": len(known),
            "case_count": len(cases),
            "covered_count": len(covered),
            "uncovered_count": len(uncovered),
            "covered_skills": covered,
            "uncovered_skills": uncovered,
            "forbidden_only_skills": forbidden_only,
        },
        "ok": not unknown_skills and not exact_duplicates and not collisions,
    }


def run_tier1(
    repo_root: Path = REPO_ROOT,
    cases_path: Path = DEFAULT_CASES_PATH,
    output_dir: Path | None = None,
    dry_run: bool = False,
    threshold: float = DEFAULT_COLLISION_THRESHOLD,
) -> dict[str, Any]:
    """Export cross-skill routing prompt and run deterministic collision audit."""
    catalog = skill_catalog._catalog(repo_root)
    skills = routing_probe.catalog_skills(catalog)
    cases = routing_probe.cases_from(routing_probe.load_json(cases_path))

    out_dir = Path(output_dir) if output_dir is not None else Path(tempfile.mkdtemp(prefix="eval-tier1-"))
    out_dir.mkdir(parents=True, exist_ok=True)

    catalog_file = out_dir / "catalog.json"
    prompt_file = out_dir / "routing-prompt.txt"
    audit_file = out_dir / "collision-audit.json"

    catalog_file.write_text(json.dumps(catalog, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    prompt_text = routing_probe.export_prompt(skills, cases)
    prompt_file.write_text(prompt_text, encoding="utf-8")

    audit = audit_collisions(skills, cases, threshold=threshold)
    audit_file.write_text(json.dumps(audit, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    return {
        "tier": 1,
        "dry_run": dry_run,
        "ok": audit["ok"],
        "output_dir": str(out_dir),
        "catalog_path": str(catalog_file),
        "prompt_path": str(prompt_file),
        "audit_path": str(audit_file),
        "prompt_chars": len(prompt_text),
        "audit": audit,
    }


def count_clauses(text: str) -> int:
    """Count distinct instructional clauses in Markdown text (outside frontmatter and code fences)."""
    lines = text.splitlines()
    in_frontmatter = bool(lines and lines[0].strip() == "---")
    fence: str | None = None
    clauses = 0

    for index, line in enumerate(lines):
        if in_frontmatter:
            if index > 0 and line.strip() == "---":
                in_frontmatter = False
            continue
        fence_match = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence:
            if fence_match and fence_match.group(1)[0] == fence[0] and len(fence_match.group(1)) >= len(fence) and not fence_match.group(2).strip():
                fence = None
            continue
        if fence_match:
            fence = fence_match.group(1)
            continue

        stripped = line.strip()
        if not stripped or stripped.startswith("#") or re.fullmatch(r"[-|:\s]+", stripped):
            continue
        # Strip leading list markers.
        cleaned = re.sub(r"^(?:[-*+]|\d+\.)\s+", "", stripped)
        parts = [part.strip() for part in re.split(r"(?<=[.!?])\s+", cleaned) if part.strip()]
        clauses += max(1, len(parts))

    return clauses


def _read_git_blob(ref: str, rel_path: str, repo_root: Path) -> str:
    result = subprocess.run(
        ["git", "show", f"{ref}:{rel_path}"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise ValueError(f"could not read {ref}:{rel_path}: {result.stderr.strip()}")
    return result.stdout


def run_ablate(
    target_file: Path,
    baseline_ref: str | None = None,
    candidate_path: Path | None = None,
    output_dir: Path | None = None,
    repo_root: Path = REPO_ROOT,
) -> dict[str, Any]:
    """Compare a baseline skill/agent against a candidate and export an A/B prompt bundle."""
    resolved_target = target_file if target_file.is_absolute() else (repo_root / target_file)
    resolved_target = resolved_target.resolve()

    if candidate_path is not None:
        resolved_candidate = candidate_path if candidate_path.is_absolute() else (repo_root / candidate_path)
        resolved_candidate = resolved_candidate.resolve()
        if not resolved_candidate.is_file():
            raise ValueError(f"candidate file does not exist: {candidate_path}")
        candidate_text = resolved_candidate.read_text(encoding="utf-8")
        candidate_label = str(candidate_path)

        if baseline_ref is not None:
            try:
                rel_path = resolved_target.relative_to(repo_root.resolve()).as_posix()
            except ValueError as error:
                raise ValueError(f"target file is outside repo root for git ref {baseline_ref!r}: {target_file}") from error
            baseline_text = _read_git_blob(baseline_ref, rel_path, repo_root)
            baseline_label = f"{baseline_ref}:{rel_path}"
        else:
            if not resolved_target.is_file():
                raise ValueError(f"baseline file does not exist: {target_file}")
            baseline_text = resolved_target.read_text(encoding="utf-8")
            baseline_label = str(target_file)
    else:
        if not resolved_target.is_file():
            raise ValueError(f"target file does not exist: {target_file}")
        ref = baseline_ref or "HEAD"
        try:
            rel_path = resolved_target.relative_to(repo_root.resolve()).as_posix()
        except ValueError as error:
            raise ValueError(f"target file is outside repo root for git ref {ref!r}: {target_file}") from error
        baseline_text = _read_git_blob(ref, rel_path, repo_root)
        baseline_label = f"{ref}:{rel_path}"
        candidate_text = resolved_target.read_text(encoding="utf-8")
        candidate_label = f"working-tree:{rel_path}"

    baseline_metrics = {
        "chars": len(baseline_text),
        "lines": len(baseline_text.splitlines()),
        "clauses": count_clauses(baseline_text),
    }
    candidate_metrics = {
        "chars": len(candidate_text),
        "lines": len(candidate_text.splitlines()),
        "clauses": count_clauses(candidate_text),
    }
    delta = {
        key: candidate_metrics[key] - baseline_metrics[key]
        for key in ("chars", "lines", "clauses")
    }

    diff_lines = list(
        difflib.unified_diff(
            baseline_text.splitlines(keepends=True),
            candidate_text.splitlines(keepends=True),
            fromfile=f"baseline ({baseline_label})",
            tofile=f"candidate ({candidate_label})",
        )
    )
    diff_text = "".join(diff_lines)

    out_dir = Path(output_dir) if output_dir is not None else Path(tempfile.mkdtemp(prefix="eval-ablate-"))
    out_dir.mkdir(parents=True, exist_ok=True)

    baseline_out = out_dir / "baseline.md"
    candidate_out = out_dir / "candidate.md"
    diff_out = out_dir / "diff.patch"
    prompt_out = out_dir / "comparison-prompt.md"
    summary_out = out_dir / "summary.json"

    baseline_out.write_text(baseline_text, encoding="utf-8")
    candidate_out.write_text(candidate_text, encoding="utf-8")
    diff_out.write_text(diff_text, encoding="utf-8")

    comparison_prompt = "\n".join([
        "# Clause-Pruning Ablation Comparison",
        "",
        "Compare Variant A (baseline) and Variant B (candidate) for the same skill/agent artifact.",
        "Evaluate whether removing or tightening clauses in Variant B preserves all concrete behavioral",
        "requirements, safety boundaries, and edge-case guidance without silent regressions.",
        "",
        "## Quantitative Delta",
        "",
        f"- Baseline: `{baseline_label}` ({baseline_metrics['chars']} chars, {baseline_metrics['lines']} lines, {baseline_metrics['clauses']} clauses)",
        f"- Candidate: `{candidate_label}` ({candidate_metrics['chars']} chars, {candidate_metrics['lines']} lines, {candidate_metrics['clauses']} clauses)",
        f"- Delta: {delta['chars']:+d} chars, {delta['lines']:+d} lines, {delta['clauses']:+d} clauses",
        "",
        "## Unified Diff",
        "",
        "```diff",
        diff_text.rstrip("\n") if diff_text else "(no textual differences)",
        "```",
        "",
        "## Variant A (Baseline)",
        "",
        "````markdown",
        baseline_text.rstrip("\n"),
        "````",
        "",
        "## Variant B (Candidate)",
        "",
        "````markdown",
        candidate_text.rstrip("\n"),
        "````",
        "",
        "## Evaluation Questions",
        "",
        "1. Which concrete rules, edge cases, or failure-mode guards were removed or weakened in Variant B?",
        "2. Could a representative task produce a worse outcome under Variant B than Variant A? Give a concrete prompt.",
        "3. Recommendation: `keep-candidate`, `restore-specific-clauses`, or `reject-ablation`.",
        "",
    ])
    prompt_out.write_text(comparison_prompt, encoding="utf-8")

    summary = {
        "mode": "ablate",
        "ok": True,
        "baseline_label": baseline_label,
        "candidate_label": candidate_label,
        "baseline": baseline_metrics,
        "candidate": candidate_metrics,
        "delta": delta,
        "has_diff": bool(diff_text),
        "output_dir": str(out_dir),
        "files": {
            "baseline": str(baseline_out),
            "candidate": str(candidate_out),
            "diff": str(diff_out),
            "comparison_prompt": str(prompt_out),
            "summary": str(summary_out),
        },
    }
    summary_out.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return summary


def _print_tier0(report: dict[str, Any]) -> None:
    print("Tier 0 verification:")
    for step in report["steps"]:
        status = step["status"].upper()
        extra = ""
        if status == "SKIPPED":
            extra = f" ({step.get('reason', '')})"
        elif step["name"] == "catalog_budgets" and "details" in step:
            d = step["details"]
            extra = (
                f" (skills: {d['skill_count']}/{d['skill_description_chars']} chars, "
                f"agents: {d['agent_count']}/{d['agent_description_chars']} chars)"
            )
        elif step["name"] == "plugin_scripts" and "details" in step:
            extra = f" ({step['details']['script_count']} scripts checked)"
        print(f"  [{status}] {step['name']} ({step['duration_seconds']:.2f}s){extra}")
        if status == "FAIL":
            if "output" in step and step["output"]:
                for line in step["output"].splitlines():
                    print(f"    | {line}")
            details = step.get("details", {})
            for item in details.get("violations", []) + details.get("failures", []):
                print(f"    | {item}")
    if report["ok"]:
        print("Tier 0: PASS")
    else:
        print(f"Tier 0: FAIL ({', '.join(report['failed_steps'])})")


def _print_tier1(report: dict[str, Any]) -> None:
    audit = report["audit"]
    cov = audit["coverage"]
    mode = "dry-run" if report["dry_run"] else "export"
    print(f"Tier 1 routing probe ({mode}):")
    print(f"  Output dir: {report['output_dir']}")
    print(f"  Prompt exported: {report['prompt_path']} ({report['prompt_chars']} chars)")
    print(
        f"  Coverage: {cov['covered_count']}/{cov['total_skills']} skills covered across "
        f"{cov['case_count']} cases"
    )
    if cov["uncovered_skills"]:
        print(f"  Uncovered skills ({cov['uncovered_count']}): {', '.join(cov['uncovered_skills'])}")
    if audit["unknown_skills"]:
        print("  Unknown skills in cases:")
        for item in audit["unknown_skills"]:
            print(f"    - {item['case_id']} ({item['field']}): {item['skill']}")
    if audit["exact_duplicates"]:
        print("  Exact duplicate descriptions:")
        for a, b in audit["exact_duplicates"]:
            print(f"    - {a} == {b}")
    if audit["collisions"]:
        print(f"  Description collisions (Jaccard >= {audit['threshold']}):")
        for item in audit["collisions"]:
            print(f"    - {item['skill_a']} <-> {item['skill_b']} (jaccard={item['jaccard']})")
    else:
        print(f"  Description collisions (Jaccard >= {audit['threshold']}): none")
    print("Tier 1: PASS" if report["ok"] else "Tier 1: FAIL")


def _print_ablate(report: dict[str, Any]) -> None:
    b = report["baseline"]
    c = report["candidate"]
    d = report["delta"]
    print("Ablation comparison bundle:")
    print(f"  Baseline:  {report['baseline_label']} ({b['chars']} chars, {b['lines']} lines, {b['clauses']} clauses)")
    print(f"  Candidate: {report['candidate_label']} ({c['chars']} chars, {c['lines']} lines, {c['clauses']} clauses)")
    print(f"  Delta:     {d['chars']:+d} chars, {d['lines']:+d} lines, {d['clauses']:+d} clauses")
    print(f"  Bundle:    {report['output_dir']}")
    print(f"  Prompt:    {report['files']['comparison_prompt']}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--tier", type=int, choices=(0, 1), help="evaluation tier to execute (0 or 1)")
    mode.add_argument("--ablate", type=Path, metavar="FILE", help="skill or agent file to ablate/compare")

    parser.add_argument("--dry-run", action="store_true", help="Tier 1: export prompt and run deterministic collision audit without model execution")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES_PATH, help="Tier 1: routing cases JSON file")
    parser.add_argument("--threshold", type=float, default=DEFAULT_COLLISION_THRESHOLD, help="Tier 1: token Jaccard collision threshold (default: 0.65)")
    parser.add_argument("--baseline", metavar="GIT_REF", help="Ablate: baseline git ref (default: HEAD when --candidate is omitted)")
    parser.add_argument("--candidate", type=Path, metavar="PATH", help="Ablate: explicit candidate file path")
    parser.add_argument("--output-dir", type=Path, help="Output directory for Tier 1 or ablation bundle")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT, help="Repository root override")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.tier == 0:
            report = run_tier0(repo_root=args.repo_root)
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
            else:
                _print_tier0(report)
            return 0 if report["ok"] else 1

        if args.tier == 1:
            report = run_tier1(
                repo_root=args.repo_root,
                cases_path=args.cases,
                output_dir=args.output_dir,
                dry_run=args.dry_run,
                threshold=args.threshold,
            )
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
            else:
                _print_tier1(report)
            return 0 if report["ok"] else 1

        report = run_ablate(
            target_file=args.ablate,
            baseline_ref=args.baseline,
            candidate_path=args.candidate,
            output_dir=args.output_dir,
            repo_root=args.repo_root,
        )
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            _print_ablate(report)
        return 0
    except ValueError as error:
        print(f"eval_runner: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
