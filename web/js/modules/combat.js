import {
  buildItemIcon as buildSharedItemIcon,
  clearEl,
  el,
  getCompanionCurrentHp,
  getCompanionDegradationTier,
  getCompanionMaxHp,
  getInitials,
  isCompanionDestroyed,
  isUnidentifiedRelicName,
  renderSceneBanner,
  renderStatusPill,
  resolveCompanionPortraitUrl,
  showToast,
} from "/web/js/ui_shared.js?v=20";
import { openFieldArtifactExaminerModal } from "/web/js/modules/artifact_lab.js?v=20";
import { formatBondUpdateText } from "/web/js/modules/logistics_ui.js?v=20";
import {
  normalizeTacticalState,
  renderTacticalArenaStage,
  renderTacticalControlsStrip,
  spawnFloatingCombatChip,
} from "/web/js/modules/combat_arena_ui.js?v=20";
import {
  COMBAT_EXPEDITION_CTX_KEY,
  buildCombatEncounterKey,
  clearFinishedPlayCombatSnapshotForChar,
  clearPlayCombatSnapshotForChar,
  clearRefereeCombatSnapshot,
  doesPlayCombatSnapshotMatch,
  getActivePlayCombatSnapshot,
  isPlayCombatDefeatPendingSync,
  isPlayCombatSnapshotUnresolved,
  readRawCombatSnapshot,
  writePlayCombatSnapshot,
  writeRefereeCombatSnapshot,
} from "/web/js/combat_storage.js?v=20";

export {
  buildCombatEncounterKey,
  clearFinishedPlayCombatSnapshotForChar,
  clearPlayCombatSnapshotForChar,
  doesPlayCombatSnapshotMatch,
  getActivePlayCombatSnapshot,
  isPlayCombatDefeatPendingSync,
  isPlayCombatSnapshotUnresolved,
};

let cachedCreatures = null;

const STAGE_ROMAN = { 1: "I", 2: "II", 3: "III", 4: "IV", 5: "V" };

const TERRAIN_SCENE_FALLBACK = {
  clear: "/assets/images/scenes/terrain-clear.webp",
  forest: "/assets/images/scenes/terrain-forest.webp",
  mountains: "/assets/images/scenes/terrain-mountains.webp",
  desert: "/assets/images/scenes/terrain-desert.webp",
  water_areas: "/assets/images/scenes/terrain-water_areas.webp",
  ruins: "/assets/images/scenes/terrain-ruins.webp",
  radioactive_zones: "/assets/images/scenes/terrain-radioactive_zones.webp",
};

const RANGED_WEAPON_CATS = new Set([
  "bows",
  "crossbows",
  "grenades",
  "bombs_and_missiles",
  "guns",
  "pistols",
  "rifles",
  "energy_weapons",
  "firearms",
  "ranged",
  "thrown",
]);

function isRangedWeaponClient(weapon) {
  if (!weapon || typeof weapon !== "object") return false;
  if (weapon.is_ranged) return true;
  const cat = String(weapon.category || weapon.weapon_category || "").trim().toLowerCase();
  if (RANGED_WEAPON_CATS.has(cat)) return true;
  const name = String(weapon.name || "").trim().toLowerCase();
  return ["bow", "crossbow", "pistol", "rifle", "blaster", "grenade", "gun", "laser", "sling", "dart"].some(
    (tok) => name.includes(tok)
  );
}

function formatCombatWeatherBadge(weather) {
  if (!weather) return null;
  const mods = weather.modifiers || {};
  const glyph = weather.glyph || "☀";
  const label = weather.label || "Clear Sky";
  const parts = [];
  let tone = "default";
  if (Number(mods.evade_mod || 0) > 0) {
    parts.push(`+${mods.evade_mod} Evade`);
    tone = "ok";
  }
  if (Number(mods.stage_override_mod || 0) > 0) {
    parts.push(`+${mods.stage_override_mod} Stage ID`);
    tone = "barrier";
  }
  if (Number(mods.ambush_delta || 0) >= 0.05) {
    parts.push(`+${Math.round(Number(mods.ambush_delta) * 100)}% Ambush`);
    tone = "danger";
  }
  if (Number(mods.camp_heal_mod || 0) < 0 || mods.shelter_advised) {
    parts.push("-1 Wild Camp");
    tone = "warn";
  }
  return {
    label: parts.length > 0 ? `${glyph} ${label} · ${parts.join(", ")}` : `${glyph} ${label}`,
    tone,
  };
}

function consumeStoredExpeditionContext() {
  try {
    const raw = window.sessionStorage.getItem(COMBAT_EXPEDITION_CTX_KEY);
    if (!raw) return null;
    window.sessionStorage.removeItem(COMBAT_EXPEDITION_CTX_KEY);
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? parsed : null;
  } catch {
    return null;
  }
}

function buildExpeditionContextFromSheet(sheet, fallbackSector = null) {
  const exp = sheet?.expedition_state;
  if (!exp || typeof exp !== "object") {
    if (!fallbackSector) return null;
    return {
      sector_name: String(fallbackSector),
      terrain: "clear",
      terrain_label: "Wasteland",
      landmark: String(fallbackSector),
      scene_image: "/assets/images/scenes/terrain-clear.webp",
      weather: null,
      watch_label: "Day",
      q: 0,
      r: 0,
    };
  }
  const q = Number(exp.current_q ?? 0);
  const r = Number(exp.current_r ?? 0);
  const hexes = Array.isArray(exp.hexes) ? exp.hexes : [];
  const curHex = hexes.find((h) => Number(h.q) === q && Number(h.r) === r) || null;
  const ev = exp.pending_event || null;
  const terrain = ev?.terrain || curHex?.terrain || "clear";
  const sceneImage =
    ev?.scene_image ||
    curHex?.scene_image ||
    TERRAIN_SCENE_FALLBACK[terrain] ||
    "/assets/images/scenes/terrain-clear.webp";
  return {
    expedition_id: exp.expedition_id || null,
    encounter_id: ev?.id || null,
    sector_name: exp.sector_name || fallbackSector || "Wasteland Sector",
    sector_id: exp.sector_id || null,
    difficulty: exp.difficulty || null,
    terrain,
    terrain_label:
      ev?.terrain_label ||
      String(terrain).replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()),
    landmark: ev?.landmark_name || curHex?.landmark_name || exp.sector_name || "Wasteland Hex",
    scene_image: sceneImage,
    weather: exp.weather ? { ...exp.weather } : null,
    watch: exp.watch ?? 2,
    watch_label: exp.watch_label || "Day",
    encounter_type: ev?.event_type || "encounter",
    q,
    r,
  };
}

function resolvePackFallbackKind(item) {
  const actionType = getPackActionType(item);
  if (actionType === "heal" || actionType === "cure" || actionType === "buff") return "medical";
  if (actionType === "equip_armor" || actionType === "defensive") return "armor";
  if (actionType === "reload") return "energy";
  if (actionType === "equip_weapon" || actionType === "throw" || actionType === "throw_aoe") return "weapon";
  return "gear";
}

function formatStageRoman(stage) {
  const num = Number(stage);
  return STAGE_ROMAN[num] || String(stage || "I");
}

const FALLBACK_WEAPON = {
  id: "improvised-club",
  name: "Improvised Club",
  weapon_class: 1,
  damage_dice: "1d6",
  damage_large: null,
  range_m: null,
  is_ranged: false,
  is_powered: false,
  shots_remaining: null,
  max_shots: null,
  fatigue_key: null,
  notes: "Fallback improvised weapon (WC 1, 1-6 damage).",
  image_url: "/assets/images/items/club.webp",
};

const UNARMED_FALLBACK_WEAPON = {
  id: "unarmed-strike",
  name: "Unarmed Strike",
  weapon_class: 1,
  damage_dice: "1d4",
  damage_large: null,
  range_m: null,
  is_ranged: false,
  is_powered: false,
  shots_remaining: null,
  max_shots: null,
  fatigue_key: null,
  notes: "Emergency bare-handed or improvised strike (WC 1, 1-4 damage, no weapon fatigue).",
  image_url: "/assets/images/items/club.webp",
};

const WEAPON_FATIGUE_START_ROUND = {
  "Any Axe": 14,
  "Any Bow": 15,
  Club: 15,
  Dagger: 18,
  Flail: 12,
  Javelin: 16,
  "Lance, Mounted": 14,
  Mace: 14,
  "Morning Star": 13,
  "Pole Arms": 12,
  Sling: 18,
  Spear: 16,
  "Sword, Long or Short": 14,
  "Sword, Two-handed": 11,
};

function deepClone(value) {
  if (typeof structuredClone === "function") {
    return structuredClone(value);
  }
  return JSON.parse(JSON.stringify(value));
}

function computeWeaponFatiguePenalty(weapon, fatigueRound, effectivePs, ignoreFatigue = false) {
  if (ignoreFatigue || !weapon || weapon.is_powered || !weapon.fatigue_key || fatigueRound < 1) {
    return 0;
  }
  const startRound = WEAPON_FATIGUE_START_ROUND[weapon.fatigue_key];
  if (!startRound || fatigueRound < startRound) {
    return 0;
  }
  const rawPenalty = fatigueRound - startRound + 1;
  const psRelief = Math.max(0, Number(effectivePs ?? 10) - 15);
  return Math.max(0, rawPenalty - psRelief);
}

function resolveWeaponIconUrl(weapon) {
  if (!weapon) return "/assets/images/items/club.webp";
  if (weapon.image_url) return weapon.image_url;
  if (weapon.id === "improvised-club") return "/assets/images/items/club.webp";
  return `/assets/images/items/${weapon.id}.webp`;
}

function resolvePackIconUrl(item) {
  if (item && item.image_url) return item.image_url;
  if (item && item.weapon && item.weapon.image_url) return item.weapon.image_url;
  if (item && item.catalog_id) return `/assets/images/items/${item.catalog_id}.webp`;
  return "/assets/images/items/club.webp";
}

function buildItemIcon(elFn, src, alt, className = "item-icon item-icon-sm") {
  return elFn("img", {
    className,
    src,
    alt: alt || "",
    loading: "lazy",
    onError: (event) => {
      event.currentTarget.hidden = true;
    },
  });
}

function createManualExplorer() {
  return {
    id: null,
    name: "Manual Explorer",
    character_type: "Pure Strain Human",
    base_animal_species: null,
    attributes: {
      mental_strength: 10,
      intelligence: 10,
      dexterity: 10,
      charisma: 10,
      constitution: 10,
      physical_strength: 10,
    },
    modifiers: {
      in_artifact_mod: 0,
      dx_to_hit_mod: 0,
      ps_damage_mod: 0,
      ch_reaction_mod: 0,
      ch_max_followers: 4,
      ch_morale_mod: 0,
      psh_robot_recognition: true,
    },
    max_hp: 35,
    current_hp: 35,
    armor_class: 10,
    xp: 0,
    domars: 0,
    gold: 0,
    physical_mutations: [],
    mental_mutations: [],
    inventory: [],
    equipped_weapons: [],
    equipped_armor: null,
    equipped_shield: false,
    portrait_url: null,
  };
}

function cloneExplorerSheet(sheet) {
  if (!sheet || !sheet.attributes) {
    return createManualExplorer();
  }
  return {
    ...sheet,
    attributes: { ...sheet.attributes },
    modifiers: sheet.modifiers ? { ...sheet.modifiers } : createManualExplorer().modifiers,
    inventory: Array.isArray(sheet.inventory)
      ? sheet.inventory.map((item) => ({ ...item }))
      : [],
    equipped_weapons: Array.isArray(sheet.equipped_weapons)
      ? sheet.equipped_weapons.map((w) => ({ ...w }))
      : [],
    equipped_armor: sheet.equipped_armor ? { ...sheet.equipped_armor } : null,
    mental_mutations: Array.isArray(sheet.mental_mutations)
      ? sheet.mental_mutations.map((m) => ({ ...m }))
      : [],
    physical_mutations: Array.isArray(sheet.physical_mutations)
      ? sheet.physical_mutations.map((m) => ({ ...m }))
      : [],
    companions: Array.isArray(sheet.companions) ? deepClone(sheet.companions) : [],
  };
}

function buildHpBar(el, current, max) {
  const safeMax = Math.max(1, Number(max || 1));
  const safeCurrent = Number(current ?? 0);
  const pct = Math.max(0, Math.min(100, Math.round((safeCurrent / safeMax) * 100)));
  let tone = "hp-ok";
  if (safeCurrent <= 0 || pct <= 25) {
    tone = "hp-danger";
  } else if (pct <= 50) {
    tone = "hp-warn";
  }

  return el(
    "div",
    { className: "combat-hp-block" },
    el(
      "div",
      { className: "combat-hp-header" },
      el("span", { className: "combat-hp-label" }, "HP"),
      el("strong", { className: `combat-hp-text ${tone}` }, `${safeCurrent} / ${safeMax}`)
    ),
    el(
      "div",
      {
        className: "combat-hp-track",
        role: "progressbar",
        "aria-valuenow": String(Math.max(0, safeCurrent)),
        "aria-valuemin": "0",
        "aria-valuemax": String(safeMax),
      },
      el("div", {
        className: `combat-hp-fill ${tone}`,
        style: `width: ${pct}%;`,
      })
    )
  );
}

function buildShieldBar(
  el,
  {
    label,
    valueText,
    currentHp,
    maxHp,
    blockClass = "combat-barrier-block",
    labelClass = "combat-barrier-label",
    textClass = "combat-barrier-text",
    trackClass = "combat-barrier-track",
    fillClass = "combat-barrier-fill",
    ariaLabel = "Shield hit points",
  }
) {
  const safeCurrent = Math.max(0, Number(currentHp || 0));
  const safeMax = Math.max(safeCurrent, Number(maxHp || safeCurrent || 1));
  const pct = Math.max(0, Math.min(100, Math.round((safeCurrent / safeMax) * 100)));

  return el(
    "div",
    { className: blockClass },
    el(
      "div",
      { className: "combat-hp-header" },
      el("span", { className: labelClass }, label),
      el("strong", { className: textClass }, valueText || `${safeCurrent} HP`)
    ),
    el(
      "div",
      {
        className: `combat-hp-track combat-shield-track ${trackClass}`,
        role: "progressbar",
        "aria-label": ariaLabel,
        "aria-valuenow": String(safeCurrent),
        "aria-valuemin": "0",
        "aria-valuemax": String(safeMax),
      },
      el("div", {
        className: `combat-hp-fill ${fillClass}`,
        style: `width: ${pct}%;`,
      })
    )
  );
}

function buildForceFieldBar(el, currentHp, maxHp) {
  return buildShieldBar(el, {
    label: "Force Field Barrier",
    valueText: `${Math.max(0, Number(currentHp || 0))} HP`,
    currentHp,
    maxHp: Math.max(Number(currentHp || 0), Number(maxHp || 30)),
    blockClass: "combat-barrier-block",
    labelClass: "combat-barrier-label",
    textClass: "combat-barrier-text",
    trackClass: "combat-barrier-track",
    fillClass: "combat-barrier-fill",
    ariaLabel: "Force Field barrier hit points",
  });
}

function buildAbsorptionBar(el, currentHp, maxHp) {
  return buildShieldBar(el, {
    label: "Absorption Shield",
    valueText: `${Math.max(0, Number(currentHp || 0))} HP`,
    currentHp,
    maxHp: Math.max(Number(currentHp || 0), Number(maxHp || 1)),
    blockClass: "combat-barrier-block combat-absorption-block",
    labelClass: "combat-absorption-label",
    textClass: "combat-absorption-text",
    trackClass: "combat-absorption-track",
    fillClass: "combat-absorption-fill",
    ariaLabel: "Absorption shield hit points",
  });
}

function buildLeechedBar(el, currentHp, maxHp) {
  return buildShieldBar(el, {
    label: "Leeched Temp HP",
    valueText: `+${Math.max(0, Number(currentHp || 0))} HP`,
    currentHp,
    maxHp: Math.max(Number(currentHp || 0), Number(maxHp || 1)),
    blockClass: "combat-barrier-block combat-leeched-block",
    labelClass: "combat-leeched-label",
    textClass: "combat-leeched-text",
    trackClass: "combat-leeched-track",
    fillClass: "combat-leeched-fill",
    ariaLabel: "Leeched temporary hit points",
  });
}

function buildEnemyEnergyScreenBar(el, currentHp, maxHp) {
  const safeCur = Math.max(0, Number(currentHp || 0));
  const safeMax = Math.max(safeCur, Number(maxHp || 0));
  return buildShieldBar(el, {
    label: "Energy Screen",
    valueText: `${safeCur} / ${safeMax} HP`,
    currentHp: safeCur,
    maxHp: Math.max(1, safeMax),
    blockClass: "combat-barrier-block",
    labelClass: "combat-barrier-label",
    textClass: "combat-barrier-text",
    trackClass: "combat-barrier-track",
    fillClass: "combat-barrier-fill",
    ariaLabel: "Enemy robot energy screen hit points",
  });
}

function hasMediKitInInventory(explorer) {
  const inv = explorer?.inventory;
  if (!Array.isArray(inv)) return false;
  return inv.some((item) => {
    if (!item || Number(item.quantity || 0) <= 0) return false;
    const lower = String(item.name || "").toLowerCase();
    return (
      lower.includes("medi-kit") ||
      lower.includes("medikit") ||
      lower.includes("medical kit")
    );
  });
}

function countStimDosesInInventory(explorer) {
  const inv = explorer?.inventory;
  if (!Array.isArray(inv)) return 0;
  let total = 0;
  for (const item of inv) {
    if (!item || typeof item !== "object") continue;
    const qty = Number(item.quantity ?? 1);
    if (!Number.isFinite(qty) || qty <= 0) continue;
    const lower = String(item.name || "").trim().toLowerCase();
    if (lower === "stim dose" || lower.includes("stim dose")) {
      total += qty;
    }
  }
  return total;
}

function syncUsableInventoryWithPack(usableList, packInventory) {
  if (!Array.isArray(usableList) || !Array.isArray(packInventory)) {
    return Array.isArray(usableList) ? usableList : [];
  }
  const usedIndices = new Set();
  const nextUsable = [];
  for (const entry of usableList) {
    if (!entry || typeof entry !== "object") continue;
    const targetNames = [entry.inventory_name, entry.display_name]
      .map((n) => String(n || "").trim().toLowerCase())
      .filter(Boolean);
    let matchedIdx = -1;
    // Prefer exact item_uid match when present
    if (entry.item_uid) {
      for (let i = 0; i < packInventory.length; i += 1) {
        if (usedIndices.has(i)) continue;
        const slot = packInventory[i];
        if (slot && Number(slot.quantity ?? 0) > 0 && slot.item_uid === entry.item_uid) {
          matchedIdx = i;
          break;
        }
      }
    }
    // Prefer exact same index if name still matches
    const curIdx = Number(entry.inventory_index);
    if (
      matchedIdx === -1 &&
      Number.isInteger(curIdx) &&
      curIdx >= 0 &&
      curIdx < packInventory.length &&
      !usedIndices.has(curIdx)
    ) {
      const slot = packInventory[curIdx];
      const slotName = String(slot?.name || "").trim().toLowerCase();
      if (slot && Number(slot.quantity ?? 0) > 0 && targetNames.includes(slotName)) {
        matchedIdx = curIdx;
      }
    }
    if (matchedIdx === -1) {
      for (let i = 0; i < packInventory.length; i += 1) {
        if (usedIndices.has(i)) continue;
        const slot = packInventory[i];
        const slotName = String(slot?.name || "").trim().toLowerCase();
        if (slot && Number(slot.quantity ?? 0) > 0 && targetNames.includes(slotName)) {
          matchedIdx = i;
          break;
        }
      }
    }
    if (matchedIdx >= 0) {
      usedIndices.add(matchedIdx);
      const matchedSlot = packInventory[matchedIdx];
      const nextEntry = {
        ...entry,
        inventory_index: matchedIdx,
        quantity: Number(matchedSlot.quantity ?? 1),
      };
      if (matchedSlot.item_uid) {
        nextEntry.item_uid = matchedSlot.item_uid;
      }
      if ("shots_remaining" in matchedSlot) {
        nextEntry.shots_remaining = matchedSlot.shots_remaining;
      }
      if ("max_shots" in matchedSlot) {
        nextEntry.max_shots = matchedSlot.max_shots;
      }
      nextUsable.push(nextEntry);
    }
  }
  return nextUsable;
}

function buildCompanionCombatStrip(el, comp) {
  const destroyed = isCompanionDestroyed(comp);
  const curHp = getCompanionCurrentHp(comp);
  const maxHp = getCompanionMaxHp(comp);
  const hpPct = Math.max(0, Math.min(100, Math.round((curHp / maxHp) * 100)));
  const screenHp = Math.max(0, Number(comp?.energy_screen_hp || 0));
  const screenMax = Math.max(screenHp, Number(comp?.energy_screen_max_hp || 0));
  const screenPct = screenMax > 0 ? Math.max(0, Math.min(100, Math.round((screenHp / screenMax) * 100))) : 0;
  const degTier = getCompanionDegradationTier(comp);

  const weaponsText =
    Array.isArray(comp?.weapons) && comp.weapons.length > 0
      ? comp.weapons.join(", ")
      : "Standard manipulators";
  const featureList =
    Array.isArray(comp?.feature_labels) && comp.feature_labels.length > 0
      ? comp.feature_labels
      : Array.isArray(comp?.features)
        ? comp.features
        : [];
  const tooltipParts = [`Weapons: ${weaponsText}`];
  if (featureList.length > 0) {
    tooltipParts.push(`Features: ${featureList.join(", ")}`);
  }
  if (Number(comp?.kills || 0) > 0) {
    tooltipParts.push(`Kills: ${comp.kills}`);
  }
  const tooltip = tooltipParts.join(" · ");

  let hpTone = "is-chassis";
  if (destroyed || hpPct <= 25) {
    hpTone = "hp-danger";
  } else if (hpPct <= 50) {
    hpTone = "hp-warn";
  }

  const statusBadge = destroyed
    ? el("span", { className: "badge badge-danger" }, "DESTROYED")
    : degTier > 0
      ? el(
          "span",
          { className: "badge badge-warn", title: "1978 1E Robot Degradation (-1 per 1/4 HP lost)" },
          `Degraded -${degTier}`
        )
      : el("span", { className: "badge badge-barrier" }, "Auto-Assist");

  const screenPill =
    !destroyed && screenHp > 0
      ? el(
          "span",
          {
            className: "badge badge-barrier companion-screen-pill",
            title: `Energy Screen absorbs damage first (${screenHp}/${screenMax} HP)`,
          },
          `Screen ${screenHp}/${screenMax}`
        )
      : null;

  const screenBarNode =
    !destroyed && screenHp > 0 && screenMax > 0
      ? el(
          "div",
          { className: "companion-bar-group companion-bar-screen" },
          el(
            "div",
            {
              className: "companion-hp-track companion-screen-track",
              role: "progressbar",
              "aria-label": "Companion energy screen hit points",
              "aria-valuenow": String(screenHp),
              "aria-valuemin": "0",
              "aria-valuemax": String(screenMax),
            },
            el("div", {
              className: "companion-hp-fill is-screen",
              style: `width: ${screenPct}%;`,
            })
          )
        )
      : null;

  return el(
    "div",
    {
      className: `companion-combat-strip${destroyed ? " companion-destroyed" : ""}`,
      title: tooltip,
    },
    buildItemIcon(
      el,
      resolveCompanionPortraitUrl(comp),
      comp.name || "Companion Robot",
      "companion-portrait-strip"
    ),
    el(
      "div",
      { className: "companion-strip-main" },
      el(
        "div",
        { className: "companion-strip-head" },
        el(
          "div",
          { className: "companion-strip-id" },
          el("span", { className: "companion-strip-tag" }, "Ally"),
          el("strong", { className: "companion-strip-name" }, comp.name || "Companion Robot"),
          el("span", { className: "badge badge-gold" }, `AC ${comp.armor_class ?? "—"}`),
          screenPill
        ),
        statusBadge
      ),
      el(
        "div",
        { className: "companion-strip-bars" },
        el(
          "div",
          { className: "companion-bar-group companion-bar-chassis" },
          el(
            "div",
            {
              className: "companion-hp-track",
              role: "progressbar",
              "aria-label": "Companion chassis hit points",
              "aria-valuenow": String(curHp),
              "aria-valuemin": "0",
              "aria-valuemax": String(maxHp),
            },
            el("div", {
              className: `companion-hp-fill ${hpTone}`,
              style: `width: ${hpPct}%;`,
            })
          ),
          el("span", { className: `companion-hp-num ${hpTone}` }, `${curHp}/${maxHp}`)
        ),
        screenBarNode
      )
    )
  );
}

function makeStatPill(el, label, value) {
  return el(
    "span",
    { className: "char-mod-pill" },
    el("span", { className: "char-mod-label" }, label),
    el("strong", { className: "char-mod-val" }, String(value))
  );
}

function getPackActionType(item) {
  const raw = String(item?.action_type || item?.usable_type || "").trim().toLowerCase();
  if (raw === "throwable_aoe" || raw === "throw_aoe") return "throw_aoe";
  if (raw === "throwable" || raw === "throw") return "throw";
  if (raw === "medical_heal" || raw === "medi_kit" || raw === "heal") return "heal";
  if (raw === "medical_cure" || raw === "cure") return "cure";
  if (raw === "medical_buff" || raw === "stim_dose" || raw === "buff") return "buff";
  if (raw === "defensive_device" || raw === "defensive") return "defensive";
  if (raw === "equip_weapon") return "equip_weapon";
  if (raw === "equip_armor") return "equip_armor";
  if (
    raw === "reload" ||
    raw === "reload_weapon" ||
    raw === "recharge" ||
    raw === "energy_cell" ||
    raw === "ammo_clip"
  ) {
    return "reload";
  }
  return raw || "use";
}

function getPackActionLabel(actionType) {
  switch (actionType) {
    case "throw_aoe":
      return "Throw AoE";
    case "throw":
      return "Throw";
    case "heal":
      return "Heal";
    case "cure":
      return "Cure";
    case "buff":
      return "Use Buff";
    case "defensive":
      return "Activate";
    case "equip_weapon":
      return "Equip";
    case "equip_armor":
      return "Wear";
    case "reload":
      return "Reload";
    default:
      return "Use";
  }
}

function isSelfTargetedMentalPower(power) {
  if (!power) return false;
  const kind = String(power.kind || "").toLowerCase();
  if (kind === "active_defense" || kind === "active_heal" || kind === "active_buff") {
    return true;
  }
  const lower = String(power.name || "").toLowerCase();
  return (
    lower.includes("force field") ||
    lower.includes("absorption") ||
    lower.includes("total healing") ||
    lower.includes("will force") ||
    lower.includes("mental control over physical") ||
    lower.includes("light wave") ||
    lower.includes("teleport")
  );
}

function isEscalatingMentalPower(power) {
  if (!power) return false;
  if (Number(power.rule?.escalating_max_dice || 0) > 1) return true;
  const lower = String(power.name || "").toLowerCase();
  return lower.includes("cryokinesis") || lower.includes("pyrokinesis");
}

function getMentalButtonLabel(power, { paralyzed, incapacitated, used, blastRecharging }) {
  if (paralyzed) return "Paralyzed";
  if (incapacitated) return "Incapacitated";
  if (used) return "Used";
  if (blastRecharging) return "Mental Blast (Recharging)";
  if (!power) return "Mental Attack";
  const lower = String(power.name || "").toLowerCase();
  const kind = String(power.kind || "").toLowerCase();
  if (lower.includes("force field")) return "Raise Force Field";
  if (lower.includes("absorption")) return "Activate Absorption";
  if (lower.includes("total healing") || kind === "active_heal") return "Total Healing";
  if (kind === "active_buff" || kind === "active_defense") return "Activate Buff";
  return "Mental Attack";
}

function badgeClassFromTone(tone) {
  const t = String(tone || "").toLowerCase();
  if (t === "danger") return "badge badge-danger";
  if (t === "warn") return "badge badge-warn";
  if (t === "ok" || t === "heal") return "badge badge-ok";
  if (t === "barrier" || t === "info") return "badge badge-barrier";
  if (t === "muted") return "badge badge-muted";
  return "badge badge-gold";
}

function inferToneFromText(line) {
  const text = String(line || "");
  if (text.includes("RETREATS") || text.includes("HOLDS") || text.includes("morale")) {
    return "morale";
  }
  if (
    text.includes("Force Field") ||
    text.includes("force field") ||
    text.includes("barrier") ||
    text.includes("Absorption") ||
    text.includes("absorption") ||
    text.includes("Light Wave") ||
    text.includes("Energy Cloak") ||
    text.includes("reflected")
  ) {
    return "barrier";
  }
  if (
    text.includes("regenerat") ||
    text.includes("Regenerat") ||
    text.includes("healed") ||
    text.includes("recovered") ||
    text.includes("cured")
  ) {
    return "heal";
  }
  if (
    text.includes("Poison") ||
    text.includes("Radiation") ||
    text.includes("PARALYZED") ||
    text.includes("paralytic") ||
    text.includes("Incapacitated") ||
    text.includes("incapacitated") ||
    text.includes("bleed") ||
    text.includes("Bleed") ||
    text.includes("stunned") ||
    text.includes("Stunned") ||
    text.includes("Tear Gas") ||
    text.includes("backfire") ||
    text.includes("Ambush")
  ) {
    return "hazard";
  }
  if (text.includes("HITS") || text.includes("hits") || text.includes("fallen")) {
    return "danger";
  }
  if (text.includes("MISSES") || text.includes("misses")) {
    return "miss";
  }
  return "info";
}

function formatSingleAttackLabel(attack, fallbackMs) {
  const count = Number(attack.count || 1);
  const countPrefix = count > 1 ? `${count}x ` : "";
  const name = attack.name || "Attack";
  const dice = attack.damage_dice && String(attack.damage_dice) !== "0" ? String(attack.damage_dice) : "";
  const isMental = String(attack.attack_type || "").toLowerCase() === "mental";
  let detail = "";
  if (dice && isMental) {
    detail = ` (${dice}, MS ${attack.mental_attack_ms || fallbackMs || 10})`;
  } else if (dice) {
    detail = ` (${dice})`;
  } else if (isMental) {
    detail = ` (Mental MS ${attack.mental_attack_ms || fallbackMs || 10})`;
  } else if (attack.special_note) {
    detail = ` (${attack.special_note})`;
  }
  return `${countPrefix}${name}${detail}`;
}

function formatAttackRoutineSummary(profile) {
  const attacks = Array.isArray(profile?.attacks) ? profile.attacks : [];
  if (attacks.length === 0) {
    return profile?.attacks_summary || `HD ${profile?.hit_dice ?? 1}, ${profile?.damage_dice || "1d6"} damage`;
  }
  const parts = attacks.map((atk) => formatSingleAttackLabel(atk, profile.mental_strength));
  if (profile.attack_mode === "choose" && parts.length > 1) {
    return `Choice: ${parts.join(" / ")}`;
  }
  return parts.join(", ");
}

function formatImmunityLabel(tag) {
  const cleaned = String(tag || "").trim();
  if (!cleaned) return "";
  return `Immune: ${cleaned.charAt(0).toUpperCase()}${cleaned.slice(1)}`;
}

