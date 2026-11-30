// The live demo plant: a shift timeline, a guided three-step rail, the operator's phone, the
// shop floor with its record, and the supervisor's phone, all on one screen.

import { Plant, h, server, toast } from "./api.js";
import { VoiceSession, ringOnce } from "./voice.js";

const $ = (id) => document.getElementById(id);
const ROLES = {
  ramesh: { flow: "handover", person: "ramesh", name: "Ramesh", label: "Handover" },
  selvi: { flow: "briefing", person: "selvi", name: "Selvi", label: "Hearing the notes" },
};
const LANGUAGE = { hi: "Hindi", ta: "Tamil", en: "English" };
const STEP_LINE = {
  hi: { text: "बेयरिंग गरम हो रहा है, टेम्परेरी ग्रीस डाली है, साठ से ऊपर मत चलाना।", lang: "hi" },
  en: { text: "The bearing is overheating, I put temporary grease, don't run it above sixty percent.", lang: "en" },
};

const app = {
  plant: null,
  floor: null,
  now: null,
  record: null,
  seen: new Set(),
  role: "ramesh",
  speak: "hi",
  noise: 0,
  op: null, // operator voice session
  sup: null, // supervisor call session
  opMachine: null,
  ringingId: null,
  busy: false,
  step: 0,
};

async function main() {
  try {
    app.plant = await Plant.open();
  } catch (error) {
    $("plant").textContent = error.status === 429 ? "Too many demo plants from this network; try again in a while." : "The demo server is not reachable right now.";
    console.error(error);
    return;
  }
  bind();
  renderSupervisor();
  await refresh();
  setInterval(refresh, 2000);
  const status = await server().catch(() => null);
  if (status && !status.voice) toast(status.voice_off, 12000);
}

// --- events --------------------------------------------------------------------

function bind() {
  for (const button of $("roles").querySelectorAll("button")) {
    button.addEventListener("click", () => setRole(button.dataset.role));
  }
  for (const button of $("speak-as").querySelectorAll("button")) {
    button.addEventListener("click", () => {
      app.speak = button.dataset.lang;
      press($("speak-as"), button);
      const line = STEP_LINE[app.speak];
      $("say-1").replaceChildren(h("q", { lang: line.lang }, line.text));
    });
  }
  for (const button of $("noise").querySelectorAll("button")) {
    button.addEventListener("click", () => {
      app.noise = Number(button.dataset.level);
      press($("noise"), button);
      app.op?.setNoise(app.noise);
      app.sup?.setNoise(app.noise);
    });
  }
  const ptt = $("ptt");
  let releasing = false;
  const down = async (event) => {
    event.preventDefault();
    if (!app.op?.ready || ptt.disabled) return;
    const started = app.op.press();
    if (!started) return;
    ptt.setAttribute("aria-pressed", "true");
    ptt.textContent = "…";
    await started;
    if (ptt.getAttribute("aria-pressed") === "true") ptt.textContent = "Listening · release when done";
  };
  const up = async () => {
    if (ptt.getAttribute("aria-pressed") !== "true" || releasing) return;
    releasing = true;
    ptt.setAttribute("aria-pressed", "false");
    ptt.textContent = "Hold to talk";
    const spoke = await app.op?.release();
    if (spoke === false) toast("Hold the button while you speak, then let go.");
    releasing = false;
  };
  ptt.addEventListener("pointerdown", down);
  ptt.addEventListener("pointerup", up);
  ptt.addEventListener("pointercancel", up);
  ptt.addEventListener("pointerleave", up);
  document.addEventListener("keydown", (event) => {
    if (event.code === "Space" && !event.repeat && app.op && event.target === document.body) down(event);
  });
  document.addEventListener("keyup", (event) => {
    if (event.code === "Space") up();
  });
  $("clock-move").addEventListener("click", () => moveClock(null));
  $("go-shift").addEventListener("click", () => moveClock("next_shift"));
  $("go-deadline").addEventListener("click", () => moveClock("deadline"));
  $("reset").addEventListener("click", async (event) => {
    event.preventDefault();
    await app.op?.stop();
    await app.sup?.stop();
    app.plant = await Plant.open({ fresh: true });
    app.seen.clear();
    toast("A fresh demo plant is ready.");
    await refresh();
  });
}

