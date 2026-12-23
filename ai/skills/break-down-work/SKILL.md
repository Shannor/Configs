---
name: break-down-work
description: >
  Break an epic, story, or larger plan into small end-to-end testable YouTrack or Jira tickets
  that ship as small, low-complexity pull requests. Prefer vertical slices that stay feature-flagged
  or otherwise off in production until the whole capability is ready, so work does not wait for a
  big-bang PR. UI tickets also need a user journey, which must be reviewed by the product owner
  before tickets are created. Use when asked to break down, slice, split, or ticket an epic, story,
  feature, or plan in YouTrack (OT-*) or Jira (EX-*).
---

# Break Down Epics and Stories

Turn one epic, story, or plan into tickets a person can implement, review, and merge independently. Do not create tickets until the proposed breakdown — and, for UI work, the user journeys — have been reviewed and approved.

Use `youtrack-cli` for `OT-*` and `jira-cli` for `EX-*`. This skill decides the slices. Those skills only create and link them.

## What a good slice is

Each child ticket is one vertical slice:

- It has a user- or operator-visible outcome, or a contract another slice can call.
- It can be verified end to end on its own: a test, a script, or a short manual path. "The types compile" is not a slice.
- Its pull request is small and low complexity. A reviewer should be able to understand it in one sitting—treat ~6–8 non-test/non-generated source files or ~300 changed lines of logic as a soft ceiling.
- It answers one review question (e.g., "does this prep refactor preserve behavior?", "is this contract right?", "does this flow work end to end?"). Split again if the diff would mix a prep refactor with new behavior, or mix a schema change, a new flow, and a migration.
- It merges to the main branch without turning the unfinished capability on in production.
- It names the flag, config, route guard, or default-off behavior that keeps it dark, and the later ticket that turns it on.

Prefer several dark slices over one pull request that waits until every layer is done. A slice may land behind a flag before its siblings exist. It must not leave `main` broken, change a live contract incompatibly, or expose a half-built flow.

## How to slice

1. Read the source. For an existing issue, load it and its links before proposing children. For a plan, use the plan as the source of truth.
2. State the end state in one sentence, then list the user- or operator-visible outcomes. Those outcomes are the slice boundaries. Do not slice by layer ("backend", "UI", "tests") unless a layer truly cannot ship with the others or a small contract/seam prerequisite keeps the follow-up review focused.
3. Order slices so each one is mergeable on its own. Put the flag, contract, or default-off seam in the earliest slice that needs it. Put the ticket that enables the capability last.
4. Check each slice against the review-size ceiling (~6–8 non-test/non-generated source files or ~300 lines of logic). When an outcome still looks too big for one clean review:
   - Pull out **prep/refactor** ("make the change easy", no behavior change) as a small slice or stacked PR ahead of the behavior change.
   - Ship the narrowest **happy path** first and move extra edge cases, empty/error states, or polish into follow-up slices.
   - Separate mechanical changes (migrations, generated code, renames) from non-trivial logic.
   - If one ticket should stay cohesive, plan its implementation as **stacked PRs** rather than one big PR.
5. Keep cross-repo work as one outcome when it must ship together. On YouTrack set `Subsystem` to `Full-Stack` for that ticket. Split repos only when each side is independently testable and the seam is a compatible contract.
6. Leave unrelated cleanup, refactors, and polish out. Offer those as separate tickets only if they block a slice.

A bug gets the same treatment when it is too big for one review: reproduce, fix the smallest failing path, then cover remaining cases. Each bug ticket still needs the end-to-end check that proves that case.

## Feature flags and dark delivery

The default delivery mode is incremental and dark:

- Name the switch in the parent and in every slice that depends on it. Use the project's existing flag or config mechanism. Do not invent a second system.
- Each slice says how to turn that slice on in a test, preview, or local run, and confirms production stays off.
- Intermediate slices may add a contract, storage, or hidden route. They must not change what production users can do yet.
- The enabling ticket is its own slice. It is the only ticket whose acceptance criteria include turning the capability on, and only after the earlier slices are merged.
- If no flag mechanism exists, the first slice adds a default-off switch. Do not hide unfinished work behind a comment, an unused route, or a promise to remove it later.

