#!/usr/bin/env python3
"""Capture local skill/agent friction events and promote routing failures to eval cases.

Stdlib-only Python 3.9+ CLI:
- record: append a structured timestamped JSONL entry with a unique ID.
- list: display recorded friction entries (with optional category filter and JSON output).
- promote: convert a missed-trigger or false-trigger entry into a schema-validated
  evals/skill-routing.json case (with duplicate-ID protection and --dry-run preview).
"""

from __future__ import annotations

import argparse
import json
import re
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import routing_probe

REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_LOG_PATH = Path.home() / ".local" / "state" / "making-good-software" / "friction.jsonl"
DEFAULT_CASES_PATH = REPO_ROOT / "evals" / "skill-routing.json"

CATEGORIES = ("missed-trigger", "false-trigger", "wasted-turn", "overridden-rule")
PROMOTABLE_CATEGORIES = ("missed-trigger", "false-trigger")


def _parse_csv(raw: str | None) -> list[str]:
    if not raw:
        return []
    seen: set[str] = set()
    items: list[str] = []
    for part in raw.split(","):
        cleaned = part.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            items.append(cleaned)
    return items


def read_entries(log_path: Path) -> list[dict[str, Any]]:
    """Read all JSONL friction entries from log_path (empty list if file absent)."""
    if not log_path.exists():
        return []
    entries: list[dict[str, Any]] = []
    for lineno, line in enumerate(log_path.read_text(encoding="utf-8").splitlines(), 1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as error:
            raise ValueError(f"{log_path}:{lineno}: invalid JSONL entry ({error})") from error
        if not isinstance(obj, dict):
            raise ValueError(f"{log_path}:{lineno}: entry must be a JSON object")
        entries.append(obj)
    return entries


def _generate_id(existing_ids: set[str], now: datetime) -> str:
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    for _ in range(32):
        candidate = f"fric-{stamp}-{secrets.token_hex(3)}"
        if candidate not in existing_ids:
            return candidate
    raise RuntimeError("could not allocate unique friction entry id")


def record_entry(
    log_path: Path,
    category: str,
    prompt: str,
    expected: list[str] | None = None,
    actual: list[str] | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Validate and append one friction entry to log_path."""
    if category not in CATEGORIES:
        raise ValueError(f"unsupported category {category!r}; expected one of {', '.join(CATEGORIES)}")
    cleaned_prompt = prompt.strip()
    if not cleaned_prompt:
        raise ValueError("prompt must be non-empty")

    existing = read_entries(log_path)
    existing_ids = {str(item.get("id", "")) for item in existing}
    now = datetime.now(timezone.utc)

    entry: dict[str, Any] = {
        "id": _generate_id(existing_ids, now),
        "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "category": category,
        "prompt": cleaned_prompt,
        "expected": list(expected or []),
        "actual": list(actual or []),
        "notes": notes.strip(),
    }

    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
    return entry


def list_entries(log_path: Path, category: str | None = None) -> list[dict[str, Any]]:
    """Return friction entries, optionally filtered by category."""
    entries = read_entries(log_path)
    if category is not None:
        if category not in CATEGORIES:
            raise ValueError(f"unsupported category {category!r}; expected one of {', '.join(CATEGORIES)}")
        entries = [entry for entry in entries if entry.get("category") == category]
    return entries


def _next_case_id(cases: list[dict[str, Any]]) -> str:
    max_num = 0
    for case in cases:
        match = re.fullmatch(r"case-(\d+)", case["id"])
        if match:
            max_num = max(max_num, int(match.group(1)))
    return f"case-{max_num + 1:03d}"


def build_promoted_case(
    entry: dict[str, Any],
    existing_cases: list[dict[str, Any]],
    case_id: str | None = None,
) -> dict[str, Any]:
    """Convert a missed-trigger or false-trigger entry into a routing case object."""
    category = entry.get("category")
    if category not in PROMOTABLE_CATEGORIES:
        raise ValueError(
            f"entry {entry.get('id')!r} has category {category!r}; "
            f"only {', '.join(PROMOTABLE_CATEGORIES)} entries can be promoted to routing cases"
        )

    prompt = entry.get("prompt", "")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError(f"entry {entry.get('id')!r} has an empty prompt")

    expected = [str(x) for x in entry.get("expected", []) if str(x).strip()]
    actual = [str(x) for x in entry.get("actual", []) if str(x).strip()]

    if category == "missed-trigger":
        if not expected:
            raise ValueError(
                f"missed-trigger entry {entry.get('id')!r} must include at least one --expected skill"
            )
        required = expected
        forbidden: list[str] = []
    else:  # false-trigger
        expected_set = set(expected)
        forbidden = [skill for skill in actual if skill not in expected_set]
        if not forbidden:
            raise ValueError(
                f"false-trigger entry {entry.get('id')!r} must include at least one --actual skill not in --expected"
            )
        required = expected

    resolved_id = case_id.strip() if case_id else _next_case_id(existing_cases)
    if not resolved_id:
        raise ValueError("case id must be non-empty")

    existing_ids = {case["id"] for case in existing_cases}
    if resolved_id in existing_ids:
        raise ValueError(f"duplicate case id: {resolved_id}")

    notes = str(entry.get("notes", "")).strip()
    rationale = notes or f"Promoted from friction entry {entry['id']} ({category})."

    case: dict[str, Any] = {
        "id": resolved_id,
        "prompt": prompt.strip(),
        "required": required,
        "forbidden": forbidden,
        "rationale": rationale,
    }
    return case


def promote_entry(
    log_path: Path,
    entry_id: str,
    cases_path: Path,
    case_id: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Promote one friction entry into a schema-validated routing cases JSON file."""
    entries = read_entries(log_path)
    matches = [entry for entry in entries if entry.get("id") == entry_id]
    if not matches:
        raise ValueError(f"friction entry not found: {entry_id}")
    if len(matches) > 1:
        raise ValueError(f"duplicate friction entry id in log: {entry_id}")
    entry = matches[0]

    document = routing_probe.load_json(cases_path)
    existing_cases = routing_probe.cases_from(document)
    new_case = build_promoted_case(entry, existing_cases, case_id=case_id)

    updated_document = {
        "schema_version": document["schema_version"],
        "cases": [*existing_cases, new_case],
    }
    # Validate complete resulting schema before writing.
    routing_probe.cases_from(updated_document)

    if not dry_run:
        lines = ["{", f'  "schema_version": {updated_document["schema_version"]},', '  "cases": [']
        total = len(updated_document["cases"])
        for idx, item in enumerate(updated_document["cases"]):
            comma = "," if idx < total - 1 else ""
            lines.append("    " + json.dumps(item, ensure_ascii=False, separators=(",", ":")) + comma)
        lines.extend(["  ]", "}", ""])
        cases_path.write_text("\n".join(lines), encoding="utf-8")

    return {
        "promoted": not dry_run,
        "dry_run": dry_run,
        "entry_id": entry_id,
        "cases_path": str(cases_path),
        "case": new_case,
    }


def _print_entries(entries: list[dict[str, Any]]) -> None:
    if not entries:
        print("No friction entries found.")
        return
    for entry in entries:
        expected = ",".join(entry.get("expected", [])) or "-"
        actual = ",".join(entry.get("actual", [])) or "-"
        print(f"{entry.get('id')}  {entry.get('timestamp')}  [{entry.get('category')}]")
        print(f"  prompt:   {entry.get('prompt')}")
        print(f"  expected: {expected} | actual: {actual}")
        if entry.get("notes"):
            print(f"  notes:    {entry.get('notes')}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    rec = sub.add_parser("record", help="append a structured friction entry")
    rec.add_argument("--log", type=Path, default=DEFAULT_LOG_PATH, help="path to JSONL friction log")
    rec.add_argument("--category", required=True, choices=CATEGORIES, help="friction category")
    rec.add_argument("--prompt", required=True, help="user prompt that triggered the friction")
    rec.add_argument("--expected", help="comma-separated expected skill names")
    rec.add_argument("--actual", help="comma-separated actual skill names")
    rec.add_argument("--notes", default="", help="optional context or rationale")
    rec.add_argument("--json", action="store_true", help="emit machine-readable JSON")

    lst = sub.add_parser("list", help="list recorded friction entries")
    lst.add_argument("--log", type=Path, default=DEFAULT_LOG_PATH, help="path to JSONL friction log")
    lst.add_argument("--category", choices=CATEGORIES, help="filter by category")
    lst.add_argument("--json", action="store_true", help="emit machine-readable JSON")

    prm = sub.add_parser("promote", help="promote a missed/false-trigger entry into routing cases")
    prm.add_argument("--log", type=Path, default=DEFAULT_LOG_PATH, help="path to JSONL friction log")
    prm.add_argument("--id", required=True, dest="entry_id", help="friction entry ID to promote")
    prm.add_argument("--cases", type=Path, default=DEFAULT_CASES_PATH, help="target skill-routing.json path")
    prm.add_argument("--case-id", help="explicit case ID (default: next case-NNN)")
    prm.add_argument("--dry-run", action="store_true", help="preview promoted case without modifying --cases")
    prm.add_argument("--json", action="store_true", help="emit machine-readable JSON")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "record":
            entry = record_entry(
                log_path=args.log,
                category=args.category,
                prompt=args.prompt,
                expected=_parse_csv(args.expected),
                actual=_parse_csv(args.actual),
                notes=args.notes,
            )
            if args.json:
                print(json.dumps(entry, ensure_ascii=False, indent=2, sort_keys=True))
            else:
                print(f"Recorded {entry['id']} ({entry['category']}) to {args.log}")
            return 0

        if args.command == "list":
            entries = list_entries(log_path=args.log, category=args.category)
            if args.json:
                print(json.dumps(entries, ensure_ascii=False, indent=2, sort_keys=True))
            else:
                _print_entries(entries)
            return 0

        result = promote_entry(
            log_path=args.log,
            entry_id=args.entry_id,
            cases_path=args.cases,
            case_id=args.case_id,
            dry_run=args.dry_run,
        )
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        else:
            action = "Dry-run preview for" if result["dry_run"] else "Promoted"
            print(f"{action} {result['entry_id']} -> {result['case']['id']} ({result['cases_path']}):")
            print(json.dumps(result["case"], ensure_ascii=False, indent=2))
        return 0
    except ValueError as error:
        print(f"log_friction: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
