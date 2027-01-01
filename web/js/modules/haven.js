/**
 * Gamma World 1st Edition Companion — Haven Outpost Hub Module.
 *
 * Always-home frontier sanctuary with Homecoming Debrief, Pre-Departure Readiness,
 * Cantina & Rumors, Quartermaster & Market, Embedded Artifact Bench,
 * Med-Bay & Robot Bay, and the 8-Sector Deploy Gate.
 *
 * Strictly zero-CDN, zero-innerHTML, and never passes null to native append().
 */

import {
  buildActiveGoalTracker,
  buildItemIcon,
  buildNpcAvatar,
  clearEl,
  computePendingMilestoneCount,
  countUnidentifiedRelics,
  el,
  formatItemShotsLabel,
  getActiveCompanion,
  getCompanionCurrentHp,
  getCompanionDegradationTier,
  getCompanionMaxHp,
  isCompanionDestroyed,
  isExplorerFallen,
  isUnidentifiedRelicName,
  parseConditionFromNotes,
  renderSceneBanner,
  renderStatusPill,
  resolveCompanionPortraitUrl,
  showToast,
} from "/web/js/ui_shared.js?v=20";
import {
  renderHavenTradingPostPanel,
  renderInlineArtifactExaminer,
} from "/web/js/modules/artifact_lab.js?v=20";
import {
  clearPlayCombatSnapshotForChar,
  getActivePlayCombatSnapshot,
} from "/web/js/modules/combat.js?v=20";
import {
  hasActiveSoloCampaign,
  renderCampaignControlCard,
  renderCampaignSpinePanel,
  renderFactionClocksPanel,
  renderHavenUpgradesDrawer,
} from "/web/js/modules/campaign_ui.js?v=20";
import {
  renderCompanionBondPanel,
  renderLogisticsReloadPanel,
} from "/web/js/modules/logistics_ui.js?v=20";
import {
  renderDeployGateVehicleStrip,
  renderHavenMotorPoolPanel,
} from "/web/js/modules/motor_pool_ui.js?v=20";
import {
  buildNemesisSectorPill,
  renderNemesesWantedBoard,
  renderRedSirenAndSiegeConsole,
} from "/web/js/modules/haven_siege_ui.js?v=20";
import {
  renderRescueBeaconsBanner,
  renderSharedHavenLockerPanel,
} from "/web/js/modules/shared_haven_ui.js?v=20";
import { renderFieldGearConsole } from "/web/js/modules/field_gear_ui.js?v=20";

const VALID_TABS = new Set(["cantina", "market", "bench", "bays", "gate"]);
const SELECTED_SECTOR_STORAGE_KEY = "gw_selected_sector_v1";

const COG_NPC_PROFILE = {
  name: "Cog",
  role: "Robot Bay Tinker",
  portrait_url: "/assets/images/npcs/cog.webp",
  glyph: "⚙",
};

const COMPANION_TIER_META = [
  {
    id: "utility",
    label: "Field Utility",
    hint: "AC 3 · Claw & Vibrosaw",
    imageUrl: "/assets/images/robots/companion-utility.webp",
  },
  {
    id: "medical_recon",
    label: "Medical & Recon",
    hint: "AC 3 · 1d6 Patch & Sensors",
    imageUrl: "/assets/images/robots/companion-medical-recon.webp",
  },
  {
    id: "security",
    label: "Security Escort",
    hint: "AC 2 · Energy Screen & Laser",
    imageUrl: "/assets/images/robots/companion-security.webp",
  },
];

const COMPANION_TIER_LABELS = {
  utility: "Field Utility",
  medical_recon: "Medical & Recon",
  security: "Security Escort",
};

const COMPANION_FEATURE_LABELS = {
  sensor_targeting: "Sensor Targeting (+1 Hit)",
  medical_patch: "Medical Patch (1d6)",
  frontline_guard: "Frontline Guard",
  mental_poison_immune: "Mental/Poison Immune",
  energy_screen: "Energy Screen",
};

const OUTFITTER_TABS = [
  { key: "primitive_weapons", label: "Primitive Weapons", isArmor: false },
  { key: "primitive_armors", label: "Armor & Shield", isArmor: true, includeShield: true },
  { key: "artifact_weapons", label: "Ancient Weapons", isArmor: false },
  { key: "artifact_armors", label: "Ancient Armor", isArmor: true },
];

let cachedOutfitter = null;

function playSfx(ctx, cue) {
  try {
    if (ctx?.audio && typeof ctx.audio.playSfx === "function") {
      ctx.audio.playSfx(cue);
    }
  } catch {
    // ignore audio errors
  }
}

function fmtNum(val) {
  return Math.max(0, Math.floor(Number(val || 0))).toLocaleString("en-US");
}

function formatPriceWithDiscount(cost, baseCost) {
  const eff = Math.max(0, Number(cost ?? 0));
  const hasBase = baseCost !== undefined && baseCost !== null && Number.isFinite(Number(baseCost));
  const base = hasBase ? Math.max(0, Number(baseCost)) : eff;
  const discounted = hasBase && base > eff;
  if (eff === 0 && discounted) {
    return { text: `Free (was ${base}D)`, eff, base, discounted: true, free: true };
  }
  if (eff === 0) {
    return { text: "Free", eff, base, discounted: false, free: true };
  }
  if (discounted) {
    return { text: `${eff}D (was ${base}D)`, eff, base, discounted: true, free: false };
  }
  return { text: `${eff}D`, eff, base, discounted: false, free: false };
}

function formatDebriefItemText(entry, fallback = "") {
  if (typeof entry === "string") return entry.trim();
  if (!entry || typeof entry !== "object") return fallback;
  if (entry.summary && typeof entry.summary === "string") return entry.summary.trim();
  if (entry.detail && entry.headline) return `${entry.headline}: ${entry.detail}`.trim();
  if (entry.headline) return String(entry.headline).trim();
  if (entry.label) {
    const parts = [String(entry.label).trim()];
    if (entry.delta !== undefined && entry.delta !== null) {
      const d = Number(entry.delta);
      parts.push(`${d >= 0 ? "+" : ""}${d}`);
    }
    if (entry.new_segments !== undefined && entry.max_segments !== undefined) {
      parts.push(`(${entry.new_segments}/${entry.max_segments})`);
    }
    return parts.join(" ");
  }
  if (entry.name) return String(entry.name).trim();
  return fallback;
}

function normalizeName(str) {
  return String(str || "").trim().toLowerCase();
}

function slugifyName(str) {
  return normalizeName(str)
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

function stripParens(str) {
  return normalizeName(str).replace(/\s*\([^)]*\)/g, "").trim();
}

function countOwnedItem(inventory, targetName) {
  const needle = normalizeName(targetName);
  if (!needle || !Array.isArray(inventory)) return 0;
  let total = 0;
  for (const item of inventory) {
    if (!item || typeof item !== "object") continue;
    if (normalizeName(item.name) === needle) {
      total += Math.max(0, Number(item.quantity || 0));
    }
  }
  return total;
}

function hasMediKitInPack(inventory) {
  return (
    countOwnedItem(inventory, "Medi-Kit") > 0 ||
    countOwnedItem(inventory, "Medikit") > 0 ||
    countOwnedItem(inventory, "Medical Kit") > 0
  );
}

function matchEquippableCatalogEntry(catalog, itemName) {
  if (!catalog || !itemName) return null;
  const target = normalizeName(itemName);
  if (!target || isUnidentifiedRelicName(target)) return null;
  const slugTarget = slugifyName(target);

  if (
    catalog.shield &&
    (target === "shield" || target === "wooden shield" || target === "metal shield")
  ) {
    return { kind: "shield", item: catalog.shield };
  }

  for (const group of ["primitive_weapons", "artifact_weapons"]) {
    const list = Array.isArray(catalog[group]) ? catalog[group] : [];
    for (const entry of list) {
      const idLow = normalizeName(entry.id);
      const nameLow = normalizeName(entry.name);
      const baseLow = stripParens(entry.name);
      if (
        target === idLow ||
        target === nameLow ||
        target === baseLow ||
        slugTarget === idLow
      ) {
        return { kind: "weapon", item: entry };
      }
    }
  }

  for (const group of ["primitive_armors", "artifact_armors"]) {
    const list = Array.isArray(catalog[group]) ? catalog[group] : [];
    for (const entry of list) {
      const idLow = normalizeName(entry.id);
      const nameLow = normalizeName(entry.name);
      const baseLow = stripParens(entry.name);
      if (
        target === idLow ||
        target === nameLow ||
        target === baseLow ||
        slugTarget === idLow
      ) {
        return { kind: "armor", item: entry };
      }
    }
  }

  if (target === "armor") {
    const sheath = (catalog.primitive_armors || []).find(
      (a) => normalizeName(a.id) === "sheath-metal-armor"
    );
    if (sheath) return { kind: "armor", item: sheath };
  }
  return null;
}

function getCompanionScreenMaxHp(comp) {
  const rawMax = Number(comp?.energy_screen_max_hp ?? 0);
  const rawCur = Number(comp?.energy_screen_hp ?? 0);
  return Math.max(0, rawMax || rawCur);
}

function getCompanionScreenHp(comp) {
  return Math.max(0, Number(comp?.energy_screen_hp ?? 0));
}

function getCompanionFeatures(comp) {
  if (Array.isArray(comp?.feature_labels) && comp.feature_labels.length > 0) {
    return comp.feature_labels.map((x) => String(x)).filter(Boolean);
  }
  if (Array.isArray(comp?.features) && comp.features.length > 0) {
    return comp.features
      .map((f) => COMPANION_FEATURE_LABELS[f] || String(f).replace(/_/g, " "))
      .filter(Boolean);
  }
  return [];
}

function buildProgressBar({ label, current, max, variant = "chassis", unit = "HP" }) {
  const safeMax = Math.max(1, Number(max || 1));
  const safeCur = Math.max(0, Number(current || 0));
  const pct = Math.max(0, Math.min(100, Math.round((safeCur / safeMax) * 100)));
  let fillTone = "hp-ok";
  if (variant === "screen") {
    fillTone = "is-screen";
  } else if (safeCur <= 0 || pct <= 25) {
    fillTone = "hp-danger";
  } else if (pct <= 50) {
    fillTone = "hp-warn";
  }

  return el(
    "div",
    { className: "companion-meter-block" },
    el(
      "div",
      { className: "companion-meter-head" },
      el("span", { className: "companion-meter-label" }, label),
      el(
        "strong",
        { className: `companion-meter-val ${fillTone}` },
        `${safeCur} / ${safeMax}${unit ? ` ${unit}` : ""}`
      )
    ),
    el(
      "div",
      {
        className: "companion-hp-track",
        role: "progressbar",
        "aria-label": label,
        "aria-valuenow": String(safeCur),
        "aria-valuemin": "0",
        "aria-valuemax": String(safeMax),
      },
      el("div", {
        className: `companion-hp-fill ${fillTone}`,
        style: `width: ${pct}%;`,
      })
    )
  );
}

function difficultyBadgeClass(diff) {
  const d = normalizeName(diff);
  if (d === "deadzone") return "badge badge-danger";
  if (d === "hazardous") return "badge badge-gold";
  return "badge badge-ok";
}

function getSectorCompletionBadge(completedSectors, sector) {
  const list = Array.isArray(completedSectors) ? completedSectors : [];
  const secId = normalizeName(sector?.id);
  const secName = normalizeName(sector?.name);
  let hasVault = false;
  let hasRun = false;

  for (const entry of list) {
    if (!entry || typeof entry !== "object") continue;
    const eId = normalizeName(entry.sector_id);
    const eName = normalizeName(entry.sector_name);
    if ((secId && eId === secId) || (secName && eName === secName)) {
      hasRun = true;
      if (entry.objective_completed || entry.outcome === "vault_victory") {
        hasVault = true;
      }
    }
  }

  if (hasVault) {
    return el("span", { className: "badge badge-gold" }, "★ Vault Breached");
  }
  if (hasRun) {
    return el("span", { className: "badge badge-ok" }, "⚑ Charted");
  }
  return null;
}

function findNpcByShortId(npcs, shortId) {
  if (!Array.isArray(npcs)) return null;
  const target = normalizeName(shortId);
  return (
    npcs.find(
      (n) =>
        normalizeName(n.short_id) === target ||
        normalizeName(n.id).includes(target)
    ) || null
  );
}

