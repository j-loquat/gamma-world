/**
 * Automated Cross-Module Frontend Regression Suite for Gamma World 1st Edition Companion.
 *
 * Imports and mounts the ACTUAL unmodified production ES modules under `web/js/`
 * via Node's `node:module` `registerHooks` against a live isolated FastAPI server,
 * exercising all 7 critical browser/cross-module workflows end-to-end with zero
 * external npm dependencies.
 *
 * Usage:
 *   node tests/frontend_regression.mjs http://127.0.0.1:<port>
 */

import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, "..");

const BASE_URL = (process.argv[2] || "").replace(/\/+$/, "");
if (!BASE_URL || !/^https?:\/\//.test(BASE_URL)) {
  console.error("Usage: node tests/frontend_regression.mjs <base_url>");
  process.exit(2);
}

/* ============================================================================
 * 1. ESM Loader Hook — Map `/web/...?v=20` directly to repository files.
 *    Preserves `&reload=<n>` cache-buster so reload tests load a genuinely
 *    fresh module instance (resetting module-level caches / refState!).
 * ========================================================================== */
registerHooks({
  resolve(specifier, context, nextResolve) {
    const qIdx = specifier.indexOf("?");
    const cleanPath = qIdx >= 0 ? specifier.slice(0, qIdx) : specifier;
    const rawQuery = qIdx >= 0 ? specifier.slice(qIdx + 1) : "";

    if (cleanPath.startsWith("/web/")) {
      const absPath = path.join(REPO_ROOT, cleanPath.slice(1));
      const baseFileUrl = pathToFileURL(absPath).href;
      const params = new URLSearchParams(rawQuery);
      const reloadToken = params.get("reload");
      const finalUrl = reloadToken
        ? `${baseFileUrl}?reload=${encodeURIComponent(reloadToken)}`
        : baseFileUrl;
      return { url: finalUrl, shortCircuit: true };
    }
    return nextResolve(specifier, context);
  },
});

/* ============================================================================
 * 2. Lightweight Safe-DOM / Window / Storage Shim (Zero External Deps)
 *    Also enforces runtime Safe-DOM invariants:
 *      - Throws if any module sets `innerHTML` or `outerHTML`.
 *      - Throws if any module passes `null` or `undefined` to native `.append()`.
 * ========================================================================== */
class MemoryStorage {
  constructor() {
    this._map = new Map();
  }
  get length() {
    return this._map.size;
  }
  key(index) {
    return Array.from(this._map.keys())[index] ?? null;
  }
  getItem(key) {
    const k = String(key);
    return this._map.has(k) ? this._map.get(k) : null;
  }
  setItem(key, value) {
    this._map.set(String(key), String(value));
  }
  removeItem(key) {
    this._map.delete(String(key));
  }
  clear() {
    this._map.clear();
  }
}

class DomEvent {
  constructor(type, opts = {}) {
    this.type = String(type).toLowerCase();
    this.bubbles = opts.bubbles !== undefined ? Boolean(opts.bubbles) : true;
    this.cancelable = Boolean(opts.cancelable ?? true);
    this.defaultPrevented = false;
    this.propagationStopped = false;
    this.target = null;
    this.currentTarget = null;
    this.detail = opts.detail ?? null;
  }
  preventDefault() {
    this.defaultPrevented = true;
  }
  stopPropagation() {
    this.propagationStopped = true;
  }
}

class ClassList {
  constructor(el) {
    this._el = el;
    this._set = new Set();
  }
  _syncFromString(str) {
    this._set.clear();
    for (const part of String(str || "").trim().split(/\s+/)) {
      if (part) this._set.add(part);
    }
  }
  _toString() {
    return Array.from(this._set).join(" ");
  }
  add(...names) {
    for (const n of names) {
      if (n) this._set.add(String(n));
    }
    this._el._attrs.set("class", this._toString());
  }
  remove(...names) {
    for (const n of names) {
      this._set.delete(String(n));
    }
    this._el._attrs.set("class", this._toString());
  }
  contains(name) {
    return this._set.has(String(name));
  }
  toggle(name, force) {
    const key = String(name);
    if (force === true) {
      this.add(key);
      return true;
    }
    if (force === false) {
      this.remove(key);
      return false;
    }
    if (this._set.has(key)) {
      this.remove(key);
      return false;
    }
    this.add(key);
    return true;
  }
}

class StyleMap {
  constructor() {
    this._props = new Map();
    this.cssText = "";
  }
  setProperty(name, value) {
    this._props.set(String(name), String(value));
  }
  removeProperty(name) {
    this._props.delete(String(name));
  }
  getPropertyValue(name) {
    return this._props.get(String(name)) || "";
  }
}

class EventTargetNode {
  constructor() {
    this._listeners = new Map();
  }
  addEventListener(type, fn, opts = {}) {
    if (typeof fn !== "function") return;
    const key = String(type).toLowerCase();
    if (!this._listeners.has(key)) this._listeners.set(key, []);
    const once = typeof opts === "object" && opts ? Boolean(opts.once) : false;
    this._listeners.get(key).push({ fn, once });
  }
  removeEventListener(type, fn) {
    const key = String(type).toLowerCase();
    const list = this._listeners.get(key);
    if (!list) return;
    this._listeners.set(
      key,
      list.filter((entry) => entry.fn !== fn)
    );
  }
  dispatchEvent(event) {
    const ev = event instanceof DomEvent ? event : new DomEvent(String(event?.type || event));
    if (!ev.target) ev.target = this;
    let cursor = this;
    while (cursor) {
      ev.currentTarget = cursor;
      const list = cursor._listeners?.get(ev.type);
      if (list && list.length > 0) {
        const snapshot = [...list];
        for (const entry of snapshot) {
          if (entry.once) {
            cursor.removeEventListener(ev.type, entry.fn);
          }
          entry.fn.call(cursor, ev);
        }
      }
      if (!ev.bubbles || ev.propagationStopped) break;
      cursor = cursor.parentNode || null;
    }
    return !ev.defaultPrevented;
  }
}

class Node extends EventTargetNode {
  constructor(nodeType) {
    super();
    this.nodeType = nodeType;
    this.parentNode = null;
    this.childNodes = [];
  }
  get firstChild() {
    return this.childNodes[0] || null;
  }
  get lastChild() {
    return this.childNodes[this.childNodes.length - 1] || null;
  }
  get children() {
    return this.childNodes.filter((c) => c.nodeType === 1);
  }
  get isConnected() {
    let cur = this;
    while (cur) {
      if (cur === globalThis.document || cur === globalThis.document?.documentElement) {
        return true;
      }
      cur = cur.parentNode;
    }
    return false;
  }
  appendChild(child) {
    if (!(child instanceof Node)) {
      throw new TypeError("appendChild requires a Node instance");
    }
    if (child.parentNode) {
      child.parentNode.removeChild(child);
    }
    child.parentNode = this;
    this.childNodes.push(child);
    return child;
  }
  removeChild(child) {
    const idx = this.childNodes.indexOf(child);
    if (idx >= 0) {
      this.childNodes.splice(idx, 1);
      child.parentNode = null;
    }
    return child;
  }
  remove() {
    if (this.parentNode) {
      this.parentNode.removeChild(this);
    }
  }
  append(...items) {
    for (const item of items) {
      if (item === null || item === undefined) {
        throw new Error(
          `Safe-DOM violation: ${String(item)} passed directly to native Element.prototype.append()`
        );
      }
      if (item instanceof Node) {
        this.appendChild(item);
      } else {
        this.appendChild(new Text(String(item)));
      }
    }
  }
  get textContent() {
    if (this.nodeType === 3) return this.data;
    return this.childNodes.map((c) => c.textContent).join("");
  }
  set textContent(val) {
    for (const c of this.childNodes) {
      c.parentNode = null;
    }
    this.childNodes = [];
    if (this.nodeType === 3) {
      this.data = String(val ?? "");
      return;
    }
    const str = String(val ?? "");
    if (str.length > 0) {
      this.appendChild(new Text(str));
    }
  }
}

class Text extends Node {
  constructor(data = "") {
    super(3);
    this.data = String(data);
  }
}

