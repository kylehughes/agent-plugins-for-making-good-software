#!/usr/bin/env python3
"""Deterministic Swift symbol-order linter for Apple Platform ordering-symbols rules.

Parses Swift type and extension bodies (brace-depth aware, skipping comments and
strings) and verifies:
  1. Access-level bucket ordering: open -> public -> package -> internal/omitted -> fileprivate -> private
     (always using getter access for setter-restricted properties like `public private(set)`).
  2. Declaration kind and static-before-instance ordering inside implementation details.
  3. Lexicographic name ordering within sibling properties/methods of the same bucket.

Explicitly skips safety-sensitive constructs:
  - enum cases
  - @ViewBuilder declarations and SwiftUI `body` properties
  - `#if ... #endif` conditional compilation blocks
  - instance stored properties on structs without an explicit `init` (synthesized memberwise init)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ACCESS_RANK = {
    "open": 0,
    "public": 1,
    "package": 2,
    "internal": 3,
    "fileprivate": 4,
    "private": 5,
}

# Implementation-detail kind order per references/type-declaration-order.md
IMPL_KIND_RANK = {
    "lazy": 0,
    "computed": 1,
    "subscript": 2,
    "func": 3,
}

STORED_GROUP_RANK = {
    ("static", "let"): 0,
    ("static", "var"): 1,
    ("instance", "let"): 2,
    ("instance", "var"): 3,
}

CONTAINER_RE = re.compile(
    r"\b(?:(open|public|package|internal|fileprivate|private)\s+)?"
    r"(?:(?:final|indirect|nonisolated|actor|distributed)\s+)*"
    r"(struct|class|actor|enum|extension|protocol)\s+([A-Za-z_][A-Za-z0-9_.]*)"
)

SETTER_ACCESS_RE = re.compile(
    r"\b(?:open|public|package|internal|fileprivate|private)\s*\(\s*set\s*\)"
)
ACCESS_MOD_RE = re.compile(r"\b(open|public|package|internal|fileprivate|private)\b")
STATIC_MOD_RE = re.compile(r"\b(static|class)\b")
LAZY_MOD_RE = re.compile(r"\blazy\b")

DECL_HEAD_RE = re.compile(
    r"\b(func|var|let|init[?!]?|subscript|case|deinit|typealias|associatedtype|"
    r"struct|class(?!\s+(?:func|var|let|subscript)\b)|actor|enum|protocol|extension|macro|operator|precedencegroup)\b"
)

PROPERTY_WRAPPER_SKIP_RE = re.compile(r"@(?:ViewBuilder|ResultBuilder)\b")
IDENT_RE = re.compile(r"`([^`]+)`|([A-Za-z_][A-Za-z0-9_]*)")
OPERATOR_NAME_RE = re.compile(r"([/=\-+!*\%<>&|^~?.]+)")


@dataclass
class TokenSpan:
    kind: str  # "code", "comment", "string", "newline"
    text: str
    start: int
    end: int
    line: int


@dataclass
class MemberDecl:
    line: int
    container: str
    section: str  # "stored", "init", "impl"
    sub_bucket: Any  # e.g. stored group rank or None
    access: str
    access_rank: int
    kind_rank: int
    static_rank: int  # 0 for static/class, 1 for instance
    name: str
    signature: str
    label: str


def strip_comments_and_strings(source: str) -> str:
    """Replace comments and string literal interiors with spaces, preserving newlines and offsets."""
    n = len(source)
    out = list(source)
    i = 0
    while i < n:
        ch = source[i]
        # Line comment
        if ch == "/" and i + 1 < n and source[i + 1] == "/":
            out[i] = " "
            out[i + 1] = " "
            i += 2
            while i < n and source[i] != "\n":
                out[i] = " "
                i += 1
            continue
        # Nested block comment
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
        # Raw or normal string literal (single-line or multiline)
        if ch == "#" or ch == '"':
            j = i
            hashes = 0
            while j < n and source[j] == "#":
                hashes += 1
                j += 1
            if j < n and source[j] == '"':
                multiline = source[j : j + 3] == '"""'
                quote_len = 3 if multiline else 1
                # Mask string contents with spaces while keeping non-whitespace sentinels (`0`)
                # at string boundaries so `= ""` does not appear to end with a trailing `=`.
                out[i] = "0"
                for k in range(i + 1, j + quote_len):
                    out[k] = " "
                i = j + quote_len
                while i < n:
                    if source[i] == "\\" and source[i + 1 : i + 1 + hashes] == "#" * hashes:
                        # Escaped char (skip backslash + hashes + next char)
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
            elif hashes > 0:
                # Not a raw string (e.g., #if, #endif, #selector)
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


