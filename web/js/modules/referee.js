/**
 * Gamma World 1st Edition (1978) — Physical Tabletop Referee Screen & Campaign Prep Binder.
 *
 * Two focused pillars:
 *   1. Run the Table (#referee/live): 1978 Lookup Matrices & Quick Rules, Live Encounter & Paper-Dice
 *      HP Tracker, Multi-PC Group Hazards / Quick Mutations / Salvage / Batch XP.
 *   2. Campaign Prep (#referee/prep): Location & Ruin Generator, Treasure Hoards & Spoiler-Free
 *      Read-Aloud Handouts, NPC & Envoy Forge, Session Prep Packets Binder (+ Printable Markdown Export),
 *      and Reference Library (Bestiary, Workshop, Artifact Vault, Cryptic Alliances Dossier).
 *
 * Strictly safe DOM rendering via ui_shared.js (zero innerHTML, zero null passed to native .append()).
 */

import {
  buildAllianceMedallion,
  buildItemIcon,
  clearEl,
  copyTextToClipboard,
  el,
  renderStatusPill,
  showToast,
} from "/web/js/ui_shared.js?v=20";

let cachedReference = null;
let cachedMatrices = null;
let cachedCreatures = null;

const LIVE_TRACKER_STORAGE_KEY = "gw_referee_live_tracker_v1";
const MAX_GROUP_HAZARD_TARGETS = 50;
const VALID_LIVE_TABS = new Set(["screen", "encounters", "table"]);
const VALID_PREP_TABS = new Set(["locations", "hoards", "npcs", "packets", "library"]);

// Persistent in-session Referee table state (survives tab switches & browser reloads cleanly)
const refState = {
  hydratedFromStorage: false,
  pillar: "live", // "live" | "prep"
  liveTab: "screen", // "screen" | "encounters" | "table"
  prepTab: "locations", // "locations" | "hoards" | "npcs" | "packets" | "library"
  matrixTab: "m1", // "m1" | "m2" | "mental" | "hazards" | "quick"
  libraryTab: "bestiary", // "bestiary" | "workshop" | "artifacts" | "alliances"

  // Live Encounter & HP Tracker
  encounterTerrain: "ruins",
  encounterPartySize: 4,
  encounterIncludeSalvage: true,
  currentEncounterCard: null,
  trackerCombatants: [], // [{ uid, label, sourceName, ac, hd, max_hp, current_hp, energy_screen_hp, energy_screen_max_hp, down, notes }]
  trackerUidSeq: 0,
  lastAllianceCheck: null,

  // Table Hazards, Mutations, Salvage, Batch XP
  hazardType: "radiation",
  hazardIntensity: 10,
  hazardSource: "Wasteland Hot-Zone",
  hazardParalytic: false,
  hazardImmediateManifest: false,
  hazardApplyToSheets: false,
  hazardTargets: [
    { uid: 1, char_id: null, name: "Explorer 1", constitution: 12, anti_rad_serum: false },
    { uid: 2, char_id: null, name: "Explorer 2", constitution: 10, anti_rad_serum: false },
  ],
  hazardTargetSeq: 2,
  hazardPickerId: "",
  lastGroupHazard: null,

  quickMutCategory: "physical",
  quickMutCount: 1,
  lastQuickMutations: null,

  lastQuickSalvage: null,
  lastQuickArtifact: null,
  lastQuickMysteryPrompt: "",

  batchXpSelectedIds: new Set(),
  batchXpAmount: 500,
  batchXpReason: "Session Exploration & Encounters",
  lastBatchXpResult: null,

  // Campaign Prep Generators
  locKind: "random",
  locTerrain: "ruins",
  locSeed: "",
  lastLocation: null,

  hoardTier: "ruin_locker",
  hoardSeed: "",
  lastHoard: null,

  npcArchetype: "random",
  npcAllianceSlug: "",
  npcSeed: "",
  lastNpc: null,

  // Session Prep Packets Binder
  packets: [],
  activePacketSlug: "",
  activePacket: null,
  packetsLoaded: false,
  packetDrafts: {}, // slug -> { title, campaign_name, session_number, sector_notes, referee_notes, dirty }
};

const LOCATION_KINDS = [
  { id: "random", label: "Random (All 1978 Sites)" },
  { id: "village", label: "Wasteland Village (50–500)" },
  { id: "tribe", label: "Semi-Nomadic Tribe" },
  { id: "band", label: "Nomadic Band" },
  { id: "river_city", label: "River / Coastal City" },
  { id: "mech_land", label: "Mech-Land (Robot Farm)" },
  { id: "ancient_building", label: "Ancient Building" },
  { id: "fortification", label: "Ancient Fortification (25% Borgs)" },
  { id: "spaceport", label: "Ruined Spaceport" },
];

const HOARD_TIERS = [
  { id: "scavenger_pack", label: "Scavenger Pack (Low)" },
  { id: "ruin_locker", label: "Ruin Locker (Standard)" },
  { id: "military_armory", label: "Military Armory (High)" },
  { id: "vault_hoard", label: "Ancient Vault Hoard (Major)" },
];

const NPC_ARCHETYPES = [
  { id: "random", label: "Random Wastelander" },
  { id: "psh", label: "Pure Strain Human (+3 CH)" },
  { id: "humanoid", label: "Mutated Humanoid" },
  { id: "mutated_animal", label: "Mutated Animal" },
];

function fmtSigned(value) {
  const n = Number(value || 0);
  return n > 0 ? `+${n}` : String(n);
}

function makeNumberOptions(min, max, selectedVal) {
  const opts = [];
  for (let i = min; i <= max; i += 1) {
    opts.push(el("option", { value: String(i), selected: i === selectedVal }, String(i)));
  }
  return opts;
}

function makeStatPill(label, value) {
  return el(
    "span",
    { className: "char-mod-pill" },
    el("span", { className: "char-mod-label" }, label),
    el("strong", { className: "char-mod-val" }, String(value))
  );
}

function classifyMatrixCell(val) {
  const s = String(val ?? "").trim().toUpperCase();
  if (s === "D" || s === "D*") return "ref-matrix-cell-lethal";
  if (s === "M" || s === "M*") return "ref-matrix-cell-mut";
  if (s === "NE" || s === "-" || s === "—" || s === "NONE") return "ref-matrix-cell-safe";
  if (s === "A") return "ref-matrix-cell-safe";
  return "";
}

function threatBadgeClass(level) {
  const l = String(level || "").toLowerCase();
  if (l === "deadly") return "badge badge-danger";
  if (l === "dangerous") return "badge badge-warn";
  if (l === "moderate") return "badge badge-gold";
  if (l === "low") return "badge badge-ok";
  return "badge";
}

