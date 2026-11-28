# Migration Patterns

Use these staged patterns when a change affects persisted data, wire formats, public APIs, or live traffic and cannot be deployed atomically.

## 1. Expand–Contract (Schema, Field, or Semantic Change)

Never rename, retype, or drop a live column, serialized key, or contract field in one deploy when older and newer versions can run concurrently.

1. **Expand:** add the new field/column/table as nullable or defaulted. Deploy readers that tolerate both old and new shapes (preferring new when present, falling back to old).
2. **Migrate writers and backfill:** update writers to populate both old and new representations (dual-write), then run an idempotent, resumable backfill for historical records. Verify parity between old and new data.
3. **Switch reads:** flip readers to rely on the new representation (optionally behind a flag or canary with discrepancy logging). Confirm zero fallback hits across a full release/drain window.
4. **Contract:** stop writing the legacy representation in one deploy, then remove legacy columns/fields/code in a final cleanup slice only after rollback no longer depends on them.

### Mixed-Version Skew Check

Before approving any expand–contract slice, verify all four interactions:

- Old writer → New reader
- New writer → Old reader
- Old writer → Old reader (unchanged)
- New writer → New reader (target state)

If a rollback during step 2 or 3 reintroduces an old reader, the new writer must still emit what the old reader expects until the rollback window has closed.

## 2. Dual-Write, Backfill, and Parity Verification

- **Make backfills idempotent and batched:** re-running on the same range must not duplicate rows or overwrite newer writes. Throttle batch sizes to protect production I/O and locks.
- **Anchor on a monotonic cutoff or timestamp:** avoid racing with concurrent live writes; ensure dual-write is live *before* the backfill starts.
- **Verify parity quantitatively:** compare row counts, checksums, or sampled outputs between old and new stores before cutting over reads. Investigate mismatches before advancing.

## 3. Strangler Fig and Seam Introduction

Use when replacing a legacy subsystem or monolith path incrementally:

1. **Introduce a narrow seam:** extract an interface, router, or facade at the caller boundary with zero behavior change. Verify with characterization or contract tests.
2. **Route one vertical slice:** implement the new path behind the seam for the lowest-risk route, tenant, or operation.
3. **Compare outputs (optional shadow mode):** run new logic alongside legacy logic without affecting user-visible side effects; log diffs to uncover undocumented legacy quirks.
4. **Migrate remaining slices and delete legacy:** move callers in small batches, then remove the old implementation and collapse the temporary seam if no longer needed.

## 4. API and Wire-Format Deprecation

- **Additive first:** add new optional fields, endpoints, or parameters while honoring existing defaults and semantics.
- **Tolerant readers:** ensure parsers ignore unknown fields safely so forward-compatible payloads do not break older consumers.
- **Observable deprecation:** emit structured deprecation telemetry or warnings to identify remaining callers before scheduling removal.
- **Separate removal:** remove deprecated endpoints or fields only in a dedicated slice after usage drops to zero or the published compatibility window expires.

## 5. Feature Flags and Dark Launches

- Use release flags to decouple **deployment** from **activation**, allowing instant rollback without redeploying code.
- Keep flag evaluation at clean entry boundaries rather than scattering conditionals deep across internal functions.
- Always test both `flag=off` (legacy preserved) and `flag=on` (new behavior) in the slice's verification gate.
- Schedule flag retirement as an explicit final slice in the plan; expired release flags become permanent maintenance debt.

## 6. Rollback Checklist

Before starting a risky slice, verify:

- **Reversible code deploy:** reverting the commit or disabling the flag restores prior behavior without manual data repair.
- **No destructive schema/data loss:** dropped columns, truncated tables, or overwritten formats are deferred until rollback is no longer needed.
- **In-flight work handled:** queued jobs, scheduled tasks, and cached entries produced by the new version will not crash the previous version if rolled back.
- **Clear trigger:** state what failure signal (error rate, parity mismatch, failed smoke check) triggers rollback and who executes it.
