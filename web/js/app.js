import { wastelandAudio } from "/web/js/audio.js?v=19";
import { artifactLabModule } from "/web/js/modules/artifact_lab.js?v=19";
import { bestiaryModule } from "/web/js/modules/bestiary.js?v=19";
import { charactersModule } from "/web/js/modules/characters.js?v=19";
import { combatModule } from "/web/js/modules/combat.js?v=19";
import { expeditionModule } from "/web/js/modules/expedition.js?v=19";
import { refereeModule } from "/web/js/modules/referee.js?v=19";
import { workshopModule } from "/web/js/modules/workshop.js?v=19";
import { worldModule } from "/web/js/modules/world.js?v=19";

/**
 * Safe DOM element builder — never uses innerHTML.
 */
export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) {
      continue;
    }
    if (key === "className") {
      node.className = String(value);
    } else if (key === "dataset" && typeof value === "object") {
      for (const [dKey, dVal] of Object.entries(value)) {
        node.dataset[dKey] = String(dVal);
      }
    } else if (key.startsWith("on") && typeof value === "function") {
      node.addEventListener(key.slice(2).toLowerCase(), value);
    } else if (value === true) {
      node.setAttribute(key, "");
    } else {
      node.setAttribute(key, String(value));
    }
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) {
      continue;
    }
    node.append(
      child instanceof Node ? child : document.createTextNode(String(child))
    );
  }
  return node;
}

export function clearEl(node) {
  while (node.firstChild) {
    node.removeChild(node.firstChild);
  }
}

export async function apiJson(url, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.body && !headers["Content-Type"]) {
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
    throw new Error(message);
  }
  return data;
}

/* Accessible shared dialog controller */
const dialogEl = document.getElementById("app-dialog");
const dialogTitleEl = document.getElementById("dialog-title");
const dialogSubtitleEl = document.getElementById("dialog-subtitle");
const dialogBodyEl = document.getElementById("dialog-body");
const dialogCloseEl = document.getElementById("dialog-close");
let lastDialogTrigger = null;

export function openDialog({ title, subtitle = "", content, trigger = null }) {
  lastDialogTrigger = trigger || document.activeElement;
  dialogTitleEl.textContent = title;
  dialogSubtitleEl.textContent = subtitle;
  clearEl(dialogBodyEl);
  if (Array.isArray(content)) {
    dialogBodyEl.append(...content);
  } else if (content instanceof Node) {
    dialogBodyEl.append(content);
  }
  document.documentElement.classList.add("modal-open");
  if (!dialogEl.open) {
    dialogEl.showModal();
  }
  dialogCloseEl.focus();
}

export function closeDialog() {
  if (dialogEl.open) {
    dialogEl.close();
  }
}

dialogCloseEl.addEventListener("click", closeDialog);
dialogEl.addEventListener("click", (event) => {
  if (event.target === dialogEl) {
    closeDialog();
  }
});
dialogEl.addEventListener("close", () => {
  document.documentElement.classList.remove("modal-open");
  if (lastDialogTrigger && typeof lastDialogTrigger.focus === "function") {
    lastDialogTrigger.focus();
  }
  lastDialogTrigger = null;
});

/* Module Registry (Phases 2-5 register here cleanly) */
const modules = new Map();

function createPlaceholderModule(title, summary) {
  return {
    title,
    mount(container) {
      clearEl(container);
      container.append(
        el(
          "section",
          { className: "module-hero" },
          el("p", { className: "eyebrow" }, "Gamma World · First Edition"),
          el("h1", {}, title),
          el("p", { className: "module-intro" }, summary)
        ),
        el(
          "div",
          { className: "panel" },
          el("h2", {}, "Module Ready for Integration"),
          el(
            "p",
            { className: "muted" },
            "This workspace slot is wired into the v2 shell router and ready for its module implementation."
          )
        )
      );
    },
  };
}

export function registerModule(routeId, moduleDef) {
  modules.set(routeId, moduleDef);
}

registerModule("bestiary", bestiaryModule);
registerModule("characters", charactersModule);
registerModule("artifact-lab", artifactLabModule);
registerModule("workshop", workshopModule);
registerModule("referee", refereeModule);
registerModule("combat", combatModule);
registerModule("expedition", expeditionModule);
registerModule("world", worldModule);

