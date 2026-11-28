# Slicing Checklist

Before finalizing an incremental change plan, confirm:

- [ ] **Real seams inspected:** target files, callers, schemas, and test commands were verified in the repository rather than guessed.
- [ ] **Vertical value:** each slice delivers independently testable behavior, a justified shared seam, or one safe migration stage—not an unintegrated horizontal layer.
- [ ] **Green at every boundary:** every slice leaves the repository buildable, tested, and safe to deploy or merge on its own.
- [ ] **Mixed-version compatibility covered:** persisted data, wire formats, caches, queues, and public APIs tolerate concurrent old and new versions during rollout and rollback.
- [ ] **Clear ownership and ordering:** every slice names its file/module scope, explicit dependencies, and which slices can run in parallel without write conflicts.
- [ ] **Concrete verification gates:** each slice states the exact check or signal proving completion (including both flag states when gated).
- [ ] **Reversible steps and cleanup scheduled:** rollback steps are explicit for risky slices, and temporary shims, dual-writes, or release flags have a dedicated retirement slice.