def _is_computed_var_body(body_text: str) -> bool:
    """Return True if a var's `{ ... }` block is computed rather than solely willSet/didSet observers."""
    # Find top-level identifiers before `{` or `(` inside the body.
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
    # If body contains only observer keywords (willSet / didSet) at top level, it is a stored property.
    observers = {"willSet", "didSet"}
    if top_tokens and all(tok in observers for tok in top_tokens):
        return False
    return True


def _extract_getter_access(prefix: str, default_access: str) -> str:
    """Extract getter access modifier from declaration prefix, ignoring `*(set)`."""
    cleaned = SETTER_ACCESS_RE.sub(" ", prefix)
    matches = ACCESS_MOD_RE.findall(cleaned)
    if matches:
        return matches[-1]
    return default_access


def _parse_containers_and_lint(
    file_path: str,
    source: str,
    masked: str,
    start: int,
    end: int,
    violations: list[dict[str, Any]],
    skipped: list[dict[str, Any]],
) -> None:
    """Scan a range for top-level type/extension declarations and lint each container's members."""
    i = start
    while i < end:
        # Advance to next brace at depth 0 within [start, end)
        brace_idx = masked.find("{", i, end)
        if brace_idx == -1:
            break
        close_idx = _find_matching_brace(masked, brace_idx)
        header_start = max(i, masked.rfind("\n", i, brace_idx))
        # Capture multi-line header back to previous statement terminator (`}`, `;`, or start)
        prev_sep = max(masked.rfind("}", i, brace_idx), masked.rfind(";", i, brace_idx))
        header_slice_start = prev_sep + 1 if prev_sep != -1 else i
        header = masked[header_slice_start:brace_idx]

        match = CONTAINER_RE.search(header)
        if match:
            ext_access = match.group(1)
            kind = match.group(2)
            name = match.group(3)
            if kind != "protocol":
                default_access = "internal"
                if kind == "extension" and ext_access:
                    default_access = "fileprivate" if ext_access == "private" else ext_access
                elif kind in ("struct", "class", "actor", "enum") and ext_access in ("fileprivate", "private"):
                    default_access = ext_access
                _lint_container_body(
                    file_path=file_path,
                    source=source,
                    masked=masked,
                    container_kind=kind,
                    container_label=f"{kind} {name}",
                    default_access=default_access,
                    body_start=brace_idx + 1,
                    body_end=close_idx,
                    violations=violations,
                    skipped=skipped,
                )
        i = close_idx + 1


