# Background PR Auto-Review (`launchd`)

Polls main GitHub (`gh`) and Bitbucket (`bb`) clones directly under `~/Documents/projects` and `~/WebStormProjects` every 5 minutes. When CI passes, it runs both Codex (`GPT-6.2 Sol` at medium effort) and Agy (`Gemini 4 Neon` at medium effort) in parallel in an isolated detached worktree, synthesizes and deduplicates their findings into one combined review, and posts inline and summary comments.

## Review Passes

| Pass | Focus |
| --- | --- |
| 1 | Correctness and safety, including ticket acceptance criteria, authorization, data integrity, and backward compatibility |
| 2 | Architecture and performance, using the relevant Go, React/TypeScript, and hexagonal architecture skills |
| 3 | Fix verification and test coverage, including rechecking prior blockers and inspecting changes since the last reviewed commit |

Every pass checks for clear blockers. Scheduled runs skip draft PRs (only reviewing PRs marked ready for review; override with `"skip_drafts": false`), skip PRs whose head commit has not changed since the last review, and skip PRs whose CI checks/pipelines are still running or failing (repos with no checks or only skipped checks are allowed; targeted `--repo <name> --pr <id>` runs bypass these gates). When new commits are pushed, scheduled runs automatically advance to the next pass (up to `max_reviews_per_pr`, default `3`). For Bitbucket repos using CircleCI or other external commit statuses, configure `bitbucket_email` + `bitbucket_api_token` (or `bitbucket_token` / `~/.config/mmr/credentials.toml`); without Bitbucket REST credentials, `pr-auto-review` falls back to `bb pipeline list` and logs a warning unless `require_bitbucket_ci_auth` is `true`. Use `--repo <name> --pr <id>` to trigger the next pass on demand. Follow-up reviews focus on changes since the previous reviewed commit and recheck open blockers. On the same commit, or if the previous commit is unavailable, they review the full diff through the new focus.

Each completed pass uses one of the PR's three slots, including when there are no findings or when publishing fails. Existing counts carry forward and failed model runs can retry the same pass. Set `max_reviews_per_pr` to `1` or `2` to use fewer passes.

Findings use three tiers:
- **Blocking:** Always posted and blocks approval (`Request changes`).
- **Suggestion:** Posted as non-blocking feedback; approves with comments (`Approve with comments`) unless there are **10 or more** suggestions, which blocks approval.
- **Nit:** Omitted by default (pass `--include-nits` or set `"include_nits": true` to include) and never blocks approval.

Clean passes approve the pull request and post an `Approved. LGTM` comment. GitHub does not allow approving your own pull request, so those reviews still leave the comment. On the final automated pass (default pass 3 of 3), if blocking issues (or 10+ suggestions) remain, the reviewer leaves detailed final feedback with a `Handing Off to Human Reviewer` section and stops reviewing that PR.

An explicit request for a human decision or verification triggers a shared hold, even if the finding is a suggestion. Either bot can raise the hold. The bot requests changes, sends a macOS notification, and records the handoff for SwiftBar and Factory Desk. The hold blocks scheduled and targeted runs across new commits. When auto-fix identifies a human question, it discards the attempt before pushing or resolving threads.

After answering, record the decision and release the hold from your terminal:

```sh
pr-auto-review --resume-human-review 'github:oneTrickUI#169' --decision 'Keep the existing behavior for now.'
```

Use the actual PR key and your answer. The resume command records your answer locally for the next bot run. The PR's existing review and comments remain available for you to inspect or dismiss.

A model quota error ends the batch for that provider. Reviews with that provider pause until the reported reset time, or for 15 minutes if the model provides no reset time.

## On-demand single-model reviews and comparisons

By default both scheduled and `--repo <name> --pr <id>` runs use the synthesized `ensemble` reviewer (`codex` + `agy`). If one provider hits quota or fails, the other still runs and posts its review while the missing provider is retried on the next poll. Use `--reviewer agy` or `--reviewer codex` to run a single model on a specific PR. It shares the same pass budget and posting workflow. [Agy settings](../../ai/pr-auto-review-settings.json)