function collectMonsterTraits(profile) {
  const items = [];
  const seenLower = new Set();

  const resistances = Array.isArray(profile?.resistances) ? profile.resistances : [];
  for (const raw of resistances) {
    const label = String(raw || "").trim();
    if (!label) continue;
    const key = label.toLowerCase();
    if (seenLower.has(key)) continue;
    seenLower.add(key);
    const isImmune = key.includes("immun");
    items.push({ label, kind: isImmune ? "immune" : "resist" });
  }

  const immunities = Array.isArray(profile?.immunities) ? profile.immunities : [];
  for (const rawTag of immunities) {
    const tag = String(rawTag || "").trim().toLowerCase();
    if (!tag) continue;
    const alreadyCovered = Array.from(seenLower).some((existing) => existing.includes(tag));
    if (alreadyCovered) continue;
    seenLower.add(tag);
    items.push({ label: formatImmunityLabel(tag), kind: "immune" });
  }

  const hazards = Array.isArray(profile?.hazards) ? profile.hazards : [];
  for (const rawHaz of hazards) {
    const label = String(rawHaz || "").trim();
    if (!label) continue;
    const key = label.toLowerCase();
    if (seenLower.has(key)) continue;
    seenLower.add(key);
    items.push({ label, kind: "hazard" });
  }

  return items;
}

let activeUnsubscribe = null;

