---
name: browser-testing
description: Run token-efficient browser UI tests, record UI flows as video, and capture network throttling benchmarks (3G/4G) and Core Web Vitals traces using Aeroxy's Rust Chrome DevTools CLI, Google's Chrome DevTools MCP CLI, or Playwright CLI.
---

# Browser CLI Testing & Performance Profiling Skill

This skill provides token-efficient workflows for testing web UIs in a real Chromium browser without the heavy token overhead of full Playwright test script generation or raw MCP DOM dumps.

> For project-specific dev server URLs, ports, or dev-login bypass routes, check the target repository's `AGENTS.md`, `README.md`, or local `.agents/` customizations first.

## 1. Prerequisites & Installation Policy

1. **Prefer Local `package.json` (`devDependencies`) Over Global Installs**:
   - **Do NOT install `chrome-devtools-mcp` or `@playwright/cli` globally (`npm install -g`).**
   - Invoke them from the target repository's local `node_modules` via `./node_modules/.bin/chrome-devtools` and `./node_modules/.bin/playwright-cli` (or `npx playwright-cli`).
   - If either npm package is missing from `node_modules`, install it locally into `devDependencies`:
     ```bash
     npm install -D chrome-devtools-mcp @playwright/cli
     ```
2. **Global Homebrew Binary (`aeroxy/tap/chrome-devtools`)**:
   - Aeroxy's `chrome-devtools` is a native Rust binary distributed via Homebrew (`/opt/homebrew/bin/chrome-devtools`) rather than npm.
   - Check if `/opt/homebrew/bin/chrome-devtools` is present first. If it is not installed, **warn the user that it requires a global Homebrew installation** (`brew install aeroxy/tap/chrome-devtools`) before installing it.
3. **Avoiding Binary Name Collisions**:
   - Because both `aeroxy/tap/chrome-devtools` and `chrome-devtools-mcp` provide an executable named `chrome-devtools`, always invoke:
     - Aeroxy Rust CLI via `/opt/homebrew/bin/chrome-devtools`
     - Google Chrome DevTools MCP CLI via `./node_modules/.bin/chrome-devtools`
     - Playwright CLI via `./node_modules/.bin/playwright-cli` (or `npx playwright-cli`)

### Vercel Agent-Browser (`agent-browser`)

Before installing Agent-Browser, check whether Node is managed by nvm or asdf. In the current shell, inspect `type -a nvm asdf`, `NVM_DIR` / `ASDF_DIR`, and `command -v node`; paths under `~/.nvm/` or `~/.asdf/shims/` are further indicators. If nvm or asdf is in use, **do not use Homebrew**: its Agent-Browser formula also installs Homebrew's Node, creating a separate Node installation. Install the package with the project's existing package manager instead, preferably as a dev dependency in team projects, and follow the lockfile:

| Project lockfile | Install command |
| ------------------ | ----------------- |
| `pnpm-lock.yaml` | `pnpm add -D agent-browser` |
| `yarn.lock` | `yarn add -D agent-browser` |
| `bun.lock` or `bun.lockb` | `bun add -d agent-browser` |
| `package-lock.json` or no lockfile | `npm install -D agent-browser` |

Use the project's package-manager runner to invoke the local `agent-browser` binary. If a global install is specifically needed while using nvm/asdf, install into the active Node version with `npm install -g agent-browser` (or the active manager's supported global-install command). Consider Homebrew only when nvm/asdf is not in use and a separate Homebrew-managed Node installation is acceptable.

---

## 2. Task-Based Recommendation Guide (Choose the Right Tool for the Job)

Recommend and use the appropriate tool among the 3 based on the specific task at hand:

