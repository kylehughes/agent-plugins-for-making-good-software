# Substantive workflow

Use this reference only after [Hardening Changes](../SKILL.md) selects the substantive path. Continue with its frozen surface, risk tier, `STATE_DIR`, and auditor set through five phases: audit, decide, fix, compile checkpoint, and re-audit. Obtain completed findings before fixing.

## Fast-Path Execution and State Capture

Apply the selected risk tier from the entry point (re-tiering upward immediately if fixes cross into a boundary-sensitive surface):

- **Trivial**: run deterministic checks (`check-whitespace`, formatting/validation) and a single focused review pass from the matching reviewer; skip multi-agent fan-out and `verifying-invariants` scaffolding.
- **Standard**: run scoped specialist reviewers matching touched concerns and the compile checkpoint; skip `verifying-invariants` unless a boundary or invariant claim surfaces.
- **Boundary-sensitive**: load [verifying-invariants](../../verifying-invariants/SKILL.md) before boundary judgments or edits, complete its semantics-owner activation record (selected companion or confirmed absence), run the full substantive loop, and complete the final claim review.

Delegate all temp-dir allocation, pre-edit/implemented snapshots, verbatim reviewer packets, and owned-only whitespace checks to [workflow_state.py](../scripts/workflow_state.py). Resolve `<workflow_state>` against the `hardening-changes` skill directory and run commands from `<project-root>`:

```sh
# If not already allocated by an enclosing workflow:
STATE_DIR=$(python3 <workflow_state> init --repo <project-root>)
python3 <workflow_state> snapshot --state-dir "$STATE_DIR" --stage task-entry --files <owned-paths...>
# Capture pre-hardening implemented state before fixing:
python3 <workflow_state> snapshot --state-dir "$STATE_DIR" --stage implemented --files <owned-paths...>
```

Capture any newly affected path before its first edit (`--force` to refresh a stage). Reviewers receive retained baselines inline via `workflow_state.py packet` and never read `STATE_DIR` directly. The initial working tree supplies prior behavior for comparison, not authority to preserve defects; authoritative requirements decide what must hold.

Surfaces the branch does not implicate stay untouched. Defer owned work only when completing it requires app-wide rearchitecture or a product decision. **By default, this path uses a compile checkpoint rather than a full verification pass**; explicit project-companion checks required during hardening still run here.

## Dispositions

Every finding receives one disposition. Do not dismiss findings as low priority or rewrite unrelated code.

| Disposition | Meaning | Action |
|---|---|---|
| Mechanical fix | A codified rule determines one correct outcome. | Fix automatically. |
| Judgment fix | Branch owns the thread; project evidence supports a best valid option. | Fix and record in decision ledger. |
| Defer | Requires app-wide rearchitecture or a product decision only the user can make. | Record with handoff fields. |
| Drop | Vague, speculative, or pre-existing drift outside branch ownership. | Record exclusion internally. |
| Blocker | Correctness, build, or architecture obstacle exceeding this loop. | Attended: stop and ask. Unattended: report `Blocked`. |

Mechanical fixes (ordering, formatting, voice, codified naming/localization, access control, file layout) are mandatory. Judgment fixes are decided from evidence and reported in the handoff rather than asked mid-loop. Effort alone never justifies deferring branch-owned work.

## Finding Classification

Walk in order:

1. **Ledger check:** Match on file path and underlying concern keeps the prior disposition unless concrete new evidence (build failure or demonstrated defect) overrides it.
2. **Ownership test:** Owned when branch changes introduce, extend, or destabilize the state; pre-existing drift in untouched code is **Drop**.
3. **Concreteness test:** Must name a concrete problem, affected code, and next action; otherwise **Drop**.
4. **Floorboards test:** Requires app-wide rearchitecture or product decision? Safe to merge without it → **Defer**; unsafe or misleading → **Blocker**.
5. **Fix now:** One codified outcome → **Mechanical fix**; multiple valid options → **Judgment fix**.

When unsure between mechanical and judgment, choose judgment; between fix-now and defer, fix now. Record deferrals while context is fresh: **Title** (3-8 words), **Why**, **Scope**, **Work**, **Effort** (`S`/`M`/`L`/`XL`), and **Evidence**.

## Run Modes

