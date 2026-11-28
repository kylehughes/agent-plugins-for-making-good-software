---
name: hardening-changes
description: "Harden owned changes through scoped review and fixes. Use proactively when preparing a change set for a PR or when hardening is requested; read-only review belongs to reviewing-code."
---

# Hardening Changes

Prepare owned changes through the wording-only or substantive path below. The orchestrator owns fixes and dispositions; installed reviewers supply completed audits. Do not replace available reviewers with self-review because a patch is small. When delegation is unavailable, record that limit and perform the same scoped review directly.

## Scope Guard

Preserve any owned surface, exclusions, decisions, and evidence supplied by an enclosing workflow, and return the completed handoff so later delivery checks can continue.

Inspect `git status --short` first and freeze the audit surface:

- **Branch mode**: a branch or PR is requested, or no narrower surface is supplied and the tree is clean → base-branch diff to `HEAD`, plus owned staged, unstaged, and untracked changes. Confirm the base from repository context.
- **Working-tree mode**: uncommitted work is requested, or no narrower surface is supplied and the tree is dirty → `git status --short`, `git diff HEAD --find-renames=20%`, and owned untracked files. An empty committed diff with a dirty tree requires working-tree mode; never report a clean branch while uncommitted work exists.

Fixes extend as far as the owned thread requires (including updating sibling call sites or generated registrations), **but the audit surface is frozen at initial inspection and does not ratchet**. Audit completion edits outside the surface only for correctness of those edits, never to mine neighboring files for unrelated drift.

Delegate state allocation, snapshots, verbatim reviewer packets, whitespace checks, and wording non-no-op checks to [workflow_state.py](scripts/workflow_state.py). Resolve `<workflow_state>` against this skill's directory, run commands from `<project-root>`, and pass `--repo <project-root>` when initializing a fresh `STATE_DIR`:

```sh
STATE_DIR=$(python3 <workflow_state> init --repo <project-root>)
python3 <workflow_state> snapshot --state-dir "$STATE_DIR" --stage task-entry --files <owned-paths...>
```

Run owned-only whitespace validation with `python3 <workflow_state> check-whitespace --state-dir "$STATE_DIR" --files <owned-paths...>`. It checks only owned files (including untracked text), compares against `task-entry` so pre-existing unrelated warnings in shared files are reported separately without failing, and exits non-zero only on whitespace errors or conflict markers introduced or worsened by owned changes. Explicit project-required checks retain their own scope and failure policy.

## Choose the Path

Route from the request and changed hunks before selecting reviewers or reading implementation:

- **Wording-only:** Every changed hunk is prose or comments, and the request is for wording, clarity, or cleanup. Preserve prior meaning while improving expression. An accidental stronger claim is a prose defect to fix, not authority to audit implementation. Finish on the wording-only path below.
- **Substantive:** Code, configuration, or an intended contract changes; prose records a factual or behavioral change; or the user requests a truth audit or invariant assessment. Mixed requests with any factual/contract change take this path; explicit whole-document truth audits take precedence over wording-only routing.

A reviewer's interpretation of wording alone does not convert meaning-preservation work into a truth audit.

## Risk-Proportional Fast Paths

Scale substantive hardening effort to risk. Re-tier upward immediately if later edits cross into a boundary-sensitive surface:

- **Trivial**: isolated local change (typos, comments, formatting, private single-file rename/cleanup touching no public API, concurrency, persistence, or invariants) — run deterministic checks and a single focused review pass from the matching reviewer; skip multi-agent fan-out and invariant scaffolding.
- **Standard**: ordinary feature or bugfix across owned files without invariant or contract boundary changes — run scoped specialist reviewers matching touched concerns and the compile checkpoint; skip `verifying-invariants` unless a boundary or invariant claim surfaces.
- **Boundary-sensitive**: public API, serialization/wire formats, persistence/migrations, concurrency/isolation, security/auth, or explicit invariant/enforcement boundaries — run the full substantive loop, load `verifying-invariants`, and complete the final claim review.

