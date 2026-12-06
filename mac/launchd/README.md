# Background PR Auto-Review (`launchd`)

Polls main GitHub (`gh`) and Bitbucket (`bb`) clones directly under `~/Documents/projects` and `~/WebStormProjects` every 5 minutes. It checks out new or updated PRs in an isolated detached worktree and runs `agy` with [the review settings](../../ai/pr-auto-review-settings.json) to post findings as inline and summary comments.

## Review Passes

| Pass | Focus |
| --- | --- |
| 1 | Correctness and safety, including ticket acceptance criteria, authorization, data integrity, and backward compatibility |
| 2 | Architecture and performance, using the relevant Go, React/TypeScript, and hexagonal architecture skills |
| 3 | Fix verification and test coverage, including rechecking prior blockers and inspecting changes since the last reviewed commit |

Every pass checks for clear blockers. Each completed pass uses one of the PR's three slots, including when there are no findings to post or when publishing fails. Existing review counts carry forward, and failed model runs can retry the same pass.

Scheduled runs advance on new PR commits. A targeted run can use a remaining slot on the current commit. After the limit is reached, both scheduled and targeted runs skip the PR. Set `max_reviews_per_pr` to `1` or `2` to use fewer passes.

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

# Run the next available pass on one PR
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
  "additional_projects_dirs": ["~/WebStormProjects"],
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