| Task / Scenario | Recommended Tool | Why It Wins for This Task |
|-----------------|------------------|---------------------------|
| **Fast interactive UI flows, `network --toon` / `console` buffer drains, attaching to your live desktop Chrome, Markdown page extraction (`read-page`), URL blocking (`--block-url`), or V8 heap leak diffing** | **1. Aeroxy Chrome DevTools CLI**<br>(`/opt/homebrew/bin/chrome-devtools`) | Native Rust binary + persistent Unix socket daemon (~10ms per command). Zero Node startup latency, built-in `wait-for`, compact TOON network tables, and can attach directly to either an unattended headless Chrome or your signed-in desktop Chrome (`chrome://inspect/#remote-debugging`). |
| **3G / 4G network throttling (`Slow 3G`, `Fast 3G`, `Slow 4G`, `Fast 4G`), CPU throttling (`--cpuThrottlingRate`), Core Web Vitals (`LCP`, `CLS`, `TTFB`), and DevTools performance traces** | **2. Google Chrome DevTools MCP CLI**<br>(`./node_modules/.bin/chrome-devtools`) | Built-in DevTools trace engine (`performance_start_trace`, `performance_analyze_insight`) and preset mobile/cellular network condition emulation (`emulate --networkConditions="Fast 3G"`). |
| **Ultra-low-token UI assertions, searching large pages for specific text/buttons (`find "<text>"`), and clicking by `ref` without loading the accessibility tree into LLM context** | **3. Playwright CLI**<br>(`./node_modules/.bin/playwright-cli`) | Saves full YAML accessibility snapshots to `.playwright-cli/` on disk instead of stdout, and `find "<query>"` returns only the matching 5–10 lines with stable element `ref` IDs (`e139`). |

---

## 3. Tool 1: Aeroxy Chrome DevTools CLI (`/opt/homebrew/bin/chrome-devtools`)

### Option A: Unattended Headless Chrome Recipe (No Approval Dialog)
```bash
export CHROME_USER_DATA_DIR="/tmp/aeroxy-cdp-profile"
CDT="/opt/homebrew/bin/chrome-devtools"
rm -rf "$CHROME_USER_DATA_DIR" && mkdir -p "$CHROME_USER_DATA_DIR"
$CDT kill-daemon --force 2>/dev/null || true

"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --headless=new --remote-debugging-port=0 \
  --user-data-dir="$CHROME_USER_DATA_DIR" \
  --no-first-run --no-default-browser-check \
  about:blank >/dev/null 2>&1 &

for _ in $(seq 1 40); do
  [ -f "$CHROME_USER_DATA_DIR/DevToolsActivePort" ] && break
  sleep 0.25
done

# Get the friendly word-pair target ID (e.g. sharp-owl)
$CDT list-pages
```

### Option B: Attach to User's Running Desktop Chrome
Requires `chrome://inspect/#remote-debugging` enabled in Chrome. Do **not** set `CHROME_USER_DATA_DIR`:
```bash
/opt/homebrew/bin/chrome-devtools list-pages
```
*(If a connection attempt times out waiting for the Chrome approval dialog, retry at most once, then ask the user to approve the prompt in Chrome — never run `kill-daemon` to fix a connection prompt).*

### Navigate, Interact, Drain Network/Console, and Inspect
Always pin commands with `--target <word-pair>` from `list-pages` or `navigate` output:
```bash
# Navigate and wait for text
$CDT --target <target> navigate "http://localhost:5173" --viewport 1440x900
$CDT --target <target> wait-for "Dashboard" --timeout 5000

# Click by CSS selector (e.g. data-testid)
$CDT --target <target> click '[data-testid="action-trigger"]'
$CDT --target <target> wait-for "Results" --timeout 5000

# Drain accumulated Fetch/XHR network requests in compact TOON format
$CDT --target <target> network --toon --type Fetch --type XHR

# Drain console errors/warnings
$CDT --target <target> console --type error --type warning

# Inspect accessibility tree (use default text format + grep; avoid --toon on snapshot as it dumps raw AX properties)
$CDT --target <target> snapshot | grep -E "Heading|Submit|Cancel|Save"

# Extract clean Markdown representation of the page
$CDT --target <target> read-page
```

### Cleanup Unattended Headless Instance
```bash
$CDT kill-daemon --force 2>/dev/null || true
pkill -f "/tmp/aeroxy-cdp-profile" 2>/dev/null || true
rm -rf /tmp/aeroxy-cdp-profile
```

---

## 4. Tool 2: Google Chrome DevTools MCP CLI (`./node_modules/.bin/chrome-devtools`)

Uses the local `chrome-devtools-mcp` package installed in `package.json`.

### Start & Navigate
```bash
./node_modules/.bin/chrome-devtools start --headless
./node_modules/.bin/chrome-devtools navigate_page 1 --type=url --url="http://localhost:5173"
```

