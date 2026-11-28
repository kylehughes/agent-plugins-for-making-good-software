#!/usr/bin/env python3
"""Deterministic Swift @inlinable / @usableFromInline linter for library modules.

Checks:
  1. Missing @inlinable on public generic functions/initializers/subscripts (including
     `some Protocol` parameters) and public callable/computed members of public generic types
     (`public struct/enum/class/actor Name<T>` and their extensions) in source-built modules.
     Skipped when `--resilient` is passed.
  2. Redundant `@inlinable` + `@usableFromInline` on the same declaration (always checked).
  3. Invalid `@usableFromInline` on `private`, `fileprivate`, `public`, or `open` declarations
     (always checked).

Scope note: single-file regex analysis does not resolve extensions of generic types declared
in another file, `open` generic classes, or generic operator declarations.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ACCESS_MOD_RE = re.compile(r"\b(open|public|package|internal|fileprivate|private)\b")
SETTER_ACCESS_RE = re.compile(
    r"\b(?:open|public|package|internal|fileprivate|private)\s*\(\s*set\s*\)"
)
INLINABLE_RE = re.compile(r"@(?:inlinable|_alwaysEmitIntoClient|_transparent|backDeployed)\b")
EXACT_INLINABLE_RE = re.compile(r"@inlinable\b")
USABLE_FROM_INLINE_RE = re.compile(r"@usableFromInline\b")

TYPE_CONTAINER_RE = re.compile(
    r"\b(?:(open|public|package|internal|fileprivate|private)\s+)?"
    r"(?:(?:final|indirect|nonisolated|distributed)\s+)*"
    r"(struct|class|actor|enum|protocol|extension)\s+([A-Za-z_][A-Za-z0-9_.]*)"
    r"(\s*<[^>]+>)?"
)

DECL_HEAD_RE = re.compile(
    r"\b(func|init[?!]?|subscript|var|let|struct|class(?!\s+(?:func|var|let|subscript)\b)|actor|enum|protocol|extension|typealias|case|deinit)\b"
)

FUNC_GENERIC_RE = re.compile(r"^\s*(?:`[^`]+`|[A-Za-z_][A-Za-z0-9_]*)\s*<")
INIT_OR_SUB_GENERIC_RE = re.compile(r"^\s*<")
SOME_PARAM_RE = re.compile(r"\bsome\s+[A-Za-z_][A-Za-z0-9_.]*")


def strip_comments_and_strings(source: str) -> str:
    """Replace comments and string interiors with spaces, preserving newlines and offsets."""
    n = len(source)
    out = list(source)
    i = 0
    while i < n:
        ch = source[i]
        if ch == "/" and i + 1 < n and source[i + 1] == "/":
            out[i] = " "
            out[i + 1] = " "
            i += 2
            while i < n and source[i] != "\n":
                out[i] = " "
                i += 1
            continue
        if ch == "/" and i + 1 < n and source[i + 1] == "*":
            depth = 1
            out[i] = " "
            out[i + 1] = " "
            i += 2
            while i < n and depth > 0:
                if source[i] == "/" and i + 1 < n and source[i + 1] == "*":
                    depth += 1
                    out[i] = " "
                    out[i + 1] = " "
                    i += 2
                elif source[i] == "*" and i + 1 < n and source[i + 1] == "/":
                    depth -= 1
                    out[i] = " "
                    out[i + 1] = " "
                    i += 2
                else:
                    if source[i] != "\n":
                        out[i] = " "
                    i += 1
            continue
        if ch == "#" or ch == '"':
            j = i
            hashes = 0
            while j < n and source[j] == "#":
                hashes += 1
                j += 1
            if j < n and source[j] == '"':
                multiline = source[j : j + 3] == '"""'
                quote_len = 3 if multiline else 1
                out[i] = "0"
                for k in range(i + 1, j + quote_len):
                    out[k] = " "
                i = j + quote_len
                while i < n:
                    if source[i] == "\\" and source[i + 1 : i + 1 + hashes] == "#" * hashes:
                        end_esc = min(n, i + 1 + hashes + 1)
                        for k in range(i, end_esc):
                            if out[k] != "\n":
                                out[k] = " "
                        i = end_esc
                        continue
                    if (
                        source[i : i + quote_len] == ('"""' if multiline else '"')
                        and source[i + quote_len : i + quote_len + hashes] == "#" * hashes
                    ):
                        end_str = i + quote_len + hashes
                        for k in range(i, end_str):
                            out[k] = " "
                        out[end_str - 1] = "0"
                        i = end_str
                        break
                    if not multiline and source[i] == "\n":
                        break
                    if out[i] != "\n":
                        out[i] = " "
                    i += 1
                continue
        i += 1
    return "".join(out)


