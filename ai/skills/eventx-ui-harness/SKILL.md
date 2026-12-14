---
name: eventx-ui-harness
description: >
  Deterministic UI engineering and verification harness for EventX Webapp (webapp, Jira EX-*,
  Bitbucket bb). Enforces worktree isolation, Jira ticket + in-play context lookup, typecheck/lint/unit
  tests, tethered Vite preview, headless Chrome console/network/screenshot verification, and a
  fingerprint-locked verification gate before Bitbucket PR handoff. Use whenever implementing,
  testing, or verifying EventX Webapp UI work.
---

# EventX Webapp UI Deterministic Harness

Follow the deterministic CLI state machine at `~/.local/bin/eventx-ui-harness` in exact order. **Do NOT improvise steps, skip stages, or open a PR until `eventx-ui-harness gate` exits `0`.**

## Mandatory Flow

1. **Step 1 — Worktree & Preflight**
   - Ensure you are in an isolated sibling worktree (never `main`/`master`):
     ```bash
     /opt/homebrew/bin/wt switch --create feat/<ex-ticket-slug> --base=^
     ```
   - Run preflight to lock repo/scripts and load the `EX-*` Jira ticket + in-play sprint tickets:
     ```bash
     eventx-ui-harness preflight --json
     ```
   - Review `ticket_context.in_play` so deferred/follow-up work is known before editing.

2. **Step 2 — Implement**
   - Follow [`ui-development`](../ui-development/SKILL.md) (composition patterns, React best practices, `test-best-practices` using `userEvent` + MSW, and Web Design Guidelines), [`react-typescript-review`](../react-typescript-review/SKILL.md) (generated OpenAPI SDK types, `children`/slots, thin Context providers, named exports, `import.meta.env.DEV` guards), and [`no-emoji-ui`](../no-emoji-ui/SKILL.md).
   - Add/update Vitest (and Playwright E2E if applicable) tests.

3. **Step 3 — Deterministic Static & Test Gate**
   ```bash
   eventx-ui-harness check --strict-hygiene --json
   ```
   *(Add `--with-build` or `--with-e2e` for release/routing-sensitive changes.)*
   Fix any failures or hygiene findings and re-run until `"passed": true`.

4. **Step 4 — Tethered Preview & Headless Browser Gate**
   ```bash
   eventx-ui-harness browser --route "/<affected-route>" --wait-for "<Expected Heading/Text>" --json
   ```
   *(Add `--perf` to run a `Fast 3G` DevTools MCP trace; repeat `--route` for multiple views.)*
   - Inspect the generated desktop (`1440x900`) and mobile (`390x844`) screenshots if layout changed.
   - Fix any console errors, failed Fetch/XHR requests, or layout bugs, then re-run `check` and `browser`.

5. **Step 5 — Fingerprint-Locked Gate & PR Handoff**
   - Verify no edits invalidated earlier passes (`preflight`, `checks`, and `browser` must all match the current git tree hash):
     ```bash
     eventx-ui-harness gate --json
     ```
   - Generate the PR evidence & follow-up ticket block:
     ```bash
     eventx-ui-harness handoff
     ```
   - Use `make-pr` (`bb pr create`) to open the Bitbucket PR, including the handoff verification evidence, `## Follow-Up Work & Known Gaps` linked to any follow-up `EX-*` tickets, and `Closes [<TICKET-ID>](<TICKET-URL>)`.
