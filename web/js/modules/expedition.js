/**
 * Wasteland Expedition 2.0 — Living 1978 Gamma World Hex Crawl, Illustrated Scenes,
 * Weird Wasteland Vignettes, Signature Mutation Choices, Inline Field Relic Examination,
 * Tabbed Field Pack & Journal Drawer, and Seamless Haven & Combat Integration.
 *
 * Safe DOM rendering only (zero innerHTML, SVG via createElementNS, never pass null to .append()).
 */

import {
  buildActiveGoalTracker,
  buildAllianceMedallion,
  buildItemIcon,
  clearEl,
  countUnidentifiedRelics,
  el,
  getActiveCompanion,
  getCompanionCurrentHp,
  getCompanionMaxHp,
  getInitials,
  isExplorerFallen,
  isUnidentifiedRelicName,
  parseConditionFromNotes,
  renderSceneBanner,
  renderStatusPill,
  resolveCompanionPortraitUrl,
  showToast,
} from "/web/js/ui_shared.js?v=20";
import { openFieldArtifactExaminerModal } from "/web/js/modules/artifact_lab.js?v=20";
import {
  buildCombatEncounterKey,
  getActivePlayCombatSnapshot,
  isPlayCombatDefeatPendingSync,
} from "/web/js/modules/combat.js?v=20";
import { renderVaultDelvePanel } from "/web/js/modules/vault_delve.js?v=20";
import { openVaultHackTerminalModal } from "/web/js/modules/crt_console.js?v=20";
import {
  countTrailRationsFromInventory,
  fetchLogisticsStatus,
  renderLogisticsReloadPanel,
} from "/web/js/modules/logistics_ui.js?v=20";
import { renderExpeditionConvoyBar } from "/web/js/modules/motor_pool_ui.js?v=20";
import { renderFieldGearConsole } from "/web/js/modules/field_gear_ui.js?v=20";

const SVG_NS = "http://www.w3.org/2000/svg";
const MAP_WIDTH = 560;
const MAP_HEIGHT = 490;
const MAP_CENTER_X = 280;
const MAP_CENTER_Y = 245;
const HEX_SIZE = 38;
const COMBAT_EXPEDITION_CTX_KEY = "gw_combat_expedition_ctx_v1";

const WATCH_LABELS = {
  1: "Dawn",
  2: "Morning",
  3: "Midday",
  4: "Afternoon",
  5: "Dusk",
  6: "Night",
};

const WATCH_SLUGS = {
  1: "dawn",
  2: "morning",
  3: "midday",
  4: "afternoon",
  5: "dusk",
  6: "night",
};

const TERRAIN_META = {
  clear: { label: "Clear Plains", short: "Plains", scene: "/assets/images/scenes/terrain-clear.webp" },
  forest: { label: "Mutated Forest", short: "Forest", scene: "/assets/images/scenes/terrain-forest.webp" },
  mountains: { label: "Crag Mountains", short: "Mountains", scene: "/assets/images/scenes/terrain-mountains.webp" },
  desert: { label: "Alkali Desert", short: "Desert", scene: "/assets/images/scenes/terrain-desert.webp" },
  water_areas: { label: "Brackish Marsh", short: "Water", scene: "/assets/images/scenes/terrain-water_areas.webp" },
  ruins: { label: "Ancient Ruins", short: "Ruins", scene: "/assets/images/scenes/terrain-ruins.webp" },
  radioactive_zones: { label: "Radioactive Zone", short: "Rad Zone", scene: "/assets/images/scenes/terrain-radioactive_zones.webp" },
};

const POI_META = {
  settlement: { glyph: "★", label: "Haven Outpost", scene: "/assets/images/scenes/poi-settlement.webp" },
  ruin_cache: { glyph: "❖", label: "Ruins Cache", scene: "/assets/images/scenes/terrain-ruins.webp" },
  alliance_outpost: { glyph: "⚑", label: "Cryptic Alliance", scene: "/assets/images/scenes/poi-alliance-outpost.webp" },
  rad_hotspot: { glyph: "☢", label: "Rad Hotspot", scene: "/assets/images/scenes/terrain-radioactive_zones.webp" },
  medical_bunker: { glyph: "✚", label: "Medical Bunker", scene: "/assets/images/scenes/poi-medical-bunker.webp" },
  vault_objective: { glyph: "♛", label: "Vault Objective", scene: "/assets/images/scenes/poi-vault.webp" },
  distress_beacon: { glyph: "🆘", label: "SOS Distress Beacon", tone: "danger", scene: "/assets/images/scenes/scene-homecoming-evac.webp" },
};

const FRONTIER_QUICK_SECTORS = [
  "Sector 7: The Shattered Spire",
  "Bramble Verge",
  "Mech-Land Fringe 44",
];

const SECTOR_DIFFICULTY_BY_NAME = {
  "sector 7: the shattered spire": "Frontier",
  "bramble verge": "Frontier",
  "mech-land fringe 44": "Frontier",
  "rustbelt deadlands": "Hazardous",
  "old metro floodplain": "Hazardous",
  "cinder ridge sector": "Hazardous",
  "glass crater basin": "Deadzone",
  "starport omega deadzone": "Deadzone",
};

const BLOCKING_ENCOUNTER_TYPES = new Set([
  "encounter",
  "ambush",
  "robot",
  "alliance",
  "rescue_beacon",
]);

function isExplorerInStasis(sheet) {
  const hazards = Array.isArray(sheet?.active_hazards) ? sheet.active_hazards : [];
  return hazards.some(
    (h) => h && String(h.kind || "").trim().toLowerCase() === "stasis"
  );
}

let cachedOutfitterLookup = null;

function normalizeItemKey(raw) {
  return String(raw || "")
    .replace(/\s*\([^)]*\)/g, "")
    .trim()
    .toLowerCase();
}

