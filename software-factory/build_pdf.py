#!/usr/bin/env python3
"""Generate Software-Factory-Field-Guide.pdf via headless Google Chrome."""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
PDF_PATH = OUT_DIR / "Software-Factory-Field-Guide.pdf"
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>The Local-First Software Factory — Field Guide</title>
<style>
  @page {
    size: 8.5in 11in;
    margin: 0.62in 0.6in 0.68in 0.6in;
    @top-right {
      content: "Local-First Software Factory — Field Guide";
      font-family: -apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, sans-serif;
      font-size: 7.5pt;
      color: #64748b;
      letter-spacing: 0.03em;
    }
    @bottom-left {
      content: "Configs / EventX / OneTrick Audit";
      font-family: -apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, sans-serif;
      font-size: 7.5pt;
      color: #64748b;
    }
    @bottom-right {
      content: "Page " counter(page) " of " counter(pages);
      font-family: -apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, sans-serif;
      font-size: 7.5pt;
      color: #64748b;
    }
  }
  @page :first {
    margin: 0.55in 0.6in 0.55in 0.6in;
    @top-right { content: none; }
    @bottom-left { content: none; }
    @bottom-right { content: none; }
  }

  * { box-sizing: border-box; }

  body {
    font-family: -apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, sans-serif;
    font-size: 9.6pt;
    line-height: 1.48;
    color: #1a1d21;
    margin: 0;
    padding: 0;
  }

  /* Cover page */
  .cover {
    page-break-after: always;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    min-height: 9.7in;
    border: 1.5pt solid #1a1d21;
    padding: 0.55in 0.5in;
  }
  .cover-tag {
    font-size: 8.5pt;
    font-weight: 700;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: #1f5f7a;
    border-bottom: 1.5pt solid #1f5f7a;
    padding-bottom: 6pt;
    display: inline-block;
  }
  .cover h1 {
    font-size: 31pt;
    line-height: 1.1;
    margin: 0.35in 0 0.18in 0;
    font-weight: 800;
    letter-spacing: -0.02em;
    color: #0f172a;
    border: none;
    padding: 0;
  }
  .cover-sub {
    font-size: 13pt;
    line-height: 1.42;
    color: #334155;
    max-width: 6.1in;
    margin: 0 0 0.32in 0;
  }
  .cover-toc {
    border-top: 1pt solid #cbd5e1;
    padding-top: 14pt;
    margin-top: 14pt;
  }
  .cover-toc h3 {
    font-size: 8.5pt;
    text-transform: uppercase;
    letter-spacing: 0.1em;
    color: #475569;
    margin: 0 0 8pt 0;
  }
  .toc-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 5pt 24pt;
    font-size: 9.2pt;
    color: #1e293b;
  }
  .toc-item b { color: #1f5f7a; margin-right: 5pt; }
  .cover-meta {
    display: flex;
    justify-content: space-between;
    border-top: 1pt solid #1a1d21;
    padding-top: 10pt;
    font-size: 8.5pt;
    color: #475569;
  }

  /* Headings */
  h1.section {
    font-size: 16.5pt;
    font-weight: 800;
    color: #0f172a;
    margin: 18pt 0 8pt 0;
    padding-bottom: 4pt;
    border-bottom: 2pt solid #1f5f7a;
    letter-spacing: -0.01em;
    break-after: avoid;
    page-break-after: avoid;
  }
  h1.section .num {
    color: #1f5f7a;
    margin-right: 6pt;
  }
  h2 {
    font-size: 11.5pt;
    font-weight: 700;
    color: #1e293b;
    margin: 12pt 0 5pt 0;
    break-after: avoid;
    page-break-after: avoid;
  }
  h3 {
    font-size: 9.8pt;
    font-weight: 700;
    color: #1f5f7a;
    margin: 9pt 0 3pt 0;
    break-after: avoid;
  }

  p { margin: 0 0 6.5pt 0; }
  ul, ol { margin: 2pt 0 8pt 0; padding-left: 17pt; }
  li { margin-bottom: 2.5pt; }

  .callout {
    background: #f4f7f9;
    border-left: 3pt solid #1f5f7a;
    padding: 8pt 11pt;
    margin: 8pt 0 10pt 0;
    font-size: 9.2pt;
    break-inside: avoid;
  }
  .callout-warn {
    background: #faf6f0;
    border-left: 3pt solid #9a5b13;
  }
  .callout strong { color: #0f172a; }

  /* Tables */
  table {
    width: 100%;
    border-collapse: collapse;
    margin: 7pt 0 11pt 0;
    font-size: 8.6pt;
    line-height: 1.35;
    break-inside: auto;
  }
  thead { display: table-header-group; }
  tr { break-inside: avoid; page-break-inside: avoid; }
  th {
    background: #1e293b;
    color: #ffffff;
    text-align: left;
    font-weight: 700;
    padding: 5.5pt 6.5pt;
    border: 0.6pt solid #1e293b;
    font-size: 8.1pt;
    letter-spacing: 0.02em;
  }
  td {
    padding: 5pt 6.5pt;
    border: 0.6pt solid #cbd5e1;
    vertical-align: top;
  }
  tbody tr:nth-child(even) td { background: #f8fafc; }

  .badge {
    display: inline-block;
    padding: 1.2pt 4.5pt;
    border-radius: 2pt;
    font-size: 7.3pt;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    white-space: nowrap;
  }
  .b-high { background: #fee2e2; color: #7f1d1d; border: 0.5pt solid #fca5a5; }
  .b-med  { background: #fef3c7; color: #78350f; border: 0.5pt solid #fcd34d; }
  .b-low  { background: #e0f2fe; color: #0c4a6e; border: 0.5pt solid #7dd3fc; }
  .b-good { background: #dcfce7; color: #14532d; border: 0.5pt solid #86efac; }

  /* Code */
  code {
    font-family: "SF Mono", Menlo, Monaco, Consolas, monospace;
    font-size: 8.3pt;
    background: #f1f5f9;
    padding: 0.5pt 3pt;
    border-radius: 2pt;
    color: #0f172a;
  }
  pre {
    font-family: "SF Mono", Menlo, Monaco, Consolas, monospace;
    font-size: 7.8pt;
    line-height: 1.38;
    background: #f4f6f8;
    border: 0.8pt solid #cbd5e1;
    border-left: 2.5pt solid #334155;
    padding: 7pt 9pt;
    margin: 5pt 0 9pt 0;
    white-space: pre-wrap;
    word-break: break-word;
    break-inside: avoid;
  }
  pre code { background: none; padding: 0; font-size: inherit; }

  /* Diagrams */
  .diagram-box {
    border: 0.8pt solid #cbd5e1;
    background: #ffffff;
    padding: 9pt 8pt 6pt 8pt;
    margin: 8pt 0 11pt 0;
    break-inside: avoid;
  }
  .diagram-box svg {
    width: 100%;
    height: auto;
    display: block;
  }
  .diagram-cap {
    font-size: 7.8pt;
    color: #475569;
    text-align: center;
    margin-top: 5pt;
    font-style: italic;
  }

  /* Two-column utility */
  .two-col {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12pt;
    margin: 6pt 0 8pt 0;
  }
  .card {
    border: 0.8pt solid #cbd5e1;
    background: #fafbfc;
    padding: 8pt 10pt;
    break-inside: avoid;
  }
  .card h3 { margin-top: 0; }

  /* Worksheet */
  .page-break { page-break-before: always; break-before: page; }
  .q-block {
    border: 0.8pt solid #94a3b8;
    padding: 9pt 11pt 10pt 11pt;
    margin: 8pt 0 10pt 0;
    break-inside: avoid;
    background: #ffffff;
  }
  .q-title {
    font-size: 9.8pt;
    font-weight: 700;
    color: #0f172a;
    margin: 0 0 4pt 0;
  }
  .q-title span { color: #1f5f7a; margin-right: 4pt; }
  .chk-list { list-style: none; padding-left: 2pt; margin: 4pt 0 6pt 0; }
  .chk-list li {
    margin-bottom: 3pt;
    display: flex;
    align-items: flex-start;
    gap: 6pt;
    font-size: 9pt;
  }
  .chk {
    display: inline-block;
    width: 9.5pt;
    height: 9.5pt;
    border: 1pt solid #334155;
    margin-top: 1.8pt;
    flex-shrink: 0;
  }
  .line-area { margin-top: 5pt; }
  .rule {
    height: 19pt;
    border-bottom: 0.7pt solid #cbd5e1;
  }
  .blank-line {
    display: inline-block;
    border-bottom: 0.9pt solid #334155;
    width: 68pt;
    margin: 0 2pt;
  }
  .notes-grid {
    border: 0.9pt solid #94a3b8;
    margin-top: 8pt;
    padding: 0 10pt 8pt 10pt;
  }
  .notes-grid .rule { height: 24pt; border-bottom: 0.65pt solid #cbd5e1; }
  .small-muted { font-size: 8pt; color: #64748b; }
</style>
</head>
<body>

<!-- ==================== COVER PAGE ==================== -->
<div class="cover">
  <div>
    <div class="cover-tag">Engineering Architecture &amp; Field Guide</div>
    <h1>The Local-First<br>Software Factory</h1>
    <p class="cover-sub">
      From agent primitives to a trustworthy assembly line without cloud infrastructure:
      architecture, cost math, single vs. linked multi-repo patterns, an audit of your
      <code>Configs</code>, EventX, and OneTrick setup, concrete gaps, and a worksheet for your next decisions.
    </p>

    <div class="diagram-box" style="margin-top: 0.25in; border-color: #94a3b8;">
      <svg viewBox="0 0 680 155" xmlns="http://www.w3.org/2000/svg">
        <rect x="6" y="8" width="668" height="58" rx="4" fill="#eef4f7" stroke="#1f5f7a" stroke-width="1.4"/>
        <text x="18" y="25" font-family="Helvetica Neue, Arial, sans-serif" font-size="9.5" font-weight="700" fill="#1f5f7a">FACTORY LAYER — CONTROL, TRUST &amp; FEEDBACK</text>
        <rect x="18" y="34" width="150" height="23" rx="3" fill="#fff" stroke="#1f5f7a"/>
        <text x="93" y="49" text-anchor="middle" font-size="9.5" font-weight="600" fill="#0f172a">Intake &amp; Control Plane</text>
        <rect x="182" y="34" width="150" height="23" rx="3" fill="#fff" stroke="#1f5f7a"/>
        <text x="257" y="49" text-anchor="middle" font-size="9.5" font-weight="600" fill="#0f172a">Holdout Oracle &amp; E2E</text>
        <rect x="346" y="34" width="150" height="23" rx="3" fill="#fff" stroke="#1f5f7a"/>
        <text x="421" y="49" text-anchor="middle" font-size="9.5" font-weight="600" fill="#0f172a">Risk-Tiered Policy</text>
        <rect x="510" y="34" width="150" height="23" rx="3" fill="#fff" stroke="#1f5f7a"/>
        <text x="585" y="49" text-anchor="middle" font-size="9.5" font-weight="600" fill="#0f172a">Metrics &amp; Meta-Loop</text>

        <line x1="170" y1="66" x2="170" y2="85" stroke="#334155" stroke-width="1.2"/>
        <polygon points="170,88 166,81 174,81" fill="#334155"/>
        <line x1="510" y1="88" x2="510" y2="69" stroke="#1f5f7a" stroke-width="1.2" stroke-dasharray="3,2"/>
        <polygon points="510,66 506,73 514,73" fill="#1f5f7a"/>
        <text x="518" y="80" font-size="8" fill="#1f5f7a" font-style="italic">improves factory</text>

        <rect x="6" y="89" width="668" height="58" rx="4" fill="#f8fafc" stroke="#334155" stroke-width="1.2"/>
        <text x="18" y="106" font-family="Helvetica Neue, Arial, sans-serif" font-size="9.5" font-weight="700" fill="#334155">EXECUTION FLOOR — FIVE AGENT PRIMITIVES</text>
        <rect x="18" y="115" width="118" height="23" rx="3" fill="#fff" stroke="#64748b"/>
        <text x="77" y="130" text-anchor="middle" font-size="9.5" fill="#0f172a">Custom Harness</text>
        <rect x="148" y="115" width="118" height="23" rx="3" fill="#fff" stroke="#64748b"/>
        <text x="207" y="130" text-anchor="middle" font-size="9.5" fill="#0f172a">Loops</text>
        <rect x="278" y="115" width="118" height="23" rx="3" fill="#fff" stroke="#64748b"/>
        <text x="337" y="130" text-anchor="middle" font-size="9.5" fill="#0f172a">Hooks</text>
        <rect x="408" y="115" width="118" height="23" rx="3" fill="#fff" stroke="#64748b"/>
        <text x="467" y="130" text-anchor="middle" font-size="9.5" fill="#0f172a">Skills</text>
        <rect x="538" y="115" width="122" height="23" rx="3" fill="#fff" stroke="#64748b"/>
        <text x="599" y="130" text-anchor="middle" font-size="9.5" fill="#0f172a">Handoffs</text>
      </svg>
    </div>

    <div class="cover-toc">
      <h3>Contents</h3>
      <div class="toc-grid">
        <div class="toc-item"><b>01</b> What a Software Factory Actually Is</div>
        <div class="toc-item"><b>07</b> Audit of Your Current Setup</div>
        <div class="toc-item"><b>02</b> Cost Structure &amp; "Factory Math"</div>
        <div class="toc-item"><b>08</b> Gap Analysis &amp; Example Hooks</div>
        <div class="toc-item"><b>03</b> Cloud-Free / Local-First Architecture</div>
        <div class="toc-item"><b>09</b> Incremental Roadmap</div>
        <div class="toc-item"><b>04</b> Per-Dev Local Factories in Enterprise</div>
        <div class="toc-item"><b>10</b> Q&amp;A &amp; Decision Worksheet</div>
        <div class="toc-item"><b>05</b> Single Repo vs. Linked Multi-Repo</div>
        <div class="toc-item"><b>11</b> Freeform Notes Page</div>
        <div class="toc-item"><b>06</b> Factory Scoping &amp; Role of the IDE</div>
      </div>
    </div>
  </div>

  <div class="cover-meta">
    <span>Prepared for reMarkable Paper Pro Review</span>
    <span>Dec 20, 2026 &nbsp;|&nbsp; <code>Configs/software-factory/README.md</code></span>
  </div>
</div>

<!-- ==================== SECTION 1 ==================== -->
<h1 class="section"><span class="num">01</span>What a Software Factory Actually Is</h1>

<p>
  Your instinct is sharp: in many blog posts, "Software Factory" <em>is</em> just a rebrand of five agent
  primitives—<strong>Custom Harness, Loops, Hooks, Skills, and Handoffs</strong>. Calling it a factory
  is like saying a car factory is "just" conveyor belts, robotic arms, and checklists. Mechanically true,
  but it only becomes a Software Factory once you add the layer <strong>above</strong> those primitives
  so you can stop babysitting individual runs.
</p>

<table>
  <thead>
    <tr><th style="width:24%;">Primitive</th><th>What It Gives You (Execution Floor)</th></tr>
  </thead>
  <tbody>
    <tr><td><strong>Custom Harness</strong></td><td>Sandboxing, tool surface, worktree isolation, context management, deterministic execution.</td></tr>
    <tr><td><strong>Loops</strong></td><td>Retry, verify, and refinement cycles—including autonomous outer loops across tasks.</td></tr>
    <tr><td><strong>Hooks</strong></td><td>Deterministic gates, formatters, linters, and pre/post-tool or pre-push triggers.</td></tr>
    <tr><td><strong>Skills</strong></td><td>Reusable procedural SOPs, review checklists, and repository conventions.</td></tr>
    <tr><td><strong>Handoffs</strong></td><td>Structured state and artifacts passed between specialized agents, sessions, or PRs.</td></tr>
  </tbody>
</table>

<h2>The Four Layers That Turn a Workflow into a Factory</h2>

<ol>
  <li><strong>A verification oracle the agent cannot game:</strong> Holdout specs/evals outside the agent's write scope (so it can't weaken tests just to turn a gate green), realistic environments (seeded DBs, local emulators, headless browser checks), and contract-first specs replacing line-by-line manual diff reading.</li>
  <li><strong>A control plane &amp; intake:</strong> Automated triggers from tickets, labels, CI failures, or alerts; concurrency limits; queueing; idempotency; retries; clean teardown; and hard budget/iteration/timeout caps.</li>
  <li><strong>Blast-radius policy &amp; explicit human gates:</strong> Risk tiers encoded as rules instead of "review everything" or "YOLO auto-merge." Docs/UI behind a flag can run nearly end-to-end; auth, billing, and schema migrations pause for human sign-off.</li>
  <li><strong>A meta-loop (improving the factory, not the part):</strong> Traces, flakiness rates, failure modes, and cost per merged PR feed back into upgrading the harness, hooks, skills, and evals. Engineering shifts from <em>"fix this bug"</em> to <em>"fix why the factory shipped or got stuck on this class of bug."</em></li>
</ol>

<div class="callout">
  <strong>Rule of Thumb:</strong><br>
  Harness + Loops + Hooks + Skills + Handoffs = a good <strong>agent workflow</strong>.<br>
  Add tamper-resistant verification + automated intake/scheduling + risk-tiered autonomy + a self-improving feedback loop = a <strong>Software Factory</strong>.
</div>

<!-- ==================== SECTION 2 ==================== -->
<h1 class="section"><span class="num">02</span>Cost Structure &amp; "Factory Math"</h1>

<p>
  The hyped "dark factory" picture—fleets of cloud microVMs, full staging clones per task, digital twins of every SaaS vendor—is genuinely expensive. Breaking the real bill into three buckets shows where money actually goes:
</p>

<div class="two-col">
  <div class="card">
    <h3>1. Maintenance Tax (Often Biggest)</h3>
    <p>Keeping mocks, emulators, seeded databases, and holdout evals aligned with production takes real engineer hours. In autonomous loops, <strong>one flaky E2E test</strong> causes retries, wasted runs, and alert fatigue.</p>
  </div>
  <div class="card">
    <h3>2. Compute &amp; Infra (Wide Range)</h3>
    <p><strong>Cheap end:</strong> Local worktrees, Docker/OrbStack, emulators, existing CI, headless Chrome.<br><strong>Expensive end:</strong> Dedicated cloud microVMs per agent, isolated SaaS/DB replicas, parallel E2E grids on every loop pass.</p>
  </div>
</div>

<div class="card" style="margin-bottom: 9pt;">
  <h3>3. AI Token Costs (Usually Dominant Variable Bill)</h3>
  <p style="margin-bottom:0;">Loops and parallelism multiply spend fast. One stuck agent retrying 10 times across 5 parallel tasks burns through budget overnight. Hard caps, max-retry limits, and model routing (cheap models for routine steps, stronger models for planning/hard bugs) stop being optional.</p>
</div>

<div class="callout callout-warn">
  <strong>Factory Math:</strong> A factory pays off only when the <strong>volume of repeatable work</strong> exceeds the <strong>cost of building and feeding the machine</strong>. For low volume or rapidly shifting products, stick to lightweight primitives. For repetitive work (bug triage, well-spec'd CRUD, migrations, test backfills, PR reviews), automate one slice on existing infra first and only pay for the next layer when a real bottleneck justifies it.
</div>

<!-- ==================== SECTION 3 ==================== -->
<h1 class="section"><span class="num">03</span>Cloud-Free / Local-First Factory Architecture</h1>

<p>
  You can build <strong>~90% of a real Software Factory on a single laptop</strong> (or a dedicated Mac mini / home box) with <strong>$0 in cloud infra</strong> by mapping each factory layer to Unix, Git, and container primitives:
</p>

<div class="diagram-box">
  <svg viewBox="0 0 690 158" xmlns="http://www.w3.org/2000/svg">
    <defs>
      <marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
        <path d="M0,1 L9,5 L0,9 z" fill="#1f5f7a"/>
      </marker>
      <marker id="arr-gray" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
        <path d="M0,1 L9,5 L0,9 z" fill="#64748b"/>
      </marker>
    </defs>

    <!-- Row 1 -->
    <rect x="6" y="14" width="114" height="58" rx="4" fill="#eef4f7" stroke="#1f5f7a" stroke-width="1.2"/>
    <text x="63" y="34" text-anchor="middle" font-size="9" font-weight="700" fill="#1f5f7a">1. Intake</text>
    <text x="63" y="48" text-anchor="middle" font-size="8" fill="#1e293b">Tracker label</text>
    <text x="63" y="60" text-anchor="middle" font-size="8" fill="#475569">"agent-ready"</text>

    <line x1="120" y1="43" x2="140" y2="43" stroke="#1f5f7a" stroke-width="1.3" marker-end="url(#arr)"/>

    <rect x="142" y="14" width="122" height="58" rx="4" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
    <text x="203" y="34" text-anchor="middle" font-size="9" font-weight="700" fill="#0f172a">2. Local Poller</text>
    <text x="203" y="48" text-anchor="middle" font-size="8" fill="#334155">launchd / cron</text>
    <text x="203" y="60" text-anchor="middle" font-size="8" fill="#475569">SQLite • cap 2–3</text>

    <line x1="264" y1="43" x2="284" y2="43" stroke="#1f5f7a" stroke-width="1.3" marker-end="url(#arr)"/>

    <rect x="286" y="14" width="124" height="58" rx="4" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
    <text x="348" y="34" text-anchor="middle" font-size="9" font-weight="700" fill="#0f172a">3. Isolation</text>
    <text x="348" y="48" text-anchor="middle" font-size="8" fill="#334155">Git worktree (wt)</text>
    <text x="348" y="60" text-anchor="middle" font-size="8" fill="#475569">hash_port + emulator</text>

    <line x1="410" y1="43" x2="430" y2="43" stroke="#1f5f7a" stroke-width="1.3" marker-end="url(#arr)"/>

    <rect x="432" y="14" width="118" height="58" rx="4" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
    <text x="491" y="34" text-anchor="middle" font-size="9" font-weight="700" fill="#0f172a">4. Agent Loop</text>
    <text x="491" y="48" text-anchor="middle" font-size="8" fill="#334155">Harness + Skills</text>
    <text x="491" y="60" text-anchor="middle" font-size="8" fill="#475569">Hooks + budget cap</text>

    <line x1="550" y1="43" x2="570" y2="43" stroke="#1f5f7a" stroke-width="1.3" marker-end="url(#arr)"/>

    <rect x="572" y="14" width="112" height="58" rx="4" fill="#eef4f7" stroke="#1f5f7a" stroke-width="1.2"/>
    <text x="628" y="34" text-anchor="middle" font-size="9" font-weight="700" fill="#1f5f7a">5. Verify Oracle</text>
    <text x="628" y="48" text-anchor="middle" font-size="8" fill="#1e293b">Static → Tests</text>
    <text x="628" y="60" text-anchor="middle" font-size="8" fill="#475569">Chrome → Holdout</text>

    <!-- Pass path -->
    <line x1="628" y1="72" x2="628" y2="99" stroke="#1f5f7a" stroke-width="1.3" marker-end="url(#arr)"/>
    <text x="635" y="88" font-size="7.5" fill="#14532d" font-weight="700">PASS</text>

    <rect x="498" y="101" width="186" height="44" rx="4" fill="#f0fdf4" stroke="#15803d" stroke-width="1.2"/>
    <text x="591" y="120" text-anchor="middle" font-size="9" font-weight="700" fill="#14532d">6. Push Branch + Draft PR</text>
    <text x="591" y="134" text-anchor="middle" font-size="8" fill="#166534">Evidence bundle • Risk gate • Cleanup</text>

    <!-- Fail retry path -->
    <path d="M598,72 L598,86 L491,86 L491,74" fill="none" stroke="#9a5b13" stroke-width="1.1" stroke-dasharray="3,2" marker-end="url(#arr-gray)"/>
    <text x="520" y="83" font-size="7.2" fill="#9a5b13" font-weight="700">FAIL (retries left)</text>

    <!-- Exhausted path -->
    <rect x="256" y="101" width="210" height="44" rx="4" fill="#fef2f2" stroke="#b91c1c" stroke-width="1.1"/>
    <text x="361" y="120" text-anchor="middle" font-size="9" font-weight="700" fill="#7f1d1d">Escalate to Human</text>
    <text x="361" y="134" text-anchor="middle" font-size="8" fill="#991b1b">Keep worktree + logs • Post summary</text>
    <path d="M572,62 L412,101" fill="none" stroke="#b91c1c" stroke-width="1" stroke-dasharray="2,2" opacity="0.7"/>
    <text x="18" y="122" font-size="8" fill="#475569" font-style="italic">Zero cloud runners needed:</text>
    <text x="18" y="134" font-size="8" fill="#475569" font-style="italic">debug by cd'ing into the worktree.</text>
  </svg>
  <div class="diagram-cap">Figure 1 — Local-first Software Factory pipeline running entirely on a developer laptop or dedicated Mac mini.</div>
</div>

<table>
  <thead>
    <tr><th style="width:20%;">Factory Layer</th><th style="width:35%;">Cloud Infra Version</th><th>Local-Only ($0 Infra) Equivalent</th></tr>
  </thead>
  <tbody>
    <tr><td><strong>Isolation</strong></td><td>Ephemeral microVMs / sandboxes</td><td>Sibling Git worktrees (<code>wt</code>), deterministic ports, local Docker/OrbStack &amp; emulators</td></tr>
    <tr><td><strong>Verification</strong></td><td>Staging clones + cloud E2E grids</td><td>Static checks → unit/race tests → tethered dev server + headless Chrome → external holdout specs</td></tr>
    <tr><td><strong>Control Plane</strong></td><td>Temporal / cloud orchestrator</td><td>Python/shell CLI on <code>launchd</code>/<code>cron</code>, tracker polling, SQLite/JSONL state, lockfile</td></tr>
    <tr><td><strong>Handoffs</strong></td><td>Cloud workflow engine</td><td>Git branch + Draft PR + evidence bundle + changed-path risk gate</td></tr>
    <tr><td><strong>Observability</strong></td><td>Hosted trace platform</td><td>Local JSONL/SQLite run logs tracking tokens, duration, outcome, failure class</td></tr>
  </tbody>
</table>

<p><strong>Honest trade-offs:</strong> Worktrees isolate <em>files</em>, not your <em>OS or credentials</em>—use scoped tokens or containers for unattended coding. Your machine must stay awake, RAM caps parallel runs to ~2–3, and local emulators can drift slightly from prod (so keep existing CI on the PR as the final authoritative gate).</p>

<!-- ==================== SECTION 4 ==================== -->
<h1 class="section"><span class="num">04</span>Per-Dev Local Factories in an Enterprise</h1>

<p>
  When cloud infrastructure isn't viable yet, running a local factory per developer is genuinely valuable—provided you enforce one rule: <strong>one shared factory definition, run locally by each dev</strong> (never 50 devs inventing 50 snowflake pipelines).
</p>

<div class="two-col">
  <div class="card">
    <h3>Why It Works in Enterprise</h3>
    <ul style="margin-bottom:0;">
      <li><strong>Faster InfoSec approval:</strong> Code, secrets, and context stay inside already-approved laptops &amp; VPNs.</li>
      <li><strong>Pre-paid compute:</strong> Uses idle CPU/RAM across existing machines for 1–2 parallel low-risk tasks.</li>
      <li><strong>Consistent quality bar:</strong> Shared hooks, skills, and gates standardize output across skill levels.</li>
      <li><strong>Proof before cloud spend:</strong> Real pass rates and cycle-time data build the business case later.</li>
    </ul>
  </div>
  <div class="card">
    <h3>Risks to Manage</h3>
    <ul style="margin-bottom:0;">
      <li><strong>"Works on my laptop" drift:</strong> OS, Node/Go versions, or stopped Docker cause false failures—mitigate with strict <code>preflight</code> checks and CI backstops.</li>
      <li><strong>Snowflake sprawl:</strong> Version-lock the shared runner/policy and keep local overrides tiny.</li>
      <li><strong>Host credential exposure:</strong> Scoped bot/app tokens before running unattended coding loops.</li>
    </ul>
  </div>
</div>

<!-- ==================== SECTION 5 ==================== -->
<h1 class="section"><span class="num">05</span>Single Repo vs. Linked Multi-Repo Systems</h1>

<p>
  <strong>Single-repo setups</strong> (monorepo or standalone service) are straightforward: keep <code>.factory/</code>, <code>.config/wt.toml</code>, and <code>AGENTS.md</code> right beside the code so rules update in the <em>same PR</em>—zero version drift.
</p>

<p>
  <strong>Linked multi-repo setups</strong> (Frontend + Backend, or microservices) split into two distinct questions:
</p>

<h3>1. Where does the factory definition live? → The Hybrid Repo Pattern</h3>
<ul>
  <li><strong>Shared Factory / DX Repo (e.g., <code>Configs</code> or <code>platform-factory</code>):</strong> Owns the runner CLI, orchestration logic, shared skills, global hooks, risk policies, and metrics schema—versioned like an internal tool.</li>
  <li><strong>Thin Config in Each App Repo:</strong> Owns only what's specific to that repo (boot commands, verification commands, domain skills, <code>wt.toml</code>).</li>
  <li><strong>Optional Separate Repo for Holdout Evals:</strong> Add one early <em>only</em> if you want acceptance specs strictly outside the app repo's write permissions.</li>
</ul>

<h3>2. How do linked repos change together safely?</h3>

<div class="diagram-box">
  <svg viewBox="0 0 690 132" xmlns="http://www.w3.org/2000/svg">
    <defs>
      <marker id="arr2" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
        <path d="M0,1 L9,5 L0,9 z" fill="#1f5f7a"/>
      </marker>
    </defs>
    <rect x="6" y="8" width="678" height="116" rx="4" fill="#fafbfc" stroke="#cbd5e1"/>
    <text x="18" y="24" font-size="8.5" font-weight="700" fill="#475569">PAIRED TICKET EXAMPLE: OT-123 / EX-456 (SAME BRANCH SLUG ACROSS REPOS)</text>

    <rect x="18" y="38" width="132" height="68" rx="4" fill="#ffffff" stroke="#1f5f7a" stroke-width="1.2"/>
    <text x="84" y="56" text-anchor="middle" font-size="9" font-weight="700" fill="#1f5f7a">1. Backend Worktree</text>
    <text x="84" y="70" text-anchor="middle" font-size="7.8" fill="#334155">oneTrick.feat-ot-123</text>
    <text x="84" y="82" text-anchor="middle" font-size="7.8" fill="#475569">Port 8080+offset</text>
    <text x="84" y="95" text-anchor="middle" font-size="7.5" fill="#475569">API + OpenAPI spec</text>

    <line x1="150" y1="72" x2="171" y2="72" stroke="#1f5f7a" stroke-width="1.3" marker-end="url(#arr2)"/>

    <rect x="173" y="38" width="108" height="68" rx="4" fill="#eef4f7" stroke="#1f5f7a" stroke-width="1.2"/>
    <text x="227" y="56" text-anchor="middle" font-size="9" font-weight="700" fill="#0f172a">Contract Gate</text>
    <text x="227" y="71" text-anchor="middle" font-size="7.8" fill="#334155">openapi.yaml</text>
    <text x="227" y="84" text-anchor="middle" font-size="7.5" fill="#475569">diff &amp; breaking</text>
    <text x="227" y="95" text-anchor="middle" font-size="7.5" fill="#475569">change check</text>

    <line x1="281" y1="72" x2="302" y2="72" stroke="#1f5f7a" stroke-width="1.3" marker-end="url(#arr2)"/>

    <rect x="304" y="38" width="132" height="68" rx="4" fill="#ffffff" stroke="#1f5f7a" stroke-width="1.2"/>
    <text x="370" y="56" text-anchor="middle" font-size="9" font-weight="700" fill="#1f5f7a">2. Frontend Worktree</text>
    <text x="370" y="70" text-anchor="middle" font-size="7.8" fill="#334155">oneTrickUI.feat-ot-123</text>
    <text x="370" y="82" text-anchor="middle" font-size="7.8" fill="#475569">Port 5173+offset</text>
    <text x="370" y="95" text-anchor="middle" font-size="7.5" fill="#475569">Regen client + UI</text>

    <line x1="436" y1="72" x2="457" y2="72" stroke="#1f5f7a" stroke-width="1.3" marker-end="url(#arr2)"/>

    <rect x="459" y="38" width="110" height="68" rx="4" fill="#eef4f7" stroke="#334155" stroke-width="1.2"/>
    <text x="514" y="56" text-anchor="middle" font-size="9" font-weight="700" fill="#0f172a">3. Combined Gate</text>
    <text x="514" y="70" text-anchor="middle" font-size="7.5" fill="#334155">combined_fingerprint</text>
    <text x="514" y="83" text-anchor="middle" font-size="7.5" fill="#475569">BE + FE running</text>
    <text x="514" y="95" text-anchor="middle" font-size="7.5" fill="#475569">Chrome E2E pass</text>

    <line x1="569" y1="72" x2="588" y2="72" stroke="#1f5f7a" stroke-width="1.3" marker-end="url(#arr2)"/>

    <rect x="590" y="38" width="84" height="68" rx="4" fill="#f0fdf4" stroke="#15803d" stroke-width="1.2"/>
    <text x="632" y="56" text-anchor="middle" font-size="8.8" font-weight="700" fill="#14532d">4. Paired PRs</text>
    <text x="632" y="71" text-anchor="middle" font-size="7.5" fill="#166534">BE #1 first</text>
    <text x="632" y="83" text-anchor="middle" font-size="7.5" fill="#166534">FE #2 linked</text>
    <text x="632" y="95" text-anchor="middle" font-size="7.5" fill="#166534">Merge order</text>
  </svg>
  <div class="diagram-cap">Figure 2 — Contract-first paired execution across linked Backend and Frontend worktrees.</div>
</div>

<ul>
  <li><strong>Contract-first handoff:</strong> OpenAPI, Protobuf, or GraphQL schemas are the seam between repos. Backend generates the spec; Frontend regenerates its typed client—never hand-roll duplicate DTOs.</li>
  <li><strong>Combined fingerprinting:</strong> Verification invalidates if <em>either</em> repo changes. (Your <code>harness_core.py</code> already has <code>combined_fingerprint</code> for this!)</li>
  <li><strong>Expand &amp; contract deploys:</strong> Ship additive backward-compatible backend changes first, frontend consumer second, cleanup third.</li>
  <li><strong>Microservices rule:</strong> Booting 2 linked repos locally works great. For 5–20 microservices, boot <em>only</em> the service under change and mock/contract-test dependencies instead of melting your laptop.</li>
</ul>

<!-- ==================== SECTION 6 ==================== -->
<h1 class="section page-break"><span class="num">06</span>Factory Scoping &amp; Do You Still Need an IDE?</h1>

<h2>A. Per-Repo Factories vs. Stack Archetypes ("Frontend Factory", "Backend Factory")</h2>
<p>
  Neither extreme alone is ideal: a bespoke factory per repo drifts and duplicates effort, while one rigid global factory fights project quirks. The cleanest model uses <strong>three layers</strong>:
</p>

<div class="diagram-box">
  <svg viewBox="0 0 690 218" xmlns="http://www.w3.org/2000/svg">
    <defs>
      <marker id="arr3" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
        <path d="M0,1 L9,5 L0,9 z" fill="#1f5f7a"/>
      </marker>
    </defs>

    <!-- Layer 1 -->
    <rect x="8" y="8" width="674" height="44" rx="4" fill="#eef4f7" stroke="#1f5f7a" stroke-width="1.3"/>
    <text x="345" y="25" text-anchor="middle" font-size="9.5" font-weight="700" fill="#1f5f7a">LAYER 1 — SHARED CORE ENGINE (1 TOTAL)</text>
    <text x="345" y="40" text-anchor="middle" font-size="8.2" fill="#1e293b">Worktrees • Fingerprinting • Budget / retry caps • Risk policy • Metrics • Safety hooks  (e.g., harness_core.py + pr-auto-review)</text>

    <!-- Arrows L1 -> L2 -->
    <line x1="120" y1="52" x2="120" y2="70" stroke="#1f5f7a" stroke-width="1.2" marker-end="url(#arr3)"/>
    <line x1="345" y1="52" x2="345" y2="70" stroke="#1f5f7a" stroke-width="1.2" marker-end="url(#arr3)"/>
    <line x1="570" y1="52" x2="570" y2="70" stroke="#1f5f7a" stroke-width="1.2" marker-end="url(#arr3)"/>

    <!-- Layer 2 -->
    <rect x="8" y="72" width="212" height="62" rx="4" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
    <text x="114" y="89" text-anchor="middle" font-size="9" font-weight="700" fill="#0f172a">Frontend Archetype</text>
    <text x="114" y="103" text-anchor="middle" font-size="7.8" fill="#334155">typecheck • lint • tests • build</text>
    <text x="114" y="115" text-anchor="middle" font-size="7.8" fill="#475569">tethered preview • headless Chrome</text>
    <text x="114" y="126" text-anchor="middle" font-size="7.8" fill="#475569">UI hygiene rules</text>

    <rect x="239" y="72" width="212" height="62" rx="4" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
    <text x="345" y="89" text-anchor="middle" font-size="9" font-weight="700" fill="#0f172a">Go Backend Archetype</text>
    <text x="345" y="103" text-anchor="middle" font-size="7.8" fill="#334155">go vet • go test -race</text>
    <text x="345" y="115" text-anchor="middle" font-size="7.8" fill="#475569">DB / emulator bootstrap</text>
    <text x="345" y="126" text-anchor="middle" font-size="7.8" fill="#475569">OpenAPI bundle &amp; diff • Go rules</text>

    <rect x="470" y="72" width="212" height="62" rx="4" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>
    <text x="576" y="89" text-anchor="middle" font-size="9" font-weight="700" fill="#0f172a">Linked Full-Stack</text>
    <text x="576" y="103" text-anchor="middle" font-size="7.8" fill="#334155">BE → Contract Gate → FE</text>
    <text x="576" y="115" text-anchor="middle" font-size="7.8" fill="#475569">combined_fingerprint</text>
    <text x="576" y="126" text-anchor="middle" font-size="7.8" fill="#475569">paired Draft PR handoff</text>

    <!-- Layer 3 dashed group -->
    <rect x="4" y="154" width="682" height="60" rx="4" fill="#f8fafc" stroke="#94a3b8" stroke-dasharray="3,2"/>
    <text x="14" y="166" font-size="7.3" font-weight="700" fill="#475569">LAYER 3 — THIN REPO CONFIGS (1 SMALL FILE PER REPO)</text>

    <!-- Arrows L2 -> L3 -->
    <line x1="88" y1="134" x2="88" y2="152" stroke="#1f5f7a" stroke-width="1.1" marker-end="url(#arr3)"/>
    <line x1="158" y1="134" x2="259" y2="152" stroke="#1f5f7a" stroke-width="1.1" marker-end="url(#arr3)"/>
    <line x1="330" y1="134" x2="430" y2="152" stroke="#1f5f7a" stroke-width="1.1" marker-end="url(#arr3)"/>
    <line x1="395" y1="134" x2="601" y2="152" stroke="#1f5f7a" stroke-width="1.1" marker-end="url(#arr3)"/>

    <rect x="12" y="172" width="156" height="36" rx="3" fill="#ffffff" stroke="#64748b"/>
    <text x="90" y="187" text-anchor="middle" font-size="8.4" font-weight="700" fill="#0f172a">EventX webapp</text>
    <text x="90" y="200" text-anchor="middle" font-size="7.3" fill="#475569">Jira EX-* • bb • CircleCI</text>

    <rect x="181" y="172" width="156" height="36" rx="3" fill="#ffffff" stroke="#64748b"/>
    <text x="259" y="187" text-anchor="middle" font-size="8.4" font-weight="700" fill="#0f172a">OneTrick oneTrickUI</text>
    <text x="259" y="200" text-anchor="middle" font-size="7.3" fill="#475569">YouTrack OT-* • gh • hash_port</text>

    <rect x="350" y="172" width="156" height="36" rx="3" fill="#ffffff" stroke="#64748b"/>
    <text x="428" y="187" text-anchor="middle" font-size="8.4" font-weight="700" fill="#0f172a">EventX backend</text>
    <text x="428" y="200" text-anchor="middle" font-size="7.3" fill="#475569">Jira EX-* • bb • MySQL/Docker</text>

    <rect x="519" y="172" width="159" height="36" rx="3" fill="#ffffff" stroke="#64748b"/>
    <text x="598" y="187" text-anchor="middle" font-size="8.4" font-weight="700" fill="#0f172a">OneTrick oneTrick</text>
    <text x="598" y="200" text-anchor="middle" font-size="7.3" fill="#475569">YouTrack OT-* • gh • Firestore</text>
  </svg>
  <div class="diagram-cap">Figure 3 — Three-layer scoping model: one shared engine, reusable stack archetypes, and thin per-repo configs.</div>
</div>

<p><strong>Pragmatic evolution:</strong> Today (2 products), having <code>eventx-ui-harness</code> and <code>onetrick-harness</code> share <code>harness_core.py</code> is totally fine. Once you add a 3rd or 4th repo, pull the shared <code>frontend</code> and <code>go-backend</code> logic into stack archetypes so projects stop drifting apart.</p>

<h2>B. Do You Still Need an IDE?</h2>
<p><strong>Yes.</strong> What changes isn't whether you need an IDE—it's <strong>what you use it for</strong> and how much of your day you spend in it. The IDE shifts from your <em>primary production floor</em> to your <em>diagnostic workbench and design studio</em>.</p>

<table>
  <thead>
    <tr><th style="width:46%;">Activity</th><th>Primary Tool</th></tr>
  </thead>
  <tbody>
    <tr><td>Routine, well-scoped tickets (CRUD, small UI tweaks, test backfills, PR reviews)</td><td>Tracker, terminal, Draft PR view, preview browser</td></tr>
    <tr><td>Stuck or escalated factory runs</td><td><strong>IDE</strong> — open the exact failed sibling worktree, set breakpoints, step through state</td></tr>
    <tr><td>Unfamiliar code, complex refactors, deep architecture design</td><td><strong>IDE</strong> — type navigation, call graphs, visual diffing, inline debugging</td></tr>
    <tr><td>Turning a repeat failure into a permanent fix</td><td>Factory config — add a hook, skill, or test rule so it doesn't recur</td></tr>
  </tbody>
</table>

<!-- ==================== SECTION 7 ==================== -->
<h1 class="section page-break"><span class="num">07</span>Audit of Your Current Setup</h1>

<p>
  You are <strong>much further along than average</strong>. Across <code>Configs</code>, EventX (<code>webapp</code>, <code>backend</code>), and OneTrick (<code>oneTrick</code>, <code>oneTrickUI</code>), you already have real Software Factory pieces running locally.
</p>

<h2>A. What Already Exists in <code>Configs</code></h2>

<table>
  <thead>
    <tr><th style="width:23%;">Component</th><th style="width:28%;">Path</th><th>What It Does</th></tr>
  </thead>
  <tbody>
    <tr><td><strong>Shared Skills Hub</strong></td><td><code>ai/skills/</code> (22+ skills) + <code>ai/setup-skills.sh</code></td><td>Syncs SOPs to <code>~/.agents/skills</code>; symlinks/copies to Claude, Codex, Pi, Copilot CLI, OpenCode, Antigravity, Junie; supports <code>ai/overrides/</code>.</td></tr>
    <tr><td><strong>EventX UI Harness</strong></td><td><code>mac/bin/eventx-ui-harness</code></td><td>State-machine CLI: <code>preflight → check → preview → browser → gate → handoff</code> (<code>webapp</code>, Jira <code>EX-*</code>, Bitbucket <code>bb</code>).</td></tr>
    <tr><td><strong>OneTrick Harness</strong></td><td><code>mac/bin/onetrick-harness</code></td><td>Full-stack CLI (<code>auto|backend|ui|fullstack</code>), YouTrack <code>OT-*</code>, <code>go vet</code>/<code>test -race</code>, OpenAPI sync, Chrome <code>/action/dev-login</code> checks.</td></tr>
    <tr><td><strong>Shared Core Engine</strong></td><td><code>mac/lib/harness_core.py</code></td><td>Tree fingerprinting, <code>combined_fingerprint</code>, deterministic ports, tethered processes, AeroXy Chrome gate, static hygiene regex scans.</td></tr>
    <tr><td><strong>PR Auto-Review Daemon</strong></td><td><code>mac/bin/pr-auto-review</code> + <code>mac/launchd/*.plist</code></td><td>Polls <code>gh</code> &amp; <code>bb</code> every <strong>5 min via <code>launchd</code></strong>; waits for CI; runs Codex + Agy in parallel in detached worktree; 3-pass budget; logs token &amp; timing metrics.</td></tr>
    <tr><td><strong>Dev Server Reaper</strong></td><td><code>mac/bin/clean-servers</code></td><td>Stops lingering frontend/Go dev servers across worktrees while sparing IDE language servers.</td></tr>
    <tr><td><strong>Worktrunk Config</strong></td><td><code>mac/worktrunk/config.toml</code></td><td>Sibling worktrees (<code>../&lt;repo&gt;.&lt;branch&gt;</code>), Haiku commit message generation, deterministic <code>hash_port</code>.</td></tr>
    <tr><td><strong>Factory Self-Tests</strong></td><td><code>mac/tests/test_harnesses.py</code>, <code>test_pr_auto_review.py</code></td><td>Automated unit tests verifying the harness and auto-review tooling itself.</td></tr>
  </tbody>
</table>

<h2>B. Highlights from Your Code</h2>

<p><strong>Deterministic gate invalidation</strong> (<code>mac/lib/harness_core.py</code>) — editing even one line after running checks forces re-verification:</p>
<pre><code>def git_tree_fingerprint(repo: Path) -> str: ...
def combined_fingerprint(repos: dict[str, Path]) -> str: ...
def evaluate_stage(state: dict[str, Any], stage: str, current_fingerprint: str) -> tuple[str, dict[str, Any] | None]: ...</code></pre>

<p><strong>Zero-token static hygiene enforcement</strong> (<code>mac/lib/harness_core.py</code>) — catches leaks and test anti-patterns deterministically:</p>
<pre><code>CONSOLE_LOG_RE   = re.compile(r"\bconsole\.log\s*\(")
SERVER_IMPORT_RE = re.compile(r&quot;&quot;&quot;from\s+['&quot;]~/\.server/&quot;&quot;&quot;)
DEV_MOCK_RE      = re.compile(r"\b(?:devMockScenario|DevMockBanner)\b")
FIRE_EVENT_RE    = re.compile(r"\bfireEvent\.[A-Za-z0-9_]+\s*\(")</code></pre>

<p><strong>Note on scheduling:</strong> No user <code>crontab</code> is active. Your active scheduler is macOS <code>launchd</code> via <code>com.shannortrotty.pr-auto-review.plist</code> (<code>StartInterval = 300</code>s), which is the right choice on macOS.</p>

<h2>C. What Was Found in EventX &amp; OneTrick Repos</h2>

<table>
  <thead>
    <tr><th style="width:19%;">Repo</th><th style="width:18%;">Hooks</th><th style="width:20%;">Worktree Config</th><th style="width:43%;">Agent Docs, Skills &amp; CI</th></tr>
  </thead>
  <tbody>
    <tr><td><strong>EventX <code>webapp</code></strong></td><td>None</td><td>None</td><td><code>AGENTS.md</code>, <code>CLAUDE.md → AGENTS.md</code>, <code>.circleci/config.yml</code></td></tr>
    <tr><td><strong>EventX <code>backend</code></strong></td><td>None</td><td>None</td><td><code>AGENTS.md</code>, <code>CLAUDE.md</code>, <code>.claude/settings.local.json</code>, 4 local skills (<code>deploy</code>, <code>dream</code>, <code>http-file</code>, <code>logging</code>), <code>.circleci/config.yml</code></td></tr>
    <tr><td><strong>OneTrick <code>oneTrick</code></strong></td><td>None</td><td>None</td><td><code>AGENTS.md</code>, <code>Makefile</code> (emulator, <code>test-e2e</code>, OpenAPI bundle), 6 GitHub workflows (<code>ci.yml</code>, preview deploy/reaper)</td></tr>
    <tr><td><strong>OneTrick <code>oneTrickUI</code></strong></td><td>None</td><td><code>.config/wt.toml</code> (<code>npm ci</code>, <code>stop-server</code>, <code>hash_port</code>)</td><td><code>AGENTS.md</code>, <code>openapi-ts.config.ts</code>, 5 GitHub workflows (<code>verify:server-bundle</code>, Vitest JUnit, <code>e2e</code>, previews)</td></tr>
    <tr><td><strong>Global Claude</strong></td><td><code>SessionStart</code>, <code>UserPromptSubmit</code></td><td>—</td><td><code>~/.claude/settings.json</code> currently runs <strong>only <code>caveman</code></strong> hooks—no guardrail/verification hooks yet.</td></tr>
  </tbody>
</table>

<!-- ==================== SECTION 8 ==================== -->
<h1 class="section"><span class="num">08</span>Gap Analysis &amp; Example Hooks</h1>

<div class="diagram-box">
  <svg viewBox="0 0 680 185" xmlns="http://www.w3.org/2000/svg">
    <text x="12" y="16" font-size="9" font-weight="700" fill="#0f172a">CURRENT LOCAL FACTORY MATURITY (ESTIMATED FROM INSPECTED REPOS)</text>
    <!-- Grid lines -->
    <g font-size="8.3" fill="#1e293b">
      <text x="12" y="40">Skills &amp; Cross-Agent Sync</text>
      <rect x="200" y="29" width="410" height="14" rx="2" fill="#e2e8f0"/>
      <rect x="200" y="29" width="380" height="14" rx="2" fill="#1f5f7a"/>
      <text x="618" y="40" font-weight="700" fill="#1f5f7a">93%</text>

      <text x="12" y="62">Harnesses &amp; Fingerprinting</text>
      <rect x="200" y="51" width="410" height="14" rx="2" fill="#e2e8f0"/>
      <rect x="200" y="51" width="348" height="14" rx="2" fill="#1f5f7a"/>
      <text x="618" y="62" font-weight="700" fill="#1f5f7a">85%</text>

      <text x="12" y="84">Automated PR Review Loop</text>
      <rect x="200" y="73" width="410" height="14" rx="2" fill="#e2e8f0"/>
      <rect x="200" y="73" width="356" height="14" rx="2" fill="#1f5f7a"/>
      <text x="618" y="84" font-weight="700" fill="#1f5f7a">87%</text>

      <text x="12" y="106">Worktree / Contract Setup</text>
      <rect x="200" y="95" width="410" height="14" rx="2" fill="#e2e8f0"/>
      <rect x="200" y="95" width="235" height="14" rx="2" fill="#64748b"/>
      <text x="618" y="106" font-weight="700" fill="#475569">57%</text>

      <text x="12" y="128">Metrics &amp; Meta-Loop</text>
      <rect x="200" y="117" width="410" height="14" rx="2" fill="#e2e8f0"/>
      <rect x="200" y="117" width="125" height="14" rx="2" fill="#b45309"/>
      <text x="618" y="128" font-weight="700" fill="#9a5b13">30%</text>

      <text x="12" y="150">Risk Policy &amp; Intake Worker</text>
      <rect x="200" y="139" width="410" height="14" rx="2" fill="#e2e8f0"/>
      <rect x="200" y="139" width="82" height="14" rx="2" fill="#b45309"/>
      <text x="618" y="150" font-weight="700" fill="#9a5b13">20%</text>

      <text x="12" y="172">Hooks &amp; Holdout Oracles</text>
      <rect x="200" y="161" width="410" height="14" rx="2" fill="#e2e8f0"/>
      <rect x="200" y="161" width="38" height="14" rx="2" fill="#b91c1c"/>
      <text x="618" y="172" font-weight="700" fill="#b91c1c">9%</text>
    </g>
  </svg>
  <div class="diagram-cap">Figure 4 — Relative completeness across Software Factory dimensions based on the live repo audit.</div>
</div>

<table>
  <thead>
    <tr><th style="width:4%;">#</th><th style="width:24%;">Gap Area</th><th style="width:28%;">Current State</th><th style="width:33%;">Missing Piece / Risk</th><th style="width:11%;">Priority</th></tr>
  </thead>
  <tbody>
    <tr><td>1</td><td><strong>Deterministic Hooks</strong></td><td>Only <code>caveman</code> hooks globally; no <code>.githooks</code>/<code>.husky</code></td><td>Checks only run when invoked—nothing blocks editing secrets/generated files or pushing without <code>harness gate</code></td><td><span class="badge b-high">High</span></td></tr>
    <tr><td>2</td><td><strong>Holdout Verification</strong></td><td>Tests live inside the same worktree as edits</td><td>An agent in a loop can weaken assertions or skip tests to turn checks green</td><td><span class="badge b-high">High</span></td></tr>
    <tr><td>3</td><td><strong>Credential Boundary</strong></td><td>Runs directly on host OS (bot app supported in PR reviewer)</td><td>Unattended <em>coding</em> agents expose SSH keys/cloud CLIs unless scoped or containerized</td><td><span class="badge b-high">High*</span></td></tr>
    <tr><td>4</td><td><strong>Auto Ticket Intake</strong></td><td>PR <em>review</em> is automated; <em>coding</em> is manual trigger</td><td>No poller for <code>agent-ready</code> labels with concurrency cap &amp; Draft PR output</td><td><span class="badge b-med">Med</span></td></tr>
    <tr><td>5</td><td><strong>Risk-Tiered Policy</strong></td><td>All paths treated alike</td><td>No declarative glob rules forcing human sign-off on auth, billing, migrations</td><td><span class="badge b-med">Med</span></td></tr>
    <tr><td>6</td><td><strong>Metrics / Meta-Loop</strong></td><td>Text log lines in <code>launchd.log</code></td><td>No SQLite/JSONL aggregation of pass rate, flakiness, top failure modes, cost/PR</td><td><span class="badge b-med">Med</span></td></tr>
    <tr><td>7</td><td><strong>Loop Budget Caps</strong></td><td>Present in <code>pr-auto-review</code> only</td><td>General implementation runs lack uniform max-iteration, timeout, and spend caps</td><td><span class="badge b-med">Med</span></td></tr>
    <tr><td>8</td><td><strong>EventX Parity</strong></td><td><code>oneTrickUI</code> has <code>wt.toml</code> &amp; <code>openapi-ts</code></td><td><code>webapp</code> &amp; <code>backend</code> lack <code>.config/wt.toml</code> &amp; automated contract drift check</td><td><span class="badge b-low">Low–Med</span></td></tr>
    <tr><td>9</td><td><strong>Team Packaging</strong></td><td>Personal paths in <code>Configs/mac/bin/</code></td><td>Hardcoded <code>/opt/homebrew/bin</code> &amp; <code>~/Documents/projects</code> block easy teammate install</td><td><span class="badge b-low">Low</span></td></tr>
  </tbody>
</table>
<p class="small-muted" style="margin-top:-6pt;">*High priority <em>before</em> turning on unattended coding agents; lower while runs remain interactive.</p>

<h2>Three High-Leverage Hooks You Can Drop In Immediately</h2>

<pre><code># 1. Agent PreToolUse hook — block edits to secrets, generated code, and future holdout specs
#!/usr/bin/env bash
FILE=$(jq -r '.tool_input.file_path // empty')
case "$FILE" in
  *.env*|*credentials*|*holdout-tests/*|*openapi/generated/*)
    echo "Blocked: $FILE is protected by factory policy." &gt;&amp;2
    exit 2 ;;
esac</code></pre>

<pre><code># 2. Agent PostToolUse hook — sub-second auto-format on the single touched file
#!/usr/bin/env bash
FILE=$(jq -r '.tool_input.file_path // empty')
[[ "$FILE" == *.go ]] &amp;&amp; gofmt -w "$FILE"
[[ "$FILE" == *.ts || "$FILE" == *.tsx ]] &amp;&amp; npx prettier --write "$FILE" 2&gt;/dev/null || true</code></pre>

<pre><code># 3. Git pre-push hook (.githooks/pre-push via git config core.hooksPath .githooks)
#!/usr/bin/env bash
if command -v eventx-ui-harness &gt;/dev/null 2&gt;&amp;1; then
  eventx-ui-harness gate || exit 1
fi</code></pre>

<!-- ==================== SECTION 9 ==================== -->
<h1 class="section"><span class="num">09</span>Recommended Incremental Roadmap</h1>

<table>
  <thead>
    <tr><th style="width:12%;">Phase</th><th style="width:14%;">Effort</th><th>Concrete Deliverables</th></tr>
  </thead>
  <tbody>
    <tr><td><strong>Phase 1</strong><br>Hooks</td><td>1–2 hrs</td><td>Add <code>PreToolUse</code> protected-path hook; add <code>pre-push</code> hook calling <code>eventx-ui-harness gate</code> / <code>onetrick-harness gate</code>; add <code>.config/wt.toml</code> to <code>webapp</code> and <code>backend</code> to match <code>oneTrickUI</code>.</td></tr>
    <tr><td><strong>Phase 2</strong><br>Policy + Data</td><td>½ day</td><td>Append every <code>pr-auto-review</code> and <code>*-harness</code> run to one <code>~/.local/state/factory/runs.jsonl</code> (or SQLite). Add a declarative <code>risk-policy.yaml</code> flagging <code>auth/**</code>, <code>migrations/**</code>, <code>billing/**</code>, and CI workflows.</td></tr>
    <tr><td><strong>Phase 3</strong><br>Oracle + Spec</td><td>1–2 days</td><td>Create one small external holdout test suite for a critical flow outside the app worktree. Add an OpenAPI breaking-change check inside <code>onetrick-harness check</code>.</td></tr>
    <tr><td><strong>Phase 4</strong><br>Intake Loop</td><td>After 1–3</td><td>Mirror <code>pr-auto-review</code>'s <code>launchd</code> pattern with a <code>ticket-worker</code> polling <strong>one</strong> label (<code>factory-ready</code>) for small low-risk tickets only: concurrency <code>1</code>, hard timeout/budget, bot token, <strong>Draft PR only</strong>.</td></tr>
    <tr><td><strong>Phase 5</strong><br>Team Pack</td><td>On demand</td><td>When a second dev adopts it, extract <code>harness_core.py</code> + runner CLI into a clean installable repo; replace hardcoded paths with config discovery. Keep app-repo configs thin.</td></tr>
  </tbody>
</table>

<!-- ==================== SECTION 10: Q&A WORKSHEET ==================== -->
<h1 class="section page-break"><span class="num">10</span>Q&amp;A &amp; Decision Worksheet</h1>
<p class="small-muted" style="margin-bottom:8pt;">Circle options, fill blanks, and annotate margins directly on your reMarkable Paper Pro.</p>

<div class="q-block">
  <div class="q-title"><span>Q1.</span> Which workflow should the factory optimize first? (Circle or rank 1–3)</div>
  <ul class="chk-list">
    <li><span class="chk"></span> Repetitive small bugfixes &amp; UI tweaks</li>
    <li><span class="chk"></span> Test backfills &amp; E2E coverage</li>
    <li><span class="chk"></span> Linked FE + BE feature slices (contract-first)</li>
    <li><span class="chk"></span> Automated PR review &amp; follow-up fixes (building on <code>pr-auto-review</code>)</li>
    <li><span class="chk"></span> Enterprise standardization across teammates</li>
  </ul>
  <div class="line-area"><div class="rule"></div><div class="rule"></div></div>
</div>

<div class="q-block">
  <div class="q-title"><span>Q2.</span> Where should we pilot the next phase?</div>
  <ul class="chk-list">
    <li><span class="chk"></span> <strong>OneTrick</strong> (<code>oneTrick</code> + <code>oneTrickUI</code>) — GitHub, OpenAPI + <code>wt.toml</code> already in place</li>
    <li><span class="chk"></span> <strong>EventX</strong> (<code>webapp</code> + <code>backend</code>) — enterprise Bitbucket / CircleCI / Jira context</li>
    <li><span class="chk"></span> <strong>Both</strong> — shared engine in <code>Configs</code>, thin config per repo</li>
  </ul>
  <div class="line-area"><div class="rule"></div><div class="rule"></div></div>
</div>

<div class="q-block">
  <div class="q-title"><span>Q3.</span> Security &amp; Blast Radius — What is strictly off-limits for agents?</div>
  <p style="font-size:8.6pt;color:#475569;margin-bottom:2pt;">List paths, commands, environments, or ticket types that must always pause for human approval or be blocked by hooks:</p>
  <div class="line-area"><div class="rule"></div><div class="rule"></div><div class="rule"></div></div>
</div>

<div class="q-block">
  <div class="q-title"><span>Q4.</span> Local Budget, Time &amp; Concurrency Comfort Limits</div>
  <p style="font-size:9.1pt; line-height:2.05; margin:4pt 0 2pt 0;">
    Max parallel local worktrees: <span class="blank-line"></span> &nbsp;&nbsp;
    Max runtime per task: <span class="blank-line"></span> min<br>
    Max loop retries before escalating: <span class="blank-line"></span> &nbsp;&nbsp;
    Max daily / per-PR AI spend: $<span class="blank-line"></span>
  </p>
</div>

<div class="q-block">
  <div class="q-title"><span>Q5.</span> Separate Repo Decision — When should pieces leave <code>Configs</code>?</div>
  <ul class="chk-list">
    <li><span class="chk"></span> Keep everything in <code>Configs</code> for now (solo / fastest iteration)</li>
    <li><span class="chk"></span> Split out a dedicated <code>holdout-evals</code> repo only (for tamper resistance)</li>
    <li><span class="chk"></span> Extract a shared <code>factory-cli</code> repo once 2+ devs/teams adopt it</li>
  </ul>
  <div class="line-area"><div class="rule"></div><div class="rule"></div></div>
</div>

<div class="q-block">
  <div class="q-title"><span>Q6.</span> Stack Archetypes — When to generalize beyond repo-specific harnesses?</div>
  <ul class="chk-list">
    <li><span class="chk"></span> Keep <code>eventx-ui-harness</code> and <code>onetrick-harness</code> separate for now (shared core is enough)</li>
    <li><span class="chk"></span> Extract <code>frontend</code> + <code>go-backend</code> stack templates once a 3rd repo is added</li>
    <li><span class="chk"></span> Standardize on a thin <code>.factory.toml</code> / <code>.factory.yaml</code> file per repo now</li>
  </ul>
  <div class="line-area"><div class="rule"></div></div>
</div>

<div class="q-block">
  <div class="q-title"><span>Q7.</span> Open Questions / Topics to Expand in the Next Revision</div>
  <div class="line-area"><div class="rule"></div><div class="rule"></div><div class="rule"></div></div>
</div>

<!-- ==================== SECTION 11: FREEFORM NOTES ==================== -->
<h1 class="section page-break"><span class="num">11</span>Notes &amp; Architecture Sketches</h1>
<p class="small-muted" style="margin-bottom:4pt;">Freeform page for diagrams, hook ideas, ticket ideas, or follow-up questions for the next edit of <code>README.md</code>.</p>
<div class="notes-grid">
  <div class="rule"></div><div class="rule"></div><div class="rule"></div><div class="rule"></div>
  <div class="rule"></div><div class="rule"></div><div class="rule"></div><div class="rule"></div>
  <div class="rule"></div><div class="rule"></div><div class="rule"></div><div class="rule"></div>
  <div class="rule"></div><div class="rule"></div><div class="rule"></div><div class="rule"></div>
  <div class="rule"></div><div class="rule"></div><div class="rule"></div><div class="rule"></div>
  <div class="rule"></div><div class="rule"></div><div class="rule"></div><div class="rule"></div>
</div>

</body>
</html>
"""


def main() -> None:
    if not CHROME.exists():
        raise SystemExit(f"Google Chrome not found at {CHROME}")

    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tmp:
        tmp.write(HTML)
        html_path = Path(tmp.name)

    try:
        cmd = [
            str(CHROME),
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={PDF_PATH}",
            html_path.as_uri(),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0 or not PDF_PATH.exists():
            raise SystemExit(f"Chrome PDF export failed ({res.returncode}): {res.stderr}")
        size_kb = PDF_PATH.stat().st_size / 1024
        print(f"Generated {PDF_PATH} ({size_kb:.1f} KB)")
    finally:
        html_path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
