import { wastelandAudio } from "/web/js/audio.js?v=20";
import { initCommandPaletteAndHotkeys } from "/web/js/command_palette.js?v=20";
import {
  clearEl,
  computePendingMilestoneCount,
  countUnidentifiedRelics,
  el,
  getActiveCompanion,
  getCompanionCurrentHp,
  getCompanionMaxHp,
  getInitials,
  isExplorerFallen,
  renderSceneBanner,
  renderStatusPill,
  resolveCompanionPortraitUrl,
  showToast,
} from "/web/js/ui_shared.js?v=20";
import { artifactLabModule } from "/web/js/modules/artifact_lab.js?v=20";
import { bestiaryModule } from "/web/js/modules/bestiary.js?v=20";
import { charactersModule } from "/web/js/modules/characters.js?v=20";
import {
  buildCombatEncounterKey,
  clearFinishedPlayCombatSnapshotForChar,
  combatModule,
  getActivePlayCombatSnapshot,
  isPlayCombatDefeatPendingSync,
} from "/web/js/modules/combat.js?v=20";
import { clearRefereeCombatSnapshot } from "/web/js/combat_storage.js?v=20";
import { expeditionModule } from "/web/js/modules/expedition.js?v=20";
import { refereeModule } from "/web/js/modules/referee.js?v=20";
import { workshopModule } from "/web/js/modules/workshop.js?v=20";
import { worldModule } from "/web/js/modules/world.js?v=20";

export { buildCombatEncounterKey, clearEl, el, getActivePlayCombatSnapshot, showToast };

const ACTIVE_EXPLORER_STORAGE_KEY = "gw_active_explorer_v1";
const APP_MODE_STORAGE_KEY = "gw_app_mode_v1";
const RETURN_CTX_STORAGE_KEY = "gw_return_ctx_v1";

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
    const err = new Error(message);
    err.status = response.status;
    err.data = data;
    throw err;
  }
  return data;
}

export const api = apiJson;

/* Accessible shared dialog / modal controller */
const dialogEl = document.getElementById("app-dialog");
const dialogTitleEl = document.getElementById("dialog-title");
const dialogSubtitleEl = document.getElementById("dialog-subtitle");
const dialogBodyEl = document.getElementById("dialog-body");
const dialogCloseEl = document.getElementById("dialog-close");
let lastDialogTrigger = null;

export function openDialog({ title, subtitle = "", content, trigger = null }) {
  const nextTrigger = trigger || document.activeElement;
  const triggerInsideDialog = Boolean(
    nextTrigger && typeof dialogEl.contains === "function" && dialogEl.contains(nextTrigger)
  );
  if (!dialogEl.open || !lastDialogTrigger) {
    if (!triggerInsideDialog) {
      lastDialogTrigger = nextTrigger;
    }
  } else if (nextTrigger && !triggerInsideDialog) {
    lastDialogTrigger = nextTrigger;
  }
  dialogTitleEl.textContent = title || "";
  dialogSubtitleEl.textContent = subtitle || "";
  clearEl(dialogBodyEl);
  if (Array.isArray(content)) {
    const safeNodes = content.filter((node) => node instanceof Node || typeof node === "string");
    if (safeNodes.length > 0) {
      dialogBodyEl.append(...safeNodes);
    }
  } else if (content instanceof Node) {
    dialogBodyEl.append(content);
  } else if (typeof content === "string" && content) {
    dialogBodyEl.append(document.createTextNode(content));
  }
  document.documentElement.classList.add("modal-open");
  if (!dialogEl.open) {
    dialogEl.showModal();
  }
  if (dialogTitleEl) {
    if (!dialogTitleEl.hasAttribute("tabindex")) {
      dialogTitleEl.setAttribute("tabindex", "-1");
    }
    dialogTitleEl.focus();
  } else {
    dialogCloseEl.focus();
  }
}

export function closeDialog() {
  if (dialogEl.open) {
    dialogEl.close();
  }
}

export const openModal = openDialog;
export const closeModal = closeDialog;

dialogCloseEl.addEventListener("click", closeDialog);
dialogEl.addEventListener("click", (event) => {
  if (event.target === dialogEl) {
    closeDialog();
  }
});
dialogEl.addEventListener("close", () => {
  document.documentElement.classList.remove("modal-open");
  const triggerToRestore = lastDialogTrigger;
  lastDialogTrigger = null;
  const restoreFocus = () => {
    if (
      !dialogEl.open &&
      triggerToRestore &&
      triggerToRestore.isConnected !== false &&
      typeof triggerToRestore.focus === "function"
    ) {
      triggerToRestore.focus();
    }
  };
  if (typeof requestAnimationFrame === "function") {
    requestAnimationFrame(restoreFocus);
  } else {
    restoreFocus();
  }
});

/* Dynamic Haven Outpost loader (graceful fallback until Wave 2 haven.js lands) */
let loadedHavenModule = null;

function buildFallbackHavenModule() {
  return {
    title: "Haven Outpost",
    mount(container, ctx) {
      clearEl(container);
      const char = ctx.getActiveCharacter();
      const hasExp = Boolean(char?.expedition_state);
      container.append(
        renderSceneBanner({
          imageUrl: "/assets/images/scenes/poi-settlement.webp",
          eyebrow: "Gamma World · 2471 AD · Frontier Sanctuary",
          title: "Haven Outpost",
          subtitle: char
            ? `${char.name} stands within the lantern-lit stockade of Broken Spindle. Equip your pack, inspect relics, or step beyond the gates.`
            : "A lantern-lit frontier sanctuary standing against the Death Lands of 2471 AD.",
          tone: "haven",
          actions: [
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary",
                onClick: () => ctx.navigate("#wasteland"),
              },
              hasExp ? "Resume Wasteland Expedition" : "Deploy Into the Wasteland"
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary",
                onClick: () => ctx.navigate("#explorer/sheet"),
              },
              "Explorer Sheet & Gear"
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary",
                onClick: () => ctx.navigate("#artifact-lab"),
              },
              "Artifact Bench"
            ),
          ],
        })
      );
    },
  };
}

async function resolveHavenModule() {
  if (loadedHavenModule) return loadedHavenModule;
  try {
    const mod = await import("/web/js/modules/haven.js?v=20");
    if (mod && (mod.havenModule || mod.default)) {
      loadedHavenModule = mod.havenModule || mod.default;
      return loadedHavenModule;
    }
  } catch {
    // haven.js is authored in Wave 2; fall back cleanly without breaking the shell
  }
  return buildFallbackHavenModule();
}

/* Module Registry */
const modules = new Map();

export function registerModule(routeId, moduleDef) {
  modules.set(routeId, moduleDef);
}

