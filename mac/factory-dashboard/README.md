# Factory desk

Launch **Open Factory Desk** from the SwiftBar menu, or run this from Configs.

```sh
python3 mac/factory-dashboard/dashboard.py --open
```

The browser opens at [127.0.0.1:8765](http://127.0.0.1:8765/). The overview links to EventX, Gruntt, OneTrick, and shared audit history. The overview and project pages update automatically when saved local state changes. Keep the terminal open while using the dashboard and stop the server with Ctrl+C. Use `--port` to choose a different port.

- **Needs attention** shows blocked work and human handoffs from the OneTrick triage snapshot. Ticket links open YouTrack.
- **Factory pipeline** shows the route from Ready through review, with branches for pickup issues, human decisions, and requested changes. Those branches show how work can return to agent work, PR and CI, or review. Select a stage to see the records behind its count. Counts describe the current saved ticket and PR observations.
- The pipeline map uses the vendored Cytoscape.js 3.35.1 browser build under `vendor/`. The dashboard serves it locally alongside its MIT license. Stage links are regular HTML links.
- **Needs your review** puts human handoffs first, followed by PRs that passed automated review on the current head. **Changes requested** has its own pipeline step for PRs waiting on fixes.
- **Human review** shows work paused until you answer. A PR on a human hold appears there even if the bot also submitted a native change request.
- **Changes requested** also shows GitHub requests from the last two days on open PRs after the request clears. Those entries have a separate recent count.
- OneTrick shows recorded auto-starter activity from `factory-pickup`. **Agent working** requires a saved start and the runner lock. Recent pickup outcomes appear until a matching cached PR provides a newer signal. **Harness started** comes from a recorded local preflight, and Ready comes from triage.
- The PR list comes from SwiftBar’s local queue cache. An active review comes from the reviewer’s log and lock.
- **Harness worktrees** lists checkouts with recorded harness runs. Open a worktree to compare saved stage fingerprints with the current checkout and find its screenshot directory. Use **GoLand** for a backend checkout or **WebStorm** for a UI checkout to open it locally.
- **Nightly audits** lists saved reports and opens their Markdown as text.

The dashboard uses the Python standard library and binds to the local loopback interface. The existing CLI and launchd jobs continue to produce their own snapshots.

Use **Refresh Factory Snapshot** in SwiftBar to fetch current YouTrack status without applying ticket updates. Factory Desk picks up the saved snapshot. GitHub, Bitbucket, and YouTrack data still arrive through the existing background jobs.