function downloadMarkdownFile(filename, markdownText) {
  const blob = new Blob([markdownText], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = el("a", { href: url, download: filename });
  document.body.append(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function formatNpcPlainText(npc) {
  const a = npc.attributes || {};
  const muts = (npc.mutations || []).map((m) => `${m.name}${m.is_defect ? " (Defect)" : ""}`).join(", ");
  const lines = [
    `${npc.name} — ${npc.role} (${npc.species})`,
    `HP ${npc.max_hp} | AC ${npc.armor_class} | PS ${a.physical_strength} DX ${a.dexterity} CN ${a.constitution} IN ${a.intelligence} MS ${a.mental_strength} CH ${a.charisma}`,
    `Gear: ${npc.weapon?.name || "Unarmed"} (${npc.weapon?.damage_dice || npc.weapon?.damage || "1d4"}), ${npc.armor?.name || "Unarmored"}${npc.shield ? " + Shield" : ""}`,
    muts ? `Mutations: ${muts}` : "Mutations: None (Pure Strain Human)",
    `Alliance: ${npc.alliance?.name || "Independent"} | Secret Sign: ${npc.alliance?.secret_sign || "None"}`,
    `Attitude: ${npc.attitude?.demeanor || "Neutral"} (${npc.attitude?.reaction || ""})`,
    `Motivation: ${npc.motivation || ""}`,
    `Rumor Hook: ${npc.rumor_hook || ""}`,
  ];
  return lines.join("\n");
}

function buildAllianceDetailBlock(alliance) {
  const aliasesText =
    alliance.aliases && alliance.aliases.length > 0
      ? `Also known as: ${alliance.aliases.join(", ")}`
      : "";

  return el(
    "div",
    { className: "encounter-box" },
    el(
      "div",
      { className: "referee-alliance-head" },
      buildAllianceMedallion(alliance, {
        className: "referee-alliance-emblem",
        fallbackGlyph: alliance.emblem || "⚑",
      }),
      el("h4", {}, alliance.name)
    ),
    aliasesText ? el("p", { className: "muted" }, aliasesText) : null,
    el("p", {}, alliance.summary || ""),
    el(
      "dl",
      { className: "stats" },
      el("div", {}, el("dt", {}, "Goals"), el("dd", {}, alliance.goals || "—")),
      el("div", {}, el("dt", {}, "Locations"), el("dd", {}, alliance.headquarters_or_locations || "—")),
      el("div", {}, el("dt", {}, "Secret Sign"), el("dd", {}, alliance.secret_sign || "—")),
      el("div", {}, el("dt", {}, "Attitude"), el("dd", {}, alliance.attitude || "—"))
    ),
    el("p", { className: "muted" }, `Membership: ${alliance.membership || "—"}`)
  );
}

function saveLiveTrackerState() {
  try {
    const payload = {
      encounterCard: refState.currentEncounterCard || null,
      combatants: (refState.trackerCombatants || []).map((c) => ({
        uid: Number(c.uid || 0),
        label: String(c.label || "Combatant"),
        sourceName: String(c.sourceName || "Creature"),
        ac: String(c.ac ?? "—"),
        hd: String(c.hd ?? "—"),
        max_hp: Math.max(1, Number(c.max_hp ?? 1)),
        current_hp: Math.max(0, Number(c.current_hp ?? 0)),
        energy_screen_hp: Math.max(0, Number(c.energy_screen_hp ?? 0)),
        energy_screen_max_hp: Math.max(0, Number(c.energy_screen_max_hp ?? 0)),
        down: Boolean(c.down || Number(c.current_hp ?? 0) <= 0),
        notes: String(c.notes || ""),
      })),
      activePacketSlug: String(refState.activePacketSlug || ""),
      liveSubtab: String(refState.liveTab || "screen"),
      prepSubtab: String(refState.prepTab || "locations"),
      updatedAt: Date.now(),
    };
    localStorage.setItem(LIVE_TRACKER_STORAGE_KEY, JSON.stringify(payload));
  } catch {
    // ignore storage quota or privacy-mode errors
  }
}

function restoreLiveTrackerState() {
  if (refState.hydratedFromStorage) return;
  refState.hydratedFromStorage = true;
  try {
    const raw = localStorage.getItem(LIVE_TRACKER_STORAGE_KEY);
    if (!raw) return;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") return;

    if (parsed.encounterCard && typeof parsed.encounterCard === "object") {
      refState.currentEncounterCard = parsed.encounterCard;
    }
    if (Array.isArray(parsed.combatants)) {
      let maxUid = 0;
      refState.trackerCombatants = parsed.combatants
        .filter((c) => c && typeof c === "object")
        .map((c, idx) => {
          const parsedUid = Number(c.uid);
          const uid = Number.isFinite(parsedUid) && parsedUid > 0 ? parsedUid : idx + 1;
          if (uid > maxUid) maxUid = uid;
          const maxHp = Math.max(1, Number(c.max_hp ?? c.hp ?? 1));
          const curHp =
            c.current_hp !== undefined && c.current_hp !== null
              ? Math.max(0, Math.min(maxHp, Number(c.current_hp)))
              : maxHp;
          const screenMax = Math.max(0, Number(c.energy_screen_max_hp ?? c.energy_screen_hp ?? 0));
          const screenCur = Math.max(
            0,
            Math.min(screenMax, Number(c.energy_screen_hp ?? screenMax))
          );
          return {
            uid,
            label: String(c.label || `Combatant #${idx + 1}`),
            sourceName: String(c.sourceName || c.label || "Creature"),
            ac: String(c.ac ?? "—"),
            hd: String(c.hd ?? "—"),
            max_hp: maxHp,
            current_hp: curHp,
            energy_screen_hp: screenCur,
            energy_screen_max_hp: screenMax,
            down: Boolean(c.down || curHp <= 0),
            notes: String(c.notes || ""),
          };
        });
      refState.trackerUidSeq = Math.max(refState.trackerUidSeq, maxUid);
    }
    if (typeof parsed.activePacketSlug === "string" && parsed.activePacketSlug.trim()) {
      refState.activePacketSlug = parsed.activePacketSlug.trim();
    }
    if (VALID_LIVE_TABS.has(parsed.liveSubtab)) {
      refState.liveTab = parsed.liveSubtab;
    }
    if (VALID_PREP_TABS.has(parsed.prepSubtab)) {
      refState.prepTab = parsed.prepSubtab;
    }
  } catch {
    // ignore malformed persisted state
  }
}

function hasActiveTrackedCombat() {
  return Array.isArray(refState.trackerCombatants) && refState.trackerCombatants.length > 0;
}

function normalizeSavedEncounterCombatants(enc) {
  const cs = enc?.combat_summary && typeof enc.combat_summary === "object" ? enc.combat_summary : null;
  const sourceName = String(cs?.name || enc?.name || "Prepared Encounter");
  const ac = cs?.armor_class ?? "—";
  const hd = cs?.hit_dice ?? "—";
  const defaultScreen = Math.max(0, Number(cs?.energy_screen_hp ?? 0));
  const rawList = Array.isArray(enc?.combatants) ? enc.combatants : [];

  if (rawList.length > 0) {
    return {
      sourceName,
      ac,
      hd,
      combatants: rawList.map((unit, idx) => {
        const maxHp = Math.max(1, Number(unit?.max_hp ?? unit?.hp ?? 1));
        const curHp =
          unit?.current_hp !== undefined && unit?.current_hp !== null
            ? Math.max(0, Math.min(maxHp, Number(unit.current_hp)))
            : maxHp;
        const screenHp = Math.max(0, Number(unit?.energy_screen_hp ?? defaultScreen));
        return {
          index: unit?.index ?? idx + 1,
          label: unit?.label || `${sourceName} #${unit?.index ?? idx + 1}`,
          max_hp: maxHp,
          current_hp: curHp,
          energy_screen_hp: screenHp,
          notes: String(unit?.notes || ""),
        };
      }),
    };
  }

  if (cs && Number(cs.total_hp || 0) > 0) {
    const maxHp = Math.max(1, Number(cs.total_hp));
    return {
      sourceName,
      ac,
      hd,
      combatants: [
        {
          index: 1,
          label: `${sourceName} #1`,
          max_hp: maxHp,
          current_hp: maxHp,
          energy_screen_hp: defaultScreen,
          notes: "",
        },
      ],
    };
  }

  return { sourceName, ac, hd, combatants: [] };
}

function cleanupPrintPacketRoot() {
  const existing = document.getElementById("gw-print-packet-root");
  if (existing) {
    existing.remove();
  }
  document.body.classList.remove("is-printing-packet");
}

function collectPacketArtifacts(packetData) {
  const collected = [];
  if (!packetData || typeof packetData !== "object") return collected;
  for (const hoard of packetData.hoards || []) {
    if (hoard && typeof hoard === "object") {
      for (const art of hoard.artifacts || []) {
        if (art && typeof art === "object") collected.push(art);
      }
    }
  }
  for (const loc of packetData.locations || []) {
    const art = loc?.feature_cache?.artifact;
    if (art && typeof art === "object") collected.push(art);
  }
  for (const enc of packetData.encounters || []) {
    const art = enc?.salvage?.matched_artifact;
    if (art && typeof art === "object") collected.push(art);
  }
  return collected;
}

function buildPrintedHpRow(unit, idx) {
  const label = String(unit?.label || `Combatant #${idx + 1}`);
  const maxHp = Math.max(1, Number(unit?.max_hp ?? unit?.hp ?? 1));
  const screenHp = Math.max(0, Number(unit?.energy_screen_hp ?? 0));
  const stepSize = maxHp <= 15 ? 1 : maxHp <= 120 ? 5 : maxHp <= 300 ? 10 : 25;
  const boxes = [];
  for (let mark = stepSize; mark < maxHp; mark += stepSize) {
    boxes.push(el("span", { className: "print-hp-checkbox" }, `☐ ${mark}`));
  }
  boxes.push(el("span", { className: "print-hp-checkbox" }, `☐ ${maxHp}`));

  const screenNodes = [];
  if (screenHp > 0) {
    const screenStep = screenHp <= 25 ? 5 : screenHp <= 120 ? 10 : 25;
    for (let s = screenStep; s < screenHp; s += screenStep) {
      screenNodes.push(el("span", { className: "print-hp-checkbox print-hp-screen" }, `☐ S${s}`));
    }
    screenNodes.push(el("span", { className: "print-hp-checkbox print-hp-screen" }, `☐ S${screenHp}`));
  }

  return el(
    "div",
    { className: "print-hp-row" },
    el(
      "div",
      { className: "print-hp-row-head" },
      el("strong", {}, label),
      el(
        "span",
        { className: "print-hp-summary" },
        `${maxHp} HP${screenHp > 0 ? ` · Energy Screen ${screenHp} HP` : ""} · Current: _____ / ${maxHp}`
      )
    ),
    el("div", { className: "print-hp-grid" }, ...boxes),
    screenNodes.length > 0
      ? el("div", { className: "print-hp-grid print-hp-screen-row" }, el("span", { className: "print-meta-label" }, "Screen: "), ...screenNodes)
      : null
  );
}

function buildPrintPacketDom(packetData, markdownText = "") {
  const root = el("section", {
    id: "gw-print-packet-root",
    className: "print-packet-root",
    "aria-label": "Printable Session Prep Packet",
  });

  if (!packetData || typeof packetData !== "object") {
    const mdText = String(markdownText || "");
    const splitIdx = mdText.indexOf("# PLAYER READ-ALOUD HANDOUTS");
    const refPart = splitIdx >= 0 ? mdText.slice(0, splitIdx).trim() : mdText;
    const playerPart = splitIdx >= 0 ? mdText.slice(splitIdx).trim() : "";

    root.append(
      el(
        "div",
        { className: "print-doc-section" },
        el("p", { className: "print-kicker" }, "GAMMA WORLD (1978) · REFEREE EYES ONLY"),
        el("pre", { className: "print-markdown-block" }, refPart || "No packet content available.")
      )
    );
    if (playerPart) {
      root.append(
        el("div", { className: "print-page-break" }),
        el(
          "div",
          { className: "print-doc-section" },
          el("p", { className: "print-kicker" }, "GAMMA WORLD (1978) · PLAYER READ-ALOUD HANDOUTS"),
          el("pre", { className: "print-markdown-block" }, playerPart)
        )
      );
    }
    return root;
  }

  const title = String(packetData.title || "Gamma World Session Prep Packet").trim();
  const campaignName = String(packetData.campaign_name || "Gamma World 2471").trim();
  const sessionNum = packetData.session_number || 1;
  const sectorNotes = String(packetData.sector_notes || "").trim();
  const refNotes = String(packetData.referee_notes || "").trim();
  const locations = Array.isArray(packetData.locations) ? packetData.locations : [];
  const encounters = Array.isArray(packetData.encounters) ? packetData.encounters : [];
  const npcs = Array.isArray(packetData.npcs) ? packetData.npcs : [];
  const hoards = Array.isArray(packetData.hoards) ? packetData.hoards : [];
  const handouts = Array.isArray(packetData.handouts) ? packetData.handouts : [];

  // Document Header
  root.append(
    el(
      "header",
      { className: "print-doc-header" },
      el("p", { className: "print-kicker" }, "GAMMA WORLD · FIRST EDITION (1978) · SESSION PREP PACKET"),
      el("h1", { className: "print-doc-title" }, title),
      el("p", { className: "print-doc-meta" }, `Campaign: ${campaignName} · Session #${sessionNum}`)
    )
  );

  // ================= SECTION 1: REFEREE EYES ONLY =================
  const refSec = el(
    "div",
    { className: "print-doc-section print-referee-section" },
    el(
      "div",
      { className: "print-section-banner" },
      el("h2", {}, "SECTION 1: REFEREE EYES ONLY"),
      el("p", {}, "Confidential Referee guide — secrets, alliances, monster HP grids, NPC stats, and true Ancient artifact identities.")
    )
  );

  if (sectorNotes) {
    refSec.append(
      el(
        "div",
        { className: "print-card" },
        el("h3", {}, "Sector & Setting Notes"),
        el("p", { className: "print-prewrap" }, sectorNotes)
      )
    );
  }

  if (refNotes) {
    refSec.append(
      el(
        "div",
        { className: "print-card" },
        el("h3", {}, "Referee Private Notes"),
        el("p", { className: "print-prewrap" }, refNotes)
      )
    );
  }

  // Locations
  refSec.append(el("h3", { className: "print-subhead" }, `Prepared Locations & Ruins (${locations.length})`));
  if (locations.length === 0) {
    refSec.append(el("p", { className: "print-muted" }, "No prepared locations attached."));
  } else {
    locations.forEach((loc, idx) => {
      if (!loc || typeof loc !== "object") return;
      const alliance = loc.controlling_alliance || {};
      const leader = loc.leader || {};
      const borg = loc.borg_guard_check || {};
      const cache = loc.feature_cache || {};
      const popLabel =
        loc.warrior_count !== null && loc.warrior_count !== undefined
          ? `${loc.population ?? 0} (${loc.warrior_count} armed)`
          : String(loc.population ?? 0);

      const detailItems = [
        el("li", {}, el("strong", {}, "State & Population: "), `${loc.operational_state || "Active"} · Pop ${popLabel}`),
        el(
          "li",
          {},
          el("strong", {}, "Controlling Alliance: "),
          `${alliance.name || "Independent"}${alliance.presence ? ` (${alliance.presence})` : ""} · Secret Sign: ${alliance.secret_sign || "None"}`
        ),
        leader.name
          ? el(
              "li",
              {},
              el("strong", {}, "Local Leader: "),
              `${leader.title ? `${leader.title} ` : ""}${leader.name} (${leader.species_or_type || ""}${leader.demeanor ? `; ${leader.demeanor}` : ""})`
            )
          : null,
        el(
          "li",
          {},
          el("strong", {}, "Security & Radiation: "),
          `${loc.security_stage_label || `Stage ${loc.security_stage_id || 1}`} · Ambient Rad Intensity ${loc.ambient_radiation_intensity ?? 0}`
        ),
        borg.applicable
          ? el(
              "li",
              {},
              el("strong", {}, "25% Borg Guard Check: "),
              borg.present
                ? `ACTIVE — ${borg.count || 1}× ${borg.unit || "Defense/Attack Borg"} (Roll ${borg.roll}/100; ${borg.stats_summary || ""})`
                : `Clear (Roll ${borg.roll}/100 > 25%)`
            )
          : null,
      ].filter(Boolean);

      const hooks = Array.isArray(loc.adventure_hooks) ? loc.adventure_hooks : [];
      const cacheArt = cache.artifact && typeof cache.artifact === "object" ? cache.artifact : null;

      refSec.append(
        el(
          "article",
          { className: "print-card" },
          el(
            "h4",
            {},
            `${idx + 1}. ${loc.name || `Location #${idx + 1}`} (${loc.kind_label || loc.kind || "Site"} — ${loc.terrain_label || loc.terrain || ""})`
          ),
          el("ul", { className: "print-list" }, ...detailItems),
          hooks.length > 0
            ? el(
                "div",
                { className: "print-subblock" },
                el("strong", {}, "Adventure Hooks:"),
                el("ul", { className: "print-list" }, ...hooks.map((h) => el("li", {}, String(h))))
              )
            : null,
          el(
            "p",
            { className: "print-small" },
            el("strong", {}, "Loot Cache: "),
            `${cache.domars ?? 0} Domars`,
            Array.isArray(cache.curiosities) && cache.curiosities.length > 0
              ? ` · Curiosities: ${cache.curiosities.join(", ")}`
              : "",
            cacheArt
              ? ` · Secret Relic: ${cacheArt.secret_name || "Unknown"} (Chart ${cacheArt.chart || "A"}, ${cacheArt.identification_xp ?? 0} ID XP)`
              : ""
          )
        )
      );
    });
  }

  // Encounters with Printed HP Checkbox Grids
  refSec.append(el("h3", { className: "print-subhead" }, `Prepared Encounters & HP Checkbox Grids (${encounters.length})`));
  if (encounters.length === 0) {
    refSec.append(el("p", { className: "print-muted" }, "No prepared encounters attached."));
  } else {
    encounters.forEach((enc, idx) => {
      if (!enc || typeof enc !== "object") return;
      const dist = enc.starting_distance || {};
      const surp = enc.surprise || {};
      const react = enc.reaction || {};
      const cs = enc.combat_summary || null;
      const units = Array.isArray(enc.combatants) ? enc.combatants : [];
      const attacksText = (cs?.attacks || [])
        .map((a) => `${a.count > 1 ? `${a.count}× ` : ""}${a.name} (${a.damage_dice || "?"})`)
        .join("; ");
      const salvage = enc.salvage && typeof enc.salvage === "object" ? enc.salvage : null;

      refSec.append(
        el(
          "article",
          { className: "print-card" },
          el(
            "h4",
            {},
            `${idx + 1}. ${enc.name || `Encounter #${idx + 1}`} (${enc.terrain_label || enc.terrain || ""}${enc.roll !== undefined && enc.roll !== null ? `, d20=${enc.roll}` : ""})`
          ),
          el(
            "p",
            { className: "print-small" },
            el("strong", {}, "Distance: "),
            `${dist.meters ?? "?"}m · `,
            el("strong", {}, "Surprise: "),
            `${surp.summary || "Roll 1d6"} · `,
            el("strong", {}, "Reaction: "),
            `${react.demeanor || react.reaction || "Uncertain"}`
          ),
          cs
            ? el(
                "p",
                { className: "print-small" },
                el("strong", {}, "Stats: "),
                `AC ${cs.armor_class ?? "?"} · HD ${cs.hit_dice ?? "?"} · Move ${cs.movement ?? "?"} · MS ${cs.mental_strength ?? "?"}`,
                attacksText ? ` · Attacks: ${attacksText}` : ""
              )
            : null,
          units.length > 0
            ? el("div", { className: "print-hp-list" }, ...units.map((u, uIdx) => buildPrintedHpRow(u, uIdx)))
            : el("p", { className: "print-muted" }, "No active combatants rolled for this encounter."),
          salvage
            ? el(
                "p",
                { className: "print-small" },
                el("strong", {}, "Victory Salvage: "),
                `${salvage.domars ?? 0} Domars · d100=${salvage.salvage_roll ?? "?"} (${salvage.salvage_description || ""})`,
                salvage.matched_artifact
                  ? ` · Secret Artifact: ${salvage.matched_artifact.secret_name || "Unknown"} (Chart ${salvage.matched_artifact.chart || "A"}, ${salvage.matched_artifact.identification_xp ?? 0} ID XP)`
                  : ""
              )
            : null
        )
      );
    });
  }

  // NPCs
  refSec.append(el("h3", { className: "print-subhead" }, `Prepared NPCs & Envoys (${npcs.length})`));
  if (npcs.length === 0) {
    refSec.append(el("p", { className: "print-muted" }, "No prepared NPCs attached."));
  } else {
    npcs.forEach((npc, idx) => {
      if (!npc || typeof npc !== "object") return;
      const a = npc.attributes || {};
      const muts = Array.isArray(npc.mutations) ? npc.mutations : [];
      const mutSummary =
        muts.length > 0
          ? muts.map((m) => `${m.name}${m.is_defect ? " (Defect)" : ""}`).join(", ")
          : "None (Pure Strain Human)";

      refSec.append(
        el(
          "article",
          { className: "print-card" },
          el("h4", {}, `${idx + 1}. ${npc.name || `NPC #${idx + 1}`} — ${npc.role || "Wanderer"} (${npc.species || npc.character_type || "NPC"})`),
          el(
            "p",
            { className: "print-small" },
            el("strong", {}, "Combat: "),
            `HP ${npc.max_hp ?? "?"} (Current: _____) · AC ${npc.armor_class ?? "?"} · PS ${a.physical_strength ?? "?"} DX ${a.dexterity ?? "?"} CN ${a.constitution ?? "?"} IN ${a.intelligence ?? "?"} MS ${a.mental_strength ?? "?"} CH ${a.charisma ?? "?"}`
          ),
          el(
            "p",
            { className: "print-small" },
            el("strong", {}, "Gear: "),
            `${npc.weapon?.name || "Unarmed"} (${npc.weapon?.damage_dice || npc.weapon?.damage || "1d4"}), ${npc.armor?.name || "Unarmored"}${npc.shield ? " + Shield" : ""}`
          ),
          el("p", { className: "print-small" }, el("strong", {}, "Mutations: "), mutSummary),
          el(
            "p",
            { className: "print-small" },
            el("strong", {}, "Alliance: "),
            `${npc.alliance?.name || "Independent"} (Secret Sign: ${npc.alliance?.secret_sign || "None"}) · `,
            el("strong", {}, "Attitude: "),
            `${npc.attitude?.demeanor || "Neutral"}`
          ),
          el(
            "p",
            { className: "print-small" },
            el("strong", {}, "Motivation: "),
            `${npc.motivation || "—"}`,
            npc.rumor_hook ? ` · Rumor Hook: ${npc.rumor_hook}` : ""
          )
        )
      );
    });
  }

  // Treasure Hoards & Secret Artifact Key
  refSec.append(el("h3", { className: "print-subhead" }, `Treasure Hoards & Secret Artifact Key (${hoards.length})`));
  if (hoards.length === 0) {
    refSec.append(el("p", { className: "print-muted" }, "No prepared treasure hoards attached."));
  } else {
    hoards.forEach((hoard, idx) => {
      if (!hoard || typeof hoard !== "object") return;
      const arts = Array.isArray(hoard.artifacts) ? hoard.artifacts : [];
      const curios = Array.isArray(hoard.salvage_curiosities) ? hoard.salvage_curiosities : [];
      refSec.append(
        el(
          "article",
          { className: "print-card" },
          el("h4", {}, `${idx + 1}. ${hoard.tier_label || hoard.tier || "Treasure Hoard"}`),
          el(
            "p",
            { className: "print-small" },
            el("strong", {}, "Currency: "),
            `${hoard.domars ?? 0} Domars, ${hoard.gold ?? 0} Gold (${hoard.total_currency_domars ?? 0} Domars total)`
          ),
          curios.length > 0
            ? el(
                "ul",
                { className: "print-list" },
                ...curios.map((c) => el("li", {}, `[d100=${c.salvage_roll ?? "?"}] ${c.description || ""} (${c.condition?.condition || "Fair"})`))
              )
            : null,
          arts.length > 0
            ? el(
                "div",
                { className: "print-subblock" },
                el("strong", {}, "Secret Artifact Identities (Referee Key):"),
                el(
                  "ul",
                  { className: "print-list" },
                  ...arts.map((art, aIdx) => {
                    const cond = art.condition || {};
                    const condStr =
                      typeof cond === "object"
                        ? `${cond.condition || "Fair"} (${cond.chance_of_functioning ?? 40}%)`
                        : String(cond);
                    const specs = [
                      art.weapon_class !== null && art.weapon_class !== undefined ? `WC ${art.weapon_class}` : "",
                      art.armor_class !== null && art.armor_class !== undefined ? `AC ${art.armor_class}` : "",
                      art.damage || "",
                      art.range || "",
                      art.power_source || "",
                    ]
                      .filter(Boolean)
                      .join(" · ");
                    return el(
                      "li",
                      {},
                      el("strong", {}, `${aIdx + 1}. ${art.secret_name || "Unknown Artifact"}`),
                      ` — Chart ${art.chart || "A"} · ${condStr} · ${art.identification_xp ?? 0} ID XP`,
                      specs ? ` [${specs}]` : "",
                      art.referee_notes ? ` — ${art.referee_notes}` : ""
                    );
                  })
                )
              )
            : el("p", { className: "print-muted" }, "No Ancient artifacts in this hoard.")
        )
      );
    });
  }

  root.append(refSec);

  // Explicit Page Break before Spoiler-Free Player Handouts
  root.append(el("div", { className: "print-page-break" }));

  // ================= SECTION 2: PLAYER READ-ALOUD HANDOUTS (ZERO SPOILERS) =================
  const playerSec = el(
    "div",
    { className: "print-doc-section print-player-section" },
    el(
      "div",
      { className: "print-section-banner" },
      el("h2", {}, "SECTION 2: PLAYER READ-ALOUD HANDOUTS"),
      el("p", {}, `${title} · Campaign: ${campaignName} · Session #${sessionNum} — Spoiler-Free Handouts`)
    )
  );

  const locReadAlouds = locations.filter(
    (loc) => loc && typeof loc === "object" && String(loc.player_read_aloud || "").trim()
  );
  if (locReadAlouds.length > 0) {
    playerSec.append(el("h3", { className: "print-subhead" }, "Location Descriptions (Read Aloud)"));
    for (const loc of locReadAlouds) {
      playerSec.append(
        el(
          "article",
          { className: "print-readaloud-card" },
          el("h4", {}, loc.name || "Wasteland Site"),
          el("p", {}, String(loc.player_read_aloud).trim())
        )
      );
    }
  }

  // Strictly spoiler-free 2471 mystery relic descriptions — ZERO secret artifact names!
  const allArtifacts = collectPacketArtifacts(packetData);
  if (allArtifacts.length > 0) {
    playerSec.append(el("h3", { className: "print-subhead" }, "Unidentified Ancient Relics (2471 Sensory Descriptions)"));
    allArtifacts.forEach((art, idx) => {
      const cond = art.condition || {};
      const condLabel = typeof cond === "object" ? cond.condition || "Fair" : String(cond || "Fair");
      const chartLabel = String(art.chart || "A");
      const mysteryDesc =
        String(art.player_read_aloud || "").trim() ||
        `A weathered pre-Collapse artifact in ${condLabel} condition with cryptic markings and recessed controls.`;
      playerSec.append(
        el(
          "article",
          { className: "print-readaloud-card" },
          el("h4", {}, `Unidentified Relic #${idx + 1} (Condition: ${condLabel} · Complexity Chart ${chartLabel})`),
          el("p", {}, mysteryDesc)
        )
      );
    });
  }

  if (handouts.length > 0) {
    playerSec.append(el("h3", { className: "print-subhead" }, "Player Handouts"));
    handouts.forEach((ho, idx) => {
      if (ho && typeof ho === "object") {
        playerSec.append(
          el(
            "article",
            { className: "print-readaloud-card" },
            el("h4", {}, String(ho.title || `Handout #${idx + 1}`)),
            el("p", {}, String(ho.body || ho.text || "").trim())
          )
        );
      } else if (typeof ho === "string" && ho.trim()) {
        playerSec.append(
          el(
            "article",
            { className: "print-readaloud-card" },
            el("h4", {}, `Handout #${idx + 1}`),
            el("p", {}, ho.trim())
          )
        );
      }
    });
  }

  if (locReadAlouds.length === 0 && allArtifacts.length === 0 && handouts.length === 0) {
    playerSec.append(
      el("p", { className: "print-muted" }, "No player read-aloud handouts are attached to this packet yet.")
    );
  }

  root.append(playerSec);
  return root;
}

function printExportedPacket(packetData, markdownText = "") {
  cleanupPrintPacketRoot();
  const printRoot = buildPrintPacketDom(packetData, markdownText);
  document.body.append(printRoot);
  document.body.classList.add("is-printing-packet");

  let cleaned = false;
  const finishCleanup = () => {
    if (cleaned) return;
    cleaned = true;
    cleanupPrintPacketRoot();
  };
  window.addEventListener("afterprint", finishCleanup, { once: true });
  window.print();
}

function openExportPacketModal(exported, ctx, packetData = null) {
  const mdText = String(exported?.markdown || "");
  const slug = String(exported?.slug || "session-packet");

  const copyBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-primary btn-sm",
      onClick: async (ev) => {
        const ok = await copyTextToClipboard(mdText, ev.currentTarget);
        if (ok) {
          showToast("Copied printable Markdown packet to clipboard.", "ok");
        }
      },
    },
    "Copy Markdown"
  );

  const downloadBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-secondary btn-sm",
      onClick: () => {
        downloadMarkdownFile(`${slug}.md`, mdText);
        showToast(`Downloaded ${slug}.md`, "ok");
      },
    },
    "Download .md"
  );

  const printBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-secondary btn-sm",
      onClick: () => printExportedPacket(packetData, mdText),
    },
    "Print Packet"
  );

  // Split preview nicely into Referee Eyes Only & Player Read-Aloud sections when marker exists
  const splitIdx = mdText.indexOf("# PLAYER READ-ALOUD HANDOUTS");
  const refSection = splitIdx >= 0 ? mdText.slice(0, splitIdx).trim() : mdText;
  const playerSection = splitIdx >= 0 ? mdText.slice(splitIdx).trim() : "";

  const content = el(
    "div",
    { className: "characters-body export-packet-preview" },
    el("div", { className: "char-form-actions", style: "margin-bottom: 10px;" }, copyBtn, downloadBtn, printBtn),
    el(
      "div",
      { className: "ref-eyes-only-box" },
      el("p", { className: "eyebrow" }, "Referee Eyes Only (Preview)"),
      el("pre", { className: "export-packet-pre", style: "white-space: pre-wrap; margin: 6px 0 0; font-family: ui-monospace, monospace; font-size: 0.78rem; max-height: 260px; overflow-y: auto;" }, refSection)
    ),
    playerSection ? el("div", { className: "print-page-break" }) : null,
    playerSection
      ? el(
          "div",
          { className: "ref-readaloud-box", style: "margin-top: 10px;" },
          el("p", { className: "eyebrow" }, "Player Read-Aloud Handouts (Spoiler-Free)"),
          el("pre", { className: "export-packet-pre", style: "white-space: pre-wrap; margin: 6px 0 0; font-family: Georgia, serif; font-style: normal; font-size: 0.84rem; max-height: 220px; overflow-y: auto;" }, playerSection)
        )
      : null
  );

  ctx.openDialog({
    title: exported?.title || "Session Prep Packet Export",
    subtitle: "Separated Referee Eyes Only & Spoiler-Free Player Handouts",
    content,
  });
}

