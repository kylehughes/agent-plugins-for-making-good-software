---
name: delivering-changes
description: "Carry a requested change through implementation, simplification, hardening, and required checks to a PR-ready handoff. Use proactively when the user delegates end-to-end delivery; preserve narrower requests and project checkpoints."
---

# Delivering Changes

Take ownership of a requested change through its PR-ready handoff, continuing from implementation through simplification, hardening, and required pre-PR checks without separate prompts per stage.

## Scope and Completion Contract

Use this workflow when the user delegates end-to-end delivery from request (ticket, brief, or conversation) through review preparation. Narrower requests (planning, implementation, simplification, or read-only review) keep their narrower scope.

The endpoint is a reviewable change with required pre-PR checks complete. Committing, pushing, opening PRs, merging, releasing, and updating tickets follow existing user authorization and project rules; this skill does not grant those permissions. Carry out authorized follow-on work without re-asking.

Maintain one task scope, decision record, and verification account. Stage summaries are intermediate evidence, not stops. Continue until the handoff is ready or a required human check, unresolved decision, or blocker prevents progress. Do not create extra plan docs, registries, or tracking files just to run this workflow.

## Risk-Proportional Fast Paths

Classify the owned change once its surface is clear and scale review depth proportionally. Re-tier upward immediately if later edits cross into a boundary-sensitive surface:

- **Trivial**: isolated local change (typos, comments, formatting, or private single-file rename/cleanup touching no public API, concurrency, persistence, or invariants) — run deterministic checks and a single focused review pass from the matching reviewer (for example `technical-writing-auditor` for prose or `correctness-reviewer` for local code); skip multi-agent fan-out and invariant scaffolding.
- **Standard**: ordinary feature or bugfix across owned files without invariant or contract boundary changes — run simplification, scoped specialist reviewers matching touched concerns, and the compile/test checkpoint.
- **Boundary-sensitive**: public API, serialization/wire formats, persistence/migrations, concurrency/isolation, security/auth, or explicit invariant/enforcement boundaries — run the full substantive hardening loop, load `verifying-invariants`, and complete the final claim review.

## Workflow

### 1. Establish the Request, Scope, and Baseline

Read the ticket or brief, user commentary, and project instructions; explicit user corrections update the source request. Ask only when an ambiguity changes the intended outcome and cannot be resolved from context. Identify acceptance criteria, compatibility constraints, owned paths, manual checkpoints, and required checks from available skill descriptions and project guidance (do not search undisclosed skill folders).

Inspect the branch and working tree (staged, unstaged, untracked) to separate owned work from unrelated edits, including in shared files. A new file needed for the change joins the task without authorizing broader cleanup.

Allocate an isolated state directory and capture the pre-edit baseline via [workflow_state.py](../hardening-changes/scripts/workflow_state.py). Resolve `<workflow_state>` against the `hardening-changes` skill directory, run commands from `<project-root>`, and pass `--repo <project-root>` to `init`:

```sh
STATE_DIR=$(python3 <workflow_state> init --repo <project-root>)
python3 <workflow_state> snapshot --state-dir "$STATE_DIR" --stage task-entry --files <owned-paths...>
```

Capture any newly affected path before its first edit (`--force` when updating a stage). The source request stays authoritative; pre-existing defects are not requirements to preserve.

### 2. Implement and Verify Behavior

Implement the change using project patterns and applicable guidance, resolving routine choices from evidence. Run applicable automated checks and fix owned failures.

Apply required human checkpoints at the project-specified stage (default: after implementation and automated checks, before simplification and hardening) using [Manual Verification and Resumption](#manual-verification-and-resumption).

Before cleanup, capture the implemented behavior baseline so simplification and hardening reviewers compare against exact pre-cleanup contents:

```sh
python3 <workflow_state> snapshot --state-dir "$STATE_DIR" --stage implemented --files <owned-paths...>
```

### 3. Simplify the Owned Change

For **Standard** and **Boundary-sensitive** code changes, apply [simplifying-code](../simplifying-code/SKILL.md) (composing with any available platform companion without reloading active guidance), passing the owned surface, requirements, `STATE_DIR`, and completed verification. Preserve unrelated edits, retain completed review evidence for hardening, and skip edits when code is already simple. For prose-only or **Trivial** changes with no code to simplify, record that simplification does not apply and continue.

### 4. Harden Without Restarting

Apply [hardening-changes](../hardening-changes/SKILL.md) with the selected fast-path tier, owned surface, exclusions, `STATE_DIR` snapshots, decisions, and existing evidence. Reuse an earlier audit only when it meets the concern's review contract on materially unchanged artifacts; a simplification summary does not replace required hardening reviews.

Treat the hardening handoff as a stage result: resolve routine follow-ups within the task, preserve genuine blockers or decisions, carry any optional deferral-filing offer to the final handoff, and continue after **Hardening complete**.

### 5. Complete Delivery Checks

Run remaining executable pre-PR checks assigned after hardening (ordinary builds, tests, generation, and inspections are coordinator work when authorized, not human checkpoints). Leave checks assigned to PR CI, merge, or release at their designated stage and name them in the handoff; missing pre-PR evidence blocks **Ready for PR**.

Reuse passing checks that still cover the final artifacts unless project rules require reruns. Re-run affected checks and owning reviews after repairs without restarting the whole sequence. If later changes alter substantive claims or the final explanation, submit the revised complete draft via `workflow_state.py packet --mode claim-review` to the same applicable reviewer under the existing claim-review contract.

### 6. Hand Off the Change

Return one concise handoff:

- **Status:** `Ready for PR`, `Awaiting manual verification`, `Needs decision`, or `Blocked`.
- **Changed:** Delivered behavior and material decisions.
- **Proof:** Completed checks, review outcomes, and user-reported manual verification with limits.
- **Next:** PR handoff or authorized follow-on action; otherwise the exact missing check, decision, or unblock step, plus later project gates and material deferred work.

Report **Ready for PR** only when implementation, applicable simplification, hardening, and required pre-PR verification are complete on final artifacts. Never report user checks as agent tests; emit the reviewed response when claim review applied.

## Manual Verification and Resumption

Human checkpoints come from the task or project—a UI edit alone does not require one. When pausing, give a reviewable result stating what to check, how to reach it, expected behavior, and remaining stages, preserving state in the conversation or existing task mechanism.

Resume only after the user reports the result (silence, elapsed time, or unrelated replies do not satisfy it). Fix scoped defects, repeat affected checks, and request manual rechecks only for interactions invalidated by later edits; otherwise continue automatically.

## Reference Map

Load each stage's instructions when it begins:

- [Simplifying code](../simplifying-code/SKILL.md): behavior-preserving cleanup and platform composition.
- [Hardening changes](../hardening-changes/SKILL.md): risk-proportional review, project companions, fixes, convergence, and stage handoff.
- [Planning incremental changes](../planning-incremental-changes/SKILL.md): decompose multi-step designs or risky migrations into vertical reversible slices before delivery.
- [Workflow state helper](../hardening-changes/scripts/workflow_state.py): isolated temp state allocation, `task-entry`/`implemented` snapshots, verbatim reviewer packets, and deterministic checks.

Before finishing, confirm the request is delivered, required stages finished, evidence covers final artifacts, and every remaining action is assigned to its proper stage.
