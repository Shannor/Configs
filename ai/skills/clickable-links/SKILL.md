---
name: clickable-links
description: >
  Format all URLs, local preview links, tickets, PRs, and file references as clickable
  Markdown links in JetBrains Air and standard Markdown readers. Never wrap links in
  backticks or code fences. Use whenever sharing localhost preview URLs, dev-login
  links, PR/ticket URLs, or local file paths in chat responses.
---

# Clickable Links (JetBrains Air)

JetBrains Air renders inline backticks and fenced code blocks as plain, non-clickable text. Every link meant for the user to open must be a real Markdown link with an explicit scheme (`http://`, `https://`, or `file://`).

## Core Rules

1. **Never wrap user-facing URLs in backticks or code fences**:
   - Wrong: `` `http://localhost:5173/sessions/123` ``
   - Wrong: a ` ```text ` block containing `http://localhost:5173/...`
   - Right: `[http://localhost:5173/sessions/123](http://localhost:5173/sessions/123)` or `[Session 123 preview](http://localhost:5173/sessions/123)`

2. **Always include the full scheme and host for local previews**:
   - Use `http://localhost:<port>...` (never bare `localhost:<port>`, `:<port>`, or `/route`).
   - Put each preview URL in a bullet list with a descriptive label and the full clickable link target:
     - Base preview: [http://localhost:5173](http://localhost:5173)
     - Authenticated view: [Owner — Loadouts](http://localhost:5173/action/dev-login?userId=TTXWDT9pzDEA0XiO1iAc&redirectTo=/profile/TTXWDT9pzDEA0XiO1iAc/c/2305843009261519028/loadouts/123)
     - Public view: [Public profile](http://localhost:5173/profile/TTXWDT9pzDEA0XiO1iAc)

3. **Keep query strings valid and intact**:
   - Include full query parameters (e.g., `userId=...&redirectTo=...`) inside the Markdown link target `(...)` with no surrounding whitespace or angle-bracket truncation.
   - Percent-encode spaces (`%20`) or parentheses (`%28`, `%29`) inside link targets so Markdown parsers do not break the URL early.

4. **Link tickets, PRs, and local files**:
   - Tickets & PRs: `[OT-12](https://gruntt.youtrack.cloud/issue/OT-12)`, `[EX-42](https://stayintheloop.atlassian.net/browse/EX-42)`, `[PR #123](https://github.com/owner/repo/pull/123)`.
   - Local files: `[SKILL.md](file:///absolute/path/to/SKILL.md)` or `[notes.md](file:///absolute/path/to/notes.md#L10-L20)`.

5. **Exception**:
   - Only put a URL inside a code block when it is part of a shell command the user is expected to copy and run (e.g., `curl http://localhost:18089/health`). Even then, list any URL meant to be opened in a browser as a clickable Markdown link outside the code block.
