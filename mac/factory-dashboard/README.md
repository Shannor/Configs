# Factory desk

Launch **Open Factory Desk** from the SwiftBar menu, or run this from Configs.

```sh
python3 mac/factory-dashboard/dashboard.py --open
```

The browser opens at [127.0.0.1:8765](http://127.0.0.1:8765/). The overview combines the current Factory observations across projects. Use the project links to scope the pipeline. Both views update automatically when saved local state changes. Keep the terminal open while using the dashboard and stop the server with Ctrl+C. Use `--port` to choose a different port.

The top navigation links to **Pipeline**, **Jobs**, and **Audits**. Audits opens the nightly report archive, and each report links back to the archive.

- **Work by stage** follows pickup, agent runs, PR and CI, and automated review. The review branches into **Sign Off** for approved PRs awaiting human review and merge, and **Fix** for PRs requiring human fixes. A PR with newer commits or pending CI still has to pass those checks before sign-off.
- **Needs you** lists human decisions, sign-offs, and fixes. Follow the source links to make ticket and PR updates in Jira, YouTrack, GitHub, or Bitbucket.
- The **Detailed pipeline map** shows how fixes return through PR and CI. It uses the locally served Cytoscape.js 3.35.1 browser build under `vendor/`.
- **Human decisions** shows work paused until you answer, including cases where the bot used a change request to ask the question.
- **Recent change requests** shows cleared GitHub requests from the last two days on open PRs.
- OneTrick shows recorded auto-starter activity from `factory-pickup`. **Agent working** requires a saved start and the runner lock. Recent pickup outcomes appear until a matching cached PR provides a newer signal. **Harness started** comes from a recorded local preflight, and Ready comes from triage.
- The PR list comes from SwiftBar’s local queue cache. An active review comes from the reviewer’s log and lock.
- **Harness worktrees** lists checkouts with recorded harness runs. Open a worktree to compare saved stage fingerprints with the current checkout and find its screenshot directory. Use **GoLand** for a backend checkout or **WebStorm** for a UI checkout to open it locally.
- **Nightly audits** lists saved reports and opens their Markdown as text.

The dashboard uses the Python standard library and binds to the local loopback interface. The existing CLI and launchd jobs continue to produce their own snapshots.

Use **Refresh Factory Snapshot** in SwiftBar to fetch current YouTrack status without applying ticket updates. Factory Desk picks up the saved snapshot. GitHub, Bitbucket, and YouTrack data still arrive through the existing background jobs.