registerModule("wasteland", expeditionModule);
registerModule("expedition", expeditionModule);
registerModule("explorer", charactersModule);
registerModule("characters", charactersModule);
registerModule("world", worldModule);
registerModule("combat", combatModule);
registerModule("artifact-lab", artifactLabModule);
registerModule("bestiary", bestiaryModule);
registerModule("workshop", workshopModule);
registerModule("referee", refereeModule);

/* App Mode & Atmospheric Context */
const brandHomeLinkEl = document.getElementById("brand-home-link");
const mainNavEl = document.getElementById("main-nav");
const playNavGroupEl = mainNavEl?.querySelector('[data-nav-mode="play"]') || null;
const refereeNavGroupEl = mainNavEl?.querySelector('[data-nav-mode="referee"]') || null;
const navExpeditionDotEl = document.getElementById("nav-expedition-dot");
const modeToggleBtnEl = document.getElementById("mode-toggle-btn");
const commandPaletteBtnEl = document.getElementById("command-palette-btn");
const mobileThumbDockEl = document.getElementById("mobile-thumb-dock");
const explorerHudEl = document.getElementById("explorer-hud");
let commandPalette = null;
const soundToggleBtn = document.getElementById("sound-toggle-btn");
const moduleRoot = document.getElementById("module-root");

let appMode = "play";
let lastPlayHash = "#haven";
let lastRefereeHash = "#referee/live";
let activeRoute = null;
let activeSubroute = "";
let activeModule = null;

try {
  const savedMode = localStorage.getItem(APP_MODE_STORAGE_KEY);
  if (savedMode === "referee" || savedMode === "play") {
    appMode = savedMode;
  }
} catch {
  // ignore storage error
}

export function getAppMode() {
  return appMode;
}

function syncMobileThumbDock() {
  if (!mobileThumbDockEl) return;
  clearEl(mobileThumbDockEl);

  const isRef = appMode === "referee";
  const char = activeCharacterSheet;
  const activeCombatSnap =
    !isRef && char?.id
      ? getActivePlayCombatSnapshot({ charId: char.id })
      : null;

  let explorerTop = "Camp";
  let explorerSub = "Roster";
  let explorerHref = "#explorer/roster";
  let explorerTone = "";
  if (char && char.id) {
    const hasLiveCombatHp = Boolean(
      activeCombatSnap &&
        activeCombatSnap.explorer &&
        activeCombatSnap.explorer.current_hp !== undefined &&
        activeCombatSnap.explorer.current_hp !== null
    );
    const maxHp = Math.max(1, Number(char.max_hp ?? 1));
    const curHp = hasLiveCombatHp
      ? Math.max(0, Number(activeCombatSnap.explorer.current_hp))
      : Math.max(0, Number(char.current_hp ?? 0));
    const combatDefeated = Boolean(
      activeCombatSnap && isPlayCombatDefeatPendingSync(activeCombatSnap)
    );
    const fallen = (hasLiveCombatHp && curHp <= 0) || combatDefeated || isExplorerFallen(char);
    explorerTop = fallen ? "FALLEN" : `HP ${curHp}/${maxHp}`;
    explorerSub = String(char.name || "Explorer").split(/\s+/)[0].slice(0, 10);
    explorerHref = "#explorer/sheet";
    explorerTone = fallen || curHp / maxHp <= 0.25 ? " is-danger" : curHp / maxHp <= 0.5 ? " is-warn" : "";
  }

  let contextLabel = "Wasteland";
  let contextGlyph = "⚑";
  let contextHref = "#wasteland";
  let contextCurrent = false;
  if (isRef) {
    const onPrep =
      activeRoute === "referee" &&
      (activeSubroute === "prep" ||
        activeSubroute === "workshop" ||
        activeSubroute === "artifacts" ||
        activeSubroute === "bestiary");
    contextLabel = onPrep ? "Live" : "Prep";
    contextGlyph = onPrep ? "▣" : "✦";
    contextHref = onPrep ? "#referee/live" : "#referee/prep";
    contextCurrent = activeRoute === "referee";
  } else if (activeCombatSnap && activeRoute !== "combat") {
    contextLabel = "Combat";
    contextGlyph = "⚔";
    contextHref = "#combat";
  } else if (activeRoute === "wasteland") {
    contextLabel = "Haven";
    contextGlyph = "⌂";
    contextHref = "#haven";
    contextCurrent = true;
  } else {
    contextLabel = "Wasteland";
    contextGlyph = "⚑";
    contextHref = "#wasteland";
    contextCurrent = activeRoute === "haven";
  }

  const explorerBtn = el(
    "button",
    {
      type: "button",
      className: `mobile-thumb-btn${explorerTone}${activeRoute === "explorer" ? " is-active" : ""}`,
      dataset: { dockAction: "explorer" },
      "aria-current": activeRoute === "explorer" ? "page" : null,
      "aria-label": `Explorer ${explorerTop}`,
      onClick: () => navigate(explorerHref),
    },
    el("span", { className: "mobile-thumb-top" }, explorerTop),
    el("span", { className: "mobile-thumb-sub" }, explorerSub)
  );

  const paletteBtn = el(
    "button",
    {
      type: "button",
      className: "mobile-thumb-btn",
      dataset: { dockAction: "palette" },
      "aria-label": "Open Command Palette",
      onClick: () => commandPalette?.openCommandPalette?.(),
    },
    el("span", { className: "mobile-thumb-top" }, "⌘K"),
    el("span", { className: "mobile-thumb-sub" }, "Find")
  );

  const diceBtn = el(
    "button",
    {
      type: "button",
      className: "mobile-thumb-btn",
      dataset: { dockAction: "dice" },
      "aria-label": "Toggle Dice Tray",
      onClick: () => openDiceTray(diceTrayEl ? diceTrayEl.hidden : true),
    },
    el("span", { className: "mobile-thumb-top", "aria-hidden": "true" }, "🎲"),
    el("span", { className: "mobile-thumb-sub" }, "Dice")
  );

  const contextBtn = el(
    "button",
    {
      type: "button",
      className: `mobile-thumb-btn${contextCurrent ? " is-active" : ""}`,
      dataset: { dockAction: "context" },
      "aria-label": `Go to ${contextLabel}`,
      onClick: () => navigate(contextHref),
    },
    el("span", { className: "mobile-thumb-top", "aria-hidden": "true" }, contextGlyph),
    el("span", { className: "mobile-thumb-sub" }, contextLabel)
  );

  mobileThumbDockEl.append(explorerBtn, paletteBtn, diceBtn, contextBtn);
}

