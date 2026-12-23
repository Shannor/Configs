# The Local-First Software Factory — Field Guide & Gap Analysis

> A practical blueprint covering what a Software Factory actually is, how it compares to agent primitives, how to run it without cloud infrastructure, how it scales from one repo to linked Frontend/Backend/microservices, an audit of your current `Configs` / EventX / OneTrick setup, concrete gaps, and a Q&A worksheet for planning next steps.

*Last updated: 2026-12-20*

---

## Table of Contents

1. [What a Software Factory Actually Is (vs. Primitives)](#1-what-a-software-factory-actually-is)
2. [Cost Structure & "Factory Math"](#2-cost-structure--factory-math)
3. [Cloud-Free / Local-First Factory Architecture](#3-cloud-free--local-first-factory-architecture)
4. [Per-Dev Local Factories in an Enterprise](#4-per-dev-local-factories-in-an-enterprise)
5. [Single Repo vs. Linked Multi-Repo Systems](#5-single-repo-vs-linked-multi-repo-systems)
6. [Factory Scoping & Do You Still Need an IDE?](#6-factory-scoping--do-you-still-need-an-ide)
7. [Audit of Your Current Setup (`Configs`, EventX, OneTrick)](#7-audit-of-your-current-setup)
8. [Gap Analysis: What You Have vs. What's Missing](#8-gap-analysis)
9. [Recommended Incremental Roadmap](#9-recommended-incremental-roadmap)
10. [Q&A & Decision Worksheet (for reMarkable Notes)](#10-qa--decision-worksheet)

---

## 1. What a Software Factory Actually Is

At the implementation level, skepticism is warranted: **a lot of "Software Factory" talk really is just a rebrand of five agent primitives:**

| Primitive | Role |
| --- | --- |
| **Custom Harness** | Sandboxing, tool surface, worktree isolation, context management |
| **Loops** | Retry / verify / refinement cycles, autonomous outer loops |
| **Hooks** | Deterministic gates, linters, pre/post-tool triggers |
| **Skills** | Reusable procedural SOPs and domain conventions |
| **Handoffs** | Passing structured state/artifacts between roles, sessions, or PRs |

Saying a Software Factory is "just" those five is like saying a car factory is "just" conveyor belts, robotic arms, and checklists. Mechanically true—but **it only becomes a Software Factory when you add the layers above them** that let you stop babysitting individual runs:

```mermaid
flowchart TB
  subgraph L2["Factory Layer (Control & Trust)"]
    CP["Control Plane & Intake\n(queue, scheduler, budgets, concurrency)"]
    OR["Verification Oracle\n(holdout specs, emulators, E2E, contracts)"]
    RP["Risk-Tiered Policy\n(path rules, human gates, rollback)"]
    ML["Meta-Loop & Observability\n(traces, flakiness, cost/PR, upgrade factory)"]
  end
  subgraph L1["Agent Primitives (Execution Floor)"]
    H["Custom Harness"]
    L["Loops"]
    K["Hooks"]
    S["Skills"]
    HD["Handoffs"]
  end
  CP --> L1
  L1 --> OR
  OR --> RP
  RP --> ML
  ML -.->|"new hooks, skills, evals"| L1
```

### The Four Differentiating Layers

1. **A verification oracle the agent cannot game**
   - Holdout scenarios / external evals stored outside the agent's write scope (preventing the agent from weakening tests just to turn a gate green).
   - Realistic environments (seeded DBs, local emulators, digital twins of external APIs, headless browser checks).
   - Contract-first specs as the primary source of truth, rather than humans reading every line of diff.

2. **A control plane & intake**
   - Automated triggers from tickets, labels, CI failures, or alerts.
   - Concurrency limits, worktree/sandbox isolation, queueing, idempotency, retries, and clean teardown.
   - Hard budget caps, max iteration limits, and wall-clock timeouts.

3. **Blast-radius policy & explicit human gates**
   - Risk tiers encoded as rules instead of "review everything" or "YOLO auto-merge."
   - Example: docs/UI behind a feature flag might run nearly end-to-end; auth, billing, permissions, and schema migrations pause for mandatory human sign-off.

4. **A meta-loop (improving the factory, not the part)**
   - Traces, failure modes, flakiness rates, and cost per merged PR feed back into updating the harness, hooks, skills, and evals.
   - Engineering shifts from *"I fix this bug"* to *"I fix the reason the factory shipped or got stuck on this class of bug."*

### Rule of Thumb

- **Harness + Loops + Hooks + Skills + Handoffs** = a good **agent workflow**.
- Add **tamper-resistant verification + automated intake/scheduling + risk-tiered autonomy + self-improving feedback loop** = a **Software Factory**.

---

## 2. Cost Structure & "Factory Math"

The extreme "dark factory" image—ephemeral cloud microVMs, full staging clones per task, digital twins of every SaaS vendor—is genuinely expensive. Break the bill into three buckets:

1. **The Maintenance Tax (often the biggest hidden cost)**
   - Building and keeping mocks, emulators, seeded databases, and holdout evals aligned with production costs real engineering hours.
   - Flaky E2E checks are brutal in autonomous loops: a single flake triggers retries, wastes tokens, and creates alert fatigue.

2. **Compute & Infra (cheap or very expensive depending on design)**
   - **Cheap end:** Local git worktrees, Docker/OrbStack containers, vendor emulators, existing CI runners, headless Chrome. Mostly marginal cost on hardware you already own.
   - **Expensive end:** Always-on cloud sandboxes/microVMs per agent, isolated DB/SaaS replicas, heavy parallel E2E grids running on every loop iteration.

3. **AI Token Costs (usually the dominant variable bill)**
   - Loops and parallelism multiply spend fast. One stuck agent retrying 10 times across 5 parallel tasks can burn a day's budget overnight.
   - Hard caps, max-retry limits, and model routing (cheap models for routine steps, stronger models for planning/hard bugs) stop being optional.

### Factory Math

> A factory pays off only when the **volume of repeatable work** exceeds the **cost of building and feeding the machine**.

- **Low volume / rapidly shifting product:** Stick to lightweight primitives—good harnesses, reusable skills, deterministic hooks, and existing CI.
- **High volume / repetitive work** (bug triage, well-spec'd CRUD, migrations, test backfills, code review): Automate one slice on existing infra first, measure where it breaks, and only pay for the next layer when the bottleneck justifies it.

---

## 3. Cloud-Free / Local-First Factory Architecture

You can build **~90% of a real Software Factory on a single laptop** (or a dedicated Mac mini / home box) with **$0 in cloud infra** by mapping each factory layer to Unix, Git, and container primitives:

```mermaid
flowchart LR
  T["Tracker Label\n(agent-ready)"] --> P["Local Poller / CLI\n(launchd/cron, SQLite state,\nmax concurrency = 2–3)"]
  P --> W["Git Worktree\n+ deterministic port\n+ local emulators"]
  W --> A["Agent Loop\n(harness + skills + hooks\n+ iteration/cost caps)"]
  A --> V["Verification Oracle\n(static -> tests -> preview\n+ headless Chrome -> holdout)"]
  V -->|pass| PR["Push Branch +\nDraft PR + Evidence"]
  V -->|fail, retries left| A
  V -->|retries exhausted| H["Escalate to Human\n(preserve worktree + logs)"]
  PR --> C["Tear down server\n& clean worktree"]
```

### Layer-by-Layer Mapping

| Factory Layer | Cloud Version | Local-Only ($0 Infra) Version |
| --- | --- | --- |
| **Isolation** | Ephemeral microVMs / cloud sandboxes | Git worktrees (`wt`), sibling directories, deterministic ports (`hash_port`), local Docker/OrbStack & emulators |
| **Verification Oracle** | Staging clones + cloud E2E grids | Layered static gates -> unit/race tests -> tethered local dev server + headless Chrome -> external holdout specs |
| **Intake & Control Plane** | Temporal / cloud orchestrator | Shell/Python CLI on `launchd`/`cron`, tracker label polling, SQLite/JSONL state, lockfile, concurrency cap |
| **Handoffs & Risk Policy** | Cloud workflow engine | Branch + Draft PR + structured evidence bundle + changed-path risk gate script |
| **Observability** | Hosted trace platform | Local JSONL/SQLite run logs, token/elapsed-time metrics, outcome classification |

### Honest Trade-Offs of Going Cloud-Free

- **Security boundary:** Git worktrees isolate *files*, not the *OS or credentials*. Unattended runs should use scoped/read-only tokens, separate local test credentials, or container isolation.
- **Uptime & hardware ceiling:** Your laptop has to be awake, and RAM/CPU limits how many dev servers + browsers can run concurrently (typically 2–3 max).
- **Environment drift:** Local emulators are close to prod, not identical. Keep existing CI on the PR as the final authoritative gate.

**Biggest upside:** Zero infra bill, instant filesystem speed, and trivial debugging—you can literally `cd` into a failed worktree and inspect it.

---

## 4. Per-Dev Local Factories in an Enterprise

When cloud infra isn't viable yet, **per-dev local factories** work well—with one critical rule:

> **One shared factory definition, run locally by each dev.** Never 50 devs inventing 50 snowflake pipelines.

### Benefits

- **Easier InfoSec / procurement path:** Code, secrets, and local context remain inside already-approved laptops and VPN boundaries.
- **Distributed compute you already pay for:** Idle CPU/RAM across existing machines handles 1–2 parallel low-risk tasks per dev while they focus on design, reviews, and harder problems.
- **Standardized engineering bar:** Shared hooks, skills, and verification gates enforce the same architecture, test, and hygiene rules across junior and senior engineers.
- **Real metrics before funding cloud:** Measure pass rates, failure modes, and PR cycle time locally to build a business case for shared cloud runners later.

### Risks to Control

- **Environment drift ("works on my laptop"):** OS differences, stale node/go versions, or stopped Docker services cause false failures. Use `preflight` checks and keep CI as the final merge gate.
- **Snowflake sprawl:** Lock down the core harness/policy version and keep per-dev overrides minimal.

---

## 5. Single Repo vs. Linked Multi-Repo Systems

This is where local-first factories change shape noticeably. **Single-repo** setups are simple; **linked multi-repo** systems (Frontend + Backend, or microservices) introduce contract, sequencing, and coordination problems.

### Pattern A: Single Repo (Monorepo or Standalone Service)

```text
my-app/
├── .factory/               # repo-specific harness config, gates, risk policy
├── .config/wt.toml         # worktree bootstrap & deterministic port
├── AGENTS.md               # repo architecture & rules
└── ...app code...
```

- **Why keep it inside the repo:** When build commands, test scripts, or architecture rules change, the factory updates **in the same PR**—zero version drift.
- **Isolation:** One worktree, one branch, one PR, one atomic fingerprint.
- **Verification:** Everything boots and tests inside that single worktree.

### Pattern B: Linked Multi-Repo (Frontend + Backend, or Microservices)

You have two distinct problems to solve:

1. **Where does the factory definition live?** Use the **Hybrid Repo Pattern**:
   - **Shared Factory / DX Repo (e.g., `Configs` or `platform-factory`):** Holds the runner CLI, orchestration logic, shared skills, global hooks, risk policies, and metrics schema—versioned like an internal tool.
   - **Thin Config in Each App Repo:** Holds only repo-specific boot commands, verification commands, domain skills, and `wt.toml`.
   - *(Optional separate repo strictly for **holdout evals / acceptance specs** if you want grading tests outside the agent's write permissions.)*

2. **How do linked repos change together safely?**

```mermaid
flowchart TB
  subgraph S["Paired Ticket: OT-123 / EX-456"]
    B["1. Backend Worktree\n(oneTrick.feat-ot-123 / backend.feat-ex-456)\nChange API + OpenAPI spec"]
    G["Contract Gate\n(openapi.yaml diff / breaking check)"]
    F["2. Frontend Worktree\n(oneTrickUI.feat-ot-123)\nRegenerate client + UI change"]
    E["3. Combined Verification\n(Boot BE on port A + FE on port B\n+ combined tree fingerprint + Chrome E2E)"]
    P["4. Paired Draft PRs\n(BE PR #1 -> cross-linked -> FE PR #2\nMerge order documented)"]
  end
  B --> G --> F --> E --> P
```

#### Five Rules for Linked Multi-Repo Factories

1. **Contract-First Handoff (the seam between repos)**
   - Treat OpenAPI (`openapi.yaml`), Protobuf, GraphQL schema, or event schemas as the **single handoff artifact**.
   - Backend runs first, regenerates/validates the spec, and Frontend regenerates its typed client against that exact spec (never hand-roll duplicate DTOs).
   - Add a **breaking-change check** on the spec so the backend can't silently break an older deployed frontend.

2. **Coordinated Worktrees & Branch Naming**
   - Use the **same ticket/branch slug** across linked repos (e.g., `feat-ot-123` in both `oneTrick` and `oneTrickUI`), managed as sibling directories.
   - Allocate **non-colliding port pairs** per branch (e.g., backend port `8080 + offset`, frontend port `5173 + offset`, emulator shared or namespaced).

3. **Combined Fingerprinting (you already built this!)**
   - In a paired run, verification state must invalidate if *either* repo changes. Your `harness_core.py` already has `combined_fingerprint(repos: dict[str, Path])` for exactly this.

4. **Safe Deployment Ordering (Expand & Contract)**
   - Separate PRs rarely deploy at the exact same millisecond. Enforce **backward compatibility**:
     - Step 1: Ship additive backend change (feature-flagged or supporting old + new shapes).
     - Step 2: Ship frontend PR consuming the new field/endpoint.
     - Step 3: Clean up deprecated field in a follow-up ticket.

5. **Microservices Scaling Rule (don't boot the whole mesh locally)**
   - For **2 repos** (FE + BE): booting both locally in sibling worktrees works great.
   - For **5–20 microservices**: booting every service on a laptop will melt RAM and create flakiness. Instead:
     - Boot only the **1 service under change** locally.
     - Run **contract tests / mocks / WireMock / recorded fixtures** (or point at a shared read-only dev environment) for upstream/downstream dependencies.
     - Keep full multi-service smoke tests in CI/staging after PR merge.

---

## 6. Factory Scoping & Do You Still Need an IDE?

### A. Per-Repo Factories vs. Stack Factories ("Frontend Factory", "Backend Factory")

Neither extreme alone is ideal: a completely bespoke factory per repo drifts and duplicates work, while one rigid global factory can't handle project quirks. The cleanest model has **three layers**:

```mermaid
flowchart TB
  C["Layer 1: Shared Core Engine (1 total)\nWorktrees • Fingerprinting • Budget/retry caps • Risk policy • Metrics • Safety hooks\n(e.g., harness_core.py + pr-auto-review)"]
  subgraph S["Layer 2: Stack Archetypes / Templates (small reusable set)"]
    FE["Frontend Factory\ntypecheck • lint • tests • build\ntethered preview • headless Chrome\nUI hygiene rules"]
    BE["Go Backend Factory\ngo vet • go test -race\nemulator / DB bootstrap\nOpenAPI bundle & diff • Go rules"]
    FS["Linked Full-Stack\nBE -> Contract Gate -> FE\ncombined_fingerprint"]
  end
  subgraph R["Layer 3: Thin Repo Configs (1 small file per repo)"]
    R1["EventX webapp\nJira EX-* • bb • CircleCI"]
    R2["OneTrick oneTrickUI\nYouTrack OT-* • gh • hash_port"]
    R3["EventX backend\nJira EX-* • bb • MySQL/Docker"]
    R4["OneTrick oneTrick\nYouTrack OT-* • gh • Firestore"]
  end
  C --> FE & BE & FS
  FE --> R1 & R2
  BE --> R3 & R4
```

- **Right now (2 products):** Having `eventx-ui-harness` and `onetrick-harness` share `harness_core.py` is pragmatic and simple.
- **As you add a 3rd or 4th repo:** Extract **stack archetypes** (`frontend`, `go-backend`, `fullstack`) into the shared runner so EventX `webapp` and OneTrick `oneTrickUI` run the *same* Frontend Factory with thin per-repo configs—instead of maintaining two separate UI harnesses that slowly drift apart.

### B. Do You Still Need an IDE?

**Yes.** What changes isn't whether you need an IDE—it's **what you use it for** and how much of your day you spend in it.

| Activity | Where It Lives |
| --- | --- |
| Routine, well-scoped tickets (CRUD, small UI tweaks, test backfills, PR reviews) | Tracker, terminal, draft PR view, preview browser |
| Stuck or escalated factory runs | **IDE** — open the exact failed sibling worktree, set breakpoints, step through state |
| Unfamiliar code, complex refactors, deep architecture design | **IDE** — type navigation, call graphs, visual diffing, inline debugging |
| Turning a repeat failure into a permanent fix | Back to the factory — add a hook, skill, or test rule |

The IDE shifts from your **primary production floor** to your **diagnostic workbench and design studio**.

---

## 7. Audit of Your Current Setup

You are **much further along than you might think**. Across `Configs`, EventX (`webapp`, `backend`), and OneTrick (`oneTrick`, `oneTrickUI`), you already have core Software Factory building blocks working in production locally.

### A. What's in `Configs`

| Component | Path | What It Does | Factory Layer |
| --- | --- | --- | --- |
| **Shared Skills Hub** | `ai/skills/` (22+ skills) + `ai/setup-skills.sh` | Syncs shared SOPs to `~/.agents/skills`, symlinks/copies to Claude, Codex, Pi, Copilot CLI, OpenCode, Antigravity, Junie; supports per-agent overrides in `ai/overrides/` | **Skills + Distribution** |
| **EventX UI Harness** | `mac/bin/eventx-ui-harness` | Deterministic CLI state machine: `preflight` -> `check` -> `preview` -> `browser` -> `gate` -> `handoff` (`webapp`, Jira `EX-*`, Bitbucket `bb`) | **Harness + Verification Gate** |
| **OneTrick Full-Stack Harness** | `mac/bin/onetrick-harness` | Deterministic CLI state machine with `--scope auto\|backend\|ui\|fullstack`, YouTrack `OT-*` lookup, `go vet`/`go test -race`, OpenAPI sync, Chrome `/action/dev-login` verification | **Harness + Multi-Repo Gate** |
| **Shared Harness Core** | `mac/lib/harness_core.py` | Git worktree checks, `git_tree_fingerprint`, `combined_fingerprint`, deterministic port hashing, tethered process management, AeroXy Chrome DevTools gate, static hygiene regex scans | **Core Engine** |
| **Background PR Auto-Review** | `mac/bin/pr-auto-review` + `mac/launchd/com.shannortrotty.pr-auto-review.plist` | Polls GitHub (`gh`) & Bitbucket (`bb`) every 5 minutes via `launchd`; waits for CI; runs Codex (`GPT-6.2 Sol`) + Agy (`Gemini 4 Neon`) in parallel in a detached worktree; 3-pass budget (Correctness, Architecture/Perf, Fix/Test); posts synthesized review; logs token/elapsed metrics | **Control Plane + Scheduled Loop** |
| **Dev Server Reaper** | `mac/bin/clean-servers` | Inspects and stops stale/orphaned frontend & Go dev servers across worktrees while sparing IDE language servers | **Teardown / Hygiene** |
| **Worktrunk Config** | `mac/worktrunk/config.toml`, `wt.toml.example` | Sibling worktree layout (`../<repo>.<branch>`), LLM commit message generation via Haiku, deterministic `hash_port` | **Isolation** |
| **Unit Tests** | `mac/tests/test_harnesses.py`, `test_pr_auto_review.py` | Automated tests covering the harness and auto-review tooling itself | **Factory Self-Testing** |

### B. Example Code You Already Built (and Why It Matters)

**1. Deterministic Gate Fingerprinting (`mac/lib/harness_core.py`):**
```python
def git_tree_fingerprint(repo: Path) -> str: ...
def combined_fingerprint(repos: dict[str, Path]) -> str: ...
def evaluate_stage(state: dict[str, Any], stage: str, current_fingerprint: str) -> tuple[str, dict[str, Any] | None]: ...
```
*Why it's strong:* If an agent edits even one line after running checks or browser verification, the gate invalidates and forces a re-run. This prevents "checked an old diff" drift.

**2. Static Hygiene Scans (`mac/lib/harness_core.py`):**
```python
CONSOLE_LOG_RE = re.compile(r"\bconsole\.log\s*\(")
SERVER_IMPORT_RE = re.compile(r"""from\s+['"]~/\.server/""")
DEV_MOCK_RE = re.compile(r"\b(?:devMockScenario|DevMockBanner)\b")
FIRE_EVENT_RE = re.compile(r"\bfireEvent\.[A-Za-z0-9_]+\s*\(")
```
*Why it's strong:* Zero-token, instant, deterministic policy enforcement—no LLM needed to catch leaks or anti-patterns.

**3. Scheduled Background Polling (`mac/launchd/com.shannortrotty.pr-auto-review.plist`):**
```xml
<key>StartInterval</key>
<integer>300</integer>
<key>RunAtLoad</key>
<true/>
```
*(Note: No user `crontab` is active; `launchd` is your active scheduler—which is idiomatic on macOS.)*

### C. What Was Found in EventX & OneTrick Repos

| Repo | Hooks Found | Worktree Config | Agent Docs & Skills | CI / Automation |
| --- | --- | --- | --- | --- |
| **EventX `webapp`** | No `.husky/`, no `.git/hooks/` | None | `AGENTS.md` + `CLAUDE.md -> AGENTS.md` | `.circleci/config.yml` |
| **EventX `backend`** | No `.husky/`, no `.git/hooks/` | None | `AGENTS.md`, `CLAUDE.md`, `.claude/settings.local.json`, `.claude/skills/{deploy,dream,http-file,logging}` | `.circleci/config.yml` |
| **OneTrick `oneTrick`** | No `.githooks/`, no `.git/hooks/` | None | `AGENTS.md` | `Makefile` (emulator, `test-e2e`, `generate` OpenAPI), 6 GitHub workflows (`ci.yml`, `backend-preview.yml`, `preview-reaper.yml`, etc.) |
| **OneTrick `oneTrickUI`** | No `.husky/`, no `.git/hooks/` | `.config/wt.toml` (`pre-start: npm ci`, `pre-remove: stop-server`, `hash_port`) | `AGENTS.md` | `openapi-ts.config.ts` (`@hey-api/openapi-ts`), 5 GitHub workflows (`ci.yml` with `verify:server-bundle`, Vitest JUnit, `e2e`, preview deploy/cleanup) |
| **Global Claude hooks** (`~/.claude/settings.json`) | `SessionStart`, `UserPromptSubmit` | — | — | Currently only **caveman** plugin hooks—zero engineering/guardrail hooks yet |

**Key observation:** Almost *none* of your repos have **git hooks** (`.githooks/` / `pre-commit` / `pre-push`) or **agent lifecycle hooks** (`PreToolUse` / `PostToolUse` / `Stop`) wired up yet. All your deterministic checks live inside the **harness CLIs** (which require an agent or human to invoke them) and **CI** (which runs after push).

---

## 8. Gap Analysis

Comparing your current setup against a complete local-first Software Factory:

| # | Area | Current State | Gap / Risk | Priority |
| --- | --- | --- | --- | --- |
| **1** | **Deterministic Hooks (PreToolUse / PostToolUse / Pre-Push)** | Only `caveman` hooks in `~/.claude/settings.json`; no `.githooks` or `.husky` in any inspected repo | Agents aren't automatically blocked from editing forbidden files (secrets, holdout tests, generated files), running destructive commands, or committing code that fails `harness gate` | **High** |
| **2** | **Tamper-Resistant Holdout Verification** | Tests live in the same repo/worktree as agent edits | A coding agent in a loop can unintentionally weaken assertions or skip tests to make `check` pass | **High** |
| **3** | **Automated Implementation Intake (Ticket -> Worktree -> Draft PR)** | PR *review* is automated via `launchd`; ticket *implementation* is still manually triggered via `implement-ticket` | No local poller for `agent-ready` Jira/YouTrack labels with queue, concurrency cap, and Draft PR handoff | **Medium** |
| **4** | **Risk-Tiered Autonomy Policy** | All PRs treated similarly in harnesses and `pr-auto-review` | No declarative path-based policy (e.g., `auth/**`, `migrations/**`, `billing/**` -> mandatory human sign-off; `docs/**` -> lighter gate) | **Medium** |
| **5** | **Centralized Metrics & Meta-Loop Dashboard** | `pr-auto-review` logs `Review metrics` text lines (tokens, elapsed time, outcome) to `launchd.log`; harnesses write per-run state JSON | No SQLite/JSONL aggregation showing pass rate, first-try success, top failure reasons, flakiness, or cost per merged PR—hard to know *what* to fix in the factory next | **Medium** |
| **6** | **Hard Guardrails on Agent Loops (Budgets / Timeouts)** | `pr-auto-review` has `max_reviews_per_pr=3`, `print_timeout=25m`, and quota backoff | General implementation runs lack a single uniform max-iteration, wall-clock, and token/cost cap enforced by the runner | **Medium** |
| **7** | **EventX Worktree & Contract Parity** | `oneTrickUI` has `.config/wt.toml` with `pre-remove` server cleanup and `openapi-ts.config.ts`; `webapp` & `backend` have no `.config/wt.toml` | EventX devs/agents don't get automatic port hashing, `npm ci`, server cleanup, or automated contract-drift checks across `backend` <-> `webapp` | **Low–Med** |
| **8** | **Security / Credential Boundary for Unattended Runs** | Harnesses and `pr-auto-review` run directly on host OS (though `pr-auto-review` supports dedicated GitHub App/bot config!) | For unattended *coding* agents (not just reviewers), running directly on the host exposes user SSH keys, dotfiles, and cloud CLIs unless wrapped in scoped tokens or a container | **High (before unattended coding)** |
| **9** | **Multi-Repo Harness Packaging / Team Distribution** | Harnesses live in personal `Configs/mac/bin/` with hardcoded paths (`/opt/homebrew/bin/...`, `~/Documents/projects`) | Fine for solo use, not yet portable for enterprise teammates to install with one command or pin versions | **Low (until team rollout)** |

### Example Hooks You Can Add Right Away (Low Effort, High Leverage)

**1. Agent `PreToolUse` guardrail hook (block editing sensitive or holdout paths):**
```bash
#!/usr/bin/env bash
# ~/.claude/hooks/protect-paths.sh (reads tool input JSON on stdin)
FILE=$(jq -r '.tool_input.file_path // empty')
case "$FILE" in
  *.env*|*credentials*|*holdout-tests/*|*openapi/generated/*)
    echo "Blocked: $FILE is protected by factory policy." >&2
    exit 2
    ;;
esac
```

**2. Agent `PostToolUse` fast feedback hook (auto-format / quick lint on touched file):**
```bash
#!/usr/bin/env bash
# Run only on the edited file so it stays < 1s
FILE=$(jq -r '.tool_input.file_path // empty')
[[ "$FILE" == *.go ]] && gofmt -w "$FILE"
[[ "$FILE" == *.ts || "$FILE" == *.tsx ]] && npx prettier --write "$FILE" 2>/dev/null || true
```

**3. Git `pre-push` gate hook (tie directly into your existing harness!):**
```bash
#!/usr/bin/env bash
# .githooks/pre-push (enable via git config core.hooksPath .githooks)
if command -v eventx-ui-harness >/dev/null 2>&1; then
  eventx-ui-harness gate || exit 1
fi
```

---

## 9. Recommended Incremental Roadmap

Don't build all nine gaps at once. Sequence them so every step pays for itself immediately:

1. **Phase 1 — Wire Deterministic Hooks (1–2 hours)**
   - Add a `PreToolUse` path-protection hook (block `.env*`, secrets, generated API files, and future holdout tests).
   - Add a `pre-push` git hook calling your existing `eventx-ui-harness gate` / `onetrick-harness gate` so verification can't be skipped by accident.
   - Add `.config/wt.toml` (with `hash_port` + `pre-remove` server cleanup) to `webapp` and `backend` to match `oneTrickUI`.

2. **Phase 2 — Structured Metrics & Risk Policy (half day)**
   - Append every `pr-auto-review` and `*-harness` run to a single `~/.local/state/factory/runs.jsonl` (or SQLite DB): `{timestamp, repo, pr/ticket, stage, outcome, duration_s, tokens, failure_class}`.
   - Add a simple `risk-policy.yaml` listing path globs that force human sign-off (`auth/**`, `migrations/**`, `billing/**`, `.github/workflows/**`).

3. **Phase 3 — Holdout Verification & Contract Gate (1–2 days)**
   - Create a small external holdout test suite for one high-value flow (e.g., OneTrick checkout/loadout or EventX critical route) stored outside the app worktree and executed by the harness verification step.
   - Formalize the OpenAPI breaking-change check in `onetrick-harness check` for linked `oneTrick` + `oneTrickUI` runs.

4. **Phase 4 — Scoped Unattended Coding Loop (only after Phases 1–3 feel rock-solid)**
   - Mirror your `pr-auto-review` `launchd` pattern with a `ticket-worker` polling **one** label (e.g., `factory-ready`) for **low-risk, small tickets only**.
   - Enforce concurrency cap (`1` at first), max runtime, max loop iterations, dedicated bot/GitHub App token, and **Draft PR output only** (no auto-merge).

5. **Phase 5 — Enterprise Packaging (when a second dev wants it)**
   - Extract `mac/lib/harness_core.py` + generic runner into a clean installable repo/package; replace hardcoded paths with config discovery.
   - Keep repo-specific configs thin inside each team's repo.

---

## 10. Q&A & Decision Worksheet

*Use this section on your reMarkable Paper Pro to sketch answers, circle options, and note follow-up topics.*

### Q1. Target Scope — What problem hurts most right now?
Which workflow should the factory optimize *first*? (Circle one or rank 1–3)
- `[ ]` Repetitive small bugfixes / UI tweaks
- `[ ]` Test backfills & E2E coverage
- `[ ]` Linked FE + BE feature slices (contract-first)
- `[ ]` Automated PR review & follow-up fixes (building on `pr-auto-review`)
- `[ ]` Enterprise standardization across devs

Notes:
__________________________________________________________________________
__________________________________________________________________________
__________________________________________________________________________

### Q2. Single Repo vs. Linked Multi-Repo — Where do we pilot?
- `[ ]` OneTrick (`oneTrick` + `oneTrickUI`) — personal testbed, GitHub, already has OpenAPI + `wt.toml`
- `[ ]` EventX (`webapp` + `backend`) — enterprise context, Bitbucket/CircleCI/Jira
- `[ ]` Both (shared core in `Configs`, thin configs in each repo)

Notes:
__________________________________________________________________________
__________________________________________________________________________
__________________________________________________________________________

### Q3. Security & Blast Radius — What is strictly off-limits for agents?
List paths, commands, or ticket types that must *always* require human approval or be blocked by hooks:
__________________________________________________________________________
__________________________________________________________________________
__________________________________________________________________________
__________________________________________________________________________

### Q4. Budget & Concurrency — What are your comfort limits?
- Max parallel local worktrees on your machine: `____`
- Max wall-clock runtime per unattended task: `____ min`
- Max retry/loop iterations before escalating to human: `____`
- Max daily/per-PR AI spend target: `$____`

### Q5. Separate Repo Decision
When (if ever) will you extract the factory out of `Configs` into its own repo?
- `[ ]` Keep in `Configs` for now (solo use)
- `[ ]` Create separate `holdout-evals` repo only
- `[ ]` Extract shared `factory-cli` repo once 2+ devs/teams adopt it

Notes:
__________________________________________________________________________
__________________________________________________________________________
__________________________________________________________________________

### Q6. Stack Archetypes vs. Repo-Specific Harnesses
When will you extract shared `frontend` and `go-backend` templates out of `eventx-ui-harness` and `onetrick-harness`?
- `[ ]` Keep two project-specific CLIs for now (shared `harness_core.py` is enough)
- `[ ]` Extract `frontend` + `go-backend` archetypes when adding a 3rd repo
- `[ ]` Standardize on thin `.factory.toml` / `.factory.yaml` config per repo soon

Notes:
__________________________________________________________________________
__________________________________________________________________________

### Q7. Open Questions & Topics to Expand Later
Use this space for anything you want to dig deeper into in the next revision of this guide:
- ________________________________________________________________________
- ________________________________________________________________________
- ________________________________________________________________________
- ________________________________________________________________________
- ________________________________________________________________________
- ________________________________________________________________________

---

## Regenerating the PDF

To rebuild `Software-Factory-Field-Guide.pdf` after edits:

```bash
python3 /Users/shannortrotty/Documents/projects/Configs/software-factory/build_pdf.py
```
