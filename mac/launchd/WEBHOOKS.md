# PR Webhooks Setup (`pr-webhook` + Cloudflare Tunnel)

Replaces the 5-minute `launchd` polling delay with instant, HMAC-verified triggers for `pr-auto-review` and `pr-auto-fix` using a free Cloudflare Tunnel (`cloudflared`). The 5-minute `pr-auto-review` poll stays enabled as a safety net for events missed while the Mac is asleep.

## Architecture

- **Public endpoint:** [https://hooks.gruntt.work](https://hooks.gruntt.work) (Cloudflare Tunnel `pr-webhook` → `http://127.0.0.1:8787`)
- **Listener:** [`mac/bin/pr-webhook`](../bin/pr-webhook) (symlinked at `~/.local/bin/pr-webhook`)
  - `GET /health` → `{"ok": true}`
  - `POST /github` → verifies `X-Hub-Signature-256`, dispatches `pr-auto-review` (`pull_request`, `check_suite` success) or `pr-auto-fix` (`pull_request_review_comment`), ignoring drafts and `<!-- pr-auto-fix -->` markers
  - `POST /bitbucket` → verifies `X-Hub-Signature`, dispatches `pr-auto-review` (`pullrequest:created`, `pullrequest:updated`) or `pr-auto-fix` (`pullrequest:comment_created` with loop guard)
- **LaunchAgents (`RunAtLoad` + `KeepAlive`):**
  - [`com.shannortrotty.pr-webhook.plist`](com.shannortrotty.pr-webhook.plist)
  - [`com.shannortrotty.cloudflared-pr-webhook.plist`](com.shannortrotty.cloudflared-pr-webhook.plist)

## Secrets (`~/.config/mmr/credentials.toml`, `chmod 600`)

```toml
[webhook]
github_secret = "<random-hex>"
bitbucket_secret = "<random-hex>"
```

## Setup (New Machine)

1. Link the listener and copy both `launchd` plists (regular files, not symlinks into `~/Documents`):
   ```bash
   ln -sf ~/Documents/projects/Configs/mac/bin/pr-webhook ~/.local/bin/pr-webhook
   mkdir -p ~/.local/state/pr-webhook ~/Library/LaunchAgents
   cp ~/Documents/projects/Configs/mac/launchd/com.shannortrotty.pr-webhook.plist ~/Library/LaunchAgents/
   cp ~/Documents/projects/Configs/mac/launchd/com.shannortrotty.cloudflared-pr-webhook.plist ~/Library/LaunchAgents/
   ```
2. Authenticate `cloudflared` (select `gruntt.work` in the browser), create the tunnel, and route DNS:
   ```bash
   cloudflared tunnel login
   cloudflared tunnel create pr-webhook
   cloudflared tunnel route dns pr-webhook hooks.gruntt.work
   ```
3. Write `~/.cloudflared/config.yml`:
   ```yaml
   tunnel: <TUNNEL_ID>
   credentials-file: /Users/shannortrotty/.cloudflared/<TUNNEL_ID>.json

   ingress:
     - hostname: hooks.gruntt.work
       service: http://127.0.0.1:8787
     - service: http_status:404
   ```
4. Load both agents:
   ```bash
   launchctl bootstrap "gui/$(id -u)" ~/Library/LaunchAgents/com.shannortrotty.pr-webhook.plist
   launchctl bootstrap "gui/$(id -u)" ~/Library/LaunchAgents/com.shannortrotty.cloudflared-pr-webhook.plist
   ```

## Provider Webhook Settings

### GitHub Apps (`https://hooks.gruntt.work/github`)
- **Content type:** `application/json`
- **Secret:** `webhook.github_secret` from `~/.config/mmr/credentials.toml`
- **Events:** `Pull requests`, `Pull request review comments`, `Check suites`
- Configure on both Apps (covers all installed repos automatically):
  - [1-trick-ticket-bot settings](https://github.com/settings/apps/1-trick-ticket-bot)
  - [1-trick-review-bot settings](https://github.com/settings/apps/1-trick-review-bot)

### Bitbucket Repos (`https://hooks.gruntt.work/bitbucket`)
- **Secret:** `webhook.bitbucket_secret` from `~/.config/mmr/credentials.toml`
- **Events:** `Pull request: Created`, `Updated`, `Comment created`
- Repos:
  - [yeroinc/backend webhooks](https://bitbucket.org/yeroinc/backend/admin/webhooks)
  - [yeroinc/webapp webhooks](https://bitbucket.org/yeroinc/webapp/admin/webhooks)

## Post-Review Hook Flags (`~/.config/pr-auto-review/config.json`)

- `"auto_fix_after_review": true` — runs `pr-auto-fix --repo {repo} --pr {pr}` automatically after posting inline comments (skipped when handed off).
- `"post_review_hooks": [...]` — optional custom shell commands with `{repo}`, `{pr}`, `{platform}`, `{verdict}`, `{inline_count}` placeholders and `PR_REVIEW_*` environment variables.

## Verification & Logs

```bash
curl -sS https://hooks.gruntt.work/health
tail -n 30 ~/.local/state/pr-webhook/launchd.log
tail -n 30 ~/.local/state/pr-webhook/launchd.err.log
tail -n 30 ~/.local/state/pr-webhook/cloudflared.err.log
```
