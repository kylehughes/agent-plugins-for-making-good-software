---
name: planning-incremental-changes
description: "Break an agreed design or complex change into vertical, reversible slices and expand-contract migrations. Use proactively to sequence rollouts, shims, and verification gates; skip unresolved product discovery and agent goal contracts."
---

# Planning Incremental Changes

Turn an agreed design, specification, or complex engineering change into an ordered sequence of small, vertical, independently verifiable, and reversible implementation slices.

Use this skill once the target design and acceptance bar are settled, and the challenge is sequencing safe delivery, managing compatibility across boundaries, or coordinating multi-step migrations. If product scope, requirements, or major engineering tradeoffs remain unresolved, start with [brainstorming-design-specs](../brainstorming-design-specs/SKILL.md). If the deliverable is a compact finite termination contract for an autonomous agent loop, hand off to [compiling-agent-goals](../compiling-agent-goals/SKILL.md).

This skill is platform-neutral. Compose with available language, architecture, or storage companions when stack-specific binary, schema, or deployment rules apply, without restarting this planning workflow.

## Planning Contract

1. **Inspect real code before slicing.** Read the codebase to locate actual seams, callers, schemas, and tests; never plan around imagined abstractions.
2. **Keep every slice shippable or inert.** After each slice merges, the build passes, existing callers keep working, and partial rollout cannot corrupt persisted or in-flight data.
3. **Prefer vertical slices over horizontal layers.** Deliver end-to-end verifiable behavior or retire one concrete risk per slice rather than building unused models, then unused services, then wiring everything at the end.
4. **Make compatibility and rollback explicit.** Any change crossing a persisted, wire, public API, or multi-version deployment boundary must state its compatibility window and reversal path before destructive cleanup begins.
5. **Respect planning-only scope.** When the user asks for a plan, do not edit production code or create repository artifacts unless asked.

## Workflow

### 1. Inspect Current Seams and Contracts

Before proposing slices, inspect the smallest useful set of files to map:

- **Codebase seams:** modules, interfaces, call sites, dependency directions, and where behavior can be substituted cleanly.
- **External and persisted contracts:** database schemas, serialized payloads, caches, message queues, public APIs, CLI flags, and configuration formats.
- **Rollout and skew constraints:** zero-downtime deployments, mixed-version servers/clients running concurrently, background workers draining old jobs, or irreversible data writes.
- **Verification surface:** existing test suites, static checks, build targets, and migration or dry-run tooling.

Surface any missing decision that materially changes rollout safety (for example, whether older clients must stay compatible) before locking the sequence.

### 2. Slice Vertically by Independently Verifiable Value

Break the change into the smallest slices that each satisfy three rules:

- **One coherent goal:** delivers a visible capability, introduces a verified seam, or completes one safe migration stage.
- **Bounded blast radius:** touches a reviewable set of files with clear ownership so mistakes are localized and easy to revert.
- **Independent proof:** can be verified on its own without waiting for future slices to land.

Reject horizontal slicing ("all types in slice 1, all persistence in slice 2, all UI in slice 3") because it delays integration risk until the final merge and leaves dead code in intermediate commits. A thin foundation slice is justified only when multiple later vertical slices share one stable contract or seam.

### 3. Sequence Risky Transitions Safely

When a slice alters existing behavior, schemas, or APIs in ways that cannot switch atomically:

- **Expand before contracting:** add the new schema, endpoint, or code path alongside the old one before migrating callers or removing legacy paths.
- **Introduce shims or strangler seams:** route callers through a narrow adapter so old and new implementations can coexist and switch incrementally.
- **Gate risky cutovers:** use feature flags, dark launches, or shadow reads when production traffic or gradual rollout is needed; always schedule an explicit cleanup slice to retire temporary shims and flags.
- **Isolate irreversible steps:** never bundle a destructive drop, backfill, or format break with feature code in the same slice.

Load [migration patterns](references/migration-patterns.md) when planning schema changes, dual-writes, API deprecations, strangler migrations, or rollback matrices.

### 4. Define Ownership, Dependencies, and Gates

For each slice, make four items explicit:

1. **Ownership boundary:** exact directories, modules, or interfaces the slice owns, plus adjacent areas explicitly out of scope.
2. **Dependency order:** which earlier slices must land first and which slices are independent enough to execute in parallel without file conflicts.
3. **Verification gate:** the exact tests, build checks, parity checks, or rollout signals proving the slice works. Compose with [designing-verification-strategies](../designing-verification-strategies/SKILL.md) when choosing test boundaries or determinism controls for a slice.
4. **Rollback step:** how to undo or disable the slice safely if verification or rollout fails (flag off, revert commit, keep legacy read path).

### 5. Hand Off Cleanly to Execution

Deliver the plan in a form an implementer can execute slice-by-slice without re-analyzing the codebase:

- For interactive, end-to-end delivery of slices in the current session, hand off to [delivering-changes](../delivering-changes/SKILL.md).
- For packaging slices into finite, self-contained autonomous-loop contracts, hand off to [compiling-agent-goals](../compiling-agent-goals/SKILL.md).
- If the request is planning-only, stop cleanly after presenting the plan and any unresolved rollout prerequisites.

## Plan Format

Keep the plan compact and scannable; omit sections that do not apply:

- **Context & Constraints:** target outcome, inspected seams, compatibility/skew rules, and non-goals.
- **Slice Sequence:** short dependency table or ordered list identifying serial versus parallel tracks.
- **Per-Slice Contract:**
  - *Goal* — observable outcome of this slice.
  - *Ownership* — files/modules in scope and exclusions.
  - *Compatibility & Rollback* — mixed-version behavior and reversal step.
  - *Verification Gate* — concrete check proving completion.
- **Cleanup & Retirement:** temporary flags, shims, or legacy paths to remove once cutover succeeds.

## Reference Map

Load only what the current change needs:

- [Migration patterns](references/migration-patterns.md): expand-contract, dual-write/backfill, strangler seams, API deprecation, feature flags, and rollback checklists.
- [Slicing checklist](references/slicing-checklist.md): pre-handoff checks for verticality, compatibility, ownership, and reversibility.

Before finalizing the plan, confirm the [slicing checklist](references/slicing-checklist.md).
