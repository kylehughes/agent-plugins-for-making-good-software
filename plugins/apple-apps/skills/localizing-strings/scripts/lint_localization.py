#!/usr/bin/env python3
"""Deterministic Swift localization linter for likely hardcoded UIKit/AppKit/accessibility strings.

Scans Swift files for bare string literals assigned to user-facing UIKit/AppKit/accessibility
setters (`.text = "..."`, `.title = "..."`, `.placeholder = "..."`, `setTitle("...",`,
`accessibilityLabel = "..."`, `accessibilityHint = "..."`) while ignoring:
  - comments and unrelated string literals
  - String(localized:) / NSLocalizedString / LocalizedStringResource
  - empty, whitespace-only, symbol-only, or pure-interpolation literals
  - accessibilityIdentifier
  - Logger / os_log / print / debugPrint / fatalError / precondition / assert
  - SwiftUI Text("...") and similar LocalizedStringKey initializers
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

# Patterns matched against code where comments are stripped and string literals are
# replaced by sentinel placeholders `__STR_0__`, `__STR_1__`, ...
UI_SETTER_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("hardcoded-text", re.compile(r"\.text\s*=\s*(__STR_(\d+)__)")),
    ("hardcoded-title", re.compile(r"\.title\s*=\s*(__STR_(\d+)__)")),
    ("hardcoded-placeholder", re.compile(r"\.placeholder\s*=\s*(__STR_(\d+)__)")),
    ("hardcoded-set-title", re.compile(r"\bsetTitle\s*\(\s*(__STR_(\d+)__)\s*,")),
    ("hardcoded-accessibility-label", re.compile(r"\baccessibilityLabel\s*=\s*(__STR_(\d+)__)")),
    ("hardcoded-accessibility-hint", re.compile(r"\baccessibilityHint\s*=\s*(__STR_(\d+)__)")),
]

NON_UI_CONTEXT_RE = re.compile(
    r"\b(?:Logger|os_log|print|debugPrint|fatalError|precondition|preconditionFailure|"
    r"assertionFailure|assert|accessibilityIdentifier)\b"
)

ESCAPE_RE = re.compile(r"\\(?:\([^)]*\)|u\{[0-9A-Fa-f]+\}|.)")


def _extract_strings_and_strip_comments(source: str) -> tuple[str, list[tuple[str, int, str]]]:
    """Strip comments and replace Swift string literals with `__STR_<idx>__` tokens.

    Returns (transformed_code, strings) where each entry is (raw_literal, 1-based line, inner_text).
    """
    n = len(source)
    out: list[str] = []
    strings: list[tuple[str, int, str]] = []
    line = 1
    i = 0

    while i < n:
        ch = source[i]
        if ch == "\n":
            out.append("\n")
            line += 1
            i += 1
            continue
        # Line comment
        if ch == "/" and i + 1 < n and source[i + 1] == "/":
            i += 2
            while i < n and source[i] != "\n":
                i += 1
            out.append(" ")
            continue
        # Nested block comment
        if ch == "/" and i + 1 < n and source[i + 1] == "*":
            depth = 1
            i += 2
            while i < n and depth > 0:
                if source[i] == "\n":
                    out.append("\n")
                    line += 1
                    i += 1
                elif source[i] == "/" and i + 1 < n and source[i + 1] == "*":
                    depth += 1
                    i += 2
                elif source[i] == "*" and i + 1 < n and source[i + 1] == "/":
                    depth -= 1
                    i += 2
                else:
                    i += 1
            out.append(" ")
            continue
        # Swift string literal (normal, multiline, or raw #"..."#)
        if ch == "#" or ch == '"':
            j = i
            hashes = 0
            while j < n and source[j] == "#":
                hashes += 1
                j += 1
            if j < n and source[j] == '"':
                start_line = line
                multiline = source[j : j + 3] == '"""'
                quote_len = 3 if multiline else 1
                content_start = j + quote_len
                k = content_start
                newlines_inside = 0
                closed = False
                while k < n:
                    if source[k] == "\n":
                        if not multiline:
                            break
                        newlines_inside += 1
                        k += 1
                        continue
                    if source[k] == "\\" and source[k + 1 : k + 1 + hashes] == "#" * hashes:
                        k += 1 + hashes
                        if k < n:
                            if source[k] == "(":
                                # Walk balanced parens for string interpolation, skipping nested strings
                                p_depth = 1
                                k += 1
                                while k < n and p_depth > 0:
                                    if source[k] == '"':
                                        k += 1
                                        while k < n and source[k] != '"' and source[k] != "\n":
                                            if source[k] == "\\" and k + 1 < n:
                                                k += 2
                                            else:
                                                k += 1
                                        if k < n and source[k] == '"':
                                            k += 1
                                        continue
                                    if source[k] == "(":
                                        p_depth += 1
                                    elif source[k] == ")":
                                        p_depth -= 1
                                    elif source[k] == "\n":
                                        newlines_inside += 1
                                    k += 1
                            else:
                                if source[k] == "\n":
                                    newlines_inside += 1
                                k += 1
                        continue
                    if (
                        source[k : k + quote_len] == ('"""' if multiline else '"')
                        and source[k + quote_len : k + quote_len + hashes] == "#" * hashes
                    ):
                        inner = source[content_start:k]
                        raw_lit = source[i : k + quote_len + hashes]
                        idx = len(strings)
                        strings.append((raw_lit, start_line, inner))
                        out.append(f"__STR_{idx}__")
                        if newlines_inside:
                            out.append("\n" * newlines_inside)
                            line += newlines_inside
                        i = k + quote_len + hashes
                        closed = True
                        break
                    k += 1
                if not closed:
                    out.append(ch)
                    i += 1
                continue
        out.append(ch)
        i += 1

    return "".join(out), strings