function matchSimpleSelector(el, selector) {
  if (!el || el.nodeType !== 1) return false;
  let rest = selector.trim();
  if (!rest || rest === "*") return true;

  // Attribute selectors: [attr] or [attr="value"]
  const attrMatches = [];
  rest = rest.replace(/\[([^\]=]+)(?:=(?:"([^"]*)"|'([^']*)'|([^\]]*)))?\]/g, (_m, k, v1, v2, v3) => {
    attrMatches.push({
      key: k.trim().toLowerCase(),
      value: v1 ?? v2 ?? v3 ?? null,
    });
    return "";
  });

  // Tag, #id, .class parts
  const tokens = rest.match(/^[a-zA-Z0-9_-]+|[#.][a-zA-Z0-9_-]+/g) || [];
  for (const tok of tokens) {
    if (tok.startsWith("#")) {
      if (el.id !== tok.slice(1)) return false;
    } else if (tok.startsWith(".")) {
      if (!el.classList.contains(tok.slice(1))) return false;
    } else {
      if (el.tagName !== tok.toUpperCase()) return false;
    }
  }

  for (const attr of attrMatches) {
    if (attr.key === "disabled") {
      if (!el.disabled) return false;
      continue;
    }
    if (attr.key === "open") {
      if (!el.open && !el.hasAttribute("open")) return false;
      continue;
    }
    if (!el.hasAttribute(attr.key)) return false;
    if (attr.value !== null && el.getAttribute(attr.key) !== attr.value) {
      return false;
    }
  }

  return true;
}

function matchesSelector(el, fullSelector) {
  const parts = fullSelector.split(",").map((s) => s.trim()).filter(Boolean);
  for (const single of parts) {
    const tokens = single.split(/\s+/).filter(Boolean);
    if (tokens.length === 0) continue;
    // Handle simple descendant and child combinators from right to left
    let idx = tokens.length - 1;
    if (!matchSimpleSelector(el, tokens[idx])) continue;
    idx -= 1;
    let cur = el.parentNode;
    let ok = true;
    while (idx >= 0) {
      if (tokens[idx] === ">") {
        idx -= 1;
        if (!cur || cur.nodeType !== 1 || !matchSimpleSelector(cur, tokens[idx])) {
          ok = false;
          break;
        }
        cur = cur.parentNode;
        idx -= 1;
      } else {
        let found = false;
        while (cur && cur.nodeType === 1) {
          if (matchSimpleSelector(cur, tokens[idx])) {
            found = true;
            cur = cur.parentNode;
            break;
          }
          cur = cur.parentNode;
        }
        if (!found) {
          ok = false;
          break;
        }
        idx -= 1;
      }
    }
    if (ok) return true;
  }
  return false;
}

class Element extends Node {
  constructor(tagName) {
    super(1);
    this.tagName = String(tagName).toUpperCase();
    this.nodeName = this.tagName;
    this._attrs = new Map();
    this.classList = new ClassList(this);
    this.style = new StyleMap();
    this.hidden = false;
    this.disabled = false;
    this.checked = false;
    this.selected = false;
    this.open = false;
    this._explicitValue = undefined;
    this.offsetWidth = 100;
    this.scrollTop = 0;
    this.scrollHeight = 100;
    this.dataset = new Proxy(
      {},
      {
        get: (_target, prop) => {
          const attrName = `data-${String(prop).replace(/([A-Z])/g, "-$1").toLowerCase()}`;
          return this._attrs.get(attrName);
        },
        set: (_target, prop, val) => {
          const attrName = `data-${String(prop).replace(/([A-Z])/g, "-$1").toLowerCase()}`;
          this._attrs.set(attrName, String(val));
          return true;
        },
      }
    );
  }
  get id() {
    return this._attrs.get("id") || "";
  }
  set id(v) {
    this._attrs.set("id", String(v));
  }
  get className() {
    return this._attrs.get("class") || "";
  }
  set className(v) {
    const s = String(v || "");
    this._attrs.set("class", s);
    this.classList._syncFromString(s);
  }
  get type() {
    return this._attrs.get("type") || "";
  }
  set type(v) {
    this._attrs.set("type", String(v));
  }
  get title() {
    return this._attrs.get("title") || "";
  }
  set title(v) {
    this._attrs.set("title", String(v));
  }
  get placeholder() {
    return this._attrs.get("placeholder") || "";
  }
  set placeholder(v) {
    this._attrs.set("placeholder", String(v));
  }
  get href() {
    return this._attrs.get("href") || "";
  }
  set href(v) {
    this._attrs.set("href", String(v));
  }
  get src() {
    return this._attrs.get("src") || "";
  }
  set src(v) {
    this._attrs.set("src", String(v));
  }
  get alt() {
    return this._attrs.get("alt") || "";
  }
  set alt(v) {
    this._attrs.set("alt", String(v));
  }
  get value() {
    if (this._explicitValue !== undefined) {
      return this._explicitValue;
    }
    if (this.tagName === "TEXTAREA") {
      return this.textContent;
    }
    if (this.tagName === "SELECT") {
      const opts = this.querySelectorAll("option");
      const sel = opts.find((o) => o.selected) || opts[0];
      return sel ? sel.value : "";
    }
    if (this.tagName === "OPTION") {
      return this._attrs.has("value") ? this._attrs.get("value") : this.textContent;
    }
    return this._attrs.get("value") || "";
  }
  set value(v) {
    const s = String(v ?? "");
    this._explicitValue = s;
    this._attrs.set("value", s);
    if (this.tagName === "SELECT") {
      for (const opt of this.querySelectorAll("option")) {
        opt.selected = opt.value === s;
      }
    }
  }
  set innerHTML(_v) {
    throw new Error("Safe-DOM violation: innerHTML assignment is strictly forbidden!");
  }
  set outerHTML(_v) {
    throw new Error("Safe-DOM violation: outerHTML assignment is strictly forbidden!");
  }
  setAttribute(name, value) {
    const key = String(name).toLowerCase();
    const strVal = String(value);
    if (key === "class") {
      this.className = strVal;
      return;
    }
    if (key === "style") {
      this.style.cssText = strVal;
      this._attrs.set("style", strVal);
      return;
    }
    if (key === "disabled") {
      this.disabled = true;
    } else if (key === "checked") {
      this.checked = true;
    } else if (key === "selected") {
      this.selected = true;
    } else if (key === "hidden") {
      this.hidden = true;
    } else if (key === "open") {
      this.open = true;
    } else if (key === "value") {
      this._explicitValue = strVal;
    }
    this._attrs.set(key, strVal);
  }
  getAttribute(name) {
    const key = String(name).toLowerCase();
    if (key === "class") return this.className || null;
    return this._attrs.has(key) ? this._attrs.get(key) : null;
  }
  hasAttribute(name) {
    const key = String(name).toLowerCase();
    if (key === "disabled") return Boolean(this.disabled || this._attrs.has("disabled"));
    if (key === "checked") return Boolean(this.checked || this._attrs.has("checked"));
    if (key === "selected") return Boolean(this.selected || this._attrs.has("selected"));
    if (key === "open") return Boolean(this.open || this._attrs.has("open"));
    return this._attrs.has(key);
  }
  removeAttribute(name) {
    const key = String(name).toLowerCase();
    if (key === "disabled") this.disabled = false;
    else if (key === "checked") this.checked = false;
    else if (key === "selected") this.selected = false;
    else if (key === "hidden") this.hidden = false;
    else if (key === "open") this.open = false;
    this._attrs.delete(key);
  }
  focus() {}
  blur() {}
  scrollIntoView() {}
  showModal() {
    this.open = true;
    this._attrs.set("open", "");
  }
  close() {
    this.open = false;
    this._attrs.delete("open");
  }
  closest(selector) {
    let cur = this;
    while (cur && cur.nodeType === 1) {
      if (matchesSelector(cur, selector)) return cur;
      cur = cur.parentNode;
    }
    return null;
  }
  querySelectorAll(selector) {
    const results = [];
    const walk = (node) => {
      for (const child of node.childNodes) {
        if (child.nodeType === 1) {
          if (matchesSelector(child, selector)) results.push(child);
          walk(child);
        }
      }
    };
    walk(this);
    return results;
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }
  click() {
    if (this.disabled) return;
    if (this.tagName === "INPUT" && this.type === "checkbox") {
      this.checked = !this.checked;
      this.dispatchEvent(new DomEvent("change"));
      return;
    }
    const ev = new DomEvent("click");
    this.dispatchEvent(ev);
    if (!ev.defaultPrevented && this.tagName === "BUTTON") {
      const btnType = (this.type || "submit").toLowerCase();
      if (btnType === "submit") {
        const form = this.closest("form");
        if (form) {
          form.dispatchEvent(new DomEvent("submit"));
        }
      }
    }
  }
}

class HTMLElement extends Element {}
class SVGElement extends Element {}

class Document extends Node {
  constructor() {
    super(9);
    this.documentElement = new HTMLElement("html");
    this.head = new HTMLElement("head");
    this.body = new HTMLElement("body");
    this.appendChild(this.documentElement);
    this.documentElement.appendChild(this.head);
    this.documentElement.appendChild(this.body);
  }
  createElement(tag) {
    return new HTMLElement(tag);
  }
  createElementNS(_ns, tag) {
    return new SVGElement(tag);
  }
  createTextNode(text) {
    return new Text(text);
  }
  getElementById(id) {
    const target = String(id);
    const walk = (node) => {
      for (const child of node.childNodes) {
        if (child.nodeType === 1) {
          if (child.id === target) return child;
          const found = walk(child);
          if (found) return found;
        }
      }
      return null;
    };
    return walk(this.documentElement);
  }
  querySelectorAll(selector) {
    return this.documentElement.querySelectorAll(selector);
  }
  querySelector(selector) {
    return this.documentElement.querySelector(selector);
  }
}

const localStorageImpl = new MemoryStorage();
const sessionStorageImpl = new MemoryStorage();
const documentImpl = new Document();

const windowTarget = new EventTargetNode();
const windowImpl = Object.assign(windowTarget, {
  document: documentImpl,
  localStorage: localStorageImpl,
  sessionStorage: sessionStorageImpl,
  location: {
    hash: "#haven",
    href: `${BASE_URL}/#haven`,
    origin: BASE_URL,
  },
  scrollY: 0,
  scrollTo() {},
  setTimeout: globalThis.setTimeout.bind(globalThis),
  clearTimeout: globalThis.clearTimeout.bind(globalThis),
  requestAnimationFrame(cb) {
    return globalThis.setTimeout(() => cb(Date.now()), 0);
  },
  cancelAnimationFrame(id) {
    globalThis.clearTimeout(id);
  },
  __printCalls: 0,
  __onPrint: null,
  print() {
    this.__printCalls += 1;
    if (typeof this.__onPrint === "function") {
      this.__onPrint();
    }
  },
});

// Real network fetch wrapper that resolves relative `/api/...` paths against BASE_URL
// and lets tests record requests or inject deterministic delays for race-condition tests.
const nativeFetch = globalThis.fetch.bind(globalThis);
const fetchLog = [];
let activeFetchInterceptor = null;

async function wrappedFetch(input, init = {}) {
  const rawUrl = typeof input === "string" ? input : String(input?.url || input);
  const fullUrl = /^https?:\/\//.test(rawUrl)
    ? rawUrl
    : `${BASE_URL}${rawUrl.startsWith("/") ? rawUrl : `/${rawUrl}`}`;
  const method = String(init?.method || "GET").toUpperCase();
  let parsedBody = null;
  if (typeof init?.body === "string") {
    try {
      parsedBody = JSON.parse(init.body);
    } catch {
      parsedBody = init.body;
    }
  }
  const logEntry = { url: rawUrl, fullUrl, method, body: parsedBody };
  fetchLog.push(logEntry);

  if (typeof activeFetchInterceptor === "function") {
    const intercepted = await activeFetchInterceptor(logEntry, () => nativeFetch(fullUrl, init));
    if (intercepted !== undefined) return intercepted;
  }
  return nativeFetch(fullUrl, init);
}

// Install globals cleanly before importing any production ES modules
function defineGlobal(name, value) {
  Object.defineProperty(globalThis, name, {
    value,
    writable: true,
    configurable: true,
  });
}

defineGlobal("window", windowImpl);
defineGlobal("self", windowImpl);
defineGlobal("document", documentImpl);
defineGlobal("Node", Node);
defineGlobal("Text", Text);
defineGlobal("Element", Element);
defineGlobal("HTMLElement", HTMLElement);
defineGlobal("SVGElement", SVGElement);
defineGlobal("Event", DomEvent);
defineGlobal("CustomEvent", DomEvent);
defineGlobal("localStorage", localStorageImpl);
defineGlobal("sessionStorage", sessionStorageImpl);
defineGlobal("location", windowImpl.location);
defineGlobal("navigator", {
  clipboard: {
    writeText: async () => {},
    readText: async () => "",
  },
});
defineGlobal("fetch", wrappedFetch);
windowImpl.fetch = wrappedFetch;
windowImpl.navigator = globalThis.navigator;

/* ============================================================================
 * 3. Helper Utilities (Real apiJson, Async Flushing, DOM Query Helpers)
 * ========================================================================== */
async function apiJson(url, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  const response = await fetch(url, { ...options, headers });
  const text = await response.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { detail: text };
    }
  }
  if (!response.ok) {
    const message = (data && data.detail) || `Request failed (${response.status})`;
    const err = new Error(message);
    err.status = response.status;
    err.data = data;
    throw err;
  }
  return data;
}