Use only these `Status` values: **Hardening complete** (scoped stage converged, required reviews and hardening-stage checks passed), **Needs decision** (unresolved disposition), or **Blocked** (obstacle preventing completion). Checks assigned to a later ship gate belong in `Next`.

## Project Companions

Check available skill descriptions and project instructions for project-specific hardening companions by purpose (do not search undisclosed folders). Load or reuse each applicable companion and name it briefly; an unloadable applicable companion is a **Blocked** condition. Compose companion requirements into this single pass without starting another loop.

Explicit project requirements override default command timing, compile limits, and deferral. Run required hardening-stage commands (orchestrator runs commands; reviewers remain read-only), capturing pre-command snapshots first when commands can modify files and auditing owned outputs without expanding ownership to unrelated drift. Failed or unavailable required hardening steps block completion; later ship-gate checks remain pending under **Hardening complete**.

Freeze the auditor set to concerns actually implicated by the surface; skip irrelevant language-specific auditors and record why.

## Wording-only Path

1. Assemble the verbatim meaning-preservation request packet and send it to the technical-writing reviewer (do not read implementation or launch code/type reviewers):
   ```sh
   python3 <workflow_state> packet --state-dir "$STATE_DIR" --mode wording-only --files <owned-paths...> --editing-intent "<requested improvement>"
   ```
2. Apply justified edits to the **new** text, changing only the shortest spans responsible for material differences while preserving independent improvements. Ask the same reviewer once to localize an unlocalized rewrite; resolve editorial judgment internally and reject unrelated implementation observations.
3. Verify the edit still delivers a non-no-op improvement with:
   ```sh
   python3 <workflow_state> check-wording --state-dir "$STATE_DIR" --file <owned-file>
   ```
   If the check fails (byte-identical to baseline) or the editing intent was lost, draft at most one fresh meaning-preserving formulation from the old meaning, send it via `workflow_state.py packet --mode wording-only` (including the prior finding as context), and apply justified corrections. If no accepted improvement survives, keep the meaning-preserving text and report the undelivered cleanup without inventing churn.
4. Run `python3 <workflow_state> check-whitespace --state-dir "$STATE_DIR" --files <owned-paths...>` and any project-required doc/config validation. Skip compilation unless project rules explicitly require it during hardening (even for comment edits in source files). Review generated prose under the same contract; unexpected behavioral changes from a command require **Needs decision**.
5. Finish with `Status`, `Next`, `Changed`, and `Proof`, plus one sentence on the scoped prose-review result. Report **Needs decision** if the requested improvement remained undelivered, naming the objective and stated difference in `Next`. Do not speculate about code outside changed text, and do not load the substantive workflow or manager handoff.

## Substantive Path

Read [Substantive workflow](references/substantive-workflow.md) and [Manager handoff](references/manager-handoff.md) after selecting this path. Continue with the frozen surface, fast-path tier, `STATE_DIR`, and auditor set through audit, decide, fix, compile checkpoint, and re-audit, then emit the handoff.

## Reference Map

Read the references only for the substantive path; run the helper across all paths:

- [Workflow state helper](scripts/workflow_state.py): isolated temp state directory (`init`), exact snapshots (`snapshot`), verbatim reviewer packets (`packet`), owned-only whitespace checks (`check-whitespace`), and wording non-no-op checks (`check-wording`).
- [Substantive workflow](references/substantive-workflow.md): dispositions, fast-path execution, auditor contracts, phases, decision ledger, and termination.
- [Manager handoff](references/manager-handoff.md): substantive evidence requirements, final claim review, and handoff completion checklist.

Before finishing the wording-only path, check its five steps above. Before finishing the substantive path, apply the [Manager handoff completion checklist](references/manager-handoff.md#completion-checklist).