```bash
pr-auto-review --repo oneTrickUI --pr 79 --reviewer agy
```

Use `--compare-output` to run both reviewers against one pinned PR revision with the same prompt. This mode saves both sets of findings locally and leaves PR comments and review counts untouched. It uses the correctness and safety focus and withholds existing review comments so both reviewers can find issues independently. GitHub comparisons support merged PRs and use the pre-merge base for those revisions.

```bash
pr-auto-review --repo oneTrickUI --pr 79 \
  --head c27b24925f4a380b5707cff050c09c2bf0b21ea0 \
  --compare-output /tmp/onetrickui-79-review.json
```

## Setup Steps (New Machine)

1. Install `codex`, `gh`, `bb`, `git`, and `python3`. Check authentication with `codex login status`, `gh auth status`, and `bb pr list`. Install and sign in to `agy` for targeted Agy reviews and comparisons.
2. Link the CLI utility and copy the `launchd` plist (also handled by [`mac/install.sh`](../install.sh); `loginwindow` cannot read a plist symlinked into `~/Documents` on reboot):
   ```bash
   mkdir -p ~/.local/bin ~/Library/LaunchAgents ~/.local/state/pr-auto-review
   ln -sf ~/Documents/projects/Configs/mac/bin/pr-auto-review ~/.local/bin/pr-auto-review
   rm -f ~/Library/LaunchAgents/com.shannortrotty.pr-auto-review.plist
   cp ~/Documents/projects/Configs/mac/launchd/com.shannortrotty.pr-auto-review.plist ~/Library/LaunchAgents/com.shannortrotty.pr-auto-review.plist
   ```
3. Seed currently-open PRs so old/existing PRs aren't reviewed all at once:
   ```bash
   pr-auto-review --seed
   ```
4. Load and start the `launchd` agent:
   ```bash
   launchctl bootstrap "gui/$(id -u)" ~/Library/LaunchAgents/com.shannortrotty.pr-auto-review.plist
   ```

## Managing the Agent

```bash
# Check status
launchctl list | grep pr-auto-review
launchctl print "gui/$(id -u)/com.shannortrotty.pr-auto-review"

# Inspect open PRs and tracked review state
pr-auto-review --list

# Preview what would be reviewed next without running a model
pr-auto-review --dry-run

# Run the next available pass on one PR
pr-auto-review --repo backend --pr 447

# Reload after editing the plist
rm -f ~/Library/LaunchAgents/com.shannortrotty.pr-auto-review.plist
cp ~/Documents/projects/Configs/mac/launchd/com.shannortrotty.pr-auto-review.plist ~/Library/LaunchAgents/com.shannortrotty.pr-auto-review.plist
launchctl bootout "gui/$(id -u)/com.shannortrotty.pr-auto-review"
launchctl bootstrap "gui/$(id -u)" ~/Library/LaunchAgents/com.shannortrotty.pr-auto-review.plist

# Stop and unload
launchctl bootout "gui/$(id -u)/com.shannortrotty.pr-auto-review"
```

## Optional Overrides (`~/.config/pr-auto-review/config.json`)

```json
{
  "projects_dir": "/Users/shannortrotty/Documents/projects",
  "additional_projects_dirs": ["~/WebStormProjects"],
  "skip_drafts": true,
  "skip_self": false,
  "rereview_on_new_commit": true,
  "require_ci": true,
  "require_bitbucket_ci_auth": false,
  "max_reviews_per_pr": 3,
  "exclude_repos": [],
  "print_timeout": "25m",
  "ssh_identity_file": "/Users/shannortrotty/.ssh/id_rsa",
  "gh_config_dir": "",
  "gh_token": "",
  "gh_app_id": "",
  "gh_app_private_key_file": "",
  "auto_fix_after_review": false,
  "post_review_hooks": []
}
```

### Post-Review Hooks & Auto-Fix (`pr-auto-fix`)

