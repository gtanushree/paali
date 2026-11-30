// The supervisor console: what the incoming shift has not heard, who is being called, and
// each note in full (recording, fields, every language it was rendered in, every check).

import { ApiError, Plant, h, toast } from "./api.js";

const $ = (id) => document.getElementById(id);
const LANGUAGE = { hi: "Hindi", ta: "Tamil", en: "English" };
const ROLE = { supervisor: "supervisor", plant_head: "plant head" };

const app = { plant: null, floor: null, now: null, selected: null, tab: "now", busy: false, editing: false };

async function main() {
  try {
    app.plant = await Plant.open();
  } catch (error) {
    $("waiting").replaceChildren(h("div", { class: "empty" }, "The demo server is not reachable right now."));
    console.error(error);
    return;
  }
  for (const link of document.querySelectorAll("[data-tab]")) {
    link.addEventListener("click", (event) => {
      event.preventDefault();
      showTab(link.dataset.tab);
    });
  }
  showTab(location.hash.replace("#", "") || "now");
  await refresh();
  setInterval(refresh, 3000);
}

function showTab(tab) {
  app.tab = ["now", "machines", "audit"].includes(tab) ? tab : "now";
  for (const link of document.querySelectorAll("[data-tab]")) {
    if (link.dataset.tab === app.tab) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  for (const name of ["now", "machines", "audit"]) $(`tab-${name}`).hidden = name !== app.tab;
  history.replaceState(null, "", `#${app.tab}`);
  if (app.tab === "audit") renderAudit();
  if (app.tab === "machines") renderMachines();
}

async function refresh() {
  if (app.busy) return;
  app.busy = true;
  try {
    [app.floor, app.now] = await Promise.all([app.plant.get("floor"), app.plant.get("now")]);
    renderHeader();
    renderNow();
    if (app.tab === "machines") renderMachines();
    // Don't redraw the note while someone is typing in it.
    if (app.selected && !app.editing) await renderDetail(app.selected, { quiet: true });
  } catch (error) {
    console.warn("refresh failed", error);
  } finally {
    app.busy = false;
  }
}

const supervisor = () => app.floor.people.find((p) => p.role === "supervisor");
const machineOf = (id) => app.floor.machines.find((m) => m.machine_id === id);
const no = (m) => String(m.number).padStart(2, "0");

function renderHeader() {
  $("clock-time").textContent = app.floor.clock.local.slice(0, 5);
  const boss = supervisor();
  $("who").textContent = `Shift ${app.now.shift}${boss ? ` · ${boss.name}` : ""}`;
}

// --- now ---------------------------------------------------------------------------

function renderNow() {
  const { now } = app;
  const heard = now.waiting.filter((w) => w.acknowledged || w.taken).length;
  $("now-title").textContent = `Safety notes for Shift ${now.shift}`;
  $("now-sub").textContent = now.waiting.length
    ? `${heard} of ${now.waiting.length} heard · window ${now.window_closed ? "closed" : "closes"} ${now.deadline_local}`
    : `Nothing for Shift ${now.shift} to hear · window ${now.window_closed ? "closed" : "closes"} ${now.deadline_local}`;
  $("waiting").replaceChildren(
    ...(now.waiting.length ? now.waiting.map(waitingItem) : [h("div", { class: "empty" }, "No open safety notes.")]),
  );
  const breaches = $("breaches");
  breaches.hidden = now.breaches.length === 0;
  breaches.textContent = now.breaches.length
    ? `${now.breaches.length} safety note(s) neither heard nor being escalated. Check the ladder has people on it.`
    : "";
  const m = now.measures;
  const stat = (value, label) => h("div", {}, h("dt", {}, label), h("dd", {}, value));
  $("stats").replaceChildren(
    stat(m.safety_notes_due ? `${m.acknowledged_in_window}/${m.safety_notes_due}` : "–", "Heard within 15 min"),
    stat(String(m.never_acknowledged_never_escalated), "Never heard, never escalated"),
    stat(m.median_handover_seconds === null ? "–" : `${Math.round(m.median_handover_seconds)} s`, "Median handover"),
    stat(String(m.repeat_faults_7d), "Repeat faults"),
  );
}

function waitingItem(item) {
  const open = !item.acknowledged && !item.taken;
  const alert = open && app.now.window_closed;
  const title = [item.problem, item.limit].filter(Boolean).join(", ");
  const head = h(
    "span",
    { class: "item-head" },
    h("span", { class: "item-no", style: open ? "" : "color:var(--muted)" }, String(item.machine.number).padStart(2, "0")),
    h("span", { style: open ? "font-weight:500" : "" }, `${item.machine.name} · ${title}`),
    open
      ? h("span", { class: "item-flag" }, alert ? "Not heard" : `Hear by ${app.now.deadline_local}`)
      : h("span", { class: "item-meta" }, heardLine(item)),
  );
  const body = [head];
  if (alert) {
    body.push(ladder(item));
    body.push(
      h(
        "span",
        { class: "row is-compact" },
        h("button", { class: "btn btn-primary", type: "button", onclick: (e) => act(e, item.issue_id, "take") }, "I'll take it"),
        briefedButton(item),
      ),
    );
  }
  return h(
    "div",
    {
      class: `item${alert ? " is-alert" : ""}`,
      role: "button",
      tabindex: "0",
      "aria-current": app.selected === item.issue_id ? "true" : "false",
      onclick: () => renderDetail(item.issue_id),
      onkeydown: (e) => (e.key === "Enter" ? renderDetail(item.issue_id) : null),
    },
    body,
  );
}

function heardLine(item) {
  if (item.taken) return `Taken by ${item.taken.by} · ${item.taken.at}`;
  const a = item.acknowledged;
  const how = a.method === "teach_back" ? " · said limit back" : a.method === "console" ? " · briefed in person" : "";
  return `${a.by.split(" ")[0]} · ${a.at}${how}`;
}

function ladder(item) {
  const steps = [];
  for (const rung of item.ladder) {
    const who = rung.person ? `${rung.person}${rung.role === "plant_head" ? ", plant head" : ""}` : `No ${ROLE[rung.role] ?? rung.role} on shift`;
    if (rung.calls.length === 0) {
      steps.push(h("li", {}, h("span", { class: "muted" }, rung.at), h("span", {}, who)));
    }
    for (const call of rung.calls) {
      const ringing = call.outcome === null;
      const outcome = { no_answer: "no answer", busy: "busy", failed: "call failed", answered: "answered", refused_by_policy: "not allowed to dial" }[call.outcome];
      steps.push(
        h(
          "li",
          { class: ringing ? "is-now" : "is-done" },
          h("span", { class: "muted" }, call.placed),
          h("span", {}, ringing ? `Calling ${who}` : `${who} · ${outcome}`),
        ),
      );
    }
  }
  return h("ol", { class: "ladder", "aria-label": "Escalation" }, steps);
}

async function act(event, issueId, verb, extra = {}) {
  event.stopPropagation();
  const boss = supervisor();
  if (!boss) return toast("No supervisor is registered for this plant.");
  try {
    await app.plant.post(`issues/${issueId}/${verb}`, { by: boss.person_id, ...extra });
    await refresh();
    await renderDetail(issueId);
  } catch (error) {
    toast(error instanceof ApiError ? error.message : "That did not go through.");
  }
}

function rostered(item) {
  const machine = machineOf(item.machine_id);
  return app.floor.people.filter(
    (p) => p.role === "operator" && p.shifts.includes(app.now.shift) && (!p.lines.length || p.lines.includes(machine.line_id)),
  );
}

// Names the operator it will record, so the audit trail says exactly who was briefed.
function briefedButton(item) {
  const person = rostered(item)[0];
  if (!person) return null;
  return h(
    "button",
    {
      class: "btn",
      type: "button",
      onclick: (e) => act(e, item.issue_id, "acknowledge", { person_id: person.person_id, reason: `briefed ${person.name} in person` }),
    },
    `Briefed ${person.name.split(" ")[0]} in person`,
  );
}

// --- detail ------------------------------------------------------------------------

async function renderDetail(issueId, { quiet = false } = {}) {
  app.selected = issueId;
  let issue;
  try {
    issue = await app.plant.get(`issues/${issueId}`);
  } catch (error) {
    if (!quiet) toast("Could not open that note.");
    return;
  }
  const note = issue.notes[0];
  const head = h(
    "div",
    { class: "panel-head", style: "flex-direction:column;align-items:flex-start;gap:4px" },
    h("span", { class: "label" }, `${String(issue.machine.number).padStart(2, "0")} ${issue.machine.name} · ${note.by} · ${note.local}`),
    h("span", { style: "font-size:18px;font-weight:600" }, capital(issue.problem ?? "Note")),
  );
  const said = h(
    "div",
    { style: "display:flex;align-items:center;gap:12px" },
    note.audio.length
      ? h(
          "button",
          { class: "play", type: "button", "aria-label": "Play the recording", onclick: () => play(note.audio[0]) },
          svgPlay(),
        )
      : null,
    h("span", { lang: note.language, class: note.language === "ta" ? "lang-ta" : "", style: "font-size:14px;color:var(--text-2)" }, note.transcript.join(" ")),
  );
  const f = note.fields;
  const rows = [
    ["Action", f.action],
    ["State", f.state],
    ["Limit", f.limit],
    ["Pending", f.pending],
    ["Permit", f.permit_no],
  ].filter(([, v]) => v);
  const fields = h(
    "dl",
    { class: "fields", style: "grid-template-columns:110px minmax(0,1fr)" },
    rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, capital(v))]),
    h("dt", {}, "Class"),
    h(
      "dd",
      { style: issue.class === "safety_critical" ? "color:var(--safety-text)" : issue.class === "pending" ? "color:var(--pending)" : "" },
      `${{ safety_critical: "Safety", pending: "Pending", info: "Information" }[issue.class]}${f.hazards.length ? ` · ${f.hazards.join(", ")}` : ""}`,
    ),
  );
  const renderings = Object.entries(note.renderings)
    .filter(([lang]) => lang !== note.language && lang !== "en")
    .map(([lang, r]) =>
      h(
        "div",
        { style: "display:flex;flex-direction:column;gap:6px;padding-top:16px;border-top:1px solid var(--line)" },
        h("span", { class: "label" }, `${LANGUAGE[lang] ?? lang}, as the next shift hears it`),
        h("span", { lang, class: lang === "ta" ? "lang-ta" : "", style: "font-size:14px;color:var(--text-2)" }, r.text),
      ),
    );
  const checks = h("ul", { class: "checks" }, checkLines(issue, note));
  const actions = h(
    "div",
    { class: "row is-compact" },
    issue.status !== "closed"
      ? h("button", { class: "btn", type: "button", style: "flex:0 0 auto", onclick: (e) => closeIssue(e, issue) }, "Close issue")
      : h("span", { class: "label" }, "Closed"),
  );
  $("detail").replaceChildren(head, h("div", { class: "panel-body", style: "gap:20px" }, said, fields, ...renderings, checks, actions));
  if (app.tab === "now") renderNow();
}

