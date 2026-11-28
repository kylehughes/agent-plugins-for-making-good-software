# Attribution and Verification Notes

This skill and its references, examples, compiler corpus, and scripts are published under this repository's MIT License (see `LICENSE` at the repository root).

## Origin and primary sources

The domain-modeling, generic-proof, ownership/effect, and feature-status references were synthesized from the **Swift 6.4 Type System Companion** (`Swift_Type_System_Companion/`, dated `2026-10-18`, ZIP SHA-256 `4454c583ec5a9cc4dd80487ff19a9a2dc9925e5249588db8e4a06482bf35eb13`), which was generated for Kyle Hughes specifically for this repository. The maintained compiler corpus under `examples/compiler-corpus/` and saved Linux comparison reports under `evals/swift-type-integration/compiler-evidence/supplied-6.4.1/` derive from that companion package.

Primary Swift and Apple sources — Swift Evolution proposals, Swift.org documentation and release announcements, and Apple Developer Documentation — remain attributed through [source reference](references/sources.md). Supplied Linux compiler reports remain labeled separately from fresh primary-source checks and local Apple compiler runs in [feature status](references/swift-feature-status.md).

## Live toolchain verification (`2026-11-28`)

The bundled example suite was verified directly on `2026-11-28` against Apple Swift `6.4.2` (`swiftlang-6.4.2.1.9`, `Xcode 27.2`, Build `27B52`):

- `REQUIRE_SWIFTC=1 scripts/check_examples.sh` passed all 5 positive compile controls, all 5 negative compile-fail fixtures, and `CorePatternsRuntimeChecks` runtime checks.
- `python3 scripts/validate_skill.py .` passed skill structure validation.
- This check verifies the bundled example suite; the full 89-case compiler corpus and individual feature rows retain their separately dated evidence labels in [feature status](references/swift-feature-status.md).

## Maintainer records

Historical item-level coverage ledgers and source decisions remain archived under `docs/archive/swift-type-system-integration.md` and `docs/archive/swift-type-system-source-decisions.md` for maintainer traceability; using this skill does not require those repository-only records.