async function flushAsync(turns = 6) {
  for (let i = 0; i < turns; i += 1) {
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
}

async function waitFor(predicate, timeoutMs = 4000, label = "condition") {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const val = predicate();
    if (val) return val;
    await new Promise((resolve) => setTimeout(resolve, 15));
  }
  throw new Error(`Timed out waiting for ${label}`);
}

function findButton(root, matcher) {
  const buttons = root.querySelectorAll("button");
  return buttons.find((b) => {
    const txt = b.textContent.trim();
    return matcher instanceof RegExp ? matcher.test(txt) : txt.includes(matcher);
  }) || null;
}

function findAllButtons(root, matcher) {
  const buttons = root.querySelectorAll("button");
  return buttons.filter((b) => {
    const txt = b.textContent.trim();
    return matcher instanceof RegExp ? matcher.test(txt) : txt.includes(matcher);
  });
}

function makeFreshContainer() {
  for (const child of [...document.body.childNodes]) {
    child.remove();
  }
  document.body.className = "";
  const container = document.createElement("main");
  container.id = "test-stage";
  document.body.appendChild(container);
  return container;
}

function createHarnessContext({
  activeCharacter = null,
  mode = "play",
  subroute = "",
  pendingCombat = null,
  onNavigate = null,
  onDialogOpen = null,
  onAddToTracker = null,
  refereeMode = false,
  embedded = false,
} = {}) {
  let currentChar = activeCharacter;
  let currentMode = mode;
  let pendingCombatLaunch = pendingCombat;
  const charListeners = new Set();
  const openedDialogs = [];
  const navigations = [];

  const ctx = {
    el,
    clearEl,
    apiJson,
    mode: currentMode,
    subroute,
    refereeMode,
    embedded,
    onAddToTracker,
    audio: {
      playSfx() {},
    },
    getAppMode: () => currentMode,
    setAppMode(next) {
      currentMode = next;
      ctx.mode = next;
    },
    getActiveCharacter: () => currentChar,
    setActiveCharacterLocal(sheet) {
      currentChar = sheet;
      for (const fn of charListeners) fn(sheet);
    },
    async setActiveCharacter(charId) {
      const sheet = await apiJson(`/api/characters/${encodeURIComponent(charId)}`);
      currentChar = sheet;
      for (const fn of charListeners) fn(sheet);
      return sheet;
    },
    onActiveCharacterChange(fn) {
      charListeners.add(fn);
      return () => charListeners.delete(fn);
    },
    refreshActiveExplorerHud(sheet) {
      if (sheet && sheet.id) currentChar = sheet;
    },
    async refreshRoster() {
      return apiJson("/api/characters");
    },
    async updateCharacterById(charId, patch) {
      const updated = await apiJson(`/api/characters/${encodeURIComponent(charId)}`, {
        method: "PUT",
        body: JSON.stringify(patch),
      });
      if (currentChar && currentChar.id === updated.id) {
        currentChar = updated;
      }
      return updated;
    },
    consumePendingCombat() {
      const out = pendingCombatLaunch;
      pendingCombatLaunch = null;
      return out;
    },
    consumePendingCombatLaunch() {
      return ctx.consumePendingCombat();
    },
    launchCombat(opts) {
      pendingCombatLaunch = opts;
    },
    navigate(hash) {
      navigations.push(hash);
      window.location.hash = hash;
      if (typeof onNavigate === "function") onNavigate(hash);
    },
    setAtmosphericContext() {},
    openDialog(opts) {
      openedDialogs.push(opts);
      const dlg = document.createElement("dialog");
      dlg.id = "test-modal-dialog";
      dlg.className = "modal-dialog";
      dlg.showModal();
      if (opts?.content instanceof Node) {
        dlg.appendChild(opts.content);
      }
      document.body.appendChild(dlg);
      if (typeof onDialogOpen === "function") onDialogOpen(opts, dlg);
    },
    closeDialog() {
      const dlg = document.getElementById("test-modal-dialog");
      if (dlg) {
        dlg.close();
        dlg.remove();
      }
    },
    _openedDialogs: openedDialogs,
    _navigations: navigations,
  };
  return ctx;
}