function press(group, chosen) {
  for (const b of group.querySelectorAll("button")) b.setAttribute("aria-pressed", String(b === chosen));
}

function setRole(role) {
  if (app.op) return;
  app.role = role;
  press($("roles"), $("roles").querySelector(`[data-role="${role}"]`));
  render();
}

async function refresh() {
  if (app.busy) return;
  app.busy = true;
  try {
    [app.floor, app.now, app.record] = await Promise.all([
      app.plant.get("floor"),
      app.plant.get("now"),
      app.plant.get("record"),
    ]);
    render();
  } catch (error) {
    if (error.status === 410) {
      app.plant = await Plant.open({ fresh: true });
      toast("Your demo plant expired, so here is a fresh one.");
    } else {
      console.warn("refresh failed", error);
    }
  } finally {
    app.busy = false;
  }
}

// --- rendering -----------------------------------------------------------------

const m4 = () => app.floor.machines.find((m) => m.number === 4);
const pad = (n) => String(n).padStart(2, "0");

function render() {
  if (!app.floor || !app.now) return;
  const { floor } = app;
  $("plant").replaceChildren(h("b", {}, floor.plant.name), `, ${floor.plant.city} · your own demo plant`);
  renderTimeline();
  renderRail();
  renderFloor();
  renderRecord();
  renderSupervisor();
  if (!app.op) renderOperatorIdle();
}

function renderTimeline() {
  const c = app.floor.clock;
  const now = new Date(c.now);
  const start = new Date(c.incoming_starts_at);
  const from = start.getTime() - 30 * 60000;
  const pct = Math.max(0, Math.min(100, ((now.getTime() - from) / (60 * 60000)) * 100));
  $("track-now").style.left = `${pct}%`;
  $("now-time").textContent = c.local.slice(0, 5);
  const startLocal = c.incoming_starts;
  $("lbl-handover").textContent = `Handover window · from ${shiftOffset(startLocal, -30)}`;
  $("lbl-start").textContent = `${startLocal} · shift ${c.incoming_shift} starts`;
  $("lbl-call").textContent = `${c.deadline_local} · call supervisor`;
  const before = now < start;
  const inWindow = !before && now < new Date(c.deadline);
  $("now-label").textContent = before
    ? `Shift ${c.current_shift} ending`
    : inWindow
      ? `Shift ${c.incoming_shift} · notes due by ${c.deadline_local}`
      : `Shift ${c.incoming_shift} running`;
  const move = $("clock-move");
  move.textContent = before ? `Start shift ${c.incoming_shift}` : inWindow ? `Skip to ${c.deadline_local}` : "Next shift";
  // Starting the shift before Ramesh hands over would leave his note nothing to escalate.
  const handedOver = Boolean(m4()?.issues.length);
  move.disabled = Boolean(app.op || app.sup) || (before && !handedOver);
  move.title = before && !handedOver ? "Hand over 04 Stenter as Ramesh first" : "";
}

function shiftOffset(hhmm, minutes) {
  const [h, m] = hhmm.split(":").map(Number);
  const total = (h * 60 + m + minutes + 1440) % 1440;
  return `${pad(Math.floor(total / 60))}:${pad(total % 60)}`;
}

function renderRail() {
  const c = app.floor.clock;
  const now = new Date(c.now);
  const before = now < new Date(c.incoming_starts_at);
  const inWindow = !before && now < new Date(c.deadline);
  const machine = m4();
  const handedOver = machine && machine.issues.length > 0;
  const heard = machine && machine.acknowledged.length > 0;
  const taken = app.now.waiting.some((w) => w.taken);
  const done = [handedOver, heard, taken];
  const current = done.findIndex((d) => !d);
  document.querySelectorAll(".rail .step").forEach((el, i) => {
    el.classList.toggle("is-done", done[i]);
    el.classList.toggle("is-current", i === current);
  });
  $("go-shift").disabled = !handedOver || !before || Boolean(app.op);
  $("go-shift").textContent = `Start shift ${c.incoming_shift}`;
  $("go-deadline").disabled = before || !inWindow || Boolean(app.op);
  $("go-deadline").textContent = `Skip to ${c.deadline_local}`;
  // Switch to the step's person once no session is on; retried on every refresh until it takes.
  if (current !== app.step && !app.op && !app.sup) {
    app.step = current;
    if (current === 0) setRole("ramesh");
    if (current === 1) setRole("selvi");
  }
}