def _split_top_level_items(
    masked: str, body_start: int, body_end: int
) -> list[tuple[str, int, int, int | None, int | None]]:
    """Split a container body into top-level items: (kind, start, end, body_open, body_close).

    Items are either ("directive", ...) for `#if`/`#elseif`/`#else`/`#endif`, or ("decl", ...).
    """
    items: list[tuple[str, int, int, int | None, int | None]] = []
    pos = body_start
    cond_depth = 0

    while pos < body_end:
        # Skip whitespace and semicolons
        while pos < body_end and masked[pos] in " \t\r\n;":
            pos += 1
        if pos >= body_end:
            break

        # Check for conditional compilation directives at start of line
        if masked[pos] == "#":
            line_end = masked.find("\n", pos, body_end)
            if line_end == -1:
                line_end = body_end
            directive = masked[pos:line_end].strip()
            if directive.startswith("#if"):
                cond_depth += 1
                items.append(("cond-start", pos, line_end, None, None))
                pos = line_end + 1
                continue
            if directive.startswith("#endif"):
                cond_depth = max(0, cond_depth - 1)
                items.append(("cond-end", pos, line_end, None, None))
                pos = line_end + 1
                continue
            if directive.startswith(("#else", "#elseif")):
                items.append(("cond-mid", pos, line_end, None, None))
                pos = line_end + 1
                continue

        decl_start = pos
        brace_depth = 0
        paren_depth = 0
        bracket_depth = 0
        first_brace_open: int | None = None
        first_brace_close: int | None = None
        saw_equals_before_brace = False
        has_decl_keyword = False

        # Walk until statement end: either closing `}` of a top-level block, `;`, or newline
        # when we have seen a declaration keyword and are not in a multi-line signature/attribute.
        i = pos
        while i < body_end:
            ch = masked[i]
            if ch == "(":
                paren_depth += 1
            elif ch == ")":
                paren_depth = max(0, paren_depth - 1)
            elif ch == "[":
                bracket_depth += 1
            elif ch == "]":
                bracket_depth = max(0, bracket_depth - 1)
            elif ch == "=" and brace_depth == 0 and paren_depth == 0 and bracket_depth == 0:
                if first_brace_open is None:
                    saw_equals_before_brace = True
            elif ch == "{":
                if brace_depth == 0 and paren_depth == 0 and bracket_depth == 0:
                    close_i = _find_matching_brace(masked, i)
                    if close_i >= body_end:
                        close_i = body_end - 1
                    if first_brace_open is None and not saw_equals_before_brace:
                        first_brace_open = i
                        first_brace_close = close_i
                    i = close_i + 1
                    # A top-level `{ ... }` terminates a func/type/computed-var/init declaration,
                    # unless it's a default closure after `=`, in which case we still end at newline.
                    if not saw_equals_before_brace:
                        break
                    continue
                brace_depth += 1
            elif ch == "}":
                brace_depth = max(0, brace_depth - 1)
            elif ch == ";" and brace_depth == 0 and paren_depth == 0 and bracket_depth == 0:
                i += 1
                break
            elif ch == "\n" and brace_depth == 0 and paren_depth == 0 and bracket_depth == 0:
                snippet = masked[decl_start:i]
                # Check if we've reached a declaration keyword (not just attributes/modifiers)
                if not has_decl_keyword and DECL_HEAD_RE.search(snippet):
                    has_decl_keyword = True
                if has_decl_keyword:
                    # Peek next non-whitespace line: if it starts with `{`, `where`, `->`, `async`, `throws`, continue
                    j = i + 1
                    while j < body_end and masked[j] in " \t":
                        j += 1
                    next_chunk = masked[j : min(body_end, j + 12)].lstrip()
                    stripped_line = snippet.rstrip()
                    continues = (
                        stripped_line.endswith((",", "->", "=", ":", "where", "async", "throws", "rethrows"))
                        or next_chunk.startswith(("{", "where ", "->"))
                    )
                    if not continues:
                        i += 1
                        break
            i += 1

        kind_tag = "cond-decl" if cond_depth > 0 else "decl"
        items.append((kind_tag, decl_start, i, first_brace_open, first_brace_close))
        pos = i

    return items


def _has_explicit_init(masked: str, items: list[tuple[str, int, int, int | None, int | None]]) -> bool:
    for tag, s, e, b_open, _ in items:
        if tag not in ("decl", "cond-decl"):
            continue
        header = masked[s : b_open if b_open is not None else e]
        m = DECL_HEAD_RE.search(header)
        if m and m.group(1).startswith("init"):
            return True
    return False


def _extract_func_name_and_sig(after_func: str) -> tuple[str, str]:
    rest = after_func.lstrip()
    m = IDENT_RE.match(rest)
    if m:
        name = m.group(1) or m.group(2)
    else:
        op = OPERATOR_NAME_RE.match(rest)
        name = op.group(1) if op else rest.split("(", 1)[0].strip()
    sig = re.sub(r"\s+", " ", rest.split("{", 1)[0]).strip()
    return name, sig