function checkLines(issue, note) {
  const lines = [];
  lines.push(
    h("li", {}, note.confirmed ? `Confirmed at read-back${note.corrections ? `, ${note.corrections} correction(s)` : ", no corrections"}` : "Saved for review: not confirmed at read-back"),
  );
  if (note.review) {
    lines.push(
      h(
        "li",
        { class: note.review.verdict === "verified" ? "" : "is-flag" },
        note.review.verdict === "verified" ? "Checked after the call: matches the recording" : `Needs review: ${note.review.problems.join("; ") || note.review.summary}`,
      ),
    );
  } else {
    lines.push(h("li", {}, "After-call check pending"));
  }
  for (const [lang, r] of Object.entries(note.renderings)) {
    if (r.method !== "template+translate") continue;
    const ok = r.glossary_ok && r.review !== "needs_review";
    const what = r.review === null ? "glossary checked, review pending" : ok ? "meaning kept" : "may change the meaning";
    lines.push(h("li", { class: ok ? "" : "is-flag" }, `${LANGUAGE[lang] ?? lang} translation: ${what}`));
  }
  if (issue.carried_forward.length) {
    const last = issue.carried_forward.at(-1);
    lines.push(h("li", {}, `Carried forward by ${last.by} at ${last.at}`));
  }
  if (issue.resolved) lines.push(h("li", {}, `Marked fixed by ${issue.resolved.by}${issue.resolved.how ? `: ${issue.resolved.how}` : ""}`));
  return lines;
}