function slugifyItemKey(raw) {
  return normalizeItemKey(raw)
    .replace(/['’]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

async function ensureOutfitterLookup(apiJson) {
  if (cachedOutfitterLookup) return cachedOutfitterLookup;
  try {
    const data = await apiJson("/api/combat/outfitter");
    const weaponKeys = new Set();
    const armorKeys = new Set(["armor"]);
    for (const group of ["primitive_weapons", "artifact_weapons"]) {
      for (const item of data?.[group] || []) {
        if (item.id) weaponKeys.add(String(item.id).toLowerCase());
        if (item.name) {
          weaponKeys.add(normalizeItemKey(item.name));
          weaponKeys.add(slugifyItemKey(item.name));
        }
      }
    }
    for (const group of ["primitive_armors", "artifact_armors"]) {
      for (const item of data?.[group] || []) {
        if (item.id) armorKeys.add(String(item.id).toLowerCase());
        if (item.name) {
          armorKeys.add(normalizeItemKey(item.name));
          armorKeys.add(slugifyItemKey(item.name));
        }
      }
    }
    cachedOutfitterLookup = { weaponKeys, armorKeys };
  } catch {
    cachedOutfitterLookup = { weaponKeys: new Set(), armorKeys: new Set(["armor"]) };
  }
  return cachedOutfitterLookup;
}

function isRelicInventorySlot(item) {
  if (!item || typeof item !== "object") return false;
  if (Number(item.quantity ?? 1) <= 0) return false;
  if (isUnidentifiedRelicName(item.name)) return true;
  return String(item.notes || "").toLowerCase().includes("examine in artifact lab");
}

function classifyPackItem(item, lookup) {
  const name = String(item?.name || "");
  const lower = name.trim().toLowerCase();
  const baseKey = normalizeItemKey(name);
  const slugKey = slugifyItemKey(name);

  if (isRelicInventorySlot(item)) {
    return { kind: "relic", isRelic: true, equippable: false };
  }
  if (lower.includes("medi-kit") || lower.includes("medikit") || lower.includes("medical kit")) {
    return { kind: "medical", isMediKit: true, equippable: false };
  }
  if (lower.includes("cur-in")) {
    return { kind: "medical", isCurIn: true, equippable: false };
  }
  if (lower.includes("antidote")) {
    return { kind: "medical", isAntidote: true, equippable: false };
  }
  if (baseKey === "shield" || slugKey === "shield") {
    return { kind: "shield", equippable: true, equipKind: "shield" };
  }
  if (lookup?.weaponKeys && (lookup.weaponKeys.has(baseKey) || lookup.weaponKeys.has(slugKey))) {
    return { kind: "weapon", equippable: true, equipKind: "weapon" };
  }
  if (lookup?.armorKeys && (lookup.armorKeys.has(baseKey) || lookup.armorKeys.has(slugKey))) {
    return { kind: "armor", equippable: true, equipKind: "armor" };
  }
  const notesLower = String(item?.notes || "").toLowerCase();
  if (notesLower.includes("curiosity") || notesLower.includes("salvage")) {
    return { kind: "curiosity", equippable: false };
  }
  if (lower.includes("serum") || lower.includes("ration") || lower.includes("stim")) {
    return { kind: "supply", equippable: false };
  }
  return { kind: "gear", equippable: false };
}

function svgEl(tag, attrs = {}, ...children) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) {
      continue;
    }
    if (key === "className") {
      node.setAttribute("class", String(value));
    } else if (key === "dataset" && typeof value === "object") {
      for (const [dKey, dVal] of Object.entries(value)) {
        node.dataset[dKey] = String(dVal);
      }
    } else if (key.startsWith("on") && typeof value === "function") {
      node.addEventListener(key.slice(2).toLowerCase(), value);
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

function hexDistance(q1, r1, q2, r2) {
  return (
    Math.abs(q1 - q2) +
    Math.abs(q1 + r1 - q2 - r2) +
    Math.abs(r1 - r2)
  ) / 2;
}

function axialToPixel(q, r) {
  const x = MAP_CENTER_X + HEX_SIZE * Math.sqrt(3) * (q + r / 2);
  const y = MAP_CENTER_Y + HEX_SIZE * 1.5 * r;
  return { x, y };
}

function buildHexPoints(cx, cy, radius = HEX_SIZE - 1.5) {
  const pts = [];
  for (let i = 0; i < 6; i += 1) {
    const angleRad = ((60 * i - 30) * Math.PI) / 180;
    const px = cx + radius * Math.cos(angleRad);
    const py = cy + radius * Math.sin(angleRad);
    pts.push(`${px.toFixed(1)},${py.toFixed(1)}`);
  }
  return pts.join(" ");
}

function compassArrow(fromQ, fromR, toQ, toR) {
  const dq = toQ - fromQ;
  const dr = toR - fromR;
  if (dq === 1 && dr === 0) return "→ E";
  if (dq === -1 && dr === 0) return "← W";
  if (dq === 1 && dr === -1) return "↗ NE";
  if (dq === 0 && dr === -1) return "↖ NW";
  if (dq === 0 && dr === 1) return "↘ SE";
  if (dq === -1 && dr === 1) return "↙ SW";
  return "•";
}

function formatTerrainLabel(terrain) {
  const meta = TERRAIN_META[terrain];
  if (meta) return meta.label;
  return String(terrain || "wasteland")
    .replace(/_/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

function formatWatchLabel(watch, watchLabel) {
  if (watchLabel) return String(watchLabel);
  return WATCH_LABELS[Number(watch)] || "Dawn";
}

function resolveWatchMood(expedition) {
  const label = String(expedition?.watch_label || "").trim().toLowerCase();
  const num = Number(expedition?.watch || 2);
  if (label.includes("night") || num === 6) return "night";
  if (label.includes("dusk") || num === 5) return "dusk";
  if (label.includes("dawn") || num === 1) return "dawn";
  return "day";
}

function resolveDifficulty(expedition) {
  if (expedition?.difficulty) return String(expedition.difficulty);
  const key = String(expedition?.sector_name || "").trim().toLowerCase();
  return SECTOR_DIFFICULTY_BY_NAME[key] || "Frontier";
}

function difficultyTone(difficulty) {
  const d = String(difficulty || "Frontier").toLowerCase();
  if (d === "deadzone") return "danger";
  if (d === "hazardous") return "warn";
  return "ok";
}

function formatWeatherMechanicBadge(weather) {
  if (!weather) return null;
  const mods = weather.modifiers || {};
  const glyph = weather.glyph || "☀";
  const shortLabel = weather.label || "Clear Fallout Sky";
  const effects = [];
  let tone = "default";

  const evadeMod = Number(mods.evade_mod || 0);
  const stageMod = Number(mods.stage_override_mod || 0);
  const ambushDelta = Number(mods.ambush_delta || 0);
  const campMod = Number(mods.camp_heal_mod || 0);
  const shelterAdvised = Boolean(mods.shelter_advised);

  if (evadeMod > 0) {
    effects.push(`+${evadeMod} Evade`);
    tone = "ok";
  }
  if (stageMod > 0) {
    effects.push(`+${stageMod} Stage ID`);
    tone = "barrier";
  }
  if (ambushDelta >= 0.05) {
    effects.push(`+${Math.round(ambushDelta * 100)}% Ambush`);
    tone = "danger";
  } else if (ambushDelta > 0) {
    effects.push(`+${Math.round(ambushDelta * 100)}% Ambush`);
    tone = "warn";
  }
  if (campMod < 0) {
    effects.push(`${campMod} Wild Camp`);
    tone = "warn";
  } else if (shelterAdvised) {
    effects.push("-1 Wild Camp");
    tone = "warn";
  }

  const label =
    effects.length > 0
      ? `${glyph} ${shortLabel} · ${effects.join(", ")}`
      : `${glyph} ${shortLabel}`;

  return {
    label,
    tone,
    title: `${weather.atmosphere || ""} ${weather.hint || ""}`.trim(),
  };
}

function resolveSceneUrl(ev, curHex) {
  if (ev?.scene_image) return ev.scene_image;
  if (curHex?.scene_image) return curHex.scene_image;
  if (curHex?.poi && POI_META[curHex.poi]?.scene) return POI_META[curHex.poi].scene;
  const terrain = ev?.terrain || curHex?.terrain || "clear";
  return TERRAIN_META[terrain]?.scene || "/assets/images/scenes/terrain-clear.webp";
}

function companionHasFeature(comp, featureKey) {
  if (!comp) return false;
  const list = Array.isArray(comp.features) ? comp.features : [];
  return list.some((f) => {
    if (typeof f === "string") return f === featureKey;
    return f && (f.id === featureKey || f.key === featureKey || f.code === featureKey);
  });
}

function hasCurInDose(character) {
  if (!character || !Array.isArray(character.inventory)) return false;
  return character.inventory.some(
    (item) =>
      item &&
      Number(item.quantity ?? 0) > 0 &&
      String(item.name || "").trim().toLowerCase().includes("cur-in")
  );
}

function hasFieldAntidote(character) {
  if (!character || !Array.isArray(character.inventory)) return false;
  return character.inventory.some((item) => {
    if (!item || Number(item.quantity ?? 0) <= 0) return false;
    const lower = String(item.name || "").trim().toLowerCase();
    return lower === "field antidote" || lower === "antidote" || lower.includes("antidote");
  });
}

function getActiveVaultDelve(expedition) {
  const delve = expedition?.active_delve;
  if (!delve || typeof delve !== "object") return null;
  return delve.status === "in_progress" ? delve : null;
}

const DELVE_LOCK_MESSAGE =
  "Inside Ancient Vault delve — resolve the current room or withdraw to the surface before marching.";

function focusVaultDelveStage() {
  const run = () => {
    const stage = typeof document !== "undefined" ? document.getElementById("vault-delve-stage") : null;
    if (stage) {
      if (typeof stage.scrollIntoView === "function") {
        stage.scrollIntoView({ behavior: "smooth", block: "start" });
      }
      if (typeof stage.focus === "function") {
        stage.focus({ preventScroll: true });
      }
    }
  };
  if (typeof window !== "undefined" && typeof window.requestAnimationFrame === "function") {
    window.requestAnimationFrame(run);
  } else {
    setTimeout(run, 0);
  }
}

function getActiveCombatForHex(character, expedition, ev = null) {
  if (!character?.id || !expedition) return null;
  const activeDelve = getActiveVaultDelve(expedition);
  const guardian = activeDelve?.pending_guardian_combat || null;
  const targetEv = ev || expedition.pending_event || null;
  const creatureSlug =
    guardian?.creature_slug ||
    targetEv?.creature_slug ||
    targetEv?.encounter?.creature_slug ||
    "";
  const expeditionId = expedition.expedition_id || "";
  const encounterId = guardian?.encounter_id || targetEv?.id || "";
  const encounterType = guardian ? "encounter" : targetEv?.event_type || "";
  const encounterKey = buildCombatEncounterKey({
    charId: character.id,
    expeditionId,
    encounterId,
    sectorName: expedition.sector_name || "",
    q: expedition.current_q,
    r: expedition.current_r,
    creatureSlug,
    encounterType,
  });
  return getActivePlayCombatSnapshot({
    charId: character.id,
    expeditionId,
    encounterId,
    encounterKey,
    sectorName: expedition.sector_name || "",
    q: expedition.current_q,
    r: expedition.current_r,
    creatureSlug,
  });
}

function getLiveCombatHpInfo(character, activeCombat) {
  const maxHp = Math.max(1, Number(character?.max_hp ?? 1));
  const hasLiveCombatHp = Boolean(
    activeCombat &&
      activeCombat.explorer &&
      activeCombat.explorer.current_hp !== undefined &&
      activeCombat.explorer.current_hp !== null
  );
  const hp = hasLiveCombatHp
    ? Math.max(0, Number(activeCombat.explorer.current_hp))
    : Math.max(0, Number(character?.current_hp ?? 0));
  const defeatLocked = Boolean(activeCombat && isPlayCombatDefeatPendingSync(activeCombat));
  const round = activeCombat ? Math.max(1, Number(activeCombat.meleeRound || 1)) : 0;
  return { hp, maxHp, hasLiveCombatHp, defeatLocked, round };
}

function hasInventoryRelic(character, relicName) {
  const target = String(relicName || "").trim().toLowerCase();
  if (!target || !character || !Array.isArray(character.inventory)) {
    return false;
  }
  return character.inventory.some(
    (item) =>
      item &&
      Number(item.quantity ?? 0) > 0 &&
      String(item.name || "").trim().toLowerCase() === target
  );
}

function findRelicInventoryIndex(character, ev) {
  const inv = Array.isArray(character?.inventory) ? character.inventory : [];
  if (
    Number.isInteger(ev?.inventory_index) &&
    ev.inventory_index >= 0 &&
    ev.inventory_index < inv.length &&
    isRelicInventorySlot(inv[ev.inventory_index])
  ) {
    return ev.inventory_index;
  }
  const targetName = String(ev?.relic_name || "").trim().toLowerCase();
  if (targetName) {
    const exactIdx = inv.findIndex(
      (it) =>
        it &&
        Number(it.quantity ?? 0) > 0 &&
        String(it.name || "").trim().toLowerCase() === targetName
    );
    if (exactIdx >= 0) return exactIdx;
  }
  const firstIdx = inv.findIndex((it) => isRelicInventorySlot(it));
  return firstIdx >= 0 ? firstIdx : null;
}

function findFirstPoisonHazard(character) {
  const hazards = Array.isArray(character?.active_hazards)
    ? character.active_hazards
    : [];
  return (
    hazards.find(
      (h) => h && (h.kind === "poisoned" || h.kind === "paralytic_poison")
    ) || null
  );
}

function isEncounterBlocking(ev, expedition) {
  const target = ev || expedition?.pending_event || null;
  if (!target || target.resolved) return false;
  const kind = String(target.event_type || "").trim().toLowerCase();
  return (
    BLOCKING_ENCOUNTER_TYPES.has(kind) &&
    Array.isArray(target.choices) &&
    target.choices.length > 0
  );
}

function findCurrentHex(expedition) {
  if (!expedition || !Array.isArray(expedition.hexes)) return null;
  return (
    expedition.hexes.find(
      (h) =>
        Number(h.q) === Number(expedition.current_q) &&
        Number(h.r) === Number(expedition.current_r)
    ) || null
  );
}

function isStandingAtHavenHex(expedition) {
  if (!expedition) return false;
  const curHex = findCurrentHex(expedition);
  return (
    (Number(expedition.current_q ?? -1) === 0 && Number(expedition.current_r ?? -1) === 0) ||
    curHex?.poi === "settlement"
  );
}

function formatHexReadout(hex, expedition) {
  if (!hex) return "Hover any hex to inspect · Click a glowing adjacent hex to march (+1 Watch).";
  const dist = hexDistance(
    Number(expedition.current_q),
    Number(expedition.current_r),
    Number(hex.q),
    Number(hex.r)
  );
  const coord = `(${hex.q}, ${hex.r})`;
  const distText = dist === 0 ? "Here" : dist === 1 ? "1 hex away" : `${dist} hexes away`;
  if (!hex.scouted && !hex.visited) {
    return dist === 1
      ? `Uncharted Frontier ${coord} · ${distText} · Fog · Click to march (+1 Watch)`
      : `Uncharted Frontier ${coord} · ${distText} · Shrouded in fog`;
  }
  const landmark = hex.landmark_name || formatTerrainLabel(hex.terrain);
  const terrainName = formatTerrainLabel(hex.terrain);
  const poi = hex.poi ? POI_META[hex.poi] : null;
  const poiPart = poi
    ? ` · ${poi.glyph} ${hex.poi_label || poi.label}${hex.cleared ? " (Cleared)" : ""}`
    : "";
  const rumorPart = hex.rumored && !hex.visited ? " · Rumored Site!" : "";
  const statusPart =
    dist === 0
      ? " · Current Position"
      : dist === 1
        ? ` · ${distText} · Click to march (+1 Watch)`
        : hex.visited
          ? ` · ${distText} · Visited`
          : ` · ${distText} · Scouted`;
  return `${landmark} · ${terrainName} ${coord}${poiPart}${rumorPart}${statusPart}`;
}

function buildTerrainGlyph(terrain, x, y) {
  const g = svgEl("g", { className: "hex-topo-art", "aria-hidden": "true" });
  if (terrain === "mountains") {
    g.append(
      svgEl("path", {
        d: `M ${(x - 13).toFixed(1)} ${(y + 15).toFixed(1)} L ${(x - 4).toFixed(1)} ${(y + 3).toFixed(1)} L ${(x + 4).toFixed(1)} ${(y + 15).toFixed(1)} M ${(x - 1).toFixed(1)} ${(y + 15).toFixed(1)} L ${(x + 7).toFixed(1)} ${(y + 5).toFixed(1)} L ${(x + 14).toFixed(1)} ${(y + 15).toFixed(1)}`,
        fill: "none",
        stroke: "rgba(241, 234, 220, 0.28)",
        "stroke-width": "1.3",
      })
    );
  } else if (terrain === "forest") {
    g.append(
      svgEl("path", {
        d: `M ${(x - 9).toFixed(1)} ${(y + 15).toFixed(1)} L ${(x - 6).toFixed(1)} ${(y + 7).toFixed(1)} L ${(x - 3).toFixed(1)} ${(y + 15).toFixed(1)} M ${(x + 3).toFixed(1)} ${(y + 16).toFixed(1)} L ${(x + 7).toFixed(1)} ${(y + 6).toFixed(1)} L ${(x + 11).toFixed(1)} ${(y + 16).toFixed(1)}`,
        fill: "rgba(120, 196, 148, 0.22)",
        stroke: "rgba(120, 196, 148, 0.34)",
        "stroke-width": "1",
      })
    );
  } else if (terrain === "water_areas") {
    g.append(
      svgEl("path", {
        d: `M ${(x - 12).toFixed(1)} ${(y + 11).toFixed(1)} Q ${(x - 6).toFixed(1)} ${(y + 8).toFixed(1)} ${x.toFixed(1)} ${(y + 11).toFixed(1)} T ${(x + 12).toFixed(1)} ${(y + 11).toFixed(1)}`,
        fill: "none",
        stroke: "rgba(122, 212, 226, 0.32)",
        "stroke-width": "1.2",
      })
    );
  } else if (terrain === "desert") {
    g.append(
      svgEl("path", {
        d: `M ${(x - 13).toFixed(1)} ${(y + 13).toFixed(1)} Q ${(x - 2).toFixed(1)} ${(y + 7).toFixed(1)} ${(x + 13).toFixed(1)} ${(y + 13).toFixed(1)}`,
        fill: "none",
        stroke: "rgba(215, 180, 120, 0.32)",
        "stroke-width": "1.2",
      })
    );
  } else if (terrain === "ruins") {
    g.append(
      svgEl("path", {
        d: `M ${(x - 10).toFixed(1)} ${(y + 15).toFixed(1)} V ${(y + 8).toFixed(1)} H ${(x - 5).toFixed(1)} V ${(y + 15).toFixed(1)} M ${(x + 4).toFixed(1)} ${(y + 15).toFixed(1)} V ${(y + 6).toFixed(1)} H ${(x + 9).toFixed(1)} V ${(y + 15).toFixed(1)}`,
        fill: "none",
        stroke: "rgba(215, 180, 120, 0.28)",
        "stroke-width": "1.1",
      })
    );
  } else if (terrain === "radioactive_zones") {
    g.append(
      svgEl("circle", {
        cx: x.toFixed(1),
        cy: y.toFixed(1),
        r: "16",
        fill: "none",
        stroke: "rgba(196, 226, 98, 0.26)",
        "stroke-dasharray": "3 3",
        "stroke-width": "1.2",
      })
    );
  }
  return g;
}

let activeSession = null;

export const expeditionModule = {
  title: "Wasteland Expedition",

  unmount() {
    if (activeSession) {
      activeSession.mounted = false;
      if (typeof activeSession.unsubscribeChar === "function") {
        activeSession.unsubscribeChar();
      }
      activeSession = null;
    }
  },

  async mount(container, ctx) {
    this.unmount();

    const state = {
      mounted: true,
      container,
      ctx,
      character: ctx.getActiveCharacter ? ctx.getActiveCharacter() : null,
      expedition: null,
      haven: null,
      fieldAbilities: [],
      campfireOverlay: null,
      activeEvent: null,
      experienceStatus: null,
      loadedCharId: null,
      loadSeq: 0,
      loading: false,
      busyAction: "",
      errorMessage: null,
      noticeBanner: null,
      finaleUnlockedNow: false,
      confirmingEndExpedition: false,
      drawerTab: "pack", // "pack" | "contracts" | "journal"
      outfitterLookup: cachedOutfitterLookup,
      logistics: null,
      logisticsLoadedForKey: null,
      logisticsErrorForKey: null,
      logisticsLoading: false,
      unsubscribeChar: null,
    };
    activeSession = state;

    const { apiJson } = ctx;

    // Warm outfitter lookup for accurate 1-click Pack Equip buttons
    ensureOutfitterLookup(apiJson).then((lookup) => {
      if (state.mounted) {
        state.outfitterLookup = lookup;
        if (state.drawerTab === "pack" && state.expedition) {
          render();
        }
      }
    });

    function syncAtmosphereAndHud(charSheet = null) {
      const activeChar = charSheet || state.character;
      const exp = state.expedition;
      if (typeof ctx.setAtmosphericContext === "function") {
        if (exp) {
          const curHex = findCurrentHex(exp);
          ctx.setAtmosphericContext({
            location: "wasteland",
            watch: resolveWatchMood(exp),
            weather: exp.weather?.id || "clear_sky",
            terrain: curHex?.terrain || "clear",
            poi: curHex?.poi || null,
          });
        } else {
          ctx.setAtmosphericContext({
            location: "haven",
            watch: "day",
            terrain: "haven",
            poi: "settlement",
          });
        }
      } else if (ctx.audio) {
        if (!exp) {
          ctx.audio.setAmbience("haven", 2, "settlement");
        } else {
          const curHex = findCurrentHex(exp);
          ctx.audio.setAmbience(curHex?.terrain || "clear", exp.watch || 2, curHex?.poi || null);
        }
      }

      if (activeChar && typeof ctx.refreshActiveExplorerHud === "function") {
        ctx.refreshActiveExplorerHud(activeChar);
      }
    }

    async function syncCharacterFromResponse(res, fallbackCharId) {
      const activeIdNow = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
      const expectedId = fallbackCharId || state.loadedCharId || state.character?.id || null;
      if (!state.mounted || (expectedId && activeIdNow && expectedId !== activeIdNow)) {
        return;
      }

      if (res && res.experience_status) {
        state.experienceStatus = res.experience_status;
      }
      if (res && res.haven) {
        state.haven = res.haven;
      }
      if (res && res.character) {
        state.character = res.character;
        if (res.ended) {
          state.expedition = null;
        } else if (res.expedition) {
          state.expedition = res.expedition;
        } else if (res.character.expedition_state !== undefined) {
          state.expedition = res.character.expedition_state;
        }
        state.loadedCharId = res.character.id || fallbackCharId;
      } else if (res && res.ended) {
        state.expedition = null;
      } else if (res && res.expedition) {
        state.expedition = res.expedition;
      }

      syncAtmosphereAndHud(state.character);

      const targetId = state.character?.id || fallbackCharId;
      if (targetId) {
        try {
          if (typeof ctx.refreshRoster === "function") {
            await ctx.refreshRoster();
          }
          const activeAfterRoster = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
          if (!state.mounted || (activeAfterRoster && activeAfterRoster !== targetId)) {
            return;
          }
          if (typeof ctx.setActiveCharacter === "function") {
            const refreshed = await ctx.setActiveCharacter(targetId);
            const activeAfterSet = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
            if (refreshed && state.mounted && (!activeAfterSet || activeAfterSet === targetId)) {
              state.character = refreshed;
              if (!res?.ended && refreshed.expedition_state) {
                state.expedition = refreshed.expedition_state;
              }
            }
          }
        } catch {
          // Keep local response state if background roster refresh fails
        }
      }
      if (state.mounted) {
        syncAtmosphereAndHud(state.character);
      }
    }

    async function ensureFieldLogistics(char) {
      const charId = char?.id;
      if (!charId || !state.mounted || state.logisticsLoading) return;
      const rev = Number.isInteger(Number(char.inventory_revision))
        ? Number(char.inventory_revision)
        : 0;
      const key = `${charId}:${rev}`;
      if (state.logisticsLoadedForKey === key && state.logistics) return;
      if (state.logisticsErrorForKey === key) return;
      state.logisticsLoading = true;
      try {
        const data = await fetchLogisticsStatus(ctx, charId);
        const activeIdNow = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
        if (!state.mounted || (activeIdNow && activeIdNow !== charId)) return;
        state.logistics = data;
        state.logisticsLoadedForKey = key;
        state.logisticsErrorForKey = null;
        if (state.drawerTab === "pack" && state.expedition) {
          render();
        }
      } catch {
        if (state.mounted) {
          state.logisticsErrorForKey = key;
        }
      } finally {
        state.logisticsLoading = false;
      }
    }

    async function reloadExpeditionStateQuietly() {
      const targetCharId = state.loadedCharId || state.character?.id;
      if (!targetCharId || !state.mounted) return;
      const seq = ++state.loadSeq;
      try {
        const res = await apiJson(`/api/expedition/${encodeURIComponent(targetCharId)}`);
        const activeId = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
        if (!state.mounted || seq !== state.loadSeq || (activeId && activeId !== targetCharId)) {
          return;
        }
        state.loadedCharId = targetCharId;
        if (res.character) state.character = res.character;
        state.expedition = res.has_expedition ? res.expedition : null;
        state.haven = res.haven || state.haven;
        if (Array.isArray(res.field_abilities)) {
          state.fieldAbilities = res.field_abilities;
        }
        state.activeEvent = state.expedition?.pending_event || state.activeEvent;
        state.experienceStatus = res.experience_status || state.experienceStatus;
        syncAtmosphereAndHud(state.character);
        render();
      } catch {
        if (state.mounted && seq === state.loadSeq) {
          render();
        }
      }
    }

    async function loadExpeditionForCharacter(charSheet) {
      const seq = ++state.loadSeq;
      if (!charSheet || !charSheet.id) {
        state.character = null;
        state.expedition = null;
        state.haven = null;
        state.fieldAbilities = [];
        state.activeEvent = null;
        state.experienceStatus = null;
        state.confirmingEndExpedition = false;
        state.loadedCharId = null;
        state.errorMessage = null;
        state.loading = false;
        state.busyAction = "";
        syncAtmosphereAndHud(null);
        render();
        return;
      }

      const targetCharId = charSheet.id;
      state.character = charSheet;
      state.loadedCharId = null;
      state.loading = true;
      state.busyAction = "Loading sector telemetry…";
      state.errorMessage = null;
      render();

      try {
        const res = await apiJson(`/api/expedition/${encodeURIComponent(targetCharId)}`);
        const activeId = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
        if (!state.mounted || seq !== state.loadSeq || (activeId && activeId !== targetCharId)) {
          return;
        }
        state.loadedCharId = targetCharId;
        if (res.character) {
          state.character = res.character;
        }
        state.expedition = res.has_expedition ? res.expedition : null;
        state.haven = res.haven || null;
        state.fieldAbilities = Array.isArray(res.field_abilities) ? res.field_abilities : [];
        state.activeEvent = state.expedition?.pending_event || null;
        state.experienceStatus = res.experience_status || null;
        state.confirmingEndExpedition = false;
        syncAtmosphereAndHud(state.character);
      } catch (err) {
        const activeId = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
        if (!state.mounted || seq !== state.loadSeq || (activeId && activeId !== targetCharId)) {
          return;
        }
        state.loadedCharId = targetCharId;
        state.errorMessage = err.message || "Could not load expedition state.";
        state.expedition = charSheet.expedition_state || null;
        state.activeEvent = state.expedition?.pending_event || null;
      } finally {
        if (state.mounted && seq === state.loadSeq) {
          state.loading = false;
          state.busyAction = "";
          render();
        }
      }
    }

    async function runExpeditionRequest(url, payload, busyLabel, onSuccess) {
      if (state.loading) return null;
      const activeChar = ctx.getActiveCharacter ? ctx.getActiveCharacter() : state.character;
      const activeId = activeChar?.id || null;
      const actionCharId = state.loadedCharId;
      if (!actionCharId || !activeId || actionCharId !== activeId) {
        if (activeChar && activeChar.id && state.mounted) {
          showToast("Active explorer changed — refreshing sector view.", "warn", 2600);
          loadExpeditionForCharacter(activeChar);
        }
        return null;
      }
      const boundPayload =
        payload && typeof payload === "object" && "char_id" in payload
          ? { ...payload, char_id: actionCharId }
          : payload;

      state.loading = true;
      state.busyAction = busyLabel;
      state.errorMessage = null;
      render();
      let response = null;
      try {
        const res = await apiJson(url, {
          method: "POST",
          body: JSON.stringify(boundPayload),
        });
        response = res;
        const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
        if (!state.mounted || (activeAfter && activeAfter !== actionCharId)) {
          return res;
        }
        onSuccess(res);
        if (Array.isArray(res?.field_abilities)) {
          state.fieldAbilities = res.field_abilities;
        }
        await syncCharacterFromResponse(res, actionCharId);
      } catch (err) {
        const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
        if (!state.mounted || (activeAfter && activeAfter !== actionCharId)) {
          return null;
        }
        if (err?.status === 409) {
          const msg = "Pack changed in another view — refreshed latest expedition state.";
          state.errorMessage = msg;
          showToast(msg, "warn", 3600);
          await reloadExpeditionStateQuietly();
          return null;
        }
        state.errorMessage = err.message || "Expedition action failed.";
        ctx.audio?.playSfx("hazard_alarm");
      } finally {
        if (state.mounted && state.loadedCharId === actionCharId) {
          state.loading = false;
          state.busyAction = "";
          render();
        }
      }
      return response;
    }

    async function handleQuickLaunchFrontier() {
      const char = state.character;
      if (!char || !char.id || isExplorerFallen(char)) return;
      const picked =
        FRONTIER_QUICK_SECTORS[Math.floor(Math.random() * FRONTIER_QUICK_SECTORS.length)];
      await runExpeditionRequest(
        "/api/expedition/start",
        { char_id: char.id, sector_name: picked },
        `Charting ${picked}…`,
        (res) => {
          state.expedition = res.expedition || res.character?.expedition_state || null;
          state.activeEvent = res.event || state.expedition?.pending_event || null;
          state.confirmingEndExpedition = false;
          state.campfireOverlay = null;
          state.noticeBanner = null;
          ctx.audio?.playSfx("discovery");
          showToast(`Deployed into ${state.expedition?.sector_name || picked}!`, "gold", 3200);
        }
      );
    }

    async function handleTravel(targetQ, targetR) {
      const char = state.character;
      if (!char || !char.id || isExplorerFallen(char)) return;
      const activeCombat = getActiveCombatForHex(char, state.expedition, state.activeEvent);
      if (activeCombat) {
        showToast(
          isPlayCombatDefeatPendingSync(activeCombat)
            ? "Combat defeat must be resolved first — return to the defeated combat to stabilize with a Medi-Kit or evacuate to Haven."
            : `Combat in progress (Round ${activeCombat.meleeRound || 1}) — resume combat to finish or flee first!`,
          isPlayCombatDefeatPendingSync(activeCombat) ? "danger" : "warn",
          3600
        );
        return;
      }
      if (getActiveVaultDelve(state.expedition)) {
        showToast(DELVE_LOCK_MESSAGE, "warn", 3400);
        return;
      }
      ctx.audio?.playSfx("step");
      await runExpeditionRequest(
        "/api/expedition/travel",
        { char_id: char.id, target_q: targetQ, target_r: targetR },
        `Marching to (${targetQ}, ${targetR})…`,
        (res) => {
          state.expedition = res.expedition || res.character?.expedition_state || state.expedition;
          state.activeEvent = res.event || state.expedition?.pending_event || null;
          state.campfireOverlay = null;
          const ev = state.activeEvent;
          const evType = ev?.event_type;
          if (evType === "radiation" || evType === "poison" || evType === "ambush" || evType === "encounter" || evType === "robot") {
            ctx.audio?.playSfx("hazard_alarm");
          } else if (ev?.relic_name || evType === "salvage" || evType === "vault_objective") {
            ctx.audio?.playSfx("artifact_ping");
          } else if (evType === "vignette") {
            ctx.audio?.playSfx("discovery");
          } else if (ev?.companion_banter?.line) {
            ctx.audio?.playSfx("companion_chirp");
          }
          if (
            Array.isArray(res.manifested_mutations) &&
            res.manifested_mutations.length > 0
          ) {
            const names = res.manifested_mutations
              .map((m) => m.name || String(m))
              .join(", ");
            state.noticeBanner = {
              tone: "warn",
              text: `Radiation mutation manifested during travel: ${names}!`,
            };
          } else {
            state.noticeBanner = null;
          }
        }
      );
    }

    async function handleScavenge() {
      const char = state.character;
      if (!char || !char.id) return;
      const activeCombat = getActiveCombatForHex(char, state.expedition, state.activeEvent);
      if (activeCombat) {
        showToast(
          isPlayCombatDefeatPendingSync(activeCombat)
            ? "Combat defeat must be resolved first — return to the defeated combat to stabilize with a Medi-Kit or evacuate to Haven."
            : `Combat in progress (Round ${activeCombat.meleeRound || 1}) — resume combat first!`,
          isPlayCombatDefeatPendingSync(activeCombat) ? "danger" : "warn",
          3600
        );
        return;
      }
      if (getActiveVaultDelve(state.expedition)) {
        showToast(DELVE_LOCK_MESSAGE, "warn", 3400);
        return;
      }
      await runExpeditionRequest(
        "/api/expedition/scavenge",
        { char_id: char.id },
        "Scavenging hex…",
        (res) => {
          state.expedition = res.expedition || res.character?.expedition_state || state.expedition;
          state.activeEvent = res.event || state.expedition?.pending_event || null;
          state.campfireOverlay = null;
          state.noticeBanner = null;
          const ev = state.activeEvent;
          const evType = ev?.event_type;
          if (evType === "encounter" || evType === "radiation" || evType === "poison" || evType === "ambush") {
            ctx.audio?.playSfx("hazard_alarm");
          } else if (ev?.relic_name || ev?.matched_item) {
            ctx.audio?.playSfx("artifact_ping");
          } else if (Number(res.domars_delta || ev?.domars_found || 0) > 0) {
            ctx.audio?.playSfx("coin_clink");
          } else {
            ctx.audio?.playSfx("discovery");
          }
        }
      );
    }

    async function handleCamp() {
      const char = state.character;
      if (!char || !char.id) return;
      const activeCombat = getActiveCombatForHex(char, state.expedition, state.activeEvent);
      if (activeCombat) {
        showToast(
          isPlayCombatDefeatPendingSync(activeCombat)
            ? "Combat defeat must be resolved first — return to the defeated combat to stabilize with a Medi-Kit or evacuate to Haven."
            : `Combat in progress (Round ${activeCombat.meleeRound || 1}) — resume combat first!`,
          isPlayCombatDefeatPendingSync(activeCombat) ? "danger" : "warn",
          3600
        );
        return;
      }
      if (getActiveVaultDelve(state.expedition)) {
        showToast(DELVE_LOCK_MESSAGE, "warn", 3400);
        return;
      }
      await runExpeditionRequest(
        "/api/expedition/camp",
        { char_id: char.id },
        "Making camp until Dawn…",
        (res) => {
          state.expedition = res.expedition || res.character?.expedition_state || state.expedition;
          state.activeEvent = res.event || state.expedition?.pending_event || null;
          state.campfireOverlay = null;
          ctx.audio?.playSfx(res.ambushed ? "hazard_alarm" : "campfire_crackle");
          const parts = [];
          if (Number(res.healed_hp || 0) > 0) {
            parts.push(`Recovered +${res.healed_hp} HP.`);
          }
          if (res.ration_status === "fed") {
            parts.push(
              `Well-Fed Camp (-1 Trail Ration, ${res.rations_remaining ?? 0} left).`
            );
          } else if (res.ration_status === "lean") {
            parts.push("Lean Camp (no Trail Rations — reduced recovery).");
          } else if (res.ration_status === "haven_hearth") {
            parts.push("Haven Hearth rest (no ration consumed).");
          }
          if (res.ration_consumed) {
            state.logisticsLoadedForKey = null;
            state.logisticsErrorForKey = null;
          }
          if (res.ambushed) {
            parts.push("Night ambush!");
          }
          if (
            Array.isArray(res.manifested_mutations) &&
            res.manifested_mutations.length > 0
          ) {
            const names = res.manifested_mutations
              .map((m) => m.name || String(m))
              .join(", ");
            parts.push(`Mutation manifested: ${names}!`);
          }
          if (res.ration_status === "fed" || res.ration_status === "lean") {
            showToast(
              res.ration_status === "fed"
                ? `Well-Fed Camp · Trail Ration consumed (${res.rations_remaining ?? 0} left)`
                : "Lean Camp · Out of Trail Rations (reduced recovery)",
              res.ambushed ? "danger" : res.ration_status === "fed" ? "ok" : "warn",
              3400
            );
          }
          state.noticeBanner =
            parts.length > 0
              ? { tone: res.ambushed ? "danger" : "ok", text: parts.join(" ") }
              : null;
        }
      );
    }

    async function handleCampfireMoment(mode = "reflect") {
      const char = state.character;
      if (!char || !char.id) return;
      await runExpeditionRequest(
        "/api/expedition/campfire-moment",
        { char_id: char.id, mode },
        mode === "star_chart" ? "Consulting wasteland star-chart…" : "Listening to the wasteland night…",
        (res) => {
          state.campfireOverlay = res;
          if (mode === "star_chart") {
            ctx.audio?.playSfx("artifact_ping");
          } else {
            ctx.audio?.playSfx(res?.companion_banter?.line ? "companion_chirp" : "campfire_crackle");
          }
        }
      );
    }

    async function handleContractAction(action, contractId) {
      const char = state.character;
      if (!char || !char.id) return;
      await runExpeditionRequest(
        "/api/expedition/haven-action",
        { char_id: char.id, action, contract_id: contractId },
        action === "claim_contract" ? "Collecting contract bounty…" : "Accepting sector contract…",
        (res) => {
          state.haven = res.haven || state.haven;
          if (res.expedition) {
            state.expedition = res.expedition;
          }
          ctx.audio?.playSfx(action === "claim_contract" ? "coin_clink" : "panel_shift");
          showToast(res.summary || "Contract updated.", "gold", 3200);
        }
      );
    }

    async function handleAntidote({ useCurIn = false, intensity = null, hazardId = null } = {}) {
      const char = state.character;
      if (!char || !char.id) return;
      const body = { char_id: char.id };
      if (useCurIn) {
        body.use_cur_in_dose = true;
      } else if (intensity !== null && intensity !== undefined) {
        body.antidote_intensity = Number(intensity);
      }
      if (hazardId) {
        body.hazard_id = hazardId;
      }
      await runExpeditionRequest(
        "/api/expedition/survival/antidote",
        body,
        useCurIn ? "Administering Cur-In Dose…" : "Administering Antidote…",
        (res) => {
          ctx.audio?.playSfx(res.succeeded ? "heal_chime" : "hazard_alarm");
          const msg = res.flavor_line || res.summary || "Antidote treatment resolved.";
          state.noticeBanner = { tone: res.succeeded ? "ok" : "danger", text: msg };
          showToast(res.summary || msg, res.succeeded ? "ok" : "danger", 3400);
          if (state.activeEvent && state.activeEvent.event_type === "poison") {
            state.activeEvent = {
              ...state.activeEvent,
              resolved: true,
              choices: [],
              mechanics_line: res.summary || state.activeEvent.mechanics_line,
            };
          }
        }
      );
    }

    async function handleMedicalDevice(deviceMode) {
      const char = state.character;
      if (!char || !char.id) return;
      await runExpeditionRequest(
        "/api/expedition/survival/medical",
        { char_id: char.id, device_mode: deviceMode },
        "Activating medical procedure…",
        (res) => {
          ctx.audio?.playSfx("heal_chime");
          state.noticeBanner = {
            tone: deviceMode === "manifest_mutations" ? "warn" : "ok",
            text: res.flavor_line || res.summary || "Medical treatment completed.",
          };
        }
      );
    }

    async function handleRollXpBonus() {
      const char = state.character;
      if (!char || !char.id) return;
      await runExpeditionRequest(
        `/api/characters/${encodeURIComponent(char.id)}/experience/roll-bonus`,
        {},
        "Rolling 1978 Experience Bonus Matrix…",
        (res) => {
          ctx.audio?.playSfx("fanfare_milestone");
          const b = res.bonus || res;
          const milestoneTxt = Number(b.milestone || 0).toLocaleString();
          const rollTxt = b.roll !== undefined ? `1d10 = ${b.roll}` : "Bonus rolled";
          const detail = b.summary || b.effect || "Experience bonus applied.";
          const text = `1978 XP Milestone (${milestoneTxt} XP · ${rollTxt}): ${detail}`;
          state.noticeBanner = { tone: "gold", text };
          showToast(text, "gold", 4400);
        }
      );
    }

    async function handlePackEquip(inventoryIndex, itemUid = null) {
      const char = state.character;
      if (!char || !char.id || state.loading) return;
      const slot = Array.isArray(char.inventory) ? char.inventory[inventoryIndex] : null;
      await runExpeditionRequest(
        "/api/combat/equip-inventory",
        {
          char_id: char.id,
          inventory_index: inventoryIndex,
          item_uid: itemUid || slot?.item_uid || null,
          expected_revision: char.inventory_revision ?? null,
        },
        "Equipping gear from pack…",
        (res) => {
          ctx.audio?.playSfx("panel_shift");
          const msg = res.message || `Equipped ${res.item_name || "item"}.`;
          showToast(msg, "ok", 2800);
        }
      );
    }

    async function handlePackMediKit() {
      const char = state.character;
      if (!char || !char.id || state.loading) return;
      await runExpeditionRequest(
        "/api/combat/heal",
        { char_id: char.id, mode: "medi_kit" },
        "Applying Medi-Kit…",
        (res) => {
          ctx.audio?.playSfx("heal_chime");
          showToast(res.note || `Healed HP (${res.current_hp}/${res.max_hp}).`, "ok", 3200);
        }
      );
    }

    function openInlineFieldExaminer({ inventoryIndex = null, expectedRelicName = null, ev = null, trigger = null } = {}) {
      const char = state.character;
      if (!char || !char.id) return;
      const resolvedIndex =
        Number.isInteger(inventoryIndex) && inventoryIndex >= 0
          ? inventoryIndex
          : findRelicInventoryIndex(char, ev);
      if (resolvedIndex === null) {
        showToast("No unidentified relics currently in your field pack.", "warn", 2600);
        return;
      }
      ctx.audio?.playSfx("artifact_ping");
      openFieldArtifactExaminerModal(ctx, {
        character: char,
        inventoryIndex: resolvedIndex,
        expectedRelicName: expectedRelicName || ev?.relic_name || char.inventory?.[resolvedIndex]?.name || null,
        condition: ev?.salvage?.condition || null,
        locationLabel: "Field Inspection",
        allowSell: false,
        trigger,
        onComplete: async (result) => {
          if (result?.character && state.mounted) {
            state.character = result.character;
            if (result.experience_status) {
              state.experienceStatus = result.experience_status;
            }
            if (typeof ctx.refreshActiveExplorerHud === "function") {
              ctx.refreshActiveExplorerHud(result.character);
            }
          }
          if (result?.artifact_name) {
            state.noticeBanner = {
              tone: "gold",
              text: `Field Inspection complete: ${result.artifact_name}${
                Number(result.xp_awarded || 0) > 0 ? ` (+${result.xp_awarded} XP)` : ""
              }.`,
            };
          }
          await reloadExpeditionStateQuietly();
        },
      });
    }

    async function handleEndExpedition() {
      const char = state.character;
      if (!char || !char.id) return;
      const activeCombat = getActiveCombatForHex(char, state.expedition, state.activeEvent);
      if (activeCombat && isPlayCombatDefeatPendingSync(activeCombat)) {
        showToast(
          "Combat defeat must be resolved first — return to the defeated combat to stabilize with a Medi-Kit or evacuate to Haven.",
          "danger",
          3800
        );
        return;
      }
      if (activeCombat && !isExplorerFallen(char)) {
        showToast(
          `Combat in progress (Round ${activeCombat.meleeRound || 1}) — finish or flee combat before ending the expedition.`,
          "warn",
          3200
        );
        return;
      }
      if (getActiveVaultDelve(state.expedition) && !isExplorerFallen(char)) {
        showToast(DELVE_LOCK_MESSAGE, "warn", 3400);
        return;
      }
      const res = await runExpeditionRequest(
        "/api/expedition/end",
        { char_id: char.id },
        "Returning home to Haven Outpost…",
        (data) => {
          state.expedition = null;
          state.activeEvent = null;
          state.campfireOverlay = null;
          state.confirmingEndExpedition = false;
          ctx.audio?.playSfx("discovery");
          const settledCount = Array.isArray(data?.contracts_settled) ? data.contracts_settled.length : 0;
          showToast(
            settledCount > 0
              ? `Returned to Haven Outpost! ${settledCount} contract(s) auto-settled.`
              : "Returned safely to Haven Outpost. Debrief ready!",
            "gold",
            3600
          );
        }
      );
      if (res && state.mounted) {
        if (typeof ctx.navigate === "function") {
          ctx.navigate("#haven");
        } else {
          window.location.hash = "#haven";
        }
      }
    }

    async function handleEventChoice(choice, ev, triggerEl = null) {
      const char = state.character;
      if (!char || !char.id || !choice) return;
      const choiceId = String(choice.id || "");
      const activeCombatAtChoice = getActiveCombatForHex(char, state.expedition, ev);
      if (
        activeCombatAtChoice &&
        isPlayCombatDefeatPendingSync(activeCombatAtChoice) &&
        choiceId !== "fight_arena"
      ) {
        showToast(
          "Combat defeat must be resolved first — return to the defeated combat to stabilize with a Medi-Kit or evacuate to Haven.",
          "danger",
          3800
        );
        return;
      }

      if (choiceId === "fight_arena") {
        const slug = ev.creature_slug || ev.encounter?.creature_slug;
        if (!slug) {
          state.errorMessage = "Encounter target slug is missing for Combat handoff.";
          render();
          return;
        }
        const exp = state.expedition;
        const curHex = findCurrentHex(exp);
        const expeditionContext = {
          expedition_id: exp?.expedition_id || null,
          encounter_id: ev?.id || null,
          sector_name: exp?.sector_name || null,
          sector_id: exp?.sector_id || null,
          difficulty: resolveDifficulty(exp),
          terrain: ev?.terrain || curHex?.terrain || "clear",
          terrain_label: ev?.terrain_label || formatTerrainLabel(ev?.terrain || curHex?.terrain),
          landmark: ev?.landmark_name || curHex?.landmark_name || formatTerrainLabel(curHex?.terrain),
          scene_image: resolveSceneUrl(ev, curHex),
          weather: exp?.weather ? { ...exp.weather } : null,
          is_vault_delve: false,
          vault_room_role: null,
          watch: exp?.watch ?? 2,
          watch_label: formatWatchLabel(exp?.watch, exp?.watch_label),
          encounter_type: ev?.event_type || "encounter",
          q: Number(exp?.current_q ?? 0),
          r: Number(exp?.current_r ?? 0),
        };
        try {
          window.sessionStorage.setItem(
            COMBAT_EXPEDITION_CTX_KEY,
            JSON.stringify(expeditionContext)
          );
        } catch {
          // ignore storage errors
        }
        const encounterKey = buildCombatEncounterKey({
          charId: char.id,
          expeditionId: exp?.expedition_id || "",
          encounterId: ev?.id || "",
          sectorName: exp?.sector_name || "",
          q: Number(exp?.current_q ?? 0),
          r: Number(exp?.current_r ?? 0),
          creatureSlug: slug,
          encounterType: ev?.event_type || "encounter",
        });
        ctx.audio?.playSfx("hazard_alarm");
        ctx.launchCombat({
          creatureSlug: slug,
          customCreature: ev.custom_creature || null,
          individuals: ev.encounter_roll?.individuals || null,
          fromExpedition: true,
          expeditionSector: exp?.sector_name || null,
          encounterKey,
          mode: "play",
          returnRoute: "#wasteland",
          returnLabel: "Return to Wasteland",
          expeditionContext,
        });
        return;
      }

      if (choiceId === "enter_vault_delve") {
        await runExpeditionRequest(
          "/api/expedition/vault-delve/start",
          { char_id: char.id },
          "Entering Tomb of the Ancients…",
          (res) => {
            const nextExp = res.expedition || res.character?.expedition_state || state.expedition;
            state.expedition =
              nextExp && res.delve && !nextExp.active_delve
                ? { ...nextExp, active_delve: res.delve }
                : nextExp;
            state.activeEvent = res.event || state.expedition?.pending_event || null;
            state.campfireOverlay = null;
            const summaryText =
              res.summary || `Entered ${res.delve?.title || "Ancient Vault"} — 4 chambers charted.`;
            state.noticeBanner = { tone: "gold", text: summaryText };
            ctx.audio?.playSfx("discovery");
            showToast(summaryText, "gold", 3400);
            focusVaultDelveStage();
          }
        );
        return;
      }

      if (choiceId === "examine_lab") {
        openInlineFieldExaminer({
          inventoryIndex: Number.isInteger(ev.inventory_index) ? ev.inventory_index : null,
          expectedRelicName: ev.relic_name || null,
          ev,
          trigger: triggerEl,
        });
        return;
      }

      const isSignature = choiceId.startsWith("sig_");
      const busyText =
        choiceId === "use_cur_in"
          ? "Injecting Cur-In Dose…"
          : choiceId === "use_antidote"
            ? "Administering Field Antidote…"
            : isSignature
              ? `Channeling ${choice.signature_source || "signature talent"}…`
              : "Resolving field decision…";

      await runExpeditionRequest(
        "/api/expedition/resolve-choice",
        { char_id: char.id, choice_id: choiceId },
        busyText,
        (res) => {
          state.expedition = res.expedition || res.character?.expedition_state || state.expedition;
          if (res.event) {
            state.activeEvent = res.event;
          } else if (choiceId === "dismiss") {
            state.activeEvent = state.activeEvent
              ? { ...state.activeEvent, resolved: true, choices: [] }
              : null;
          }

          if (res.outcome === "vault_breached") {
            ctx.audio?.playSfx("victory");
          } else if (res.experience_status?.pending_milestones?.length > 0) {
            ctx.audio?.playSfx("fanfare_milestone");
          } else if (choiceId === "use_antidote" || choiceId === "use_cur_in" || choiceId === "use_rejuv_bay") {
            ctx.audio?.playSfx(res.event?.antidote_result?.succeeded === false ? "hazard_alarm" : "heal_chime");
          } else if (isSignature) {
            ctx.audio?.playSfx("signature");
          } else if (res.event?.relic_name) {
            ctx.audio?.playSfx("artifact_ping");
          } else if (Number(res.domars_delta || 0) > 0) {
            ctx.audio?.playSfx("coin_clink");
          } else if (String(res.outcome || "").includes("fail") || res.outcome === "vignette_twist") {
            ctx.audio?.playSfx("hazard_alarm");
          } else if (choiceId !== "dismiss") {
            ctx.audio?.playSfx("discovery");
          }

          const bits = [];
          if (Number(res.xp_awarded || 0) > 0) {
            bits.push(`+${res.xp_awarded} XP`);
          }
          if (Number(res.domars_delta || 0) > 0) {
            bits.push(`+${res.domars_delta} Domars`);
          } else if (Number(res.domars_delta || 0) < 0) {
            bits.push(`${res.domars_delta} Domars`);
          }
          if (res.signal_fragment_recovered) {
            const frag = res.signal_fragment_recovered;
            const fragLabel = [frag.code, frag.title].filter(Boolean).join(" · ") || "Signal Fragment";
            bits.push(`Signal Fragment: ${fragLabel}`);
            showToast(`★ Signal Fragment Recovered: ${fragLabel}`, "gold", 4600);
          }
          if (res.finale_unlocked_now) {
            state.finaleUnlockedNow = true;
            bits.push("Apocalypse Core Breached — Choose Your Finale Destiny at Haven!");
            ctx.audio?.playSfx("fanfare_milestone");
            showToast(
              "★ Apocalypse Core Breached! Return to Haven to choose your Finale Destiny.",
              "gold",
              5200
            );
          }
          if (res.rescue_outcome) {
            const ro = res.rescue_outcome;
            const rescuedTitle = ro.title_awarded || "Savior of Broken Spindle";
            ctx.audio?.playSfx("victory");
            showToast(
              `Rescued ${ro.fallen_char_name}! +${ro.xp_awarded} XP, +${ro.domars_awarded}D`,
              "gold",
              5200
            );
            bits.push(`Rescued ${ro.fallen_char_name}! Title: ${rescuedTitle}`);
            if (typeof ctx.refreshRoster === "function") {
              ctx.refreshRoster().catch(() => {});
            }
          }
          if (res.experience_status?.pending_milestones?.length > 0) {
            bits.push("1978 XP Milestone unlocked — roll your 1d10 bonus!");
          }
          state.noticeBanner = bits.length > 0 ? { tone: "gold", text: bits.join(" · ") } : null;
        }
      );
    }

    async function handleVaultDelveAction(choiceId, { crtHackToken = null } = {}) {
      const char = state.character;
      if (!char || !char.id || !choiceId) return;
      const activeCombat = getActiveCombatForHex(char, state.expedition, state.activeEvent);
      if (activeCombat && isPlayCombatDefeatPendingSync(activeCombat)) {
        showToast(
          "Combat defeat must be resolved first — return to the defeated combat to stabilize with a Medi-Kit or evacuate to Haven.",
          "danger",
          3800
        );
        return;
      }

      const actionPayload = { char_id: char.id, choice_id: choiceId };
      if (crtHackToken && choiceId === "tech_override") {
        actionPayload.crt_hack_token = crtHackToken;
      }

      await runExpeditionRequest(
        "/api/expedition/vault-delve/action",
        actionPayload,
        "Resolving Vault chamber action…",
        (res) => {
          const nextExp = res.expedition || res.character?.expedition_state || state.expedition;
          state.expedition =
            nextExp && res.delve && nextExp.active_delve === undefined
              ? { ...nextExp, active_delve: res.delve }
              : nextExp;
          state.activeEvent = res.event || state.expedition?.pending_event || null;
          state.campfireOverlay = null;

          const milestonePending = Boolean(res.experience_status?.pending_milestones?.length > 0);
          if (milestonePending) {
            ctx.audio?.playSfx("fanfare_milestone");
          } else if (res.completed) {
            ctx.audio?.playSfx("victory");
          } else if (res.combat_triggered || Number(res.damage_taken || 0) > 0) {
            ctx.audio?.playSfx("hazard_alarm");
          } else if (res.relic_recovered) {
            ctx.audio?.playSfx("artifact_ping");
          } else if (Number(res.domars_delta || 0) > 0) {
            ctx.audio?.playSfx("coin_clink");
          } else {
            ctx.audio?.playSfx("discovery");
          }

          const bits = [];
          if (res.completed) bits.push("Ancient Vault Completed!");
          else if (res.combat_triggered) bits.push("Vault Guardian engaged!");
          if (Number(res.xp_awarded || 0) > 0) bits.push(`+${res.xp_awarded} XP`);
          if (Number(res.domars_delta || 0) > 0) bits.push(`+${res.domars_delta} Domars`);
          else if (Number(res.domars_delta || 0) < 0) bits.push(`${res.domars_delta} Domars`);
          if (Number(res.damage_taken || 0) > 0) bits.push(`-${res.damage_taken} HP`);
          if (res.relic_recovered) bits.push(`Relic: ${res.relic_recovered}`);
          if (res.signal_fragment_recovered) {
            const frag = res.signal_fragment_recovered;
            const fragLabel = [frag.code, frag.title].filter(Boolean).join(" · ") || "Signal Fragment";
            bits.push(`Signal Fragment: ${fragLabel}`);
          }
          if (res.finale_unlocked_now) {
            state.finaleUnlockedNow = true;
            bits.push("Apocalypse Core Breached!");
          }
          if (milestonePending) bits.push("1978 XP Milestone unlocked!");

          const bannerText =
            bits.length > 0 ? bits.join(" · ") : res.mechanics_line || res.flavor_line || "Chamber resolved.";
          const tone = res.combat_triggered
            ? "danger"
            : res.completed || res.finale_unlocked_now || res.signal_fragment_recovered || milestonePending || res.relic_recovered
              ? "gold"
              : "ok";
          state.noticeBanner = { tone, text: bannerText };
          showToast(bannerText, tone, 3800);
          if (res.signal_fragment_recovered) {
            const frag = res.signal_fragment_recovered;
            const fragLabel = [frag.code, frag.title].filter(Boolean).join(" · ") || "Signal Fragment";
            showToast(`★ Signal Fragment Recovered: ${fragLabel}`, "gold", 4800);
          }
          if (res.finale_unlocked_now) {
            ctx.audio?.playSfx("fanfare_milestone");
            showToast(
              "★ Apocalypse Core Breached! Return to Haven to choose your Finale Destiny.",
              "gold",
              5200
            );
          }
          if (!res.completed) {
            focusVaultDelveStage();
          }
        }
      );
    }

    async function handleVaultDelveExtract() {
      const char = state.character;
      if (!char || !char.id) return;
      const activeCombat = getActiveCombatForHex(char, state.expedition, state.activeEvent);
      if (activeCombat && isPlayCombatDefeatPendingSync(activeCombat)) {
        showToast(
          "Combat defeat must be resolved first — return to the defeated combat to stabilize with a Medi-Kit or evacuate to Haven.",
          "danger",
          3800
        );
        return;
      }

      await runExpeditionRequest(
        "/api/expedition/vault-delve/extract",
        { char_id: char.id },
        "Extracting from Ancient Vault…",
        (res) => {
          state.expedition = res.expedition || res.character?.expedition_state || state.expedition;
          state.activeEvent = res.event || state.expedition?.pending_event || null;
          state.campfireOverlay = null;

          const milestonePending = Boolean(res.experience_status?.pending_milestones?.length > 0);
          if (res.objective_completed) {
            ctx.audio?.playSfx(
              milestonePending || res.finale_unlocked_now ? "fanfare_milestone" : "victory"
            );
            const msg =
              res.mechanics_line ||
              res.flavor_line ||
              "Vault Objective Completed! Extracted safely with your haul.";
            const fragNote = res.signal_fragment_recovered
              ? ` · Signal Fragment: ${[res.signal_fragment_recovered.code, res.signal_fragment_recovered.title].filter(Boolean).join(" · ") || "Recovered"}`
              : "";
            state.noticeBanner = { tone: "gold", text: `${msg}${fragNote}` };
            showToast(`${msg}${fragNote}`, "gold", 4200);
            if (res.signal_fragment_recovered) {
              const frag = res.signal_fragment_recovered;
              const fragLabel = [frag.code, frag.title].filter(Boolean).join(" · ") || "Signal Fragment";
              showToast(`★ Signal Fragment Recovered: ${fragLabel}`, "gold", 4800);
            }
            if (res.finale_unlocked_now) {
              state.finaleUnlockedNow = true;
              showToast(
                "★ Apocalypse Core Breached! Return to Haven to choose your Finale Destiny.",
                "gold",
                5200
              );
            }
          } else {
            ctx.audio?.playSfx("discovery");
            const msg =
              res.mechanics_line ||
              "Withdrew safely to surface — haul banked and cleared chambers preserved.";
            state.noticeBanner = { tone: "ok", text: msg };
            showToast(msg, "ok", 3800);
          }
        }
      );
    }

    function handleLaunchDelveGuardianCombat(guardian) {
      const char = state.character;
      const exp = state.expedition;
      const activeDelve = getActiveVaultDelve(exp);
      if (!char || !char.id || !guardian) return;
      const slug = guardian.creature_slug;
      const encId = guardian.encounter_id;
      if (!slug || !encId) {
        state.errorMessage = "Vault guardian encounter details are missing for Combat handoff.";
        render();
        return;
      }

      const curHex = findCurrentHex(exp);
      const delveRooms = Array.isArray(activeDelve?.rooms) ? activeDelve.rooms : [];
      const curRoomIdx = Math.max(
        0,
        Math.min(Math.max(0, delveRooms.length - 1), Number(activeDelve?.current_room_index || 0))
      );
      const activeRoom =
        delveRooms.find((r) => Number(r?.index) === Number(activeDelve?.current_room_index)) ||
        delveRooms.find((r) => r?.status === "current") ||
        delveRooms[curRoomIdx] ||
        null;
      const vaultSceneImage =
        activeRoom?.scene_image ||
        resolveSceneUrl(state.activeEvent, curHex) ||
        "/assets/images/scenes/poi-vault.webp";
      const expeditionContext = {
        expedition_id: exp?.expedition_id || null,
        encounter_id: encId,
        sector_name: exp?.sector_name || null,
        sector_id: exp?.sector_id || null,
        difficulty: resolveDifficulty(exp),
        terrain: "vault",
        terrain_label: "Ancient Vault",
        landmark:
          activeRoom?.title ||
          activeDelve?.title ||
          curHex?.landmark_name ||
          "Ancient Vault",
        scene_image: vaultSceneImage,
        weather: exp?.weather ? { ...exp.weather } : null,
        is_vault_delve: true,
        vault_room_role: activeRoom?.role || null,
        watch: exp?.watch ?? 2,
        watch_label: formatWatchLabel(exp?.watch, exp?.watch_label),
        encounter_type: "encounter",
        q: Number(exp?.current_q ?? 0),
        r: Number(exp?.current_r ?? 0),
      };
      try {
        window.sessionStorage.setItem(
          COMBAT_EXPEDITION_CTX_KEY,
          JSON.stringify(expeditionContext)
        );
      } catch {
        // ignore storage errors
      }
      const encounterKey = buildCombatEncounterKey({
        charId: char.id,
        expeditionId: exp?.expedition_id || "",
        encounterId: encId,
        sectorName: exp?.sector_name || "",
        q: Number(exp?.current_q ?? 0),
        r: Number(exp?.current_r ?? 0),
        creatureSlug: slug,
        encounterType: "encounter",
      });
      ctx.audio?.playSfx("hazard_alarm");
      ctx.launchCombat({
        creatureSlug: slug,
        customCreature: guardian.custom_creature || null,
        individuals: null,
        fromExpedition: true,
        expeditionSector: exp?.sector_name || null,
        encounterKey,
        mode: "play",
        returnRoute: "#wasteland",
        returnLabel: "Return to Wasteland",
        expeditionContext,
      });
    }

    function openExplorerDossierDialog(char) {
      const titles = Array.isArray(char.explorer_titles) ? char.explorer_titles : [];
      const phys = Array.isArray(char.physical_mutations) ? char.physical_mutations : [];
      const ment = Array.isArray(char.mental_mutations) ? char.mental_mutations : [];
      const rep =
        char.faction_reputation && typeof char.faction_reputation === "object"
          ? Object.entries(char.faction_reputation)
          : [];
      const loreCount = Array.isArray(char.discovered_lore) ? char.discovered_lore.length : 0;

      const body = el(
        "div",
        { className: "dossier-dialog-body" },
        el(
          "div",
          { className: "dossier-top-row" },
          char.portrait_url
            ? el("img", {
                className: "dossier-portrait",
                src: char.portrait_url,
                alt: char.name || "Explorer",
              })
            : null,
          el(
            "div",
            { className: "dossier-summary" },
            el("p", { className: "eyebrow" }, char.character_type || "Explorer"),
            el("h3", {}, char.name || "Explorer"),
            titles.length > 0
              ? el(
                  "div",
                  { className: "card-meta" },
                  ...titles.map((t) => el("span", { className: "badge badge-gold" }, t))
                )
              : el("p", { className: "muted" }, "Frontier wanderer carving a name in 2471 AD."),
            el(
              "p",
              { className: "muted" },
              (() => {
                const dossierCombat = state.expedition
                  ? getActiveCombatForHex(char, state.expedition, state.activeEvent || state.expedition.pending_event)
                  : null;
                const dossierHp = getLiveCombatHpInfo(char, dossierCombat);
                const combatTag = dossierCombat
                  ? dossierHp.defeatLocked
                    ? " (Fallen in Combat)"
                    : ` (In Combat · Rd ${dossierHp.round})`
                  : "";
                return `HP ${dossierHp.hp}/${dossierHp.maxHp}${combatTag} · AC ${char.armor_class} · ${char.xp ?? 0} XP · ${char.domars ?? 0} Domars · ${loreCount + 3} Lore Slates`;
              })()
            )
          )
        ),
        char.backstory
          ? el(
              "div",
              { className: "dossier-block" },
              el("h4", {}, "Wasteland Backstory"),
              el("p", { className: "expedition-event-flavor" }, char.backstory)
            )
          : null,
        el(
          "div",
          { className: "dossier-block" },
          el("h4", {}, "Mutations & Defects (Active in Field Choices)"),
          phys.length === 0 && ment.length === 0
            ? el("p", { className: "muted" }, "Pure Strain Human — legacy biometric access to Ancient tech and robots.")
            : el(
                "div",
                { className: "card-meta" },
                ...[...phys, ...ment].map((m) =>
                  el(
                    "span",
                    { className: m.is_defect ? "badge badge-danger" : "badge badge-ok" },
                    `${m.name}${m.is_defect ? " (Defect)" : ""}`
                  )
                )
              )
        ),
        rep.length > 0
          ? el(
              "div",
              { className: "dossier-block" },
              el("h4", {}, "Cryptic Alliance Standing"),
              el(
                "div",
                { className: "card-meta" },
                ...rep.map(([aid, score]) =>
                  el(
                    "span",
                    { className: Number(score) >= 15 ? "badge badge-ok" : Number(score) < 0 ? "badge badge-danger" : "badge" },
                    `${aid.replace(/-/g, " ")}: ${Number(score) >= 0 ? "+" : ""}${score}`
                  )
                )
              )
            )
          : null,
        el(
          "div",
          { className: "expedition-choice-row" },
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              onClick: () => {
                ctx.closeDialog();
                ctx.navigate("#world");
              },
            },
            "Open 2471 World Atlas"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              onClick: () => {
                ctx.closeDialog();
                ctx.navigate("#explorer/sheet");
              },
            },
            "Open Explorer Sheet"
          )
        )
      );

      ctx.openDialog({
        title: `${char.name || "Explorer"} · Field Dossier`,
        subtitle: "2471 AD Wasteland Identity, Mutations, and Standing",
        content: body,
      });
    }

    function renderNoExplorerView() {
      const roster = ctx.getRoster ? ctx.getRoster() : [];
      container.append(
        renderSceneBanner({
          imageUrl: "/assets/images/ui/web/expedition-hero.webp",
          eyebrow: "Gamma World · First Edition · 2471 AD",
          title: "Wasteland Expedition",
          subtitle:
            roster.length > 0
              ? "Choose an Explorer from your camp roster to step beyond Haven Outpost's palisade and chart the 2471 AD frontier."
              : "Roll your first 1978 Gamma World pioneer to begin charting the Wasteland.",
          actions: [
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary",
                onClick: () => ctx.navigate(roster.length > 0 ? "#explorer/roster" : "#explorer/create"),
              },
              roster.length > 0 ? "Choose Explorer from Roster" : "Roll New Explorer"
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary",
                onClick: () => ctx.navigate("#world"),
              },
              "Explore 2471 World Atlas"
            ),
          ],
        })
      );
    }

    function renderSurvivalStrip(char) {
      const hazards = Array.isArray(char?.active_hazards) ? char.active_hazards : [];
      if (hazards.length === 0) return null;
      const curInAvailable = hasCurInDose(char);
      const antidoteAvailable = hasFieldAntidote(char);

      const cards = hazards.map((hazard) => {
        const kind = String(hazard.kind || "hazard");
        if (kind === "poisoned" || kind === "paralytic_poison") {
          const isParalytic = kind === "paralytic_poison";
          const intensity = hazard.intensity ?? "?";
          const rounds = hazard.rounds_remaining ?? (isParalytic ? 3 : 2);
          const label = isParalytic
            ? `Paralytic Poison · I${intensity} · ${rounds}r`
            : `Poisoned · I${intensity} · ${rounds}r window!`;
          return el(
            "div",
            { className: "survival-hazard-card is-danger" },
            el(
              "div",
              { className: "survival-hazard-info" },
              el("span", { className: "badge badge-danger" }, label),
              hazard.source
                ? el("span", { className: "muted survival-hazard-src" }, hazard.source)
                : null
            ),
            el(
              "div",
              { className: "survival-actions" },
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary btn-sm",
                  disabled: state.loading || !antidoteAvailable,
                  title: antidoteAvailable
                    ? "Consume 1 Field Antidote from pack to treat poison"
                    : "Requires a Field Antidote in Explorer inventory",
                  onClick: () =>
                    handleAntidote({
                      useCurIn: false,
                      intensity: Number(hazard.intensity || 8),
                      hazardId: hazard.id || null,
                    }),
                },
                "Antidote"
              ),
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-primary btn-sm",
                  disabled: state.loading || !curInAvailable,
                  title: curInAvailable
                    ? "Use 1 Cur-In Dose from inventory (100% cure, 0 damage)"
                    : "Requires a Cur-In Dose in Explorer inventory",
                  onClick: () =>
                    handleAntidote({
                      useCurIn: true,
                      hazardId: hazard.id || null,
                    }),
                },
                "Cur-In"
              )
            )
          );
        }

        if (kind === "pending_mutation") {
          const days = hazard.days_remaining ?? 7;
          const mutName = hazard.mutation?.name ? `: ${hazard.mutation.name}` : "";
          return el(
            "div",
            { className: "survival-hazard-card is-warn" },
            el(
              "div",
              { className: "survival-hazard-info" },
              el("span", { className: "badge badge-warn" }, `Pending Mutation · ${days}d`),
              mutName
                ? el("span", { className: "survival-hazard-src" }, mutName.slice(2))
                : null
            ),
            el(
              "div",
              { className: "survival-actions" },
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary btn-sm",
                  disabled: state.loading,
                  onClick: () => handleMedicalDevice("manifest_mutations"),
                },
                "Manifest"
              )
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
              el("span", { className: "badge badge-barrier" }, "Stasis"),
              el("span", { className: "muted survival-hazard-src" }, "Hazard timers paused")
            ),
            el(
              "div",
              { className: "survival-actions" },
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary btn-sm",
                  disabled: state.loading,
                  onClick: () => handleMedicalDevice("stasis_chamber"),
                },
                "Exit Stasis"
              )
            )
          );
        }

        return el(
          "div",
          { className: "survival-hazard-card" },
          el("span", { className: "badge badge-warn" }, kind.replace(/_/g, " ")),
          hazard.note ? el("span", { className: "muted" }, hazard.note) : null
        );
      });

      return el(
        "div",
        { className: "survival-panel expedition-survival-strip" },
        el(
          "div",
          { className: "survival-panel-head" },
          el("span", { className: "eyebrow" }, "Active Survival Hazards"),
          el("span", { className: "badge badge-danger" }, `${hazards.length} Active`)
        ),
        el("div", { className: "survival-hazard-list" }, ...cards)
      );
    }

    function renderXpMilestoneCallout(char) {
      const pending = Array.isArray(state.experienceStatus?.pending_milestones)
        ? state.experienceStatus.pending_milestones
        : [];
      if (!char || !char.id || pending.length === 0) {
        return null;
      }
      const nextMilestone = Number(pending[0] || 0);
      return el(
        "div",
        { className: "expedition-xp-callout", role: "status" },
        el(
          "div",
          { className: "expedition-xp-callout-copy" },
          el("span", { className: "badge badge-gold" }, `${nextMilestone.toLocaleString()} XP Milestone`),
          el(
            "span",
            { className: "expedition-xp-callout-text" },
            pending.length === 1
              ? "1978 Experience Bonus ready to roll."
              : `${pending.length} Experience Bonuses ready to roll.`
          )
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            disabled: state.loading,
            onClick: handleRollXpBonus,
          },
          "Roll 1978 XP Bonus (1d10)"
        )
      );
    }

    function renderReadyAtHavenBridge(char) {
      const comp = getActiveCompanion(char);
      const weapons = Array.isArray(char.equipped_weapons) ? char.equipped_weapons : [];
      const primaryWeapon = weapons.length > 0 ? weapons[0].name : null;
      const armorName = char.equipped_armor?.name || null;
      const curHp = Math.max(0, Number(char.current_hp ?? 0));
      const maxHp = Math.max(1, Number(char.max_hp ?? 1));
      const hpPct = Math.round((curHp / maxHp) * 100);
      const fallen = isExplorerFallen(char);
      const relicCount = countUnidentifiedRelics(char.inventory);
      const hazards = Array.isArray(char.active_hazards) ? char.active_hazards : [];
      const activeHazardCount = hazards.filter(
        (h) => h && String(h.kind || "").toLowerCase() !== "stasis"
      ).length;

      const readinessPills = [
        renderStatusPill(
          primaryWeapon ? `⚔ ${primaryWeapon}` : "⚠ Unarmed (Club Fallback)",
          primaryWeapon ? "ok" : "warn",
          () => ctx.navigate("#haven/market")
        ),
        renderStatusPill(
          armorName ? `🛡 ${armorName} · AC ${char.armor_class ?? 10}` : `⚠ Unarmored · AC ${char.armor_class ?? 10}`,
          armorName ? "ok" : "warn",
          () => ctx.navigate("#haven/market")
        ),
        renderStatusPill(
          fallen ? "☠ Fallen (Stabilize at Med-Bay)" : `♥ HP ${curHp}/${maxHp}`,
          fallen || hpPct <= 25 ? "danger" : hpPct <= 55 ? "warn" : "ok",
          () => ctx.navigate("#haven/bays")
        ),
        renderStatusPill(
          comp
            ? `⚙ ${comp.name} (${getCompanionCurrentHp(comp)}/${getCompanionMaxHp(comp)} HP)`
            : "⚙ Solo · No Escort Robot",
          comp ? "barrier" : "muted",
          () => ctx.navigate("#haven/bays")
        ),
      ];

      if (relicCount > 0) {
        readinessPills.push(
          renderStatusPill(
            `❖ ${relicCount} Unidentified Relic${relicCount === 1 ? "" : "s"}`,
            "gold",
            (e) => openInlineFieldExaminer({ trigger: e.currentTarget })
          )
        );
      }
      if (activeHazardCount > 0) {
        readinessPills.push(
          renderStatusPill(
            `☢ ${activeHazardCount} Active Hazard${activeHazardCount === 1 ? "" : "s"}`,
            "danger",
            () => ctx.navigate("#haven/bays")
          )
        );
      }

      const banner = renderSceneBanner({
        imageUrl: "/assets/images/ui/web/expedition-hero.webp",
        eyebrow: "Haven Outpost Stockade Gate · 2471 AD",
        title: "Ready at Haven Gate",
        subtitle: fallen
          ? `${char.name} is critically injured at the stockade gate. Visit Doc Vex's Med-Bay in Haven Outpost before venturing back into the Death Lands.`
          : `${char.name} stands beneath the lantern-lit timbers of Broken Spindle. Resupply at Haven Outpost, pick your target sector at the Deploy Gate, or march straight into a random frontier sector.`,
        compact: true,
        tone: "haven",
        badges: [
          renderStatusPill(`${Number(char.domars ?? 0).toLocaleString()} Domars`, "gold"),
          renderStatusPill(`${Number(char.xp ?? 0).toLocaleString()} XP`, "default"),
          renderStatusPill(
            `${(char.completed_sectors || []).length} Sector${(char.completed_sectors || []).length === 1 ? "" : "s"} Charted`,
            "ok"
          ),
        ],
        actions: [
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              disabled: state.loading,
              onClick: () => {
                ctx.audio?.playSfx("panel_shift");
                ctx.navigate("#haven");
              },
            },
            "Enter Haven Outpost & Prepare"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary",
              disabled: state.loading,
              onClick: () => {
                ctx.audio?.playSfx("panel_shift");
                ctx.navigate("#haven/gate");
              },
            },
            "Open Deploy Gate (Pick Sector)"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary",
              disabled: state.loading || fallen,
              title: fallen
                ? "Stabilize at Haven Med-Bay before deploying"
                : "Chart a random Frontier sector and deploy immediately",
              onClick: handleQuickLaunchFrontier,
            },
            state.loading ? state.busyAction || "Charting…" : "Quick-Launch Random Frontier Sector"
          ),
        ],
      });

      const readinessCard = el(
        "section",
        { className: "haven-readiness-bar" },
        el(
          "div",
          { className: "haven-readiness-items" },
          el("span", { className: "eyebrow", style: "margin: 0 4px 0 0;" }, "Field Readiness"),
          ...readinessPills
        ),
        relicCount > 0
          ? el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary btn-sm",
                onClick: (e) => openInlineFieldExaminer({ trigger: e.currentTarget }),
              },
              "Examine Relic Now (Chart A/B/C)"
            )
          : null
      );

      container.append(banner);
      if (state.errorMessage) {
        container.append(el("div", { className: "expedition-banner is-danger" }, state.errorMessage));
      }
      if (state.noticeBanner) {
        container.append(
          el(
            "div",
            { className: `expedition-banner is-${state.noticeBanner.tone || "gold"}` },
            state.noticeBanner.text
          )
        );
      }
      container.append(readinessCard);

      const xpNode = renderXpMilestoneCallout(char);
      if (xpNode) container.append(xpNode);

      const survNode = renderSurvivalStrip(char);
      if (survNode) container.append(survNode);

      const entries = Array.isArray(char.campaign_journal) ? char.campaign_journal : [];
      if (entries.length > 0) {
        const renderDispatchCard = (entry) => {
          const watchTxt = formatWatchLabel(entry.watch, entry.watch_label);
          return el(
            "article",
            { className: "expedition-journal-entry" },
            el(
              "div",
              { className: "expedition-journal-meta" },
              el("span", { className: "badge badge-gold" }, `Day ${entry.day ?? 1} · ${watchTxt}`),
              entry.terrain ? el("span", { className: "badge" }, formatTerrainLabel(entry.terrain)) : null,
              entry.hex_coord ? el("span", { className: "muted expedition-journal-coord" }, entry.hex_coord) : null
            ),
            entry.title ? el("h4", { className: "expedition-journal-title" }, entry.title) : null,
            entry.flavor ? el("p", { className: "expedition-journal-flavor" }, entry.flavor) : null
          );
        };
        const visibleDispatches = entries.slice(0, 3);
        const olderDispatches = entries.slice(3);

        container.append(
          el(
            "section",
            { className: "panel expedition-journal-panel is-compact", style: "margin-top: 14px;" },
            el(
              "div",
              { className: "expedition-journal-head" },
              el("h3", {}, "Recent Wasteland Dispatches"),
              el("span", { className: "badge badge-gold" }, `${entries.length} entries`)
            ),
            el(
              "div",
              { className: "expedition-journal-list" },
              ...visibleDispatches.map(renderDispatchCard)
            ),
            olderDispatches.length > 0
              ? el(
                  "details",
                  { className: "char-log-drawer", style: "margin-top: 8px;" },
                  el(
                    "summary",
                    {},
                    `Older Dispatches (${olderDispatches.length})`
                  ),
                  el(
                    "div",
                    { className: "expedition-journal-list", style: "margin-top: 8px;" },
                    ...olderDispatches.map(renderDispatchCard)
                  )
                )
              : null
          )
        );
      }
    }

    function renderHexMapPanel(char, expedition) {
      const hexes = Array.isArray(expedition.hexes) ? expedition.hexes : [];
      const curQ = Number(expedition.current_q ?? 0);
      const curR = Number(expedition.current_r ?? 0);
      const curHex = findCurrentHex(expedition);
      const activeComp = getActiveCompanion(char);
      const hasSensorRing = companionHasFeature(activeComp, "sensor_targeting");
      const activeCombat = getActiveCombatForHex(
        char,
        expedition,
        state.activeEvent || expedition.pending_event
      );
      const liveHp = getLiveCombatHpInfo(char, activeCombat);
      const combatDefeatLocked = liveHp.defeatLocked;
      const fallenLocked = isExplorerFallen(char) || combatDefeatLocked;
      const combatLocked = Boolean(activeCombat);
      const delveLocked = Boolean(getActiveVaultDelve(expedition));
      const encounterLocked = isEncounterBlocking(state.activeEvent, expedition) || combatLocked;
      const travelLocked = fallenLocked || encounterLocked || delveLocked;
      const atHaven = isStandingAtHavenHex(expedition);
      const vaultBreached = Boolean(expedition.objective_completed);
      const endExpeditionLocked =
        (encounterLocked && !fallenLocked) || (delveLocked && !fallenLocked) || combatDefeatLocked;

      const defaultReadout = combatDefeatLocked
        ? `Combat defeat must be resolved (HP ${liveHp.hp}/${liveHp.maxHp}). Return to defeated combat to stabilize with a Medi-Kit or evacuate to Haven — marching and ending expedition are locked.`
        : fallenLocked
          ? "Explorer is fallen (0 HP / fatal affliction). Evacuate to Haven Med-Bay or End Expedition."
          : combatLocked
            ? `Combat in progress (Round ${activeCombat.meleeRound || 1})! Resume active combat in the encounter panel before marching onward.`
            : delveLocked
              ? DELVE_LOCK_MESSAGE
              : encounterLocked
                ? "Encounter in progress! Resolve the active encounter in the event panel before marching onward."
                : formatHexReadout(curHex, expedition);

      const readoutEl = el(
        "p",
        { className: "expedition-map-readout", "aria-live": "polite" },
        defaultReadout
      );

      const hexByKey = new Map();
      for (const h of hexes) {
        hexByKey.set(`${h.q},${h.r}`, h);
      }

      const sprintList = Array.isArray(expedition.sprint_reachable_hexes)
        ? expedition.sprint_reachable_hexes
        : [];
      const sprintSet = new Set(
        sprintList
          .filter((pair) => Array.isArray(pair) && pair.length >= 2)
          .map((pair) => `${Number(pair[0])},${Number(pair[1])}`)
      );

      const sortedHexes = [...hexes].sort((a, b) => {
        const da = hexDistance(curQ, curR, Number(a.q), Number(a.r));
        const db = hexDistance(curQ, curR, Number(b.q), Number(b.r));
        const sa = sprintSet.has(`${Number(a.q)},${Number(a.r)}`);
        const sb = sprintSet.has(`${Number(b.q)},${Number(b.r)}`);
        const rank = (d, s) => (d === 0 ? 3 : d === 1 ? 2 : s ? 1.5 : 1);
        return rank(da, sa) - rank(db, sb);
      });

      const adjacentHexes = [];
      const hexNodes = [];
      for (const hex of sortedHexes) {
        const q = Number(hex.q);
        const r = Number(hex.r);
        const dist = hexDistance(curQ, curR, q, r);
        const isCurrent = dist === 0;
        const isReachable = dist === 1 && !travelLocked;
        const isSprintReachable =
          !isReachable && !travelLocked && sprintSet.has(`${q},${r}`);
        const isFog = !hex.scouted && !hex.visited;
        const { x, y } = axialToPixel(q, r);

        if (dist === 1) {
          adjacentHexes.push(hex);
        }

        const classes = ["hex-tile", `terrain-${hex.terrain || "clear"}`];
        if (isFog) classes.push("is-fog");
        if (hex.scouted) classes.push("is-scouted");
        if (hex.visited) classes.push("is-visited");
        if (hex.cleared || hex.scavenged) classes.push("is-cleared");
        if (hex.rumored) classes.push("is-rumored");
        if (hex.poi === "distress_beacon") classes.push("poi-distress-beacon");
        if (isReachable) classes.push("is-reachable");
        if (isSprintReachable) classes.push("is-sprint-reachable");
        if (isCurrent) classes.push("is-current");

        const titleText = formatHexReadout(hex, expedition);
        const displayTitle = isSprintReachable
          ? `${titleText} · ⚡ 2-Hex Sprint (1 Fuel · +1 Watch)`
          : titleText;

        const gAttrs = {
          className: classes.join(" "),
          dataset: { q: String(q), r: String(r) },
          onMouseenter: () => {
            readoutEl.textContent = displayTitle;
          },
          onMouseleave: () => {
            readoutEl.textContent = defaultReadout;
          },
          onFocus: () => {
            readoutEl.textContent = displayTitle;
          },
          onBlur: () => {
            readoutEl.textContent = defaultReadout;
          },
        };

        if ((isReachable || isSprintReachable) && !state.loading) {
          gAttrs.role = "button";
          gAttrs.tabindex = "0";
          gAttrs["aria-label"] = isSprintReachable
            ? `Sprint to ${displayTitle}`
            : `Travel to ${displayTitle}`;
          gAttrs.onClick = () => handleTravel(q, r);
          gAttrs.onKeydown = (e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              handleTravel(q, r);
            }
          };
        }

        const polyFill = isFog
          ? undefined
          : `url(#grad-terrain-${hex.terrain || "clear"})`;

        const gChildren = [
          svgEl("title", {}, displayTitle),
          svgEl("polygon", {
            className: "hex-poly",
            points: buildHexPoints(x, y, HEX_SIZE - 1.5),
            fill: polyFill,
          }),
        ];

        if (isFog) {
          gChildren.push(
            svgEl(
              "text",
              {
                className: "hex-fog-glyph",
                x: x.toFixed(1),
                y: (y + 4).toFixed(1),
                "text-anchor": "middle",
              },
              "?"
            )
          );
        } else {
          gChildren.push(buildTerrainGlyph(hex.terrain || "clear", x, y));

          if (hex.rumored && !hex.visited) {
            gChildren.push(
              svgEl("circle", {
                className: "hex-rumor-beacon",
                cx: x.toFixed(1),
                cy: y.toFixed(1),
                r: "19",
              })
            );
          }

          const poi = hex.poi ? POI_META[hex.poi] : null;
          if (poi && !isCurrent) {
            gChildren.push(
              svgEl(
                "text",
                {
                  className: `hex-poi-glyph poi-${hex.poi}${hex.cleared ? " is-cleared" : ""}`,
                  x: x.toFixed(1),
                  y: (y + 4).toFixed(1),
                  "text-anchor": "middle",
                },
                poi.glyph
              )
            );
          } else if (poi && isCurrent) {
            gChildren.push(
              svgEl(
                "text",
                {
                  className: `hex-poi-corner poi-${hex.poi}`,
                  x: x.toFixed(1),
                  y: (y + 26).toFixed(1),
                  "text-anchor": "middle",
                },
                poi.glyph
              )
            );
          } else if (!isCurrent) {
            gChildren.push(
              svgEl(
                "text",
                {
                  className: "hex-coord-label",
                  x: x.toFixed(1),
                  y: (y - 6).toFixed(1),
                  "text-anchor": "middle",
                },
                `${q},${r}`
              )
            );
          }
        }

        hexNodes.push(svgEl("g", gAttrs, ...gChildren));
      }

      const highwayNodes = [];
      const highway = Array.isArray(expedition.duralloy_highway)
        ? expedition.duralloy_highway
        : [];
      for (let i = 0; i < highway.length - 1; i += 1) {
        const [q1, r1] = highway[i];
        const [q2, r2] = highway[i + 1];
        const h1 = hexByKey.get(`${q1},${r1}`);
        const h2 = hexByKey.get(`${q2},${r2}`);
        if ((h1?.scouted || h1?.visited) && (h2?.scouted || h2?.visited)) {
          const p1 = axialToPixel(q1, r1);
          const p2 = axialToPixel(q2, r2);
          highwayNodes.push(
            svgEl("line", {
              className: "hex-duralloy-road",
              x1: p1.x.toFixed(1),
              y1: p1.y.toFixed(1),
              x2: p2.x.toFixed(1),
              y2: p2.y.toFixed(1),
            })
          );
        }
      }

      const trailNodes = [];
      const visitedPath = Array.isArray(expedition.visited_path)
        ? expedition.visited_path
        : [];
      if (visitedPath.length >= 2) {
        const pts = visitedPath
          .map(([q, r]) => {
            const p = axialToPixel(Number(q), Number(r));
            return `${p.x.toFixed(1)},${p.y.toFixed(1)}`;
          })
          .join(" ");
        trailNodes.push(
          svgEl("polyline", {
            className: "hex-visited-trail",
            points: pts,
          })
        );
      }

      const curPos = axialToPixel(curQ, curR);
      const clipId = `explorer-hex-clip-${String(char.id || "pc").replace(/[^a-z0-9]/gi, "")}`;
      const markerChildren = [];

      if (hasSensorRing) {
        markerChildren.push(
          svgEl("circle", {
            className: "hex-sensor-sweep",
            cx: curPos.x.toFixed(1),
            cy: curPos.y.toFixed(1),
            r: "30",
          })
        );
      }

      markerChildren.push(
        svgEl("circle", {
          className: "hex-explorer-pulse",
          cx: curPos.x.toFixed(1),
          cy: curPos.y.toFixed(1),
          r: "18",
        })
      );

      if (char.portrait_url) {
        markerChildren.push(
          svgEl("circle", {
            className: "hex-explorer-badge",
            cx: curPos.x.toFixed(1),
            cy: curPos.y.toFixed(1),
            r: "15.5",
          }),
          svgEl("image", {
            href: char.portrait_url,
            x: (curPos.x - 14.5).toFixed(1),
            y: (curPos.y - 14.5).toFixed(1),
            width: "29",
            height: "29",
            preserveAspectRatio: "xMidYMid slice",
            "clip-path": `url(#${clipId})`,
          }),
          svgEl("circle", {
            cx: curPos.x.toFixed(1),
            cy: curPos.y.toFixed(1),
            r: "15",
            fill: "none",
            stroke: "#f1eadc",
            "stroke-width": "1.6",
          })
        );
      } else {
        markerChildren.push(
          svgEl("circle", {
            className: "hex-explorer-badge",
            cx: curPos.x.toFixed(1),
            cy: curPos.y.toFixed(1),
            r: "14",
          }),
          svgEl(
            "text",
            {
              className: "hex-explorer-initials",
              x: curPos.x.toFixed(1),
              y: (curPos.y + 4).toFixed(1),
              "text-anchor": "middle",
            },
            getInitials(char.name)
          )
        );
      }

      if (activeComp) {
        markerChildren.push(
          svgEl(
            "g",
            { className: "hex-companion-marker" },
            svgEl("title", {}, `Companion Robot: ${activeComp.name}`),
            svgEl("circle", {
              className: "hex-companion-dot",
              cx: (curPos.x + 14).toFixed(1),
              cy: (curPos.y - 12).toFixed(1),
              r: "6",
            })
          )
        );
      }

      const defsChildren = [
        svgEl(
          "radialGradient",
          { id: "hex-radar-bg", cx: "50%", cy: "50%", r: "58%" },
          svgEl("stop", { offset: "0%", "stop-color": "#1d2d22" }),
          svgEl("stop", { offset: "100%", "stop-color": "#0b120e" })
        ),
        svgEl(
          "clipPath",
          { id: clipId },
          svgEl("circle", {
            cx: curPos.x.toFixed(1),
            cy: curPos.y.toFixed(1),
            r: "14.5",
          })
        ),
      ];

      const terrainGradients = [
        ["clear", "#61724e", "#3d4a32"],
        ["forest", "#345f40", "#1e3a27"],
        ["mountains", "#6f6b5f", "#45423b"],
        ["desert", "#967d50", "#655334"],
        ["water_areas", "#386472", "#203b45"],
        ["ruins", "#735a66", "#483841"],
        ["radioactive_zones", "#73732c", "#45471c"],
      ];
      for (const [key, topCol, botCol] of terrainGradients) {
        defsChildren.push(
          svgEl(
            "linearGradient",
            { id: `grad-terrain-${key}`, x1: "0%", y1: "0%", x2: "100%", y2: "100%" },
            svgEl("stop", { offset: "0%", "stop-color": topCol }),
            svgEl("stop", { offset: "100%", "stop-color": botCol })
          )
        );
      }

      const svgNode = svgEl(
        "svg",
        {
          className: `hex-map-svg${state.loading ? " is-busy" : ""}`,
          viewBox: `0 0 ${MAP_WIDTH} ${MAP_HEIGHT}`,
          role: "img",
          "aria-label": `${expedition.sector_name || "Wasteland Sector"} 37-hex exploration map`,
        },
        svgEl("defs", {}, ...defsChildren),
        svgEl("rect", {
          x: "0",
          y: "0",
          width: String(MAP_WIDTH),
          height: String(MAP_HEIGHT),
          rx: "10",
          fill: "url(#hex-radar-bg)",
        }),
        svgEl("g", { className: "hex-grid-layer" }, ...hexNodes),
        svgEl("g", { className: "hex-overlay-layer" }, ...highwayNodes, ...trailNodes),
        svgEl("g", { className: "hex-marker-layer" }, ...markerChildren)
      );

      const compassChips =
        !travelLocked && adjacentHexes.length > 0
          ? el(
              "div",
              { className: "expedition-compass-bar" },
              el("span", { className: "eyebrow expedition-compass-label" }, "Adjacent Trails"),
              el(
                "div",
                { className: "expedition-compass-chips" },
                ...adjacentHexes.map((adj) => {
                  const dir = compassArrow(curQ, curR, Number(adj.q), Number(adj.r));
                  const name =
                    adj.scouted || adj.visited
                      ? adj.poi
                        ? `${POI_META[adj.poi]?.glyph || ""} ${adj.poi_label || adj.landmark_name}`
                        : adj.landmark_name || formatTerrainLabel(adj.terrain)
                      : `Uncharted (${adj.q}, ${adj.r})`;
                  return el(
                    "button",
                    {
                      type: "button",
                      className: `btn btn-chip expedition-compass-btn${adj.rumored ? " is-rumored" : ""}`,
                      disabled: state.loading,
                      title: formatHexReadout(adj, expedition),
                      onClick: () => handleTravel(Number(adj.q), Number(adj.r)),
                    },
                    `${dir} · ${name}`
                  );
                })
              )
            )
          : null;

      const terrainLegend = el(
        "div",
        { className: "expedition-legend-row" },
        ...Object.entries(TERRAIN_META).map(([key, meta]) =>
          el(
            "span",
            { className: "expedition-legend-item" },
            el("span", { className: `expedition-swatch terrain-${key}` }),
            meta.short
          )
        )
      );

      const poiLegend = el(
        "div",
        { className: "expedition-legend-row is-poi" },
        ...Object.entries(POI_META).map(([key, meta]) =>
          el(
            "span",
            { className: `expedition-legend-poi poi-${key}` },
            el("span", { className: "expedition-legend-glyph" }, meta.glyph),
            meta.label
          )
        ),
        sprintSet.size > 0
          ? el(
              "span",
              { className: "badge badge-gold expedition-sprint-legend" },
              "⚡ 2-Hex Sprint"
            )
          : null
      );

      // Haven Return Controls cleanly anchored below the map
      const havenControls = el(
        "div",
        {
          className: "expedition-haven-controls",
          style: "display: flex; flex-direction: column; gap: 8px; margin-top: 8px; padding-top: 10px; border-top: 1px solid var(--line);",
        },
        atHaven
          ? el(
              "button",
              {
                type: "button",
                className: "btn btn-signature",
                style: "width: 100%; justify-content: center;",
                disabled: state.loading,
                onClick: () => {
                  ctx.audio?.playSfx("panel_shift");
                  ctx.navigate("#haven");
                },
              },
              "★ Enter Haven Outpost (Resupply, Bench & NPCs)"
            )
          : null,
        state.confirmingEndExpedition && !endExpeditionLocked
          ? el(
              "div",
              {
                className: "expedition-end-confirm",
                style: "display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; padding: 8px 10px; border-radius: 7px; border: 1px solid rgba(230, 169, 92, 0.5); background: rgba(230, 169, 92, 0.08);",
              },
              el(
                "span",
                { className: "muted", style: "font-size: 0.8rem;" },
                "Vault Spire not breached yet — return home to Haven and debrief?"
              ),
              el(
                "div",
                { style: "display: flex; gap: 6px;" },
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary btn-sm",
                    disabled: state.loading,
                    onClick: handleEndExpedition,
                  },
                  "Confirm Return Home"
                ),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    disabled: state.loading,
                    onClick: () => {
                      state.confirmingEndExpedition = false;
                      render();
                    },
                  },
                  "Stay in Sector"
                )
              )
            )
          : el(
              "button",
              {
                type: "button",
                className: vaultBreached ? "btn btn-primary" : "btn btn-secondary",
                style: "width: 100%;",
                disabled: state.loading || endExpeditionLocked,
                title: combatDefeatLocked
                  ? "Combat defeat must be resolved first (stabilize with a Medi-Kit or evacuate to Haven from Combat Arena)."
                  : delveLocked && !fallenLocked
                    ? DELVE_LOCK_MESSAGE
                    : endExpeditionLocked
                      ? "Resolve the active encounter first before returning home."
                      : "End this expedition, settle completed contracts, and open your Homecoming Debrief at Haven Outpost.",
                onClick: () => {
                  if (vaultBreached || fallenLocked) {
                    handleEndExpedition();
                  } else {
                    state.confirmingEndExpedition = true;
                    render();
                  }
                },
              },
              vaultBreached
                ? "♛ Return Home & Claim Victory Debrief →"
                : "Return Home & End Expedition"
            )
      );

      const curLandmark = curHex?.landmark_name || formatTerrainLabel(curHex?.terrain);
      return el(
        "section",
        { className: "panel expedition-map-panel" },
        el(
          "div",
          { className: "expedition-map-top" },
          el(
            "span",
            { className: "badge badge-gold" },
            `${curLandmark} (${curQ}, ${curR})`
          ),
          curHex?.poi
            ? el(
                "span",
                { className: "badge" },
                `${POI_META[curHex.poi]?.glyph || ""} ${curHex.poi_label || POI_META[curHex.poi]?.label || curHex.poi}`
              )
            : el("span", { className: "badge" }, formatTerrainLabel(curHex?.terrain)),
          fallenLocked
            ? el("span", { className: "badge badge-danger" }, "Explorer Fallen · Travel Locked")
            : combatLocked
              ? renderStatusPill(
                  `Combat In Progress — Round ${activeCombat.meleeRound || 1}`,
                  "warn",
                  () => ctx.navigate("#combat")
                )
              : delveLocked
                ? el("span", { className: "badge badge-gold" }, "Vault Delve Active · Travel Locked")
                : encounterLocked
                  ? el("span", { className: "badge badge-danger" }, "Encounter Active · Travel Locked")
                  : null
        ),
        el("div", { className: "hex-map-stage" }, svgNode),
        readoutEl,
        compassChips,
        el("div", { className: "expedition-legend" }, terrainLegend, poiLegend),
        havenControls
      );
    }

    function renderEventCard(char, expedition) {
      const curHex = findCurrentHex(expedition);
      const ev = state.activeEvent || expedition.pending_event || null;
      const activeCombat = getActiveCombatForHex(char, expedition, ev);
      const liveHp = getLiveCombatHpInfo(char, activeCombat);
      const combatDefeatLocked = liveHp.defeatLocked;
      const activeCombatRound = liveHp.round;
      const watchTxt = formatWatchLabel(expedition.watch, expedition.watch_label);
      const sceneUrl = resolveSceneUrl(ev, curHex);
      const landmarkName = ev?.landmark_name || curHex?.landmark_name || formatTerrainLabel(curHex?.terrain);
      const landmarkHook = ev?.landmark_hook || curHex?.landmark_hook || "";
      const packRelics = countUnidentifiedRelics(char.inventory);

      const sceneBanner = el(
        "div",
        { className: "expedition-scene-stage" },
        el("img", {
          className: "expedition-scene-img",
          src: sceneUrl,
          alt: landmarkName,
          loading: "eager",
          onError: (e) => {
            e.currentTarget.parentElement.hidden = true;
          },
        }),
        el(
          "div",
          { className: "expedition-scene-caption" },
          el(
            "div",
            { className: "expedition-scene-caption-top" },
            el("span", { className: "expedition-scene-landmark" }, landmarkName),
            el(
              "span",
              { className: "badge badge-gold" },
              `Day ${expedition.day ?? 1} · ${watchTxt}`
            )
          ),
          landmarkHook
            ? el("p", { className: "expedition-scene-hook" }, landmarkHook)
            : null
        )
      );

      if (!ev) {
        return el(
          "section",
          { className: "panel expedition-event-card" },
          sceneBanner,
          activeCombat
            ? el(
                "div",
                { className: "card-meta", style: "margin-bottom: 8px;" },
                renderStatusPill(
                  combatDefeatLocked
                    ? `Combat Defeat — HP ${liveHp.hp}/${liveHp.maxHp}`
                    : `Combat In Progress — Round ${activeCombatRound}`,
                  combatDefeatLocked ? "danger" : "warn",
                  () => ctx.navigate("#combat")
                )
              )
            : null,
          el(
            "p",
            { className: "expedition-event-flavor" },
            combatDefeatLocked
              ? `${char.name || "Explorer"} fell in combat against ${activeCombat.creature?.name || "hostile forces"} (HP ${liveHp.hp}/${liveHp.maxHp}). Combat defeat must be resolved before continuing — return to stabilize with a Medi-Kit or evacuate to Haven.`
              : activeCombat
                ? `Live combat against ${activeCombat.creature?.name || "hostile forces"} is underway on this hex (Round ${activeCombatRound}). Resume the fight to resolve or flee.`
                : "The wasteland stretches quiet under the broken sky of 2471 AD. Select an adjacent hex on the sector chart to press onward, scavenge this sector, or pitch camp."
          ),
          activeCombat
            ? el(
                "div",
                { className: "expedition-choice-row" },
                el(
                  "button",
                  {
                    type: "button",
                    className: combatDefeatLocked ? "btn btn-danger" : "btn btn-primary",
                    onClick: () => ctx.navigate("#combat"),
                  },
                  combatDefeatLocked
                    ? "☠ Return to Defeated Combat / Evacuate to Haven"
                    : `⚔ Resume Active Combat (Round ${activeCombatRound})`
                )
              )
            : packRelics > 0
              ? el(
                  "div",
                  { className: "expedition-choice-row" },
                  el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-primary btn-sm",
                      onClick: (e) => openInlineFieldExaminer({ trigger: e.currentTarget }),
                    },
                    `❖ Examine Relic in Field (Chart A/B/C) · ${packRelics} in Pack`
                  )
                )
              : null
        );
      }

      const flavorText = ev.flavor_line || ev.flavor || "";
      const mechanicsText = ev.mechanics_line || ev.mechanics || "";
      const eventTerrain = ev.terrain || curHex?.terrain;
      const choices = Array.isArray(ev.choices) ? ev.choices : [];

      const creatureSlug = ev.creature_slug || ev.encounter?.creature_slug || null;
      const creatureName =
        ev.creature_name ||
        ev.encounter?.creature_name ||
        (ev.event_type === "robot" ? ev.robot?.name || ev.target_name : null);
      const creatureImgSrc =
        ev.creature_image ||
        ev.creature_image_url ||
        (ev.event_type === "robot" && ev.robot
          ? resolveCompanionPortraitUrl(ev.robot)
          : creatureSlug
            ? `/assets/images/creatures/${creatureSlug}.png`
            : null);

      const plantMutations = Array.isArray(ev.plant_mutations)
        ? ev.plant_mutations
        : Array.isArray(ev.custom_creature?.plant_mutations)
          ? ev.custom_creature.plant_mutations
          : [];
      const isMutantFloraEvent = Boolean(
        ev.is_mutant_flora ||
          ev.custom_creature?.is_mutant_flora ||
          plantMutations.length > 0
      );

      let creatureBlock = null;
      const nemesisSnap = ev.is_nemesis ? ev.nemesis_snapshot || null : null;
      if (ev.is_nemesis && nemesisSnap) {
        const nemScars = Array.isArray(nemesisSnap.scars) ? nemesisSnap.scars : [];
        const grudgeLabel = nemesisSnap.grudge_label || "Rival";
        const grudgeLevel = Number(nemesisSnap.grudge_level || 0);
        const bounty = Number(nemesisSnap.bounty_domars || ev.custom_creature?.bounty_domars || 0);
        creatureBlock = el(
          "div",
          { className: "nemesis-clash-header", "data-nemesis-id": nemesisSnap.nemesis_id || "" },
          el(
            "div",
            { className: "nemesis-clash-media" },
            el(
              "div",
              { className: "nemesis-portrait-wrap" },
              creatureImgSrc
                ? el("img", {
                    className: "nemesis-portrait",
                    src: creatureImgSrc,
                    alt: nemesisSnap.display_name || creatureName || "Wasteland Nemesis",
                    onError: (e) => {
                      e.currentTarget.hidden = true;
                    },
                  })
                : null,
              buildAllianceMedallion(
                {
                  name: nemesisSnap.alliance_id || nemesisSnap.crew_name,
                  emblem_url: nemesisSnap.emblem_url || ev.custom_creature?.emblem_url,
                },
                { className: "nemesis-alliance-emblem" }
              )
            ),
            el(
              "div",
              { className: "nemesis-clash-copy" },
              el("span", { className: "eyebrow", style: "margin: 0; color: #f2a29b;" }, "Wasteland Nemesis Clash"),
              el("strong", { className: "nemesis-name" }, nemesisSnap.display_name || creatureName || "Rival Crew"),
              el(
                "div",
                { className: "nemesis-badges-row" },
                el(
                  "span",
                  {
                    className: `badge ${grudgeLevel >= 3 ? "badge-danger" : grudgeLevel >= 1 ? "badge-warn" : "badge-gold"}`,
                  },
                  `${grudgeLabel} (${grudgeLevel}/3)`
                ),
                el("span", { className: "badge badge-gold" }, `💰 ${bounty} Domars`)
              ),
              nemScars.length > 0
                ? el(
                    "div",
                    { className: "nemesis-scars-row" },
                    ...nemScars.map((scar) =>
                      el("span", { className: "nemesis-scar-pill" }, `Scar: ${scar}`)
                    )
                  )
                : null
            )
          ),
          nemesisSnap.taunt_line
            ? el("blockquote", { className: "nemesis-taunt" }, `“${nemesisSnap.taunt_line}”`)
            : null
        );
      } else if (creatureImgSrc || creatureName) {
        const count = ev.encounter_roll?.individuals?.length || ev.encounter_roll?.count || null;
        creatureBlock = el(
          "div",
          { className: "expedition-encounter-media" },
          creatureImgSrc
            ? el("img", {
                className: "expedition-creature-portrait",
                src: creatureImgSrc,
                alt: creatureName || "Encountered wasteland foe",
                onError: (e) => {
                  e.currentTarget.hidden = true;
                },
              })
            : null,
          el(
            "div",
            { className: "expedition-encounter-meta" },
            creatureName ? el("strong", {}, creatureName) : null,
            el(
              "div",
              { className: "card-meta" },
              count ? el("span", { className: "badge badge-danger" }, `${count} encountered`) : null,
              isMutantFloraEvent
                ? el("span", { className: "badge mutant-flora-pill is-header" }, "Mutant Flora · 1978")
                : null,
              (ev.operational_mode ||
                (ev.event_type === "robot" && (ev.security_stage || ev.robot?.security_stage)))
                ? el(
                    "span",
                    { className: "badge robot-mode-pill" },
                    `🤖 Mode: ${String(ev.operational_mode || "programmed").replace(/\b\w/g, (ch) => ch.toUpperCase())} · Stage ${ev.security_stage || ev.robot?.security_stage || 1} I.D.`
                  )
                : null,
              ev.gm_balance?.total_hp
                ? el(
                    "span",
                    {
                      className: "badge badge-ok",
                      title: `GM level-set for ${ev.gm_balance.tier_label || "Solo"}`,
                    },
                    `Scaled · ${ev.gm_balance.total_hp} HP`
                  )
                : null,
              ev.reaction?.reaction || ev.reaction?.attitude
                ? el(
                    "span",
                    { className: "badge badge-warn" },
                    `Reaction: ${ev.reaction.reaction || ev.reaction.attitude}`
                  )
                : null
            )
          )
        );
      }

      const mutantFloraBlock =
        isMutantFloraEvent && plantMutations.length > 0
          ? el(
              "div",
              {
                className: "mutant-flora-strip",
                role: "region",
                "aria-label": "1978 Vegetable Mutations",
              },
              el(
                "span",
                { className: "eyebrow mutant-flora-header" },
                "1978 Plant Mutations (data/plant_mutations.json)"
              ),
              el(
                "div",
                { className: "mutant-flora-pills" },
                ...plantMutations.map((pm) => {
                  const name = String(pm?.name || "Plant Mutation").trim();
                  const hint = String(pm?.hint || pm?.description || "").trim();
                  const isDefect = Boolean(pm?.is_defect);
                  return el(
                    "span",
                    {
                      className: `mutant-flora-pill${isDefect ? " is-defect" : ""}`,
                      title: hint || name,
                    },
                    isDefect ? `Defect: ${name}` : name,
                    pm?.hint
                      ? el("span", { className: "mutant-flora-hint" }, ` · ${pm.hint}`)
                      : null
                  );
                })
              )
            )
          : null;

      const dialogueBlock = ev.dialogue
        ? el(
            "blockquote",
            { className: "expedition-dialogue-box" },
            el(
              "div",
              { className: "expedition-dialogue-head" },
              ev.emblem_url
                ? buildAllianceMedallion(
                    {
                      name: ev.target_name || ev.speaker,
                      emblem_url: ev.emblem_url,
                      emblem: ev.emblem,
                    },
                    {
                      className: "expedition-alliance-emblem",
                      fallbackGlyph: ev.emblem || "⚑",
                    }
                  )
                : ev.emblem
                  ? el("span", { className: "expedition-emblem-pill" }, ev.emblem)
                  : null,
              el("strong", {}, ev.speaker || "Wasteland Voice"),
              ev.speaker_role ? el("span", { className: "muted" }, ev.speaker_role) : null
            ),
            el("p", { className: "expedition-dialogue-quote" }, `“${ev.dialogue}”`)
          )
        : null;

      const banterBlock =
        ev.companion_banter && ev.companion_banter.line
          ? el(
              "div",
              { className: "expedition-robot-comms" },
              el("img", {
                className: "expedition-comms-avatar",
                src:
                  ev.companion_banter.portrait_url ||
                  resolveCompanionPortraitUrl(getActiveCompanion(char)),
                alt: ev.companion_banter.speaker || "Companion Robot",
                onError: (e) => {
                  e.currentTarget.hidden = true;
                },
              }),
              el(
                "div",
                { className: "expedition-comms-body" },
                el(
                  "span",
                  { className: "expedition-comms-tag" },
                  `${ev.companion_banter.speaker || "COMPANION"} · RADIO COMMS`
                ),
                el("p", { className: "expedition-comms-line" }, `“${ev.companion_banter.line}”`)
              )
            )
          : null;

      const campfireBlock = ev.campfire_reflection
        ? el(
            "div",
            { className: "expedition-campfire-note" },
            el("span", { className: "eyebrow" }, "Campfire Reflection"),
            el("p", {}, ev.campfire_reflection)
          )
        : null;

      let hasActiveExamineChoice = false;
      let hasFightChoice = false;
      const choiceButtons = choices.map((choice) => {
        const style = String(choice.style || "secondary").toLowerCase();
        const isFightChoice = choice.id === "fight_arena";
        if (isFightChoice) hasFightChoice = true;
        let btnClass = "btn btn-secondary";
        if (isFightChoice && combatDefeatLocked) btnClass = "btn btn-danger";
        else if (isFightChoice && activeCombat) btnClass = "btn btn-primary";
        else if (style === "primary") btnClass = "btn btn-primary";
        else if (style === "danger") btnClass = "btn btn-danger";
        else if (style === "signature") btnClass = "btn btn-signature";

        const isCurIn = choice.id === "use_cur_in";
        const isExamineLab = choice.id === "examine_lab";
        const relicAlreadyClaimed =
          isExamineLab &&
          Boolean(ev.relic_name) &&
          !hasInventoryRelic(char, ev.relic_name);
        if (isExamineLab && !relicAlreadyClaimed) {
          hasActiveExamineChoice = true;
        }
        const blockedByActiveCombat = Boolean(activeCombat && !isFightChoice);
        const disabled =
          state.loading ||
          blockedByActiveCombat ||
          (isCurIn && !hasCurInDose(char)) ||
          relicAlreadyClaimed;

        let buttonLabel = choice.label || choice.id;
        let buttonTitle;
        if (isFightChoice && combatDefeatLocked) {
          buttonLabel = "☠ Return to Defeated Combat / Evacuate to Haven";
          buttonTitle = `Resume your defeated Round ${activeCombatRound} snapshot (${liveHp.hp}/${liveHp.maxHp} HP) to stabilize with a Medi-Kit or evacuate to Haven.`;
        } else if (isFightChoice && activeCombat) {
          buttonLabel = `⚔ Resume Active Combat (Round ${activeCombatRound})`;
          buttonTitle = `Resume your live Round ${activeCombatRound} combat with current HP, ammo, status effects, and companion state intact.`;
        } else if (blockedByActiveCombat && combatDefeatLocked) {
          buttonTitle = "Combat defeat must be resolved first — stabilize with a Medi-Kit or evacuate to Haven.";
        } else if (blockedByActiveCombat) {
          buttonTitle = `Combat In Progress — Round ${activeCombatRound}. Resume active combat to finish or flee.`;
        } else if (isExamineLab && !relicAlreadyClaimed) {
          buttonLabel = "❖ Examine Relic in Field (Chart A/B/C)";
          buttonTitle = "Inspect this Ancient relic right here in the field without leaving your hex.";
        } else if (isCurIn && !hasCurInDose(char)) {
          buttonTitle = "Requires a Cur-In Dose in inventory";
        } else if (relicAlreadyClaimed) {
          buttonLabel = "Relic Already Identified";
          buttonTitle = "This relic has already been identified or removed from your pack.";
        }

        const btnChildren = [];
        if (style === "signature" && choice.signature_tag) {
          btnChildren.push(
            el("span", { className: "signature-choice-tag" }, `⚡ ${choice.signature_tag}`)
          );
        }
        btnChildren.push(buttonLabel);

        return el(
          "button",
          {
            type: "button",
            className: btnClass,
            dataset: { choiceId: String(choice.id || "") },
            disabled,
            title: buttonTitle,
            onClick: (e) => handleEventChoice(choice, ev, e.currentTarget),
          },
          ...btnChildren
        );
      });

      if (activeCombat && !hasFightChoice) {
        choiceButtons.unshift(
          el(
            "button",
            {
              type: "button",
              className: combatDefeatLocked ? "btn btn-danger" : "btn btn-primary",
              disabled: state.loading,
              onClick: () => ctx.navigate("#combat"),
            },
            combatDefeatLocked
              ? "☠ Return to Defeated Combat / Evacuate to Haven"
              : `⚔ Resume Active Combat (Round ${activeCombatRound})`
          )
        );
      }

      // Offer quick inline relic examination if explorer carries unidentified relics & event isn't blocking combat
      if (
        packRelics > 0 &&
        !hasActiveExamineChoice &&
        !activeCombat &&
        !isEncounterBlocking(ev, expedition)
      ) {
        choiceButtons.push(
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary",
              disabled: state.loading,
              onClick: (e) => openInlineFieldExaminer({ trigger: e.currentTarget }),
            },
            `❖ Examine Pack Relic (${packRelics})`
          )
        );
      }

      return el(
        "section",
        {
          className: `panel expedition-event-card event-type-${ev.event_type || "travel"}`,
        },
        sceneBanner,
        el(
          "div",
          { className: "expedition-event-head" },
          el("h2", {}, ev.title || "Wasteland Event"),
          el(
            "div",
            { className: "card-meta" },
            activeCombat
              ? renderStatusPill(
                  combatDefeatLocked
                    ? `Combat Defeat — HP ${liveHp.hp}/${liveHp.maxHp}`
                    : `Combat In Progress — Round ${activeCombatRound}`,
                  combatDefeatLocked ? "danger" : "warn",
                  () => ctx.navigate("#combat")
                )
              : null,
            eventTerrain ? el("span", { className: "badge" }, formatTerrainLabel(eventTerrain)) : null
          )
        ),
        creatureBlock,
        mutantFloraBlock,
        dialogueBlock,
        flavorText ? el("p", { className: "expedition-event-flavor" }, flavorText) : null,
        campfireBlock,
        banterBlock,
        mechanicsText ? el("p", { className: "expedition-event-mechanics" }, mechanicsText) : null,
        choiceButtons.length > 0
          ? el("div", { className: "expedition-choice-row" }, ...choiceButtons)
          : null
      );
    }

    function renderCampfireOverlay() {
      const ov = state.campfireOverlay;
      if (!ov) return null;
      const artWrap = el("div", { className: "campfire-overlay-art" });
      const artImg = el("img", {
        src: ov.scene_image || "/assets/images/scenes/scene-wasteland-campfire.webp",
        alt: ov.title || "Wasteland Night Camp",
        loading: "lazy",
        onError: () => {
          artWrap.hidden = true;
        },
      });
      artWrap.appendChild(artImg);
      return el(
        "section",
        { className: "panel expedition-campfire-overlay" },
        el(
          "div",
          { className: "expedition-event-head" },
          el("h3", {}, ov.title || "Wasteland Reflection"),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              onClick: () => {
                state.campfireOverlay = null;
                render();
              },
            },
            "Close"
          )
        ),
        artWrap,
        el("p", { className: "expedition-event-flavor" }, ov.reflection || ""),
        ov.companion_banter?.line
          ? el(
              "p",
              { className: "expedition-event-mechanics" },
              `${ov.companion_banter.speaker}: “${ov.companion_banter.line}”`
            )
          : null
      );
    }

    function renderFallenCallout(char, expedition = null) {
      const activeCombat = expedition
        ? getActiveCombatForHex(
            char,
            expedition,
            state.activeEvent || expedition.pending_event
          )
        : null;
      const liveHp = getLiveCombatHpInfo(char, activeCombat);
      if (liveHp.defeatLocked) {
        return el(
          "div",
          {
            className: "expedition-banner is-danger expedition-fallen-callout",
            role: "alert",
          },
          el(
            "div",
            { className: "expedition-fallen-copy" },
            el("strong", {}, "Combat Defeat Pending — Travel, Scavenging, Camp & End Expedition Locked"),
            el(
              "span",
              {},
              `${char.name || "Explorer"} fell in combat (HP ${liveHp.hp}/${liveHp.maxHp}). Return to the defeated combat to stabilize with a Medi-Kit or evacuate to Haven Med-Bay.`
            )
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-danger btn-sm",
              onClick: () => ctx.navigate("#combat"),
            },
            "Return to Defeated Combat / Evacuate →"
          )
        );
      }
      if (!isExplorerFallen(char)) return null;
      return el(
        "div",
        {
          className: "expedition-banner is-danger expedition-fallen-callout",
          role: "alert",
        },
        el(
          "div",
          { className: "expedition-fallen-copy" },
          el("strong", {}, "Explorer Fallen — Travel, Scavenging & Camp Locked"),
          el(
            "span",
            {},
            `${char.name || "Explorer"} is down (0 HP / fatal affliction). Stabilize in Haven's Med-Bay or Return Home & End Expedition to evacuate.`
          )
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            onClick: () => ctx.navigate("#haven/bays"),
          },
          "Haven Med-Bay →"
        )
      );
    }

    function renderFieldActionBar(char, expedition) {
      const curHex = findCurrentHex(expedition);
      const isSettlement = curHex?.poi === "settlement";
      const alreadyScavenged = Boolean(curHex?.scavenged);
      const activeCombat = getActiveCombatForHex(
        char,
        expedition,
        state.activeEvent || expedition.pending_event
      );
      const liveHp = getLiveCombatHpInfo(char, activeCombat);
      const combatDefeatLocked = liveHp.defeatLocked;
      const fallenLocked = isExplorerFallen(char) || combatDefeatLocked;
      const delveLocked = Boolean(getActiveVaultDelve(expedition));
      const encounterLocked = isEncounterBlocking(state.activeEvent, expedition) || Boolean(activeCombat);
      const scavengeDisabled =
        state.loading || fallenLocked || encounterLocked || delveLocked || isSettlement || alreadyScavenged;

      return el(
        "section",
        { className: "panel expedition-actions" },
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            disabled: scavengeDisabled,
            onClick: handleScavenge,
          },
          alreadyScavenged
            ? "Hex Scavenged"
            : isSettlement
              ? "Safe Haven"
              : "Scavenge Hex (+1 Watch)"
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary",
            disabled: state.loading || fallenLocked || encounterLocked || delveLocked,
            onClick: handleCamp,
          },
          "Make Camp (Rest to Dawn)"
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary",
            disabled: state.loading || fallenLocked,
            title: "Scan the horizon and radio static for the compass bearing to the Sector Vault Spire",
            onClick: () => handleCampfireMoment("star_chart"),
          },
          "Star-Chart Bearing"
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary",
            disabled: state.loading || fallenLocked,
            title: "Log an in-character campfire moment & Companion Robot chatter",
            onClick: () => handleCampfireMoment("reflect"),
          },
          "Campfire Moment"
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary btn-sm",
            onClick: () => openExplorerDossierDialog(char),
          },
          "Field Dossier"
        ),
        combatDefeatLocked
          ? el(
              "span",
              { className: "muted", style: "width: 100%; font-size: 0.8rem;" },
              "Combat defeat must be resolved — return to defeated combat to stabilize with a Medi-Kit or evacuate to Haven."
            )
          : fallenLocked
            ? el(
                "span",
                { className: "muted", style: "width: 100%; font-size: 0.8rem;" },
                "Explorer is fallen — stabilize at Haven Med-Bay or Return Home & End Expedition."
              )
            : delveLocked
              ? el(
                  "span",
                  { className: "muted", style: "width: 100%; font-size: 0.8rem;" },
                  DELVE_LOCK_MESSAGE
                )
              : encounterLocked
                ? el(
                    "span",
                    { className: "muted", style: "width: 100%; font-size: 0.8rem;" },
                    "Resolve the active encounter in the event panel before marching, scavenging, or camping."
                  )
                : null
      );
    }

    function renderFieldDrawer(char, expedition) {
      const inv = Array.isArray(char.inventory) ? char.inventory : [];
      const activeInvSlots = inv
        .map((item, index) => ({ item, index }))
        .filter(({ item }) => item && Number(item.quantity ?? 1) > 0);
      const relicCount = countUnidentifiedRelics(inv);
      const contracts = Array.isArray(expedition.contracts)
        ? expedition.contracts
        : Array.isArray(state.haven?.contracts)
          ? state.haven.contracts
          : [];
      const readyClaims = contracts.filter((c) => c.completed && !c.claimed).length;
      const journalEntries = Array.isArray(char.campaign_journal) ? char.campaign_journal : [];
      const atHaven = isStandingAtHavenHex(expedition);
      const poisonHaz = findFirstPoisonHazard(char);
      const isWounded = Number(char.current_hp ?? 0) < Number(char.max_hp ?? 1);

      const tabDefs = [
        {
          id: "pack",
          label: `Field Pack (${activeInvSlots.length})${relicCount > 0 ? ` · ❖${relicCount}` : ""}`,
        },
        {
          id: "contracts",
          label: `Contracts (${contracts.length})${readyClaims > 0 ? ` · ★${readyClaims}` : ""}`,
        },
        {
          id: "journal",
          label: `Field Journal (${journalEntries.length})`,
        },
      ];

      let panelContent = null;

      if (state.drawerTab === "pack") {
        const revNum = Number.isInteger(Number(char.inventory_revision))
          ? Number(char.inventory_revision)
          : 0;
        const logKey = `${char.id}:${revNum}`;
        if (state.logisticsLoadedForKey !== logKey && state.logisticsErrorForKey !== logKey) {
          ensureFieldLogistics(char);
        }
        const fieldReloadPanel =
          state.logistics && state.logistics.char_id === char.id
            ? renderLogisticsReloadPanel({
                character: char,
                logistics: state.logistics,
                ctx,
                compact: true,
                onBeforeSync: (res) => {
                  if (res?.character) {
                    state.character = res.character;
                    if (res.character.expedition_state) {
                      state.expedition = res.character.expedition_state;
                    }
                  }
                  if (res?.logistics) {
                    state.logistics = res.logistics;
                    const nextRev = Number.isInteger(Number(res.character?.inventory_revision))
                      ? Number(res.character.inventory_revision)
                      : Number(res.logistics.inventory_revision ?? 0);
                    state.logisticsLoadedForKey = `${char.id}:${nextRev}`;
                    state.logisticsErrorForKey = null;
                  }
                },
                onChanged: async (res) => {
                  if (!res) {
                    state.logisticsLoadedForKey = null;
                    state.logisticsErrorForKey = null;
                    await reloadExpeditionStateQuietly();
                    return;
                  }
                  render();
                },
              })
            : null;
        const eqWeapons = Array.isArray(char.equipped_weapons) ? char.equipped_weapons : [];
        const equippedBar = el(
          "div",
          {
            className: "card-meta",
            style: "margin-bottom: 10px; padding-bottom: 8px; border-bottom: 1px solid var(--line);",
          },
          el(
            "span",
            { className: "badge badge-gold" },
            `Weapon: ${eqWeapons.length > 0 ? eqWeapons.map((w) => w.name).join(", ") : "Improvised Club"}`
          ),
          el(
            "span",
            { className: "badge" },
            `Armor: ${char.equipped_armor?.name || "None"} (AC ${char.armor_class ?? 10})`
          ),
          char.equipped_shield ? el("span", { className: "badge badge-ok" }, "Shield (-1 AC)") : null
        );

        if (activeInvSlots.length === 0) {
          panelContent = el(
            "div",
            {},
            equippedBar,
            fieldReloadPanel,
            el(
              "p",
              { className: "muted", style: "margin: 4px 0;" },
              "Your field pack is empty. Scavenge ruins or resupply at Haven Outpost."
            )
          );
        } else {
          const rows = activeInvSlots.map(({ item, index }) => {
            const meta = classifyPackItem(item, state.outfitterLookup);
            const cond = parseConditionFromNotes(item.notes);
            const actions = [];

            if (meta.isRelic) {
              actions.push(
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary btn-chip",
                    disabled: state.loading,
                    onClick: (e) =>
                      openInlineFieldExaminer({
                        inventoryIndex: index,
                        expectedRelicName: item.name,
                        trigger: e.currentTarget,
                      }),
                  },
                  "Examine"
                )
              );
            } else if (meta.equippable) {
              const shieldAlreadyOn = meta.equipKind === "shield" && Boolean(char.equipped_shield);
              actions.push(
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-chip",
                    disabled: state.loading || shieldAlreadyOn,
                    title: shieldAlreadyOn ? "Shield already equipped" : `Equip ${item.name}`,
                    onClick: () => handlePackEquip(index, item.item_uid || null),
                  },
                  shieldAlreadyOn ? "Equipped" : "Equip"
                )
              );
            } else if (meta.isMediKit) {
              actions.push(
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary btn-chip",
                    disabled: state.loading || !isWounded,
                    title: isWounded ? "Use Medi-Kit to heal 3d6 HP" : "Already at full HP",
                    onClick: handlePackMediKit,
                  },
                  isWounded ? "Use Medi-Kit" : "Full HP"
                )
              );
            } else if (meta.isCurIn && poisonHaz) {
              actions.push(
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary btn-chip",
                    disabled: state.loading,
                    onClick: () =>
                      handleAntidote({ useCurIn: true, hazardId: poisonHaz.id || null }),
                  },
                  "Use Cur-In"
                )
              );
            } else if (meta.isAntidote && poisonHaz) {
              actions.push(
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary btn-chip",
                    disabled: state.loading,
                    onClick: () =>
                      handleAntidote({
                        useCurIn: false,
                        intensity: Number(poisonHaz.intensity || 8),
                        hazardId: poisonHaz.id || null,
                      }),
                  },
                  "Treat Poison"
                )
              );
            }

            return el(
              "div",
              { className: "haven-supply-row" },
              el(
                "div",
                { className: "item-with-icon", style: "flex: 1 1 200px; min-width: 0;" },
                buildItemIcon(item, meta.kind, "is-sm"),
                el(
                  "div",
                  { style: "min-width: 0;" },
                  el(
                    "div",
                    { className: "card-meta", style: "gap: 6px; align-items: center;" },
                    el("strong", { style: "font-size: 0.86rem;" }, item.name),
                    el("span", { className: "badge" }, `×${item.quantity ?? 1}`),
                    cond
                      ? el(
                          "span",
                          { className: "badge badge-gold" },
                          `${cond.condition} (${cond.chance_of_functioning}%)`
                        )
                      : null
                  ),
                  item.notes
                    ? el("p", { className: "muted", style: "margin: 2px 0 0; font-size: 0.76rem;" }, item.notes)
                    : null
                )
              ),
              actions.length > 0 ? el("div", { className: "card-meta" }, ...actions) : null
            );
          });
          panelContent = el(
            "div",
            {},
            equippedBar,
            fieldReloadPanel,
            el("div", { className: "haven-supply-list" }, ...rows)
          );
        }
      } else if (state.drawerTab === "contracts") {
        if (contracts.length === 0) {
          panelContent = el(
            "div",
            {},
            el("p", { className: "muted" }, "No active sector contracts posted yet."),
            atHaven
              ? el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    onClick: () => ctx.navigate("#haven/cantina"),
                  },
                  "Visit Haven Cantina"
                )
              : null
          );
        } else {
          panelContent = el(
            "div",
            { className: "haven-contract-list", style: "display: flex; flex-direction: column; gap: 8px;" },
            ...contracts.map((c) => {
              const prog = Number(c.progress || 0);
              const target = Math.max(1, Number(c.target || 1));
              const pct = Math.min(100, Math.round((prog / target) * 100));
              return el(
                "article",
                { className: `haven-contract-card${c.completed ? " is-complete" : ""}` },
                el(
                  "div",
                  { className: "haven-contract-head" },
                  el("strong", {}, c.title),
                  el(
                    "span",
                    { className: c.claimed ? "badge badge-ok" : c.completed ? "badge badge-gold" : "badge" },
                    c.claimed ? "Claimed" : c.completed ? "Ready to Claim!" : `${prog}/${target}`
                  )
                ),
                el("p", { className: "muted" }, `${c.patron}: ${c.description}`),
                el(
                  "div",
                  { className: "combat-hp-track haven-contract-track" },
                  el("div", { className: "combat-hp-fill hp-ok", style: `width: ${pct}%;` })
                ),
                el(
                  "div",
                  { className: "haven-contract-foot" },
                  el(
                    "span",
                    { className: "badge badge-gold" },
                    `+${c.reward_domars} Domars · +${c.reward_xp} XP`
                  ),
                  c.claimed
                    ? null
                    : c.completed
                      ? atHaven
                        ? el(
                            "button",
                            {
                              type: "button",
                              className: "btn btn-primary btn-sm",
                              disabled: state.loading,
                              onClick: () => handleContractAction("claim_contract", c.id),
                            },
                            "Claim Bounty"
                          )
                        : el(
                            "span",
                            { className: "muted", style: "font-size: 0.78rem;" },
                            "Auto-pays on Return Home or at Haven (0,0)"
                          )
                      : !c.accepted && atHaven
                        ? el(
                            "button",
                            {
                              type: "button",
                              className: "btn btn-secondary btn-sm",
                              disabled: state.loading,
                              onClick: () => handleContractAction("accept_contract", c.id),
                            },
                            "Accept Contract"
                          )
                        : el("span", { className: "muted", style: "font-size: 0.78rem;" }, "Tracking in field")
                )
              );
            })
          );
        }
      } else {
        panelContent =
          journalEntries.length === 0
            ? el(
                "p",
                { className: "muted expedition-journal-empty" },
                "No field log entries recorded yet. March across the sector to chronicle your expedition."
              )
            : el(
                "div",
                { className: "expedition-journal-list" },
                ...journalEntries.slice(0, 24).map((entry) => {
                  const watchTxt = formatWatchLabel(entry.watch, entry.watch_label);
                  return el(
                    "article",
                    { className: "expedition-journal-entry" },
                    el(
                      "div",
                      { className: "expedition-journal-meta" },
                      el("span", { className: "badge badge-gold" }, `Day ${entry.day ?? 1} · ${watchTxt}`),
                      entry.terrain
                        ? el("span", { className: "badge" }, formatTerrainLabel(entry.terrain))
                        : null,
                      entry.hex_coord
                        ? el("span", { className: "muted expedition-journal-coord" }, entry.hex_coord)
                        : null
                    ),
                    entry.title ? el("h4", { className: "expedition-journal-title" }, entry.title) : null,
                    entry.flavor ? el("p", { className: "expedition-journal-flavor" }, entry.flavor) : null,
                    entry.mechanics ? el("p", { className: "expedition-journal-mech" }, entry.mechanics) : null
                  );
                })
              );
      }

      return el(
        "section",
        { className: "panel field-drawer" },
        el(
          "div",
          { className: "field-drawer-tabs", role: "tablist", "aria-label": "Field pack, contracts, and journal" },
          ...tabDefs.map((tab) => {
            const active = state.drawerTab === tab.id;
            return el(
              "button",
              {
                type: "button",
                role: "tab",
                "aria-selected": String(active),
                className: `btn ${active ? "btn-primary" : "btn-secondary"} btn-sm`,
                onClick: () => {
                  if (state.drawerTab !== tab.id) {
                    state.drawerTab = tab.id;
                    ctx.audio?.playSfx("panel_shift");
                    render();
                  }
                },
              },
              tab.label
            );
          })
        ),
        el("div", { className: "field-drawer-panel", role: "tabpanel" }, panelContent)
      );
    }