async function createSavedExplorer({
  name,
  intelligence = 15,
  max_hp = 36,
  current_hp = 36,
  xp = 0,
  domars = 150,
  notes = "",
  inventory = [],
  equipped_weapons = [],
} = {}) {
  const payload = {
    character: {
      name,
      character_type: "Humanoid",
      attributes: {
        mental_strength: 12,
        intelligence,
        dexterity: 14,
        charisma: 12,
        constitution: 12,
        physical_strength: 14,
      },
      modifiers: {},
      max_hp,
      current_hp,
      armor_class: 8,
      xp,
      domars,
      gold: 0,
      notes,
      physical_mutations: [],
      mental_mutations: [],
      inventory,
      equipped_weapons,
      equipped_armor: null,
      equipped_shield: false,
    },
  };
  return apiJson("/api/characters", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

/* ============================================================================
 * 4. Import ACTUAL Unmodified Production ES Modules
 * ========================================================================== */
const { el, clearEl } = await import("/web/js/ui_shared.js?v=20");
const {
  combatModule,
  buildCombatEncounterKey,
  getActivePlayCombatSnapshot,
} = await import("/web/js/modules/combat.js?v=20");
const { expeditionModule } = await import("/web/js/modules/expedition.js?v=20");
const { havenModule } = await import("/web/js/modules/haven.js?v=20");
const { charactersModule } = await import("/web/js/modules/characters.js?v=20");
const { renderInlineArtifactExaminer } = await import("/web/js/modules/artifact_lab.js?v=20");
const { refereeModule } = await import("/web/js/modules/referee.js?v=20");
const { workshopModule } = await import("/web/js/modules/workshop.js?v=20");

/* ============================================================================
 * 5. Execute All 7 Critical Browser / Cross-Module Workflows
 * ========================================================================== */
const results = [];

async function runWorkflow(name, fn) {
  localStorage.clear();
  sessionStorage.clear();
  fetchLog.length = 0;
  activeFetchInterceptor = null;
  window.__onPrint = null;
  window.__printCalls = 0;

  try {
    await fn();
    results.push({ name, passed: true });
    console.log(`PASS: ${name}`);
  } catch (err) {
    results.push({ name, passed: false, error: err?.stack || String(err) });
    console.error(`FAIL: ${name}\n${err?.stack || err}`);
    throw err;
  }
}

// ----------------------------------------------------------------------------
// WORKFLOW 1: Combat Leave & Resume Continuity + Play/Referee Snapshot Isolation
// ----------------------------------------------------------------------------
await runWorkflow("1. Combat Leave & Resume Continuity + Play/Referee Snapshot Isolation", async () => {
  const explorer = await createSavedExplorer({
    name: "Jaxon Strider",
    max_hp: 36,
    current_hp: 36,
    equipped_weapons: [
      {
        id: "blaster-pistol",
        name: "Blaster Pistol",
        weapon_class: 11,
        damage_dice: "5d6",
        is_ranged: true,
        is_powered: true,
        shots_remaining: 10,
        max_shots: 10,
        notes: "Test energy sidearm",
      },
    ],
  });

  // Start a real expedition so expedition_state exists on the character
  const expStart = await apiJson("/api/expedition/start", {
    method: "POST",
    body: JSON.stringify({ char_id: explorer.id, seed: 101 }),
  });
  const activeExplorer = expStart.character;
  const sectorName = expStart.expedition.sector_name;
  const q = expStart.expedition.current_q;
  const r = expStart.expedition.current_r;
  const encKey = buildCombatEncounterKey({
    charId: activeExplorer.id,
    sectorName,
    q,
    r,
    creatureSlug: "hoop",
    encounterType: "encounter",
  });

  const pendingLaunch = {
    creatureSlug: "hoop",
    wild: false,
    fromExpedition: true,
    expeditionSector: sectorName,
    expeditionContext: {
      sector_name: sectorName,
      q,
      r,
      terrain: "ruins",
      terrain_label: "Ruins",
      encounter_type: "encounter",
    },
    encounterKey: encKey,
    returnRoute: "#wasteland",
    returnLabel: "Return to Wasteland",
    mode: "play",
  };

  // Mount real combat.js in Play Mode
  const container = makeFreshContainer();
  const ctx1 = createHarnessContext({
    activeCharacter: activeExplorer,
    mode: "play",
    pendingCombat: { ...pendingLaunch },
  });
  await combatModule.mount(container, ctx1);
  await flushAsync();

  const rawPlay1 = localStorage.getItem("gw_active_combat_play_v1");
  assert.ok(rawPlay1, "gw_active_combat_play_v1 must be populated after Play Mode combat start");
  assert.equal(
    localStorage.getItem("gw_active_combat_referee_v1"),
    null,
    "gw_active_combat_referee_v1 must remain empty during Play Mode combat"
  );

  const snap1 = JSON.parse(rawPlay1);
  assert.ok(snap1.combatId && snap1.combatId.length >= 8, "Snapshot must store server combatId");
  assert.equal(snap1.encounterKey, encKey, "Snapshot must store matching encounterKey");
  assert.ok(Array.isArray(snap1.monsters) && snap1.monsters.length > 0, "Encounter must have monsters");
  const originalCombatId = snap1.combatId;

  // Simulate Round 3 state (damaged & stunned monster #1, reduced Blaster Pistol ammo to 7)
  snap1.meleeRound = 3;
  snap1.fatigueRound = 3;
  snap1.monsters[0].current_hp = Math.min(4, Math.max(1, snap1.monsters[0].max_hp - 1));
  const damagedMonsterHp = snap1.monsters[0].current_hp;
  snap1.monsters[0].stunned_turns = 2;
  snap1.monsters[0].alive = true;
  snap1.explorer.equipped_weapons[0].shots_remaining = 7;
  localStorage.setItem("gw_active_combat_play_v1", JSON.stringify(snap1));

  // Navigate away (unmount)
  combatModule.unmount();

  // Verify expedition.js detects active Round 3 combat on this hex
  const expContainer = makeFreshContainer();
  const expCtx = createHarnessContext({ activeCharacter: activeExplorer, mode: "play" });
  await expeditionModule.mount(expContainer, expCtx);
  await flushAsync();
  assert.match(
    expContainer.textContent,
    /Combat In Progress — Round 3/,
    "expedition.js must display active Round 3 combat pill"
  );
  assert.match(
    expContainer.textContent,
    /Resume Active Combat \(Round 3\)/,
    "expedition.js must display Resume Active Combat (Round 3) CTA"
  );
  expeditionModule.unmount();

  // Re-mount combat.js with a FRESH pendingCombatLaunch for the SAME encounter
  const startsBeforeResume = fetchLog.filter((f) => f.url === "/api/combat/start").length;
  const container2 = makeFreshContainer();
  const ctx2 = createHarnessContext({
    activeCharacter: activeExplorer,
    mode: "play",
    pendingCombat: { ...pendingLaunch },
  });
  await combatModule.mount(container2, ctx2);
  await flushAsync();

  const startsAfterResume = fetchLog.filter((f) => f.url === "/api/combat/start").length;
  assert.equal(
    startsAfterResume,
    startsBeforeResume,
    "Re-mounting matching Play combat must RESUME without calling /api/combat/start again"
  );

  const resumedSnap = getActivePlayCombatSnapshot();
  assert.ok(resumedSnap, "Active Play combat snapshot must still be present after resume");
  assert.equal(resumedSnap.meleeRound, 3, "Resumed combat must stay on Round 3");
  assert.equal(resumedSnap.combatId, originalCombatId, "Resumed combat must retain original combatId");
  assert.equal(
    resumedSnap.monsters[0].current_hp,
    damagedMonsterHp,
    "Enemy #1 must retain damaged HP (never reset to full)"
  );
  assert.equal(
    resumedSnap.monsters[0].stunned_turns,
    2,
    "Enemy #1 must retain stunned_turns = 2"
  );
  assert.equal(
    resumedSnap.explorer.equipped_weapons[0].shots_remaining,
    7,
    "Weapon must retain reduced ammo (7 shots remaining)"
  );
  assert.match(container2.textContent, /Round 3/i, "Rendered combat UI must reflect Round 3");
  combatModule.unmount();

  // Verify Referee Mode combat uses gw_active_combat_referee_v1 without colliding with Play Mode
  const refContainer = makeFreshContainer();
  const refCtx = createHarnessContext({
    activeCharacter: activeExplorer,
    mode: "referee",
    pendingCombat: {
      creatureSlug: "badder",
      wild: false,
      fromExpedition: false,
      mode: "referee",
    },
  });
  await combatModule.mount(refContainer, refCtx);
  await flushAsync();

  const rawRefSnap = localStorage.getItem("gw_active_combat_referee_v1");
  assert.ok(rawRefSnap, "Referee combat must persist under gw_active_combat_referee_v1");
  const refSnap = JSON.parse(rawRefSnap);
  assert.equal(refSnap.combatMode, "referee", "Referee snapshot mode must be 'referee'");
  assert.equal(refSnap.creature.slug, "badder", "Referee snapshot must track badder encounter");

  // Confirm Play Mode snapshot was completely untouched by Referee combat
  const playSnapAfterRef = JSON.parse(localStorage.getItem("gw_active_combat_play_v1"));
  assert.equal(playSnapAfterRef.meleeRound, 3, "Play snapshot must remain on Round 3");
  assert.equal(playSnapAfterRef.combatId, originalCombatId, "Play snapshot combatId untouched");
  assert.equal(playSnapAfterRef.creature.slug, "hoop", "Play snapshot creature untouched");
  assert.equal(playSnapAfterRef.monsters[0].current_hp, damagedMonsterHp, "Play monster HP untouched");
  combatModule.unmount();
});

// ----------------------------------------------------------------------------
// WORKFLOW 2: Combat Medi-Kit Healing From Live Combat HP
// ----------------------------------------------------------------------------
await runWorkflow("2. Combat Medi-Kit Healing From Live Combat HP", async () => {
  const explorer = await createSavedExplorer({
    name: "Maren Medic",
    max_hp: 36,
    current_hp: 36, // Saved on disk at FULL HP!
    inventory: [
      {
        name: "Medi-Kit",
        quantity: 1,
        notes: "Restores 3d6 HP",
      },
    ],
  });

  // Start real combat via combat.js
  const container = makeFreshContainer();
  const ctx = createHarnessContext({
    activeCharacter: explorer,
    mode: "play",
    pendingCombat: {
      creatureSlug: "hoop",
      wild: false,
      fromExpedition: false,
      mode: "play",
    },
  });
  await combatModule.mount(container, ctx);
  await flushAsync();

  // Simulate live combat damage: drop live combat HP to 5/36 while saved disk HP stays 36/36
  const snap = JSON.parse(localStorage.getItem("gw_active_combat_play_v1"));
  assert.ok(snap && Array.isArray(snap.usableInventory), "Snapshot must include usableInventory");
  assert.ok(
    snap.usableInventory.some((u) => String(u.inventory_name || u.display_name || "").toLowerCase().includes("medi-kit")),
    "Combat Pack must include Medi-Kit"
  );
  snap.explorer.current_hp = 5;
  localStorage.setItem("gw_active_combat_play_v1", JSON.stringify(snap));
  combatModule.unmount();

  // Confirm saved disk character is STILL at 36/36 right before combat pack heal
  const diskBefore = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`);
  assert.equal(diskBefore.current_hp, 36, "Disk character HP must still be 36/36 before pack heal");

  // Re-mount combat.js (restores wounded 5/36 live combat state)
  const container2 = makeFreshContainer();
  const ctx2 = createHarnessContext({
    activeCharacter: diskBefore,
    mode: "play",
  });
  await combatModule.mount(container2, ctx2);
  await flushAsync();
  assert.match(container2.textContent, /5 \/ 36/, "Explorer must render at live wounded 5 / 36 HP");

  // Click real Combat Pack Medi-Kit button (.combat-pack-heal) -> hits live POST /api/combat/use-inventory
  const mediKitBtn = container2.querySelector(".combat-pack-heal");
  assert.ok(mediKitBtn, "Combat Pack Medi-Kit Heal button (.combat-pack-heal) must be rendered");
  assert.equal(mediKitBtn.disabled, false, "Medi-Kit Heal button must be enabled while wounded");

  let useInvResp = null;
  activeFetchInterceptor = async (entry, proceed) => {
    const resp = await proceed();
    if (entry.url === "/api/combat/use-inventory") {
      const clone = resp.clone();
      useInvResp = await clone.json();
    }
    return resp;
  };

  mediKitBtn.click();
  await waitFor(() => useInvResp !== null, 4000, "POST /api/combat/use-inventory response");
  await flushAsync();
  activeFetchInterceptor = null;

  const useInvReq = fetchLog.find((f) => f.url === "/api/combat/use-inventory");
  assert.ok(useInvReq, "POST /api/combat/use-inventory must be invoked");
  assert.equal(
    useInvReq.body.current_combat_hp,
    5,
    "Frontend must send live current_combat_hp = 5 to /api/combat/use-inventory"
  );

  const healedHp = Number(useInvResp.healed_hp);
  assert.ok(healedHp >= 3 && healedHp <= 18, `Medi-Kit 3d6 heal must be in [3, 18], got ${healedHp}`);
  const expectedHp = 5 + healedHp;
  assert.equal(
    useInvResp.new_combat_hp,
    expectedHp,
    `new_combat_hp must be 5 + ${healedHp} = ${expectedHp} (never jumping to 36)`
  );
  assert.ok(expectedHp < 36, "Expected healed HP must strictly be below full 36/36");

  // Verify live DOM & persisted snapshot reflect exact healed HP
  assert.match(
    container2.textContent,
    new RegExp(`${expectedHp} / 36`),
    `Combat DOM must show healed HP ${expectedHp} / 36`
  );
  const snapAfter = JSON.parse(localStorage.getItem("gw_active_combat_play_v1"));
  assert.equal(snapAfter.explorer.current_hp, expectedHp, "Persisted live combat HP must match");

  // Verify disk character was updated to exact expectedHp and Medi-Kit consumed
  const diskAfter = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`);
  assert.equal(diskAfter.current_hp, expectedHp, "Server character HP must save exact healed HP");
  assert.equal(diskAfter.inventory.length, 0, "Consumed Medi-Kit must be removed from inventory");

  combatModule.unmount();
});

// ----------------------------------------------------------------------------
// WORKFLOW 3: Character Notes Partial Save & Offline Bio Preserving Unsaved Notes
// ----------------------------------------------------------------------------
await runWorkflow("3. Character Notes Partial Save & Offline Bio Preserving Unsaved Notes", async () => {
  const explorer = await createSavedExplorer({
    name: "Talia Archivist",
    xp: 100,
    domars: 50,
    notes: "Original field notes",
    inventory: [{ name: "Rope (15m)", quantity: 1, notes: "Hemp" }],
  });

  const container = makeFreshContainer();
  const ctx = createHarnessContext({
    activeCharacter: explorer,
    mode: "play",
    subroute: "sheet",
  });
  await charactersModule.mount(container, ctx);
  await flushAsync();

  // Mutate XP, Domars, and Inventory DIRECTLY on the server (simulating external combat/expedition progress)
  await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`, {
    method: "PUT",
    body: JSON.stringify({
      xp: 2450,
      domars: 375,
      inventory: [
        { name: "Rope (15m)", quantity: 1, notes: "Hemp" },
        { name: "Fusion Rifle", quantity: 1, notes: "Salvaged in Sector 4" },
      ],
    }),
  });

  // Switch to the "Mutations & Bio" tab where Origin, Backstory & Campaign Notes live
  const mutBioTabBtn = findButton(container, "Mutations & Bio");
  assert.ok(mutBioTabBtn, "Mutations & Bio sheet tab must exist");
  mutBioTabBtn.click();
  await flushAsync();

  // Edit Notes textarea in the mounted sheet & trigger Save
  const notesArea =
    container.querySelector("#sheet-notes-textarea") ||
    container.querySelectorAll("textarea").find((ta) => ta.placeholder.includes("Campaign notes"));
  assert.ok(notesArea, "Notes textarea must exist on Explorer Sheet");
  notesArea.value = "Updated notes: Vault hatch hidden beneath Reactor 9";
  notesArea.dispatchEvent(new Event("input"));

  const putCountBefore = fetchLog.filter(
    (f) => f.method === "PUT" && f.url === `/api/characters/${explorer.id}`
  ).length;
  const saveNotesBtn = findButton(container, "Save Origin, Bio & Notes");
  assert.ok(saveNotesBtn, "Save Origin, Bio & Notes button must exist");
  saveNotesBtn.click();

  await waitFor(
    () =>
      fetchLog.filter((f) => f.method === "PUT" && f.url === `/api/characters/${explorer.id}`)
        .length > putCountBefore,
    4000,
    "partial PUT /api/characters/{id}"
  );
  await flushAsync();

  // Verify PUT payload was strictly partial (no xp/domars/inventory overwrite!)
  const partialPut = fetchLog
    .filter((f) => f.method === "PUT" && f.url === `/api/characters/${explorer.id}`)
    .at(-1);
  assert.equal("xp" in partialPut.body, false, "Partial notes save must NOT include xp");
  assert.equal("domars" in partialPut.body, false, "Partial notes save must NOT include domars");
  assert.equal("inventory" in partialPut.body, false, "Partial notes save must NOT include inventory");
  assert.equal(
    partialPut.body.notes,
    "Updated notes: Vault hatch hidden beneath Reactor 9",
    "Partial save must include new notes"
  );

  // Verify server retains BOTH the new Notes AND the newer server-side XP/Domars/Inventory
  const afterSave = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`);
  assert.equal(afterSave.notes, "Updated notes: Vault hatch hidden beneath Reactor 9");
  assert.equal(afterSave.xp, 2450, "Server XP must be preserved");
  assert.equal(afterSave.domars, 375, "Server Domars must be preserved");
  assert.equal(afterSave.inventory.length, 2, "Server Inventory must keep both items");
  assert.equal(afterSave.inventory[1].name, "Fusion Rifle", "Server salvaged item must be preserved");

  // Part B: Type unsaved text into Notes textarea -> click Generate Offline Bio -> preserve unsaved Notes
  const notesArea2 = container
    .querySelectorAll("textarea")
    .find((ta) => ta.placeholder.includes("Campaign notes"));
  assert.ok(notesArea2, "Notes textarea must exist after save rerender");
  const unsavedNote = "UNSAVED SECRET CLUE — DO NOT CLOBBER ON BIO GEN";
  notesArea2.value = unsavedNote;
  notesArea2.dispatchEvent(new Event("input"));

  const bioCallsBefore = fetchLog.filter((f) => f.url === "/api/characters/generate-bio").length;
  const genBioBtn = findButton(container, "Generate Offline 1978 Bio");
  assert.ok(genBioBtn, "Generate Offline 1978 Bio button must exist");
  genBioBtn.click();

  await waitFor(
    () =>
      fetchLog.filter((f) => f.url === "/api/characters/generate-bio").length > bioCallsBefore &&
      fetchLog.filter((f) => f.method === "PUT" && f.url === `/api/characters/${explorer.id}`)
        .length >
        putCountBefore + 1,
    4000,
    "generate-bio + partial PUT"
  );
  await flushAsync();

  const bioReq = fetchLog.find((f) => f.url === "/api/characters/generate-bio");
  assert.equal(
    bioReq.body.apply_to_character,
    false,
    "Generate Offline Bio on Sheet must pass apply_to_character: false"
  );

  const afterBioServer = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`);
  assert.ok(
    afterBioServer.origin && afterBioServer.origin.length > 0,
    "Offline bio generation must persist generated Origin"
  );
  assert.ok(
    afterBioServer.backstory && afterBioServer.backstory.length > 0,
    "Offline bio generation must persist generated Backstory"
  );
  assert.equal(
    afterBioServer.notes,
    "Updated notes: Vault hatch hidden beneath Reactor 9",
    "Server notes remain at last saved value while unsaved edits stay local"
  );

  const notesAreaAfterBio = container
    .querySelectorAll("textarea")
    .find((ta) => ta.placeholder.includes("Campaign notes"));
  assert.ok(notesAreaAfterBio, "Notes textarea must still exist after bio generation");
  assert.equal(
    notesAreaAfterBio.value,
    unsavedNote,
    "Unsaved Notes textarea text MUST be preserved intact after Generate Offline Bio"
  );

  charactersModule.unmount();
});

// ----------------------------------------------------------------------------
// WORKFLOW 4: Haven Async Race-Condition Guard
// ----------------------------------------------------------------------------
await runWorkflow("4. Haven Async Race-Condition Guard", async () => {
  const explorerA = await createSavedExplorer({ name: "Aria Slow-Link", domars: 111 });
  const explorerB = await createSavedExplorer({ name: "Bram Fast-Link", domars: 222 });

  let releaseExplorerA;
  const explorerAGate = new Promise((resolve) => {
    releaseExplorerA = resolve;
  });
  let explorerAIntercepted = false;

  activeFetchInterceptor = async (entry, proceed) => {
    if (entry.url.includes(explorerA.id) && entry.url.includes("/haven")) {
      explorerAIntercepted = true;
      await explorerAGate;
    }
    return proceed();
  };

  const container = makeFreshContainer();
  const ctx = createHarnessContext({
    activeCharacter: explorerA,
    mode: "play",
    subroute: "cantina",
  });

  // Start mounting Haven for Explorer A (will pause on delayed /haven response)
  const mountPromise = havenModule.mount(container, ctx);
  await waitFor(() => explorerAIntercepted, 4000, "Explorer A Haven fetch in-flight");

  // Switch Active Explorer to Explorer B (fast response!) while Explorer A is still pending
  ctx.setActiveCharacterLocal(explorerB);
  await waitFor(
    () => container.textContent.includes("Bram Fast-Link"),
    4000,
    "Haven rendering Explorer B"
  );

  // Now release Explorer A's delayed response!
  releaseExplorerA();
  await mountPromise;
  await flushAsync(8);
  activeFetchInterceptor = null;

  // Assert Haven STILL displays Explorer B and NOT Explorer A
  assert.match(container.textContent, /Bram Fast-Link/, "Haven must display Explorer B");
  assert.equal(
    container.textContent.includes("Aria Slow-Link"),
    false,
    "Stale delayed response for Explorer A must NEVER overwrite Explorer B in Haven"
  );

  // Trigger a real Haven action button (e.g. Talk to NPC or Hear Rumor) and verify char_id === explorerB.id
  const actionBtn =
    findButton(container, /Hear .*Rumor/i) ||
    findButton(container, /Speak with|Talk/i) ||
    findButton(container, /Accept Contract/i);
  assert.ok(actionBtn, "Haven Cantina must expose an interactive haven-action button");

  const actionCountBefore = fetchLog.filter((f) => f.url === "/api/expedition/haven-action").length;
  actionBtn.click();
  await waitFor(
    () => fetchLog.filter((f) => f.url === "/api/expedition/haven-action").length > actionCountBefore,
    4000,
    "POST /api/expedition/haven-action"
  );
  await flushAsync();

  const havenActionReq = fetchLog.filter((f) => f.url === "/api/expedition/haven-action").at(-1);
  assert.equal(
    havenActionReq.body.char_id,
    explorerB.id,
    "Haven action must fire strictly against Explorer B's ID, never Explorer A's ID"
  );

  havenModule.unmount();
});

// ----------------------------------------------------------------------------
// WORKFLOW 5: Artifact Practice Lockdown & Server-Locked Owned Relic
// ----------------------------------------------------------------------------
await runWorkflow("5. Artifact Practice Lockdown & Server-Locked Owned Relic", async () => {
  const explorer = await createSavedExplorer({
    name: "Nora Tinker",
    intelligence: 18, // -3 modifier on examination charts for fast deterministic solving
    xp: 0,
    domars: 100,
    inventory: [], // 0 unidentified relics!
  });

  // Part A: Practice Mode lockdown with 0 unidentified relics
  const container = makeFreshContainer();
  const ctx = createHarnessContext({
    activeCharacter: explorer,
    mode: "play",
  });
  const handle = await renderInlineArtifactExaminer(container, ctx, {
    character: explorer,
    allowManualSelect: false,
    allowSell: true,
    locationLabel: "Haven Bench",
  });
  await flushAsync();

  const openPracticeBtn = findButton(container, "Open Practice Chart Simulator");
  assert.ok(openPracticeBtn, "Empty bench must offer Open Practice Chart Simulator button");
  openPracticeBtn.click();
  await waitFor(() => findButton(container, /Roll Until Result/i), 4000, "Practice stepper render");

  // Run practice examination until terminal F ("Figured Out (F)!") is reached
  let solvedPractice = false;
  for (let attempt = 0; attempt < 25; attempt += 1) {
    const rollUntil = findButton(container, /Roll Until Result/i);
    if (rollUntil && !rollUntil.disabled) {
      rollUntil.click();
      await waitFor(
        () =>
          container.textContent.includes("Figured Out (F)!") ||
          container.textContent.includes("Mishap (Skull & Crossbones)!"),
        4000,
        "Practice examination terminal node"
      );
      await flushAsync(2);
    }
    if (container.textContent.includes("Figured Out (F)!")) {
      solvedPractice = true;
      break;
    }
    const restartBtn = findButton(container, /Restart/i);
    assert.ok(restartBtn, "Restart button must be available after mishap");
    restartBtn.click();
    await flushAsync(2);
  }
  assert.ok(solvedPractice, "Practice simulator must reach terminal node F");

  assert.match(
    container.textContent,
    /Practice Simulation Complete — No Permanent Loot or XP Awarded/,
    "Practice completion banner must explicitly confirm zero loot/XP"
  );
  assert.equal(findButton(container, /Equip Now/i), null, "ZERO Equip Now buttons in Practice Mode");
  assert.equal(findButton(container, /Stash in Pack/i), null, "ZERO Stash in Pack buttons in Practice Mode");
  assert.equal(findButton(container, /Sell at Haven/i), null, "ZERO Sell buttons in Practice Mode");
  assert.equal(
    fetchLog.filter((f) => f.url === "/api/artifacts/claim-identified").length,
    0,
    "Practice Mode must NEVER call /api/artifacts/claim-identified"
  );

  const explorerAfterPractice = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`);
  assert.equal(explorerAfterPractice.xp, 0, "Explorer XP must remain unchanged after Practice Mode");
  assert.equal(explorerAfterPractice.domars, 100, "Explorer Domars must remain unchanged");
  assert.equal(explorerAfterPractice.inventory.length, 0, "Explorer inventory must remain empty");
  handle.destroy();

  // Part B: Give explorer a real owned Unidentified Ancient Relic & open examiner TWICE
  const withRelic = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`, {
    method: "PUT",
    body: JSON.stringify({
      inventory: [
        {
          name: "Unidentified Ancient Relic (Chart B, Vault Salvage)",
          quantity: 1,
          notes: "Recovered from ruined vault · Condition: Good (60% works).",
        },
      ],
    }),
  });

  const inspectResponses = [];
  activeFetchInterceptor = async (entry, proceed) => {
    const resp = await proceed();
    if (entry.url === "/api/artifacts/inspect-relic") {
      inspectResponses.push(await resp.clone().json());
    }
    return resp;
  };

  // First open
  const c1 = makeFreshContainer();
  const ctx1 = createHarnessContext({ activeCharacter: withRelic, mode: "play" });
  const h1 = await renderInlineArtifactExaminer(c1, ctx1, {
    character: withRelic,
    inventoryIndex: 0,
    allowManualSelect: false,
    allowSell: true,
  });
  await flushAsync();
  assert.equal(inspectResponses.length, 1, "First open must call POST /api/artifacts/inspect-relic");
  assert.equal(inspectResponses[0].locked, true, "Relic must be server-locked");
  assert.match(c1.textContent, /Identity Locked/, "UI must display Identity Locked badge");
  h1.destroy();

  // Second open (re-fetching updated sheet from server just like real app)
  const reloadedChar = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`);
  const c2 = makeFreshContainer();
  const ctx2 = createHarnessContext({ activeCharacter: reloadedChar, mode: "play" });
  const h2 = await renderInlineArtifactExaminer(c2, ctx2, {
    character: reloadedChar,
    inventoryIndex: 0,
    allowManualSelect: false,
    allowSell: true,
  });
  await flushAsync();
  activeFetchInterceptor = null;

  assert.equal(inspectResponses.length, 2, "Second open must call POST /api/artifacts/inspect-relic");
  assert.equal(
    inspectResponses[1].chart,
    inspectResponses[0].chart,
    "Server-locked relic chart must stay identical across reopens"
  );
  assert.equal(
    inspectResponses[1].condition,
    inspectResponses[0].condition,
    "Server-locked relic condition must stay identical across reopens"
  );
  assert.equal(
    inspectResponses[1].condition_chance,
    inspectResponses[0].condition_chance,
    "Server-locked relic condition_chance must stay identical across reopens"
  );
  assert.equal(
    inspectResponses[1].mystery_prompt,
    inspectResponses[0].mystery_prompt,
    "Server-locked relic mystery_prompt must stay identical across reopens"
  );
  h2.destroy();
});

