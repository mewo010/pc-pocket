/* PC Pocket phone app. One page, no build step. */
"use strict";

const TOKEN_KEY = "pc-pocket-token";
const ADDRESSES_KEY = "pc-pocket-addresses";
const PCNAME_KEY = "pc-pocket-pcname";
const LAST_LAN_KEY = "pc-pocket-last-lan";
const MOVE_SENSITIVITY = 1.6;

const state = {
  token: "",
  info: null,
  ws: null,
  frames: 0,
  blocked: false,
  apps: [],
  shortcuts: [],
  sites: [],
  editing: false,
};

const $ = (id) => document.getElementById(id);

const NAMED_KEY_BUTTONS = [
  ["Esc", "esc"], ["Tab", "tab"], ["Backspace", "backspace"], ["Delete", "delete"],
  ["↑", "up"], ["←", "left"], ["↓", "down"], ["→", "right"],
  ["Ctrl+C", "ctrl+c"], ["Ctrl+V", "ctrl+v"], ["Ctrl+Z", "ctrl+z"], ["Ctrl+S", "ctrl+s"],
  ["Alt+Tab", "alt+tab"], ["Win+D", "win+d"], ["Alt+F4", "alt+f4"], ["Space", "space"],
];

/* --- small helpers ------------------------------------------------------ */

function showToast(message, bad) {
  const toast = $("toast");
  toast.textContent = message;
  toast.classList.toggle("bad", Boolean(bad));
  toast.classList.remove("hidden");
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => toast.classList.add("hidden"), 2600);
}

function readTokenFromUrl() {
  const params = new URLSearchParams(location.search);
  const fromUrl = params.get("token");
  if (fromUrl) {
    localStorage.setItem(TOKEN_KEY, fromUrl);
    params.delete("token");
    const query = params.toString();
    history.replaceState(null, "", location.pathname + (query ? "?" + query : ""));
    return fromUrl;
  }
  return localStorage.getItem(TOKEN_KEY) || "";
}

function showGate(message) {
  $("gate").classList.remove("hidden");
  $("gateMsg").textContent = message || "";
  $("tokenInput").value = state.token || "";
}

function hideGate() {
  $("gate").classList.add("hidden");
}

/* --- finding the PC ----------------------------------------------------- */

function readList(key) {
  try {
    const value = JSON.parse(localStorage.getItem(key));
    return Array.isArray(value) ? value.filter((item) => typeof item === "string") : [];
  } catch (_) {
    return [];
  }
}