## UI tickets and user journeys

Every UI or user-facing ticket includes a user journey in addition to the slice rules. A journey is the product behavior, not an implementation note. Write it so the product owner can accept or reject it without reading code:

- Who is acting, and where they start.
- What they do, step by step, including the choice or input that matters.
- What they see after each step, including empty, error, and loading states when those are part of the outcome.
- How they know it worked.
- How to reach this journey while the capability is still off for everyone else.

Present journeys to the user and wait for review before creating UI tickets. The user is confirming that the journey is the product they want. Do not treat a technical plan as that approval. If a journey is rejected or rewritten, revise the slice and ask again. Do not create the ticket from the old journey.

## Approval gate

Propose the breakdown in the conversation first. Do not create or edit issues until the user approves that proposal.

The proposal includes:

- The parent, with its outcome and the named off switch.
- Each child, with its outcome, what it does not include, how it is tested end to end, and which earlier ticket it depends on.
- Any slice likely to exceed the review-size ceiling (~6–8 non-test/non-generated source files or ~300 lines of logic) or mix refactor + behavior—either split further, plan stacked PRs, or note why keeping it together is better.
- The user journey for every UI or user-facing child.
- The enabling ticket, kept last.

Approval of the journeys is required for UI work even when the technical split is already approved. After approval, create only the approved tickets. A later revision is a new proposal, not a silent edit.

## Ticket text

Write the parent as the capability and the children as the slices. Keep implementation choices out of the summary.

Parent body:

```markdown
## Outcome

<What is true when every child is done.>

## Dark delivery

Off switch: <flag, config, or guard>. Production stays off until <enabling ticket>.

## Slices

- <child>: <outcome>
```

Child body:

```markdown
## Outcome

<What this slice makes true on its own.>

## Out of scope

<What a later slice owns.>

## Dark delivery

Ships behind <flag, config, or guard>. Production behavior does not change.
Turn on for verification: <how>.

## End-to-end check

<The test, script, or manual path that proves this slice.>

## User journey

<Required for UI and other user-facing work. Omit for internal-only slices.>
1. <Who starts where.>
2. <What they do.>
3. <What they see, and how they know it worked.>
```

Summaries stay short enough to scan on the board. Use `feat(scope): outcome` or `fix(scope): outcome`. Do not put the parent key in the summary.

## Create and link

Create the parent first when it does not already exist, then the children, then the dependency order. Stop on the first failed write and report which tickets were created.

YouTrack (`OT`):

```bash
cat <<'EOF' | /opt/homebrew/bin/youtrack issue create \
  --project OT \
  --summary "feat(scope): short outcome" \
  --custom-fields '{"Stage":"Backlog","Subsystem":"Backend"}' \
  --description-file -
## Outcome
...
EOF

/opt/homebrew/bin/youtrack issue link add <PARENT> --target <CHILD> --type 185-3
/opt/homebrew/bin/youtrack issue link add <EARLIER> --target <LATER> --type 185-1
```

`185-3` is Subtask. `185-1` is Depend: the source is required for the target, so the earlier slice is the source and the later slice is the target. Set `Subsystem` to `Backend`, `UI`, `Full-Stack`, or `Scripts`. Leave `Stage` at `Backlog`.

Jira (`EX`):

```bash
cat <<'EOF' | jira issue create --no-input -p <PROJECT> -t Story \
  -s "feat(scope): short outcome" --template -
## Outcome
...
EOF

cat <<'EOF' | jira issue create --no-input -p <PROJECT> -t Story -P <PARENT> \
  -s "feat(scope): slice outcome" --template -
## Outcome
...
EOF

jira issue link <EARLIER> <LATER> Blocks
```

Use `--no-input` so creation does not wait on a prompt. `-P` sets the parent. Prefer the project's story type for a slice. Use a sub-task only when the parent is a story that the project requires children to nest under. Read `jira issue create --help` before guessing a type name.

After creating, return the parent key, each child key with its dependency, and the journeys that were approved. Hand implementation to `implement-ticket`. Do not start implementing in this skill.
