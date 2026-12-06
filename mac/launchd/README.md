# Background PR Auto-Review (`launchd`)

Polls main GitHub (`gh`) and Bitbucket (`bb`) repositories in `~/Documents/projects` every 5 minutes, checks out new or updated PRs in an isolated detached worktree, runs `agy` with `Gemini 4 Carbon (High)` using [`ai/pr-auto-review-settings.json`](../../ai/pr-auto-review-settings.json), and posts inline + summary `COMMENT` reviews back to the PR. After `max_reviews_per_pr` (default `3`) reviews on a PR, subsequent pushes still run in blocking-only mode—posting only if a `Blocking` bug is found and letting suggestions/nits go.

## Setup Steps (New Machine)

1. Ensure `agy`, `gh`, `bb`, `git`, and `python3` are installed and authenticated (`gh auth status`, `bb pr list`, `agy` signed in).
2. Link the CLI utility and `launchd` plist (also handled by [`mac/install.sh`](../install.sh)):
   ```bash
   mkdir -p ~/.local/bin ~/Library/LaunchAgents ~/.local/state/pr-auto-review
   ln -sf ~/Documents/projects/Configs/mac/bin/pr-auto-review ~/.local/bin/pr-auto-review
   ln -sf ~/Documents/projects/Configs/mac/launchd/com.shannortrotty.pr-auto-review.plist ~/Library/LaunchAgents/com.shannortrotty.pr-auto-review.plist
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

# Preview what would be reviewed next without running agy
pr-auto-review --dry-run

# Force an immediate review on one PR
pr-auto-review --repo backend --pr 447

# Reload after editing the plist
launchctl bootout "gui/$(id -u)/com.shannortrotty.pr-auto-review"
launchctl bootstrap "gui/$(id -u)" ~/Library/LaunchAgents/com.shannortrotty.pr-auto-review.plist

# Stop and unload
launchctl bootout "gui/$(id -u)/com.shannortrotty.pr-auto-review"
```

## Optional Overrides (`~/.config/pr-auto-review/config.json`)

```json
{
  "projects_dir": "/Users/shannortrotty/Documents/projects",
  "skip_drafts": false,
  "skip_self": false,
  "rereview_on_new_commit": true,
  "max_reviews_per_pr": 3,
  "exclude_repos": [],
  "print_timeout": "25m",
  "ssh_identity_file": "/Users/shannortrotty/.ssh/id_rsa"
}
```

## Logs & State

- State file: `~/.local/state/pr-auto-review/state.json`
- Lock file: `~/.local/state/pr-auto-review/run.lock`
- Logs: `~/.local/state/pr-auto-review/launchd.log` and `~/.local/state/pr-auto-review/launchd.err.log`
