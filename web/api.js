// The Paali API, from the browser. Each visitor gets their own demo plant; its id and access
// token are kept in this browser only, so a reload returns to the same plant.

const KEY = "paali.sandbox";
const BASE = window.PAALI_API ?? "";

function remembered() {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "null");
    return saved && saved.plant_id && saved.token ? saved : null;
  } catch {
    return null;
  }
}

function remember(sandbox) {
  try {
    localStorage.setItem(KEY, JSON.stringify(sandbox));
  } catch {
    // Private windows may refuse storage; the page still works for this visit.
  }
}

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

export class Plant {
  constructor({ plant_id, token, people }) {
    this.id = plant_id;
    this.token = token;
    this.people = people ?? {};
  }

  static async open({ fresh = false } = {}) {
    const saved = fresh ? null : remembered();
    if (saved) {
      const plant = new Plant(saved);
      try {
        await plant.get("floor");
        return plant;
      } catch (error) {
        if (!(error instanceof ApiError) || error.status >= 500) throw error;
      }
    }
    const made = await request("POST", "/api/sandbox");
    remember(made);
    return new Plant(made);
  }

  get(path) {
    return request("GET", `/api/plants/${this.id}/${path}`, undefined, this.token);
  }

  post(path, body = {}) {
    return request("POST", `/api/plants/${this.id}/${path}`, body, this.token);
  }

  async audio(digest) {
    const response = await fetch(`${BASE}/api/plants/${this.id}/audio/${digest}`, {
      headers: { "X-Paali-Token": this.token },
    });
    if (!response.ok) throw new ApiError(response.status, "recording not available");
    return URL.createObjectURL(await response.blob());
  }
}

async function request(method, path, body, token) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers["X-Paali-Token"] = token;
  const response = await fetch(`${BASE}${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    let message = response.statusText;
    try {
      message = (await response.json()).detail ?? message;
    } catch {
      // not JSON; keep the status text
    }
    throw new ApiError(response.status, message);
  }
  return response.json();
}

// What this server can do: voice needs LiveKit keys, everything else runs without keys.
export function server() {
  return request("GET", "/api/health");
}

export function toast(message, ms = 3500) {
  const el = document.createElement("div");
  el.className = "toast";
  el.setAttribute("role", "status");
  el.textContent = message;
  document.body.append(el);
  setTimeout(() => el.remove(), ms);
}

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "class") el.className = value;
    else el.setAttribute(key, value === true ? "" : String(value));
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}
