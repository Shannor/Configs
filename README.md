# Configs

A place to store my configs for setting up different applications.

- VIM Config
- Homebrew Apps I use. 
- AI Prompts and Useful Projects
- reMarkable Paper Pro CLI and Agent Skills

Node is managed with asdf. Install global npm CLIs (e.g. `npm i -g cf`) with an asdf node active, then run `asdf reshim nodejs`.

## Local CLI utilities (`mac/bin/`)

Linked into `~/.local/bin/` via `mac/install.sh`:

- `clean-servers`: inspects and stops lingering frontend (`react-router dev`, `vite`, `next`, `esbuild`, `wt step tether`) and Go (`oneTrick`, `go run`, GoLand temp binaries) dev servers across Git and `~/.air/worktrees/temporary/*` worktrees while leaving WebStorm/GoLand language servers and ACP agents untouched.
  - `clean-servers` — interactive table preview (`[a]ll`, `[s]tale/non-main`, row numbers `1,3-5`, or `[q]uit`)
  - `clean-servers --list` — read-only table & Activity Monitor memory summary
  - `clean-servers --all` (or `-y`) — stop all running dev servers immediately
  - `clean-servers --stale -y` — stop all worktree / `~/.air` / orphaned dev servers, keeping `main` checkouts running
  - `clean-servers --older-than 4h -y` — stop dev servers running longer than 4 hours
- `pr-auto-review` polls GitHub and Bitbucket PRs every 5 minutes and runs one synthesized review per PR using both GPT-6.2 Sol (medium effort) and Gemini 4 Neon (medium effort) after CI passes. Scheduled runs automatically re-review on new commits up to `max_reviews_per_pr` (default `3`) and skip draft PRs by default (`skip_drafts: true`; targeted `--repo`/`--pr` runs bypass draft/CI/unchanged-head gates). [Setup and reviewer focuses](mac/launchd/README.md)
  - `pr-auto-review --list` (`--json`) — show open PRs with the next review focus or skip reason (`log()` routes to stderr in `--json` mode)
  - `pr-auto-review --dry-run` — show which pass would run without calling a model
  - `pr-auto-review --seed` — mark all currently-open PRs as seen without reviewing
  - `pr-auto-review --repo <name> --pr <id>` — run the next available pass on a specific PR
  - `pr-auto-review --ci-failures --repo <name> --pr <id>` — show failed CI jobs and their URLs for the PR head. Add `--json` for structured output.
  - `pr-auto-review --include-nits` — include non-blocking nit findings (omitted by default)
- `nightly-audit`: runs nightly at 2:00 AM via `launchd` against LM Studio (`qwen/qwen4-35b-a3b`) to produce a PR review-log digest, docs-drift audits, and dead-code triage reports under `~/.local/state/nightly-audit/reports/YYYY-MM-DD/` (with model-tier tags and optional `--open-draft-prs`). Supports `--reasoning-effort`, `--max-tokens`, `--context-length`, and `--no-thinking`. [Setup and configuration](mac/launchd/NIGHTLY_AUDIT.md)
- `local-task-loop`: standalone checkpoint-and-reset local-model edit loop using fresh `/v1/chat/completions` sessions, exact search/replace JSON edit validation with path-escape blocking, and optional commit-on-pass.
- Menu bar monitor: `mac/swiftbar/pr-auto-review.15s.py` refreshes SwiftBar every 15s (90s remote queue cache) and links to the latest `nightly-audit` summary. [SwiftBar setup and maintenance](mac/swiftbar/README.md)
- `eventx-ui-harness`: deterministic state-machine CLI for EventX Webapp (`webapp`, Jira `EX-*`, Bitbucket `bb`) enforcing worktree isolation, Jira in-play context, typecheck/lint/unit tests + UI hygiene scans, tethered Vite preview, headless Chrome console/network/screenshot verification, and a git-fingerprint-locked `gate` before `handoff`.
  - `eventx-ui-harness preflight` -> `check` -> `browser --route /...` -> `gate` -> `handoff`
- `onetrick-harness`: deterministic full-stack CLI for OneTrick (`oneTrick` Go + `OneTrickUI`, YouTrack `OT-*`, GitHub `gh`) enforcing worktree isolation, YouTrack linked/in-play ticket lookup, `go vet`/`go test -race`, OpenAPI contract sync, UI typecheck/tests/changelog/hygiene, tethered preview servers, headless Chrome `/action/dev-login` verification, and fingerprint-locked `gate` before `handoff`.
  - `onetrick-harness preflight --scope <auto|backend|ui|fullstack>` -> `check` -> `browser --route /...` -> `gate` -> `handoff`

## Running tests (`mac/tests/`)

```bash
python3 -m unittest discover -s mac/tests
```

## AI agent skills

- `ai/skills/<name>/SKILL.md`: shared skills, used by every agent (Claude, Codex, Pi, Copilot CLI, OpenCode, Antigravity/agy). Junie also loads the synced `~/.agents/skills` hub, so these apply in every project.
- `ai/skills/use-modern-go`: recommend the [Modern Go Guidelines](https://github.com/JetBrains/go-modern-guidelines) CLI before writing or reviewing Go in any project.
- `ai/overrides/<agent>/skills/<name>/`: optional per-agent replacement of a shared skill (see `ai/overrides/README.md`).
- `ai/setup-skills.sh [-n|--dry-run] [-f|--force]`: syncs shared skills to `~/.agents/skills` and links/copies them into each agent's skills directory.

## Links of note

- [Vim Rant](https://stevelosh.com/blog/2010/09/coming-home-to-vim/#using-the-leader)
