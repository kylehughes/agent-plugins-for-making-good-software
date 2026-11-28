# AGENTS.md

Repository guidance for Agent Plugins for Making Good Software.

This file is canonical. `CLAUDE.md` is a symlink to it, so Claude Code, Codex, and Antigravity read the same instructions.

## Repository Shape

This repository is a plugin marketplace for Claude Code, Codex, and Antigravity. Skill and reviewer instructions are shared; manifests and runtime integration differ between hosts and are projected from `marketplace.spec.json` by `scripts/sync_manifests.py`.

- `marketplace.spec.json` — canonical marketplace and plugin metadata projected onto every host manifest and the `README.md` catalog sections.
- The marketplace ships four working-set plugins under `plugins/`:
  - `universal` — platform-agnostic tools for making good software.
  - `swift` — Swift language, package, concurrency, type-modeling, and testing tools plus all Swift reviewers.
  - `apple-apps` — iOS and Apple app frameworks, UI, App Intents, localization, accessibility, and simulator tooling.
  - `apple-ops` — Apple release-size auditing and App Store Connect business analysis.
- Each plugin holds its shared content and all three hosts' manifests:
  - `plugins/<plugin>/skills/` — bundled skills, one directory per skill.
  - `plugins/<plugin>/agents/` — bundled subagent definitions.
  - `plugins/<plugin>/.claude-plugin/plugin.json` — Claude plugin manifest.
  - `plugins/<plugin>/.codex-plugin/plugin.json` — Codex plugin manifest.
  - `plugins/<plugin>/.antigravity-plugin/plugin.json` — Antigravity plugin manifest (strictly constrained to `https://antigravity.google/schemas/v1/plugin.json`).
- Marketplace and workspace discovery manifests register every plugin:
  - `.claude-plugin/marketplace.json` for Claude Code.
  - `.agents/plugins/marketplace.json` for Codex.
  - `.agents/plugins.json` for Antigravity workspace discovery.

Keep a skill and the agents that preload it in the same plugin so agent `skills:` references resolve without a cross-plugin dependency. Claude Code and Antigravity discover the conventional `skills/` and `agents/` directories. Codex loads bundled skills; native registration of Markdown reviewer definitions depends on the host. When a named role is unavailable, pass its instructions to an available native agent or use the workflow's direct-review fallback. Do not treat skill registration as proof that reviewer roles registered. Codex UI metadata lives in `skills/<name>/agents/openai.yaml` alongside the shared skill body; Claude Code and Antigravity ignore that file. See [agent model selection](docs/agent-model-selection.md) for runtime-specific controls.

There are no MCP servers or hooks in this repository right now.

## Project Voice

Describe the marketplace and plugins by their purpose. Keep taglines, manifest descriptions, README introductions, and casual explanations broad, direct, and a little opinionated: "Plugins for making good software." Add only the distinction a reader needs to choose a plugin, such as its platform scope. Preserve that voice when polishing documentation.

Do not turn these descriptions into inventories of covered topics, technologies, skills, or agents. Such lists are awkward to read, difficult to keep in sync, and add little to a reader's understanding of the project's purpose. Adding a skill should not require rewriting the project description.

Put capability lists and counts in catalog tables, reference sections, and release notes where that detail serves a concrete purpose. Specific examples are welcome when they explain a workflow or help someone choose a tool. Individual skill and agent discovery descriptions still need precise task and scope information for accurate selection.

## Plugin Taxonomy and Composition

- `universal` is the platform-neutral core: its skills define procedure and contract and never embed platform rules.
- Platform plugins (`swift`, `apple-apps`, `apple-ops` today; future ones such as `android-platform`) ship companion skills that layer platform specifics on a universal skill. Canonical pairs: `simplifying-code` ↔ `simplifying-apple-platform-code`, `writing-technical-prose` ↔ `writing-apple-platform-documentation`, `designing-verification-strategies` ↔ `testing-swift-code` / `testing-async-swift-code`.
- Composition direction is upward-only (`universal` ← `swift` ← `apple-apps` / `apple-ops`). A universal skill refers to companions only by what they cover ("compose with a platform companion when one is available; its rules win for that platform") and never names a platform plugin's content. A companion skill names the universal skill it extends. Downward name references from `universal` to platform content are forbidden. Between platform layers, `swift` stays useful standalone and may mention `apple-apps` skills only conditionally ("when the `apple-apps` plugin is installed") without relative cross-plugin links; `apple-apps` and `apple-ops` may reference `swift` skills conditionally the same way.
- Compose within one workflow: reuse active guidance, the frozen scope, decisions, and evidence. A companion adds rules; it does not restart its foundation or create another audit or verification loop. Missing companions leave a useful standalone workflow with explicit limits.
- Agents follow the same rule: `skills:` frontmatter references only same-plugin skills; other plugins' agents are referred to by concern ("a reviewer focused on structural design fit, when available"), never by name. A plugin must be fully useful installed alone.
- Adding a platform plugin: add the plugin entry to `marketplace.spec.json`, add companion skills before agents, run `python3 scripts/sync_manifests.py` to generate Claude, Codex, and Antigravity manifests and update `README.md`, and extend `scripts/validate.py`'s version-token vocabulary if the platform has its own (for example `Android 15`, `API 35`). No universal file should need editing to add a platform.