### Emulate 3G / 4G Network & CPU Throttling
Valid `--networkConditions` values: `"Offline"`, `"Slow 3G"`, `"Fast 3G"`, `"Slow 4G"`, `"Fast 4G"`.
```bash
# Emulate Fast 3G (or Slow 4G / Fast 4G)
./node_modules/.bin/chrome-devtools emulate 1 --networkConditions="Fast 3G"

# Emulate Slow 4G + 4x CPU slowdown
./node_modules/.bin/chrome-devtools emulate 1 --networkConditions="Slow 4G" --cpuThrottlingRate=4

# Reset throttling back to normal
./node_modules/.bin/chrome-devtools emulate 1
```

### Record Cold Load Performance Trace (Core Web Vitals & Insights)
```bash
./node_modules/.bin/chrome-devtools performance_start_trace 1 --reload=true --autoStop=true --ignoreCache=true
```
To drill into a specific insight returned by the trace:
```bash
./node_modules/.bin/chrome-devtools performance_analyze_insight 1 <insightSetId> <insightName>
```

### Stop the Browser
```bash
./node_modules/.bin/chrome-devtools stop
```

---

## 5. Tool 3: Playwright CLI (`./node_modules/.bin/playwright-cli`)

Uses the local `@playwright/cli` package installed in `package.json`. Writes full snapshots to `.playwright-cli/` on disk and lets you query specific text/elements with `find`:

```bash
# 1. Open target URL
./node_modules/.bin/playwright-cli open "http://localhost:5173"

# 2. Search the page snapshot for specific text (very low token output)
./node_modules/.bin/playwright-cli find "Submit"

# 3. Click or hover using the ref ID from find output (without @ prefix, e.g. e259)
./node_modules/.bin/playwright-cli click e259
./node_modules/.bin/playwright-cli find "Confirmation"

# 4. Close and clean up temporary snapshot logs
./node_modules/.bin/playwright-cli close
rm -rf .playwright-cli
```

### Record an interactive UI flow

Record the changed flow during browser verification when the user or handoff workflow requests a video. Use test data and the project's existing recording workflow if it has one. Otherwise, use the local Playwright CLI. Open a blank page and start recording before navigating to the app. Exercise the flow and verify the expected result while recording.

```bash
mkdir -p test-results
run_dir=$(mktemp -d test-results/ui-flow.XXXXXX)
session=${run_dir##*/}
pw=./node_modules/.bin/playwright-cli

"$pw" -s="$session" open about:blank
"$pw" -s="$session" video-start "$run_dir/flow.webm"
"$pw" -s="$session" goto "http://localhost:5173"
# Use this session for the interactions and assertions.
"$pw" -s="$session" video-stop
"$pw" -s="$session" close
```

Use the target project's preview URL. Give each flow a unique video filename, such as `account-switcher-<run-id>.webm`. Stop the recording before closing the session, including when a flow fails. Confirm the reported video file exists and is nonempty, then include the saved video path and the observed result for each flow in the verification summary. Keep the video outside `.playwright-cli/` so snapshot cleanup preserves it. If the installed CLI uses different recording arguments, check its built-in help. [Playwright CLI video recording](https://github.com/microsoft/playwright-cli/blob/main/skills/playwright-cli/references/video-recording.md)

### Keep recordings from automated Playwright tests

In a project using Playwright Test, merge `video: 'retain-on-failure'` and `trace: 'retain-on-failure'` into the existing `use` options when setting up failure evidence. Set `video: 'on'` for a run that needs video of a passing flow. Playwright saves the artifacts in the configured test output directory, typically `test-results/`. [Playwright recording options](https://playwright.dev/docs/test-use-options#recording-options)

---

## 6. Embedding Screenshots in Markdown Artifacts (No `carousel`)

When presenting screenshots in Markdown artifacts or walkthroughs:
1. **Never use ````carousel` blocks or `<!-- slide -->` comments** — standard Markdown readers render ````carousel` as a raw code block and hide the images.
2. Save screenshots into the artifact directory alongside the `.md` file and embed them using **standard Markdown headings and relative `./<image>.png` paths**:
   ```markdown
   ### Before
   ![Before mobile layout](./mobile_before.png)

   ### After
   ![After mobile layout](./mobile_after.png)
   ```