function formatSlugLabel(raw) {
  const txt = String(raw || "").trim();
  if (!txt) return "";
  if (txt.includes(" ") && txt !== txt.toLowerCase()) return txt;
  return txt
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

function renderSectorMemoryStrip(expedition) {
  const mem = expedition?.frontier_memory_snapshot;
  if (!mem || typeof mem !== "object") return null;
  const timesDeployed = Math.max(0, Number(mem.times_deployed ?? 0));
  const hasFaction = Boolean(mem.controlling_faction);
  const boonUnlocked = Boolean(mem.boon_unlocked);
  if (timesDeployed < 1 && !hasFaction && !boonUnlocked) {
    return null;
  }

  const parts = [];
  if (timesDeployed >= 1) {
    parts.push(`Deployment #${timesDeployed + 1}`);
  }
  if (mem.vault_cleared) {
    parts.push("Vault Cleared");
  }
  if (boonUnlocked) {
    parts.push(
      mem.sector_boon?.name ? `Boon Active: ${mem.sector_boon.name}` : "Boon Active"
    );
  }
  if (hasFaction) {
    parts.push(`Contested: ${formatSlugLabel(mem.controlling_faction)}`);
  }
  if (Array.isArray(mem.remembered_landmarks) && mem.remembered_landmarks.length > 0) {
    const cnt = mem.remembered_landmarks.length;
    parts.push(`${cnt} Known Landmark${cnt === 1 ? "" : "s"}`);
  }
  if (parts.length === 0) return null;

  return el(
    "div",
    {
      className: "sector-memory-strip",
      role: "status",
      "aria-label": "Persistent Sector Memory",
    },
    el("span", { className: "sector-memory-strip-tag" }, "Sector Memory"),
    el("span", { className: "sector-memory-strip-text" }, parts.join(" · "))
  );
}

    function renderExpeditionSosPanel(char, expedition) {
      if (!char || !char.id || !expedition) return null;
      if (!isExplorerFallen(char) && !isExplorerInStasis(char)) return null;

      const curQ = Number(expedition.current_q ?? 0);
      const curR = Number(expedition.current_r ?? 0);
      const activeBeaconId = expedition.distress_beacon_id || null;

      if (activeBeaconId) {
        return el(
          "div",
          {
            id: "expedition-sos-panel",
            className: "expedition-sos-panel is-active",
            role: "status",
          },
          el(
            "div",
            { className: "expedition-sos-copy" },
            el(
              "strong",
              {},
              `📡 SOS Distress Beacon Active at (${curQ}, ${curR}) — Switch to another Explorer at Haven to launch a Rescue Expedition!`
            ),
            el(
              "span",
              { className: "muted" },
              "Your pack, equipped relics, Domars, companion robot, and vehicles remain locked safely until extracted."
            )
          ),
          el(
            "button",
            {
              type: "button",
              id: "expedition-cancel-beacon-btn",
              className: "btn btn-secondary btn-sm",
              disabled: state.loading,
              onClick: async () => {
                await runExpeditionRequest(
                  `/api/shared-haven/${encodeURIComponent(char.id)}/cancel-beacon`,
                  {},
                  "Cancelling SOS Distress Beacon…",
                  (res) => {
                    state.expedition =
                      res.character?.expedition_state || state.expedition;
                    showToast("SOS Distress Beacon cancelled.", "ok", 3000);
                  }
                );
              },
            },
            "Cancel SOS Beacon"
          )
        );
      }

      return el(
        "div",
        {
          id: "expedition-sos-panel",
          className: "expedition-sos-panel",
          role: "region",
          "aria-label": "Emergency SOS Distress Beacon",
        },
        el(
          "div",
          { className: "expedition-sos-copy" },
          el(
            "strong",
            {},
            `Emergency Colony Extraction Available at (${curQ}, ${curR})`
          ),
          el(
            "span",
            { className: "muted" },
            "Broadcast a distress transponder so another Explorer from Broken Spindle can haul you home with 100% of your gear intact."
          )
        ),
        el(
          "button",
          {
            type: "button",
            id: "expedition-drop-beacon-btn",
            className: "btn btn-danger btn-sm",
            disabled: state.loading,
            onClick: async () => {
              await runExpeditionRequest(
                `/api/shared-haven/${encodeURIComponent(char.id)}/drop-beacon`,
                {},
                "Broadcasting SOS Distress Beacon…",
                (res) => {
                  state.expedition =
                    res.character?.expedition_state || state.expedition;
                  ctx.audio?.playSfx("hazard_alarm");
                  showToast(
                    res.summary ||
                      `SOS Distress Beacon active at (${curQ}, ${curR})!`,
                    "gold",
                    4400
                  );
                }
              );
            },
          },
          "📡 Drop SOS Distress Beacon (Save Gear for Roster Rescue)"
        )
      );
    }

    function renderRescueMissionBanner(expedition) {
      const rm = expedition?.rescue_mission;
      if (!rm || rm.completed) return null;
      return el(
        "div",
        {
          id: "expedition-rescue-banner",
          className: "expedition-rescue-banner",
          role: "status",
        },
        el(
          "div",
          { className: "expedition-rescue-copy" },
          el(
            "strong",
            {},
            `🚑 RESCUE MISSION: Extract ${rm.fallen_char_name || "Survivor"} at (${rm.target_q ?? 0}, ${rm.target_r ?? 0})`
          ),
          el(
            "span",
            { className: "expedition-rescue-threat" },
            `Guarding Threat: ${rm.threat_creature_name || "Wasteland Predator"}`
          )
        ),
        el("span", { className: "badge badge-gold" }, "+300 XP · +120D Bounty")
      );
    }

    function renderCockpitHeader(expedition) {
      const watchTxt = formatWatchLabel(expedition.watch, expedition.watch_label);
      const difficulty = resolveDifficulty(expedition);
      const objectiveDone = Boolean(expedition.objective_completed);
      const weather = expedition.weather || null;
      const weatherBadge = formatWeatherMechanicBadge(weather);
      const contracts = Array.isArray(expedition.contracts) ? expedition.contracts : [];
      const readyClaims = contracts.filter((c) => c.completed && !c.claimed).length;
      const activeCombat = getActiveCombatForHex(
        state.character,
        expedition,
        state.activeEvent || expedition.pending_event
      );
      const liveHp = getLiveCombatHpInfo(state.character, activeCombat);
      const rationsCount = countTrailRationsFromInventory(state.character?.inventory);

      return el(
        "header",
        { className: "expedition-cockpit-header" },
        el(
          "div",
          { className: "expedition-cockpit-row" },
          el(
            "div",
            { className: "expedition-cockpit-title" },
            el("span", { className: "eyebrow" }, "Wasteland Expedition · 2471 AD"),
            el("h1", {}, expedition.sector_name || "Uncharted Gamma Sector")
          ),
          el(
            "div",
            { className: "expedition-cockpit-badges" },
            activeCombat
              ? renderStatusPill(
                  liveHp.defeatLocked
                    ? `HP ${liveHp.hp}/${liveHp.maxHp} (Fallen in Combat — Evacuate)`
                    : `HP ${liveHp.hp}/${liveHp.maxHp} (In Combat · Rd ${liveHp.round})`,
                  liveHp.defeatLocked ? "danger" : "warn",
                  () => ctx.navigate("#combat")
                )
              : null,
            activeCombat && !liveHp.defeatLocked
              ? renderStatusPill(
                  `Combat In Progress — Round ${liveHp.round}`,
                  "warn",
                  () => ctx.navigate("#combat")
                )
              : null,
            renderStatusPill(difficulty, difficultyTone(difficulty)),
            expedition.active_sector_nemesis &&
              String(expedition.active_sector_nemesis.status || "").toLowerCase() !== "defeated" &&
              !expedition.nemesis_clashed_this_run
              ? renderStatusPill(
                  `☠ Rival Crew Hunting Here: ${expedition.active_sector_nemesis.display_name || expedition.active_sector_nemesis.leader_name}`,
                  "danger"
                )
              : null,
            renderStatusPill(`Day ${expedition.day ?? 1} · ${watchTxt}`, "gold"),
            weatherBadge
              ? el(
                  "span",
                  {
                    className: `status-pill is-${weatherBadge.tone} expedition-weather-badge`,
                    title: weatherBadge.title,
                  },
                  weatherBadge.label
                )
              : null,
            renderStatusPill(`Steps: ${expedition.steps_taken ?? 0}`, "default"),
            renderStatusPill(`Rations: ${rationsCount}`, rationsCount > 0 ? "ok" : "warn"),
            readyClaims > 0
              ? renderStatusPill(
                  `★ ${readyClaims} Contract Ready`,
                  "ok",
                  () => {
                    state.drawerTab = "contracts";
                    render();
                  }
                )
              : null,
            renderStatusPill(
              objectiveDone ? "♛ Vault Breached" : "♛ Objective: Ancient Vault",
              objectiveDone ? "ok" : "warn"
            )
          )
        ),
        renderRescueMissionBanner(expedition),
        renderSectorMemoryStrip(expedition),
        weather?.atmosphere
          ? el(
              "p",
              { className: "expedition-weather-line muted" },
              `${weather.atmosphere}${weather.hint ? ` ${weather.hint}` : ""}`
            )
          : null
      );
    }

    function renderFinaleDestinyCallout(char) {
      const spine = state.haven?.spine_status || char?.solo_campaign?.spine || null;
      const finaleReady =
        !spine?.finale_completed &&
        Boolean(state.finaleUnlockedNow || spine?.finale_vault_cleared);
      if (!finaleReady) return null;
      return el(
        "div",
        { className: "vault-finale-cta-bar", role: "status" },
        el(
          "p",
          { className: "vault-extract-copy" },
          "★ Apocalypse Core Breached! Head to Haven Outpost to choose the fate of the 2322 Signal and claim your permanent Victor Title."
        ),
        el(
          "button",
          {
            type: "button",
            id: "expedition-finale-destiny-btn",
            className: "btn btn-primary btn-sm",
            onClick: () => ctx.navigate("#haven"),
          },
          "Choose Your Finale Destiny"
        )
      );
    }

    function renderActiveCockpit(char, expedition) {
      const watchSlug = WATCH_SLUGS[Number(expedition.watch || 2)] || "morning";
      const weatherId = expedition.weather?.id || "clear_sky";
      const activeDelve = getActiveVaultDelve(expedition);
      const activeCombat = getActiveCombatForHex(
        char,
        expedition,
        state.activeEvent || expedition.pending_event
      );
      const spineStatus =
        state.haven?.spine_status || char?.solo_campaign?.spine || null;
      const goalTracker = buildActiveGoalTracker({
        character: char,
        haven: state.haven,
        expedition,
        activeCombat,
        spineStatus,
        context: "expedition",
        onNavigate: ctx.navigate,
        onAction: (action) => {
          if (action === "contracts") {
            state.drawerTab = "contracts";
            ctx.audio?.playSfx("panel_shift");
            render();
          } else if (action === "delve") {
            focusVaultDelveStage();
          }
        },
      });
      const primaryStageNode = activeDelve
        ? el(
            "div",
            { id: "vault-delve-stage", tabindex: "-1" },
            renderVaultDelvePanel({
              delve: activeDelve,
              character: char,
              expedition,
              activeCombat,
              loading: state.loading,
              onAction: handleVaultDelveAction,
              onExtract: handleVaultDelveExtract,
              onLaunchGuardianCombat: handleLaunchDelveGuardianCombat,
              onExamineRelic: (trigger) => openInlineFieldExaminer({ trigger }),
              onOpenFinale: () => ctx.navigate("#haven"),
              onOpenCrtHack: ({ room, delve }) => {
                openVaultHackTerminalModal({
                  ctx,
                  charId: char.id,
                  room,
                  delve,
                  onResolved: (verifyRes) => {
                    if (verifyRes && verifyRes.hack_token) {
                      handleVaultDelveAction("tech_override", {
                        crtHackToken: verifyRes.hack_token,
                      });
                    }
                  },
                  onQuickRoll: () => {
                    handleVaultDelveAction("tech_override");
                  },
                });
              },
              ctx,
            })
          )
        : renderEventCard(char, expedition);

      const convoyLocked =
        isExplorerFallen(char) ||
        Boolean(activeCombat) ||
        Boolean(activeDelve) ||
        isEncounterBlocking(state.activeEvent, expedition);
      const convoyBar = renderExpeditionConvoyBar({
        expedition,
        char,
        ctx,
        locked: convoyLocked,
        onUpdated: async (res) => {
          if (res?.expedition) {
            state.expedition = res.expedition;
          } else if (res?.character?.expedition_state) {
            state.expedition = res.character.expedition_state;
          }
          if (res?.character) {
            state.character = res.character;
            if (typeof ctx.refreshActiveExplorerHud === "function") {
              ctx.refreshActiveExplorerHud(res.character);
            }
          }
          render();
        },
      });

      const cockpit = el(
        "div",
        {
          className: `expedition-cockpit watch-${watchSlug} weather-${weatherId}`,
          dataset: { watch: watchSlug, weather: weatherId },
        },
        renderCockpitHeader(expedition),
        goalTracker,
        convoyBar,
        !activeDelve ? renderFinaleDestinyCallout(char) : null,
        state.errorMessage
          ? el("div", { className: "expedition-banner is-danger" }, state.errorMessage)
          : null,
        state.noticeBanner
          ? el(
              "div",
              { className: `expedition-banner is-${state.noticeBanner.tone || "gold"}` },
              state.noticeBanner.text
            )
          : null,
        el(
          "div",
          { className: "expedition-grid" },
          renderHexMapPanel(char, expedition),
          el(
            "div",
            { className: "expedition-side-col" },
            renderFallenCallout(char, expedition),
            renderExpeditionSosPanel(char, expedition),
            renderXpMilestoneCallout(char),
            renderSurvivalStrip(char),
            primaryStageNode,
            renderCampfireOverlay(),
            renderFieldActionBar(char, expedition),
            renderFieldGearConsole({
              character: char,
              expedition,
              fieldAbilities: state.fieldAbilities,
              ctx,
              onUpdated: async (res) => {
                if (res?.expedition) {
                  state.expedition = res.expedition;
                  state.activeEvent = res.expedition.pending_event || state.activeEvent;
                }
                if (res?.haven) {
                  state.haven = res.haven;
                }
                if (Array.isArray(res?.field_abilities)) {
                  state.fieldAbilities = res.field_abilities;
                }
                if (res?.character) {
                  state.character = res.character;
                }
                syncAtmosphereAndHud(state.character);
                render();
              },
            }),
            renderFieldDrawer(char, expedition)
          )
        )
      );
      container.append(cockpit);
    }

    function render() {
      if (!state.mounted) return;
      clearEl(container);

      const char = state.character;
      if (!char || !char.id) {
        renderNoExplorerView();
        return;
      }

      if (!state.expedition) {
        renderReadyAtHavenBridge(char);
        return;
      }

      renderActiveCockpit(char, state.expedition);
    }

    state.unsubscribeChar = ctx.onActiveCharacterChange((nextChar) => {
      if (!state.mounted) return;
      const nextId = nextChar?.id || null;
      const currentTargetId = state.loadedCharId || state.character?.id || null;
      if (nextId !== currentTargetId) {
        state.activeEvent = null;
        state.noticeBanner = null;
        state.finaleUnlockedNow = false;
        state.errorMessage = null;
        state.campfireOverlay = null;
        state.confirmingEndExpedition = false;
        state.logistics = null;
        state.logisticsLoadedForKey = null;
        state.logisticsErrorForKey = null;
        loadExpeditionForCharacter(nextChar);
      } else if (nextChar) {
        state.character = nextChar;
        if (nextChar.expedition_state) {
          state.expedition = nextChar.expedition_state;
        }
        render();
      }
    });

    if (state.character && state.character.id) {
      await loadExpeditionForCharacter(state.character);
    } else {
      syncAtmosphereAndHud(null);
      render();
    }
  },
};
