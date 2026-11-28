# Diagnosis Checklist

Before finalizing a root-cause investigation or fix, confirm:

- [ ] **Observed failure captured:** exact reproducer (command, input, environment) and error output are recorded, or the exact blocker preventing reproduction is stated.
- [ ] **Baseline preserved:** observations were frozen before editing, and no temporary debug logs, prints, or probe hooks remain in tracked files.
- [ ] **Competing hypotheses tested:** at least one alternative explanation was considered and ruled out by evidence rather than assumption.
- [ ] **Causality proved:** the confirmed mechanism explains every observed symptom, and the fix removes the cause rather than masking it.
- [ ] **Sibling paths checked:** adjacent callers or identical patterns were inspected for the same defect class.
- [ ] **Regression check verified:** a targeted check failed before the fix and passed after it, and relevant existing checks still pass (or remaining verification limits are stated).
- [ ] **Escalation discipline honored:** if bounded probes stalled without converging, the investigation stopped cleanly and handed off to `writing-escalation-briefs` instead of guessing further.