function rememberAddress(origin) {
  if (!origin) return;
  const list = readList(ADDRESSES_KEY).filter((item) => item !== origin);
  list.unshift(origin);
  localStorage.setItem(ADDRESSES_KEY, JSON.stringify(list.slice(0, 10)));
  // Keep the last home-network address apart, for the Wi-Fi mode.
  if (/^http:\/\/(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(origin)) {
    localStorage.setItem(LAST_LAN_KEY, origin);
  }
}

function candidateAddresses() {
  const port = location.port || "8765";
  const pcname = (localStorage.getItem(PCNAME_KEY) || "")
    .toLowerCase().replace(/[^a-z0-9-]+/g, "-").replace(/^-+|-+$/g, "");
  const candidates = [
    location.origin,
    localStorage.getItem(LAST_LAN_KEY) || "",
    ...readList(ADDRESSES_KEY),
    "http://pc-pocket.local:" + port,
  ];
  if (pcname) candidates.push("http://" + pcname + ".local:" + port);
  const unique = [];
  candidates.forEach((item) => {
    if (item && !unique.includes(item)) unique.push(item);
  });
  return unique;
}

async function pingOrigin(origin) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 1500);
  try {
    const response = await fetch(origin + "/api/ping", {
      signal: controller.signal,
      cache: "no-store",
      mode: "cors",
    });
    if (!response.ok) return null;
    const data = await response.json();
    return data && data.app === "pc-pocket" ? data : null;
  } catch (_) {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

const finderState = { running: false, rows: new Map() };

function showFinder() {
  $("finder").classList.remove("hidden");
}

function hideFinder() {
  $("finder").classList.add("hidden");
}

function setFinderRow(origin, kind, note) {
  finderState.rows.set(origin, { kind, note });
  const box = $("finderList");
  box.innerHTML = "";
  finderState.rows.forEach((value, address) => {
    const row = document.createElement("div");
    row.className = "finderRow " + value.kind;
    const name = document.createElement("span");
    name.textContent = address;
    const status = document.createElement("span");
    status.className = "finderStatusText";
    status.textContent = value.note;
    row.append(name, status);
    box.append(row);
  });
}

function useAddress(origin) {
  rememberAddress(origin);
  const token = state.token || localStorage.getItem(TOKEN_KEY) || "";
  if (origin === location.origin) {
    hideFinder();
    boot();
    return;
  }
  // A new address is a new browser origin, so pass the token through the URL.
  location.href = origin + "/" + (token ? "?token=" + encodeURIComponent(token) : "");
}

async function findPC(message) {
  if (finderState.running) return;
  finderState.running = true;
  hideGate();
  showFinder();
  finderState.rows.clear();
  $("finderList").innerHTML = "";
  $("finderStatus").textContent = message || "Looking for PC Pocket…";

  for (const origin of candidateAddresses()) {
    setFinderRow(origin, "trying", "Trying…");
    const info = await pingOrigin(origin);
    if (info) {
      setFinderRow(origin, "found", "Found " + (info.name || "PC"));
      finderState.running = false;
      useAddress(origin);
      return;
    }
    setFinderRow(origin, "failed", "No answer");
  }
  finderState.running = false;
  $("finderStatus").textContent =
    "No PC found. Check the Wi-Fi, try again, or add an address.";
}

function normalizeAddress(value) {
  let text = (value || "").trim();
  if (!text) return "";
  if (!/^https?:\/\//i.test(text)) text = "http://" + text;
  try {
    const url = new URL(text);
    if (!url.port && url.protocol === "http:") url.port = location.port || "8765";
    return url.origin;
  } catch (_) {
    return "";
  }
}

async function connectManual() {
  const origin = normalizeAddress($("addressInput").value);
  if (!origin) {
    showToast("Type an address like 192.168.1.20", true);
    return;
  }
  setFinderRow(origin, "trying", "Trying…");
  const info = await pingOrigin(origin);
  if (info) {
    setFinderRow(origin, "found", "Found " + (info.name || "PC"));
    useAddress(origin);
    return;
  }
  setFinderRow(origin, "failed", "No answer");
  showToast("No PC Pocket at " + origin, true);
}

function setupFinders() {
  const start = () => findPC("Looking for PC Pocket…");
  $("findBtn").addEventListener("click", start);
  $("findFromSettings").addEventListener("click", start);
  $("finderRetry").addEventListener("click", start);
  $("finderAddBtn").addEventListener("click", connectManual);
  $("addressInput").addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      connectManual();
    }
  });
  $("finderClose").addEventListener("click", () => {
    hideFinder();
    if (!state.info) showGate("");
  });
}

function setConn(text, kind) {
  $("conn").textContent = text;
  const dot = $("dot");
  dot.className = "dot" + (kind ? " " + kind : "");
}

async function api(path, body, method) {
  const options = { headers: { Authorization: "Bearer " + state.token } };
  if (body !== undefined) {
    options.method = method || "POST";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  } else if (method) {
    options.method = method;
  }
  const response = await fetch(path, options);
  if (response.status === 401) {
    showGate("Token rejected. Enter it again.");
    const error = new Error("Token rejected");
    error.status = 401;
    throw error;
  }
  if (!response.ok) {
    let detail = response.status + " " + response.statusText;
    try {
      const data = await response.json();
      if (data.detail) {
        detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
      }
    } catch (_) { /* not JSON */ }
    const error = new Error(detail);
    error.status = response.status;
    throw error;
  }
  const type = response.headers.get("content-type") || "";
  return type.includes("application/json") ? response.json() : response.text();
}

async function act(path, body, okMessage, method) {
  try {
    const result = await api(path, body, method);
    if (okMessage) showToast(okMessage);
    return result;
  } catch (error) {
    if (error.status !== 401) showToast(error.message, true);
    return null;
  }
}

