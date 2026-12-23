---
name: onetrick-harness
description: >
  Deterministic full-stack engineering and verification harness for OneTrick (oneTrick Go +
  Hexagonal + Firestore + OpenAPI and OneTrickUI React Router v7, YouTrack OT-*, GitHub gh).
  Enforces worktree isolation, YouTrack linked/in-play ticket discovery, go vet/race tests,
  OpenAPI contract sync, UI typecheck/tests/changelog/hygiene checks, tethered preview servers,
  headless Chrome verification via /action/dev-login, and a fingerprint-locked gate before PR
  handoff. Use whenever implementing or verifying OneTrick Backend, UI, or Full-Stack tickets.
---

# OneTrick Complete (UI + Backend) Deterministic Harness

Follow the deterministic CLI state machine at `~/.local/bin/onetrick-harness` in exact order. **Do NOT skip stages or open a PR until `onetrick-harness gate` exits `0`.**

## Mandatory Flow

1. **Step 1 — Worktree Isolation & Preflight**
   - Never work directly on `main`. Create sibling worktree(s) for the active repo(s):
     ```bash
     /opt/homebrew/bin/wt switch --create feat/<ot-ticket-slug> --base=^
     ```
   - Run preflight (`--scope backend | ui | fullstack`, or omit for auto-detection; pass `--backend-dir` / `--ui-dir` for cross-repo full-stack work):
     ```bash
     onetrick-harness preflight --scope <scope> --json
     ```
   - Inspect `ticket_context.primary`, `ticket_context.linked`, and `ticket_context.in_play` so follow-up tickets (`OT-*`) are respected before coding.
   - Move the YouTrack ticket `Stage` to `In Progress`:
     ```bash
     /opt/homebrew/bin/youtrack issue field set <TICKET-ID> Stage --value "In Progress"
     ```

2. **Step 2 — Implement**
   - **Backend (`oneTrick`)**: Follow `hexagonal-architecture` (plain value domain structs, consumer-defined `Store`/`Gateway` ports, thin HTTP adapters), `use-modern-go` (Modern Go Guidelines CLI for the module's Go version), and `golang-review` (`[]T` over `[]*T`, `O(n)` maps, return results without mutating caller data). Update `openapi.yaml` and generated Go bindings when API contracts change.
   - **UI (`OneTrickUI`)**: Regenerate `~/api/types.gen.ts` if `openapi.yaml` changed, follow [`ui-development`](../ui-development/SKILL.md) (composition, React best practices, `userEvent` + MSW tests, Web Design Guidelines), [`react-typescript-review`](../react-typescript-review/SKILL.md), and [`no-emoji-ui`](../no-emoji-ui/SKILL.md), and add a user-facing entry to `app/data/changelog.ts`.

3. **Step 3 — Deterministic Backend, Contract Sync & UI Gate**
   ```bash
   onetrick-harness check --scope <scope> --strict-hygiene --strict-changelog --strict-contract --json
   ```
   *(Add `--with-escape` when touching Go hot paths; omit `--strict-changelog` only for non-user-facing internal UI refactors.)*
   Re-run until `"passed": true`.

4. **Step 4 — Tethered Preview & Live `/action/dev-login` Browser Gate (UI / Full-Stack)**
   - Start tethered preview servers (`--start-backend` if running full-stack locally) and verify authenticated + public routes in headless Chrome:
     ```bash
     onetrick-harness browser --scope <scope> --route "/profile/TTXWDT9pzDEA0XiO1iAc/c/2305843009261519028/loadouts" --wait-for "<Expected Text>" --check-logs --json
     ```
   - Print the exact `http://localhost:<port>/action/dev-login?...` URLs directly in your message when asking the user for preview review.
   - Capture screenshots and a short recording for `make-pr` while the verified preview is running, including when a backend change directly affects an existing UI route.

5. **Step 5 — Fingerprint-Locked Gate & PR Handoff**
   - Confirm no post-check edits invalidated any stage:
     ```bash
     onetrick-harness gate --scope <scope> --json
     ```
   - Generate the verification evidence and review the follow-up context:
     ```bash
     onetrick-harness handoff --scope <scope>
     ```
   - Use `make-pr` (`gh pr create`) to open Backend/UI PRs with `Closes [<TICKET-ID>](<TICKET-URL>)`. The handoff output can include parent and sibling links or board listings. Use those for context and write any `## Follow-Up Work & Known Gaps` in plain language so the PR title and body contain only the primary `OT-*` ID. Then transition the primary ticket’s `Stage` to `In Review`.
   - Include handoff results and the relevant screenshots and recording or backend runtime evidence in `## Verification Evidence` using the `make-pr` evidence rules.

## Verify an existing UI route against a local backend

Use the existing OneTrickUI checkout when a backend change affects a route it already calls. Seed any records the route and its parent loaders need in an isolated local Firestore emulator project. A session page needs a profile and character as well as the session, aggregates, and snapshots.

Run the browser check with the UI worktree, backend port, and a visible value from the fixture. This starts a tethered UI with both `API_URL` and `VITE_API_URL` pointed at the running backend. Repeat `--public-route` to check multiple public pages, or use `--route` and `--user-id` when sign-in is required.

```bash
onetrick-harness browser --scope ui --ui-dir /path/to/ui-worktree \
  --backend-port 18087 --public-route /profile/user-owner/c/owner/sessions/ot42-preview \
  --wait-for "Trials Fireteam" --json
```

Use `preview` with the same repository and port flags when you only need to launch the UI. For a harness-managed backend, use `--scope fullstack --backend-dir /path/to/backend-worktree --start-backend` and the desired `--backend-port`. Share the verified browser URL and name the API endpoint that route calls. Verify a new endpoint directly until the production UI calls it.

Browser checks fail on console errors by default. If a known UI error is unrelated to the endpoint smoke test, use repeatable `--allow-console-error "<specific message prefix>"` flags and report the allowances with the result. Expected-text timeouts and network failures still fail the check.

## Reproduce the seeded session from scratch

Run with Docker available and dependencies installed in both worktrees. The harness starts or reuses a localhost Firestore emulator and seeds the synthetic `demo-onetrick-ot42/(default)` project. The seed upserts two profiles, their snapshots, and a four-match session as one batch.

```bash
onetrick-harness preview --scope fullstack \
  --backend-dir /path/to/backend-worktree --ui-dir /path/to/ui-worktree \
  --start-backend --backend-port 18089 --port 16736 \
  --firestore fixture --emulator-port 18091 --json
```

Open the two URLs in `public_urls` for matches and loadouts. Run the `browser` command with the same scope and worktree paths to reuse the preview, passing the routes as `--public-route`. For the new API directly, request `http://localhost:18089/sessions/ot42-preview/detail` from a backend worktree that provides it.

To browse a local production clone instead, use `--firestore clone`. It selects `gruntt-destiny/(default)` on the selected emulator port, defaults to 8081, and checks that the clone contains users. For a new emulator, pass a free port and `--firestore-export /path/to/file.overall_export_metadata` from a populated export. The harness mounts that export read-only and imports it into the new emulator. Supply the backend's usual development credentials for clone mode and use a profile route from the clone.

Use `preview --stop` with the same scope and worktree paths to shut down the servers and any emulator the harness started. An emulator that was already running is left running.