function renderFloor() {
  const { floor } = app;
  const role = ROLES[app.role];
  $("floor-who").textContent = `You are ${role.name}`;
  const bays = [];
  for (const line of floor.lines) {
    bays.push(h("span", { class: "bay-label" }, line.name.toUpperCase()));
    bays.push(h("div", { class: "bay" }, floor.machines.filter((m) => m.line_id === line.line_id).map(machineTile)));
  }
  $("floor").replaceChildren(...bays);
}

function machineTile(machine) {
  const issue = machine.issues[0];
  const live = app.opMachine === machine.machine_id && app.op;
  const alert = !live && (machine.status === "escalating" || machine.status === "awaiting_ack");
  const what = issue ? capital([issue.problem, issue.limit].filter(Boolean).join(" · ")) : "";
  let flag = null;
  let status = ["machine-status", "No open issues"];
  if (live) flag = app.role === "ramesh" ? "HANDING OVER" : "HEARING";
  switch (machine.status) {
    case "escalating":
      flag ??= "NOT HEARD";
      status = ["machine-status safety", what];
      break;
    case "awaiting_ack":
      flag ??= `HEAR BY ${app.floor.clock.deadline_local}`;
      status = ["machine-status safety", what];
      break;
    case "taken":
      status = ["machine-status heard", `Taken by the supervisor · ${what}`];
      break;
    case "acknowledged": {
      const by = machine.acknowledged[0];
      status = ["machine-status heard", by ? `Safety note heard by ${by.by.split(" ")[0]} at ${by.at}` : what];
      break;
    }
    case "pending":
      status = ["machine-status pending", `Pending · ${issue.pending ?? issue.problem}`];
      break;
    case "info":
      status = ["machine-status", what];
      break;
    default:
      if (!machine.last_handover) status = ["machine-status", "No open issues"];
  }
  return h(
    "button",
    {
      type: "button",
      class: `machine${live ? " is-live" : alert ? " is-alert" : ""}`,
      disabled: Boolean(app.op || app.sup),
      onclick: () => startSession(machine),
      "aria-label": `${pad(machine.number)} ${machine.name.en}: ${status[1]}`,
    },
    h(
      "span",
      { class: "machine-head" },
      h("span", { class: "machine-no" }, pad(machine.number)),
      h("span", { class: "machine-name" }, machine.name.en),
    ),
    h("span", { class: "machine-foot" }, flag ? h("span", { class: "machine-flag" }, flag) : null, h("span", { class: status[0] }, status[1])),
  );
}

function renderRecord() {
  const { record } = app;
  if (!record) return;
  $("record-count").textContent = `append-only · hash-chained · ${record.events} events`;
  if (!record.entries.length) return;
  const items = record.entries.map((e) => {
    const fresh = app.seen.size > 0 && !app.seen.has(e.seq);
    return h(
      "li",
      { class: fresh ? "fresh" : "" },
      h("span", { class: "t" }, e.at),
      h("span", {}, e.text),
      h("span", { class: "h" }, e.hash),
    );
  });
  for (const e of record.entries) app.seen.add(e.seq);
  $("record").replaceChildren(...items);
}

// --- operator's phone ------------------------------------------------------------

function renderOperatorIdle() {
  const role = ROLES[app.role];
  $("op-kicker").textContent = `${role.name}’s phone`;
  $("op-no").textContent = "";
  $("op-name").textContent = "";
  const hint =
    app.role === "ramesh"
      ? "You are Ramesh, ending the night shift. Tap a machine on the floor to scan its tag and hand it over."
      : "You are Selvi, starting shift A. Tap a machine to scan its tag and hear what you were handed, in Tamil.";
  $("op-chat").replaceChildren(h("p", { class: "screen-empty" }, hint));
  $("ptt").disabled = true;
}