/* --- boot and screen stream -------------------------------------------- */

async function boot() {
  state.token = state.token || readTokenFromUrl();
  if (!state.token) {
    // A phone that never connected before looks for the PC first.
    if (!readList(ADDRESSES_KEY).length) {
      findPC("Looking for PC Pocket…");
    } else {
      showGate("");
    }
    return;
  }
  try {
    state.info = await api("/api/info");
  } catch (error) {
    if (error.status === 401) return;
    setConn("Offline", "");
    findPC("Cannot reach " + location.host + ". Looking for the PC…");
    return;
  }
  hideGate();
  hideFinder();
  rememberAddress(location.origin);
  localStorage.setItem(PCNAME_KEY, state.info.name);
  $("pcname").textContent = state.info.name;
  state.blocked = state.info.control_blocked;
  applyBlocked();
  fillSettings();
  applyPower();
  connectScreen();
  startFpsCounter();
  loadShortcuts();
  loadApps(false);
  loadSites();
}

function closeScreen() {
  if (state.ws) {
    state.ws.onclose = null;
    state.ws.close();
    state.ws = null;
  }
}

function connectScreen() {
  closeScreen();
  const protocol = location.protocol === "https:" ? "wss" : "ws";
  const url = protocol + "://" + location.host + "/ws/screen?fps=12&token=" +
    encodeURIComponent(state.token);
  const ws = new WebSocket(url);
  ws.binaryType = "blob";
  state.ws = ws;
  setConn("Connecting", "warn");

  ws.onopen = () => {
    setConn("Live", "ok");
    state.frames = 0;
    $("screenMsg").classList.add("hidden");
  };

  ws.onmessage = (event) => {
    if (typeof event.data === "string") {
      try {
        const message = JSON.parse(event.data);
        if (message.error) {
          $("screenMsg").textContent = message.error;
          $("screenMsg").classList.remove("hidden");
        }
      } catch (_) { /* ignore */ }
      return;
    }
    const image = $("screen");
    const previous = image.dataset.blob;
    const next = URL.createObjectURL(event.data);
    image.onload = () => {
      if (previous) URL.revokeObjectURL(previous);
    };
    image.src = next;
    image.dataset.blob = next;
    state.frames += 1;
    $("screenMsg").classList.add("hidden");
  };

  ws.onclose = () => {
    state.ws = null;
    setConn("Offline", "");
    if (!document.hidden && state.token) setTimeout(connectScreen, 2500);
  };
  ws.onerror = () => setConn("Error", "");
}

function startFpsCounter() {
  setInterval(() => {
    $("fps").textContent = state.frames + " fps";
    state.frames = 0;
  }, 1000);
}

/* --- trackpad ----------------------------------------------------------- */

const pendingMove = { dx: 0, dy: 0 };
let moveTimer = null;
let drag = null;

function queueMove(dx, dy) {
  pendingMove.dx += dx;
  pendingMove.dy += dy;
  if (moveTimer) return;
  moveTimer = setTimeout(flushMove, 45);
}

function flushMove() {
  moveTimer = null;
  const dx = Math.round(pendingMove.dx);
  const dy = Math.round(pendingMove.dy);
  pendingMove.dx = 0;
  pendingMove.dy = 0;
  if ((!dx && !dy) || state.blocked) return;
  api("/api/control/move", { dx, dy }).catch(() => { /* screen will show it */ });
}

function setupTrackpad() {
  const pad = $("trackpad");
  pad.addEventListener("pointerdown", (event) => {
    pad.setPointerCapture(event.pointerId);
    drag = {
      id: event.pointerId,
      lastX: event.clientX,
      lastY: event.clientY,
      moved: 0,
      start: Date.now(),
    };
    event.preventDefault();
  });

  pad.addEventListener("pointermove", (event) => {
    if (!drag || event.pointerId !== drag.id) return;
    const dx = (event.clientX - drag.lastX) * MOVE_SENSITIVITY;
    const dy = (event.clientY - drag.lastY) * MOVE_SENSITIVITY;
    drag.lastX = event.clientX;
    drag.lastY = event.clientY;
    if (!dx && !dy) return;
    drag.moved += Math.abs(dx) + Math.abs(dy);
    queueMove(dx, dy);
    event.preventDefault();
  });

  const finish = (event) => {
    if (!drag || event.pointerId !== drag.id) return;
    const wasTap = drag.moved < 10 && Date.now() - drag.start < 350;
    drag = null;
    flushMove();
    if (wasTap && !state.blocked) {
      act("/api/control/click", { button: "left", double: false });
    }
  };
  pad.addEventListener("pointerup", finish);
  pad.addEventListener("pointercancel", finish);
}