export async function mountHaven(container, ctx) {
  if (ctx.setAtmosphericContext) {
    ctx.setAtmosphericContext({
      location: "haven",
      watch: "day",
      terrain: "haven",
      poi: "settlement",
    });
  }

  let char = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
  if (!char || !char.id) {
    if (ctx.navigate) {
      ctx.navigate("#explorer/welcome");
    } else {
      window.location.hash = "#explorer/welcome";
    }
    return;
  }

  const initialSub = normalizeName(ctx.subroute);
  const state = {
    charId: char.id,
    loadedCharId: null,
    loadSeq: 0,
    char,
    activeTab: VALID_TABS.has(initialSub) ? initialSub : "cantina",
    haven: null,
    codex: null,
    outfitter: cachedOutfitter,
    outfitterTab: "primitive_weapons",
    outfitterOpen: null,
    tradingPostOpen: false,
    practiceBenchOpen: false,
    benchRelicIndex: null,
    selectedSectorId: "",
    selectedCompanionTier: "random",
    companionCallsign: "",
    confirmReleaseCompanion: false,
    upgradesOpen: false,
    clocksOpen: false,
    nemesesOpen: false,
    spineOpen: null,
    dialogueCard: null, // { speaker, portrait_url, glyph, quote, summary, unlocked_lore }
    busy: false,
    errorBanner: "",
  };

  try {
    const savedSec = sessionStorage.getItem(SELECTED_SECTOR_STORAGE_KEY);
    if (savedSec) {
      state.selectedSectorId = savedSec;
    }
  } catch {
    // ignore storage errors
  }

  const chromeSlot = el("div", { className: "haven-stage" });
  const districtSlot = el("div", { className: "haven-stage" });
  const rootStage = el("div", { className: "haven-stage" }, chromeSlot, districtSlot);
  clearEl(container);
  container.append(rootStage);

  let isMounted = true;
  let activeBenchHandle = null;

  function teardownBenchHandle() {
    if (activeBenchHandle && typeof activeBenchHandle.destroy === "function") {
      try {
        activeBenchHandle.destroy();
      } catch {
        // ignore cleanup error
      }
    }
    activeBenchHandle = null;
  }

  function guardActionChar() {
    const activeId = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
    const actionCharId = state.loadedCharId;
    if (!actionCharId || !activeId || actionCharId !== activeId) {
      if (activeId && isMounted) {
        showToast("Active explorer changed — reloading Haven Outpost.", "warn", 2600);
        loadHaven(activeId);
      }
      return null;
    }
    return actionCharId;
  }

  async function loadHaven(charId = state.charId) {
    const seq = ++state.loadSeq;
    const targetCharId = charId || (ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null);
    if (!targetCharId) return;

    state.charId = targetCharId;
    state.loadedCharId = null;
    teardownBenchHandle();
    clearEl(chromeSlot);
    clearEl(districtSlot);
    chromeSlot.append(
      el(
        "section",
        { className: "panel" },
        el("p", { className: "muted" }, "Opening Haven Outpost gates…")
      )
    );

    try {
      const charIdEnc = encodeURIComponent(targetCharId);
      const [freshChar, havenRes, codexRes, outfitterRes] = await Promise.all([
        ctx.apiJson(`/api/characters/${charIdEnc}`).catch(() => state.char),
        ctx.apiJson(`/api/expedition/${charIdEnc}/haven`),
        ctx.apiJson(`/api/world/codex?char_id=${charIdEnc}`).catch(() => null),
        cachedOutfitter
          ? Promise.resolve(cachedOutfitter)
          : ctx.apiJson("/api/combat/outfitter").catch(() => null),
      ]);

      const activeIdNow = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
      if (!isMounted || seq !== state.loadSeq || (activeIdNow && targetCharId !== activeIdNow)) {
        return;
      }

      state.loadedCharId = targetCharId;
      if (freshChar && freshChar.id === targetCharId) {
        state.char = freshChar;
        if (ctx.refreshActiveExplorerHud) {
          ctx.refreshActiveExplorerHud(freshChar);
        }
      }
      if (state.outfitterOpen === null && state.char) {
        const hasWeapon =
          Array.isArray(state.char.equipped_weapons) && state.char.equipped_weapons.length > 0;
        const hasArmor = Boolean(state.char.equipped_armor);
        state.outfitterOpen = !hasWeapon || !hasArmor;
      }
      state.haven = havenRes;
      state.codex = codexRes;
      if (outfitterRes) {
        cachedOutfitter = outfitterRes;
        state.outfitter = outfitterRes;
      }

      // Resolve initial selected sector from sessionStorage or default to first sector
      const sectors = Array.isArray(codexRes?.sectors) ? codexRes.sectors : [];
      if (sectors.length > 0) {
        const matched = sectors.find(
          (s) =>
            normalizeName(s.id) === normalizeName(state.selectedSectorId) ||
            normalizeName(s.name) === normalizeName(state.selectedSectorId)
        );
        state.selectedSectorId = matched ? matched.id : sectors[0].id;
      }

      renderStage();
    } catch (err) {
      const activeIdNow = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
      if (!isMounted || seq !== state.loadSeq || (activeIdNow && targetCharId !== activeIdNow)) {
        return;
      }
      clearEl(chromeSlot);
      clearEl(districtSlot);
      chromeSlot.append(
        el(
          "section",
          { className: "panel" },
          el(
            "div",
            { className: "char-banner char-banner-error", role: "alert" },
            `Failed to load Haven Outpost: ${err.message}`
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              onClick: () => loadHaven(targetCharId),
            },
            "Retry"
          )
        )
      );
    }
  }

  async function refreshHaven({
    updatedChar = null,
    updatedHaven = null,
    preserveScroll = true,
    preserveBench = false,
  } = {}) {
    const targetCharId = state.loadedCharId || state.charId;
    const activeIdBefore = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
    if (!targetCharId || (activeIdBefore && targetCharId !== activeIdBefore)) {
      return;
    }
    const seq = ++state.loadSeq;
    const savedY = preserveScroll ? window.scrollY : null;
    try {
      const charIdEnc = encodeURIComponent(targetCharId);
      let nextChar =
        updatedChar && updatedChar.id === targetCharId ? updatedChar : null;
      let nextHaven =
        updatedHaven && typeof updatedHaven === "object" ? updatedHaven : null;
      const tasks = [];

      if (!nextChar) {
        tasks.push(
          ctx.apiJson(`/api/characters/${charIdEnc}`).then((sheet) => {
            if (sheet && sheet.id === targetCharId) nextChar = sheet;
          })
        );
      }

      if (!nextHaven) {
        tasks.push(
          ctx.apiJson(`/api/expedition/${charIdEnc}/haven`).then((h) => {
            if (h) nextHaven = h;
          })
        );
      }

      if (tasks.length > 0) {
        await Promise.all(tasks);
      }

      const activeIdAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
      if (
        !isMounted ||
        seq !== state.loadSeq ||
        (activeIdAfter && targetCharId !== activeIdAfter)
      ) {
        return;
      }

      state.loadedCharId = targetCharId;
      if (nextChar) state.char = nextChar;
      if (nextHaven) state.haven = mergeHavenPreservingShared(nextHaven);

      if (ctx.refreshActiveExplorerHud && state.char) {
        ctx.refreshActiveExplorerHud(state.char);
      }
      if (ctx.refreshRoster) {
        ctx.refreshRoster().catch(() => {});
      }
      const keepActiveBench =
        Boolean(preserveBench) && state.activeTab === "bench" && activeBenchHandle !== null;
      renderStage({ keepDistrict: keepActiveBench });
      if (savedY !== null) {
        window.scrollTo({ top: savedY, behavior: "instant" });
      }
    } catch (err) {
      const activeIdAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
      if (
        !isMounted ||
        seq !== state.loadSeq ||
        (activeIdAfter && targetCharId !== activeIdAfter)
      ) {
        return;
      }
      state.errorBanner = err.message || "Could not refresh Haven Outpost.";
      renderChrome();
    }
  }

  function switchTab(nextTab, { silent = false } = {}) {
    if (!VALID_TABS.has(nextTab)) return;
    if (state.activeTab !== nextTab) {
      state.activeTab = nextTab;
      if (!silent) playSfx(ctx, "panel_shift");
    }
    const targetHash = `#haven/${nextTab}`;
    try {
      if (window.location.hash !== targetHash) {
        window.history.replaceState(null, "", targetHash);
      }
    } catch {
      // ignore history errors
    }
    renderStage();
  }

  function mergeHavenPreservingShared(nextHaven) {
    if (!nextHaven || typeof nextHaven !== "object") return state.haven;
    if (nextHaven.shared_haven !== undefined) return nextHaven;
    if (state.haven?.shared_haven !== undefined) {
      return { ...nextHaven, shared_haven: state.haven.shared_haven };
    }
    return nextHaven;
  }

  async function handleSharedHavenUpdated(res) {
    if (!res) {
      await loadHaven(state.loadedCharId || state.charId);
      return;
    }
    const savedY = window.scrollY;
    if (res.character) {
      state.char = res.character;
    }
    if (res.shared_haven) {
      state.haven = { ...(state.haven || {}), shared_haven: res.shared_haven };
    }
    if (ctx.refreshActiveExplorerHud && state.char) {
      ctx.refreshActiveExplorerHud(state.char);
    }
    if (ctx.refreshRoster) {
      ctx.refreshRoster().catch(() => {});
    }
    renderStage();
    window.scrollTo({ top: savedY, behavior: "instant" });
  }

  function servicesLockedReason() {
    if (state.haven?.in_active_expedition && !state.haven?.at_haven) {
      return "Return to Haven hex (0, 0) on the sector chart to use Outpost services.";
    }
    return "";
  }

  async function runHavenAction(payload, { sfx = "panel_shift", toastVariant = "ok", showDialogue = false, npcHint = null } = {}) {
    if (state.busy) return null;
    const actionCharId = guardActionChar();
    if (!actionCharId) return null;

    state.busy = true;
    state.errorBanner = "";
    renderStage({ keepDistrict: state.activeTab === "bench" && activeBenchHandle !== null });

    try {
      const res = await ctx.apiJson("/api/expedition/haven-action", {
        method: "POST",
        body: JSON.stringify({ char_id: actionCharId, ...payload }),
      });

      const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
      if (!isMounted || (activeAfter && activeAfter !== actionCharId)) {
        state.busy = false;
        return null;
      }

      if (res.character) {
        state.char = res.character;
      }
      if (res.haven) {
        state.haven = mergeHavenPreservingShared(res.haven);
      }

      if (showDialogue || res.unlocked_lore || res.revealed_hex || res.curiosity_effect) {
        const matchedNpc =
          npcHint ||
          (state.haven?.npcs || []).find(
            (n) => normalizeName(n.name) === normalizeName(res.speaker)
          ) ||
          null;
        state.dialogueCard = {
          speaker: res.speaker || matchedNpc?.name || "Haven Outpost",
          role: matchedNpc?.role || "",
          portrait_url: matchedNpc?.portrait_url || null,
          glyph: matchedNpc?.glyph || "✦",
          quote: res.dialogue || "",
          summary: res.summary || "",
          unlocked_lore: res.unlocked_lore || null,
          revealed_hex: res.revealed_hex || null,
        };
      }

      const finalSfx = res.unlocked_lore
        ? "artifact_ping"
        : sfx;
      if (finalSfx) playSfx(ctx, finalSfx);

      if (res.summary) {
        showToast(res.summary, res.unlocked_lore ? "gold" : toastVariant, 3600);
      }

      state.busy = false;
      await refreshHaven({
        updatedChar: res.character || null,
        updatedHaven: res.haven || null,
        preserveBench: state.activeTab === "bench",
      });
      return res;
    } catch (err) {
      const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
      if (!isMounted || (activeAfter && activeAfter !== actionCharId)) {
        state.busy = false;
        return null;
      }
      state.busy = false;
      state.errorBanner = err.message || "Haven action failed.";
      playSfx(ctx, "hazard_alarm");
      showToast(state.errorBanner, "danger", 3600);
      renderStage({ keepDistrict: state.activeTab === "bench" && activeBenchHandle !== null });
      return null;
    }
  }

  async function claimStarterKit() {
    if (state.busy) return;
    const actionCharId = guardActionChar();
    if (!actionCharId) return;

    state.busy = true;
    state.errorBanner = "";
    renderStage({ keepDistrict: state.activeTab === "bench" && activeBenchHandle !== null });
    try {
      const res = await ctx.apiJson(
        `/api/characters/${encodeURIComponent(actionCharId)}/starter-kit`,
        { method: "POST" }
      );
      const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
      if (!isMounted || (activeAfter && activeAfter !== actionCharId)) {
        state.busy = false;
        return;
      }
      playSfx(ctx, "coin_clink");
      const msg = res.message || "Haven Frontier Starter Kit claimed!";
      showToast(msg, "gold", 4200);
      state.busy = false;
      await refreshHaven({
        updatedChar: res.character || null,
        preserveBench: state.activeTab === "bench",
      });
    } catch (err) {
      const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
      if (!isMounted || (activeAfter && activeAfter !== actionCharId)) {
        state.busy = false;
        return;
      }
      state.busy = false;
      state.errorBanner = err.message || "Could not claim Starter Kit.";
      showToast(state.errorBanner, "danger", 3600);
      renderStage({ keepDistrict: state.activeTab === "bench" && activeBenchHandle !== null });
    }
  }

  /* ---------------- TOP PANORAMIC BANNER & BULLETIN ---------------- */

  function isCampaignActive() {
    return hasActiveSoloCampaign(state.char) || Boolean(state.haven?.has_active_campaign);
  }

  function renderTopBanner() {
    const c = state.char;
    const h = state.haven;
    const inCampaign = isCampaignActive();
    const inExp = Boolean(h?.in_active_expedition);
    const atHaven = Boolean(h?.at_haven);
    const sectorName = c?.expedition_state?.sector_name || "Active Sector";
    const completedCount = Array.isArray(c?.completed_sectors) ? c.completed_sectors.length : 0;

    let subtitleText = h?.readiness?.summary || `${c.name} rests inside the lantern-lit stockade of Broken Spindle.`;
    if (!inCampaign) {
      subtitleText = `${c.name} stands at the threshold of Broken Spindle. Start a solo campaign to open Haven's five districts and step beyond the stockade.`;
    } else if (inExp && atHaven) {
      subtitleText = `Docked at Haven Outpost (0, 0) during your ${sectorName} expedition. Resupply, examine relics, or step straight back onto the frontier trail.`;
    } else if (inExp && !atHaven) {
      subtitleText = `${c.name} is currently out in ${sectorName}. Return to Haven hex (0, 0) on your sector map to trade, heal, or recruit at the outpost.`;
    }

    const badges = [
      renderStatusPill(`${fmtNum(c.domars)} Domars`, "gold"),
      !inCampaign
        ? renderStatusPill("No Active Campaign", "muted")
        : inExp
          ? renderStatusPill(
              atHaven ? `Docked · ${sectorName}` : `Out in ${sectorName}`,
              atHaven ? "ok" : "warn"
            )
          : renderStatusPill("Home Between Runs", "ok"),
    ];
    if (inCampaign && completedCount > 0) {
      badges.push(
        renderStatusPill(
          `${completedCount} Sector${completedCount === 1 ? "" : "s"} Logged`,
          "default"
        )
      );
    }

    const actions = [];
    if (inCampaign) {
      if (inExp) {
        actions.push(
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              onClick: () => {
                playSfx(ctx, "panel_shift");
                ctx.navigate("#wasteland");
              },
            },
            "← Step Back Into Active Sector"
          )
        );
      } else {
        actions.push(
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              onClick: () => switchTab("gate"),
            },
            "Open Deploy Gate →"
          )
        );
      }
    }
    actions.push(
      el(
        "button",
        {
          type: "button",
          className: "btn btn-secondary",
          onClick: () => {
            playSfx(ctx, "panel_shift");
            ctx.navigate("#explorer/sheet");
          },
        },
        "Explorer Sheet"
      )
    );

    const bannerNode = renderSceneBanner({
      imageUrl: h?.scene_image || "/assets/images/scenes/poi-settlement.webp",
      eyebrow: "Gamma World · 2471 AD · Broken Spindle Sanctuary",
      title: "Haven Outpost",
      subtitle: subtitleText,
      badges,
      actions,
      compact: true,
      tone: "haven",
    });

    if (!inCampaign) {
      return bannerNode;
    }

    const bulletins = Array.isArray(h?.frontier_bulletin) ? h.frontier_bulletin : [];
    const firstHeadline = bulletins[0]?.headline || "Outpost Dispatch";
    const extraCount = Math.max(0, bulletins.length - 1);
    const bulletinDrawer =
      bulletins.length > 0
        ? el(
            "details",
            {
              className: "haven-bulletin-drawer",
              "aria-label": "Frontier Bulletin Headlines",
            },
            el(
              "summary",
              { className: "haven-bulletin-summary" },
              `📡 Frontier Bulletin: ${firstHeadline}${extraCount > 0 ? ` (+${extraCount} more)` : ""}`
            ),
            el(
              "div",
              { className: "haven-bulletin-strip" },
              ...bulletins.map((b) =>
                el(
                  "article",
                  { className: "haven-bulletin-item" },
                  el(
                    "div",
                    { className: "card-meta", style: "margin-bottom: 4px;" },
                    el("span", { className: "badge badge-gold" }, b.tag || "FRONTIER"),
                    el("strong", {}, b.headline || "Outpost Dispatch")
                  ),
                  b.detail ? el("div", { className: "muted" }, b.detail) : null
                )
              )
            )
          )
        : null;

    return el("div", { className: "haven-stage", style: "gap: 8px;" }, bannerNode, bulletinDrawer);
  }

  /* ---------------- HOMECOMING DEBRIEF CELEBRATION CARD ---------------- */

  function renderDebriefCard() {
    const debrief = state.haven?.last_debrief;
    if (!debrief || debrief.acknowledged) return null;

    const c = state.char;
    const h = state.haven;
    const isVault = debrief.outcome === "vault_victory" || Boolean(debrief.objective_completed);
    const isEvac = debrief.outcome === "fallen_evac" || Boolean(debrief.is_fallen);

    const outcomeLabel = isVault
      ? "★ Vault Breached!"
      : isEvac
        ? "⚠ Evacuated to Haven"
        : "⚑ Safe Return";
    const outcomeVariant = isVault ? "gold" : isEvac ? "danger" : "ok";

    const settledList = Array.isArray(debrief.contracts_settled) ? debrief.contracts_settled : [];
    const contractsVal =
      settledList.length > 0
        ? `${settledList.length} (+${fmtNum(debrief.contracts_domars)}d / +${fmtNum(debrief.contracts_xp)} XP)`
        : "0";

    const statsGrid = el(
      "div",
      { className: "debrief-stats-grid" },
      el(
        "div",
        { className: "debrief-stat" },
        el("span", { className: "debrief-stat-label" }, "Days Survived"),
        el("strong", { className: "debrief-stat-val" }, String(debrief.days_elapsed ?? 1))
      ),
      el(
        "div",
        { className: "debrief-stat" },
        el("span", { className: "debrief-stat-label" }, "Hexes Charted"),
        el(
          "strong",
          { className: "debrief-stat-val" },
          `${debrief.hexes_charted ?? 0} / ${debrief.total_hexes ?? 37}`
        )
      ),
      el(
        "div",
        { className: "debrief-stat" },
        el("span", { className: "debrief-stat-label" }, "Contracts Settled"),
        el("strong", { className: "debrief-stat-val" }, contractsVal)
      ),
      el(
        "div",
        { className: "debrief-stat" },
        el("span", { className: "debrief-stat-label" }, "Completed Sectors"),
        el(
          "strong",
          { className: "debrief-stat-val" },
          String(debrief.completed_sectors_count ?? (c.completed_sectors || []).length)
        )
      )
    );

    const settledStrip =
      settledList.length > 0
        ? el(
            "div",
            { className: "card-meta" },
            el("span", { className: "muted", style: "font-size: 0.8rem;" }, "Auto-Settled:"),
            ...settledList.map((sc) =>
              el(
                "span",
                { className: "badge badge-ok" },
                `✓ ${sc.title || "Contract"} (+${sc.reward_domars || 0}d, +${sc.reward_xp || 0} XP)`
              )
            )
          )
        : null;

    // Live + debrief counts for actionable "Next Steps at Haven" chips
    const liveRelics = (h?.unidentified_relics || []).reduce(
      (sum, r) => sum + Number(r.quantity || 1),
      0
    );
    const relicsCount = Math.max(Number(debrief.unidentified_relics_count || 0), liveRelics);
    const liveCurios = (h?.curiosities || []).reduce(
      (sum, cur) => sum + Number(cur.quantity || 1),
      0
    );
    const curiosCount = Math.max(Number(debrief.curiosities_count || 0), liveCurios);
    const needsMedical =
      Boolean(debrief.needs_healing) ||
      Boolean(debrief.companion_needs_repair) ||
      Boolean(h?.medical_status?.needs_healing) ||
      Boolean(h?.companion_repair?.needs_repair);
    const pendingXp = Math.max(
      Number(debrief.pending_milestones || 0),
      Number(h?.readiness?.pending_milestones || 0),
      computePendingMilestoneCount(c)
    );

    const nextChips = [];
    if (relicsCount > 0) {
      nextChips.push(
        renderStatusPill(
          `❖ Examine ${relicsCount} Ancient Relic${relicsCount === 1 ? "" : "s"}`,
          "gold",
          () => switchTab("bench")
        )
      );
    }
    if (curiosCount > 0) {
      nextChips.push(
        renderStatusPill(
          `◈ Sell ${curiosCount} Curiosit${curiosCount === 1 ? "y" : "ies"} to Rustjaw`,
          "gold",
          () => switchTab("market")
        )
      );
    }
    if (needsMedical) {
      nextChips.push(
        renderStatusPill("✚ Visit Doc Vex & Robot Bay", isEvac ? "danger" : "warn", () =>
          switchTab("bays")
        )
      );
    }
    if (pendingXp > 0) {
      nextChips.push(
        renderStatusPill(
          `★ Roll 1978 XP Bonus${pendingXp > 1 ? ` (${pendingXp})` : ""}!`,
          "pulse",
          () => {
            playSfx(ctx, "panel_shift");
            ctx.navigate("#explorer/sheet");
          }
        )
      );
    }
    if (nextChips.length === 0) {
      nextChips.push(
        renderStatusPill("⚑ Ready for Next Sector →", "ok", () => switchTab("gate"))
      );
    }

    const dismissBtn = el(
      "button",
      {
        type: "button",
        className: "btn btn-secondary btn-sm",
        disabled: state.busy,
        onClick: () =>
          runHavenAction(
            { action: "dismiss_debrief" },
            { sfx: "panel_shift", toastVariant: "gold" }
          ),
      },
      "Dismiss Debrief"
    );

    const frontierUpdate = debrief.frontier_update && typeof debrief.frontier_update === "object"
      ? debrief.frontier_update
      : null;
    const frontierBullets = [];
    if (frontierUpdate) {
      const boonNow = frontierUpdate.boon_unlocked_now;
      if (boonNow) {
        const memBoon = frontierUpdate.sector_memory?.sector_boon;
        const boonName =
          typeof boonNow === "string"
            ? boonNow
            : boonNow?.name || memBoon?.name || "Sector Boon";
        const boonSum =
          typeof boonNow === "object" && boonNow?.summary
            ? ` — ${boonNow.summary}`
            : memBoon?.summary
              ? ` — ${memBoon.summary}`
              : "";
        frontierBullets.push({ tone: "barrier", text: `Sector Boon Unlocked: ${boonName}${boonSum}` });
      }
      const clockChanges = Array.isArray(frontierUpdate.clock_changes)
        ? frontierUpdate.clock_changes
        : [];
      for (const ch of clockChanges) {
        const txt = formatDebriefItemText(ch, "");
        if (txt) frontierBullets.push({ tone: "warn", text: `Clock Shift: ${txt}` });
      }
      const boonRewards = Array.isArray(frontierUpdate.boon_rewards)
        ? frontierUpdate.boon_rewards
        : [];
      for (const rw of boonRewards) {
        const txt = formatDebriefItemText(rw, "");
        if (txt) frontierBullets.push({ tone: "gold", text: `Boon Reward: ${txt}` });
      }
      const newEvents = Array.isArray(frontierUpdate.new_world_events)
        ? frontierUpdate.new_world_events
        : [];
      for (const ev of newEvents) {
        const txt = formatDebriefItemText(ev, "");
        if (txt) frontierBullets.push({ tone: "default", text: txt });
      }
    }
    const bondUpdate =
      debrief.companion_bond_update && typeof debrief.companion_bond_update === "object"
        ? debrief.companion_bond_update
        : null;
    if (bondUpdate) {
      const compName = String(bondUpdate.companion_name || "Companion").trim();
      const xpGain = Math.max(0, Number(bondUpdate.xp_awarded ?? 0));
      const rankSuffix = bondUpdate.rank_up
        ? ` · Rank Up! -> ${bondUpdate.bond_title || `Rank ${bondUpdate.new_rank ?? ""}`}`
        : "";
      frontierBullets.push({
        tone: bondUpdate.rank_up ? "gold" : "barrier",
        text: `Companion Bond (${compName}): +${xpGain} Bond XP${rankSuffix}`,
      });
    }
    const frontierUpdateBox =
      frontierBullets.length > 0
        ? el(
            "div",
            { className: "debrief-frontier-update", "aria-label": "Frontier Update" },
            el(
              "span",
              { className: "eyebrow", style: "margin: 0;" },
              "Frontier Update Dispatches"
            ),
            el(
              "ul",
              { className: "debrief-frontier-list" },
              ...frontierBullets.map((b) =>
                el("li", { className: `is-${b.tone}` }, b.text)
              )
            )
          )
        : null;

    const debriefArtWrap = el("div", {
      className: isEvac ? "debrief-scene-art is-evac" : "debrief-scene-art",
    });
    const debriefArtImg = el("img", {
      src: isEvac
        ? "/assets/images/scenes/scene-homecoming-evac.webp"
        : "/assets/images/scenes/scene-homecoming-victory.webp",
      alt: isEvac
        ? `Emergency evacuation return to Haven Outpost from ${debrief.sector_name || "the Frontier"}`
        : `Triumphant return to Haven Outpost from ${debrief.sector_name || "the Frontier"}`,
      loading: "lazy",
      onError: () => {
        debriefArtWrap.hidden = true;
      },
    });
    debriefArtWrap.appendChild(debriefArtImg);

    return el(
      "section",
      { className: "debrief-card", "aria-label": "Homecoming Expedition Debrief" },
      debriefArtWrap,
      el(
        "div",
        { className: "debrief-header" },
        el(
          "div",
          {},
          el(
            "p",
            { className: "eyebrow", style: "margin: 0;" },
            `Homecoming Debrief · ${debrief.sector_name || "Wasteland Sector"}`
          ),
          el(
            "h2",
            {},
            isVault
              ? `Triumphant Return from ${debrief.sector_name || "the Frontier"}!`
              : isEvac
                ? `Emergency Extraction from ${debrief.sector_name || "the Frontier"}`
                : `Safe Return to Haven Hearth`
          )
        ),
        el(
          "div",
          { className: "debrief-actions" },
          renderStatusPill(outcomeLabel, outcomeVariant),
          dismissBtn
        )
      ),
      debrief.narrative
        ? el(
            "p",
            { style: "margin: 0; line-height: 1.52; color: #ece2cc;" },
            debrief.narrative
          )
        : null,
      statsGrid,
      settledStrip,
      frontierUpdateBox,
      el(
        "div",
        { className: "debrief-checklist" },
        el(
          "span",
          {
            className: "muted",
            style: "font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.06em;",
          },
          "Next Steps at Haven:"
        ),
        ...nextChips
      )
    );
  }

  /* ---------------- PRE-DEPARTURE READINESS STRIP ---------------- */

  function renderReadinessBar() {
    const c = state.char;
    const h = state.haven;
    const r = h?.readiness || {};
    const comp = getActiveCompanion(c);
    const fallen = isExplorerFallen(c);
    const curHp = Number(c.current_hp ?? 0);
    const maxHp = Math.max(1, Number(c.max_hp ?? 1));
    const hpPct = Number(r.hp_pct ?? Math.round((curHp / maxHp) * 100));
    const hpTone = fallen || hpPct <= 30 ? "danger" : hpPct < 75 ? "warn" : "ok";

    const primaryWeapon =
      Array.isArray(c.equipped_weapons) && c.equipped_weapons.length > 0
        ? c.equipped_weapons[0].name
        : null;
    const relicCount = Number(r.unidentified_relics ?? countUnidentifiedRelics(c.inventory));
    const curiosCount = Number(r.curiosities_count ?? (h?.curiosities || []).length);
    const pendingXp = Number(r.pending_milestones ?? computePendingMilestoneCount(c));

    const pills = [
      renderStatusPill(
        primaryWeapon ? `⚔ ${primaryWeapon}` : "⚔ Unarmed",
        primaryWeapon ? "ok" : "warn",
        () => switchTab("market")
      ),
      renderStatusPill(
        c.equipped_armor ? `🛡 AC ${c.armor_class}` : `🛡 Unarmored (AC ${c.armor_class ?? 10})`,
        c.equipped_armor ? "ok" : "muted",
        () => switchTab("market")
      ),
      renderStatusPill(
        fallen ? `✚ FALLEN (${curHp}/${maxHp})` : `✚ HP ${curHp}/${maxHp}`,
        hpTone,
        () => switchTab("bays")
      ),
      renderStatusPill(
        comp
          ? h?.companion_repair?.needs_repair
            ? `⚙ ${comp.name} (Needs Repair)`
            : `⚙ ${comp.name}`
          : "⚙ No Companion",
        comp ? (h?.companion_repair?.needs_repair ? "warn" : "barrier") : "muted",
        () => switchTab("bays")
      ),
      renderStatusPill(
        relicCount > 0 ? `❖ ${relicCount} Unidentified Relic${relicCount === 1 ? "" : "s"}` : "❖ 0 Relics",
        relicCount > 0 ? "gold" : "muted",
        () => switchTab("bench")
      ),
      renderStatusPill(
        curiosCount > 0
          ? `◈ ${curiosCount} Curiosit${curiosCount === 1 ? "y" : "ies"} (${fmtNum(h?.total_curiosity_value)}d)`
          : "◈ 0 Curiosities",
        curiosCount > 0 ? "gold" : "muted",
        () => switchTab("market")
      ),
    ];

    if (pendingXp > 0) {
      pills.push(
        renderStatusPill(
          `★ ${pendingXp} XP Bonus Ready`,
          "pulse",
          () => {
            playSfx(ctx, "panel_shift");
            ctx.navigate("#explorer/sheet");
          }
        )
      );
    }

    const starterCta = r.starter_kit_available
      ? el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm xp-milestone-alert",
            style: "padding: 7px 13px; margin: 0;",
            disabled: state.busy,
            onClick: () => claimStarterKit(),
          },
          "★ Claim Free Haven Frontier Starter Kit"
        )
      : null;

    return el(
      "section",
      { className: "haven-readiness-bar", "aria-label": "Pre-Departure Readiness" },
      el("div", { className: "haven-readiness-items" }, ...pills),
      starterCta
    );
  }

  /* ---------------- 5 DISTRICT TABS ---------------- */

  function renderDistrictTabs() {
    const h = state.haven || {};
    const relicsCount = (h.unidentified_relics || []).length;
    const curiosCount = (h.curiosities || []).length;
    const contractsReady = (h.contracts || []).filter((ct) => ct.completed && !ct.claimed).length;
    const medicalAlert =
      Boolean(h.medical_status?.is_fallen) ||
      Boolean(h.medical_status?.needs_healing) ||
      Number(h.medical_status?.active_hazard_count || 0) > 0 ||
      Boolean(h.companion_repair?.needs_repair);

    const tabs = [
      {
        id: "cantina",
        label: "Cantina & Rumors",
        badge: contractsReady > 0 ? `${contractsReady} Ready` : "",
        badgeClass: "badge badge-ok",
      },
      {
        id: "market",
        label: "Quartermaster & Market",
        badge: curiosCount > 0 ? `${curiosCount}` : "",
        badgeClass: "badge badge-gold",
      },
      {
        id: "bench",
        label: "Artifact Bench",
        badge: relicsCount > 0 ? `${relicsCount}` : "",
        badgeClass: "badge badge-gold",
      },
      {
        id: "bays",
        label: "Med-Bay & Robot Bay",
        badge: medicalAlert ? "!" : "",
        badgeClass: h.medical_status?.is_fallen ? "badge badge-danger" : "badge badge-warn",
      },
      {
        id: "gate",
        label: "Deploy Gate",
        badge: "8 Sectors",
        badgeClass: "badge",
      },
    ];

    return el(
      "nav",
      { className: "haven-district-tabs", role: "tablist", "aria-label": "Haven Outpost Districts" },
      ...tabs.map((t) => {
        const isActive = state.activeTab === t.id;
        return el(
          "button",
          {
            type: "button",
            role: "tab",
            "aria-selected": String(isActive),
            className: `haven-district-tab${isActive ? " is-active" : ""}`,
            onClick: () => switchTab(t.id),
          },
          el("span", {}, t.label),
          t.badge ? el("span", { className: t.badgeClass }, t.badge) : null
        );
      })
    );
  }

  /* ---------------- SHARED NPC DIALOGUE & LORE CALLOUT ---------------- */

  function renderDialogueCard() {
    const d = state.dialogueCard;
    if (!d) return null;

    const slateBox = d.unlocked_lore
      ? el(
          "div",
          {
            className: "crt-terminal",
            style: "margin-top: 10px; padding: 10px 14px; border-radius: 8px;",
          },
          el(
            "div",
            { className: "card-meta", style: "margin-bottom: 4px;" },
            el("span", { className: "badge badge-ok" }, "DATA-SLATE UNLOCKED"),
            el("strong", {}, d.unlocked_lore.title || "Ancient Archive")
          ),
          d.unlocked_lore.excerpt
            ? el(
                "p",
                { className: "muted", style: "margin: 0; font-size: 0.85rem;" },
                d.unlocked_lore.excerpt
              )
            : null
        )
      : null;

    return el(
      "section",
      {
        className: "panel",
        style:
          "border-color: rgba(240, 163, 76, 0.55); background: linear-gradient(135deg, rgba(240, 163, 76, 0.1), var(--panel));",
        role: "status",
      },
      el(
        "div",
        { style: "display: flex; align-items: flex-start; gap: 14px; flex-wrap: wrap;" },
        buildNpcAvatar(
          { name: d.speaker, portrait_url: d.portrait_url, glyph: d.glyph },
          "haven-npc-avatar"
        ),
        el(
          "div",
          { style: "flex: 1 1 280px;" },
          el(
            "div",
            { className: "char-sheet-header", style: "margin-bottom: 6px;" },
            el(
              "div",
              { className: "card-meta" },
              el("strong", { style: "color: var(--gold); font-size: 1rem;" }, d.speaker),
              d.role ? el("span", { className: "badge" }, d.role) : null
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-chip btn-sm",
                onClick: () => {
                  state.dialogueCard = null;
                  playSfx(ctx, "panel_shift");
                  renderChrome();
                },
              },
              "Dismiss"
            )
          ),
          d.quote
            ? el(
                "p",
                { style: "margin: 0 0 6px; font-style: italic; line-height: 1.5;" },
                `“${d.quote}”`
              )
            : null,
          d.summary
            ? el(
                "p",
                { className: "muted", style: "margin: 0; font-size: 0.83rem;" },
                d.summary
              )
            : null,
          slateBox
        )
      )
    );
  }

  /* ---------------- TAB 1: CANTINA & RUMORS ---------------- */

  function renderCantinaTab() {
    const h = state.haven || {};
    const c = state.char;
    const npcs = Array.isArray(h.npcs) ? h.npcs : [];
    const contracts = Array.isArray(h.contracts) ? h.contracts : [];
    const inExp = Boolean(h.in_active_expedition);
    const lockMsg = servicesLockedReason();
    const sections = [];

    // Illustrated 4-NPC Portrait Grid
    const npcGrid = el(
      "div",
      {
        style:
          "display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 14px;",
      },
      ...npcs.map((npc) =>
        el(
          "article",
          { className: "haven-npc-portrait-card" },
          el(
            "div",
            { style: "display: flex; align-items: center; gap: 12px;" },
            npc.short_id === "doc_vex"
              ? el(
                  "div",
                  { className: "haven-npc-avatar-pair", "aria-label": "Doc Vex and Cog" },
                  buildNpcAvatar(npc, "haven-npc-avatar"),
                  buildNpcAvatar(COG_NPC_PROFILE, "haven-npc-avatar haven-npc-avatar-cohost")
                )
              : buildNpcAvatar(npc, "haven-npc-avatar"),
            el(
              "div",
              { style: "min-width: 0;" },
              el("strong", { style: "display: block; font-size: 0.98rem; color: #fae7c0;" }, npc.name),
              el("span", { className: "badge", style: "margin-top: 3px;" }, npc.role || "Haven Resident")
            )
          ),
          el(
            "p",
            {
              className: "muted",
              style: "margin: 0; font-size: 0.85rem; line-height: 1.48; flex: 1 1 auto;",
            },
            npc.greeting || ""
          ),
          npc.rumor_hint
            ? el("div", { className: "muted", style: "font-size: 0.77rem; opacity: 0.85;" }, npc.rumor_hint)
            : null,
          el(
            "div",
            { className: "card-meta", style: "justify-content: space-between; margin-top: 2px;" },
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary btn-sm",
                disabled: state.busy || Boolean(lockMsg),
                title: lockMsg || `Speak with ${npc.name}`,
                onClick: () =>
                  runHavenAction(
                    { action: "talk_npc", npc_id: npc.id },
                    { sfx: "panel_shift", showDialogue: true, npcHint: npc }
                  ),
              },
              npc.short_id === "orla" ? "Speak · Hearth Lore" : `Speak with ${npc.name.split(" ")[0]}`
            ),
            npc.short_id === "rustjaw"
              ? el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-chip btn-sm",
                    onClick: () => switchTab("market"),
                  },
                  "Appraise Loot →"
                )
              : npc.short_id === "doc_vex"
                ? el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-chip btn-sm",
                      onClick: () => switchTab("bays"),
                    },
                    "Visit Clinic →"
                  )
                : null
          )
        )
      )
    );

    sections.push(
      el(
        "section",
        { className: "panel" },
        el(
          "div",
          { className: "char-sheet-header", style: "margin-bottom: 12px;" },
          el(
            "div",
            {},
            el("p", { className: "eyebrow", style: "margin: 0;" }, "Broken Spindle Cantina & Hearth"),
            el("h2", { style: "margin: 2px 0 0;" }, "Residents of Haven Outpost")
          ),
          el("span", { className: "badge badge-gold" }, "4 Local Contacts")
        ),
        npcGrid
      )
    );

    // Frontier Rumors & Sector Contracts Panel
    const unclaimedCompleted = contracts.filter((ct) => ct.completed && !ct.claimed);

    if (inExp) {
      const rumorCost = Number(h.rumor_cost_domars ?? 15);
      const rumorPrice = formatPriceWithDiscount(rumorCost, h.base_rumor_cost_domars);
      const unrevealed = Number(h.unrevealed_rumors_available ?? 0);
      const canAffordRumor = Number(c.domars || 0) >= rumorCost;
      const rumorsHeard = Array.isArray(c.expedition_state?.rumors_heard)
        ? c.expedition_state.rumors_heard
        : [];

      const rumorCard = el(
        "div",
        { className: "char-slot-card", style: "margin-bottom: 14px;" },
        el(
          "div",
          { className: "char-sheet-header", style: "margin-bottom: 6px;" },
          el("strong", {}, "Caravan Master Tilda's Sector Rumor Board"),
          el(
            "div",
            { className: "card-meta" },
            rumorPrice.free
              ? el("span", { className: "badge badge-ok" }, rumorPrice.discounted ? `Free (was ${rumorPrice.base}D)` : "Free")
              : rumorPrice.discounted
                ? el("span", { className: "badge badge-ok" }, `Discount: ${rumorPrice.text}`)
                : null,
            el(
              "span",
              { className: unrevealed > 0 ? "badge badge-gold" : "badge badge-ok" },
              unrevealed > 0
                ? `${unrevealed} Unmapped Site${unrevealed === 1 ? "" : "s"}`
                : "All Sites Charted"
            )
          )
        ),
        el(
          "p",
          { className: "muted", style: "margin: 0 0 10px; font-size: 0.85rem;" },
          "Slip Tilda's outriders a few Domars to pin a hidden Ruin Cache, Medical Bunker, or Alliance Outpost directly onto your active sector hex chart."
        ),
        el(
          "div",
          { className: "card-meta" },
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              disabled: state.busy || Boolean(lockMsg) || unrevealed <= 0 || !canAffordRumor,
              title:
                lockMsg ||
                (unrevealed <= 0
                  ? "Every major landmark in this sector is already marked."
                  : !canAffordRumor
                    ? `Needs ${rumorCost} Domars`
                    : rumorPrice.free
                      ? "Get a free sector map ping"
                      : `Pay ${rumorCost} Domars for a sector map ping`),
              onClick: () =>
                runHavenAction(
                  { action: "hear_rumor" },
                  {
                    sfx: "coin_clink",
                    showDialogue: true,
                    npcHint: findNpcByShortId(npcs, "tilda"),
                  }
                ),
            },
            rumorPrice.free
              ? "Get Sector Rumor (Free)"
              : `Buy Sector Rumor (${rumorPrice.text})`
          )
        ),
        rumorsHeard.length > 0
          ? el(
              "div",
              { className: "card-meta", style: "margin-top: 10px;" },
              el("span", { className: "muted", style: "font-size: 0.78rem;" }, "Pinned Intel:"),
              ...rumorsHeard.map((rm) =>
                el(
                  "span",
                  { className: "badge" },
                  `📍 ${rm.landmark || "Site"} (${rm.q},${rm.r}) · ${rm.direction || ""}`
                )
              )
            )
          : null
      );

      const contractCards = contracts.map((ct) => {
        const target = Math.max(1, Number(ct.target || 1));
        const progress = Math.min(target, Number(ct.progress || 0));
        let actionBtn = null;
        if (ct.claimed) {
          actionBtn = el("span", { className: "badge badge-ok" }, "Claimed ✓");
        } else if (ct.completed) {
          actionBtn = el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              disabled: state.busy || Boolean(lockMsg),
              title: lockMsg || "Claim contract Domars and XP reward",
              onClick: () =>
                runHavenAction(
                  { action: "claim_contract", contract_id: ct.id },
                  { sfx: "fanfare_milestone", toastVariant: "gold", showDialogue: true }
                ),
            },
            `★ Claim Reward (+${ct.reward_domars}d · +${ct.reward_xp} XP)`
          );
        } else if (ct.accepted) {
          actionBtn = el("span", { className: "badge badge-gold" }, "Accepted · Active");
        } else {
          actionBtn = el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              disabled: state.busy || Boolean(lockMsg),
              title: lockMsg || "Accept this frontier contract",
              onClick: () =>
                runHavenAction(
                  { action: "accept_contract", contract_id: ct.id },
                  { sfx: "panel_shift", showDialogue: true }
                ),
            },
            "Accept Contract"
          );
        }

        return el(
          "div",
          { className: "char-slot-card" },
          el(
            "div",
            { className: "char-sheet-header", style: "margin-bottom: 6px;" },
            el(
              "div",
              {},
              el("strong", {}, ct.title || "Frontier Contract"),
              el(
                "div",
                { className: "muted", style: "font-size: 0.78rem;" },
                `Patron: ${ct.patron || "Haven Council"}`
              )
            ),
            el(
              "div",
              { className: "card-meta" },
              el("span", { className: "badge badge-gold" }, `+${ct.reward_domars || 0} Domars`),
              el("span", { className: "badge" }, `+${ct.reward_xp || 0} XP`)
            )
          ),
          el("p", { className: "muted", style: "margin: 0 0 8px; font-size: 0.85rem;" }, ct.description || ""),
          buildProgressBar({
            label: "Contract Progress",
            current: progress,
            max: target,
            unit: "",
          }),
          el("div", { className: "card-meta", style: "margin-top: 8px; justify-content: flex-end;" }, actionBtn)
        );
      });

      sections.push(
        el(
          "section",
          { className: "panel" },
          el(
            "div",
            { className: "char-sheet-header", style: "margin-bottom: 12px;" },
            el(
              "div",
              {},
              el("p", { className: "eyebrow", style: "margin: 0;" }, "Active Sector Operations"),
              el(
                "h2",
                { style: "margin: 2px 0 0;" },
                `Rumors & Contracts · ${c.expedition_state?.sector_name || "Current Sector"}`
              )
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary btn-sm",
                onClick: () => ctx.navigate("#wasteland"),
              },
              "← Back to Sector Map"
            )
          ),
          rumorCard,
          contractCards.length > 0
            ? el("div", { className: "char-slot-list" }, ...contractCards)
            : el("p", { className: "muted" }, "No contracts posted for this sector.")
        )
      );
    } else {
      const unclaimedNodes = unclaimedCompleted.map((ct) =>
        el(
          "div",
          { className: "char-slot-card" },
          el(
            "div",
            { className: "char-sheet-header" },
            el("strong", {}, ct.title),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary btn-sm",
                disabled: state.busy,
                onClick: () =>
                  runHavenAction(
                    { action: "claim_contract", contract_id: ct.id },
                    { sfx: "fanfare_milestone", toastVariant: "gold" }
                  ),
              },
              `Claim +${ct.reward_domars}d / +${ct.reward_xp} XP`
            )
          )
        )
      );

      sections.push(
        el(
          "section",
          { className: "panel" },
          el(
            "div",
            { className: "char-sheet-header", style: "margin-bottom: 10px;" },
            el(
              "div",
              {},
              el("p", { className: "eyebrow", style: "margin: 0;" }, "Contract Notice Board"),
              el("h2", { style: "margin: 2px 0 0;" }, "Frontier Rumors & Sector Contracts")
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary btn-sm",
                onClick: () => switchTab("gate"),
              },
              "Choose a Sector at Deploy Gate →"
            )
          ),
          unclaimedNodes.length > 0
            ? el("div", { className: "char-slot-list", style: "margin-bottom: 12px;" }, ...unclaimedNodes)
            : null,
          el(
            "p",
            { className: "muted", style: "margin: 0; line-height: 1.55;" },
            "Fresh Sector Contracts (Vault Breaches, Cartographer Surveys, Salvage Runs, and Alliance Envoy jobs) and Tilda's Sector Map Rumors post automatically the moment you march through Haven's Deploy Gate into any of the 8 frontier sectors. Completed contracts also auto-settle whenever you return home!"
          )
        )
      );
    }

    const factionClocks = Array.isArray(h.faction_clocks) ? h.faction_clocks : [];
    if (isCampaignActive() && factionClocks.length > 0) {
      const activeClockCount = factionClocks.filter(
        (clk) => String(clk.status || "").toLowerCase() === "active"
      ).length;
      const doneClockCount = factionClocks.filter(
        (clk) => String(clk.status || "").toLowerCase() === "completed"
      ).length;
      const lockedByHearth = factionClocks.some((clk) => clk.requires_archive_hearth);
      const clocksPanel = renderFactionClocksPanel({
        character: state.char,
        clocks: factionClocks,
        ctx,
        atHaven: h.in_active_expedition ? Boolean(h.at_haven) : true,
        expectedRevision:
          state.char?.solo_campaign?.campaign_revision ??
          h.campaign?.campaign_revision ??
          null,
        onBeforeSync: (res) => {
          if (res?.character) state.char = res.character;
          if (res?.haven) state.haven = res.haven;
        },
        onChanged: async (res) => {
          if (!res) {
            await loadHaven(state.loadedCharId || state.charId);
            return;
          }
          const savedY = window.scrollY;
          renderStage();
          window.scrollTo({ top: savedY, behavior: "instant" });
        },
      });
      if (clocksPanel) {
        const clocksDrawer = el(
          "details",
          {
            className: "panel char-log-drawer haven-clocks-drawer",
            id: "haven-clocks-drawer",
            open: Boolean(state.clocksOpen),
          },
          el(
            "summary",
            { className: "haven-clocks-summary" },
            el(
              "span",
              { className: "haven-upgrades-summary-main" },
              el("strong", { className: "haven-upgrades-title" }, "Regional Faction Clocks"),
              renderStatusPill(`${activeClockCount} Active`, activeClockCount > 0 ? "warn" : "muted"),
              renderStatusPill(`${doneClockCount} Completed`, doneClockCount > 0 ? "gold" : "muted"),
              lockedByHearth ? renderStatusPill("Needs Archive Hearth", "default") : null
            )
          ),
          clocksPanel
        );
        clocksDrawer.addEventListener("toggle", () => {
          state.clocksOpen = Boolean(clocksDrawer.open);
        });
        sections.push(clocksDrawer);
      }
    }

    const nemesesList = Array.isArray(h.nemeses) ? h.nemeses : [];
    if (isCampaignActive() && nemesesList.length > 0) {
      const nemBoard = renderNemesesWantedBoard({
        nemeses: nemesesList,
        character: state.char,
        ctx,
        compact: true,
      });
      if (nemBoard) {
        const claimedCount = nemesesList.filter(
          (n) => String(n?.status || "").toLowerCase() === "defeated"
        ).length;
        const nemDrawer = el(
          "details",
          {
            className: "panel char-log-drawer haven-nemeses-drawer",
            id: "haven-nemeses-drawer",
            open: Boolean(state.nemesesOpen),
          },
          el(
            "summary",
            { className: "haven-clocks-summary" },
            el(
              "span",
              { className: "haven-upgrades-summary-main" },
              el("strong", { className: "haven-upgrades-title" }, "Rival Scavenger Crews & Bounties"),
              renderStatusPill(
                `${claimedCount}/${nemesesList.length} Claimed`,
                claimedCount === nemesesList.length ? "ok" : "danger"
              )
            )
          ),
          nemBoard
        );
        nemDrawer.addEventListener("toggle", () => {
          state.nemesesOpen = Boolean(nemDrawer.open);
        });
        sections.push(nemDrawer);
      }
    }

    return el("div", { className: "haven-stage" }, ...sections);
  }

  /* ---------------- TAB 2: QUARTERMASTER & MARKET ---------------- */

  function renderMarketTab() {
    const h = state.haven || {};
    const c = state.char;
    const npcs = Array.isArray(h.npcs) ? h.npcs : [];
    const rustjaw = findNpcByShortId(npcs, "rustjaw") || {
      name: "Old Rustjaw",
      role: "Salvage Appraiser",
      portrait_url: "/assets/images/npcs/rustjaw.png",
      glyph: "◈",
    };
    const docVex = findNpcByShortId(npcs, "doc_vex") || {
      name: "Doc Vex & Cog",
      role: "Haven Clinic & Supplies",
      portrait_url: "/assets/images/npcs/doc_vex.png",
      glyph: "✚",
    };
    const lockMsg = servicesLockedReason();

    // 1. Old Rustjaw's Curiosity Appraiser
    const curiosities = Array.isArray(h.curiosities) ? h.curiosities : [];
    const totalCurVal = Number(h.total_curiosity_value || 0);

    const sellAllBtn =
      curiosities.length > 0
        ? el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              disabled: state.busy || Boolean(lockMsg),
              title: lockMsg || `Sell all curiosities for ${totalCurVal} Domars`,
              onClick: () =>
                runHavenAction(
                  { action: "sell_all_curiosities" },
                  { sfx: "coin_clink", toastVariant: "gold", showDialogue: true, npcHint: rustjaw }
                ),
            },
            `Sell All Curiosities (+${fmtNum(totalCurVal)} Domars)`
          )
        : null;

    const curiosityNodes = curiosities.map((cur) => {
      const actionBtns = [];
      if (cur.usable_curiosity) {
        actionBtns.push(
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              disabled: state.busy || Boolean(lockMsg),
              title: lockMsg || cur.curiosity_action_label || "Activate this 1978 curiosity!",
              onClick: () =>
                runHavenAction(
                  { action: "use_curiosity", inventory_index: cur.inventory_index },
                  { sfx: "artifact_ping", toastVariant: "gold", showDialogue: true, npcHint: rustjaw }
                ),
            },
            "✦ Use / Try It!"
          )
        );
      }
      actionBtns.push(
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary btn-sm",
            disabled: state.busy || Boolean(lockMsg),
            title: lockMsg || `Sell 1x ${cur.name} to Old Rustjaw`,
            onClick: () =>
              runHavenAction(
                { action: "sell_curiosity", inventory_index: cur.inventory_index },
                { sfx: "coin_clink", toastVariant: "gold", showDialogue: true, npcHint: rustjaw }
              ),
          },
          `Sell (+${cur.offer_domars}d)`
        )
      );

      return el(
        "li",
        { className: "char-inv-item", style: "flex-direction: column; align-items: stretch; gap: 8px;" },
        el(
          "div",
          { style: "display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;" },
          el(
            "div",
            { className: "item-with-icon" },
            buildItemIcon(cur.name, "curiosity", "is-sm"),
            el(
              "div",
              { className: "card-meta" },
              el("strong", {}, cur.name),
              Number(cur.quantity || 1) > 1
                ? el("span", { className: "badge" }, `×${cur.quantity}`)
                : null,
              el("span", { className: "badge badge-gold" }, `${cur.offer_domars}d each`),
              cur.base_offer_domars !== undefined &&
                cur.base_offer_domars !== null &&
                Number(cur.offer_domars) > Number(cur.base_offer_domars)
                ? el("span", { className: "badge badge-ok" }, `Bonus (base ${cur.base_offer_domars}D)`)
                : null
            )
          ),
          el("div", { className: "card-meta" }, ...actionBtns)
        ),
        cur.appraisal_quote
          ? el("p", { className: "muted", style: "margin: 0; font-size: 0.81rem; font-style: italic;" }, cur.appraisal_quote)
          : null,
        cur.usable_curiosity && cur.curiosity_action_label
          ? el("div", { className: "muted", style: "font-size: 0.77rem; color: var(--gold);" }, `1978 Effect: ${cur.curiosity_action_label}`)
          : null
      );
    });

    const rustjawPanel = el(
      "section",
      { className: "panel" },
      el(
        "div",
        { style: "display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-bottom: 12px;" },
        el(
          "div",
          { style: "display: flex; align-items: center; gap: 12px;" },
          buildNpcAvatar(rustjaw, "haven-npc-avatar"),
          el(
            "div",
            {},
            el("p", { className: "eyebrow", style: "margin: 0;" }, "Pre-Collapse Salvage Counter"),
            el("h2", { style: "margin: 2px 0 0; font-size: 1.15rem;" }, "Old Rustjaw's Curiosity Appraiser")
          )
        ),
        sellAllBtn
      ),
      curiosityNodes.length > 0
        ? el("ul", { className: "char-inv-list", style: "margin: 0;" }, ...curiosityNodes)
        : el(
            "p",
            { className: "muted", style: "margin: 0; line-height: 1.5;" },
            "No pre-Collapse curiosities in your pack yet. Bring back Martian Snovi tins, Mickey Mouse film cans, chrome toasters, or pocket Geiger counters from Wasteland ruins for top Domar appraisals!"
          )
    );

    // 2. Doc Vex's Field Supplies
    const supplies = Array.isArray(h.supplies) ? h.supplies : [];
    const explorerDomars = Number(c.domars || 0);
    const supplyRows = supplies.map((sup) => {
      const ownedQty = countOwnedItem(c.inventory, sup.name);
      const cost = Number(sup.cost_domars || 0);
      const priceInfo = formatPriceWithDiscount(cost, sup.base_cost_domars);
      const canAfford = explorerDomars >= cost;

      return el(
        "li",
        { className: "char-inv-item", style: "flex-wrap: wrap; gap: 10px;" },
        el(
          "div",
          { className: "item-with-icon", style: "flex: 1 1 220px;" },
          buildItemIcon(sup.name, sup.id === "trail-rations" ? "supply" : "medical", "is-sm"),
          el(
            "div",
            {},
            el(
              "div",
              { className: "card-meta" },
              el("strong", {}, sup.name),
              ownedQty > 0
                ? el("span", { className: "badge badge-ok" }, `Owned ×${ownedQty}`)
                : null,
              priceInfo.discounted
                ? el("span", { className: "badge badge-ok" }, priceInfo.free ? "Free" : `Was ${priceInfo.base}D`)
                : null
            ),
            el("div", { className: "muted", style: "font-size: 0.79rem; margin-top: 2px;" }, sup.desc || sup.notes || "")
          )
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            disabled: state.busy || Boolean(lockMsg) || !canAfford,
            title: lockMsg || (canAfford ? `Buy 1x ${sup.name}` : `Needs ${cost} Domars`),
            onClick: () =>
              runHavenAction(
                { action: "buy_supply", item_id: sup.id },
                { sfx: "coin_clink", toastVariant: "ok" }
              ),
          },
          priceInfo.free ? "Claim (Free)" : `Buy (${priceInfo.text})`
        )
      );
    });

    const suppliesPanel = el(
      "section",
      { className: "panel" },
      el(
        "div",
        { style: "display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-bottom: 12px;" },
        el(
          "div",
          { style: "display: flex; align-items: center; gap: 12px;" },
          buildNpcAvatar(docVex, "haven-npc-avatar"),
          el(
            "div",
            {},
            el("p", { className: "eyebrow", style: "margin: 0;" }, "Field Medical & Survival Stock"),
            el("h2", { style: "margin: 2px 0 0; font-size: 1.15rem;" }, "Doc Vex's Field Supplies")
          )
        ),
        el("span", { className: "badge badge-gold" }, `${fmtNum(explorerDomars)} Domars`)
      ),
      el("ul", { className: "char-inv-list", style: "margin: 0;" }, ...supplyRows)
    );

    const topGrid = el("div", { className: "haven-market-grid" }, rustjawPanel, suppliesPanel);

    // 2.25. Broken Spindle Shared Colony Locker (Persistent Cross-Explorer Cache)
    const sharedLockerPanel = renderSharedHavenLockerPanel({
      character: c,
      sharedHaven: h.shared_haven || null,
      ctx,
      onUpdated: handleSharedHavenUpdated,
    });

    // 2.5. Character-Scoped Logistics & Solar Reload Bench
    const logisticsReloadPanel = h.logistics
      ? renderLogisticsReloadPanel({
          character: c,
          logistics: h.logistics,
          ctx,
          compact: false,
          onBeforeSync: (res) => {
            if (res?.character) state.char = res.character;
            if (res?.logistics && state.haven) {
              state.haven = { ...state.haven, logistics: res.logistics };
            }
          },
          onChanged: async (res) => {
            if (!res) {
              await loadHaven(state.loadedCharId || state.charId);
              return;
            }
            await refreshHaven({ updatedChar: res.character || null });
          },
        })
      : null;

    // 3. Armory & Pack Outfitter
    const armoryPanel = renderArmoryPanel(lockMsg);

    // 4. Wasteland Trading Post (Artifacts, Repairs & Gold Exchange)
    const tradingPostMount = el("div", { style: "margin-top: 12px;" });
    const mountTradingPostContent = () => {
      clearEl(tradingPostMount);
      renderHavenTradingPostPanel(tradingPostMount, ctx, {
        character: state.char,
        locked: Boolean(lockMsg),
        lockMessage: lockMsg || "",
        onExamineRelic: (relicOpts) => {
          state.benchRelicIndex =
            Number.isInteger(relicOpts?.inventoryIndex) ? relicOpts.inventoryIndex : null;
          switchTab("bench");
        },
        onTradeComplete: async (res) => {
          await refreshHaven({ updatedChar: res?.character || null });
        },
      });
    };

    const tradingPostDetails = el(
      "details",
      { className: "panel char-log-drawer", open: state.tradingPostOpen },
      el(
        "summary",
        { style: "font-weight: 600; color: var(--gold); cursor: pointer;" },
        "Wasteland Trading Post — Buy/Sell Identified Artifacts, Repairs & Gold Exchange"
      ),
      tradingPostMount
    );
    tradingPostDetails.addEventListener("toggle", () => {
      state.tradingPostOpen = tradingPostDetails.open;
      if (tradingPostDetails.open) {
        playSfx(ctx, "panel_shift");
        mountTradingPostContent();
      }
    });
    if (state.tradingPostOpen) {
      mountTradingPostContent();
    }

    const fieldGearPanel =
      Array.isArray(h.field_abilities) && h.field_abilities.length > 0
        ? renderFieldGearConsole({
            character: c,
            expedition: null,
            fieldAbilities: h.field_abilities,
            ctx,
            compact: true,
            onUpdated: async (res) => {
              await refreshHaven({ updatedChar: res?.character || null });
            },
          })
        : null;

    return el(
      "div",
      { className: "haven-stage" },
      topGrid,
      sharedLockerPanel,
      logisticsReloadPanel,
      fieldGearPanel,
      armoryPanel,
      tradingPostDetails
    );
  }

  function renderArmoryPanel(lockMsg) {
    const c = state.char;
    const outfitter = state.outfitter;
    const explorerDomars = Number(c.domars || 0);

    async function doEquipApi(endpoint, payload, sfx = "panel_shift") {
      if (state.busy) return;
      const actionCharId = guardActionChar();
      if (!actionCharId) return;

      state.busy = true;
      state.errorBanner = "";
      renderStage();
      try {
        const res = await ctx.apiJson(endpoint, {
          method: "POST",
          body: JSON.stringify({
            char_id: actionCharId,
            expected_revision: c.inventory_revision ?? null,
            ...payload,
          }),
        });
        const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
        if (!isMounted || (activeAfter && activeAfter !== actionCharId)) {
          state.busy = false;
          return;
        }
        const updatedSheet = res?.character || (res?.id ? res : null);
        playSfx(ctx, sfx);
        const msg =
          res?.message ||
          (updatedSheet ? `Gear updated — Effective AC ${updatedSheet.armor_class}.` : "Gear updated.");
        showToast(msg, "ok", 3200);
        state.busy = false;
        await refreshHaven({ updatedChar: updatedSheet });
      } catch (err) {
        const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
        if (!isMounted || (activeAfter && activeAfter !== actionCharId)) {
          state.busy = false;
          return;
        }
        state.busy = false;
        if (err?.status === 409) {
          state.errorBanner = "Pack changed in another view — refreshed latest gear.";
          showToast(state.errorBanner, "warn", 3600);
          await refreshHaven();
          return;
        }
        state.errorBanner = err.message || "Could not equip item.";
        showToast(state.errorBanner, "danger", 3600);
        renderStage();
      }
    }

    // Current Equipped Summary
    const equippedWeapons = Array.isArray(c.equipped_weapons) ? c.equipped_weapons : [];
    const equippedArmor = c.equipped_armor || null;
    const hasShield = Boolean(c.equipped_shield);

    const equippedChips = [];
    if (equippedWeapons.length > 0) {
      for (const w of equippedWeapons) {
        equippedChips.push(
          el(
            "div",
            { className: "char-inv-item", style: "flex: 1 1 220px;" },
            el(
              "div",
              { className: "item-with-icon" },
              buildItemIcon(w, "weapon", "is-sm"),
              el(
                "div",
                {},
                el("strong", {}, w.name),
                el(
                  "div",
                  { className: "muted", style: "font-size: 0.77rem;" },
                  `WC ${w.weapon_class} · DMG ${w.damage_dice}${w.shots_remaining != null ? ` · ${w.shots_remaining} shots` : ""}`
                )
              )
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-chip btn-sm",
                disabled: state.busy,
                onClick: () =>
                  doEquipApi("/api/combat/equip", {
                    action: "unequip_weapon",
                    item_id: w.id,
                    item_uid: w.item_uid || null,
                  }),
              },
              "Unequip"
            )
          )
        );
      }
    } else {
      equippedChips.push(
        el("div", { className: "char-inv-item muted" }, "No weapon equipped — grab a spear, blade, or blaster below!")
      );
    }

    const armorRow = el(
      "div",
      { className: "char-inv-item", style: "flex-wrap: wrap;" },
      el(
        "div",
        { className: "item-with-icon" },
        buildItemIcon(equippedArmor || "Unarmored", "armor", "is-sm"),
        el(
          "div",
          { className: "card-meta" },
          el("strong", {}, equippedArmor ? equippedArmor.name : "Unarmored (Base AC 10)"),
          el("span", { className: "badge badge-gold" }, `Effective AC ${c.armor_class ?? 10}`),
          hasShield ? el("span", { className: "badge badge-ok" }, "Shield (-1 AC)") : null
        )
      ),
      el(
        "div",
        { className: "card-meta" },
        equippedArmor
          ? el(
              "button",
              {
                type: "button",
                className: "btn btn-chip btn-sm",
                disabled: state.busy,
                onClick: () => doEquipApi("/api/combat/equip", { action: "unequip_armor" }),
              },
              "Unequip Armor"
            )
          : null,
        hasShield
          ? el(
              "button",
              {
                type: "button",
                className: "btn btn-chip btn-sm",
                disabled: state.busy,
                onClick: () =>
                  doEquipApi("/api/combat/equip", {
                    action: "toggle_shield",
                    spend_domars: false,
                  }),
              },
              "Unequip Shield"
            )
          : null
      )
    );

    // Owned Equippable Pack Items (1-click Equip via POST /api/combat/equip-inventory!)
    const packEquippables = [];
    if (outfitter && Array.isArray(c.inventory)) {
      c.inventory.forEach((slot, idx) => {
        if (!slot || Number(slot.quantity || 0) <= 0) return;
        const match = matchEquippableCatalogEntry(outfitter, slot.name);
        if (!match) return;
        packEquippables.push({ slot, idx, match });
      });
    }

    const ownedPackSection =
      packEquippables.length > 0
        ? el(
            "div",
            { style: "margin: 14px 0;" },
            el(
              "h3",
              { style: "margin: 0 0 8px; font-size: 0.95rem; color: var(--gold);" },
              `Equip from Owned Pack (${packEquippables.length})`
            ),
            el(
              "ul",
              { className: "char-inv-list", style: "margin: 0;" },
              ...packEquippables.map(({ slot, idx, match }) => {
                const cond = parseConditionFromNotes(slot.notes);
                const shotsLabel = formatItemShotsLabel(slot);
                const statsText =
                  match.kind === "weapon"
                    ? `WC ${match.item.weapon_class} · DMG ${match.item.damage_dice}`
                    : match.kind === "armor"
                      ? `Base AC ${match.item.base_ac}`
                      : "Shield (-1 AC)";
                return el(
                  "li",
                  { className: "char-inv-item", style: "flex-wrap: wrap;" },
                  el(
                    "div",
                    { className: "item-with-icon" },
                    buildItemIcon(match.item || slot.name, match.kind, "is-sm"),
                    el(
                      "div",
                      {},
                      el(
                        "div",
                        { className: "card-meta" },
                        el("strong", {}, slot.name),
                        Number(slot.quantity) > 1
                          ? el("span", { className: "badge" }, `×${slot.quantity}`)
                          : null,
                        el("span", { className: "badge badge-gold" }, statsText),
                        shotsLabel ? el("span", { className: "badge" }, shotsLabel) : null,
                        cond
                          ? el("span", { className: "badge" }, `${cond.condition} (${cond.chance_of_functioning}%)`)
                          : null
                      ),
                      slot.notes
                        ? el("div", { className: "muted", style: "font-size: 0.78rem;" }, slot.notes)
                        : null
                    )
                  ),
                  el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-primary btn-sm",
                      disabled: state.busy,
                      onClick: () =>
                        doEquipApi(
                          "/api/combat/equip-inventory",
                          { inventory_index: idx, item_uid: slot.item_uid || null },
                          "panel_shift"
                        ),
                    },
                    "Equip"
                  )
                );
              })
            )
          )
        : null;

    // Outfitter Catalog Buy & Equip Tabs
    let outfitterSection = null;
    if (outfitter) {
      const activeCat =
        OUTFITTER_TABS.find((t) => t.key === state.outfitterTab) || OUTFITTER_TABS[0];
      const tabBtns = el(
        "div",
        { className: "subtab-bar", style: "margin: 12px 0 10px;" },
        ...OUTFITTER_TABS.map((t) =>
          el(
            "button",
            {
              type: "button",
              className: state.outfitterTab === t.key ? "btn btn-primary btn-sm" : "btn btn-secondary btn-sm",
              onClick: () => {
                state.outfitterTab = t.key;
                playSfx(ctx, "panel_shift");
                renderStage();
              },
            },
            t.label
          )
        )
      );

      const items = Array.isArray(outfitter[activeCat.key]) ? outfitter[activeCat.key] : [];
      const rows = [];

      if (activeCat.includeShield && outfitter.shield) {
        const shieldCost = Number(outfitter.shield.domars_cost || 50);
        const canAfford = explorerDomars >= shieldCost;
        rows.push(
          el(
            "li",
            { className: "char-inv-item", style: "flex-wrap: wrap;" },
            el(
              "div",
              { className: "item-with-icon", style: "flex: 1 1 260px;" },
              buildItemIcon(outfitter.shield, "shield", "is-sm"),
              el(
                "div",
                {},
                el(
                  "div",
                  { className: "card-meta" },
                  el("strong", {}, "Shield"),
                  el("span", { className: "badge badge-ok" }, "-1 AC"),
                  el("span", { className: "badge badge-gold" }, `${shieldCost} Domars`)
                ),
                el("div", { className: "muted", style: "font-size: 0.78rem;" }, outfitter.shield.notes || "")
              )
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary btn-sm",
                disabled: state.busy || Boolean(lockMsg) || hasShield || !canAfford,
                title: lockMsg || (hasShield ? "Shield already equipped" : `Buy Shield for ${shieldCost} Domars`),
                onClick: () =>
                  doEquipApi(
                    "/api/combat/equip",
                    { action: "toggle_shield", spend_domars: true },
                    "coin_clink"
                  ),
              },
              hasShield ? "Equipped" : `Buy & Equip (${shieldCost}d)`
            )
          )
        );
      }

      for (const item of items) {
        const cost = Number(item.domars_cost || 0);
        const canAfford = cost <= 0 || explorerDomars >= cost;
        const actionName = activeCat.isArmor ? "equip_armor" : "equip_weapon";
        const badges = [];
        if (activeCat.isArmor) {
          badges.push(el("span", { className: "badge badge-gold" }, `AC ${item.base_ac}`));
        } else {
          badges.push(el("span", { className: "badge badge-gold" }, `WC ${item.weapon_class}`));
          badges.push(el("span", { className: "badge" }, `DMG ${item.damage_dice}`));
          if (item.range_m != null) {
            badges.push(el("span", { className: "badge" }, `${item.range_m}m`));
          }
          if (item.max_shots != null) {
            badges.push(el("span", { className: "badge" }, `${item.max_shots} shots`));
          }
        }
        if (cost > 0) {
          badges.push(el("span", { className: "badge badge-gold" }, `${cost} Domars`));
        } else {
          badges.push(el("span", { className: "badge" }, "Salvage Only"));
        }

        const btnLabel = cost > 0 ? `Buy & Equip (${cost}d)` : "Salvage Relic";
        rows.push(
          el(
            "li",
            { className: "char-inv-item", style: "flex-wrap: wrap;" },
            el(
              "div",
              { className: "item-with-icon", style: "flex: 1 1 260px;" },
              buildItemIcon(item, activeCat.isArmor ? "armor" : "weapon", "is-sm"),
              el(
                "div",
                {},
                el("div", { className: "card-meta" }, el("strong", {}, item.name), ...badges),
                item.notes
                  ? el("div", { className: "muted", style: "font-size: 0.78rem; margin-top: 2px;" }, item.notes)
                  : null
              )
            ),
            cost > 0
              ? el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary btn-sm",
                    disabled: state.busy || Boolean(lockMsg) || !canAfford,
                    title: lockMsg || (canAfford ? `Buy & equip ${item.name}` : `Needs ${cost} Domars`),
                    onClick: () =>
                      doEquipApi(
                        "/api/combat/equip",
                        { action: actionName, item_id: item.id, spend_domars: true },
                        "coin_clink"
                      ),
                  },
                  btnLabel
                )
              : el("span", { className: "muted", style: "font-size: 0.78rem;" }, "Find in Ruins / Trading Post")
          )
        );
      }

      const defaultOutfitterOpen = equippedWeapons.length === 0 || !equippedArmor;
      const outfitterIsOpen =
        state.outfitterOpen !== null ? Boolean(state.outfitterOpen) : defaultOutfitterOpen;
      outfitterSection = el(
        "details",
        {
          className: "panel char-log-drawer haven-armory-drawer",
          open: outfitterIsOpen,
        },
        el(
          "summary",
          { className: "haven-armory-summary" },
          "Haven Quartermaster Armory (1978 Standard Gear)"
        ),
        tabBtns,
        el(
          "ul",
          { className: "char-inv-list", style: "margin: 0; max-height: 360px; overflow-y: auto;" },
          ...rows
        )
      );
      outfitterSection.addEventListener("toggle", () => {
        state.outfitterOpen = outfitterSection.open;
      });
    }

    return el(
      "section",
      { className: "panel" },
      el(
        "div",
        { className: "char-sheet-header", style: "margin-bottom: 10px;" },
        el(
          "div",
          {},
          el("p", { className: "eyebrow", style: "margin: 0;" }, "Weapons, Armor & Pack Loadout"),
          el("h2", { style: "margin: 2px 0 0; font-size: 1.15rem;" }, "Armory & Pack Outfitter")
        ),
        el(
          "div",
          { className: "card-meta" },
          el("span", { className: "badge badge-gold" }, `AC ${c.armor_class ?? 10}`),
          el("span", { className: "badge" }, `${fmtNum(explorerDomars)} Domars`)
        )
      ),
      armorRow,
      el(
        "div",
        { style: "display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px;" },
        ...equippedChips
      ),
      ownedPackSection,
      outfitterSection
    );
  }

  /* ---------------- TAB 3: ARTIFACT BENCH (EMBEDDED INLINE!) ---------------- */

  function renderBenchTab() {
    const c = state.char;
    const h = state.haven || {};
    const npcs = Array.isArray(h.npcs) ? h.npcs : [];
    const orla = findNpcByShortId(npcs, "orla") || {
      name: "Shaman Orla",
      portrait_url: "/assets/images/npcs/orla.png",
      glyph: "❖",
    };
    const rustjaw = findNpcByShortId(npcs, "rustjaw") || {
      name: "Old Rustjaw",
      portrait_url: "/assets/images/npcs/rustjaw.png",
      glyph: "◈",
    };

    const unidCount = Math.max(
      (h.unidentified_relics || []).length,
      countUnidentifiedRelics(c.inventory)
    );

    if (unidCount === 0 && !state.practiceBenchOpen) {
      return el(
        "section",
        { className: "panel", style: "text-align: center; padding: 28px 22px;" },
        el(
          "div",
          { style: "display: flex; justify-content: center; gap: 14px; margin-bottom: 14px;" },
          buildNpcAvatar(orla, "haven-npc-avatar"),
          buildNpcAvatar(rustjaw, "haven-npc-avatar")
        ),
        el("p", { className: "eyebrow", style: "margin: 0;" }, "Haven Artifact Workbench"),
        el("h2", { style: "margin: 4px 0 8px;" }, "The Examination Bench Stands Clear"),
        el(
          "p",
          { className: "muted", style: "max-width: 560px; margin: 0 auto 16px; line-height: 1.55;" },
          "Old Rustjaw's brass calipers and Shaman Orla's 1978 Examination Charts (A, B, and C) sit ready under the lantern hood. Venture into pre-Collapse ruins, defeat mutant guardians, or breach an Ancient Vault spire to haul mystery relics right back to this bench!"
        ),
        el(
          "div",
          { className: "card-meta", style: "justify-content: center; gap: 10px;" },
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              onClick: () => switchTab("gate"),
            },
            "Go to Deploy Gate (Salvage Ruins) →"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary",
              onClick: () => {
                state.practiceBenchOpen = true;
                playSfx(ctx, "panel_shift");
                renderStage();
              },
            },
            "Open Bench Charts Anyway"
          )
        )
      );
    }

    const benchHost = el("div", { className: "haven-stage" });

    const preselectedIdx = state.benchRelicIndex;
    state.benchRelicIndex = null;

    Promise.resolve(
      renderInlineArtifactExaminer(benchHost, ctx, {
        character: c,
        inventoryIndex: preselectedIdx,
        locationLabel: "Haven Artifact Bench",
        allowSell: !Boolean(servicesLockedReason()),
        allowManualSelect: state.practiceBenchOpen,
        onNavigateToMarket: () => switchTab("market"),
        onComplete: async (result) => {
          state.practiceBenchOpen = false;
          await refreshHaven({
            updatedChar: result?.character || null,
            preserveBench: true,
          });
        },
      })
    ).then((handle) => {
      if (!isMounted || state.activeTab !== "bench") {
        if (handle && typeof handle.destroy === "function") handle.destroy();
        return;
      }
      activeBenchHandle = handle || null;
    });

    return benchHost;
  }

  /* ---------------- TAB 4: MED-BAY & ROBOT BAY ---------------- */

  function renderBaysTab() {
    const c = state.char;
    const h = state.haven || {};
    const npcs = Array.isArray(h.npcs) ? h.npcs : [];
    const docVex = findNpcByShortId(npcs, "doc_vex") || {
      name: "Doc Vex & Cog",
      role: "Haven Clinic & Robot Bay",
      portrait_url: "/assets/images/npcs/doc_vex.png",
      glyph: "✚",
    };
    const lockMsg = servicesLockedReason();
    const remoteMedLocked = Boolean(h.in_active_expedition && !h.at_haven);
    const remoteMedHint = "Available when standing at Haven Outpost (0,0)";
    const med = h.medical_status || {};
    const curHp = Number(c.current_hp ?? med.current_hp ?? 0);
    const maxHp = Math.max(1, Number(c.max_hp ?? med.max_hp ?? 1));
    const fallen = isExplorerFallen(c) || Boolean(med.is_fallen);
    const inExp = Boolean(h.in_active_expedition);
    const mediKitsOwned =
      countOwnedItem(c.inventory, "Medi-Kit") +
      countOwnedItem(c.inventory, "Medikit") +
      countOwnedItem(c.inventory, "Medical Kit");
    const antidoteOwned =
      countOwnedItem(c.inventory, "Field Antidote") +
      countOwnedItem(c.inventory, "Antidote");
    const curInOwned = countOwnedItem(c.inventory, "Cur-In Dose");
    const activeHazards = Array.isArray(c.active_hazards) ? c.active_hazards : [];
    const inStasis = activeHazards.some((hz) => hz && normalizeName(hz.kind) === "stasis");

    async function runMedicalEndpoint(endpoint, payload, sfx = "heal_chime") {
      if (state.busy) return;
      const actionCharId = guardActionChar();
      if (!actionCharId) return;

      state.busy = true;
      state.errorBanner = "";
      renderStage();
      try {
        const res = await ctx.apiJson(endpoint, {
          method: "POST",
          body: JSON.stringify({ char_id: actionCharId, ...payload }),
        });
        const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
        if (!isMounted || (activeAfter && activeAfter !== actionCharId)) {
          state.busy = false;
          return;
        }
        playSfx(ctx, sfx);
        const msg =
          res?.flavor_line || res?.note || res?.summary || "Medical treatment completed.";
        showToast(msg, "ok", 4000);
        state.busy = false;
        await refreshHaven({ updatedChar: res?.character || null });
      } catch (err) {
        const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
        if (!isMounted || (activeAfter && activeAfter !== actionCharId)) {
          state.busy = false;
          return;
        }
        state.busy = false;
        state.errorBanner = err.message || "Medical treatment failed.";
        playSfx(ctx, "hazard_alarm");
        showToast(state.errorBanner, "danger", 3600);
        renderStage();
      }
    }

    // Left Card: Doc Vex's Clinic
    const hazardNodes = activeHazards.map((hz) => {
      const kind = normalizeName(hz.kind);
      if (kind === "poisoned" || kind === "paralytic_poison") {
        const pInt = Math.max(3, Math.min(18, Math.round(Number(hz.intensity ?? 10))));
        const intInput = el("input", {
          type: "number",
          min: "3",
          max: "18",
          value: String(pInt),
          "aria-label": "Antidote intensity",
        });
        return el(
          "div",
          { className: "survival-hazard-card is-danger" },
          el(
            "div",
            { className: "survival-hazard-info" },
            el("strong", {}, kind === "paralytic_poison" ? "Paralytic Poison" : "Lethal Poison"),
            el("span", { className: "badge badge-danger" }, `Intensity ${pInt}`),
            hz.source ? el("span", { className: "muted survival-hazard-src" }, hz.source) : null
          ),
          el(
            "div",
            { className: "survival-actions" },
            intInput,
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary btn-sm",
                disabled: state.busy || antidoteOwned <= 0,
                title:
                  antidoteOwned > 0
                    ? "Consume 1 Field Antidote from pack"
                    : "Buy Field Antidote in Market tab",
                onClick: () =>
                  runMedicalEndpoint("/api/expedition/survival/antidote", {
                    antidote_intensity: Math.max(3, Math.min(18, Number(intInput.value) || pInt)),
                    use_cur_in_dose: false,
                    ...(hz.id ? { hazard_id: hz.id } : {}),
                  }),
              },
              `Antidote (${antidoteOwned})`
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary btn-sm",
                disabled: state.busy || curInOwned <= 0,
                title: curInOwned > 0 ? "100% cure, 0 HP damage" : "Buy Cur-In Dose in Market tab",
                onClick: () =>
                  runMedicalEndpoint("/api/expedition/survival/antidote", {
                    use_cur_in_dose: true,
                    ...(hz.id ? { hazard_id: hz.id } : {}),
                  }),
              },
              `Cur-In (${curInOwned})`
            )
          )
        );
      }

      if (kind === "pending_mutation") {
        const mut = hz.mutation || {};
        return el(
          "div",
          { className: "survival-hazard-card is-warn" },
          el(
            "div",
            { className: "survival-hazard-info" },
            el("strong", {}, `Pending Mutation: ${mut.name || "Radiation Mutation"}`),
            el("span", { className: "badge badge-warn" }, `${hz.days_remaining ?? 7}d`)
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              disabled: state.busy,
              onClick: () =>
                runMedicalEndpoint(
                  "/api/expedition/survival/medical",
                  { device_mode: "manifest_mutations" },
                  "artifact_ping"
                ),
            },
            "Manifest Now"
          )
        );
      }

      if (kind === "stasis") {
        return el(
          "div",
          { className: "survival-hazard-card is-stasis" },
          el(
            "div",
            { className: "survival-hazard-info" },
            el("strong", {}, "Suspended in Stasis Chamber"),
            el("span", { className: "badge badge-barrier" }, "Timers Paused")
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              disabled: state.busy || remoteMedLocked,
              title: remoteMedLocked ? remoteMedHint : "Exit Stasis Chamber",
              onClick: () =>
                runMedicalEndpoint("/api/expedition/survival/medical", {
                  device_mode: "stasis_chamber",
                }),
            },
            "Exit Stasis"
          )
        );
      }

      return el(
        "div",
        { className: "survival-hazard-card is-danger" },
        el(
          "div",
          { className: "survival-hazard-info" },
          el("strong", {}, kind ? kind.replace(/_/g, " ") : "Radiation Hazard"),
          hz.intensity != null ? el("span", { className: "badge badge-danger" }, `Int ${hz.intensity}`) : null,
          hz.note ? el("span", { className: "muted survival-hazard-src" }, hz.note) : null
        )
      );
    });

    const clinicCard = el(
      "section",
      { className: "panel" },
      el(
        "div",
        { style: "display: flex; align-items: center; gap: 12px; margin-bottom: 12px;" },
        buildNpcAvatar(docVex, "haven-npc-avatar"),
        el(
          "div",
          {},
          el("p", { className: "eyebrow", style: "margin: 0;" }, "Haven Triage & Ancient Protocols"),
          el("h2", { style: "margin: 2px 0 0; font-size: 1.15rem;" }, "Doc Vex's Clinic")
        )
      ),
      fallen
        ? el(
            "div",
            { className: "char-banner char-banner-error", role: "alert", style: "margin-bottom: 10px;" },
            "Explorer is FALLEN (0 HP or fatal radiation/toxin). Rest by the Haven Hearth, use a Medi-Kit, or engage the Rejuv-Chamber / Life Ray to stabilize!"
          )
        : null,
      buildProgressBar({
        label: "Explorer Hit Points",
        current: curHp,
        max: maxHp,
        variant: "chassis",
      }),
      (() => {
        const restCost = Math.max(0, Number(med.rest_cost_domars ?? 0) || 0);
        const restFeeLabel = restCost > 0 ? `${restCost}D · Harsh Wastes` : "Free";
        const restDisabled =
          state.busy || remoteMedLocked || Boolean(lockMsg) || (!fallen && curHp >= maxHp);
        const restTitle =
          (remoteMedLocked ? remoteMedHint : lockMsg) ||
          (!fallen && curHp >= maxHp
            ? "Explorer is already at full HP"
            : inExp
              ? `Rest inside Haven stockade (2d6 HP + stabilize · ${restFeeLabel})`
              : `Full Haven clinic recovery & stabilization (${restFeeLabel})`);
        return el(
          "div",
          { className: "card-meta", style: "margin: 12px 0;" },
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              disabled: restDisabled,
              title: restTitle,
              onClick: () =>
                runHavenAction(
                  { action: "rest_heal" },
                  { sfx: "heal_chime", toastVariant: "ok", showDialogue: true, npcHint: docVex }
                ),
            },
            inExp
              ? `Rest by Haven Hearth (2d6 · ${restFeeLabel})`
              : `Rest by Haven Hearth (Full Heal · ${restFeeLabel})`
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              disabled: state.busy || !hasMediKitInPack(c.inventory),
              title:
                mediKitsOwned > 0
                  ? "Use 1 Medi-Kit from pack (3d6 HP)"
                  : "Buy a Medi-Kit in Quartermaster & Market (35d)",
              onClick: () =>
                runMedicalEndpoint("/api/combat/heal", { mode: "medi_kit" }, "heal_chime"),
            },
            `Use Medi-Kit (3d6 · ×${mediKitsOwned})`
          )
        );
      })(),
      el(
        "div",
        { style: "margin-top: 12px;" },
        el(
          "div",
          { className: "survival-panel-head", style: "margin-bottom: 8px;" },
          el("strong", { style: "font-size: 0.88rem;" }, "Active Hazards & Radiation"),
          activeHazards.length === 0
            ? el("span", { className: "badge badge-ok" }, "Vitals Clear")
            : el("span", { className: "badge badge-danger" }, `${activeHazards.length} Active`)
        ),
        hazardNodes.length > 0
          ? el("div", { className: "survival-hazard-list" }, ...hazardNodes)
          : el("p", { className: "muted", style: "margin: 0; font-size: 0.84rem;" }, "No active poisons, radiation burns, or pending mutations.")
      ),
      el(
        "div",
        { style: "margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--line);" },
        el(
          "div",
          { className: "card-meta", style: "justify-content: space-between; align-items: center; margin-bottom: 8px;" },
          el("p", { className: "eyebrow", style: "margin: 0;" }, "Ancient Medical Protocols"),
          remoteMedLocked ? renderStatusPill(remoteMedHint, "warn") : null
        ),
        el(
          "div",
          { className: "survival-actions" },
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              disabled: state.busy || remoteMedLocked,
              title: remoteMedLocked ? remoteMedHint : "Full heal and purge hazards at Haven Med-Bay",
              onClick: () =>
                runMedicalEndpoint("/api/expedition/survival/medical", {
                  device_mode: "rejuv_chamber",
                }),
            },
            med.rejuv_cost_domars !== undefined && med.rejuv_cost_domars !== null
              ? `Rejuv-Chamber (${formatPriceWithDiscount(med.rejuv_cost_domars, med.base_rejuv_cost_domars).text})`
              : "Rejuv-Chamber (Full Heal & Purge)"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              disabled: state.busy || inStasis || remoteMedLocked,
              title: remoteMedLocked ? remoteMedHint : "Pause hazard timers in Haven Stasis Chamber",
              onClick: () =>
                runMedicalEndpoint("/api/expedition/survival/medical", {
                  device_mode: "stasis_chamber",
                }),
            },
            inStasis ? "In Stasis" : "Stasis Chamber"
          ),
          el(
            "button",
            {
              type: "button",
              className: fallen ? "btn btn-primary btn-sm" : "btn btn-secondary btn-sm",
              disabled: state.busy || remoteMedLocked,
              title: remoteMedLocked ? remoteMedHint : "Revive or restore explorer at Haven Med-Bay",
              onClick: () =>
                runMedicalEndpoint("/api/expedition/survival/medical", {
                  device_mode: "life_ray",
                }),
            },
            "Life Ray (Revive / Restore)"
          )
        )
      )
    );

    // Right Card: Companion Robot Bay
    const companions = Array.isArray(c.companions) ? c.companions : [];
    const activeComp = getActiveCompanion(c);
    const destroyedComp = companions.filter((entry) => isCompanionDestroyed(entry)).slice(-1)[0] || null;
    let robotBayBody = null;

    if (activeComp) {
      const compCurHp = getCompanionCurrentHp(activeComp);
      const compMaxHp = getCompanionMaxHp(activeComp);
      const scrCur = getCompanionScreenHp(activeComp);
      const scrMax = getCompanionScreenMaxHp(activeComp);
      const degTier = getCompanionDegradationTier(activeComp);
      const kills = Math.max(0, Number(activeComp.kills || 0));
      const repInfo = h.companion_repair;
      const needsRepair =
        Boolean(repInfo?.needs_repair) || compCurHp < compMaxHp || (scrMax > 0 && scrCur < scrMax);
      const repCost = Number(repInfo?.cost_domars || 0);
      const repPrice = formatPriceWithDiscount(repCost, repInfo?.base_cost_domars);
      const canAffordRep = Number(c.domars || 0) >= repCost;
      const robotSlug = activeComp.slug || activeComp.id || "";
      const tierLabel = COMPANION_TIER_LABELS[activeComp.tier] || "";
      const features = getCompanionFeatures(activeComp);
      const weaponsText =
        Array.isArray(activeComp.weapons) && activeComp.weapons.length > 0
          ? activeComp.weapons.join(", ")
          : "Standard manipulators";

      robotBayBody = el(
        "div",
        { className: "char-slot-card companion-active-card" },
        el(
          "div",
          { className: "companion-active-id", style: "margin-bottom: 10px;" },
          el("img", {
            className: "companion-portrait-lg",
            src: resolveCompanionPortraitUrl(activeComp),
            alt: activeComp.name || "Companion Robot",
            onError: (ev) => {
              ev.currentTarget.hidden = true;
            },
          }),
          el(
            "div",
            {},
            el("strong", { className: "companion-active-name" }, activeComp.name || "Companion Robot"),
            el(
              "div",
              { className: "muted", style: "font-size: 0.82rem;" },
              `${activeComp.classification || activeComp.chassis_type || "Robotic Unit"}${tierLabel ? ` · ${tierLabel}` : ""}`
            ),
            el(
              "div",
              { className: "card-meta", style: "margin-top: 6px;" },
              el("span", { className: "badge badge-gold" }, `AC ${activeComp.armor_class ?? "—"}`),
              el("span", { className: "badge" }, `Stage ${activeComp.security_stage ?? 1} I.D.`),
              degTier > 0
                ? el("span", { className: "badge badge-warn" }, `Degraded -${degTier}`)
                : el("span", { className: "badge badge-ok" }, "Nominal"),
              kills > 0 ? el("span", { className: "badge badge-gold" }, `Kills: ${kills}`) : null
            )
          )
        ),
        el(
          "div",
          { className: "companion-meters-grid", style: "margin-bottom: 10px;" },
          buildProgressBar({
            label: "Chassis HP",
            current: compCurHp,
            max: compMaxHp,
            variant: "chassis",
          }),
          scrMax > 0
            ? buildProgressBar({
                label: "Energy Screen",
                current: scrCur,
                max: scrMax,
                variant: "screen",
              })
            : null
        ),
        el(
          "p",
          { className: "muted", style: "margin: 0 0 6px; font-size: 0.82rem;" },
          el("strong", {}, "Armament: "),
          weaponsText
        ),
        features.length > 0
          ? el(
              "div",
              { className: "card-meta companion-feature-pills", style: "margin-bottom: 10px;" },
              ...features.map((f) => el("span", { className: "badge badge-barrier" }, f))
            )
          : null,
        el(
          "div",
          { className: "card-meta" },
          needsRepair
            ? el(
                "button",
                {
                  type: "button",
                  className: "btn btn-primary btn-sm",
                  disabled: state.busy || Boolean(lockMsg) || !canAffordRep,
                  title: lockMsg || (canAffordRep ? `Repair robot for ${repCost} Domars` : `Needs ${repCost} Domars`),
                  onClick: () =>
                    runHavenAction(
                      { action: "repair_companion" },
                      { sfx: "heal_chime", toastVariant: "ok", showDialogue: true, npcHint: COG_NPC_PROFILE }
                    ),
                },
                `⚙ Repair Robot (${repPrice.text})`
              )
            : el("span", { className: "badge badge-ok" }, "Chassis & Screen 100%"),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-danger btn-sm",
              disabled: state.busy || !robotSlug,
              onClick: async () => {
                if (!state.confirmReleaseCompanion) {
                  state.confirmReleaseCompanion = true;
                  renderStage();
                  return;
                }
                const actionCharId = guardActionChar();
                if (!actionCharId) return;
                state.busy = true;
                state.confirmReleaseCompanion = false;
                renderStage();
                try {
                  const updated = await ctx.apiJson(
                    `/api/workshop/assign-robot/${encodeURIComponent(actionCharId)}/${encodeURIComponent(robotSlug)}`,
                    { method: "DELETE" }
                  );
                  const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
                  if (!isMounted || (activeAfter && activeAfter !== actionCharId)) {
                    state.busy = false;
                    return;
                  }
                  playSfx(ctx, "panel_shift");
                  showToast(`Released companion "${activeComp.name}". Bay slot unlocked.`, "gold", 3400);
                  state.busy = false;
                  await refreshHaven({ updatedChar: updated });
                } catch (err) {
                  const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
                  if (!isMounted || (activeAfter && activeAfter !== actionCharId)) {
                    state.busy = false;
                    return;
                  }
                  state.busy = false;
                  state.errorBanner = err.message || "Could not release companion.";
                  showToast(state.errorBanner, "danger", 3400);
                  renderStage();
                }
              },
            },
            state.confirmReleaseCompanion ? "Confirm Release?" : "Release Companion"
          )
        )
      );
    } else {
      const wreckBanner = destroyedComp
        ? el(
            "div",
            { className: "companion-wreck-banner", style: "margin-bottom: 10px;" },
            el("img", {
              className: "companion-portrait-wreck",
              src: resolveCompanionPortraitUrl(destroyedComp),
              alt: "Destroyed companion wreck",
              onError: (ev) => {
                ev.currentTarget.hidden = true;
              },
            }),
            el(
              "span",
              { className: "companion-wreck-text" },
              `Lost in Action: ${destroyedComp.name || "Companion Robot"} (${destroyedComp.kills || 0} kills) — Robot Bay slot open for a new recruit!`
            )
          )
        : null;

      const tierCards = el(
        "div",
        { className: "companion-tier-gallery", style: "margin-bottom: 10px;" },
        ...COMPANION_TIER_META.map((t) => {
          const isSel = state.selectedCompanionTier === t.id;
          return el(
            "button",
            {
              type: "button",
              className: `companion-tier-card${isSel ? " is-selected" : ""}`,
              "aria-pressed": String(isSel),
              onClick: () => {
                state.selectedCompanionTier = isSel ? "random" : t.id;
                playSfx(ctx, "panel_shift");
                renderStage();
              },
            },
            el("img", {
              className: "companion-tier-thumb",
              src: t.imageUrl,
              alt: t.label,
              onError: (ev) => {
                ev.currentTarget.hidden = true;
              },
            }),
            el(
              "span",
              { className: "companion-tier-meta" },
              el("strong", {}, t.label),
              el("span", { className: "muted" }, t.hint)
            )
          );
        })
      );

      const tierSelect = el(
        "select",
        {
          "aria-label": "Companion Robot Chassis Tier",
          onChange: (ev) => {
            state.selectedCompanionTier = ev.target.value;
            renderStage();
          },
        },
        el("option", { value: "random", selected: state.selectedCompanionTier === "random" }, "Random 1E Chassis"),
        el("option", { value: "utility", selected: state.selectedCompanionTier === "utility" }, "Field Utility"),
        el("option", { value: "medical_recon", selected: state.selectedCompanionTier === "medical_recon" }, "Medical & Recon"),
        el("option", { value: "security", selected: state.selectedCompanionTier === "security" }, "Security Escort")
      );

      const callsignInput = el("input", {
        type: "text",
        placeholder: "Optional callsign (e.g. Spark-7)",
        maxlength: "80",
        value: state.companionCallsign,
        onInput: (ev) => {
          state.companionCallsign = ev.target.value;
        },
      });

      robotBayBody = el(
        "div",
        { className: "companion-empty-wrap" },
        wreckBanner,
        el(
          "p",
          { className: "muted", style: "margin: 0; font-size: 0.85rem; line-height: 1.5;" },
          "Cog keeps refurbished pre-Collapse service and escort drones synced in Haven's Robot Bay. Pick a chassis specialization (or roll Random 1E) to assign a loyal robotic wingman right here!"
        ),
        tierCards,
        el(
          "div",
          { style: "display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 8px;" },
          tierSelect,
          callsignInput
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            disabled: state.busy || Boolean(lockMsg),
            title: lockMsg || "Roll and assign a Companion Robot to this explorer",
            onClick: () => {
              const payload = {
                action: "recruit_companion",
                tier: state.selectedCompanionTier || "random",
              };
              const trimmed = state.companionCallsign.trim();
              if (trimmed) payload.companion_name = trimmed;
              state.companionCallsign = "";
              runHavenAction(payload, {
                sfx: "companion_chirp",
                toastVariant: "barrier",
                showDialogue: true,
                npcHint: COG_NPC_PROFILE,
              });
            },
          },
          "⚙ Recruit Field Companion Robot"
        )
      );
    }

    const companionBondPanel =
      activeComp && h.logistics?.companion_bond
        ? renderCompanionBondPanel({
            character: c,
            logistics: h.logistics,
            ctx,
            allowInstall: true,
            onBeforeSync: (res) => {
              if (res?.character) state.char = res.character;
              if (res?.logistics && state.haven) {
                state.haven = { ...state.haven, logistics: res.logistics };
              }
            },
            onChanged: async (res) => {
              if (!res) {
                await loadHaven(state.loadedCharId || state.charId);
                return;
              }
              await refreshHaven({ updatedChar: res.character || null });
            },
          })
        : null;

    const robotBayCard = el(
      "section",
      { className: "panel" },
      el(
        "div",
        { className: "char-sheet-header", style: "margin-bottom: 12px;" },
        el(
          "div",
          { className: "robot-bay-header-main" },
          buildNpcAvatar(COG_NPC_PROFILE, "haven-npc-avatar"),
          el(
            "div",
            {},
            el("p", { className: "eyebrow", style: "margin: 0;" }, "Cog's Diagnostic Bay"),
            el("h2", { style: "margin: 2px 0 0; font-size: 1.15rem;" }, "Companion Robot Bay")
          )
        ),
        activeComp
          ? el("span", { className: "badge badge-barrier" }, "Active Escort")
          : el("span", { className: "badge badge-ok" }, "Bay Slot Open")
      ),
      robotBayBody,
      companionBondPanel
    );

    const motorPoolPanel = renderHavenMotorPoolPanel({
      char: c,
      motorPool: h.motor_pool || null,
      ctx,
      lockedReason: lockMsg,
      onUpdated: async (res) => {
        const nextHaven =
          res?.motor_pool && state.haven
            ? { ...state.haven, motor_pool: res.motor_pool }
            : res?.haven || null;
        await refreshHaven({
          updatedChar: res?.character || null,
          updatedHaven: nextHaven,
        });
      },
    });

    return el(
      "div",
      { className: "haven-bays-stack" },
      el("div", { className: "haven-bays-grid" }, clinicCard, robotBayCard),
      motorPoolPanel
    );
  }

  /* ---------------- TAB 5: DEPLOY GATE (8-SECTOR ATLAS) ---------------- */

  function renderGateTab() {
    const c = state.char;
    const h = state.haven || {};
    const r = h.readiness || {};
    const inExp = Boolean(h.in_active_expedition);
    const sectors = Array.isArray(state.codex?.sectors) ? state.codex.sectors : [];
    const selectedSector =
      sectors.find((s) => normalizeName(s.id) === normalizeName(state.selectedSectorId)) ||
      sectors[0] ||
      null;
    const spineStatus = h.spine_status || state.codex?.spine_status || null;
    const spineFragments = Array.isArray(spineStatus?.signal_fragments)
      ? spineStatus.signal_fragments
      : [];
    const recoveredSectorIds = new Set(
      spineFragments.map((f) => normalizeName(f?.sector_id)).filter(Boolean)
    );
    const recoveredSectorNames = new Set(
      spineFragments.map((f) => normalizeName(f?.sector_name)).filter(Boolean)
    );
    const isEndlessCampaign = Boolean(spineStatus?.is_endless);
    const finaleSectorId = spineStatus?.finale_sector_id
      ? normalizeName(spineStatus.finale_sector_id)
      : "";
    const omegaFinaleActive = Boolean(
      !isEndlessCampaign &&
        spineStatus?.omega_clearance &&
        !spineStatus?.finale_completed &&
        finaleSectorId
    );
    const spineAct = Number(spineStatus?.act || 0);

    function formatFinaleBadgeShort(rawVaultTitle) {
      const txt = String(rawVaultTitle || "").trim();
      if (!txt) return "APOCALYPSE CORE";
      const tail = txt.includes(":") ? txt.split(":").slice(1).join(":").trim() : txt;
      return (tail.replace(/^the\s+/i, "").trim() || "FINALE VAULT").toUpperCase();
    }

    function isFinaleSector(sec) {
      if (!sec || isEndlessCampaign || !finaleSectorId) return false;
      return normalizeName(sec.id) === finaleSectorId;
    }

    function getSectorSpineBadge(sec) {
      if (!sec || !spineStatus) return null;
      if (isEndlessCampaign) {
        return el(
          "span",
          { className: "badge badge-barrier" },
          `Tier ${Number(spineStatus.endless_tier || 1)} Frontier`
        );
      }
      if (omegaFinaleActive && isFinaleSector(sec)) {
        return el(
          "span",
          { className: "badge badge-gold sector-finale-badge" },
          `★ ACT IV FINALE · ${formatFinaleBadgeShort(spineStatus.finale_vault_title)}`
        );
      }
      if (spineStatus.finale_completed) {
        return null;
      }
      const isRecovered =
        Boolean(sec.signal_fragment_recovered) ||
        recoveredSectorIds.has(normalizeName(sec.id)) ||
        recoveredSectorNames.has(normalizeName(sec.name));
      if (spineAct === 1 || spineAct === 2) {
        return isRecovered
          ? el("span", { className: "badge badge-ok" }, "Fragment Recovered ✓")
          : el("span", { className: "badge badge-barrier" }, "Signal Fragment Available");
      }
      if (isRecovered) {
        return el("span", { className: "badge badge-ok" }, "Fragment Recovered ✓");
      }
      return null;
    }

    const nodes = [];

    nodes.push(
      renderDeployGateVehicleStrip({
        char: c,
        motorPool: h.motor_pool || null,
        ctx,
        onUpdated: async (res) => {
          const nextHaven =
            res?.motor_pool && state.haven
              ? { ...state.haven, motor_pool: res.motor_pool }
              : res?.haven || null;
          await refreshHaven({
            updatedChar: res?.character || null,
            updatedHaven: nextHaven,
          });
        },
      })
    );

    const gateRescueBanner = renderRescueBeaconsBanner({
      character: c,
      sharedHaven: h.shared_haven || null,
      ctx,
      compact: true,
      onUpdated: handleSharedHavenUpdated,
    });
    if (gateRescueBanner) {
      nodes.push(gateRescueBanner);
    }

    // Active expedition lock notice OR pre-launch readiness warning
    if (inExp) {
      nodes.push(
        el(
          "section",
          {
            className: "panel",
            style: "border-color: rgba(120, 196, 148, 0.55); background: linear-gradient(135deg, rgba(120, 196, 148, 0.12), var(--panel));",
          },
          el(
            "div",
            { className: "char-sheet-header" },
            el(
              "div",
              {},
              el("strong", { style: "color: #c8f0d6;" }, `Expedition Currently Active: ${c.expedition_state?.sector_name || "Wasteland Sector"}`),
              el(
                "p",
                { className: "muted", style: "margin: 4px 0 0; font-size: 0.85rem;" },
                "Blind new-sector deployment is locked while an expedition is active. Resume your active 37-hex chart below, or explicitly confirm abandoning it to deploy elsewhere."
              )
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary",
                onClick: () => {
                  playSfx(ctx, "panel_shift");
                  ctx.navigate("#wasteland");
                },
              },
              "← Resume Active Expedition"
            )
          )
        )
      );
    } else {
      const fallen = isExplorerFallen(c);
      const hpPct = Number(r.hp_pct ?? Math.round((Number(c.current_hp || 0) / Math.max(1, Number(c.max_hp || 1))) * 100));
      const unarmed = !r.has_weapon;
      const warnings = [];
      if (fallen) warnings.push("Explorer is Fallen (0 HP or fatal affliction)");
      else if (hpPct < 50) warnings.push(`Low HP (${c.current_hp}/${c.max_hp} · ${hpPct}%)`);
      if (unarmed) warnings.push("No weapon equipped");
      if (Number(r.active_hazards || 0) > 0) warnings.push(`${r.active_hazards} untreated hazard(s)`);

      if (warnings.length > 0) {
        nodes.push(
          el(
            "section",
            {
              className: "panel",
              style: "border-color: rgba(230, 169, 92, 0.6); background: linear-gradient(135deg, rgba(230, 169, 92, 0.12), var(--panel));",
            },
            el(
              "div",
              { className: "char-sheet-header" },
              el(
                "div",
                {},
                el("strong", { style: "color: #f6ce96;" }, "Pre-Launch Readiness Check"),
                el("p", { className: "muted", style: "margin: 4px 0 0; font-size: 0.85rem;" }, warnings.join(" · "))
              ),
              el(
                "div",
                { className: "card-meta" },
                fallen || hpPct < 50 || Number(r.active_hazards || 0) > 0
                  ? el(
                      "button",
                      {
                        type: "button",
                        className: "btn btn-secondary btn-sm",
                        onClick: () => switchTab("bays"),
                      },
                      "Visit Doc Vex's Clinic"
                    )
                  : null,
                r.starter_kit_available
                  ? el(
                      "button",
                      {
                        type: "button",
                        className: "btn btn-primary btn-sm",
                        disabled: state.busy,
                        onClick: () => claimStarterKit(),
                      },
                      "★ Claim Free Starter Kit"
                    )
                  : unarmed
                    ? el(
                        "button",
                        {
                          type: "button",
                          className: "btn btn-secondary btn-sm",
                          onClick: () => switchTab("market"),
                        },
                        "Equip Weapon"
                      )
                    : null
              )
            )
          )
        );
      }
    }

    function openAbandonAndDeployDialog(sectorObj, triggerEl = null) {
      if (!sectorObj) return;
      const activeSectorName = c.expedition_state?.sector_name || "your active sector";
      const dialogContent = el(
        "div",
        { className: "haven-stage", style: "gap: 12px;" },
        el(
          "p",
          { style: "margin: 0; line-height: 1.5;" },
          `You currently have an active expedition in ${activeSectorName}. Abandoning it will replace your current 37-hex map and deploy fresh into ${sectorObj.name}.`
        ),
        el(
          "p",
          { className: "muted", style: "margin: 0; font-size: 0.85rem;" },
          "Tip: If you want to keep your chart or settle contracts via Homecoming Debrief, choose Cancel and return to your active expedition instead."
        ),
        el(
          "div",
          { className: "card-meta", style: "justify-content: flex-end; gap: 8px;" },
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary",
              onClick: () => {
                if (typeof ctx.closeDialog === "function") ctx.closeDialog();
              },
            },
            "Cancel"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-danger",
              onClick: () => {
                if (typeof ctx.closeDialog === "function") ctx.closeDialog();
                launchSelectedSector(sectorObj, { forceReplace: true });
              },
            },
            `Abandon ${activeSectorName} & Deploy`
          )
        )
      );

      if (typeof ctx.openDialog === "function") {
        ctx.openDialog({
          title: "Abandon Current Expedition?",
          subtitle: `Replace ${activeSectorName} with ${sectorObj.name}`,
          content: dialogContent,
          trigger: triggerEl,
        });
      }
    }

    async function launchSelectedSector(sectorObj, { forceReplace = false } = {}) {
      if (!sectorObj || state.busy) return;
      if (inExp && !forceReplace) return;
      const actionCharId = guardActionChar();
      if (!actionCharId) return;
      if (isExplorerFallen(state.char)) {
        showToast("Stabilize your Fallen explorer at Doc Vex's Clinic before marching out!", "danger", 3800);
        switchTab("bays");
        return;
      }
      state.busy = true;
      state.errorBanner = "";
      renderStage();
      try {
        const startBody = {
          char_id: actionCharId,
          sector_name: sectorObj.name,
        };
        if (forceReplace) {
          startBody.force_replace = true;
        }
        const res = await ctx.apiJson("/api/expedition/start", {
          method: "POST",
          body: JSON.stringify(startBody),
        });
        const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
        if (!isMounted || (activeAfter && activeAfter !== actionCharId)) {
          state.busy = false;
          return;
        }
        if (forceReplace) {
          clearPlayCombatSnapshotForChar(actionCharId);
        }
        try {
          sessionStorage.removeItem(SELECTED_SECTOR_STORAGE_KEY);
        } catch {
          // ignore
        }
        if (res.character) {
          state.char = res.character;
          if (ctx.refreshActiveExplorerHud) {
            ctx.refreshActiveExplorerHud(res.character);
          }
        }
        if (ctx.refreshRoster) {
          ctx.refreshRoster().catch(() => {});
        }
        playSfx(ctx, "discovery");
        showToast(`Deployed into ${sectorObj.name}!`, "gold", 3400);
        state.busy = false;
        ctx.navigate("#wasteland");
      } catch (err) {
        const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
        if (!isMounted || (activeAfter && activeAfter !== actionCharId)) {
          state.busy = false;
          return;
        }
        state.busy = false;
        if (err?.status === 409) {
          state.errorBanner =
            err.message || "An expedition is already active. Resume it or explicitly confirm abandoning it.";
          showToast(state.errorBanner, "warn", 4000);
          await refreshHaven();
          return;
        }
        state.errorBanner = err.message || "Failed to launch expedition.";
        playSfx(ctx, "hazard_alarm");
        showToast(state.errorBanner, "danger", 3600);
        renderStage();
      }
    }

    // Selected Sector Launch Bar
    if (selectedSector) {
      const launchActions = inExp
        ? el(
            "div",
            { className: "card-meta" },
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary",
                onClick: () => {
                  playSfx(ctx, "panel_shift");
                  ctx.navigate("#wasteland");
                },
              },
              "← Resume Active Expedition"
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary btn-sm",
                disabled: state.busy || isExplorerFallen(c),
                onClick: (ev) => openAbandonAndDeployDialog(selectedSector, ev.currentTarget),
              },
              "Abandon Current Expedition & Deploy Here"
            )
          )
        : el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              style: "padding: 11px 20px; font-size: 0.96rem;",
              disabled: state.busy || isExplorerFallen(c),
              onClick: () => launchSelectedSector(selectedSector),
            },
            state.busy ? "Charting 37 Hexes…" : `Venture Into ${selectedSector.name} →`
          );

      nodes.push(
        el(
          "section",
          {
            className: "panel",
            style: "border-color: rgba(215, 180, 120, 0.55); background: linear-gradient(135deg, rgba(215, 180, 120, 0.1), var(--panel));",
          },
          el(
            "div",
            { className: "char-sheet-header" },
            el(
              "div",
              {},
              el(
                "p",
                { className: "eyebrow", style: "margin: 0;" },
                inExp ? "Selected Frontier Destination (Active Expedition Guard)" : "Selected Frontier Destination"
              ),
              el("h2", { style: "margin: 2px 0 4px; font-size: 1.3rem;" }, selectedSector.name),
              el(
                "div",
                { className: "card-meta" },
                el("span", { className: difficultyBadgeClass(selectedSector.difficulty) }, selectedSector.difficulty || "Frontier"),
                Array.isArray(selectedSector.rad_range)
                  ? el("span", { className: "badge" }, `☢ Rad ${selectedSector.rad_range[0]}–${selectedSector.rad_range[1]}`)
                  : null,
                selectedSector.primary_biome
                  ? el("span", { className: "badge" }, String(selectedSector.primary_biome).replace(/_/g, " "))
                  : null,
                getSectorCompletionBadge(c.completed_sectors, selectedSector),
                getSectorSpineBadge(selectedSector)
              )
            ),
            launchActions
          )
        )
      );
    }

    // Illustrated 8-Sector Frontier Atlas Grid
    const havenNemeses = Array.isArray(h.nemeses) ? h.nemeses : [];
    const sectorCards = sectors.map((sec) => {
      const isSelected = selectedSector && sec.id === selectedSector.id;
      const completionBadge = getSectorCompletionBadge(c.completed_sectors, sec);
      const spineBadge = getSectorSpineBadge(sec);
      const secIdLower = String(sec.id || "").trim().toLowerCase();
      const sectorNemesis = havenNemeses.find(
        (n) =>
          String(n?.status || "").toLowerCase() !== "defeated" &&
          String(n?.current_sector_id || "").trim().toLowerCase() === secIdLower
      );
      const nemesisBadge = sectorNemesis ? buildNemesisSectorPill(sectorNemesis) : null;
      const isFinaleHighlight = omegaFinaleActive && isFinaleSector(sec);
      const radText = Array.isArray(sec.rad_range)
        ? `Rad ${sec.rad_range[0]}–${sec.rad_range[1]}`
        : "";

      return el(
        "article",
        {
          className: `panel${isFinaleHighlight ? " is-finale-sector" : ""}`,
          style: [
            "padding: 0; overflow: hidden; display: flex; flex-direction: column; cursor: pointer; transition: border-color 0.16s ease, transform 0.16s ease;",
            isSelected
              ? "border-color: var(--gold); box-shadow: 0 0 0 1px rgba(215, 180, 120, 0.45);"
              : isFinaleHighlight
                ? "border-color: rgba(215, 180, 120, 0.72); box-shadow: 0 0 16px rgba(215, 180, 120, 0.18);"
                : "",
          ].join(" "),
          onClick: () => {
            state.selectedSectorId = sec.id;
            try {
              sessionStorage.setItem(SELECTED_SECTOR_STORAGE_KEY, sec.id);
            } catch {
              // ignore
            }
            playSfx(ctx, "panel_shift");
            renderStage();
          },
        },
        el(
          "div",
          {
            style: "position: relative; aspect-ratio: 16 / 9; background: #0c120e; overflow: hidden;",
          },
          el("img", {
            src: sec.scene_image || "/assets/images/scenes/terrain-ruins.webp",
            alt: sec.name,
            loading: "lazy",
            style: "width: 100%; height: 100%; object-fit: cover; display: block;",
            onError: (ev) => {
              ev.currentTarget.hidden = true;
            },
          }),
          el(
            "div",
            {
              style:
                "position: absolute; top: 8px; left: 8px; right: 8px; display: flex; justify-content: space-between; align-items: flex-start; gap: 6px; flex-wrap: wrap;",
            },
            el("span", { className: difficultyBadgeClass(sec.difficulty) }, sec.difficulty || "Frontier"),
            completionBadge
          )
        ),
        el(
          "div",
          { style: "padding: 13px 15px; display: flex; flex-direction: column; gap: 7px; flex: 1 1 auto;" },
          el(
            "div",
            { className: "card-meta", style: "justify-content: space-between;" },
            el("strong", { style: "font-size: 1rem; color: #f6e7c4;" }, sec.name),
            isSelected ? el("span", { className: "badge badge-gold" }, "Selected") : null
          ),
          spineBadge || nemesisBadge
            ? el("div", { className: "card-meta" }, spineBadge, nemesisBadge)
            : null,
          el("p", { className: "muted", style: "margin: 0; font-size: 0.83rem; line-height: 1.45;" }, sec.tagline || ""),
          sec.vibe
            ? el("p", { className: "muted", style: "margin: 0; font-size: 0.78rem; font-style: italic; opacity: 0.9;" }, sec.vibe)
            : null,
          el(
            "div",
            { className: "card-meta", style: "margin-top: auto; padding-top: 6px; justify-content: space-between;" },
            el(
              "div",
              { className: "card-meta" },
              radText ? el("span", { className: "badge" }, `☢ ${radText}`) : null,
              sec.primary_biome
                ? el("span", { className: "badge" }, String(sec.primary_biome).replace(/_/g, " "))
                : null
            ),
            !inExp && isSelected
              ? el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary btn-sm",
                    disabled: state.busy || isExplorerFallen(c),
                    onClick: (ev) => {
                      ev.stopPropagation();
                      launchSelectedSector(sec);
                    },
                  },
                  "Deploy →"
                )
              : null
          )
        )
      );
    });

    nodes.push(
      el(
        "section",
        {},
        el(
          "div",
          { className: "char-sheet-header", style: "margin-bottom: 10px;" },
          el(
            "div",
            {},
            el("p", { className: "eyebrow", style: "margin: 0;" }, "2471 Frontier Atlas"),
            el("h2", { style: "margin: 2px 0 0; font-size: 1.2rem;" }, `Choose Your Expedition Sector (${sectors.length})`)
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              onClick: () => ctx.navigate("#world"),
            },
            "Inspect Full World Atlas"
          )
        ),
        el(
          "div",
          {
            style:
              "display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 14px;",
          },
          ...sectorCards
        )
      )
    );

    return el("div", { className: "haven-stage" }, ...nodes);
  }

  /* ---------------- MASTER RENDER ---------------- */

  async function handleCampaignChanged({ action, result }) {
    if (result?.character) {
      state.char = result.character;
      state.charId = result.character.id;
      state.loadedCharId = result.character.id;
      state.dialogueCard = null;
      state.confirmReleaseCompanion = false;
      state.errorBanner = "";
      state.busy = false;
    }
    if (action === "start" && result?.haven) {
      state.loadSeq += 1;
      state.haven = result.haven;
      renderStage();
      return;
    }
    if (action === "end" && result?.character) {
      state.loadSeq += 1;
      state.upgradesOpen = false;
      state.clocksOpen = false;
      state.spineOpen = null;
      state.haven = {
        ...(state.haven || {}),
        has_active_campaign: false,
        campaign: null,
        spine_status: null,
        haven_upgrades: null,
        haven_prosperity: null,
        facility_catalog: [],
        faction_clocks: [],
        frontier_memory: null,
        in_active_expedition: false,
        last_debrief: null,
      };
      renderStage();
    }
    const targetId = result?.character?.id || ctx.getActiveCharacter?.()?.id || state.charId;
    if (targetId) {
      await loadHaven(targetId);
    }
  }

  function renderChrome() {
    if (!isMounted || !state.haven || !state.char) return;
    clearEl(chromeSlot);

    const inCampaign = isCampaignActive();
    const spineStatus =
      state.haven?.spine_status ||
      state.codex?.spine_status ||
      state.char?.solo_campaign?.spine ||
      null;
    const activeCombat = getActivePlayCombatSnapshot({ charId: state.char.id });
    const goalTrackerNode = buildActiveGoalTracker({
      character: state.char,
      haven: state.haven,
      expedition: state.char?.expedition_state || null,
      activeCombat,
      spineStatus,
      context: "haven",
      onNavigate: ctx.navigate,
      onAction: (actionKey) => {
        if (actionKey === "spine") {
          state.spineOpen = true;
          renderChrome();
          const drawer = document.getElementById("campaign-spine-drawer");
          if (drawer) {
            drawer.open = true;
            if (typeof drawer.scrollIntoView === "function") {
              drawer.scrollIntoView({ behavior: "smooth", block: "start" });
            }
          }
          return;
        }
        if (VALID_TABS.has(actionKey)) {
          switchTab(actionKey);
        }
      },
    });

    const rescueBanner = renderRescueBeaconsBanner({
      character: state.char,
      sharedHaven: state.haven?.shared_haven || null,
      ctx,
      onUpdated: handleSharedHavenUpdated,
    });

    if (!inCampaign) {
      const inactiveNodes = [renderTopBanner(), goalTrackerNode, rescueBanner].filter(Boolean);
      if (state.errorBanner) {
        inactiveNodes.push(
          el("div", { className: "char-banner char-banner-error", role: "alert" }, state.errorBanner)
        );
      }
      chromeSlot.append(...inactiveNodes);
      return;
    }

    const campaignStrip = renderCampaignControlCard({
      character: state.char,
      campaignSummary: state.haven?.campaign || null,
      campaignPresets: state.haven?.campaign_presets || null,
      ctx,
      compact: true,
      onChanged: handleCampaignChanged,
    });

    const upgradesDrawer = renderHavenUpgradesDrawer({
      character: state.char,
      haven: state.haven,
      ctx,
      defaultOpen: Boolean(state.upgradesOpen),
      onToggle: (isOpen) => {
        state.upgradesOpen = isOpen;
      },
      onBeforeSync: (res) => {
        if (res?.character) state.char = res.character;
        if (res?.haven) state.haven = res.haven;
        else if (res?.spine_status && state.haven) {
          state.haven = { ...state.haven, spine_status: res.spine_status };
        }
      },
      onChanged: async (res) => {
        if (!res) {
          await loadHaven(state.loadedCharId || state.charId);
          return;
        }
        const savedY = window.scrollY;
        renderStage();
        window.scrollTo({ top: savedY, behavior: "instant" });
      },
    });

    const effectiveSpineOpen =
      state.spineOpen !== null
        ? state.spineOpen
        : Boolean(
            spineStatus?.can_decrypt_signal ||
              (spineStatus?.finale_vault_cleared && !spineStatus?.finale_completed) ||
              (spineStatus?.finale_completed && spineStatus?.epilogue)
          );

    const spinePanel = renderCampaignSpinePanel({
      character: state.char,
      spineStatus: state.haven?.spine_status || state.codex?.spine_status || null,
      ctx,
      defaultOpen: effectiveSpineOpen,
      onToggle: (isOpen) => {
        state.spineOpen = isOpen;
      },
      onBeforeSync: (res) => {
        if (res?.character) state.char = res.character;
        if (res?.haven) state.haven = res.haven;
        else if (res?.spine_status && state.haven) {
          state.haven = { ...state.haven, spine_status: res.spine_status };
        }
        if (res?.act_advanced || res?.action === "resolve_finale") {
          state.spineOpen = true;
        }
      },
      onChanged: async (res) => {
        if (!res) {
          await loadHaven(state.loadedCharId || state.charId);
          return;
        }
        if (res.character) state.char = res.character;
        if (res.haven) state.haven = res.haven;
        else if (res.spine_status && state.haven) {
          state.haven = { ...state.haven, spine_status: res.spine_status };
        }
        const savedY = window.scrollY;
        renderStage();
        window.scrollTo({ top: savedY, behavior: "instant" });
      },
    });

    const siegeConsole = renderRedSirenAndSiegeConsole({
      character: state.char,
      haven: state.haven,
      ctx,
      onBeforeSync: (res) => {
        if (res?.character) state.char = res.character;
        if (res?.haven) state.haven = mergeHavenPreservingShared(res.haven);
      },
      onUpdated: async (res) => {
        if (!res) {
          await loadHaven(state.loadedCharId || state.charId);
          return;
        }
        if (res.character) state.char = res.character;
        if (res.haven) state.haven = mergeHavenPreservingShared(res.haven);
        const savedY = window.scrollY;
        renderStage();
        window.scrollTo({ top: savedY, behavior: "instant" });
      },
    });

    const nodes = [
      renderTopBanner(),
      upgradesDrawer,
      renderDebriefCard(),
      renderReadinessBar(),
      campaignStrip,
      goalTrackerNode,
      siegeConsole,
      rescueBanner,
      spinePanel,
      renderDistrictTabs(),
    ].filter(Boolean);

    if (state.errorBanner) {
      nodes.push(
        el("div", { className: "char-banner char-banner-error", role: "alert" }, state.errorBanner)
      );
    }

    const lockMsg = servicesLockedReason();
    if (lockMsg) {
      nodes.push(
        el(
          "div",
          { className: "expedition-banner is-warn", role: "status" },
          `${lockMsg} You can still review your gear, Frontier Bulletin, and World Atlas.`
        )
      );
    }

    const dialogueNode = renderDialogueCard();
    if (dialogueNode) {
      nodes.push(dialogueNode);
    }

    chromeSlot.append(...nodes);
  }

  function renderStage({ keepDistrict = false } = {}) {
    if (!isMounted || !state.haven || !state.char) return;
    renderChrome();

    if (keepDistrict) return;

    teardownBenchHandle();
    clearEl(districtSlot);

    if (!isCampaignActive()) {
      const launchCard = renderCampaignControlCard({
        character: state.char,
        campaignPresets: state.haven?.campaign_presets || null,
        ctx,
        compact: false,
        heading: "Begin Your 2471 Solo Campaign",
        description:
          "Choose a vintage 1978 campaign cartridge, pick an unlocked Fractured-Timeline NG+ tier, and open Haven Outpost's five districts, Cryptic Alliance clocks, and Wasteland Deployment.",
        extraActions: [
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary",
              onClick: () => {
                playSfx(ctx, "panel_shift");
                ctx.navigate("#explorer/sheet");
              },
            },
            "Inspect Explorer Sheet"
          ),
        ],
        onChanged: handleCampaignChanged,
      });
      const launchSharedLocker = renderSharedHavenLockerPanel({
        character: state.char,
        sharedHaven: state.haven?.shared_haven || null,
        ctx,
        onUpdated: handleSharedHavenUpdated,
      });
      districtSlot.append(
        el("div", { className: "campaign-launch-panel" }, launchCard, launchSharedLocker)
      );
      return;
    }

    let activePanel = null;
    if (state.activeTab === "cantina") {
      activePanel = renderCantinaTab();
    } else if (state.activeTab === "market") {
      activePanel = renderMarketTab();
    } else if (state.activeTab === "bench") {
      activePanel = renderBenchTab();
    } else if (state.activeTab === "bays") {
      activePanel = renderBaysTab();
    } else {
      activePanel = renderGateTab();
    }

    if (activePanel) {
      districtSlot.append(activePanel);
    }
  }

  // React smoothly if the user switches active explorer from the top HUD switcher
  let unsubscribeChar = null;
  if (ctx.onActiveCharacterChange) {
    unsubscribeChar = ctx.onActiveCharacterChange((nextSheet) => {
      if (!isMounted) return;
      if (!nextSheet || !nextSheet.id) {
        ctx.navigate("#explorer/welcome");
        return;
      }
      const prevCampaignActive = hasActiveSoloCampaign(state.char);
      const nextCampaignActive = hasActiveSoloCampaign(nextSheet);
      const prevRev = state.char?.solo_campaign?.campaign_revision ?? null;
      const nextRev = nextSheet?.solo_campaign?.campaign_revision ?? null;
      const campaignChanged =
        prevCampaignActive !== nextCampaignActive || prevRev !== nextRev;

      if (
        nextSheet.id !== state.charId ||
        nextSheet.id !== state.loadedCharId ||
        campaignChanged
      ) {
        if (nextSheet.id !== state.charId || prevCampaignActive !== nextCampaignActive) {
          state.upgradesOpen = false;
          state.clocksOpen = false;
          state.spineOpen = null;
        }
        state.charId = nextSheet.id;
        state.char = nextSheet;
        state.dialogueCard = null;
        state.confirmReleaseCompanion = false;
        state.outfitterOpen = null;
        state.errorBanner = "";
        state.busy = false;
        loadHaven(nextSheet.id);
      }
    });
  }

  havenModule._cleanup = () => {
    isMounted = false;
    teardownBenchHandle();
    if (typeof unsubscribeChar === "function") {
      unsubscribeChar();
      unsubscribeChar = null;
    }
  };

  await loadHaven(state.charId);
}

export const havenModule = {
  title: "Haven Outpost",
  mount: mountHaven,
  unmount() {
    if (typeof this._cleanup === "function") {
      this._cleanup();
      this._cleanup = null;
    }
  },
};

export default havenModule;
