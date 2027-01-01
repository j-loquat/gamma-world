/**
 * Pure combat helpers, UI micro-builders, and snapshot serializers.
 *
 * Strictly zero-CDN, zero-innerHTML Safe-DOM module matching 1978 Gamma World
 * styling. Compatible with both real browsers and `tests/frontend_regression.mjs`.
 */

import {
  getCompanionCurrentHp,
  getCompanionDegradationTier,
  getCompanionMaxHp,
  isCompanionDestroyed,
  isUnidentifiedRelicName,
  resolveCompanionPortraitUrl,
} from "/web/js/ui_shared.js?v=20";
import {
  COMBAT_EXPEDITION_CTX_KEY,
  buildCombatEncounterKey,
} from "/web/js/combat_storage.js?v=20";
import { normalizeTacticalState } from "/web/js/modules/combat_arena_ui.js?v=20";

export const STAGE_ROMAN = { 1: "I", 2: "II", 3: "III", 4: "IV", 5: "V" };

export const TERRAIN_SCENE_FALLBACK = {
  clear: "/assets/images/scenes/terrain-clear.webp",
  forest: "/assets/images/scenes/terrain-forest.webp",
  mountains: "/assets/images/scenes/terrain-mountains.webp",
  desert: "/assets/images/scenes/terrain-desert.webp",
  water_areas: "/assets/images/scenes/terrain-water_areas.webp",
  ruins: "/assets/images/scenes/terrain-ruins.webp",
  radioactive_zones: "/assets/images/scenes/terrain-radioactive_zones.webp",
};