def _extract_var_name(after_var: str) -> str:
    rest = after_var.lstrip()
    m = IDENT_RE.match(rest)
    if m:
        return m.group(1) or m.group(2)
    return rest.split(":", 1)[0].split("=", 1)[0].strip()


def _extract_init_sig(after_init: str) -> str:
    rest = after_init.split("{", 1)[0]
    paren_idx = rest.find("(")
    if paren_idx == -1:
        return "init()"
    # Extract parameter labels for canonical initializer signature, e.g. init(id:name:)
    depth = 0
    end_idx = paren_idx
    for idx in range(paren_idx, len(rest)):
        if rest[idx] == "(":
            depth += 1
        elif rest[idx] == ")":
            depth -= 1
            if depth == 0:
                end_idx = idx
                break
    params = rest[paren_idx + 1 : end_idx].strip()
    if not params:
        return "init()"
    labels: list[str] = []
    # Split params at top-level commas
    part_start = 0
    p_depth = 0
    for idx, ch in enumerate(params + ","):
        if ch in "([<":
            p_depth += 1
        elif ch in ")]>":
            p_depth = max(0, p_depth - 1)
        elif ch == "," and p_depth == 0:
            segment = params[part_start:idx].strip()
            part_start = idx + 1
            if segment:
                before_colon = segment.split(":", 1)[0].strip()
                tokens = before_colon.split()
                if tokens:
                    labels.append(tokens[0].strip("`") + ":")
    return f"init({''.join(labels)})"