/* Hash Router */
const moduleRoot = document.getElementById("module-root");
const navLinks = Array.from(document.querySelectorAll(".nav-tab[data-route]"));
let activeRoute = null;
let activeModule = null;

function parseRouteFromHash() {
  const raw = window.location.hash.replace(/^#\/?/, "").trim().toLowerCase();
  const route = raw.split("/")[0];
  return modules.has(route) ? route : "expedition";
}

/* Shared Active Explorer (Roster Character) Store */
const activeCharSelectEl = document.getElementById("active-character-select");
const headerExplorerAvatarEl = document.getElementById("header-explorer-avatar");
const soundToggleBtn = document.getElementById("sound-toggle-btn");
let rosterSummaries = [];
let activeCharacterSheet = null;
const activeCharListeners = new Set();

function renderHeaderExplorerAvatar() {
  if (!headerExplorerAvatarEl) return;
  clearEl(headerExplorerAvatarEl);
  if (!activeCharacterSheet || !activeCharacterSheet.id) {
    headerExplorerAvatarEl.hidden = true;
    return;
  }
  headerExplorerAvatarEl.hidden = false;
  if (activeCharacterSheet.portrait_url) {
    headerExplorerAvatarEl.append(
      el("img", {
        className: "header-avatar-img",
        src: activeCharacterSheet.portrait_url,
        alt: activeCharacterSheet.name || "Active Explorer",
      })
    );
  } else {
    const initials = String(activeCharacterSheet.name || "EX")
      .trim()
      .slice(0, 2)
      .toUpperCase();
    headerExplorerAvatarEl.append(
      el("span", { className: "header-avatar-initials" }, initials)
    );
  }
}

if (soundToggleBtn) {
  const syncSoundBtn = (enabled) => {
    soundToggleBtn.textContent = enabled ? "Sound: On" : "Sound: Off";
    soundToggleBtn.setAttribute("aria-pressed", String(Boolean(enabled)));
    soundToggleBtn.classList.toggle("is-sound-on", Boolean(enabled));
  };
  wastelandAudio.onChange(syncSoundBtn);
  syncSoundBtn(wastelandAudio.isEnabled());
  soundToggleBtn.addEventListener("click", () => {
    wastelandAudio.toggle();
  });
}

function notifyActiveCharListeners() {
  for (const listener of activeCharListeners) {
    try {
      listener(activeCharacterSheet, rosterSummaries);
    } catch {
      // ignore listener errors
    }
  }
}

function renderActiveCharSelect() {
  if (!activeCharSelectEl) {
    return;
  }
  const currentId = activeCharacterSheet ? activeCharacterSheet.id : "";
  clearEl(activeCharSelectEl);
  activeCharSelectEl.append(el("option", { value: "" }, "Explorer: Manual"));
  for (const c of rosterSummaries) {
    const label = `${c.name} · HP ${c.current_hp}/${c.max_hp}`;
    activeCharSelectEl.append(
      el("option", { value: c.id, selected: c.id === currentId }, label)
    );
  }
  renderHeaderExplorerAvatar();
}

async function refreshRoster() {
  try {
    const list = await apiJson("/api/characters");
    rosterSummaries = Array.isArray(list) ? list : [];
    if (
      activeCharacterSheet &&
      !rosterSummaries.some((c) => c.id === activeCharacterSheet.id)
    ) {
      activeCharacterSheet = null;
    }
    renderActiveCharSelect();
    notifyActiveCharListeners();
  } catch {
    rosterSummaries = [];
  }
  return rosterSummaries;
}

async function setActiveCharacter(charId) {
  if (!charId) {
    activeCharacterSheet = null;
    renderActiveCharSelect();
    notifyActiveCharListeners();
    return null;
  }
  try {
    const sheet = await apiJson(`/api/characters/${encodeURIComponent(charId)}`);
    activeCharacterSheet = sheet;
    renderActiveCharSelect();
    notifyActiveCharListeners();
    return sheet;
  } catch {
    activeCharacterSheet = null;
    renderActiveCharSelect();
    notifyActiveCharListeners();
    return null;
  }
}

async function updateCharacterById(charId, patch) {
  if (!charId) {
    throw new Error("No target character ID provided.");
  }
  const updated = await apiJson(
    `/api/characters/${encodeURIComponent(charId)}`,
    {
      method: "PUT",
      body: JSON.stringify(patch),
    }
  );
  if (activeCharacterSheet && activeCharacterSheet.id === charId) {
    activeCharacterSheet = updated;
  }
  await refreshRoster();
  return updated;
}

async function updateActiveCharacter(patch) {
  if (!activeCharacterSheet || !activeCharacterSheet.id) {
    throw new Error("No active character selected.");
  }
  return updateCharacterById(activeCharacterSheet.id, patch);
}

function onActiveCharacterChange(fn) {
  activeCharListeners.add(fn);
  return () => activeCharListeners.delete(fn);
}

if (activeCharSelectEl) {
  activeCharSelectEl.addEventListener("change", () => {
    setActiveCharacter(activeCharSelectEl.value);
  });
}

/* Pending Combat Arena Launch Handoff */
let pendingCombatLaunch = null;

function launchCombat({
  creatureSlug,
  wild = false,
  individuals = null,
  fromExpedition = false,
  expeditionSector = null,
} = {}) {
  if (!creatureSlug) {
    return;
  }
  pendingCombatLaunch = {
    creatureSlug: String(creatureSlug),
    wild: Boolean(wild),
    fromExpedition: Boolean(fromExpedition),
    expeditionSector: expeditionSector ? String(expeditionSector) : null,
    individuals:
      Array.isArray(individuals) && individuals.length > 0
        ? individuals.map((ind, idx) => ({
            index: Number(ind.index ?? idx + 1),
            hp: Math.max(1, Number(ind.hp ?? ind.max_hp ?? 1)),
            rolls: Array.isArray(ind.rolls) ? [...ind.rolls] : [],
          }))
        : null,
  };
  closeDialog();
  if (parseRouteFromHash() === "combat") {
    renderRoute();
  } else {
    window.location.hash = "#combat";
  }
}

function consumePendingCombat() {
  const next = pendingCombatLaunch;
  pendingCombatLaunch = null;
  return next;
}

/* Pending Artifact Lab Launch Handoff (e.g. post-combat salvage) */
let pendingArtifactLabLaunch = null;

function launchArtifactLab({
  item = null,
  salvage = null,
  condition = null,
  cloaked = true,
  examinerCharId = null,
  inventoryIndex = null,
  relicName = null,
} = {}) {
  pendingArtifactLabLaunch = {
    item: item ? { ...item } : null,
    salvage: salvage ? structuredClone(salvage) : null,
    condition: condition ? { ...condition } : null,
    cloaked: Boolean(cloaked),
    examinerCharId: examinerCharId ? String(examinerCharId) : null,
    inventoryIndex:
      Number.isInteger(inventoryIndex) && inventoryIndex >= 0
        ? inventoryIndex
        : null,
    relicName: relicName ? String(relicName) : null,
  };
  closeDialog();
  if (parseRouteFromHash() === "artifact-lab") {
    renderRoute();
  } else {
    window.location.hash = "#artifact-lab";
  }
}

function consumePendingArtifactLab() {
  const next = pendingArtifactLabLaunch;
  pendingArtifactLabLaunch = null;
  return next;
}

const appContext = {
  el,
  clearEl,
  apiJson,
  openDialog,
  closeDialog,
  getRoster: () => rosterSummaries,
  refreshRoster,
  getActiveCharacter: () => activeCharacterSheet,
  setActiveCharacter,
  updateActiveCharacter,
  updateCharacterById,
  onActiveCharacterChange,
  launchCombat,
  consumePendingCombat,
  launchArtifactLab,
  consumePendingArtifactLab,
  audio: wastelandAudio,
};

const MODULE_HERO_ART = {
  bestiary: {
    src: "/assets/images/ui/web/bestiary-hero.webp",
    alt: "Wasteland beast illustration",
    objectPosition: "center 8%",
  },
  characters: {
    src: "/assets/images/ui/web/characters-hero.webp",
    alt: "Wasteland explorer riding across the ruins",
    objectPosition: "center 6%",
  },
  "artifact-lab": {
    src: "/assets/images/ui/web/artifacts-hero.webp",
    alt: "Explorer examining an Ancient relic",
    objectPosition: "center 52%",
  },
  workshop: {
    src: "/assets/images/ui/web/workshop-hero.webp",
    alt: "Ancient robotic unit in the wastes",
    objectPosition: "center 35%",
  },
  referee: {
    src: "/assets/images/ui/web/referee-hero.webp",
    alt: "Ruined Ancient shuttles across the wasteland",
    objectPosition: "center 56%",
  },
  combat: {
    src: "/assets/images/ui/web/combat-hero.webp",
    alt: "Mutants clashing with Ancient robots",
    objectPosition: "center 50%",
  },
  expedition: {
    src: "/assets/images/ui/web/expedition-hero.webp",
    alt: "Scout and companion robot overlooking the Gamma World wasteland",
    objectPosition: "28% center",
  },
};

function decorateModuleHero(routeId) {
  const art = MODULE_HERO_ART[routeId];
  if (!art) return;
  const hero = moduleRoot.querySelector(".module-hero");
  if (!hero || hero.classList.contains("module-hero-with-art")) return;
  const copy = el("div", { className: "module-hero-copy" });
  while (hero.firstChild) {
    copy.append(hero.firstChild);
  }
  const img = el("img", {
    className: "module-hero-art",
    src: art.src,
    alt: art.alt,
    loading: "eager",
    decoding: "async",
  });
  if (art.objectPosition) {
    img.style.objectPosition = art.objectPosition;
  }
  const wrap = el("div", { className: "module-hero-art-wrap" }, img);
  img.addEventListener("error", () => {
    wrap.hidden = true;
  });
  hero.classList.add("module-hero-with-art");
  hero.append(copy, wrap);
}

async function renderRoute() {
  const nextRoute = parseRouteFromHash();
  if (activeModule && typeof activeModule.unmount === "function") {
    activeModule.unmount();
  }
  activeRoute = nextRoute;
  activeModule = modules.get(nextRoute);

  for (const link of navLinks) {
    if (link.dataset.route === activeRoute) {
      link.setAttribute("aria-current", "page");
    } else {
      link.removeAttribute("aria-current");
    }
  }

  document.title = `Gamma World · ${activeModule.title}`;
  clearEl(moduleRoot);
  await activeModule.mount(moduleRoot, appContext);
  decorateModuleHero(activeRoute);
}

window.addEventListener("hashchange", renderRoute);

/* Dice Tray Controller */
const diceToggleBtn = document.getElementById("dice-tray-toggle");
const diceTrayEl = document.getElementById("dice-tray");
const diceFormEl = document.getElementById("dice-form");
const diceInputEl = document.getElementById("dice-expression");
const diceOutputEl = document.getElementById("dice-output");

diceToggleBtn.addEventListener("click", () => {
  const isOpen = !diceTrayEl.hidden;
  diceTrayEl.hidden = isOpen;
  diceToggleBtn.setAttribute("aria-expanded", String(!isOpen));
  if (!isOpen) {
    diceInputEl.focus();
  }
});

async function runDiceRoll(expression) {
  const trimmed = expression.trim();
  if (!trimmed) {
    return;
  }
  clearEl(diceOutputEl);
  diceOutputEl.append(el("span", { className: "muted" }, "Rolling…"));
  try {
    wastelandAudio.playSfx("dice");
    const result = await apiJson("/api/dice/roll", {
      method: "POST",
      body: JSON.stringify({ expression: trimmed }),
    });
    clearEl(diceOutputEl);
    diceOutputEl.append(
      el("span", { className: "dice-total" }, String(result.total)),
      el("span", { className: "dice-detail" }, result.detail)
    );
  } catch (err) {
    clearEl(diceOutputEl);
    diceOutputEl.append(el("span", { className: "dice-error" }, err.message));
  }
}

diceTrayEl.addEventListener("click", (event) => {
  const chip = event.target.closest("[data-dice]");
  if (!chip) {
    return;
  }
  const expr = chip.dataset.dice;
  diceInputEl.value = expr;
  runDiceRoll(expr);
});

diceFormEl.addEventListener("submit", (event) => {
  event.preventDefault();
  runDiceRoll(diceInputEl.value);
});

/* Footer health status */
async function loadHealthStatus() {
  const statusEl = document.getElementById("footer-status");
  try {
    const health = await apiJson("/api/health");
    statusEl.textContent = `v${health.version} · ${health.creature_count} creatures · ${health.loaded_datasets.length} datasets loaded`;
  } catch {
    statusEl.textContent = "Server offline";
  }
}

loadHealthStatus();
refreshRoster().then(async (list) => {
  if (!activeCharacterSheet && Array.isArray(list) && list.length > 0) {
    await setActiveCharacter(list[0].id);
  }
}).finally(() => {
  renderRoute();
});