function syncModeChrome() {
  const isRef = appMode === "referee";
  document.body.dataset.mode = appMode;

  if (playNavGroupEl) playNavGroupEl.hidden = isRef;
  if (refereeNavGroupEl) refereeNavGroupEl.hidden = !isRef;

  if (modeToggleBtnEl) {
    modeToggleBtnEl.textContent = isRef ? "← Play & Explore" : "Referee Tools";
    modeToggleBtnEl.setAttribute("aria-pressed", String(isRef));
    modeToggleBtnEl.classList.toggle("is-referee-mode", isRef);
  }

  if (brandHomeLinkEl) {
    const hasExp = Boolean(activeCharacterSheet?.expedition_state);
    brandHomeLinkEl.setAttribute(
      "href",
      isRef ? "#referee/live" : hasExp ? "#wasteland" : "#haven"
    );
  }

  refreshActiveExplorerHud();
  syncMobileThumbDock();
}

export function setAppMode(nextMode, { navigateToDefault = false } = {}) {
  const normalized = nextMode === "referee" ? "referee" : "play";
  const changed = normalized !== appMode;
  appMode = normalized;
  try {
    localStorage.setItem(APP_MODE_STORAGE_KEY, appMode);
  } catch {
    // ignore storage error
  }
  syncModeChrome();

  if (navigateToDefault) {
    wastelandAudio.playSfx("panel_shift");
    if (appMode === "referee") {
      navigate(lastRefereeHash || "#referee/live");
    } else if (rosterSummaries.length === 0) {
      navigate("#explorer/welcome");
    } else if (lastPlayHash && !lastPlayHash.startsWith("#referee")) {
      navigate(lastPlayHash);
    } else if (activeCharacterSheet?.expedition_state) {
      navigate("#wasteland");
    } else {
      navigate("#haven");
    }
  } else if (changed) {
    wastelandAudio.playSfx("panel_shift");
  }
  return appMode;
}

if (modeToggleBtnEl) {
  modeToggleBtnEl.addEventListener("click", () => {
    setAppMode(appMode === "referee" ? "play" : "referee", {
      navigateToDefault: true,
    });
  });
}

export function setAtmosphericContext({ location = null, watch = null, weather = null, terrain = null, poi = null } = {}) {
  if (location !== null && location !== undefined) {
    const loc = String(location).trim().toLowerCase();
    document.body.dataset.location = loc;
  }
  if (watch !== null && watch !== undefined) {
    const rawWatch = String(watch).trim().toLowerCase();
    let watchSlug = rawWatch;
    if (rawWatch === "1" || rawWatch === "dawn") watchSlug = "dawn";
    else if (rawWatch === "2" || rawWatch === "3" || rawWatch === "4" || rawWatch === "morning" || rawWatch === "midday" || rawWatch === "afternoon") watchSlug = "day";
    else if (rawWatch === "5" || rawWatch === "dusk") watchSlug = "dusk";
    else if (rawWatch === "6" || rawWatch === "night") watchSlug = "night";
    document.body.dataset.watch = watchSlug;
  }
  if (weather !== null && weather !== undefined) {
    document.body.dataset.weather = String(weather).trim().toLowerCase();
  }

  const loc = document.body.dataset.location || "haven";
  const activeWeather = document.body.dataset.weather || "clear_sky";
  const watchNum =
    document.body.dataset.watch === "night"
      ? 6
      : document.body.dataset.watch === "dusk"
        ? 5
        : document.body.dataset.watch === "dawn"
          ? 1
          : 2;

  if (terrain !== null || poi !== null || location !== null || weather !== null) {
    wastelandAudio.setAmbience({
      terrain: terrain || (loc === "haven" ? "haven" : "clear"),
      watch: watchNum,
      poi: poi || (loc === "haven" ? "settlement" : null),
      location: loc,
      weather: activeWeather,
    });
  }
}

/* Return Stack (Subflow Breadcrumbs & Clean Back Navigation) */
let returnContext = null;

try {
  const savedReturn = sessionStorage.getItem(RETURN_CTX_STORAGE_KEY);
  if (savedReturn) {
    const parsed = JSON.parse(savedReturn);
    if (parsed && typeof parsed === "object" && parsed.route) {
      returnContext = parsed;
    }
  }
} catch {
  returnContext = null;
}

