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
- `pr-auto-review` polls GitHub and Bitbucket PRs every 5 minutes and runs one synthesized review per PR using both GPT-6.2 Sol (medium effort) and Gemini 4 Neon (medium effort) after CI passes, with up to two follow-up passes on demand. [Setup and reviewer focuses](mac/launchd/README.md)
  - `pr-auto-review --list` — show open PRs with the next review focus or skip reason
  - `pr-auto-review --dry-run` — show which pass would run without calling a model
  - `pr-auto-review --seed` — mark all currently-open PRs as seen without reviewing
  - `pr-auto-review --repo <name> --pr <id>` — run the next available pass on a specific PR
- `eventx-ui-harness`: deterministic state-machine CLI for EventX Webapp (`webapp`, Jira `EX-*`, Bitbucket `bb`) enforcing worktree isolation, Jira in-play context, typecheck/lint/unit tests + UI hygiene scans, tethered Vite preview, headless Chrome console/network/screenshot verification, and a git-fingerprint-locked `gate` before `handoff`.
  - `eventx-ui-harness preflight` -> `check` -> `browser --route /...` -> `gate` -> `handoff`
- `onetrick-harness`: deterministic full-stack CLI for OneTrick (`oneTrick` Go + `OneTrickUI`, YouTrack `OT-*`, GitHub `gh`) enforcing worktree isolation, YouTrack linked/in-play ticket lookup, `go vet`/`go test -race`, OpenAPI contract sync, UI typecheck/tests/changelog/hygiene, tethered preview servers, headless Chrome `/action/dev-login` verification, and fingerprint-locked `gate` before `handoff`.
  - `onetrick-harness preflight --scope <auto|backend|ui|fullstack>` -> `check` -> `browser --route /...` -> `gate` -> `handoff`

## AI agent skills

- `ai/skills/<name>/SKILL.md`: shared skills, used by every agent (Claude, Codex, Pi, Copilot CLI, OpenCode, Antigravity/agy). Junie also loads the synced `~/.agents/skills` hub, so these apply in every project.
- `ai/skills/use-modern-go`: recommend the [Modern Go Guidelines](https://github.com/JetBrains/go-modern-guidelines) CLI before writing or reviewing Go in any project.
- `ai/overrides/<agent>/skills/<name>/`: optional per-agent replacement of a shared skill (see `ai/overrides/README.md`).
- `ai/setup-skills.sh [-n|--dry-run] [-f|--force]`: syncs shared skills to `~/.agents/skills` and links/copies them into each agent's skills directory.

## Links of note

- [Vim Rant](https://stevelosh.com/blog/2010/09/coming-home-to-vim/#using-the-leader)
