# Nightly Local-Model Audit (`launchd` + LM Studio)

Runs three latency-tolerant background jobs nightly at **2:00 AM** using your local LM Studio server (`http://localhost:1234/v1`, default model `qwen/qwen4-35b-a3b`), saving morning markdown reports to `~/.local/state/nightly-audit/reports/YYYY-MM-DD/`.

## Jobs

| Job | Scope | Output |
| --- | --- | --- |
| `digest` | `pr-auto-review` logs & state (last 24h, falls back to 7d if quiet) | `review-log-digest.md` |
| `docs-drift` | Recent git history vs. `AGENTS.md`, `CLAUDE.md`, `README.md`, `docs/*.md` | `<repo>-docs-drift.md` |
| `dead-code` | Deterministic scan (large files, single-file symbols, TODOs, debug prints) triaged by LLM | `<repo>-dead-code.md` |

Every run writes a combined `SUMMARY.md` (with model-tier routing labels — `[Local LLM]`, `[Luna/Helium]`, `[Neon/Sol]`, `[Carbon/Opus]` — and a rolled-up **Local LLM Automation Candidates** list for follow-up Draft PR jobs) and updates `~/.local/state/nightly-audit/latest.json` (read by the SwiftBar menu bar widget).

The digest groups review warnings across its full lookback window and shows the count and first and last local timestamps for each category. The summary and individual reports show generation time, prompt character count, and retries for each completed job. When LM Studio returns prompt token usage, the reports show the final attempt's count.

After publishing the new summary, the audit removes expired daily report directories. The default retention window includes the run date and the previous 13 calendar days. Set `report_retention_days` to a positive integer to adjust it. This setting applies to daily reports only.

## Default Repos

- **EventX:** `backend`, `webapp`
- **OneTrick:** `oneTrick`, `oneTrickUI`
- **Configs:** `Configs`

Set `"all_repos": true` (or specify `"repos": [...]`) in `~/.config/nightly-audit/config.json` to cover all 13 repos discovered across `~/Documents/projects` and `~/WebStormProjects`.

## Usage

```bash
# Preview plan and verify LM Studio connectivity
nightly-audit --dry-run

# List selected repositories
nightly-audit --list-repos

# Run just the PR review & log digest right now
nightly-audit --jobs digest

# Run docs drift + dead-code triage for one repo
nightly-audit --jobs docs-drift,dead-code --repo oneTrickUI

# Run with a different LM Studio model
nightly-audit --model qwen/qwen3.8-27b

# Optional: open Draft PRs on GitHub with the repo reports
nightly-audit --jobs docs-drift,dead-code --repo oneTrickUI --open-draft-prs
```

Because `pr-auto-review` skips draft PRs by default, automated Draft PRs opened with `--open-draft-prs` will not trigger cloud PR reviews.

## Optional Overrides (`~/.config/nightly-audit/config.json`)

```json
{
  "base_url": "http://localhost:1234/v1",
  "model": "qwen/qwen4-35b-a3b",
  "temperature": 0.1,
  "max_tokens": 8192,
  "reasoning_effort": "high",
  "enable_thinking": true,
  "timeout_seconds": 600,
  "repos": ["backend", "webapp", "oneTrick", "oneTrickUI", "Configs"],
  "all_repos": false,
  "jobs": ["digest", "docs-drift", "dead-code"],
  "digest_days": 1,
  "docs_drift_days": 14,
  "report_retention_days": 14,
  "large_file_lines": 350,
  "open_draft_prs": false
}
```

Set LM Studio's context length for the loaded model to `100k`+ (e.g. `102400`) when running with `reasoning_effort: "high"` and `enable_thinking: true`. `nightly-audit` only sends per-request `max_tokens`, `reasoning_effort`, and `chat_template_kwargs.enable_thinking` and never modifies LM Studio's global load settings.