async function startSession(machine) {
  if (app.op || app.sup) return;
  const role = ROLES[app.role];
  app.opMachine = machine.machine_id;
  const language = role.flow === "handover" ? app.speak : "ta";
  $("op-kicker").textContent = `${role.label} · ${LANGUAGE[language]}`;
  $("op-no").textContent = pad(machine.number);
  $("op-name").textContent = machine.name[language] ?? machine.name.en;
  $("op-name").setAttribute("lang", language);
  $("op-chat").replaceChildren(h("p", { class: "screen-empty" }, "Connecting to Paali…"));
  try {
    const voice = session({ chat: "op-chat", who: role.name, onEnd: endOperator });
    app.op = voice;
    render();
    await voice.openMic({ noise: app.noise });
    const body = { flow: role.flow, machine_id: machine.machine_id, person_id: app.plant.people[role.person] };
    if (role.flow === "handover" && app.speak === "en") body.language = "en";
    const joined = await app.plant.post("sessions", body);
    $("op-chat").replaceChildren();
    await voice.start(joined, { pushToTalk: true });
  } catch (error) {
    failed(error, "Could not start");
    await app.op?.stop();
    endOperator();
  }
}

function endOperator() {
  app.op = null;
  app.opMachine = null;
  const ptt = $("ptt");
  ptt.disabled = true;
  ptt.textContent = "Hold to talk";
  ptt.setAttribute("aria-pressed", "false");
  setWave(0, false);
  refresh();
}

// --- supervisor's phone ----------------------------------------------------------

function renderSupervisor() {
  const screen = $("sup-screen");
  if (app.sup) return; // a call is on: the conversation owns the screen
  const ringing = app.now?.ringing?.[0];
  const phone = app.now?.phone_calls?.[0];
  if (!ringing && phone) {
    // A real call to the supervisor's phone, placed through the phone network.
    const taken = app.now.waiting.find((w) => w.taken);
    const status = taken
      ? `Taken by ${taken.taken.by} at ${taken.taken.at}`
      : phone.outcome === null
        ? `Ringing Karthik’s phone · attempt ${phone.attempt}`
        : phone.outcome === "answered"
          ? "Karthik answered · on the call"
          : `Call ${phone.outcome.replace("_", " ")}`;
    const machines = phone.issues.map((i) => {
      const m = app.floor.machines.find((x) => x.machine_id === i.machine_id);
      return `${pad(m.number)} ${m.name.en}`;
    });
    screen.classList.toggle("ringing", phone.outcome === null && !taken);
    screen.replaceChildren(
      h(
        "div",
        { class: "call" },
        h("span", { class: "call-kicker" }, "Real phone call"),
        h("span", { class: "call-who" }, taken ? "Taken" : "Paali"),
        h("span", { class: "call-why" }, `${machines.join(", ")} · safety note not heard by shift ${app.now.shift}`),
        h("span", { class: "call-meta" }, status),
      ),
    );
    return;
  }
  if (!ringing) {
    app.ringingId = null;
    screen.classList.remove("ringing");
    const taken = app.now?.waiting.find((w) => w.taken);
    screen.replaceChildren(
      h("div", { class: "screen-head" }, h("span", { class: "screen-kicker" }, "Karthik R. · shift supervisor")),
      taken
        ? h(
            "div",
            { class: "call" },
            h("span", { class: "call-kicker" }, "Last call from Paali"),
            h("span", { class: "call-who" }, "Taken"),
            h("span", { class: "call-why" }, `${pad(taken.machine.number)} ${taken.machine.name} · in ${taken.taken.by}’s name at ${taken.taken.at}`),
            h("span", { class: "call-meta" }, "No one else will be called."),
          )
        : h("p", { class: "screen-empty" }, `No calls. If a safety note isn’t heard by ${app.floor?.clock.deadline_local ?? "the deadline"}, Paali rings this phone.`),
    );
    return;
  }
  if (app.ringingId !== ringing.call_id) {
    app.ringingId = ringing.call_id;
    ringOnce();
  }
  const machines = ringing.issues.map((i) => {
    const m = app.floor.machines.find((x) => x.machine_id === i.machine_id);
    return `${pad(m.number)} ${m.name.en}`;
  });
  screen.classList.add("ringing");
  screen.replaceChildren(
    h(
      "div",
      { class: "call" },
      h("span", { class: "call-kicker" }, "Incoming call"),
      h("span", { class: "call-who" }, "Paali"),
      h("span", { class: "call-why" }, `${machines.join(", ")} · safety note not heard by shift ${app.now.shift}`),
      h("span", { class: "call-meta" }, `${ringing.person} · attempt ${ringing.attempt}`),
    ),
    h(
      "div",
      { class: "call-buttons" },
      h("button", { class: "round ignore", type: "button", onclick: () => ignoreCall(ringing.call_id) }, "Ignore"),
      h("button", { class: "round answer", type: "button", onclick: () => answerCall(ringing.call_id) }, "Answer"),
    ),
  );
}