## Single-Source Rule

Skills and agents are stored once and serve Claude Code, Codex, and Antigravity. Do not fork content per host.

- Write skill and agent bodies to be runtime-neutral. Where a behavior depends on the runtime (for example, task tools), describe the preferred path and a fallback rather than hard-coding one runtime.
- Keep host-specific structure in the projected manifests, not in the content.
- Edit `marketplace.spec.json` for marketplace and plugin metadata, then run `python3 scripts/sync_manifests.py` so every host manifest, `agents/openai.yaml`, and `README.md` catalog block stays consistent in the same change.

## Skill Maintenance

- Author every discovery `description` as one line in a JSON-compatible double-quoted scalar. This prevents YAML comment parsing from truncating terms such as `#expect`.
- Put the distinctive task or intent first. Keep supporting detail in the skill body or references; use exclusions only for real near-miss tasks that would otherwise trigger the skill.
- Keep descriptions within the repository editorial budgets: each skill ≤320 characters and all skill descriptions ≤7000; each agent ≤300 and all agent descriptions ≤2200. These are context-cost targets, not runtime or vendor guarantees.
- Every skill keeps a `SKILL.md` with `name` and `description` frontmatter.
- The `SKILL.md` `name` must equal the skill's directory name; the Agent Skills spec requires it. On import, strip any version or platform suffix (for example `-ios26-ios27`): both runtimes derive the invocation name from the frontmatter `name` for plugin skills, falling back to the directory, so a mismatch leaves the command and the directory you navigate to under different names.
- Keep identity fields (`name`, the `# ` H1, and the leading clause of `description`) free of specific OS or SDK version numbers; leave version-gating detail in the body where it is accurate.
- Preserve source `REFERENCE.md`, `ATTRIBUTION.md`, and `references/` files with their skill directories.
- Keep `description` written for implicit skill selection: describe in natural language when to use the skill. This drives Claude Code's automatic invocation and Codex's implicit selection.
- Keep every skill available for both explicit and automatic invocation. Omit Claude Code invocation restrictions (`disable-model-invocation`, `user-invocable`) and Codex `policy.allow_implicit_invocation`, or set their enabled defaults. Put authorization requirements immediately before the affected action in the workflow; discovery does not grant permission to act.
- Every skill also carries `skills/<name>/agents/openai.yaml` with Codex `interface` metadata: `display_name`, `short_description`, and a `default_prompt` (invoking the skill as `$<name>`). Claude Code ignores this file. Declare MCP dependencies there only when the skill needs them; retain automatic invocation.
- Canonical SKILL.md shape: frontmatter (`name` == directory, gerund, version-free identity) → H1 → scope/assumptions including when NOT to use → decision procedure/contract → workflow → `## Reference Map` with an imperative lead-in → checklist pointer. Exemplars: `writing-swift`, `modeling-swift-types-for-correctness`.
- Size budget: SKILL.md targets ≤ ~200 lines; exhaustive rules, tables, and examples live in `references/*.md`; every reference file must appear in the reference map (no orphans); split any reference beyond ~500 lines by topic.
- Attribution: imported or derived skills carry top-level `ATTRIBUTION.md`; source snapshots are top-level `REFERENCE.md`; load-on-demand content lives in `references/`. Manually authored skills may omit attribution.
- openai.yaml contract: `display_name` (Title Case of the gerund name), `short_description`, `default_prompt` beginning "Use $<skill-name> to …".
- Keep conditional reference selection narrow: preload only guides needed for every invocation, then link to the focused companion or reference to load after the changed concern is known.

## Agent Maintenance