export const refereeModule = {
  title: "Referee & Campaign Prep",
  supportsSubroutes: true,

  unmount() {
    cleanupPrintPacketRoot();
    if (typeof this._unmountEmbedded === "function") {
      try {
        this._unmountEmbedded();
      } catch {
        // ignore embedded unmount error
      }
      this._unmountEmbedded = null;
    }
  },

  async mount(container, ctx) {
    this.unmount();
    restoreLiveTrackerState();

    const { apiJson } = ctx;
    let mounted = true;
    const prevUnmount = this.unmount.bind(this);
    this.unmount = () => {
      mounted = false;
      prevUnmount();
    };

    ctx.setAtmosphericContext?.({ location: "referee", watch: "day" });

    // Apply incoming subroute cleanly (preserving restored liveTab/prepTab on reload)
    const incomingSub = String(ctx.subroute || "live").toLowerCase();
    if (incomingSub === "prep") {
      refState.pillar = "prep";
    } else if (incomingSub === "bestiary") {
      refState.pillar = "prep";
      refState.prepTab = "library";
      refState.libraryTab = "bestiary";
    } else if (incomingSub === "workshop") {
      refState.pillar = "prep";
      refState.prepTab = "library";
      refState.libraryTab = "workshop";
    } else if (incomingSub === "artifacts") {
      refState.pillar = "prep";
      refState.prepTab = "library";
      refState.libraryTab = "artifacts";
    } else if (incomingSub === "combat") {
      refState.pillar = "live";
      refState.liveTab = "encounters";
    } else {
      refState.pillar = "live";
    }

    // Load baseline datasets once
    clearEl(container);
    container.append(
      el("section", { className: "panel", style: "margin-top: 16px;" }, el("p", { className: "muted" }, "Loading 1978 Referee Screen & Campaign Binder…"))
    );

    try {
      const tasks = [];
      if (!cachedReference) {
        tasks.push(apiJson("/api/referee/reference").then((d) => { cachedReference = d; }));
      }
      if (!cachedMatrices) {
        tasks.push(apiJson("/api/referee/matrices").then((d) => { cachedMatrices = d; }));
      }
      if (!cachedCreatures) {
        tasks.push(
          apiJson("/api/creatures")
            .then((d) => {
              cachedCreatures = Array.isArray(d)
                ? [...d].sort((a, b) => a.name.localeCompare(b.name))
                : [];
            })
            .catch(() => { cachedCreatures = []; })
        );
      }
      if (!refState.packetsLoaded) {
        tasks.push(
          apiJson("/api/referee/packets")
            .then((list) => {
              refState.packets = Array.isArray(list) ? list : [];
              refState.packetsLoaded = true;
              if (!refState.activePacketSlug && refState.packets.length > 0) {
                refState.activePacketSlug = refState.packets[0].slug;
              }
            })
            .catch(() => {
              refState.packets = [];
              refState.packetsLoaded = true;
            })
        );
      }
      await Promise.all(tasks);

      if (refState.activePacketSlug && (!refState.activePacket || refState.activePacket.slug !== refState.activePacketSlug)) {
        try {
          refState.activePacket = await apiJson(
            `/api/referee/packets/${encodeURIComponent(refState.activePacketSlug)}`
          );
        } catch {
          refState.activePacket = null;
          refState.activePacketSlug = refState.packets[0]?.slug || "";
          if (refState.activePacketSlug) {
            try {
              refState.activePacket = await apiJson(
                `/api/referee/packets/${encodeURIComponent(refState.activePacketSlug)}`
              );
            } catch {
              refState.activePacket = null;
              refState.activePacketSlug = "";
            }
          }
          saveLiveTrackerState();
        }
      }
    } catch (err) {
      if (!mounted) return;
      clearEl(container);
      container.append(
        el("div", { className: "char-banner char-banner-error", style: "margin-top: 16px;" }, err.message || "Failed to initialize Referee tables.")
      );
      return;
    }

    if (!mounted) return;

    // Helper: Draft tracking for unsaved packet metadata across re-renders & 409 conflicts
    function getPacketDraft(pkt) {
      if (!pkt || !pkt.slug) return null;
      return refState.packetDrafts[pkt.slug] || null;
    }

    function ensurePacketDraft(pkt) {
      if (!pkt || !pkt.slug) return null;
      if (!refState.packetDrafts[pkt.slug]) {
        refState.packetDrafts[pkt.slug] = {
          title: pkt.title || "",
          campaign_name: pkt.campaign_name || "",
          session_number: String(pkt.session_number || 1),
          sector_notes: pkt.sector_notes || "",
          referee_notes: pkt.referee_notes || "",
          dirty: false,
        };
      }
      return refState.packetDrafts[pkt.slug];
    }

    function clearPacketDraft(slug) {
      if (slug && Object.prototype.hasOwnProperty.call(refState.packetDrafts, slug)) {
        delete refState.packetDrafts[slug];
      }
    }

    async function handlePacketConflict(slug) {
      try {
        const latest = await apiJson(`/api/referee/packets/${encodeURIComponent(slug)}`);
        refState.activePacket = latest;
        refState.activePacketSlug = latest.slug;
        await refreshPackets(latest.slug);
      } catch {
        // keep current state if reload also fails
      }
      showToast(
        "Packet was updated in another view — refreshed latest pinned items.",
        "warn"
      );
      await renderWorkspace();
    }

    // Helper: Refresh packet list + active packet
    async function refreshPackets(selectSlug = null) {
      try {
        const list = await apiJson("/api/referee/packets");
        refState.packets = Array.isArray(list) ? list : [];
        if (selectSlug) {
          refState.activePacketSlug = selectSlug;
        } else if (
          refState.activePacketSlug &&
          !refState.packets.some((p) => p.slug === refState.activePacketSlug)
        ) {
          refState.activePacketSlug = refState.packets[0]?.slug || "";
        }
        if (refState.activePacketSlug) {
          refState.activePacket = await apiJson(
            `/api/referee/packets/${encodeURIComponent(refState.activePacketSlug)}`
          );
        } else {
          refState.activePacket = null;
        }
        saveLiveTrackerState();
      } catch {
        // keep current packet state on transient failure
      }
    }

    // Helper: Pin/save any generated item (location, encounter, npc, hoard) to the active packet
    async function pinItemToActivePacket(sectionKey, itemObj, labelText) {
      let targetSlug = refState.activePacket?.slug || refState.activePacketSlug || "";
      try {
        let packet = refState.activePacket;
        if (!packet && refState.activePacketSlug) {
          packet = await apiJson(
            `/api/referee/packets/${encodeURIComponent(refState.activePacketSlug)}`
          );
        }
        if (!packet) {
          packet = await apiJson("/api/referee/packets", {
            method: "POST",
            body: JSON.stringify({
              title: "Session 1 Prep Packet",
              campaign_name: "Gamma World 2471",
              session_number: 1,
            }),
          });
          refState.activePacketSlug = packet.slug;
          refState.activePacket = packet;
        }
        targetSlug = packet.slug;
        const existingArr = Array.isArray(packet[sectionKey]) ? [...packet[sectionKey]] : [];
        existingArr.push(structuredClone(itemObj));
        const updated = await apiJson(
          `/api/referee/packets/${encodeURIComponent(packet.slug)}`,
          {
            method: "PUT",
            body: JSON.stringify({
              [sectionKey]: existingArr,
              expected_revision: packet.packet_revision ?? 0,
            }),
          }
        );
        refState.activePacket = updated;
        await refreshPackets(updated.slug);
        ctx.audio?.playSfx("discovery");
        showToast(`Pinned ${labelText} to "${updated.title}".`, "ok");
        renderWorkspace();
      } catch (err) {
        if (err?.status === 409 && targetSlug) {
          await handlePacketConflict(targetSlug);
          return;
        }
        showToast(err.message || "Could not pin to prep packet.", "danger");
      }
    }

    // Helper: Append rolled combatants from Encounter Card, Bestiary, or Workshop into Live HP Tracker
    function addCombatantsToTracker({ combatants = [], sourceName = "Creature", ac = "—", hd = "—", replace = false }) {
      if (replace) {
        refState.trackerCombatants = [];
      }
      for (const c of combatants) {
        const maxHp = Math.max(1, Number(c.max_hp ?? c.hp ?? 1));
        const curHp =
          c.current_hp !== undefined && c.current_hp !== null
            ? Math.max(0, Math.min(maxHp, Number(c.current_hp)))
            : maxHp;
        const screenMax = Math.max(0, Number(c.energy_screen_max_hp ?? c.energy_screen_hp ?? 0));
        const screenCur = Math.max(0, Math.min(screenMax, Number(c.energy_screen_hp ?? screenMax)));
        refState.trackerCombatants.push({
          uid: ++refState.trackerUidSeq,
          label: c.label || `${sourceName} #${c.index ?? refState.trackerCombatants.length + 1}`,
          sourceName,
          ac: String(c.ac ?? ac ?? "—"),
          hd: String(c.hd ?? hd ?? "—"),
          max_hp: maxHp,
          current_hp: curHp,
          energy_screen_hp: screenCur,
          energy_screen_max_hp: screenMax,
          down: Boolean(c.down || curHp <= 0),
          notes: String(c.notes || ""),
        });
      }
      saveLiveTrackerState();
    }

    // Helper: Confirm before overwriting an active mid-combat Live HP Tracker
    function confirmTrackerOverwrite({ actionTitle, incomingLabel, onReplace, onAppend, trigger = null }) {
      if (!hasActiveTrackedCombat()) {
        onReplace();
        return;
      }

      const activeTitle = refState.currentEncounterCard?.name || "Active Live Encounter";
      const standingCount = refState.trackerCombatants.filter((m) => !m.down && m.current_hp > 0).length;
      const damagedCount = refState.trackerCombatants.filter((m) => m.current_hp < m.max_hp).length;

      const summaryItems = refState.trackerCombatants.map((m) => {
        const isDown = m.down || m.current_hp <= 0;
        const statusText = isDown
          ? "DOWN (0 HP)"
          : `${m.current_hp} / ${m.max_hp} HP${m.energy_screen_max_hp > 0 ? ` · Screen ${m.energy_screen_hp}/${m.energy_screen_max_hp}` : ""}`;
        return el(
          "li",
          { style: "display: flex; justify-content: space-between; gap: 10px; padding: 4px 0; border-bottom: 1px solid var(--line);" },
          el("strong", {}, m.label),
          el("span", { className: isDown ? "badge badge-danger" : m.current_hp < m.max_hp ? "badge badge-warn" : "badge badge-ok" }, statusText)
        );
      });

      const content = el(
        "div",
        { className: "characters-body" },
        el(
          "p",
          { style: "margin: 0 0 10px;" },
          `You currently have ${refState.trackerCombatants.length} combatant(s) in the Live HP Tracker (${standingCount} standing${damagedCount > 0 ? `, ${damagedCount} damaged` : ""}) for `,
          el("strong", {}, activeTitle),
          `. Choose how to handle `,
          el("strong", {}, incomingLabel || "this new encounter"),
          ":"
        ),
        el(
          "div",
          { className: "ref-eyes-only-box", style: "margin-bottom: 14px; max-height: 200px; overflow-y: auto;" },
          el("p", { className: "eyebrow", style: "margin: 0 0 6px;" }, "Currently Tracked Combatants"),
          el("ul", { style: "list-style: none; margin: 0; padding: 0; font-size: 0.86rem;" }, ...summaryItems)
        ),
        el(
          "div",
          { className: "char-form-actions" },
          el(
            "button",
            {
              type: "button",
              className: "btn btn-danger",
              onClick: () => {
                ctx.closeDialog?.();
                onReplace();
              },
            },
            "Replace Active Encounter"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              onClick: () => {
                ctx.closeDialog?.();
                onAppend();
              },
            },
            "Append to Current Tracker"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary",
              onClick: () => {
                ctx.closeDialog?.();
              },
            },
            "Cancel"
          )
        )
      );

      ctx.openDialog({
        title: "Active Combatant Tracker in Progress",
        subtitle: actionTitle || "Confirm before replacing live tabletop HP",
        content,
        trigger,
      });
    }

    // Helper: Convert/restore a saved Prep Encounter into Run the Table's Live HP Tracker
    function loadSavedEncounterIntoTracker(enc, { mode = "replace", navigateToLive = true } = {}) {
      if (!enc || typeof enc !== "object") return;
      const encName = String(enc.name || "Prepared Encounter");
      const { sourceName, ac, hd, combatants } = normalizeSavedEncounterCombatants(enc);

      if (mode === "replace") {
        refState.currentEncounterCard = structuredClone(enc);
        addCombatantsToTracker({
          combatants,
          sourceName,
          ac,
          hd,
          replace: true,
        });
      } else {
        if (!refState.currentEncounterCard) {
          refState.currentEncounterCard = structuredClone(enc);
        }
        addCombatantsToTracker({
          combatants,
          sourceName,
          ac,
          hd,
          replace: false,
        });
      }

      refState.pillar = "live";
      refState.liveTab = "encounters";
      saveLiveTrackerState();
      ctx.audio?.playSfx("panel_shift");
      showToast(
        mode === "append"
          ? `Appended '${encName}' to Live HP Tracker`
          : `Loaded '${encName}' into Live HP Tracker`,
        "ok"
      );

      if (
        navigateToLive &&
        typeof ctx.navigate === "function" &&
        window.location.hash !== "#referee/live"
      ) {
        ctx.navigate("#referee/live");
      } else {
        renderWorkspace();
      }
    }

    function requestLoadSavedEncounter(enc, { navigateToLive = true, trigger = null } = {}) {
      if (!enc || typeof enc !== "object") return;
      const encName = String(enc.name || "Prepared Encounter");
      confirmTrackerOverwrite({
        actionTitle: `Load '${encName}' Into Live HP Tracker`,
        incomingLabel: encName,
        trigger,
        onReplace: () => loadSavedEncounterIntoTracker(enc, { mode: "replace", navigateToLive }),
        onAppend: () => loadSavedEncounterIntoTracker(enc, { mode: "append", navigateToLive }),
      });
    }

    // Helper: Fetch full packet data by slug (uses cached activePacket if slug matches)
    async function fetchFullPacketBySlug(slug) {
      if (!slug) return null;
      if (refState.activePacket && refState.activePacket.slug === slug) {
        return refState.activePacket;
      }
      return apiJson(`/api/referee/packets/${encodeURIComponent(slug)}`);
    }

    async function printPacketBySlug(slug) {
      try {
        const fullPacket = await fetchFullPacketBySlug(slug);
        if (!fullPacket) {
          showToast("Select or create a session prep packet first.", "warn");
          return;
        }
        printExportedPacket(fullPacket, "");
      } catch (err) {
        showToast(err.message || "Could not prepare printable packet.", "danger");
      }
    }

    /* ========================================================================
     * PILLAR 1, SUBTAB 1: 1978 REFEREE SCREEN (MATRICES & QUICK RULES)
     * ======================================================================== */
    function buildRefereeScreenView() {
      const m = cachedMatrices;
      const root = el("div", { className: "characters-body" });

      const switcherDefs = [
        { id: "m1", label: "Matrix I (Weapons vs AC)" },
        { id: "m2", label: "Matrix II (Monsters HD vs AC)" },
        { id: "mental", label: "Mental Attack Matrix" },
        { id: "hazards", label: "Poison & Radiation Matrices" },
        { id: "quick", label: "Weapons, Charisma & Quick Rules" },
      ];

      const switcher = el(
        "div",
        { className: "ref-subnav", role: "tablist", "aria-label": "1978 Matrix Selector" },
        ...switcherDefs.map((def) =>
          el(
            "button",
            {
              type: "button",
              role: "tab",
              "aria-selected": String(refState.matrixTab === def.id),
              className: `ref-subnav-btn${refState.matrixTab === def.id ? " is-active" : ""}`,
              onClick: () => {
                refState.matrixTab = def.id;
                ctx.audio?.playSfx("panel_shift");
                renderWorkspace();
              },
            },
            def.label
          )
        )
      );

      root.append(switcher);

      if (refState.matrixTab === "m1") {
        const m1 = m.physical_attack_matrix_1;
        const cols = m1.col_headers || [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];

        // Compact 1-line inline quick-resolver
        const wcSel = el(
          "select",
          { "aria-label": "Weapon Class" },
          ...(m.weapon_classes || []).map((w) =>
            el("option", { value: String(w.class) }, `WC ${w.class}: ${w.description}`)
          )
        );
        const acSel = el(
          "select",
          { "aria-label": "Target AC" },
          ...(m.armor_classes || []).map((a) =>
            el("option", { value: String(a.class), selected: a.class === 6 }, `AC ${a.class} (${a.description.slice(0, 26)})`)
          )
        );
        const dxSel = el("select", { "aria-label": "Dexterity" }, ...makeNumberOptions(3, 18, 10));
        const fatIn = el("input", { type: "number", min: "0", max: "15", value: "0", style: "width: 72px;", "aria-label": "Fatigue penalty" });
        const inlineOut = el("span", { className: "muted", role: "status", "aria-live": "polite" }, "Roll 1d20 + DX mod on Matrix I.");

        const rollBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            onClick: async () => {
              ctx.audio?.playSfx("dice_clack");
              try {
                const res = await apiJson("/api/referee/combat/physical", {
                  method: "POST",
                  body: JSON.stringify({
                    mode: "matrix1",
                    weapon_class: Number(wcSel.value),
                    target_ac: Number(acSel.value),
                    dx_score: Number(dxSel.value),
                    fatigue_penalty: Number(fatIn.value || 0),
                  }),
                });
                clearEl(inlineOut);
                if (res.can_attack === false) {
                  inlineOut.append(renderStatusPill(res.note || "Exhausted", "danger"));
                } else {
                  inlineOut.append(
                    renderStatusPill(res.hit ? "HIT!" : "MISS", res.hit ? "ok" : "danger"),
                    el(
                      "span",
                      { className: "muted", style: "margin-left: 8px; font-size: 0.84rem;" },
                      `Need ${res.needed_roll}+ · Rolled ${res.raw_roll} (${fmtSigned(res.dx_modifier)} DX = ${res.modified_roll})`
                    )
                  );
                }
              } catch (err) {
                inlineOut.textContent = err.message;
              }
            },
          },
          "Quick Roll 1d20"
        );

        const quickBar = el(
          "section",
          { className: "panel", style: "padding: 12px 16px;" },
          el(
            "div",
            { style: "display: flex; flex-wrap: wrap; align-items: center; gap: 8px;" },
            el("span", { className: "eyebrow", style: "margin: 0;" }, "Quick Check:"),
            wcSel,
            acSel,
            el("span", { className: "muted", style: "font-size: 0.8rem;" }, "DX"),
            dxSel,
            el("span", { className: "muted", style: "font-size: 0.8rem;" }, "Fatigue"),
            fatIn,
            rollBtn,
            inlineOut
          )
        );

        const tbody = el("tbody");
        for (const row of m1.rows || []) {
          tbody.append(
            el(
              "tr",
              {},
              el("th", { scope: "row", title: row.description }, `WC ${row.weapon_class} · ${row.description}`),
              ...(row.values || []).map((val) =>
                el("td", { className: classifyMatrixCell(val) }, String(val))
              )
            )
          );
        }

        const table = el(
          "table",
          { className: "ref-matrix-table" },
          el(
            "thead",
            {},
            el(
              "tr",
              {},
              el("th", { scope: "col", style: "text-align: left;" }, "Weapon Class (1–16) \\ Target AC"),
              ...cols.map((c) => el("th", { scope: "col" }, `AC ${c}`))
            )
          ),
          tbody
        );

        root.append(
          quickBar,
          el(
            "section",
            { className: "panel" },
            el("h2", {}, "Physical Attack Matrix I — Armed Combatants (1d20)"),
            m1.notes ? el("p", { className: "muted", style: "margin-top: 0; font-size: 0.84rem;" }, m1.notes) : null,
            el("div", { className: "ref-matrix-scroll" }, table)
          )
        );
      } else if (refState.matrixTab === "m2") {
        const m2 = m.physical_attack_matrix_2;
        const cols = m2.col_headers || [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];

        const hdSel = el(
          "select",
          { "aria-label": "Monster Hit Dice" },
          ...(m2.brackets || []).map((b) => el("option", { value: b }, `HD ${b}`))
        );
        const acSel = el(
          "select",
          { "aria-label": "Target AC" },
          ...(m.armor_classes || []).map((a) =>
            el("option", { value: String(a.class), selected: a.class === 6 }, `AC ${a.class}`)
          )
        );
        const inlineOut = el("span", { className: "muted", role: "status", "aria-live": "polite" }, "Unarmed creatures & monsters.");

        const rollBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            onClick: async () => {
              ctx.audio?.playSfx("dice_clack");
              try {
                const res = await apiJson("/api/referee/combat/physical", {
                  method: "POST",
                  body: JSON.stringify({
                    mode: "matrix2",
                    attacker_hd: hdSel.value,
                    target_ac: Number(acSel.value),
                  }),
                });
                clearEl(inlineOut);
                inlineOut.append(
                  renderStatusPill(res.hit ? "HIT!" : "MISS", res.hit ? "ok" : "danger"),
                  el(
                    "span",
                    { className: "muted", style: "margin-left: 8px; font-size: 0.84rem;" },
                    `HD ${res.hd_bracket} vs AC ${acSel.value} · Need ${res.needed_roll}+ · Rolled ${res.raw_roll}`
                  )
                );
              } catch (err) {
                inlineOut.textContent = err.message;
              }
            },
          },
          "Quick Roll 1d20"
        );

        const tbody = el("tbody");
        for (const row of m2.rows || []) {
          tbody.append(
            el(
              "tr",
              {},
              el("th", { scope: "row" }, `HD ${row.bracket}`),
              ...(row.values || []).map((val) =>
                el("td", { className: classifyMatrixCell(val) }, String(val))
              )
            )
          );
        }

        root.append(
          el(
            "section",
            { className: "panel", style: "padding: 12px 16px;" },
            el(
              "div",
              { style: "display: flex; flex-wrap: wrap; align-items: center; gap: 8px;" },
              el("span", { className: "eyebrow", style: "margin: 0;" }, "Quick Check:"),
              hdSel,
              acSel,
              rollBtn,
              inlineOut
            )
          ),
          el(
            "section",
            { className: "panel" },
            el("h2", {}, "Physical Attack Matrix II — Unarmed Creatures & Monsters (1d20)"),
            m2.notes ? el("p", { className: "muted", style: "margin-top: 0; font-size: 0.84rem;" }, m2.notes) : null,
            el(
              "div",
              { className: "ref-matrix-scroll" },
              el(
                "table",
                { className: "ref-matrix-table" },
                el(
                  "thead",
                  {},
                  el(
                    "tr",
                    {},
                    el("th", { scope: "col", style: "text-align: left;" }, "Attacker Hit Dice \\ Target AC"),
                    ...cols.map((c) => el("th", { scope: "col" }, `AC ${c}`))
                  )
                ),
                tbody
              )
            )
          )
        );
      } else if (refState.matrixTab === "mental") {
        const mm = m.mental_attack_matrix;
        const scores = mm.scores || [];

        const attSel = el("select", { "aria-label": "Attacker Mental Strength" }, ...makeNumberOptions(3, 18, 12));
        const defSel = el("select", { "aria-label": "Defender Mental Strength" }, ...makeNumberOptions(3, 18, 10));
        const inlineOut = el("span", { className: "muted", role: "status", "aria-live": "polite" }, "A = Automatic Hit · NE = No Effect.");

        const rollBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            onClick: async () => {
              ctx.audio?.playSfx("dice_clack");
              try {
                const res = await apiJson("/api/referee/combat/mental", {
                  method: "POST",
                  body: JSON.stringify({
                    attacker_ms: Number(attSel.value),
                    defender_ms: Number(defSel.value),
                  }),
                });
                clearEl(inlineOut);
                const label = res.auto_hit ? "AUTO HIT (A)" : res.no_effect ? "NO EFFECT (NE)" : res.hit ? "MENTAL HIT!" : "RESISTED";
                inlineOut.append(
                  renderStatusPill(label, res.hit ? "ok" : "danger"),
                  el(
                    "span",
                    { className: "muted", style: "margin-left: 8px; font-size: 0.84rem;" },
                    `Cell ${res.needed_roll}${res.raw_roll !== null && res.raw_roll !== undefined ? ` · Rolled ${res.raw_roll}` : ""}`
                  )
                );
              } catch (err) {
                inlineOut.textContent = err.message;
              }
            },
          },
          "Resolve Mental"
        );

        const tbody = el("tbody");
        for (const row of mm.rows || []) {
          tbody.append(
            el(
              "tr",
              {},
              el("th", { scope: "row" }, `MS ${row.attacker_ms}`),
              ...(row.values || []).map((val) =>
                el("td", { className: classifyMatrixCell(val) }, String(val))
              )
            )
          );
        }

        root.append(
          el(
            "section",
            { className: "panel", style: "padding: 12px 16px;" },
            el(
              "div",
              { style: "display: flex; flex-wrap: wrap; align-items: center; gap: 8px;" },
              el("span", { className: "eyebrow", style: "margin: 0;" }, "Quick Check:"),
              el("span", { className: "muted", style: "font-size: 0.8rem;" }, "Att MS"),
              attSel,
              el("span", { className: "muted", style: "font-size: 0.8rem;" }, "Def MS"),
              defSel,
              rollBtn,
              inlineOut
            )
          ),
          el(
            "section",
            { className: "panel" },
            el("h2", {}, "Mental Attack Matrix — Attacker MS vs Defender MS (1d20)"),
            mm.advancement_rule
              ? el("p", { className: "muted", style: "margin-top: 0; font-size: 0.84rem;" }, mm.advancement_rule)
              : null,
            el(
              "div",
              { className: "ref-matrix-scroll" },
              el(
                "table",
                { className: "ref-matrix-table" },
                el(
                  "thead",
                  {},
                  el(
                    "tr",
                    {},
                    el("th", { scope: "col", style: "text-align: left;" }, "Att \\ Def MS"),
                    ...scores.map((s) => el("th", { scope: "col" }, String(s)))
                  )
                ),
                tbody
              )
            )
          )
        );
      } else if (refState.matrixTab === "hazards") {
        const buildHazardGrid = (title, matrixObj, extraNote, endpoint) => {
          const cols = matrixObj.constitutions || [];
          const intSel = el("select", { "aria-label": `${title} Intensity` }, ...makeNumberOptions(3, 18, 10));
          const cnSel = el("select", { "aria-label": `${title} Constitution` }, ...makeNumberOptions(3, 18, 12));
          const outSpan = el("span", { className: "muted", role: "status", "aria-live": "polite" }, "Red = Lethal (D) · Gold = Mutation (M)");

          const btn = el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              onClick: async () => {
                ctx.audio?.playSfx("dice_clack");
                try {
                  const body = { intensity: Number(intSel.value), constitution: Number(cnSel.value) };
                  if (endpoint.includes("radiation")) body.roll_mutation_on_m = true;
                  const res = await apiJson(endpoint, { method: "POST", body: JSON.stringify(body) });
                  clearEl(outSpan);
                  const tone = res.is_death || res.result_code === "D" ? "danger" : res.outcome === "no_effect" ? "ok" : "warn";
                  const outNodes = [
                    renderStatusPill(`${res.result_code}: ${res.label}`, tone),
                  ];
                  if (res.damage_total) {
                    outNodes.push(
                      el("span", { className: "muted", style: "margin-left: 8px; font-size: 0.84rem;" }, `-${res.damage_total} HP (${res.damage_dice})`)
                    );
                  }
                  if (res.rolled_mutation?.name) {
                    outNodes.push(
                      el("span", { className: "badge badge-gold", style: "margin-left: 8px;" }, `Mutation: ${res.rolled_mutation.name}`)
                    );
                  }
                  outSpan.append(...outNodes);
                } catch (err) {
                  outSpan.textContent = err.message;
                }
              },
            },
            "Quick Roll"
          );

          const tbody = el("tbody");
          for (const row of matrixObj.rows || []) {
            tbody.append(
              el(
                "tr",
                {},
                el("th", { scope: "row" }, `Int ${row.intensity}`),
                ...(row.values || []).map((val) =>
                  el("td", { className: classifyMatrixCell(val) }, String(val))
                )
              )
            );
          }

          return el(
            "section",
            { className: "panel" },
            el("h2", {}, title),
            el(
              "div",
              { style: "display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 10px;" },
              el("span", { className: "muted", style: "font-size: 0.8rem;" }, "Intensity"),
              intSel,
              el("span", { className: "muted", style: "font-size: 0.8rem;" }, "CN"),
              cnSel,
              btn,
              outSpan
            ),
            extraNote ? el("p", { className: "muted", style: "margin-top: 0; font-size: 0.82rem;" }, extraNote) : null,
            el(
              "div",
              { className: "ref-matrix-scroll" },
              el(
                "table",
                { className: "ref-matrix-table" },
                el(
                  "thead",
                  {},
                  el(
                    "tr",
                    {},
                    el("th", { scope: "col", style: "text-align: left;" }, "Int \\ CN"),
                    ...cols.map((c) => el("th", { scope: "col" }, String(c)))
                  )
                ),
                tbody
              )
            )
          );
        };

        root.append(
          buildHazardGrid(
            "Radiation Matrix (Intensity 3–18 vs Constitution)",
            m.radiation_matrix,
            m.radiation_matrix?.notes || "",
            "/api/referee/hazard/radiation"
          ),
          buildHazardGrid(
            "Poison Matrix (Intensity 3–18 vs Constitution)",
            m.poison_matrix,
            m.poison_matrix?.antidote_rule || m.poison_matrix?.notes || "",
            "/api/referee/hazard/poison"
          )
        );
      } else {
        // Weapons Damage, Fatigue, Cross-Type Charisma, 2d6 Reaction & Quick Reference
        const qr = m.quick_reference || {};
        const ch = m.cross_type_charisma || {};

        // Inline 2d6 Reaction Roller
        const rCh = el("select", { "aria-label": "Charisma" }, ...makeNumberOptions(3, 18, 12));
        const rPc = el("select", { "aria-label": "PC Type" }, ...["PSH", "Humanoid", "Mutated Animal"].map((t) => el("option", { value: t }, t)));
        const rNpc = el("select", { "aria-label": "NPC Type" }, ...["PSH", "Humanoid", "Mutated Animal"].map((t) => el("option", { value: t }, t)));
        const rOffer = el(
          "select",
          { "aria-label": "Offer Modifier" },
          el("option", { value: "-2" }, "-2 Insult"),
          el("option", { value: "-1" }, "-1 Poor"),
          el("option", { value: "0", selected: true }, "0 Neutral"),
          el("option", { value: "1" }, "+1 Helpful"),
          el("option", { value: "2" }, "+2 Generous")
        );
        const rOut = el("span", { className: "muted", role: "status", "aria-live": "polite" }, "Roll 2d6 + CH + Inter-Type mod.");

        const rBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            onClick: async () => {
              ctx.audio?.playSfx("dice_clack");
              try {
                const res = await apiJson("/api/referee/reaction", {
                  method: "POST",
                  body: JSON.stringify({
                    charisma: Number(rCh.value),
                    pc_type: rPc.value,
                    npc_type: rNpc.value,
                    offer_modifier: Number(rOffer.value),
                  }),
                });
                clearEl(rOut);
                const tone = res.no_further_attempt ? "danger" : res.clamped_roll >= 9 ? "ok" : "gold";
                rOut.append(
                  renderStatusPill(`${res.reaction} (${res.modified_roll})`, tone),
                  el("span", { className: "muted", style: "margin-left: 8px; font-size: 0.82rem;" }, `2d6=${res.raw_roll}, CH ${fmtSigned(res.charisma_modifier)}, Type ${fmtSigned(res.inter_type_modifier)}`)
                );
              } catch (err) {
                rOut.textContent = err.message;
              }
            },
          },
          "Roll 2d6 Reaction"
        );

        const weaponsTable = el(
          "table",
          { className: "data-table" },
          el(
            "thead",
            {},
            el("tr", {}, el("th", {}, "Weapon"), el("th", {}, "vs S/M"), el("th", {}, "vs Large"), el("th", {}, "Range (m)"))
          ),
          el(
            "tbody",
            {},
            ...(m.weapons_damage_table || []).map((w) =>
              el(
                "tr",
                {},
                el("td", {}, el("strong", {}, w.weapon)),
                el("td", {}, w.damage_small_medium || "—"),
                el("td", {}, w.damage_large || "—"),
                el("td", {}, w.effective_range_m ? `${w.effective_range_m}m` : "Melee")
              )
            )
          )
        );

        const fatigueWeapons = m.fatigue_factors?.weapons || {};
        const fatigueRows = Object.entries(fatigueWeapons).map(([wName, roundMap]) => {
          const startRound = Object.keys(roundMap || {})[0] || "—";
          return el("tr", {}, el("td", {}, wName), el("td", {}, `Round ${startRound} (-1 WC/rd thereafter)`));
        });

        const crossMods = ch.cross_type_modifiers || {};
        const crossTypes = ["PSH", "Humanoid", "Mutated Animal"];
        const crossTable = el(
          "table",
          { className: "data-table" },
          el(
            "thead",
            {},
            el("tr", {}, el("th", {}, "PC \\ NPC (Followers / Morale / Reaction)"), ...crossTypes.map((t) => el("th", {}, t)))
          ),
          el(
            "tbody",
            {},
            ...crossTypes.map((pcT) =>
              el(
                "tr",
                {},
                el("td", {}, el("strong", {}, pcT)),
                ...crossTypes.map((npcT) => {
                  const arr = crossMods[pcT]?.[npcT] || [0, 0, 0];
                  return el("td", {}, `${fmtSigned(arr[0])} / ${fmtSigned(arr[1])} / ${fmtSigned(arr[2])}`);
                })
              )
            )
          )
        );

        const reactionRows = (ch.reaction_table_2d6 || []).map((r) => {
          const rangeLabel =
            r.roll !== undefined && r.roll !== null
              ? String(r.roll)
              : r.min !== undefined && r.max !== undefined
                ? r.min === r.max
                  ? String(r.min)
                  : `${r.min}–${r.max}`
                : String(r.min ?? "");
          return el("tr", {}, el("td", {}, rangeLabel), el("td", {}, r.result || r.reaction || ""));
        });

        const condRows = (qr.artifact_condition_table || []).map((c) => {
          const rangeLabel =
            c.roll !== undefined && c.roll !== null
              ? String(c.roll)
              : c.dice !== undefined && c.dice !== null
                ? String(c.dice)
                : c.min !== undefined && c.max !== undefined
                  ? c.min === c.max
                    ? String(c.min)
                    : `${c.min}–${c.max}`
                  : String(c.min ?? "");
          return el(
            "tr",
            {},
            el("td", {}, rangeLabel),
            el("td", {}, el("strong", {}, c.condition || "")),
            el("td", {}, `${c.chance_of_functioning ?? c.chance ?? 0}%`)
          );
        });

        const stageRows = (qr.security_id_stages?.stages || []).map((s) =>
          el("tr", {}, el("td", {}, `Stage ${s.roman}`), el("td", {}, s.name), el("td", {}, s.authority))
        );

        root.append(
          el(
            "section",
            { className: "panel" },
            el("h2", {}, "2d6 Reaction Check & Cross-Type Charisma"),
            el(
              "div",
              { style: "display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 12px;" },
              el("span", { className: "muted", style: "font-size: 0.8rem;" }, "CH"),
              rCh,
              rPc,
              el("span", { className: "muted", style: "font-size: 0.8rem;" }, "→"),
              rNpc,
              rOffer,
              rBtn,
              rOut
            ),
            el(
              "div",
              { className: "haven-market-grid" },
              el("div", { style: "overflow-x: auto;" }, crossTable),
              reactionRows.length > 0
                ? el(
                    "div",
                    { style: "overflow-x: auto;" },
                    el("table", { className: "data-table" }, el("thead", {}, el("tr", {}, el("th", {}, "2d6"), el("th", {}, "Reaction"))), el("tbody", {}, ...reactionRows))
                  )
                : null
            )
          ),
          el(
            "div",
            { className: "haven-market-grid" },
            el("section", { className: "panel", style: "overflow-x: auto;" }, el("h3", {}, "1978 Weapons Damage Table"), weaponsTable),
            el(
              "section",
              { className: "panel", style: "overflow-x: auto;" },
              el("h3", {}, "Weapon Fatigue Factors"),
              el("p", { className: "muted", style: "font-size: 0.82rem; margin-top: 0;" }, m.fatigue_factors?.rules || ""),
              el(
                "table",
                { className: "data-table" },
                el("thead", {}, el("tr", {}, el("th", {}, "Weapon"), el("th", {}, "Fatigue Onset"))),
                el("tbody", {}, ...fatigueRows)
              )
            )
          ),
          el(
            "div",
            { className: "haven-market-grid" },
            el(
              "section",
              { className: "panel" },
              el("h3", {}, "Movement, Time, Encumbrance & Morale"),
              el(
                "ul",
                { className: "abilities" },
                el("li", {}, el("strong", {}, "Melee Turn & Rate"), document.createTextNode(`${qr.movement?.melee_turn_seconds || 10}s turns · ${qr.movement?.standard_human_rate || ""} · ${qr.movement?.kph_conversion_rule || ""}`)),
                el("li", {}, el("strong", {}, "Surprise & Distance"), document.createTextNode(`${qr.movement?.surprise_rule || ""} ${qr.movement?.encounter_distance || ""}`)),
                el("li", {}, el("strong", {}, "Watches & Recovery"), document.createTextNode(`${qr.watches_and_time?.rest_healing || ""} ${qr.watches_and_time?.radiation_mutation_delay || ""}`)),
                el("li", {}, el("strong", {}, "Poison Antidote Window"), document.createTextNode(qr.watches_and_time?.poison_antidote_window || "")),
                el("li", {}, el("strong", {}, "Morale Checks"), document.createTextNode(`${qr.morale?.check_die || ""} · ${qr.morale?.fearless_exceptions || ""}`))
              ),
              el(
                "table",
                { className: "data-table", style: "margin-top: 10px;" },
                el("thead", {}, el("tr", {}, el("th", {}, "Encumbrance"), el("th", {}, "Load"), el("th", {}, "Move"))),
                el(
                  "tbody",
                  {},
                  ...(qr.encumbrance?.bands || []).map((b) =>
                    el("tr", {}, el("td", {}, el("strong", {}, b.band)), el("td", {}, b.load), el("td", {}, b.movement))
                  )
                )
              )
            ),
            el(
              "section",
              { className: "panel" },
              el("h3", {}, "5-Stage Security I.D. & Artifact Condition"),
              stageRows.length > 0
                ? el("table", { className: "data-table", style: "margin-bottom: 12px;" }, el("thead", {}, el("tr", {}, el("th", {}, "Stage"), el("th", {}, "Title"), el("th", {}, "Authority"))), el("tbody", {}, ...stageRows))
                : null,
              condRows.length > 0
                ? el("table", { className: "data-table" }, el("thead", {}, el("tr", {}, el("th", {}, "2d6"), el("th", {}, "Condition"), el("th", {}, "Works %"))), el("tbody", {}, ...condRows))
                : null
            )
          )
        );
      }

      return root;
    }

    /* ========================================================================
     * PILLAR 1, SUBTAB 2: LIVE ENCOUNTER & PAPER-DICE HP TRACKER
     * ======================================================================== */
    function buildLiveEncounterTrackerView() {
      const root = el("div", { className: "characters-body" });
      const terrains = cachedReference?.terrains || [];

      const terrainSel = el(
        "select",
        {
          id: "ref-enc-terrain",
          onChange: (e) => { refState.encounterTerrain = e.currentTarget.value; },
        },
        ...terrains.map((t) =>
          el("option", { value: t.id, selected: t.id === refState.encounterTerrain }, t.label)
        )
      );

      const partySizeIn = el("input", {
        id: "ref-enc-party",
        type: "number",
        min: "1",
        max: "20",
        value: String(refState.encounterPartySize),
        style: "width: 78px;",
        onInput: (e) => { refState.encounterPartySize = Math.max(1, Math.min(20, Number(e.currentTarget.value) || 4)); },
      });

      const salvageChk = el("input", {
        id: "ref-enc-salvage",
        type: "checkbox",
        checked: refState.encounterIncludeSalvage,
        onChange: (e) => { refState.encounterIncludeSalvage = e.currentTarget.checked; },
      });

      async function executeRollEncounterCard(chosenTerrain, mode = "replace") {
        refState.encounterTerrain = chosenTerrain;
        ctx.audio?.playSfx("dice_clack");
        try {
          const card = await apiJson("/api/referee/encounter-card", {
            method: "POST",
            body: JSON.stringify({
              terrain: chosenTerrain,
              party_size: refState.encounterPartySize,
              include_salvage: refState.encounterIncludeSalvage,
            }),
          });
          const hasUnits = Array.isArray(card.combatants) && card.combatants.length > 0;
          if (mode === "replace") {
            refState.currentEncounterCard = card;
            if (hasUnits) {
              addCombatantsToTracker({
                combatants: card.combatants,
                sourceName: card.combat_summary?.name || card.name,
                ac: card.combat_summary?.armor_class ?? "—",
                hd: card.combat_summary?.hit_dice ?? "—",
                replace: true,
              });
            } else {
              refState.trackerCombatants = [];
              saveLiveTrackerState();
            }
          } else {
            if (!refState.currentEncounterCard) {
              refState.currentEncounterCard = card;
            }
            if (hasUnits) {
              addCombatantsToTracker({
                combatants: card.combatants,
                sourceName: card.combat_summary?.name || card.name,
                ac: card.combat_summary?.armor_class ?? "—",
                hd: card.combat_summary?.hit_dice ?? "—",
                replace: false,
              });
              showToast(`Appended ${card.combatants.length}× ${card.combat_summary?.name || card.name} to Live HP Tracker.`, "ok");
            } else {
              saveLiveTrackerState();
              showToast(`Rolled quiet stretch (${card.terrain_label}) — active combatants kept intact.`, "ok");
            }
          }
          renderWorkspace();
        } catch (err) {
          showToast(err.message || "Encounter roll failed.", "danger");
        }
      }

      function rollEncounterCard(terrainOverride = null, trigger = null) {
        const chosen = terrainOverride || refState.encounterTerrain || "ruins";
        const tObj = terrains.find((t) => t.id === chosen);
        const label = tObj ? `${tObj.label} Terrain Encounter` : "Terrain Encounter";
        confirmTrackerOverwrite({
          actionTitle: `Roll ${label}`,
          incomingLabel: `a new ${label}`,
          trigger,
          onReplace: () => executeRollEncounterCard(chosen, "replace"),
          onAppend: () => executeRollEncounterCard(chosen, "append"),
        });
      }

      async function rollAllianceCheck() {
        ctx.audio?.playSfx("dice_clack");
        try {
          refState.lastAllianceCheck = await apiJson("/api/referee/alliance-check", {
            method: "POST",
            body: JSON.stringify({}),
          });
          renderWorkspace();
        } catch (err) {
          showToast(err.message || "Alliance check failed.", "danger");
        }
      }

      // Compact "Load From Active Packet" selector right inside Run the Table
      const activePacketEncounters = Array.isArray(refState.activePacket?.encounters)
        ? refState.activePacket.encounters
        : [];
      const packetEncSelect = el(
        "select",
        {
          id: "ref-load-packet-enc",
          "aria-label": "Load From Active Packet",
          disabled: activePacketEncounters.length === 0,
          style: "max-width: 320px;",
        },
        activePacketEncounters.length === 0
          ? el(
              "option",
              { value: "" },
              refState.activePacket
                ? `No saved encounters in "${refState.activePacket.title}"`
                : "No active prep packet selected"
            )
          : null,
        ...activePacketEncounters.map((enc, idx) =>
          el(
            "option",
            { value: String(idx) },
            `${idx + 1}. ${enc.name || "Encounter"} (${enc.terrain_label || enc.terrain || "Wasteland"} · ${enc.combatants?.length || 0} foe(s))`
          )
        )
      );
      const loadFromPacketBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-secondary btn-sm",
          disabled: activePacketEncounters.length === 0,
          onClick: (ev) => {
            const idx = Number(packetEncSelect.value);
            const selectedEnc = activePacketEncounters[idx];
            if (!selectedEnc) return;
            requestLoadSavedEncounter(selectedEnc, {
              navigateToLive: false,
              trigger: ev.currentTarget,
            });
          },
        },
        "Load"
      );

      const rollPanel = el(
        "section",
        { className: "panel" },
        el("h2", {}, "Wilderness Encounter Card & Tabletop HP Tracker"),
        el(
          "div",
          { style: "display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-bottom: 10px;" },
          el("label", { for: "ref-enc-terrain", className: "muted" }, "Terrain"),
          terrainSel,
          el("label", { for: "ref-enc-party", className: "muted" }, "Party Size"),
          partySizeIn,
          el("label", { className: "char-checkbox-row", for: "ref-enc-salvage", style: "margin: 0;" }, salvageChk, "Pre-roll Salvage"),
          el("button", { type: "button", className: "btn btn-primary", onClick: (ev) => rollEncounterCard(null, ev.currentTarget) }, "Roll Terrain Encounter"),
          el("button", { type: "button", className: "btn btn-secondary", onClick: rollAllianceCheck }, "75% Alliance Check")
        ),
        el(
          "div",
          { className: "char-form-actions", style: "margin-top: 0; margin-bottom: 10px;" },
          ...terrains.map((t) =>
            el(
              "button",
              { type: "button", className: "btn btn-chip", onClick: (ev) => rollEncounterCard(t.id, ev.currentTarget) },
              t.label
            )
          )
        ),
        el(
          "div",
          {
            style:
              "display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding-top: 10px; border-top: 1px solid var(--line);",
          },
          el("label", { for: "ref-load-packet-enc", className: "eyebrow", style: "margin: 0;" }, "Load From Active Packet:"),
          packetEncSelect,
          loadFromPacketBtn
        )
      );

      root.append(rollPanel);

      // Optional 75% Cryptic Alliance daily check result
      if (refState.lastAllianceCheck) {
        const ac = refState.lastAllianceCheck;
        root.append(
          el(
            "section",
            { className: "panel" },
            el(
              "div",
              { className: "char-sheet-header", style: "margin-bottom: 8px;" },
              el("h3", { style: "margin: 0;" }, "75% Daily Cryptic Alliance Proximity Check"),
              el(
                "div",
                { className: "card-meta" },
                el("span", { className: "badge badge-gold" }, `d100 = ${ac.roll}`),
                el("span", { className: ac.encountered ? "badge badge-warn" : "badge badge-ok" }, ac.encountered ? "Contact!" : "Clear Today"),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-chip btn-sm",
                    onClick: () => { refState.lastAllianceCheck = null; renderWorkspace(); },
                  },
                  "Dismiss"
                )
              )
            ),
            ac.encountered && ac.alliance
              ? buildAllianceDetailBlock(ac.alliance)
              : el("p", { className: "muted", style: "margin: 0;" }, "No Cryptic Alliance representatives cross the party's path today.")
          )
        );
      }

      // Active Rolled Encounter Card
      const card = refState.currentEncounterCard;
      if (card) {
        const cs = card.combat_summary;
        const dist = card.starting_distance || {};
        const surp = card.surprise || {};
        const react = card.reaction || {};
        const threat = card.threat_assessment || {};

        const pinEncBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary btn-sm",
            onClick: () => pinItemToActivePacket("encounters", card, card.name || "Encounter"),
          },
          "Pin to Active Packet"
        );

        const attacksText = (cs?.attacks || [])
          .map((a) => `${a.count > 1 ? `${a.count}× ` : ""}${a.name} (${a.damage_dice})${a.special_note ? ` — ${a.special_note}` : ""}`)
          .join("; ");

        const salvageBlock = card.salvage
          ? el(
              "div",
              { className: "ref-eyes-only-box", style: "margin-top: 12px;" },
              el("p", { className: "eyebrow" }, "Pre-Rolled Victory Salvage"),
              el(
                "div",
                { className: "card-meta", style: "margin-bottom: 6px;" },
                el("span", { className: "badge badge-gold" }, `${card.salvage.domars} Domars`),
                el("span", { className: "badge" }, `d100 = ${card.salvage.salvage_roll}`),
                card.salvage.condition
                  ? el("span", { className: "badge badge-ok" }, `${card.salvage.condition.condition} (${card.salvage.condition.chance_of_functioning}%)`)
                  : null
              ),
              el("p", { style: "margin: 0 0 4px;" }, el("strong", {}, "Salvage: "), card.salvage.salvage_description || ""),
              el("p", { className: "muted", style: "margin: 0 0 6px;" }, el("strong", {}, "Curiosity: "), card.salvage.bonus_curiosity || ""),
              card.salvage.matched_artifact
                ? el(
                    "div",
                    { className: "ref-readaloud-box", style: "margin-top: 6px;" },
                    el(
                      "div",
                      { className: "char-mutation-head", style: "margin-bottom: 4px;" },
                      el("strong", { style: "font-style: normal;" }, `Secret Artifact: ${card.salvage.matched_artifact.secret_name} (Chart ${card.salvage.matched_artifact.chart} · ${card.salvage.matched_artifact.identification_xp} XP)`),
                      el(
                        "button",
                        {
                          type: "button",
                          className: "btn btn-chip btn-sm",
                          onClick: (ev) => copyTextToClipboard(card.salvage.matched_artifact.player_read_aloud || "", ev.currentTarget),
                        },
                        "Copy Read-Aloud"
                      )
                    ),
                    el("p", { style: "margin: 0;" }, card.salvage.matched_artifact.player_read_aloud || "")
                  )
                : null
            )
          : null;

        root.append(
          el(
            "section",
            { className: "panel" },
            el(
              "div",
              { className: "char-sheet-header", style: "margin-bottom: 10px;" },
              el(
                "div",
                {},
                el("p", { className: "eyebrow" }, `${card.terrain_label} · d20 = ${card.roll} · ${card.encounter_type}`),
                el("h2", { style: "margin: 0;" }, card.name)
              ),
              el(
                "div",
                { className: "card-meta" },
                el("span", { className: threatBadgeClass(threat.level) }, `Threat: ${threat.level || "—"}`),
                pinEncBtn
              )
            ),
            el(
              "div",
              { className: "char-mod-grid", style: "margin-bottom: 10px;" },
              makeStatPill("Distance", `${dist.meters ?? 0}m (${dist.dice || ""})`),
              makeStatPill("Surprise", `Party ${surp.party_roll ?? "-"} vs Foe ${surp.encounter_roll ?? "-"}`),
              makeStatPill("Reaction (2d6)", `${react.demeanor || "Neutral"} (${react.clamped_roll ?? "-"})`),
              threat.total_hp ? makeStatPill("Total Foe HP", `${threat.total_hp} HP (${threat.combatant_count})`) : null
            ),
            el("p", { className: "muted", style: "margin: 0 0 8px; font-size: 0.86rem;" }, `${surp.summary || ""} ${react.reaction ? `· Attitude: ${react.reaction}` : ""}`),
            card.note ? el("p", { className: "muted", style: "margin: 0 0 10px;" }, card.note) : null,
            cs
              ? el(
                  "div",
                  { style: "display: flex; gap: 14px; align-items: flex-start; flex-wrap: wrap;" },
                  cs.image_url
                    ? el("img", {
                        src: cs.image_url,
                        alt: cs.name,
                        style: "width: 88px; height: 88px; border-radius: 8px; object-fit: contain; background: #0c1218; border: 1px solid var(--line);",
                        onError: (e) => { e.currentTarget.hidden = true; },
                      })
                    : null,
                  el(
                    "div",
                    { style: "flex: 1 1 280px;" },
                    el(
                      "div",
                      { className: "card-meta", style: "margin-bottom: 6px;" },
                      el("span", { className: "badge badge-gold" }, `AC ${cs.armor_class}`),
                      el("span", { className: "badge" }, `HD ${cs.hit_dice}`),
                      el("span", { className: "badge" }, `Move ${cs.movement}`),
                      el("span", { className: "badge" }, `MS ${cs.mental_strength}`),
                      ...(cs.immunities || []).map((im) => el("span", { className: "badge badge-barrier" }, `Immune: ${im}`))
                    ),
                    attacksText ? el("p", { style: "margin: 0 0 6px; font-size: 0.88rem;" }, el("strong", {}, "Attacks: "), attacksText) : null,
                    (cs.special_abilities || []).length > 0
                      ? el(
                          "details",
                          { className: "char-log-drawer" },
                          el("summary", {}, `Special Abilities (${cs.special_abilities.length})`),
                          el(
                            "ul",
                            { className: "abilities", style: "margin-top: 8px;" },
                            ...cs.special_abilities.map((ab) =>
                              el("li", {}, el("strong", {}, ab.name), document.createTextNode(ab.description || ""))
                            )
                          )
                        )
                      : null
                  )
                )
              : null,
            salvageBlock
          )
        );
      }

      // Interactive Paper-Dice Monster HP Tracker + Manual Add Creature Bar
      const addSlugSel = el(
        "select",
        { id: "ref-add-creature", style: "max-width: 280px;" },
        ...(cachedCreatures || []).map((c) =>
          el("option", { value: c.slug }, `${c.name} (AC ${c.stats.armor_class} · HD ${c.stats.hit_dice})`)
        )
      );
      const addCountIn = el("input", {
        type: "number",
        min: "1",
        max: "12",
        value: "1",
        style: "width: 68px;",
        "aria-label": "Creature count",
      });
      const addManualBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-secondary btn-sm",
          onClick: async () => {
            const slug = addSlugSel.value;
            const creature = (cachedCreatures || []).find((c) => c.slug === slug);
            if (!creature) return;
            const desiredCount = Math.max(1, Math.min(12, Number(addCountIn.value) || 1));
            ctx.audio?.playSfx("dice_clack");
            try {
              const rolled = await apiJson(`/api/creatures/${encodeURIComponent(slug)}/roll-encounter`, {
                method: "POST",
                body: JSON.stringify({ wild: false }),
              });
              const inds = Array.isArray(rolled.individuals) ? rolled.individuals : [];
              const built = [];
              for (let i = 0; i < desiredCount; i += 1) {
                const sample = inds[i % Math.max(1, inds.length)] || { hp: 18 };
                built.push({
                  index: refState.trackerCombatants.length + i + 1,
                  label: `${creature.name} #${refState.trackerCombatants.length + i + 1}`,
                  max_hp: sample.hp,
                  current_hp: sample.hp,
                });
              }
              addCombatantsToTracker({
                combatants: built,
                sourceName: creature.name,
                ac: creature.stats.armor_class,
                hd: creature.stats.hit_dice,
                replace: false,
              });
              showToast(`Added ${desiredCount}× ${creature.name} to HP Tracker.`, "ok");
              renderWorkspace();
            } catch (err) {
              showToast(err.message || "Could not add creature.", "danger");
            }
          },
        },
        "+ Add to Tracker"
      );

      const trackerRows = refState.trackerCombatants.map((mob) => {
        const pct = Math.max(0, Math.min(100, Math.round((mob.current_hp / Math.max(1, mob.max_hp)) * 100)));
        const isDown = mob.down || mob.current_hp <= 0;
        const tone = isDown || pct <= 25 ? "hp-danger" : pct <= 50 ? "hp-warn" : "hp-ok";

        const adjustHp = (delta) => {
          mob.current_hp = Math.max(0, Math.min(mob.max_hp, mob.current_hp + delta));
          mob.down = mob.current_hp <= 0;
          saveLiveTrackerState();
          ctx.audio?.playSfx(delta < 0 ? "hit" : "heal_chime");
          renderWorkspace();
        };

        const adjustScreen = (delta) => {
          mob.energy_screen_hp = Math.max(
            0,
            Math.min(mob.energy_screen_max_hp, (mob.energy_screen_hp || 0) + delta)
          );
          saveLiveTrackerState();
          ctx.audio?.playSfx(delta < 0 ? "hit" : "heal_chime");
          renderWorkspace();
        };

        // Clickable visual HP checkboxes (adaptive chunk size so big robots stay readable)
        const stepSize = mob.max_hp <= 12 ? 1 : mob.max_hp <= 120 ? 5 : mob.max_hp <= 300 ? 10 : 25;
        const boxCount = Math.ceil(mob.max_hp / stepSize);
        const filledCount = Math.ceil(mob.current_hp / stepSize);
        const pipButtons = [];
        for (let i = 1; i <= boxCount; i += 1) {
          const isFilled = i <= filledCount && !isDown;
          pipButtons.push(
            el(
              "button",
              {
                type: "button",
                className: "ref-hp-box",
                style: isFilled
                  ? "border-color: var(--ok); color: var(--ok);"
                  : "opacity: 0.4; text-decoration: line-through;",
                title: `Set HP to ${Math.min(mob.max_hp, i * stepSize)} (each box = ${stepSize} HP)`,
                onClick: () => {
                  const targetHp = isFilled && i === filledCount
                    ? Math.max(0, (i - 1) * stepSize)
                    : Math.min(mob.max_hp, i * stepSize);
                  mob.current_hp = targetHp;
                  mob.down = targetHp <= 0;
                  saveLiveTrackerState();
                  renderWorkspace();
                },
              },
              isFilled ? `■ ${Math.min(mob.max_hp, i * stepSize)}` : `□ ${Math.min(mob.max_hp, i * stepSize)}`
            )
          );
        }

        const screenControls =
          mob.energy_screen_max_hp > 0
            ? el(
                "div",
                {
                  style:
                    "display: flex; flex-wrap: wrap; align-items: center; gap: 5px; margin-bottom: 8px; font-size: 0.8rem;",
                },
                el("span", { className: "badge badge-barrier" }, `Energy Screen ${mob.energy_screen_hp}/${mob.energy_screen_max_hp}`),
                el("button", { type: "button", className: "btn btn-chip btn-sm", onClick: () => adjustScreen(-25) }, "-25"),
                el("button", { type: "button", className: "btn btn-chip btn-sm", onClick: () => adjustScreen(-10) }, "-10"),
                el("button", { type: "button", className: "btn btn-chip btn-sm", onClick: () => adjustScreen(-5) }, "-5"),
                el("button", { type: "button", className: "btn btn-chip btn-sm", onClick: () => adjustScreen(10) }, "+10"),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-chip btn-sm",
                    onClick: () => {
                      mob.energy_screen_hp = mob.energy_screen_max_hp;
                      saveLiveTrackerState();
                      renderWorkspace();
                    },
                  },
                  "Reset Screen"
                )
              )
            : null;

        const notesInput = el("input", {
          type: "text",
          value: mob.notes || "",
          placeholder: "Combatant notes (stunned, flanked, cover, ammo…)",
          "aria-label": `Notes for ${mob.label}`,
          style: "width: 100%; margin-top: 8px; padding: 5px 9px; font-size: 0.8rem;",
          onInput: (e) => {
            mob.notes = e.currentTarget.value;
            saveLiveTrackerState();
          },
        });

        return el(
          "div",
          {
            className: "char-slot-card",
            style: isDown ? "opacity: 0.62; border-style: dashed;" : "",
          },
          el(
            "div",
            { className: "char-mutation-head", style: "flex-wrap: wrap; gap: 8px; margin-bottom: 6px;" },
            el(
              "div",
              { className: "card-meta", style: "align-items: center;" },
              el("strong", {}, mob.label),
              el("span", { className: "badge" }, `AC ${mob.ac}`),
              el("span", { className: "badge" }, `HD ${mob.hd}`),
              el("span", { className: isDown ? "badge badge-danger" : pct <= 50 ? "badge badge-warn" : "badge badge-ok" }, isDown ? "DOWN" : `${mob.current_hp} / ${mob.max_hp} HP`),
              mob.energy_screen_max_hp > 0
                ? el("span", { className: "badge badge-barrier" }, `Screen ${mob.energy_screen_hp}/${mob.energy_screen_max_hp}`)
                : null
            ),
            el(
              "div",
              { style: "display: flex; gap: 5px; flex-wrap: wrap;" },
              el("button", { type: "button", className: "btn btn-chip btn-sm", onClick: () => adjustHp(-10) }, "-10"),
              el("button", { type: "button", className: "btn btn-chip btn-sm", onClick: () => adjustHp(-5) }, "-5"),
              el("button", { type: "button", className: "btn btn-chip btn-sm", onClick: () => adjustHp(-1) }, "-1"),
              el("button", { type: "button", className: "btn btn-chip btn-sm", onClick: () => adjustHp(1) }, "+1"),
              el("button", { type: "button", className: "btn btn-chip btn-sm", onClick: () => adjustHp(5) }, "+5"),
              el(
                "button",
                {
                  type: "button",
                  className: isDown ? "btn btn-secondary btn-sm" : "btn btn-danger btn-sm",
                  onClick: () => {
                    if (isDown) {
                      mob.current_hp = Math.max(1, mob.max_hp);
                      mob.down = false;
                    } else {
                      mob.current_hp = 0;
                      mob.down = true;
                    }
                    saveLiveTrackerState();
                    renderWorkspace();
                  },
                },
                isDown ? "Revive" : "Down"
              ),
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-chip btn-sm",
                  title: "Remove from tracker",
                  onClick: () => {
                    refState.trackerCombatants = refState.trackerCombatants.filter((x) => x.uid !== mob.uid);
                    saveLiveTrackerState();
                    renderWorkspace();
                  },
                },
                "×"
              )
            )
          ),
          el(
            "div",
            { className: "hud-hp-track", style: "margin-bottom: 8px;" },
            el("div", { className: `hud-hp-fill ${tone}`, style: `width: ${pct}%;` })
          ),
          screenControls,
          el("div", { className: "ref-hp-checkboxes" }, ...pipButtons),
          notesInput
        );
      });

      const aliveCount = refState.trackerCombatants.filter((m) => !m.down && m.current_hp > 0).length;
      root.append(
        el(
          "section",
          { className: "panel" },
          el(
            "div",
            { className: "char-sheet-header", style: "margin-bottom: 10px;" },
            el("h3", { style: "margin: 0;" }, `Live Paper-Dice HP Tracker (${aliveCount}/${refState.trackerCombatants.length} Standing)`),
            el(
              "div",
              { style: "display: flex; flex-wrap: wrap; align-items: center; gap: 6px;" },
              addSlugSel,
              addCountIn,
              addManualBtn,
              refState.trackerCombatants.length > 0 || refState.currentEncounterCard
                ? el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-chip btn-sm",
                      onClick: () => {
                        refState.trackerCombatants = [];
                        refState.currentEncounterCard = null;
                        saveLiveTrackerState();
                        renderWorkspace();
                      },
                    },
                    "Clear All"
                  )
                : null
            )
          ),
          trackerRows.length > 0
            ? el("div", { className: "char-slot-list" }, ...trackerRows)
            : el("p", { className: "muted", style: "margin: 0;" }, "Roll a Terrain Encounter above, load one from your Active Prep Packet, or add any Bestiary / Workshop unit to track live tabletop HP.")
        )
      );

      return root;
    }

    /* ========================================================================
     * PILLAR 1, SUBTAB 3: TABLE HAZARDS, QUICK MUTATIONS, SALVAGE & BATCH XP
     * ======================================================================== */
    function buildTableToolsView() {
      const root = el("div", { className: "characters-body" });
      const roster = ctx.getRoster ? ctx.getRoster() : [];

      // 1. Multi-PC Group Hazard Resolver
      const hzTypeSel = el(
        "select",
        {
          id: "ref-gh-type",
          onChange: (e) => { refState.hazardType = e.currentTarget.value; renderWorkspace(); },
        },
        el("option", { value: "radiation", selected: refState.hazardType === "radiation" }, "Radiation Matrix"),
        el("option", { value: "poison", selected: refState.hazardType === "poison" }, "Poison Matrix")
      );
      const hzIntSel = el(
        "select",
        {
          id: "ref-gh-int",
          onChange: (e) => { refState.hazardIntensity = Number(e.currentTarget.value); },
        },
        ...makeNumberOptions(3, 18, refState.hazardIntensity)
      );
      const hzSrcIn = el("input", {
        type: "text",
        value: refState.hazardSource,
        placeholder: "Hazard source label…",
        style: "max-width: 240px;",
        onInput: (e) => { refState.hazardSource = e.currentTarget.value; },
      });
      const hzApplyChk = el("input", {
        id: "ref-gh-apply",
        type: "checkbox",
        checked: refState.hazardApplyToSheets,
        onChange: (e) => { refState.hazardApplyToSheets = e.currentTarget.checked; },
      });
      const hzOptChk = el("input", {
        id: "ref-gh-opt",
        type: "checkbox",
        checked: refState.hazardType === "poison" ? refState.hazardParalytic : refState.hazardImmediateManifest,
        onChange: (e) => {
          if (refState.hazardType === "poison") refState.hazardParalytic = e.currentTarget.checked;
          else refState.hazardImmediateManifest = e.currentTarget.checked;
        },
      });

      const rosterById = new Map(roster.map((c) => [c.id, c]));
      const activeCharIds = new Set(
        refState.hazardTargets.map((t) => t.char_id).filter(Boolean)
      );

      const savedPickerSel = el(
        "select",
        {
          id: "ref-gh-saved-picker",
          "aria-label": "Select saved explorer to add",
          disabled: roster.length === 0,
          style: "max-width: 240px; padding: 6px 10px; font-size: 0.84rem;",
          onChange: (e) => {
            refState.hazardPickerId = e.currentTarget.value;
          },
        },
        el(
          "option",
          { value: "", selected: !refState.hazardPickerId || !rosterById.has(refState.hazardPickerId) },
          roster.length === 0 ? "No saved explorers" : "Pick saved explorer…"
        ),
        ...roster.map((c) => {
          const alreadyAdded = activeCharIds.has(c.id);
          return el(
            "option",
            {
              value: c.id,
              disabled: alreadyAdded,
              selected: refState.hazardPickerId === c.id && !alreadyAdded,
            },
            alreadyAdded ? `${c.name} (Added)` : c.name
          );
        })
      );

      const targetRows = refState.hazardTargets.map((t) => {
        const isLinked = Boolean(t.char_id);
        const linkedSheet = isLinked ? rosterById.get(t.char_id) : null;
        const displayName = isLinked ? (linkedSheet?.name || t.name || t.char_id) : (t.name || "");
        if (isLinked && linkedSheet?.name && t.name !== linkedSheet.name) {
          t.name = linkedSheet.name;
        }
        const nameInput = el("input", {
          type: "text",
          value: displayName,
          placeholder: "PC Name",
          readonly: isLinked,
          "aria-readonly": isLinked ? "true" : "false",
          "aria-label": isLinked
            ? `Linked saved explorer ${displayName}`
            : "Ad-hoc target name",
          title: isLinked
            ? `Linked to saved sheet: ${displayName} (${t.char_id})`
            : "Ad-hoc explorer name",
          style: isLinked
            ? "flex: 1 1 140px; padding: 6px 10px; opacity: 0.9; cursor: default;"
            : "flex: 1 1 140px; padding: 6px 10px;",
          ...(isLinked
            ? {}
            : {
                onInput: (e) => {
                  t.name = e.currentTarget.value;
                },
              }),
        });

        return el(
          "div",
          { style: "display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 6px 8px; border: 1px solid var(--line); border-radius: 6px; background: var(--panel-2);" },
          nameInput,
          el("span", { className: "muted", style: "font-size: 0.78rem;" }, "CN"),
          el("input", {
            type: "number",
            min: "3",
            max: "30",
            value: t.constitution !== null && t.constitution !== undefined ? String(t.constitution) : "",
            placeholder: isLinked ? "Sheet" : "10",
            style: "width: 74px; padding: 6px 8px;",
            onInput: (e) => {
              const v = e.currentTarget.value.trim();
              t.constitution = v === "" ? null : Number(v);
            },
          }),
          el(
            "label",
            { className: "char-checkbox-row", style: "margin: 0; font-size: 0.8rem;" },
            el("input", {
              type: "checkbox",
              checked: Boolean(t.anti_rad_serum),
              onChange: (e) => { t.anti_rad_serum = e.currentTarget.checked; },
            }),
            "Anti-Rad"
          ),
          isLinked
            ? el(
                "span",
                {
                  className: "badge badge-ok",
                  title: `Linked to saved sheet: ${displayName} (${t.char_id})`,
                },
                "Saved PC"
              )
            : el("span", { className: "badge" }, "Ad-Hoc"),
          isLinked
            ? el(
                "button",
                {
                  type: "button",
                  className: "btn btn-chip btn-sm",
                  title: `Unlink saved sheet ${t.char_id} and switch to ad-hoc target`,
                  onClick: () => {
                    const prevId = t.char_id;
                    const sheetInfo = rosterById.get(prevId);
                    t.char_id = null;
                    t.name = displayName;
                    if (t.constitution === null || t.constitution === undefined) {
                      const sheetCn = Number(
                        sheetInfo?.attributes?.constitution ?? sheetInfo?.constitution
                      );
                      t.constitution =
                        Number.isFinite(sheetCn) && sheetCn >= 3 && sheetCn <= 30
                          ? sheetCn
                          : 10;
                    }
                    showToast(`Unlinked "${displayName}" — now editing as Ad-Hoc PC.`, "ok");
                    renderWorkspace();
                  },
                },
                "Unlink"
              )
            : null,
          el(
            "button",
            {
              type: "button",
              className: "btn btn-chip btn-sm",
              disabled: refState.hazardTargets.length <= 1,
              onClick: () => {
                refState.hazardTargets = refState.hazardTargets.filter((x) => x.uid !== t.uid);
                renderWorkspace();
              },
            },
            "×"
          )
        );
      });

      let groupResultEl = null;
      if (refState.lastGroupHazard) {
        const gh = refState.lastGroupHazard;
        const skippedIds = new Set(
          (gh.sheets_skipped || []).map((s) => s.char_id).filter(Boolean)
        );
        groupResultEl = el(
          "div",
          { style: "margin-top: 12px;" },
          el("div", { className: gh.summary?.fatal_count > 0 ? "char-banner char-banner-error" : "char-banner char-banner-ok", style: "margin-bottom: 8px;" }, gh.summary?.headline || "Group hazard resolved."),
          el(
            "div",
            { style: "overflow-x: auto;" },
            el(
              "table",
              { className: "data-table" },
              el(
                "thead",
                {},
                el("tr", {}, el("th", {}, "Target"), el("th", {}, "Eff. CN"), el("th", {}, "Code"), el("th", {}, "Result"), el("th", {}, "Damage"), el("th", {}, "Mutation / Notes"))
              ),
              el(
                "tbody",
                {},
                ...(gh.results || []).map((r) => {
                  const targetLabel = r.sheet_name || r.name;
                  const wasSkipped = Boolean(r.char_id && !r.applied_to_sheet && skippedIds.has(r.char_id));
                  return el(
                    "tr",
                    {},
                    el(
                      "td",
                      {},
                      el("strong", {}, targetLabel),
                      r.applied_to_sheet
                        ? el(
                            "span",
                            {
                              className: "badge badge-ok",
                              style: "margin-left: 6px;",
                              title: `Updated saved sheet: ${targetLabel} (${r.char_id || ""})`,
                            },
                            "Saved Sheet Updated"
                          )
                        : wasSkipped
                          ? el(
                              "span",
                              {
                                className: "badge badge-warn",
                                style: "margin-left: 6px;",
                              },
                              "Sheet Skipped"
                            )
                          : null
                    ),
                    el("td", {}, String(r.effective_constitution ?? r.constitution)),
                    el("td", { className: classifyMatrixCell(r.result_code) }, el("strong", {}, r.result_code)),
                    el("td", {}, r.label),
                    el("td", {}, r.damage_total > 0 ? `-${r.damage_total} HP (${r.damage_dice || ""})` : "0"),
                    el(
                      "td",
                      {},
                      r.rolled_mutation?.name
                        ? `Mutation: ${r.rolled_mutation.name}`
                        : r.survival_summary || r.note || "—"
                    )
                  );
                })
              )
            )
          )
        );
      }

      const groupHazardPanel = el(
        "section",
        { className: "panel" },
        el("h2", {}, "Multi-PC Group Radiation / Poison Resolver"),
        el(
          "div",
          { style: "display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 10px;" },
          hzTypeSel,
          el("span", { className: "muted", style: "font-size: 0.8rem;" }, "Intensity"),
          hzIntSel,
          hzSrcIn,
          el("label", { className: "char-checkbox-row", for: "ref-gh-opt", style: "margin: 0; font-size: 0.82rem;" }, hzOptChk, refState.hazardType === "poison" ? "Paralytic" : "Manifest Mut. Immediately"),
          el("label", { className: "char-checkbox-row", for: "ref-gh-apply", style: "margin: 0; font-size: 0.82rem;" }, hzApplyChk, "Apply to Saved Sheets")
        ),
        el(
          "div",
          { className: "char-form-actions", style: "margin-bottom: 10px; align-items: center;" },
          savedPickerSel,
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              disabled: roster.length === 0 || refState.hazardTargets.length >= MAX_GROUP_HAZARD_TARGETS,
              onClick: () => {
                const chosenId = savedPickerSel.value || refState.hazardPickerId;
                if (!chosenId) {
                  showToast("Select a saved explorer first.", "warn");
                  return;
                }
                const chosen = rosterById.get(chosenId);
                if (!chosen) {
                  showToast("Selected explorer was not found in the roster.", "warn");
                  return;
                }
                if (refState.hazardTargets.some((x) => x.char_id === chosen.id)) {
                  showToast(`${chosen.name} is already in the group hazard list.`, "warn");
                  return;
                }
                if (refState.hazardTargets.length >= MAX_GROUP_HAZARD_TARGETS) {
                  showToast(`Maximum of ${MAX_GROUP_HAZARD_TARGETS} group hazard targets reached.`, "warn");
                  return;
                }
                refState.hazardTargets.push({
                  uid: ++refState.hazardTargetSeq,
                  char_id: chosen.id,
                  name: chosen.name,
                  constitution: null,
                  anti_rad_serum: false,
                });
                refState.hazardPickerId = "";
                showToast(`Added saved explorer "${chosen.name}".`, "ok");
                renderWorkspace();
              },
            },
            "+ Add Saved PC"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              disabled: roster.length === 0,
              onClick: () => {
                const loaded = roster.slice(0, MAX_GROUP_HAZARD_TARGETS);
                refState.hazardTargets = loaded.map((c) => ({
                  uid: ++refState.hazardTargetSeq,
                  char_id: c.id,
                  name: c.name,
                  constitution: null, // server auto-resolves exact CN from character sheet
                  anti_rad_serum: false,
                }));
                if (roster.length > MAX_GROUP_HAZARD_TARGETS) {
                  showToast(
                    `Loaded first ${MAX_GROUP_HAZARD_TARGETS} of ${roster.length} saved explorers (${MAX_GROUP_HAZARD_TARGETS}-target limit).`,
                    "warn"
                  );
                } else {
                  showToast(`Loaded ${refState.hazardTargets.length} saved party explorers.`, "ok");
                }
                renderWorkspace();
              },
            },
            `Load Saved Party (${roster.length})`
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              disabled: refState.hazardTargets.length >= MAX_GROUP_HAZARD_TARGETS,
              onClick: () => {
                refState.hazardTargets.push({
                  uid: ++refState.hazardTargetSeq,
                  char_id: null,
                  name: `Explorer ${refState.hazardTargets.length + 1}`,
                  constitution: 10,
                  anti_rad_serum: false,
                });
                renderWorkspace();
              },
            },
            "+ Add Ad-Hoc PC"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              onClick: async () => {
                ctx.audio?.playSfx("hazard_alarm");
                try {
                  const targets = refState.hazardTargets.map((t) => ({
                    char_id: t.char_id || null,
                    name: t.char_id
                      ? (t.name || "").trim() || null
                      : (t.name || "").trim() || "Explorer",
                    constitution: t.constitution !== null && t.constitution !== undefined ? Number(t.constitution) : null,
                    anti_rad_serum: Boolean(t.anti_rad_serum),
                  }));
                  const res = await apiJson("/api/referee/group-hazard", {
                    method: "POST",
                    body: JSON.stringify({
                      hazard_type: refState.hazardType,
                      intensity: refState.hazardIntensity,
                      targets,
                      source: refState.hazardSource || "Tabletop Hazard",
                      paralytic: refState.hazardParalytic,
                      immediate_manifest: refState.hazardImmediateManifest,
                      apply_to_sheets: refState.hazardApplyToSheets,
                    }),
                  });
                  refState.lastGroupHazard = res;
                  if (res.applied_to_sheets && ctx.refreshRoster) {
                    await ctx.refreshRoster();
                    const updatedNames = (res.sheets_updated || [])
                      .map((u) => u.sheet_name || u.name)
                      .filter(Boolean);
                    const preview =
                      updatedNames.length > 6
                        ? `${updatedNames.slice(0, 6).join(", ")} +${updatedNames.length - 6} more`
                        : updatedNames.join(", ");
                    const skippedCount = res.sheets_skipped?.length || 0;
                    const skipNote = skippedCount > 0 ? ` (${skippedCount} skipped)` : "";
                    showToast(
                      updatedNames.length > 0
                        ? `Updated ${updatedNames.length} saved sheet(s): ${preview}.${skipNote}`
                        : `Updated 0 saved sheet(s).${skipNote}`,
                      "warn"
                    );
                  }
                  renderWorkspace();
                } catch (err) {
                  showToast(err.message || "Group hazard check failed.", "danger");
                }
              },
            },
            "Resolve Group Hazard"
          )
        ),
        el("div", { style: "display: flex; flex-direction: column; gap: 6px;" }, ...targetRows),
        groupResultEl
      );

      // 2. Quick Mutation Roller & Quick 1d100 Salvage Roller side by side
      const mutCatSel = el(
        "select",
        { onChange: (e) => { refState.quickMutCategory = e.currentTarget.value; } },
        el("option", { value: "physical", selected: refState.quickMutCategory === "physical" }, "Physical Mutation"),
        el("option", { value: "mental", selected: refState.quickMutCategory === "mental" }, "Mental Mutation"),
        el("option", { value: "plant", selected: refState.quickMutCategory === "plant" }, "Plant Mutation"),
        el("option", { value: "defect", selected: refState.quickMutCategory === "defect" }, "Mutational Defect"),
        el("option", { value: "any", selected: refState.quickMutCategory === "any" }, "Any Category")
      );
      const mutCountSel = el(
        "select",
        { onChange: (e) => { refState.quickMutCount = Number(e.currentTarget.value); } },
        ...makeNumberOptions(1, 5, refState.quickMutCount)
      );

      const quickMutPanel = el(
        "section",
        { className: "panel" },
        el("h3", {}, "Quick 1978 Mutation Roller"),
        el(
          "div",
          { style: "display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 10px;" },
          mutCatSel,
          mutCountSel,
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              onClick: async () => {
                ctx.audio?.playSfx("dice_clack");
                try {
                  refState.lastQuickMutations = await apiJson("/api/referee/quick-mutation", {
                    method: "POST",
                    body: JSON.stringify({ category: refState.quickMutCategory, count: refState.quickMutCount }),
                  });
                  renderWorkspace();
                } catch (err) {
                  showToast(err.message || "Mutation roll failed.", "danger");
                }
              },
            },
            "Roll Mutation(s)"
          )
        ),
        refState.lastQuickMutations
          ? el(
              "div",
              { className: "char-slot-list" },
              ...(refState.lastQuickMutations.mutations || []).map((mut) =>
                el(
                  "div",
                  { className: "char-slot-card" },
                  el(
                    "div",
                    { className: "char-mutation-head" },
                    el("strong", {}, mut.name),
                    el(
                      "div",
                      { className: "card-meta" },
                      el("span", { className: mut.is_defect ? "badge badge-danger" : "badge badge-gold" }, `${mut.category}${mut.is_defect ? " · Defect" : ""}`),
                      el(
                        "button",
                        {
                          type: "button",
                          className: "btn btn-chip btn-sm",
                          onClick: (ev) => copyTextToClipboard(`${mut.name} (${mut.category}): ${mut.description}`, ev.currentTarget),
                        },
                        "Copy"
                      )
                    )
                  ),
                  el("p", { className: "muted char-mutation-desc" }, mut.description || "")
                )
              )
            )
          : el("p", { className: "muted", style: "margin: 0;" }, "Instant 1978 radiation mutation or impromptu NPC mutant roller.")
      );

      const quickSalvagePanel = el(
        "section",
        { className: "panel" },
        el("h3", {}, "Quick 1d100 Salvage & Mystery Read-Aloud"),
        el(
          "div",
          { className: "char-form-actions", style: "margin-bottom: 10px;" },
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              onClick: async () => {
                ctx.audio?.playSfx("dice_clack");
                try {
                  refState.lastQuickSalvage = await apiJson("/api/artifacts/roll-salvage", { method: "POST", body: JSON.stringify({}) });
                  refState.lastQuickArtifact = null;
                  refState.lastQuickMysteryPrompt = "";
                  renderWorkspace();
                } catch (err) {
                  showToast(err.message || "Salvage roll failed.", "danger");
                }
              },
            },
            "Roll 1d100 Salvage"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              onClick: async () => {
                ctx.audio?.playSfx("artifact_ping");
                try {
                  refState.lastQuickArtifact = await apiJson("/api/artifacts/roll-random", { method: "POST", body: JSON.stringify({}) });
                  refState.lastQuickSalvage = null;
                  refState.lastQuickMysteryPrompt = "";
                  renderWorkspace();
                } catch (err) {
                  showToast(err.message || "Artifact roll failed.", "danger");
                }
              },
            },
            "Roll Random Artifact"
          )
        ),
        refState.lastQuickSalvage
          ? (() => {
              const s = refState.lastQuickSalvage;
              const matched = s.matched_item;
              return el(
                "div",
                { className: "char-slot-card" },
                el(
                  "div",
                  { className: "card-meta", style: "margin-bottom: 6px;" },
                  el("span", { className: "badge badge-gold" }, `d100 = ${s.roll}`),
                  s.condition ? el("span", { className: "badge badge-ok" }, `${s.condition.condition} (${s.condition.chance_of_functioning}%)`) : null
                ),
                el("p", { style: "margin: 0 0 6px;" }, el("strong", {}, s.description)),
                matched
                  ? el(
                      "button",
                      {
                        type: "button",
                        className: "btn btn-chip btn-sm",
                        onClick: async (ev) => {
                          try {
                            const p = await apiJson("/api/artifacts/mystery-prompt", {
                              method: "POST",
                              body: JSON.stringify({ item_name: matched.name, condition: s.condition?.condition || "Fair" }),
                            });
                            refState.lastQuickMysteryPrompt = p.prompt;
                            await copyTextToClipboard(p.prompt, ev.currentTarget);
                            renderWorkspace();
                          } catch (err) {
                            showToast(err.message, "danger");
                          }
                        },
                      },
                      `Copy 2471 Prompt (${matched.name})`
                    )
                  : null
              );
            })()
          : refState.lastQuickArtifact
            ? (() => {
                const a = refState.lastQuickArtifact;
                return el(
                  "div",
                  { className: "char-slot-card" },
                  el(
                    "div",
                    { className: "item-with-icon", style: "margin-bottom: 6px;" },
                    buildItemIcon(a.item, "artifact"),
                    el(
                      "div",
                      {},
                      el("strong", {}, a.item?.name || "Artifact"),
                      el(
                        "div",
                        { className: "card-meta" },
                        el("span", { className: "badge badge-gold" }, `Chart ${a.item?.chart || "A"}`),
                        a.condition ? el("span", { className: "badge badge-ok" }, `${a.condition.condition} (${a.condition.chance_of_functioning}%)`) : null
                      )
                    )
                  ),
                  el("p", { className: "muted char-mutation-desc" }, a.item?.description || ""),
                  el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-chip btn-sm",
                      style: "margin-top: 6px;",
                      onClick: async (ev) => {
                        try {
                          const p = await apiJson("/api/artifacts/mystery-prompt", {
                            method: "POST",
                            body: JSON.stringify({ item_name: a.item.name, condition: a.condition?.condition || "Fair" }),
                          });
                          refState.lastQuickMysteryPrompt = p.prompt;
                          await copyTextToClipboard(p.prompt, ev.currentTarget);
                          renderWorkspace();
                        } catch (err) {
                          showToast(err.message, "danger");
                        }
                      },
                    },
                    "Copy 2471 Mystery Prompt"
                  )
                );
              })()
            : el("p", { className: "muted", style: "margin: 0;" }, "Roll impromptu wasteland salvage or an Ancient artifact with condition & read-aloud prompt."),
        refState.lastQuickMysteryPrompt
          ? el(
              "div",
              { className: "crt-terminal", style: "margin-top: 12px; padding: 11px 13px; border-radius: 8px;" },
              el(
                "div",
                { className: "char-sheet-header", style: "margin-bottom: 6px;" },
                el("span", { className: "eyebrow", style: "margin: 0; color: var(--ok);" }, "2471 Tribal-Perspective Mystery Prompt"),
                el(
                  "div",
                  { style: "display: flex; gap: 6px;" },
                  el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-secondary btn-sm",
                      onClick: (ev) => copyTextToClipboard(refState.lastQuickMysteryPrompt, ev.currentTarget),
                    },
                    "Copy Again"
                  ),
                  el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-chip btn-sm",
                      onClick: () => {
                        refState.lastQuickMysteryPrompt = "";
                        renderWorkspace();
                      },
                    },
                    "Clear"
                  )
                )
              ),
              el(
                "pre",
                {
                  style:
                    "margin: 0; white-space: pre-wrap; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.78rem; color: #c7ecd4; line-height: 1.45;",
                },
                refState.lastQuickMysteryPrompt
              )
            )
          : null
      );

      // 3. Batch Session XP Awarder
      const xpAmtIn = el("input", {
        type: "number",
        min: "1",
        value: String(refState.batchXpAmount),
        style: "width: 110px;",
        "aria-label": "XP Amount",
        onInput: (e) => { refState.batchXpAmount = Math.max(1, Number(e.currentTarget.value) || 0); },
      });
      const xpReasonIn = el("input", {
        type: "text",
        value: refState.batchXpReason,
        placeholder: "Session milestone reason…",
        style: "flex: 1 1 220px;",
        onInput: (e) => { refState.batchXpReason = e.currentTarget.value; },
      });

      const xpPartyList = roster.length === 0
        ? el("p", { className: "muted" }, "No saved characters in roster yet.")
        : el(
            "div",
            { style: "display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px;" },
            ...roster.map((c) => {
              const checked = refState.batchXpSelectedIds.has(c.id);
              return el(
                "label",
                { className: "char-checkbox-row", style: "margin: 0; padding: 6px 10px; border: 1px solid var(--line); border-radius: 6px; background: var(--panel-2);" },
                el("input", {
                  type: "checkbox",
                  checked,
                  onChange: (e) => {
                    if (e.currentTarget.checked) refState.batchXpSelectedIds.add(c.id);
                    else refState.batchXpSelectedIds.delete(c.id);
                  },
                }),
                el("strong", {}, c.name),
                el("span", { className: "muted", style: "font-size: 0.78rem;" }, `(${Number(c.xp || 0).toLocaleString()} XP)`)
              );
            })
          );

      const batchXpPanel = el(
        "section",
        { className: "panel" },
        el("h2", {}, "Batch Session XP Awarder"),
        el(
          "div",
          { className: "char-form-actions", style: "margin-bottom: 8px;" },
          el(
            "button",
            {
              type: "button",
              className: "btn btn-chip btn-sm",
              onClick: () => {
                for (const c of roster) refState.batchXpSelectedIds.add(c.id);
                renderWorkspace();
              },
            },
            "Select All"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-chip btn-sm",
              onClick: () => {
                refState.batchXpSelectedIds.clear();
                renderWorkspace();
              },
            },
            "Clear"
          )
        ),
        xpPartyList,
        el(
          "div",
          { style: "display: flex; flex-wrap: wrap; gap: 8px; align-items: center;" },
          el("span", { className: "muted", style: "font-size: 0.82rem;" }, "XP"),
          xpAmtIn,
          xpReasonIn,
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              disabled: roster.length === 0,
              onClick: async () => {
                const ids = Array.from(refState.batchXpSelectedIds);
                if (ids.length === 0) {
                  showToast("Select at least one character to award XP.", "warn");
                  return;
                }
                try {
                  const res = await apiJson("/api/referee/batch-xp", {
                    method: "POST",
                    body: JSON.stringify({
                      char_ids: ids,
                      amount: Math.max(1, Number(refState.batchXpAmount) || 100),
                      reason: refState.batchXpReason || "Session Experience",
                    }),
                  });
                  refState.lastBatchXpResult = res;
                  const anyMilestone = (res.results || []).some((r) => (r.newly_unlocked_milestones || []).length > 0);
                  ctx.audio?.playSfx(anyMilestone ? "fanfare_milestone" : "discovery");
                  if (ctx.refreshRoster) await ctx.refreshRoster();
                  showToast(`Awarded +${res.xp_awarded.toLocaleString()} XP to ${res.awarded_count} explorer(s).`, "gold");
                  renderWorkspace();
                } catch (err) {
                  showToast(err.message || "Batch XP award failed.", "danger");
                }
              },
            },
            "Award XP to Selected"
          )
        ),
        refState.lastBatchXpResult
          ? el(
              "div",
              { style: "margin-top: 10px;" },
              el(
                "table",
                { className: "data-table" },
                el("thead", {}, el("tr", {}, el("th", {}, "Explorer"), el("th", {}, "Previous"), el("th", {}, "New Total"), el("th", {}, "1978 Milestones"))),
                el(
                  "tbody",
                  {},
                  ...(refState.lastBatchXpResult.results || []).map((r) =>
                    el(
                      "tr",
                      {},
                      el("td", {}, el("strong", {}, r.name)),
                      el("td", {}, Number(r.previous_xp || 0).toLocaleString()),
                      el("td", {}, el("strong", {}, Number(r.new_xp || 0).toLocaleString())),
                      el(
                        "td",
                        {},
                        (r.newly_unlocked_milestones || []).length > 0
                          ? el("span", { className: "badge badge-gold" }, `★ Unlocked: ${r.newly_unlocked_milestones.map((m) => `${Number(m).toLocaleString()} XP`).join(", ")}`)
                          : el("span", { className: "muted" }, "—")
                      )
                    )
                  )
                )
              )
            )
          : null
      );

      root.append(
        groupHazardPanel,
        el("div", { className: "haven-market-grid" }, quickMutPanel, quickSalvagePanel),
        batchXpPanel
      );
      return root;
    }

    /* ========================================================================
     * PILLAR 2, SUBTAB 1: LOCATION & RUIN GENERATOR
     * ======================================================================== */
    function buildLocationPrepView() {
      const root = el("div", { className: "characters-body" });
      const terrains = cachedReference?.terrains || [];

      const kindSel = el(
        "select",
        { onChange: (e) => { refState.locKind = e.currentTarget.value; } },
        ...LOCATION_KINDS.map((k) => el("option", { value: k.id, selected: k.id === refState.locKind }, k.label))
      );
      const terrainSel = el(
        "select",
        { onChange: (e) => { refState.locTerrain = e.currentTarget.value; } },
        ...terrains.map((t) => el("option", { value: t.id, selected: t.id === refState.locTerrain }, t.label))
      );
      const seedIn = el("input", {
        type: "number",
        value: refState.locSeed,
        placeholder: "Optional seed",
        style: "width: 130px;",
        onInput: (e) => { refState.locSeed = e.currentTarget.value; },
      });

      root.append(
        el(
          "section",
          { className: "panel" },
          el("h2", {}, "1978 Wasteland Location & Ruin Generator"),
          el(
            "div",
            { style: "display: flex; flex-wrap: wrap; gap: 10px; align-items: center;" },
            kindSel,
            terrainSel,
            seedIn,
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary",
                onClick: async () => {
                  ctx.audio?.playSfx("dice_clack");
                  try {
                    const payload = { kind: refState.locKind, terrain: refState.locTerrain };
                    if (refState.locSeed.trim() !== "") payload.seed = Number(refState.locSeed);
                    refState.lastLocation = await apiJson("/api/referee/prep/location", {
                      method: "POST",
                      body: JSON.stringify(payload),
                    });
                    renderWorkspace();
                  } catch (err) {
                    showToast(err.message || "Location generation failed.", "danger");
                  }
                },
              },
              "Generate Location"
            )
          )
        )
      );

      const loc = refState.lastLocation;
      if (loc) {
        const alliance = loc.controlling_alliance || {};
        const leader = loc.leader || {};
        const borg = loc.borg_guard_check || {};
        const cache = loc.feature_cache || {};

        root.append(
          el(
            "section",
            { className: "panel" },
            el(
              "div",
              { className: "char-sheet-header", style: "margin-bottom: 12px;" },
              el(
                "div",
                {},
                el("p", { className: "eyebrow" }, `${loc.kind_label} · ${loc.terrain_label}`),
                el("h2", { style: "margin: 0;" }, loc.name)
              ),
              el(
                "div",
                { className: "card-meta" },
                el("span", { className: "badge badge-gold" }, loc.operational_state || "Active"),
                el(
                  "span",
                  { className: "badge" },
                  loc.warrior_count !== null && loc.warrior_count !== undefined
                    ? `Pop ${loc.population} (${loc.warrior_count} armed)`
                    : `Pop ${loc.population}`
                ),
                el("span", { className: loc.ambient_radiation_intensity > 0 ? "badge badge-danger" : "badge badge-ok" }, `Rad Int ${loc.ambient_radiation_intensity}`),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary btn-sm",
                    onClick: () => pinItemToActivePacket("locations", loc, loc.name),
                  },
                  "Save to Active Packet"
                )
              )
            ),
            el(
              "div",
              { className: "ref-readaloud-box", style: "margin-bottom: 12px;" },
              el(
                "div",
                { className: "char-mutation-head", style: "margin-bottom: 6px; font-style: normal;" },
                el("span", { className: "eyebrow", style: "margin: 0;" }, "Player Read-Aloud Box"),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-chip btn-sm",
                    onClick: (ev) => copyTextToClipboard(loc.player_read_aloud || "", ev.currentTarget),
                  },
                  "Copy Read-Aloud"
                )
              ),
              el("p", { style: "margin: 0;" }, loc.player_read_aloud || "")
            ),
            el(
              "div",
              { className: "ref-eyes-only-box" },
              el("p", { className: "eyebrow" }, "Referee Eyes Only"),
              el(
                "dl",
                { className: "stats", style: "margin: 6px 0 10px;" },
                el("div", {}, el("dt", {}, "Controlling Alliance"), el("dd", {}, `${alliance.name || "Independent"} (${alliance.presence || ""})`)),
                el("div", {}, el("dt", {}, "Secret Sign"), el("dd", {}, alliance.secret_sign || "—")),
                el("div", {}, el("dt", {}, "Local Leader"), el("dd", {}, `${leader.title || ""} ${leader.name || ""} (${leader.species_or_type || ""}) · ${leader.demeanor || ""}`)),
                el("div", {}, el("dt", {}, "Security Clearance"), el("dd", {}, loc.security_stage_label || `Stage ${loc.security_stage_id}`)),
                el("div", {}, el("dt", {}, "Ambient Radiation"), el("dd", {}, loc.ambient_radiation_note || "None")),
                borg.applicable
                  ? el(
                      "div",
                      {},
                      el("dt", {}, "25% Borg Guard Check"),
                      el("dd", {}, borg.present ? `ACTIVE: ${borg.count}× ${borg.unit} (${borg.stats_summary})` : `Clear (d100 = ${borg.roll})`)
                    )
                  : null
              ),
              el("h4", { style: "margin: 8px 0 4px; color: var(--gold);" }, "Tabletop Adventure Hooks"),
              el(
                "ul",
                { className: "char-log-list", style: "margin: 0 0 10px;" },
                ...(loc.adventure_hooks || []).map((h) => el("li", {}, h))
              ),
              el("h4", { style: "margin: 8px 0 4px; color: var(--gold);" }, "Feature & Loot Cache"),
              el("p", { style: "margin: 0 0 4px;" }, el("strong", {}, "Currency: "), `${cache.domars || 0} Domars`),
              el("p", { style: "margin: 0 0 6px;" }, el("strong", {}, "Curiosities: "), (cache.curiosities || []).join(" · ")),
              cache.artifact
                ? el(
                    "div",
                    { className: "char-slot-card", style: "margin-top: 6px;" },
                    el("strong", {}, `Hidden Relic: ${cache.artifact.secret_name} (Chart ${cache.artifact.chart} · ${cache.artifact.condition?.condition || "Fair"} · ${cache.artifact.identification_xp} XP)`),
                    el("p", { className: "muted", style: "margin: 4px 0 0; font-style: italic;" }, `Player Read-Aloud: ${cache.artifact.player_read_aloud || ""}`)
                  )
                : null
            )
          )
        );
      }

      return root;
    }

    /* ========================================================================
     * PILLAR 2, SUBTAB 2: HOARDS & SPOILER-FREE MYSTERY HANDOUTS
     * ======================================================================== */
    function buildHoardPrepView() {
      const root = el("div", { className: "characters-body" });

      const tierSel = el(
        "select",
        { onChange: (e) => { refState.hoardTier = e.currentTarget.value; } },
        ...HOARD_TIERS.map((t) => el("option", { value: t.id, selected: t.id === refState.hoardTier }, t.label))
      );
      const seedIn = el("input", {
        type: "number",
        value: refState.hoardSeed,
        placeholder: "Optional seed",
        style: "width: 130px;",
        onInput: (e) => { refState.hoardSeed = e.currentTarget.value; },
      });

      root.append(
        el(
          "section",
          { className: "panel" },
          el("h2", {}, "Treasure Hoards & Spoiler-Free 2471 Handouts"),
          el(
            "div",
            { style: "display: flex; flex-wrap: wrap; gap: 10px; align-items: center;" },
            tierSel,
            seedIn,
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary",
                onClick: async () => {
                  ctx.audio?.playSfx("coin_clink");
                  try {
                    const payload = { tier: refState.hoardTier };
                    if (refState.hoardSeed.trim() !== "") payload.seed = Number(refState.hoardSeed);
                    refState.lastHoard = await apiJson("/api/referee/prep/hoard", {
                      method: "POST",
                      body: JSON.stringify(payload),
                    });
                    renderWorkspace();
                  } catch (err) {
                    showToast(err.message || "Hoard generation failed.", "danger");
                  }
                },
              },
              "Roll Treasure Hoard"
            )
          )
        )
      );

      const h = refState.lastHoard;
      if (h) {
        const artifactCards = (h.artifacts || []).map((art) =>
          el(
            "div",
            { className: "haven-market-grid", style: "margin-top: 10px;" },
            el(
              "div",
              { className: "ref-readaloud-box" },
              el(
                "div",
                { className: "char-mutation-head", style: "margin-bottom: 6px; font-style: normal;" },
                el(
                  "div",
                  { className: "item-with-icon" },
                  buildItemIcon("Unidentified Ancient Relic", "relic", "is-sm"),
                  el("span", { className: "eyebrow", style: "margin: 0;" }, "Player Read-Aloud (Zero Spoilers)")
                ),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-chip btn-sm",
                    onClick: (ev) => copyTextToClipboard(art.player_read_aloud || "", ev.currentTarget),
                  },
                  "Copy Handout"
                )
              ),
              el("p", { style: "margin: 0;" }, art.player_read_aloud || "")
            ),
            el(
              "div",
              { className: "ref-eyes-only-box" },
              el(
                "div",
                { className: "char-mutation-head", style: "margin-bottom: 6px;" },
                el(
                  "div",
                  { className: "item-with-icon" },
                  buildItemIcon({ id: art.id, name: art.secret_name, image_url: art.image_url }, "artifact", "is-sm"),
                  el("strong", {}, art.secret_name)
                ),
                el(
                  "div",
                  { className: "card-meta" },
                  el("span", { className: "badge badge-gold" }, `Chart ${art.chart}`),
                  art.condition ? el("span", { className: "badge badge-ok" }, `${art.condition.condition} (${art.condition.chance_of_functioning}%)`) : null,
                  el("span", { className: "badge" }, `${art.identification_xp} XP`)
                )
              ),
              el(
                "div",
                { className: "card-meta", style: "margin-bottom: 6px;" },
                art.weapon_class !== null && art.weapon_class !== undefined ? el("span", { className: "badge" }, `WC ${art.weapon_class}`) : null,
                art.armor_class !== null && art.armor_class !== undefined ? el("span", { className: "badge" }, `AC ${art.armor_class}`) : null,
                art.power_source ? el("span", { className: "badge" }, art.power_source) : null,
                art.damage ? el("span", { className: "badge badge-warn" }, art.damage) : null,
                art.range ? el("span", { className: "badge" }, art.range) : null
              ),
              el("p", { className: "muted", style: "margin: 0 0 6px; font-size: 0.82rem;" }, art.referee_notes || ""),
              art.mystery_prompt
                ? el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-chip btn-sm",
                      onClick: (ev) => copyTextToClipboard(art.mystery_prompt, ev.currentTarget),
                    },
                    "Copy AI Mystery Prompt"
                  )
                : null
            )
          )
        );

        root.append(
          el(
            "section",
            { className: "panel" },
            el(
              "div",
              { className: "char-sheet-header", style: "margin-bottom: 10px;" },
              el("h2", { style: "margin: 0;" }, `${h.tier_label} Hoard`),
              el(
                "div",
                { className: "card-meta" },
                el("span", { className: "badge badge-gold" }, `${h.domars} Domars`),
                el("span", { className: "badge" }, `${h.gold} Gold (${h.gold_domar_equivalent} Domars)`),
                el("span", { className: "badge badge-ok" }, `${h.artifact_count} Relic(s) · ${h.total_identification_xp} ID XP`),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary btn-sm",
                    onClick: () => pinItemToActivePacket("hoards", h, `${h.tier_label} Hoard`),
                  },
                  "Save to Active Packet"
                )
              )
            ),
            (h.salvage_curiosities || []).length > 0
              ? el(
                  "div",
                  { style: "margin-bottom: 10px;" },
                  el("h4", { style: "margin: 0 0 6px; color: var(--gold);" }, "Salvage & Curiosities"),
                  el(
                    "ul",
                    { className: "char-log-list", style: "margin: 0;" },
                    ...h.salvage_curiosities.map((c) =>
                      el("li", {}, `[d100=${c.salvage_roll}] ${c.description} (${c.condition?.condition || "Fair"}) — ${c.curiosity_note || ""}`)
                    )
                  )
                )
              : null,
            artifactCards.length > 0
              ? el("div", {}, el("h4", { style: "margin: 8px 0 4px; color: var(--gold);" }, "Ancient Artifacts"), ...artifactCards)
              : el("p", { className: "muted" }, "No Ancient artifacts in this cache — currency and curiosities only.")
          )
        );
      }

      return root;
    }

    /* ========================================================================
     * PILLAR 2, SUBTAB 3: NPC & ENVOY FORGE
     * ======================================================================== */
    function buildNpcPrepView() {
      const root = el("div", { className: "characters-body" });
      const alliances = cachedReference?.alliances || [];

      const archSel = el(
        "select",
        { onChange: (e) => { refState.npcArchetype = e.currentTarget.value; } },
        ...NPC_ARCHETYPES.map((a) => el("option", { value: a.id, selected: a.id === refState.npcArchetype }, a.label))
      );
      const allSel = el(
        "select",
        { onChange: (e) => { refState.npcAllianceSlug = e.currentTarget.value; } },
        el("option", { value: "", selected: refState.npcAllianceSlug === "" }, "Random Cryptic Alliance"),
        ...alliances.map((al) => el("option", { value: al.id, selected: al.id === refState.npcAllianceSlug }, al.name))
      );
      const seedIn = el("input", {
        type: "number",
        value: refState.npcSeed,
        placeholder: "Optional seed",
        style: "width: 130px;",
        onInput: (e) => { refState.npcSeed = e.currentTarget.value; },
      });

      root.append(
        el(
          "section",
          { className: "panel" },
          el("h2", {}, "1978 Tabletop NPC & Envoy Forge"),
          el(
            "div",
            { style: "display: flex; flex-wrap: wrap; gap: 10px; align-items: center;" },
            archSel,
            allSel,
            seedIn,
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary",
                onClick: async () => {
                  ctx.audio?.playSfx("dice_clack");
                  try {
                    const payload = { archetype: refState.npcArchetype };
                    if (refState.npcAllianceSlug) payload.alliance_slug = refState.npcAllianceSlug;
                    if (refState.npcSeed.trim() !== "") payload.seed = Number(refState.npcSeed);
                    refState.lastNpc = await apiJson("/api/referee/prep/npc", {
                      method: "POST",
                      body: JSON.stringify(payload),
                    });
                    renderWorkspace();
                  } catch (err) {
                    showToast(err.message || "NPC generation failed.", "danger");
                  }
                },
              },
              "Roll Tabletop NPC"
            )
          )
        )
      );

      const npc = refState.lastNpc;
      if (npc) {
        const a = npc.attributes || {};
        const statGrid = el(
          "div",
          { className: "char-stat-grid", style: "margin: 10px 0;" },
          ...[
            ["PS", "Physical Strength", a.physical_strength],
            ["DX", "Dexterity", a.dexterity],
            ["CN", "Constitution", a.constitution],
            ["IN", "Intelligence", a.intelligence],
            ["MS", "Mental Strength", a.mental_strength],
            ["CH", "Charisma", a.charisma],
          ].map(([ab, lbl, val]) =>
            el("div", { className: "char-stat-box", title: lbl }, el("span", { className: "char-stat-abbr" }, ab), el("strong", { className: "char-stat-val" }, String(val ?? "—")), el("span", { className: "char-stat-label" }, lbl))
          )
        );

        root.append(
          el(
            "section",
            { className: "panel" },
            el(
              "div",
              { className: "char-sheet-header", style: "margin-bottom: 8px;" },
              el(
                "div",
                {},
                el("p", { className: "eyebrow" }, `${npc.role} · ${npc.species}`),
                el("h2", { style: "margin: 0;" }, npc.name)
              ),
              el(
                "div",
                { className: "card-meta" },
                el("span", { className: "badge badge-ok" }, `HP ${npc.max_hp}`),
                el("span", { className: "badge badge-gold" }, `AC ${npc.armor_class}`),
                el("span", { className: "badge" }, npc.attitude?.demeanor || "Neutral"),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-chip btn-sm",
                    onClick: (ev) => copyTextToClipboard(formatNpcPlainText(npc), ev.currentTarget),
                  },
                  "Copy Stat Block"
                ),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary btn-sm",
                    onClick: () => pinItemToActivePacket("npcs", npc, npc.name),
                  },
                  "Save to Active Packet"
                )
              )
            ),
            statGrid,
            el(
              "dl",
              { className: "stats", style: "margin-bottom: 10px;" },
              el("div", {}, el("dt", {}, "Weapon"), el("dd", {}, `${npc.weapon?.name || "Unarmed"} (${npc.weapon?.damage_dice || npc.weapon?.damage || "1d4"}, WC ${npc.weapon?.weapon_class ?? 1})`)),
              el("div", {}, el("dt", {}, "Armor"), el("dd", {}, `${npc.armor?.name || "Unarmored"}${npc.shield ? " + Shield" : ""}`)),
              el("div", {}, el("dt", {}, "Cryptic Alliance"), el("dd", {}, npc.alliance?.name || "Independent")),
              el("div", {}, el("dt", {}, "Secret Sign"), el("dd", {}, npc.alliance?.secret_sign || "—"))
            ),
            (npc.mutations || []).length > 0
              ? el(
                  "div",
                  { style: "margin-bottom: 10px;" },
                  el("h4", { style: "margin: 0 0 6px; color: var(--gold);" }, "Mutations"),
                  el(
                    "div",
                    { className: "char-slot-list" },
                    ...npc.mutations.map((m) =>
                      el(
                        "div",
                        { className: "char-slot-card" },
                        el("div", { className: "char-mutation-head" }, el("strong", {}, m.name), el("span", { className: m.is_defect ? "badge badge-danger" : "badge badge-ok" }, m.is_defect ? "Defect" : m.category)),
                        el("p", { className: "muted char-mutation-desc" }, m.description || "")
                      )
                    )
                  )
                )
              : el("p", { className: "muted", style: "margin: 0 0 10px;" }, (npc.psh_traits || []).join(" · ")),
            el(
              "div",
              { className: "ref-eyes-only-box" },
              el("p", { style: "margin: 0 0 4px;" }, el("strong", {}, "Motivation: "), npc.motivation || ""),
              el("p", { style: "margin: 0;" }, el("strong", {}, "Rumor / Adventure Hook: "), npc.rumor_hook || "")
            )
          )
        );
      }

      return root;
    }

    /* ========================================================================
     * PILLAR 2, SUBTAB 4: SESSION PREP PACKETS BINDER (+ EXPORT)
     * ======================================================================== */
    function buildPacketsBinderView() {
      const root = el("div", { className: "characters-body" });

      // Create New Packet form
      const titleIn = el("input", { type: "text", placeholder: "e.g. Session 3: Glass Crater Silo", required: true });
      const campIn = el("input", { type: "text", placeholder: "Campaign Name", value: "Gamma World 2471" });
      const numIn = el("input", { type: "number", min: "1", value: String(refState.packets.length + 1), style: "width: 90px;" });

      const createForm = el(
        "form",
        {
          className: "panel",
          onSubmit: async (e) => {
            e.preventDefault();
            const t = titleIn.value.trim();
            if (!t) return;
            try {
              const created = await apiJson("/api/referee/packets", {
                method: "POST",
                body: JSON.stringify({
                  title: t,
                  campaign_name: campIn.value.trim() || "Gamma World 2471",
                  session_number: Math.max(1, Number(numIn.value) || 1),
                }),
              });
              const prevSlug = refState.activePacketSlug;
              titleIn.value = "";
              if (prevSlug && prevSlug !== created.slug) {
                clearPacketDraft(prevSlug);
              }
              await refreshPackets(created.slug);
              ctx.audio?.playSfx("discovery");
              showToast(`Created prep packet "${created.title}".`, "ok");
              renderWorkspace();
            } catch (err) {
              showToast(err.message || "Could not create packet.", "danger");
            }
          },
        },
        el("h2", {}, "Session Prep Packets Binder"),
        el(
          "div",
          { style: "display: flex; flex-wrap: wrap; gap: 8px; align-items: center;" },
          titleIn,
          campIn,
          el("span", { className: "muted", style: "font-size: 0.82rem;" }, "Session #"),
          numIn,
          el("button", { type: "submit", className: "btn btn-primary btn-sm" }, "+ New Packet")
        )
      );

      root.append(createForm);

      // Saved Packets List
      if (refState.packets.length > 0) {
        const cards = refState.packets.map((p) => {
          const isActive = p.slug === refState.activePacketSlug;
          return el(
            "article",
            {
              className: "panel ref-packet-card",
              style: isActive ? "border-color: var(--gold);" : "",
            },
            el(
              "div",
              { className: "char-mutation-head" },
              el("strong", {}, p.title),
              isActive ? el("span", { className: "badge badge-gold" }, "Active") : el("span", { className: "badge" }, `#${p.session_number}`)
            ),
            el("p", { className: "muted", style: "margin: 0; font-size: 0.8rem;" }, `${p.campaign_name || "Gamma World"} · ${p.location_count} loc · ${p.encounter_count} enc · ${p.npc_count} NPC · ${p.hoard_count} hoard`),
            el(
              "div",
              { className: "char-form-actions", style: "margin-top: 4px;" },
              el(
                "button",
                {
                  type: "button",
                  className: isActive ? "btn btn-secondary btn-sm" : "btn btn-primary btn-sm",
                  onClick: async () => {
                    if (refState.activePacketSlug && refState.activePacketSlug !== p.slug) {
                      clearPacketDraft(refState.activePacketSlug);
                    }
                    await refreshPackets(p.slug);
                    renderWorkspace();
                  },
                },
                isActive ? "Editing Below" : "Open"
              ),
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary btn-sm",
                  onClick: async () => {
                    try {
                      const [exported, fullPacket] = await Promise.all([
                        apiJson(`/api/referee/packets/${encodeURIComponent(p.slug)}/export`),
                        fetchFullPacketBySlug(p.slug),
                      ]);
                      openExportPacketModal(exported, ctx, fullPacket);
                    } catch (err) {
                      showToast(err.message || "Export failed.", "danger");
                    }
                  },
                },
                "Export MD"
              ),
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary btn-sm",
                  onClick: () => printPacketBySlug(p.slug),
                },
                "Print Packet"
              ),
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-danger btn-sm",
                  onClick: async () => {
                    try {
                      await apiJson(`/api/referee/packets/${encodeURIComponent(p.slug)}`, { method: "DELETE" });
                      clearPacketDraft(p.slug);
                      await refreshPackets();
                      showToast(`Deleted packet "${p.title}".`, "warn");
                      renderWorkspace();
                    } catch (err) {
                      showToast(err.message || "Delete failed.", "danger");
                    }
                  },
                },
                "Delete"
              )
            )
          );
        });
        root.append(el("div", { className: "ref-packet-grid" }, ...cards));
      } else {
        root.append(
          el("section", { className: "panel" }, el("p", { className: "muted", style: "margin: 0;" }, "No session packets saved yet. Create one above or click Save to Active Packet from any prep generator."))
        );
      }

      // Active Packet Full Editor & Pinned Sections
      const pkt = refState.activePacket;
      if (pkt) {
        const existingDraft = getPacketDraft(pkt);
        const draftBadge = el(
          "span",
          {
            className: "badge badge-warn",
            hidden: !existingDraft?.dirty,
            style: "margin-left: 8px; vertical-align: middle;",
          },
          "Unsaved Draft"
        );

        const initialTitle = existingDraft?.dirty ? existingDraft.title : (pkt.title || "");
        const initialCamp = existingDraft?.dirty ? existingDraft.campaign_name : (pkt.campaign_name || "");
        const initialNum = existingDraft?.dirty ? existingDraft.session_number : String(pkt.session_number || 1);
        const initialSector = existingDraft?.dirty ? existingDraft.sector_notes : (pkt.sector_notes || "");
        const initialNotes = existingDraft?.dirty ? existingDraft.referee_notes : (pkt.referee_notes || "");

        const editTitle = el("input", { type: "text", value: initialTitle });
        const editCamp = el("input", { type: "text", value: initialCamp });
        const editNum = el("input", { type: "number", min: "1", value: initialNum });
        const editSector = el("textarea", { rows: "3", placeholder: "Sector geography, weather, timeline notes…" }, initialSector);
        const editNotes = el("textarea", { rows: "3", placeholder: "Private Referee secrets, pacing reminders…" }, initialNotes);

        const recordPacketDraft = () => {
          const d = ensurePacketDraft(pkt);
          if (!d) return;
          d.title = editTitle.value;
          d.campaign_name = editCamp.value;
          d.session_number = editNum.value;
          d.sector_notes = editSector.value;
          d.referee_notes = editNotes.value;
          d.dirty = true;
          draftBadge.hidden = false;
        };

        editTitle.addEventListener("input", recordPacketDraft);
        editCamp.addEventListener("input", recordPacketDraft);
        editNum.addEventListener("input", recordPacketDraft);
        editNum.addEventListener("change", recordPacketDraft);
        editSector.addEventListener("input", recordPacketDraft);
        editNotes.addEventListener("input", recordPacketDraft);

        const removePinned = async (sectionKey, idx) => {
          const nextArr = [...(pkt[sectionKey] || [])];
          nextArr.splice(idx, 1);
          try {
            refState.activePacket = await apiJson(`/api/referee/packets/${encodeURIComponent(pkt.slug)}`, {
              method: "PUT",
              body: JSON.stringify({
                [sectionKey]: nextArr,
                expected_revision: pkt.packet_revision ?? 0,
              }),
            });
            await refreshPackets(pkt.slug);
            renderWorkspace();
          } catch (err) {
            if (err?.status === 409) {
              await handlePacketConflict(pkt.slug);
              return;
            }
            showToast(err.message || "Could not remove item.", "danger");
          }
        };

        const buildPinnedSection = (heading, key, items, summaryFn, extraActionsFn = null) => {
          const arr = Array.isArray(items) ? items : [];
          return el(
            "div",
            { style: "margin-top: 12px;" },
            el("h4", { style: "margin: 0 0 6px; color: var(--gold);" }, `${heading} (${arr.length})`),
            arr.length === 0
              ? el("p", { className: "muted", style: "margin: 0; font-size: 0.82rem;" }, `None pinned yet.`)
              : el(
                  "div",
                  { className: "char-slot-list" },
                  ...arr.map((it, idx) => {
                    const extraBtns =
                      typeof extraActionsFn === "function" ? extraActionsFn(it, idx) || [] : [];
                    return el(
                      "div",
                      { className: "char-slot-card", style: "display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap;" },
                      el("span", {}, summaryFn(it)),
                      el(
                        "div",
                        { style: "display: flex; align-items: center; gap: 6px; flex-wrap: wrap;" },
                        ...extraBtns,
                        el("button", { type: "button", className: "btn btn-chip btn-sm", onClick: () => removePinned(key, idx) }, "Remove")
                      )
                    );
                  })
                )
          );
        };

        root.append(
          el(
            "section",
            { className: "panel" },
            el(
              "div",
              { className: "char-sheet-header", style: "margin-bottom: 12px;" },
              el("h3", { style: "margin: 0;" }, `Editing Packet: ${pkt.title}`, draftBadge),
              el(
                "div",
                { className: "char-form-actions", style: "margin: 0;" },
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary btn-sm",
                    onClick: async () => {
                      try {
                        const updated = await apiJson(`/api/referee/packets/${encodeURIComponent(pkt.slug)}`, {
                          method: "PUT",
                          body: JSON.stringify({
                            title: editTitle.value.trim() || pkt.title,
                            campaign_name: editCamp.value.trim(),
                            session_number: Math.max(1, Number(editNum.value) || 1),
                            sector_notes: editSector.value,
                            referee_notes: editNotes.value,
                            expected_revision: pkt.packet_revision ?? 0,
                          }),
                        });
                        clearPacketDraft(pkt.slug);
                        refState.activePacket = updated;
                        await refreshPackets(updated.slug);
                        showToast("Saved packet metadata.", "ok");
                        renderWorkspace();
                      } catch (err) {
                        if (err?.status === 409) {
                          await handlePacketConflict(pkt.slug);
                          return;
                        }
                        showToast(err.message || "Save failed.", "danger");
                      }
                    },
                  },
                  "Save Metadata"
                ),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    onClick: async () => {
                      try {
                        const exported = await apiJson(`/api/referee/packets/${encodeURIComponent(pkt.slug)}/export`);
                        openExportPacketModal(exported, ctx, pkt);
                      } catch (err) {
                        showToast(err.message || "Export failed.", "danger");
                      }
                    },
                  },
                  "Export Printable Markdown"
                ),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    onClick: () => printExportedPacket(pkt, ""),
                  },
                  "Print Packet"
                )
              )
            ),
            el(
              "div",
              { className: "char-form-grid" },
              el("div", { className: "char-field" }, el("label", {}, "Packet Title"), editTitle),
              el("div", { className: "char-field" }, el("label", {}, "Campaign Name"), editCamp),
              el("div", { className: "char-field" }, el("label", {}, "Session #"), editNum)
            ),
            el(
              "div",
              { className: "haven-market-grid", style: "margin-top: 8px;" },
              el("div", { className: "char-field" }, el("label", {}, "Sector & Setting Notes"), editSector),
              el("div", { className: "char-field" }, el("label", {}, "Referee Private Notes"), editNotes)
            ),
            buildPinnedSection("Locations & Ruins", "locations", pkt.locations, (x) => `${x.name || "Site"} (${x.kind_label || x.kind || ""}) · ${x.controlling_alliance?.name || "Independent"}`),
            buildPinnedSection(
              "Prepared Encounters",
              "encounters",
              pkt.encounters,
              (x) => {
                const count = Array.isArray(x.combatants) ? x.combatants.length : 0;
                const acNote = x.combat_summary?.armor_class !== undefined ? ` · AC ${x.combat_summary.armor_class}` : "";
                return `${x.name || "Encounter"} (${x.terrain_label || x.terrain || "Wasteland"}) · ${count} foe(s)${acNote}`;
              },
              (enc) => [
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary btn-sm",
                    onClick: (ev) =>
                      requestLoadSavedEncounter(enc, {
                        navigateToLive: true,
                        trigger: ev.currentTarget,
                      }),
                  },
                  "▶ Load Into Live HP Tracker"
                ),
              ]
            ),
            buildPinnedSection("NPCs & Envoys", "npcs", pkt.npcs, (x) => `${x.name || "NPC"} — ${x.role || ""} (${x.species || ""}) · HP ${x.max_hp ?? "?"} AC ${x.armor_class ?? "?"}`),
            buildPinnedSection("Treasure Hoards", "hoards", pkt.hoards, (x) => `${x.tier_label || "Hoard"} · ${x.domars ?? 0} Domars, ${x.gold ?? 0} Gold, ${x.artifact_count ?? 0} Relic(s)`)
          )
        );
      }

      return root;
    }

    /* ========================================================================
     * PILLAR 2, SUBTAB 5: REFERENCE LIBRARY (BESTIARY / WORKSHOP / ARTIFACTS / ALLIANCES)
     * ======================================================================== */
    async function mountReferenceLibrary(host) {
      if (typeof refereeModule._unmountEmbedded === "function") {
        refereeModule._unmountEmbedded();
        refereeModule._unmountEmbedded = null;
      }

      const libTabs = [
        { id: "bestiary", label: "Bestiary (48)" },
        { id: "workshop", label: "Mutant & Robot Workshop" },
        { id: "artifacts", label: "Artifact Vault & Charts" },
        { id: "alliances", label: "13 Cryptic Alliances" },
      ];

      const subBar = el(
        "div",
        { className: "ref-subnav", role: "tablist", "aria-label": "Referee Reference Library" },
        ...libTabs.map((t) =>
          el(
            "button",
            {
              type: "button",
              role: "tab",
              "aria-selected": String(refState.libraryTab === t.id),
              className: `ref-subnav-btn${refState.libraryTab === t.id ? " is-active" : ""}`,
              onClick: () => {
                refState.libraryTab = t.id;
                ctx.audio?.playSfx("panel_shift");
                renderWorkspace();
              },
            },
            t.label
          )
        )
      );

      const embedHost = el("div", { className: "characters-body" });
      host.append(subBar, embedHost);

      if (refState.libraryTab === "bestiary" && ctx.subModules?.bestiary) {
        const subMod = ctx.subModules.bestiary;
        await subMod.mount(embedHost, {
          ...ctx,
          embedded: true,
          refereeMode: true,
          onAddToTracker: (creature, individuals) => {
            const list = Array.isArray(individuals) ? individuals : [];
            const existingSame = refState.trackerCombatants.filter(
              (c) => c.sourceName === creature.name
            ).length;
            addCombatantsToTracker({
              combatants: list.map((ind, idx) => ({
                index: existingSame + idx + 1,
                label: `${creature.name} #${existingSame + idx + 1}`,
                max_hp: ind.hp,
                current_hp: ind.hp,
              })),
              sourceName: creature.name,
              ac: creature.stats?.armor_class,
              hd: creature.stats?.hit_dice,
              replace: false,
            });
            ctx.audio?.playSfx("discovery");
            showToast(`Added ${list.length}× ${creature.name} to Live HP Tracker!`, "ok");
          },
        });
        refereeModule._unmountEmbedded = () => subMod.unmount?.();
      } else if (refState.libraryTab === "workshop" && ctx.subModules?.workshop) {
        const subMod = ctx.subModules.workshop;
        await subMod.mount(embedHost, {
          ...ctx,
          embedded: true,
          refereeMode: true,
          onAddToTracker: (payload) => {
            if (!payload || typeof payload !== "object") return;
            const list =
              Array.isArray(payload.combatants) && payload.combatants.length > 0
                ? payload.combatants
                : [payload];
            const sourceName = String(
              payload.sourceName || payload.name || list[0]?.sourceName || list[0]?.name || "Workshop Unit"
            );
            const existingSame = refState.trackerCombatants.filter(
              (c) => c.sourceName === sourceName
            ).length;
            const normalized = list.map((unit, idx) => {
              const maxHp = Math.max(1, Number(unit.max_hp ?? unit.hp ?? 20));
              const curHp =
                unit.current_hp !== undefined && unit.current_hp !== null
                  ? Math.max(0, Math.min(maxHp, Number(unit.current_hp)))
                  : maxHp;
              return {
                label: unit.label || `${sourceName} #${existingSame + idx + 1}`,
                max_hp: maxHp,
                current_hp: curHp,
                energy_screen_hp: Math.max(0, Number(unit.energy_screen_hp ?? 0)),
                ac: unit.ac ?? payload.ac ?? "—",
                hd: unit.hd ?? payload.hd ?? "—",
                notes: String(unit.notes || payload.notes || ""),
              };
            });
            addCombatantsToTracker({
              combatants: normalized,
              sourceName,
              ac: payload.ac ?? list[0]?.ac ?? "—",
              hd: payload.hd ?? list[0]?.hd ?? "—",
              replace: false,
            });
            ctx.audio?.playSfx("discovery");
            showToast(
              `Added ${normalized.length > 1 ? `${normalized.length}× ` : ""}${sourceName} to Live HP Tracker!`,
              "ok"
            );
          },
        });
        refereeModule._unmountEmbedded = () => subMod.unmount?.();
      } else if (refState.libraryTab === "artifacts" && ctx.subModules?.artifactLab) {
        const subMod = ctx.subModules.artifactLab;
        await subMod.mount(embedHost, { ...ctx, embedded: true, refereeMode: true });
        // Hide redundant full-page module hero when embedded inside Referee Library
        const innerHero = embedHost.querySelector(".module-hero");
        if (innerHero) innerHero.hidden = true;
        refereeModule._unmountEmbedded = () => subMod.unmount?.();
      } else {
        // Searchable 13 Cryptic Alliances GM Dossier
        const alliances = cachedReference?.alliances || [];
        const searchIn = el("input", {
          type: "search",
          placeholder: "Filter alliance name, secret sign, HQ, or attitude…",
          autocomplete: "off",
        });
        const countEl = el("p", { className: "count" });
        const gridEl = el("div", { className: "char-mutations-grid" });

        const paintAlliances = () => {
          const q = searchIn.value.trim().toLowerCase();
          const list = alliances.filter((al) => {
            if (!q) return true;
            return [al.name, ...(al.aliases || []), al.summary, al.goals, al.secret_sign, al.attitude, al.headquarters_or_locations]
              .some((v) => String(v || "").toLowerCase().includes(q));
          });
          clearEl(gridEl);
          countEl.textContent = `${list.length} of ${alliances.length} Cryptic Alliances`;
          for (const al of list) {
            gridEl.append(
              el(
                "article",
                { className: "panel" },
                el("h3", {}, al.name),
                (al.aliases || []).length > 0
                  ? el("div", { className: "card-meta", style: "margin-bottom: 6px;" }, ...al.aliases.map((a) => el("span", { className: "badge badge-gold" }, a)))
                  : null,
                el("p", { style: "font-size: 0.88rem;" }, al.summary || ""),
                el(
                  "dl",
                  { className: "stats" },
                  el("div", {}, el("dt", {}, "Secret Sign"), el("dd", {}, al.secret_sign || "—")),
                  el("div", {}, el("dt", {}, "Attitude"), el("dd", {}, al.attitude || "—"))
                ),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    style: "margin-top: 8px;",
                    onClick: (ev) =>
                      ctx.openDialog({
                        title: al.name,
                        subtitle: "1978 Cryptic Alliance GM Dossier",
                        content: buildAllianceDetailBlock(al),
                        trigger: ev.currentTarget,
                      }),
                  },
                  "Inspect Full Dossier"
                )
              )
            );
          }
        };

        searchIn.addEventListener("input", paintAlliances);
        paintAlliances();

        embedHost.append(
          el(
            "div",
            { className: "toolbar" },
            el(
              "div",
              { className: "toolbar-inner" },
              el("div", { className: "field-inline field-search" }, el("label", {}, "Find"), searchIn),
              countEl
            )
          ),
          gridEl
        );
      }
    }

    /* ========================================================================
     * MAIN WORKSPACE RENDERER
     * ======================================================================== */
    async function renderWorkspace() {
      if (!mounted) return;
      if (typeof refereeModule._unmountEmbedded === "function") {
        refereeModule._unmountEmbedded();
        refereeModule._unmountEmbedded = null;
      }

      clearEl(container);

      const isLive = refState.pillar === "live";

      // Active Packet quick selector in header
      const pktSelect = el(
        "select",
        {
          "aria-label": "Active Session Prep Packet",
          style: "max-width: 220px; padding: 6px 10px; font-size: 0.82rem;",
          onChange: async (e) => {
            const nextSlug = e.currentTarget.value;
            if (refState.activePacketSlug && refState.activePacketSlug !== nextSlug) {
              clearPacketDraft(refState.activePacketSlug);
            }
            await refreshPackets(nextSlug);
            renderWorkspace();
          },
        },
        refState.packets.length === 0
          ? el("option", { value: "" }, "No Prep Packet (Auto-creates)")
          : null,
        ...refState.packets.map((p) =>
          el(
            "option",
            { value: p.slug, selected: p.slug === refState.activePacketSlug },
            `Packet: ${p.title}`
          )
        )
      );

      const head = el(
        "header",
        { className: "ref-workspace-head" },
        el(
          "div",
          {},
          el("p", { className: "eyebrow" }, "Gamma World 1978 · Physical Tabletop Referee Companion"),
          el("h1", {}, isLive ? "Run the Table — Live Session Screen" : "Campaign Prep — Worldbuilding & Handouts")
        ),
        el(
          "div",
          { style: "display: flex; align-items: center; gap: 8px; flex-wrap: wrap;" },
          pktSelect,
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              onClick: () => {
                if (!isLive && refState.prepTab === "packets" && refState.activePacket) {
                  printExportedPacket(refState.activePacket, "");
                } else {
                  window.print();
                }
              },
            },
            !isLive && refState.prepTab === "packets" && refState.activePacket ? "Print Packet" : "Print View"
          )
        )
      );

      const subTabs = isLive
        ? [
            { id: "screen", label: "1978 Referee Screen" },
            { id: "encounters", label: `Live Encounter & HP Tracker${refState.trackerCombatants.length > 0 ? ` (${refState.trackerCombatants.length})` : ""}` },
            { id: "table", label: "Hazards, Mutations & Party XP" },
          ]
        : [
            { id: "locations", label: "Locations & Ruins" },
            { id: "hoards", label: "Hoards & Handouts" },
            { id: "npcs", label: "NPC & Envoy Forge" },
            { id: "packets", label: `Session Prep Binder (${refState.packets.length})` },
            { id: "library", label: "Reference Library" },
          ];

      const activeTabId = isLive ? refState.liveTab : refState.prepTab;

      const subNav = el(
        "nav",
        { className: "ref-subnav", role: "tablist", "aria-label": isLive ? "Live Session Tools" : "Campaign Prep Tools" },
        ...subTabs.map((t) =>
          el(
            "button",
            {
              type: "button",
              role: "tab",
              "aria-selected": String(activeTabId === t.id),
              className: `ref-subnav-btn${activeTabId === t.id ? " is-active" : ""}`,
              onClick: () => {
                if (isLive) refState.liveTab = t.id;
                else refState.prepTab = t.id;
                saveLiveTrackerState();
                ctx.audio?.playSfx("panel_shift");
                renderWorkspace();
              },
            },
            t.label
          )
        )
      );

      const bodyHost = el("div", { className: "characters-body" });
      container.append(head, subNav, bodyHost);

      if (isLive) {
        if (refState.liveTab === "screen") {
          bodyHost.append(buildRefereeScreenView());
        } else if (refState.liveTab === "encounters") {
          bodyHost.append(buildLiveEncounterTrackerView());
        } else {
          bodyHost.append(buildTableToolsView());
        }
      } else {
        if (refState.prepTab === "locations") {
          bodyHost.append(buildLocationPrepView());
        } else if (refState.prepTab === "hoards") {
          bodyHost.append(buildHoardPrepView());
        } else if (refState.prepTab === "npcs") {
          bodyHost.append(buildNpcPrepView());
        } else if (refState.prepTab === "packets") {
          bodyHost.append(buildPacketsBinderView());
        } else {
          await mountReferenceLibrary(bodyHost);
        }
      }
    }

    await renderWorkspace();
  },
};