export const combatModule = {
  title: "Combat Arena",

  unmount() {
    document.body.classList.remove("is-combat-active");
    if (typeof activeUnsubscribe === "function") {
      activeUnsubscribe();
      activeUnsubscribe = null;
    }
  },

  async mount(container, ctx) {
    const { el, clearEl, apiJson } = ctx;

    if (typeof activeUnsubscribe === "function") {
      activeUnsubscribe();
      activeUnsubscribe = null;
    }

    const state = {
      busy: false,
      error: "",
      creatures: [],
      workshopCreations: [],
      selectedCreatureSlug: "",
      wild: false,
      active: false,
      setupDrawerOpen: false,
      autoCounterAttack: true,
      checkArtifactCondition: false,
      robotClearance: null,
      stoodDownByClearance: false,
      openingAmbushPending: false,
      outcome: null, // null | "victory" | "retreated" | "defeat"
      explorerDefeated: false,
      explorerParalyzed: false,
      paralysisTurnsRemaining: 0,
      stimDoseActive: false,
      forceFieldHp: 0,
      forceFieldMaxHp: 0,
      lastMentalBlastRound: null,
      combatModifiers: null,
      usedPowers: [],
      absorptionHp: 0,
      absorptionMaxHp: 0,
      leechedHp: 0,
      leechedMaxHp: 0,
      incapacitatedTurns: 0,
      bleeding: false,
      cryoPyroStreak: 1,
      lastStreakPower: null,
      mindBoosterActive: false,
      mindBoosterBonus: 0,
      painReducerActive: false,
      antiRadActive: false,
      energyCloakActive: false,
      evasionTurns: 0,
      evasionPenalty: 0,
      evasionSource: "",
      acBuffBonus: 0,
      acBuffTurns: 0,
      lightWaveActive: false,
      willForceActive: false,
      mentalPhysicalDoubleActive: false,
      initialCharId: null,
      switchedExplorerWarning: "",
      initialExplorerHp: null,
      initialWeaponSnapshot: null,
      initialInventorySnapshot: null,
      initialArmorSnapshot: undefined,
      initialArmorClass: null,
      meleeRound: 1,
      fatigueRound: 1,
      exchangeSeq: 0,
      creature: null,
      profile: null,
      encounter: null,
      totalInitialCount: 0,
      initiative: null,
      monsters: [],
      targetIndex: null,
      explorer: cloneExplorerSheet(ctx.getActiveCharacter ? ctx.getActiveCharacter() : null),
      companionRobot: null,
      companionMedicalPatchUsed: false,
      usableInventory: [],
      selectedWeaponId: null,
      selectedPhysicalPowerName: "",
      selectedMutationName: "",
      abilitiesOpen: false,
      aftermath: null,
      combatId: null,
      encounterKey: "",
      claimingAftermath: false,
      aftermathClaimed: false,
      aftermathBonusBusy: false,
      aftermathRolledBonuses: [],
      aftermathRelicExamined: false,
      aftermathExaminedName: "",
      combatMode: ctx.mode || (ctx.getAppMode ? ctx.getAppMode() : "play"),
      fromExpedition: false,
      expeditionSector: null,
      expeditionContext: null,
      returnRoute: null,
      returnLabel: null,
      expeditionReturnSynced: false,
      flashExplorer: false,
      flashMonsterIndices: new Set(),
      sceneBannerSignature: "",
      tactical: normalizeTacticalState(null, null),
      pendingFloatChips: [],
      log: [], // { roundLabel, tone, flavor, mechanics, text, exchangeId }
    };

    function queueFloatChip(target, text, tone = "gold", delayMs = 0) {
      if (!text) return;
      state.pendingFloatChips.push({ target, text, tone, delayMs });
    }

    function refreshStanceLabel() {
      if (state.tactical.cover_turns > 0) {
        state.tactical.stance_label = "In Cover";
      } else if (state.tactical.charge_damage_bonus > 0 || state.tactical.charge_hit_bonus > 0) {
        state.tactical.stance_label = "Charging";
      } else if (state.tactical.aim_hit_bonus > 0) {
        state.tactical.stance_label = "Aiming";
      } else if (state.tactical.evade_ac_bonus > 0) {
        state.tactical.stance_label = "Evading";
      } else {
        state.tactical.stance_label = "Ready";
      }
    }

    function isPlayMode() {
      if (state.fromExpedition || state.expeditionContext) return true;
      const mode = state.combatMode || ctx.mode || (ctx.getAppMode ? ctx.getAppMode() : "play");
      return mode !== "referee";
    }

    function syncCombatAtmosphere() {
      if (typeof ctx.setAtmosphericContext !== "function") return;
      const ec = state.expeditionContext;
      let watchMood = null;
      if (ec?.watch_label) {
        const low = String(ec.watch_label).toLowerCase();
        if (low.includes("night")) watchMood = "night";
        else if (low.includes("dusk")) watchMood = "dusk";
        else if (low.includes("dawn")) watchMood = "dawn";
        else watchMood = "day";
      }
      const playActive = isPlayMode();
      ctx.setAtmosphericContext({
        location: playActive ? "combat" : "referee",
        terrain: playActive ? state.tactical?.terrain_key || ec?.terrain || null : null,
        weather: playActive ? ec?.weather?.id || state.tactical?.weather_id || "clear_sky" : "clear_sky",
        watch: watchMood,
      });
    }

    function syncExplorerHudQuietly(sheetOverride = null) {
      if (!isPlayMode() || typeof ctx.refreshActiveExplorerHud !== "function") return;
      const target = sheetOverride || state.explorer;
      if (target && target.id) {
        ctx.refreshActiveExplorerHud(target);
      }
    }

    function triggerElementHitFlash(node) {
      if (!node || !node.classList) return;
      node.classList.remove("is-hit-flash");
      void node.offsetWidth;
      node.classList.add("is-hit-flash");
      window.setTimeout(() => {
        if (node.isConnected) {
          node.classList.remove("is-hit-flash");
        }
      }, 460);
    }

    function findAftermathRelicIndex(af) {
      const inv = Array.isArray(state.explorer?.inventory) ? state.explorer.inventory : [];
      if (
        Number.isInteger(af?.inventory_index) &&
        af.inventory_index >= 0 &&
        af.inventory_index < inv.length &&
        isUnidentifiedRelicName(inv[af.inventory_index]?.name)
      ) {
        return af.inventory_index;
      }
      const relicName = String(af?.relic_name || "").trim().toLowerCase();
      if (relicName) {
        const matchIdx = inv.findIndex(
          (it) => it && Number(it.quantity ?? 1) > 0 && String(it.name || "").trim().toLowerCase() === relicName
        );
        if (matchIdx >= 0) return matchIdx;
      }
      if (af?.salvage?.matched_item) {
        for (let i = inv.length - 1; i >= 0; i -= 1) {
          if (inv[i] && Number(inv[i].quantity ?? 1) > 0 && isUnidentifiedRelicName(inv[i].name)) {
            return i;
          }
        }
      }
      return null;
    }

    function openAftermathRelicExaminer(af, triggerEl = null) {
      const idx = findAftermathRelicIndex(af);
      const salvage = af?.salvage || null;
      ctx.audio?.playSfx("artifact_ping");
      openFieldArtifactExaminerModal(ctx, {
        character: state.explorer,
        inventoryIndex: idx,
        expectedRelicName: af?.relic_name || state.explorer?.inventory?.[idx]?.name || null,
        item: idx === null ? salvage?.matched_item || null : null,
        salvage: idx === null ? salvage : null,
        condition: salvage?.condition || null,
        locationLabel: "Field Inspection",
        allowSell: false,
        trigger: triggerEl,
        onComplete: async (res) => {
          state.aftermathRelicExamined = true;
          state.aftermathExaminedName = res?.artifact_name || "Ancient Artifact";
          if (res?.character) {
            state.explorer = cloneExplorerSheet(res.character);
            if (typeof ctx.refreshActiveExplorerHud === "function") {
              ctx.refreshActiveExplorerHud(res.character);
            }
          }
          if (res?.experience_status && state.aftermath) {
            state.aftermath = {
              ...state.aftermath,
              experience_status: res.experience_status,
            };
          }
          renderAll();
        },
      });
    }

    function resetCombatState() {
      state.robotClearance = null;
      state.stoodDownByClearance = false;
      state.openingAmbushPending = false;
      state.outcome = null;
      state.explorerDefeated = false;
      state.explorerParalyzed = false;
      state.paralysisTurnsRemaining = 0;
      state.stimDoseActive = false;
      state.forceFieldHp = 0;
      state.forceFieldMaxHp = 0;
      state.lastMentalBlastRound = null;
      state.combatModifiers = null;
      state.usedPowers = [];
      state.absorptionHp = 0;
      state.absorptionMaxHp = 0;
      state.leechedHp = 0;
      state.leechedMaxHp = 0;
      state.incapacitatedTurns = 0;
      state.bleeding = false;
      state.cryoPyroStreak = 1;
      state.lastStreakPower = null;
      state.mindBoosterActive = false;
      state.mindBoosterBonus = 0;
      state.painReducerActive = false;
      state.antiRadActive = false;
      state.energyCloakActive = false;
      state.evasionTurns = 0;
      state.evasionPenalty = 0;
      state.evasionSource = "";
      state.acBuffBonus = 0;
      state.acBuffTurns = 0;
      state.lightWaveActive = false;
      state.willForceActive = false;
      state.mentalPhysicalDoubleActive = false;
      state.switchedExplorerWarning = "";
      state.fatigueRound = 1;
      state.selectedPhysicalPowerName = "";
      state.selectedMutationName = "";
      state.companionRobot = null;
      state.companionMedicalPatchUsed = false;
      state.aftermath = null;
      state.combatId = null;
      state.encounterKey = "";
      state.claimingAftermath = false;
      state.aftermathClaimed = false;
      state.aftermathBonusBusy = false;
      state.aftermathRolledBonuses = [];
      state.aftermathRelicExamined = false;
      state.aftermathExaminedName = "";
      state.flashExplorer = false;
      state.flashMonsterIndices = new Set();
      state.sceneBannerSignature = "";
      state.tactical = normalizeTacticalState(null, null);
      state.pendingFloatChips = [];
    }

    function explorerHasTotalCarapace() {
      if (state.combatModifiers) {
        return Boolean(state.combatModifiers.has_total_carapace);
      }
      const muts = state.explorer?.physical_mutations || [];
      return muts.some((m) =>
        String(m?.name || "")
          .toLowerCase()
          .includes("total carapace")
      );
    }

    function isExplorerFallen() {
      return Boolean(state.explorerDefeated) || Number(state.explorer?.current_hp ?? 0) <= 0;
    }

    function isExplorerIncapacitated() {
      return Number(state.incapacitatedTurns || 0) > 0;
    }

    function isPowerUsed(name) {
      const key = String(name || "").trim().toLowerCase();
      if (!key) return false;
      return state.usedPowers.some((p) => String(p || "").trim().toLowerCase() === key);
    }

    function markPowerUsed(name) {
      const clean = String(name || "").trim();
      if (!clean || isPowerUsed(clean)) return;
      state.usedPowers.push(clean);
    }

    function resetCryoPyroStreak() {
      state.cryoPyroStreak = 1;
      state.lastStreakPower = null;
    }

    function isMentalBlastOnCooldown(mutationName) {
      return (
        String(mutationName || "")
          .toLowerCase()
          .includes("mental blast") &&
        state.lastMentalBlastRound !== null &&
        state.meleeRound - state.lastMentalBlastRound < 2
      );
    }

    function getWeaponsList() {
      const equipped = state.explorer?.equipped_weapons || [];
      return equipped.length > 0 ? equipped : [FALLBACK_WEAPON];
    }

    function ensureSelectedWeapon() {
      const weapons = getWeaponsList();
      const exists = weapons.some((w) => w.id === state.selectedWeaponId);
      if (!exists) {
        state.selectedWeaponId = weapons[0].id;
      }
      return weapons.find((w) => w.id === state.selectedWeaponId) || weapons[0];
    }

    function getActivePhysicalPowers() {
      if (
        state.combatModifiers &&
        Array.isArray(state.combatModifiers.active_physical_powers)
      ) {
        return state.combatModifiers.active_physical_powers;
      }
      return [];
    }

    function ensureSelectedPhysicalPower() {
      const powers = getActivePhysicalPowers();
      if (powers.length === 0) {
        state.selectedPhysicalPowerName = "";
        return null;
      }
      const existing = powers.find((p) => p.name === state.selectedPhysicalPowerName);
      if (existing && !isPowerUsed(existing.name)) {
        return existing;
      }
      const firstAvailable = powers.find((p) => !isPowerUsed(p.name));
      const chosen = firstAvailable || existing || powers[0];
      state.selectedPhysicalPowerName = chosen.name;
      return chosen;
    }

    function getActiveMentalPowers() {
      if (
        state.combatModifiers &&
        Array.isArray(state.combatModifiers.active_mental_powers)
      ) {
        return state.combatModifiers.active_mental_powers;
      }
      const raw = state.explorer?.mental_mutations || [];
      return raw
        .filter((m) => m && !m.is_defect && m.name)
        .map((m) => ({
          name: m.name,
          kind: String(m.name).toLowerCase().includes("force field")
            ? "active_defense"
            : "active_attack",
          summary: m.description || "",
          rule: null,
        }));
    }

    function ensureSelectedMutation() {
      const powers = getActiveMentalPowers();
      if (powers.length === 0) {
        state.selectedMutationName = "";
        return null;
      }
      const existing = powers.find((p) => p.name === state.selectedMutationName);
      if (existing && !isPowerUsed(existing.name)) {
        return existing;
      }
      const firstAvailable = powers.find((p) => !isPowerUsed(p.name));
      const chosen = firstAvailable || existing || powers[0];
      state.selectedMutationName = chosen.name;
      return chosen;
    }

    function getLivingMonsters() {
      return state.monsters.filter((m) => m.alive && m.current_hp > 0);
    }

    function hasLivingMonsters() {
      return getLivingMonsters().length > 0;
    }

    function isCompanionActive() {
      return Boolean(state.companionRobot && !isCompanionDestroyed(state.companionRobot));
    }

    function serializeLivingMonsters() {
      return getLivingMonsters().map((m) => ({
        index: m.index,
        label: m.label,
        name: m.label || state.creature?.name || "Monster",
        hp: m.current_hp,
        max_hp: m.max_hp,
        current_hp: m.current_hp,
        alive: m.alive,
        ac: m.ac,
        immunities: state.profile?.immunities || [],
        stunned_turns: Number(m.stunned_turns || 0),
        tear_gas_turns: Number(m.tear_gas_turns || 0),
        energy_screen_hp: Number(m.energy_screen_hp || 0),
        energy_screen_max_hp: Number(m.energy_screen_max_hp || 0),
      }));
    }

    function applyAffectedMonsters(affectedMonsters, fallbackTarget, resObj) {
      let damaged = false;
      let screenHit = false;
      if (Array.isArray(affectedMonsters) && affectedMonsters.length > 0) {
        for (const aff of affectedMonsters) {
          const m = state.monsters.find((item) => item.index === aff.index);
          if (!m) continue;
          const prevHp = Number(m.current_hp || 0);
          const prevScreen = Number(m.energy_screen_hp || 0);
          const nextScreenHp =
            aff.new_energy_screen_hp ??
            aff.target_new_energy_screen_hp ??
            aff.energy_screen_hp ??
            (affectedMonsters.length === 1
              ? (resObj?.target_new_energy_screen_hp ?? resObj?.new_energy_screen_hp)
              : undefined);
          if (nextScreenHp !== undefined && nextScreenHp !== null) {
            m.energy_screen_hp = Math.max(0, Number(nextScreenHp));
            if (m.energy_screen_hp < prevScreen) {
              screenHit = true;
              state.flashMonsterIndices.add(m.index);
            }
          }
          const nextHp = aff.new_hp ?? aff.target_new_hp ?? aff.current_hp ?? aff.hp;
          if (nextHp !== undefined && nextHp !== null) {
            m.current_hp = Math.max(0, Number(nextHp));
            if (m.current_hp < prevHp) {
              damaged = true;
              state.flashMonsterIndices.add(m.index);
            }
          }
          if (aff.defeated || m.current_hp <= 0) {
            m.alive = false;
            m.current_hp = 0;
            if (prevHp > 0) {
              damaged = true;
              state.flashMonsterIndices.add(m.index);
            }
          }
          if (m.alive) {
            const stunVal = Number(aff.stunned_turns ?? aff.target_stunned_turns ?? 0);
            if (stunVal > 0) {
              m.stunned_turns = Math.max(Number(m.stunned_turns || 0), stunVal);
            }
            const gasVal = Number(aff.tear_gas_turns ?? aff.target_tear_gas_turns ?? 0);
            if (gasVal > 0) {
              m.tear_gas_turns = Math.max(Number(m.tear_gas_turns || 0), gasVal);
            }
          }
        }
        return { damaged, screenHit };
      }

      if (fallbackTarget && resObj) {
        const prevHp = Number(fallbackTarget.current_hp || 0);
        const prevScreen = Number(fallbackTarget.energy_screen_hp || 0);
        const nextScreenHp =
          resObj.target_new_energy_screen_hp ?? resObj.new_energy_screen_hp;
        if (nextScreenHp !== undefined && nextScreenHp !== null) {
          fallbackTarget.energy_screen_hp = Math.max(0, Number(nextScreenHp));
          if (fallbackTarget.energy_screen_hp < prevScreen) {
            screenHit = true;
            state.flashMonsterIndices.add(fallbackTarget.index);
          }
        }
        const nextHp = resObj.target_new_hp ?? resObj.new_target_hp;
        if (nextHp !== undefined && nextHp !== null) {
          fallbackTarget.current_hp = Math.max(0, Number(nextHp));
          if (fallbackTarget.current_hp < prevHp) {
            damaged = true;
            state.flashMonsterIndices.add(fallbackTarget.index);
          }
          if (resObj.target_defeated || fallbackTarget.current_hp <= 0) {
            fallbackTarget.alive = false;
            fallbackTarget.current_hp = 0;
          }
        }
        if (fallbackTarget.alive) {
          const stunVal = Number(resObj.target_stunned_turns || 0);
          if (stunVal > 0) {
            fallbackTarget.stunned_turns = Math.max(
              Number(fallbackTarget.stunned_turns || 0),
              stunVal
            );
          }
          const gasVal = Number(resObj.target_tear_gas_turns || 0);
          if (gasVal > 0) {
            fallbackTarget.tear_gas_turns = Math.max(
              Number(fallbackTarget.tear_gas_turns || 0),
              gasVal
            );
          }
        }
      }
      return { damaged, screenHit };
    }

    function ensureTargetSelected() {
      const living = getLivingMonsters();
      if (living.length === 0) {
        state.targetIndex = null;
        return null;
      }
      const current = living.find((m) => m.index === state.targetIndex);
      if (current) {
        return current;
      }
      state.targetIndex = living[0].index;
      return living[0];
    }

    function pushLogEntry({
      roundLabel,
      tone = "info",
      flavor = "",
      mechanics = "",
      text = "",
      exchangeId = state.exchangeSeq,
    }) {
      const cleanFlavor = String(flavor || "").trim();
      const cleanMechanics = String(mechanics || "").trim();
      const cleanText = String(text || cleanFlavor || cleanMechanics || "").trim();
      if (!cleanText) return;
      state.log.push({
        roundLabel: String(roundLabel || ""),
        tone: String(tone || "info"),
        flavor: cleanFlavor,
        mechanics: cleanMechanics,
        text: cleanText,
        exchangeId: Number(exchangeId || 0),
      });
    }

    function pushLog(roundLabel, text, tone = "info", exchangeId = state.exchangeSeq) {
      pushLogEntry({ roundLabel, tone, text, exchangeId });
    }

    function clearPersistedCombatState(modeOverride = null, charIdOverride = null) {
      const targetMode = modeOverride || (isPlayMode() ? "play" : "referee");
      if (targetMode === "referee") {
        clearRefereeCombatSnapshot();
        return;
      }
      const targetCharId =
        charIdOverride !== null && charIdOverride !== undefined
          ? charIdOverride
          : state.initialCharId || state.explorer?.id || null;
      clearPlayCombatSnapshotForChar(targetCharId || "__adhoc__");
    }

    function persistCombatState() {
      if (!state.active || !state.creature || !state.profile) {
        return;
      }
      try {
        const targetMode = isPlayMode() ? "play" : "referee";
        const computedEncounterKey =
          state.encounterKey ||
          buildCombatEncounterKey({
            charId: state.initialCharId || state.explorer?.id || "",
            expeditionId: state.expeditionContext?.expedition_id || "",
            encounterId: state.expeditionContext?.encounter_id || "",
            sectorName: state.expeditionContext?.sector_name || state.expeditionSector || "",
            q: state.expeditionContext?.q,
            r: state.expeditionContext?.r,
            creatureSlug: state.selectedCreatureSlug || state.creature?.slug || "",
            encounterType: state.expeditionContext?.encounter_type || "",
          });
        state.encounterKey = computedEncounterKey;

        const snapshot = {
          active: true,
          combatMode: targetMode,
          combatId: state.combatId || null,
          encounterKey: computedEncounterKey,
          selectedCreatureSlug: state.selectedCreatureSlug,
          wild: Boolean(state.wild),
          autoCounterAttack: Boolean(state.autoCounterAttack),
          checkArtifactCondition: Boolean(state.checkArtifactCondition),
          robotClearance: state.robotClearance,
          stoodDownByClearance: Boolean(state.stoodDownByClearance),
          openingAmbushPending: Boolean(state.openingAmbushPending),
          outcome: state.outcome,
          explorerDefeated: Boolean(state.explorerDefeated),
          explorerParalyzed: Boolean(state.explorerParalyzed),
          paralysisTurnsRemaining: Number(state.paralysisTurnsRemaining || 0),
          stimDoseActive: Boolean(state.stimDoseActive),
          forceFieldHp: Number(state.forceFieldHp || 0),
          forceFieldMaxHp: Number(state.forceFieldMaxHp || 0),
          lastMentalBlastRound: state.lastMentalBlastRound,
          combatModifiers: state.combatModifiers,
          usedPowers: Array.isArray(state.usedPowers) ? state.usedPowers : [],
          absorptionHp: Number(state.absorptionHp || 0),
          absorptionMaxHp: Number(state.absorptionMaxHp || 0),
          leechedHp: Number(state.leechedHp || 0),
          leechedMaxHp: Number(state.leechedMaxHp || 0),
          incapacitatedTurns: Number(state.incapacitatedTurns || 0),
          bleeding: Boolean(state.bleeding),
          cryoPyroStreak: Number(state.cryoPyroStreak || 1),
          lastStreakPower: state.lastStreakPower,
          mindBoosterActive: Boolean(state.mindBoosterActive),
          mindBoosterBonus: Number(state.mindBoosterBonus || 0),
          painReducerActive: Boolean(state.painReducerActive),
          antiRadActive: Boolean(state.antiRadActive),
          energyCloakActive: Boolean(state.energyCloakActive),
          evasionTurns: Number(state.evasionTurns || 0),
          evasionPenalty: Number(state.evasionPenalty || 0),
          evasionSource: String(state.evasionSource || ""),
          acBuffBonus: Number(state.acBuffBonus || 0),
          acBuffTurns: Number(state.acBuffTurns || 0),
          lightWaveActive: Boolean(state.lightWaveActive),
          willForceActive: Boolean(state.willForceActive),
          mentalPhysicalDoubleActive: Boolean(state.mentalPhysicalDoubleActive),
          initialCharId: state.initialCharId || null,
          initialExplorerHp: state.initialExplorerHp,
          initialWeaponSnapshot: state.initialWeaponSnapshot,
          initialInventorySnapshot: state.initialInventorySnapshot,
          initialArmorSnapshot:
            state.initialArmorSnapshot === undefined ? null : state.initialArmorSnapshot,
          initialArmorClass: state.initialArmorClass,
          meleeRound: Number(state.meleeRound || 1),
          fatigueRound: Number(state.fatigueRound || 1),
          exchangeSeq: Number(state.exchangeSeq || 0),
          creature: state.creature,
          profile: state.profile,
          encounter: state.encounter,
          totalInitialCount: Number(state.totalInitialCount || 0),
          initiative: state.initiative,
          monsters: state.monsters,
          targetIndex: state.targetIndex,
          explorer: state.explorer,
          companionRobot: state.companionRobot,
          companionMedicalPatchUsed: Boolean(state.companionMedicalPatchUsed),
          usableInventory: Array.isArray(state.usableInventory) ? state.usableInventory : [],
          selectedWeaponId: state.selectedWeaponId,
          selectedPhysicalPowerName: state.selectedPhysicalPowerName,
          selectedMutationName: state.selectedMutationName,
          abilitiesOpen: Boolean(state.abilitiesOpen),
          aftermath: state.aftermath,
          aftermathClaimed: Boolean(state.aftermathClaimed || state.aftermath),
          aftermathRolledBonuses: Array.isArray(state.aftermathRolledBonuses)
            ? state.aftermathRolledBonuses
            : [],
          aftermathRelicExamined: Boolean(state.aftermathRelicExamined),
          aftermathExaminedName: String(state.aftermathExaminedName || ""),
          fromExpedition: Boolean(state.fromExpedition),
          expeditionSector: state.expeditionSector || null,
          expeditionContext: state.expeditionContext || null,
          returnRoute: state.returnRoute || null,
          returnLabel: state.returnLabel || null,
          expeditionReturnSynced: Boolean(state.expeditionReturnSynced),
          tactical: deepClone(state.tactical),
          log: Array.isArray(state.log) ? state.log : [],
        };
        if (targetMode === "referee") {
          writeRefereeCombatSnapshot(snapshot);
        } else {
          writePlayCombatSnapshot(state.initialCharId || state.explorer?.id || null, snapshot);
          if (typeof ctx.refreshActiveExplorerHud === "function") {
            ctx.refreshActiveExplorerHud();
          }
        }
      } catch {
        // Ignore storage quota or serialization issues
      }
    }

    function restorePersistedCombatState(modeOverride = null, charIdOverride = null) {
      const targetMode = modeOverride || (isPlayMode() ? "play" : "referee");
      const resolvedCharId =
        targetMode === "play"
          ? charIdOverride !== null && charIdOverride !== undefined
            ? charIdOverride
            : ctx.getActiveCharacter
              ? ctx.getActiveCharacter()?.id || null
              : null
          : null;
      const snap =
        targetMode === "play"
          ? readRawCombatSnapshot("play", resolvedCharId || "__adhoc__")
          : readRawCombatSnapshot("referee");
      if (!snap) return false;

      resetCombatState();
      state.active = true;
      state.combatMode = targetMode;
      state.combatId = snap.combatId || null;
      state.encounterKey = String(snap.encounterKey || "");
      state.selectedCreatureSlug = snap.selectedCreatureSlug || snap.creature.slug || "";
      state.wild = Boolean(snap.wild);
      state.autoCounterAttack =
        snap.autoCounterAttack !== undefined ? Boolean(snap.autoCounterAttack) : true;
      state.checkArtifactCondition = Boolean(snap.checkArtifactCondition);
      state.robotClearance = snap.robotClearance || null;
      state.stoodDownByClearance = Boolean(snap.stoodDownByClearance);
      state.openingAmbushPending = Boolean(snap.openingAmbushPending);
      state.outcome = snap.outcome || null;
      state.explorerDefeated = Boolean(snap.explorerDefeated);
      state.explorerParalyzed = Boolean(snap.explorerParalyzed);
      state.paralysisTurnsRemaining = Number(snap.paralysisTurnsRemaining || 0);
      state.stimDoseActive = Boolean(snap.stimDoseActive);
      state.forceFieldHp = Number(snap.forceFieldHp || 0);
      state.forceFieldMaxHp = Number(snap.forceFieldMaxHp || 0);
      state.lastMentalBlastRound =
        snap.lastMentalBlastRound !== undefined ? snap.lastMentalBlastRound : null;
      state.combatModifiers = snap.combatModifiers || null;
      state.usedPowers = Array.isArray(snap.usedPowers) ? [...snap.usedPowers] : [];
      state.absorptionHp = Number(snap.absorptionHp || 0);
      state.absorptionMaxHp = Number(snap.absorptionMaxHp || 0);
      state.leechedHp = Number(snap.leechedHp || 0);
      state.leechedMaxHp = Number(snap.leechedMaxHp || 0);
      state.incapacitatedTurns = Number(snap.incapacitatedTurns || 0);
      state.bleeding = Boolean(snap.bleeding);
      state.cryoPyroStreak = Math.max(1, Number(snap.cryoPyroStreak || 1));
      state.lastStreakPower = snap.lastStreakPower || null;
      state.mindBoosterActive = Boolean(snap.mindBoosterActive);
      state.mindBoosterBonus = Number(snap.mindBoosterBonus || 0);
      state.painReducerActive = Boolean(snap.painReducerActive);
      state.antiRadActive = Boolean(snap.antiRadActive);
      state.energyCloakActive = Boolean(snap.energyCloakActive);
      state.evasionTurns = Number(snap.evasionTurns || 0);
      state.evasionPenalty = Number(snap.evasionPenalty || 0);
      state.evasionSource = String(snap.evasionSource || "");
      state.acBuffBonus = Number(snap.acBuffBonus || 0);
      state.acBuffTurns = Number(snap.acBuffTurns || 0);
      state.lightWaveActive = Boolean(snap.lightWaveActive);
      state.willForceActive = Boolean(snap.willForceActive);
      state.mentalPhysicalDoubleActive = Boolean(snap.mentalPhysicalDoubleActive);
      state.initialCharId = snap.initialCharId || snap.explorer?.id || null;
      state.initialExplorerHp =
        snap.initialExplorerHp !== undefined ? snap.initialExplorerHp : null;
      state.initialWeaponSnapshot = Array.isArray(snap.initialWeaponSnapshot)
        ? snap.initialWeaponSnapshot
        : null;
      state.initialInventorySnapshot = Array.isArray(snap.initialInventorySnapshot)
        ? snap.initialInventorySnapshot
        : null;
      state.initialArmorSnapshot =
        "initialArmorSnapshot" in snap ? snap.initialArmorSnapshot : undefined;
      state.initialArmorClass =
        snap.initialArmorClass !== undefined ? snap.initialArmorClass : null;
      state.meleeRound = Math.max(1, Number(snap.meleeRound || 1));
      state.fatigueRound = Math.max(1, Number(snap.fatigueRound || 1));
      state.exchangeSeq = Number(snap.exchangeSeq || 0);
      state.creature = snap.creature;
      state.profile = snap.profile;
      state.encounter = snap.encounter || null;
      state.totalInitialCount = Number(snap.totalInitialCount || snap.monsters.length || 0);
      state.initiative = snap.initiative || null;
      state.monsters = snap.monsters.map((m) => ({
        ...m,
        stunned_turns: Number(m.stunned_turns || 0),
        tear_gas_turns: Number(m.tear_gas_turns || 0),
        energy_screen_hp: Number(m.energy_screen_hp || 0),
        energy_screen_max_hp: Number(m.energy_screen_max_hp || 0),
      }));
      state.targetIndex = snap.targetIndex !== undefined ? snap.targetIndex : null;
      state.explorer = cloneExplorerSheet(snap.explorer);
      state.companionRobot = snap.companionRobot ? deepClone(snap.companionRobot) : null;
      state.companionMedicalPatchUsed = Boolean(snap.companionMedicalPatchUsed);
      state.usableInventory = Array.isArray(snap.usableInventory) ? snap.usableInventory : [];
      state.selectedWeaponId = snap.selectedWeaponId || null;
      state.selectedPhysicalPowerName = snap.selectedPhysicalPowerName || "";
      state.selectedMutationName = snap.selectedMutationName || "";
      state.abilitiesOpen = Boolean(snap.abilitiesOpen);
      state.aftermath = snap.aftermath || null;
      state.aftermathClaimed = Boolean(snap.aftermathClaimed || snap.aftermath);
      state.claimingAftermath = false;
      state.aftermathRolledBonuses = Array.isArray(snap.aftermathRolledBonuses)
        ? [...snap.aftermathRolledBonuses]
        : [];
      state.aftermathRelicExamined = Boolean(snap.aftermathRelicExamined);
      state.aftermathExaminedName = String(snap.aftermathExaminedName || "");
      state.fromExpedition = Boolean(snap.fromExpedition);
      state.expeditionSector = snap.expeditionSector ? String(snap.expeditionSector) : null;
      state.expeditionContext =
        snap.expeditionContext && typeof snap.expeditionContext === "object"
          ? { ...snap.expeditionContext }
          : state.fromExpedition
            ? buildExpeditionContextFromSheet(snap.explorer, snap.expeditionSector)
            : null;
      state.returnRoute = snap.returnRoute || (state.fromExpedition ? "#wasteland" : null);
      state.returnLabel = snap.returnLabel || (state.fromExpedition ? "Return to Wasteland" : null);
      state.expeditionReturnSynced = Boolean(snap.expeditionReturnSynced);
      state.tactical = normalizeTacticalState(snap.tactical || null, state.expeditionContext);
      state.log = Array.isArray(snap.log) ? [...snap.log] : [];
      if (!state.encounterKey) {
        state.encounterKey = buildCombatEncounterKey({
          charId: state.initialCharId || state.explorer?.id || "",
          expeditionId: state.expeditionContext?.expedition_id || "",
          encounterId: state.expeditionContext?.encounter_id || "",
          sectorName: state.expeditionContext?.sector_name || state.expeditionSector || "",
          q: state.expeditionContext?.q,
          r: state.expeditionContext?.r,
          creatureSlug: state.selectedCreatureSlug || state.creature?.slug || "",
          encounterType: state.expeditionContext?.encounter_type || "",
        });
      }

      ensureSelectedWeapon();
      ensureSelectedPhysicalPower();
      ensureSelectedMutation();
      ensureTargetSelected();

      const activeGlobal = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
      const activeGlobalId = activeGlobal ? activeGlobal.id : null;
      if (
        (state.initialCharId && activeGlobalId !== state.initialCharId) ||
        (!state.initialCharId && activeGlobalId !== null)
      ) {
        state.switchedExplorerWarning = `Combat is locked to ${state.explorer?.name || "this explorer"}. End or Flee this fight before switching explorers.`;
      } else {
        state.switchedExplorerWarning = "";
      }

      return true;
    }

    /* --- Top-level stable DOM structure (no scroll jump on updates) --- */
    const hero = el(
      "section",
      { className: "module-hero combat-hero" },
      el("p", { className: "eyebrow" }, "Gamma World · First Edition Combat Arena"),
      el("h1", {}, "Combat Arena"),
      el(
        "p",
        { className: "module-intro" },
        "Resolve Physical Attack Matrix I & II, Mental Attacks, Poison/Radiation hazards, Morale checks, and post-combat XP & salvage."
      )
    );

    const explorerSelectEl = el("select", { id: "combat-explorer-select" });
    const creatureSelectEl = el("select", { id: "combat-creature-select" });
    const wildCheckboxEl = el("input", {
      id: "combat-wild-checkbox",
      type: "checkbox",
    });
    const startBtnEl = el(
      "button",
      { type: "button", className: "btn btn-primary" },
      "Start Combat"
    );
    const setupErrorEl = el("p", { className: "dice-error combat-setup-error", hidden: true });

    const setupBarEl = el(
      "section",
      { className: "panel combat-setup-bar" },
      el(
        "div",
        { className: "combat-setup-grid" },
        el(
          "div",
          { className: "char-field combat-field-compact" },
          el("label", { for: "combat-explorer-select" }, "Active Explorer"),
          explorerSelectEl
        ),
        el(
          "div",
          { className: "char-field combat-field-compact" },
          el("label", { for: "combat-creature-select" }, "Creature"),
          creatureSelectEl
        ),
        el(
          "label",
          { className: "combat-checkbox-label", for: "combat-wild-checkbox" },
          wildCheckboxEl,
          el("span", {}, "Wild Herd/Group")
        ),
        el("div", { className: "combat-setup-action" }, startBtnEl)
      ),
      setupErrorEl
    );

    const emptyStateEl = el(
      "section",
      { className: "panel combat-empty-state" },
      el("h2", {}, "Ready for Encounter"),
      el(
        "p",
        { className: "muted" },
        "Choose an explorer from your roster (or fight in Manual mode), select any of the 48 Gamma World creatures or your saved Workshop creations above, and press Start Combat. You can also launch directly from the Bestiary, Workshop, or Referee Workbench."
      )
    );

    const playEmptyStateEl = el("div", { className: "combat-play-empty", hidden: true });
    const sceneStripHostEl = el("div", { className: "combat-scene-strip-host" });
    const bannerHostEl = el("div", { className: "combat-banner-host" });
    const lastExchangeEl = el("section", {
      className: "combat-last-exchange",
      hidden: true,
      "aria-live": "polite",
    });
    const explorerPanelEl = el("section", { className: "panel combat-panel combat-explorer-panel" });
    const monstersPanelEl = el("section", { className: "panel combat-panel combat-monsters-panel" });
    const arenaGridEl = el(
      "div",
      { className: "combat-arena-grid" },
      explorerPanelEl,
      monstersPanelEl
    );
    const actionBarEl = el("section", { className: "panel combat-action-bar is-sticky" });
    const logPanelEl = el("section", { className: "panel combat-log-panel" });

    const arenaRegionEl = el(
      "div",
      { className: "combat-arena-region", hidden: true },
      sceneStripHostEl,
      bannerHostEl,
      lastExchangeEl,
      actionBarEl,
      arenaGridEl,
      logPanelEl
    );

    container.append(hero, setupBarEl, emptyStateEl, playEmptyStateEl, arenaRegionEl);

    /* --- Sync helpers --- */
    function renderExplorerSelect() {
      const roster = ctx.getRoster ? ctx.getRoster() : [];
      const active = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
      const activeId = active ? active.id : "";
      clearEl(explorerSelectEl);
      explorerSelectEl.append(el("option", { value: "" }, "Manual Explorer (Default Stats)"));
      for (const item of roster) {
        explorerSelectEl.append(
          el(
            "option",
            { value: item.id, selected: item.id === activeId },
            `${item.name} (${item.character_type} · HP ${item.current_hp}/${item.max_hp})`
          )
        );
      }
    }

    async function refreshWorkshopCreations() {
      try {
        const res = await apiJson("/api/workshop/saved");
        state.workshopCreations = Array.isArray(res?.items) ? res.items : [];
      } catch {
        state.workshopCreations = [];
      }
    }

    function renderCreatureSelect() {
      clearEl(creatureSelectEl);

      const bestiaryGroup = el("optgroup", {
        label: `Official Bestiary (${state.creatures.length})`,
      });
      for (const c of state.creatures) {
        bestiaryGroup.append(
          el(
            "option",
            { value: c.slug, selected: c.slug === state.selectedCreatureSlug },
            `${c.name} (AC ${c.stats.armor_class} · HD ${c.stats.hit_dice})`
          )
        );
      }
      creatureSelectEl.append(bestiaryGroup);

      if (Array.isArray(state.workshopCreations) && state.workshopCreations.length > 0) {
        const wsGroup = el("optgroup", {
          label: `Workshop Creations (${state.workshopCreations.length})`,
        });
        for (const item of state.workshopCreations) {
          const isRobot = item.workshop_kind === "robot";
          const acVal = item.combat_profile?.armor_class ?? item.stats?.armor_class ?? "?";
          const hdVal = item.combat_profile?.hit_dice ?? item.stats?.hit_dice ?? "?";
          const detailText = isRobot
            ? `Robot · AC ${acVal} · Stage ${formatStageRoman(item.security_stage || 1)}`
            : `Mutant · AC ${acVal} · HD ${hdVal}`;
          wsGroup.append(
            el(
              "option",
              { value: item.slug, selected: item.slug === state.selectedCreatureSlug },
              `${item.name} (${detailText})`
            )
          );
        }
        creatureSelectEl.append(wsGroup);
      }

      const allSlugs = new Set([
        ...state.creatures.map((c) => c.slug),
        ...state.workshopCreations.map((c) => c.slug),
      ]);
      if (state.selectedCreatureSlug && allSlugs.has(state.selectedCreatureSlug)) {
        creatureSelectEl.value = state.selectedCreatureSlug;
      } else if (state.creatures.length > 0) {
        state.selectedCreatureSlug = state.creatures[0].slug;
        creatureSelectEl.value = state.selectedCreatureSlug;
      } else if (state.workshopCreations.length > 0) {
        state.selectedCreatureSlug = state.workshopCreations[0].slug;
        creatureSelectEl.value = state.selectedCreatureSlug;
      }
    }

    /* --- Section renderers --- */
    function renderPlayEmptyState() {
      clearEl(playEmptyStateEl);
      if (state.active || !isPlayMode()) {
        playEmptyStateEl.hidden = true;
        return;
      }
      playEmptyStateEl.hidden = false;

      const activeChar = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
      const hasExp = Boolean(activeChar?.expedition_state);
      const navActions = [];
      if (activeChar && hasExp) {
        navActions.push(
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              onClick: () => ctx.navigate("#wasteland"),
            },
            "Return to Wasteland"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary",
              onClick: () => ctx.navigate("#haven"),
            },
            "Visit Haven Outpost"
          )
        );
      } else if (activeChar) {
        navActions.push(
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              onClick: () => ctx.navigate("#haven/gate"),
            },
            "Prepare at Haven Gate"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary",
              onClick: () => ctx.navigate("#haven"),
            },
            "Enter Haven Outpost"
          )
        );
      } else {
        navActions.push(
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              onClick: () => ctx.navigate("#explorer/welcome"),
            },
            "Choose or Roll Explorer"
          )
        );
      }

      const emptyBanner = renderSceneBanner({
        imageUrl: "/assets/images/ui/web/combat-hero.webp",
        eyebrow: "Gamma World · 2471 AD · Perimeter Clear",
        title: "No Active Ambush",
        subtitle: hasExp
          ? `${activeChar.name}'s perimeter in ${activeChar.expedition_state.sector_name || "the wasteland"} is quiet. Step back onto your sector chart to press deeper into the ruins.`
          : "All is quiet inside the stockade. Combat erupts naturally when wasteland beasts, raiders, or rogue Ancient robots cross your trail during an Expedition.",
        compact: true,
        actions: navActions,
      });

      const practiceSelect = el(
        "select",
        {
          id: "combat-practice-creature-select",
          onChange: (e) => {
            state.selectedCreatureSlug = e.currentTarget.value;
          },
        },
        ...state.creatures.map((c) =>
          el(
            "option",
            { value: c.slug, selected: c.slug === state.selectedCreatureSlug },
            `${c.name} (AC ${c.stats.armor_class} · HD ${c.stats.hit_dice})`
          )
        )
      );

      const practiceDetails = el(
        "details",
        { className: "panel", style: "margin-top: 12px;" },
        el(
          "summary",
          { style: "cursor: pointer; font-weight: 600; color: var(--gold);" },
          "Quick Practice Skirmish (Optional Sparring Test)"
        ),
        el(
          "div",
          { style: "margin-top: 12px; display: flex; flex-direction: column; gap: 10px;" },
          el(
            "p",
            { className: "muted", style: "margin: 0; font-size: 0.86rem;" },
            activeChar
              ? `Test ${activeChar.name}'s equipped weapons, mutations, and Companion Robot in a standalone 1978 skirmish against a Bestiary foe.`
              : "Select or create an Explorer first to run a practice skirmish."
          ),
          el(
            "div",
            { style: "display: flex; align-items: center; gap: 10px; flex-wrap: wrap;" },
            practiceSelect,
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary",
                disabled: state.busy || !activeChar || !state.selectedCreatureSlug,
                onClick: () =>
                  startNewCombat(state.selectedCreatureSlug, false, null, {
                    fromExpedition: false,
                    combatMode: "play",
                    returnRoute: hasExp ? "#wasteland" : "#haven",
                    returnLabel: hasExp ? "Return to Wasteland" : "Return to Haven Outpost",
                  }),
              },
              "Start Practice Skirmish"
            )
          )
        )
      );

      playEmptyStateEl.append(emptyBanner);
      if (state.error) {
        playEmptyStateEl.append(
          el("div", { className: "char-banner char-banner-error", role: "alert" }, state.error)
        );
      }
      if (state.creatures.length > 0) {
        playEmptyStateEl.append(practiceDetails);
      }
    }

    function renderSceneStrip() {
      if (!state.active) {
        if (state.sceneBannerSignature !== "") {
          state.sceneBannerSignature = "";
          clearEl(sceneStripHostEl);
        }
        return;
      }

      const ec =
        state.expeditionContext ||
        (state.fromExpedition
          ? buildExpeditionContextFromSheet(state.explorer, state.expeditionSector)
          : null);
      const target = ensureTargetSelected();
      const living = getLivingMonsters();
      const weatherMeta = ec?.weather || null;

      clearEl(sceneStripHostEl);
      sceneStripHostEl.append(
        renderTacticalArenaStage({
          combatState: ec && !state.expeditionContext ? { ...state, expeditionContext: ec } : state,
          character: state.explorer,
          companion: isCompanionActive() ? state.companionRobot : null,
          targetMonster: target,
          livingMonsters: living,
          totalMonsters: state.totalInitialCount || state.monsters.length,
          weatherMeta,
          busy: state.busy,
          onSelectTarget: (monIndex) => {
            if (state.busy || state.outcome) return;
            state.targetIndex = monIndex;
            persistCombatState();
            renderAll();
          },
        })
      );
      state.sceneBannerSignature = "arena-stage";
    }

    function renderSetupState() {
      const playMode = isPlayMode();
      document.body.classList.toggle("is-combat-active", Boolean(state.active));
      syncCombatAtmosphere();

      if (playMode) {
        hero.hidden = true;
        setupBarEl.hidden = true;
        emptyStateEl.hidden = true;
        renderPlayEmptyState();
      } else {
        playEmptyStateEl.hidden = true;
        hero.hidden = Boolean(state.active);
        setupBarEl.classList.toggle("is-compact", state.active);
        setupBarEl.hidden = Boolean(state.active && !state.setupDrawerOpen);
        startBtnEl.textContent = state.active ? "Restart Encounter" : "Start Combat";
        startBtnEl.disabled = state.busy || !state.selectedCreatureSlug;
        wildCheckboxEl.checked = state.wild;
        if (state.error) {
          setupErrorEl.hidden = false;
          setupErrorEl.textContent = state.error;
        } else {
          setupErrorEl.hidden = true;
          setupErrorEl.textContent = "";
        }
        emptyStateEl.hidden = state.active;
      }

      arenaRegionEl.hidden = !state.active;
      renderSceneStrip();
    }

    function renderBanner() {
      clearEl(bannerHostEl);
      if (!state.active) {
        return;
      }

      const playMode = isPlayMode();

      if (state.switchedExplorerWarning) {
        bannerHostEl.append(
          el(
            "div",
            {
              className: "char-banner combat-banner-warn combat-status-banner",
              role: "alert",
            },
            state.switchedExplorerWarning
          )
        );
      }

      if (state.outcome === "victory" || state.outcome === "retreated") {
        const isVictory = state.outcome === "victory";
        const isStandDown = isVictory && Boolean(state.stoodDownByClearance);
        const defeatedCount = state.monsters.filter((m) => !m.alive || m.current_hp <= 0).length;
        const stageNum =
          state.robotClearance?.explorer_stage_id || state.robotClearance?.robot_stage || 1;
        const heading = isStandDown
          ? "Robot Stood Down!"
          : isVictory
            ? "Victory!"
            : "Foes Retreated!";
        const summary = isStandDown
          ? `Stage ${stageNum} I.D. verified — ${state.creature.name} obeyed stand-down order without bloodshed.`
          : isVictory
            ? `All ${state.totalInitialCount} ${state.creature.name} defeated in ${state.meleeRound} round(s).`
            : `Remaining ${state.creature.name} broke morale and fled (${defeatedCount} defeated).`;

        const returnDestHash = state.fromExpedition
          ? "#wasteland"
          : state.returnRoute || "#haven";
        const returnDestLabel = state.fromExpedition
          ? "Return to Wasteland →"
          : state.returnLabel || "Return to Haven Outpost →";

        const headerActionNodes = [];
        const aftermathDone = Boolean(state.aftermath || state.aftermathClaimed);
        if (playMode) {
          if (!aftermathDone && state.explorer?.id) {
            headerActionNodes.push(
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-primary",
                  disabled: state.busy || state.claimingAftermath,
                  onClick: handleClaimAftermath,
                },
                state.busy || state.claimingAftermath
                  ? "Claiming Spoils…"
                  : "Claim XP & Roll Salvage"
              )
            );
          } else {
            headerActionNodes.push(
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-primary",
                  disabled: state.busy || state.claimingAftermath,
                  onClick: () =>
                    handleEndCombat({
                      saveWounds: false,
                      returnToExpedition: Boolean(state.fromExpedition),
                      victoryReturn: Boolean(state.fromExpedition),
                      targetRoute: returnDestHash,
                    }),
                },
                returnDestLabel
              )
            );
          }
        } else {
          headerActionNodes.push(
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary",
                disabled: state.busy || state.claimingAftermath || aftermathDone,
                onClick: handleClaimAftermath,
              },
              aftermathDone
                ? "Rewards Claimed"
                : state.claimingAftermath
                  ? "Claiming Spoils…"
                  : "Claim XP, Save HP & Roll Salvage"
            )
          );
          if (aftermathDone) {
            headerActionNodes.push(
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary",
                  disabled: state.busy || state.claimingAftermath,
                  onClick: () =>
                    handleEndCombat({
                      saveWounds: false,
                      returnToExpedition: Boolean(state.fromExpedition),
                      victoryReturn: Boolean(state.fromExpedition),
                    }),
                },
                state.fromExpedition ? "Return to Wasteland →" : "Close Encounter"
              )
            );
          }
        }

        const bannerChildren = [
          el(
            "div",
            { className: "combat-aftermath-header" },
            el(
              "div",
              {},
              el(
                "p",
                { className: "eyebrow" },
                isStandDown ? "Security Override" : isVictory ? "Encounter Cleared" : "Morale Broken"
              ),
              el("h2", { className: "combat-aftermath-title" }, heading),
              el("p", { className: "muted" }, summary)
            ),
            el("div", { className: "combat-aftermath-actions" }, ...headerActionNodes)
          ),
        ];

        if (state.aftermath) {
          const af = state.aftermath;
          const salvage = af.salvage;
          const domarsFound = Number(af.domars_found || 0);
          const rewardPills = el(
            "div",
            { className: "char-mod-grid combat-aftermath-pills" },
            makeStatPill(el, "1E XP Awarded", `+${af.xp_awarded} XP`),
            domarsFound > 0 ? makeStatPill(el, "Domars Stash", `+${domarsFound} Domars`) : null,
            makeStatPill(el, "Defeated Foes", af.defeated_count),
            makeStatPill(
              el,
              "Explorer HP",
              af.saved
                ? `${state.explorer.current_hp}/${state.explorer.max_hp} (Saved)`
                : `${state.explorer.current_hp}/${state.explorer.max_hp} (Unsaved)`
            ),
            state.companionRobot
              ? makeStatPill(
                  el,
                  "Companion",
                  isCompanionDestroyed(state.companionRobot)
                    ? `${state.companionRobot.name} (DESTROYED)`
                    : `${state.companionRobot.name} (${getCompanionCurrentHp(state.companionRobot)}/${getCompanionMaxHp(state.companionRobot)} HP)`
                )
              : null,
            af.companion_bond_update
              ? makeStatPill(
                  el,
                  "Bond XP",
                  af.companion_bond_update.rank_up
                    ? `+${af.companion_bond_update.xp_awarded ?? 0} · Rank Up!`
                    : `+${af.companion_bond_update.xp_awarded ?? 0} XP`
                )
              : null
          );
          bannerChildren.push(rewardPills);

          const xpStatus = af.experience_status || null;
          const pendingBonusCount = Number(xpStatus?.pending_count || 0);
          if (xpStatus && pendingBonusCount > 0 && state.explorer?.id) {
            bannerChildren.push(
              el(
                "div",
                { className: "xp-milestone-alert", role: "status" },
                el(
                  "div",
                  { className: "xp-milestone-copy" },
                  el(
                    "strong",
                    {},
                    `Experience Milestone Reached! (${pendingBonusCount} Bonus Roll${pendingBonusCount === 1 ? "" : "s"} Pending)`
                  ),
                  el(
                    "span",
                    { className: "muted" },
                    `${state.explorer.name} reached ${Number(xpStatus.xp || 0).toLocaleString("en-US")} XP.`
                  )
                ),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary",
                    disabled: state.busy || state.aftermathBonusBusy,
                    onClick: handleRollAftermathBonus,
                  },
                  "Roll 1978 Experience Bonus (1d10)"
                )
              )
            );
          }

          if (state.aftermathRolledBonuses.length > 0) {
            for (const b of state.aftermathRolledBonuses) {
              bannerChildren.push(
                el(
                  "div",
                  { className: "xp-bonus-result", role: "status" },
                  el("span", { className: "badge badge-gold" }, `1d10 = ${b.roll}`),
                  el(
                    "span",
                    { className: "badge" },
                    `${Number(b.milestone || 0).toLocaleString("en-US")} XP Milestone`
                  ),
                  el("strong", {}, b.summary || b.effect || "Experience bonus applied.")
                )
              );
            }
          }

          if (salvage) {
            const matched = salvage.matched_item;
            const relicIdx = findAftermathRelicIndex(af);
            const hasRelicDrop = Boolean(matched || af.relic_name || relicIdx !== null);
            const condLabel = salvage.condition ? salvage.condition.condition : "Unknown";
            const condPct = salvage.condition?.chance_of_functioning;
            const condText =
              condPct !== undefined && condPct !== null
                ? `Condition: ${condLabel} (${condPct}% works)`
                : `Condition: ${condLabel}`;

            let salvageTitle = salvage.description;
            let salvageNote = condText;
            let salvageIconTarget = salvage.description || "Salvage";
            let salvageIconKind = "curiosity";

            if (domarsFound > 0) {
              salvageTitle = `Coin Pouch Converted (+${domarsFound} Domars)`;
              salvageNote = `${salvage.description} · Added directly to your explorer's purse.`;
              salvageIconKind = "supply";
            } else if (hasRelicDrop) {
              salvageTitle = state.aftermathRelicExamined
                ? `Identified Relic: ${state.aftermathExaminedName || "Ancient Artifact"}`
                : `Unidentified Ancient Relic (Chart ${matched?.chart || "A"})`;
              salvageNote = state.aftermathRelicExamined
                ? "Examined in field and added to your loadout."
                : `${condText} · Cloaked until examined via Charts A/B/C`;
              salvageIconTarget = state.aftermathRelicExamined
                ? state.aftermathExaminedName || "Artifact"
                : "Unidentified Ancient Relic";
              salvageIconKind = "relic";
            }

            let salvageActionNode = null;
            if (hasRelicDrop && !state.aftermathRelicExamined && domarsFound === 0) {
              salvageActionNode = el(
                "button",
                {
                  type: "button",
                  className: "btn btn-primary btn-sm",
                  onClick: (e) => openAftermathRelicExaminer(af, e.currentTarget),
                },
                "❖ Examine Dropped Relic Now"
              );
            } else if (state.aftermathRelicExamined) {
              salvageActionNode = renderStatusPill("✓ Identified in Field", "ok");
            } else if (!playMode && !domarsFound) {
              salvageActionNode = el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary btn-chip",
                  onClick: (e) => openAftermathRelicExaminer(af, e.currentTarget),
                },
                "Inspect Relic"
              );
            }

            bannerChildren.push(
              el(
                "div",
                { className: "combat-salvage-card" },
                el(
                  "div",
                  { className: "item-with-icon", style: "flex: 1 1 240px; min-width: 0;" },
                  buildSharedItemIcon(salvageIconTarget, salvageIconKind, ""),
                  el(
                    "div",
                    { className: "combat-salvage-copy" },
                    el("span", { className: "badge badge-gold" }, `Salvage · d100 = ${salvage.roll}`),
                    el("strong", {}, salvageTitle),
                    el("span", { className: "muted" }, salvageNote)
                  )
                ),
                salvageActionNode
              )
            );
          }
        }

        bannerHostEl.append(
          el("section", { className: "panel combat-aftermath-banner" }, ...bannerChildren)
        );
        return;
      }

      if (state.outcome === "defeat" || state.explorerDefeated) {
        const defeatActions = playMode
          ? [
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-primary",
                  disabled: state.busy,
                  onClick: () =>
                    handleEndCombat({
                      saveWounds: true,
                      defeatEndedExpedition: Boolean(state.fromExpedition),
                      targetRoute: "#haven/bays",
                    }),
                },
                "Evacuate to Haven Med-Bay →"
              ),
            ]
          : [
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-primary",
                  disabled: state.busy,
                  onClick: () => handleEndCombat({ saveWounds: true }),
                },
                state.explorer.id ? "End Combat & Save Wounds" : "End Combat"
              ),
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary",
                  disabled: state.busy,
                  onClick: () => handleEndCombat({ saveWounds: false, discardChanges: true }),
                },
                "Discard Encounter (Referee)"
              ),
            ];
        bannerHostEl.append(
          el(
            "section",
            { className: "panel combat-aftermath-banner combat-defeat-banner" },
            el(
              "div",
              { className: "combat-aftermath-header" },
              el(
                "div",
                {},
                el("p", { className: "eyebrow" }, "Explorer Fallen"),
                el("h2", { className: "combat-aftermath-title" }, `${state.explorer.name} has fallen!`),
                el(
                  "p",
                  { className: "muted" },
                  playMode
                    ? "Attacks are locked while fallen. Stabilize with a Medi-Kit in your pack, or evacuate back to Doc Vex's Med-Bay in Haven Outpost."
                    : "Attacks are locked while fallen. Save wounds to the sheet, use a Medi-Kit to stabilize, or discard the encounter."
                )
              ),
              el("div", { className: "combat-aftermath-actions" }, ...defeatActions)
            )
          )
        );
        return;
      }

      if (state.explorerParalyzed) {
        const turnsText =
          state.paralysisTurnsRemaining > 0
            ? `${state.paralysisTurnsRemaining} turn(s) left`
            : "active";
        bannerHostEl.append(
          el(
            "div",
            { className: "char-banner char-banner-error combat-status-banner" },
            el("strong", {}, `${state.explorer.name} is paralyzed (${turnsText})! `),
            el(
              "span",
              {},
              "Attacks are locked while immobilized. Use Struggle Against Paralysis below to roll a CN recovery check each round while foes press their attack."
            ),
            !playMode
              ? el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-chip",
                    style: "margin-left: 8px;",
                    onClick: () => {
                      state.explorerParalyzed = false;
                      state.paralysisTurnsRemaining = 0;
                      state.exchangeSeq += 1;
                      pushLog(`R${state.meleeRound}`, "Referee cleared paralysis status.", "info");
                      renderAll();
                    },
                  },
                  "Clear Paralysis (Referee)"
                )
              : null
          )
        );
      } else if (isExplorerIncapacitated()) {
        bannerHostEl.append(
          el(
            "div",
            { className: "char-banner combat-banner-warn combat-status-banner" },
            el(
              "strong",
              {},
              `${state.explorer.name} is incapacitated (${state.incapacitatedTurns}t left)! `
            ),
            el(
              "span",
              {},
              "Offensive actions are locked. Endure each turn below while foes act."
            )
          )
        );
      }

      if (state.error && !state.setupDrawerOpen) {
        bannerHostEl.append(
          el("div", { className: "char-banner char-banner-error combat-status-banner" }, state.error)
        );
      }

      if (state.initiative) {
        const firstLabel =
          state.initiative.first_actor === "player"
            ? "Explorer First"
            : "Foes First";
        const setupToggleBtn = !playMode
          ? el(
              "button",
              {
                type: "button",
                className: "btn btn-chip combat-setup-toggle-btn",
                onClick: () => {
                  state.setupDrawerOpen = !state.setupDrawerOpen;
                  renderSetupState();
                  renderBanner();
                  if (state.setupDrawerOpen) {
                    refreshWorkshopCreations().then(renderCreatureSelect);
                  }
                },
              },
              state.setupDrawerOpen ? "Hide Setup ▴" : "Setup / Switch ▾"
            )
          : null;
        bannerHostEl.append(
          el(
            "div",
            { className: "combat-init-strip" },
            el("span", { className: "badge badge-gold" }, `Round ${state.meleeRound}`),
            el(
              "span",
              {
                className: `badge${state.openingAmbushPending ? " badge-danger" : ""}`,
              },
              state.openingAmbushPending ? "Ambush Ready" : firstLabel
            ),
            el("span", { className: "muted combat-init-note" }, state.initiative.note),
            setupToggleBtn
          )
        );
      }
    }

    function renderLastExchange() {
      clearEl(lastExchangeEl);
      if (!state.active || state.log.length === 0) {
        lastExchangeEl.hidden = true;
        return;
      }

      const latestEntries = state.log.filter((entry) => entry.exchangeId === state.exchangeSeq);
      const displaySource = latestEntries.length > 0 ? latestEntries : [state.log[state.log.length - 1]];
      const maxVisible = state.companionRobot && displaySource.length >= 3 ? 3 : 2;
      const visibleItems = displaySource.slice(-maxVisible).reverse();
      const hiddenCount = Math.max(0, displaySource.length - visibleItems.length);
      const roundBadge = visibleItems[0]?.roundLabel || `R${state.meleeRound}`;

      const itemNodes = visibleItems.map((entry) => {
        const primaryText = entry.flavor || entry.text;
        const secondaryText = entry.flavor
          ? entry.mechanics
          : entry.mechanics && entry.mechanics !== entry.text
            ? entry.mechanics
            : "";
        return el(
          "div",
          { className: `combat-exchange-item combat-log-${entry.tone}` },
          el("span", { className: "combat-exchange-flavor" }, primaryText),
          secondaryText
            ? el("span", { className: "combat-exchange-mechanics" }, secondaryText)
            : null
        );
      });

      const logJumpBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-chip combat-log-jump-btn",
          onClick: () => {
            logPanelEl.scrollIntoView({ behavior: "smooth", block: "start" });
          },
        },
        hiddenCount > 0
          ? `+${hiddenCount} more · Full Log ↓ (${state.log.length})`
          : `Full Log ↓ (${state.log.length})`
      );

      lastExchangeEl.hidden = false;
      lastExchangeEl.append(
        el(
          "div",
          { className: "combat-exchange-head" },
          el("span", { className: "combat-exchange-eyebrow" }, "Last Exchange"),
          el("span", { className: "badge badge-gold" }, roundBadge),
          logJumpBtn
        ),
        el(
          "div",
          {
            className: `combat-exchange-list${
              itemNodes.length >= 3 ? " is-trio" : itemNodes.length === 2 ? " is-pair" : ""
            }`,
          },
          ...itemNodes
        )
      );
    }

    function renderExplorerPanel() {
      clearEl(explorerPanelEl);
      if (!state.active) {
        return;
      }

      const ex = state.explorer;
      const attrs = ex.attributes || {};
      const selectedWeapon = ensureSelectedWeapon();
      const hasEquippedWeapons = (ex.equipped_weapons || []).length > 0;
      const weapons = getWeaponsList();
      const baseDx = attrs.dexterity ?? 10;
      const basePs = attrs.physical_strength ?? 10;
      const effectivePs =
        (basePs + (state.stimDoseActive ? 3 : 0)) * (state.mentalPhysicalDoubleActive ? 2 : 1);
      const fatiguePenalty = computeWeaponFatiguePenalty(
        selectedWeapon,
        state.fatigueRound,
        effectivePs,
        Boolean(state.mentalPhysicalDoubleActive)
      );
      const fatiguedExhausted =
        fatiguePenalty > 0 && fatiguePenalty >= Number(selectedWeapon.weapon_class || 1);

      const portraitNode = ex.portrait_url
        ? el("img", {
            className: "combat-explorer-portrait",
            src: ex.portrait_url,
            alt: ex.name,
          })
        : el(
            "div",
            { className: "combat-monogram", "aria-hidden": "true" },
            getInitials(ex.name)
          );

      const armorBadgeText = ex.equipped_armor
        ? `AC ${ex.armor_class} · ${ex.equipped_armor.name}`
        : `AC ${ex.armor_class}`;

      const header = el(
        "div",
        { className: "combat-panel-header" },
        portraitNode,
        el(
          "div",
          { className: "combat-panel-title-wrap" },
          el(
            "div",
            { className: "combat-panel-title-line" },
            el("h2", { className: "combat-panel-title" }, ex.name || "Manual Explorer"),
            el("span", { className: "muted combat-panel-sub" }, ex.character_type || "Explorer")
          ),
          el(
            "div",
            { className: "combat-badges-row" },
            el("span", { className: "badge badge-gold" }, armorBadgeText),
            ex.equipped_shield ? el("span", { className: "badge" }, "Shield (-1 AC)") : null,
            ex.id
              ? el("span", { className: "badge" }, `XP ${ex.xp || 0}`)
              : el("span", { className: "badge" }, "Manual")
          )
        )
      );

      /* Active Combat Status Badges + Passive Mutation Badges */
      const statusBadges = [];
      if (state.explorerParalyzed) {
        const pBadge =
          state.paralysisTurnsRemaining > 0
            ? `Paralyzed (${state.paralysisTurnsRemaining}t)`
            : "Paralyzed";
        statusBadges.push(el("span", { className: "badge badge-danger" }, pBadge));
      }
      if (isExplorerIncapacitated()) {
        statusBadges.push(
          el("span", { className: "badge badge-warn" }, `Incapacitated (${state.incapacitatedTurns}t)`)
        );
      }
      if (state.bleeding) {
        statusBadges.push(el("span", { className: "badge badge-danger" }, "Bleeding (-1/r)"));
      }
      if (state.willForceActive) {
        statusBadges.push(
          el(
            "span",
            { className: "badge badge-gold", title: "Next weapon hit deals 2x damage." },
            "Will Force (2x)"
          )
        );
      }
      if (state.mentalPhysicalDoubleActive) {
        statusBadges.push(
          el(
            "span",
            {
              className: "badge badge-gold",
              title: "Mental Control over Physical State: doubled PS & DX for combat.",
            },
            "2x PS/DX"
          )
        );
      }
      if (state.evasionTurns > 0) {
        const evLabel = state.evasionSource || "Invisibility";
        const evPen = Number(state.evasionPenalty || 2);
        statusBadges.push(
          el(
            "span",
            {
              className: "badge badge-barrier",
              title: `${evLabel}: enemies suffer -${evPen} to hit for ${state.evasionTurns} more turn(s).`,
            },
            `${evLabel} (-${evPen} foe · ${state.evasionTurns}t)`
          )
        );
      }
      if (state.lightWaveActive) {
        statusBadges.push(
          el(
            "span",
            { className: "badge badge-barrier", title: "Light Wave Manipulation negates laser attacks." },
            "Light Wave"
          )
        );
      }
      if (state.painReducerActive) {
        statusBadges.push(
          el(
            "span",
            {
              className: "badge badge-ok",
              title: "Pain Reducer: -2 physical damage and cancels pain vulnerability.",
            },
            "Pain Reducer"
          )
        );
      }
      if (state.mindBoosterActive) {
        const bonus = Number(state.mindBoosterBonus || 2);
        statusBadges.push(
          el("span", { className: "badge badge-barrier" }, `Mind Booster (+${bonus} MS)`)
        );
      }
      if (state.antiRadActive) {
        statusBadges.push(
          el(
            "span",
            { className: "badge badge-ok", title: "Anti-Radiation Serum blocks radiation attacks." },
            "Anti-Rad"
          )
        );
      }
      if (state.energyCloakActive) {
        statusBadges.push(
          el(
            "span",
            {
              className: "badge badge-barrier",
              title: "Energy Cloak halves incoming energy, laser, and radiation damage.",
            },
            "Energy Cloak"
          )
        );
      }
      if (state.acBuffTurns > 0 && state.acBuffBonus > 0) {
        statusBadges.push(
          el(
            "span",
            {
              className: "badge badge-barrier",
              title: `Temporary AC improvement of ${state.acBuffBonus} for ${state.acBuffTurns} turn(s).`,
            },
            `AC +${state.acBuffBonus} (${state.acBuffTurns}t)`
          )
        );
      }
      if (state.stimDoseActive) {
        statusBadges.push(
          el("span", { className: "badge badge-gold" }, "Stim Dose (+3 PS, +1 DX)")
        );
      }
      if (fatiguePenalty > 0) {
        statusBadges.push(
          el(
            "span",
            {
              className: `badge ${fatiguedExhausted ? "badge-danger" : "badge-warn"}`,
              title: "1978 1E Weapon Fatigue reduces Weapon Class in extended melee combat.",
            },
            fatiguedExhausted
              ? `Fatigue: Exhausted (WC 0 on ${selectedWeapon.name})`
              : `Fatigue: -${fatiguePenalty} WC (${selectedWeapon.name})`
          )
        );
      }

      const passiveBadges = Array.isArray(state.combatModifiers?.passive_badges)
        ? state.combatModifiers.passive_badges
        : null;
      if (passiveBadges && passiveBadges.length > 0) {
        for (const pb of passiveBadges) {
          if (!pb || !pb.label) continue;
          statusBadges.push(
            el(
              "span",
              {
                className: badgeClassFromTone(pb.tone),
                title: pb.detail || pb.label,
              },
              pb.label
            )
          );
        }
      } else if (!state.combatModifiers && explorerHasTotalCarapace()) {
        statusBadges.push(
          el("span", { className: "badge badge-ok" }, "Total Carapace (1/2 Dmg)")
        );
      }

      const nonCombatMuts = Array.isArray(state.combatModifiers?.non_combat_mutations)
        ? state.combatModifiers.non_combat_mutations
        : [];
      if (nonCombatMuts.length > 0) {
        statusBadges.push(
          el(
            "span",
            {
              className: "badge badge-muted",
              title: `Non-combat: ${nonCombatMuts.join(", ")}`,
            },
            `Non-combat (${nonCombatMuts.length})`
          )
        );
      }

      const statusRow =
        statusBadges.length > 0
          ? el("div", { className: "combat-status-pills" }, ...statusBadges)
          : null;

      const effectiveDxVal =
        (baseDx + (state.stimDoseActive ? 1 : 0)) * (state.mentalPhysicalDoubleActive ? 2 : 1);
      const effectivePsVal =
        effectivePs * (state.mentalPhysicalDoubleActive ? 2 : 1);
      const baseMs = attrs.mental_strength ?? 10;
      const effectiveMsVal = Math.min(
        18,
        Number(state.combatModifiers?.effective_ms ?? baseMs) + Number(state.mindBoosterBonus || 0)
      );

      const dxDisplay =
        effectiveDxVal !== baseDx
          ? `${effectiveDxVal}${state.mentalPhysicalDoubleActive ? " (2x)" : " (+1)"}`
          : baseDx;
      const psDisplay =
        effectivePsVal !== basePs
          ? `${effectivePsVal}${state.mentalPhysicalDoubleActive ? " (2x)" : " (+3)"}`
          : basePs;
      const msDisplay =
        effectiveMsVal !== baseMs
          ? `${effectiveMsVal} (${effectiveMsVal > baseMs ? "+" : ""}${effectiveMsVal - baseMs})`
          : baseMs;

      const statPills = el(
        "div",
        { className: "char-mod-grid combat-stat-pills" },
        makeStatPill(el, "DX", dxDisplay),
        makeStatPill(el, "PS", psDisplay),
        makeStatPill(el, "MS", msDisplay),
        makeStatPill(el, "CN", attrs.constitution ?? 10)
      );

      const weaponButtons = el("div", {
        className: "combat-weapon-list",
        role: "radiogroup",
        "aria-label": "Equipped weapons",
      });

      for (const w of weapons) {
        const isSelected = w.id === selectedWeapon.id;
        const hasAmmoTrack = w.shots_remaining !== null && w.shots_remaining !== undefined;
        const outOfAmmo = hasAmmoTrack && w.shots_remaining <= 0;
        const wFatigue = computeWeaponFatiguePenalty(
          w,
          state.fatigueRound,
          effectivePs,
          Boolean(state.mentalPhysicalDoubleActive)
        );
        const ammoText = hasAmmoTrack
          ? `Shots: ${w.shots_remaining}${w.max_shots ? `/${w.max_shots}` : ""}`
          : w.is_ranged
            ? "Ranged"
            : "Melee";

        const metaText =
          wFatigue > 0
            ? `WC ${w.weapon_class} (${Math.max(0, w.weapon_class - wFatigue)} eff.) · ${w.damage_dice}`
            : `WC ${w.weapon_class} · ${w.damage_dice}`;

        const btn = el(
          "button",
          {
            type: "button",
            role: "radio",
            "aria-checked": String(isSelected),
            className: `combat-weapon-btn${isSelected ? " is-selected" : ""}${outOfAmmo ? " is-empty" : ""}`,
            onClick: () => {
              state.selectedWeaponId = w.id;
              persistCombatState();
              renderExplorerPanel();
              renderActionBar();
            },
          },
          el(
            "span",
            { className: "item-with-icon" },
            buildSharedItemIcon(
              { id: w.id, name: w.name, image_url: resolveWeaponIconUrl(w) },
              "weapon",
              "is-sm"
            ),
            el(
              "span",
              { className: "combat-weapon-main" },
              el("strong", {}, w.name),
              el("span", { className: "muted" }, metaText)
            )
          ),
          el(
            "span",
            { className: `badge${outOfAmmo ? " badge-danger" : isSelected ? " badge-gold" : ""}` },
            outOfAmmo ? "Empty" : ammoText
          )
        );
        weaponButtons.append(btn);
      }

      const hasUsablePack =
        Array.isArray(state.usableInventory) && state.usableInventory.length > 0;
      const weaponHeaderNode = !hasUsablePack
        ? (() => {
            const weaponCondInput = el("input", {
              id: "combat-weapon-cond-toggle",
              type: "checkbox",
              disabled: state.busy,
            });
            weaponCondInput.checked = Boolean(state.checkArtifactCondition);
            weaponCondInput.addEventListener("change", () => {
              state.checkArtifactCondition = weaponCondInput.checked;
              persistCombatState();
              renderExplorerPanel();
            });
            return el(
              "div",
              { className: "combat-subhead-row" },
              el("h3", { className: "combat-subhead" }, "Active Weapon"),
              el(
                "div",
                { className: "combat-subhead-meta" },
                el(
                  "label",
                  {
                    className: `combat-pack-cond-toggle${state.checkArtifactCondition ? " is-on" : ""}`,
                    for: "combat-weapon-cond-toggle",
                    title: "Roll 1d100 vs artifact condition % on equipped artifact weapon attacks",
                  },
                  weaponCondInput,
                  el("span", {}, "Check Condition")
                )
              )
            );
          })()
        : el("h3", { className: "combat-subhead" }, "Active Weapon");

      const weaponsSectionChildren = [weaponHeaderNode, weaponButtons];

      if (!hasEquippedWeapons) {
        weaponsSectionChildren.push(
          el(
            "p",
            { className: "combat-outfitter-hint muted" },
            "No weapons equipped yet — using Improvised Club (WC 1 · 1-6). ",
            el(
              "a",
              { href: isPlayMode() ? "#haven/market" : "#explorer/sheet" },
              isPlayMode() ? "Visit Haven Quartermaster →" : "Equip Gear on Explorer Sheet →"
            )
          )
        );
      }

      /* Combat Pack (Usable Inventory) */
      let packSection = null;
      if (Array.isArray(state.usableInventory) && state.usableInventory.length > 0) {
        const playMode = isPlayMode();
      const combatEnded = Boolean(state.outcome);
        const explorerFallen = isExplorerFallen();
        const explorerParalyzed = Boolean(state.explorerParalyzed);
        const explorerIncapacitated = isExplorerIncapacitated();
        const target = ensureTargetSelected();
        const packList = el("div", { className: "combat-pack-list" });

        for (const item of state.usableInventory) {
          const actionType = getPackActionType(item);
          const legacyType = String(item.usable_type || "").toLowerCase();
          const isStim =
            legacyType === "stim_dose" ||
            String(item.display_name || item.inventory_name || "")
              .toLowerCase()
              .includes("stim dose");
          let btnLabel = getPackActionLabel(actionType);
          let btnClass = "btn btn-chip combat-pack-btn";
          let btnDisabled =
            state.busy || combatEnded || explorerFallen || explorerParalyzed || explorerIncapacitated;

          if (actionType === "throw_aoe" || actionType === "throw") {
            if (explorerParalyzed) {
              btnLabel = "Paralyzed";
            } else if (explorerIncapacitated) {
              btnLabel = "Incapacitated";
            }
            btnClass += " combat-pack-throw";
            btnDisabled =
              state.busy ||
              combatEnded ||
              explorerFallen ||
              explorerParalyzed ||
              explorerIncapacitated ||
              !target;
          } else if (actionType === "heal") {
            btnClass += " combat-pack-heal";
            const atFullHp = Number(ex.current_hp) >= Number(ex.max_hp);
            btnDisabled =
              state.busy ||
              (combatEnded && state.outcome !== "defeat") ||
              explorerIncapacitated ||
              atFullHp;
          } else if (actionType === "cure") {
            btnClass += " combat-pack-cure";
            btnDisabled = state.busy || combatEnded || explorerFallen || explorerIncapacitated;
          } else if (actionType === "buff") {
            if (isStim && state.stimDoseActive) {
              btnLabel = "Active";
            }
            btnClass += " combat-pack-stim";
            btnDisabled =
              state.busy ||
              combatEnded ||
              explorerFallen ||
              explorerParalyzed ||
              explorerIncapacitated ||
              (isStim && state.stimDoseActive);
          } else if (actionType === "defensive") {
            btnClass += " combat-pack-defensive";
            btnDisabled =
              state.busy ||
              combatEnded ||
              explorerFallen ||
              explorerParalyzed ||
              explorerIncapacitated;
          } else if (actionType === "reload") {
            btnClass += " combat-pack-reload";
            const itemNameLow = String(item.display_name || item.inventory_name || "").toLowerCase();
            const wantsPowered =
              item.target_is_powered !== undefined && item.target_is_powered !== null
                ? Boolean(item.target_is_powered)
                : itemNameLow.includes("energy cell");
            const hasDepletedMatch = (Array.isArray(ex.equipped_weapons) ? ex.equipped_weapons : []).some(
              (w) =>
                w &&
                Boolean(w.is_powered) === wantsPowered &&
                Number(w.max_shots || 0) > 0 &&
                w.shots_remaining !== null &&
                w.shots_remaining !== undefined &&
                Number(w.shots_remaining) < Number(w.max_shots)
            );
            if (!hasDepletedMatch) {
              btnLabel = "All Full";
            }
            btnDisabled =
              state.busy ||
              combatEnded ||
              explorerFallen ||
              explorerParalyzed ||
              explorerIncapacitated ||
              !hasDepletedMatch;
          } else if (actionType === "equip_weapon" || actionType === "equip_armor") {
            btnClass += " combat-pack-equip";
            btnDisabled =
              state.busy ||
              combatEnded ||
              explorerFallen ||
              explorerParalyzed ||
              explorerIncapacitated;
          }

          const itemTitle = item.display_name || item.inventory_name || "Pack Item";
          const itemSummary = item.summary || item.notes || "";
          const condChance =
            item.condition_chance !== null && item.condition_chance !== undefined
              ? Number(item.condition_chance)
              : null;
          const showCondBadge = condChance !== null && Number.isFinite(condChance) && condChance < 100;
          const condBadgeTitle = item.condition_label
            ? `Condition: ${item.condition_label} (${condChance}% chance of functioning)`
            : `${condChance}% chance of functioning`;

          packList.append(
            el(
              "div",
              { className: "combat-pack-row" },
                el(
                  "div",
                  { className: "item-with-icon combat-pack-info" },
                  buildSharedItemIcon(
                    {
                      id: item.catalog_id || undefined,
                      name: itemTitle,
                      image_url: item.image_url || item.weapon?.image_url || undefined,
                    },
                    resolvePackFallbackKind(item),
                    "is-sm"
                  ),
                  el(
                  "div",
                  { className: "combat-pack-copy" },
                  el(
                    "div",
                    { className: "combat-pack-title-line" },
                    el("strong", {}, itemTitle),
                    el("span", { className: "badge badge-gold" }, `x${item.quantity ?? 1}`),
                    item.reusable
                      ? el("span", { className: "badge badge-barrier" }, "Reusable")
                      : null,
                    showCondBadge
                      ? el(
                          "span",
                          { className: "badge badge-warn", title: condBadgeTitle },
                          `${condChance}%`
                        )
                      : null
                  ),
                  itemSummary
                    ? el("span", { className: "muted combat-pack-summary", title: itemSummary }, itemSummary)
                    : null
                )
              ),
              el(
                "button",
                {
                  type: "button",
                  className: btnClass,
                  disabled: btnDisabled,
                  onClick: () => handleUseInventoryItem(item),
                },
                btnLabel
              )
            )
          );
        }

        const condToggleInput = el("input", {
          id: "combat-pack-cond-toggle",
          type: "checkbox",
          disabled: state.busy,
        });
        condToggleInput.checked = Boolean(state.checkArtifactCondition);
        condToggleInput.addEventListener("change", () => {
          state.checkArtifactCondition = condToggleInput.checked;
          persistCombatState();
          renderExplorerPanel();
        });

        const condToggleEl = el(
          "label",
          {
            className: `combat-pack-cond-toggle${state.checkArtifactCondition ? " is-on" : ""}`,
            for: "combat-pack-cond-toggle",
            title: "Roll 1d100 vs artifact condition % on artifact weapon attacks or pack item use",
          },
          condToggleInput,
          el("span", {}, "Check Condition")
        );

        packSection = el(
          "div",
          { className: "combat-section-block combat-pack-section" },
          el(
            "div",
            { className: "combat-subhead-row" },
            el("h3", { className: "combat-subhead" }, "Combat Pack"),
            el(
              "div",
              { className: "combat-subhead-meta" },
              condToggleEl,
              el("span", { className: "badge" }, `${state.usableInventory.length} usable`)
            )
          ),
          packList
        );
      }

      const explorerChildren = [
        header,
        buildHpBar(el, ex.current_hp, ex.max_hp),
      ];
      if (state.forceFieldHp > 0) {
        explorerChildren.push(buildForceFieldBar(el, state.forceFieldHp, state.forceFieldMaxHp));
      }
      if (state.absorptionHp > 0) {
        explorerChildren.push(buildAbsorptionBar(el, state.absorptionHp, state.absorptionMaxHp));
      }
      if (state.leechedHp > 0) {
        explorerChildren.push(buildLeechedBar(el, state.leechedHp, state.leechedMaxHp));
      }
      if (statusRow) {
        explorerChildren.push(statusRow);
      }
      explorerPanelEl.classList.toggle("has-companion", Boolean(state.companionRobot));
      if (state.companionRobot) {
        explorerChildren.push(buildCompanionCombatStrip(el, state.companionRobot));
      }
      explorerChildren.push(
        statPills,
        el("div", { className: "combat-section-block" }, ...weaponsSectionChildren)
      );
      if (packSection) {
        explorerChildren.push(packSection);
      }

      explorerPanelEl.append(...explorerChildren);
      if (state.flashExplorer) {
        state.flashExplorer = false;
        triggerElementHitFlash(explorerPanelEl);
      }
    }

    function renderMonstersPanel() {
      clearEl(monstersPanelEl);
      if (!state.active || !state.creature || !state.profile) {
        return;
      }

      const c = state.creature;
      const p = state.profile;
      const targeted = ensureTargetSelected();
      const livingCount = getLivingMonsters().length;

      const portraitSrc = c.image_url || `/assets/images/${c.slug}.png`;
      const header = el(
        "div",
        { className: "combat-panel-header" },
        el("img", {
          className: "combat-monster-portrait",
          src: portraitSrc,
          alt: c.name,
          onError: (ev) => {
            ev.currentTarget.hidden = true;
          },
        }),
        el(
          "div",
          { className: "combat-panel-title-wrap" },
          el(
            "div",
            { className: "combat-panel-title-line" },
            el("h2", { className: "combat-panel-title" }, c.name),
            el("span", { className: "muted combat-panel-sub" }, c.base_species || "Mutant Creature")
          ),
          el(
            "div",
            { className: "combat-badges-row" },
            el("span", { className: "badge badge-gold" }, `AC ${p.armor_class}`),
            el("span", { className: "badge" }, `HD ${p.hit_dice}`),
            el("span", { className: "badge" }, `MS ${p.mental_strength}`),
            el("span", { className: "badge" }, `${livingCount}/${state.totalInitialCount} Living`)
          )
        )
      );

      let clearanceStrip = null;
      const rc = state.robotClearance;
      if (rc && rc.applicable) {
        const rawStatus = String(rc.status || "hostile").toLowerCase();
        const statusTone =
          rawStatus === "authorized"
            ? "authorized"
            : rawStatus === "cautious"
              ? "cautious"
              : "hostile";
        const stageLabel = formatStageRoman(rc.explorer_stage_id || rc.robot_stage || 1);
        const statusText =
          statusTone === "authorized"
            ? `Authorized · Stage ${stageLabel}`
            : statusTone === "cautious"
              ? "Cautious · PSH"
              : "Hostile · Unauthorized";
        const canStandDownNow =
          Boolean(rc.can_stand_down) &&
          !state.outcome &&
          !isExplorerFallen() &&
          livingCount > 0;
        const standDownBtn = canStandDownNow
          ? el(
              "button",
              {
                type: "button",
                className: "btn btn-chip combat-clearance-btn",
                disabled: state.busy,
                title: rc.summary || "Transmit Stage I.D. security override to power down this unit peacefully.",
                onClick: handleRobotStandDown,
              },
              "Issue Stand-Down Order (Stage I.D.)"
            )
          : null;

        clearanceStrip = el(
          "div",
          {
            className: `combat-clearance-strip clearance-${statusTone}`,
            title: rc.summary || statusText,
          },
          el(
            "div",
            { className: "combat-clearance-copy" },
            el("strong", { className: "combat-clearance-label" }, statusText),
            rc.summary
              ? el("span", { className: "combat-clearance-summary" }, rc.summary)
              : null
          ),
          standDownBtn
        );
      }

      /* Structured Attack Routine, Traits & Tactics */
      const routineSummaryText = formatAttackRoutineSummary(p);
      const traits = collectMonsterTraits(p);

      const profileBoxChildren = [
        el(
          "div",
          { className: "combat-routine-line" },
          el("span", { className: "combat-routine-label" }, "Attacks"),
          el("strong", { className: "combat-routine-value" }, routineSummaryText)
        ),
      ];

      if (traits.length > 0) {
        profileBoxChildren.push(
          el(
            "div",
            { className: "combat-profile-pills" },
            ...traits.map((t) => {
              const cls =
                t.kind === "immune"
                  ? "badge badge-barrier"
                  : t.kind === "hazard"
                    ? "badge badge-warn"
                    : "badge badge-gold";
              return el("span", { className: cls }, t.label);
            })
          )
        );
      }

      if (p.special_tactics) {
        profileBoxChildren.push(
          el(
            "p",
            { className: "combat-tactics-note", title: p.special_tactics },
            el("strong", {}, "Tactics: "),
            el("span", { className: "muted" }, p.special_tactics)
          )
        );
      }

      const monsterProfileBox = el("div", { className: "combat-monster-profile" }, ...profileBoxChildren);

      const targetsGrid = el("div", {
        className: "combat-target-grid",
        role: "group",
        "aria-label": "Monster targets",
      });

      for (const m of state.monsters) {
        const isAlive = m.alive && m.current_hp > 0;
        const isTargeted = isAlive && targeted && m.index === targeted.index;
        const cardClass = [
          "combat-target-card",
          isTargeted ? "is-targeted" : "",
          !isAlive ? "is-defeated" : "",
        ]
          .filter(Boolean)
          .join(" ");

        const conditionPills = [];
        if (isAlive && Number(m.stunned_turns || 0) > 0) {
          conditionPills.push(
            el("span", { className: "badge badge-warn" }, `Stunned (${m.stunned_turns}t)`)
          );
        }
        if (isAlive && Number(m.tear_gas_turns || 0) > 0) {
          conditionPills.push(
            el("span", { className: "badge badge-barrier" }, `Tear Gas -2 (${m.tear_gas_turns}t)`)
          );
        }

        const hasEnergyScreen = Number(m.energy_screen_max_hp || 0) > 0;
        const energyScreenBar = hasEnergyScreen
          ? buildEnemyEnergyScreenBar(el, m.energy_screen_hp, m.energy_screen_max_hp)
          : null;

        const card = el(
          "button",
          {
            type: "button",
            className: cardClass,
            disabled: !isAlive,
            "aria-pressed": String(Boolean(isTargeted)),
            onClick: () => {
              if (!isAlive) return;
              state.targetIndex = m.index;
              persistCombatState();
              renderMonstersPanel();
              renderExplorerPanel();
              renderActionBar();
            },
          },
          el(
            "div",
            { className: "combat-target-top" },
            el("strong", {}, `#${m.index} ${m.label}`),
            el(
              "span",
              {
                className: `badge${
                  isTargeted
                    ? " badge-gold"
                    : m.stood_down
                      ? " badge-ok"
                      : !isAlive
                        ? " badge-danger"
                        : ""
                }`,
              },
              m.stood_down ? "Stood Down" : !isAlive ? "Defeated" : isTargeted ? "Target" : `AC ${m.ac}`
            )
          ),
          energyScreenBar,
          buildHpBar(el, m.current_hp, m.max_hp),
          conditionPills.length > 0
            ? el("div", { className: "combat-target-conditions" }, ...conditionPills)
            : null
        );
        targetsGrid.append(card);
        if (state.flashMonsterIndices.has(m.index)) {
          triggerElementHitFlash(card);
        }
      }
      state.flashMonsterIndices.clear();

      const panelChildren = [header];
      if (clearanceStrip) {
        panelChildren.push(clearanceStrip);
      }
      panelChildren.push(
        monsterProfileBox,
        el("h3", { className: "combat-subhead" }, "Select Target"),
        targetsGrid
      );

      const abilities = c.special_abilities || [];
      if (abilities.length > 0) {
        const abilitiesList = el("ul", { className: "abilities combat-abilities-list" });
        for (const ab of abilities) {
          abilitiesList.append(
            el(
              "li",
              {},
              el("strong", {}, ab.name),
              document.createTextNode(ab.description || "")
            )
          );
        }
        const detailsEl = el(
          "details",
          {
            className: "combat-abilities-details",
            open: state.abilitiesOpen,
          },
          el("summary", {}, `Special Abilities (${abilities.length})`),
          abilitiesList
        );
        detailsEl.addEventListener("toggle", () => {
          state.abilitiesOpen = detailsEl.open;
        });
        panelChildren.push(detailsEl);
      }

      monstersPanelEl.append(...panelChildren);
    }

    function renderActionBar() {
      clearEl(actionBarEl);
      if (!state.active) {
        return;
      }

      const playMode = isPlayMode();
      const combatEnded = Boolean(state.outcome);
      const explorerFallen = isExplorerFallen();
      const explorerParalyzed = Boolean(state.explorerParalyzed);
      const explorerIncapacitated = isExplorerIncapacitated();
      const target = ensureTargetSelected();
      const selectedWeapon = ensureSelectedWeapon();
      const hasAmmoTrack =
        selectedWeapon.shots_remaining !== null &&
        selectedWeapon.shots_remaining !== undefined;
      const outOfAmmo = hasAmmoTrack && selectedWeapon.shots_remaining <= 0;
      const basePs = state.explorer.attributes?.physical_strength ?? 10;
      const effectivePs =
        (basePs + (state.stimDoseActive ? 3 : 0)) * (state.mentalPhysicalDoubleActive ? 2 : 1);
      const fatiguePenalty = computeWeaponFatiguePenalty(
        selectedWeapon,
        state.fatigueRound,
        effectivePs,
        Boolean(state.mentalPhysicalDoubleActive)
      );
      const fatiguedExhausted =
        fatiguePenalty > 0 && fatiguePenalty >= Number(selectedWeapon.weapon_class || 1);

      const canAttack =
        !state.busy &&
        !combatEnded &&
        !explorerFallen &&
        !explorerParalyzed &&
        !explorerIncapacitated &&
        Boolean(target) &&
        !outOfAmmo &&
        !fatiguedExhausted;
      const canRest =
        !state.busy &&
        !combatEnded &&
        !explorerFallen &&
        !explorerParalyzed &&
        !explorerIncapacitated &&
        getLivingMonsters().length > 0;
      const cnScore = state.explorer.attributes?.constitution ?? 10;

      let primaryActionBtn = null;
      let incapacitatedClearBtn = null;
      let emergencyFallbackBtn = null;
      let restHoldBtn = null;

      if (explorerParalyzed && !combatEnded && !explorerFallen) {
        primaryActionBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            disabled: state.busy,
            onClick: handleParalysisTurn,
          },
          `Struggle Against Paralysis (1d20 <= CN ${cnScore} · ${state.paralysisTurnsRemaining || 1}t)`
        );
      } else if (explorerIncapacitated && !combatEnded && !explorerFallen) {
        primaryActionBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-warn-primary",
            disabled: state.busy,
            onClick: handleIncapacitatedTurn,
          },
          `Endure Incapacitated Turn (${state.incapacitatedTurns}t left)`
        );
        incapacitatedClearBtn = !playMode
          ? el(
              "button",
              {
                type: "button",
                className: "btn btn-chip",
                disabled: state.busy,
                title: "Referee override: clear incapacitated status immediately.",
                onClick: () => {
                  state.incapacitatedTurns = 0;
                  state.exchangeSeq += 1;
                  pushLog(`R${state.meleeRound}`, "Referee cleared incapacitated status.", "info");
                  renderAll();
                },
              },
              "Clear (Referee)"
            )
          : null;
      } else if (fatiguedExhausted && !combatEnded && !explorerFallen) {
        primaryActionBtn = el(
          "button",
          {
            type: "button",
            id: "combat-rest-primary-btn",
            className: "btn btn-warn-primary",
            disabled: !canRest,
            title:
              "1978 p.21 Fatigue Recovery: rest 1 melee turn to lessen weapon fatigue by 1 and take a +1 AC defensive guard.",
            onClick: handleRestTurn,
          },
          "Catch Breath (-1 Fatigue · +1 AC)"
        );
        if (target) {
          emergencyFallbackBtn = el(
            "button",
            {
              type: "button",
              id: "combat-unarmed-fallback-btn",
              className: "btn btn-secondary btn-chip",
              disabled: state.busy || combatEnded || explorerFallen,
              title: "Emergency bare-handed strike (WC 1, 1d4 damage, no weapon fatigue).",
              onClick: () => handleWeaponAttack(UNARMED_FALLBACK_WEAPON),
            },
            "Unarmed Strike (1d4)"
          );
        }
      } else if (outOfAmmo && !combatEnded && !explorerFallen) {
        primaryActionBtn = el(
          "button",
          {
            type: "button",
            id: "combat-rest-primary-btn",
            className: "btn btn-warn-primary",
            disabled: !canRest,
            title:
              "Selected weapon is out of ammo. Hold position with +1 AC defensive guard while any companion robot fights.",
            onClick: handleRestTurn,
          },
          "Rest / Hold (+1 AC)"
        );
        if (target) {
          emergencyFallbackBtn = el(
            "button",
            {
              type: "button",
              id: "combat-unarmed-fallback-btn",
              className: "btn btn-secondary btn-chip",
              disabled: state.busy || combatEnded || explorerFallen,
              title: "Emergency bare-handed strike (WC 1, 1d4 damage, no ammo needed).",
              onClick: () => handleWeaponAttack(UNARMED_FALLBACK_WEAPON),
            },
            "Unarmed Strike (1d4)"
          );
        }
      } else {
        primaryActionBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            disabled: !canAttack,
            onClick: () => handleWeaponAttack(),
          },
          explorerFallen
            ? "Explorer Fallen"
            : target
              ? `Attack #${target.index} with ${selectedWeapon.name}`
              : "Attack with Weapon"
        );
        if (!combatEnded && !explorerFallen) {
          restHoldBtn = el(
            "button",
            {
              type: "button",
              id: "combat-rest-turn-btn",
              className: "btn btn-secondary btn-chip",
              disabled: !canRest,
              title:
                fatiguePenalty > 0
                  ? "1978 p.21: Sit out this turn to lessen weapon fatigue by 1 and take a +1 AC defensive guard."
                  : "Sit out your attack in a +1 AC defensive guard while waiting on cooldowns or letting your companion robot fight.",
              onClick: handleRestTurn,
            },
            fatiguePenalty > 0 ? "Catch Breath (-1)" : "Rest / Hold"
          );
        }
      }

      const endLabel = state.fromExpedition
        ? state.aftermath
          ? "Return to Wasteland"
          : "Flee to Wasteland"
        : playMode
          ? state.aftermath
            ? "Return to Haven"
            : "Retreat"
          : state.explorer.id && !state.aftermath
            ? "Flee / Save"
            : "End Combat";

      let autoToggleEl = null;
      if (!playMode) {
        const autoToggleInput = el("input", {
          id: "combat-auto-counter-toggle",
          type: "checkbox",
          disabled: state.busy,
        });
        autoToggleInput.checked = Boolean(state.autoCounterAttack);
        autoToggleInput.addEventListener("change", () => {
          state.autoCounterAttack = autoToggleInput.checked;
          persistCombatState();
          renderActionBar();
        });

        autoToggleEl = el(
          "label",
          {
            className: `combat-auto-toggle${state.autoCounterAttack ? " is-on" : ""}`,
            for: "combat-auto-counter-toggle",
            title:
              "When enabled, living monsters automatically counter-attack right after each explorer attack, throw, paralysis check, or mutation power.",
          },
          autoToggleInput,
          el("span", {}, "Auto Counter")
        );
      }

      const showProminentMonsterBtn = !state.autoCounterAttack || state.openingAmbushPending;
      const showMonsterTurnBtn = !playMode || state.openingAmbushPending;
      const monsterTurnBtnLabel = state.openingAmbushPending
        ? "Resolve Ambush"
        : state.autoCounterAttack
          ? "Monster Turn"
          : "Resolve Monster Turn";

      const monsterTurnBtn = showMonsterTurnBtn
        ? el(
            "button",
            {
              type: "button",
              className: showProminentMonsterBtn
                ? "btn btn-danger-outline"
                : "btn btn-secondary btn-chip combat-manual-monster-btn",
              disabled:
                state.busy || combatEnded || explorerFallen || getLivingMonsters().length === 0,
              title: state.autoCounterAttack
                ? "Manual override: trigger an immediate monster turn."
                : "Resolve living monsters' attacks, hazards, and morale check.",
              onClick: handleMonsterTurn,
            },
            monsterTurnBtnLabel
          )
        : null;

      const fleeEndBtn =
        playMode && (combatEnded || explorerFallen)
          ? null
          : el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary combat-end-btn",
                disabled: state.busy,
                title: state.fromExpedition
                  ? state.aftermath
                    ? "Return to your Wasteland Expedition map."
                    : "Flee combat, save current wounds and companion status, and return to your Wasteland Expedition map."
                  : state.explorer.id && !state.aftermath
                    ? "Retreat and save current wounds to your Explorer sheet."
                    : "Close this combat session.",
                onClick: () =>
                  handleEndCombat({
                    saveWounds: !state.aftermath,
                    returnToExpedition: Boolean(state.fromExpedition),
                    victoryReturn: Boolean(state.fromExpedition && state.aftermath),
                    targetRoute: state.fromExpedition
                      ? "#wasteland"
                      : playMode
                        ? state.returnRoute || "#haven"
                        : null,
                  }),
              },
              endLabel
            );

      const discardRefereeBtn =
        !playMode && !state.aftermath
          ? el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary",
                disabled: state.busy,
                title:
                  "Referee scenario reset: closes combat without saving HP, ammo, armor, or inventory changes.",
                onClick: () =>
                  handleEndCombat({
                    saveWounds: false,
                    discardChanges: true,
                    endExpeditionOnDiscard: Boolean(state.fromExpedition),
                  }),
              },
              "Discard"
            )
          : null;

      const primaryRow = el(
        "div",
        { className: "combat-action-row" },
        primaryActionBtn,
        emergencyFallbackBtn,
        restHoldBtn,
        incapacitatedClearBtn,
        autoToggleEl,
        monsterTurnBtn,
        fleeEndBtn,
        discardRefereeBtn
      );

      const secondaryRowItems = [];

      const physicalPowers = getActivePhysicalPowers();
      if (physicalPowers.length > 0) {
        const chosenPhys = ensureSelectedPhysicalPower();
        const physUsed = chosenPhys ? isPowerUsed(chosenPhys.name) : false;
        const physIsBuff = chosenPhys && String(chosenPhys.kind || "") === "active_buff";
        const physSelect = el(
          "select",
          {
            id: "combat-physical-select",
            className: "combat-mental-select combat-power-select",
            disabled:
              state.busy || combatEnded || explorerFallen || explorerParalyzed || explorerIncapacitated,
          },
          ...physicalPowers.map((p) => {
            const used = isPowerUsed(p.name);
            return el(
              "option",
              {
                value: p.name,
                selected: chosenPhys && p.name === chosenPhys.name,
                disabled: used,
              },
              used ? `${p.name} (Used)` : p.name
            );
          })
        );
        physSelect.addEventListener("change", () => {
          state.selectedPhysicalPowerName = physSelect.value;
          renderActionBar();
        });

        const physBtnLabel = explorerParalyzed
          ? "Paralyzed"
          : explorerIncapacitated
            ? "Incapacitated"
            : physUsed
              ? "Used"
              : physIsBuff
                ? "Activate Buff"
                : "Use Power";

        secondaryRowItems.push(
          el(
            "div",
            { className: "combat-physical-group" },
            el("label", { className: "sr-only", for: "combat-physical-select" }, "Physical Power"),
            physSelect,
            el(
              "button",
              {
                type: "button",
                className: physIsBuff ? "btn btn-secondary combat-barrier-btn" : "btn btn-secondary",
                disabled:
                  state.busy ||
                  combatEnded ||
                  explorerFallen ||
                  explorerParalyzed ||
                  explorerIncapacitated ||
                  !chosenPhys ||
                  physUsed ||
                  (!physIsBuff && !target),
                title: chosenPhys?.summary || "Use active physical mutation power.",
                onClick: handlePhysicalPower,
              },
              physBtnLabel
            )
          )
        );
      }

      const mentalPowers = getActiveMentalPowers();
      if (mentalPowers.length > 0) {
        const chosenPower = ensureSelectedMutation();
        const chosenName = chosenPower ? chosenPower.name : "";
        const mentalUsed = chosenPower ? isPowerUsed(chosenName) : false;
        const blastRecharging = isMentalBlastOnCooldown(chosenName);
        const isSelfMental = isSelfTargetedMentalPower(chosenPower);
        const lowerChosen = String(chosenName || "").toLowerCase();
        const isBarrierStyled =
          lowerChosen.includes("force field") ||
          lowerChosen.includes("absorption") ||
          lowerChosen.includes("light wave") ||
          chosenPower?.kind === "active_defense" ||
          chosenPower?.kind === "active_buff";

        const mutSelect = el(
          "select",
          {
            id: "combat-mental-select",
            className: "combat-mental-select combat-power-select",
            disabled:
              state.busy || combatEnded || explorerFallen || explorerParalyzed || explorerIncapacitated,
          },
          ...mentalPowers.map((p) => {
            const used = isPowerUsed(p.name);
            let optionLabel = p.name;
            if (used) {
              optionLabel = `${p.name} (Used)`;
            } else if (
              isEscalatingMentalPower(p) &&
              state.lastStreakPower &&
              state.lastStreakPower.toLowerCase() === String(p.name).toLowerCase()
            ) {
              const streakDice = Math.min(10, Math.max(1, Number(state.cryoPyroStreak || 1)));
              optionLabel = `${p.name} (${streakDice}d6)`;
            }
            return el(
              "option",
              {
                value: p.name,
                selected: p.name === chosenName,
                disabled: used,
              },
              optionLabel
            );
          })
        );
        mutSelect.addEventListener("change", () => {
          state.selectedMutationName = mutSelect.value;
          renderActionBar();
        });

        const mentalBtnLabel = getMentalButtonLabel(chosenPower, {
          paralyzed: explorerParalyzed,
          incapacitated: explorerIncapacitated,
          used: mentalUsed,
          blastRecharging,
        });

        secondaryRowItems.push(
          el(
            "div",
            { className: "combat-mental-group" },
            el("label", { className: "sr-only", for: "combat-mental-select" }, "Mental Power"),
            mutSelect,
            el(
              "button",
              {
                type: "button",
                className: isBarrierStyled ? "btn btn-secondary combat-barrier-btn" : "btn btn-secondary",
                disabled:
                  state.busy ||
                  combatEnded ||
                  explorerFallen ||
                  explorerParalyzed ||
                  explorerIncapacitated ||
                  !chosenPower ||
                  mentalUsed ||
                  blastRecharging ||
                  (!isSelfMental && !target),
                title: chosenPower?.summary || "Use active mental mutation power.",
                onClick: handleMentalAttack,
              },
              mentalBtnLabel
            )
          )
        );
      }

      const isWoundedRoster =
        Boolean(state.explorer.id) &&
        Number(state.explorer.current_hp) < Number(state.explorer.max_hp);
      const canUseMediKit =
        isWoundedRoster && !explorerIncapacitated && (!combatEnded || state.outcome === "defeat");
      const canUseStimDose =
        !combatEnded &&
        !explorerFallen &&
        !explorerParalyzed &&
        !explorerIncapacitated &&
        !state.stimDoseActive;

      if (canUseMediKit || canUseStimDose || state.stimDoseActive) {
        const fieldItems = [];
        if (canUseMediKit) {
          const hasMediKit = hasMediKitInInventory(state.explorer);
          fieldItems.push(
            el(
              "button",
              {
                type: "button",
                className: "btn btn-chip combat-heal-btn",
                disabled: state.busy || !hasMediKit,
                title: hasMediKit
                  ? "Use a Medi-Kit from inventory to heal 3d6 HP."
                  : "Requires a Medi-Kit in explorer inventory",
                onClick: () => handleHeal("medi_kit"),
              },
              "Use Medi-Kit (3d6)"
            )
          );
        }
        if (canUseStimDose) {
          const stimCount = countStimDosesInInventory(state.explorer);
          fieldItems.push(
            el(
              "button",
              {
                type: "button",
                className: "btn btn-chip combat-heal-btn",
                disabled: state.busy || stimCount === 0,
                title:
                  stimCount > 0
                    ? "1978 1E Stim Dose: consumes 1 Stim Dose from pack for +3 PS and +1 DX (1 hour; must rest 4 hours afterward or lose 1 PS permanently)."
                    : "Requires a Stim Dose in explorer inventory",
                onClick: handleUseStimDose,
              },
              stimCount === 0 ? "Stim Dose (0)" : `Stim Dose (${stimCount}) · +3 PS/+1 DX`
            )
          );
        } else if (state.stimDoseActive && !combatEnded) {
          fieldItems.push(
            el("span", { className: "badge badge-gold" }, "Stim Dose Active (+3 PS, +1 DX)")
          );
        }
        if (fieldItems.length > 0) {
          secondaryRowItems.push(el("div", { className: "combat-heal-group" }, ...fieldItems));
        }
      }

      const tacticalStrip = !combatEnded
        ? renderTacticalControlsStrip({
            tactical: state.tactical,
            currentRound: state.meleeRound,
            busy: state.busy,
            locked: combatEnded || explorerFallen || explorerParalyzed || explorerIncapacitated,
            onManeuver: handleTacticalManeuver,
            onProp: handleTerrainProp,
          })
        : null;

      if (tacticalStrip) {
        actionBarEl.append(tacticalStrip);
      }
      actionBarEl.append(primaryRow);
      if (secondaryRowItems.length > 0) {
        actionBarEl.append(
          el("div", { className: "combat-action-row combat-action-row-secondary" }, ...secondaryRowItems)
        );
      }
    }

    function renderLog() {
      clearEl(logPanelEl);
      if (!state.active) {
        return;
      }

      const list = el("ol", { className: "combat-log-list", "aria-live": "polite" });
      const reversedEntries = [...state.log].reverse();

      for (const entry of reversedEntries) {
        const isLatest =
          state.exchangeSeq > 0 && Number(entry.exchangeId) === Number(state.exchangeSeq);
        const bodyChildren = [];
        if (entry.flavor) {
          bodyChildren.push(el("div", { className: "combat-log-flavor" }, entry.flavor));
          if (entry.mechanics) {
            bodyChildren.push(el("div", { className: "combat-log-mechanics" }, entry.mechanics));
          }
        } else {
          bodyChildren.push(el("div", { className: "combat-log-text" }, entry.text));
          if (entry.mechanics && entry.mechanics !== entry.text) {
            bodyChildren.push(el("div", { className: "combat-log-mechanics" }, entry.mechanics));
          }
        }

        list.append(
          el(
            "li",
            {
              className: `combat-log-entry combat-log-${entry.tone}${isLatest ? " is-latest" : ""}`,
            },
            el("span", { className: "combat-log-round" }, entry.roundLabel),
            el("div", { className: "combat-log-body" }, ...bodyChildren)
          )
        );
      }

      logPanelEl.append(
        el(
          "div",
          { className: "combat-log-header" },
          el("h3", { className: "combat-subhead" }, "Combat Log"),
          el("span", { className: "muted" }, `Newest first · ${state.log.length} entries`)
        ),
        el("div", { className: "combat-log-scroll" }, list)
      );
    }

    function renderAll() {
      renderSetupState();
      renderBanner();
      renderLastExchange();
      renderExplorerPanel();
      renderMonstersPanel();
      renderActionBar();
      renderLog();
      if (state.active) {
        persistCombatState();
        if (state.pendingFloatChips.length > 0) {
          const queued = state.pendingFloatChips.splice(0, state.pendingFloatChips.length);
          for (const chipSpec of queued) {
            spawnFloatingCombatChip(sceneStripHostEl, chipSpec);
          }
        }
      }
    }

    /* --- Automatic Companion Robot Turn Resolver (caller manages state.busy) --- */
    async function runCompanionAutoTurn({
      roundLabel,
      exchangeId = state.exchangeSeq,
    } = {}) {
      if (
        !state.companionRobot ||
        state.companionRobot.status === "destroyed" ||
        Number(state.companionRobot.current_hp || 0) <= 0 ||
        state.outcome ||
        !hasLivingMonsters()
      ) {
        return { acted: false };
      }

      const tag = roundLabel || `R${state.meleeRound}`;
      const payload = {
        companion_robot: state.companionRobot,
        living_monsters: serializeLivingMonsters(),
        target_index: state.targetIndex,
        explorer_name: state.explorer.name || "Explorer",
        explorer_hp: Number(state.explorer.current_hp ?? 0),
        explorer_max_hp: Number(state.explorer.max_hp ?? 1),
        medical_patch_used: Boolean(state.companionMedicalPatchUsed),
      };

      const res = await apiJson("/api/combat/companion-turn", {
        method: "POST",
        body: JSON.stringify(payload),
      });

      if (!res || !res.acted) {
        return res || { acted: false };
      }

      if (res.companion_robot) {
        state.companionRobot = deepClone(res.companion_robot);
      }
      if (res.medical_patch_used !== undefined) {
        state.companionMedicalPatchUsed = Boolean(res.medical_patch_used);
      }

      if (res.action_kind === "medical_patch" && Number(res.explorer_healed || 0) > 0) {
        ctx.audio?.playSfx("heal_chime");
        const nextExplorerHp =
          res.new_explorer_hp !== undefined && res.new_explorer_hp !== null
            ? Number(res.new_explorer_hp)
            : Math.min(
                Number(state.explorer.max_hp || 1),
                Number(state.explorer.current_hp || 0) + Number(res.explorer_healed || 0)
              );
        state.explorer.current_hp = nextExplorerHp;
        queueFloatChip("player", `+${Number(res.explorer_healed)} HP`, "ok");
        if (state.explorer.current_hp > 0) {
          state.explorerDefeated = false;
          if (state.outcome === "defeat") {
            state.outcome = null;
          }
        }
        persistCombatState();
        syncExplorerHudQuietly();
      } else if (res.action_kind === "attack") {
        ctx.audio?.playSfx("companion_chirp");
        const targetMon =
          state.monsters.find((m) => m.index === res.target_index) || ensureTargetSelected();
        if (targetMon) {
          const prevHp = Number(targetMon.current_hp || 0);
          const prevScreen = Number(targetMon.energy_screen_hp || 0);
          const nextScreenHp = res.target_new_energy_screen_hp ?? res.new_energy_screen_hp;
          if (nextScreenHp !== undefined && nextScreenHp !== null) {
            targetMon.energy_screen_hp = Math.max(0, Number(nextScreenHp));
            if (targetMon.energy_screen_hp < prevScreen) {
              ctx.audio?.playSfx("shield_block");
              state.flashMonsterIndices.add(targetMon.index);
              queueFloatChip("enemy", `🛡 Screen -${prevScreen - targetMon.energy_screen_hp}`, "barrier", 120);
            }
          }
          if (res.target_new_hp !== undefined && res.target_new_hp !== null) {
            targetMon.current_hp = Math.max(0, Number(res.target_new_hp));
            if (targetMon.current_hp < prevHp) {
              state.flashMonsterIndices.add(targetMon.index);
              queueFloatChip("enemy", `-${prevHp - targetMon.current_hp} HP`, "gold", 160);
            }
          }
          if (res.target_defeated || targetMon.current_hp <= 0) {
            targetMon.alive = false;
            targetMon.current_hp = 0;
            state.flashMonsterIndices.add(targetMon.index);
            queueFloatChip("enemy", "DEFEATED!", "gold", 260);
          } else if (Number(res.target_stunned_turns || 0) > 0) {
            targetMon.stunned_turns =
              Number(targetMon.stunned_turns || 0) + Number(res.target_stunned_turns);
          }
        }
        ensureTargetSelected();
      }

      const compTone =
        res.action_kind === "medical_patch"
          ? "heal"
          : res.hit
            ? "hit"
            : "miss";
      pushLogEntry({
        roundLabel: tag,
        tone: compTone,
        flavor: res.flavor_line || "",
        mechanics: res.mechanics_line || res.summary || "",
        text:
          res.log ||
          res.summary ||
          `${state.companionRobot?.name || "Companion Robot"} acted in support.`,
        exchangeId,
      });

      if (!hasLivingMonsters() && !state.outcome) {
        state.outcome = "victory";
        ctx.audio?.playSfx("victory");
        pushLogEntry({
          roundLabel: tag,
          tone: "victory",
          flavor: `All ${state.creature.name} lie defeated across the wasteland!`,
          mechanics: "Victory · Claim 1E XP, save HP, and roll salvage above",
          text: `All ${state.creature.name} defeated! Claim XP and roll salvage above.`,
          exchangeId,
        });
        await maybeAutoClaimVictoryAftermath();
      }

      return res;
    }

    /* --- Shared Monster Turn Resolver (caller manages state.busy) --- */
    async function executeMonsterTurn({
      roundLabel,
      isOpeningAmbush = false,
      exchangeId = state.exchangeSeq,
      extraAcGuardBonus = 0,
    } = {}) {
      const living = getLivingMonsters();
      if (living.length === 0 || state.outcome || isExplorerFallen()) {
        state.openingAmbushPending = false;
        return;
      }

      const tag = roundLabel || `R${state.meleeRound}`;
      const mods = state.combatModifiers;
      const baseMs = Number(mods?.effective_ms ?? state.explorer.attributes?.mental_strength ?? 10);
      const effectiveMs = Math.min(18, baseMs + Number(state.mindBoosterBonus || 0));

      const payload = {
        creature_slug: state.creature.slug,
        living_monsters: serializeLivingMonsters(),
        total_initial_count: state.totalInitialCount,
        character_name: state.explorer.name || "the explorer",
        character_ac: state.explorer.armor_class,
        character_cn: state.explorer.attributes?.constitution ?? 10,
        character_ms: effectiveMs,
        character_hp: state.explorer.current_hp,
        character_max_hp: state.explorer.max_hp,
        force_field_hp: state.forceFieldHp || 0,
        absorption_hp: state.absorptionHp || 0,
        leeched_hp: state.leechedHp || 0,
        character_bleeding: Boolean(state.bleeding),
        evasion_penalty: state.evasionTurns > 0 ? Number(state.evasionPenalty || 0) : 0,
        ac_buff_bonus:
          (state.acBuffTurns > 0 ? Number(state.acBuffBonus || 0) : 0) +
          Math.max(0, Number(extraAcGuardBonus || 0)),
        light_wave_active: Boolean(state.lightWaveActive),
        pain_reducer_active: Boolean(state.painReducerActive),
        anti_radiation_active: Boolean(state.antiRadActive),
        energy_cloak_active: Boolean(state.energyCloakActive),
        has_total_carapace: explorerHasTotalCarapace(),
        companion_robot: isCompanionActive() ? state.companionRobot : null,
        range_band: state.tactical.range_band,
        enemy_hit_penalty:
          state.tactical.enemy_blind_turns > 0 ? Number(state.tactical.enemy_blind_penalty || 0) : 0,
        tactical_ac_delta:
          (state.tactical.cover_turns > 0 ? Number(state.tactical.cover_ac_bonus || 0) : 0) +
          Number(state.tactical.evade_ac_bonus || 0) -
          Number(state.tactical.charge_ac_penalty || 0),
        save_hp: false,
      };
      if (mods) {
        payload.has_physical_reflection = Boolean(mods.has_physical_reflection);
        payload.has_mental_reflection = Boolean(mods.has_mental_reflection);
        payload.has_hemophilia = Boolean(mods.has_hemophilia);
        payload.has_no_poison_resistance = Boolean(mods.has_no_poison_resistance);
        payload.regen_per_turn = Number(mods.regen_per_turn || 0);
        payload.incoming_damage_mult = Number(mods.incoming_damage_mult ?? 1.0);
      }
      if (state.explorer.id) {
        payload.char_id = state.explorer.id;
      }

      const prevExplorerHp = Number(state.explorer.current_hp ?? 0);
      const prevForceFieldHp = Number(state.forceFieldHp ?? 0);
      const prevAbsorptionHp = Number(state.absorptionHp ?? 0);
      const prevCompScreenHp = Number(state.companionRobot?.energy_screen_hp ?? 0);

      const res = await apiJson("/api/combat/monster-turn", {
        method: "POST",
        body: JSON.stringify(payload),
      });

      state.openingAmbushPending = false;
      state.explorer.current_hp = res.new_character_hp;
      if (res.companion_robot) {
        state.companionRobot = deepClone(res.companion_robot);
      }
      if (res.companion_destroyed && state.companionRobot) {
        state.companionRobot.current_hp = 0;
        state.companionRobot.hit_points = 0;
        state.companionRobot.status = "destroyed";
      }
      if (res.remaining_force_field_hp !== undefined && res.remaining_force_field_hp !== null) {
        state.forceFieldHp = Math.max(0, Number(res.remaining_force_field_hp));
        if (state.forceFieldHp === 0) {
          state.forceFieldMaxHp = 0;
        }
      }
      if (res.remaining_absorption_hp !== undefined && res.remaining_absorption_hp !== null) {
        state.absorptionHp = Math.max(0, Number(res.remaining_absorption_hp));
        if (state.absorptionHp === 0) {
          state.absorptionMaxHp = 0;
        }
      }
      if (res.remaining_leeched_hp !== undefined && res.remaining_leeched_hp !== null) {
        state.leechedHp = Math.max(0, Number(res.remaining_leeched_hp));
        if (state.leechedHp === 0) {
          state.leechedMaxHp = 0;
        }
      }
      if (res.character_bleeding !== undefined) {
        state.bleeding = Boolean(res.character_bleeding);
      }

      const barrierBlocked =
        state.forceFieldHp < prevForceFieldHp ||
        state.absorptionHp < prevAbsorptionHp ||
        Number(state.companionRobot?.energy_screen_hp ?? 0) < prevCompScreenHp ||
        (Array.isArray(res.log_lines) &&
          res.log_lines.some((ln) => /force field|absorption|energy screen|light wave|energy cloak|powered armor/i.test(String(ln))));

      const lostExplorerHp = Math.max(0, prevExplorerHp - Number(state.explorer.current_hp ?? 0));
      if (Number(state.explorer.current_hp) < prevExplorerHp) {
        state.flashExplorer = true;
        ctx.audio?.playSfx("monster_hit");
        queueFloatChip("player", `-${lostExplorerHp} HP`, "danger", 180);
      } else if (barrierBlocked) {
        ctx.audio?.playSfx("shield_block");
        queueFloatChip("player", "🛡 Absorbed", "barrier", 180);
      } else {
        queueFloatChip("player", "EVADED", "ok", 180);
      }
      if (res.range_band) {
        state.tactical.range_band = String(res.range_band);
      }
      if (state.tactical.cover_turns > 0) {
        state.tactical.cover_turns = Math.max(0, state.tactical.cover_turns - 1);
        if (state.tactical.cover_turns === 0) {
          state.tactical.cover_ac_bonus = 0;
        }
      }
      if (state.tactical.enemy_blind_turns > 0) {
        state.tactical.enemy_blind_turns = Math.max(0, state.tactical.enemy_blind_turns - 1);
        if (state.tactical.enemy_blind_turns === 0) {
          state.tactical.enemy_blind_penalty = 0;
        }
      }
      state.tactical.charge_ac_penalty = 0;
      state.tactical.evade_ac_bonus = 0;
      refreshStanceLabel();
      syncExplorerHudQuietly();

      if (Array.isArray(res.monsters_status)) {
        for (const ms of res.monsters_status) {
          const m = state.monsters.find((item) => item.index === ms.index);
          if (!m) continue;
          const nextScreenHp =
            ms.energy_screen_hp ?? ms.new_energy_screen_hp ?? ms.target_new_energy_screen_hp;
          if (nextScreenHp !== undefined && nextScreenHp !== null) {
            m.energy_screen_hp = Math.max(0, Number(nextScreenHp));
          }
          const nextHp = ms.hp ?? ms.current_hp ?? ms.new_hp;
          if (nextHp !== undefined && nextHp !== null) {
            m.current_hp = Math.max(0, Number(nextHp));
            if (m.current_hp <= 0) {
              m.alive = false;
            }
          }
          if (ms.stunned_turns !== undefined && ms.stunned_turns !== null) {
            m.stunned_turns = Math.max(0, Number(ms.stunned_turns));
          }
          if (ms.tear_gas_turns !== undefined && ms.tear_gas_turns !== null) {
            m.tear_gas_turns = Math.max(0, Number(ms.tear_gas_turns));
          }
        }
      }

      if (state.evasionTurns > 0) {
        state.evasionTurns = Math.max(0, state.evasionTurns - 1);
        if (state.evasionTurns === 0) {
          state.evasionPenalty = 0;
          state.evasionSource = "";
        }
      }
      if (state.acBuffTurns > 0) {
        state.acBuffTurns = Math.max(0, state.acBuffTurns - 1);
        if (state.acBuffTurns === 0) {
          state.acBuffBonus = 0;
        }
      }

      let newlyParalyzedTurns = 0;
      if (res.character_paralyzed) {
        const rolledTurns = Math.max(1, Number(res.paralysis_turns || 3));
        if (!state.explorerParalyzed) {
          newlyParalyzedTurns = rolledTurns;
          state.explorerParalyzed = true;
          state.paralysisTurnsRemaining = rolledTurns;
        }
      }
      if (res.character_defeated || res.hazard_death) {
        state.explorerDefeated = true;
        state.outcome = "defeat";
        persistCombatState();
        syncExplorerHudQuietly();
      }

      if (isOpeningAmbush) {
        pushLogEntry({
          roundLabel: "Ambush",
          tone: "hazard",
          flavor: `Opening Ambush! The ${state.creature.name} seized initiative and lunge first!`,
          mechanics: state.initiative?.note || "Monsters won Round 1 initiative",
          text: `Opening Ambush: ${state.creature.name} won initiative and strike first!`,
          exchangeId,
        });
      }

      const seenLogTexts = new Set();
      if (Array.isArray(res.log_entries) && res.log_entries.length > 0) {
        for (const entry of res.log_entries) {
          const fallbackText = entry.text || entry.flavor || entry.mechanics || "";
          if (fallbackText) seenLogTexts.add(String(fallbackText).trim());
          if (entry.flavor) seenLogTexts.add(String(entry.flavor).trim());
          pushLogEntry({
            roundLabel: tag,
            tone: entry.tone || inferToneFromText(fallbackText),
            flavor: entry.flavor || "",
            mechanics: entry.mechanics || "",
            text: fallbackText,
            exchangeId,
          });
        }
      } else {
        for (const line of res.log_lines || []) {
          if (line) seenLogTexts.add(String(line).trim());
          pushLogEntry({
            roundLabel: tag,
            tone: inferToneFromText(line),
            text: line,
            exchangeId,
          });
        }
      }

      if (res.monster_range_note && !seenLogTexts.has(String(res.monster_range_note).trim())) {
        seenLogTexts.add(String(res.monster_range_note).trim());
        pushLogEntry({
          roundLabel: tag,
          tone: "info",
          flavor: res.monster_range_note,
          mechanics: `Range band is now ${String(state.tactical.range_band || "mid").toUpperCase()}`,
          text: res.monster_range_note,
          exchangeId,
        });
      }

      if (Array.isArray(res.condition_events) && res.condition_events.length > 0) {
        for (const ev of res.condition_events) {
          if (!ev) continue;
          if (typeof ev === "string") {
            const clean = ev.trim();
            if (!clean || seenLogTexts.has(clean)) continue;
            seenLogTexts.add(clean);
            pushLogEntry({
              roundLabel: tag,
              tone: inferToneFromText(clean),
              text: clean,
              exchangeId,
            });
          } else if (typeof ev === "object") {
            const evFlavor = String(ev.flavor || ev.flavor_line || "").trim();
            const evMech = String(ev.mechanics || ev.mechanics_line || "").trim();
            const evText = String(ev.text || ev.log || ev.summary || evFlavor || evMech || "").trim();
            if (!evText || seenLogTexts.has(evText) || (evFlavor && seenLogTexts.has(evFlavor))) {
              continue;
            }
            seenLogTexts.add(evText);
            pushLogEntry({
              roundLabel: tag,
              tone: ev.tone || inferToneFromText(evText),
              flavor: evFlavor,
              mechanics: evMech,
              text: evText,
              exchangeId,
            });
          }
        }
      }

      if (res.companion_destroyed) {
        const robotName = state.companionRobot?.name || "Companion Robot";
        const robotMaxHp = getCompanionMaxHp(state.companionRobot);
        pushLogEntry({
          roundLabel: tag,
          tone: "danger",
          flavor: `${robotName} DESTROYED! You can roll a new companion robot on your Character Sheet after combat.`,
          mechanics: `Companion Destroyed · 0 / ${robotMaxHp} HP · Slot unlocked on Character Sheet`,
          text: `${robotName} DESTROYED! You can roll a new companion robot on your Character Sheet after combat.`,
          exchangeId,
        });
      }

      if (newlyParalyzedTurns > 0 && !state.outcome) {
        ctx.audio?.playSfx("hazard_alarm");
        pushLogEntry({
          roundLabel: tag,
          tone: "hazard",
          flavor: `Paralytic venom locks ${state.explorer.name}'s limbs rigid for ${state.paralysisTurnsRemaining} round(s)!`,
          mechanics: `Paralyzed (${state.paralysisTurnsRemaining}t) · Cannot attack; roll 1d20 <= CN ${state.explorer.attributes?.constitution ?? 10} each round to recover`,
          text: `${state.explorer.name} is paralyzed for ${state.paralysisTurnsRemaining} round(s) and cannot attack.`,
          exchangeId,
        });
      }

      if (state.outcome === "defeat") {
        ctx.audio?.playSfx("hazard_alarm");
        pushLogEntry({
          roundLabel: tag,
          tone: "danger",
          flavor: `${state.explorer.name} collapses in the dust!`,
          mechanics: "HP <= 0 · Attacks locked until stabilized or evacuated to Haven",
          text: `${state.explorer.name} has fallen! Stabilize with a Medi-Kit or evacuate to Haven Med-Bay above.`,
          exchangeId,
        });
      } else if (getLivingMonsters().length === 0) {
        state.outcome = "victory";
        ctx.audio?.playSfx("victory");
        pushLogEntry({
          roundLabel: tag,
          tone: "victory",
          flavor: `All ${state.creature.name} lie defeated across the wasteland!`,
          mechanics: "Victory · Claim 1E XP, save HP, and roll salvage above",
          text: `All ${state.creature.name} defeated! Claim XP and roll salvage above.`,
          exchangeId,
        });
        await maybeAutoClaimVictoryAftermath();
      } else if (res.morale && res.morale.retreated) {
        state.outcome = "retreated";
        ctx.audio?.playSfx("victory");
        await maybeAutoClaimVictoryAftermath();
      } else {
        ensureTargetSelected();
      }
    }

    /* --- Action handlers --- */
    async function startNewCombat(
      creatureSlug,
      wildFlag,
      individuals = null,
      {
        fromExpedition = false,
        expeditionSector = null,
        expeditionContext = null,
        combatMode = null,
        returnRoute = null,
        returnLabel = null,
        encounterKey = "",
      } = {}
    ) {
      if (!creatureSlug || state.busy) return;
      const targetMode =
        combatMode ||
        (fromExpedition ? "play" : ctx.mode || (ctx.getAppMode ? ctx.getAppMode() : "play"));
      const activeSheet = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
      clearPersistedCombatState(targetMode, activeSheet?.id || null);
      state.busy = true;
      state.error = "";
      renderSetupState();

      try {
        const payload = {
          creature_slug: creatureSlug,
          wild: Boolean(wildFlag),
        };
        if (activeSheet && activeSheet.id) {
          payload.char_id = activeSheet.id;
        }
        if (Array.isArray(individuals) && individuals.length > 0) {
          payload.encounter_individuals = individuals;
        }
        const launchExpCtx =
          expeditionContext ||
          (fromExpedition
            ? buildExpeditionContextFromSheet(activeSheet, expeditionSector)
            : null);
        if (launchExpCtx?.terrain) {
          payload.terrain = launchExpCtx.terrain;
        }
        if (launchExpCtx?.weather?.id) {
          payload.weather_id = launchExpCtx.weather.id;
        }
        if (launchExpCtx?.scene_image) {
          payload.scene_image = launchExpCtx.scene_image;
        }
        if (launchExpCtx?.is_vault_delve) {
          payload.is_vault_delve = true;
          if (launchExpCtx.vault_room_role) {
            payload.vault_room_role = launchExpCtx.vault_room_role;
          }
        }

        const res = await apiJson("/api/combat/start", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        resetCombatState();
        state.active = true;
        state.combatId = res.combat_id || null;
        state.combatMode = targetMode;
        if (state.combatMode !== "referee" || fromExpedition) {
          state.autoCounterAttack = true;
        }
        state.initialCharId = activeSheet?.id || null;
        state.switchedExplorerWarning = "";
        state.fromExpedition = Boolean(fromExpedition);
        state.expeditionSector =
          expeditionSector || expeditionContext?.sector_name || activeSheet?.expedition_state?.sector_name || null;
        state.expeditionContext = launchExpCtx ? { ...launchExpCtx } : null;
        state.tactical = normalizeTacticalState(res.tactical_arena || null, state.expeditionContext);
        state.encounterKey =
          encounterKey ||
          buildCombatEncounterKey({
            charId: activeSheet?.id || "",
            expeditionId: state.expeditionContext?.expedition_id || "",
            encounterId: state.expeditionContext?.encounter_id || "",
            sectorName: state.expeditionContext?.sector_name || state.expeditionSector || "",
            q: state.expeditionContext?.q,
            r: state.expeditionContext?.r,
            creatureSlug,
            encounterType: state.expeditionContext?.encounter_type || "",
          });
        state.returnRoute = returnRoute || (state.fromExpedition ? "#wasteland" : null);
        state.returnLabel = returnLabel || (state.fromExpedition ? "Return to Wasteland" : null);
        state.expeditionReturnSynced = false;
        state.setupDrawerOpen = false;
        syncCombatAtmosphere();
        state.meleeRound = res.melee_round || 1;
        state.fatigueRound = 1;
        state.exchangeSeq = 1;
        state.creature = res.creature;
        state.profile = res.profile;
        state.encounter = res.encounter;
        state.totalInitialCount = res.total_initial_count;
        state.initiative = res.initiative;
        state.robotClearance =
          res.robot_clearance && res.robot_clearance.applicable ? res.robot_clearance : null;
        state.combatModifiers = res.combat_modifiers || res.character?.combat_modifiers || null;
        state.monsters = (res.monsters || []).map((m) => ({
          ...m,
          stunned_turns: Number(m.stunned_turns || 0),
          tear_gas_turns: Number(m.tear_gas_turns || 0),
          energy_screen_hp: Number(m.energy_screen_hp || 0),
          energy_screen_max_hp: Number(m.energy_screen_max_hp || 0),
        }));
        state.targetIndex = state.monsters.length > 0 ? state.monsters[0].index : null;
        state.explorer = cloneExplorerSheet(activeSheet);
        if (res.character) {
          state.explorer.current_hp = res.character.current_hp;
          state.explorer.max_hp = res.character.max_hp;
          state.explorer.armor_class = res.character.armor_class;
          if (Array.isArray(res.character.equipped_weapons)) {
            state.explorer.equipped_weapons = res.character.equipped_weapons.map((w) => ({ ...w }));
          }
          if ("equipped_armor" in res.character) {
            state.explorer.equipped_armor = res.character.equipped_armor
              ? { ...res.character.equipped_armor }
              : null;
          }
          if ("equipped_shield" in res.character) {
            state.explorer.equipped_shield = Boolean(res.character.equipped_shield);
          }
          if (Array.isArray(res.character.inventory)) {
            state.explorer.inventory = deepClone(res.character.inventory);
          }
        }
        state.usableInventory = Array.isArray(res.usable_inventory)
          ? res.usable_inventory
          : Array.isArray(res.character?.usable_inventory)
            ? res.character.usable_inventory
            : [];
        state.companionRobot = res.companion_robot ? deepClone(res.companion_robot) : null;
        state.companionMedicalPatchUsed = false;

        state.initialExplorerHp = state.explorer.current_hp;
        state.initialWeaponSnapshot = deepClone(state.explorer.equipped_weapons || []);
        state.initialInventorySnapshot = deepClone(state.explorer.inventory || []);
        state.initialArmorSnapshot = state.explorer.equipped_armor
          ? deepClone(state.explorer.equipped_armor)
          : null;
        state.initialArmorClass = state.explorer.armor_class;

        if (Number(state.explorer.current_hp) <= 0) {
          state.explorerDefeated = true;
          state.outcome = "defeat";
          persistCombatState();
          syncExplorerHudQuietly();
        }
        state.selectedWeaponId = null;
        ensureSelectedWeapon();
        ensureSelectedPhysicalPower();
        ensureSelectedMutation();
        state.abilitiesOpen = false;
        state.log = [];

        if (Array.isArray(res.log_entries) && res.log_entries.length > 0) {
          for (const entry of res.log_entries) {
            pushLogEntry({
              roundLabel: "Setup",
              tone: entry.tone || "info",
              flavor: entry.flavor || "",
              mechanics: entry.mechanics || "",
              text: entry.text || entry.flavor || entry.mechanics || "",
              exchangeId: state.exchangeSeq,
            });
          }
        } else {
          for (const line of res.log || []) {
            pushLogEntry({
              roundLabel: "Setup",
              tone: "info",
              text: line,
              exchangeId: state.exchangeSeq,
            });
          }
        }

        const monstersWonInit = res.initiative?.first_actor === "monster";
        state.openingAmbushPending = Boolean(
          monstersWonInit && !state.outcome && !isExplorerFallen() && getLivingMonsters().length > 0
        );

        if (
          state.openingAmbushPending &&
          state.autoCounterAttack &&
          !state.robotClearance?.can_stand_down
        ) {
          state.exchangeSeq += 1;
          await executeMonsterTurn({
            roundLabel: "Ambush",
            isOpeningAmbush: true,
            exchangeId: state.exchangeSeq,
          });
        }
      } catch (err) {
        state.error = err.message || "Failed to start combat.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleRobotStandDown() {
      if (
        state.busy ||
        state.outcome ||
        isExplorerFallen() ||
        !state.robotClearance?.can_stand_down
      ) {
        return;
      }

      state.busy = true;
      try {
        const rc = state.robotClearance;
        const stageNum = rc.explorer_stage_id || rc.robot_stage || 1;
        const stageRoman = formatStageRoman(stageNum);
        const robotStageRoman = formatStageRoman(rc.robot_stage || 1);

        for (const m of state.monsters) {
          if (m.alive && m.current_hp > 0) {
            m.stood_down = true;
            m.alive = false;
          }
        }

        state.stoodDownByClearance = true;
        state.openingAmbushPending = false;
        state.outcome = "victory";
        const exchangeId = ++state.exchangeSeq;
        ctx.audio?.playSfx("victory");

        pushLogEntry({
          roundLabel: `R${state.meleeRound}`,
          tone: "victory",
          flavor: `${state.explorer.name} transmits Stage ${stageRoman} I.D. clearance — ${state.creature.name} disengages weapons and enters standby mode!`,
          mechanics: `1978 Security Override · Stage ${stageRoman} I.D. >= Unit Stage ${robotStageRoman} · Encounter resolved without bloodshed`,
          text: `Security Override: ${state.creature.name} obeyed Stage ${stageRoman} I.D. stand-down order.`,
          exchangeId,
        });

        await maybeAutoClaimVictoryAftermath();
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleParalysisTurn() {
      if (state.busy || state.outcome || isExplorerFallen() || !state.explorerParalyzed) return;

      const roundTag = `R${state.meleeRound}`;
      state.busy = true;
      state.error = "";
      renderActionBar();

      try {
        const exchangeId = ++state.exchangeSeq;
        const payload = {
          character_name: state.explorer.name || "Explorer",
          character_cn: state.explorer.attributes?.constitution ?? 10,
          turns_remaining: Math.max(1, Number(state.paralysisTurnsRemaining || 1)),
          melee_round: state.meleeRound,
        };
        if (state.explorer.id) {
          payload.char_id = state.explorer.id;
        }

        const res = await apiJson("/api/combat/paralysis-check", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        resetCryoPyroStreak();

        pushLogEntry({
          roundLabel: roundTag,
          tone: res.recovered ? "heal" : "hazard",
          flavor: res.flavor_line || "",
          mechanics: res.mechanics_line || "",
          text: res.log_line || "",
          exchangeId,
        });

        state.meleeRound += 1;

        if (res.recovered) {
          ctx.audio?.playSfx("heal_chime");
          state.explorerParalyzed = false;
          state.paralysisTurnsRemaining = 0;
          await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });
        } else {
          ctx.audio?.playSfx("hazard_alarm");
          state.paralysisTurnsRemaining = Math.max(1, Number(res.turns_remaining || 1));
          await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });
          if (
            state.autoCounterAttack &&
            !state.outcome &&
            !isExplorerFallen() &&
            hasLivingMonsters()
          ) {
            await executeMonsterTurn({ roundLabel: roundTag, exchangeId });
          }
        }
      } catch (err) {
        state.error = err.message || "Paralysis recovery check failed.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleIncapacitatedTurn() {
      if (state.busy || state.outcome || isExplorerFallen() || !isExplorerIncapacitated()) return;

      const roundTag = `R${state.meleeRound}`;
      state.busy = true;
      state.error = "";
      renderActionBar();

      try {
        const exchangeId = ++state.exchangeSeq;
        const payload = {
          character_name: state.explorer.name || "Explorer",
          turns_remaining: Math.max(1, Number(state.incapacitatedTurns || 1)),
          melee_round: state.meleeRound,
        };
        if (state.explorer.id) {
          payload.char_id = state.explorer.id;
        }

        const res = await apiJson("/api/combat/incapacitated-turn", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        resetCryoPyroStreak();

        pushLogEntry({
          roundLabel: roundTag,
          tone: res.recovered ? "heal" : "hazard",
          flavor: res.flavor_line || "",
          mechanics: res.mechanics_line || res.summary || "",
          text: res.log_line || res.log || res.summary || "Endured incapacitated turn.",
          exchangeId,
        });

        state.meleeRound += 1;

        if (res.recovered || Number(res.turns_remaining || 0) <= 0) {
          state.incapacitatedTurns = 0;
        } else {
          state.incapacitatedTurns = Math.max(0, Number(res.turns_remaining));
        }

        await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });

        if (
          state.autoCounterAttack &&
          !state.outcome &&
          !isExplorerFallen() &&
          hasLivingMonsters()
        ) {
          await executeMonsterTurn({ roundLabel: roundTag, exchangeId });
        }
      } catch (err) {
        state.error = err.message || "Incapacitated turn failed.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleRestTurn() {
      if (
        state.busy ||
        state.outcome ||
        isExplorerFallen() ||
        state.explorerParalyzed ||
        isExplorerIncapacitated() ||
        getLivingMonsters().length === 0
      ) {
        return;
      }

      const selectedWeapon = ensureSelectedWeapon();
      const roundTag = `R${state.meleeRound}`;

      state.busy = true;
      state.error = "";
      renderActionBar();

      try {
        const exchangeId = ++state.exchangeSeq;
        const payload = {
          character_name: state.explorer.name || "Explorer",
          melee_round: state.meleeRound,
          fatigue_round: state.fatigueRound,
          ps_bonus: state.stimDoseActive ? 3 : 0,
          physical_strength: state.explorer.attributes?.physical_strength ?? 10,
          mental_physical_double: Boolean(state.mentalPhysicalDoubleActive),
          weapon: selectedWeapon,
        };
        if (state.explorer.id) {
          payload.char_id = state.explorer.id;
        }

        const res = await apiJson("/api/combat/rest-turn", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        state.fatigueRound = Math.max(1, Number(res.new_fatigue_round || 1));
        resetCryoPyroStreak();

        pushLogEntry({
          roundLabel: roundTag,
          tone: res.fatigue_before > 0 ? "heal" : "info",
          flavor: res.flavor_line || "",
          mechanics: res.mechanics_line || "",
          text: res.log_line || res.summary || "",
          exchangeId,
        });

        state.meleeRound += 1;

        await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });
        if (
          state.autoCounterAttack &&
          !state.outcome &&
          !isExplorerFallen() &&
          hasLivingMonsters()
        ) {
          await executeMonsterTurn({
            roundLabel: roundTag,
            exchangeId,
            extraAcGuardBonus: Number(res.ac_guard_bonus || 1),
          });
        }
      } catch (err) {
        state.error = err.message || "Rest turn failed.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleTacticalManeuver(maneuverId) {
      if (
        !state.active ||
        !maneuverId ||
        state.busy ||
        state.outcome ||
        isExplorerFallen() ||
        state.explorerParalyzed ||
        isExplorerIncapacitated()
      ) {
        return;
      }
      if (
        state.tactical.maneuver_used_round !== null &&
        Number(state.tactical.maneuver_used_round) === Number(state.meleeRound)
      ) {
        return;
      }

      const roundTag = `R${state.meleeRound}`;
      state.busy = true;
      state.error = "";
      renderActionBar();

      try {
        const exchangeId = ++state.exchangeSeq;
        const payload = {
          maneuver: maneuverId,
          range_band: state.tactical.range_band,
          has_living_companion: isCompanionActive(),
          terrain_label:
            state.expeditionContext?.terrain_label ||
            (state.tactical.is_vault_delve ? "Ancient Vault" : "Wasteland"),
          character_name: state.explorer?.name || "Explorer",
          character_dx:
            Number(state.explorer?.attributes?.dexterity ?? 10) +
            (state.stimDoseActive ? 1 : 0),
        };
        if (state.explorer?.id) {
          payload.char_id = state.explorer.id;
        }

        const res = await apiJson("/api/combat/maneuver", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        state.tactical.maneuver_used_round = state.meleeRound;
        if (res.new_range_band) {
          state.tactical.range_band = String(res.new_range_band);
        }
        if (maneuverId === "advance_charge") {
          state.tactical.charge_hit_bonus = Math.max(0, Number(res.hit_bonus || 0));
          state.tactical.charge_damage_bonus = Math.max(0, Number(res.damage_bonus || 0));
          state.tactical.charge_ac_penalty = Math.max(0, Number(res.ac_penalty || 0));
        } else if (maneuverId === "take_cover") {
          state.tactical.cover_ac_bonus = Math.max(0, Number(res.ac_bonus || 2));
          state.tactical.cover_turns = Math.max(0, Number(res.cover_turns || 2));
        } else if (maneuverId === "aim_steady") {
          state.tactical.aim_hit_bonus = Math.max(0, Number(res.hit_bonus || 2));
        } else if (maneuverId === "fall_back" && res.success) {
          state.tactical.evade_ac_bonus = Math.max(0, Number(res.ac_bonus || 1));
        }
        if (res.stance_label) {
          state.tactical.stance_label = String(res.stance_label);
        } else {
          refreshStanceLabel();
        }

        ctx.audio?.playSfx("panel_shift");
        pushLogEntry({
          roundLabel: roundTag,
          tone: res.success === false ? "warn" : "barrier",
          flavor: res.flavor || "",
          mechanics: res.summary || res.roll_detail || "",
          text: res.summary || `${state.explorer?.name || "Explorer"} shifts position.`,
          exchangeId,
        });
        if (Array.isArray(res.floating_chips)) {
          res.floating_chips.forEach((chip, idx) => {
            queueFloatChip(chip.target || "player", chip.text, chip.tone || "gold", idx * 140);
          });
        }
        persistCombatState();
      } catch (err) {
        state.error = err.message || "Tactical maneuver failed.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleTerrainProp(propId) {
      if (
        !state.active ||
        !propId ||
        state.busy ||
        state.outcome ||
        isExplorerFallen() ||
        state.explorerParalyzed ||
        isExplorerIncapacitated()
      ) {
        return;
      }
      const prop = (state.tactical.terrain_props || []).find((p) => p.id === propId);
      if (!prop || prop.used) {
        return;
      }

      const target = ensureTargetSelected();
      const roundTag = `R${state.meleeRound}`;
      state.busy = true;
      state.error = "";
      renderActionBar();

      try {
        const exchangeId = ++state.exchangeSeq;
        const res = await apiJson("/api/combat/terrain-prop", {
          method: "POST",
          body: JSON.stringify({
            prop_id: propId,
            terrain: state.tactical.terrain_key || state.expeditionContext?.terrain || null,
            is_vault_delve: Boolean(state.tactical.is_vault_delve),
            range_band: state.tactical.range_band,
            living_monsters: serializeLivingMonsters(),
            target_index: target ? target.index : 0,
            character_name: state.explorer?.name || "Explorer",
          }),
        });

        prop.used = true;
        if (res.new_range_band) {
          state.tactical.range_band = String(res.new_range_band);
        }
        if (Number(res.cover_turns || 0) > 0) {
          state.tactical.cover_turns = Math.max(
            state.tactical.cover_turns,
            Number(res.cover_turns)
          );
          state.tactical.cover_ac_bonus = Math.max(
            state.tactical.cover_ac_bonus,
            Number(res.ac_bonus || 2)
          );
        }
        if (Number(res.enemy_blind_turns || 0) > 0) {
          state.tactical.enemy_blind_turns = Math.max(
            state.tactical.enemy_blind_turns,
            Number(res.enemy_blind_turns)
          );
          state.tactical.enemy_blind_penalty = Math.max(
            state.tactical.enemy_blind_penalty,
            Number(res.enemy_hit_penalty || 2)
          );
        }
        refreshStanceLabel();

        if (Array.isArray(res.affected_monsters) && res.affected_monsters.length > 0) {
          applyAffectedMonsters(res.affected_monsters, target, res);
        } else if (Array.isArray(res.living_monsters)) {
          applyAffectedMonsters(res.living_monsters, target, res);
        }

        ctx.audio?.playSfx(Number(res.total_damage || 0) > 0 ? "hit" : "artifact_ping");
        pushLogEntry({
          roundLabel: roundTag,
          tone: Number(res.total_damage || 0) > 0 ? "hit" : "barrier",
          flavor: res.flavor || "",
          mechanics: res.summary || "",
          text: res.summary || `${state.explorer?.name || "Explorer"} triggers ${prop.name}.`,
          exchangeId,
        });
        if (Array.isArray(res.floating_chips)) {
          res.floating_chips.forEach((chip, idx) => {
            queueFloatChip(chip.target || "enemy", chip.text, chip.tone || "gold", idx * 140);
          });
        }

        if (getLivingMonsters().length === 0) {
          state.outcome = "victory";
          ctx.audio?.playSfx("victory");
          pushLogEntry({
            roundLabel: roundTag,
            tone: "victory",
            flavor: `All ${state.creature.name} lie defeated across the wasteland!`,
            mechanics: "Victory · Claim 1E XP, save HP, and roll salvage above",
            text: `All ${state.creature.name} defeated! Claim XP and roll salvage above.`,
            exchangeId,
          });
          await maybeAutoClaimVictoryAftermath();
        } else {
          ensureTargetSelected();
        }
        persistCombatState();
      } catch (err) {
        state.error = err.message || "Failed to activate battlefield prop.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleWeaponAttack(weaponOverride = null) {
      const target = ensureTargetSelected();
      if (
        !target ||
        state.busy ||
        state.outcome ||
        isExplorerFallen() ||
        state.explorerParalyzed ||
        isExplorerIncapacitated()
      ) {
        return;
      }

      const isEmergencyOverride =
        weaponOverride && typeof weaponOverride === "object" && weaponOverride.id;
      const weapon = isEmergencyOverride ? weaponOverride : ensureSelectedWeapon();
      const usingFallback =
        Boolean(isEmergencyOverride) || (state.explorer.equipped_weapons || []).length === 0;
      const roundTag = `R${state.meleeRound}`;

      state.busy = true;
      state.error = "";
      renderActionBar();

      try {
        const exchangeId = ++state.exchangeSeq;
        const weaponIsRanged = isRangedWeaponClient(weapon);
        const tacHitBonus =
          Number(state.tactical.aim_hit_bonus || 0) +
          (weaponIsRanged ? 0 : Number(state.tactical.charge_hit_bonus || 0));
        const tacDmgBonus = weaponIsRanged ? 0 : Number(state.tactical.charge_damage_bonus || 0);
        const payload = {
          target_ac: target.ac,
          target_hp: target.current_hp,
          target_energy_screen_hp: Number(target?.energy_screen_hp || 0),
          melee_round: state.meleeRound,
          fatigue_round: state.fatigueRound,
          ps_bonus: state.stimDoseActive ? 3 : 0,
          dx_bonus: state.stimDoseActive ? 1 : 0,
          target_immunities: state.profile?.immunities || [],
          target_name: target.label || state.creature?.name || "the target",
          save_ammo: Boolean(state.explorer.id && !usingFallback),
          check_malfunction: Boolean(state.checkArtifactCondition),
          will_force_active: Boolean(state.willForceActive),
          mental_physical_double: Boolean(state.mentalPhysicalDoubleActive),
          intuition_active: true,
          range_band: state.tactical.range_band,
          tactical_hit_bonus: tacHitBonus,
          tactical_damage_bonus: tacDmgBonus,
        };
        if (state.explorer.id) {
          payload.char_id = state.explorer.id;
        } else {
          payload.character = state.explorer;
        }
        if (usingFallback || !state.explorer.id) {
          payload.weapon = weapon;
        } else {
          payload.weapon_id = weapon.id;
        }

        const prevTargetHp = Number(target.current_hp || 0);
        const prevTargetScreen = Number(target.energy_screen_hp || 0);

        const res = await apiJson("/api/combat/player-attack", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        const nextScreenHp = res.target_new_energy_screen_hp ?? res.new_energy_screen_hp;
        if (nextScreenHp !== undefined && nextScreenHp !== null) {
          target.energy_screen_hp = Math.max(0, Number(nextScreenHp));
        }
        const nextTargetHp = res.new_target_hp ?? res.target_new_hp;
        if (nextTargetHp !== undefined && nextTargetHp !== null) {
          target.current_hp = Math.max(0, Number(nextTargetHp));
        }
        if (res.target_defeated || target.current_hp <= 0) {
          target.alive = false;
          target.current_hp = 0;
        } else if (Number(res.target_stunned_turns || 0) > 0) {
          target.stunned_turns = Math.max(
            Number(target.stunned_turns || 0),
            Number(res.target_stunned_turns)
          );
        }

        if (res.range_band) {
          state.tactical.range_band = String(res.range_band);
        }
        state.tactical.aim_hit_bonus = 0;
        if (!weaponIsRanged) {
          state.tactical.charge_hit_bonus = 0;
          state.tactical.charge_damage_bonus = 0;
        }
        refreshStanceLabel();

        const screenAbsorbed = target.energy_screen_hp < prevTargetScreen;
        const scrAmt = Math.max(0, Number(res.screen_absorbed ?? (prevTargetScreen - target.energy_screen_hp)));
        const hpLost = Math.max(0, prevTargetHp - target.current_hp);
        const targetDamaged = target.current_hp < prevTargetHp || screenAbsorbed;
        if (targetDamaged) {
          state.flashMonsterIndices.add(target.index);
        }
        if (res.malfunctioned || res.can_attack === false) {
          ctx.audio?.playSfx("hazard_alarm");
          queueFloatChip("enemy", "JAMMED", "warn");
        } else if (screenAbsorbed && hpLost <= 0) {
          ctx.audio?.playSfx("shield_block");
          queueFloatChip("enemy", `🛡 Screen -${scrAmt}`, "barrier");
        } else if (res.hit) {
          ctx.audio?.playSfx(weapon?.is_powered ? "laser" : "hit");
          if (scrAmt > 0) {
            queueFloatChip("enemy", `🛡 Screen -${scrAmt}`, "barrier", 0);
          }
          const isCrit = Number(res.raw_roll) >= 20 || Boolean(res.instant_kill);
          queueFloatChip(
            "enemy",
            isCrit ? `★ CRIT! -${hpLost || res.damage || 0} HP` : `-${hpLost || res.damage || 0} HP`,
            isCrit ? "gold" : "danger",
            scrAmt > 0 ? 120 : 0
          );
          if (res.target_defeated || target.current_hp <= 0) {
            queueFloatChip("enemy", "DEFEATED!", "gold", 240);
          }
        } else {
          ctx.audio?.playSfx("dice_clack");
          queueFloatChip("enemy", "MISS", "muted");
        }

        if (res.consumed_will_force) {
          state.willForceActive = false;
        }
        resetCryoPyroStreak();

        if (
          !usingFallback &&
          res.shots_remaining !== null &&
          res.shots_remaining !== undefined
        ) {
          const localW = state.explorer.equipped_weapons.find((w) => w.id === weapon.id);
          if (localW) {
            localW.shots_remaining = res.shots_remaining;
          }
        }

        const atkTone =
          res.malfunctioned || res.can_attack === false
            ? "hazard"
            : res.hit
              ? "hit"
              : "miss";
        const atkMechanics = [
          res.mechanics_line || "",
          res.range_note && !(res.mechanics_line || "").includes(res.range_note)
            ? res.range_note
            : "",
        ]
          .filter(Boolean)
          .join(" · ");
        pushLogEntry({
          roundLabel: roundTag,
          tone: atkTone,
          flavor: res.flavor_line || "",
          mechanics: atkMechanics,
          text: res.log_line || "",
          exchangeId,
        });

        if (!res.out_of_ammo) {
          state.meleeRound += 1;
          if (
            res.can_attack !== false &&
            !weapon.is_powered &&
            weapon.fatigue_key &&
            !state.mentalPhysicalDoubleActive
          ) {
            state.fatigueRound += 1;
          }
        }

        if (getLivingMonsters().length === 0) {
          state.outcome = "victory";
          ctx.audio?.playSfx("victory");
          pushLogEntry({
            roundLabel: roundTag,
            tone: "victory",
            flavor: `All ${state.creature.name} lie defeated across the wasteland!`,
            mechanics: "Victory · Claim 1E XP, save HP, and roll salvage above",
            text: `All ${state.creature.name} defeated! Claim XP and roll salvage above.`,
            exchangeId,
          });
          await maybeAutoClaimVictoryAftermath();
        } else {
          ensureTargetSelected();
          if (res.can_attack !== false && !res.out_of_ammo) {
            await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });
          }
          if (
            state.autoCounterAttack &&
            !state.outcome &&
            !isExplorerFallen() &&
            hasLivingMonsters() &&
            res.can_attack !== false &&
            !res.out_of_ammo
          ) {
            await executeMonsterTurn({ roundLabel: roundTag, exchangeId });
          }
        }
      } catch (err) {
        state.error = err.message || "Weapon attack failed.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handlePhysicalPower() {
      const target = ensureTargetSelected();
      const chosenPhys = ensureSelectedPhysicalPower();
      const powerName = chosenPhys ? chosenPhys.name : "";
      const isBuff = chosenPhys && String(chosenPhys.kind || "") === "active_buff";
      if (
        !powerName ||
        (!isBuff && !target) ||
        state.busy ||
        state.outcome ||
        isExplorerFallen() ||
        state.explorerParalyzed ||
        isExplorerIncapacitated() ||
        isPowerUsed(powerName)
      ) {
        return;
      }

      const roundTag = `R${state.meleeRound}`;
      state.busy = true;
      state.error = "";
      renderActionBar();

      try {
        const exchangeId = ++state.exchangeSeq;
        const payload = {
          mutation_name: powerName,
          target_ac: target ? target.ac : state.profile?.armor_class ?? 10,
          target_hp: target ? target.current_hp : 10,
          target_energy_screen_hp: Number(target?.energy_screen_hp || 0),
          target_cn: 10,
          target_name: target?.label || state.creature?.name || "the target",
          target_immunities: state.profile?.immunities || [],
          living_monsters: serializeLivingMonsters(),
          melee_round: state.meleeRound,
          used_powers: [...state.usedPowers],
        };
        if (state.explorer.id) {
          payload.char_id = state.explorer.id;
        } else {
          payload.character = state.explorer;
        }

        const res = await apiJson("/api/combat/player-physical", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        if (res.blocked_reason) {
          pushLogEntry({
            roundLabel: roundTag,
            tone: "hazard",
            flavor: res.flavor_line || "",
            mechanics: res.mechanics_line || res.summary || "",
            text: res.log_line || res.log || res.blocked_reason,
            exchangeId,
          });
          return;
        }

        const physImpact = applyAffectedMonsters(res.affected_monsters, target, res);

        if (Number(res.evasion_turns_gained || 0) > 0) {
          state.evasionTurns = Math.max(state.evasionTurns, Number(res.evasion_turns_gained));
          state.evasionPenalty = Math.max(state.evasionPenalty, Number(res.evasion_penalty || 2));
          state.evasionSource = res.canonical_name || powerName || "Invisibility";
        }
        if (Number(res.ac_buff_bonus || 0) > 0 && Number(res.ac_buff_turns || 0) > 0) {
          state.acBuffBonus = Math.max(state.acBuffBonus, Number(res.ac_buff_bonus));
          state.acBuffTurns = Math.max(state.acBuffTurns, Number(res.ac_buff_turns));
        }

        if (res.power_marked_used) {
          markPowerUsed(res.canonical_name || res.mutation_name || powerName);
          ensureSelectedPhysicalPower();
        }
        resetCryoPyroStreak();

        let physTone = res.hit ? "hit" : "miss";
        if (
          res.kind === "active_buff" ||
          Number(res.evasion_turns_gained || 0) > 0 ||
          Number(res.ac_buff_bonus || 0) > 0
        ) {
          physTone = "barrier";
          ctx.audio?.playSfx("shield_block");
        } else if (physImpact.screenHit) {
          ctx.audio?.playSfx("shield_block");
        } else if (res.hit || physImpact.damaged) {
          ctx.audio?.playSfx("signature");
        } else {
          ctx.audio?.playSfx("dice_clack");
        }

        pushLogEntry({
          roundLabel: roundTag,
          tone: physTone,
          flavor: res.flavor_line || "",
          mechanics: res.mechanics_line || res.summary || "",
          text: res.log_line || res.log || res.summary || `${state.explorer.name} used ${powerName}.`,
          exchangeId,
        });

        state.meleeRound += 1;

        if (getLivingMonsters().length === 0) {
          state.outcome = "victory";
          ctx.audio?.playSfx("victory");
          pushLogEntry({
            roundLabel: roundTag,
            tone: "victory",
            flavor: `All ${state.creature.name} lie defeated across the wasteland!`,
            mechanics: "Victory · Claim 1E XP, save HP, and roll salvage above",
            text: `All ${state.creature.name} defeated! Claim XP and roll salvage above.`,
            exchangeId,
          });
          await maybeAutoClaimVictoryAftermath();
        } else {
          ensureTargetSelected();
          await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });
          if (
            state.autoCounterAttack &&
            !state.outcome &&
            !isExplorerFallen() &&
            hasLivingMonsters()
          ) {
            await executeMonsterTurn({ roundLabel: roundTag, exchangeId });
          }
        }
      } catch (err) {
        state.error = err.message || "Physical mutation power failed.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleMentalAttack() {
      const target = ensureTargetSelected();
      const chosenPower = ensureSelectedMutation();
      const mutationName = chosenPower ? chosenPower.name : "";
      const isSelfPower = isSelfTargetedMentalPower(chosenPower);
      if (
        (!isSelfPower && !target) ||
        !mutationName ||
        state.busy ||
        state.outcome ||
        isExplorerFallen() ||
        state.explorerParalyzed ||
        isExplorerIncapacitated() ||
        isPowerUsed(mutationName) ||
        isMentalBlastOnCooldown(mutationName)
      ) {
        return;
      }

      const roundTag = `R${state.meleeRound}`;
      state.busy = true;
      state.error = "";
      renderActionBar();

      try {
        const exchangeId = ++state.exchangeSeq;
        const isSameStreak =
          state.lastStreakPower &&
          state.lastStreakPower.toLowerCase() === String(mutationName).toLowerCase();
        const streakToSend = isSameStreak ? Math.max(1, Number(state.cryoPyroStreak || 1)) : 1;

        const payload = {
          mutation_name: mutationName,
          target_ms: state.profile.mental_strength,
          target_hp: target ? target.current_hp : 10,
          target_energy_screen_hp: Number(target?.energy_screen_hp || 0),
          melee_round: state.meleeRound,
          last_mental_blast_round: state.lastMentalBlastRound,
          target_immunities: state.profile?.immunities || [],
          target_name: target?.label || state.creature?.name || "the target",
          used_powers: [...state.usedPowers],
          concentration_streak: streakToSend,
          living_monsters: serializeLivingMonsters(),
          ms_bonus: Number(state.mindBoosterBonus || 0),
          character_hp: Number(state.explorer.current_hp ?? 0),
          character_max_hp: Number(state.explorer.max_hp ?? 1),
          tactical_hit_bonus: Number(state.tactical.aim_hit_bonus || 0),
        };
        if (state.explorer.id) {
          payload.char_id = state.explorer.id;
        } else {
          payload.character = state.explorer;
        }

        const res = await apiJson("/api/combat/player-mental", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        ctx.audio?.playSfx("signature");

        if (res.blocked_reason || res.cooldown_blocked || res.on_cooldown || res.can_attack === false) {
          pushLogEntry({
            roundLabel: roundTag,
            tone: "hazard",
            flavor: res.flavor_line || "",
            mechanics: res.mechanics_line || res.summary || "",
            text: res.log_line || res.log || res.blocked_reason || "Mental power cannot be used right now.",
            exchangeId,
          });
          return;
        }

        state.tactical.aim_hit_bonus = 0;
        refreshStanceLabel();

        if (res.backfired) {
          const selfDmg = Math.max(0, Number(res.self_damage || 0));
          if (res.new_character_hp !== undefined && res.new_character_hp !== null) {
            state.explorer.current_hp = Math.max(0, Number(res.new_character_hp));
          } else if (selfDmg > 0) {
            state.explorer.current_hp = Math.max(0, Number(state.explorer.current_hp || 0) - selfDmg);
          }
          state.flashExplorer = true;
          ctx.audio?.playSfx("hazard_alarm");
          queueFloatChip("player", selfDmg > 0 ? `BACKFIRE -${selfDmg} HP` : "BACKFIRE!", "danger");
          syncExplorerHudQuietly();
          if (res.power_marked_used) {
            markPowerUsed(res.canonical_name || res.mutation_name || mutationName);
            ensureSelectedMutation();
          }
          resetCryoPyroStreak();

          const defeatedByBackfire = Number(state.explorer.current_hp) <= 0;
          if (defeatedByBackfire) {
            state.explorerDefeated = true;
            state.outcome = "defeat";
            persistCombatState();
            syncExplorerHudQuietly();
          }

          pushLogEntry({
            roundLabel: roundTag,
            tone: defeatedByBackfire ? "danger" : "hazard",
            flavor: res.flavor_line || "",
            mechanics: res.mechanics_line || res.summary || "",
            text: res.log_line || res.log || `${mutationName} backfired!`,
            exchangeId,
          });

          state.meleeRound += 1;

          if (defeatedByBackfire) {
            pushLogEntry({
              roundLabel: roundTag,
              tone: "danger",
              flavor: `${state.explorer.name} collapses in the dust!`,
              mechanics: "HP <= 0 · Mental backfire proved fatal",
              text: `${state.explorer.name} has fallen! Save wounds or discard the encounter above.`,
              exchangeId,
            });
          } else {
            await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });
            if (
              state.autoCounterAttack &&
              !state.outcome &&
              hasLivingMonsters()
            ) {
              await executeMonsterTurn({ roundLabel: roundTag, exchangeId });
            }
          }
          return;
        }

        const mentalImpact = applyAffectedMonsters(res.affected_monsters, target, res);
        if (mentalImpact.screenHit) {
          queueFloatChip("enemy", "🛡 Screen Hit", "barrier");
        }
        if (mentalImpact.damaged && !mentalImpact.screenHit) {
          const dmgVal = Math.max(0, Number(res.damage || 0));
          queueFloatChip("enemy", dmgVal > 0 ? `-${dmgVal} HP` : "HIT!", "gold");
        } else if (!isSelfPower && !res.hit && !mentalImpact.damaged && !mentalImpact.screenHit) {
          queueFloatChip("enemy", "RESISTED", "muted");
        }

        const ffGained = Number(res.force_field_hp_gained ?? res.force_field_hp ?? 0);
        if (ffGained > 0) {
          state.forceFieldHp = ffGained;
          state.forceFieldMaxHp = Math.max(state.forceFieldMaxHp, ffGained);
        }

        const absGained = Number(res.absorption_hp_gained || 0);
        if (absGained > 0) {
          state.absorptionHp = absGained;
          state.absorptionMaxHp = Math.max(state.absorptionMaxHp, absGained);
        }

        const leechGained = Number(res.leeched_hp_gained || 0);
        if (leechGained > 0) {
          state.leechedHp = Number(state.leechedHp || 0) + leechGained;
          state.leechedMaxHp = Math.max(state.leechedMaxHp, state.leechedHp);
        }

        if (res.new_character_hp !== undefined && res.new_character_hp !== null) {
          state.explorer.current_hp = Math.max(0, Number(res.new_character_hp));
        } else if (Number(res.healed_hp || 0) > 0) {
          state.explorer.current_hp = Math.min(
            Number(state.explorer.max_hp || 1),
            Number(state.explorer.current_hp || 0) + Number(res.healed_hp)
          );
        }

        if (res.caster_hp_dropped_to !== undefined && res.caster_hp_dropped_to !== null) {
          state.explorer.current_hp = Math.min(
            Number(state.explorer.current_hp || 0),
            Math.max(0, Number(res.caster_hp_dropped_to))
          );
        }

        if (Number(res.caster_incapacitated_turns || 0) > 0) {
          state.incapacitatedTurns = Math.max(
            state.incapacitatedTurns,
            Number(res.caster_incapacitated_turns)
          );
        }

        if (res.light_wave_activated) {
          state.lightWaveActive = true;
        }
        if (res.will_force_activated) {
          state.willForceActive = true;
        }
        if (res.mental_physical_double_activated) {
          state.mentalPhysicalDoubleActive = true;
        }
        if (Number(res.evasion_turns_gained || 0) > 0) {
          state.evasionTurns = Math.max(state.evasionTurns, Number(res.evasion_turns_gained));
          state.evasionPenalty = Math.max(state.evasionPenalty, Number(res.evasion_penalty || 2));
          state.evasionSource = res.light_wave_activated
            ? "Light Wave"
            : String(mutationName).toLowerCase().includes("teleport")
              ? "Teleport"
              : "Invisibility";
        }

        if (
          res.next_concentration_streak !== undefined &&
          res.next_concentration_streak !== null &&
          Number(res.next_concentration_streak) > 1
        ) {
          state.cryoPyroStreak = Math.min(10, Number(res.next_concentration_streak));
          state.lastStreakPower = res.canonical_name || res.mutation_name || mutationName;
        } else {
          resetCryoPyroStreak();
        }

        if (
          res.mental_blast_used ||
          String(mutationName).toLowerCase().includes("mental blast")
        ) {
          state.lastMentalBlastRound = state.meleeRound;
        }

        if (res.power_marked_used) {
          markPowerUsed(res.canonical_name || res.mutation_name || mutationName);
          ensureSelectedMutation();
        }

        if (Number(state.explorer.current_hp) <= 0) {
          state.explorerDefeated = true;
          state.outcome = "defeat";
          persistCombatState();
          syncExplorerHudQuietly();
        }

        let mentalTone = res.hit ? "hit" : "miss";
        if (
          ffGained > 0 ||
          absGained > 0 ||
          res.light_wave_activated ||
          res.will_force_activated ||
          res.mental_physical_double_activated ||
          Number(res.evasion_turns_gained || 0) > 0
        ) {
          mentalTone = "barrier";
          ctx.audio?.playSfx("shield_block");
        } else if (Number(res.healed_hp || 0) > 0 || leechGained > 0) {
          mentalTone = "heal";
          ctx.audio?.playSfx("heal_chime");
        } else if (Number(res.caster_incapacitated_turns || 0) > 0) {
          mentalTone = "hazard";
          ctx.audio?.playSfx("hazard_alarm");
        }
        syncExplorerHudQuietly();

        pushLogEntry({
          roundLabel: roundTag,
          tone: mentalTone,
          flavor: res.flavor_line || "",
          mechanics: res.mechanics_line || res.summary || "",
          text: res.log_line || res.log || res.summary || `${state.explorer.name} used ${mutationName}.`,
          exchangeId,
        });

        state.meleeRound += 1;

        if (getLivingMonsters().length === 0) {
          state.outcome = "victory";
          ctx.audio?.playSfx("victory");
          pushLogEntry({
            roundLabel: roundTag,
            tone: "victory",
            flavor: `All ${state.creature.name} lie defeated across the wasteland!`,
            mechanics: "Victory · Claim 1E XP, save HP, and roll salvage above",
            text: `All ${state.creature.name} defeated! Claim XP and roll salvage above.`,
            exchangeId,
          });
          await maybeAutoClaimVictoryAftermath();
        } else if (state.outcome === "defeat") {
          ctx.audio?.playSfx("hazard_alarm");
          pushLogEntry({
            roundLabel: roundTag,
            tone: "danger",
            flavor: `${state.explorer.name} collapses in the dust!`,
            mechanics: "HP <= 0 · Attacks locked until stabilized or evacuated to Haven",
            text: `${state.explorer.name} has fallen! Stabilize with a Medi-Kit or evacuate to Haven Med-Bay above.`,
            exchangeId,
          });
        } else {
          ensureTargetSelected();
          await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });
          if (
            state.autoCounterAttack &&
            !state.outcome &&
            !isExplorerFallen() &&
            hasLivingMonsters()
          ) {
            await executeMonsterTurn({ roundLabel: roundTag, exchangeId });
          }
        }
      } catch (err) {
        state.error = err.message || "Mental attack failed.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleUseInventoryItem(item) {
      if (!item || state.busy) return;
      const actionType = getPackActionType(item);
      const legacyType = String(item.usable_type || "").toLowerCase();
      const isStimItem =
        legacyType === "stim_dose" ||
        String(item.display_name || item.inventory_name || "")
          .toLowerCase()
          .includes("stim dose");
      const target = ensureTargetSelected();

      if (actionType === "throw" || actionType === "throw_aoe") {
        if (
          state.outcome ||
          isExplorerFallen() ||
          state.explorerParalyzed ||
          isExplorerIncapacitated() ||
          !target
        ) {
          return;
        }
      } else if (actionType === "heal") {
        if ((state.outcome && state.outcome !== "defeat") || isExplorerIncapacitated()) return;
      } else if (actionType === "cure") {
        if (state.outcome || isExplorerFallen() || isExplorerIncapacitated()) return;
      } else if (actionType === "buff") {
        if (
          state.outcome ||
          isExplorerFallen() ||
          state.explorerParalyzed ||
          isExplorerIncapacitated() ||
          (isStimItem && state.stimDoseActive)
        ) {
          return;
        }
      } else {
        if (
          state.outcome ||
          isExplorerFallen() ||
          state.explorerParalyzed ||
          isExplorerIncapacitated()
        ) {
          return;
        }
      }

      const roundTag = `R${state.meleeRound}`;
      state.busy = true;
      state.error = "";
      renderExplorerPanel();
      renderActionBar();

      try {
        const exchangeId = ++state.exchangeSeq;

        const prevWeaponIds = new Set(
          (state.explorer.equipped_weapons || []).map((w) => w.id)
        );
        const currentCombatPlayerHp = Math.max(
          0,
          Math.round(Number(state.explorer.current_hp ?? 0))
        );
        const preservedCombatHp = currentCombatPlayerHp;

        const activeConditions = [];
        if (state.explorerParalyzed) activeConditions.push("paralyzed");
        if (state.bleeding) activeConditions.push("bleeding");
        if (isExplorerIncapacitated()) activeConditions.push("incapacitated");

        const payload = {
          inventory_index: item.inventory_index,
          item_uid: item.item_uid || null,
          expected_revision: state.explorer?.inventory_revision ?? null,
          current_combat_hp: currentCombatPlayerHp,
          target_ac: target ? target.ac : state.profile?.armor_class ?? 10,
          target_hp: target ? target.current_hp : 10,
          target_energy_screen_hp: Number(target?.energy_screen_hp || 0),
          target_cn: 10,
          living_monsters: serializeLivingMonsters(),
          active_conditions: activeConditions,
          melee_round: state.meleeRound,
          ps_bonus: state.stimDoseActive ? 3 : 0,
          dx_bonus: state.stimDoseActive ? 1 : 0,
          target_immunities: state.profile?.immunities || [],
          target_name: target?.label || state.creature?.name || "the target",
          check_malfunction: Boolean(state.checkArtifactCondition),
          save_changes: Boolean(state.explorer.id),
        };
        if (state.explorer.id) {
          payload.char_id = state.explorer.id;
        } else {
          payload.character = state.explorer;
        }

        const res = await apiJson("/api/combat/use-inventory", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        const resolvedAction = getPackActionType({
          action_type: res.action_type,
          usable_type: res.usable_type || item.usable_type,
        });
        const actionRes = res.action_result || {};

        if (Array.isArray(res.usable_inventory)) {
          state.usableInventory = res.usable_inventory;
        } else if (Array.isArray(res.character?.inventory)) {
          state.usableInventory = syncUsableInventoryWithPack(
            state.usableInventory,
            res.character.inventory
          );
        }

        const healedAmt = Number(res.healed_hp ?? actionRes.healed_hp ?? 0);
        const isHealingOutcome = !res.malfunctioned && (resolvedAction === "heal" || healedAmt > 0);

        if (res.character) {
          if (Array.isArray(res.character.inventory)) {
            state.explorer.inventory = deepClone(res.character.inventory);
          }
          if (Array.isArray(res.character.equipped_weapons)) {
            state.explorer.equipped_weapons = res.character.equipped_weapons.map((w) => ({ ...w }));
          }
          if ("equipped_armor" in res.character) {
            state.explorer.equipped_armor = res.character.equipped_armor
              ? { ...res.character.equipped_armor }
              : null;
          }
          if ("equipped_shield" in res.character) {
            state.explorer.equipped_shield = Boolean(res.character.equipped_shield);
          }
          if (res.character.armor_class !== undefined && res.character.armor_class !== null) {
            state.explorer.armor_class = res.character.armor_class;
          }
          if (res.character.max_hp !== undefined && res.character.max_hp !== null) {
            state.explorer.max_hp = res.character.max_hp;
          }
          if (
            res.character.inventory_revision !== undefined &&
            res.character.inventory_revision !== null
          ) {
            state.explorer.inventory_revision = res.character.inventory_revision;
          }
          // Never let stale res.character.current_hp overwrite live combat HP
          state.explorer.current_hp = preservedCombatHp;
        }

        if (res.malfunctioned) {
          ctx.audio?.playSfx("hazard_alarm");
          resetCryoPyroStreak();
          const malfRoll =
            res.malfunction_roll !== undefined && res.malfunction_roll !== null
              ? res.malfunction_roll
              : null;
          const condPct =
            res.condition_chance !== undefined && res.condition_chance !== null
              ? res.condition_chance
              : null;
          const fallbackMechanics =
            malfRoll !== null && condPct !== null
              ? `Artifact Malfunction · d100=${malfRoll} > ${condPct}% condition`
              : res.summary || "Artifact failed condition check";

          pushLogEntry({
            roundLabel: roundTag,
            tone: "hazard",
            flavor: res.flavor_line || actionRes.flavor_line || "",
            mechanics: res.mechanics_line || actionRes.mechanics_line || fallbackMechanics,
            text:
              res.log_line ||
              res.log ||
              `${res.item_name || item.display_name || "Artifact"} sputtered and malfunctioned!`,
            exchangeId,
          });

          state.meleeRound += 1;

          await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });

          if (
            state.autoCounterAttack &&
            !state.outcome &&
            !isExplorerFallen() &&
            hasLivingMonsters()
          ) {
            await executeMonsterTurn({ roundLabel: roundTag, exchangeId });
          }

          if (state.explorer.id && ctx.refreshRoster) {
            await ctx.refreshRoster();
          }
          return;
        }

        // Apply cured conditions (Cur-In Dose, etc.)
        const curedConditions = res.cured_conditions || actionRes.cured_conditions || [];
        if (Array.isArray(curedConditions)) {
          for (const cond of curedConditions) {
            const lc = String(cond || "").toLowerCase();
            if (lc.includes("paraly")) {
              state.explorerParalyzed = false;
              state.paralysisTurnsRemaining = 0;
            }
            if (lc.includes("bleed")) {
              state.bleeding = false;
            }
            if (lc.includes("incap")) {
              state.incapacitatedTurns = 0;
            }
          }
        }

        // Apply medical / device buffs (Pain Reducer, Mind Booster, Anti-Rad, Energy Cloak, Stim Dose)
        const buffApplied = res.buff_applied || actionRes.buff_applied;
        if (buffApplied && typeof buffApplied === "object") {
          if (buffApplied.pain_reducer) {
            state.painReducerActive = true;
          }
          if (Number(buffApplied.ms_bonus || 0) > 0) {
            state.mindBoosterActive = true;
            state.mindBoosterBonus = Math.max(
              Number(state.mindBoosterBonus || 0),
              Number(buffApplied.ms_bonus)
            );
          }
          if (buffApplied.anti_radiation) {
            state.antiRadActive = true;
          }
          if (buffApplied.energy_cloak) {
            state.energyCloakActive = true;
          }
          if (
            buffApplied.stim_dose ||
            Number(buffApplied.ps_bonus || 0) > 0 ||
            Number(buffApplied.dx_bonus || 0) > 0
          ) {
            state.stimDoseActive = true;
          }
        }

        // Apply Force Field barrier from Portent or defensive device
        const ffGained = Number(
          res.force_field_hp_gained ??
            actionRes.force_field_hp_gained ??
            res.force_field_hp ??
            actionRes.force_field_hp ??
            0
        );
        if (ffGained > 0) {
          state.forceFieldHp = Math.max(Number(state.forceFieldHp || 0), ffGained);
          state.forceFieldMaxHp = Math.max(Number(state.forceFieldMaxHp || 0), state.forceFieldHp);
        }

        resetCryoPyroStreak();

        const affectedMonsters = res.affected_monsters || actionRes.affected_monsters;
        const isThrowOutcome =
          resolvedAction === "throw" ||
          resolvedAction === "throw_aoe" ||
          (Array.isArray(affectedMonsters) && affectedMonsters.length > 0);

        if (isThrowOutcome) {
          const throwImpact = applyAffectedMonsters(affectedMonsters, target, { ...actionRes, ...res });

          const throwHit =
            res.hit !== undefined
              ? res.hit
              : actionRes.hit !== undefined
                ? actionRes.hit
                : Array.isArray(affectedMonsters) && affectedMonsters.length > 0;
          if (actionRes.can_attack === false || res.can_attack === false) {
            ctx.audio?.playSfx("hazard_alarm");
          } else if (throwImpact.screenHit) {
            ctx.audio?.playSfx("shield_block");
          } else if (throwHit || throwImpact.damaged) {
            ctx.audio?.playSfx("hit");
          } else {
            ctx.audio?.playSfx("dice_clack");
          }
          const throwTone =
            actionRes.can_attack === false || res.can_attack === false
              ? "hazard"
              : throwHit
                ? "hit"
                : "miss";
          pushLogEntry({
            roundLabel: roundTag,
            tone: throwTone,
            flavor: res.flavor_line || actionRes.flavor_line || "",
            mechanics: res.mechanics_line || actionRes.mechanics_line || res.summary || "",
            text:
              res.log_line ||
              res.log ||
              actionRes.log_line ||
              `${state.explorer.name} used ${res.item_name || item.display_name}.`,
            exchangeId,
          });

          state.meleeRound += 1;

          if (getLivingMonsters().length === 0) {
            state.outcome = "victory";
            ctx.audio?.playSfx("victory");
            pushLogEntry({
              roundLabel: roundTag,
              tone: "victory",
              flavor: `All ${state.creature.name} lie defeated across the wasteland!`,
              mechanics: "Victory · Claim 1E XP, save HP, and roll salvage above",
              text: `All ${state.creature.name} defeated! Claim XP and roll salvage above.`,
              exchangeId,
            });
            await maybeAutoClaimVictoryAftermath();
          } else {
            ensureTargetSelected();
            await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });
            if (
              state.autoCounterAttack &&
              !state.outcome &&
              !isExplorerFallen() &&
              hasLivingMonsters()
            ) {
              await executeMonsterTurn({ roundLabel: roundTag, exchangeId });
            }
          }
        } else if (isHealingOutcome) {
          ctx.audio?.playSfx("heal_chime");
          const nextMax = Math.max(
            1,
            Number(actionRes.max_hp ?? res.character?.max_hp ?? state.explorer.max_hp ?? 1)
          );
          const nextHp =
            res.new_combat_hp !== undefined && res.new_combat_hp !== null
              ? Number(res.new_combat_hp)
              : actionRes.new_combat_hp !== undefined && actionRes.new_combat_hp !== null
                ? Number(actionRes.new_combat_hp)
                : Math.min(nextMax, preservedCombatHp + Math.max(0, healedAmt));
          state.explorer.current_hp = Math.max(0, Math.min(nextMax, nextHp));
          state.explorer.max_hp = nextMax;
          if (state.explorer.current_hp > 0) {
            state.explorerDefeated = false;
            if (state.outcome === "defeat") {
              state.outcome = null;
            }
          }
          persistCombatState();
          syncExplorerHudQuietly();
          pushLogEntry({
            roundLabel: roundTag,
            tone: "heal",
            flavor: res.flavor_line || actionRes.flavor_line || "",
            mechanics: res.mechanics_line || actionRes.mechanics_line || res.summary || "",
            text: res.log_line || res.log || actionRes.note || `Used ${res.item_name}.`,
            exchangeId,
          });
        } else if (resolvedAction === "cure") {
          ctx.audio?.playSfx("heal_chime");
          pushLogEntry({
            roundLabel: roundTag,
            tone: "heal",
            flavor: res.flavor_line || actionRes.flavor_line || "",
            mechanics: res.mechanics_line || actionRes.mechanics_line || res.summary || "",
            text: res.log_line || res.log || `Used ${res.item_name}.`,
            exchangeId,
          });
        } else if (resolvedAction === "defensive" || ffGained > 0) {
          ctx.audio?.playSfx("shield_block");
          pushLogEntry({
            roundLabel: roundTag,
            tone: "barrier",
            flavor: res.flavor_line || actionRes.flavor_line || "",
            mechanics: res.mechanics_line || actionRes.mechanics_line || res.summary || "",
            text: res.log_line || res.log || `Activated ${res.item_name}.`,
            exchangeId,
          });
        } else if (resolvedAction === "buff" || String(res.usable_type || "") === "stim_dose") {
          ctx.audio?.playSfx("heal_chime");
          if (isStimItem || String(res.usable_type || "") === "stim_dose") {
            state.stimDoseActive = true;
          }
          pushLogEntry({
            roundLabel: roundTag,
            tone: "heal",
            flavor: res.flavor_line || actionRes.flavor_line || "",
            mechanics: res.mechanics_line || actionRes.mechanics_line || res.summary || "",
            text: res.log_line || res.log || `${state.explorer.name} used ${res.item_name}.`,
            exchangeId,
          });
        } else if (resolvedAction === "reload" || res.reloaded || actionRes.reloaded) {
          const itemNameLow = String(res.item_name || item.display_name || item.inventory_name || "").toLowerCase();
          ctx.audio?.playSfx(itemNameLow.includes("cell") ? "artifact_ping" : "panel_shift");
          ensureSelectedWeapon();
          persistCombatState();
          const reloadMsg =
            res.log_line ||
            res.log ||
            actionRes.summary ||
            res.summary ||
            `Reloaded using ${res.item_name || item.display_name}.`;
          showToast(reloadMsg, res.reusable_cell || actionRes.reusable_cell ? "gold" : "ok", 3200);
          pushLogEntry({
            roundLabel: roundTag,
            tone: "barrier",
            flavor: res.flavor_line || actionRes.flavor_line || "",
            mechanics: res.mechanics_line || actionRes.mechanics_line || res.summary || "",
            text: reloadMsg,
            exchangeId,
          });
        } else {
          ctx.audio?.playSfx("panel_shift");
          if (resolvedAction === "equip_weapon") {
            const newlyEquipped = (state.explorer.equipped_weapons || []).find(
              (w) =>
                !prevWeaponIds.has(w.id) ||
                (item.catalog_id && w.id === item.catalog_id) ||
                (item.weapon && w.id === item.weapon.id)
            );
            if (newlyEquipped) {
              state.selectedWeaponId = newlyEquipped.id;
            }
            ensureSelectedWeapon();
          }
          pushLogEntry({
            roundLabel: roundTag,
            tone: "info",
            flavor: res.flavor_line || actionRes.flavor_line || "",
            mechanics: res.mechanics_line || actionRes.mechanics_line || res.summary || "",
            text: res.log_line || res.log || `Equipped ${res.item_name}.`,
            exchangeId,
          });
        }

        if (state.explorer.id && ctx.refreshRoster) {
          await ctx.refreshRoster();
        }
      } catch (err) {
        if (err?.status === 409 && state.explorer?.id) {
          const preservedCombatHp = Math.max(
            0,
            Math.round(Number(state.explorer.current_hp ?? 0))
          );
          try {
            const fresh = await apiJson(
              `/api/characters/${encodeURIComponent(state.explorer.id)}`
            );
            if (fresh && typeof fresh === "object") {
              if (Array.isArray(fresh.inventory)) {
                state.explorer.inventory = deepClone(fresh.inventory);
              }
              if (Array.isArray(fresh.usable_inventory)) {
                state.usableInventory = fresh.usable_inventory;
              } else if (Array.isArray(fresh.inventory)) {
                state.usableInventory = syncUsableInventoryWithPack(
                  state.usableInventory,
                  fresh.inventory
                );
              }
              if (Array.isArray(fresh.equipped_weapons)) {
                state.explorer.equipped_weapons = fresh.equipped_weapons.map((w) => ({ ...w }));
              }
              if ("equipped_armor" in fresh) {
                state.explorer.equipped_armor = fresh.equipped_armor
                  ? { ...fresh.equipped_armor }
                  : null;
              }
              if ("equipped_shield" in fresh) {
                state.explorer.equipped_shield = Boolean(fresh.equipped_shield);
              }
              if (fresh.armor_class !== undefined && fresh.armor_class !== null) {
                state.explorer.armor_class = fresh.armor_class;
              }
              if (
                fresh.inventory_revision !== undefined &&
                fresh.inventory_revision !== null
              ) {
                state.explorer.inventory_revision = fresh.inventory_revision;
              }
              state.explorer.current_hp = preservedCombatHp;
              ensureSelectedWeapon();
            }
          } catch {
            // Keep existing combat state if refresh fails
          }
          const msg = "Pack changed — refreshed latest inventory.";
          state.error = msg;
          showToast(msg, "warn");
          persistCombatState();
        } else {
          state.error = err.message || "Failed to use Combat Pack item.";
        }
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleUseStimDose() {
      const stimCount = countStimDosesInInventory(state.explorer);
      if (
        state.busy ||
        state.outcome ||
        isExplorerFallen() ||
        state.explorerParalyzed ||
        isExplorerIncapacitated() ||
        state.stimDoseActive ||
        stimCount <= 0
      ) {
        return;
      }

      const roundTag = `R${state.meleeRound}`;
      const preservedCombatHp = Number(state.explorer.current_hp ?? 0);

      if (!state.explorer.id) {
        // Manual non-persisted explorer with pack item
        const idx = (state.explorer.inventory || []).findIndex(
          (it) => it && Number(it.quantity ?? 1) > 0 && String(it.name || "").toLowerCase().includes("stim dose")
        );
        if (idx < 0) return;
        const nextQty = Number(state.explorer.inventory[idx].quantity ?? 1) - 1;
        if (nextQty <= 0) {
          state.explorer.inventory.splice(idx, 1);
        } else {
          state.explorer.inventory[idx].quantity = nextQty;
        }
        state.usableInventory = syncUsableInventoryWithPack(
          state.usableInventory,
          state.explorer.inventory
        );
        state.stimDoseActive = true;
        ctx.audio?.playSfx("heal_chime");
        const exchangeId = ++state.exchangeSeq;
        pushLogEntry({
          roundLabel: roundTag,
          tone: "heal",
          flavor: `${state.explorer.name} slams a Stim Dose auto-injector—adrenaline surges through mutated muscle!`,
          mechanics: "+3 PS, +1 DX for this encounter / 1 hour (rest 4 hrs afterward or -1 PS permanently)",
          text: `${state.explorer.name} injects a Stim Dose (+3 Physical Strength, +1 Dexterity for this combat session / 1 hour). Reminder: must rest 4 hours afterward or permanently lose 1 PS.`,
          exchangeId,
        });
        renderAll();
        return;
      }

      state.busy = true;
      state.error = "";
      renderActionBar();
      try {
        const exchangeId = ++state.exchangeSeq;
        const res = await apiJson("/api/combat/heal", {
          method: "POST",
          body: JSON.stringify({
            char_id: state.explorer.id,
            mode: "stim_dose",
          }),
        });

        state.stimDoseActive = true;
        if (Array.isArray(res.character?.inventory)) {
          state.explorer.inventory = deepClone(res.character.inventory);
          state.usableInventory = Array.isArray(res.usable_inventory)
            ? res.usable_inventory
            : syncUsableInventoryWithPack(state.usableInventory, res.character.inventory);
        }
        state.explorer.current_hp = preservedCombatHp;
        ctx.audio?.playSfx("heal_chime");
        syncExplorerHudQuietly();
        pushLogEntry({
          roundLabel: roundTag,
          tone: "heal",
          flavor:
            res.flavor_line ||
            `${state.explorer.name} slams a Stim Dose auto-injector—adrenaline surges through mutated muscle!`,
          mechanics:
            res.mechanics_line ||
            "+3 PS, +1 DX for this encounter / 1 hour (1 Stim Dose consumed · rest 4 hrs afterward or -1 PS permanently)",
          text:
            res.note ||
            `${state.explorer.name} injects a Stim Dose (+3 Physical Strength, +1 Dexterity for this combat session / 1 hour).`,
          exchangeId,
        });
        if (ctx.refreshRoster) {
          await ctx.refreshRoster();
        }
      } catch (err) {
        state.error = err.message || "Could not inject Stim Dose.";
        showToast(state.error, "danger", 3200);
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleHeal(mode) {
      if (
        !state.explorer.id ||
        state.busy ||
        (state.outcome && state.outcome !== "defeat")
      ) {
        return;
      }
      if (mode === "medi_kit" && !hasMediKitInInventory(state.explorer)) {
        return;
      }

      const roundTag = `R${state.meleeRound}`;
      state.busy = true;
      state.error = "";
      renderActionBar();

      try {
        const exchangeId = ++state.exchangeSeq;
        // Sync current combat HP to disk first so the heal rolls from wounded combat HP
        await apiJson(`/api/characters/${encodeURIComponent(state.explorer.id)}`, {
          method: "PUT",
          body: JSON.stringify({ current_hp: state.explorer.current_hp }),
        });

        const res = await apiJson("/api/combat/heal", {
          method: "POST",
          body: JSON.stringify({
            char_id: state.explorer.id,
            mode,
          }),
        });

        state.explorer.current_hp = res.current_hp;
        state.explorer.max_hp = res.max_hp;
        ctx.audio?.playSfx("heal_chime");
        syncExplorerHudQuietly();
        if (Array.isArray(res.character?.inventory)) {
          state.explorer.inventory = deepClone(res.character.inventory);
          state.usableInventory = Array.isArray(res.usable_inventory)
            ? res.usable_inventory
            : syncUsableInventoryWithPack(state.usableInventory, res.character.inventory);
        } else if (Array.isArray(res.usable_inventory)) {
          state.usableInventory = res.usable_inventory;
        }
        if (state.explorer.current_hp > 0) {
          state.explorerDefeated = false;
          if (state.outcome === "defeat") {
            state.outcome = null;
          }
        }

        pushLogEntry({
          roundLabel: roundTag,
          tone: "heal",
          flavor: res.flavor_line || "",
          mechanics: res.mechanics_line || "",
          text: res.note,
          exchangeId,
        });

        if (ctx.refreshRoster) {
          await ctx.refreshRoster();
        }
      } catch (err) {
        state.error = err.message || "Healing failed.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleMonsterTurn() {
      const living = getLivingMonsters();
      if (living.length === 0 || state.busy || state.outcome || isExplorerFallen()) return;

      const isAmbush = state.openingAmbushPending;
      const roundTag = isAmbush ? "Ambush" : `R${state.meleeRound}`;
      state.busy = true;
      state.error = "";
      renderActionBar();

      try {
        const exchangeId = ++state.exchangeSeq;
        await executeMonsterTurn({
          roundLabel: roundTag,
          isOpeningAmbush: isAmbush,
          exchangeId,
        });
      } catch (err) {
        state.error = err.message || "Monster turn failed.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function performClaimAftermath() {
      if (!state.active || state.aftermath || state.aftermathClaimed || state.claimingAftermath) {
        return;
      }
      state.claimingAftermath = true;
      const exchangeId = ++state.exchangeSeq;
      const defeatedMaxHps = state.monsters
        .filter((m) => !m.alive || m.current_hp <= 0)
        .map((m) => m.max_hp);

      const payload = {
        defeated_max_hps: defeatedMaxHps,
        roll_salvage: true,
        save_to_character: Boolean(state.explorer.id),
      };
      if (state.combatId) {
        payload.combat_id = state.combatId;
      }
      if (state.explorer.id) {
        payload.char_id = state.explorer.id;
        payload.remaining_hp = state.explorer.current_hp;
        if (state.companionRobot) {
          payload.companion_robot_state = state.companionRobot;
        }
      }
      if (state.fromExpedition && state.explorer?.id && !state.expeditionReturnSynced) {
        payload.sync_expedition_outcome = "victory";
        payload.creature_name = state.creature?.name || "wasteland foe";
        if (state.expeditionContext?.expedition_id) {
          payload.expedition_id = state.expeditionContext.expedition_id;
        }
        if (state.expeditionContext?.encounter_id) {
          payload.encounter_id = state.expeditionContext.encounter_id;
        }
      }

      try {
        const res = await apiJson("/api/combat/aftermath", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        state.aftermath = res;
        state.aftermathClaimed = true;
        if (res.expedition_return_synced === true) {
          state.expeditionReturnSynced = true;
        }
        persistCombatState();
        if (Number(res.experience_status?.pending_count || 0) > 0) {
          ctx.audio?.playSfx("fanfare_milestone");
        } else if (res.relic_name || res.salvage?.matched_item) {
          ctx.audio?.playSfx("artifact_ping");
        } else if (Number(res.domars_found || 0) > 0) {
          ctx.audio?.playSfx("coin_clink");
        } else {
          ctx.audio?.playSfx("victory");
        }

        if (state.fromExpedition && state.explorer?.id && !state.expeditionReturnSynced) {
          try {
            await apiJson("/api/expedition/combat-return", {
              method: "POST",
              body: JSON.stringify({
                char_id: state.explorer.id,
                outcome: "victory",
                creature_name: state.creature?.name || "wasteland foe",
                xp_awarded: Number(res.xp_awarded || 0),
                expedition_id: state.expeditionContext?.expedition_id || null,
                encounter_id: state.expeditionContext?.encounter_id || null,
                combat_id: state.combatId || null,
              }),
            });
            state.expeditionReturnSynced = true;
          } catch (syncErr) {
            if (syncErr?.status === 409) {
              state.expeditionReturnSynced = true;
            }
          }
        }
        if (res.character) {
          state.explorer.xp = res.character.xp;
          state.explorer.domars = res.character.domars;
          state.explorer.current_hp = res.character.current_hp;
          if (Array.isArray(res.character.inventory)) {
            state.explorer.inventory = deepClone(res.character.inventory);
          }
          if (typeof ctx.refreshActiveExplorerHud === "function") {
            ctx.refreshActiveExplorerHud(res.character);
          }
          if (ctx.refreshRoster) {
            await ctx.refreshRoster();
          }
          if (ctx.setActiveCharacter && res.character.id) {
            await ctx.setActiveCharacter(res.character.id);
          }
        }

        pushLogEntry({
          roundLabel: "End",
          tone: "victory",
          text: res.log_line,
          exchangeId,
        });
        if (res.companion_bond_update && typeof res.companion_bond_update === "object") {
          const bondText = formatBondUpdateText(res.companion_bond_update);
          if (bondText) {
            showToast(bondText, res.companion_bond_update.rank_up ? "gold" : "ok", 3600);
            pushLogEntry({
              roundLabel: "Bond",
              tone: "barrier",
              text: bondText,
              exchangeId,
            });
          }
        }
        persistCombatState();
      } catch (err) {
        if (err?.status === 409 || /already.*claimed/i.test(String(err?.message || ""))) {
          state.aftermathClaimed = true;
          persistCombatState();
          showToast("Combat rewards were already claimed for this encounter.", "gold", 3000);
          return;
        }
        throw err;
      } finally {
        state.claimingAftermath = false;
      }
    }

    async function maybeAutoClaimVictoryAftermath() {
      if (
        !isPlayMode() ||
        !state.active ||
        !state.explorer?.id ||
        state.aftermath ||
        state.aftermathClaimed ||
        state.claimingAftermath ||
        (state.outcome !== "victory" && state.outcome !== "retreated")
      ) {
        return;
      }
      try {
        await performClaimAftermath();
      } catch (err) {
        state.error = err.message || "Could not automatically claim combat aftermath.";
      }
    }

    async function handleClaimAftermath() {
      if (
        !state.active ||
        state.busy ||
        state.claimingAftermath ||
        state.aftermathClaimed ||
        state.aftermath
      ) {
        return;
      }
      state.busy = true;
      state.error = "";
      renderBanner();

      try {
        await performClaimAftermath();
      } catch (err) {
        state.error = err.message || "Failed to claim combat aftermath.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleRollAftermathBonus() {
      if (!state.explorer?.id || !state.aftermath || state.aftermathBonusBusy) return;
      state.aftermathBonusBusy = true;
      state.error = "";
      renderBanner();

      try {
        const res = await apiJson(
          `/api/characters/${encodeURIComponent(state.explorer.id)}/experience/roll-bonus`,
          {
            method: "POST",
            body: JSON.stringify({}),
          }
        );
        ctx.audio?.playSfx("fanfare_milestone");
        if (res.experience_status) {
          state.aftermath = {
            ...state.aftermath,
            experience_status: res.experience_status,
          };
        }
        if (res.bonus) {
          state.aftermathRolledBonuses.push(res.bonus);
          showToast(
            `1978 XP Milestone (1d10 = ${res.bonus.roll}): ${res.bonus.summary || res.bonus.effect || "Bonus applied!"}`,
            "gold",
            4200
          );
        }
        if (res.character) {
          state.explorer = cloneExplorerSheet(res.character);
          if (typeof ctx.refreshActiveExplorerHud === "function") {
            ctx.refreshActiveExplorerHud(res.character);
          }
          if (ctx.refreshRoster) {
            await ctx.refreshRoster();
          }
          if (ctx.setActiveCharacter && res.character.id) {
            await ctx.setActiveCharacter(res.character.id);
          }
        }
        if (res.bonus) {
          const exchangeId = ++state.exchangeSeq;
          pushLogEntry({
            roundLabel: "XP",
            tone: "victory",
            flavor: `1978 Experience Bonus Matrix (1d10 = ${res.bonus.roll}): ${res.bonus.summary}`,
            mechanics: `${Number(res.bonus.milestone || 0).toLocaleString("en-US")} XP Milestone claimed`,
            text: `Experience Bonus (d10=${res.bonus.roll}): ${res.bonus.summary}`,
            exchangeId,
          });
        }
      } catch (err) {
        state.error = err.message || "Failed to roll experience bonus.";
      } finally {
        state.aftermathBonusBusy = false;
        renderAll();
      }
    }

    async function handleEndCombat({
      saveWounds = true,
      discardChanges = false,
      returnToExpedition = false,
      victoryReturn = false,
      endExpeditionOnDiscard = false,
      defeatEndedExpedition = false,
      targetRoute = null,
    } = {}) {
      if (state.busy) return;
      state.busy = true;
      state.error = "";
      renderActionBar();

      const closingMode = isPlayMode() ? "play" : "referee";
      const wasFromExpedition = Boolean(state.fromExpedition);
      const creatureName = state.creature?.name || "wasteland foe";
      const xpAwardedVal = Number(state.aftermath?.xp_awarded || 0);
      const targetId = state.initialCharId || null;
      const canPersistTarget = Boolean(
        targetId && state.explorer && state.explorer.id === targetId
      );
      const resolvedNavTarget =
        targetRoute ||
        (defeatEndedExpedition && isPlayMode()
          ? "#haven/bays"
          : wasFromExpedition && (returnToExpedition || victoryReturn || endExpeditionOnDiscard)
            ? "#wasteland"
            : null);

      try {
        if (canPersistTarget && !state.aftermath && !state.aftermathClaimed) {
          if (discardChanges) {
            const revertPatch = {};
            if (state.initialExplorerHp !== null && state.initialExplorerHp !== undefined) {
              revertPatch.current_hp = Number(state.initialExplorerHp);
            }
            if (Array.isArray(state.initialWeaponSnapshot)) {
              revertPatch.equipped_weapons = state.initialWeaponSnapshot;
            }
            if (Array.isArray(state.initialInventorySnapshot)) {
              revertPatch.inventory = state.initialInventorySnapshot;
            }
            if (state.initialArmorSnapshot !== undefined) {
              revertPatch.equipped_armor = state.initialArmorSnapshot;
            }
            if (state.initialArmorClass !== null && state.initialArmorClass !== undefined) {
              revertPatch.armor_class = Number(state.initialArmorClass);
            }
            if (Object.keys(revertPatch).length > 0) {
              if (ctx.updateCharacterById) {
                await ctx.updateCharacterById(targetId, revertPatch);
              } else {
                await apiJson(`/api/characters/${encodeURIComponent(targetId)}`, {
                  method: "PUT",
                  body: JSON.stringify(revertPatch),
                });
              }
            }
          } else if (saveWounds) {
            const persistedHp = Math.max(0, Number(state.explorer.current_hp ?? 0));
            if (ctx.updateCharacterById) {
              await ctx.updateCharacterById(targetId, { current_hp: persistedHp });
            } else {
              await apiJson(`/api/characters/${encodeURIComponent(targetId)}`, {
                method: "PUT",
                body: JSON.stringify({ current_hp: persistedHp }),
              });
            }
            if (state.companionRobot) {
              await apiJson("/api/combat/sync-companion", {
                method: "POST",
                body: JSON.stringify({
                  char_id: targetId,
                  companion_robot_state: state.companionRobot,
                }),
              });
            }
          }
        }

        if (wasFromExpedition && canPersistTarget) {
          if (endExpeditionOnDiscard) {
            try {
              await apiJson("/api/expedition/end", {
                method: "POST",
                body: JSON.stringify({
                  char_id: targetId,
                  reason: `Combat against ${creatureName} discarded`,
                }),
              });
            } catch {
              // Ignore if expedition was already ended
            }
          } else if (defeatEndedExpedition && !state.expeditionReturnSynced) {
            try {
              await apiJson("/api/expedition/combat-return", {
                method: "POST",
                body: JSON.stringify({
                  char_id: targetId,
                  outcome: "defeat",
                  creature_name: creatureName,
                  expedition_id: state.expeditionContext?.expedition_id || null,
                  encounter_id: state.expeditionContext?.encounter_id || null,
                  combat_id: state.combatId || null,
                }),
              });
              state.expeditionReturnSynced = true;
            } catch (syncErr) {
              if (syncErr?.status === 409) {
                state.expeditionReturnSynced = true;
              }
            }
          } else if (
            (victoryReturn || state.outcome === "victory" || state.outcome === "retreated") &&
            !state.expeditionReturnSynced
          ) {
            try {
              await apiJson("/api/expedition/combat-return", {
                method: "POST",
                body: JSON.stringify({
                  char_id: targetId,
                  outcome: "victory",
                  creature_name: creatureName,
                  xp_awarded: xpAwardedVal,
                  expedition_id: state.expeditionContext?.expedition_id || null,
                  encounter_id: state.expeditionContext?.encounter_id || null,
                  combat_id: state.combatId || null,
                }),
              });
              state.expeditionReturnSynced = true;
            } catch (syncErr) {
              if (syncErr?.status === 409) {
                state.expeditionReturnSynced = true;
              }
            }
          } else if (
            returnToExpedition &&
            !state.aftermath &&
            !state.aftermathClaimed &&
            !state.expeditionReturnSynced
          ) {
            try {
              await apiJson("/api/expedition/combat-return", {
                method: "POST",
                body: JSON.stringify({
                  char_id: targetId,
                  outcome: "fled",
                  creature_name: creatureName,
                  expedition_id: state.expeditionContext?.expedition_id || null,
                  encounter_id: state.expeditionContext?.encounter_id || null,
                  combat_id: state.combatId || null,
                }),
              });
              state.expeditionReturnSynced = true;
            } catch (syncErr) {
              if (syncErr?.status === 409) {
                state.expeditionReturnSynced = true;
              }
            }
          }
        }

        if (canPersistTarget) {
          if (ctx.refreshRoster) {
            await ctx.refreshRoster();
          }
          if (ctx.getActiveCharacter && ctx.setActiveCharacter) {
            const activeNow = ctx.getActiveCharacter();
            if (activeNow && activeNow.id === targetId) {
              const latestSheet = await ctx.setActiveCharacter(targetId);
              if (latestSheet && typeof ctx.refreshActiveExplorerHud === "function") {
                ctx.refreshActiveExplorerHud(latestSheet);
              }
            }
          }
        }

        const closingCharId = state.initialCharId || state.explorer?.id || null;
        resetCombatState();
        state.active = false;
        state.initialCharId = null;
        state.switchedExplorerWarning = "";
        state.fromExpedition = false;
        state.expeditionSector = null;
        state.expeditionContext = null;
        state.returnRoute = null;
        state.returnLabel = null;
        state.expeditionReturnSynced = false;
        state.setupDrawerOpen = false;
        state.initialExplorerHp = null;
        state.initialWeaponSnapshot = null;
        state.initialInventorySnapshot = null;
        state.initialArmorSnapshot = undefined;
        state.initialArmorClass = null;
        state.usableInventory = [];
        state.exchangeSeq = 0;
        state.creature = null;
        state.profile = null;
        state.encounter = null;
        state.monsters = [];
        state.log = [];
        state.error = "";
        clearPersistedCombatState(closingMode, closingCharId);

        if (resolvedNavTarget) {
          document.body.classList.remove("is-combat-active");
          ctx.audio?.playSfx("panel_shift");
          if (typeof ctx.navigate === "function") {
            ctx.navigate(resolvedNavTarget);
          } else {
            window.location.hash = resolvedNavTarget;
          }
          return;
        }
        state.explorer = cloneExplorerSheet(
          ctx.getActiveCharacter ? ctx.getActiveCharacter() : null
        );
        ensureSelectedWeapon();
        await refreshWorkshopCreations();
        renderCreatureSelect();
      } catch (err) {
        state.error = err.message || "Failed to close combat encounter.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    /* --- Wire Setup Controls --- */
    explorerSelectEl.addEventListener("change", async () => {
      if (ctx.setActiveCharacter) {
        await ctx.setActiveCharacter(explorerSelectEl.value);
      }
    });

    creatureSelectEl.addEventListener("change", () => {
      state.selectedCreatureSlug = creatureSelectEl.value;
      renderSetupState();
    });

    wildCheckboxEl.addEventListener("change", () => {
      state.wild = wildCheckboxEl.checked;
    });

    startBtnEl.addEventListener("click", () => {
      startNewCombat(state.selectedCreatureSlug, state.wild);
    });

    if (ctx.onActiveCharacterChange) {
      activeUnsubscribe = ctx.onActiveCharacterChange((sheet) => {
        renderExplorerSelect();
        const nextId = sheet ? sheet.id : null;
        if (!state.active) {
          if (isPlayMode() && nextId && restorePersistedCombatState("play", nextId)) {
            state.switchedExplorerWarning = "";
            renderCreatureSelect();
            renderAll();
            syncExplorerHudQuietly();
            if (state.outcome === "defeat") {
              showToast("Resumed defeated combat — stabilize or evacuate to Haven.", "danger", 3600);
            } else {
              showToast(`Resumed active combat (Round ${state.meleeRound})`, "gold", 3000);
            }
            return;
          }
          state.switchedExplorerWarning = "";
          state.explorer = cloneExplorerSheet(sheet);
          state.combatModifiers = null;
          state.selectedWeaponId = null;
          state.selectedPhysicalPowerName = "";
          state.selectedMutationName = "";
          ensureSelectedWeapon();
          ensureSelectedPhysicalPower();
          ensureSelectedMutation();
          if (isPlayMode()) {
            renderPlayEmptyState();
          }
          return;
        }
        if (
          isPlayMode() &&
          ((state.initialCharId && nextId !== state.initialCharId) ||
            (!state.initialCharId && nextId !== null))
        ) {
          persistCombatState();
          if (nextId && restorePersistedCombatState("play", nextId)) {
            state.switchedExplorerWarning = "";
            renderCreatureSelect();
            renderAll();
            syncExplorerHudQuietly();
            if (state.outcome === "defeat") {
              showToast("Resumed defeated combat — stabilize or evacuate to Haven.", "danger", 3600);
            } else {
              showToast(`Resumed active combat (Round ${state.meleeRound})`, "gold", 3000);
            }
            return;
          }
          resetCombatState();
          state.active = false;
          state.initialCharId = null;
          state.switchedExplorerWarning = "";
          state.fromExpedition = false;
          state.expeditionSector = null;
          state.expeditionContext = null;
          state.returnRoute = null;
          state.returnLabel = null;
          state.expeditionReturnSynced = false;
          state.creature = null;
          state.profile = null;
          state.encounter = null;
          state.monsters = [];
          state.log = [];
          state.explorer = cloneExplorerSheet(sheet);
          state.combatModifiers = null;
          state.selectedWeaponId = null;
          state.selectedPhysicalPowerName = "";
          state.selectedMutationName = "";
          ensureSelectedWeapon();
          ensureSelectedPhysicalPower();
          ensureSelectedMutation();
          document.body.classList.remove("is-combat-active");
          renderAll();
          return;
        }
        if (state.initialCharId && nextId !== state.initialCharId) {
          state.switchedExplorerWarning = `Combat is locked to ${state.explorer?.name || "this explorer"}. End or Flee this fight before switching explorers.`;
          renderBanner();
          return;
        }
        if (!state.initialCharId && nextId !== null) {
          state.switchedExplorerWarning = `Combat is locked to ${state.explorer?.name || "Manual Explorer"}. End or Flee this fight before switching explorers.`;
          renderBanner();
          return;
        }
        state.switchedExplorerWarning = "";
        if (sheet && state.initialCharId && nextId === state.initialCharId) {
          const preservedHp = state.explorer?.current_hp;
          const preservedWeapons = state.explorer?.equipped_weapons;
          const preservedInventory = state.explorer?.inventory;
          const preservedArmor = state.explorer?.equipped_armor;
          const preservedShield = state.explorer?.equipped_shield;
          const preservedAc = state.explorer?.armor_class;
          const refreshed = cloneExplorerSheet(sheet);
          if (preservedHp !== undefined && preservedHp !== null) {
            refreshed.current_hp = preservedHp;
          }
          if (Array.isArray(preservedWeapons)) {
            refreshed.equipped_weapons = preservedWeapons;
          }
          if (Array.isArray(preservedInventory)) {
            refreshed.inventory = preservedInventory;
          }
          if (preservedArmor !== undefined) {
            refreshed.equipped_armor = preservedArmor;
          }
          if (preservedShield !== undefined) {
            refreshed.equipped_shield = preservedShield;
          }
          if (preservedAc !== undefined && preservedAc !== null) {
            refreshed.armor_class = preservedAc;
          }
          state.explorer = refreshed;
          ensureSelectedWeapon();
          ensureSelectedPhysicalPower();
          ensureSelectedMutation();
          renderExplorerPanel();
          renderActionBar();
        }
        renderBanner();
      });
    }

    /* --- Load creatures & Workshop creations, then consume any pending launch handoff --- */
    renderExplorerSelect();

    const loadTasks = [refreshWorkshopCreations()];
    if (!cachedCreatures) {
      loadTasks.push(
        apiJson("/api/creatures")
          .then((list) => {
            cachedCreatures = Array.isArray(list)
              ? [...list].sort((a, b) => a.name.localeCompare(b.name))
              : [];
          })
          .catch((err) => {
            state.error = err.message || "Failed to load creatures.";
            cachedCreatures = [];
          })
      );
    }
    await Promise.all(loadTasks);

    state.creatures = cachedCreatures || [];
    const pending = ctx.consumePendingCombat ? ctx.consumePendingCombat() : null;
    const storedExpeditionCtx = pending?.fromExpedition ? consumeStoredExpeditionContext() : null;
    const activeSheetAtMount = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
    let resumedExistingCombat = false;
    let resolvedPendingEncounterKey = "";
    let resolvedPendingExpCtx = null;
    let resolvedPendingMode = state.combatMode;

    if (pending && pending.creatureSlug) {
      resolvedPendingMode =
        pending.mode || (pending.fromExpedition ? "play" : state.combatMode);
      resolvedPendingExpCtx =
        pending.expeditionContext ||
        storedExpeditionCtx ||
        (pending.fromExpedition
          ? buildExpeditionContextFromSheet(activeSheetAtMount, pending.expeditionSector)
          : null);
      const pendingSector =
        resolvedPendingExpCtx?.sector_name ||
        pending.expeditionSector ||
        activeSheetAtMount?.expedition_state?.sector_name ||
        "";
      const pendingQ =
        resolvedPendingExpCtx?.q !== undefined && resolvedPendingExpCtx?.q !== null
          ? resolvedPendingExpCtx.q
          : activeSheetAtMount?.expedition_state?.current_q;
      const pendingR =
        resolvedPendingExpCtx?.r !== undefined && resolvedPendingExpCtx?.r !== null
          ? resolvedPendingExpCtx.r
          : activeSheetAtMount?.expedition_state?.current_r;
      resolvedPendingEncounterKey =
        pending.encounterKey ||
        buildCombatEncounterKey({
          charId: activeSheetAtMount?.id || "",
          expeditionId: resolvedPendingExpCtx?.expedition_id || "",
          encounterId: resolvedPendingExpCtx?.encounter_id || "",
          sectorName: pendingSector,
          q: pendingQ,
          r: pendingR,
          creatureSlug: pending.creatureSlug,
          encounterType: resolvedPendingExpCtx?.encounter_type || "",
        });

      const existingPlaySnap =
        resolvedPendingMode !== "referee"
          ? getActivePlayCombatSnapshot({
              charId: activeSheetAtMount?.id || null,
              expeditionId: resolvedPendingExpCtx?.expedition_id || "",
              encounterId: resolvedPendingExpCtx?.encounter_id || "",
              encounterKey: resolvedPendingEncounterKey,
              sectorName: pendingSector,
              q: pendingQ,
              r: pendingR,
              creatureSlug: pending.creatureSlug,
            })
          : null;
      const matchesExistingPlay =
        existingPlaySnap &&
        doesPlayCombatSnapshotMatch(existingPlaySnap, {
          charId: activeSheetAtMount?.id || null,
          expeditionId: resolvedPendingExpCtx?.expedition_id || "",
          encounterId: resolvedPendingExpCtx?.encounter_id || "",
          encounterKey: resolvedPendingEncounterKey,
          sectorName: pendingSector,
          q: pendingQ,
          r: pendingR,
          creatureSlug: pending.creatureSlug,
        });

      if (matchesExistingPlay && restorePersistedCombatState("play", activeSheetAtMount?.id || null)) {
        resumedExistingCombat = true;
        if (!state.encounterKey && resolvedPendingEncounterKey) {
          state.encounterKey = resolvedPendingEncounterKey;
        }
        if (pending.returnRoute) {
          state.returnRoute = pending.returnRoute;
        }
        if (pending.returnLabel) {
          state.returnLabel = pending.returnLabel;
        }
        syncExplorerHudQuietly();
        if (state.outcome === "defeat") {
          showToast("Resumed defeated combat — stabilize or evacuate to Haven.", "danger", 3600);
        } else {
          showToast(`Resumed active combat (Round ${state.meleeRound})`, "gold", 3000);
        }
      } else {
        clearPersistedCombatState(resolvedPendingMode, activeSheetAtMount?.id || null);
        state.selectedCreatureSlug = pending.creatureSlug;
        state.wild = Boolean(pending.wild);
        state.combatMode = resolvedPendingMode;
      }
    } else {
      const targetRestoreMode =
        state.combatMode === "referee" ? "referee" : "play";
      if (!restorePersistedCombatState(targetRestoreMode, activeSheetAtMount?.id || null)) {
        if (state.creatures.length > 0) {
          state.selectedCreatureSlug = state.creatures[0].slug;
        } else if (state.workshopCreations.length > 0) {
          state.selectedCreatureSlug = state.workshopCreations[0].slug;
        }
      } else if (targetRestoreMode === "play") {
        syncExplorerHudQuietly();
        if (state.outcome === "defeat") {
          showToast("Resumed defeated combat — stabilize or evacuate to Haven.", "danger", 3600);
        }
      }
    }

    renderCreatureSelect();
    renderAll();

    if (pending && pending.creatureSlug && !resumedExistingCombat) {
      await startNewCombat(
        pending.creatureSlug,
        Boolean(pending.wild),
        pending.individuals || null,
        {
          fromExpedition: Boolean(pending.fromExpedition),
          expeditionSector:
            pending.expeditionSector || resolvedPendingExpCtx?.sector_name || null,
          expeditionContext: resolvedPendingExpCtx || null,
          combatMode: resolvedPendingMode,
          returnRoute: pending.returnRoute || (pending.fromExpedition ? "#wasteland" : null),
          returnLabel:
            pending.returnLabel || (pending.fromExpedition ? "Return to Wasteland" : null),
          encounterKey: resolvedPendingEncounterKey,
        }
      );
    }
  },
};
