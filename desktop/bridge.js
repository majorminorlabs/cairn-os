// Injected by the Hermes component host before any component script runs.
(() => {
  const channel = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.hermes;
  if (!channel) return;
  const post = (message) => channel.postMessage(JSON.stringify(message));
  const pending = new Map();
  const listeners = new Map();
  const state = new Map();
  let sequence = 0;

  const text = (value) => {
    if (value instanceof Error) return value.stack || String(value);
    if (typeof value === "string") return value;
    try { return JSON.stringify(value); } catch (_) { return String(value); }
  };
  for (const level of ["log", "info", "warn", "error"]) {
    const original = console[level].bind(console);
    console[level] = (...args) => {
      post({ type: "console", level, text: args.map(text).join(" ").slice(0, 2000) });
      original(...args);
    };
  }
  window.addEventListener("error", (event) => post({
    type: "error", message: String(event.message || "Script error"),
    source: String(event.filename || "").replace(/^hermes:\/\/[^/]+\//, ""),
    line: event.lineno || 0, column: event.colno || 0,
    stack: event.error && event.error.stack ? String(event.error.stack).slice(0, 2000) : "",
  }));
  window.addEventListener("unhandledrejection", (event) => post({
    type: "error", message: "Unhandled promise rejection: " + text(event.reason).slice(0, 1000),
  }));

  const call = (method, ...args) => new Promise((resolve, reject) => {
    const id = ++sequence;
    pending.set(id, { resolve, reject });
    post({ type: "call", id, method, args });
  });

  Object.defineProperty(window, "__hermesReply", { value: (id, ok, value) => {
    const waiter = pending.get(id);
    if (!waiter) return;
    pending.delete(id);
    if (ok) waiter.resolve(value); else waiter.reject(new Error(value));
  } });
  Object.defineProperty(window, "__hermesEvent", { value: (name, data) => {
    state.set(name, data);
    for (const callback of listeners.get(name) || []) {
      try { callback(data); } catch (error) {
        post({ type: "error", message: `In hermes.on("${name}") handler: ${error && error.message}`,
               stack: error && error.stack ? String(error.stack).slice(0, 2000) : "" });
      }
    }
  } });

  const api = {
    on(name, callback) {
      if (typeof callback !== "function") throw new TypeError("hermes.on needs a callback");
      if (!listeners.has(name)) listeners.set(name, new Set());
      listeners.get(name).add(callback);
      const deliver = (data) => {
        if (!listeners.get(name).has(callback)) return;
        try { callback(data); } catch (error) {
          post({ type: "error", message: `In hermes.on("${name}") handler: ${error && error.message}`,
                 stack: error && error.stack ? String(error.stack).slice(0, 2000) : "" });
        }
      };
      if (state.has(name)) Promise.resolve(state.get(name)).then(deliver);
      else call("state", name).then((data) => { if (data !== null && data !== undefined && !state.has(name)) { state.set(name, data); deliver(data); } }, () => {});
      return () => listeners.get(name).delete(callback);
    },
    focusedApp: () => call("focusedApp"),
    windows: () => call("windows"),
    focusWindow: (id) => call("focusWindow", id),
    closeWindow: (id) => call("closeWindow", id),
    menus: (id) => call("menus", id === undefined ? null : id),
    activateMenuItem: (windowId, itemId) => call("activateMenuItem", windowId, itemId),
    showAppMenu: (label, x, y, windowId) => call("showAppMenu", label, x, y, windowId === undefined ? null : windowId),
    showMenu: (items, x, y) => call("showMenu", items, x, y),
    apps: () => call("apps"),
    openApp: (name) => call("openApp", name),
    openLocation: (where) => call("openLocation", where),
    chat: (action) => call("chat", action || "show"),
    settings: () => call("settings"),
    status: () => call("status"),
    undoWorkspaceChange: () => call("undo"),
    overlay: (pixels) => call("overlay", pixels || 0),
    ready: () => call("ready"),
  };
  Object.freeze(api);
  Object.defineProperty(window, "hermes", { value: api });
})();
