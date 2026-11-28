---
name: debugging-root-causes
description: "Investigate bugs, crashes, regressions, and failures via minimal reproduction, competing hypotheses, and discriminating probes. Use proactively for first-pass root-cause diagnosis; skip read-only reviews and stalled escalation briefs."
---

# Debugging Root Causes

Diagnose bugs, crashes, regressions, test failures, and unexpected runtime behavior by proving the underlying mechanism before changing code. Prefer minimal reproducers, competing hypotheses, and discriminating probes over speculative edits.

Use this skill for first-pass root-cause investigation and verified bug fixes. Read-only diff or pull-request review belongs to [reviewing-code](../reviewing-code/SKILL.md). Writing a standalone handoff after investigation stalls belongs to [writing-escalation-briefs](../writing-escalation-briefs/SKILL.md).

This skill is platform-neutral. When the failure implicates language, runtime, concurrency, storage, or framework internals, compose with an available platform companion without restarting this investigation workflow.

## Investigation Contract

1. **Preserve read-only scope when asked.** If the request asks only for diagnosis or explanation, do not edit tracked files or run mutating commands.
2. **Reproduce before editing.** Do not apply speculative fixes or patch symptoms until the failure is observed and tied to a mechanism.
3. **Separate facts from hypotheses.** Label confirmed observations (exact logs, exit codes, diffs, stack traces) separately from inferences and untested explanations.
4. **Control variables.** Change one variable per probe. Keep investigative instrumentation reversible and remove temporary logging or scaffolding before finishing.
5. **Fix causes, not symptoms.** Reject changes that merely silence errors, add arbitrary delays, widen exception handlers, or hide corrupted state unless a deliberate mitigation is explicitly requested alongside a tracked root-cause fix.
6. **Cap speculative loops.** If bounded diagnostic passes exhaust available evidence, reproduction access, or tooling, stop guessing and escalate cleanly.

## Workflow

### 1. Reproduce First

Build the smallest, fastest reproducer that exhibits the failure reliably:

- Capture the exact command, inputs, configuration, environment, and expected versus actual behavior.
- Classify the failure mode early: deterministic on every run, intermittent/timing-sensitive, order- or state-dependent, or environment-specific (CI versus local, OS, dependency version, or data shape).
- For intermittent failures, measure the observed failure rate under a controlled repetition count and look for shared state, concurrency ordering, clock sensitivity, or external dependencies before reaching for fixes.
- If local reproduction is blocked by missing data, credentials, or environment access, record the exact blocker and switch to static trace analysis plus log/diff evidence rather than pretending the bug reproduced.

### 2. Freeze Observations Before Editing

Capture baseline evidence before modifying source files or environment state:

- Exact error messages, stack traces, exit statuses, HTTP payloads, or failing test names.
- Relevant versions (runtime, compiler, lockfile, schema, commit SHA) and recent changes (`git log`, `git diff`, deployment diffs).
- Minimal failing input and the closest known passing control input.

Preserving the baseline prevents investigative edits from erasing the original symptom or conflating a new mistake with the reported bug.

### 3. Form Competing Hypotheses and Discriminating Probes

Avoid anchoring on the first plausible story. Write down at least two competing hypotheses that fit every observed fact—for example, bad input crossing a boundary versus stale cached state versus a recent refactor changing evaluation order.

For each pair of hypotheses, design the cheapest **discriminating probe**: an experiment, assertion, bisection step, or log point whose result confirms one explanation while ruling out another.

- **History regressions:** binary search commits with automated predicates rather than reading dozens of diffs linearly.
- **Large inputs or pipelines:** bisect the input or split the pipeline at a clean data boundary to separate producer bugs from consumer bugs.
- **Environmental or timing failures:** isolate confounders (caches, parallel test interference, ambient time, network latency) one at a time.

Load [bisection and isolation](references/bisection-and-isolation.md) when narrowing large commit ranges, multi-layer flows, or nondeterministic failures.

### 4. Prove the Root Cause

Before writing a permanent fix, establish both sides of causality:

1. **Mechanism:** Trace the exact code path, state transition, or contract violation that turns the input into the observed failure.
2. **Sufficiency:** Explain why the proposed change removes that mechanism rather than masking the error or pushing invalid state downstream.
3. **Blast radius:** Check sibling call sites, callers, and related paths for the same defect class so a partial patch does not leave identical bugs behind.

If a probe disproves your leading hypothesis, record what was ruled out and revise the hypothesis list instead of forcing the original fix.

### 5. Verify with a Regression Check

Prove the fix against the original failure:

- Add or run a targeted regression test that **fails before the fix** and **passes after it**. Compose with [designing-verification-strategies](../designing-verification-strategies/SKILL.md) and any available platform testing companion to choose the lightest non-vacuous boundary and avoid timing-dependent checks.
- Remove temporary debug logs, breakpoints, or ad hoc test edits.
- Re-run the relevant existing test suite, build, or static checks to verify no new regressions were introduced.
- For an intermittent bug, verify the underlying synchronization or state defect directly rather than relying solely on a handful of clean runs; state any remaining verification limits honestly.

### 6. Stop or Escalate Cleanly

Do not spin in trial-and-error loops. Stop investigating and hand off to [writing-escalation-briefs](../writing-escalation-briefs/SKILL.md) when:

- Two to three bounded diagnostic passes produce no new discriminating evidence.
- The decisive check requires inaccessible environments, production telemetry, credentials, or domain decisions you do not hold.
- Competing hypotheses remain tied and further edits risk masking the real defect.

Carry forward the frozen observations, minimal reproducer, disproven hypotheses, and exact missing evidence so no investigation effort is lost.

## Output

Report findings concisely in this order:

1. **Reproducer:** exact command, input, or scenario and observed failure (or why reproduction was unavailable).
2. **Root cause:** confirmed mechanism with file/symbol evidence and why competing explanations were ruled out.
3. **Fix (or recommended direction):** minimal change addressing the cause and any sibling sites checked.
4. **Verification:** regression check results (before/after when executed), broader checks run, and any remaining limits.

## Reference Map

Load only what the current investigation needs:

- [Bisection and isolation](references/bisection-and-isolation.md): commit bisection, input/boundary minimization, confounder control, and intermittent-failure triage.
- [Diagnosis checklist](references/diagnosis-checklist.md): pre-completion verification and escalation trigger checks.

Before finalizing a diagnosis or fix, confirm the [diagnosis checklist](references/diagnosis-checklist.md).
