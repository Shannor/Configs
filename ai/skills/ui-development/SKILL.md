---
name: ui-development
description: >
  Central hub for UI development flows, React composition patterns, React performance best
  practices, component testing patterns, and Web Interface Guidelines. Coordinates UI
  implementation work alongside `react-typescript-review`, `no-emoji-ui`, `browser-testing`,
  and `implement-ticket`. Use when building or refactoring frontend components, routes, state,
  or UI flows.
---

# UI Development

Central skill hub for frontend/UI implementation standards, reusable reference guides, and step-by-step UI development flows.

> Check the target repository's `AGENTS.md` and local `.agents/skills/` first for project-specific stack rules (e.g., Chakra UI v3 theming in `webapp`, or `jsx-meta-tags` and `add-changelog` in `oneTrickUI`).

---

## 1. UI Development Flows (`flows/`)

Dedicated end-to-end UI implementation flows live in `flows/` (see `flows/README.md`).

| Flow | File | Status |
|------|------|--------|
| Flows directory guide | `flows/README.md` | Ready for custom flows |
| EventX Webapp UI deterministic harness | [`eventx-ui-harness`](../eventx-ui-harness/SKILL.md) | Active (`~/.local/bin/eventx-ui-harness`) |
| OneTrick full-stack deterministic harness | [`onetrick-harness`](../onetrick-harness/SKILL.md) | Active (`~/.local/bin/onetrick-harness`) |

---

## 2. Bundled Reference Guides (`references/`)

Read the relevant guide and individual rule files on demand before designing or implementing UI code:

| Guide | Path | Scope |
|-------|------|-------|
| **React Composition Patterns** | `references/composition-patterns/GUIDE.md` | Compound components, avoiding boolean-prop proliferation, lifting state, context interfaces, `children` over render props, React 19 patterns (`rules/*.md`, compiled `AGENTS.md`) |
| **React Best Practices** | `references/react-best-practices/GUIDE.md` | 57 prioritized React/Next.js rules across waterfalls, bundle size, server/client data fetching, re-renders, rendering, and JS performance (`rules/*.md`, compiled `AGENTS.md`) |
| **Testing Best Practices** | `references/test-best-practices/GUIDE.md` | React Testing Library patterns: `userEvent` over `fireEvent`, regex text queries, custom render helpers, and MSW over raw fetch mocks (`rules/*.md`) |
| **Web Design Guidelines** | `references/web-design-guidelines/GUIDE.md` | Fetching and auditing UI code against Vercel's Web Interface Guidelines (accessibility, UX, and interface polish) |

---

## 3. Related Global Skills (`ai/skills/`)

These skills remain top-level in `ai/skills/` and complement `ui-development` during implementation, review, and verification:

- **Deterministic Project Harnesses**: [`eventx-ui-harness`](../eventx-ui-harness/SKILL.md) (EventX Webapp UI + Jira `EX-*` + Bitbucket) and [`onetrick-harness`](../onetrick-harness/SKILL.md) (OneTrick Go + React Router v7 + YouTrack `OT-*` + GitHub) — fingerprint-locked CLI state machines enforcing tests, hygiene, tethered previews, and headless Chrome checks before PR handoff.
- **Code Quality & Architecture**: [`react-typescript-review`](../react-typescript-review/SKILL.md) — Component composability (`children`/slots over prop drilling), thin Context providers, flat control flow (no nested ternaries), OpenAPI contract fidelity, named exports, and bundle/boundary hygiene.
- **No-Emoji Policy**: [`no-emoji-ui`](../no-emoji-ui/SKILL.md) — Never use emojis in UI components, mockups, layouts, or state indicators unless explicitly requested.
- **Browser Verification**: [`browser-testing`](../browser-testing/SKILL.md) — Interactive UI flow testing, console/network draining, 3G/4G throttling, and Core Web Vitals traces via Aeroxy `chrome-devtools`, `chrome-devtools-mcp`, or `@playwright/cli`.
- **Ticket-to-PR Workflow**: [`implement-ticket`](../implement-ticket/SKILL.md) — Worktrunk (`wt`) isolation, tests/typechecks, tethered dev server + preview URLs, and PR handoff.