Resolve everything decidable from project evidence before stopping. Attended runs stop only for blockers and the exit offer to file deferred work (deferred to the enclosing workflow's final handoff when nested). Unattended runs make neither stop.

Keep the decision ledger in orchestrator state. Auditors return findings as text; follow the caller's delegation rules (pass matching agent instructions as prompt context when a named role is unavailable, or review directly). Bounded mechanical slices may go to delegated workers once file scope and acceptance criteria are fixed; workers do not build or run the project and always receive explicit working directories and quoted paths.

## Workflow

### Phase 1: Audit

Display the frozen surface (including untracked file lists). For **Trivial** changes, run a single focused reviewer pass. For **Standard** and **Boundary-sensitive** changes, run one reviewer per implicated concern in parallel:

| Agent | Question |
|---|---|
| `code-reviewer` | Does this fit the architecture? |
| `code-simplifier` | Could this reuse what exists, and does it waste work? |
| `correctness-reviewer` | Does this behave correctly on real paths? |
| `technical-writing-auditor` | Does this match the human voice? |

When platform plugins or projects provide specialist reviewers (codified standards, type-system enforcement, cognitive load, async-test determinism), pick one per concern or assign disjoint scopes. Record any concern reviewed directly because no specialist was available.

Assemble each reviewer's self-contained verbatim contract and inline baseline using:

```sh
python3 <workflow_state> packet --state-dir "$STATE_DIR" --mode substantive --files <owned-paths...>
```

All launched auditors must complete (re-launch failures); auditors omit non-findings rather than proposing Drop. Collect findings into the ledger, rejecting excluded observations internally without investigating repairs, and deduplicate by underlying failure across files or concern labels (correctness owns failure evidence; type specialist supplies representation tradeoffs; orchestrator decides). Close completed auditor sessions if kept active.

### Phase 2: Decide

Classify every finding above. Record deferrals, drops, and blockers as resolved ledger entries. For each judgment fix, log the choice, strongest alternative, and rationale so re-audits do not flip between valid designs. Print a brief informational summary of fix-now work.

### Phase 3: Fix

Apply every mechanical and judgment fix grouped by file inside its stated boundary, confirming zero open actionable findings before continuing.

### Phase 4: Compile Checkpoint and Deterministic Checks

Run the compile checkpoint after the first substantive fix batch touching source code, manifests, or project files (skip on purely mechanical iterations like ordering/whitespace; follow project-companion timing when stricter). Use the narrowest command compiling the full dependent graph of touched modules—not a changed-module-only incremental build. Reuse a passing checkpoint until later edits invalidate it; a project-required build covering the same graph satisfies it.

On default compile failure: if clearly caused by a just-applied fix, make the smallest repair in-boundary, re-run once, and give it a scoped re-audit; if ambiguous or in an untouched package, report **Blocker**. For failed project-required hardening checks, fix owned defects in-loop and report external/environmental failures as **Blocker**.

Run cheap deterministic checks on the owned surface:

- Always: `python3 <workflow_state> check-whitespace --state-dir "$STATE_DIR" --files <owned-paths...>` (handles both tracked and owned untracked text while separating pre-existing warnings).
- Agent configuration changed → run the repository's validation script when present.
- Scripts or tooling changed → run tooling unit tests when present.
- Declared architecture/design doc maintenance trigger fired → verify that document updated (missing update is a fix-now judgment finding).

### Phase 5: Re-Audit

Include owned companion-generated outputs using their pre-command snapshots without expanding ownership to unrelated drift.

If `verifying-invariants` was loaded (**Boundary-sensitive**), write every word of the intended final handoff to a draft file in `$STATE_DIR` once fixes and checks stabilize, read [Manager handoff](manager-handoff.md), and assemble the verbatim final claim-review packet with:

```sh
python3 <workflow_state> packet --state-dir "$STATE_DIR" --mode claim-review --files <owned-paths...> --draft "$STATE_DIR/final-draft.md"
```

Send that packet to the existing correctness reviewer (combining final scoped correctness re-audit and claim review in one pass). Supply any named missing input on an **Incomplete final claim review**; update the draft and re-run if findings cause edits.

Scope the return to Phase 1 by what changed:

- Surface materially unchanged → reuse completed code-audit results.
- Fixes added abstractions, touched package boundaries, or spanned concerns → full pass.
- Otherwise → only changed files through owning auditors (using fresh `workflow_state.py packet --mode substantive`).
- Exclusively trivial mechanical fixes → exit without re-auditing (except the mandatory final claim check when `verifying-invariants` was loaded).

## Termination and Decision Ledger

**Convergence is the exit condition**: stop when the latest audit yields zero actionable findings. If actionable findings persist across iterations, show the full disposition table and stop without declaring completion (attended: ask user; unattended: `Status: Needs decision`). At convergence, complete [Manager handoff](manager-handoff.md) (emitting the reviewed response when `verifying-invariants` applied).

Keep the **Decision Ledger** in conversational state (not a file) with three entry types—**Deferred**, **Dropped**, and **Judgment call**—to prevent re-litigating settled calls unless concrete new evidence appears. Mechanical findings never enter the ledger.

Before finishing, apply the [Manager handoff completion checklist](manager-handoff.md#completion-checklist).
