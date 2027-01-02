/**
 * Automated Cross-Module Frontend Regression Suite for Gamma World 1st Edition Companion.
 *
 * Imports and mounts the ACTUAL unmodified production ES modules under `web/js/`
 * via Node's `node:module` `registerHooks` against a live isolated FastAPI server,
 * exercising all 19 critical browser/cross-module workflows end-to-end with zero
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
    async setActiveCharacter(charOrId) {
      if (charOrId && typeof charOrId === "object") {
        currentChar = charOrId;
        for (const fn of charListeners) fn(charOrId);
        return charOrId;
      }
      const sheet = await apiJson(`/api/characters/${encodeURIComponent(charOrId)}`);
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
      ctx.navigate("#combat");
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
  gold = 0,
  notes = "",
  inventory = [],
  equipped_weapons = [],
  equipped_armor = null,
  equipped_shield = false,
  stage_id = null,
  physical_mutations = [],
  mental_mutations = [],
  startCampaign = false,
  campaignTitle = "",
} = {}) {
  const baseAc = equipped_armor ? Number(equipped_armor.base_ac ?? 10) : 10;
  const armorClass = Math.max(1, baseAc - (equipped_shield ? 1 : 0));
  const payload = {
    character: {
      name,
      character_type: "Humanoid",
      stage_id,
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
      armor_class: armorClass,
      xp,
      domars,
      gold,
      notes,
      physical_mutations,
      mental_mutations,
      inventory,
      equipped_weapons,
      equipped_armor,
      equipped_shield,
    },
  };
  const saved = await apiJson("/api/characters", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  if (startCampaign) {
    const startRes = await apiJson(`/api/campaign/${encodeURIComponent(saved.id)}/start`, {
      method: "POST",
      body: JSON.stringify(campaignTitle ? { title: campaignTitle } : {}),
    });
    return startRes.character;
  }
  return saved;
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
const {
  renderInlineArtifactExaminer,
  renderHavenTradingPostPanel,
} = await import("/web/js/modules/artifact_lab.js?v=20");
const { refereeModule } = await import("/web/js/modules/referee.js?v=20");
const { workshopModule } = await import("/web/js/modules/workshop.js?v=20");
const { worldModule } = await import("/web/js/modules/world.js?v=20");
const { initCommandPaletteAndHotkeys } = await import("/web/js/command_palette.js?v=20");

/* ============================================================================
 * 5. Execute All 17 Critical Browser / Cross-Module Workflows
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

  const rawPlayMap1 = localStorage.getItem("gw_active_combat_play_v2");
  assert.ok(rawPlayMap1, "gw_active_combat_play_v2 must be populated after Play Mode combat start");
  assert.equal(
    localStorage.getItem("gw_active_combat_referee_v1"),
    null,
    "gw_active_combat_referee_v1 must remain empty during Play Mode combat"
  );

  const playMap1 = JSON.parse(rawPlayMap1);
  const snap1 = playMap1[activeExplorer.id];
  assert.ok(snap1, "gw_active_combat_play_v2 must store snapshot under activeExplorer.id");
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
  playMap1[activeExplorer.id] = snap1;
  localStorage.setItem("gw_active_combat_play_v2", JSON.stringify(playMap1));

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
  const playSnapAfterRef = JSON.parse(localStorage.getItem("gw_active_combat_play_v2"))[activeExplorer.id];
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
  const snapMap = JSON.parse(localStorage.getItem("gw_active_combat_play_v2"));
  const snap = snapMap[explorer.id];
  assert.ok(snap && Array.isArray(snap.usableInventory), "Snapshot must include usableInventory");
  assert.ok(
    snap.usableInventory.some((u) => String(u.inventory_name || u.display_name || "").toLowerCase().includes("medi-kit")),
    "Combat Pack must include Medi-Kit"
  );
  snap.explorer.current_hp = 5;
  snapMap[explorer.id] = snap;
  localStorage.setItem("gw_active_combat_play_v2", JSON.stringify(snapMap));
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
  const snapAfter = JSON.parse(localStorage.getItem("gw_active_combat_play_v2"))[explorer.id];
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
  const explorerA = await createSavedExplorer({ name: "Aria Slow-Link", domars: 111, startCampaign: true });
  const explorerB = await createSavedExplorer({ name: "Bram Fast-Link", domars: 222, startCampaign: true });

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

// ----------------------------------------------------------------------------
// WORKFLOW 8: Equipment Unequip Stowing & Depleted Weapon Shot Preservation
// ----------------------------------------------------------------------------
await runWorkflow(
  "8. Equipment Unequip Stowing & Depleted Weapon Shot Preservation in Haven Quartermaster",
  async () => {
    const explorer = await createSavedExplorer({
      name: "Vex Quartermaster",
      domars: 250,
      startCampaign: true,
      equipped_armor: {
        id: "plastic-armor",
        name: "Plastic Armor (Unpowered)",
        base_ac: 3,
        is_powered: false,
        condition_label: "Condition: Good (60% works)",
        notes: "Condition: Good (60% works)",
      },
      equipped_shield: true,
      equipped_weapons: [
        {
          id: "slug-thrower",
          name: "Slug Thrower",
          weapon_class: 10,
          damage_dice: "2d6",
          range_m: 30,
          is_ranged: true,
          is_powered: true,
          shots_remaining: 0,
          max_shots: 75,
          condition_label: "Condition: Fair (40% works)",
          notes: "Condition: Fair (40% works)",
        },
      ],
      inventory: [
        {
          name: "Slug Thrower",
          quantity: 1,
          catalog_id: "slug-thrower",
          shots_remaining: 75,
          max_shots: 75,
          item_condition: "Condition: Good (60% works)",
          notes: "Shots: 75/75 · Condition: Good (60% works)",
        },
      ],
    });
    const emptyUid = explorer.equipped_weapons[0].item_uid;
    const spareUid = explorer.inventory[0].item_uid;

    const cHaven = makeFreshContainer();
    const ctxHaven = createHarnessContext({
      activeCharacter: explorer,
      mode: "play",
      subroute: "market",
    });
    await havenModule.mount(cHaven, ctxHaven);
    await waitFor(
      () => findButton(cHaven, "Unequip Armor"),
      4000,
      "Haven Quartermaster Unequip Armor button"
    );
    await flushAsync();

    // Unequip Armor -> Plastic Armor stows safely into Owned Pack
    findButton(cHaven, "Unequip Armor").click();
    await waitFor(
      () =>
        cHaven.textContent.includes("Unarmored (Base AC 10)") &&
        cHaven.querySelectorAll("li.char-inv-item").some((li) =>
          li.textContent.includes("Plastic Armor (Unpowered)")
        ),
      4000,
      "Plastic Armor stowed into Owned Pack"
    );
    await flushAsync();

    // Unequip Shield -> Shield stows safely into Owned Pack
    const unequipShieldBtn = findButton(cHaven, "Unequip Shield");
    assert.ok(unequipShieldBtn, "Unequip Shield button must exist");
    unequipShieldBtn.click();
    await waitFor(
      () =>
        !findButton(cHaven, "Unequip Shield") &&
        cHaven.querySelectorAll("li.char-inv-item").some((li) =>
          li.textContent.includes("Shield (-1 AC)")
        ),
      4000,
      "Shield stowed into Owned Pack"
    );
    await flushAsync();

    // Unequip empty 0/75 Slug Thrower -> BOTH Slug Throwers sit separately in Owned Pack
    const unequipWpnBtn = findButton(cHaven, /^Unequip$/);
    assert.ok(unequipWpnBtn, "Unequip weapon button must exist");
    unequipWpnBtn.click();
    await waitFor(
      () =>
        cHaven.textContent.includes("No weapon equipped") &&
        cHaven.textContent.includes("0/75 shots") &&
        cHaven.textContent.includes("75/75 shots"),
      4000,
      "Empty and full Slug Throwers both displayed in Owned Pack"
    );
    await flushAsync();

    // Confirm server persistence after unequipping all three items
    const afterUnequip = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`);
    assert.equal(afterUnequip.equipped_weapons.length, 0, "No weapons should remain equipped");
    assert.equal(afterUnequip.equipped_armor, null, "No armor should remain equipped");
    assert.equal(afterUnequip.equipped_shield, false, "Shield should be unequipped");
    assert.equal(afterUnequip.armor_class, 10, "AC must recalculate to 10 when unarmored");

    const stowedEmpty = afterUnequip.inventory.find((i) => i.item_uid === emptyUid);
    const stowedSpare = afterUnequip.inventory.find((i) => i.item_uid === spareUid);
    assert.ok(stowedEmpty, "Empty Slug Thrower must be stowed in inventory");
    assert.ok(stowedSpare, "Full Slug Thrower spare must remain in inventory");
    assert.equal(stowedEmpty.shots_remaining, 0, "Empty Slug Thrower must stay at 0 shots");
    assert.equal(stowedSpare.shots_remaining, 75, "Spare Slug Thrower must stay at 75 shots");
    assert.ok(
      afterUnequip.inventory.some((i) => i.name === "Plastic Armor (Unpowered)"),
      "Plastic Armor must be stowed in inventory"
    );
    assert.ok(
      afterUnequip.inventory.some((i) => i.name === "Shield"),
      "Shield must be stowed in inventory"
    );

    // Equip the 75/75 spare from Owned Pack
    const findPackRow = (shotsText) =>
      cHaven.querySelectorAll("li.char-inv-item").find(
        (li) => li.textContent.includes("Slug Thrower") && li.textContent.includes(shotsText)
      );
    const fullRow = findPackRow("75/75 shots");
    assert.ok(fullRow, "Owned Pack must show 75/75 Slug Thrower row");
    const equipFullBtn = findButton(fullRow, /^Equip$/);
    assert.ok(equipFullBtn, "75/75 Slug Thrower row must have Equip button");
    equipFullBtn.click();
    await waitFor(
      () => {
        const emptyRowNow = findPackRow("0/75 shots");
        const emptyBtnNow = emptyRowNow ? findButton(emptyRowNow, /^Equip$/) : null;
        return (
          !findPackRow("75/75 shots") &&
          Boolean(emptyRowNow) &&
          Boolean(emptyBtnNow && !emptyBtnNow.disabled)
        );
      },
      4000,
      "75/75 Slug Thrower equipped while 0/75 remains in pack"
    );
    await flushAsync();

    // Swap back to the 0/75 empty Slug Thrower -> zero ammo restoration!
    const emptyRow = findPackRow("0/75 shots");
    assert.ok(emptyRow, "Owned Pack must still show 0/75 Slug Thrower row");
    const equipEmptyBtn = findButton(emptyRow, /^Equip$/);
    assert.ok(equipEmptyBtn, "0/75 Slug Thrower row must have Equip button");
    equipEmptyBtn.click();
    await waitFor(
      () =>
        !findPackRow("0/75 shots") &&
        cHaven.textContent.includes("0 shots") &&
        Boolean(findPackRow("75/75 shots")),
      4000,
      "Swapped back to 0/75 Slug Thrower with zero ammo restoration"
    );
    await flushAsync();

    const afterSwapBack = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`);
    assert.equal(afterSwapBack.equipped_weapons.length, 1, "One Slug Thrower should be equipped");
    assert.equal(
      afterSwapBack.equipped_weapons[0].item_uid,
      emptyUid,
      "Equipped weapon should be the original empty Slug Thrower"
    );
    assert.equal(
      afterSwapBack.equipped_weapons[0].shots_remaining,
      0,
      "Empty Slug Thrower must NEVER regain ammo on swap-back"
    );
    const spareAfterBack = afterSwapBack.inventory.find((i) => i.item_uid === spareUid);
    assert.ok(spareAfterBack, "Spare Slug Thrower must be stowed back in pack");
    assert.equal(spareAfterBack.shots_remaining, 75, "Spare must retain full 75 shots");

    havenModule.unmount();
  }
);

// ----------------------------------------------------------------------------
// WORKFLOW 9: Away-From-Haven Trading Post Lock & Stale Double-Sell 409
// ----------------------------------------------------------------------------
await runWorkflow(
  "9. Away-From-Haven Trading Post Lock & Stale Double-Sell 409 Protection",
  async () => {
    // Part A: Explorer deployed away from Haven (0, 0) sees lock banner & disabled trade controls
    const awayExplorer = await createSavedExplorer({
      name: "Dara Field-Locked",
      domars: 300,
      gold: 5,
      inventory: [
        {
          name: "Laser Pistol",
          quantity: 1,
          catalog_id: "laser-pistol",
          item_condition: "Condition: Fair (40% works)",
          notes: "Chart A · Condition: Fair (40% works)",
        },
      ],
    });
    const expStart = await apiJson("/api/expedition/start", {
      method: "POST",
      body: JSON.stringify({ char_id: awayExplorer.id, seed: 303 }),
    });
    const targetHex = expStart.expedition.hexes.find(
      (h) =>
        (h.q !== 0 || h.r !== 0) &&
        String(h.poi || "").toLowerCase() !== "settlement" &&
        Math.abs(h.q) <= 1 &&
        Math.abs(h.r) <= 1 &&
        Math.abs(h.q + h.r) <= 1
    );
    assert.ok(targetHex, "Must find adjacent non-settlement hex");
    const moved = await apiJson("/api/expedition/travel", {
      method: "POST",
      body: JSON.stringify({
        char_id: awayExplorer.id,
        target_q: targetHex.q,
        target_r: targetHex.r,
        seed: 304,
      }),
    });
    const awayChar = moved.character;

    const cTradeLock = makeFreshContainer();
    const lockCtx = createHarnessContext({ activeCharacter: awayChar, mode: "play" });
    const lockHandle = await renderHavenTradingPostPanel(cTradeLock, lockCtx, {
      character: awayChar,
    });
    await flushAsync();

    assert.match(
      cTradeLock.textContent,
      /deployed away from haven outpost/i,
      "Trading Post must show away-from-Haven lock banner"
    );
    const convertBtn = findButton(cTradeLock, /Convert 1 Gold/i);
    assert.ok(convertBtn && convertBtn.disabled, "Convert Gold button must be disabled away from Haven");
    const repairBtns = findAllButtons(cTradeLock, /^Repair \(/);
    assert.ok(repairBtns.length > 0 && repairBtns.every((b) => b.disabled), "Repair buttons must be disabled");
    const sellBtns = findAllButtons(cTradeLock, /^Sell \(/);
    assert.ok(sellBtns.length > 0 && sellBtns.every((b) => b.disabled), "Sell buttons must be disabled");
    const buyBtns = findAllButtons(cTradeLock, /^Buy$/);
    assert.ok(buyBtns.length > 0 && buyBtns.every((b) => b.disabled), "Buy buttons must be disabled");

    // Verify backend also refuses a direct trade attempt away from Haven with HTTP 400
    let directTradeStatus = 0;
    try {
      await apiJson("/api/artifacts/trade", {
        method: "POST",
        body: JSON.stringify({
          char_id: awayExplorer.id,
          action: "convert_gold",
          quantity: 1,
        }),
      });
    } catch (err) {
      directTradeStatus = err.status || 0;
    }
    assert.equal(directTradeStatus, 400, "Direct trade API call away from Haven must fail with HTTP 400");
    lockHandle.destroy();

    // Check Haven Market tab also disables paid buy buttons while away
    const cHavenAway = makeFreshContainer();
    const ctxHavenAway = createHarnessContext({
      activeCharacter: awayChar,
      mode: "play",
      subroute: "market",
    });
    await havenModule.mount(cHavenAway, ctxHavenAway);
    await waitFor(
      () => findAllButtons(cHavenAway, /^Buy \(\d+d\)/i).length > 0,
      4000,
      "Haven Market supply Buy buttons"
    );
    await flushAsync();
    const supplyBuyBtns = findAllButtons(cHavenAway, /^Buy \(\d+d\)/i);
    assert.ok(
      supplyBuyBtns.every((b) => b.disabled),
      "Haven Market supply Buy buttons must be disabled away from Haven"
    );
    havenModule.unmount();

    // Part B: Stale double-sell HTTP 409 protection (Rope + Fusion Rifle)
    const seller = await createSavedExplorer({
      name: "Bram Two-Tabs",
      domars: 100,
      gold: 0,
      inventory: [
        { name: "Rope", quantity: 1, notes: "Coil of hemp rope" },
        {
          name: "Fusion Rifle",
          quantity: 1,
          catalog_id: "fusion-rifle",
          item_condition: "Condition: Good (60% works)",
          notes: "Chart C · Condition: Good (60% works)",
        },
      ],
    });
    const initRev = seller.inventory_revision;
    const ropeUid = seller.inventory[0].item_uid;
    const fusionUid = seller.inventory[1].item_uid;

    const cSeller = makeFreshContainer();
    const sellerCtx = createHarnessContext({ activeCharacter: seller, mode: "play" });
    const sellerHandle = await renderHavenTradingPostPanel(cSeller, sellerCtx, {
      character: seller,
    });
    await waitFor(
      () => cSeller.textContent.includes("Rope") && cSeller.textContent.includes("Fusion Rifle"),
      4000,
      "Seller pack rendered in Trading Post"
    );
    await flushAsync();

    const ropeRow = cSeller.querySelectorAll("li.char-inv-item").find((li) =>
      li.textContent.includes("Rope")
    );
    assert.ok(ropeRow, "Rope row must exist in Trading Post pack list");
    const staleSellBtn = findButton(ropeRow, /^Sell \(/);
    assert.ok(staleSellBtn, "Rope Sell button must exist");

    // Simulate Tab 2 selling Rope first via direct API call
    const firstSell = await apiJson("/api/artifacts/trade", {
      method: "POST",
      body: JSON.stringify({
        char_id: seller.id,
        action: "sell_inventory",
        item_uid: ropeUid,
        inventory_index: 0,
        expected_revision: initRev,
        quantity: 1,
      }),
    });
    assert.equal(firstSell.domars_delta, 5, "Rope should sell for 5 Domars");
    assert.equal(firstSell.new_domars, 105, "Seller Domars should be 105 after selling Rope");

    // Now click the STALE Sell button in Tab 1 carrying the old ropeUid & initRev
    fetchLog.length = 0;
    staleSellBtn.click();
    await waitFor(
      () =>
        /pack changed in another view/i.test(cSeller.textContent) &&
        cSeller.textContent.includes("105 Domars"),
      4000,
      "Trading Post HTTP 409 recovery banner and refreshed purse"
    );
    await flushAsync();

    const staleTradeCall = fetchLog.find(
      (entry) => entry.method === "POST" && entry.url === "/api/artifacts/trade"
    );
    assert.ok(staleTradeCall, "Stale Sell click must send POST /api/artifacts/trade");
    assert.equal(staleTradeCall.body.item_uid, ropeUid, "Stale sell must target Rope item_uid");
    assert.equal(
      staleTradeCall.body.expected_revision,
      initRev,
      "Stale sell must carry initial inventory_revision"
    );

    // Verify Fusion Rifle stays safely in pack both in DOM and on server
    assert.ok(
      cSeller.textContent.includes("Fusion Rifle"),
      "Fusion Rifle must remain visible after 409 recovery"
    );
    const reloadedSeller = await apiJson(`/api/characters/${encodeURIComponent(seller.id)}`);
    assert.equal(reloadedSeller.domars, 105, "Domars must remain 105 after rejected stale sell");
    assert.equal(reloadedSeller.inventory.length, 1, "Only Fusion Rifle should remain in pack");
    assert.equal(reloadedSeller.inventory[0].item_uid, fusionUid, "Fusion Rifle UID must match");
    assert.equal(reloadedSeller.inventory[0].name, "Fusion Rifle", "Fusion Rifle must stay untouched");

    sellerHandle.destroy();
  }
);

// ----------------------------------------------------------------------------
// WORKFLOW 10: Per-Explorer Play Combat Snapshot Isolation & Live Combat HP
// ----------------------------------------------------------------------------
await runWorkflow(
  "10. Per-Explorer Play Combat Snapshot Isolation & Live Combat HP Display",
  async () => {
    const rangerBase = await createSavedExplorer({ name: "Ranger", max_hp: 40, current_hp: 40 });
    const scoutBase = await createSavedExplorer({ name: "Scout", max_hp: 36, current_hp: 36 });

    const rangerStart = await apiJson("/api/expedition/start", {
      method: "POST",
      body: JSON.stringify({ char_id: rangerBase.id, sector_name: "Rustbelt Deadlands", seed: 1010 }),
    });
    const scoutStart = await apiJson("/api/expedition/start", {
      method: "POST",
      body: JSON.stringify({ char_id: scoutBase.id, sector_name: "Bramble Verge", seed: 2020 }),
    });

    const rangerExp = {
      ...rangerStart.expedition,
      pending_event: {
        id: "enc-ranger-badder",
        event_type: "encounter",
        title: "Encounter: Badder",
        creature_slug: "badder",
        creature_name: "Badder",
        resolved: false,
        choices: [{ id: "fight_arena", label: "Fight in Combat Arena", style: "danger" }],
      },
    };
    const scoutExp = {
      ...scoutStart.expedition,
      pending_event: {
        id: "enc-scout-hopper",
        event_type: "encounter",
        title: "Encounter: Hopper",
        creature_slug: "hopper",
        creature_name: "Hopper",
        resolved: false,
        choices: [{ id: "fight_arena", label: "Fight in Combat Arena", style: "danger" }],
      },
    };

    const ranger = await apiJson(`/api/characters/${encodeURIComponent(rangerBase.id)}`, {
      method: "PUT",
      body: JSON.stringify({ expedition_state: rangerExp }),
    });
    const scout = await apiJson(`/api/characters/${encodeURIComponent(scoutBase.id)}`, {
      method: "PUT",
      body: JSON.stringify({ expedition_state: scoutExp }),
    });

    const rangerLaunch = {
      creatureSlug: "badder",
      wild: false,
      fromExpedition: true,
      expeditionSector: rangerExp.sector_name,
      expeditionContext: {
        expedition_id: rangerExp.expedition_id,
        encounter_id: "enc-ranger-badder",
        sector_name: rangerExp.sector_name,
        q: rangerExp.current_q,
        r: rangerExp.current_r,
        terrain: "ruins",
        terrain_label: "Ancient Ruins",
        encounter_type: "encounter",
      },
      encounterKey: buildCombatEncounterKey({
        charId: ranger.id,
        expeditionId: rangerExp.expedition_id,
        encounterId: "enc-ranger-badder",
        sectorName: rangerExp.sector_name,
        q: rangerExp.current_q,
        r: rangerExp.current_r,
        creatureSlug: "badder",
        encounterType: "encounter",
      }),
      returnRoute: "#wasteland",
      returnLabel: "Return to Wasteland",
      mode: "play",
    };

    // Launch Ranger combat and persist Round 2 at 35/40 HP
    const cRanger1 = makeFreshContainer();
    await combatModule.mount(
      cRanger1,
      createHarnessContext({ activeCharacter: ranger, mode: "play", pendingCombat: { ...rangerLaunch } })
    );
    await flushAsync();

    const playMapAfterRanger = JSON.parse(localStorage.getItem("gw_active_combat_play_v2"));
    assert.ok(playMapAfterRanger[ranger.id], "Ranger snapshot must exist under gw_active_combat_play_v2[ranger.id]");
    const rangerOriginalCombatId = playMapAfterRanger[ranger.id].combatId;
    playMapAfterRanger[ranger.id].meleeRound = 2;
    playMapAfterRanger[ranger.id].explorer.current_hp = 35;
    playMapAfterRanger[ranger.id].outcome = null;
    playMapAfterRanger[ranger.id].explorerDefeated = false;
    localStorage.setItem("gw_active_combat_play_v2", JSON.stringify(playMapAfterRanger));
    combatModule.unmount();

    // Mount Expedition screen for Ranger and verify live wounded combat HP & Resume Round 2 CTA
    const cRangerExp1 = makeFreshContainer();
    await expeditionModule.mount(
      cRangerExp1,
      createHarnessContext({ activeCharacter: ranger, mode: "play" })
    );
    await flushAsync();
    assert.match(cRangerExp1.textContent, /35\/40/, "Expedition screen must show Ranger live HP 35/40");
    assert.match(cRangerExp1.textContent, /In Combat/i, "Expedition screen must show In Combat status");
    assert.match(
      cRangerExp1.textContent,
      /Resume Active Combat \(Round 2\)/,
      "Expedition screen must offer Resume Active Combat (Round 2)"
    );
    expeditionModule.unmount();

    // Switch to Scout and launch Scout's combat (Round 1 Hopper)
    const cScout = makeFreshContainer();
    await combatModule.mount(
      cScout,
      createHarnessContext({
        activeCharacter: scout,
        mode: "play",
        pendingCombat: {
          creatureSlug: "hopper",
          wild: false,
          fromExpedition: true,
          expeditionSector: scoutExp.sector_name,
          expeditionContext: {
            expedition_id: scoutExp.expedition_id,
            encounter_id: "enc-scout-hopper",
            sector_name: scoutExp.sector_name,
            q: scoutExp.current_q,
            r: scoutExp.current_r,
            terrain: "clear",
            terrain_label: "Clear Plains",
            encounter_type: "encounter",
          },
          mode: "play",
        },
      })
    );
    await flushAsync();
    combatModule.unmount();

    // Switch BACK to Ranger: both snapshots must remain isolated and intact
    const bothMaps = JSON.parse(localStorage.getItem("gw_active_combat_play_v2"));
    assert.ok(bothMaps[ranger.id], "Ranger snapshot must survive Scout combat start");
    assert.ok(bothMaps[scout.id], "Scout snapshot must also be stored under Scout's ID");
    assert.equal(bothMaps[ranger.id].meleeRound, 2, "Ranger must stay on Round 2");
    assert.equal(bothMaps[ranger.id].explorer.current_hp, 35, "Ranger must stay at 35/40 HP");
    assert.equal(bothMaps[ranger.id].combatId, rangerOriginalCombatId, "Ranger combatId must stay unchanged");
    assert.equal(bothMaps[scout.id].creature.slug, "hopper", "Scout snapshot must keep Hopper encounter");

    const cRangerExp2 = makeFreshContainer();
    await expeditionModule.mount(
      cRangerExp2,
      createHarnessContext({ activeCharacter: ranger, mode: "play" })
    );
    await flushAsync();
    assert.match(
      cRangerExp2.textContent,
      /Resume Active Combat \(Round 2\)/,
      "Expedition screen for Ranger must still offer Resume Active Combat (Round 2)"
    );
    expeditionModule.unmount();

    // Re-mounting combat for Ranger must resume Round 2 / 35 HP with zero new /api/combat/start calls
    const startsBefore = fetchLog.filter((f) => f.url === "/api/combat/start").length;
    const cRanger2 = makeFreshContainer();
    await combatModule.mount(
      cRanger2,
      createHarnessContext({ activeCharacter: ranger, mode: "play", pendingCombat: { ...rangerLaunch } })
    );
    await flushAsync();
    assert.equal(
      fetchLog.filter((f) => f.url === "/api/combat/start").length,
      startsBefore,
      "Resuming Ranger combat must NOT start a fresh Round 1 combat"
    );
    assert.match(cRanger2.textContent, /Round 2/i, "Resumed Ranger combat must render Round 2");
    assert.match(cRanger2.textContent, /35 \/ 40/, "Resumed Ranger combat must render 35 / 40 HP");
    combatModule.unmount();
  }
);

// ----------------------------------------------------------------------------
// WORKFLOW 11: Non-Reversible Combat Defeat Lock & Linked Evacuation
// ----------------------------------------------------------------------------
await runWorkflow(
  "11. Non-Reversible Combat Defeat Lock & Linked Evacuation",
  async () => {
    const explorerBase = await createSavedExplorer({
      name: "Vex Fallen",
      max_hp: 40,
      current_hp: 1,
      equipped_weapons: [],
      equipped_armor: null,
      equipped_shield: false,
    });

    const expStart = await apiJson("/api/expedition/start", {
      method: "POST",
      body: JSON.stringify({
        char_id: explorerBase.id,
        sector_name: "Starport Omega Deadzone",
        seed: 1111,
      }),
    });
    const expId = expStart.expedition.expedition_id;
    const encId = "enc-vex-centisteed";
    const fieldHex = (expStart.expedition.hexes || []).find(
      (h) => Number(h.q) === 1 && Number(h.r) === 0
    );
    const expState = {
      ...expStart.expedition,
      current_q: fieldHex ? Number(fieldHex.q) : 1,
      current_r: fieldHex ? Number(fieldHex.r) : 0,
      steps_taken: 1,
      hexes: (expStart.expedition.hexes || []).map((h) =>
        Number(h.q) === 1 && Number(h.r) === 0 ? { ...h, visited: true, scouted: true } : h
      ),
      pending_event: {
        id: encId,
        event_type: "encounter",
        title: "Encounter: Centisteed",
        creature_slug: "centisteed",
        creature_name: "Centisteed",
        resolved: false,
        choices: [
          { id: "fight_arena", label: "Fight in Combat Arena", style: "danger" },
          { id: "evade", label: "Evade (DX Roll)", style: "secondary" },
        ],
      },
    };
    const explorer = await apiJson(`/api/characters/${encodeURIComponent(explorerBase.id)}`, {
      method: "PUT",
      body: JSON.stringify({ expedition_state: expState }),
    });

    const launchCtx = {
      creatureSlug: "centisteed",
      wild: false,
      fromExpedition: true,
      expeditionSector: expState.sector_name,
      expeditionContext: {
        expedition_id: expId,
        encounter_id: encId,
        sector_name: expState.sector_name,
        q: expState.current_q,
        r: expState.current_r,
        terrain: "clear",
        terrain_label: "Clear Plains",
        encounter_type: "encounter",
      },
      encounterKey: buildCombatEncounterKey({
        charId: explorer.id,
        expeditionId: expId,
        encounterId: encId,
        sectorName: expState.sector_name,
        q: expState.current_q,
        r: expState.current_r,
        creatureSlug: "centisteed",
        encounterType: "encounter",
      }),
      returnRoute: "#wasteland",
      returnLabel: "Return to Wasteland",
      mode: "play",
    };

    // Mount combat from expedition handoff and hold turns until Vex falls to 0/40 HP
    const cCombat1 = makeFreshContainer();
    await combatModule.mount(
      cCombat1,
      createHarnessContext({
        activeCharacter: explorer,
        mode: "play",
        pendingCombat: { ...launchCtx },
      })
    );
    await flushAsync();

    let fellInCombat = false;
    for (let turn = 0; turn < 25; turn += 1) {
      const evacBtnNow = findButton(cCombat1, /Evacuate to Haven Med-Bay/i);
      if (evacBtnNow) {
        fellInCombat = true;
        break;
      }
      const restBtn =
        cCombat1.querySelector("#combat-rest-turn-btn") ||
        cCombat1.querySelector("#combat-rest-primary-btn") ||
        findButton(cCombat1, /Rest \/ Hold|Catch Breath/i);
      assert.ok(restBtn, "Combat must render Rest / Hold button to pass turn to Centisteed");
      if (!restBtn.disabled) {
        restBtn.click();
      }
      await waitFor(
        () => {
          const evBtn = findButton(cCombat1, /Evacuate to Haven Med-Bay/i);
          const nextRest =
            cCombat1.querySelector("#combat-rest-turn-btn") ||
            cCombat1.querySelector("#combat-rest-primary-btn") ||
            findButton(cCombat1, /Rest \/ Hold|Catch Breath/i);
          return Boolean(evBtn || (nextRest && !nextRest.disabled));
        },
        4000,
        "combat turn resolution"
      );
      await flushAsync(2);
    }
    assert.ok(fellInCombat, "1 HP unarmed explorer must fall to Centisteed within 25 turns");

    const defeatedSnap = JSON.parse(localStorage.getItem("gw_active_combat_play_v2"))[explorer.id];
    assert.ok(defeatedSnap, "Defeated combat snapshot must remain persisted in gw_active_combat_play_v2");
    assert.equal(defeatedSnap.outcome, "defeat", "Snapshot outcome must be 'defeat'");
    assert.equal(defeatedSnap.expeditionReturnSynced, false, "Defeat must remain unsynced until evacuated");
    const defeatedCombatId = defeatedSnap.combatId;

    // Simulate pressing browser Back by unmounting combat and mounting Expedition WITHOUT evacuating
    combatModule.unmount();
    const cExp = makeFreshContainer();
    const expCtx = createHarnessContext({ activeCharacter: explorer, mode: "play" });
    await expeditionModule.mount(cExp, expCtx);
    await flushAsync();

    assert.match(cExp.textContent, /0\/40/, "Expedition must display live 0/40 fallen combat HP (not 1/40)");
    assert.equal(
      /Fight in Combat Arena/.test(cExp.textContent),
      false,
      "Expedition must NOT offer 'Fight in Combat Arena' while defeat is locked"
    );
    const returnBtn = findButton(cExp, /Return to Defeated Combat \/ Evacuate to Haven/i);
    assert.ok(
      returnBtn,
      "Expedition must display 'Return to Defeated Combat / Evacuate to Haven' CTA"
    );
    const evadeBtn = findButton(cExp, /Evade/i);
    assert.ok(evadeBtn && evadeBtn.disabled, "Non-combat encounter choices must be disabled while defeat-locked");
    const scavengeBtn = findButton(cExp, /Scavenge Hex/i);
    assert.ok(scavengeBtn && scavengeBtn.disabled, "Scavenge button must be disabled while defeat-locked");
    const endExpBtn = findButton(cExp, /End Expedition|Return to Haven/i);
    if (endExpBtn) {
      assert.equal(endExpBtn.disabled, true, "End Expedition button must be disabled while defeat-locked");
    }

    // Click Return/Evacuate CTA -> launches combat with linked expedition/encounter IDs and resumes defeated state with ZERO new /api/combat/start calls
    const startsBeforeReturn = fetchLog.filter((f) => f.url === "/api/combat/start").length;
    returnBtn.click();
    assert.ok(expCtx._navigations.includes("#combat"), "Return/Evacuate CTA must navigate to #combat");
    const resumedPending = expCtx.consumePendingCombat();
    assert.ok(resumedPending, "Return/Evacuate CTA must pass linked combat handoff payload");
    assert.equal(
      resumedPending.expeditionContext?.expedition_id,
      expId,
      "Handoff payload must preserve expedition_id"
    );
    assert.equal(
      resumedPending.expeditionContext?.encounter_id,
      encId,
      "Handoff payload must preserve encounter_id"
    );
    expeditionModule.unmount();

    const cCombat2 = makeFreshContainer();
    await combatModule.mount(
      cCombat2,
      createHarnessContext({
        activeCharacter: explorer,
        mode: "play",
        pendingCombat: resumedPending,
      })
    );
    await flushAsync();
    assert.equal(
      fetchLog.filter((f) => f.url === "/api/combat/start").length,
      startsBeforeReturn,
      "Returning to defeated combat must NOT call /api/combat/start again"
    );
    assert.match(
      cCombat2.textContent,
      /(?:-\d+|0)\s*\/\s*40/,
      "Resumed defeated combat must show <= 0 / 40 HP"
    );

    // Click Evacuate to Haven Med-Bay -> sends linked combat-return and finalizes expedition
    const evacBtn = findButton(cCombat2, /Evacuate to Haven Med-Bay/i);
    assert.ok(evacBtn, "Defeated combat must render 'Evacuate to Haven Med-Bay' button");
    evacBtn.click();

    await waitFor(
      () => {
        const posted = fetchLog.some(
          (f) => f.method === "POST" && f.url === "/api/expedition/combat-return"
        );
        if (!posted) return false;
        const rawMap = localStorage.getItem("gw_active_combat_play_v2");
        const parsed = rawMap ? JSON.parse(rawMap) : {};
        return !parsed[explorer.id];
      },
      4000,
      "POST /api/expedition/combat-return and snapshot cleared"
    );
    await flushAsync(8);

    const combatReturnReq = fetchLog.find(
      (f) => f.method === "POST" && f.url === "/api/expedition/combat-return"
    );
    assert.equal(combatReturnReq.body.outcome, "defeat", "combat-return must send outcome: 'defeat'");
    assert.equal(combatReturnReq.body.expedition_id, expId, "combat-return must send matching expedition_id");
    assert.equal(combatReturnReq.body.encounter_id, encId, "combat-return must send matching encounter_id");
    assert.equal(combatReturnReq.body.combat_id, defeatedCombatId, "combat-return must send matching combat_id");

    // Confirm expedition ended, snapshot cleared, and fallen_evac debrief saved on disk
    const mapAfterEvac = localStorage.getItem("gw_active_combat_play_v2");
    const parsedAfterEvac = mapAfterEvac ? JSON.parse(mapAfterEvac) : {};
    assert.equal(
      parsedAfterEvac[explorer.id],
      undefined,
      "gw_active_combat_play_v2[charId] must be cleared after evacuation"
    );
    const finalChar = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`);
    assert.equal(finalChar.expedition_state, null, "expedition_state must be null after evacuation");
    assert.equal(
      finalChar.haven_state?.last_debrief?.outcome,
      "fallen_evac",
      "haven_state.last_debrief.outcome must be 'fallen_evac'"
    );

    combatModule.unmount();
  }
);

// ----------------------------------------------------------------------------
// WORKFLOW 12: Character Creator Sticky Reroll, Time Field Manipulation Guard
//              & Separate Bio/Notes Saves
// ----------------------------------------------------------------------------
await runWorkflow(
  "12. Character Creator Sticky Reroll, Time Field Manipulation Guard & Separate Bio/Notes Saves",
  async () => {
    const cCreate = makeFreshContainer();
    const createCtx = createHarnessContext({
      mode: "play",
      subroute: "create",
    });
    await charactersModule.mount(cCreate, createCtx);
    await flushAsync();

    // Configure 3d6 + Method 2 + Choose Defects manually
    const attrSel = cCreate.querySelector("#gen-attr-method");
    const mutSel = cCreate.querySelector("#gen-mut-method");
    const chooseDefChk = cCreate.querySelector("#gen-choose-defects");
    assert.ok(attrSel && mutSel && chooseDefChk, "Creator controls must render");

    attrSel.value = "3d6";
    attrSel.dispatchEvent(new Event("change"));
    mutSel.value = "method_2";
    mutSel.dispatchEvent(new Event("change"));
    chooseDefChk.checked = true;
    chooseDefChk.dispatchEvent(new Event("change"));

    // First roll using a deterministic IN < 18 seed via real /api/characters/generate response
    const lowInReal = await apiJson("/api/characters/generate", {
      method: "POST",
      body: JSON.stringify({
        name: "Sticky Test",
        character_type: "Humanoid",
        attribute_method: "3d6",
        mutation_method: "method_2",
        choose_defects: true,
        seed: 1,
      }),
    });
    assert.equal(lowInReal.status, "pending_choices", "Seed 1 must return pending_choices");
    assert.ok(lowInReal.intermediate.attributes.intelligence < 18, "Seed 1 must roll IN < 18");
    assert.equal(
      lowInReal.selectable_mental.some((m) => m.name === "Time Field Manipulation"),
      false,
      "Server must filter Time Field Manipulation when IN < 18"
    );

    const genCountBefore = fetchLog.filter((f) => f.url === "/api/characters/generate").length;
    activeFetchInterceptor = async (entry, proceed) => {
      if (entry.url === "/api/characters/generate") {
        const bodyWithSeed = { ...(entry.body || {}), seed: 1 };
        const init = {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(bodyWithSeed),
        };
        return fetch(entry.fullUrl, init);
      }
      return proceed();
    };

    const rollBtn1 = findButton(cCreate, "Roll 1978 Explorer");
    assert.ok(rollBtn1, "Initial Roll 1978 Explorer submit button must exist");
    rollBtn1.click();
    await waitFor(
      () => fetchLog.filter((f) => f.url === "/api/characters/generate").length > genCountBefore,
      4000,
      "first generate call"
    );
    await flushAsync();

    // Assert creator selections stayed sticky after first roll
    assert.equal(cCreate.querySelector("#gen-attr-method").value, "3d6", "attr method must stay 3d6");
    assert.equal(cCreate.querySelector("#gen-mut-method").value, "method_2", "mut method must stay method_2");
    assert.equal(
      cCreate.querySelector("#gen-choose-defects").checked,
      true,
      "choose defects checkbox must stay checked"
    );

    // Re-Roll and confirm selections remain sticky
    const genCountMid = fetchLog.filter((f) => f.url === "/api/characters/generate").length;
    const rerollBtn = findButton(cCreate, "Re-Roll Explorer");
    assert.ok(rerollBtn, "Re-Roll Explorer button must render after first roll");
    rerollBtn.click();
    await waitFor(
      () => fetchLog.filter((f) => f.url === "/api/characters/generate").length > genCountMid,
      4000,
      "second generate call"
    );
    await flushAsync();

    assert.equal(cCreate.querySelector("#gen-attr-method").value, "3d6", "attr method must stay 3d6 after re-roll");
    assert.equal(cCreate.querySelector("#gen-mut-method").value, "method_2", "mut method must stay method_2 after re-roll");
    assert.equal(
      cCreate.querySelector("#gen-choose-defects").checked,
      true,
      "choose defects checkbox must stay checked after re-roll"
    );

    // Verify Time Field Manipulation is blocked/warned when rolled IN < 18
    const lowSlotSelects = cCreate.querySelectorAll("select.char-slot-select");
    const enabledLowTfmOpts = lowSlotSelects
      .flatMap((s) => s.querySelectorAll("option"))
      .filter((o) => o.value === "Time Field Manipulation" && !o.disabled);
    assert.equal(enabledLowTfmOpts.length, 0, "Time Field Manipulation must not be selectable when IN < 18");
    assert.match(
      cCreate.textContent,
      /Time Field Manipulation requires IN 18\+/i,
      "Creator must display IN 18+ prerequisite notice for Time Field Manipulation"
    );

    // Verify IN 18 disables Time Field Manipulation until Heightened Intelligence is picked
    const highInBefore = fetchLog.filter((f) => f.url === "/api/characters/generate").length;
    activeFetchInterceptor = async (entry, proceed) => {
      if (entry.url === "/api/characters/generate") {
        const bodyWithSeed = { ...(entry.body || {}), attribute_method: "4d6_drop_lowest", choose_defects: false, seed: 5 };
        return fetch(entry.fullUrl, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(bodyWithSeed),
        });
      }
      return proceed();
    };
    findButton(cCreate, "Re-Roll Explorer").click();
    await waitFor(
      () => fetchLog.filter((f) => f.url === "/api/characters/generate").length > highInBefore,
      4000,
      "IN 18 generate call"
    );
    await flushAsync();
    activeFetchInterceptor = null;

    const mentalSelects = cCreate
      .querySelectorAll("select.char-slot-select")
      .filter((s) => String(s.dataset.slotId || "").startsWith("mental-"));
    assert.ok(mentalSelects.length >= 2, "Seed 5 must expose at least 2 mental choice slots");

    const tfmOptBefore = mentalSelects[1]
      .querySelectorAll("option")
      .find((o) => o.value === "Time Field Manipulation");
    assert.ok(tfmOptBefore, "IN 18 mental slot must include Time Field Manipulation option");
    assert.equal(
      tfmOptBefore.disabled,
      true,
      "Time Field Manipulation must be disabled until Heightened Intelligence is selected"
    );

    mentalSelects[0].value = "Heightened Intelligence";
    mentalSelects[0].dispatchEvent(new Event("change"));
    const tfmOptAfter = mentalSelects[1]
      .querySelectorAll("option")
      .find((o) => o.value === "Time Field Manipulation");
    assert.equal(
      tfmOptAfter.disabled,
      false,
      "Selecting Heightened Intelligence in another mental slot must unlock Time Field Manipulation"
    );
    charactersModule.unmount();

    // Part B: Separate Bio/Notes saves & dirty-only Save Origin, Bio & Notes
    const baseExplorer = await createSavedExplorer({
      name: "Veda Scribe",
      notes: "Notes A",
    });
    const explorer = await apiJson(`/api/characters/${encodeURIComponent(baseExplorer.id)}`, {
      method: "PUT",
      body: JSON.stringify({
        origin: "Origin A",
        backstory: "Backstory A",
        notes: "Notes A",
      }),
    });

    const cSheet = makeFreshContainer();
    await charactersModule.mount(
      cSheet,
      createHarnessContext({
        activeCharacter: explorer,
        mode: "play",
        subroute: "sheet",
      })
    );
    await flushAsync();

    findButton(cSheet, "Mutations & Bio").click();
    await flushAsync();

    // Tab B updates ONLY backstory on the server
    await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`, {
      method: "PUT",
      body: JSON.stringify({ backstory: "Backstory from Tab B" }),
    });

    // Tab A edits ONLY Campaign Notes and clicks Save Notes
    const notesEl = cSheet.querySelector("#sheet-notes-textarea");
    assert.ok(notesEl, "#sheet-notes-textarea must render");
    notesEl.value = "Notes from Tab A";
    notesEl.dispatchEvent(new Event("input"));

    const putsBeforeNotes = fetchLog.filter(
      (f) => f.method === "PUT" && f.url === `/api/characters/${explorer.id}`
    ).length;
    const saveNotesOnlyBtn = findButton(cSheet, "Save Notes");
    assert.ok(saveNotesOnlyBtn, "Save Notes single-field button must exist");
    saveNotesOnlyBtn.click();
    await waitFor(
      () =>
        fetchLog.filter((f) => f.method === "PUT" && f.url === `/api/characters/${explorer.id}`)
          .length > putsBeforeNotes,
      4000,
      "single-field Save Notes PUT"
    );
    await flushAsync();

    const notesPut = fetchLog
      .filter((f) => f.method === "PUT" && f.url === `/api/characters/${explorer.id}`)
      .at(-1);
    assert.deepEqual(
      Object.keys(notesPut.body),
      ["notes"],
      "Save Notes must send ONLY { notes }"
    );
    const afterNotesSave = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`);
    assert.equal(afterNotesSave.origin, "Origin A");
    assert.equal(afterNotesSave.backstory, "Backstory from Tab B");
    assert.equal(afterNotesSave.notes, "Notes from Tab A");

    // Tab A edits ONLY Origin and clicks Save Origin, Bio & Notes (must send ONLY { origin })
    const originEl = cSheet.querySelector("#sheet-origin-input");
    assert.ok(originEl, "#sheet-origin-input must render");
    originEl.value = "Origin from Tab A";
    originEl.dispatchEvent(new Event("input"));

    const putsBeforeOrigin = fetchLog.filter(
      (f) => f.method === "PUT" && f.url === `/api/characters/${explorer.id}`
    ).length;
    findButton(cSheet, "Save Origin, Bio & Notes").click();
    await waitFor(
      () =>
        fetchLog.filter((f) => f.method === "PUT" && f.url === `/api/characters/${explorer.id}`)
          .length > putsBeforeOrigin,
      4000,
      "dirty-only Save Origin, Bio & Notes PUT"
    );
    await flushAsync();

    const originPut = fetchLog
      .filter((f) => f.method === "PUT" && f.url === `/api/characters/${explorer.id}`)
      .at(-1);
    assert.deepEqual(
      Object.keys(originPut.body),
      ["origin"],
      "Save Origin, Bio & Notes must send ONLY dirty { origin }"
    );
    const finalSheet = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`);
    assert.equal(finalSheet.origin, "Origin from Tab A");
    assert.equal(finalSheet.backstory, "Backstory from Tab B");
    assert.equal(finalSheet.notes, "Notes from Tab A");

    charactersModule.unmount();
  }
);

// ----------------------------------------------------------------------------
// WORKFLOW 13: Referee Group Hazards Identity Lock, >10 Roster Picker &
//              Packet Draft/409 Safety
// ----------------------------------------------------------------------------
await runWorkflow(
  "13. Referee Group Hazards Identity Lock, >10 Roster Picker & Packet Draft/409 Safety",
  async () => {
    const names = [
      "Alpha",
      "Beta",
      "Scout 3",
      "Scout 4",
      "Scout 5",
      "Scout 6",
      "Scout 7",
      "Scout 8",
      "Scout 9",
      "Scout 10",
      "Scout 11",
      "Scout 12",
    ];
    const savedExplorers = [];
    for (const nm of names) {
      savedExplorers.push(await createSavedExplorer({ name: nm }));
    }
    const scout12 = savedExplorers.find((e) => e.name === "Scout 12");
    let currentRoster = await apiJson("/api/characters");

    const { refereeModule: refLive } = await import("/web/js/modules/referee.js?v=20&reload=3");
    const cLive = makeFreshContainer();
    const liveCtx = {
      ...createHarnessContext({ mode: "referee", subroute: "live" }),
      getRoster: () => currentRoster,
      async refreshRoster() {
        currentRoster = await apiJson("/api/characters");
        return currentRoster;
      },
    };
    await refLive.mount(cLive, liveCtx);
    await flushAsync();

    findButton(cLive, "Hazards, Mutations & Party XP").click();
    await flushAsync();

    // Check roster includes all 12 newly created explorers (plus any from earlier workflows)
    const expectedRosterCount = currentRoster.length;
    assert.ok(expectedRosterCount >= 12, `Expected at least 12 saved explorers, got ${expectedRosterCount}`);
    const loadPartyBtn = findButton(cLive, new RegExp(`Load Saved Party \\(${expectedRosterCount}\\)`));
    assert.ok(loadPartyBtn, `Load Saved Party (${expectedRosterCount}) button must render`);
    loadPartyBtn.click();
    await flushAsync();

    const getLinkedInputs = () =>
      cLive
        .querySelectorAll("input")
        .filter((inp) => String(inp.getAttribute("aria-label") || "").startsWith("Linked saved explorer "));
    const linkedInputs1 = getLinkedInputs();
    assert.equal(linkedInputs1.length, expectedRosterCount, `All ${expectedRosterCount} saved PC rows must render`);
    assert.ok(
      linkedInputs1.every((inp) => inp.hasAttribute("readonly")),
      "All linked Saved PC name inputs must have readonly attribute"
    );

    // Click Unlink on a non-Scout-12 row -> badge becomes Ad-Hoc and input is no longer readonly
    const unlinkTargetInput =
      linkedInputs1.find(
        (inp) => inp.getAttribute("aria-label") !== "Linked saved explorer Scout 12"
      ) || linkedInputs1[0];
    const row0 = unlinkTargetInput.parentNode;
    const unlinkBtn = findButton(row0, "Unlink");
    assert.ok(unlinkBtn, "Linked saved PC row 0 must render Unlink button");
    unlinkBtn.click();
    await flushAsync();

    assert.equal(
      getLinkedInputs().length,
      expectedRosterCount - 1,
      `${expectedRosterCount - 1} linked Saved PC rows must remain after unlinking row 0`
    );
    const adHocRowInput = cLive
      .querySelectorAll("input")
      .find((inp) => inp.getAttribute("aria-label") === "Ad-hoc target name");
    assert.ok(adHocRowInput, "Unlinked row 0 must render as editable Ad-hoc input");
    assert.equal(
      adHocRowInput.hasAttribute("readonly"),
      false,
      "Unlinked row 0 name input must no longer be readonly"
    );
    const adHocBadge = adHocRowInput.parentNode
      .querySelectorAll("span")
      .find((sp) => sp.textContent.trim() === "Ad-Hoc");
    assert.ok(adHocBadge, "Unlinked row 0 badge must switch to Ad-Hoc");

    // Remove Scout 12 and re-add Scout 12 using individual Saved Explorer Picker
    const scout12Input = cLive
      .querySelectorAll("input")
      .find((inp) => inp.getAttribute("aria-label") === "Linked saved explorer Scout 12");
    assert.ok(scout12Input, "Scout 12 linked row must exist");
    const scout12RemoveBtn = findButton(scout12Input.parentNode, "×");
    assert.ok(scout12RemoveBtn, "Scout 12 row must have × remove button");
    scout12RemoveBtn.click();
    await flushAsync();
    assert.equal(
      getLinkedInputs().length,
      expectedRosterCount - 2,
      `${expectedRosterCount - 2} linked rows should remain after removing Scout 12`
    );

    const picker = cLive.querySelector("#ref-gh-saved-picker");
    assert.ok(picker, "#ref-gh-saved-picker dropdown must render");
    const scout12Opt = picker.querySelectorAll("option").find((o) => o.value === scout12.id);
    assert.ok(scout12Opt && !scout12Opt.disabled, "Removed Scout 12 must be selectable in picker");
    picker.value = scout12.id;
    picker.dispatchEvent(new Event("change"));
    findButton(cLive, "+ Add Saved PC").click();
    await flushAsync();

    assert.equal(
      getLinkedInputs().length,
      expectedRosterCount - 1,
      "Scout 12 must be added back cleanly via picker"
    );
    const scout12Readded = cLive
      .querySelectorAll("input")
      .find((inp) => inp.getAttribute("aria-label") === "Linked saved explorer Scout 12");
    assert.ok(scout12Readded && scout12Readded.hasAttribute("readonly"), "Re-added Scout 12 must be locked readonly");
    refLive.unmount();

    // Part B: Campaign Prep Packet unsaved draft preservation & HTTP 409 recovery
    const loc1 = await apiJson("/api/referee/prep/location", {
      method: "POST",
      body: JSON.stringify({ kind: "ancient_building", terrain: "ruins", seed: 21 }),
    });
    const loc2 = await apiJson("/api/referee/prep/location", {
      method: "POST",
      body: JSON.stringify({ kind: "spaceport", terrain: "radioactive_zones", seed: 22 }),
    });
    const loc3 = await apiJson("/api/referee/prep/location", {
      method: "POST",
      body: JSON.stringify({ kind: "village", terrain: "clear", seed: 23 }),
    });

    const { refereeModule: refPrep1 } = await import("/web/js/modules/referee.js?v=20&reload=4");
    const cPrep1 = makeFreshContainer();
    await refPrep1.mount(cPrep1, createHarnessContext({ mode: "referee", subroute: "prep" }));
    await flushAsync();
    findButton(cPrep1, /Session Prep Binder/i).click();
    await flushAsync();

    const pktTitleIn = cPrep1
      .querySelectorAll("input")
      .find((i) => i.placeholder.includes("Glass Crater Silo"));
    assert.ok(pktTitleIn, "Packet title input must exist");
    pktTitleIn.value = "Session 9: Draft Safety";
    findButton(cPrep1, "+ New Packet").click();
    await waitFor(
      () => fetchLog.some((f) => f.method === "POST" && f.url === "/api/referee/packets"),
      4000,
      "create packet POST"
    );
    await flushAsync();

    const createdPackets = await apiJson("/api/referee/packets");
    const targetPkt = createdPackets.find((p) => p.title === "Session 9: Draft Safety");
    assert.ok(targetPkt, "Created packet must exist on server");
    await apiJson(`/api/referee/packets/${encodeURIComponent(targetPkt.slug)}`, {
      method: "PUT",
      body: JSON.stringify({
        locations: [loc1, loc2],
        expected_revision: 1,
      }),
    });
    refPrep1.unmount();

    // Reload Prep Binder with packet_revision 2 and both pinned locations
    const { refereeModule: refPrep2 } = await import("/web/js/modules/referee.js?v=20&reload=5");
    const cPrep2 = makeFreshContainer();
    await refPrep2.mount(cPrep2, createHarnessContext({ mode: "referee", subroute: "prep" }));
    await flushAsync();
    const binderBtn2 = findButton(cPrep2, /Session Prep Binder/i);
    if (binderBtn2) binderBtn2.click();
    await flushAsync();

    const draftSector = "UNSAVED SECTOR DRAFT — KEEP ON REMOVE AND 409";
    const draftRefNotes = "UNSAVED PRIVATE NOTES — DO NOT CLOBBER";
    const getSectorArea = () =>
      cPrep2.querySelectorAll("textarea").find((ta) => ta.placeholder.includes("Sector geography"));
    const getRefNotesArea = () =>
      cPrep2.querySelectorAll("textarea").find((ta) => ta.placeholder.includes("Private Referee secrets"));

    getSectorArea().value = draftSector;
    getSectorArea().dispatchEvent(new Event("input"));
    getRefNotesArea().value = draftRefNotes;
    getRefNotesArea().dispatchEvent(new Event("input"));

    // Remove one pinned location -> unsaved drafts MUST remain intact
    const putCountBeforeRemove = fetchLog.filter(
      (f) => f.method === "PUT" && f.url === `/api/referee/packets/${targetPkt.slug}`
    ).length;
    const removeLocBtn = findButton(cPrep2, /^Remove$/);
    assert.ok(removeLocBtn, "Pinned location Remove button must exist");
    removeLocBtn.click();
    await waitFor(
      () =>
        fetchLog.filter((f) => f.method === "PUT" && f.url === `/api/referee/packets/${targetPkt.slug}`)
          .length > putCountBeforeRemove,
      4000,
      "remove pinned location PUT"
    );
    await flushAsync();

    const removePut = fetchLog
      .filter((f) => f.method === "PUT" && f.url === `/api/referee/packets/${targetPkt.slug}`)
      .at(-1);
    assert.equal(removePut.body.expected_revision, 2, "Remove PUT must send expected_revision: 2");
    assert.equal(getSectorArea().value, draftSector, "Unsaved sector_notes must survive location removal");
    assert.equal(getRefNotesArea().value, draftRefNotes, "Unsaved referee_notes must survive location removal");

    // Simulate another tab updating packet externally (revision 3 -> 4)
    await apiJson(`/api/referee/packets/${encodeURIComponent(targetPkt.slug)}`, {
      method: "PUT",
      body: JSON.stringify({
        locations: [loc2, loc3],
        expected_revision: 3,
      }),
    });

    // Click Save Metadata in stale UI -> triggers HTTP 409, refreshes latest packet, preserves drafts
    const putCountBeforeSave = fetchLog.filter(
      (f) => f.method === "PUT" && f.url === `/api/referee/packets/${targetPkt.slug}`
    ).length;
    let saw409 = false;
    activeFetchInterceptor = async (entry, proceed) => {
      const resp = await proceed();
      if (
        entry.method === "PUT" &&
        entry.url === `/api/referee/packets/${targetPkt.slug}` &&
        resp.status === 409
      ) {
        saw409 = true;
      }
      return resp;
    };
    findButton(cPrep2, "Save Metadata").click();
    await waitFor(
      () =>
        saw409 &&
        fetchLog.filter((f) => f.method === "PUT" && f.url === `/api/referee/packets/${targetPkt.slug}`)
          .length > putCountBeforeSave,
      4000,
      "stale Save Metadata HTTP 409"
    );
    await flushAsync(8);
    activeFetchInterceptor = null;

    assert.equal(saw409, true, "Stale Save Metadata must receive HTTP 409 Conflict");
    assert.equal(getSectorArea().value, draftSector, "Unsaved sector_notes must remain intact after HTTP 409");
    assert.equal(getRefNotesArea().value, draftRefNotes, "Unsaved referee_notes must remain intact after HTTP 409");
    assert.ok(
      cPrep2.textContent.includes(loc3.name),
      "HTTP 409 recovery must refresh latest externally pinned location"
    );
    refPrep2.unmount();
  }
);

// ----------------------------------------------------------------------------
// WORKFLOW 14: Responsive Expedition Copy Verification
// ----------------------------------------------------------------------------
await runWorkflow("14. Responsive Expedition Copy Verification", async () => {
  const explorerBase = await createSavedExplorer({ name: "Sora Wayfarer", max_hp: 36, current_hp: 36 });
  const expStart = await apiJson("/api/expedition/start", {
    method: "POST",
    body: JSON.stringify({
      char_id: explorerBase.id,
      sector_name: "Glass Crater Fringe",
      seed: 1414,
    }),
  });
  const expId = expStart.expedition.expedition_id;
  const encId = "enc-sora-hoop";
  const expWithEncounter = {
    ...expStart.expedition,
    pending_event: {
      id: encId,
      event_type: "encounter",
      title: "Encounter: Hoop",
      creature_slug: "hoop",
      creature_name: "Hoop",
      resolved: false,
      choices: [{ id: "fight_arena", label: "Fight in Combat Arena", style: "danger" }],
    },
  };
  const explorer = await apiJson(`/api/characters/${encodeURIComponent(explorerBase.id)}`, {
    method: "PUT",
    body: JSON.stringify({ expedition_state: expWithEncounter }),
  });

  // Active non-combat encounter view
  const cEncounter = makeFreshContainer();
  await expeditionModule.mount(
    cEncounter,
    createHarnessContext({ activeCharacter: explorer, mode: "play" })
  );
  await flushAsync();
  assert.equal(
    /on the right/i.test(cEncounter.textContent),
    false,
    "Active encounter copy must not contain layout-dependent 'on the right'"
  );
  assert.match(
    cEncounter.textContent,
    /event panel/i,
    "Active encounter copy must direct players to the layout-neutral event panel"
  );
  expeditionModule.unmount();

  // Active combat snapshot view
  const encKey = buildCombatEncounterKey({
    charId: explorer.id,
    expeditionId: expId,
    encounterId: encId,
    sectorName: expWithEncounter.sector_name,
    q: expWithEncounter.current_q,
    r: expWithEncounter.current_r,
    creatureSlug: "hoop",
    encounterType: "encounter",
  });
  localStorage.setItem(
    "gw_active_combat_play_v2",
    JSON.stringify({
      [explorer.id]: {
        active: true,
        combatId: "cmp-workflow-14",
        combatMode: "play",
        initialCharId: explorer.id,
        fromExpedition: true,
        encounterKey: encKey,
        meleeRound: 2,
        outcome: null,
        expeditionReturnSynced: false,
        expeditionContext: {
          expedition_id: expId,
          encounter_id: encId,
          sector_name: expWithEncounter.sector_name,
          q: expWithEncounter.current_q,
          r: expWithEncounter.current_r,
          encounter_type: "encounter",
        },
        creature: { slug: "hoop", name: "Hoop" },
        profile: { armor_class: 6, hit_dice: 3 },
        explorer: { id: explorer.id, current_hp: 30, max_hp: 36 },
        monsters: [{ current_hp: 8, max_hp: 12, alive: true }],
      },
    })
  );

  const cCombatCopy = makeFreshContainer();
  await expeditionModule.mount(
    cCombatCopy,
    createHarnessContext({ activeCharacter: explorer, mode: "play" })
  );
  await flushAsync();
  assert.equal(
    /on the right/i.test(cCombatCopy.textContent),
    false,
    "Active combat expedition copy must not contain layout-dependent 'on the right'"
  );
  assert.match(
    cCombatCopy.textContent,
    /encounter panel/i,
    "Active combat expedition copy must direct players to the layout-neutral encounter panel"
  );
  expeditionModule.unmount();
});

// ----------------------------------------------------------------------------
// WORKFLOW 15: Solo Focus UX (Active Goal Tracker, Collapsible Haven Drawers
//              & Sticky Combat Bar)
// ----------------------------------------------------------------------------
await runWorkflow(
  "15. Solo Focus UX: Active Goal Tracker, Collapsible Haven Drawers & Sticky Combat Bar",
  async () => {
    const gearedExplorer = await createSavedExplorer({
      name: "Dara Trenchcoat",
      max_hp: 40,
      current_hp: 40,
      domars: 220,
      startCampaign: true,
      equipped_weapons: [
        {
          id: "spear",
          name: "Spear",
          weapon_class: 3,
          damage_dice: "1d6",
          is_ranged: false,
          is_powered: false,
          notes: "Balanced frontier spear",
        },
      ],
      equipped_armor: {
        id: "plastic-armor",
        name: "Plastic Armor (Unpowered)",
        base_ac: 3,
        is_powered: false,
        condition_label: "Condition: Good (60% works)",
        notes: "Condition: Good (60% works)",
      },
      inventory: [
        { name: "Dagger", quantity: 1, notes: "Backup frontier blade" },
        { name: "Medi-Kit", quantity: 1, notes: "Restores 3d6 HP" },
        { name: "Martian Snovi", quantity: 1, notes: "Sealed Pre-Cataclysm tin curiosity" },
      ],
    });

    // Mount Haven Outpost at #haven/cantina
    const cHaven = makeFreshContainer();
    await havenModule.mount(
      cHaven,
      createHarnessContext({
        activeCharacter: gearedExplorer,
        mode: "play",
        subroute: "cantina",
      })
    );
    await waitFor(
      () => cHaven.querySelector(".active-goal-bar"),
      4000,
      "Haven .active-goal-bar render"
    );
    await flushAsync();

    const goalBar = cHaven.querySelector(".active-goal-bar");
    assert.ok(goalBar, "Haven must render .active-goal-bar");
    assert.ok(goalBar.textContent.trim().length > 10, ".active-goal-bar must display objective copy");
    const goalCta = goalBar.querySelector("button");
    assert.ok(goalCta, ".active-goal-bar must render a clear CTA button");

    const bulletinDrawer = cHaven.querySelector("details.haven-bulletin-drawer");
    assert.ok(bulletinDrawer, "Haven must render details.haven-bulletin-drawer");
    assert.equal(bulletinDrawer.open, false, "Frontier Bulletin drawer must be closed by default");

    // Switch to #haven/market via live district tab click
    const marketTab = findButton(cHaven, /Quartermaster & Market/i);
    assert.ok(marketTab, "Quartermaster & Market tab must render");
    marketTab.click();
    await waitFor(
      () => cHaven.querySelector("details.panel.char-log-drawer.haven-armory-drawer"),
      4000,
      "Haven Quartermaster armory drawer render"
    );
    await flushAsync();

    const armoryDrawer = cHaven.querySelector(
      "details.panel.char-log-drawer.haven-armory-drawer"
    );
    assert.ok(armoryDrawer, "Market tab must render collapsible .haven-armory-drawer");
    assert.equal(
      armoryDrawer.open,
      false,
      "Armory drawer must be closed by default for an already geared explorer"
    );
    assert.match(cHaven.textContent, /Spear/i, "Equipped weapon must remain visible outside drawer");
    assert.match(
      cHaven.textContent,
      /Plastic Armor/i,
      "Equipped armor must remain visible outside drawer"
    );
    assert.match(
      cHaven.textContent,
      /Owned Pack/i,
      "Owned Pack section must remain visible outside drawer"
    );
    assert.match(
      cHaven.textContent,
      /Medi-Kit/i,
      "Medical supplies must remain visible in Market"
    );
    assert.match(
      cHaven.textContent,
      /Martian Snovi/i,
      "Curiosities must remain visible in Market"
    );
    havenModule.unmount();

    // Mount Combat Arena on an active Play Mode battle and verify sticky bar + scroll log
    const cCombat = makeFreshContainer();
    const combatCtx = createHarnessContext({
      activeCharacter: gearedExplorer,
      mode: "play",
      pendingCombat: {
        creatureSlug: "hoop",
        wild: false,
        fromExpedition: false,
        mode: "play",
      },
    });
    await combatModule.mount(cCombat, combatCtx);
    await waitFor(
      () => cCombat.querySelector(".combat-action-bar.is-sticky"),
      4000,
      "sticky combat action bar render"
    );
    await flushAsync();

    assert.ok(
      cCombat.querySelector(".combat-action-bar.is-sticky"),
      "Combat Arena must render .combat-action-bar.is-sticky"
    );
    assert.ok(
      cCombat.querySelector(".combat-log-scroll"),
      "Combat Arena must render bounded .combat-log-scroll container"
    );
    combatModule.unmount();
  }
);

// ----------------------------------------------------------------------------
// WORKFLOW 16: Tombs of the Ancients 4-Room Vault Delve End-to-End UI Flow
// ----------------------------------------------------------------------------
await runWorkflow(
  "16. Tombs of the Ancients 4-Room Vault Delve End-to-End UI Flow",
  async () => {
    const explorerBase = await createSavedExplorer({
      name: "Kira Delver",
      intelligence: 16,
      max_hp: 56,
      current_hp: 56,
      domars: 180,
      stage_id: 3,
      mental_mutations: [
        {
          name: "Repulsion Field",
          category: "mental",
          is_defect: false,
        },
      ],
    });

    const compRes = await apiJson("/api/workshop/roll-companion", {
      method: "POST",
      body: JSON.stringify({ char_id: explorerBase.id, tier: "medical_recon", seed: 77 }),
    });
    const companionName = compRes.companion.name;

    // Seed 2 in Sector 7 deterministically creates an Active Facility with Stage III I.D.
    const expStart = await apiJson("/api/expedition/start", {
      method: "POST",
      body: JSON.stringify({
        char_id: explorerBase.id,
        sector_name: "Sector 7: The Shattered Spire",
        seed: 2,
      }),
    });
    const expInit = expStart.expedition;
    const vaultHex = expInit.hexes.find((h) => h.poi === "vault_objective");
    assert.ok(vaultHex, "Sector 7 expedition must contain a vault_objective hex");
    vaultHex.discovered = true;
    vaultHex.visited = true;
    expInit.current_q = vaultHex.q;
    expInit.current_r = vaultHex.r;
    expInit.pending_event = {
      id: "evt-wf16-vault-arrival",
      event_type: "vault_objective",
      title: "Ancient Vault Located",
      terrain: vaultHex.terrain || "ruins",
      hex_coord: `(${vaultHex.q}, ${vaultHex.r})`,
      resolved: false,
      choices: [
        {
          id: "enter_vault_delve",
          label: "⚡ Enter Tomb of the Ancients (4-Room Delve)",
          style: "primary",
        },
        { id: "dismiss", label: "Hold Back", style: "secondary" },
      ],
    };

    const placedExplorer = await apiJson(`/api/characters/${encodeURIComponent(explorerBase.id)}`, {
      method: "PUT",
      body: JSON.stringify({ expedition_state: expInit }),
    });

    const cExp = makeFreshContainer();
    const expCtx = createHarnessContext({ activeCharacter: placedExplorer, mode: "play" });
    await expeditionModule.mount(cExp, expCtx);
    await waitFor(
      () => cExp.querySelector(".active-goal-bar"),
      4000,
      "Expedition .active-goal-bar render"
    );
    await flushAsync();

    // Enter Tomb of the Ancients via UI button
    const enterBtn = findButton(cExp, /Enter Tomb of the Ancients/i);
    assert.ok(enterBtn, "Enter Tomb of the Ancients button must render on Vault arrival event");
    enterBtn.click();
    await waitFor(
      () => cExp.querySelector("#vault-delve-stage .vault-delve-panel"),
      4000,
      "Vault delve panel render in #vault-delve-stage"
    );
    await flushAsync();

    assert.equal(
      cExp.querySelectorAll(".vault-room-node").length,
      4,
      "Vault schematic must render exactly 4 .vault-room-node items"
    );
    assert.ok(cExp.querySelector(".vault-delve-haul"), "Vault panel must render .vault-delve-haul");
    assert.ok(
      cExp.querySelector(".vault-delve-state-badge"),
      "Vault panel must render operational state badge"
    );
    assert.ok(cExp.querySelector(".vault-delve-alert"), "Vault panel must render alert level badge");
    assert.match(
      cExp.textContent,
      /Repulsion Field/i,
      "Character-aware Repulsion Field mutation choice must render"
    );
    assert.ok(
      cExp.textContent.includes(companionName),
      `Character-aware companion robot choice (${companionName}) must render`
    );
    assert.ok(
      cExp.querySelector(".vault-choice-tag.is-mutation"),
      "Mutation choice tag (.is-mutation) must render"
    );
    assert.ok(
      cExp.querySelector(".vault-choice-tag.is-companion"),
      "Companion choice tag (.is-companion) must render"
    );

    const resolveGuardianIfNeeded = async () => {
      const sheetNow = await apiJson(`/api/characters/${encodeURIComponent(explorerBase.id)}`);
      const guardian = sheetNow.expedition_state?.active_delve?.pending_guardian_combat;
      if (!guardian) return;
      await apiJson("/api/expedition/combat-return", {
        method: "POST",
        body: JSON.stringify({
          char_id: explorerBase.id,
          outcome: "victory",
          creature_name: guardian.creature_name,
          xp_awarded: 40,
          expedition_id: sheetNow.expedition_state.expedition_id,
          encounter_id: guardian.encounter_id,
          combat_id: `cmp-wf16-${guardian.encounter_id}`,
          seed: 912,
        }),
      });
      expeditionModule.unmount();
      const refreshed = await apiJson(`/api/characters/${encodeURIComponent(explorerBase.id)}`);
      expCtx.setActiveCharacterLocal(refreshed);
      await expeditionModule.mount(cExp, expCtx);
      await flushAsync();
    };

    const advanceCurrentRoom = async (expectedClearedCount) => {
      const techBtn = cExp.querySelector('button[data-choice-id="tech_override"]');
      const fallbackBtn =
        cExp.querySelector('button[data-choice-id="mut_bypass"]') ||
        cExp.querySelector('button[data-choice-id="companion_assist"]') ||
        cExp.querySelector(".vault-choice-card");
      const btn = techBtn || fallbackBtn;
      assert.ok(btn, "Active Vault room must render at least one clickable choice card");
      btn.click();
      await flushAsync(10);
      await resolveGuardianIfNeeded();
      await waitFor(() => {
        const panelGone = !cExp.querySelector(".vault-delve-panel");
        const clearedNow = cExp.querySelectorAll(".vault-room-node.is-cleared").length;
        return panelGone || clearedNow >= expectedClearedCount;
      }, 4000, `Vault room progress >= ${expectedClearedCount} cleared`);
      await flushAsync();
    };

    // Room 1 -> Room 2
    await advanceCurrentRoom(1);
    assert.equal(cExp.querySelectorAll(".vault-room-node.is-cleared").length, 1);
    assert.match(
      cExp.querySelector(".vault-room-node.is-current")?.textContent || "",
      /R2/,
      "Schematic must advance to R2 after clearing R1"
    );
    assert.match(
      cExp.querySelector(".vault-delve-haul")?.textContent || "",
      /XP:\s*\+[1-9]/,
      "Delve haul XP must increment after clearing R1"
    );

    const afterR1Char = await apiJson(`/api/characters/${encodeURIComponent(explorerBase.id)}`);
    const xpAfterR1 = Number(afterR1Char.xp);
    assert.ok(xpAfterR1 > 0, "XP must increase after clearing R1");

    // Early withdrawal -> closes delve panel and unlocks hex map
    const withdrawBtn = findButton(cExp, /Withdraw to Surface/i);
    assert.ok(withdrawBtn, "Withdraw to Surface button must render during R2");
    withdrawBtn.click();
    await waitFor(
      () => !cExp.querySelector(".vault-delve-panel"),
      4000,
      "Vault delve panel closing on Withdraw to Surface"
    );
    await flushAsync();
    assert.equal(
      /Inside Ancient Vault delve/i.test(cExp.textContent),
      false,
      "Surface hex map must unlock cleanly after withdrawing"
    );

    // Re-enter -> resumes at R2 with zero double XP
    const reEnterBtn = findButton(cExp, /Re-Enter/i);
    assert.ok(reEnterBtn, "Re-Enter Vault button must render after withdrawing");
    reEnterBtn.click();
    await waitFor(
      () => cExp.querySelector("#vault-delve-stage .vault-delve-panel"),
      4000,
      "Vault delve panel reopening on resume"
    );
    await flushAsync();

    assert.equal(
      cExp.querySelectorAll(".vault-room-node.is-cleared").length,
      1,
      "R1 must remain cleared after resuming"
    );
    assert.match(
      cExp.querySelector(".vault-room-node.is-current")?.textContent || "",
      /R2/,
      "Resumed delve must open directly at R2"
    );
    const resumedChar = await apiJson(`/api/characters/${encodeURIComponent(explorerBase.id)}`);
    assert.equal(
      Number(resumedChar.xp),
      xpAfterR1,
      "Resuming an early-withdrawn Vault delve must never double-award R1 XP"
    );

    // Room 2 -> Room 3 -> Room 4 (Safe Exit Ready banner renders after R3)
    await advanceCurrentRoom(2);
    await advanceCurrentRoom(3);
    assert.match(
      cExp.textContent,
      /Safe Exit Ready/i,
      "Safe Exit Ready callout must render after clearing R3"
    );
    assert.ok(
      findButton(cExp, /Extract & Complete Vault/i),
      "Extract & Complete Vault button must render after clearing R3"
    );

    // Complete Room 4 Core
    await advanceCurrentRoom(4);
    await waitFor(
      () => !cExp.querySelector(".vault-delve-panel"),
      4000,
      "Vault delve closing after R4 Core completion"
    );
    await flushAsync();

    const completedChar = await apiJson(`/api/characters/${encodeURIComponent(explorerBase.id)}`);
    assert.equal(
      completedChar.expedition_state?.objective_completed,
      true,
      "Expedition objective_completed must be true after completing R4 Core"
    );
    const completedVaultHex = completedChar.expedition_state?.hexes?.find(
      (h) => h.poi === "vault_objective"
    );
    assert.equal(completedVaultHex?.cleared, true, "Vault hex must be marked cleared");

    const coreRelic = (completedChar.inventory || []).find(
      (item) =>
        item.relic_artifact_id &&
        (item.relic_chart === "B" || item.relic_chart === "C") &&
        item.relic_examined === false
    );
    assert.ok(
      coreRelic,
      "Completing R4 Core must persist a guaranteed Chart B or C cloaked relic (relic_examined === false)"
    );
    assert.match(
      cExp.textContent,
      /Core Vault Conquered|Vault Objective Secured/i,
      "Vault completion event must render after finishing R4 Core"
    );

    expeditionModule.unmount();
  }
);

// ----------------------------------------------------------------------------
// WORKFLOW 17: Solo Campaign Start / Faction Isolation / End Lifecycle
// ----------------------------------------------------------------------------
await runWorkflow(
  "17. Solo Campaign Start / Faction Isolation / End Lifecycle",
  async () => {
    const fresh = await createSavedExplorer({
      name: "Kestrel Nomad",
      max_hp: 42,
      current_hp: 42,
      domars: 185,
      xp: 1200,
      inventory: [
        { name: "Medi-Kit", quantity: 1, notes: "Restores 3d6 HP" },
        { name: "Trail Rations", quantity: 3, notes: "Field rations" },
      ],
    });
    assert.equal(fresh.solo_campaign, null, "Fresh explorer must start campaign-free");

    // 1. Haven inactive launch gate: ONLY #start-campaign-btn (no #end-campaign-btn, no Reset)
    const cHaven1 = makeFreshContainer();
    const ctxHaven1 = createHarnessContext({
      activeCharacter: fresh,
      mode: "play",
      subroute: "cantina",
    });
    await havenModule.mount(cHaven1, ctxHaven1);
    await waitFor(
      () => cHaven1.querySelector("#start-campaign-btn"),
      4000,
      "Haven inactive Start Campaign button"
    );
    await flushAsync();
    assert.ok(cHaven1.querySelector("#campaign-title-input"), "Haven must render #campaign-title-input");
    assert.ok(cHaven1.querySelector("#start-campaign-btn"), "Haven must render #start-campaign-btn");
    assert.equal(cHaven1.querySelector("#end-campaign-btn"), null, "Haven must NOT render #end-campaign-btn when inactive");
    assert.equal(findButton(cHaven1, /Reset Campaign/i), null, "Haven must NEVER render a Reset Campaign button");
    assert.equal(findButton(cHaven1, /Quartermaster & Market/i), null, "Haven districts must stay gated before Start Campaign");
    havenModule.unmount();

    // 2. Explorer Sheet inactive state: ONLY #start-campaign-btn (no #end-campaign-btn, no Reset)
    const cSheet = makeFreshContainer();
    const ctxSheet = createHarnessContext({
      activeCharacter: fresh,
      mode: "play",
      subroute: "sheet",
    });
    await charactersModule.mount(cSheet, ctxSheet);
    await waitFor(
      () => cSheet.querySelector("#start-campaign-btn"),
      4000,
      "Explorer Sheet Start Campaign button"
    );
    await flushAsync();
    assert.ok(cSheet.querySelector("#start-campaign-btn"), "Sheet must render #start-campaign-btn when inactive");
    assert.equal(cSheet.querySelector("#end-campaign-btn"), null, "Sheet must NOT render #end-campaign-btn when inactive");
    assert.equal(findButton(cSheet, /Reset Campaign/i), null, "Sheet must NEVER render Reset Campaign");
    charactersModule.unmount();

    // 3. World Atlas #world/alliances inactive state: notice banner + #world-start-campaign-btn + 13 "No Campaign" badges
    const cWorld1 = makeFreshContainer();
    const ctxWorld1 = createHarnessContext({
      activeCharacter: fresh,
      mode: "play",
      subroute: "alliances",
    });
    await worldModule.mount(cWorld1, ctxWorld1);
    await waitFor(
      () => cWorld1.querySelector("#world-start-campaign-btn"),
      4000,
      "World Atlas #world-start-campaign-btn"
    );
    await flushAsync();
    assert.ok(cWorld1.querySelector(".campaign-notice-banner"), "World alliances must render .campaign-notice-banner when inactive");
    assert.equal(cWorld1.querySelector("#end-campaign-btn"), null, "World alliances must NOT render #end-campaign-btn when inactive");
    const inactiveAllianceCards = cWorld1.querySelectorAll("article.world-alliance-card");
    assert.equal(inactiveAllianceCards.length, 13, "World alliances must render all 13 Cryptic Alliances");
    assert.equal(
      cWorld1.querySelectorAll(".world-rep-track").length,
      0,
      "World alliances must NOT render numeric reputation bars outside an active campaign"
    );
    assert.ok(
      inactiveAllianceCards.every((card) => card.textContent.includes("No Campaign")),
      "All 13 alliance cards must show 'No Campaign' badge outside an active campaign"
    );
    worldModule.unmount();

    // 4. Start Campaign from #haven with custom title -> districts unlock, ONLY #end-campaign-btn visible
    const cHaven2 = makeFreshContainer();
    const ctxHaven2 = createHarnessContext({
      activeCharacter: fresh,
      mode: "play",
      subroute: "cantina",
    });
    await havenModule.mount(cHaven2, ctxHaven2);
    await waitFor(
      () => cHaven2.querySelector("#start-campaign-btn"),
      4000,
      "Haven Start Campaign button before launch"
    );
    const titleInput = cHaven2.querySelector("#campaign-title-input");
    titleInput.value = "Iron Relay Signal";
    titleInput.dispatchEvent(new Event("input"));
    cHaven2.querySelector("#start-campaign-btn").click();
    await waitFor(
      () => cHaven2.querySelector("#end-campaign-btn"),
      4000,
      "Haven active #end-campaign-btn after start"
    );
    await flushAsync();
    assert.equal(cHaven2.querySelector("#start-campaign-btn"), null, "Active Haven must NOT render #start-campaign-btn");
    assert.equal(findButton(cHaven2, /Reset Campaign/i), null, "Active Haven must NEVER render Reset Campaign");
    assert.ok(findButton(cHaven2, /Quartermaster & Market/i), "Haven districts must unlock after Start Campaign");
    assert.match(cHaven2.textContent, /Iron Relay Signal/, "Active Haven strip must display campaign title");

    const startedChar = await apiJson(`/api/characters/${encodeURIComponent(fresh.id)}`);
    assert.equal(startedChar.solo_campaign?.title, "Iron Relay Signal");
    assert.equal(startedChar.solo_campaign?.spine?.act, 1);
    havenModule.unmount();

    // 5. World Atlas #world/alliances active state -> no notice banner, 13 numeric meters & Neutral (0)
    const cWorld2 = makeFreshContainer();
    await worldModule.mount(
      cWorld2,
      createHarnessContext({
        activeCharacter: startedChar,
        mode: "play",
        subroute: "alliances",
      })
    );
    await waitFor(
      () => cWorld2.querySelectorAll(".world-rep-track").length === 13,
      4000,
      "13 numeric reputation bars during active campaign"
    );
    await flushAsync();
    assert.equal(cWorld2.querySelector(".campaign-notice-banner"), null, "Active campaign must hide inactive campaign notice");
    assert.equal(cWorld2.querySelector("#world-start-campaign-btn"), null, "Active campaign must hide #world-start-campaign-btn");
    assert.ok(
      cWorld2.querySelectorAll("article.world-alliance-card").every((card) =>
        card.textContent.includes("Neutral (0)") || card.textContent.includes("Neutral (+0)")
      ),
      "All 13 alliances must show active Neutral standing"
    );
    worldModule.unmount();

    // 6. Stage a Play combat snapshot + start an expedition, then End Campaign via modal
    const combatMap = {
      [fresh.id]: {
        combatId: "cmb-end-campaign-test",
        explorer: { id: fresh.id, name: fresh.name, current_hp: 30, max_hp: 42 },
        creature: { slug: "hoop", name: "Hoop" },
        meleeRound: 2,
      },
    };
    localStorage.setItem("gw_active_combat_play_v2", JSON.stringify(combatMap));

    const expRes = await apiJson("/api/expedition/start", {
      method: "POST",
      body: JSON.stringify({ char_id: fresh.id, sector_id: "sector-7-shattered-spire", seed: 77 }),
    });
    const activeExpChar = expRes.character;
    assert.ok(activeExpChar.expedition_state, "Expedition must be active before ending campaign");

    const cHaven3 = makeFreshContainer();
    const ctxHaven3 = createHarnessContext({
      activeCharacter: activeExpChar,
      mode: "play",
      subroute: "cantina",
    });
    await havenModule.mount(cHaven3, ctxHaven3);
    await waitFor(
      () => cHaven3.querySelector("#end-campaign-btn"),
      4000,
      "Haven active #end-campaign-btn before End"
    );
    cHaven3.querySelector("#end-campaign-btn").click();
    await waitFor(
      () => document.getElementById("confirm-end-campaign-btn"),
      4000,
      "End Campaign confirmation modal button"
    );
    document.getElementById("confirm-end-campaign-btn").click();
    await waitFor(
      () => cHaven3.querySelector("#start-campaign-btn"),
      4000,
      "Haven returning to #start-campaign-btn after End Campaign"
    );
    await flushAsync();
    assert.equal(cHaven3.querySelector("#end-campaign-btn"), null, "Inactive Haven must hide #end-campaign-btn after End");

    // Combat snapshot for this explorer must be cleared
    const rawCombatMapAfter = localStorage.getItem("gw_active_combat_play_v2");
    const parsedCombatMapAfter = rawCombatMapAfter ? JSON.parse(rawCombatMapAfter) : {};
    assert.equal(
      parsedCombatMapAfter[fresh.id],
      undefined,
      "Ending a campaign must clear gw_active_combat_play_v2[charId]"
    );

    // Server persistence check: campaign cleared, explorer permanent traits preserved
    const afterEnd = await apiJson(`/api/characters/${encodeURIComponent(fresh.id)}`);
    assert.equal(afterEnd.solo_campaign, null, "solo_campaign must be null after End Campaign");
    assert.equal(afterEnd.expedition_state, null, "expedition_state must be null after End Campaign");
    assert.deepEqual(afterEnd.faction_reputation, {}, "faction_reputation must be empty after End Campaign");
    assert.equal(afterEnd.domars, 185, "Domars must be preserved after End Campaign");
    assert.equal(afterEnd.xp, 1200, "XP must be preserved after End Campaign");
    assert.equal(afterEnd.max_hp, 42, "max_hp must be preserved after End Campaign");
    assert.equal(afterEnd.inventory.length, 2, "Inventory items must be preserved after End Campaign");
    havenModule.unmount();

    // 7. World Atlas #world/alliances back to "No Campaign" after End
    const cWorld3 = makeFreshContainer();
    await worldModule.mount(
      cWorld3,
      createHarnessContext({
        activeCharacter: afterEnd,
        mode: "play",
        subroute: "alliances",
      })
    );
    await waitFor(
      () => cWorld3.querySelector("#world-start-campaign-btn"),
      4000,
      "World Atlas returning to inactive state after End Campaign"
    );
    assert.equal(cWorld3.querySelectorAll(".world-rep-track").length, 0, "Meters must disappear after End Campaign");
    worldModule.unmount();
  }
);

// ----------------------------------------------------------------------------
// WORKFLOW 18: Haven Outpost Upgrades, Faction Clocks & Frontier Sector Memory
// ----------------------------------------------------------------------------
await runWorkflow(
  "18. Haven Outpost Upgrades, Faction Clocks & Frontier Sector Memory",
  async () => {
    const explorer = await createSavedExplorer({
      name: "Dara Frontier",
      intelligence: 15,
      max_hp: 48,
      current_hp: 48,
      domars: 900,
      xp: 1000,
      inventory: [
        { name: "Medi-Kit", quantity: 1, notes: "Restores 3d6 HP" },
        { name: "Trail Rations", quantity: 2, notes: "Field rations" },
      ],
    });

    const startRes = await apiJson(`/api/campaign/${encodeURIComponent(explorer.id)}/start`, {
      method: "POST",
      body: JSON.stringify({ title: "Frontier Beacon 2471", seed: 404 }),
    });
    const activeChar = startRes.character;
    assert.ok(activeChar.solo_campaign, "Campaign must be active for Workflow 18");

    // 1. Mount #haven -> #haven-upgrades-drawer starts closed, upgrade archive_hearth & watchtower
    const cHaven1 = makeFreshContainer();
    const ctxHaven1 = createHarnessContext({
      activeCharacter: activeChar,
      mode: "play",
      subroute: "cantina",
    });
    await havenModule.mount(cHaven1, ctxHaven1);
    await waitFor(
      () => cHaven1.querySelector("#haven-upgrades-drawer"),
      4000,
      "Haven upgrades drawer render"
    );
    await flushAsync();

    const upgradesDrawer = cHaven1.querySelector("#haven-upgrades-drawer");
    assert.equal(
      upgradesDrawer.open,
      false,
      "#haven-upgrades-drawer must start closed by default for compact UX"
    );
    upgradesDrawer.open = true;
    upgradesDrawer.dispatchEvent(new Event("toggle"));

    const archiveBtn = cHaven1.querySelector('button[data-upgrade-facility="archive_hearth"]');
    assert.ok(archiveBtn, "Archive Hearth upgrade button must exist");
    archiveBtn.click();
    await waitFor(() => {
      const card = cHaven1.querySelector('.facility-upgrade-card[data-facility-id="archive_hearth"]');
      return card && card.querySelectorAll(".rank-pip.is-filled").length === 1;
    }, 4000, "Archive Hearth Rank 1 upgrade");
    await flushAsync();
    assert.equal(
      cHaven1.querySelector("#haven-upgrades-drawer")?.open,
      true,
      "#haven-upgrades-drawer must remain open across upgrade re-render"
    );

    const watchBtn = cHaven1.querySelector('button[data-upgrade-facility="watchtower"]');
    assert.ok(watchBtn, "Watchtower upgrade button must exist");
    watchBtn.click();
    await waitFor(() => {
      const drawerNow = cHaven1.querySelector("#haven-upgrades-drawer");
      return (
        drawerNow &&
        drawerNow.textContent.includes("Fortified Outpost") &&
        drawerNow.textContent.includes("2/15")
      );
    }, 4000, "Prosperity upgrade to Fortified Outpost (2/15)");
    await flushAsync();

    const watchCard = cHaven1.querySelector('.facility-upgrade-card[data-facility-id="watchtower"]');
    assert.equal(
      watchCard.querySelectorAll(".rank-pip.is-filled").length,
      1,
      "Watchtower must show 1 filled rank pip"
    );
    const havenAfterWatch = await apiJson(`/api/expedition/${encodeURIComponent(explorer.id)}/haven`);
    assert.equal(havenAfterWatch.rumor_cost_domars, 8, "Watchtower R1 must discount rumor cost to 8D");
    assert.equal(havenAfterWatch.base_rumor_cost_domars, 15, "Base rumor cost must remain 15D");

    // 2. Open #haven-clocks-drawer -> 6 cards -> Support (+1) -> Disrupt (-1)
    const clocksDrawer = cHaven1.querySelector("#haven-clocks-drawer");
    assert.ok(clocksDrawer, "#haven-clocks-drawer must render inside Cantina");
    clocksDrawer.open = true;
    clocksDrawer.dispatchEvent(new Event("toggle"));

    const clockCards = cHaven1.querySelectorAll("#faction-clocks-panel .faction-clock-card");
    assert.equal(clockCards.length, 6, "#faction-clocks-panel must render 6 .faction-clock-card items");

    const supportBtn = cHaven1.querySelector(
      'button[data-clock-action="support"][data-clock-id="brotherhood-relay-accord"]'
    );
    assert.ok(supportBtn, "Brotherhood Relay Accord Support button must exist");
    assert.equal(supportBtn.disabled, false, "Support button must be enabled at Archive Hearth Rank 1");
    supportBtn.click();
    await waitFor(() => {
      const card = cHaven1.querySelector(
        '.faction-clock-card[data-clock-id="brotherhood-relay-accord"]'
      );
      return card && card.querySelectorAll(".clock-seg.is-filled").length === 1;
    }, 4000, "Brotherhood clock Support filling 1 segment");
    await flushAsync();

    const disruptBtn = cHaven1.querySelector(
      'button[data-clock-action="disrupt"][data-clock-id="brotherhood-relay-accord"]'
    );
    assert.ok(disruptBtn, "Brotherhood Relay Accord Disrupt button must exist");
    assert.equal(disruptBtn.disabled, false, "Disrupt button must be enabled when clock has 1 segment");
    disruptBtn.click();
    await waitFor(() => {
      const card = cHaven1.querySelector(
        '.faction-clock-card[data-clock-id="brotherhood-relay-accord"]'
      );
      return card && card.querySelectorAll(".clock-seg.is-filled").length === 0;
    }, 4000, "Brotherhood clock Disrupt decrementing back to 0 segments");
    await flushAsync();
    havenModule.unmount();

    // 3. Deploy to Sector 7, check Watchtower rumor discount in live Rumor Board UI, breach Vault, return
    const deploy1 = await apiJson("/api/expedition/start", {
      method: "POST",
      body: JSON.stringify({
        char_id: explorer.id,
        sector_name: "Sector 7: The Shattered Spire",
        seed: 2,
      }),
    });

    const cHavenRumor = makeFreshContainer();
    await havenModule.mount(
      cHavenRumor,
      createHarnessContext({
        activeCharacter: deploy1.character,
        mode: "play",
        subroute: "cantina",
      })
    );
    await waitFor(
      () => cHavenRumor.textContent.includes("Caravan Master Tilda's Sector Rumor Board"),
      4000,
      "Haven rumor board during active expedition at (0,0)"
    );
    await flushAsync();
    assert.match(
      cHavenRumor.textContent,
      /Discount:\s*8D\s*\(was\s*15D\)/i,
      "Rumor board must display Watchtower R1 discount badge"
    );
    havenModule.unmount();

    const exp1 = deploy1.expedition;
    const vaultHex = exp1.hexes.find((h) => h.poi === "vault_objective");
    assert.ok(vaultHex, "Sector 7 must contain a vault_objective hex");
    vaultHex.discovered = true;
    vaultHex.visited = true;
    exp1.current_q = vaultHex.q;
    exp1.current_r = vaultHex.r;
    exp1.steps_taken = 1;
    exp1.pending_event = {
      id: "evt-wf18-vault",
      event_type: "vault_objective",
      title: "Ancient Vault Located",
      terrain: vaultHex.terrain || "ruins",
      hex_coord: `(${vaultHex.q}, ${vaultHex.r})`,
      resolved: false,
      choices: [
        { id: "breach_vault", label: "Breach Vault", style: "primary" },
        { id: "dismiss", label: "Hold Back", style: "secondary" },
      ],
    };
    await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`, {
      method: "PUT",
      body: JSON.stringify({ expedition_state: exp1 }),
    });
    await apiJson("/api/expedition/resolve-choice", {
      method: "POST",
      body: JSON.stringify({ char_id: explorer.id, choice_id: "breach_vault", seed: 55 }),
    });
    const endRes = await apiJson("/api/expedition/end", {
      method: "POST",
      body: JSON.stringify({ char_id: explorer.id }),
    });
    const returnedChar = endRes.character;
    assert.equal(
      endRes.debrief?.frontier_update?.boon_unlocked_now,
      true,
      "Ending after breaching Sector 7 Vault must unlock its sector boon"
    );

    // 4. Homecoming Debrief displays .debrief-frontier-update
    const cHavenDebrief = makeFreshContainer();
    await havenModule.mount(
      cHavenDebrief,
      createHarnessContext({
        activeCharacter: returnedChar,
        mode: "play",
        subroute: "cantina",
      })
    );
    await waitFor(
      () => cHavenDebrief.querySelector(".debrief-frontier-update"),
      4000,
      "Homecoming Debrief .debrief-frontier-update"
    );
    await flushAsync();
    assert.match(
      cHavenDebrief.querySelector(".debrief-frontier-update").textContent,
      /Orbital Relay Telemetry/i,
      "Debrief frontier update must announce unlocked Orbital Relay Telemetry boon"
    );
    havenModule.unmount();

    // 5. #world/sectors displays .sector-memory-pills with Deployed 1x, Vault Cleared, Boon
    const cWorldSectors = makeFreshContainer();
    await worldModule.mount(
      cWorldSectors,
      createHarnessContext({
        activeCharacter: returnedChar,
        mode: "play",
        subroute: "sectors",
      })
    );
    await waitFor(
      () => cWorldSectors.querySelector(".sector-memory-pills"),
      4000,
      "World sectors .sector-memory-pills render"
    );
    await flushAsync();
    const s7PillsText = cWorldSectors.querySelector(".sector-memory-pills").textContent;
    assert.match(s7PillsText, /Deployed 1x/i, "Sector memory pills must show Deployed 1x");
    assert.match(s7PillsText, /Vault Cleared/i, "Sector memory pills must show Vault Cleared");
    assert.match(
      s7PillsText,
      /Boon:\s*Orbital Relay Telemetry/i,
      "Sector memory pills must show Boon: Orbital Relay Telemetry"
    );
    worldModule.unmount();

    // 6. Re-deploy to Sector 7 -> #wasteland renders .sector-memory-strip
    const redeploy = await apiJson("/api/expedition/start", {
      method: "POST",
      body: JSON.stringify({
        char_id: explorer.id,
        sector_name: "Sector 7: The Shattered Spire",
        seed: 19,
      }),
    });
    assert.equal(
      redeploy.expedition?.frontier_memory_snapshot?.times_deployed,
      1,
      "Returning deployment must include frontier_memory_snapshot"
    );

    const cExp = makeFreshContainer();
    await expeditionModule.mount(
      cExp,
      createHarnessContext({
        activeCharacter: redeploy.character,
        mode: "play",
      })
    );
    await waitFor(
      () => cExp.querySelector(".sector-memory-strip"),
      4000,
      "Expedition .sector-memory-strip render on returning deployment"
    );
    await flushAsync();
    const stripText = cExp.querySelector(".sector-memory-strip").textContent;
    assert.match(stripText, /Deployment #2/i, "Memory strip must display Deployment #2");
    assert.match(stripText, /Vault Cleared/i, "Memory strip must display Vault Cleared");
    assert.match(stripText, /Orbital Relay Telemetry/i, "Memory strip must display active boon");
    expeditionModule.unmount();

    // 7. End Campaign wipes upgrades, clocks & frontier memory while explorer stats/Domars/inventory survive
    const preEndDomars = redeploy.character.domars;
    const preEndXp = redeploy.character.xp;
    const preEndInvLen = redeploy.character.inventory.length;

    const cHavenEnd = makeFreshContainer();
    await havenModule.mount(
      cHavenEnd,
      createHarnessContext({
        activeCharacter: redeploy.character,
        mode: "play",
        subroute: "cantina",
      })
    );
    await waitFor(
      () => cHavenEnd.querySelector("#end-campaign-btn"),
      4000,
      "Haven #end-campaign-btn before wiping Chunk 2 state"
    );
    cHavenEnd.querySelector("#end-campaign-btn").click();
    await waitFor(
      () => document.getElementById("confirm-end-campaign-btn"),
      4000,
      "End Campaign confirmation button"
    );
    document.getElementById("confirm-end-campaign-btn").click();
    await waitFor(
      () => cHavenEnd.querySelector("#start-campaign-btn"),
      4000,
      "Haven back to inactive launch state after End Campaign"
    );
    await flushAsync();
    havenModule.unmount();

    const postEndStatus = await apiJson(`/api/campaign/${encodeURIComponent(explorer.id)}`);
    assert.equal(postEndStatus.active, false);
    assert.deepEqual(postEndStatus.faction_clocks, [], "Clocks must be cleared after End Campaign");
    assert.deepEqual(
      postEndStatus.frontier_memory,
      { sectors: {}, active_boons: [], world_events: [] },
      "Frontier memory must be wiped after End Campaign"
    );
    assert.ok(
      postEndStatus.facility_catalog.every((f) => f.rank === 0),
      "All 5 Haven facilities must reset to rank 0 after End Campaign"
    );
    const afterEnd = postEndStatus.character;
    assert.equal(afterEnd.domars, preEndDomars, "Domars must survive End Campaign");
    assert.equal(afterEnd.xp, preEndXp, "XP must survive End Campaign");
    assert.equal(afterEnd.max_hp, 48, "max_hp must survive End Campaign");
    assert.equal(afterEnd.inventory.length, preEndInvLen, "Inventory must survive End Campaign");

    const cWorldCleared = makeFreshContainer();
    await worldModule.mount(
      cWorldCleared,
      createHarnessContext({
        activeCharacter: afterEnd,
        mode: "play",
        subroute: "sectors",
      })
    );
    await waitFor(
      () => cWorldCleared.querySelectorAll("article.sector-atlas-card").length === 8,
      4000,
      "World sectors after End Campaign"
    );
    assert.equal(
      cWorldCleared.querySelectorAll(".sector-memory-pills").length,
      0,
      "Sector memory pills must be cleared after End Campaign"
    );
    worldModule.unmount();
  }
);

// ----------------------------------------------------------------------------
// WORKFLOW 19: Character-Scoped Logistics Reloading & Companion Robot Bonds /
//              Permanent Chassis Modules
// ----------------------------------------------------------------------------
await runWorkflow(
  "19. Character-Scoped Logistics Reloading & Companion Robot Bonds / Permanent Modules",
  async () => {
    const explorer = await createSavedExplorer({
      name: "Tessa Conduit",
      intelligence: 14,
      max_hp: 44,
      current_hp: 44,
      domars: 450,
      xp: 900,
      equipped_weapons: [
        {
          id: "laser-pistol",
          name: "Laser Pistol",
          weapon_class: 9,
          damage_dice: "3d6",
          is_ranged: true,
          is_powered: true,
          shots_remaining: 4,
          max_shots: 10,
        },
        {
          id: "slug-thrower",
          name: "Slug Thrower",
          weapon_class: 6,
          damage_dice: "2d6",
          is_ranged: true,
          is_powered: false,
          shots_remaining: 10,
          max_shots: 75,
        },
      ],
      inventory: [
        { name: "Solar Energy Cell", quantity: 1, notes: "Reusable 1978 solar cell" },
        { name: "Ammo Clip", quantity: 1, notes: "Projectile ammo clip" },
        { name: "Trail Rations", quantity: 2, notes: "Field rations" },
      ],
      startCampaign: true,
      campaignTitle: "Logistics & Iron Bond",
    });

    // Attach a deterministic active Companion Robot (20 Max HP, AC 5)
    const withCompanion = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`, {
      method: "PUT",
      body: JSON.stringify({
        companions: [
          {
            id: "sparky-7",
            slug: "sparky-7",
            name: "Sparky-7",
            status: "active",
            hit_dice: 4,
            current_hp: 20,
            max_hp: 20,
            armor_class: 5,
            energy_screen_hp: 6,
            energy_screen_max_hp: 12,
            features: [],
            sensors: ["Optical"],
            attacks: [
              {
                name: "Blaster Mount",
                damage_dice: "1d8",
                attack_type: "ranged",
                flavor_kind: "energy",
                stun_turns: 0,
              },
            ],
          },
        ],
      }),
    });

    // Upgrade robot_bay to Rank 1 and solar_bench to Rank 1
    await apiJson(`/api/campaign/${encodeURIComponent(explorer.id)}/haven-upgrade`, {
      method: "POST",
      body: JSON.stringify({ facility_id: "robot_bay" }),
    });
    const benchUp = await apiJson(`/api/campaign/${encodeURIComponent(explorer.id)}/haven-upgrade`, {
      method: "POST",
      body: JSON.stringify({ facility_id: "solar_bench" }),
    });
    const readyChar = benchUp.character;
    assert.equal(readyChar.solo_campaign.haven_upgrades.robot_bay, 1);
    assert.equal(readyChar.solo_campaign.haven_upgrades.solar_bench, 1);

    // 1. Mount #haven/market -> verify #logistics-reload-panel, recharge Laser Pistol (reusable Solar Cell), reload Slug Thrower (Ammo Clip consumed)
    const cMarket = makeFreshContainer();
    const ctxMarket = createHarnessContext({
      activeCharacter: readyChar,
      mode: "play",
      subroute: "market",
    });
    await havenModule.mount(cMarket, ctxMarket);
    await waitFor(
      () => cMarket.querySelector("#logistics-reload-panel"),
      4000,
      "Haven Market #logistics-reload-panel render"
    );
    await flushAsync();

    const reloadPanel = cMarket.querySelector("#logistics-reload-panel");
    const pillsText = reloadPanel.querySelector(".logistics-supply-pills")?.textContent || "";
    assert.match(pillsText, /Trail Rations:\s*2/i, "Reload panel must show Trail Rations: 2");
    assert.match(pillsText, /Energy Cells:\s*1/i, "Reload panel must show Energy Cells: 1");
    assert.match(pillsText, /Reusable/i, "Reload panel must tag Solar Energy Cell as Reusable");
    assert.match(pillsText, /Ammo Clips:\s*1/i, "Reload panel must show Ammo Clips: 1");
    assert.match(reloadPanel.textContent, /Laser Pistol/i, "Reload panel must list Laser Pistol");
    assert.match(reloadPanel.textContent, /Slug Thrower/i, "Reload panel must list Slug Thrower");

    const cellReloadBtn = reloadPanel.querySelector(
      'button[data-reload-weapon][data-reload-source="cell"]'
    );
    assert.ok(cellReloadBtn, "Laser Pistol must expose cell reload button");
    cellReloadBtn.click();
    await waitFor(() => {
      const rp = cMarket.querySelector("#logistics-reload-panel");
      return rp && /Laser Pistol[\s\S]*?10\/10 shots/i.test(rp.textContent);
    }, 4000, "Laser Pistol reaching 10/10 shots");
    await flushAsync();

    const afterLaser = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`);
    assert.equal(
      afterLaser.equipped_weapons.find((w) => w.id === "laser-pistol").shots_remaining,
      10,
      "Laser Pistol must persist 10/10 shots"
    );
    assert.equal(
      afterLaser.inventory.some((it) => it.name === "Solar Energy Cell" && it.quantity >= 1),
      true,
      "Reusable Solar Energy Cell must remain in inventory after recharging Laser Pistol"
    );

    const ammoReloadBtn = cMarket.querySelector(
      'button[data-reload-weapon][data-reload-source="ammo"]'
    );
    assert.ok(ammoReloadBtn, "Slug Thrower must expose ammo reload button");
    ammoReloadBtn.click();
    await waitFor(() => {
      const rp = cMarket.querySelector("#logistics-reload-panel");
      return rp && /Slug Thrower[\s\S]*?75\/75 shots/i.test(rp.textContent);
    }, 4000, "Slug Thrower reaching 75/75 shots");
    await flushAsync();

    const afterSlug = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`);
    assert.equal(
      afterSlug.equipped_weapons.find((w) => w.id === "slug-thrower").shots_remaining,
      75,
      "Slug Thrower must persist 75/75 shots"
    );
    assert.equal(
      afterSlug.inventory.some((it) => it.name === "Ammo Clip"),
      false,
      "Ammo Clip must be consumed after reloading Slug Thrower"
    );
    havenModule.unmount();

    // 2. Mount #haven/bays -> verify #companion-bond-panel, 6 module cards, install Duralloy Armor Plates (+8 Max HP, -1 AC)
    const cBays = makeFreshContainer();
    const ctxBays = createHarnessContext({
      activeCharacter: afterSlug,
      mode: "play",
      subroute: "bays",
    });
    await havenModule.mount(cBays, ctxBays);
    await waitFor(
      () => cBays.querySelector("#companion-bond-panel"),
      4000,
      "Haven Bays #companion-bond-panel render"
    );
    await flushAsync();

    const bondPanel = cBays.querySelector("#companion-bond-panel");
    assert.match(bondPanel.textContent, /Rank 1 · Linked Unit/i, "Bond panel must show Rank 1 · Linked Unit");
    assert.equal(
      bondPanel.querySelectorAll(".companion-module-card").length,
      6,
      "Bond panel must render all 6 .companion-module-card entries"
    );

    const duralloyBtn = bondPanel.querySelector('button[data-install-module="duralloy-plates"]');
    assert.ok(duralloyBtn, "Duralloy Armor Plates install button must exist at Robot Bay Rank 1");
    duralloyBtn.click();
    await waitFor(() => {
      const card = cBays.querySelector('.companion-module-card[data-module-id="duralloy-plates"]');
      return card && /Installed/i.test(card.textContent);
    }, 4000, "Duralloy Armor Plates Installed state");
    await flushAsync();

    const afterInstall = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`);
    assert.equal(afterInstall.companions[0].max_hp, 28, "Duralloy plates must add +8 Max HP (20 -> 28)");
    assert.equal(afterInstall.companions[0].armor_class, 4, "Duralloy plates must improve AC by 1 (5 -> 4)");
    assert.deepEqual(
      afterInstall.companions[0].installed_modules,
      ["duralloy-plates"],
      "installed_modules must record duralloy-plates"
    );

    // 3. End Campaign -> verify permanent companion modules, Bond Rank, reloaded weapons & Solar Cell survive on #explorer/sheet
    await waitFor(
      () => cBays.querySelector("#end-campaign-btn"),
      4000,
      "#end-campaign-btn in Haven Bays"
    );
    cBays.querySelector("#end-campaign-btn").click();
    await waitFor(
      () => document.getElementById("confirm-end-campaign-btn"),
      4000,
      "Confirm End Campaign button"
    );
    document.getElementById("confirm-end-campaign-btn").click();
    await waitFor(
      () => cBays.querySelector("#start-campaign-btn"),
      4000,
      "Haven back to inactive launch state after End Campaign"
    );
    await flushAsync();
    havenModule.unmount();

    const afterEnd = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`);
    assert.equal(afterEnd.solo_campaign, null, "Campaign must be ended");
    assert.equal(
      afterEnd.equipped_weapons.find((w) => w.id === "laser-pistol").shots_remaining,
      10,
      "Reloaded Laser Pistol shots must survive End Campaign"
    );
    assert.equal(
      afterEnd.equipped_weapons.find((w) => w.id === "slug-thrower").shots_remaining,
      75,
      "Reloaded Slug Thrower shots must survive End Campaign"
    );
    assert.equal(
      afterEnd.inventory.some((it) => it.name === "Solar Energy Cell" && it.quantity >= 1),
      true,
      "Solar Energy Cell must survive End Campaign"
    );

    const cSheet = makeFreshContainer();
    await charactersModule.mount(
      cSheet,
      createHarnessContext({
        activeCharacter: afterEnd,
        mode: "play",
        subroute: "sheet",
      })
    );
    await waitFor(
      () => {
        const card = cSheet.querySelector("#sheet-companion-card");
        return card && /Duralloy Armor Plates/i.test(card.textContent);
      },
      4000,
      "#sheet-companion-card rendering installed Duralloy Armor Plates after End Campaign"
    );
    await flushAsync();
    const sheetCardText = cSheet.querySelector("#sheet-companion-card").textContent;
    assert.match(
      sheetCardText,
      /Rank 1 · Linked Unit/i,
      "#sheet-companion-card must display Bond Rank outside a campaign"
    );
    assert.match(
      sheetCardText,
      /Duralloy Armor Plates/i,
      "#sheet-companion-card must display installed Duralloy Armor Plates outside a campaign"
    );
    assert.match(sheetCardText, /28\/28 HP/i, "#sheet-companion-card must show boosted 28/28 HP");
    assert.match(sheetCardText, /AC 4/i, "#sheet-companion-card must show boosted AC 4");
    charactersModule.unmount();
  }
);

// ----------------------------------------------------------------------------
// WORKFLOW 20: 4-Act Campaign Spine, NPC Story Chains, Starport Omega Finale
//              & Epilogue
// ----------------------------------------------------------------------------
await runWorkflow(
  "20. 4-Act Campaign Spine, NPC Story Chains, Starport Omega Finale & Epilogue",
  async () => {
    const explorer = await createSavedExplorer({
      name: "Mira Signal",
      intelligence: 16,
      max_hp: 52,
      current_hp: 52,
      domars: 600,
      xp: 600,
      stage_id: 5,
      inventory: [{ name: "Trail Rations", quantity: 2, notes: "Field rations" }],
      startCampaign: true,
      campaignTitle: "The 2322 Signal Run",
    });

    const clearSectorVault = async (sectorName, seed) => {
      const startRes = await apiJson("/api/expedition/start", {
        method: "POST",
        body: JSON.stringify({ char_id: explorer.id, sector_name: sectorName, seed }),
      });
      const exp = startRes.expedition;
      const vaultHex = exp.hexes.find((h) => h.poi === "vault_objective");
      assert.ok(vaultHex, `${sectorName} must contain a vault_objective hex`);
      vaultHex.discovered = true;
      vaultHex.visited = true;
      exp.current_q = vaultHex.q;
      exp.current_r = vaultHex.r;
      exp.steps_taken = 2;
      exp.pending_event = {
        id: `evt-wf20-${seed}`,
        event_type: "vault_objective",
        title: "Ancient Vault Located",
        terrain: vaultHex.terrain || "ruins",
        hex_coord: `(${vaultHex.q}, ${vaultHex.r})`,
        resolved: false,
        choices: [
          { id: "breach_vault", label: "Breach Vault", style: "primary" },
          { id: "dismiss", label: "Hold Back", style: "secondary" },
        ],
      };
      await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`, {
        method: "PUT",
        body: JSON.stringify({ expedition_state: exp }),
      });
      const breachRes = await apiJson("/api/expedition/resolve-choice", {
        method: "POST",
        body: JSON.stringify({ char_id: explorer.id, choice_id: "breach_vault", seed: seed + 5 }),
      });
      const endRes = await apiJson("/api/expedition/end", {
        method: "POST",
        body: JSON.stringify({ char_id: explorer.id }),
      });
      return { breachRes, endRes };
    };

    // 1. Clear Vault #1 -> build 1 Haven upgrade -> verify Act I -> Act II auto-promotion (+250 XP)
    const run1 = await clearSectorVault("Sector 7: The Shattered Spire", 101);
    assert.ok(run1.breachRes.signal_fragment_recovered, "Vault #1 must recover Signal Fragment #1");
    const upRes = await apiJson(`/api/campaign/${encodeURIComponent(explorer.id)}/haven-upgrade`, {
      method: "POST",
      body: JSON.stringify({ facility_id: "archive_hearth" }),
    });
    assert.equal(upRes.act_advanced, true, "Fragment #1 + 1 Haven upgrade must promote Act I -> Act II");
    assert.equal(upRes.new_act, 2, "Must promote to Act II");
    assert.equal(upRes.spine_update?.xp_awarded, 250, "Act I -> Act II must grant +250 Story XP");

    // Clear Vault #2 & Vault #3 in distinct sectors -> 3 Signal Fragments recovered
    const run2 = await clearSectorVault("Bramble Verge", 202);
    const run3 = await clearSectorVault("Rustbelt Deadlands", 303);
    assert.ok(run2.breachRes.signal_fragment_recovered, "Vault #2 must recover Signal Fragment #2");
    assert.ok(run3.breachRes.signal_fragment_recovered, "Vault #3 must recover Signal Fragment #3");
    const readyForDecrypt = run3.endRes.character;
    assert.equal(readyForDecrypt.solo_campaign.spine.act, 2);
    assert.equal(readyForDecrypt.solo_campaign.spine.signal_fragments.length, 3);

    // 2. Mount #haven -> #campaign-spine-drawer auto-opens with #spine-decrypt-btn enabled
    const cHaven1 = makeFreshContainer();
    const ctxHaven1 = createHarnessContext({
      activeCharacter: readyForDecrypt,
      mode: "play",
      subroute: "cantina",
    });
    await havenModule.mount(cHaven1, ctxHaven1);
    await waitFor(
      () => cHaven1.querySelector("#campaign-spine-drawer"),
      4000,
      "#campaign-spine-drawer render"
    );
    await flushAsync();

    const spineDrawer = cHaven1.querySelector("#campaign-spine-drawer");
    assert.equal(spineDrawer.open, true, "#campaign-spine-drawer must auto-open when decrypt is ready");
    const decryptBtn = cHaven1.querySelector("#spine-decrypt-btn");
    assert.ok(decryptBtn && !decryptBtn.disabled, "#spine-decrypt-btn must be enabled with 3 fragments");

    // Claim an NPC story quest stage via button[data-claim-npc-quest]
    const tildaClaimBtn = cHaven1.querySelector('button[data-claim-npc-quest="quest-tilda"]');
    assert.ok(tildaClaimBtn, "quest-tilda Stage 1 claim button must be enabled");
    tildaClaimBtn.click();
    await waitFor(() => {
      const row = cHaven1.querySelector('.npc-quest-row[data-npc-quest-id="quest-tilda"]');
      return row && /Stage 1\/3/i.test(row.textContent);
    }, 4000, "quest-tilda advancing to Stage 1/3");
    await flushAsync();

    // Click #spine-decrypt-btn -> verify Act III & .spine-convergence-grid
    const decryptBtnNow = cHaven1.querySelector("#spine-decrypt-btn");
    assert.ok(decryptBtnNow && !decryptBtnNow.disabled, "#spine-decrypt-btn must remain enabled after quest claim");
    decryptBtnNow.click();
    await waitFor(
      () => cHaven1.querySelector(".spine-convergence-grid"),
      4000,
      "Act III .spine-convergence-grid render"
    );
    await flushAsync();
    const act3DrawerText = cHaven1.querySelector("#campaign-spine-drawer").textContent;
    assert.match(
      act3DrawerText,
      /Act III:/i,
      "Spine drawer must advance to Act III without duplicate Act prefix"
    );
    assert.doesNotMatch(
      act3DrawerText,
      /Act\s+\d+\s*·\s*Act\s+[IVX]+/i,
      "Spine drawer must not render duplicate Act prefix"
    );

    // Click clock_sabotage -> verify Act IV & omega_clearance
    const sabBtn = cHaven1.querySelector('button[data-convergence-path="clock_sabotage"]');
    assert.ok(sabBtn && !sabBtn.disabled, "clock_sabotage convergence button must be enabled");
    sabBtn.click();
    await waitFor(() => {
      const drawer = cHaven1.querySelector("#campaign-spine-drawer");
      return drawer && /Act IV:/i.test(drawer.textContent) && /Omega Clearance/i.test(drawer.textContent);
    }, 4000, "Act IV & Omega Clearance unlocked");
    await flushAsync();
    havenModule.unmount();

    const act4Char = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`);
    assert.equal(act4Char.solo_campaign.spine.act, 4, "Server must record Act 4");
    assert.equal(act4Char.solo_campaign.spine.omega_clearance, true, "omega_clearance must be true");

    // 3. Mount #world/sectors -> verify .sector-finale-badge on Starport Omega Deadzone
    const cWorld = makeFreshContainer();
    await worldModule.mount(
      cWorld,
      createHarnessContext({
        activeCharacter: act4Char,
        mode: "play",
        subroute: "sectors",
      })
    );
    await waitFor(
      () => cWorld.querySelector(".sector-finale-badge"),
      4000,
      ".sector-finale-badge on Starport Omega Deadzone"
    );
    await flushAsync();
    const omegaCard = cWorld
      .querySelectorAll("article.sector-atlas-card")
      .find((card) => /Starport Omega Deadzone/i.test(card.textContent));
    assert.ok(omegaCard, "Starport Omega Deadzone card must render");
    assert.ok(
      omegaCard.querySelector(".sector-finale-badge"),
      "Starport Omega Deadzone card must display .sector-finale-badge"
    );
    worldModule.unmount();

    // 4. Deploy to Starport Omega Deadzone & enter bespoke Finale Vault Delve
    const omegaStart = await apiJson("/api/expedition/start", {
      method: "POST",
      body: JSON.stringify({
        char_id: explorer.id,
        sector_name: "Starport Omega Deadzone",
        seed: 707,
      }),
    });
    const omegaExp = omegaStart.expedition;
    const omegaVault = omegaExp.hexes.find((h) => h.poi === "vault_objective");
    assert.ok(omegaVault, "Starport Omega Deadzone must contain a vault_objective hex");
    omegaVault.discovered = true;
    omegaVault.visited = true;
    omegaExp.current_q = omegaVault.q;
    omegaExp.current_r = omegaVault.r;
    omegaExp.steps_taken = 1;
    omegaExp.pending_event = {
      id: "evt-wf20-omega-arrival",
      event_type: "vault_objective",
      title: "Starport Omega Vault Seal Located",
      terrain: omegaVault.terrain || "ruins",
      hex_coord: `(${omegaVault.q}, ${omegaVault.r})`,
      resolved: false,
      choices: [
        {
          id: "enter_vault_delve",
          label: "⚡ Enter Tomb of the Ancients (4-Room Delve)",
          style: "primary",
        },
        { id: "dismiss", label: "Hold Back", style: "secondary" },
      ],
    };
    const placedOmega = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`, {
      method: "PUT",
      body: JSON.stringify({ expedition_state: omegaExp }),
    });

    const cExp = makeFreshContainer();
    await expeditionModule.mount(
      cExp,
      createHarnessContext({
        activeCharacter: placedOmega,
        mode: "play",
      })
    );
    await waitFor(
      () => findButton(cExp, /Enter Tomb of the Ancients/i),
      4000,
      "Enter Tomb of the Ancients button on Starport Omega"
    );
    findButton(cExp, /Enter Tomb of the Ancients/i).click();
    await waitFor(
      () => cExp.querySelector(".vault-finale-badge"),
      4000,
      ".vault-finale-badge render inside Starport Omega: The Apocalypse Core"
    );
    await flushAsync();
    assert.match(
      cExp.textContent,
      /Starport Omega: The Apocalypse Core/i,
      "Bespoke Finale Vault title must render"
    );
    assert.ok(
      cExp.querySelector(".vault-delve-panel.is-finale-vault"),
      "Finale Vault panel must carry .is-finale-vault class"
    );

    // Complete R1 (omega_bypass) and R2..R4 (Stage V tech_override auto-pass)
    const r1Btn = cExp.querySelector('button[data-choice-id="omega_bypass"]');
    assert.ok(r1Btn && !r1Btn.disabled, "Room 1 must offer enabled omega_bypass button");
    r1Btn.click();
    await waitFor(() => {
      const roomCard = cExp.querySelector(".vault-delve-room-card");
      const btn = cExp.querySelector('button[data-choice-id="tech_override"]');
      return (
        roomCard &&
        /Chamber 2 of 4/i.test(roomCard.textContent) &&
        roomCard.textContent.includes("2322 Orbital Telemetry Hall") &&
        btn &&
        !btn.disabled
      );
    }, 4000, "Advancing to Room 2 (2322 Orbital Telemetry Hall)");
    await flushAsync();

    cExp.querySelector('button[data-choice-id="tech_override"]').click();
    await waitFor(() => {
      const roomCard = cExp.querySelector(".vault-delve-room-card");
      const btn = cExp.querySelector('button[data-choice-id="tech_override"]');
      return (
        roomCard &&
        /Chamber 3 of 4/i.test(roomCard.textContent) &&
        roomCard.textContent.includes("Sentinel Gantry") &&
        btn &&
        !btn.disabled
      );
    }, 4000, "Advancing to Room 3 (Sentinel Gantry)");
    await flushAsync();

    cExp.querySelector('button[data-choice-id="tech_override"]').click();
    await waitFor(() => {
      const roomCard = cExp.querySelector(".vault-delve-room-card");
      const btn = cExp.querySelector('button[data-choice-id="tech_override"]');
      return (
        roomCard &&
        /Chamber 4\/4/i.test(roomCard.textContent) &&
        roomCard.textContent.includes("The Sealed Apocalypse Core") &&
        btn &&
        !btn.disabled
      );
    }, 4000, "Advancing to Room 4 (The Sealed Apocalypse Core)");
    await flushAsync();

    cExp.querySelector('button[data-choice-id="tech_override"]').click();
    await waitFor(
      () => cExp.querySelector("#expedition-finale-destiny-btn, #vault-finale-destiny-btn"),
      4000,
      "Finale Destiny button after clearing Apocalypse Core Room 4"
    );
    await flushAsync();
    expeditionModule.unmount();

    const postCoreChar = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`);
    assert.equal(postCoreChar.solo_campaign.spine.finale_vault_cleared, true);
    assert.ok(
      postCoreChar.inventory.some((it) => it.relic_chart === "C" && it.relic_examined === false),
      "Clearing Apocalypse Core Room 4 must award a guaranteed Chart C cloaked relic"
    );

    // 5. Mount #haven -> #campaign-finale-panel renders -> pick haven_broadcast -> "Architect of the Dawn"
    const cHaven2 = makeFreshContainer();
    await havenModule.mount(
      cHaven2,
      createHarnessContext({
        activeCharacter: postCoreChar,
        mode: "play",
        subroute: "cantina",
      })
    );
    await waitFor(
      () => cHaven2.querySelector("#campaign-finale-panel"),
      4000,
      "#campaign-finale-panel auto-open render at Haven"
    );
    await flushAsync();

    const broadcastBtn = cHaven2.querySelector('button[data-finale-choice="haven_broadcast"]');
    assert.ok(broadcastBtn, "haven_broadcast finale choice button must render");
    broadcastBtn.click();
    await waitFor(
      () => cHaven2.querySelector("#campaign-epilogue-card"),
      4000,
      "#campaign-epilogue-card render"
    );
    await flushAsync();
    assert.match(
      cHaven2.querySelector("#campaign-epilogue-card").textContent,
      /Architect of the Dawn/i,
      "#campaign-epilogue-card must display permanent Victor Title 'Architect of the Dawn'"
    );

    // 6. End Campaign -> mount #explorer/sheet -> verify Victor Title survives while campaign wipes cleanly
    await waitFor(() => cHaven2.querySelector("#end-campaign-btn"), 4000, "#end-campaign-btn");
    cHaven2.querySelector("#end-campaign-btn").click();
    await waitFor(
      () => document.getElementById("confirm-end-campaign-btn"),
      4000,
      "#confirm-end-campaign-btn"
    );
    document.getElementById("confirm-end-campaign-btn").click();
    await waitFor(
      () => cHaven2.querySelector("#start-campaign-btn"),
      4000,
      "Haven returning to inactive state after End Campaign"
    );
    await flushAsync();
    havenModule.unmount();

    const afterEnd = await apiJson(`/api/characters/${encodeURIComponent(explorer.id)}`);
    assert.equal(afterEnd.solo_campaign, null, "solo_campaign must be null after End Campaign");
    assert.deepEqual(afterEnd.faction_reputation, {}, "faction_reputation must be empty after End Campaign");
    assert.ok(
      afterEnd.explorer_titles.includes("Architect of the Dawn"),
      "Permanent Victor Title 'Architect of the Dawn' must survive End Campaign"
    );

    const cSheet = makeFreshContainer();
    await charactersModule.mount(
      cSheet,
      createHarnessContext({
        activeCharacter: afterEnd,
        mode: "play",
        subroute: "sheet",
      })
    );
    await waitFor(
      () => /Architect of the Dawn/i.test(cSheet.textContent),
      4000,
      "#explorer/sheet rendering surviving 'Architect of the Dawn' title"
    );
    await flushAsync();
    assert.match(
      cSheet.textContent,
      /Architect of the Dawn/i,
      "#explorer/sheet must show 'Architect of the Dawn' after End Campaign"
    );
    charactersModule.unmount();
  }
);

// ----------------------------------------------------------------------------
// WORKFLOW 21: Tactical Combat Arena Stage, Maneuvers, Battlefield Props
//              & Snapshot Persistence (gw_active_combat_play_v2)
// ----------------------------------------------------------------------------
await runWorkflow(
  "21. Tactical Combat Arena Stage, Maneuvers, Battlefield Props & Persistence",
  async () => {
    const explorer = await createSavedExplorer({
      name: "Kaelen Scout",
      max_hp: 40,
      current_hp: 40,
    });
    const combatMod = await import("/web/js/modules/combat.js?v=20");
    const combatModule = combatMod.combatModule;

    // Launch a real ruins skirmish with hazardous weather through pending launch handoff
    const pendingLaunch = {
      creatureSlug: "hoop",
      wild: false,
      fromExpedition: true,
      expeditionSector: "Rustbelt Deadlands",
      mode: "play",
      returnRoute: "#wasteland",
      returnLabel: "Return to Wasteland",
      expeditionContext: {
        expedition_id: "exp-wf21",
        encounter_id: "enc-wf21",
        sector_name: "Rustbelt Deadlands",
        terrain: "ruins",
        terrain_label: "Ruins",
        landmark: "Shattered Overpass",
        scene_image: "/assets/images/scenes/terrain-ruins.webp",
        weather: { id: "dust_squall", label: "Dust Squall", glyph: "🌪" },
        is_vault_delve: false,
        vault_room_role: null,
        watch_label: "Dusk",
        q: 1,
        r: -1,
      },
    };

    const cCombat1 = makeFreshContainer();
    await combatModule.mount(
      cCombat1,
      createHarnessContext({
        activeCharacter: explorer,
        mode: "play",
        pendingCombat: pendingLaunch,
      })
    );
    await waitFor(
      () => cCombat1.querySelector(".combat-arena-stage"),
      4000,
      ".combat-arena-stage render"
    );
    await flushAsync();

    // Verify stage backdrop, weather class, anchors, range track, and controls
    const stageEl = cCombat1.querySelector(".combat-arena-stage");
    assert.ok(stageEl, "Tactical arena stage must render");
    assert.ok(
      stageEl.classList.contains("is-weather-dust_squall"),
      "Arena stage must reflect hazardous weather class is-weather-dust_squall"
    );
    assert.ok(
      stageEl.querySelector('[data-arena-anchor="player"]'),
      "Player anchor card must render"
    );
    assert.ok(
      stageEl.querySelector('[data-arena-anchor="enemy"]'),
      "Enemy anchor card must render"
    );
    const rangeTrack = stageEl.querySelector(".arena-range-track");
    assert.ok(rangeTrack, ".arena-range-track must render");
    assert.ok(
      rangeTrack.querySelector(".arena-range-band.is-active"),
      "One range band must be active on the track"
    );

    // Trigger once-per-round maneuver: Take Cover
    const coverBtn = cCombat1.querySelector('[data-tactical-maneuver="take_cover"]');
    assert.ok(coverBtn && !coverBtn.disabled, "Take Cover maneuver button must be enabled initially");
    coverBtn.click();
    await waitFor(
      () => /Round Maneuver Used/i.test(cCombat1.textContent) && /Cover \+2 AC/i.test(cCombat1.textContent),
      4000,
      "Take Cover maneuver state and badge update"
    );
    await flushAsync();
    assert.equal(
      cCombat1.querySelector('[data-tactical-maneuver="take_cover"]').disabled,
      true,
      "Maneuver buttons must lock for the rest of the round after use"
    );

    // Trigger 1-use battlefield terrain prop
    const propBtn = cCombat1.querySelector("[data-tactical-prop]");
    assert.ok(propBtn && !propBtn.disabled, "At least one enabled battlefield prop must render");
    const triggeredPropId = propBtn.getAttribute("data-tactical-prop");
    propBtn.click();
    await waitFor(
      () => {
        const updated = cCombat1.querySelector(`[data-tactical-prop="${triggeredPropId}"]`);
        return updated && updated.disabled && /Used/i.test(updated.textContent);
      },
      4000,
      "Triggered battlefield prop marked Used and disabled"
    );
    await flushAsync();

    // Unmount and remount fresh module instance to verify gw_active_combat_play_v2 persistence
    combatModule.unmount();

    const rawSnapMap = localStorage.getItem("gw_active_combat_play_v2");
    assert.ok(rawSnapMap, "gw_active_combat_play_v2 must exist after tactical actions");
    const parsedMap = JSON.parse(rawSnapMap);
    const savedSnap = parsedMap[explorer.id];
    assert.ok(savedSnap && savedSnap.tactical, "Saved snapshot must persist tactical object");
    assert.equal(
      Number(savedSnap.tactical.cover_turns) >= 1,
      true,
      "Saved tactical snapshot must persist cover_turns"
    );
    assert.equal(
      savedSnap.tactical.maneuver_used_round,
      savedSnap.meleeRound,
      "Saved tactical snapshot must persist maneuver_used_round"
    );
    const savedProp = (savedSnap.tactical.terrain_props || []).find(
      (p) => p.id === triggeredPropId
    );
    assert.equal(Boolean(savedProp && savedProp.used), true, "Saved prop must remain used=true");

    const cCombat2 = makeFreshContainer();
    await combatModule.mount(
      cCombat2,
      createHarnessContext({
        activeCharacter: explorer,
        mode: "play",
      })
    );
    await waitFor(
      () => cCombat2.querySelector(".combat-arena-stage"),
      4000,
      "Remounted .combat-arena-stage"
    );
    await flushAsync();

    assert.match(
      cCombat2.textContent,
      /Round Maneuver Used/i,
      "Remounted combat arena must keep Round Maneuver Used lock"
    );
    assert.match(
      cCombat2.textContent,
      /Cover \+2 AC/i,
      "Remounted combat arena must keep Cover +2 AC status badge"
    );
    const remountedProp = cCombat2.querySelector(`[data-tactical-prop="${triggeredPropId}"]`);
    assert.ok(
      remountedProp && remountedProp.disabled && /Used/i.test(remountedProp.textContent),
      "Remounted combat arena must keep triggered battlefield prop disabled"
    );
    combatModule.unmount();

    // Clean up test snapshot so no later state leaks
    delete parsedMap[explorer.id];
    localStorage.setItem("gw_active_combat_play_v2", JSON.stringify(parsedMap));
  }
);

// ----------------------------------------------------------------------------
// WORKFLOW 22: Retro-CRT Diagnostic Bench (SVG Flowchart + Oscilloscope Probe)
//              & Vault Stage I-V Relay Hacking Terminal Modal
// ----------------------------------------------------------------------------
await runWorkflow(
  "22. Retro-CRT Diagnostic Bench SVG Flowchart, Oscilloscope Probe & Vault Relay Hack Terminal",
  async () => {
    // Part A: Artifact Inline Examiner SVG Flowchart + Oscilloscope Probe
    const probeExplorer = await createSavedExplorer({
      name: "Vera Probe",
      intelligence: 14,
      max_hp: 36,
      current_hp: 36,
      domars: 120,
      inventory: [
        {
          name: "Unidentified Ancient Relic (Chart B, Vault Salvage)",
          quantity: 1,
          notes: "Recovered from vault · Condition: Good (60% works).",
        },
      ],
    });

    let capturedProbeChallenge = null;
    let capturedStepReq = null;
    let capturedStepRes = null;

    activeFetchInterceptor = async (entry, proceed) => {
      const resp = await proceed();
      if (entry.url === "/api/artifacts/probe/start") {
        capturedProbeChallenge = await resp.clone().json();
      } else if (entry.url === "/api/artifacts/examine/step") {
        capturedStepReq = entry.body;
        capturedStepRes = await resp.clone().json();
      }
      return resp;
    };

    const cLab = makeFreshContainer();
    const labCtx = createHarnessContext({ activeCharacter: probeExplorer, mode: "play" });
    const labHandle = await renderInlineArtifactExaminer(cLab, labCtx, {
      character: probeExplorer,
      inventoryIndex: 0,
      allowManualSelect: false,
      allowSell: true,
      locationLabel: "Haven Bench",
    });
    await waitFor(
      () => cLab.querySelector(".crt-flowchart-svg"),
      4000,
      "Artifact inline .crt-flowchart-svg render"
    );
    await flushAsync();

    assert.ok(
      cLab.querySelector(".crt-flowchart-svg .crt-node.is-active"),
      "SVG flowchart must highlight the active node"
    );
    const openProbeBtn = cLab.querySelector("[data-open-crt-probe]");
    assert.ok(openProbeBtn && !openProbeBtn.disabled, "[data-open-crt-probe] must be enabled");

    openProbeBtn.click();
    await waitFor(
      () => cLab.querySelector(".crt-scope-svg") && capturedProbeChallenge,
      4000,
      "Oscilloscope probe widget and challenge"
    );
    await flushAsync();

    for (const dialKey of ["freq", "amp", "phase"]) {
      const targetVal = Number(capturedProbeChallenge.target[dialKey]);
      const readout = () =>
        Number(cLab.querySelector(`[data-crt-dial-value="${dialKey}"]`).textContent.trim());
      let safety = 0;
      while (readout() !== targetVal && safety < 12) {
        const dir = readout() < targetVal ? "1" : "-1";
        const btn = cLab.querySelector(`[data-crt-dial="${dialKey}"][data-crt-dir="${dir}"]`);
        assert.ok(btn && !btn.disabled, `Dial button ${dialKey} dir=${dir} must be clickable`);
        btn.click();
        safety += 1;
      }
      assert.equal(readout(), targetVal, `Dial ${dialKey} must match target ${targetVal}`);
    }

    const submitProbeBtn = cLab.querySelector("[data-crt-probe-submit]");
    assert.ok(submitProbeBtn && !submitProbeBtn.disabled, "[data-crt-probe-submit] must be enabled");
    submitProbeBtn.click();
    await waitFor(
      () => /CRT Probe Locked \(-1\)/i.test(cLab.textContent),
      4000,
      "CRT Probe Locked (-1) confirmation pill"
    );
    await flushAsync();

    assert.equal(
      cLab.querySelector("[data-open-crt-probe]").disabled,
      true,
      "[data-open-crt-probe] must disable once probe is locked for current node"
    );

    const rollStepBtn = findButton(cLab, /Roll 1d10 Step/i);
    assert.ok(rollStepBtn && !rollStepBtn.disabled, "Roll 1d10 Step button must be enabled");
    rollStepBtn.click();
    await waitFor(
      () => Boolean(capturedStepRes),
      4000,
      "POST /api/artifacts/examine/step response"
    );
    await flushAsync();

    assert.ok(
      capturedStepReq && typeof capturedStepReq.probe_token === "string" && capturedStepReq.probe_token.length > 10,
      "examine/step request must include signed probe_token"
    );
    assert.equal(
      capturedStepRes.crt_probe_modifier,
      -1,
      "Matched oscilloscope probe must apply crt_probe_modifier: -1"
    );
    assert.ok(
      cLab.querySelector(".char-mod-pill.is-crt-lock"),
      "Last step modifier strip must display CRT Probe lock pill"
    );
    labHandle.destroy();

    // Part B: Vault Stage I-V Relay Parity Lock Hacking Terminal Modal
    const hackExplorer = await createSavedExplorer({
      name: "Taro Jacker",
      intelligence: 11,
      stage_id: 1, // Below Stage III so tech_override is NOT Auto-Pass
      max_hp: 50,
      current_hp: 50,
      domars: 150,
    });

    const expStart = await apiJson("/api/expedition/start", {
      method: "POST",
      body: JSON.stringify({
        char_id: hackExplorer.id,
        sector_name: "Sector 7: The Shattered Spire",
        seed: 2,
      }),
    });
    const expInit = expStart.expedition;
    const vaultHex = expInit.hexes.find((h) => h.poi === "vault_objective");
    assert.ok(vaultHex, "Sector 7 expedition must contain a vault_objective hex");
    vaultHex.discovered = true;
    vaultHex.visited = true;
    expInit.current_q = vaultHex.q;
    expInit.current_r = vaultHex.r;
    expInit.pending_event = {
      id: "evt-wf22-vault-arrival",
      event_type: "vault_objective",
      title: "Ancient Vault Located",
      terrain: vaultHex.terrain || "ruins",
      hex_coord: `(${vaultHex.q}, ${vaultHex.r})`,
      resolved: false,
      choices: [
        {
          id: "enter_vault_delve",
          label: "⚡ Enter Tomb of the Ancients (4-Room Delve)",
          style: "primary",
        },
        { id: "dismiss", label: "Hold Back", style: "secondary" },
      ],
    };

    const placedHacker = await apiJson(`/api/characters/${encodeURIComponent(hackExplorer.id)}`, {
      method: "PUT",
      body: JSON.stringify({ expedition_state: expInit }),
    });

    let capturedHackChallenge = null;
    let capturedHackActionReq = null;
    let capturedHackActionStatus = 0;

    activeFetchInterceptor = async (entry, proceed) => {
      const resp = await proceed();
      if (entry.url === "/api/expedition/vault-delve/hack/start") {
        capturedHackChallenge = await resp.clone().json();
      } else if (entry.url === "/api/expedition/vault-delve/action") {
        capturedHackActionReq = entry.body;
        capturedHackActionStatus = resp.status;
      }
      return resp;
    };

    const cExp = makeFreshContainer();
    const expCtx = createHarnessContext({ activeCharacter: placedHacker, mode: "play" });
    await expeditionModule.mount(cExp, expCtx);
    await waitFor(
      () => findButton(cExp, /Enter Tomb of the Ancients/i),
      4000,
      "Enter Tomb of the Ancients button"
    );
    findButton(cExp, /Enter Tomb of the Ancients/i).click();
    await waitFor(
      () => cExp.querySelector("#vault-delve-stage .vault-delve-panel"),
      4000,
      "Vault delve panel render"
    );
    await flushAsync();

    const crtHackBtn = cExp.querySelector("[data-vault-crt-hack]");
    assert.ok(
      crtHackBtn && !crtHackBtn.disabled,
      "[data-vault-crt-hack] must render on a non-auto-pass tech_override room"
    );

    crtHackBtn.click();
    await waitFor(
      () => document.querySelector("#test-modal-dialog .crt-relay-svg") && capturedHackChallenge,
      4000,
      "Vault CRT relay terminal modal and challenge"
    );
    await flushAsync();

    const modal = document.getElementById("test-modal-dialog");
    const initNodes = capturedHackChallenge.initial_nodes.map(Boolean);
    const masks = capturedHackChallenge.switch_masks;
    const maxMoves = Number(capturedHackChallenge.max_moves || 4);

    // Find minimal switch sequence turning all 4 relay buses online
    const subsets = [];
    for (let bits = 0; bits < 16; bits += 1) {
      const seq = [];
      for (let i = 0; i < 4; i += 1) {
        if ((bits & (1 << i)) !== 0) seq.push(i);
      }
      subsets.push(seq);
    }
    subsets.sort((a, b) => a.length - b.length);
    const solution = subsets.find((seq) => {
      if (seq.length > maxMoves) return false;
      const test = [...initNodes];
      for (const swIdx of seq) {
        for (const bus of masks[swIdx]) test[bus] = !test[bus];
      }
      return test.every(Boolean);
    });
    assert.ok(solution, "Relay parity lock puzzle must have a solvable sequence within max_moves");

    for (const swIdx of solution) {
      const swBtn = modal.querySelector(`[data-crt-relay-switch="${swIdx}"]`);
      assert.ok(swBtn && !swBtn.disabled, `Relay switch ${swIdx} must be clickable`);
      swBtn.click();
    }
    await waitFor(
      () => /Aligned:\s*4\/4/i.test(modal.textContent),
      2000,
      "All 4 relay buses aligned"
    );

    const submitHackBtn = modal.querySelector("[data-crt-hack-submit]");
    assert.ok(submitHackBtn && !submitHackBtn.disabled, "[data-crt-hack-submit] must be enabled");
    submitHackBtn.click();
    await waitFor(
      () =>
        capturedHackActionStatus === 200 &&
        !document.getElementById("test-modal-dialog") &&
        /CRT Terminal Override/i.test(cExp.textContent),
      4000,
      "Vault tech_override action completion, modal close, and delve log render"
    );
    await flushAsync();
    activeFetchInterceptor = null;

    assert.equal(
      capturedHackActionReq.choice_id,
      "tech_override",
      "CRT hack submit must invoke tech_override action"
    );
    assert.ok(
      typeof capturedHackActionReq.crt_hack_token === "string" &&
        capturedHackActionReq.crt_hack_token.length > 10,
      "Vault action request must include signed crt_hack_token"
    );
    assert.match(
      cExp.textContent,
      /CRT Terminal Override/i,
      "Vault delve log must record CRT Terminal Override"
    );
    expeditionModule.unmount();
  }
);

// ----------------------------------------------------------------------------
// WORKFLOW 23: 2471 Amber Command Palette & Hotkeys Cheat-Sheet (Desktop-Only)
// ----------------------------------------------------------------------------
await runWorkflow(
  "23. 2471 Amber Command Palette & Hotkeys Cheat-Sheet",
  async () => {
    const fs = await import("node:fs");
    const indexHtml = fs.readFileSync(path.join(REPO_ROOT, "web", "index.html"), "utf8");
    assert.equal(
      indexHtml.includes('id="mobile-thumb-dock"'),
      false,
      "web/index.html must NOT include #mobile-thumb-dock (desktop-only 1024x600 standard)"
    );
    assert.ok(
      indexHtml.includes('id="command-palette-btn"'),
      "web/index.html must include #command-palette-btn"
    );

    const cpSource = fs.readFileSync(
      path.join(REPO_ROOT, "web", "js", "command_palette.js"),
      "utf8"
    );
    assert.equal(
      /\.innerHTML\s*[\+=]|\.outerHTML\s*[\+=]/i.test(cpSource),
      false,
      "command_palette.js must never assign innerHTML or outerHTML"
    );

    const saved = await createSavedExplorer({ name: "Paloma Finder", max_hp: 30, current_hp: 26 });
    makeFreshContainer();
    const rolledExpressions = [];
    const cpCtx = createHarnessContext({
      activeCharacter: saved,
      mode: "play",
    });
    const baseOpenDialog = cpCtx.openDialog;
    cpCtx.openDialog = (opts) => {
      document.getElementById("test-modal-dialog")?.remove();
      return baseOpenDialog(opts);
    };
    cpCtx.getRoster = () => [saved];
    cpCtx.runDiceRoll = async (expr) => {
      rolledExpressions.push(expr);
      return { total: 14, detail: `rolled ${expr}` };
    };
    cpCtx.openDiceTray = () => {};

    const handle = initCommandPaletteAndHotkeys(cpCtx);
    assert.equal(typeof handle.openCommandPalette, "function");
    assert.equal(typeof handle.openHotkeysCheatSheet, "function");
    assert.equal(typeof handle.destroy, "function");

    try {
      // 1. Open palette and wait for lazy dataset cache (/api/creatures, /api/artifacts, /api/world/codex)
      await handle.openCommandPalette();
      const input = document.getElementById("command-palette-input");
      assert.ok(input, "#command-palette-input must render inside dialog");

      // Search "Badder" -> Bestiary creature + Quick-View modal via Enter key
      input.value = "Badder";
      input.dispatchEvent(new Event("input"));
      const badderBtn = document
        .querySelectorAll(".command-palette-item")
        .find((b) => b.textContent.includes("Badder"));
      assert.ok(badderBtn, "Typing 'Badder' must return the Badder Bestiary entry");
      const root1 = document.getElementById("command-palette-root");
      const badderEnterEv = new Event("keydown");
      badderEnterEv.key = "Enter";
      root1.dispatchEvent(badderEnterEv);
      await flushAsync(2);
      const creatureDlg = document.getElementById("test-modal-dialog");
      assert.ok(creatureDlg, "Pressing Enter on Badder must keep Creature Quick-View dialog open");
      assert.equal(
        document.getElementById("command-palette-input"),
        null,
        "Creature Quick-View must replace the palette search input inside the open modal"
      );
      assert.match(creatureDlg.textContent, /Armor Class/i);
      assert.match(creatureDlg.textContent, /Hit Dice/i);
      cpCtx.closeDialog();

      // 2. Search "Laser Pistol" -> Artifact + Quick-View modal with icon & Chart A
      await handle.openCommandPalette();
      const input2 = document.getElementById("command-palette-input");
      input2.value = "Laser Pistol";
      input2.dispatchEvent(new Event("input"));
      const laserBtn = document
        .querySelectorAll(".command-palette-item")
        .find((b) => b.textContent.includes("Laser Pistol"));
      assert.ok(laserBtn, "Typing 'Laser Pistol' must return the Artifact entry");
      laserBtn.click();
      await flushAsync(2);
      const artDlg = document.getElementById("test-modal-dialog");
      assert.ok(artDlg, "Clicking Laser Pistol must open Artifact Quick-View dialog");
      assert.match(artDlg.textContent, /Chart A/i);
      assert.ok(
        artDlg.querySelector(".ui-item-icon-wrap"),
        "Artifact Quick-View must render buildItemIcon"
      );
      cpCtx.closeDialog();

      // 3. Search "Brotherhood" -> Cryptic Alliance with medallion + Alliance Dossier modal
      await handle.openCommandPalette();
      const input3 = document.getElementById("command-palette-input");
      input3.value = "Brotherhood";
      input3.dispatchEvent(new Event("input"));
      const broBtn = document
        .querySelectorAll(".command-palette-item")
        .find((b) => b.textContent.includes("Brotherhood of Thought"));
      assert.ok(broBtn, "Typing 'Brotherhood' must return Brotherhood of Thought alliance");
      assert.ok(
        broBtn.querySelector(".cp-alliance-medallion"),
        "Alliance entry must render buildAllianceMedallion"
      );
      broBtn.click();
      await flushAsync(2);
      const aliDlg = document.getElementById("test-modal-dialog");
      assert.ok(aliDlg, "Clicking alliance must open Alliance Dossier dialog");
      assert.match(aliDlg.textContent, /Goals/i);
      assert.match(aliDlg.textContent, /Secret Sign/i);
      cpCtx.closeDialog();

      // 4. Keyboard navigation ArrowDown -> Enter on quick action "Roll 1d20"
      await handle.openCommandPalette();
      const input4 = document.getElementById("command-palette-input");
      input4.value = "Roll 1d20";
      input4.dispatchEvent(new Event("input"));
      const items = document.querySelectorAll(".command-palette-item");
      assert.ok(items.length >= 1, "Roll 1d20 quick action must appear");
      const root4 = document.getElementById("command-palette-root");
      const enterEv = new Event("keydown");
      enterEv.key = "Enter";
      root4.dispatchEvent(enterEv);
      await flushAsync(2);
      assert.ok(
        rolledExpressions.includes("1d20"),
        "Pressing Enter on Roll 1d20 must execute the dice roll action"
      );

      // 5. Hotkeys Cheat-Sheet renders all 4 sections
      handle.openHotkeysCheatSheet();
      const sheet = document.getElementById("hotkeys-cheat-sheet");
      assert.ok(sheet, "#hotkeys-cheat-sheet must render");
      assert.match(sheet.textContent, /Global Terminal/i);
      assert.match(sheet.textContent, /Combat Arena/i);
      assert.match(sheet.textContent, /Referee Live/i);
      assert.match(sheet.textContent, /Wasteland Hex Map/i);
      cpCtx.closeDialog();

      // 6. Guard check: single-key '?' ignored inside <input>, while Ctrl+K opens palette
      const guardInput = document.createElement("input");
      document.body.appendChild(guardInput);
      const qEv = new Event("keydown");
      qEv.key = "?";
      qEv.target = guardInput;
      window.dispatchEvent(qEv);
      assert.equal(
        document.getElementById("hotkeys-cheat-sheet"),
        null,
        "'?' hotkey must be ignored when focus is inside an input"
      );

      const ctrlKEv = new Event("keydown");
      ctrlKEv.key = "k";
      ctrlKEv.ctrlKey = true;
      ctrlKEv.target = guardInput;
      window.dispatchEvent(ctrlKEv);
      await flushAsync(2);
      assert.ok(
        document.getElementById("command-palette-input"),
        "Ctrl+K must open the Command Palette even from an input"
      );
      cpCtx.closeDialog();
    } finally {
      handle.destroy();
    }
  }
);

// ----------------------------------------------------------------------------
// WORKFLOW 24: Wasteland Motor Pool Garage, 2-Hex Sprint & Outdoor Vehicle Shield
// ----------------------------------------------------------------------------
await runWorkflow(
  "24. Wasteland Motor Pool Garage, 2-Hex Sprint & Outdoor Vehicle Shield",
  async () => {
    const fs = await import("node:fs");
    const mpSource = fs.readFileSync(
      path.join(REPO_ROOT, "web", "js", "modules", "motor_pool_ui.js"),
      "utf8"
    );
    assert.equal(
      /\.innerHTML\s*[\+=]|\.outerHTML\s*[\+=]/i.test(mpSource),
      false,
      "motor_pool_ui.js must never assign innerHTML or outerHTML"
    );

    const saved = await createSavedExplorer({
      name: "Vance Roadrunner",
      max_hp: 40,
      current_hp: 40,
      domars: 200,
      startCampaign: true,
      campaignTitle: "Motor Pool Test Campaign",
      inventory: [
        {
          name: "Bubble Car",
          quantity: 1,
          catalog_id: "bubble-car",
          item_condition: "Good",
          relic_examined: true,
          notes: "Condition: Good",
        },
        {
          name: "Solar Energy Cell",
          quantity: 1,
          notes: "Reusable solar energy cell",
        },
      ],
    });

    // 1. Mount Haven on #haven/bays and commission Bubble Car from pack
    const cBays = makeFreshContainer();
    const ctxBays = createHarnessContext({
      activeCharacter: saved,
      mode: "play",
      subroute: "bays",
    });
    await havenModule.mount(cBays, ctxBays);
    await waitFor(
      () => Boolean(cBays.querySelector("#haven-motor-pool-panel")),
      4000,
      "#haven-motor-pool-panel render"
    );

    const mpPanel = cBays.querySelector("#haven-motor-pool-panel");
    const packCallout = mpPanel.querySelector(".motor-pack-callout");
    assert.ok(packCallout, "Pack vehicles callout must detect Bubble Car in inventory");
    assert.match(packCallout.textContent, /Bubble Car/i);

    const commissionBtn = packCallout.querySelector('[data-motor-action="commission"]');
    assert.ok(commissionBtn && !commissionBtn.disabled, "Commission button must be enabled");
    commissionBtn.click();

    await waitFor(
      () => Boolean(cBays.querySelector(".motor-active-card")),
      4000,
      "Active convoy rig card after commissioning Bubble Car"
    );
    await flushAsync(2);

    const activeCard = cBays.querySelector(".motor-active-card");
    assert.match(activeCard.textContent, /Bubble Car/i);
    assert.match(activeCard.textContent, /25\/25 Shield/i);
    assert.match(activeCard.textContent, /12 \/ 12/);

    const afterCommission = await apiJson(`/api/characters/${encodeURIComponent(saved.id)}`);
    assert.equal(
      (afterCommission.inventory || []).some((it) => /bubble car/i.test(String(it?.name || ""))),
      false,
      "Commissioned Bubble Car must be removed from pack inventory"
    );
    assert.equal(
      afterCommission.haven_state?.motor_pool?.vehicles?.length,
      1,
      "Motor Pool must hold the commissioned Bubble Car"
    );
    havenModule.unmount();

    // 2. Mount Haven on #haven/gate and confirm Deploy Gate Vehicle Strip shows Bubble Car
    const cGate = makeFreshContainer();
    const ctxGate = createHarnessContext({
      activeCharacter: afterCommission,
      mode: "play",
      subroute: "gate",
    });
    await havenModule.mount(cGate, ctxGate);
    await waitFor(
      () => Boolean(cGate.querySelector("#deploy-gate-vehicle-strip")),
      4000,
      "#deploy-gate-vehicle-strip render"
    );
    const gateStrip = cGate.querySelector("#deploy-gate-vehicle-strip");
    assert.match(gateStrip.textContent, /Bubble Car/i);
    assert.match(gateStrip.textContent, /Fuel 12\/12/i);
    havenModule.unmount();

    // 3. Launch expedition with non-clear weather (dust_squall) so solar recharge does not mask fuel burn
    const startExpRes = await apiJson("/api/expedition/start", {
      method: "POST",
      body: JSON.stringify({ char_id: saved.id, sector_name: "Sector 7" }),
    });
    const expState = startExpRes.expedition;
    const watchBefore = Number(expState.watch || 2);
    const fuelBefore = Number(expState.active_vehicle?.fuel ?? 12);
    assert.equal(expState.active_vehicle?.name, "Bubble Car");
    assert.equal(fuelBefore, 12);

    const updatedExp = {
      ...expState,
      weather: { id: "dust_squall", label: "Dust Squall", glyph: "🌪", modifiers: {} },
    };
    const expReadyChar = await apiJson(`/api/characters/${encodeURIComponent(saved.id)}`, {
      method: "PUT",
      body: JSON.stringify({ expedition_state: updatedExp }),
    });

    const cExp = makeFreshContainer();
    const ctxExp = createHarnessContext({
      activeCharacter: expReadyChar,
      mode: "play",
    });
    await expeditionModule.mount(cExp, ctxExp);
    await waitFor(
      () => Boolean(cExp.querySelector("#expedition-convoy-bar")),
      4000,
      "#expedition-convoy-bar render"
    );
    const convoyBar = cExp.querySelector("#expedition-convoy-bar");
    assert.match(convoyBar.textContent, /Bubble Car/i);

    const sprintTiles = cExp.querySelectorAll(".hex-tile.is-sprint-reachable");
    assert.ok(sprintTiles.length > 0, "SVG map must render .hex-tile.is-sprint-reachable hexes");

    const sprintTile = sprintTiles[0];
    const targetQ = Number(sprintTile.dataset.q);
    const targetR = Number(sprintTile.dataset.r);
    const axialDist = (Math.abs(targetQ) + Math.abs(targetQ + targetR) + Math.abs(targetR)) / 2;
    assert.equal(axialDist, 2, "Sprint target hex must be at axial distance 2");

    sprintTile.click();
    await waitFor(
      () => /11\s*\/\s*12/.test(cExp.querySelector("#expedition-convoy-bar")?.textContent || ""),
      5000,
      "2-hex sprint fuel decrement on convoy bar"
    );
    await flushAsync(2);

    const afterSprintChar = await apiJson(`/api/characters/${encodeURIComponent(saved.id)}`);
    assert.equal(Number(afterSprintChar.expedition_state?.current_q), targetQ);
    assert.equal(Number(afterSprintChar.expedition_state?.current_r), targetR);
    assert.equal(
      Number(afterSprintChar.expedition_state?.watch),
      (watchBefore % 6) + 1,
      "2-hex sprint must consume exactly 1 watch"
    );
    assert.equal(
      Number(afterSprintChar.expedition_state?.active_vehicle?.fuel),
      fuelBefore - 1,
      "2-hex sprint must decrement vehicle fuel by 1"
    );
    expeditionModule.unmount();

    // 4. Launch outdoor combat and verify vehicle_context, shield chip, and monster-turn payload
    let capturedStartRes = null;
    let capturedMonsterTurnReq = null;
    let capturedMonsterTurnRes = null;
    activeFetchInterceptor = async (entry, proceed) => {
      if (entry.url === "/api/combat/monster-turn" && entry.body) {
        capturedMonsterTurnReq =
          typeof entry.body === "string" ? JSON.parse(entry.body) : entry.body;
      }
      const resp = await proceed();
      if (entry.url === "/api/combat/start") {
        capturedStartRes = await resp.clone().json();
      } else if (entry.url === "/api/combat/monster-turn") {
        capturedMonsterTurnRes = await resp.clone().json();
      }
      return resp;
    };

    const cCombat = makeFreshContainer();
    const encKey = buildCombatEncounterKey({
      charId: saved.id,
      expeditionId: afterSprintChar.expedition_state?.expedition_id || "",
      encounterId: "enc-veh-shield-24",
      sectorName: "Sector 7",
      q: targetQ,
      r: targetR,
      creatureSlug: "badder",
      encounterType: "encounter",
    });
    const ctxCombat = createHarnessContext({
      activeCharacter: afterSprintChar,
      mode: "play",
      pendingCombat: {
        creatureSlug: "badder",
        fromExpedition: true,
        expeditionSector: "Sector 7",
        encounterKey: encKey,
        returnRoute: "#wasteland",
        returnLabel: "Return to Wasteland",
        mode: "play",
        expeditionContext: {
          expedition_id: afterSprintChar.expedition_state?.expedition_id || null,
          encounter_id: "enc-veh-shield-24",
          sector_name: "Sector 7",
          terrain: "clear",
          is_vault_delve: false,
          q: targetQ,
          r: targetR,
        },
      },
    });
    await combatModule.mount(cCombat, ctxCombat);
    await waitFor(
      () => Boolean(cCombat.querySelector(".arena-vehicle-shield-chip")),
      4000,
      ".arena-vehicle-shield-chip render in Tactical Combat Arena"
    );

    assert.equal(
      Number(capturedStartRes?.vehicle_context?.shield_hp),
      25,
      "/api/combat/start must return vehicle_context with 25 shield HP"
    );
    const savedSnapMap = JSON.parse(localStorage.getItem("gw_active_combat_play_v2") || "{}");
    const savedSnap = savedSnapMap[saved.id];
    const expectedShieldAfterMount =
      capturedMonsterTurnRes !== null
        ? Number(capturedMonsterTurnRes.remaining_vehicle_shield_hp ?? 0)
        : 25;
    assert.equal(
      Number(savedSnap?.vehicleShieldHp),
      expectedShieldAfterMount,
      "Combat snapshot must persist live vehicleShieldHp"
    );
    assert.equal(
      savedSnap?.vehicleContext?.name,
      "Bubble Car",
      "Combat snapshot must persist vehicleContext"
    );

    const shieldChip = cCombat.querySelector(".arena-vehicle-shield-chip");
    assert.match(shieldChip.textContent, /Bubble Car/i);
    if (expectedShieldAfterMount > 0) {
      assert.match(shieldChip.textContent, new RegExp(`${expectedShieldAfterMount}/25 HP`, "i"));
    } else {
      assert.match(shieldChip.textContent, /Shield Depleted/i);
    }

    if (!capturedMonsterTurnReq) {
      const restBtn =
        cCombat.querySelector("#combat-rest-turn-btn") ||
        cCombat.querySelector("#combat-rest-primary-btn") ||
        findButton(cCombat, /Rest \/ Hold|Catch Breath/i);
      assert.ok(restBtn && !restBtn.disabled, "Rest / Hold button must exist to trigger monster turn");
      restBtn.click();
      await waitFor(
        () => capturedMonsterTurnReq !== null,
        5000,
        "POST /api/combat/monster-turn request"
      );
      await flushAsync(2);
    }

    activeFetchInterceptor = null;
    assert.equal(
      Number(capturedMonsterTurnReq?.vehicle_shield_hp),
      25,
      "/api/combat/monster-turn must receive vehicle_shield_hp"
    );
    assert.equal(
      capturedMonsterTurnReq?.vehicle_name,
      "Bubble Car",
      "/api/combat/monster-turn must receive vehicle_name"
    );
    combatModule.unmount();
  }
);

// ============================================================================
// WORKFLOW 25: Vintage 1978 Campaign Cartridges, NG+ Locking & Custom Seed Launch
// ============================================================================
await runWorkflow(
  "25. Vintage 1978 Campaign Cartridges, Victor-Title NG+ Locking & Custom Seed Launch",
  async () => {
    const novice = await createSavedExplorer({
      name: "Novice Cartridge Scout",
      domars: 250,
      max_hp: 40,
      current_hp: 28,
      startCampaign: false,
    });
    assert.equal(novice.solo_campaign, null, "Novice must start campaign-free");

    // 1. Mount Haven for 0-Victor-Title explorer
    const cHaven1 = makeFreshContainer();
    const ctxHaven1 = createHarnessContext({
      activeCharacter: novice,
      mode: "play",
      subroute: "cantina",
    });
    await havenModule.mount(cHaven1, ctxHaven1);
    await waitFor(
      () => cHaven1.querySelector("#campaign-cartridge-rack"),
      4000,
      "#campaign-cartridge-rack render on inactive Haven"
    );
    await flushAsync(2);

    // 2. Verify all 4 boxed cartridges render
    const presetIds = [
      "apocalypse-signal-2471",
      "mech-lands-rebellion",
      "green-tide-bramble",
      "endless-frontier",
    ];
    for (const pid of presetIds) {
      assert.ok(
        cHaven1.querySelector(`[data-preset-id="${pid}"]`),
        `Cartridge card must render for ${pid}`
      );
    }
    assert.equal(
      cHaven1.querySelector("#end-campaign-btn"),
      null,
      "Inactive Haven must NOT render #end-campaign-btn"
    );
    assert.equal(
      findButton(cHaven1, /Reset Campaign/i),
      null,
      "Inactive Haven must NEVER render Reset Campaign"
    );

    // 3. Verify standard NG+ unlocked while veteran and deathlands are disabled/locked
    const stdBtn1 = cHaven1.querySelector('[data-ng-plus-tier="standard"]');
    const vetBtn1 = cHaven1.querySelector('[data-ng-plus-tier="veteran"]');
    const dlBtn1 = cHaven1.querySelector('[data-ng-plus-tier="deathlands"]');
    assert.ok(stdBtn1 && !stdBtn1.disabled, "standard NG+ tier must be unlocked");
    assert.ok(vetBtn1 && vetBtn1.disabled, "veteran NG+ tier must be locked for 0 Victor Titles");
    assert.ok(dlBtn1 && dlBtn1.disabled, "deathlands NG+ tier must be locked for 0 Victor Titles");
    assert.match(vetBtn1.textContent, /Locked.*1 Victor Title/i);
    assert.match(dlBtn1.textContent, /Locked.*2 Victor Titles/i);

    // 4. Select green-tide-bramble -> Mutant Bloom auto-checks & locks, enter seed, toggle Harsh Wastes, launch
    const greenCard = cHaven1.querySelector('[data-preset-id="green-tide-bramble"]');
    greenCard.click();
    await flushAsync(1);
    const bloomChk = cHaven1.querySelector("#campaign-mod-mutant-bloom");
    assert.ok(bloomChk && bloomChk.checked === true, "Mutant Bloom must auto-check for green-tide-bramble");
    assert.ok(bloomChk.disabled === true, "Mutant Bloom must lock ON for green-tide-bramble");

    const seedInput = cHaven1.querySelector("#campaign-seed-code-input");
    assert.ok(seedInput, "Custom seed code input must render");
    seedInput.value = "GW-2471-BLOOM";
    seedInput.dispatchEvent(new Event("input"));

    const harshChk = cHaven1.querySelector("#campaign-mod-harsh-wastes");
    assert.ok(harshChk, "Harsh Wastes checkbox must render");
    harshChk.checked = true;
    harshChk.dispatchEvent(new Event("change"));

    const startBtn1 = cHaven1.querySelector("#start-campaign-btn");
    assert.ok(startBtn1 && /Start Campaign/i.test(startBtn1.textContent), "Start Campaign CTA must render");
    startBtn1.click();

    await waitFor(
      () => cHaven1.querySelector("#end-campaign-btn"),
      4000,
      "Active #end-campaign-btn after launching Green Tide"
    );
    await flushAsync(2);

    // 5. Verify active strip pills, Green Tide clocks, and Med-Bay 10D Harsh Wastes rest fee
    assert.equal(cHaven1.querySelector("#start-campaign-btn"), null, "Active Haven must NOT render #start-campaign-btn");
    assert.match(cHaven1.textContent, /GW-03/, "Active strip must show GW-03 cartridge code");
    assert.match(cHaven1.textContent, /Seed:\s*GW-2471-BLOOM/i, "Active strip must show custom seed pill");
    assert.match(cHaven1.textContent, /Harsh Wastes/i, "Active strip must show Harsh Wastes pill");
    assert.match(cHaven1.textContent, /Mutant Bloom/i, "Active strip must show Mutant Bloom pill");

    const greenStatus = await apiJson(`/api/campaign/${encodeURIComponent(novice.id)}`);
    assert.equal(greenStatus.campaign?.preset_id, "green-tide-bramble");
    assert.equal(greenStatus.campaign?.seed_code, "GW-2471-BLOOM");
    assert.equal(greenStatus.campaign?.rules_modifiers?.harsh_wastes, true);
    assert.equal(greenStatus.campaign?.rules_modifiers?.mutant_bloom, true);
    assert.equal(greenStatus.faction_clocks.length, 6, "Green Tide must spawn 6 faction clocks");
    assert.ok(
      greenStatus.faction_clocks.some((clk) => clk.label === "Zoopremisist Wild Bloom"),
      "Green Tide must include Zoopremisist Wild Bloom clock"
    );

    const baysBtn = findButton(cHaven1, /Med-Bay/i);
    assert.ok(baysBtn, "Med-Bay tab button must exist after campaign start");
    baysBtn.click();
    await waitFor(
      () => /10D.*Harsh Wastes/i.test(cHaven1.textContent),
      4000,
      "Med-Bay rest button displaying 10D Harsh Wastes fee"
    );
    havenModule.unmount();

    // 6. Second explorer with 1 Victor Title unlocks veteran (but keeps deathlands locked) -> launch Mech-Lands + Veteran
    const vetBase = await createSavedExplorer({
      name: "Veteran Timeline Scout",
      domars: 300,
      max_hp: 45,
      current_hp: 45,
      startCampaign: false,
    });
    const vetHero = await apiJson(`/api/characters/${encodeURIComponent(vetBase.id)}`, {
      method: "PUT",
      body: JSON.stringify({
        explorer_titles: ["Warden of the 2322 Seal"],
      }),
    });

    const cHaven2 = makeFreshContainer();
    const ctxHaven2 = createHarnessContext({
      activeCharacter: vetHero,
      mode: "play",
      subroute: "cantina",
    });
    await havenModule.mount(cHaven2, ctxHaven2);
    await waitFor(
      () => cHaven2.querySelector("#victor-titles-counter"),
      4000,
      "Victor titles counter for Veteran explorer"
    );
    await flushAsync(2);

    assert.match(
      cHaven2.querySelector("#victor-titles-counter").textContent,
      /Victor Titles Earned:\s*1/i
    );
    const vetBtn2 = cHaven2.querySelector('[data-ng-plus-tier="veteran"]');
    const dlBtn2 = cHaven2.querySelector('[data-ng-plus-tier="deathlands"]');
    assert.ok(vetBtn2 && !vetBtn2.disabled, "veteran NG+ tier must unlock with 1 Victor Title");
    assert.ok(dlBtn2 && dlBtn2.disabled, "deathlands NG+ tier must stay locked with 1 Victor Title");

    cHaven2.querySelector('[data-preset-id="mech-lands-rebellion"]').click();
    await flushAsync(1);
    cHaven2.querySelector('[data-ng-plus-tier="veteran"]').click();
    await flushAsync(1);
    cHaven2.querySelector("#start-campaign-btn").click();

    await waitFor(
      () => cHaven2.querySelector("#end-campaign-btn"),
      4000,
      "Active #end-campaign-btn after launching Mech-Lands Veteran"
    );
    await flushAsync(2);

    assert.match(cHaven2.textContent, /GW-02/, "Active strip must show GW-02 cartridge code");
    assert.match(cHaven2.textContent, /NG\+1 Veteran/i, "Active strip must show NG+1 Veteran badge");

    const mechStatus = await apiJson(`/api/campaign/${encodeURIComponent(vetHero.id)}`);
    assert.equal(mechStatus.campaign?.preset_id, "mech-lands-rebellion");
    assert.equal(mechStatus.campaign?.ng_plus_tier, "veteran");
    assert.equal(mechStatus.faction_clocks.length, 6, "Mech-Lands must spawn 6 faction clocks");
    assert.ok(
      mechStatus.faction_clocks.some((clk) => clk.label === "Created Chassis Uprising"),
      "Mech-Lands must include Created Chassis Uprising clock"
    );
    havenModule.unmount();
  }
);

// ============================================================================
// WORKFLOW 26: The Red Siren Playable Haven Sieges & Wasteland Nemeses
// ============================================================================
await runWorkflow(
  "26. The Red Siren Playable Haven Sieges & Wasteland Nemeses",
  async () => {
    const hero = await createSavedExplorer({
      name: "Bastion Warden",
      intelligence: 15,
      dexterity: 15,
      charisma: 14,
      max_hp: 64,
      current_hp: 64,
      domars: 2500,
      startCampaign: true,
      campaignTitle: "Red Siren Siege Campaign",
    });

    // 1. Upgrade Watchtower, Robot Bay, and Archive Hearth each to Rank 2
    for (const facilityId of ["watchtower", "robot_bay", "archive_hearth"]) {
      await apiJson(`/api/campaign/${encodeURIComponent(hero.id)}/haven-upgrade`, {
        method: "POST",
        body: JSON.stringify({ facility_id: facilityId }),
      });
      await apiJson(`/api/campaign/${encodeURIComponent(hero.id)}/haven-upgrade`, {
        method: "POST",
        body: JSON.stringify({ facility_id: facilityId }),
      });
    }

    // Push hostile Faction Clock (iron-society-blockade) to 6/6 to arm the Red Siren
    const upgraded = await apiJson(`/api/characters/${encodeURIComponent(hero.id)}`);
    assert.equal(upgraded.solo_campaign.haven_upgrades.watchtower, 2);
    assert.equal(upgraded.solo_campaign.haven_upgrades.robot_bay, 2);
    assert.equal(upgraded.solo_campaign.haven_upgrades.archive_hearth, 2);

    const nextCampaign = structuredClone(upgraded.solo_campaign);
    nextCampaign.factions.clocks["iron-society-blockade"] = {
      ...(nextCampaign.factions.clocks["iron-society-blockade"] || {}),
      segments: 6,
      max_segments: 6,
      status: "completed",
    };
    const redSirenChar = await apiJson(`/api/characters/${encodeURIComponent(hero.id)}`, {
      method: "PUT",
      body: JSON.stringify({ solo_campaign: nextCampaign }),
    });

    // 2. Mount Haven -> verify #haven-red-siren-banner with pulsing Red Siren & Start Siege CTA
    const cHaven = makeFreshContainer();
    const ctxHaven = createHarnessContext({
      activeCharacter: redSirenChar,
      mode: "play",
      subroute: "cantina",
    });
    await havenModule.mount(cHaven, ctxHaven);
    await waitFor(
      () => cHaven.querySelector("#haven-red-siren-banner"),
      4000,
      "#haven-red-siren-banner render when hostile clock hits 6/6"
    );
    await flushAsync(2);

    const sirenBanner = cHaven.querySelector("#haven-red-siren-banner");
    assert.ok(
      sirenBanner.querySelector(".red-siren-beacon"),
      "Red Siren banner must render pulsing .red-siren-beacon badge"
    );
    const startSiegeBtn = sirenBanner.querySelector(
      'button[data-start-siege-clock="iron-society-blockade"]'
    );
    assert.ok(startSiegeBtn, "Start Siege button must render for iron-society-blockade");
    assert.match(startSiegeBtn.textContent, /Sound Battle Stations.*Defend Haven/i);

    // 3. Start Siege -> P1 Watchtower Auto-Pass -> P2 Robot Turret -> P3 Archive Jam -> P4 Vanguard choices
    startSiegeBtn.click();
    await waitFor(
      () => cHaven.querySelector('#haven-siege-console button[data-siege-choice="watchtower_volley"]'),
      4000,
      "Phase 1 watchtower_volley choice in #haven-siege-console"
    );
    const p1Btn = cHaven.querySelector(
      '#haven-siege-console button[data-siege-choice="watchtower_volley"]'
    );
    assert.match(p1Btn.textContent, /Auto-Pass/i, "Watchtower R2 must display Auto-Pass");
    p1Btn.click();

    await waitFor(
      () => cHaven.querySelector('#haven-siege-console button[data-siege-choice="robot_turret"]'),
      4000,
      "Phase 2 robot_turret choice"
    );
    const p2Btn = cHaven.querySelector(
      '#haven-siege-console button[data-siege-choice="robot_turret"]'
    );
    assert.match(p2Btn.textContent, /Auto-Pass/i, "Robot Bay R2 must display Auto-Pass");
    p2Btn.click();

    await waitFor(
      () => cHaven.querySelector('#haven-siege-console button[data-siege-choice="archive_jam"]'),
      4000,
      "Phase 3 archive_jam choice"
    );
    const p3Btn = cHaven.querySelector(
      '#haven-siege-console button[data-siege-choice="archive_jam"]'
    );
    assert.match(p3Btn.textContent, /Auto-Pass/i, "Archive Hearth R2 must display Auto-Pass");
    p3Btn.click();

    await waitFor(
      () => cHaven.querySelector('#haven-siege-console button[data-siege-choice="duel_vanguard"]'),
      4000,
      "Phase 4 duel_vanguard choice"
    );
    assert.ok(
      cHaven.querySelector('#haven-siege-console button[data-siege-choice="combined_barrage"]'),
      "Phase 4 must offer combined_barrage when Haven defenses/gate integrity hold"
    );

    // 4. Click duel_vanguard -> verify Combat Arena handoff carries customCreature & is_haven_siege === true
    cHaven.querySelector('#haven-siege-console button[data-siege-choice="duel_vanguard"]').click();
    await waitFor(
      () => ctxHaven._navigations.includes("#combat"),
      4000,
      "Navigation to #combat after selecting duel_vanguard"
    );
    const handoff = ctxHaven.consumePendingCombat();
    assert.ok(handoff, "duel_vanguard must enqueue pending Combat Arena handoff");
    assert.ok(handoff.customCreature, "Siege Vanguard handoff must include customCreature");
    assert.equal(
      handoff.expeditionContext?.is_haven_siege,
      true,
      "Siege Vanguard handoff expeditionContext.is_haven_siege must be true"
    );
    assert.equal(handoff.returnRoute, "#haven", "Siege Vanguard returnRoute must be #haven");
    havenModule.unmount();

    // 5. Mount combatModule with handoff -> verify combat starts against Siege Vanguard & snapshot persists flag
    const awaitingChar = await apiJson(`/api/characters/${encodeURIComponent(hero.id)}`);
    assert.equal(
      awaitingChar.solo_campaign.active_siege?.status,
      "awaiting_vanguard_combat",
      "Backend siege state must be awaiting_vanguard_combat"
    );

    const cCombat = makeFreshContainer();
    const ctxCombat = createHarnessContext({
      activeCharacter: awaitingChar,
      mode: "play",
      pendingCombat: handoff,
    });
    await combatModule.mount(cCombat, ctxCombat);
    await waitFor(
      () => {
        const raw = localStorage.getItem("gw_active_combat_play_v2");
        const parsed = raw ? JSON.parse(raw) : {};
        return parsed[hero.id]?.isHavenSiege === true;
      },
      4000,
      "Combat snapshot persisting isHavenSiege === true"
    );
    assert.ok(
      cCombat.textContent.includes(handoff.customCreature.name),
      "Combat Arena must render the Siege Vanguard creature name"
    );
    combatModule.unmount();

    // Resolve Vanguard victory via siege combat-return endpoint and verify Haven aftermath
    const winRes = await apiJson(`/api/siege/${encodeURIComponent(hero.id)}/combat-return`, {
      method: "POST",
      body: JSON.stringify({ outcome: "victory", seed: 7 }),
    });
    localStorage.removeItem("gw_active_combat_play_v2");
    assert.equal(winRes.outcome, "victory");

    const afterWinChar = winRes.character;
    assert.equal(
      afterWinChar.solo_campaign.factions.clocks["iron-society-blockade"].segments,
      2,
      "Siege victory must reset iron-society-blockade to 2/6"
    );
    assert.equal(
      afterWinChar.campaign_stats.sieges_won,
      1,
      "Siege victory must increment campaign_stats.sieges_won to 1"
    );
    assert.ok(
      afterWinChar.explorer_titles.includes("Defender of Broken Spindle"),
      "Siege victory must award Defender of Broken Spindle title"
    );

    const cHavenAfter = makeFreshContainer();
    await havenModule.mount(
      cHavenAfter,
      createHarnessContext({
        activeCharacter: afterWinChar,
        mode: "play",
        subroute: "cantina",
      })
    );
    await waitFor(
      () => cHavenAfter.querySelector("#haven-nemeses-drawer"),
      4000,
      "Haven Cantina #haven-nemeses-drawer after siege victory"
    );
    assert.equal(
      cHavenAfter.querySelector("#haven-red-siren-banner"),
      null,
      "Red Siren banner must clear after siege victory resets clock to 2/6"
    );
    assert.equal(
      cHavenAfter.querySelector("#haven-siege-console"),
      null,
      "Active siege console must clear after siege victory"
    );
    havenModule.unmount();

    // 6. Mount World Atlas #world/nemeses -> verify all 3 Rival Scavenger Crews render cleanly
    const cWorldNem = makeFreshContainer();
    await worldModule.mount(
      cWorldNem,
      createHarnessContext({
        activeCharacter: afterWinChar,
        mode: "play",
        subroute: "nemeses",
      })
    );
    await waitFor(
      () => cWorldNem.querySelector("#wasteland-nemeses-board"),
      4000,
      "World Atlas #wasteland-nemeses-board on #world/nemeses"
    );
    await flushAsync(2);

    const board = cWorldNem.querySelector("#wasteland-nemeses-board");
    const cards = board.querySelectorAll(".nemesis-card");
    assert.equal(cards.length, 3, "Nemeses board must render all 3 recurring rival crews");
    for (const leader of ["Vexra Iron-Tongue", "Brother Kaelen", "Unit Null-9"]) {
      assert.ok(
        board.textContent.includes(leader),
        `Nemeses board must include ${leader}`
      );
    }
    assert.equal(
      board.querySelectorAll(".nemesis-portrait").length,
      3,
      "Each nemesis card must render its verified portrait"
    );
    assert.equal(
      board.querySelectorAll(".nemesis-alliance-emblem").length,
      3,
      "Each nemesis card must render its alliance medallion"
    );
    assert.match(board.textContent, /Patrols:/i, "Nemeses cards must display tracked sectors");
    assert.match(board.textContent, /Domars/i, "Nemeses cards must display bounty Domars");
    worldModule.unmount();

    // Verify #world/sectors displays .sector-nemesis-badge pills
    const cWorldSectors = makeFreshContainer();
    await worldModule.mount(
      cWorldSectors,
      createHarnessContext({
        activeCharacter: afterWinChar,
        mode: "play",
        subroute: "sectors",
      })
    );
    await waitFor(
      () => cWorldSectors.querySelectorAll(".sector-nemesis-badge").length >= 1,
      4000,
      "World Atlas #world/sectors rendering .sector-nemesis-badge"
    );
    assert.equal(
      cWorldSectors.querySelectorAll(".sector-nemesis-badge").length,
      3,
      "All 3 active nemeses must display .sector-nemesis-badge on their patrolled sectors"
    );
    worldModule.unmount();
  }
);

// ============================================================================
// WORKFLOW 27: Broken Spindle Shared Haven Locker & Fallen Explorer Rescue Runs
// ============================================================================
await runWorkflow(
  "27. Broken Spindle Shared Haven Locker & Fallen Explorer Rescue Runs",
  async () => {
    // 1. Create two independent campaign explorers at Broken Spindle
    const kael = await createSavedExplorer({
      name: "Kael Sender",
      max_hp: 40,
      current_hp: 40,
      domars: 200,
      inventory: [
        {
          name: "Hover Car",
          quantity: 1,
          notes: "Pre-Collapse hover car · Condition: Good",
          item_condition: "Good",
        },
      ],
      startCampaign: true,
      campaignTitle: "Kael Solo Campaign",
    });

    const rusk = await createSavedExplorer({
      name: "Rusk Rescuer",
      max_hp: 42,
      current_hp: 42,
      domars: 50,
      inventory: [
        {
          name: "Medi-Kit",
          quantity: 1,
          notes: "Heals 3d6 HP.",
        },
      ],
      startCampaign: true,
      campaignTitle: "Rusk Solo Campaign",
    });

    // 2. Explorer A deposits Hover Car and 50 Domars into Shared Colony Locker
    const cMarketA = makeFreshContainer();
    const ctxMarketA = createHarnessContext({
      activeCharacter: kael,
      mode: "play",
      subroute: "market",
    });
    await havenModule.mount(cMarketA, ctxMarketA);
    await waitFor(
      () => cMarketA.querySelector("#shared-haven-locker-panel"),
      4000,
      "#shared-haven-locker-panel on #haven/market for Kael Sender"
    );
    await flushAsync(2);

    const depositItemBtn = cMarketA.querySelector(
      '#shared-haven-locker-panel button[data-locker-deposit]'
    );
    assert.ok(depositItemBtn, "Deposit button must render for Kael's Hover Car");
    depositItemBtn.click();
    await waitFor(
      () =>
        cMarketA
          .querySelector("#shared-haven-locker-panel .shared-locker-grid")
          ?.textContent.includes("Hover Car"),
      4000,
      "Hover Car appearing in Shared Colony Locker grid after deposit"
    );

    const domarsInputA = cMarketA.querySelector("#shared-locker-domars-input");
    assert.ok(domarsInputA, "#shared-locker-domars-input must render");
    domarsInputA.value = "50";
    cMarketA.querySelector("#shared-locker-domars-deposit").click();
    await waitFor(
      () =>
        /💰\s*50 Domars\b/.test(
          cMarketA.querySelector("#shared-haven-locker-panel .shared-haven-badges")
            ?.textContent || ""
        ),
      4000,
      "Colony Treasury showing 50 Domars after Kael deposits 50D"
    );
    havenModule.unmount();

    // 3. Explorer B sees Hover Car & 50 Domars and withdraws both
    const cMarketB = makeFreshContainer();
    const ctxMarketB = createHarnessContext({
      activeCharacter: rusk,
      mode: "play",
      subroute: "market",
    });
    await havenModule.mount(cMarketB, ctxMarketB);
    await waitFor(
      () => cMarketB.querySelector("#shared-haven-locker-panel .shared-locker-grid"),
      4000,
      "Shared Colony Locker grid for Rusk Rescuer"
    );
    await flushAsync(2);
    assert.ok(
      cMarketB.querySelector("#shared-haven-locker-panel").textContent.includes("Hover Car"),
      "Rusk must see Kael's deposited Hover Car"
    );
    assert.match(
      cMarketB.querySelector("#shared-haven-locker-panel .shared-haven-badges").textContent,
      /50 Domars/,
      "Rusk must see 50 Domars in Colony Treasury"
    );

    const withdrawBtn = cMarketB.querySelector(
      '#shared-haven-locker-panel button[data-locker-withdraw]'
    );
    assert.ok(withdrawBtn, "Withdraw button must render for stored Hover Car");
    withdrawBtn.click();
    await waitFor(
      () =>
        !cMarketB.querySelector(
          '#shared-haven-locker-panel button[data-locker-withdraw]'
        ),
      4000,
      "Hover Car removed from Shared Colony Locker after withdraw"
    );

    const domarsInputB = cMarketB.querySelector("#shared-locker-domars-input");
    domarsInputB.value = "50";
    cMarketB.querySelector("#shared-locker-domars-withdraw").click();
    await waitFor(
      () =>
        /💰\s*0 Domars\b/.test(
          cMarketB.querySelector("#shared-haven-locker-panel .shared-haven-badges")
            ?.textContent || ""
        ),
      4000,
      "Colony Treasury reset to 0 Domars after Rusk withdraws 50D"
    );
    havenModule.unmount();

    const ruskAfterWithdraw = await apiJson(`/api/characters/${encodeURIComponent(rusk.id)}`);
    assert.equal(ruskAfterWithdraw.domars, 100, "Rusk must now hold 100 Domars");
    assert.ok(
      ruskAfterWithdraw.inventory.some((it) => it.name === "Hover Car"),
      "Rusk must now own Hover Car"
    );

    // 4. Put Explorer A into an active expedition at hex (1, 0) with 0 HP (fallen) & drop SOS Beacon
    const startA = await apiJson("/api/expedition/start", {
      method: "POST",
      body: JSON.stringify({
        char_id: kael.id,
        sector_name: "Sector 7: The Shattered Spire",
        seed: 1978,
      }),
    });
    const expAt10 = structuredClone(startA.expedition);
    expAt10.current_q = 1;
    expAt10.current_r = 0;
    expAt10.pending_event = null;
    expAt10.steps_taken = 1;
    for (const hx of expAt10.hexes || []) {
      if (Number(hx.q) === 1 && Number(hx.r) === 0) {
        hx.visited = true;
        hx.scouted = true;
      }
    }
    const fallenKael = await apiJson(`/api/characters/${encodeURIComponent(kael.id)}`, {
      method: "PUT",
      body: JSON.stringify({
        current_hp: 0,
        expedition_state: expAt10,
      }),
    });

    const cExpA = makeFreshContainer();
    const ctxExpA = createHarnessContext({
      activeCharacter: fallenKael,
      mode: "play",
    });
    await expeditionModule.mount(cExpA, ctxExpA);
    await waitFor(
      () => cExpA.querySelector("#expedition-drop-beacon-btn"),
      4000,
      "#expedition-drop-beacon-btn for fallen Explorer A"
    );
    cExpA.querySelector("#expedition-drop-beacon-btn").click();
    await waitFor(
      () => cExpA.querySelector("#expedition-sos-panel.is-active"),
      4000,
      "SOS Distress Beacon active panel after clicking drop beacon"
    );
    assert.match(
      cExpA.querySelector("#expedition-sos-panel").textContent,
      /SOS Distress Beacon Active at \(1, 0\)/,
      "Active SOS panel must show coordinates (1, 0)"
    );
    expeditionModule.unmount();

    // 5. Explorer B views Haven -> sees SOS Beacon banner -> launches Rescue Expedition
    const cHavenB = makeFreshContainer();
    const ctxHavenB = createHarnessContext({
      activeCharacter: ruskAfterWithdraw,
      mode: "play",
      subroute: "cantina",
    });
    await havenModule.mount(cHavenB, ctxHavenB);
    await waitFor(
      () => cHavenB.querySelector("#haven-rescue-beacons-panel"),
      4000,
      "#haven-rescue-beacons-panel for Explorer B"
    );
    await flushAsync(2);
    const beaconPanel = cHavenB.querySelector("#haven-rescue-beacons-panel");
    assert.ok(
      beaconPanel.textContent.includes("Kael Sender"),
      "Rescue beacon banner must display Kael Sender"
    );
    const launchBtn = beaconPanel.querySelector("button[data-launch-rescue-beacon]");
    assert.ok(launchBtn, "Launch Rescue Expedition button must render");
    launchBtn.click();
    await waitFor(
      () => ctxHavenB._navigations.includes("#wasteland"),
      4000,
      "Navigation to #wasteland after launching rescue expedition"
    );
    havenModule.unmount();

    // 6. Mount expeditionModule as Explorer B -> verify banner & hex (1, 0) -> travel -> triage rescue
    const ruskRescuing = await apiJson(`/api/characters/${encodeURIComponent(rusk.id)}`);
    const cExpB = makeFreshContainer();
    const ctxExpB = createHarnessContext({
      activeCharacter: ruskRescuing,
      mode: "play",
    });
    await expeditionModule.mount(cExpB, ctxExpB);
    await waitFor(
      () => cExpB.querySelector("#expedition-rescue-banner"),
      4000,
      "#expedition-rescue-banner for active rescue expedition"
    );
    await flushAsync(2);
    assert.match(
      cExpB.querySelector("#expedition-rescue-banner").textContent,
      /RESCUE MISSION: Extract Kael Sender at \(1, 0\)/,
      "Rescue mission banner must identify target survivor and coordinates"
    );

    const sosHex = cExpB.querySelector('.hex-tile.poi-distress-beacon[data-q="1"][data-r="0"]');
    assert.ok(sosHex, "Target SOS hex (1, 0) must carry .poi-distress-beacon class");
    sosHex.click();

    await waitFor(
      () => cExpB.querySelector('button[data-choice-id="rescue_triage"]'),
      4000,
      "rescue_triage choice button after arriving at SOS hex (1, 0)"
    );
    cExpB.querySelector('button[data-choice-id="rescue_triage"]').click();
    await waitFor(
      () => cExpB.textContent.includes("Survivor Extracted: Kael Sender"),
      4000,
      "Survivor Extracted confirmation after Medi-Kit auto-pass rescue_triage"
    );
    expeditionModule.unmount();

    const kaelRescued = await apiJson(`/api/characters/${encodeURIComponent(kael.id)}`);
    const ruskAfterRescue = await apiJson(`/api/characters/${encodeURIComponent(rusk.id)}`);
    assert.equal(
      kaelRescued.expedition_state,
      null,
      "Rescued Explorer A must be restored to Haven (expedition_state === null)"
    );
    assert.ok(
      kaelRescued.current_hp >= Math.floor(kaelRescued.max_hp * 0.5),
      `Rescued Explorer A HP must be >= 50% max (got ${kaelRescued.current_hp}/${kaelRescued.max_hp})`
    );
    assert.ok(
      ruskAfterRescue.explorer_titles.includes("Savior of Broken Spindle"),
      "Rescuer Explorer B must earn permanent 'Savior of Broken Spindle' title"
    );
  }
);

// ============================================================================
// WORKFLOW 28: Playable Sentient Plant, Field Gear & Rogue Robot Hijacking
// ============================================================================
await runWorkflow(
  "28. Playable Sentient Plant, Field Gear & Rogue Robot Hijacking",
  async () => {
    // 1. Mount charactersModule on #explorer/create and build a Sentient Plant via Method 2
    const plantCatalog = await apiJson("/api/characters/plant-mutations");
    assert.equal(plantCatalog.all_plant_mutations.length, 42, "Plant mutation catalog must contain 42 entries");
    assert.equal(plantCatalog.plant_mutations.length, 38, "Must have 38 beneficial plant mutations");
    assert.equal(plantCatalog.plant_defects.length, 4, "Must have 4 plant defects");

    const cCreate = makeFreshContainer();
    const ctxCreate = createHarnessContext({
      activeCharacter: null,
      mode: "play",
      subroute: "create",
    });
    await charactersModule.mount(cCreate, ctxCreate);
    await waitFor(() => cCreate.querySelector("#gen-type"), 4000, "#gen-type in character creator");

    const typeSelect = cCreate.querySelector("#gen-type");
    assert.ok(
      typeSelect.querySelectorAll("option").some((opt) => opt.value === "Sentient Plant"),
      "Character creator #gen-type must include Sentient Plant"
    );
    typeSelect.value = "Sentient Plant";
    typeSelect.dispatchEvent(new Event("change", { bubbles: true }));

    const speciesInput = cCreate.querySelector("#gen-species");
    const speciesLabel = cCreate.querySelector('label[for="gen-species"]');
    assert.ok(speciesInput, "#gen-species must render");
    assert.match(speciesLabel.textContent, /Base Plant Species/i, "Species label must switch to Base Plant Species");
    assert.equal(speciesInput.parentNode.hidden, false, "#gen-species field must be visible for Sentient Plant");

    speciesInput.value = "Sun-Lotus Vine";
    speciesInput.dispatchEvent(new Event("input", { bubbles: true }));

    const nameInput = cCreate.querySelector("#gen-name");
    nameInput.value = "Solaris";
    nameInput.dispatchEvent(new Event("input", { bubbles: true }));

    const mutSelect = cCreate.querySelector("#gen-mut-method");
    mutSelect.value = "method_2";
    mutSelect.dispatchEvent(new Event("change", { bubbles: true }));

    const rollBtn = findButton(cCreate, /Roll 1978 Explorer|Re-Roll Explorer/i);
    assert.ok(rollBtn, "Roll 1978 Explorer button must render");
    rollBtn.click();

    await waitFor(
      () => cCreate.querySelectorAll("select.char-slot-select").length > 0,
      4000,
      "Method 2 mutation slot dropdowns for Sentient Plant"
    );
    await flushAsync();
    assert.match(
      cCreate.textContent,
      /Botanical \/ Vegetable Mutations/i,
      "Method 2 slots must label Botanical / Vegetable Mutations"
    );

    const slotSelects = cCreate.querySelectorAll("select.char-slot-select");
    const plantBeneficialSelect = slotSelects.find((sel) =>
      sel.querySelectorAll("option").some((opt) => opt.value === "Carnivorous Jaws")
    );
    assert.ok(plantBeneficialSelect, "Beneficial plant dropdown must include Carnivorous Jaws");
    const optValues = plantBeneficialSelect
      .querySelectorAll("option")
      .map((opt) => opt.value)
      .filter(Boolean);
    assert.ok(optValues.includes("Adaptation"), "Beneficial plant dropdown must include Adaptation");
    assert.equal(optValues.length, 38, "Beneficial plant dropdown must list all 38 selectable mutations");

    const preferredPlant = ["Carnivorous Jaws", "Adaptation"];
    let prefIdx = 0;
    const pickedBySelect = new Set();
    for (const sel of slotSelects) {
      const options = sel.querySelectorAll("option").filter((o) => o.value && !o.disabled);
      let chosen = null;
      while (prefIdx < preferredPlant.length) {
        const candidate = preferredPlant[prefIdx];
        if (options.some((o) => o.value === candidate) && !pickedBySelect.has(candidate)) {
          chosen = candidate;
          prefIdx += 1;
          break;
        }
        prefIdx += 1;
      }
      if (!chosen) {
        const fallback = options.find((o) => !pickedBySelect.has(o.value)) || options[0];
        chosen = fallback ? fallback.value : "";
      }
      pickedBySelect.add(chosen);
      sel.value = chosen;
      sel.dispatchEvent(new Event("change", { bubbles: true }));
    }

    const finalizeBtn = findButton(cCreate, /Finalize Mutations/i);
    assert.ok(finalizeBtn, "Finalize Mutations button must render");
    finalizeBtn.click();

    await waitFor(
      () => findButton(cCreate, /Save & Arrive at Haven Outpost/i),
      4000,
      "Finalized Sentient Plant preview"
    );
    await flushAsync();
    assert.ok(
      cCreate.querySelector(".plant-type-badge"),
      "Finalized Sentient Plant preview must display emerald .plant-type-badge"
    );
    assert.match(
      cCreate.textContent,
      /Plant Species: Sun-Lotus Vine/i,
      "Summary must label Plant Species: Sun-Lotus Vine"
    );
    assert.match(
      cCreate.textContent,
      /Botanical \/ Vegetable Mutations/i,
      "Summary must label Botanical / Vegetable Mutations"
    );

    // 2. Verify Offline 1978 Bio & Portrait Prompt work seamlessly
    const offlineBioBtn = findButton(cCreate, /Generate 1978 Wasteland Origin & Bio/i);
    assert.ok(offlineBioBtn, "Offline 1978 Bio button must render");
    offlineBioBtn.click();
    await waitFor(() => {
      const ta = cCreate.querySelector("textarea");
      return ta && /Sun-Lotus Vine/i.test(ta.value);
    }, 4000, "Offline 1978 Bio populating Sentient Plant backstory");

    const copyPortraitBtn = findButton(cCreate, /Copy Portrait Prompt/i);
    assert.ok(copyPortraitBtn, "Copy Portrait Prompt button must render");
    copyPortraitBtn.click();
    await flushAsync();

    const saveBtn = findButton(cCreate, /Save & Arrive at Haven Outpost/i);
    saveBtn.click();
    await waitFor(
      () => ctxCreate._navigations.includes("#haven"),
      4000,
      "Saving Sentient Plant and navigating to #haven"
    );
    charactersModule.unmount();

    const roster = await apiJson("/api/characters");
    const savedSummary = roster.find((r) => r.name === "Solaris");
    assert.ok(savedSummary, "Saved Solaris explorer must appear in roster");
    const savedPlant = await apiJson(`/api/characters/${encodeURIComponent(savedSummary.id)}`);
    assert.equal(savedPlant.character_type, "Sentient Plant");
    assert.equal(savedPlant.base_animal_species, "Sun-Lotus Vine");

    const portraitPromptRes = await apiJson("/api/characters/prompt", {
      method: "POST",
      body: JSON.stringify({ character: savedPlant, kind: "portrait" }),
    });
    assert.match(portraitPromptRes.prompt, /Sun-Lotus Vine/i);
    assert.match(portraitPromptRes.prompt, /Botanical \/ Vegetable Mutations/i);

    // Verify Saved Sheet view renders Sentient Plant badge & labels
    const cSheet = makeFreshContainer();
    const ctxSheet = createHarnessContext({
      activeCharacter: savedPlant,
      mode: "play",
      subroute: "sheet",
    });
    await charactersModule.mount(cSheet, ctxSheet);
    await waitFor(() => cSheet.querySelector(".plant-type-badge"), 4000, ".plant-type-badge on saved sheet");
    assert.match(cSheet.textContent, /Plant Species: Sun-Lotus Vine/i);
    charactersModule.unmount();

    // 3. Create a geared Sentient Plant copy with Weather Manipulation, IN 18, Stage 4, UV/IR Goggles & Control Baton
    const woundedHp = 24;
    const gearedPlant = await apiJson("/api/characters", {
      method: "POST",
      body: JSON.stringify({
        character: {
          name: "Solaris Field",
          character_type: "Sentient Plant",
          base_animal_species: "Sun-Lotus Vine",
          stage_id: 4,
          attributes: {
            mental_strength: 12,
            intelligence: 18,
            dexterity: 14,
            charisma: 12,
            constitution: 14,
            physical_strength: 14,
          },
          modifiers: {
            in_artifact_mod: -3,
          },
          max_hp: 40,
          current_hp: woundedHp,
          armor_class: 8,
          xp: 0,
          domars: 120,
          physical_mutations: [
            {
              name: "Carnivorous Jaws",
              category: "plant",
              is_defect: false,
              description: "Bite attack.",
            },
            {
              name: "Adaptation",
              category: "plant",
              is_defect: false,
              description: "Adaptive barrier.",
            },
          ],
          mental_mutations: [
            {
              name: "Weather Manipulation",
              category: "mental",
              is_defect: false,
              description: "Shifts active expedition weather to Clear Fallout Sky.",
            },
          ],
          inventory: [
            {
              name: "Ultra-Violet & Infra-Red Goggles",
              quantity: 1,
              catalog_id: "uv-ir-goggles",
              notes: "Reveals radius 2 hexes.",
            },
            {
              name: "Control Baton",
              quantity: 1,
              catalog_id: "control-baton",
              notes: "Stage V command authority.",
            },
          ],
        },
      }),
    });

    const expStart = await apiJson("/api/expedition/start", {
      method: "POST",
      body: JSON.stringify({
        char_id: gearedPlant.id,
        sector_name: "Sector 7: The Shattered Spire",
        seed: 808,
      }),
    });
    const expState = expStart.expedition;
    expState.watch = 2;
    expState.watch_label = "Morning";
    expState.weather = {
      id: "acid_drizzle",
      label: "Acid Drizzle",
      glyph: "☔",
      modifiers: { camp_heal_mod: -1, shelter_advised: true },
    };
    const readyForField = await apiJson(`/api/characters/${encodeURIComponent(gearedPlant.id)}`, {
      method: "PUT",
      body: JSON.stringify({ expedition_state: expState }),
    });

    const atmosphereCalls = [];
    const cExp = makeFreshContainer();
    const ctxExp = createHarnessContext({
      activeCharacter: readyForField,
      mode: "play",
    });
    ctxExp.setAtmosphericContext = (payload) => atmosphereCalls.push(payload);
    await expeditionModule.mount(cExp, ctxExp);
    await waitFor(
      () => cExp.querySelector("#field-gear-console"),
      4000,
      "#field-gear-console on Sentient Plant expedition"
    );
    await flushAsync();
    assert.equal(
      cExp.querySelector("#field-gear-console").open,
      true,
      "#field-gear-console should default open with ready abilities on expedition"
    );

    // Clear weather via Weather Manipulation
    const weatherBtn = cExp.querySelector('[data-field-ability="weather-manipulation"]');
    assert.ok(weatherBtn && !weatherBtn.disabled, "Weather Manipulation button must be enabled");
    weatherBtn.click();
    await waitFor(
      () => cExp.querySelector(".expedition-cockpit.weather-clear_sky"),
      4000,
      "Expedition weather clearing to clear_sky"
    );
    assert.ok(
      atmosphereCalls.some((c) => c && c.weather === "clear_sky"),
      "Weather Manipulation must call setAtmosphericContext({ weather: 'clear_sky' })"
    );

    // Reveal radius-2 hexes via UV/IR Goggles
    const gogglesBtn = cExp.querySelector('[data-field-ability="uv-ir-goggles"]');
    assert.ok(gogglesBtn && !gogglesBtn.disabled, "UV/IR Goggles button must be enabled");
    gogglesBtn.click();
    await waitFor(() => {
      const btn = cExp.querySelector('[data-field-ability="uv-ir-goggles"]');
      return btn && btn.disabled && btn.textContent === "Unavailable";
    }, 4000, "UV/IR Goggles entering cooldown after activation");
    await flushAsync();

    // Heal via Photosynthesis (daytime watch 2, clear sky)
    const photoBtn = cExp.querySelector('[data-field-ability="photosynthesis"]');
    assert.ok(photoBtn && !photoBtn.disabled, "Photosynthesis button must be enabled at daylight watch 2");
    photoBtn.click();
    await waitFor(() => {
      const btn = cExp.querySelector('[data-field-ability="photosynthesis"]');
      return btn && btn.disabled && btn.textContent === "Unavailable";
    }, 4000, "Photosynthesis completing for the day");
    await flushAsync();
    expeditionModule.unmount();

    const afterField = await apiJson(`/api/characters/${encodeURIComponent(gearedPlant.id)}`);
    assert.equal(afterField.expedition_state.weather.id, "clear_sky");
    assert.ok(
      afterField.current_hp > woundedHp,
      `Photosynthesis must heal HP (was ${woundedHp}, now ${afterField.current_hp})`
    );
    assert.ok(
      afterField.expedition_state.hexes.some(
        (h) =>
          Math.abs(h.q) <= 2 &&
          Math.abs(h.r) <= 2 &&
          Math.abs(h.q + h.r) <= 2 &&
          h.scouted === true
      ),
      "UV/IR Goggles must mark radius-2 hexes as scouted"
    );

    // 4. Launch Combat Arena against a robotic unit (General Household Robotoid, Stage 1) and hijack + bind
    const cCombat = makeFreshContainer();
    const ctxCombat = createHarnessContext({
      activeCharacter: afterField,
      mode: "play",
      pendingCombat: {
        creatureSlug: "general-household-robotoid",
        combatMode: "play",
        fromExpedition: false,
      },
    });
    await combatModule.mount(cCombat, ctxCombat);
    await waitFor(
      () => cCombat.querySelector("#combat-hijack-robot-btn"),
      4000,
      "#combat-hijack-robot-btn inside Combat Arena against robot"
    );
    await flushAsync();

    const recruitCheck = cCombat.querySelector("#combat-hijack-recruit");
    assert.ok(recruitCheck, "#combat-hijack-recruit must render when explorer has no companion");
    recruitCheck.checked = true;
    recruitCheck.dispatchEvent(new Event("change", { bubbles: true }));

    const hijackBtn = cCombat.querySelector("#combat-hijack-robot-btn");
    assert.ok(!hijackBtn.disabled, "#combat-hijack-robot-btn must be enabled");
    hijackBtn.click();

    await waitFor(
      () => /victory|neutralized|defeated/i.test(cCombat.textContent),
      5000,
      "Combat Victory after hijacking sole robotic opponent"
    );
    await flushAsync(2);
    combatModule.unmount();

    const afterHijack = await apiJson(`/api/characters/${encodeURIComponent(gearedPlant.id)}`);
    assert.equal(
      afterHijack.companions.length,
      1,
      "Binding hijacked robot must attach 1 Companion Robot"
    );
    assert.match(
      afterHijack.companions[0].name,
      /General Household Robotoid/i,
      "Bound companion must reflect hijacked robot name"
    );
  }
);

// ============================================================================
// WORKFLOW 29: Vintage 1978 Character Dossier Print, Chronicle Zine & Bundles
// ============================================================================
await runWorkflow(
  "29. Vintage 1978 Character Dossier Print, Chronicle Zine & Portable Bundles",
  async () => {
    // 1. Create a Sentient Plant explorer with journal milestone and active campaign
    const plantPayload = {
      character: {
        name: "Verdant Ash",
        character_type: "Sentient Plant",
        base_animal_species: "Sun-Lotus Vine",
        origin: "Bramble Verge Glasshouse",
        attributes: {
          mental_strength: 13,
          intelligence: 15,
          dexterity: 12,
          charisma: 11,
          constitution: 14,
          physical_strength: 13,
        },
        modifiers: {
          in_artifact_mod: 1,
          dx_to_hit_mod: 0,
          ps_damage_mod: 0,
          ch_reaction_mod: 0,
          ch_max_followers: 4,
          ch_morale_mod: 0,
          psh_robot_recognition: false,
        },
        max_hp: 28,
        current_hp: 28,
        armor_class: 8,
        xp: 1200,
        domars: 180,
        gold: 5,
        physical_mutations: [
          {
            number: 1,
            name: "Carnivorous Jaws",
            category: "plant",
            is_defect: false,
            description: "Bites for 2d6 damage in melee.",
          },
        ],
        mental_mutations: [
          {
            number: 2,
            name: "Empathy",
            category: "mental",
            is_defect: false,
            description: "Senses emotional intent of nearby minds.",
          },
        ],
        inventory: [
          {
            name: "Trail Rations",
            quantity: 3,
            notes: "",
          },
        ],
        campaign_journal: [
          {
            day: 2,
            watch: 2,
            event_type: "vault_objective",
            title: "Breached Relay Vault",
            flavor: "Pried open the mossy iris hatch beneath the spire.",
          },
        ],
        backstory: "Awakened beneath cracked glass domes in 2471 AD.",
        notes: "Carries extra spore dust.",
      },
    };
    const savedPlant = await apiJson("/api/characters", {
      method: "POST",
      body: JSON.stringify(plantPayload),
    });
    const started = await apiJson(`/api/campaign/${encodeURIComponent(savedPlant.id)}/start`, {
      method: "POST",
      body: JSON.stringify({ title: "Chronicle Print Test Run" }),
    });
    const activePlant = started.character;

    // 2. Mount charactersModule on #explorer/sheet and test 1978 Dossier Print Preview + isolation
    const cSheet = makeFreshContainer();
    const ctxSheet = createHarnessContext({
      activeCharacter: activePlant,
      mode: "play",
      subroute: "sheet",
    });
    await charactersModule.mount(cSheet, ctxSheet);
    await waitFor(
      () => cSheet.querySelector("#sheet-print-dossier-btn"),
      4000,
      "#sheet-print-dossier-btn on Explorer Sheet"
    );
    await flushAsync();

    cSheet.querySelector("#sheet-print-dossier-btn").click();
    await waitFor(
      () => document.getElementById("dossier-preview-root"),
      4000,
      "#dossier-preview-root modal preview"
    );
    const dossierRoot = document.getElementById("dossier-preview-root");
    assert.ok(dossierRoot.querySelector(".print-dossier-sheet"), ".print-dossier-sheet must render");
    assert.ok(dossierRoot.querySelector(".dossier-two-col"), ".dossier-two-col must render");
    assert.ok(dossierRoot.querySelector(".dossier-attr-table"), ".dossier-attr-table must render");
    const dossierHpBoxes = dossierRoot.querySelectorAll(".dossier-hp-box");
    assert.equal(dossierHpBoxes.length, 28, "Dossier HP grid must render 28 checkable boxes for 28 Max HP");
    assert.ok(
      dossierHpBoxes.some((b) => b.textContent.includes("☐")),
      "Dossier HP checkboxes must render ☐ marks"
    );
    assert.match(
      dossierRoot.textContent,
      /Botanical \/ Vegetable Mutations/i,
      "Sentient Plant dossier must label Botanical / Vegetable Mutations"
    );
    assert.match(
      dossierRoot.textContent,
      /Carnivorous Jaws/i,
      "Dossier must list rolled plant mutation"
    );

    const printCallsBefore = window.__printCalls;
    let dossierPrintVerified = false;
    window.__onPrint = () => {
      dossierPrintVerified = true;
      const printRoot = document.getElementById("gw-print-packet-root");
      assert.ok(printRoot, "#gw-print-packet-root must be mounted during dossier print()");
      assert.equal(printRoot.parentNode, document.body, "Print root must attach directly to document.body");
      assert.equal(
        document.body.classList.contains("is-printing-packet"),
        true,
        "body.is-printing-packet must be active during dossier print()"
      );
      assert.ok(
        printRoot.querySelector(".print-dossier-sheet"),
        "Print root must contain .print-dossier-sheet"
      );
    };
    dossierRoot.querySelector("#print-dossier-now-btn").click();
    await waitFor(() => dossierPrintVerified, 4000, "Dossier window.print() execution");
    assert.equal(window.__printCalls, printCallsBefore + 1, "Dossier print must call window.print()");
    window.dispatchEvent(new Event("afterprint"));
    window.__onPrint = null;
    assert.equal(
      document.getElementById("gw-print-packet-root"),
      null,
      "#gw-print-packet-root must be cleaned up after dossier afterprint"
    );
    assert.equal(
      document.body.classList.contains("is-printing-packet"),
      false,
      "body.is-printing-packet must be removed after dossier afterprint"
    );

    // 3. Open Illustrated Chronicle Zine from Explorer Sheet and confirm offline controls
    cSheet.querySelector("#sheet-chronicle-zine-btn").click();
    await waitFor(
      () => document.querySelector("#chronicle-zine-root .print-zine-booklet"),
      5000,
      "Illustrated Chronicle Zine rendered inside #chronicle-zine-root"
    );
    await flushAsync();
    const zineRoot = document.getElementById("chronicle-zine-root");
    assert.ok(zineRoot.querySelector(".zine-cover-plate"), "Zine must render Cover Plate");
    assert.ok(zineRoot.querySelector(".zine-recap-section"), "Zine must render Pulp Chronicle Recap");
    assert.ok(zineRoot.querySelector("#copy-zine-prompt-btn"), "Zine must render #copy-zine-prompt-btn");
    assert.ok(zineRoot.querySelector("#download-zine-md-btn"), "Zine must render #download-zine-md-btn");
    const zineApi = await apiJson(`/api/bundles/chronicle/${encodeURIComponent(activePlant.id)}`);
    if (zineApi.byok_configured === false) {
      assert.equal(
        zineRoot.querySelector("#ai-zine-recap-btn"),
        null,
        "#ai-zine-recap-btn MUST stay hidden offline when byok_configured === false"
      );
    }
    ctxSheet.closeDialog();
    charactersModule.unmount();

    // 4. Export explorer bundle and import clone via #explorer/roster modal
    const exportedBundle = await apiJson(`/api/bundles/explorer/${encodeURIComponent(activePlant.id)}`);
    assert.equal(exportedBundle.format, "gamma-world-1e-explorer-bundle");

    const cRoster = makeFreshContainer();
    const ctxRoster = createHarnessContext({
      activeCharacter: activePlant,
      mode: "play",
      subroute: "roster",
    });
    await charactersModule.mount(cRoster, ctxRoster);
    await waitFor(
      () => cRoster.querySelector("#roster-import-bundle-btn"),
      4000,
      "#roster-import-bundle-btn on Camp Roster"
    );
    cRoster.querySelector("#roster-import-bundle-btn").click();
    await waitFor(
      () => document.getElementById("import-explorer-bundle-form"),
      4000,
      "#import-explorer-bundle-form modal"
    );

    const jsonBox = document.getElementById("import-bundle-json");
    const nameBox = document.getElementById("import-bundle-name");
    jsonBox.value = JSON.stringify(exportedBundle);
    nameBox.value = "Imported Clone";
    document.getElementById("import-bundle-submit-btn").click();

    await waitFor(
      () => !document.getElementById("import-explorer-bundle-form"),
      4000,
      "Import Explorer modal closing after submit"
    );
    await flushAsync();
    charactersModule.unmount();

    const rosterAfter = await apiJson("/api/characters");
    const cloneSummary = rosterAfter.find((c) => c.name === "Imported Clone");
    assert.ok(cloneSummary, "Imported Clone must appear in /api/characters after import");
    assert.notEqual(cloneSummary.id, activePlant.id, "Imported clone must receive a new unique ID");
    const cloneSheet = await apiJson(`/api/characters/${encodeURIComponent(cloneSummary.id)}`);
    assert.equal(cloneSheet.character_type, "Sentient Plant");
    assert.equal(cloneSheet.max_hp, activePlant.max_hp);
    assert.equal(cloneSheet.attributes.intelligence, activePlant.attributes.intelligence);
    assert.equal(cloneSheet.physical_mutations[0].name, "Carnivorous Jaws");

    // 5. Mount havenModule on #haven/market and verify Colony Locker export/import in merge mode
    const cHaven = makeFreshContainer();
    const ctxHaven = createHarnessContext({
      activeCharacter: activePlant,
      mode: "play",
      subroute: "market",
    });
    await havenModule.mount(cHaven, ctxHaven);
    await waitFor(
      () => cHaven.querySelector("#shared-haven-locker-panel"),
      4000,
      "#shared-haven-locker-panel in Haven Market"
    );
    assert.ok(
      cHaven.querySelector("#shared-locker-export-btn"),
      "#shared-locker-export-btn must render in Shared Locker header"
    );
    assert.ok(
      cHaven.querySelector("#shared-locker-import-btn"),
      "#shared-locker-import-btn must render in Shared Locker header"
    );

    const beforeLocker = await apiJson("/api/shared-haven");
    const colonyBundle = {
      format: "gamma-world-1e-colony-bundle",
      schema_version: 1,
      shared_haven: {
        locker_revision: 1,
        domars: 250,
        items: [
          {
            name: "Solar Energy Cell",
            quantity: 2,
            notes: "Imported colony cache",
          },
        ],
      },
    };

    cHaven.querySelector("#shared-locker-import-btn").click();
    await waitFor(
      () => document.getElementById("import-colony-bundle-form"),
      4000,
      "#import-colony-bundle-form modal"
    );
    document.getElementById("import-colony-bundle-json").value = JSON.stringify(colonyBundle);
    document.getElementById("colony-mode-merge").checked = true;
    document.getElementById("import-colony-bundle-submit-btn").click();

    await waitFor(
      () => !document.getElementById("import-colony-bundle-form"),
      4000,
      "Import Colony Locker modal closing after submit"
    );
    await flushAsync();

    const afterLocker = await apiJson("/api/shared-haven");
    assert.equal(
      afterLocker.domars,
      beforeLocker.domars + 250,
      "Merge colony import must add 250 Domars to Colony Treasury"
    );
    assert.ok(
      afterLocker.items.some((i) => i.name === "Solar Energy Cell" && i.quantity === 2),
      "Merge colony import must add Solar Energy Cell x2 to Shared Locker"
    );
    assert.match(
      cHaven.querySelector("#shared-haven-locker-panel").textContent,
      /Solar Energy Cell/i,
      "Shared Locker panel UI must refresh to display imported Solar Energy Cell"
    );
    havenModule.unmount();
  }
);

console.log(`ALL_FRONTEND_REGRESSION_WORKFLOWS_PASSED (${results.length}/29)`);
