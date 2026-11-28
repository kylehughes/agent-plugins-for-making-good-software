# Verification Checklist

Before finalizing a verification strategy or test suite, confirm:

- [ ] **Failure modes mapped:** risky boundaries, state transitions, error paths, and compatibility contracts are explicitly identified rather than guessing from file structure.
- [ ] **Right layer chosen:** each risk is verified at the lightest layer that genuinely exercises the failure mode, without redundant cross-layer duplication.
- [ ] **Sound double discipline:** real collaborators or contract-backed fakes are preferred over brittle internal mocks; external boundaries are isolated cleanly.
- [ ] **Non-vacuous assertions:** every check would fail if the guarded behavior regressed; negative checks assert specific failure behavior and are paired with valid controls.
- [ ] **Deterministic by construction:** no wall-clock sleeps for progress, no unseeded randomness, no uncontrolled ambient clock/locale dependencies, and no cross-test state leakage.
- [ ] **Platform specifics composed cleanly:** ecosystem syntax and async/UI primitives follow the matching platform testing companion when available, and formal invalid-state proof claims route to `verifying-invariants`.
- [ ] **Honest accounting:** executed checks report exact commands and outcomes; planned or environment-gated checks are clearly labeled unrun with their remaining limits.
