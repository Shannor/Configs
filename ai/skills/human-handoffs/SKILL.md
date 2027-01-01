---
name: human-handoffs
description: Write human review requests, PR holds, escalations, and decision prompts in plain English so a reviewer can immediately understand what is being asked, how important it is, and what options they have. Use whenever pausing automation for a human decision (`pr-auto-fix`, `factory-pickup`, `pr-auto-review` handoffs), asking a product/architecture question on a PR or ticket, or explaining why work is blocked on a human.
---

# Plain-English Human Handoffs

When automation pauses and asks a human for a decision, write for a busy product owner — **not** for a compiler or another agent.

The reader should know **what you need, why it matters, and how to reply** in under 15 seconds.

## Required Structure

1. **Importance + impact (first line):**
   State how urgent it is and what happens to real users or shipping:
   - **Blocker** — unsafe to ship until answered (data loss, broken feature, security/auth bug).
   - **Important** — real edge case or product trade-off; worth deciding before merge.
   - **Low** — minor polish or follow-up; safe to ship as-is if you want.

2. **The question in plain English (1–2 sentences):**
   - Lead with the user-facing or workflow question.
   - Do **not** bury the question inside file paths, line numbers, function names, HTTP codes, or raw error logs.

3. **Concrete options (2–3 max, recommended first):**
   - Put **(Recommended)** on the option you'd pick.
   - Give each option one short line explaining the trade-off.
   - Make replying trivial (e.g., *"Reply `1` or `2`"*).

4. **Technical details (optional, at the bottom):**
   - Tuck file paths (`app/routes/...:112`), status codes (`409`), or cleaned error snippets in a short **Details** section below the options.
   - Never dump raw JSON, ANSI codes, Unicode escapes, or full absolute filesystem paths (`/Users/...`).

## Good vs. Bad Example

**Bad (hard to parse):**
> - `app/routes/loadout-merged.tsx:112` — Should PR #171 wait for both backend endpoints to validate the expected primary atomically with the mutation, including on retries, and return 409 when the group has changed? This requires a coordinated API contract change.

**Good (scannable in 10 seconds):**
> **Importance: Important** — Rare race condition if a player has two tabs open and swaps their main loadout in one tab before clicking Restore in the other.
>
> **Question:** Should we pause this PR until the backend can double-check that the loadout hasn't changed, or ship the UI now and add that safety check in a follow-up?
>
> **Options:**
> 1. **(Recommended)** Ship the UI now and track the backend safety check as a follow-up ticket.
> 2. Wait and update both backend and UI together before merging.
>
> *Details:* `app/routes/loadout-merged.tsx:112` (atomic expected-primary check returning `409`).

## Checklist Before Sending

- Can someone who hasn't read the diff understand what you're asking?
- Is the **importance** (`Blocker` / `Important` / `Low`) stated upfront?
- Are there clear, numbered **options** with a **(Recommended)** pick?
- Are file paths, codes, and logs moved out of the main question?
- Are there zero raw ANSI codes, `\uXXXX` escapes, or full `/Users/...` paths?