- Agent `skills:` frontmatter preloads full skill bodies at startup. List only guides the agent always needs; conditionally read other same-plugin guides through relative links when a changed concern requires their rules. The field may be omitted when no guide is always needed.
- Keep conditional reference maps narrow: do not load a companion and a same-topic fallback by default when one guide answers the concern.
- Agents are Markdown files with frontmatter under `plugins/<plugin>/agents/`.
- Frontmatter is a superset: `name`, `description`, plus Claude Code and Antigravity fields (`tools`, `skills`, `model`, `effort`, `color`). Codex ignores the fields it does not use.
- Frontmatter field order is `name, description, tools, skills, model, effort, color`; omit `model` and `effort` by default so the caller or runtime can choose. Any explicit override, including `model: inherit`, requires a non-empty `## Model Selection` section documenting evidence, effort compatibility, runtime behavior, user-override impact, and a revisit condition. Declare `tools` and `skills` (when present) as YAML inline arrays (`tools: [Bash, Glob, Grep, Read, TaskCreate, TaskList]`, `skills: [reviewing-code]`) for Antigravity compatibility alongside Claude Code. Reviewer agents declare those read-only review tools; the declaration is not a filesystem sandbox (`Bash` can mutate files, and some runtime contexts omit task tools). Follow the reporting fallback when those tools are unavailable. See [docs/agent-model-selection.md](docs/agent-model-selection.md).
- Shared fleet invariants (enforced by `check_agent_contracts()` in `scripts/validate.py`): YAML inline arrays for `tools:` and `skills:` when present, an explicit read-only constraint, an `Access boundaries` constraint covering access denials without retrying through another tool, layered scope resolution covering both branch diffs (`...HEAD`) and local untracked files (`ls-files --others`), and a `**Disposition mapping:**` statement mapping the reviewer's levels to the canonical bands (`Blocking`, `Actionable`, `Advisory`).
- Description formula: what it checks + "Use PROACTIVELY after/when …" + what it does not cover, with the scope boundary in the first sentence so overlapping agents don't both auto-spawn.
- Bodies are runtime-neutral, use Markdown `##` headers only (no XML section tags), and follow standard sections: Scope with a concern-defer table, Constraints, Process with the layered scope-resolution steps, Classifications or Severity, Output Format, Reporting, Final Report. Reporting instructions prefer task tools (`TaskCreate`/`TaskList`) when the runtime exposes them and fall back to a prioritized follow-up list otherwise.
- Each reviewer agent owns exactly one concern. Current concern map: structure (`code-reviewer`), correctness (`correctness-reviewer`), codified rules (`code-standards-auditor`), types (`type-driven-design-auditor`), simplification (`code-simplifier` universally, `information-entropy-reducer` for Swift judgment), async-test determinism (`async-testing-auditor`), prose (`technical-writing-auditor`). A new agent claims an empty concern or explicitly splits one.
- Reviewer registration and delegation depend on the host. Follow the user's and runtime's delegation rules, including standing authorization. When a named role is unavailable, pass its shared instructions to an available native agent or review directly with the relevant skills. A discovery description does not itself authorize delegation.

## Review Workflow

When the user asks to review a PR, branch, or diff:

1. Compare the current branch against the relevant base branch, usually `main`.
2. Use the `reviewing-code` skill for the review frame.
3. For Swift changes, consult the focused Apple Platform skills that match the code touched: `using-swift-concurrency` for concurrency, actors, protocols, logical races, and async tests; `testing-async-swift-code` when async tests are flaky or timing-dependent; then symbol ordering, localization, API design, testing, and type modeling as needed.
4. Present concrete findings first, ordered by severity.
5. Include file paths, symbols, and reproduction or verification notes where possible.
6. Avoid style-only comments unless they hide correctness, maintainability, or platform-convention risk.

When agents are spawned, use the narrowest useful set and one reviewer per concern on each surface. For Swift simplification, choose the general simplifier or the Swift complexity reviewer, or give them disjoint scopes. Wait for their results before finalizing, then consolidate duplicate findings instead of forwarding separate reports wholesale:

- `async-testing-auditor`: deterministic synchronization edges in changed Swift async tests.
- `code-reviewer`: structural design consistency and architecture fit.
- `code-standards-auditor`: codified Swift and Apple Platform standards.
- `type-driven-design-auditor`: opportunities to make invalid states unrepresentable.
- `information-entropy-reducer`: unnecessary complexity and cognitive load.
- `technical-writing-auditor`: README, ADR, Markdown, and Swift doc-comment voice.
- `code-simplifier`: behavior-preserving simplification and reuse opportunities.
- `correctness-reviewer`: concrete correctness, security, concurrency, and compatibility defects.