export const RANGED_WEAPON_CATS = new Set([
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

export function isRangedWeaponClient(weapon) {
  if (!weapon || typeof weapon !== "object") return false;
  if (weapon.is_ranged) return true;
  const cat = String(weapon.category || weapon.weapon_category || "").trim().toLowerCase();
  if (RANGED_WEAPON_CATS.has(cat)) return true;
  const name = String(weapon.name || "").trim().toLowerCase();
  return ["bow", "crossbow", "pistol", "rifle", "blaster", "grenade", "gun", "laser", "sling", "dart"].some(
    (tok) => name.includes(tok)
  );
}

export function formatCombatWeatherBadge(weather) {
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

export function consumeStoredExpeditionContext() {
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

export function buildExpeditionContextFromSheet(sheet, fallbackSector = null) {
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

export function resolvePackFallbackKind(item) {
  const actionType = getPackActionType(item);
  if (actionType === "heal" || actionType === "cure" || actionType === "buff") return "medical";
  if (actionType === "equip_armor" || actionType === "defensive") return "armor";
  if (actionType === "reload") return "energy";
  if (actionType === "equip_weapon" || actionType === "throw" || actionType === "throw_aoe") return "weapon";
  return "gear";
}

export function formatStageRoman(stage) {
  const num = Number(stage);
  return STAGE_ROMAN[num] || String(stage || "I");
}

export const FALLBACK_WEAPON = {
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

export const UNARMED_FALLBACK_WEAPON = {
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

export const WEAPON_FATIGUE_START_ROUND = {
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

export function deepClone(value) {
  if (typeof structuredClone === "function") {
    return structuredClone(value);
  }
  return JSON.parse(JSON.stringify(value));
}

export function computeWeaponFatiguePenalty(weapon, fatigueRound, effectivePs, ignoreFatigue = false) {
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

export function resolveWeaponIconUrl(weapon) {
  if (!weapon) return "/assets/images/items/club.webp";
  if (weapon.image_url) return weapon.image_url;
  if (weapon.id === "improvised-club") return "/assets/images/items/club.webp";
  return `/assets/images/items/${weapon.id}.webp`;
}

export function resolvePackIconUrl(item) {
  if (item && item.image_url) return item.image_url;
  if (item && item.weapon && item.weapon.image_url) return item.weapon.image_url;
  if (item && item.catalog_id) return `/assets/images/items/${item.catalog_id}.webp`;
  return "/assets/images/items/club.webp";
}

export function buildItemIcon(elFn, src, alt, className = "item-icon item-icon-sm") {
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

export function createManualExplorer() {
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

export function cloneExplorerSheet(sheet) {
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

export function buildHpBar(el, current, max) {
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

export function buildShieldBar(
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

export function buildForceFieldBar(el, currentHp, maxHp) {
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

export function buildAbsorptionBar(el, currentHp, maxHp) {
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

export function buildLeechedBar(el, currentHp, maxHp) {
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

export function buildEnemyEnergyScreenBar(el, currentHp, maxHp) {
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

export function hasMediKitInInventory(explorer) {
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

export function countStimDosesInInventory(explorer) {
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

export function syncUsableInventoryWithPack(usableList, packInventory) {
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

export function buildCompanionCombatStrip(el, comp) {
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

export function makeStatPill(el, label, value) {
  return el(
    "span",
    { className: "char-mod-pill" },
    el("span", { className: "char-mod-label" }, label),
    el("strong", { className: "char-mod-val" }, String(value))
  );
}

export function getPackActionType(item) {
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

export function getPackActionLabel(actionType) {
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

export function isSelfTargetedMentalPower(power) {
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

export function isEscalatingMentalPower(power) {
  if (!power) return false;
  if (Number(power.rule?.escalating_max_dice || 0) > 1) return true;
  const lower = String(power.name || "").toLowerCase();
  return lower.includes("cryokinesis") || lower.includes("pyrokinesis");
}

export function getMentalButtonLabel(power, { paralyzed, incapacitated, used, blastRecharging }) {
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

export function badgeClassFromTone(tone) {
  const t = String(tone || "").toLowerCase();
  if (t === "danger") return "badge badge-danger";
  if (t === "warn") return "badge badge-warn";
  if (t === "ok" || t === "heal") return "badge badge-ok";
  if (t === "barrier" || t === "info") return "badge badge-barrier";
  if (t === "muted") return "badge badge-muted";
  return "badge badge-gold";
}

export function inferToneFromText(line) {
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

export function formatSingleAttackLabel(attack, fallbackMs) {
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

export function formatAttackRoutineSummary(profile) {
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

export function formatImmunityLabel(tag) {
  const cleaned = String(tag || "").trim();
  if (!cleaned) return "";
  return `Immune: ${cleaned.charAt(0).toUpperCase()}${cleaned.slice(1)}`;
}

export function collectMonsterTraits(profile) {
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

/**
 * Locate an unidentified relic drop inside the explorer's inventory.
 */
export function findAftermathRelicIndex(explorer, af) {
  const inv = Array.isArray(explorer?.inventory) ? explorer.inventory : [];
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
      (it) =>
        it &&
        Number(it.quantity ?? 1) > 0 &&
        String(it.name || "").trim().toLowerCase() === relicName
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

/**
 * Return default per-encounter combat state fields used when resetting the arena.
 */
export function buildResetCombatFields() {
  return {
    robotClearance: null,
    stoodDownByClearance: false,
    openingAmbushPending: false,
    outcome: null,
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
    switchedExplorerWarning: "",
    fatigueRound: 1,
    selectedPhysicalPowerName: "",
    selectedMutationName: "",
    companionRobot: null,
    companionMedicalPatchUsed: false,
    aftermath: null,
    combatId: null,
    encounterKey: "",
    claimingAftermath: false,
    aftermathClaimed: false,
    aftermathBonusBusy: false,
    aftermathRolledBonuses: [],
    aftermathRelicExamined: false,
    aftermathExaminedName: "",
    flashExplorer: false,
    flashMonsterIndices: new Set(),
    sceneBannerSignature: "",
    tactical: normalizeTacticalState(null, null),
    vehicleContext: null,
    vehicleShieldHp: 0,
    isHavenSiege: false,
    siegeReturnSynced: false,
    isRobot: false,
    hijackEligible: false,
    operationalMode: null,
    securityStage: null,
    hijackCooldown: 0,
    hijackRecruitChecked: false,
    pendingFloatChips: [],
  };
}

/**
 * Serialize active combat state into a mode-scoped persistence snapshot.
 */
export function buildCombatSnapshot(state, targetMode, computedEncounterKey) {
  return {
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
    vehicleContext: state.vehicleContext ? deepClone(state.vehicleContext) : null,
    vehicleShieldHp: Math.max(0, Number(state.vehicleShieldHp || 0)),
    isHavenSiege: Boolean(state.isHavenSiege),
    siegeReturnSynced: Boolean(state.siegeReturnSynced),
    isRobot: Boolean(state.isRobot),
    hijackEligible: Boolean(state.hijackEligible),
    operationalMode: state.operationalMode || null,
    securityStage:
      state.securityStage !== undefined && state.securityStage !== null
        ? Number(state.securityStage)
        : null,
    hijackCooldown: Math.max(0, Number(state.hijackCooldown || 0)),
    hijackRecruitChecked: Boolean(state.hijackRecruitChecked),
    log: Array.isArray(state.log) ? state.log : [],
  };
}

/**
 * Normalize a persisted combat snapshot back into live arena state fields.
 */
export function extractRestoredCombatFields(snap, targetMode) {
  const fromExpedition = Boolean(snap.fromExpedition);
  const expeditionSector = snap.expeditionSector ? String(snap.expeditionSector) : null;
  const expeditionContext =
    snap.expeditionContext && typeof snap.expeditionContext === "object"
      ? { ...snap.expeditionContext }
      : fromExpedition
        ? buildExpeditionContextFromSheet(snap.explorer, snap.expeditionSector)
        : null;
  const initialCharId = snap.initialCharId || snap.explorer?.id || null;
  const selectedCreatureSlug = snap.selectedCreatureSlug || snap.creature.slug || "";
  const encounterKey =
    String(snap.encounterKey || "") ||
    buildCombatEncounterKey({
      charId: initialCharId || "",
      expeditionId: expeditionContext?.expedition_id || "",
      encounterId: expeditionContext?.encounter_id || "",
      sectorName: expeditionContext?.sector_name || expeditionSector || "",
      q: expeditionContext?.q,
      r: expeditionContext?.r,
      creatureSlug: selectedCreatureSlug,
      encounterType: expeditionContext?.encounter_type || "",
    });

  return {
    active: true,
    combatMode: targetMode,
    combatId: snap.combatId || null,
    encounterKey,
    selectedCreatureSlug,
    wild: Boolean(snap.wild),
    autoCounterAttack:
      snap.autoCounterAttack !== undefined ? Boolean(snap.autoCounterAttack) : true,
    checkArtifactCondition: Boolean(snap.checkArtifactCondition),
    robotClearance: snap.robotClearance || null,
    stoodDownByClearance: Boolean(snap.stoodDownByClearance),
    openingAmbushPending: Boolean(snap.openingAmbushPending),
    outcome: snap.outcome || null,
    explorerDefeated: Boolean(snap.explorerDefeated),
    explorerParalyzed: Boolean(snap.explorerParalyzed),
    paralysisTurnsRemaining: Number(snap.paralysisTurnsRemaining || 0),
    stimDoseActive: Boolean(snap.stimDoseActive),
    forceFieldHp: Number(snap.forceFieldHp || 0),
    forceFieldMaxHp: Number(snap.forceFieldMaxHp || 0),
    lastMentalBlastRound:
      snap.lastMentalBlastRound !== undefined ? snap.lastMentalBlastRound : null,
    combatModifiers: snap.combatModifiers || null,
    usedPowers: Array.isArray(snap.usedPowers) ? [...snap.usedPowers] : [],
    absorptionHp: Number(snap.absorptionHp || 0),
    absorptionMaxHp: Number(snap.absorptionMaxHp || 0),
    leechedHp: Number(snap.leechedHp || 0),
    leechedMaxHp: Number(snap.leechedMaxHp || 0),
    incapacitatedTurns: Number(snap.incapacitatedTurns || 0),
    bleeding: Boolean(snap.bleeding),
    cryoPyroStreak: Math.max(1, Number(snap.cryoPyroStreak || 1)),
    lastStreakPower: snap.lastStreakPower || null,
    mindBoosterActive: Boolean(snap.mindBoosterActive),
    mindBoosterBonus: Number(snap.mindBoosterBonus || 0),
    painReducerActive: Boolean(snap.painReducerActive),
    antiRadActive: Boolean(snap.antiRadActive),
    energyCloakActive: Boolean(snap.energyCloakActive),
    evasionTurns: Number(snap.evasionTurns || 0),
    evasionPenalty: Number(snap.evasionPenalty || 0),
    evasionSource: String(snap.evasionSource || ""),
    acBuffBonus: Number(snap.acBuffBonus || 0),
    acBuffTurns: Number(snap.acBuffTurns || 0),
    lightWaveActive: Boolean(snap.lightWaveActive),
    willForceActive: Boolean(snap.willForceActive),
    mentalPhysicalDoubleActive: Boolean(snap.mentalPhysicalDoubleActive),
    initialCharId,
    initialExplorerHp:
      snap.initialExplorerHp !== undefined ? snap.initialExplorerHp : null,
    initialWeaponSnapshot: Array.isArray(snap.initialWeaponSnapshot)
      ? snap.initialWeaponSnapshot
      : null,
    initialInventorySnapshot: Array.isArray(snap.initialInventorySnapshot)
      ? snap.initialInventorySnapshot
      : null,
    initialArmorSnapshot:
      "initialArmorSnapshot" in snap ? snap.initialArmorSnapshot : undefined,
    initialArmorClass:
      snap.initialArmorClass !== undefined ? snap.initialArmorClass : null,
    meleeRound: Math.max(1, Number(snap.meleeRound || 1)),
    fatigueRound: Math.max(1, Number(snap.fatigueRound || 1)),
    exchangeSeq: Number(snap.exchangeSeq || 0),
    creature: snap.creature,
    profile: snap.profile,
    encounter: snap.encounter || null,
    totalInitialCount: Number(snap.totalInitialCount || snap.monsters.length || 0),
    initiative: snap.initiative || null,
    monsters: snap.monsters.map((m) => ({
      ...m,
      stunned_turns: Number(m.stunned_turns || 0),
      tear_gas_turns: Number(m.tear_gas_turns || 0),
      energy_screen_hp: Number(m.energy_screen_hp || 0),
      energy_screen_max_hp: Number(m.energy_screen_max_hp || 0),
    })),
    targetIndex: snap.targetIndex !== undefined ? snap.targetIndex : null,
    explorer: cloneExplorerSheet(snap.explorer),
    companionRobot: snap.companionRobot ? deepClone(snap.companionRobot) : null,
    companionMedicalPatchUsed: Boolean(snap.companionMedicalPatchUsed),
    usableInventory: Array.isArray(snap.usableInventory) ? snap.usableInventory : [],
    selectedWeaponId: snap.selectedWeaponId || null,
    selectedPhysicalPowerName: snap.selectedPhysicalPowerName || "",
    selectedMutationName: snap.selectedMutationName || "",
    abilitiesOpen: Boolean(snap.abilitiesOpen),
    aftermath: snap.aftermath || null,
    aftermathClaimed: Boolean(snap.aftermathClaimed || snap.aftermath),
    claimingAftermath: false,
    aftermathRolledBonuses: Array.isArray(snap.aftermathRolledBonuses)
      ? [...snap.aftermathRolledBonuses]
      : [],
    aftermathRelicExamined: Boolean(snap.aftermathRelicExamined),
    aftermathExaminedName: String(snap.aftermathExaminedName || ""),
    fromExpedition,
    expeditionSector,
    expeditionContext,
    returnRoute: snap.returnRoute || (fromExpedition ? "#wasteland" : null),
    returnLabel: snap.returnLabel || (fromExpedition ? "Return to Wasteland" : null),
    expeditionReturnSynced: Boolean(snap.expeditionReturnSynced),
    tactical: normalizeTacticalState(snap.tactical || null, expeditionContext),
    vehicleContext:
      snap.vehicleContext && typeof snap.vehicleContext === "object"
        ? deepClone(snap.vehicleContext)
        : null,
    vehicleShieldHp: Math.max(
      0,
      Number(snap.vehicleShieldHp ?? snap.vehicleContext?.shield_hp ?? 0)
    ),
    isHavenSiege: Boolean(snap.isHavenSiege || expeditionContext?.is_haven_siege),
    siegeReturnSynced: Boolean(snap.siegeReturnSynced),
    isRobot: Boolean(snap.isRobot),
    hijackEligible: Boolean(snap.hijackEligible),
    operationalMode: snap.operationalMode || null,
    securityStage:
      snap.securityStage !== undefined && snap.securityStage !== null
        ? Number(snap.securityStage)
        : null,
    hijackCooldown: Math.max(0, Number(snap.hijackCooldown || 0)),
    hijackRecruitChecked: Boolean(snap.hijackRecruitChecked),
    log: Array.isArray(snap.log) ? [...snap.log] : [],
  };
}

/**
 * Build a character revert patch when discarding an unclaimed combat encounter.
 */
export function buildEndCombatRevertPatch(state) {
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
  return revertPatch;
}
