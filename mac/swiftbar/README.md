# SwiftBar Menu Bar Monitor

Hosts [`pr-auto-review.15s.py`](pr-auto-review.15s.py), which polls the local `pr-auto-review` state/logs (and latest `nightly-audit` summary) every 15 seconds and renders the queue and progress in the macOS menu bar.

Use **Open Factory Desk** for blocked work, harness worktree evidence, and audit history. See the [Factory desk guide](../factory-dashboard/README.md).

The background reviewer itself is managed separately by `launchd` — see [`mac/launchd/README.md`](../launchd/README.md).

## Setup (New Machine)

1. Install SwiftBar (`/Applications/SwiftBar.app`).
2. Link the plugin, set the plugin directory, and register SwiftBar to launch at login (also handled by [`mac/install.sh`](../install.sh)):
   ```bash
   SWIFTBAR_PLUGINS_DIR="$HOME/Library/Application Support/SwiftBar/Plugins"
   mkdir -p "$SWIFTBAR_PLUGINS_DIR"
   ln -sf ~/Documents/projects/Configs/mac/swiftbar/pr-auto-review.15s.py \
     "$SWIFTBAR_PLUGINS_DIR/pr-auto-review.15s.py"
   defaults write com.ameba.SwiftBar PluginDirectory -string "$SWIFTBAR_PLUGINS_DIR"
   osascript -e 'tell application "System Events" to make login item at end with properties {path:"/Applications/SwiftBar.app", hidden:false}'
   ```
3. Launch SwiftBar:
   ```bash
   open -a SwiftBar
   ```

## Maintenance & Troubleshooting

```bash
# Check if SwiftBar is running
pgrep -fl SwiftBar

# Verify SwiftBar is registered as a Login Item
osascript -e 'tell application "System Events" to get the name of every login item'

# Restart SwiftBar (picks up plugin or defaults changes)
killall SwiftBar; open -a SwiftBar

# Run the plugin directly to inspect output or errors
"$HOME/Library/Application Support/SwiftBar/Plugins/pr-auto-review.15s.py"

# Remove duplicate Login Item if accidentally added twice
osascript -e 'tell application "System Events" to delete login item "SwiftBar"'
```

### Data files read by the plugin

- `~/.local/state/pr-auto-review/state.json`
- `~/.local/state/pr-auto-review/run.lock`
- `~/.local/state/pr-auto-review/launchd.log`
- `~/.local/state/pr-auto-review/queue-cache.json`
- `~/.local/state/nightly-audit/latest.json`
- `~/.local/state/factory-triage/latest.json`
- `~/.local/state/factory-triage/run.lock`
- `~/.local/state/factory-triage/launchd.log`