function setupButtons() {
  document.querySelectorAll("[data-click]").forEach((button) => {
    button.addEventListener("click", () => {
      act("/api/control/click", { button: button.dataset.click, double: false });
    });
  });
  $("dblBtn").addEventListener("click", () => {
    act("/api/control/click", { button: "left", double: true });
  });
  $("scrollUp").addEventListener("click", () => act("/api/control/scroll", { dy: 3 }));
  $("scrollDown").addEventListener("click", () => act("/api/control/scroll", { dy: -3 }));
}

/* --- keyboard sheet ----------------------------------------------------- */

function setupKeyboard() {
  const sheet = $("keyboard");
  const grid = $("keyGrid");

  NAMED_KEY_BUTTONS.forEach(([label, combo]) => {
    const button = document.createElement("button");
    button.textContent = label;
    button.addEventListener("click", () => act("/api/control/key", { combo }));
    grid.append(button);
  });

  $("kbBtn").addEventListener("click", () => {
    sheet.classList.remove("hidden");
    $("kbText").focus();
  });
  $("kbClose").addEventListener("click", () => sheet.classList.add("hidden"));
  $("kbSend").addEventListener("click", async () => {
    const text = $("kbText").value;
    if (!text) return;
    const result = await act("/api/control/type", { text });
    if (result) {
      $("kbText").value = "";
      $("kbText").focus();
    }
  });
  $("kbEnter").addEventListener("click", () => act("/api/control/key", { combo: "enter" }));
}

/* --- shortcuts ---------------------------------------------------------- */

async function loadShortcuts() {
  const result = await act("/api/shortcuts", undefined, null, "GET");
  if (!result) return;
  state.shortcuts = result.shortcuts;
  renderShortcuts();
}

function renderShortcuts() {
  const box = $("shortcutList");
  box.innerHTML = "";
  if (!state.shortcuts.length) {
    box.innerHTML = '<p class="muted small">No shortcuts yet. Use + Add.</p>';
    return;
  }
  state.shortcuts.forEach((shortcut) => {
    const chip = document.createElement("div");
    chip.className = "chip";

    const run = document.createElement("button");
    run.className = "chipMain";
    run.textContent = shortcut.name;
    run.addEventListener("click", () => {
      act("/api/shortcuts/" + shortcut.id + "/run", {}, "Opening " + shortcut.name);
    });
    chip.append(run);

    if (state.editing) {
      const remove = document.createElement("button");
      remove.className = "chipX";
      remove.textContent = "×";
      remove.title = "Delete " + shortcut.name;
      remove.addEventListener("click", async () => {
        if (!confirm('Delete shortcut "' + shortcut.name + '"?')) return;
        if (await act("/api/shortcuts/" + shortcut.id, undefined, "Deleted", "DELETE")) {
          loadShortcuts();
        }
      });
      chip.append(remove);
    }
    box.append(chip);
  });
}

function shortcutForm() {
  openForm("Add shortcut", [
    { name: "name", label: "Name", placeholder: "Blender" },
    { name: "target", label: "Program or URL", placeholder: "blender.exe or https://…" },
    { name: "args", label: "Arguments (optional)", placeholder: "-b" },
  ], async (values) => {
    if (!values.name || !values.target) {
      showToast("Name and target are required", true);
      return false;
    }
    const created = await act("/api/shortcuts", {
      name: values.name,
      target: values.target,
      args: values.args ? values.args.split(/\s+/).filter(Boolean) : [],
    }, "Shortcut added");
    if (!created) return false;
    loadShortcuts();
    return true;
  });
}