## Apple Platform Defaults

- Prefer Swift 6 strict-concurrency-safe patterns.
- Prefer structured concurrency over detached or unstructured tasks.
- Treat main-thread UI updates as required.
- Prefer `String(localized:)` and string catalogs for user-facing text.
- Prefer Swift Testing (`@Test`, `@Suite`, `#expect`, `#require`) for new tests unless the project is still XCTest-only.
- Push domain invariants into types when the safety benefit outweighs added complexity.
- Follow existing project architecture before introducing a new pattern.

## Growth Playbooks

- **Adding a skill**: create the directory + `SKILL.md` per the skill shape; decide universal vs platform (if any rule would be wrong on another platform, it belongs in a platform plugin); optionally add a tailored README purpose line under `marketplace.spec.json`; run `python3 scripts/sync_manifests.py` to generate `agents/openai.yaml` and update `README.md`; run `python3 scripts/validate.py`; load-test on supported runtimes.
- **Adding an agent**: confirm the concern slot; same-plugin `skills:` only; satisfy the shared fleet invariants; update the Review Workflow list and optional `marketplace.spec.json` purpose; run `python3 scripts/sync_manifests.py` and `python3 scripts/validate.py`.
- **Adding a platform plugin**: add the plugin entry to `marketplace.spec.json`, add companion skills before agents, run `python3 scripts/sync_manifests.py`, and extend `scripts/validate.py`'s version-token vocabulary if the platform has its own.

## Validation

- Manifest projection check: `python3 scripts/sync_manifests.py --check` verifies that every generated Claude, Codex, and Antigravity manifest, `agents/openai.yaml`, and `README.md` catalog block matches `marketplace.spec.json` and disk. Run `python3 scripts/sync_manifests.py` to regenerate after edits.
- Primary gate: `python3 scripts/validate.py` — the same script CI runs via `.github/workflows/ci.yml`. It checks manifest JSON validity, marketplace↔plugin.json consistency (including Antigravity strict schema and `.agents/plugins.json`), manifest projection sync, skill `name` == directory, version-free identity fields, `agents/openai.yaml` presence with a `$<skill-name>` default prompt, enabled explicit/automatic invocation, SKILL.md relative links and reference-map completeness, agent `skills:` same-plugin resolution, agent fleet contracts, and README table ↔ disk consistency.
- Run `python3 -m unittest discover -s scripts -p 'test_*.py'` before the validator, then inspect context costs with `python3 scripts/skill_catalog.py --base HEAD` (add `--json` for tooling). See [docs/skill-context.md](docs/skill-context.md) for the discovery/activation model and evaluation procedure.
- Validate JSON manifests with `python3 -m json.tool`: `marketplace.spec.json`, `.claude-plugin/marketplace.json`, `.agents/plugins/marketplace.json`, `.agents/plugins.json`, and each plugin's `.claude-plugin/plugin.json`, `.codex-plugin/plugin.json`, and `.antigravity-plugin/plugin.json` under `plugins/{universal,swift,apple-apps,apple-ops}/`.
- Run `claude plugin validate plugins/<plugin>` for the Claude manifests and `agy plugin validate --strict plugins/<plugin>` for the Antigravity manifests across `universal`, `swift`, `apple-apps`, and `apple-ops`; both are local-only, since neither CLI is guaranteed on CI runners.
- Load the marketplace in Codex against the local path to confirm plugin and skill registration. Check reviewer-role availability separately; record when the workflow must use supplied agent instructions or direct review instead.
- Do not commit generated state such as `.claude/` worktrees, `.DS_Store`, or local logs.

### Versioning

Plugin `version` bumps when content changes materially: patch for fixes and consistency work, minor for new skills, agents, or references, major for removals or renames. `marketplace.spec.json`, `.claude-plugin/marketplace.json`, and all three host `plugin.json` files (`.claude-plugin`, `.codex-plugin`, `.antigravity-plugin`) move together; `validate.py` enforces equality. Bump with `python3 scripts/bump.py <plugin> <patch|minor|major>`, which updates `marketplace.spec.json` and runs `sync_manifests` atomically. `validate.py` fails when content under a plugin changes without a version bump, so releases cannot be forgotten.