def _lint_container_body(
    file_path: str,
    source: str,
    masked: str,
    container_kind: str,
    container_label: str,
    default_access: str,
    body_start: int,
    body_end: int,
    violations: list[dict[str, Any]],
    skipped: list[dict[str, Any]],
) -> None:
    items = _split_top_level_items(masked, body_start, body_end)
    skip_struct_stored = container_kind == "struct" and not _has_explicit_init(masked, items)

    # Track monotonic ordering per contiguous segment (broken by #if conditional compilation)
    stored_prev: dict[tuple[str, str], MemberDecl] = {}
    init_prev: MemberDecl | None = None
    impl_prev: MemberDecl | None = None

    for tag, s, e, b_open, b_close in items:
        if tag in ("cond-start", "cond-mid", "cond-end", "cond-decl"):
            if tag == "cond-decl":
                skipped.append({
                    "file": file_path,
                    "line": _line_number_at(source, s),
                    "container": container_label,
                    "reason": "conditional-compilation",
                })
            # Break sibling comparison across conditional compilation boundaries
            stored_prev.clear()
            init_prev = None
            impl_prev = None
            continue

        header_end = b_open if b_open is not None else e
        header = masked[s:header_end]
        raw_header = source[s:header_end]
        m = DECL_HEAD_RE.search(header)
        if not m:
            continue

        decl_kw = m.group(1)
        prefix = header[: m.start()]
        after = header[m.end() :]
        decl_line = _line_number_at(source, s + m.start())

        # Recurse into nested types
        if decl_kw in ("struct", "class", "actor", "enum", "extension"):
            if b_open is not None and b_close is not None:
                nested_access = _extract_getter_access(prefix, "internal")
                nested_default = (
                    nested_access if nested_access in ("fileprivate", "private") else "internal"
                )
                nested_name = _extract_var_name(after)
                _lint_container_body(
                    file_path=file_path,
                    source=source,
                    masked=masked,
                    container_kind=decl_kw,
                    container_label=f"{container_label}.{decl_kw} {nested_name}",
                    default_access=nested_default,
                    body_start=b_open + 1,
                    body_end=b_close,
                    violations=violations,
                    skipped=skipped,
                )
            continue

        if decl_kw in ("protocol", "typealias", "associatedtype", "deinit", "macro", "operator", "precedencegroup"):
            continue

        # Safety skip: enum cases
        if decl_kw == "case":
            skipped.append({
                "file": file_path,
                "line": decl_line,
                "container": container_label,
                "reason": "enum-case",
            })
            continue

        # Safety skip: @ViewBuilder / @ResultBuilder
        if PROPERTY_WRAPPER_SKIP_RE.search(raw_header):
            skipped.append({
                "file": file_path,
                "line": decl_line,
                "container": container_label,
                "reason": "view-builder",
            })
            continue

        access = _extract_getter_access(prefix, default_access)
        access_rank = ACCESS_RANK[access]
        is_static = bool(STATIC_MOD_RE.search(prefix))
        static_rank = 0 if is_static else 1

        if decl_kw in ("let", "var"):
            name = _extract_var_name(after)
            if name == "body" and decl_kw == "var":
                skipped.append({
                    "file": file_path,
                    "line": decl_line,
                    "container": container_label,
                    "reason": "swiftui-body",
                })
                continue

            is_lazy = decl_kw == "var" and bool(LAZY_MOD_RE.search(prefix))
            is_computed = False
            if decl_kw == "var" and not is_lazy and b_open is not None and b_close is not None:
                is_computed = _is_computed_var_body(masked[b_open + 1 : b_close])

            if is_lazy or is_computed:
                kind_name = "lazy" if is_lazy else "computed"
                member = MemberDecl(
                    line=decl_line,
                    container=container_label,
                    section="impl",
                    sub_bucket=None,
                    access=access,
                    access_rank=access_rank,
                    kind_rank=IMPL_KIND_RANK[kind_name],
                    static_rank=static_rank,
                    name=name,
                    signature=name,
                    label=f"{access} {'static ' if is_static else ''}{'lazy ' if is_lazy else ''}var {name}",
                )
                _check_impl_order(file_path, impl_prev, member, violations)
                impl_prev = member
            else:
                if skip_struct_stored and not is_static:
                    skipped.append({
                        "file": file_path,
                        "line": decl_line,
                        "container": container_label,
                        "reason": "struct-synthesized-memberwise-init",
                    })
                    continue
                group_key = ("static" if is_static else "instance", decl_kw)
                member = MemberDecl(
                    line=decl_line,
                    container=container_label,
                    section="stored",
                    sub_bucket=group_key,
                    access=access,
                    access_rank=access_rank,
                    kind_rank=0,
                    static_rank=static_rank,
                    name=name,
                    signature=name,
                    label=f"{access} {'static ' if is_static else ''}{decl_kw} {name}",
                )
                prev = stored_prev.get(group_key)
                _check_stored_order(file_path, prev, member, violations)
                stored_prev[group_key] = member
            continue

        if decl_kw.startswith("init"):
            sig = _extract_init_sig(after)
            member = MemberDecl(
                line=decl_line,
                container=container_label,
                section="init",
                sub_bucket=None,
                access=access,
                access_rank=access_rank,
                kind_rank=0,
                static_rank=1,
                name=sig,
                signature=sig,
                label=f"{access} {sig}",
            )
            _check_stored_order(file_path, init_prev, member, violations)
            init_prev = member
            continue

        if decl_kw == "subscript":
            sig = re.sub(r"\s+", " ", after.strip())
            member = MemberDecl(
                line=decl_line,
                container=container_label,
                section="impl",
                sub_bucket=None,
                access=access,
                access_rank=access_rank,
                kind_rank=IMPL_KIND_RANK["subscript"],
                static_rank=static_rank,
                name=f"subscript{sig}",
                signature=f"subscript{sig}",
                label=f"{access} {'static ' if is_static else ''}subscript",
            )
            _check_impl_order(file_path, impl_prev, member, violations)
            impl_prev = member
            continue

        if decl_kw == "func":
            name, sig = _extract_func_name_and_sig(after)
            member = MemberDecl(
                line=decl_line,
                container=container_label,
                section="impl",
                sub_bucket=None,
                access=access,
                access_rank=access_rank,
                kind_rank=IMPL_KIND_RANK["func"],
                static_rank=static_rank,
                name=name,
                signature=sig,
                label=f"{access} {'static ' if is_static else ''}func {name}",
            )
            _check_impl_order(file_path, impl_prev, member, violations)
            impl_prev = member