function closeIssue(event, issue) {
  event.stopPropagation();
  const panel = event.target.closest(".row");
  const input = h("input", {
    type: "text",
    class: "input",
    placeholder: "What was done (required)",
    "aria-label": "How it was closed",
  });
  app.editing = true;
  const confirm = h(
    "button",
    {
      class: "btn btn-primary",
      type: "button",
      onclick: (e) => {
        if (!input.value.trim()) return input.focus();
        app.editing = false;
        act(e, issue.issue_id, "close", { reason: input.value.trim() });
      },
    },
    "Close",
  );
  panel.replaceChildren(input, confirm);
  input.focus();
}

async function play(digest) {
  try {
    const url = await app.plant.audio(digest);
    new Audio(url).play();
  } catch {
    toast("That recording is not available.");
  }
}

// --- machines and audit ------------------------------------------------------------

async function renderMachines() {
  if (!app.floor) return;
  const items = app.floor.machines.map((m) => {
    const top = m.issues[0];
    return h(
      "div",
      {
        class: "item",
        role: "button",
        tabindex: "0",
        onclick: () => (top ? renderDetail(top.issue_id) : toast("No open issues on this machine.")),
      },
      h(
        "span",
        { class: "item-head" },
        h("span", { class: "item-no" }, no(m)),
        h("span", {}, m.name.en),
        h("span", { class: "item-meta" }, top ? `${m.issues.length} open · ${top.problem ?? ""}` : "No open issues"),
      ),
    );
  });
  $("machines").replaceChildren(...items);
}

async function renderAudit() {
  const result = await app.plant.get("verify").catch(() => null);
  if (!result) return;
  $("audit").replaceChildren(
    h("span", {}, result.intact ? "The record's hash chain is intact." : `The chain breaks at event ${result.first_broken}.`),
    h("span", { class: "muted", style: "font-size:13px" }, `${result.events} events. Every note, acknowledgement and call is appended and hash-chained; nothing is edited.`),
    h("span", { style: "font-size:13px;color:var(--text-2);word-break:break-all" }, `Head ${app.now?.chain.head ?? ""}`),
  );
}

function capital(text) {
  return text ? text[0].toUpperCase() + text.slice(1) : text;
}

function svgPlay() {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("width", "14");
  svg.setAttribute("height", "14");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", "M7 4l13 8-13 8z");
  path.setAttribute("fill", "currentColor");
  svg.append(path);
  return svg;
}

main();
