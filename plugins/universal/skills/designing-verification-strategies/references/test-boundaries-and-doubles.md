# Test Boundaries and Doubles

Use this guide when deciding which test layer owns a risk, which test double to use, and how to eliminate vacuous or flaky checks.

## 1. Layer Selection Matrix

| Layer | Best Used For | Avoid Using For | Typical Cost |
|---|---|---|---|
| **Pure unit** | Calculations, parsers, state machines, formatting, validation rules, error mapping | Verifying SQL queries, HTTP routing, serialization framework quirks, or real concurrency scheduling | Milliseconds; high signal |
| **Contract / boundary** | Persisted/wire serialization (including historical fixtures), API request/response schemas, adapter translation, fake-vs-real fidelity | Deep combinatorial business logic already covered by unit tests | Fast; catches integration drift |
| **Focused integration** | Real database transactions/constraints, filesystem permissions, framework DI/middleware wiring, multi-component workflows | Exhaustive input edge-case matrices | Moderate; exercises real wiring |
| **Property / deterministic simulation** | Invariant properties across generated inputs, state-machine interleavings, retry/recovery sequences under a fixed seed | Simple deterministic 1-to-1 mappings where table tests are clearer | Moderate; finds unexpected edge sequences |
| **End-to-end smoke** | Critical user journeys across deployed or fully wired components | Detailed branch coverage or error-handling matrices | Slowest; highest maintenance cost |

## 2. Test Double Hierarchy

Prefer the least invasive stand-in that keeps the test fast and deterministic:

1. **Real collaborator** — default whenever the dependency is deterministic, local, and fast (pure helpers, value types, local parsers, in-memory stores).
2. **In-memory fake** — a working lightweight implementation of a boundary interface (e.g., in-memory repository, fake clock, in-memory queue). Prefer a shared fake backed by contract tests over ad hoc per-test mocks.
3. **Stub** — returns canned inputs or errors to drive a specific branch (e.g., simulating a gateway timeout or rate-limit response) without asserting how it was called.
4. **Spy** — records observable side effects at a real boundary (e.g., emitted audit events, outgoing HTTP requests) so the test can assert on what left the boundary.
5. **Interaction mock** — asserts exact method calls, call counts, or argument order. Restrict strictly to side-effecting external boundaries where the outgoing call *is* the contract (e.g., billing charge dispatch, webhook delivery).

### Over-Mocking Smells

- Mocking internal helpers or private collaborators of the unit under test: locks tests to refactoring and hides broken wiring between collaborators.
- Mocking types you do not own (database drivers, HTTP libraries, OS APIs) directly inside business-logic tests: wrap the external boundary in a thin project-owned interface, test the wrapper with a focused integration/contract test, and fake the interface elsewhere.
- Drift between fake and production behavior: run the same small contract test suite against both the in-memory fake and the real implementation when the fake models nontrivial semantics (transactions, uniqueness, ordering, pagination).

## 3. Non-Vacuous Assertion Discipline

Watch for common patterns that look like coverage while catching nothing:

| Vacuous Pattern | Why It Fails to Protect | Stronger Replacement |
|---|---|---|
| **Echoing a stub** (`when(repo.get).return(x); assert(service.get() == x)`) | Tests the mocking library, not meaningful production behavior | Test real transformation, caching, fallback, or integration wiring instead |
| **Assertion-free execution** (running code and checking only that no exception occurred) | Silent wrong outputs, dropped writes, or no-ops still pass | Assert the exact returned value, persisted state, or boundary event |
| **Tautological expected values** (recomputing expected output using the same helper/formula as production) | A bug in the shared helper passes both sides | Use independent, literal expected outputs or independent reference checks |
| **Unpaired error checks** (asserting "throws any error") | A setup bug, null pointer, or wrong argument satisfies the check | Assert the specific error class/code/condition and pair with a valid control |
| **Round-trip-only serialization tests** (`decode(encode(v)) == v`) | Paired incompatible changes to both encoder and decoder still round-trip | Pair round-trip checks with frozen historical payloads and invalid-input fixtures |
| **Empty-collection false passes** (looping assertions over a list that is unexpectedly empty) | Zero iterations means zero assertions executed | Assert non-empty count or exact collection equality before inspecting elements |

## 4. Determinism Controls

- **Controllable clocks:** Pass a clock or scheduler abstraction into code that measures elapsed time, schedules retries, expires tokens, or formats "now". Tests advance the clock explicitly and assert the exact resulting state transition.
- **Seeded generators:** When using randomized inputs or fuzz/property tests, derive randomness from an injectable seed, log the seed on failure, and promote discovered failing cases into permanent deterministic regression fixtures.
- **Explicit happens-before edges:** Replace `sleep(100ms)` with awaiting a completion handle, channel/queue emission, barrier, or explicit state notification. Keep a real-time timeout only as a fail-fast outer bound so a broken test hangs visibly instead of forever.
- **Clean test isolation:** Allocate a unique temporary directory, isolated schema/rolled-back transaction, or unique entity prefix per test. Register cleanup in a guaranteed teardown hook so failing assertions never leak state into sibling tests.
- **Order independence:** Verify tests pass individually, in parallel, and in shuffled order when the runner supports it.