// ----------------------------------------------------------------------------
// WORKFLOW 6: Referee Prep -> Live HP Tracker + Reload Persistence + Overwrite
//             Confirmation + Packet Print (Spoiler-Free Handouts)
// ----------------------------------------------------------------------------
await runWorkflow(
  "6. Referee Prep -> Live HP Tracker + Reload Persistence + Overwrite Confirm + Packet Print",
  async () => {
    // Prepare a deterministic encounter card (with combatants) & hoard (with secret artifacts) via live API
    let encCard = null;
    for (let seed = 1; seed <= 40; seed += 1) {
      const candidate = await apiJson("/api/referee/encounter-card", {
        method: "POST",
        body: JSON.stringify({ terrain: "ruins", party_size: 4, include_salvage: true, seed }),
      });
      if (Array.isArray(candidate.combatants) && candidate.combatants.length > 0 && candidate.combatants[0].max_hp >= 6) {
        encCard = candidate;
        break;
      }
    }
    assert.ok(encCard, "Must obtain a live encounter card with combatants");

    const hoard = await apiJson("/api/referee/prep/hoard", {
      method: "POST",
      body: JSON.stringify({ tier: "vault_hoard", seed: 77 }),
    });
    assert.ok(
      Array.isArray(hoard.artifacts) && hoard.artifacts.length > 0,
      "Tech Vault hoard must include secret Ancient artifacts"
    );
    const secretArtifactNames = hoard.artifacts
      .map((a) => String(a.secret_name || "").trim())
      .filter(Boolean);
    assert.ok(secretArtifactNames.length > 0, "Hoard artifacts must have secret_name entries");

    const location = await apiJson("/api/referee/prep/location", {
      method: "POST",
      body: JSON.stringify({ kind: "random", terrain: "ruins", seed: 19 }),
    });

    // Mount real referee.js in Prep mode & create packet through the Binder UI
    const container = makeFreshContainer();
    const ctx = createHarnessContext({ mode: "referee", subroute: "prep" });
    await refereeModule.mount(container, ctx);
    await flushAsync();

    const binderTabBtn = findButton(container, /Session Prep Binder/i);
    assert.ok(binderTabBtn, "Session Prep Binder subtab must exist");
    binderTabBtn.click();
    await flushAsync();

    const titleInput = container
      .querySelectorAll("input")
      .find((i) => i.placeholder.includes("Glass Crater Silo"));
    assert.ok(titleInput, "New Packet title input must exist");
    titleInput.value = "Session 7: Reactor Vault";
    const createBtn = findButton(container, "+ New Packet");
    assert.ok(createBtn, "+ New Packet submit button must exist");
    createBtn.click();

    await waitFor(
      () => fetchLog.some((f) => f.method === "POST" && f.url === "/api/referee/packets"),
      4000,
      "POST /api/referee/packets"
    );
    await flushAsync();

    // Pin our live encounter, hoard, and location into the created packet via live PUT /api/referee/packets/{slug}
    const packetsList = await apiJson("/api/referee/packets");
    assert.equal(packetsList.length, 1, "Created packet must be listed on server");
    const pktSlug = packetsList[0].slug;
    await apiJson(`/api/referee/packets/${encodeURIComponent(pktSlug)}`, {
      method: "PUT",
      body: JSON.stringify({
        locations: [location],
        encounters: [encCard],
        hoards: [hoard],
      }),
    });

    // Reload referee module cleanly into Prep -> Binder so activePacket renders the pinned encounter
    refereeModule.unmount();
    const { refereeModule: refReloaded1 } = await import("/web/js/modules/referee.js?v=20&reload=1");
    const cPrep = makeFreshContainer();
    const ctxPrep = createHarnessContext({ mode: "referee", subroute: "prep" });
    await refReloaded1.mount(cPrep, ctxPrep);
    await flushAsync();
    const binderTab2 = findButton(cPrep, /Session Prep Binder/i);
    if (binderTab2) binderTab2.click();
    await flushAsync();

    // Click "▶ Load Into Live HP Tracker" on the pinned encounter card
    const loadLiveBtn = findButton(cPrep, "Load Into Live HP Tracker");
    assert.ok(loadLiveBtn, "Pinned encounter must render '▶ Load Into Live HP Tracker' button");
    loadLiveBtn.click();
    await flushAsync();

    // Verify navigation to #referee/live and mount Live tracker view
    assert.ok(
      ctxPrep._navigations.includes("#referee/live") ||
        cPrep.textContent.includes(encCard.combatants[0].label),
      "Loading encounter must switch to Live HP Tracker"
    );
    refReloaded1.unmount();

    // Mount Live view and reduce Monster #1 HP via real "-5" button
    const cLive = makeFreshContainer();
    const ctxLive = createHarnessContext({ mode: "referee", subroute: "live" });
    await refReloaded1.mount(cLive, ctxLive);
    await flushAsync();

    const initialHp = Number(encCard.combatants[0].max_hp);
    const expectedReducedHp = Math.max(0, initialHp - 5);
    assert.match(
      cLive.textContent,
      new RegExp(`${initialHp} / ${initialHp} HP`),
      "Monster #1 must start at full HP in Live HP Tracker"
    );

    const minus5Btn = findButton(cLive, /^-5$/);
    assert.ok(minus5Btn, "Live HP Tracker must render '-5' HP button");
    minus5Btn.click();
    await flushAsync();

    assert.match(
      cLive.textContent,
      new RegExp(`${expectedReducedHp} / ${initialHp} HP`),
      "Monster #1 HP must drop by 5 in DOM"
    );
    const persistedRaw = localStorage.getItem("gw_referee_live_tracker_v1");
    assert.ok(persistedRaw, "gw_referee_live_tracker_v1 must be saved in localStorage");
    const persisted = JSON.parse(persistedRaw);
    assert.equal(
      persisted.combatants[0].current_hp,
      expectedReducedHp,
      "Persisted tracker must record exact reduced HP"
    );

    // Unmount and SIMULATE TRUE BROWSER RELOAD (brand-new module instance with fresh refState!)
    refReloaded1.unmount();
    const { refereeModule: refReloaded2 } = await import("/web/js/modules/referee.js?v=20&reload=2");
    const cAfterReload = makeFreshContainer();
    const ctxAfterReload = createHarnessContext({ mode: "referee", subroute: "live" });
    await refReloaded2.mount(cAfterReload, ctxAfterReload);
    await flushAsync();

    assert.match(
      cAfterReload.textContent,
      new RegExp(`${expectedReducedHp} / ${initialHp} HP`),
      "After full browser reload, monster #1 reduced HP MUST restore from gw_referee_live_tracker_v1"
    );

    // Attempt to roll a new terrain encounter while combatants are active -> MUST open overwrite confirmation dialog!
    const rollEncBtn = findButton(cAfterReload, "Roll Terrain Encounter");
    assert.ok(rollEncBtn, "Roll Terrain Encounter button must exist");
    rollEncBtn.click();
    await flushAsync();

    assert.equal(
      ctxAfterReload._openedDialogs.length,
      1,
      "Rolling a new encounter while tracker is active must open confirmation dialog"
    );
    assert.match(
      ctxAfterReload._openedDialogs[0].title,
      /Active Combatant Tracker in Progress/i,
      "Confirmation dialog must warn about active combatants"
    );
    const dialogEl = document.getElementById("test-modal-dialog");
    assert.ok(findButton(dialogEl, "Replace Active Encounter"), "Dialog must offer Replace Active Encounter");
    assert.ok(findButton(dialogEl, "Append to Current Tracker"), "Dialog must offer Append to Current Tracker");
    const cancelBtn = findButton(dialogEl, "Cancel");
    assert.ok(cancelBtn, "Dialog must offer Cancel");
    cancelBtn.click();
    await flushAsync();

    // Verify cancelling kept monster #1's reduced HP intact
    assert.match(
      cAfterReload.textContent,
      new RegExp(`${expectedReducedHp} / ${initialHp} HP`),
      "Cancelling overwrite dialog must preserve active monster HP"
    );
    refReloaded2.unmount();

    // Switch to Prep -> Session Prep Binder and trigger "Print Packet"
    const cPrint = makeFreshContainer();
    const ctxPrint = createHarnessContext({ mode: "referee", subroute: "prep" });
    await refReloaded2.mount(cPrint, ctxPrint);
    await flushAsync();
    const binderTab3 = findButton(cPrint, /Session Prep Binder/i);
    if (binderTab3) binderTab3.click();
    await flushAsync();

    let inspectedDuringPrint = false;
    window.__onPrint = () => {
      inspectedDuringPrint = true;
      const printRoot = document.getElementById("gw-print-packet-root");
      assert.ok(printRoot, "#gw-print-packet-root must be mounted during window.print()");
      assert.equal(
        printRoot.parentNode,
        document.body,
        "#gw-print-packet-root must be a direct child of document.body"
      );
      assert.equal(
        document.body.classList.contains("is-printing-packet"),
        true,
        "document.body.classList must have 'is-printing-packet' during print"
      );

      const refSection = printRoot.querySelector(".print-referee-section");
      const pageBreak = printRoot.querySelector(".print-page-break");
      const playerSection = printRoot.querySelector(".print-player-section");
      const hpCheckboxes = printRoot.querySelectorAll(".print-hp-checkbox");

      assert.ok(refSection, "Print root must contain .print-referee-section");
      assert.match(refSection.textContent, /REFEREE EYES ONLY/i, "Section 1 must be labeled REFEREE EYES ONLY");
      assert.ok(hpCheckboxes.length > 0, "Print root must render HP checkboxes (.print-hp-checkbox)");
      assert.ok(
        hpCheckboxes.some((cb) => cb.textContent.includes("☐")),
        "HP checkboxes must include ☐ symbols"
      );
      assert.ok(pageBreak, "Print root must include .print-page-break between Referee and Player sections");
      assert.ok(playerSection, "Print root must contain .print-player-section");
      assert.match(
        playerSection.textContent,
        /PLAYER READ-ALOUD HANDOUTS/i,
        "Section 2 must be labeled PLAYER READ-ALOUD HANDOUTS"
      );

      // Verify EVERY secret artifact name is in Referee Eyes Only and ZERO leak into Player Handouts!
      const playerLower = playerSection.textContent.toLowerCase();
      const refLower = refSection.textContent.toLowerCase();
      for (const secretName of secretArtifactNames) {
        assert.ok(
          refLower.includes(secretName.toLowerCase()),
          `Referee section must include secret artifact '${secretName}'`
        );
        assert.equal(
          playerLower.includes(secretName.toLowerCase()),
          false,
          `SPOILER LEAK: Secret artifact '${secretName}' must NEVER appear in Player Handouts!`
        );
      }
    };

    const printBtn = findButton(cPrint, "Print Packet");
    assert.ok(printBtn, "Binder must expose 'Print Packet' button");
    printBtn.click();
    await waitFor(() => inspectedDuringPrint, 4000, "window.print() execution");
    assert.equal(window.__printCalls, 1, "window.print() must be invoked exactly once");

    // Trigger afterprint and verify clean DOM teardown
    window.dispatchEvent(new Event("afterprint"));
    assert.equal(
      document.getElementById("gw-print-packet-root"),
      null,
      "#gw-print-packet-root must be cleaned up on afterprint"
    );
    assert.equal(
      document.body.classList.contains("is-printing-packet"),
      false,
      "body.is-printing-packet must be removed on afterprint"
    );

    refReloaded2.unmount();
  }
);

