# Bisection and Isolation

Use these techniques when the failing code path is not obvious from the stack trace or when a failure spans many commits, layers, or nondeterministic conditions.

## 1. History Bisection (`git bisect`)

When a behavior worked previously and broke later, binary search beats manual diff reading once more than ~6 commits separate good and bad states.

### Workflow

1. Confirm the current commit fails with the exact reproducer (`bad`).
2. Confirm a known earlier commit passes with the same reproducer (`good`). Do not guess `good`—verify it.
3. Write a self-contained predicate command or script that exits:
   - `0` when the commit is good;
   - `1` (or `1`–`124`, `126`–`127`) when the commit exhibits the target bug;
   - `125` when the commit cannot be built or tested for an unrelated reason (tells `git bisect` to skip).
4. Run `git bisect start <bad> <good>` followed by `git bisect run <predicate>`.
5. Always clean up with `git bisect reset` so the working tree returns to its original revision.

### Guardrails

- Keep the predicate script outside tracked paths (for example in a temporary directory) so checkout steps do not collide with untracked files.
- Ensure the predicate checks the **specific** symptom, not merely "any test failed." A compile failure or unrelated broken test returning `1` points bisection at the wrong commit.
- Distinguish **regression introduction** from **latent exposure**: the first bad commit may have introduced a new caller, feature flag, or dependency version that exposed a pre-existing bug elsewhere. Inspect the identified commit carefully before assuming its diff is the sole cause.

## 2. Input and Pipeline Minimization

When a large payload, dataset, or multi-step user flow triggers a bug:

1. **Establish a fast oracle:** a single command that runs in seconds and clearly distinguishes failing from passing inputs.
2. **Halve the input:** remove half the records, fields, files, or steps. If the failure persists, keep the smaller half; otherwise swap halves or test interactions between two halves.
3. **Shrink to the minimal diff from a passing control:** the ideal reproducer is one small failing input next to an almost identical passing input. The single difference between them directly identifies the triggering condition.
4. **Split at serialization or module boundaries:** capture the exact intermediate artifact (parsed AST, normalized DTO, SQL query, serialized JSON, queued job) at the midpoint of the pipeline.
   - If the midpoint artifact is already wrong, the bug is upstream (producer).
   - If the midpoint artifact is valid and replaying it directly still fails, the bug is downstream (consumer).

## 3. Confounder Control

Hidden variables frequently mislead investigations. Change **one** factor at a time and revert it before testing the next:

- **Build and dependency caches:** stale compiled artifacts, cached package trees, generated code, or bytecode caches.
- **Persistent state:** leftover rows in a local database, temp files, browser/app caches, or seeded fixtures from prior runs.
- **Ambient environment:** timezone, locale, wall-clock date (month-end, leap year, DST), working directory, environment variables, CPU architecture, or file-system case sensitivity.
- **Execution order and parallelism:** run the failing test alone, then in reverse order, then alongside its full suite to detect shared mutable state or singleton leakage.

## 4. Triaging Intermittent and Nondeterministic Failures

Do not label a failure "flaky" and move on; intermittent failures are deterministic bugs triggered by an uncontrolled input (schedule, clock, ordering, or shared state).

| Symptom Clue | Likely Mechanism | Discriminating Probe |
|---|---|---|
| Fails only in parallel or whole-suite runs | Shared singleton, global cache, static config, or reused temp path/ID | Run the test in isolation vs. paired with suspected neighbor; inspect shared state mutations |
| Fails more often under CI load or slow machines | Race condition, missing happens-before barrier, or tight wall-clock timeout | Inspect async wait edges; inject a deliberate delay before the suspected racing step to force 100% failure |
| Fails at specific dates/hours or in certain regions | Ambient clock, timezone offset, DST boundary, or locale formatting | Pin clock/timezone/locale explicitly to reproduce deterministically |
| Fails on every Nth run or after long uptime | Resource leak, unbounded cache, connection pool exhaustion, or hash-iteration order | Inspect pool/file-descriptor counts or randomize iteration/seed explicitly |
| Disappears when logging is added | Timing-sensitive race ("Heisenbug") | Replace synchronous I/O logging with low-overhead in-memory ring tracing or inject controlled scheduling delays |

### Proving a Race Deterministically

A strong proof for a concurrency or timing bug is to **make it fail 100% of the time** by inserting a temporary barrier or delay at the suspected interleaving window, confirm the exact symptom appears, then remove the barrier and verify the fix closes the window structurally (not by making the race less likely).

## 5. Investigation Anti-Patterns

- **Shotgun patching:** editing three plausible places at once. Even if the failure disappears, you do not know which change mattered or whether the other edits introduced regressions.
- **Destroying the reproducer:** modifying the failing test or fixture to "make it pass" before understanding why it failed.
- **Treating correlation as cause:** assuming the most recent commit, loudest log warning, or deepest stack frame is the root cause without testing a competing explanation.
- **Masking with retries or sleeps:** adding `sleep`, raising timeouts, or catching broad exceptions hides the mechanism and converts a local bug into a rarer production failure.