/* --- sites -------------------------------------------------------------- */

async function loadSites() {
  const result = await act("/api/sites", undefined, null, "GET");
  if (!result) return;
  state.sites = result.sites;
  renderSites();
}

function renderSites() {
  const box = $("siteList");
  box.innerHTML = "";
  if (!state.sites.length) {
    box.innerHTML = '<p class="muted small">No sites yet. Use + Add.</p>';
    return;
  }
  state.sites.forEach((site) => {
    const row = document.createElement("div");
    row.className = "siteRow";

    const name = document.createElement("span");
    name.className = "siteName";
    name.textContent = site.name;
    row.append(name);

    const actions = document.createElement("div");
    actions.className = "siteActions";

    const open = document.createElement("button");
    open.textContent = "Open";
    open.addEventListener("click", () => {
      act("/api/sites/" + site.id + "/open", {}, "Opening " + site.name);
    });
    actions.append(open);

    const remove = document.createElement("button");
    remove.className = "ghost";
    remove.textContent = "×";
    remove.addEventListener("click", async () => {
      if (!confirm('Remove site "' + site.name + '"?')) return;
      if (await act("/api/sites/" + site.id, undefined, "Removed", "DELETE")) {
        loadSites();
      }
    });
    actions.append(remove);
    row.append(actions);
    box.append(row);
  });
}

function siteForm() {
  openForm("Add site", [
    { name: "name", label: "Name", placeholder: "YouTube" },
    { name: "url", label: "Address", placeholder: "youtube.com" },
  ], async (values) => {
    if (!values.url) {
      showToast("Address is required", true);
      return false;
    }
    const created = await act("/api/sites", { name: values.name, url: values.url }, "Site added");
    if (!created) return false;
    loadSites();
    return true;
  });
}

/* --- apps --------------------------------------------------------------- */

async function loadApps(force) {
  const result = await act("/api/apps" + (force ? "?refresh=1" : ""), undefined, null, "GET");
  if (!result) return;
  state.apps = result.apps;
  renderApps();
}

function renderApps() {
  const query = $("appSearch").value.trim().toLowerCase();
  const list = $("appList");
  list.innerHTML = "";
  const matches = state.apps.filter((app) => app.name.toLowerCase().includes(query));
  $("appEmpty").classList.toggle("hidden", matches.length > 0);

  matches.slice(0, 400).forEach((app) => {
    const row = document.createElement("button");
    row.className = "appRow";

    const icon = document.createElement("img");
    icon.className = "appIcon";
    icon.alt = "";
    icon.loading = "lazy";
    icon.src = "/api/apps/" + app.id + "/icon?token=" + encodeURIComponent(state.token);
    icon.addEventListener("error", () => {
      const letter = document.createElement("span");
      letter.className = "letter";
      letter.textContent = (app.name[0] || "?").toUpperCase();
      icon.replaceWith(letter);
    });
    row.append(icon);

    const name = document.createElement("span");
    name.className = "appName";
    name.textContent = app.name;
    row.append(name);

    if (app.running) {
      const dot = document.createElement("span");
      dot.className = "runningDot";
      dot.title = "Running";
      row.append(dot);
    }

    row.addEventListener("click", () => {
      act("/api/apps/" + app.id + "/open", {}, "Opening " + app.name);
    });
    list.append(row);
  });
}

/* --- power and settings ------------------------------------------------- */

function applyPower() {
  const power = state.info ? state.info.power : {};
  $("lockBtn").disabled = !power.lock;
  $("sleepBtn").disabled = !power.sleep;
  $("restartBtn").disabled = !power.restart;
}

function fillSettings() {
  const screen = state.info.screen;
  $("quality").value = screen.quality;
  $("qualityVal").textContent = screen.quality;
  $("scale").value = Math.round(screen.scale * 100);
  $("scaleVal").textContent = Math.round(screen.scale * 100) + "%";
}