def _line_number_at(source: str, offset: int) -> int:
    return source.count("\n", 0, offset) + 1


def _find_matching_brace(masked: str, open_idx: int) -> int:
    depth = 0
    for i in range(open_idx, len(masked)):
        ch = masked[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
    return len(masked) - 1


def _extract_param_list(after_decl: str) -> str:
    """Return text inside the first top-level `(...)` of a declaration signature."""
    paren_idx = after_decl.find("(")
    if paren_idx == -1:
        return ""
    depth = 0
    for i in range(paren_idx, len(after_decl)):
        ch = after_decl[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return after_decl[paren_idx + 1 : i]
    return after_decl[paren_idx + 1 :]


def _is_computed_var_body(body_text: str) -> bool:
    depth = 0
    top_tokens: list[str] = []
    i = 0
    n = len(body_text)
    while i < n:
        ch = body_text[i]
        if ch in "{([":
            depth += 1
            i += 1
        elif ch in "})]":
            depth = max(0, depth - 1)
            i += 1
        elif depth == 0 and (ch.isalpha() or ch == "_"):
            j = i
            while j < n and (body_text[j].isalnum() or body_text[j] == "_"):
                j += 1
            top_tokens.append(body_text[i:j])
            i = j
        else:
            i += 1
    observers = {"willSet", "didSet"}
    if top_tokens and all(tok in observers for tok in top_tokens):
        return False
    return True


def _extract_access(prefix: str, default_access: str) -> str:
    cleaned = SETTER_ACCESS_RE.sub(" ", prefix)
    matches = ACCESS_MOD_RE.findall(cleaned)
    return matches[-1] if matches else default_access


def _split_top_level_decls(masked: str, start: int, end: int) -> list[tuple[int, int, int | None, int | None]]:
    items: list[tuple[int, int, int | None, int | None]] = []
    pos = start
    while pos < end:
        while pos < end and masked[pos] in " \t\r\n;":
            pos += 1
        if pos >= end:
            break
        if masked[pos] == "#":
            nl = masked.find("\n", pos, end)
            pos = end if nl == -1 else nl + 1
            continue

        decl_start = pos
        paren_depth = 0
        bracket_depth = 0
        first_brace_open: int | None = None
        first_brace_close: int | None = None
        saw_equals = False
        has_kw = False

        i = pos
        while i < end:
            ch = masked[i]
            if ch == "(":
                paren_depth += 1
            elif ch == ")":
                paren_depth = max(0, paren_depth - 1)
            elif ch == "[":
                bracket_depth += 1
            elif ch == "]":
                bracket_depth = max(0, bracket_depth - 1)
            elif ch == "=" and paren_depth == 0 and bracket_depth == 0 and first_brace_open is None:
                saw_equals = True
            elif ch == "{" and paren_depth == 0 and bracket_depth == 0:
                close_i = _find_matching_brace(masked, i)
                if close_i >= end:
                    close_i = end - 1
                if first_brace_open is None and not saw_equals:
                    first_brace_open = i
                    first_brace_close = close_i
                i = close_i + 1
                if not saw_equals:
                    break
                continue
            elif ch == ";" and paren_depth == 0 and bracket_depth == 0:
                i += 1
                break
            elif ch == "\n" and paren_depth == 0 and bracket_depth == 0:
                snippet = masked[decl_start:i]
                if not has_kw and DECL_HEAD_RE.search(snippet):
                    has_kw = True
                if has_kw:
                    j = i + 1
                    while j < end and masked[j] in " \t":
                        j += 1
                    next_chunk = masked[j : min(end, j + 12)].lstrip()
                    stripped = snippet.rstrip()
                    continues = (
                        stripped.endswith((",", "->", "=", ":", "where", "async", "throws", "rethrows"))
                        or next_chunk.startswith(("{", "where ", "->"))
                    )
                    if not continues:
                        i += 1
                        break
            i += 1
        items.append((decl_start, i, first_brace_open, first_brace_close))
        pos = i
    return items


def _collect_public_generic_types(masked: str) -> set[str]:
    names: set[str] = set()
    for match in TYPE_CONTAINER_RE.finditer(masked):
        access = match.group(1)
        kind = match.group(2)
        name = match.group(3)
        generic = match.group(4)
        if access == "public" and kind in ("struct", "class", "actor", "enum") and generic:
            names.add(name)
    return names


def _check_attributes(
    file_path: str,
    line_no: int,
    prefix: str,
    decl_label: str,
    access: str,
    violations: list[dict[str, Any]],
) -> None:
    has_inlinable = bool(EXACT_INLINABLE_RE.search(prefix))
    has_usable = bool(USABLE_FROM_INLINE_RE.search(prefix))

    if has_inlinable and has_usable:
        violations.append({
            "file": file_path,
            "line": line_no,
            "rule": "redundant-usable-from-inline",
            "symbol": decl_label,
            "message": (
                f"Redundant @usableFromInline alongside @inlinable on {decl_label}; "
                "@inlinable already makes the declaration usable from inline code"
            ),
        })
    elif has_usable and access in ("private", "fileprivate", "public", "open"):
        violations.append({
            "file": file_path,
            "line": line_no,
            "rule": "invalid-usable-from-inline-access",
            "symbol": decl_label,
            "message": (
                f"@usableFromInline cannot be applied to {access} declaration {decl_label}; "
                "use internal or package access instead"
            ),
        })


def _audit_scope(
    file_path: str,
    source: str,
    masked: str,
    start: int,
    end: int,
    default_access: str,
    in_protocol: bool,
    in_public_generic_type: bool,
    public_generic_types: set[str],
    resilient: bool,
    violations: list[dict[str, Any]],
) -> None:
    items = _split_top_level_decls(masked, start, end)
    for s, e, b_open, b_close in items:
        header_end = b_open if b_open is not None else e
        header = masked[s:header_end]
        m = DECL_HEAD_RE.search(header)
        if not m:
            continue

        decl_kw = m.group(1)
        prefix = header[: m.start()]
        after = header[m.end() :]
        decl_line = _line_number_at(source, s + m.start())
        access = _extract_access(prefix, default_access)

        # Nested or top-level container
        if decl_kw in ("struct", "class", "actor", "enum", "protocol", "extension"):
            type_name = after.strip().split("<", 1)[0].split(":", 1)[0].split(" ", 1)[0].strip()
            _check_attributes(file_path, decl_line, prefix, f"{decl_kw} {type_name}", access, violations)
            if b_open is not None and b_close is not None:
                is_generic_decl = bool(re.match(r"^\s*[A-Za-z_][A-Za-z0-9_.]*\s*<[^>]+>", after))
                child_in_protocol = decl_kw == "protocol"
                child_default_access = "internal"
                if decl_kw == "extension":
                    ext_mod = _extract_access(prefix, "internal")
                    child_default_access = "fileprivate" if ext_mod == "private" else ext_mod
                elif access in ("private", "fileprivate"):
                    child_default_access = access

                child_public_generic = in_public_generic_type
                if decl_kw in ("struct", "class", "actor", "enum"):
                    child_public_generic = (access == "public" and is_generic_decl) or (
                        in_public_generic_type and access == "public"
                    )
                elif decl_kw == "extension":
                    child_public_generic = type_name in public_generic_types

                _audit_scope(
                    file_path=file_path,
                    source=source,
                    masked=masked,
                    start=b_open + 1,
                    end=b_close,
                    default_access=child_default_access,
                    in_protocol=child_in_protocol,
                    in_public_generic_type=child_public_generic,
                    public_generic_types=public_generic_types,
                    resilient=resilient,
                    violations=violations,
                )
            continue

        if decl_kw in ("case", "deinit"):
            continue

        short_name = after.strip().split("(", 1)[0].split("<", 1)[0].split(":", 1)[0].split("=", 1)[0].strip()
        decl_label = f"{decl_kw} {short_name}".strip() if short_name else decl_kw

        # Always check attribute validity/redundancy regardless of resilient mode
        _check_attributes(file_path, decl_line, prefix, decl_label, access, violations)

        if resilient or in_protocol:
            continue

        # Check missing @inlinable on public generic / generic-type callable & computed declarations
        if access != "public":
            continue
        if INLINABLE_RE.search(prefix):
            continue

        has_body = b_open is not None and b_close is not None
        if decl_kw == "var":
            # Only computed properties can carry @inlinable (stored properties cannot).
            if not (has_body and _is_computed_var_body(masked[b_open + 1 : b_close])):
                continue
            if in_public_generic_type:
                violations.append({
                    "file": file_path,
                    "line": decl_line,
                    "rule": "missing-inlinable",
                    "symbol": decl_label,
                    "message": (
                        f"Public computed property `{decl_label}` on a public generic type omits @inlinable "
                        "(required by default in source-built libraries; pass --resilient for resilient binaries)"
                    ),
                })
            continue

        if decl_kw == "let" or decl_kw == "typealias":
            continue

        if decl_kw == "func" or decl_kw.startswith("init") or decl_kw == "subscript":
            if not has_body:
                continue
            has_generic_clause = bool(
                FUNC_GENERIC_RE.match(after) if decl_kw == "func" else INIT_OR_SUB_GENERIC_RE.match(after)
            )
            param_list = _extract_param_list(after)
            has_some_param = bool(SOME_PARAM_RE.search(param_list))
            if has_generic_clause or has_some_param or in_public_generic_type:
                reason = (
                    "uses generic parameters"
                    if has_generic_clause
                    else "uses `some` opaque parameter"
                    if has_some_param
                    else "is a public member of a public generic type"
                )
                violations.append({
                    "file": file_path,
                    "line": decl_line,
                    "rule": "missing-inlinable",
                    "symbol": decl_label,
                    "message": (
                        f"Public `{decl_label}` {reason} but omits @inlinable "
                        "(add @inlinable in source-built libraries, or pass --resilient for resilient binaries)"
                    ),
                })


def lint_source(source: str, file_path: str = "<memory>", resilient: bool = False) -> list[dict[str, Any]]:
    masked = strip_comments_and_strings(source)
    public_generic_types = _collect_public_generic_types(masked)
    violations: list[dict[str, Any]] = []
    _audit_scope(
        file_path=file_path,
        source=source,
        masked=masked,
        start=0,
        end=len(masked),
        default_access="internal",
        in_protocol=False,
        in_public_generic_type=False,
        public_generic_types=public_generic_types,
        resilient=resilient,
        violations=violations,
    )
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
    parser.add_argument(
        "--resilient",
        action="store_true",
        help="resilient-binary mode: skip missing-@inlinable warnings while still flagging invalid attribute combinations",
    )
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
        all_violations.extend(lint_source(text, str(path), resilient=args.resilient))

    ok = len(all_violations) == 0
    if args.json:
        print(
            json.dumps(
                {
                    "ok": ok,
                    "resilient": args.resilient,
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
            mode_note = " (resilient mode)" if args.resilient else ""
            print(f"OK: {len(files)} file(s) checked{mode_note}, 0 inlinable violations.")
        else:
            print(f"\nFound {len(all_violations)} inlinable violation(s) in {len(files)} file(s).")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