async function answerCall(callId) {
  if (app.sup || app.op) return;
  const screen = $("sup-screen");
  screen.classList.remove("ringing");
  screen.replaceChildren(
    h("div", { class: "screen-head" }, h("span", { class: "screen-kicker" }, "On a call with Paali · speak normally")),
    h("div", { class: "chat", id: "sup-chat" }, h("p", { class: "screen-empty" }, "Connecting…")),
    h("button", { class: "btn", type: "button", onclick: () => app.sup?.stop() }, "Hang up"),
  );
  try {
    const voice = session({ chat: "sup-chat", who: "Karthik", onEnd: endCall, live: true });
    app.sup = voice;
    render();
    await voice.openMic({ noise: app.noise });
    const joined = await app.plant.post(`calls/${callId}/answer`);
    $("sup-chat").replaceChildren();
    await voice.start(joined, { pushToTalk: false });
  } catch (error) {
    failed(error, "Could not answer");
    await app.sup?.stop();
    endCall();
  }
}

async function ignoreCall(callId) {
  await app.plant.post(`calls/${callId}/ignore`).catch(() => {});
  await refresh();
}

function endCall() {
  app.sup = null;
  app.ringingId = null;
  refresh();
}

// --- a conversation on either phone ------------------------------------------------

function session({ chat, who, onEnd, live = false }) {
  const lines = new Map();
  const add = (cls, text, id, lang) => {
    const box = $(chat);
    if (!box) return;
    const bubble = h("div", { class: `bubble ${cls}` }, h("span", { class: "bubble-text", lang: lang ?? undefined }, text));
    if (id !== undefined) lines.set(id, bubble);
    box.append(bubble);
    box.scrollTop = box.scrollHeight;
  };
  return new VoiceSession({
    onSaid: (state) => {
      if (state.said) add("paali", state.said, state.id, state.language);
    },
    onHeard: (state) => add("you", state.heard || "(nothing heard)", state.id),
    onSubtitle: (state) => {
      const bubble = lines.get(state.for);
      if (bubble) bubble.append(h("span", { class: "bubble-sub" }, state.subtitle));
    },
    onReady: () => {
      if (!live) {
        $("ptt").disabled = false;
        toast(`Hold the yellow button while you speak as ${who}.`);
      }
    },
    onEnd,
    onLevel: (level, listening) => {
      if (!live) setWave(level, listening);
    },
  });
}

function setWave(level, listening) {
  const wave = $("wave");
  wave.classList.toggle("live", listening);
  const bars = wave.children;
  for (let i = 0; i < bars.length; i += 1) {
    const shape = [0.35, 0.6, 0.85, 1, 0.85, 0.6, 0.35][i];
    bars[i].style.height = `${4 + Math.round((listening ? level : 0) * shape * 16)}px`;
  }
}

// --- clock ---------------------------------------------------------------------------

async function moveClock(to) {
  const c = app.floor.clock;
  const now = new Date(c.now);
  const target = to ?? (now >= new Date(c.incoming_starts_at) && now < new Date(c.deadline) ? "deadline" : "next_shift");
  try {
    app.floor = await app.plant.post("clock", { to: target });
    [app.now, app.record] = await Promise.all([app.plant.get("now"), app.plant.get("record")]);
    render();
  } catch (error) {
    toast(error.message);
  }
}

function failed(error, what) {
  const denied = error?.name === "NotAllowedError" || error?.name === "NotFoundError";
  toast(denied ? "Paali needs your microphone. Allow it in the address bar and try again." : `${what}: ${error.message}`);
}

function capital(text) {
  return text ? text[0].toUpperCase() + text.slice(1) : text;
}

main();