function setReturnContext(ctxObj) {
  returnContext = ctxObj && ctxObj.route ? { ...ctxObj } : null;
  try {
    if (returnContext) {
      sessionStorage.setItem(RETURN_CTX_STORAGE_KEY, JSON.stringify(returnContext));
    } else {
      sessionStorage.removeItem(RETURN_CTX_STORAGE_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

export function getReturnContext() {
  return returnContext ? { ...returnContext } : null;
}

export function clearReturnContext() {
  setReturnContext(null);
}

export function navigate(hash) {
  const normalized = String(hash || "#haven").startsWith("#")
    ? String(hash)
    : `#${String(hash)}`;
  if (window.location.hash === normalized) {
    renderRoute();
  } else {
    window.location.hash = normalized;
  }
}

export function returnFromSubflow(fallbackHash = "#haven") {
  const saved = getReturnContext();
  clearReturnContext();
  if (saved?.mode === "referee" || saved?.mode === "play") {
    appMode = saved.mode;
    try {
      localStorage.setItem(APP_MODE_STORAGE_KEY, appMode);
    } catch {
      // ignore
    }
    syncModeChrome();
  }
  navigate(saved?.route || fallbackHash);
}

/* Sound Toggle Wiring */
if (soundToggleBtn) {
  const syncSoundBtn = (enabled, armed = false) => {
    soundToggleBtn.textContent = enabled
      ? armed
        ? "Sound: Armed"
        : "Sound: On"
      : "Sound: Off";
    soundToggleBtn.setAttribute("aria-pressed", String(Boolean(enabled)));
    soundToggleBtn.classList.toggle("is-sound-on", Boolean(enabled));
    soundToggleBtn.classList.toggle("is-sound-armed", Boolean(armed));
  };
  wastelandAudio.onChange(syncSoundBtn);
  syncSoundBtn(wastelandAudio.isEnabled(), wastelandAudio.isArmed());
  soundToggleBtn.addEventListener("click", () => {
    wastelandAudio.toggle();
  });
}

/* Shared Active Explorer (Roster Character) Store */
let rosterSummaries = [];
let activeCharacterSheet = null;
const activeCharListeners = new Set();

export function getRoster() {
  return rosterSummaries;
}

export function getActiveCharacter() {
  return activeCharacterSheet;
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

function openExplorerSwitcherDialog(triggerEl = null) {
  const roster = rosterSummaries || [];
  const activeId = activeCharacterSheet?.id || null;

  const cards = roster.map((c) => {
    const isActive = c.id === activeId;
    const hasExp = Boolean(c.has_expedition);
    const titles = Array.isArray(c.explorer_titles) ? c.explorer_titles : [];
    const topTitle = titles.length > 0 ? titles[titles.length - 1] : null;
    const hpCur = Number(c.current_hp ?? 0);
    const hpMax = Math.max(1, Number(c.max_hp ?? 1));
    const pendingMilestones = computePendingMilestoneCount(c);

    const avatarNode = c.portrait_url
      ? el("img", {
          className: "switcher-avatar-img",
          src: c.portrait_url,
          alt: c.name || "Explorer",
        })
      : el("span", { className: "switcher-avatar-initials" }, getInitials(c.name));

    return el(
      "button",
      {
        type: "button",
        className: `switcher-card${isActive ? " is-active" : ""}`,
        onClick: async () => {
          closeDialog();
          wastelandAudio.playSfx("panel_shift");
          const sheet = await setActiveCharacter(c.id);
          if (sheet) {
            showToast(`Active Explorer: ${sheet.name}`, "gold", 2400);
            if (activeRoute === "explorer" && (activeSubroute === "welcome" || activeSubroute === "roster")) {
              navigate(sheet.expedition_state ? "#wasteland" : "#haven");
            } else if (activeRoute === "haven" && sheet.expedition_state) {
              navigate("#wasteland");
            } else if (activeRoute === "wasteland" && !sheet.expedition_state) {
              navigate("#haven");
            }
          }
        },
      },
      el("div", { className: "switcher-avatar" }, avatarNode),
      el(
        "div",
        { className: "switcher-card-body" },
        el(
          "div",
          { className: "switcher-card-head" },
          el("strong", { className: "switcher-card-name" }, c.name || "Explorer"),
          isActive ? el("span", { className: "badge badge-gold" }, "Active") : null,
          c.has_active_campaign
            ? el(
                "span",
                { className: "badge badge-gold" },
                c.campaign_act ? `Act ${c.campaign_act}` : "In Campaign"
              )
            : null,
          hasExp ? el("span", { className: "badge badge-ok" }, "In Sector") : null
        ),
        el(
          "div",
          { className: "muted switcher-card-sub" },
          `${c.character_type || "Explorer"}${c.base_animal_species ? ` · ${c.base_animal_species}` : ""}${topTitle ? ` · ${topTitle}` : ""}`
        ),
        el(
          "div",
          { className: "card-meta switcher-card-meta" },
          el("span", { className: hpCur <= 0 ? "badge badge-danger" : "badge badge-ok" }, `HP ${hpCur}/${hpMax}`),
          el("span", { className: "badge" }, `AC ${c.armor_class ?? 10}`),
          c.domars !== undefined ? el("span", { className: "badge badge-gold" }, `${c.domars} Domars`) : null,
          c.xp !== undefined ? el("span", { className: "badge" }, `${Number(c.xp).toLocaleString()} XP`) : null,
          c.companion_name ? el("span", { className: "badge badge-barrier" }, `⚙ ${c.companion_name}`) : null,
          pendingMilestones > 0 ? el("span", { className: "badge badge-gold" }, "★ Bonus Ready") : null
        )
      )
    );
  });

  const body = el(
    "div",
    { className: "switcher-dialog-body" },
    roster.length > 0
      ? el("div", { className: "switcher-grid" }, ...cards)
      : el(
          "p",
          { className: "muted" },
          "No explorers saved in your camp roster yet. Roll a new 1978 Gamma World pioneer below."
        ),
    el(
      "div",
      { className: "switcher-dialog-actions" },
      el(
        "button",
        {
          type: "button",
          className: "btn btn-primary",
          onClick: () => {
            closeDialog();
            navigate("#explorer/create");
          },
        },
        "+ Roll New Explorer"
      ),
      el(
        "button",
        {
          type: "button",
          className: "btn btn-secondary",
          onClick: () => {
            closeDialog();
            navigate("#explorer/roster");
          },
        },
        "Open Full Roster"
      )
    )
  );

  openDialog({
    title: "Camp Roster · Switch Explorer",
    subtitle: "Choose who leads your 2471 AD wasteland chronicle",
    content: body,
    trigger: triggerEl,
  });
}

export function refreshActiveExplorerHud(updatedSheet = null) {
  if (updatedSheet && typeof updatedSheet === "object" && updatedSheet.id) {
    activeCharacterSheet = updatedSheet;
  }

  const char = activeCharacterSheet;
  const hasActiveExp = Boolean(char?.expedition_state);

  if (navExpeditionDotEl) {
    navExpeditionDotEl.hidden = !hasActiveExp;
  }

  if (brandHomeLinkEl && appMode === "play") {
    brandHomeLinkEl.setAttribute("href", hasActiveExp ? "#wasteland" : "#haven");
  }

  if (!explorerHudEl) {
    syncMobileThumbDock();
    return;
  }

  if (appMode === "referee") {
    explorerHudEl.hidden = true;
    syncMobileThumbDock();
    return;
  }

  explorerHudEl.hidden = false;
  clearEl(explorerHudEl);

  if (!char || !char.id) {
    const emptyBar = el(
      "div",
      { className: "wrap explorer-hud-inner is-empty" },
      el(
        "div",
        { className: "hud-empty-copy" },
        el("span", { className: "eyebrow hud-empty-eyebrow" }, "Camp Roster"),
        el(
          "span",
          { className: "muted" },
          rosterSummaries.length > 0
            ? "Select an Explorer to enter Haven Outpost and track your wasteland chronicle."
            : "No Explorer in camp yet. Roll your first 1978 Gamma World pioneer to begin."
        )
      ),
      el(
        "div",
        { className: "hud-actions" },
        rosterSummaries.length > 0
          ? el(
              "button",
              {
                type: "button",
                className: "btn btn-primary btn-sm",
                onClick: (e) => openExplorerSwitcherDialog(e.currentTarget),
              },
              "Select Explorer"
            )
          : null,
        el(
          "button",
          {
            type: "button",
            className: rosterSummaries.length > 0 ? "btn btn-secondary btn-sm" : "btn btn-primary btn-sm",
            onClick: () => navigate("#explorer/create"),
          },
          "+ Roll New Explorer"
        )
      )
    );
    explorerHudEl.append(emptyBar);
    syncMobileThumbDock();
    return;
  }

  const activeCombatSnap =
    appMode === "play" && char?.id
      ? getActivePlayCombatSnapshot({ charId: char.id })
      : null;
  const hasLiveCombatHp = Boolean(
    activeCombatSnap &&
      activeCombatSnap.explorer &&
      activeCombatSnap.explorer.current_hp !== undefined &&
      activeCombatSnap.explorer.current_hp !== null
  );
  const useUpdatedSheetHp = Boolean(updatedSheet && activeRoute === "combat");
  const maxHp = Math.max(1, Number(char.max_hp ?? 1));
  const curHp =
    hasLiveCombatHp && !useUpdatedSheetHp
      ? Math.max(0, Number(activeCombatSnap.explorer.current_hp))
      : Math.max(0, Number(char.current_hp ?? 0));
  const hpPct = Math.max(0, Math.min(100, Math.round((curHp / maxHp) * 100)));
  const combatDefeated = Boolean(
    activeCombatSnap && isPlayCombatDefeatPendingSync(activeCombatSnap)
  );
  const fallen =
    (hasLiveCombatHp && curHp <= 0) || combatDefeated || isExplorerFallen(char);
  const hpTone = fallen || hpPct <= 25 ? "hp-danger" : hpPct <= 50 ? "hp-warn" : "hp-ok";

  const titles = Array.isArray(char.explorer_titles) ? char.explorer_titles : [];
  const topTitle = titles.length > 0 ? titles[titles.length - 1] : null;
  const subParts = [char.character_type || "Explorer"];
  if (char.base_animal_species) subParts.push(char.base_animal_species);

  const avatarEl = char.portrait_url
    ? el("img", {
        className: "hud-avatar-img",
        src: char.portrait_url,
        alt: char.name || "Active Explorer",
      })
    : el("span", { className: "hud-avatar-initials" }, getInitials(char.name));

  const identityBtn = el(
    "button",
    {
      type: "button",
      className: `hud-identity${fallen ? " is-fallen" : ""}`,
      title: `Open ${char.name}'s Explorer Sheet`,
      onClick: () => navigate("#explorer/sheet"),
    },
    el("span", { className: "hud-avatar" }, avatarEl),
    el(
      "span",
      { className: "hud-identity-copy" },
      el(
        "span",
        { className: "hud-name-row" },
        el("strong", { className: "hud-name" }, char.name || "Explorer"),
        topTitle ? el("span", { className: "badge badge-gold hud-title-badge" }, topTitle) : null
      ),
      el("span", { className: "hud-subtitle muted" }, subParts.join(" · "))
    )
  );

  const hpWidget = el(
    "div",
    { className: "hud-hp-widget" },
    el(
      "div",
      { className: "hud-hp-head" },
      el("span", { className: `hud-hp-label ${hpTone}` }, fallen ? "FALLEN" : "HP"),
      el("strong", { className: `hud-hp-num ${hpTone}` }, `${curHp}/${maxHp}`)
    ),
    el(
      "div",
      {
        className: "hud-hp-track",
        role: "progressbar",
        "aria-label": "Explorer hit points",
        "aria-valuenow": String(curHp),
        "aria-valuemin": "0",
        "aria-valuemax": String(maxHp),
      },
      el("div", {
        className: `hud-hp-fill ${hpTone}`,
        style: `width: ${hpPct}%;`,
      })
    )
  );

  const pendingMilestones = computePendingMilestoneCount(char);
  const relicCount = countUnidentifiedRelics(char.inventory);
  const hazards = Array.isArray(char.active_hazards) ? char.active_hazards : [];
  const activeHazardCount = hazards.filter(
    (h) => h && String(h.kind || "").toLowerCase() !== "stasis"
  ).length;
  const inStasis = hazards.some((h) => h && String(h.kind || "").toLowerCase() === "stasis");
  const sheetComp = getActiveCompanion(char);
  const liveCombatComp =
    activeCombatSnap &&
    activeCombatSnap.companionRobot &&
    typeof activeCombatSnap.companionRobot === "object"
      ? activeCombatSnap.companionRobot
      : null;
  const comp = liveCombatComp || sheetComp;

  const compCurHp = comp ? getCompanionCurrentHp(comp) : 0;
  const compMaxHp = comp ? getCompanionMaxHp(comp) : 0;
  const companionBadge = comp
    ? el(
        "button",
        {
          type: "button",
          className: `hud-companion-pill${compCurHp <= 0 ? " is-fallen" : ""}`,
          title: `Companion Robot: ${comp.name} · HP ${compCurHp}/${compMaxHp}`,
          onClick: () => navigate("#haven/bays"),
        },
        el("img", {
          className: "hud-companion-img",
          src: resolveCompanionPortraitUrl(comp),
          alt: comp.name || "Companion Robot",
          onError: (ev) => {
            ev.currentTarget.hidden = true;
          },
        }),
        el(
          "span",
          { className: "hud-companion-meta" },
          el("strong", {}, comp.name || "Escort"),
          el("span", {}, `${compCurHp}/${compMaxHp}`)
        )
      )
    : null;

  const alertPills = [];
  if (activeCombatSnap) {
    const combatRound = Math.max(1, Number(activeCombatSnap.meleeRound || 1));
    alertPills.push(
      combatDefeated
        ? renderStatusPill("☠ Defeated · Evacuate", "danger", () => navigate("#combat"))
        : renderStatusPill(`⚔ In Combat · Rd ${combatRound}`, "warn", () => navigate("#combat"))
    );
  }
  if (pendingMilestones > 0) {
    alertPills.push(
      renderStatusPill(
        `★ BONUS READY${pendingMilestones > 1 ? ` (${pendingMilestones})` : ""}`,
        "pulse",
        () => navigate("#explorer/sheet")
      )
    );
  }
  if (relicCount > 0) {
    alertPills.push(
      renderStatusPill(
        `❖ ${relicCount} Relic${relicCount === 1 ? "" : "s"}`,
        "gold",
        () => navigate("#haven/bench")
      )
    );
  }
  if (activeHazardCount > 0) {
    alertPills.push(
      renderStatusPill(
        `☢ ${activeHazardCount} Hazard${activeHazardCount === 1 ? "" : "s"}`,
        "danger",
        () => navigate("#haven/bays")
      )
    );
  } else if (inStasis) {
    alertPills.push(
      renderStatusPill("Stasis", "barrier", () => navigate("#haven/bays"))
    );
  }
  if (hasActiveExp && activeRoute !== "wasteland") {
    alertPills.push(
      renderStatusPill(
        `⚑ ${char.expedition_state?.sector_name || "In Sector"}`,
        "ok",
        () => navigate("#wasteland")
      )
    );
  }

  const hudInner = el(
    "div",
    { className: "wrap explorer-hud-inner" },
    identityBtn,
    el(
      "div",
      { className: "hud-vitals" },
      hpWidget,
      el(
        "div",
        { className: "hud-stat-chips" },
        el("span", { className: "badge" }, `AC ${char.armor_class ?? 10}`),
        el("span", { className: "badge badge-gold" }, `${Number(char.domars ?? 0).toLocaleString()} Domars`),
        el("span", { className: "badge" }, `${Number(char.xp ?? 0).toLocaleString()} XP`)
      )
    ),
    el(
      "div",
      { className: "hud-right" },
      companionBadge,
      alertPills.length > 0 ? el("div", { className: "hud-alerts" }, ...alertPills) : null,
      el(
        "button",
        {
          type: "button",
          className: "btn btn-secondary btn-sm hud-switch-btn",
          onClick: (e) => openExplorerSwitcherDialog(e.currentTarget),
        },
        "Switch / New"
      )
    )
  );

  explorerHudEl.append(hudInner);
  syncMobileThumbDock();
}

export const refreshCharacterSelect = refreshActiveExplorerHud;

export async function refreshRoster() {
  try {
    const list = await apiJson("/api/characters");
    rosterSummaries = Array.isArray(list) ? list : [];
    if (
      activeCharacterSheet &&
      !rosterSummaries.some((c) => c.id === activeCharacterSheet.id)
    ) {
      activeCharacterSheet = null;
    }
    refreshActiveExplorerHud();
    notifyActiveCharListeners();
  } catch {
    rosterSummaries = [];
  }
  return rosterSummaries;
}

export async function setActiveCharacter(charOrId) {
  if (!charOrId) {
    activeCharacterSheet = null;
    try {
      localStorage.removeItem(ACTIVE_EXPLORER_STORAGE_KEY);
    } catch {
      // ignore
    }
    refreshActiveExplorerHud();
    notifyActiveCharListeners();
    return null;
  }
  if (typeof charOrId === "object" && charOrId.id) {
    activeCharacterSheet = charOrId;
    try {
      localStorage.setItem(ACTIVE_EXPLORER_STORAGE_KEY, String(charOrId.id));
    } catch {
      // ignore
    }
    refreshActiveExplorerHud();
    notifyActiveCharListeners();
    return charOrId;
  }
  try {
    const sheet = await apiJson(`/api/characters/${encodeURIComponent(charOrId)}`);
    activeCharacterSheet = sheet;
    try {
      localStorage.setItem(ACTIVE_EXPLORER_STORAGE_KEY, String(sheet.id));
    } catch {
      // ignore
    }
    refreshActiveExplorerHud();
    notifyActiveCharListeners();
    return sheet;
  } catch {
    activeCharacterSheet = null;
    refreshActiveExplorerHud();
    notifyActiveCharListeners();
    return null;
  }
}

export async function updateCharacterById(charId, patch) {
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

export async function updateActiveCharacter(patch) {
  if (!activeCharacterSheet || !activeCharacterSheet.id) {
    throw new Error("No active character selected.");
  }
  return updateCharacterById(activeCharacterSheet.id, patch);
}

export function onActiveCharacterChange(fn) {
  activeCharListeners.add(fn);
  return () => activeCharListeners.delete(fn);
}

/* Pending Combat Arena Launch Handoff */
let pendingCombatLaunch = null;

export function launchCombat({
  creatureSlug,
  customCreature = null,
  wild = false,
  individuals = null,
  fromExpedition = false,
  expeditionSector = null,
  expeditionContext = null,
  encounterKey = "",
  returnRoute = null,
  returnLabel = null,
  mode = null,
} = {}) {
  if (!creatureSlug) {
    return;
  }
  const resolvedMode = mode || (fromExpedition ? "play" : appMode);
  const resolvedReturnRoute =
    returnRoute ||
    (fromExpedition
      ? "#wasteland"
      : resolvedMode === "referee"
        ? window.location.hash || "#referee/live"
        : window.location.hash || "#haven");
  const resolvedReturnLabel =
    returnLabel ||
    (fromExpedition
      ? "Return to Wasteland Expedition"
      : resolvedMode === "referee"
        ? "Return to Referee Table"
        : "Return to Haven Outpost");

  setReturnContext({
    route: resolvedReturnRoute,
    label: resolvedReturnLabel,
    mode: resolvedMode,
  });

  const resolvedEncounterKey =
    encounterKey ||
    buildCombatEncounterKey({
      charId: activeCharacterSheet?.id || "",
      expeditionId:
        expeditionContext?.expedition_id ||
        activeCharacterSheet?.expedition_state?.expedition_id ||
        "",
      encounterId:
        expeditionContext?.encounter_id ||
        activeCharacterSheet?.expedition_state?.pending_event?.id ||
        "",
      sectorName:
        expeditionContext?.sector_name ||
        expeditionSector ||
        activeCharacterSheet?.expedition_state?.sector_name ||
        "",
      q:
        expeditionContext?.q !== undefined && expeditionContext?.q !== null
          ? expeditionContext.q
          : activeCharacterSheet?.expedition_state?.current_q,
      r:
        expeditionContext?.r !== undefined && expeditionContext?.r !== null
          ? expeditionContext.r
          : activeCharacterSheet?.expedition_state?.current_r,
      creatureSlug,
      encounterType: expeditionContext?.encounter_type || "",
    });

  pendingCombatLaunch = {
    creatureSlug: String(creatureSlug),
    customCreature:
      customCreature && typeof customCreature === "object"
        ? { ...customCreature }
        : null,
    wild: Boolean(wild),
    fromExpedition: Boolean(fromExpedition),
    expeditionSector: expeditionSector ? String(expeditionSector) : null,
    expeditionContext: expeditionContext ? { ...expeditionContext } : null,
    encounterKey: resolvedEncounterKey,
    returnRoute: resolvedReturnRoute,
    returnLabel: resolvedReturnLabel,
    mode: resolvedMode,
    individuals:
      Array.isArray(individuals) && individuals.length > 0
        ? individuals.map((ind, idx) => ({
            index: Number(ind.index ?? idx + 1),
            hp: Math.max(1, Number(ind.hp ?? ind.max_hp ?? 1)),
            rolls: Array.isArray(ind.rolls) ? [...ind.rolls] : [],
          }))
        : null,
  };

  if (resolvedMode !== appMode) {
    setAppMode(resolvedMode);
  }
  closeDialog();
  navigate("#combat");
}

export function consumePendingCombat() {
  const next = pendingCombatLaunch;
  pendingCombatLaunch = null;
  return next;
}

export const consumePendingCombatLaunch = consumePendingCombat;

/* Pending Artifact Lab Launch Handoff */
let pendingArtifactLabLaunch = null;

export function launchArtifactLab({
  item = null,
  salvage = null,
  condition = null,
  cloaked = true,
  examinerCharId = null,
  inventoryIndex = null,
  relicName = null,
  returnRoute = null,
  returnLabel = null,
  mode = null,
  clearCombat = true,
  targetHash = null,
} = {}) {
  const currentHash = window.location.hash || "#haven";
  const resolvedMode = mode || appMode;

  // Prevent stale finished combat snapshots from persisting when leaving combat for Artifact Bench,
  // while never wiping any unresolved active Play Mode fight (or another explorer's snapshot).
  if (clearCombat) {
    if (resolvedMode === "referee") {
      clearRefereeCombatSnapshot();
    } else {
      clearFinishedPlayCombatSnapshotForChar(
        activeCharacterSheet?.id || examinerCharId || null
      );
    }
  }
  const inferredReturnRoute =
    returnRoute ||
    (activeRoute === "combat"
      ? getReturnContext()?.route || (activeCharacterSheet?.expedition_state ? "#wasteland" : "#haven")
      : currentHash);
  const inferredReturnLabel =
    returnLabel ||
    (inferredReturnRoute.startsWith("#wasteland") || inferredReturnRoute.startsWith("#expedition")
      ? "Return to Wasteland Expedition"
      : inferredReturnRoute.startsWith("#referee")
        ? "Return to Referee Table"
        : inferredReturnRoute.startsWith("#explorer")
          ? "Return to Explorer Sheet"
          : "Return to Haven Outpost");

  setReturnContext({
    route: inferredReturnRoute,
    label: inferredReturnLabel,
    mode: resolvedMode,
  });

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
    returnRoute: inferredReturnRoute,
    returnLabel: inferredReturnLabel,
    mode: resolvedMode,
  };

  if (resolvedMode !== appMode) {
    setAppMode(resolvedMode);
  }
  closeDialog();
  navigate(targetHash || "#artifact-lab");
}

export function consumePendingArtifactLab() {
  const next = pendingArtifactLabLaunch;
  pendingArtifactLabLaunch = null;
  return next;
}

export const consumePendingArtifactLaunch = consumePendingArtifactLab;

/* Dice Tray Controller */
const diceToggleBtn = document.getElementById("dice-tray-toggle");
const diceTrayEl = document.getElementById("dice-tray");
const diceFormEl = document.getElementById("dice-form");
const diceInputEl = document.getElementById("dice-expression");
const diceOutputEl = document.getElementById("dice-output");

export function openDiceTray(open = true) {
  if (!diceTrayEl || !diceToggleBtn) return;
  const shouldOpen = Boolean(open);
  diceTrayEl.hidden = !shouldOpen;
  diceToggleBtn.setAttribute("aria-expanded", String(shouldOpen));
  if (shouldOpen && diceInputEl) {
    diceInputEl.focus();
  }
}

diceToggleBtn.addEventListener("click", () => {
  openDiceTray(diceTrayEl.hidden);
});

async function runDiceRoll(expression) {
  const trimmed = expression.trim();
  if (!trimmed) {
    return;
  }
  clearEl(diceOutputEl);
  diceOutputEl.append(el("span", { className: "muted" }, "Rolling…"));
  try {
    wastelandAudio.playSfx("dice_clack");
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

/* Shared Context Passed to Modules */
const appContext = {
  el,
  clearEl,
  apiJson,
  api: apiJson,
  openDialog,
  openModal: openDialog,
  closeDialog,
  closeModal: closeDialog,
  openDiceTray,
  runDiceRoll,
  openCommandPalette: () => commandPalette?.openCommandPalette?.(),
  openHotkeysCheatSheet: () => commandPalette?.openHotkeysCheatSheet?.(),
  navigate,
  getAppMode,
  setAppMode,
  getReturnContext,
  clearReturnContext,
  returnFromSubflow,
  getRoster,
  refreshRoster,
  getActiveCharacter,
  setActiveCharacter,
  updateActiveCharacter,
  updateCharacterById,
  onActiveCharacterChange,
  refreshCharacterSelect: refreshActiveExplorerHud,
  refreshActiveExplorerHud,
  launchCombat,
  consumePendingCombat,
  consumePendingCombatLaunch: consumePendingCombat,
  getActivePlayCombatSnapshot,
  buildCombatEncounterKey,
  launchArtifactLab,
  consumePendingArtifactLab,
  consumePendingArtifactLaunch: consumePendingArtifactLab,
  setAtmosphericContext,
  audio: wastelandAudio,
  showToast,
  subModules: {
    bestiary: bestiaryModule,
    workshop: workshopModule,
    artifactLab: artifactLabModule,
    combat: combatModule,
    characters: charactersModule,
    expedition: expeditionModule,
    world: worldModule,
    referee: refereeModule,
  },
};

commandPalette = initCommandPaletteAndHotkeys(appContext);

if (commandPaletteBtnEl) {
  commandPaletteBtnEl.addEventListener("click", () => {
    commandPalette.openCommandPalette();
  });
}

/* Legacy Module Hero Decoration (preserves art on existing modules) */
const MODULE_HERO_ART = {
  bestiary: {
    src: "/assets/images/ui/web/bestiary-hero.webp",
    alt: "Wasteland beast illustration",
    objectPosition: "center 8%",
  },
  explorer: {
    src: "/assets/images/ui/web/characters-hero.webp",
    alt: "Wasteland explorer riding across the ruins",
    objectPosition: "center 6%",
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
  wasteland: {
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

/* Deep-Link Hash Router */
function getDefaultLandingRoute() {
  if (appMode === "referee") {
    return { route: "referee", subroute: "live", mode: "referee" };
  }
  if (rosterSummaries.length === 0) {
    return { route: "explorer", subroute: "welcome", mode: "play" };
  }
  if (activeCharacterSheet?.expedition_state) {
    return { route: "wasteland", subroute: "", mode: "play" };
  }
  return { route: "haven", subroute: "", mode: "play" };
}

function parseRouteFromHash() {
  const raw = window.location.hash.replace(/^#\/?/, "").trim().toLowerCase();
  if (!raw) {
    return getDefaultLandingRoute();
  }
  const parts = raw.split("/").filter(Boolean);
  const head = parts[0] || "";
  const sub = parts[1] || "";

  switch (head) {
    case "haven":
      return { route: "haven", subroute: sub, mode: "play" };
    case "wasteland":
    case "expedition":
      return { route: "wasteland", subroute: sub, mode: "play" };
    case "explorer":
    case "characters":
      return { route: "explorer", subroute: sub, mode: "play" };
    case "world":
      return { route: "world", subroute: sub, mode: "play" };
    case "combat":
      return {
        route: "combat",
        subroute: sub,
        mode: pendingCombatLaunch?.mode || appMode,
      };
    case "artifact-lab":
      return {
        route: "artifact-lab",
        subroute: sub,
        mode: pendingArtifactLabLaunch?.mode || appMode,
      };
    case "referee":
      return { route: "referee", subroute: sub || "live", mode: "referee" };
    case "bestiary":
      return { route: "referee", subroute: "bestiary", mode: "referee" };
    case "workshop":
      return { route: "referee", subroute: "workshop", mode: "referee" };
    default:
      return getDefaultLandingRoute();
  }
}

function updateActiveNavLinks(route, subroute) {
  const navLinks = Array.from(document.querySelectorAll(".nav-tab[data-route]"));
  for (const link of navLinks) {
    const linkRoute = link.dataset.route;
    const linkSub = link.dataset.subroute || "";
    let isCurrent = false;
    if (linkRoute === "referee" && route === "referee") {
      if (linkSub === "prep") {
        isCurrent = subroute === "prep" || subroute === "workshop" || subroute === "artifacts";
      } else if (linkSub === "live") {
        isCurrent = subroute === "live" || subroute === "bestiary" || subroute === "combat" || subroute === "";
      }
    } else {
      isCurrent = linkRoute === route;
    }

    if (isCurrent) {
      link.setAttribute("aria-current", "page");
    } else {
      link.removeAttribute("aria-current");
    }
  }
}

let renderSeq = 0;

async function renderRoute() {
  const seq = ++renderSeq;
  const parsed = parseRouteFromHash();

  if (parsed.mode !== appMode) {
    appMode = parsed.mode;
    try {
      localStorage.setItem(APP_MODE_STORAGE_KEY, appMode);
    } catch {
      // ignore
    }
  }
  syncModeChrome();

  const currentHash = window.location.hash || `#${parsed.route}${parsed.subroute ? `/${parsed.subroute}` : ""}`;
  if (appMode === "referee") {
    lastRefereeHash = currentHash.startsWith("#referee") ? currentHash : "#referee/live";
  } else if (parsed.route === "haven" || parsed.route === "wasteland" || parsed.route === "explorer" || parsed.route === "world") {
    lastPlayHash = currentHash;
  }

  // Update ambient location baseline before mounting module
  if (parsed.route === "referee") {
    setAtmosphericContext({ location: "referee", watch: "day", weather: "clear_sky" });
  } else if (parsed.route === "haven") {
    setAtmosphericContext({
      location: "haven",
      watch: "day",
      terrain: "haven",
      poi: "settlement",
      weather: "clear_sky",
    });
  } else if (parsed.route === "combat") {
    setAtmosphericContext({ location: "combat" });
  } else if (parsed.route === "wasteland") {
    setAtmosphericContext({ location: "wasteland" });
  } else {
    setAtmosphericContext({ location: "haven", weather: "clear_sky" });
  }

  let nextModule = null;
  let heroArtKey = parsed.route;

  if (parsed.route === "haven") {
    nextModule = await resolveHavenModule();
    if (seq !== renderSeq) return;
  } else if (
    parsed.route === "referee" &&
    !refereeModule.supportsSubroutes &&
    (parsed.subroute === "bestiary" ||
      parsed.subroute === "workshop" ||
      parsed.subroute === "artifacts" ||
      parsed.subroute === "combat")
  ) {
    // Graceful pre-Wave-2 support for Referee sub-tools
    const mapSub = {
      bestiary: bestiaryModule,
      workshop: workshopModule,
      artifacts: artifactLabModule,
      combat: combatModule,
    };
    nextModule = mapSub[parsed.subroute] || refereeModule;
    heroArtKey = parsed.subroute === "artifacts" ? "artifact-lab" : parsed.subroute;
  } else {
    nextModule = modules.get(parsed.route) || expeditionModule;
  }

  if (activeModule && typeof activeModule.unmount === "function") {
    activeModule.unmount();
  }

  activeRoute = parsed.route;
  activeSubroute = parsed.subroute;
  activeModule = nextModule;

  updateActiveNavLinks(activeRoute, activeSubroute);
  refreshActiveExplorerHud();

  document.title = `Gamma World · ${activeModule.title || "Field Companion"}`;
  clearEl(moduleRoot);

  const mountCtx = {
    ...appContext,
    route: activeRoute,
    subroute: activeSubroute,
    rawHash: window.location.hash,
    mode: appMode,
  };

  await activeModule.mount(moduleRoot, mountCtx);
  if (seq !== renderSeq) return;
  decorateModuleHero(heroArtKey);
}

window.addEventListener("hashchange", renderRoute);

/* Smart Startup Explorer Selection */
function pickStartupExplorer(list) {
  if (!Array.isArray(list) || list.length === 0) return null;

  try {
    const savedId = localStorage.getItem(ACTIVE_EXPLORER_STORAGE_KEY);
    if (savedId) {
      const savedMatch = list.find((c) => c.id === savedId);
      if (savedMatch) return savedMatch;
    }
  } catch {
    // ignore storage errors
  }

  const withExpedition = list.find((c) => Boolean(c.has_expedition));
  if (withExpedition) return withExpedition;

  let best = list[0];
  let bestXp = Number(best?.xp ?? 0);
  for (const item of list) {
    const xpVal = Number(item?.xp ?? 0);
    if (xpVal > bestXp) {
      best = item;
      bestXp = xpVal;
    }
  }
  return best;
}

/* Footer health status */
async function loadHealthStatus() {
  const statusEl = document.getElementById("footer-status");
  if (!statusEl) return;
  try {
    const health = await apiJson("/api/health");
    statusEl.textContent = `v${health.version} · ${health.creature_count} creatures · ${health.loaded_datasets.length} datasets loaded`;
  } catch {
    statusEl.textContent = "Server offline";
  }
}

loadHealthStatus();
refreshRoster()
  .then(async (list) => {
    if (!activeCharacterSheet && Array.isArray(list) && list.length > 0) {
      const chosen = pickStartupExplorer(list);
      if (chosen && chosen.id) {
        await setActiveCharacter(chosen.id);
      }
    }
  })
  .finally(() => {
    // If booted with empty hash in Play mode and 0 explorers, set clean welcome hash
    if (!window.location.hash && appMode === "play") {
      if (rosterSummaries.length === 0) {
        window.history.replaceState(null, "", "#explorer/welcome");
      } else if (activeCharacterSheet?.expedition_state) {
        window.history.replaceState(null, "", "#wasteland");
      } else {
        window.history.replaceState(null, "", "#haven");
      }
    }
    syncModeChrome();
    renderRoute();
  });