def _has_user_facing_words(inner_text: str) -> bool:
    """Return True if the literal contains static alphabetic words after removing escapes/interpolations."""
    stripped = ESCAPE_RE.sub(" ", inner_text)
    return any(ch.isalpha() for ch in stripped)


def _line_of_offset(text: str, offset: int) -> str:
    line_start = text.rfind("\n", 0, offset) + 1
    line_end = text.find("\n", offset)
    if line_end == -1:
        line_end = len(text)
    return text[line_start:line_end]


def lint_source(source: str, file_path: str = "<memory>") -> list[dict[str, Any]]:
    transformed, strings = _extract_strings_and_strip_comments(source)
    violations: list[dict[str, Any]] = []
    seen_hits: set[tuple[int, str]] = set()

    for rule, pattern in UI_SETTER_PATTERNS:
        for match in pattern.finditer(transformed):
            str_idx = int(match.group(2))
            raw_lit, line_no, inner = strings[str_idx]

            # Ignore empty, whitespace-only, symbol-only, numeric-only, or pure interpolation strings
            if not _has_user_facing_words(inner):
                continue

            # Check surrounding line for logging / assertions / accessibilityIdentifier
            line_text = _line_of_offset(transformed, match.start())
            if NON_UI_CONTEXT_RE.search(line_text):
                continue

            # Ignore SwiftUI Text("...") or localization wrappers (defense-in-depth)
            if re.search(r"\b(?:String\s*\(\s*localized:|NSLocalizedString|LocalizedStringResource)\b", line_text):
                continue

            hit_key = (line_no, rule)
            if hit_key in seen_hits:
                continue
            seen_hits.add(hit_key)

            violations.append({
                "file": file_path,
                "line": line_no,
                "rule": rule,
                "literal": raw_lit,
                "message": (
                    f"Likely unlocalized user-facing string {raw_lit}; "
                    "use String(localized:comment:) or a localized helper"
                ),
            })

    violations.sort(key=lambda item: (item["line"], item["rule"]))
    return violations


def collect_swift_files(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if not p.exists():
            raise FileNotFoundError(f"Path does not exist: {raw}")
        if p.is_dir():
            for child in sorted(p.rglob("*.swift")):
                resolved = child.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    files.append(child)
        else:
            resolved = p.resolve()
            if resolved not in seen:
                seen.add(resolved)
                files.append(p)
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", help="Swift files or directories to lint")
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    args = parser.parse_args(argv)

    try:
        files = collect_swift_files(args.paths)
    except FileNotFoundError as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2, sort_keys=True))
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 2

    all_violations: list[dict[str, Any]] = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        all_violations.extend(lint_source(text, str(path)))

    ok = len(all_violations) == 0
    if args.json:
        print(
            json.dumps(
                {
                    "ok": ok,
                    "files_checked": len(files),
                    "violation_count": len(all_violations),
                    "violations": all_violations,
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
    else:
        for v in all_violations:
            print(f"{v['file']}:{v['line']}: [{v['rule']}] {v['message']}")
        if ok:
            print(f"OK: {len(files)} file(s) checked, 0 localization violations.")
        else:
            print(f"\nFound {len(all_violations)} localization violation(s) in {len(files)} file(s).")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
