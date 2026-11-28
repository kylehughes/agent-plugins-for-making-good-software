---
name: designing-verification-strategies
description: "Design platform-agnostic test and verification strategies: pick test boundaries, write non-vacuous assertions, and control time, I/O, and nondeterminism. Use proactively for test planning and testability; skip formal invariant proofs."
---

# Designing Verification Strategies

Design test and verification strategies that catch real regressions at the lowest sustainable cost. Focus on choosing the right boundary, asserting observable contracts rather than implementation mirrors, and eliminating sources of nondeterminism.

Use this skill when planning test coverage for a new feature or refactor, deciding how to structure test doubles and seams, or repairing brittle, slow, or vacuous test suites. Formal claims that invalid states are unrepresentable or unreachable across all paths belong to [verifying-invariants](../verifying-invariants/SKILL.md). Read-only defect review of a diff belongs to [reviewing-code](../reviewing-code/SKILL.md), and interactive bug hunting belongs to [debugging-root-causes](../debugging-root-causes/SKILL.md).

This skill is deliberately platform-neutral. When writing or refining tests in a specific ecosystem, compose with an available language or platform testing companion for framework syntax, runner traits, and stack-specific async or UI primitives; its rules win for that platform without restarting this strategy workflow.

## Verification Contract

1. **Test contracts, not internals.** Assert externally observable outputs, state transitions, and boundary side effects so behavior-preserving refactors do not break tests.
2. **Require non-vacuous assertions.** Every test must be capable of failing when the guarded behavior regresses. A test that passes trivially or only confirms mock wiring adds false confidence.
3. **Match cost to risk.** Prefer the fastest, narrowest layer that genuinely exercises the failure mode; reserve heavier integration or end-to-end checks for risks that only manifest across real collaborators.
4. **Eliminate nondeterminism structurally.** Control clocks, randomness, concurrency synchronization, and shared state through explicit seams rather than wall-clock sleeps or retry loops.
5. **Respect project boundaries.** Reuse existing test utilities, fixtures, and runners. Do not introduce new testing frameworks, dependencies, or broad test harnesses unless authorized and justified by concrete need.

## Workflow

### 1. Map Contracts and Failure Modes

Start from what can actually go wrong, not from a quota of tests per file:

- **Input boundaries:** normal, empty, missing, minimum/maximum, malformed, duplicate, and hostile/untrusted inputs.
- **State transitions:** legal sequences, idempotency, retries, partial failures, and cancellation/cleanup paths.
- **Compatibility contracts:** persisted schemas, historical fixtures, wire formats, error codes, and versioned defaults.
- **Temporal and concurrent behavior:** timeouts, debouncing, ordering, reentrancy, and backpressure.
- **Integration seams:** query semantics, serialization, transaction boundaries, configuration parsing, and external adapter error mapping.

Rank failure modes by blast radius and likelihood so verification effort targets real risk first.

### 2. Choose the Lightest Effective Layer

Assign each risk to the narrowest layer where the defect can actually occur:

- **Pure unit tests:** deterministic logic, transformations, parsers, validators, and in-memory state machines with no external I/O.
- **Contract / boundary tests:** serialization round trips plus historical/malformed fixtures, adapter error mapping, and public API surfaces.
- **Focused integration tests:** behavior that depends on real interaction with a database engine, filesystem, HTTP router, dependency graph, or framework lifecycle.
- **Parameterized / property / simulation checks:** algebraic properties, broad input matrices, or seeded multi-step operation sequences.
- **Targeted regression tests:** minimal tests anchored to a reproduced bug that fail before the fix and pass after it.

Avoid duplicating the same branch matrix at every layer. Load [test boundaries and doubles](references/test-boundaries-and-doubles.md) when choosing between real collaborators, fakes, stubs, and mocks.

### 3. Enforce Non-Vacuous Assertion Discipline

Check every planned or existing test against three failure questions:

1. **Mutation intuition:** If I deleted or inverted the core production condition, would this test fail with a clear diagnostic?
2. **Contract fidelity:** Does the assertion verify an observable outcome rather than echoing the implementation's internal call sequence?
3. **Control pairing:** For rejection or error tests, is there a nearby valid control under the same setup proving the test did not fail for an unrelated configuration or fixture mistake?

Reject assertion-free "does not crash" tests when a concrete output or state change can be checked, and reject mock-heavy tests that merely assert the stub returned what the test programmed it to return.

### 4. Control Time, I/O, and Nondeterminism

Design seams so tests are deterministic under parallel execution and heavy CI load:

- **Time:** inject a controllable clock or logical time source into code that sleeps, expires, retries, or schedules; reserve real-time timeouts solely as outer safety nets to prevent hung runs.
- **Randomness and ordering:** inject deterministic seeds, print the seed on failure, and avoid asserting on unspecified map/set iteration order.
- **Asynchronous coordination:** synchronize on explicit happens-before edges (barriers, completions, channels, or ordered event recorders) instead of `sleep` or fixed yield loops.
- **State isolation:** give each test isolated temp directories, schemas/transactions, or unique identifiers; avoid mutating process-global state or shared singletons without strict serialization and guaranteed cleanup.

### 5. Compose Platform Companions and Escalate Proof Claims

- Delegate framework annotations, assertion macros, runner configuration, and platform-specific concurrency or UI primitives to the matching language or platform testing companion when available, reusing the failure-mode map and boundary decisions made here.
- When a requirement asserts that an invalid state can **never** be constructed or reached—rather than checking representative test cases—hand off the formal boundary and evidence-bounding contract to [verifying-invariants](../verifying-invariants/SKILL.md).

## Strategy Output

When producing a verification plan, present a concise matrix before or alongside test code:

| Risk / Contract | Layer | Seam / Double | Determinism Control | Key Assertion |
|---|---|---|---|---|
| Concrete behavior or failure mode | Unit / Contract / Integration | Real collaborator or narrow fake | Clock / seed / barrier / isolated store | Observable outcome that fails on regression |

Follow the matrix with explicit **Uncovered Limits** (behaviors intentionally deferred to higher environments, manual checks, or later CI stages) and mark planned checks as unrun until executed.

## Reference Map

Load only what the current verification design needs:

- [Test boundaries and doubles](references/test-boundaries-and-doubles.md): layer selection, real collaborator vs. fake/stub/mock discipline, vacuous test smells, and determinism patterns.
- [Verification checklist](references/verification-checklist.md): pre-completion review for test plans and verification suites.

Before finalizing a verification plan or test suite, confirm the [verification checklist](references/verification-checklist.md).