function setupSettings() {
  $("quality").addEventListener("input", () => {
    $("qualityVal").textContent = $("quality").value;
  });
  $("scale").addEventListener("input", () => {
    $("scaleVal").textContent = $("scale").value + "%";
  });
  $("saveSettings").addEventListener("click", async () => {
    const saved = await act("/api/settings", {
      quality: Number($("quality").value),
      scale: Number($("scale").value) / 100,
    }, "Screen settings saved", "PUT");
    if (saved && state.info) {
      state.info.screen = { quality: saved.quality, scale: saved.scale };
    }
  });
  $("forgetToken").addEventListener("click", () => {
    if (!confirm("Forget the token on this phone?")) return;
    localStorage.removeItem(TOKEN_KEY);
    state.token = "";
    closeScreen();
    showGate("Token removed.");
  });
}

function applyBlocked() {
  const label = state.blocked ? "Control stopped - tap to allow" : "Stop control";
  [$("stopBtn"), $("stopBtn2")].forEach((button) => {
    button.textContent = label;
    button.classList.toggle("active", state.blocked);
  });
  $("trackpad").classList.toggle("blocked", state.blocked);
}

async function setBlocked(blocked) {
  const result = await act(
    "/api/control/stop",
    { blocked },
    blocked ? "Control stopped" : "Control on"
  );
  if (result) {
    state.blocked = result.control_blocked;
    applyBlocked();
  }
}

function setupPower() {
  $("lockBtn").addEventListener("click", () => act("/api/power/lock", {}, "Screen locked"));
  $("sleepBtn").addEventListener("click", () => act("/api/power/sleep", {}, "Going to sleep"));
  $("restartBtn").addEventListener("click", () => {
    if (confirm("Restart the PC now?")) act("/api/power/restart", {}, "Restarting");
  });
  $("stopBtn").addEventListener("click", () => setBlocked(!state.blocked));
  $("stopBtn2").addEventListener("click", () => setBlocked(!state.blocked));
}

/* --- dialog helper ------------------------------------------------------ */

let formSubmit = null;

function openForm(title, fields, onSubmit) {
  $("formTitle").textContent = title;
  const box = $("formFields");
  box.innerHTML = "";
  fields.forEach((field) => {
    const label = document.createElement("label");
    label.textContent = field.label;
    const input = document.createElement("input");
    input.name = field.name;
    input.placeholder = field.placeholder || "";
    input.autocomplete = "off";
    label.append(input);
    box.append(label);
  });
  formSubmit = onSubmit;
  $("formDialog").showModal();
  const first = box.querySelector("input");
  if (first) first.focus();
}

function setupForm() {
  $("formForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = {};
    $("formFields").querySelectorAll("input").forEach((input) => {
      values[input.name] = input.value.trim();
    });
    if (formSubmit && (await formSubmit(values)) !== false) {
      $("formDialog").close();
    }
  });
  $("formCancel").addEventListener("click", () => $("formDialog").close());
}

/* --- wiring ------------------------------------------------------------- */

function setupTabs() {
  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((other) => other.classList.remove("active"));
      document.querySelectorAll(".panel").forEach((panel) => panel.classList.remove("active"));
      tab.classList.add("active");
      $("panel-" + tab.dataset.tab).classList.add("active");
    });
  });
}

function setupEvents() {
  $("tokenForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const token = $("tokenInput").value.trim();
    if (!token) return;
    localStorage.setItem(TOKEN_KEY, token);
    state.token = token;
    $("gateMsg").textContent = "";
    await boot();
  });

  $("editShortcuts").addEventListener("click", () => {
    state.editing = !state.editing;
    $("editShortcuts").textContent = state.editing ? "Done" : "Edit";
    renderShortcuts();
  });
  $("addShortcut").addEventListener("click", shortcutForm);
  $("addSite").addEventListener("click", siteForm);
  $("refreshApps").addEventListener("click", () => loadApps(true));
  $("appSearch").addEventListener("input", renderApps);

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && state.token && !state.ws) connectScreen();
  });
}

function main() {
  setupTabs();
  setupEvents();
  setupFinders();
  setupTrackpad();
  setupButtons();
  setupKeyboard();
  setupSettings();
  setupPower();
  setupForm();
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => { /* needs https or localhost */ });
  }
  boot();
}

main();