Set `"auto_fix_after_review": true` in `~/.config/pr-auto-review/config.json` to automatically invoke `pr-auto-fix --repo {repo} --pr {pr}` whenever inline comments are posted (and the PR has not been handed off). `pr-auto-fix` only acts on self-authored PRs, verifies edits with `eventx-ui-harness` / `onetrick-harness`, and leaves complex items unresolved with a human-judgment note.

You can also register custom shell commands in `"post_review_hooks"`. Each hook supports `{repo}`, `{pr}`, `{platform}`, `{verdict}`, and `{inline_count}` placeholders and receives `PR_REVIEW_*` environment variables (`PR_REVIEW_REPO`, `PR_REVIEW_PR`, `PR_REVIEW_PLATFORM`, `PR_REVIEW_VERDICT`, `PR_REVIEW_INLINE_COUNT`, `PR_REVIEW_HANDED_OFF`, `PR_REVIEW_HEAD_SHA`, `PR_REVIEW_AUTHOR`).

### Dedicated GitHub Reviewer (GitHub App or Bot Account)

To post GitHub reviews as `<app-name>[bot]` or a separate bot user without affecting your personal `gh` CLI login (`~/.config/gh`):

**Option 1 — GitHub App (recommended for `<app-name>[bot]` identity):**
1. Create a GitHub App under **Settings → Developer settings → GitHub Apps → New GitHub App** (uncheck **Webhook → Active**) with repository permissions: **Pull requests** (Read and write), **Checks** (Read-only), **Commit statuses** (Read-only), and **Metadata** (Read-only).
2. Generate and save its private key (e.g., `~/.config/pr-auto-review/github-app.pem`, `chmod 600`), install the App on your target account/org(s) and repositories, and note the **App ID**.
3. Set `"gh_app_id"` and `"gh_app_private_key_file"` in `~/.config/pr-auto-review/config.json`. `pr-auto-review` signs short-lived JWTs with `openssl` and mints/caches 1-hour installation tokens per repository owner automatically.

**Option 2 — Dedicated Bot User Account:**
1. Add the bot account as a collaborator (or org team member) on the target repositories with at least **Read**/**Triage** access to review and comment, or **Write** if branch protection requires write-level approvals.
2. Authenticate using either:
   - An isolated `gh` config directory (`GH_CONFIG_DIR=~/.config/gh-reviewer gh auth login`), then set `"gh_config_dir": "~/.config/gh-reviewer"` in `~/.config/pr-auto-review/config.json`, **or**
   - A PAT (`repo` + `read:org` for classic, or Pull Requests R/W + Checks R + Commit statuses R + Metadata R for fine-grained), set as `"gh_token"` in `~/.config/pr-auto-review/config.json` (`chmod 600 ~/.config/pr-auto-review/config.json`).

All `gh_*` overrides are scoped strictly to `gh` subprocesses run by `pr-auto-review` (both `launchd` and manual CLI runs), leaving your interactive `gh` session untouched. When not set in `~/.config/pr-auto-review/config.json`, `pr-auto-review` reads `[github_reviewer]` (falling back to `[github]`) from `~/.config/mmr/credentials.toml` alongside `[bitbucket]` so the author bot (`[github]`) and reviewer bot (`[github_reviewer]`) stay separate.

## Logs & State

- State file: `~/.local/state/pr-auto-review/state.json`
- Lock file: `~/.local/state/pr-auto-review/run.lock`
- Logs: `~/.local/state/pr-auto-review/launchd.log` and `~/.local/state/pr-auto-review/launchd.err.log`
- Menu bar monitor: [SwiftBar setup and maintenance](../swiftbar/README.md)
- Instant webhooks: [Webhook setup (Cloudflare Tunnel + `pr-webhook`)](WEBHOOKS.md)

Each attempted PR has a `Review metrics` log line with the outcome, total elapsed time, model time, prompt length, and provider-reported input, output, thinking, cache-read, and total tokens. Counters the provider does not report appear as `unavailable`.

Codex includes cached input in its input count. Agy reports cache reads separately from its input count. Compare uncached input, cached reads, and output separately when evaluating usage across providers.
