"use strict";

const liveStatus = document.getElementById("live-status");
const events = new EventSource("/events");
const disclosureStates = new Map();
let refreshPending = false;
let refreshing = false;
let retryTimer;

function showStatus(text, connected) {
  liveStatus.hidden = false;
  liveStatus.textContent = text;
  liveStatus.classList.toggle("connected", connected);
}

function focusKey(element) {
  if (element.matches("summary")) return element.parentElement.dataset.disclosure;
  if (element.matches("a")) return element.getAttribute("href");
  if (element.matches("button")) return element.form?.getAttribute("action");
  return null;
}

function updatePanels(nextPage) {
  for (const panel of document.querySelectorAll("[data-live-panel]")) {
    const replacement = nextPage.getElementById(panel.id);
    if (!replacement) continue;

    for (const details of panel.querySelectorAll("[data-disclosure]")) {
      disclosureStates.set(details.dataset.disclosure, details.open);
    }
    for (const details of replacement.querySelectorAll("[data-disclosure]")) {
      if (disclosureStates.has(details.dataset.disclosure)) {
        details.open = disclosureStates.get(details.dataset.disclosure);
      }
    }
    const graphLayer = replacement.querySelector("[data-pipeline-canvas]");
    if (graphLayer) {
      const comparable = panel.cloneNode(true);
      comparable.querySelector("[data-pipeline-canvas]").replaceWith(graphLayer.cloneNode());
      if (comparable.isEqualNode(replacement)) continue;
    } else if (panel.isEqualNode(replacement)) {
      continue;
    }

    const focused = document.activeElement;
    const key = panel.contains(focused) ? focusKey(focused) : null;
    panel.replaceWith(replacement);
    if (key) {
      const focusTarget = Array.from(replacement.querySelectorAll("summary, a, button"))
        .find((element) => element.tagName === focused.tagName && focusKey(element) === key);
      focusTarget?.focus({ preventScroll: true });
    }
  }
}

async function refreshPanels() {
  refreshPending = true;
  if (refreshing) return;
  refreshing = true;
  clearTimeout(retryTimer);
  try {
    while (refreshPending) {
      refreshPending = false;
      const response = await fetch(location.pathname + location.search, { cache: "no-store" });
      if (!response.ok) throw new Error("Snapshot refresh failed");
      const nextPage = new DOMParser().parseFromString(await response.text(), "text/html");
      updatePanels(nextPage);
      if (events.readyState === EventSource.OPEN) showStatus("Live", true);
    }
  } catch {
    showStatus("Reconnecting", false);
    retryTimer = setTimeout(refreshPanels, 3000);
  } finally {
    refreshing = false;
  }
}

showStatus("Connecting", false);
events.addEventListener("snapshots", refreshPanels);
events.addEventListener("error", () => showStatus("Reconnecting", false));

document.addEventListener("submit", (event) => {
  const form = event.target;
  if (!(form instanceof HTMLFormElement)) return;
  const action = form.getAttribute("action");
  if (action !== "/flags/toggle" && action !== "/flags/refresh") return;
  const panel = form.closest("#feature-flags");
  const button = form.querySelector("button[type='submit']");
  if (button) {
    const label = button.textContent.trim();
    if (action === "/flags/refresh") button.textContent = "Refreshing…";
    else if (label === "Enable") button.textContent = "Enabling…";
    else if (label === "Disable") button.textContent = "Disabling…";
  }
  panel?.setAttribute("aria-busy", "true");
  for (const btn of (panel || form).querySelectorAll("button[type='submit']")) {
    btn.disabled = true;
  }
});

document.addEventListener("click", (event) => {
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) return;
  const link = event.target instanceof Element ? event.target.closest(".pipeline-step, .pipeline-heading a") : null;
  if (!(link instanceof HTMLAnchorElement)) return;
  event.preventDefault();
  history.pushState(null, "", link.href);
  refreshPanels();
});

window.addEventListener("popstate", refreshPanels);

function fmtCountdown(seconds) {
  if (seconds <= 0) return "due now";
  if (seconds < 60) return `next in ${seconds}s`;
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  if (mins < 60) return secs ? `next in ${mins}m ${String(secs).padStart(2, "0")}s` : `next in ${mins}m`;
  const hours = Math.floor(mins / 60);
  return `next in ${hours}h ${String(mins % 60).padStart(2, "0")}m`;
}

function tickCountdowns() {
  const nowSec = Math.floor(Date.now() / 1000);
  for (const el of document.querySelectorAll("[data-next-ts]")) {
    const target = Number(el.dataset.nextTs);
    if (Number.isFinite(target)) el.textContent = fmtCountdown(target - nowSec);
  }
}

tickCountdowns();
setInterval(tickCountdowns, 1000);