def _check_stored_order(
    file_path: str,
    prev: MemberDecl | None,
    curr: MemberDecl,
    violations: list[dict[str, Any]],
) -> None:
    if prev is None:
        return
    if curr.access_rank < prev.access_rank:
        violations.append({
            "file": file_path,
            "line": curr.line,
            "container": curr.container,
            "rule": "access-order",
            "symbol": curr.label,
            "previous_symbol": prev.label,
            "previous_line": prev.line,
            "message": (
                f"{curr.label} ({curr.access}) should appear before "
                f"{prev.label} ({prev.access}, line {prev.line}) in {curr.container}"
            ),
        })
    elif curr.access_rank == prev.access_rank and curr.name < prev.name:
        violations.append({
            "file": file_path,
            "line": curr.line,
            "container": curr.container,
            "rule": "name-order",
            "symbol": curr.label,
            "previous_symbol": prev.label,
            "previous_line": prev.line,
            "message": (
                f"{curr.label} should appear alphabetically before "
                f"{prev.label} (line {prev.line}) in {curr.container}"
            ),
        })


def _check_impl_order(
    file_path: str,
    prev: MemberDecl | None,
    curr: MemberDecl,
    violations: list[dict[str, Any]],
) -> None:
    if prev is None:
        return
    if curr.access_rank < prev.access_rank:
        violations.append({
            "file": file_path,
            "line": curr.line,
            "container": curr.container,
            "rule": "access-order",
            "symbol": curr.label,
            "previous_symbol": prev.label,
            "previous_line": prev.line,
            "message": (
                f"{curr.label} ({curr.access}) should appear before "
                f"{prev.label} ({prev.access}, line {prev.line}) in {curr.container}"
            ),
        })
        return
    if curr.access_rank > prev.access_rank:
        return
    if curr.kind_rank < prev.kind_rank:
        violations.append({
            "file": file_path,
            "line": curr.line,
            "container": curr.container,
            "rule": "kind-order",
            "symbol": curr.label,
            "previous_symbol": prev.label,
            "previous_line": prev.line,
            "message": (
                f"{curr.label} should appear before {prev.label} (line {prev.line}) "
                f"within the {curr.access} bucket of {curr.container}"
            ),
        })
        return
    if curr.kind_rank > prev.kind_rank:
        return
    if curr.static_rank < prev.static_rank:
        violations.append({
            "file": file_path,
            "line": curr.line,
            "container": curr.container,
            "rule": "static-order",
            "symbol": curr.label,
            "previous_symbol": prev.label,
            "previous_line": prev.line,
            "message": (
                f"static/type member {curr.label} should appear before instance member "
                f"{prev.label} (line {prev.line}) in {curr.container}"
            ),
        })
        return
    if curr.static_rank > prev.static_rank:
        return
    if curr.name < prev.name or (curr.name == prev.name and curr.signature < prev.signature):
        violations.append({
            "file": file_path,
            "line": curr.line,
            "container": curr.container,
            "rule": "name-order",
            "symbol": curr.label,
            "previous_symbol": prev.label,
            "previous_line": prev.line,
            "message": (
                f"{curr.label} should appear alphabetically before "
                f"{prev.label} (line {prev.line}) in {curr.container}"
            ),
        })


def lint_source(source: str, file_path: str = "<memory>") -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    masked = strip_comments_and_strings(source)
    violations: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    _parse_containers_and_lint(file_path, source, masked, 0, len(masked), violations, skipped)
    return violations, skipped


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
    all_skipped: list[dict[str, Any]] = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        v, s = lint_source(text, str(path))
        all_violations.extend(v)
        all_skipped.extend(s)

    ok = len(all_violations) == 0
    if args.json:
        print(
            json.dumps(
                {
                    "ok": ok,
                    "files_checked": len(files),
                    "violation_count": len(all_violations),
                    "violations": all_violations,
                    "skipped_count": len(all_skipped),
                    "skipped": all_skipped,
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
            print(f"OK: {len(files)} file(s) checked, 0 symbol-order violations.")
        else:
            print(f"\nFound {len(all_violations)} symbol-order violation(s) in {len(files)} file(s).")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