// ----------------------------------------------------------------------------
// WORKFLOW 7: Play Mode Boundary & Workshop Referee Tracker Handoff
// ----------------------------------------------------------------------------
await runWorkflow("7. Play Mode Boundary & Workshop Referee Tracker Handoff", async () => {
  const explorer = await createSavedExplorer({
    name: "Kael Boundary-Check",
    domars: 250,
    xp: 500,
    inventory: [{ name: "Canteen", quantity: 1, notes: "" }],
  });

  // Part A: characters.js in Play Mode must hide Referee manual XP & free-grant equipment controls
  const cPlay = makeFreshContainer();
  const playCtx = createHarnessContext({
    activeCharacter: explorer,
    mode: "play",
    subroute: "sheet",
  });
  await charactersModule.mount(cPlay, playCtx);
  await flushAsync();

  // Overview tab checks (Play Mode)
  assert.equal(
    cPlay.textContent.includes("Award Referee XP"),
    false,
    "Play Mode must hide Award Referee XP form"
  );
  assert.equal(
    findButton(cPlay, "Award XP"),
    null,
    "Play Mode must hide Award XP button"
  );

  // Switch to Gear & Pack tab checks (Play Mode) — including opening the Outfitter drawer!
  const playGearTab = findButton(cPlay, "Gear & Pack");
  assert.ok(playGearTab, "Gear & Pack tab must exist in Play Mode");
  playGearTab.click();
  await flushAsync();
  const playDetails = cPlay.querySelector("details");
  assert.ok(playDetails, "Outfitter <details> drawer must exist in Play Mode");
  playDetails.open = true;
  playDetails.dispatchEvent(new Event("toggle"));
  await flushAsync();
  assert.ok(
    findButton(cPlay, /^Buy \(\d+d\)/),
    "Play Mode Outfitter must still allow honest Domar purchases"
  );
  assert.equal(
    findButton(cPlay, /Add to Pack/i),
    null,
    "Play Mode Gear & Pack must hide free Add to Pack form"
  );
  assert.equal(
    findButton(cPlay, /Equip \(Found\)/i),
    null,
    "Play Mode Gear & Pack must hide free Equip (Found) outfitter button even with drawer open"
  );
  assert.equal(
    findButton(cPlay, /Equip Shield \(Referee\)/i),
    null,
    "Play Mode Gear & Pack must hide free Equip Shield (Referee) button"
  );
  charactersModule.unmount();

  // Sanity check: characters.js in Referee Mode DOES show those controls across Overview + Gear & Pack
  const cRefChar = makeFreshContainer();
  const refCharCtx = createHarnessContext({
    activeCharacter: explorer,
    mode: "referee",
    subroute: "sheet",
  });
  await charactersModule.mount(cRefChar, refCharCtx);
  await flushAsync();
  assert.ok(
    cRefChar.textContent.includes("Award Referee XP"),
    "Referee Mode Overview must expose Award Referee XP"
  );
  const refGearTab = findButton(cRefChar, "Gear & Pack");
  assert.ok(refGearTab, "Gear & Pack tab must exist in Referee Mode");
  refGearTab.click();
  await flushAsync();
  const refDetails = cRefChar.querySelector("details");
  assert.ok(refDetails, "Outfitter <details> drawer must exist in Referee Mode");
  refDetails.open = true;
  refDetails.dispatchEvent(new Event("toggle"));
  await flushAsync();
  assert.ok(
    findButton(cRefChar, /Add to Pack \(Referee\)/i),
    "Referee Mode Gear & Pack must expose Add to Pack (Referee)"
  );
  assert.ok(
    findButton(cRefChar, /Equip \(Found\)/i),
    "Referee Mode Gear & Pack must expose Equip (Found) when Outfitter drawer is open"
  );
  assert.ok(
    findButton(cRefChar, /Equip Shield \(Referee\)/i),
    "Referee Mode Gear & Pack must expose Equip Shield (Referee)"
  );
  charactersModule.unmount();

  // Part B: workshop.js in refereeMode: true hides solo Combat Arena / Assign Companion
  //         controls and exposes "Add to Live HP Tracker" across Mutant Lab, Robots, and Saved Creations!
  const trackerPayloads = [];
  const cWs = makeFreshContainer();
  const wsCtx = createHarnessContext({
    activeCharacter: explorer, // Active explorer exists — solo buttons would show if unguarded!
    mode: "referee",
    refereeMode: true,
    embedded: true,
    onAddToTracker(payload) {
      trackerPayloads.push(payload);
    },
  });
  await workshopModule.mount(cWs, wsCtx);
  await flushAsync();

  // 1) Mutant Lab tab: generate a mutant creature & save it
  const genMutantBtn = findButton(cWs, "Generate Mutant Creature");
  assert.ok(genMutantBtn, "Mutant Lab must expose Generate Mutant Creature submit button");
  genMutantBtn.click();
  await waitFor(() => findButton(cWs, "Save to Workshop Roster"), 4000, "Generated mutant render");
  await flushAsync();

  assert.equal(
    findButton(cWs, /Fight in Arena/i),
    null,
    "Workshop Mutant Lab in refereeMode must hide Save & Fight in Arena"
  );
  const addMutantBtn = findButton(cWs, "Add to Live HP Tracker");
  assert.ok(addMutantBtn, "Workshop Mutant Lab in refereeMode must expose Add to Live HP Tracker");
  addMutantBtn.click();
  assert.equal(trackerPayloads.length, 1, "Clicking Add to Live HP Tracker on mutant must fire callback");
  assert.ok(trackerPayloads[0].max_hp >= 1, "Mutant tracker payload must carry positive max_hp");

  // Save the mutant so Saved Creations tab has an entry to test too
  findButton(cWs, "Save to Workshop Roster").click();
  await waitFor(
    () => fetchLog.some((f) => f.method === "POST" && f.url === "/api/workshop/saved"),
    4000,
    "Save mutant to workshop"
  );
  await flushAsync();

  // 2) Robotic Unit Workshop tab: verify all 18 classic archetypes + custom robot hide Arena/Assign & show Tracker button
  const robotsTabBtn = findButton(cWs, "Robotic Unit Workshop");
  assert.ok(robotsTabBtn, "Robotic Unit Workshop tab must exist");
  robotsTabBtn.click();
  await waitFor(
    () => findAllButtons(cWs, "Add to Live HP Tracker").length >= 18,
    4000,
    "18 Classic Robotic Archetypes tracker buttons"
  );
  await flushAsync();

  assert.equal(
    findAllButtons(cWs, /Fight in Arena/i).length,
    0,
    "Workshop Robots tab in refereeMode must hide ALL Combat Arena buttons"
  );
  assert.equal(
    findAllButtons(cWs, /Assign to/i).length,
    0,
    "Workshop Robots tab in refereeMode must hide ALL Assign Companion buttons"
  );

  // Click Add to Live HP Tracker on a classic robotic archetype
  const archAddBtns = findAllButtons(cWs, "Add to Live HP Tracker");
  archAddBtns[0].click();
  assert.equal(trackerPayloads.length, 2, "Clicking archetype Add to Live HP Tracker must fire callback");
  assert.ok(trackerPayloads[1].max_hp >= 1, "Archetype tracker payload must carry max_hp");

  // 3) Saved Creations tab: verify saved mutant hides Fight/Assign & exposes Add to Live HP Tracker
  const savedTabBtn = findButton(cWs, "Saved Creations");
  assert.ok(savedTabBtn, "Saved Creations tab must exist");
  savedTabBtn.click();
  await waitFor(
    () => findButton(cWs, "Add to Live HP Tracker"),
    4000,
    "Saved Creations Add to Live HP Tracker button"
  );
  await flushAsync();

  assert.equal(
    findAllButtons(cWs, /Fight in Arena/i).length,
    0,
    "Saved Creations in refereeMode must hide Combat Arena buttons"
  );
  assert.equal(
    findAllButtons(cWs, /Assign/i).length,
    0,
    "Saved Creations in refereeMode must hide Assign Companion buttons"
  );
  findButton(cWs, "Add to Live HP Tracker").click();
  assert.equal(trackerPayloads.length, 3, "Saved creation Add to Live HP Tracker must fire callback");

  workshopModule.unmount();
});

console.log(`ALL_FRONTEND_REGRESSION_WORKFLOWS_PASSED (${results.length}/7)`);
