/**
 * Artifact Examination Bench, Field Relic Modal, Wasteland Trading Post & 1978 Catalog.
 *
 * Exports mountable inline components so Play & Explore never bounces out of
 * Haven Outpost (#haven/bench, #haven/market) or Wasteland Expedition (#wasteland):
 *   - renderInlineArtifactExaminer(container, ctx, options)
 *   - openFieldArtifactExaminerModal(ctx, options)
 *   - renderHavenTradingPostPanel(container, ctx, options)
 *   - mountArtifactLab(container, ctx) / artifactLabModule (Referee Library & legacy #artifact-lab)
 *
 * Strictly zero-CDN, zero-innerHTML, and never passes null to native Element.prototype.append().
 */

import {
  buildItemIcon,
  clearEl,
  copyTextToClipboard,
  el,
  formatItemShotsLabel,
  isExplorerAtHaven,
  isUnidentifiedRelicName,
  parseConditionFromNotes,
  renderReturnBreadcrumb,
  renderSceneBanner,
  renderStatusPill,
  showToast,
} from "/web/js/ui_shared.js?v=20";
import {
  renderArtifactFlowchartSvg,
  renderOscilloscopeProbeWidget,
} from "/web/js/modules/crt_console.js?v=20";

let cachedCatalog = null;
let cachedCharts = null;
let cachedMarket = null;

const MYSTERY_ICON_URL = "/assets/images/items/mystery-relic.webp";

const CONDITION_INFO = {
  "Obviously Broken": { chance: 0, mult: 0.15 },
  Poor: { chance: 20, mult: 0.4 },
  Fair: { chance: 40, mult: 0.7 },
  Good: { chance: 60, mult: 1.0 },
  Excellent: { chance: 80, mult: 1.35 },
  Perfect: { chance: 100, mult: 1.75 },
};

const REPAIRABLE_CONDITIONS = new Set(["Obviously Broken", "Poor", "Fair", "Good"]);
const EQUIPPABLE_WEAPON_CATEGORIES = new Set(["pistols", "rifles", "energy_weapons"]);
const EQUIPPABLE_ARMOR_CATEGORIES = new Set(["armor"]);

const CATEGORY_BASE_DOMARS = {
  grenades: 35,
  medical_equipment: 55,
  misc_energy_devices: 75,
  energy_weapons: 110,
  pistols: 120,
  armor: 150,
  rifles: 180,
  bombs_and_missiles: 200,
  robotic_units: 400,
  vehicles: 600,
};

const CHART_VALUE_MULTIPLIERS = { A: 1.0, B: 1.35, C: 1.8 };

async function ensureArtifactAssets(apiJson) {
  if (cachedCatalog && cachedCharts && cachedMarket) {
    return {
      catalog: cachedCatalog,
      charts: cachedCharts,
      market: cachedMarket,
    };
  }
  const [catalogRes, chartsRes, marketRes] = await Promise.all([
    cachedCatalog ? Promise.resolve(cachedCatalog) : apiJson("/api/artifacts"),
    cachedCharts ? Promise.resolve(cachedCharts) : apiJson("/api/artifacts/charts"),
    cachedMarket
      ? Promise.resolve(cachedMarket)
      : apiJson("/api/artifacts/market").catch(() => null),
  ]);
  cachedCatalog = catalogRes;
  cachedCharts = chartsRes;
  if (marketRes) {
    cachedMarket = marketRes;
  }
  return {
    catalog: cachedCatalog,
    charts: cachedCharts,
    market: cachedMarket,
  };
}

function parseChartFromText(text) {
  if (!text || typeof text !== "string") return null;
  const m = text.match(/\bChart\s+([ABC])\b/i);
  return m ? m[1].toUpperCase() : null;
}

function findCatalogArtifact(catalog, idOrName) {
  if (!catalog || !Array.isArray(catalog.items) || !idOrName) return null;
  const target = String(idOrName).trim().toLowerCase();
  return (
    catalog.items.find(
      (i) =>
        String(i.id || "").toLowerCase() === target ||
        String(i.name || "").toLowerCase() === target
    ) || null
  );
}

function normalizeConditionObject(rawCond, fallbackText = "") {
  if (rawCond && typeof rawCond === "object" && rawCond.condition) {
    const label = String(rawCond.condition);
    const info = CONDITION_INFO[label] || CONDITION_INFO.Fair;
    return {
      roll: rawCond.roll ?? 8,
      dice: Array.isArray(rawCond.dice) ? rawCond.dice : [4, 4],
      condition: label,
      chance_of_functioning:
        rawCond.chance_of_functioning !== undefined && rawCond.chance_of_functioning !== null
          ? Number(rawCond.chance_of_functioning)
          : info.chance,
    };
  }
  if (typeof rawCond === "string" && rawCond.trim()) {
    const trimmed = rawCond.trim();
    const matchedKey =
      Object.keys(CONDITION_INFO).find(
        (k) => k.toLowerCase() === trimmed.toLowerCase()
      ) || null;
    if (matchedKey) {
      return {
        roll: 8,
        dice: [4, 4],
        condition: matchedKey,
        chance_of_functioning: CONDITION_INFO[matchedKey].chance,
      };
    }
    const parsedFromStr = parseConditionFromNotes(trimmed);
    if (parsedFromStr) return parsedFromStr;
  }
  const parsedFallback = parseConditionFromNotes(fallbackText);
  if (parsedFallback) return parsedFallback;
  return {
    roll: 8,
    dice: [4, 4],
    condition: "Fair",
    chance_of_functioning: 40,
  };
}

function extractRevealedArtifact(rawRevealed, catalog) {
  if (!rawRevealed || typeof rawRevealed !== "object") return null;
  const inner =
    rawRevealed.artifact && typeof rawRevealed.artifact === "object"
      ? rawRevealed.artifact
      : rawRevealed.item && typeof rawRevealed.item === "object"
        ? rawRevealed.item
        : rawRevealed;
  const match =
    findCatalogArtifact(catalog, inner.id) ||
    findCatalogArtifact(catalog, inner.name);
  const merged = match ? { ...match, ...inner } : { ...inner };
  if (
    rawRevealed.identification_xp !== undefined &&
    rawRevealed.identification_xp !== null
  ) {
    merged.identification_xp = Number(rawRevealed.identification_xp);
  }
  return merged;
}

function findMarketArtifact(market, idOrName) {
  if (!market || !Array.isArray(market.artifacts) || !idOrName) return null;
  const target = String(idOrName).trim().toLowerCase();
  return (
    market.artifacts.find(
      (i) =>
        String(i.id || "").toLowerCase() === target ||
        String(i.name || "").toLowerCase() === target
    ) || null
  );
}

function computeBaseDomars(item, market) {
  const mArt = findMarketArtifact(market, item?.id || item?.name);
  if (mArt && typeof mArt.base_domars === "number") {
    return mArt.base_domars;
  }
  const cat = String(item?.category || "").toLowerCase();
  const chart = String(item?.chart || "A").toUpperCase();
  const catBase = CATEGORY_BASE_DOMARS[cat] ?? 60;
  const chartMult = CHART_VALUE_MULTIPLIERS[chart] ?? 1.0;
  return Math.round(catBase * chartMult);
}

function estimateSellDomars(item, conditionLabel, market) {
  const base = computeBaseDomars(item, market);
  const info = CONDITION_INFO[conditionLabel] || CONDITION_INFO.Fair;
  return Math.max(5, Math.round(base * info.mult * 0.65));
}

function estimateRepairDomars(item, market) {
  const mArt = findMarketArtifact(market, item?.id || item?.name);
  if (mArt && typeof mArt.repair_domars === "number") {
    return mArt.repair_domars;
  }
  const base = computeBaseDomars(item, market);
  return Math.max(10, Math.round(base * 0.25));
}

function isEquippableArtifact(item) {
  if (!item) return false;
  const cat = String(item.category || "").toLowerCase();
  if (
    EQUIPPABLE_WEAPON_CATEGORIES.has(cat) &&
    item.weapon_class !== null &&
    item.weapon_class !== undefined
  ) {
    return true;
  }
  if (
    EQUIPPABLE_ARMOR_CATEGORIES.has(cat) &&
    item.armor_class !== null &&
    item.armor_class !== undefined
  ) {
    return true;
  }
  return false;
}

function categoryFallbackKind(category) {
  const cat = String(category || "").toLowerCase();
  if (EQUIPPABLE_WEAPON_CATEGORIES.has(cat) || cat === "grenades" || cat === "bombs_and_missiles") {
    return "weapon";
  }
  if (cat === "armor") return "armor";
  if (cat === "medical_equipment") return "medical";
  if (cat === "robotic_units") return "robot";
  return "artifact";
}

function detectExplorerTraits(sheet) {
  if (!sheet || typeof sheet !== "object") {
    return { inScore: 12, hasGenius: false, hasMolecular: false };
  }
  const attrs = sheet.attributes || {};
  const attrIn = attrs.intelligence ?? attrs.in ?? attrs.IN;
  const inScore = typeof attrIn === "number" && Number.isFinite(attrIn) ? attrIn : 12;

  const allMutations = [
    ...(Array.isArray(sheet.mental_mutations) ? sheet.mental_mutations : []),
    ...(Array.isArray(sheet.physical_mutations) ? sheet.physical_mutations : []),
  ];

  let hasGenius = false;
  let hasMolecular = false;
  for (const m of allMutations) {
    if (!m || m.is_defect) continue;
    const lower = String(m.name || "").trim().toLowerCase();
    if (lower.includes("genius")) hasGenius = true;
    if (lower.includes("molecular understanding")) hasMolecular = true;
  }

  return { inScore, hasGenius, hasMolecular };
}

function computeExaminationModifiers(inScore, hasGenius, hasMolecular, chartId = "A") {
  const score = Number.isFinite(inScore) ? inScore : 10;
  let inMod = 0;
  if (score > 15) {
    inMod = -(score - 15);
  } else if (score < 7) {
    inMod = 7 - score;
  }
  const normChart = String(chartId || "A").trim().toUpperCase();
  const geniusMod = hasGenius ? -1 : 0;
  const autoIdentify = Boolean(hasMolecular && normChart === "A");
  const molecularMod = hasMolecular && normChart !== "A" ? -2 : 0;
  return {
    inMod,
    geniusMod,
    molecularMod,
    autoIdentify,
    totalMod: inMod + geniusMod + molecularMod,
  };
}

function formatMod(value) {
  return value >= 0 ? `+${value}` : `${value}`;
}

function formatXpNum(value) {
  return Math.max(0, Math.floor(Number(value || 0))).toLocaleString("en-US");
}

function shapeLabel(shape) {
  if (shape === "square") return "Square";
  if (shape === "circle") return "Loop (Circle)";
  if (shape === "diamond") return "Danger Diamond";
  if (shape === "terminal") return "Terminal";
  return shape || "Node";
}

function shapeBadgeClass(shape, outcome) {
  if (outcome === "figured_out") return "badge badge-ok";
  if (shape === "diamond" || outcome === "mishap") return "badge badge-danger";
  if (shape === "square") return "badge badge-gold";
  return "badge";
}

function chartBadgeClass(chartId) {
  if (chartId === "C") return "badge badge-danger";
  if (chartId === "B") return "badge badge-gold";
  return "badge badge-ok";
}

function artifactMatches(item, query, category) {
  if (category && item.category !== category) {
    return false;
  }
  if (!query) {
    return true;
  }
  const q = query.toLowerCase();
  const fields = [
    item.name,
    item.category,
    item.chart,
    item.power_source,
    item.damage,
    item.range,
    item.weight_or_notes,
    item.description,
  ];
  return fields.some((val) => val && String(val).toLowerCase().includes(q));
}

function getUnidentifiedRelics(sheet) {
  if (!sheet || !Array.isArray(sheet.inventory)) return [];
  return sheet.inventory
    .map((entry, idx) => ({ entry, idx }))
    .filter(({ entry }) => entry && Number(entry.quantity ?? 1) > 0 && isUnidentifiedRelicName(entry.name));
}

async function syncServerCharacter(ctx, updatedChar, fallbackCharId) {
  const charId = updatedChar?.id || fallbackCharId || null;
  if (updatedChar && updatedChar.id && typeof ctx.refreshActiveExplorerHud === "function") {
    ctx.refreshActiveExplorerHud(updatedChar);
  }
  if (charId && typeof ctx.setActiveCharacter === "function") {
    await ctx.setActiveCharacter(charId);
  }
  if (typeof ctx.refreshRoster === "function") {
    await ctx.refreshRoster();
  }
}

function openArtifactModal(item, trigger, ctx, onExamine) {
  const { openDialog, closeDialog } = ctx;
  const idXp = Number(item.identification_xp || 0);

  const statRows = [
    ["Examination Chart", `Chart ${item.chart || "A"}`],
    ["Category", (item.category || "").replace(/_/g, " ")],
    ["Weapon Class", item.weapon_class !== null && item.weapon_class !== undefined ? String(item.weapon_class) : "—"],
    ["Armor Class", item.armor_class !== null && item.armor_class !== undefined ? String(item.armor_class) : "—"],
    ["Power Source", item.power_source || "None / N/A"],
    ["Shots / Duration", item.shots_or_duration || "—"],
    ["Range", item.range || "—"],
    ["Damage / Effect", item.damage || "—"],
    ["Identification XP", idXp > 0 ? `${formatXpNum(idXp)} XP` : "—"],
  ];

  const statsList = el(
    "dl",
    { className: "stats" },
    ...statRows.map(([label, value]) =>
      el("div", {}, el("dt", {}, label), el("dd", {}, value))
    )
  );

  const actions =
    typeof onExamine === "function"
      ? el(
          "div",
          { className: "char-form-actions" },
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              onClick: () => {
                closeDialog();
                onExamine(item);
              },
            },
            "Examine on Flowchart"
          )
        )
      : null;

  const body = el(
    "div",
    { className: "details" },
    el(
      "div",
      { className: "item-modal-hero" },
      buildItemIcon(item, categoryFallbackKind(item.category), "is-lg"),
      statsList
    ),
    item.weight_or_notes
      ? el("p", { className: "muted" }, `Notes: ${item.weight_or_notes}`)
      : null,
    el("h3", {}, "Referee Notes & Function"),
    el("p", { className: "description" }, item.description || "No description recorded."),
    actions
  );

  openDialog({
    title: item.name,
    subtitle: `Chart ${item.chart || "A"} · ${(item.category || "").replace(/_/g, " ")}`,
    content: body,
    trigger,
  });
}

/**
 * Mounts the full inline 1978 Artifact Examination Bench inside ANY container
 * (Haven Outpost Artifact Bench, Wasteland Field Inspection Modal, or Referee Library).
 */
export async function renderInlineArtifactExaminer(container, ctx, options = {}) {
  const { apiJson } = ctx;
  const isRefereeMode = Boolean(options.refereeMode ?? ctx.refereeMode);
  const allowSell = options.allowSell !== undefined ? Boolean(options.allowSell) : !isRefereeMode;
  const allowManualSelect =
    options.allowManualSelect !== undefined ? Boolean(options.allowManualSelect) : isRefereeMode;
  const locationLabel =
    options.locationLabel ||
    (isRefereeMode ? "1978 Artifact Flowchart Simulator" : "Haven Artifact Bench");
  const compact = Boolean(options.compact);

  clearEl(container);
  container.append(el("p", { className: "muted" }, "Warming up Pre-Collapse diagnostic bench…"));

  let assets;
  try {
    assets = await ensureArtifactAssets(apiJson);
  } catch (err) {
    clearEl(container);
    container.append(
      el(
        "div",
        { className: "char-banner char-banner-error", role: "alert" },
        `Failed to load artifact archives: ${err.message}`
      )
    );
    return { destroy() {} };
  }

  const catalog = assets.catalog;
  const charts = assets.charts;
  const market = assets.market;

  let destroyed = false;
  let currentChar = options.character || (ctx.getActiveCharacter ? ctx.getActiveCharacter() : null);

  const initialTraits = detectExplorerTraits(currentChar);

  const state = {
    selectedItem: null,
    ownedRelicMeta: null, // Server-locked metadata from POST /api/artifacts/inspect-relic
    condition: { roll: 8, dice: [4, 4], condition: "Fair", chance_of_functioning: 40 },
    cloakedMystery: options.cloaked !== undefined ? Boolean(options.cloaked) : !isRefereeMode,
    chartId: "A",
    inScore: initialTraits.inScore,
    hasGenius: initialTraits.hasGenius,
    hasMolecular: initialTraits.hasMolecular,
    manualOverride: isRefereeMode || !currentChar,
    currentNode: "S",
    trail: [{ id: "S", label: "Start (S)", shape: "square" }],
    logs: [],
    terminal: false,
    lastOutcome: null,
    lastStep: null,
    salvageResult: options.salvage || null,
    mysteryPrompt: "",
    promptFeedback: "",
    labError: "",
    explorerSwitchWarning: "",
    examinerCharId: currentChar?.id ? String(currentChar.id) : null,
    pendingInventoryIndex: null,
    pendingItemUid: null,
    pendingRelicName: null,
    claimFeedback: "",
    claimXpAwarded: 0,
    claimNewXp: null,
    claimExperienceStatus: null,
    claimRolledBonuses: [],
    claimBonusBusy: false,
    claimedThisSession: false,
    claimBusy: false,
    showPracticeControls: allowManualSelect,
    activeProbeChallenge: null,
    pendingProbeToken: null,
    pendingProbeMod: null,
    pendingProbeNode: null,
    pendingProbeSummary: "",
    probeBusy: false,
  };

  function isOwnedRelicSession(activeChar = getActiveChar()) {
    return Boolean(
      !isRefereeMode &&
        activeChar &&
        activeChar.id &&
        Number.isInteger(state.pendingInventoryIndex) &&
        state.pendingInventoryIndex >= 0 &&
        (!state.examinerCharId || String(state.examinerCharId) === String(activeChar.id))
    );
  }

  function getActiveChar() {
    if (ctx.getActiveCharacter) {
      const live = ctx.getActiveCharacter();
      if (live && (!options.character || live.id === options.character.id || live.id === currentChar?.id)) {
        currentChar = live;
      } else if (live && !options.character) {
        currentChar = live;
      }
    }
    return currentChar;
  }

  function syncTraitsFromChar(sheet) {
    if (!sheet || !sheet.attributes) return;
    const t = detectExplorerTraits(sheet);
    state.inScore = t.inScore;
    state.hasGenius = t.hasGenius;
    state.hasMolecular = t.hasMolecular;
    if (!isRefereeMode) {
      state.manualOverride = false;
    }
  }

  function resetExamination(chartId) {
    const targetChart = String(chartId || state.chartId || "A").toUpperCase();
    const chartDef = charts.charts[targetChart] || charts.charts.A;
    const startId = chartDef.start_node || "S";
    const startNode = chartDef.nodes[startId];

    state.chartId = targetChart;
    state.currentNode = startId;
    state.trail = [{ id: startId, label: startNode.label, shape: startNode.shape }];
    state.logs = [];
    state.terminal = false;
    state.lastOutcome = null;
    state.lastStep = null;
    state.labError = "";
    state.claimFeedback = "";
    state.claimXpAwarded = 0;
    state.claimNewXp = null;
    state.claimExperienceStatus = null;
    state.claimRolledBonuses = [];
    state.claimBonusBusy = false;
    state.claimedThisSession = false;
    state.activeProbeChallenge = null;
    state.pendingProbeToken = null;
    state.pendingProbeMod = null;
    state.pendingProbeNode = null;
    state.pendingProbeSummary = "";
    state.probeBusy = false;
  }

  function selectArtifactForBench(item, conditionObj = null, enableMystery = true) {
    state.selectedItem = item;
    state.ownedRelicMeta = null;
    if (conditionObj) {
      state.condition = normalizeConditionObject(conditionObj);
    }
    state.cloakedMystery = Boolean(enableMystery);
    state.mysteryPrompt = "";
    state.promptFeedback = "";
    state.explorerSwitchWarning = "";
    state.pendingInventoryIndex = null;
    state.pendingItemUid = null;
    state.pendingRelicName = null;
    resetExamination(item?.chart || "A");
  }

  async function loadOwnedRelicFromServer({
    charId = null,
    inventoryIndex = null,
    itemUid = null,
    relicName = null,
    notes = "",
    conditionObj = null,
    preferredChart = null,
  } = {}) {
    const active = getActiveChar();
    const resolvedCharId = charId || active?.id || null;
    if (!resolvedCharId || !Number.isInteger(inventoryIndex) || inventoryIndex < 0) {
      throw new Error("A valid owned Unidentified Ancient Relic slot is required.");
    }

    const res = await apiJson("/api/artifacts/inspect-relic", {
      method: "POST",
      body: JSON.stringify({
        char_id: resolvedCharId,
        inventory_index: inventoryIndex,
        item_uid: itemUid || undefined,
        expected_revision: active?.inventory_revision ?? undefined,
      }),
    });

    const resolvedIdx = Number.isInteger(res?.inventory_index)
      ? res.inventory_index
      : inventoryIndex;
    const resolvedChart = String(
      res?.chart ||
        preferredChart ||
        parseChartFromText(res?.relic_label || relicName) ||
        parseChartFromText(notes) ||
        "A"
    ).toUpperCase();
    const resolvedLabel =
      res?.relic_label || relicName || "Unidentified Ancient Relic";
    const resolvedCond = normalizeConditionObject(
      typeof res?.condition === "string" && res?.condition_chance !== undefined
        ? {
            condition: res.condition,
            chance_of_functioning: Number(res.condition_chance),
          }
        : res?.condition || conditionObj,
      `${relicName || ""} ${notes || ""}`
    );

    state.selectedItem = null; // Identity remains strictly sealed server-side until terminal F!
    state.ownedRelicMeta = {
      inventory_index: resolvedIdx,
      relic_label: resolvedLabel,
      chart: resolvedChart,
      complexity: res?.complexity ? String(res.complexity) : "",
      mystery_prompt: res?.mystery_prompt ? String(res.mystery_prompt) : "",
      locked: Boolean(res?.locked ?? true),
    };
    state.pendingInventoryIndex = resolvedIdx;
    state.pendingItemUid = res?.item_uid || itemUid || null;
    state.pendingRelicName = resolvedLabel;
    if (
      res?.inventory_revision !== undefined &&
      res?.inventory_revision !== null &&
      currentChar
    ) {
      currentChar.inventory_revision = res.inventory_revision;
    }
    state.examinerCharId = String(resolvedCharId);
    state.condition = resolvedCond;
    state.cloakedMystery = true;
    state.salvageResult = null;
    state.mysteryPrompt = "";
    state.promptFeedback = "";
    state.explorerSwitchWarning = "";
    if (typeof res?.intelligence === "number" && Number.isFinite(res.intelligence)) {
      state.inScore = res.intelligence;
    }
    if (typeof res?.has_genius_capability === "boolean") {
      state.hasGenius = res.has_genius_capability;
    }
    if (typeof res?.has_molecular_understanding === "boolean") {
      state.hasMolecular = res.has_molecular_understanding;
    }
    if (!isRefereeMode) {
      state.manualOverride = false;
    }
    resetExamination(resolvedChart);
  }

  async function startNewPracticeChart() {
    state.labError = "";
    const res = await apiJson("/api/artifacts/roll-random", {
      method: "POST",
      body: JSON.stringify({}),
    });
    state.salvageResult = null;
    selectArtifactForBench(res.item, res.condition, !isRefereeMode);
  }

  // Initialize starting artifact or server-locked pack relic
  async function initializeSelection() {
    const active = getActiveChar();
    const explicitItem = options.item || options.salvage?.matched_item || null;
    const explicitCond = options.condition || options.salvage?.condition || null;
    const explicitIdx =
      Number.isInteger(options.inventoryIndex) && options.inventoryIndex >= 0
        ? options.inventoryIndex
        : null;
    const explicitRelicName = options.expectedRelicName || options.relicName || null;

    // Prioritize owned pack relic via server-locked POST /api/artifacts/inspect-relic
    if (!isRefereeMode && active && active.id && Array.isArray(active.inventory)) {
      const packRelics = getUnidentifiedRelics(active);
      let chosenEntry = null;
      if (explicitIdx !== null) {
        chosenEntry = packRelics.find((r) => r.idx === explicitIdx) || null;
      }
      if (!chosenEntry && explicitRelicName) {
        const lowerTarget = String(explicitRelicName).trim().toLowerCase();
        chosenEntry =
          packRelics.find(
            (r) => String(r.entry.name || "").trim().toLowerCase() === lowerTarget
          ) || null;
      }
      if (!chosenEntry && !explicitItem && packRelics.length > 0) {
        chosenEntry = packRelics[0];
      }

      if (chosenEntry) {
        try {
          await loadOwnedRelicFromServer({
            charId: active.id,
            inventoryIndex: chosenEntry.idx,
            itemUid: chosenEntry.entry.item_uid || null,
            relicName: chosenEntry.entry.name,
            notes: chosenEntry.entry.notes || "",
            conditionObj: explicitCond,
          });
          return;
        } catch (err) {
          state.labError = err.message || "Could not inspect unidentified relic.";
          return;
        }
      }
    }

    if (explicitItem) {
      const match =
        findCatalogArtifact(catalog, explicitItem.id) ||
        findCatalogArtifact(catalog, explicitItem.name) ||
        explicitItem;
      selectArtifactForBench(match, explicitCond, state.cloakedMystery);
      return;
    }

    if (isRefereeMode || allowManualSelect) {
      selectArtifactForBench(
        catalog.items[0] || null,
        explicitCond,
        isRefereeMode ? false : state.cloakedMystery
      );
    }
  }

  await initializeSelection();
  if (destroyed || !container.isConnected) {
    return { destroy() {} };
  }

  function render() {
    if (destroyed || !container.isConnected) return;
    clearEl(container);

    const activeChar = getActiveChar();
    const packRelics = !isRefereeMode && activeChar ? getUnidentifiedRelics(activeChar) : [];
    const isOwnedRelicActive = isOwnedRelicSession(activeChar);
    const isOwnedRelic = isOwnedRelicActive || Boolean(!isRefereeMode && state.claimedThisSession);
    const isPractice = !isOwnedRelic;
    const chartDef = charts.charts[state.chartId] || charts.charts.A;
    const nodeDef = chartDef.nodes[state.currentNode] || chartDef.nodes[chartDef.start_node];
    const mods = computeExaminationModifiers(
      state.inScore,
      state.hasGenius,
      state.hasMolecular,
      state.chartId
    );
    const statsLockedToChar = Boolean(!isRefereeMode && activeChar && activeChar.attributes && !state.manualOverride);

    const stack = el("div", {
      className: `world-tab-stack${compact ? " is-compact" : ""}`,
      style: compact ? "gap: 12px;" : "",
    });

    // 1. Unidentified Relics Queue Strip (Player Mode)
    if (!isRefereeMode && activeChar && packRelics.length > 0) {
      const queueCards = packRelics.map(({ entry, idx }) => {
        const parsedChart =
          parseChartFromText(entry.name) || parseChartFromText(entry.notes) || "A";
        const parsedCond =
          parseConditionFromNotes(entry.notes) || parseConditionFromNotes(entry.name);
        const isLoaded =
          state.pendingInventoryIndex === idx &&
          (!state.examinerCharId || state.examinerCharId === activeChar.id);

        const loadBtn = el(
          "button",
          {
            type: "button",
            className: isLoaded ? "btn btn-secondary btn-sm" : "btn btn-primary btn-sm",
            onClick: async () => {
              loadBtn.disabled = true;
              ctx.audio?.playSfx("panel_shift");
              try {
                await loadOwnedRelicFromServer({
                  charId: activeChar.id,
                  inventoryIndex: idx,
                  itemUid: entry.item_uid || null,
                  relicName: entry.name,
                  notes: entry.notes || "",
                  conditionObj: parsedCond,
                  preferredChart: parsedChart,
                });
                render();
              } catch (err) {
                state.labError = err.message;
                render();
              }
            },
          },
          isLoaded ? "Active on Bench" : "Examine Relic"
        );

        return el(
          "li",
          {
            className: "char-inv-item",
            style: isLoaded ? "border-color: var(--gold); background: rgba(215, 180, 120, 0.08);" : "",
          },
          el(
            "div",
            { className: "item-with-icon", style: "flex: 1 1 220px;" },
            buildItemIcon(entry, "relic", "is-sm"),
            el(
              "div",
              {},
              el(
                "div",
                { className: "card-meta", style: "align-items: center; gap: 6px;" },
                el("strong", {}, entry.name),
                Number(entry.quantity ?? 1) > 1
                  ? el("span", { className: "badge" }, `×${entry.quantity}`)
                  : null,
                el("span", { className: chartBadgeClass(parsedChart) }, `Chart ${parsedChart}`),
                parsedCond
                  ? el(
                      "span",
                      { className: "badge badge-gold" },
                      `${parsedCond.condition} (${parsedCond.chance_of_functioning}%)`
                    )
                  : null,
                isLoaded ? el("span", { className: "badge badge-ok" }, "On Bench") : null
              ),
              entry.notes
                ? el("div", { className: "muted", style: "font-size: 0.78rem; margin-top: 2px;" }, entry.notes)
                : null
            )
          ),
          loadBtn
        );
      });

      stack.append(
        el(
          "section",
          { className: "panel lab-relic-strip" },
          el(
            "div",
            { className: "char-sheet-header", style: "margin-bottom: 10px;" },
            el(
              "div",
              {},
              el("p", { className: "eyebrow", style: "margin: 0 0 2px;" }, locationLabel),
              el(
                "h2",
                { style: "margin: 0; font-size: 1.05rem;" },
                `Unidentified Ancient Relics in ${activeChar.name}'s Pack`
              )
            ),
            el(
              "span",
              { className: "badge badge-gold" },
              `${packRelics.length} relic slot${packRelics.length === 1 ? "" : "s"}`
            )
          ),
          el("ul", { className: "char-inv-list", style: "margin: 0;" }, ...queueCards)
        )
      );
    }

    // Empty Bench Callout when explorer has 0 unidentified relics and no item/relic selected
    if (!isRefereeMode && !state.selectedItem && !state.ownedRelicMeta && packRelics.length === 0) {
      const emptyPanel = el(
        "section",
        { className: "panel" },
        el("p", { className: "eyebrow" }, locationLabel),
        el("h2", {}, "Artifact Bench Clear"),
        el(
          "p",
          { className: "muted" },
          activeChar
            ? `${activeChar.name} carries no unidentified Ancient relics right now. Salvage Pre-Collapse ruins on a Wasteland Expedition to haul mysterious tech back to Haven, or open the Practice Simulator below to rehearse the 1978 Examination Charts (no permanent loot or XP).`
            : "Select an Explorer to inspect unidentified relics from their pack, or open the Practice Simulator below."
        ),
        el(
          "div",
          { className: "char-form-actions" },
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              onClick: async () => {
                ctx.audio?.playSfx("dice_clack");
                try {
                  state.showPracticeControls = true;
                  await startNewPracticeChart();
                  render();
                } catch (err) {
                  state.labError = err.message;
                  render();
                }
              },
            },
            "Open Practice Chart Simulator (No Loot/XP)"
          ),
          allowSell
            ? el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary",
                  onClick: () => {
                    if (typeof options.onNavigateToMarket === "function") {
                      options.onNavigateToMarket();
                    } else {
                      ctx.navigate?.("#haven/gate");
                    }
                  },
                },
                "Head to Haven Gate"
              )
            : null,
          typeof options.onClose === "function"
            ? el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary",
                  onClick: () => options.onClose(),
                },
                "Close"
              )
            : null
        )
      );
      stack.append(emptyPanel);
      container.append(stack);
      return;
    }

    // 2. Examiner Modifiers & Setup Strip
    const modPills = el(
      "div",
      { className: "char-mod-grid" },
      el(
        "span",
        { className: "char-mod-pill" },
        el("span", { className: "char-mod-label" }, "Intelligence (IN)"),
        el("strong", { className: "char-mod-val" }, `${state.inScore} (${formatMod(mods.inMod)})`)
      ),
      state.hasGenius
        ? el(
            "span",
            { className: "char-mod-pill" },
            el("span", { className: "char-mod-label" }, "Scientific Genius"),
            el("strong", { className: "char-mod-val" }, "-1")
          )
        : null,
      state.hasMolecular
        ? el(
            "span",
            { className: "char-mod-pill", style: "border-color: rgba(120, 196, 148, 0.55);" },
            el("span", { className: "char-mod-label" }, "Molecular Understanding"),
            el(
              "strong",
              { className: "char-mod-val", style: "color: var(--ok);" },
              mods.autoIdentify ? "Chart A Auto-ID" : "-2 on B & C"
            )
          )
        : null,
      el(
        "span",
        { className: "char-mod-pill" },
        el("span", { className: "char-mod-label" }, "Diagram Roll Mod"),
        el(
          "strong",
          { className: "char-mod-val" },
          mods.autoIdentify ? "Auto-ID" : formatMod(mods.totalMod)
        )
      ),
      state.condition
        ? el(
            "span",
            { className: "char-mod-pill" },
            el("span", { className: "char-mod-label" }, "Condition (2d6)"),
            el(
              "strong",
              { className: "char-mod-val" },
              `${state.condition.condition} (${state.condition.chance_of_functioning}% works)`
            )
          )
        : null
    );

    if ((state.showPracticeControls && !isOwnedRelic) || isRefereeMode || !activeChar) {
      const isCloakedActive = state.cloakedMystery && state.lastOutcome !== "figured_out";
      const itemSelect = isCloakedActive
        ? el("input", {
            id: "lab-artifact-select",
            type: "text",
            readonly: true,
            value: `Unknown Ancient Relic (Chart ${state.chartId} · Cloaked)`,
          })
        : el(
            "select",
            {
              id: "lab-artifact-select",
              onChange: (event) => {
                const found = catalog.items.find((i) => i.id === event.target.value);
                if (found) {
                  selectArtifactForBench(found, null, state.cloakedMystery);
                  render();
                }
              },
            },
            ...catalog.items.map((item) =>
              el(
                "option",
                {
                  value: item.id,
                  selected: state.selectedItem && state.selectedItem.id === item.id,
                },
                `${item.name} (Chart ${item.chart})`
              )
            )
          );

      const chartSelect = el(
        "select",
        {
          id: "lab-chart-select",
          onChange: (event) => {
            resetExamination(event.target.value);
            render();
          },
        },
        ...["A", "B", "C"].map((cid) =>
          el(
            "option",
            { value: cid, selected: state.chartId === cid },
            charts.charts[cid].title
          )
        )
      );

      const inInput = el("input", {
        id: "lab-in-score",
        type: "number",
        min: "3",
        max: "25",
        value: String(state.inScore),
        disabled: statsLockedToChar,
        onChange: (event) => {
          const parsed = parseInt(event.target.value, 10);
          if (!Number.isNaN(parsed) && parsed >= 1 && parsed <= 30) {
            state.inScore = parsed;
            render();
          }
        },
      });

      const geniusCheckbox = el("input", {
        id: "lab-genius-toggle",
        type: "checkbox",
        checked: state.hasGenius,
        disabled: statsLockedToChar,
        onChange: (event) => {
          state.hasGenius = event.target.checked;
          render();
        },
      });

      const molecularCheckbox = el("input", {
        id: "lab-molecular-toggle",
        type: "checkbox",
        checked: state.hasMolecular,
        disabled: statsLockedToChar,
        onChange: (event) => {
          state.hasMolecular = event.target.checked;
          render();
        },
      });

      const mysteryCheckbox = el("input", {
        id: "lab-mystery-toggle",
        type: "checkbox",
        checked: state.cloakedMystery,
        onChange: (event) => {
          state.cloakedMystery = event.target.checked;
          render();
        },
      });

      const salvageRandomBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-primary btn-sm",
          onClick: async () => {
            state.labError = "";
            ctx.audio?.playSfx("dice_clack");
            try {
              const res = await apiJson("/api/artifacts/roll-random", {
                method: "POST",
                body: JSON.stringify({}),
              });
              selectArtifactForBench(res.item, res.condition, !isRefereeMode);
              state.salvageResult = null;
              render();
            } catch (err) {
              state.labError = err.message;
              render();
            }
          },
        },
        "Salvage Random Gadget"
      );

      const ruinsSalvageBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-secondary btn-sm",
          onClick: async () => {
            state.labError = "";
            ctx.audio?.playSfx("dice_clack");
            try {
              const res = await apiJson("/api/artifacts/roll-salvage", {
                method: "POST",
                body: JSON.stringify({}),
              });
              state.salvageResult = res;
              if (res.matched_item) {
                selectArtifactForBench(res.matched_item, res.condition, state.cloakedMystery);
              } else if (!state.selectedItem) {
                state.condition = res.condition;
              }
              render();
            } catch (err) {
              state.labError = err.message;
              render();
            }
          },
        },
        "Roll 1d100 Ruins Salvage"
      );

      stack.append(
        el(
          "section",
          { className: "panel" },
          el(
            "div",
            { className: "char-sheet-header", style: "margin-bottom: 10px;" },
            el(
              "h2",
              { style: "margin: 0;" },
              isRefereeMode ? "Referee Flowchart Setup" : "Practice Flowchart Simulator (No Loot / XP)"
            ),
            !isRefereeMode
              ? el("span", { className: "badge badge-warn" }, "Practice Mode")
              : null
          ),
          el(
            "div",
            { className: "char-form-grid" },
            el("div", { className: "char-field" }, el("label", { for: "lab-artifact-select" }, "Artifact"), itemSelect),
            el("div", { className: "char-field" }, el("label", { for: "lab-chart-select" }, "Examination Chart"), chartSelect),
            el("div", { className: "char-field" }, el("label", { for: "lab-in-score" }, "Intelligence (IN)"), inInput)
          ),
          el(
            "div",
            { className: "char-form-actions", style: "margin-bottom: 10px;" },
            el("label", { className: "char-checkbox-row", for: "lab-genius-toggle" }, geniusCheckbox, "Genius Capability (-1)"),
            el("label", { className: "char-checkbox-row", for: "lab-molecular-toggle" }, molecularCheckbox, "Molecular Understanding (Auto-ID A / -2 B&C)"),
            el("label", { className: "char-checkbox-row", for: "lab-mystery-toggle" }, mysteryCheckbox, "Cloaked Mystery Mode")
          ),
          modPills,
          el("div", { className: "char-form-actions", style: "margin-top: 10px;" }, salvageRandomBtn, ruinsSalvageBtn),
          state.salvageResult
            ? (() => {
                const sr = state.salvageResult;
                const cloakSalvage =
                  Boolean(state.cloakedMystery) &&
                  Boolean(sr.matched_item) &&
                  state.lastOutcome !== "figured_out";
                const condSummary = sr.condition
                  ? ` · Condition: ${sr.condition.condition} (${sr.condition.chance_of_functioning}% works)`
                  : "";
                return el(
                  "div",
                  { className: "char-banner", style: "margin-top: 12px;" },
                  el("strong", {}, `1d100 Salvage Roll #${sr.roll}: `),
                  cloakSalvage
                    ? `Unidentified Ancient Relic loaded (Cloaked Mode active)${condSummary}`
                    : `${sr.description}${condSummary}${sr.matched_item ? ` · Matched: ${sr.matched_item.name}` : ""}`
                );
              })()
            : null
        )
      );
    }

    // 3. Active Relic Stage Banner (Cloaked vs Celebratory Revealed)
    const isRevealed = isOwnedRelic
      ? Boolean(state.terminal && state.lastOutcome === "figured_out" && state.selectedItem)
      : Boolean(!state.cloakedMystery || state.lastOutcome === "figured_out");
    const hasStageTarget = Boolean(state.selectedItem || state.ownedRelicMeta);

    const mysteryBtn = el(
      "button",
      {
        type: "button",
        className: "btn btn-secondary btn-sm",
        disabled: !hasStageTarget,
        onClick: async () => {
          if (!hasStageTarget) return;
          if (isOwnedRelic && !isRevealed && state.ownedRelicMeta?.mystery_prompt) {
            state.mysteryPrompt = state.ownedRelicMeta.mystery_prompt;
            const copied = await copyTextToClipboard(state.mysteryPrompt).catch(() => false);
            state.promptFeedback = copied
              ? "2471 mystery description prompt copied to clipboard."
              : "2471 mystery description prompt ready below.";
            ctx.audio?.playSfx("artifact_ping");
            render();
            return;
          }
          if (!state.selectedItem) return;
          state.promptFeedback = "Scanning Pre-Collapse casing for tribal impressions…";
          render();
          try {
            const res = await apiJson("/api/artifacts/mystery-prompt", {
              method: "POST",
              body: JSON.stringify({
                item_name: state.selectedItem.name,
                condition: state.condition ? state.condition.condition : "Fair",
              }),
            });
            state.mysteryPrompt = res.prompt;
            const copied = await copyTextToClipboard(res.prompt).catch(() => false);
            state.promptFeedback = copied
              ? "2471 mystery description prompt copied to clipboard."
              : "2471 mystery description prompt ready below.";
            ctx.audio?.playSfx("artifact_ping");
          } catch (err) {
            state.promptFeedback = `Prompt error: ${err.message}`;
          }
          render();
        },
      },
      "2471 Inspection Clue"
    );

    if (hasStageTarget) {
      const revealIcon =
        isRevealed && state.selectedItem
          ? buildItemIcon(state.selectedItem, categoryFallbackKind(state.selectedItem.category), "is-lg")
          : buildItemIcon({ name: "Unidentified Ancient Relic", image_url: MYSTERY_ICON_URL }, "relic", "is-lg");

      const revealedStats = [];
      if (isRevealed && state.selectedItem) {
        if (state.selectedItem.weapon_class !== null && state.selectedItem.weapon_class !== undefined) {
          revealedStats.push(renderStatusPill(`WC ${state.selectedItem.weapon_class}`, "gold"));
        }
        if (state.selectedItem.armor_class !== null && state.selectedItem.armor_class !== undefined) {
          revealedStats.push(renderStatusPill(`AC ${state.selectedItem.armor_class}`, "ok"));
        }
        if (state.selectedItem.damage) {
          revealedStats.push(renderStatusPill(`Dmg: ${state.selectedItem.damage}`, "warn"));
        }
        if (state.selectedItem.range) {
          revealedStats.push(renderStatusPill(`Range: ${state.selectedItem.range}`, "default"));
        }
        if (state.selectedItem.power_source) {
          revealedStats.push(renderStatusPill(`Power: ${state.selectedItem.power_source}`, "barrier"));
        }
        if (state.selectedItem.shots_or_duration) {
          revealedStats.push(renderStatusPill(`Charges: ${state.selectedItem.shots_or_duration}`, "default"));
        }
      }

      const relicPanelClass =
        state.terminal && state.lastOutcome === "figured_out"
          ? "debrief-card"
          : "panel";

      const stageEyebrow = isRevealed
        ? isPractice && !isRefereeMode
          ? `Practice Simulation Revealed · ${locationLabel}`
          : `Identified Pre-Collapse Artifact · ${locationLabel}`
        : isOwnedRelic
          ? `Owned Pack Relic (Server-Locked) · ${locationLabel}`
          : `Practice Simulation Relic · ${locationLabel}`;

      stack.append(
        el(
          "section",
          { className: relicPanelClass },
          el(
            "div",
            { className: "char-sheet-header", style: "align-items: flex-start;" },
            el(
              "div",
              { className: "item-with-icon", style: "align-items: flex-start; gap: 14px;" },
              revealIcon,
              el(
                "div",
                {},
                el("p", { className: "eyebrow", style: "margin: 0 0 3px;" }, stageEyebrow),
                el(
                  "h2",
                  { style: "margin: 0 0 6px;" },
                  isRevealed && state.selectedItem
                    ? state.selectedItem.name
                    : state.pendingRelicName || "Unidentified Pre-Collapse Gadget"
                ),
                el(
                  "p",
                  { className: "muted", style: "margin: 0; line-height: 1.48;" },
                  isRevealed && state.selectedItem
                    ? state.selectedItem.description || "Ancient technology ready for field deployment."
                    : isOwnedRelic
                      ? "Identity sealed server-side until terminal node F. Step through the 1978 Examination Flowchart below to determine how this Pre-Collapse relic operates."
                      : "Modern identity concealed in Practice Simulation mode. Step through the 1978 Examination Flowchart below to rehearse identification."
                ),
                revealedStats.length > 0
                  ? el("div", { className: "card-meta", style: "margin-top: 8px;" }, ...revealedStats)
                  : null
              )
            ),
            el(
              "div",
              { className: "card-meta", style: "flex-direction: column; align-items: flex-end; gap: 6px;" },
              el(
                "div",
                { className: "card-meta" },
                !isRefereeMode && isPractice
                  ? el("span", { className: "badge badge-warn" }, "Practice Mode")
                  : null,
                isOwnedRelic && state.ownedRelicMeta?.locked
                  ? el("span", { className: "badge badge-ok" }, "Identity Locked")
                  : null,
                el("span", { className: chartBadgeClass(state.chartId) }, `Chart ${state.chartId}`),
                state.ownedRelicMeta?.complexity
                  ? el("span", { className: "badge" }, state.ownedRelicMeta.complexity)
                  : null,
                state.condition
                  ? el(
                      "span",
                      { className: "badge badge-gold" },
                      `${state.condition.condition} (${state.condition.chance_of_functioning}%)`
                    )
                  : null
              ),
              mysteryBtn
            )
          ),
          (!state.showPracticeControls || isOwnedRelic) && !isRefereeMode ? modPills : null,
          state.promptFeedback
            ? el("p", { className: "muted", style: "margin: 8px 0 0; font-size: 0.82rem;" }, state.promptFeedback)
            : null,
          state.mysteryPrompt
            ? el(
                "div",
                { className: "crt-terminal", style: "margin-top: 10px; padding: 12px 14px; border-radius: 8px;" },
                el(
                  "div",
                  { className: "char-sheet-header", style: "margin-bottom: 6px;" },
                  el("span", { className: "eyebrow", style: "margin: 0; color: var(--ok);" }, "2471 Tribal-Perspective Diagnostic Prompt"),
                  el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-secondary btn-sm",
                      onClick: (ev) => copyTextToClipboard(state.mysteryPrompt, ev.currentTarget),
                    },
                    "Copy Prompt"
                  )
                ),
                el(
                  "pre",
                  {
                    style:
                      "margin: 0; white-space: pre-wrap; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.78rem; color: #c7ecd4; line-height: 1.45;",
                  },
                  state.mysteryPrompt
                )
              )
            : null
        )
      );
    }

    // 4. Outcome Banner & Celebratory Claim Controls
    let outcomeBanner = null;
    let claimActionBox = null;

    if (state.terminal && state.lastOutcome === "figured_out") {
      const explorerPrefix = activeChar ? `${activeChar.name} has` : "You have";
      const catalogItem = state.selectedItem
        ? findCatalogArtifact(catalog, state.selectedItem.id || state.selectedItem.name) ||
          state.selectedItem
        : null;
      const condLabel = (state.condition && state.condition.condition) || "Fair";
      const condChance =
        state.condition && state.condition.chance_of_functioning !== undefined
          ? state.condition.chance_of_functioning
          : CONDITION_INFO[condLabel]?.chance ?? 40;
      const identificationXp = Number(
        state.selectedItem?.identification_xp ?? catalogItem?.identification_xp ?? 0
      );

      outcomeBanner = el(
        "div",
        { className: "char-banner char-banner-ok", role: "status", style: "margin-bottom: 12px;" },
        el("strong", {}, "Figured Out (F)! "),
        state.selectedItem
          ? isPractice && !isRefereeMode
            ? `Practice simulation solved: ${state.selectedItem.name} (${condChance}% condition check).`
            : `${explorerPrefix} mastered the ${state.selectedItem.name}. Roll ${condChance}% condition check when activating it. Official 1978 p.42 Identification XP is awarded even if inoperative.`
          : `${explorerPrefix} determined how to operate this artifact!`
      );

      if (!isRefereeMode && isPractice) {
        // PRACTICE / SIMULATOR MODE: Strictly NO claim buttons and NO calls to /api/artifacts/claim-identified!
        const practiceActions = [
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              onClick: async () => {
                ctx.audio?.playSfx("dice_clack");
                try {
                  await startNewPracticeChart();
                  render();
                } catch (err) {
                  state.labError = err.message;
                  render();
                }
              },
            },
            "Roll Another Practice Chart"
          ),
        ];

        if (activeChar && packRelics.length > 0) {
          const firstPackRelic = packRelics[0];
          practiceActions.push(
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary btn-sm",
                onClick: async () => {
                  ctx.audio?.playSfx("panel_shift");
                  try {
                    await loadOwnedRelicFromServer({
                      charId: activeChar.id,
                      inventoryIndex: firstPackRelic.idx,
                      itemUid: firstPackRelic.entry.item_uid || null,
                      relicName: firstPackRelic.entry.name,
                      notes: firstPackRelic.entry.notes || "",
                    });
                    render();
                  } catch (err) {
                    state.labError = err.message;
                    render();
                  }
                },
              },
              `Examine Owned Pack Relic (${packRelics.length})`
            )
          );
        }

        claimActionBox = el(
          "div",
          {
            className: "char-slot-card lab-practice-complete-box",
            style: "margin-bottom: 14px; border-color: rgba(230, 169, 92, 0.55);",
          },
          el(
            "div",
            { className: "char-sheet-header", style: "margin-bottom: 8px;" },
            el(
              "div",
              {},
              el(
                "strong",
                { style: "color: var(--gold);" },
                "Practice Simulation Complete — No Permanent Loot or XP Awarded"
              ),
              el(
                "p",
                { className: "muted", style: "margin: 4px 0 0; font-size: 0.84rem;" },
                "Bench practice runs let you rehearse the 1978 Examination Flowcharts risk-free without modifying your pack, Domars, or XP. Salvage Unidentified Ancient Relics during Wasteland Expeditions to claim permanent gear and XP."
              )
            ),
            el("span", { className: "badge badge-warn" }, "Simulation Only")
          ),
          el("div", { className: "char-form-actions" }, ...practiceActions)
        );
      } else if (!isRefereeMode && isOwnedRelic && activeChar && activeChar.id && catalogItem) {
        const estSell = estimateSellDomars(catalogItem, condLabel, market);
        const canEquip = isEquippableArtifact(catalogItem);

        async function handleClaim(action) {
          if (state.claimBusy || state.claimedThisSession) return;
          if (
            !Number.isInteger(state.pendingInventoryIndex) ||
            state.pendingInventoryIndex < 0 ||
            (state.examinerCharId && activeChar.id !== state.examinerCharId)
          ) {
            state.labError =
              "Active explorer or pack slot link changed — reload the owned relic before claiming.";
            render();
            return;
          }
          state.claimBusy = true;
          state.labError = "";
          render();
          try {
            const payload = {
              char_id: activeChar.id,
              item_id_or_name: catalogItem.id || catalogItem.name,
              condition: condLabel,
              action,
              inventory_index: state.pendingInventoryIndex,
              item_uid: state.pendingItemUid || null,
              expected_revision: activeChar.inventory_revision ?? null,
              expected_relic_name: state.pendingRelicName || null,
            };
            if (state.pendingRelicName) {
              payload.relic_name = state.pendingRelicName;
            }
            const res = await apiJson("/api/artifacts/claim-identified", {
              method: "POST",
              body: JSON.stringify(payload),
            });
            state.claimFeedback = res.message || `Claimed ${catalogItem.name}.`;
            state.claimXpAwarded = Number(res.xp_awarded || 0);
            state.claimNewXp =
              res.new_xp !== undefined && res.new_xp !== null
                ? Number(res.new_xp)
                : res.experience_status?.xp ?? null;
            state.claimExperienceStatus = res.experience_status || null;
            state.claimRolledBonuses = [];
            state.claimedThisSession = true;
            state.ownedRelicMeta = null;
            state.pendingInventoryIndex = null;
            state.pendingItemUid = null;
            state.pendingRelicName = null;
            state.explorerSwitchWarning = "";

            if (res.character) {
              currentChar = res.character;
            }

            const hasMilestone = Number(res.experience_status?.pending_count || 0) > 0;
            if (action === "sell") {
              ctx.audio?.playSfx("coin_clink");
            } else if (hasMilestone) {
              ctx.audio?.playSfx("fanfare_milestone");
            } else {
              ctx.audio?.playSfx("artifact_ping");
            }

            showToast(
              `${catalogItem.name} ${action === "sell" ? `sold (+${res.domars_earned || estSell} Domars)` : action === "equip" ? "equipped" : "stashed"}${state.claimXpAwarded > 0 ? ` · +${formatXpNum(state.claimXpAwarded)} XP` : ""}!`,
              hasMilestone ? "gold" : "ok"
            );

            await syncServerCharacter(ctx, res.character, activeChar.id);

            if (typeof options.onComplete === "function") {
              options.onComplete({
                action: res.resolved_action || action,
                character: res.character || getActiveChar(),
                experience_status: res.experience_status || null,
                artifact_name: res.item?.name || catalogItem.name,
                xp_awarded: state.claimXpAwarded,
                domars_earned: Number(res.domars_earned || 0),
                response: res,
              });
            }
          } catch (err) {
            if (err?.status === 409) {
              const msg = "Pack changed in another view — refreshed latest inventory.";
              try {
                const fresh = await apiJson(
                  `/api/characters/${encodeURIComponent(activeChar.id)}`
                );
                if (fresh && fresh.id) {
                  currentChar = fresh;
                  await syncServerCharacter(ctx, fresh, activeChar.id);
                }
              } catch {
                // Keep best-effort state if refresh fails
              }
              state.ownedRelicMeta = null;
              state.pendingInventoryIndex = null;
              state.pendingItemUid = null;
              state.pendingRelicName = null;
              state.labError = msg;
              showToast(msg, "warn");
            } else {
              state.labError = err.message;
              showToast(err.message, "danger");
            }
          } finally {
            state.claimBusy = false;
            render();
          }
        }

        async function handleClaimRollBonus() {
          if (state.claimBonusBusy || !activeChar?.id) return;
          state.claimBonusBusy = true;
          state.labError = "";
          render();
          try {
            ctx.audio?.playSfx("dice_clack");
            const res = await apiJson(
              `/api/characters/${encodeURIComponent(activeChar.id)}/experience/roll-bonus`,
              {
                method: "POST",
                body: JSON.stringify({}),
              }
            );
            if (res.experience_status) {
              state.claimExperienceStatus = res.experience_status;
            }
            if (res.bonus) {
              state.claimRolledBonuses.push(res.bonus);
            }
            if (res.character) {
              currentChar = res.character;
            }
            ctx.audio?.playSfx("fanfare_milestone");
            showToast(res.bonus?.summary || "1978 Experience Milestone bonus applied!", "gold");
            await syncServerCharacter(ctx, res.character, activeChar.id);
          } catch (err) {
            state.labError = err.message;
          } finally {
            state.claimBonusBusy = false;
            render();
          }
        }

        const claimButtons = [];
        if (canEquip) {
          claimButtons.push(
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary",
                disabled: state.claimBusy || state.claimedThisSession,
                onClick: () => handleClaim("equip"),
              },
              "Equip Now"
            )
          );
        }
        claimButtons.push(
          el(
            "button",
            {
              type: "button",
              className: canEquip ? "btn btn-secondary" : "btn btn-primary",
              disabled: state.claimBusy || state.claimedThisSession,
              onClick: () => handleClaim("stash"),
            },
            "Stash in Pack"
          )
        );
        if (allowSell) {
          claimButtons.push(
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary",
                disabled: state.claimBusy || state.claimedThisSession,
                onClick: () => handleClaim("sell"),
              },
              `Sell at Haven (~${estSell} Domars)`
            )
          );
        }

        let claimConfirmBanner = null;
        if (state.claimFeedback) {
          const xpBadgeText =
            state.claimXpAwarded > 0
              ? state.claimNewXp !== null
                ? `+${formatXpNum(state.claimXpAwarded)} XP · Total: ${formatXpNum(state.claimNewXp)} XP`
                : `+${formatXpNum(state.claimXpAwarded)} XP`
              : "";
          claimConfirmBanner = el(
            "div",
            { className: "char-banner char-banner-ok", style: "margin-bottom: 10px;" },
            el("span", {}, state.claimFeedback),
            xpBadgeText
              ? el("span", { className: "badge badge-gold", style: "margin-left: 8px;" }, xpBadgeText)
              : null
          );
        }

        const pendingBonusCount = Number(state.claimExperienceStatus?.pending_count || 0);
        const claimMilestoneBanner =
          state.claimedThisSession && pendingBonusCount > 0
            ? el(
                "div",
                { className: "xp-milestone-alert", role: "status", style: "margin-bottom: 10px;" },
                el(
                  "div",
                  { className: "xp-milestone-copy" },
                  el("strong", {}, "Experience Milestone Reached!"),
                  el(
                    "span",
                    { className: "muted" },
                    `${activeChar.name} earned a 1978 Experience Bonus Matrix roll.`
                  )
                ),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary btn-sm",
                    disabled: state.claimBonusBusy,
                    onClick: handleClaimRollBonus,
                  },
                  `Roll 1d10 Milestone Bonus (${pendingBonusCount} Pending)`
                )
              )
            : null;

        const claimRolledBonusNodes = state.claimRolledBonuses.map((b) =>
          el(
            "div",
            { className: "xp-bonus-result", role: "status", style: "margin-bottom: 8px;" },
            el("span", { className: "badge badge-gold" }, `1d10 = ${b.roll}`),
            el("span", { className: "badge" }, `${formatXpNum(b.milestone)} XP Milestone`),
            el("strong", {}, b.summary || b.effect || "Experience bonus applied.")
          )
        );

        const remainingRelics = getUnidentifiedRelics(getActiveChar());
        const postClaimActions = [];
        if (state.claimedThisSession && remainingRelics.length > 0) {
          postClaimActions.push(
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary btn-sm",
                onClick: async () => {
                  const nextR = remainingRelics[0];
                  const nextChart =
                    parseChartFromText(nextR.entry.name) ||
                    parseChartFromText(nextR.entry.notes) ||
                    "A";
                  const nextCond =
                    parseConditionFromNotes(nextR.entry.notes) ||
                    parseConditionFromNotes(nextR.entry.name);
                  ctx.audio?.playSfx("panel_shift");
                  try {
                    await loadOwnedRelicFromServer({
                      charId: activeChar.id,
                      inventoryIndex: nextR.idx,
                      itemUid: nextR.entry.item_uid || null,
                      relicName: nextR.entry.name,
                      notes: nextR.entry.notes || "",
                      conditionObj: nextCond,
                      preferredChart: nextChart,
                    });
                  } catch (err) {
                    state.labError = err.message;
                  }
                  render();
                },
              },
              `Examine Next Relic (${remainingRelics.length} left)`
            )
          );
        }
        if (state.claimedThisSession && typeof options.onClose === "function") {
          postClaimActions.push(
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary btn-sm",
                onClick: () => options.onClose(),
              },
              "Done · Return to Field"
            )
          );
        }

        claimActionBox = el(
          "div",
          {
            className: "char-slot-card lab-claim-box",
            style: "margin-bottom: 14px; border-color: var(--gold);",
          },
          el(
            "div",
            { className: "char-sheet-header", style: "margin-bottom: 8px;" },
            el(
              "div",
              {},
              el("strong", { style: "color: var(--gold);" }, `Claim Identified Artifact · ${catalogItem.name}`),
              el(
                "p",
                { className: "muted", style: "margin: 2px 0 0; font-size: 0.84rem;" },
                `Explorer: ${activeChar.name} · Purse: ${activeChar.domars ?? 0} Domars${!allowSell ? " · Field Mode (return to Haven to sell)" : ""}`
              )
            ),
            el(
              "div",
              { className: "card-meta" },
              identificationXp > 0
                ? el("span", { className: "badge badge-gold" }, `+${formatXpNum(identificationXp)} XP Reward`)
                : null,
              el("span", { className: "badge badge-gold" }, `${condLabel} (${condChance}%)`),
              state.pendingRelicName
                ? el("span", { className: "badge" }, `Replaces: ${state.pendingRelicName}`)
                : null
            )
          ),
          claimConfirmBanner,
          claimMilestoneBanner,
          ...claimRolledBonusNodes,
          !state.claimedThisSession
            ? el("div", { className: "char-form-actions" }, ...claimButtons)
            : postClaimActions.length > 0
              ? el("div", { className: "char-form-actions" }, ...postClaimActions)
              : null
        );
      }
    } else if (state.terminal && state.lastOutcome === "mishap") {
      const victimNote = activeChar
        ? ` (${activeChar.name} currently has ${activeChar.current_hp}/${activeChar.max_hp} HP.)`
        : "";
      outcomeBanner = el(
        "div",
        { className: "char-banner char-banner-error", role: "status", style: "margin-bottom: 14px;" },
        el("strong", {}, "Mishap (Skull & Crossbones)! "),
        `Roll condition % to see if the artifact activates and harms you or companions. If inoperative, there is a 10% chance it shorts out or explodes. Restart examination at Start (S) to try again.${victimNote}`
      );
    }

    // 5. Interactive Flowchart Stepper Panel
    async function executeOneStep() {
      const active = getActiveChar();
      const ownedSessionNow = isOwnedRelicSession(active);
      const bodyPayload = {
        chart_id: state.chartId,
        current_node: state.currentNode,
        in_score: state.inScore,
        has_genius_capability: state.hasGenius,
        has_molecular_understanding: state.hasMolecular,
      };
      if (ownedSessionNow && active?.id) {
        bodyPayload.char_id = active.id;
        bodyPayload.inventory_index = state.pendingInventoryIndex;
        bodyPayload.item_uid = state.pendingItemUid || null;
        bodyPayload.expected_revision = active.inventory_revision ?? null;
      } else if (!state.manualOverride && active?.id) {
        bodyPayload.char_id = active.id;
      }
      if (state.pendingProbeToken && state.pendingProbeNode === state.currentNode) {
        bodyPayload.probe_token = state.pendingProbeToken;
      }

      const res = await apiJson("/api/artifacts/examine/step", {
        method: "POST",
        body: JSON.stringify(bodyPayload),
      });
      state.activeProbeChallenge = null;
      state.pendingProbeToken = null;
      state.pendingProbeMod = null;
      state.pendingProbeNode = null;
      state.pendingProbeSummary = "";
      state.probeBusy = false;
      if (
        res?.inventory_revision !== undefined &&
        res?.inventory_revision !== null &&
        currentChar
      ) {
        currentChar.inventory_revision = res.inventory_revision;
      }
      if (res?.item_uid) {
        state.pendingItemUid = res.item_uid;
      }
      if (res.chart_id) {
        state.chartId = String(res.chart_id).toUpperCase();
      }
      state.lastStep = res;
      state.currentNode = res.next_node;
      state.terminal = res.terminal;
      state.lastOutcome = res.outcome;
      if (res.terminal && res.outcome === "figured_out" && res.revealed_artifact) {
        const revealed = extractRevealedArtifact(res.revealed_artifact, catalog);
        if (revealed) {
          state.selectedItem = revealed;
        }
        if (res.revealed_artifact.condition) {
          state.condition = normalizeConditionObject(
            res.revealed_artifact.condition,
            state.condition?.condition || ""
          );
        }
      }
      state.trail.push({
        id: res.next_node,
        label: res.next_label,
        shape: res.next_shape,
      });
      const turnNumber = state.logs.length + 1;
      state.logs.push(`Turn ${turnNumber}: ${res.log_entry}`);
      return res;
    }

    const probeLockedHere = Boolean(
      state.pendingProbeToken && state.pendingProbeNode === state.currentNode
    );
    const activeProbeMod = probeLockedHere ? Number(state.pendingProbeMod || 0) : 0;

    const crtProbeBtn = el(
      "button",
      {
        type: "button",
        className: "btn btn-secondary crt-probe-launch-btn",
        dataset: { openCrtProbe: "true" },
        disabled: Boolean(state.terminal || state.probeBusy || probeLockedHere),
        onClick: async () => {
          if (state.terminal || state.probeBusy || probeLockedHere) return;
          const active = getActiveChar();
          state.labError = "";
          state.probeBusy = true;
          render();
          try {
            const probePayload = {
              chart_id: state.chartId,
              current_node: state.currentNode,
              in_score: state.inScore,
              has_genius_capability: state.hasGenius,
              has_molecular_understanding: state.hasMolecular,
            };
            if (!state.manualOverride && active?.id) {
              probePayload.char_id = active.id;
            }
            const challenge = await apiJson("/api/artifacts/probe/start", {
              method: "POST",
              body: JSON.stringify(probePayload),
            });
            state.activeProbeChallenge = challenge;
            state.probeBusy = false;
            ctx.audio?.playSfx("panel_shift");
            render();
          } catch (err) {
            state.labError = err.message || "Could not start CRT oscilloscope probe.";
            state.probeBusy = false;
            render();
          }
        },
      },
      state.probeBusy
        ? "Calibrating CRT…"
        : probeLockedHere
          ? `⚡ CRT Probe Locked (${formatMod(activeProbeMod)})`
          : "⚡ CRT Probe (-1)"
    );

    const crtProbeStatusPill = probeLockedHere
      ? el(
          "div",
          {
            className: `crt-probe-status-pill ${
              activeProbeMod < 0 ? "is-lock" : "is-static"
            }`,
            role: "status",
          },
          el(
            "strong",
            {},
            activeProbeMod < 0
              ? `CRT Probe Locked (${formatMod(activeProbeMod)})`
              : `CRT Static (${formatMod(activeProbeMod)})`
          ),
          state.pendingProbeSummary
            ? el("span", { className: "crt-probe-status-note" }, state.pendingProbeSummary)
            : null
        )
      : null;

    const crtProbeWidget =
      !state.terminal &&
      state.activeProbeChallenge &&
      state.activeProbeChallenge.current_node === state.currentNode
        ? renderOscilloscopeProbeWidget({
            challenge: state.activeProbeChallenge,
            ctx,
            onVerified: (verifyRes) => {
              state.activeProbeChallenge = null;
              state.pendingProbeToken = verifyRes.probe_token || null;
              state.pendingProbeMod = Number(verifyRes.probe_modifier || 0);
              state.pendingProbeNode = state.currentNode;
              state.pendingProbeSummary = verifyRes.summary || "";
              render();
            },
            onSkip: () => {
              state.activeProbeChallenge = null;
              render();
            },
          })
        : null;

    const crtFlowchartEl = renderArtifactFlowchartSvg(
      chartDef,
      state.currentNode,
      state.trail.map((step) => step.id)
    );

    const rollStepBtn = el(
      "button",
      {
        type: "button",
        className: "btn btn-primary",
        disabled: state.terminal,
        onClick: async () => {
          state.labError = "";
          rollStepBtn.disabled = true;
          rollUntilBtn.disabled = true;
          crtProbeBtn.disabled = true;
          ctx.audio?.playSfx("dice_clack");
          try {
            const res = await executeOneStep();
            if (res.outcome === "figured_out") {
              ctx.audio?.playSfx("fanfare_milestone");
            } else if (res.outcome === "mishap") {
              ctx.audio?.playSfx("hazard_alarm");
            } else {
              ctx.audio?.playSfx("artifact_ping");
            }
            render();
          } catch (err) {
            state.labError = err.message;
            render();
          }
        },
      },
      state.terminal
        ? "Examination Complete"
        : mods.autoIdentify
          ? "Auto-Identify (Molecular Understanding)"
          : `Roll 1d10 Step (${formatMod(mods.totalMod + activeProbeMod)})`
    );

    const rollUntilBtn = el(
      "button",
      {
        type: "button",
        className: "btn btn-secondary",
        disabled: state.terminal,
        onClick: async () => {
          state.labError = "";
          rollStepBtn.disabled = true;
          rollUntilBtn.disabled = true;
          rollUntilBtn.textContent = "Rolling until result…";
          ctx.audio?.playSfx("dice_clack");
          try {
            const maxTurns = 50;
            let steps = 0;
            let lastRes = null;
            while (!state.terminal && steps < maxTurns) {
              lastRes = await executeOneStep();
              steps += 1;
            }
            if (!state.terminal && steps >= maxTurns) {
              state.labError = `Stopped after ${maxTurns} turns without reaching a terminal result.`;
            } else if (lastRes?.outcome === "figured_out") {
              ctx.audio?.playSfx("fanfare_milestone");
            } else if (lastRes?.outcome === "mishap") {
              ctx.audio?.playSfx("hazard_alarm");
            }
            render();
          } catch (err) {
            state.labError = err.message;
            render();
          }
        },
      },
      "Roll Until Result"
    );

    const restartBtn = el(
      "button",
      {
        type: "button",
        className: "btn btn-secondary",
        disabled: Boolean(
          state.claimedThisSession ||
            (isOwnedRelicActive && state.terminal && state.lastOutcome === "figured_out")
        ),
        onClick: () => {
          ctx.audio?.playSfx("panel_shift");
          resetExamination(state.chartId);
          render();
        },
      },
      "Restart at Start (S)"
    );

    const trailList = el(
      "ul",
      { className: "encounter-list", style: "margin-bottom: 14px;" },
      ...state.trail.map((step, idx) => {
        const isCurrent = idx === state.trail.length - 1;
        return el(
          "li",
          {
            className: "encounter-pill",
            style: isCurrent ? "border-color: var(--gold);" : "",
          },
          el("span", { className: "muted" }, `${idx + 1}. `),
          el("strong", {}, step.label)
        );
      })
    );

    let outcomesTable = null;
    if (nodeDef && Array.isArray(nodeDef.outcomes) && nodeDef.outcomes.length > 0) {
      outcomesTable = el(
        "table",
        { className: "data-table", style: "margin-top: 12px;" },
        el(
          "thead",
          {},
          el("tr", {}, el("th", {}, "Adj. 1d10"), el("th", {}, "Outcome"), el("th", {}, "Next Node"))
        ),
        el(
          "tbody",
          {},
          ...nodeDef.outcomes.map((o) =>
            el(
              "tr",
              {},
              el("td", {}, o.min === o.max ? String(o.min) : `${o.min}–${o.max}`),
              el("td", {}, o.effect),
              el(
                "td",
                {},
                chartDef.nodes[o.next_node] ? chartDef.nodes[o.next_node].label : o.next_node
              )
            )
          )
        )
      );
    }

    const logDrawer = el(
      "details",
      { className: "char-log-drawer", open: state.logs.length > 0 && !compact },
      el("summary", {}, `Examination Roll Log (${state.logs.length} rolls · 5 rolls/hour)`),
      state.logs.length > 0
        ? el("ol", { className: "char-log-list" }, ...state.logs.map((entry) => el("li", {}, entry)))
        : el("p", { className: "muted", style: "margin: 8px 0 0;" }, "No rolls taken yet. Click Roll 1d10 Step to begin.")
    );

    const stepperActions = [rollStepBtn, crtProbeBtn, rollUntilBtn, restartBtn];
    if (!isRefereeMode && !allowManualSelect && !isOwnedRelic) {
      stepperActions.push(
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary btn-sm",
            onClick: () => {
              state.showPracticeControls = !state.showPracticeControls;
              render();
            },
          },
          state.showPracticeControls ? "Hide Practice Controls" : "Practice Chart Options"
        )
      );
    }
    if (typeof options.onClose === "function") {
      stepperActions.push(
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary btn-sm",
            onClick: () => options.onClose(),
          },
          "Close Bench"
        )
      );
    }

    const stepperPanel = el(
      "section",
      { className: "panel" },
      el(
        "div",
        { className: "char-sheet-header", style: "margin-bottom: 10px;" },
        el(
          "div",
          {},
          el("h2", { style: "margin: 0 0 4px; font-size: 1.15rem;" }, chartDef.title),
          el("p", { className: "muted", style: "margin: 0; font-size: 0.85rem;" }, chartDef.description)
        ),
        el(
          "span",
          { className: shapeBadgeClass(nodeDef.shape, state.lastOutcome) },
          `${nodeDef.label} · ${shapeLabel(nodeDef.shape)}`
        )
      ),
      state.explorerSwitchWarning
        ? el("div", { className: "char-banner", role: "status", style: "margin-bottom: 10px;" }, state.explorerSwitchWarning)
        : null,
      state.labError
        ? el("div", { className: "char-banner char-banner-error", style: "margin-bottom: 10px;" }, state.labError)
        : null,
      outcomeBanner,
      claimActionBox,
      crtFlowchartEl,
      el("p", { style: "margin: 0 0 10px;" }, el("strong", {}, "Current Step: "), nodeDef.prompt),
      state.lastStep
        ? el(
            "div",
            { className: "char-mod-grid", style: "margin-bottom: 12px;" },
            el("span", { className: "char-mod-pill" }, el("span", { className: "char-mod-label" }, "Last 1d10"), el("strong", { className: "char-mod-val" }, String(state.lastStep.raw_roll))),
            el("span", { className: "char-mod-pill" }, el("span", { className: "char-mod-label" }, "Modifier"), el("strong", { className: "char-mod-val" }, formatMod(state.lastStep.modifier))),
            Number(state.lastStep.crt_probe_modifier || 0) !== 0
              ? el(
                  "span",
                  {
                    className: `char-mod-pill ${
                      Number(state.lastStep.crt_probe_modifier) < 0
                        ? "is-crt-lock"
                        : "is-crt-static"
                    }`,
                  },
                  el("span", { className: "char-mod-label" }, "CRT Probe"),
                  el(
                    "strong",
                    { className: "char-mod-val" },
                    formatMod(Number(state.lastStep.crt_probe_modifier))
                  )
                )
              : null,
            el("span", { className: "char-mod-pill" }, el("span", { className: "char-mod-label" }, "Adjusted"), el("strong", { className: "char-mod-val" }, String(state.lastStep.adjusted_roll))),
            el("span", { className: "char-mod-pill" }, el("span", { className: "char-mod-label" }, "Result"), el("strong", { className: "char-mod-val" }, state.lastStep.effect))
          )
        : null,
      crtProbeStatusPill,
      el("div", { className: "char-form-actions", style: "margin-bottom: 14px;" }, ...stepperActions),
      crtProbeWidget,
      el("h3", { style: "margin: 0 0 8px; font-size: 0.96rem; color: var(--gold);" }, "Visited Flowchart Trail"),
      trailList,
      outcomesTable,
      logDrawer
    );

    stack.append(stepperPanel);
    container.append(stack);
  }

  let unsubChar = null;
  if (typeof ctx.onActiveCharacterChange === "function" && !options.character) {
    unsubChar = ctx.onActiveCharacterChange((sheet) => {
      if (destroyed || !container.isConnected) {
        if (typeof unsubChar === "function") unsubChar();
        return;
      }
      const nextId = sheet?.id ? String(sheet.id) : null;
      if (
        state.examinerCharId &&
        nextId !== state.examinerCharId &&
        (state.pendingInventoryIndex !== null || state.pendingRelicName || state.ownedRelicMeta)
      ) {
        state.ownedRelicMeta = null;
        state.pendingInventoryIndex = null;
        state.pendingRelicName = null;
        state.selectedItem = null;
        state.explorerSwitchWarning =
          "Active Explorer changed — cleared the previous explorer's pack slot link so claims stay safe.";
      }
      currentChar = sheet || null;
      state.examinerCharId = nextId;
      if (sheet) {
        syncTraitsFromChar(sheet);
      }
      render();
    });
  }

  render();

  return {
    destroy() {
      destroyed = true;
      if (typeof unsubChar === "function") {
        unsubChar();
        unsubChar = null;
      }
    },
    selectItem(item, conditionObj = null, cloaked = false) {
      selectArtifactForBench(item, conditionObj, cloaked);
      render();
    },
    async loadRelic(opts) {
      const active = getActiveChar();
      await loadOwnedRelicFromServer({
        charId: opts?.examinerCharId || active?.id || null,
        inventoryIndex: opts?.inventoryIndex ?? null,
        itemUid: opts?.itemUid || null,
        relicName: opts?.relicName || null,
        notes: opts?.notes || "",
        conditionObj: opts?.conditionObj || null,
        preferredChart: opts?.preferredChart || null,
      });
      render();
    },
    refreshCharacter(sheet) {
      currentChar = sheet || null;
      if (sheet) syncTraitsFromChar(sheet);
      render();
    },
  };
}

/**
 * Opens an in-place Relic Examination modal during Wasteland Expedition, Combat loot flow,
 * or Explorer Sheet inspection. Defaults to field mode (allowSell: false) unless options.allowSell is true.
 */
export function openFieldArtifactExaminerModal(ctx, options = {}) {
  const host = el("div", { className: "field-examiner-modal-host" });
  const allowSell = Boolean(options.allowSell);
  const locationLabel =
    options.locationLabel || (allowSell ? "Haven Artifact Bench" : "Field Relic Inspection");
  const activeChar = options.character || (ctx.getActiveCharacter ? ctx.getActiveCharacter() : null);

  let controller = null;
  const closeFn = () => {
    if (controller && typeof controller.destroy === "function") {
      controller.destroy();
    }
    if (typeof ctx.closeDialog === "function") {
      ctx.closeDialog();
    }
    if (typeof options.onClose === "function") {
      options.onClose();
    }
  };

  if (typeof ctx.openDialog === "function") {
    ctx.openDialog({
      title: locationLabel,
      subtitle: activeChar
        ? allowSell
          ? `${activeChar.name} · 1978 Charts A/B/C Bench (Equip, Stash, or Sell at Haven)`
          : `${activeChar.name} · 1978 Charts A/B/C Field Inspection (return to Haven to sell)`
        : "1978 Artifact Examination Flowchart",
      content: host,
      trigger: options.trigger || null,
    });
  }

  renderInlineArtifactExaminer(host, ctx, {
    ...options,
    allowSell,
    allowManualSelect: false,
    compact: true,
    locationLabel,
    onClose: closeFn,
    onComplete: (payload) => {
      if (typeof options.onComplete === "function") {
        options.onComplete(payload);
      }
      if (options.closeOnComplete) {
        closeFn();
      }
    },
  }).then((ctrl) => {
    controller = ctrl;
  });

  return {
    close: closeFn,
  };
}

/**
 * Renders the Wasteland Trading Post (Explorer Purse, Pack Sell & Repair,
 * Common Items Market, and Ancient Artifacts Exchange) inside Haven Outpost
 * or standalone views.
 */
export async function renderHavenTradingPostPanel(container, ctx, options = {}) {
  const { apiJson } = ctx;
  const isRefereeMode = Boolean(options.refereeMode ?? ctx.refereeMode);

  clearEl(container);
  container.append(el("p", { className: "muted" }, "Opening Haven Trading Post ledgers…"));

  let assets;
  try {
    assets = await ensureArtifactAssets(apiJson);
  } catch (err) {
    clearEl(container);
    container.append(
      el(
        "div",
        { className: "char-banner char-banner-error", role: "alert" },
        `Failed to load Haven market data: ${err.message}`
      )
    );
    return { destroy() {} };
  }

  const catalog = assets.catalog;
  const marketData = assets.market || {
    common_items: catalog.common_items || [],
    artifacts: (catalog.items || []).map((item) => {
      const base = computeBaseDomars(item, null);
      return {
        ...item,
        condition: "Good",
        condition_chance: 60,
        base_domars: base,
        sell_domars: Math.max(5, Math.round(base * 0.65)),
        buy_domars: Math.max(10, Math.round(base * 1.15)),
        repair_domars: Math.max(10, Math.round(base * 0.25)),
      };
    }),
    currency_exchange: catalog.currency_exchange || {
      domars_per_gold: 5,
      note: "One 1-ounce gold piece equals 5 domars in trade value.",
    },
  };

  let destroyed = false;
  let currentChar = options.character || (ctx.getActiveCharacter ? ctx.getActiveCharacter() : null);

  const state = {
    tradeFeedback: "",
    tradeError: "",
    tradeBusy: false,
    marketSearch: "",
    marketCategory: "",
  };

  function getActiveChar() {
    if (ctx.getActiveCharacter) {
      const live = ctx.getActiveCharacter();
      if (live && (!options.character || live.id === options.character.id || live.id === currentChar?.id)) {
        currentChar = live;
      } else if (live && !options.character) {
        currentChar = live;
      }
    }
    return currentChar;
  }

  function render() {
    if (destroyed || !container.isConnected) return;
    clearEl(container);

    const activeChar = isRefereeMode ? null : getActiveChar();
    const awayFromHaven =
      !isRefereeMode &&
      Boolean(activeChar) &&
      (Boolean(options.locked) || !isExplorerAtHaven(activeChar));
    const lockReason =
      options.lockMessage ||
      "Explorer is deployed away from Haven Outpost. Return to Haven (0, 0) to trade, repair, or exchange gold.";
    const rate = (marketData.currency_exchange && marketData.currency_exchange.domars_per_gold) || 5;
    const note =
      (marketData.currency_exchange && marketData.currency_exchange.note) ||
      "One 1-ounce gold piece equals 5 domars in trade value.";

    async function runTrade(payload) {
      if (!activeChar || !activeChar.id || state.tradeBusy) return;
      if (awayFromHaven) {
        state.tradeError = lockReason;
        showToast(lockReason, "warn");
        render();
        return;
      }
      state.tradeBusy = true;
      state.tradeError = "";
      state.tradeFeedback = "";
      render();
      try {
        const res = await apiJson("/api/artifacts/trade", {
          method: "POST",
          body: JSON.stringify({
            char_id: activeChar.id,
            expected_revision: activeChar.inventory_revision ?? null,
            ...payload,
          }),
        });
        state.tradeFeedback = res.message || "Transaction complete.";
        if (res.character) {
          currentChar = res.character;
        }
        ctx.audio?.playSfx("coin_clink");
        showToast(state.tradeFeedback, "gold");
        await syncServerCharacter(ctx, res.character, activeChar.id);
        if (typeof options.onTradeComplete === "function") {
          options.onTradeComplete(res);
        }
      } catch (err) {
        if (err?.status === 409) {
          const msg = "Pack changed in another view — refreshed latest inventory.";
          try {
            const fresh = await apiJson(
              `/api/characters/${encodeURIComponent(activeChar.id)}`
            );
            if (fresh && fresh.id) {
              currentChar = fresh;
              await syncServerCharacter(ctx, fresh, activeChar.id);
            }
          } catch {
            // Keep best-effort state if refresh fails
          }
          state.tradeError = msg;
          showToast(msg, "warn");
        } else {
          state.tradeError = err.message;
          showToast(err.message, "danger");
        }
      } finally {
        state.tradeBusy = false;
        render();
      }
    }

    const tradeNodes = [];

    if (awayFromHaven) {
      tradeNodes.push(
        el("div", { className: "char-banner char-banner-warn", role: "alert" }, lockReason)
      );
    }

    if (state.tradeError) {
      tradeNodes.push(
        el("div", { className: "char-banner char-banner-error", role: "alert" }, state.tradeError)
      );
    }
    if (state.tradeFeedback) {
      tradeNodes.push(
        el("div", { className: "char-banner char-banner-ok", role: "status" }, state.tradeFeedback)
      );
    }

    // 1. Purse & Currency Exchange
    const domarsInput = el("input", {
      id: "exchange-domars",
      type: "number",
      min: "0",
      step: String(rate),
      value: "50",
    });

    const goldInput = el("input", {
      id: "exchange-gold",
      type: "number",
      min: "0",
      step: "1",
      value: String(50 / rate),
    });

    domarsInput.addEventListener("input", () => {
      const val = parseFloat(domarsInput.value);
      if (!Number.isNaN(val)) {
        goldInput.value = (val / rate).toFixed(2).replace(/\.00$/, "");
      }
    });

    goldInput.addEventListener("input", () => {
      const val = parseFloat(goldInput.value);
      if (!Number.isNaN(val)) {
        domarsInput.value = (val * rate).toFixed(2).replace(/\.00$/, "");
      }
    });

    const explorerBalanceBar = isRefereeMode
      ? null
      : activeChar
        ? el(
            "div",
            { className: "active-char-bar trading-post-header" },
            el(
              "div",
              { className: "active-char-bar-stats" },
              el("strong", {}, activeChar.name),
              el("span", { className: "badge badge-gold" }, `${activeChar.domars ?? 0} Domars`),
              el("span", { className: "badge" }, `${activeChar.gold ?? 0} Gold`)
            ),
            Number(activeChar.gold) > 0
              ? el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary btn-chip",
                    disabled: state.tradeBusy || awayFromHaven,
                    title: awayFromHaven ? lockReason : `Convert 1 gold piece to ${rate} domars`,
                    onClick: () => runTrade({ action: "convert_gold", quantity: 1 }),
                  },
                  `Convert 1 Gold → ${rate} Domars`
                )
              : el("span", { className: "muted", style: "font-size: 0.85rem;" }, "No gold pieces to convert.")
          )
        : el(
            "div",
            { className: "char-banner", style: "margin-bottom: 14px;" },
            "Select an Active Explorer to buy gear, sell salvaged loot, repair damaged artifacts, or convert gold."
          );

    tradeNodes.push(
      el(
        "section",
        { className: "panel" },
        el("h2", {}, isRefereeMode ? "1978 Domars & Gold Exchange Reference" : "Haven Trading Post · Purse & Exchange"),
        explorerBalanceBar,
        el("p", { className: "muted" }, note),
        el(
          "div",
          { className: "char-form-grid" },
          el("div", { className: "char-field" }, el("label", { for: "exchange-domars" }, "Domars"), domarsInput),
          el("div", { className: "char-field" }, el("label", { for: "exchange-gold" }, "Gold Pieces (1 oz)"), goldInput)
        )
      )
    );

    // 2. Explorer's Pack (Sell, Repair & Quick Examine)
    if (activeChar) {
      const invEntries = Array.isArray(activeChar.inventory) ? activeChar.inventory : [];
      const packList = el("ul", { className: "char-inv-list", style: "margin: 0;" });
      if (invEntries.length === 0) {
        packList.append(el("li", { className: "muted" }, "Explorer's pack is currently empty."));
      } else {
        invEntries.forEach((entry, idx) => {
          const parsedCond = parseConditionFromNotes(entry.notes);
          const shotsLabel = formatItemShotsLabel(entry);
          const catalogArt = findCatalogArtifact(catalog, entry.name);
          const isUnid = isUnidentifiedRelicName(entry.name);
          const canRepair =
            Boolean(catalogArt) &&
            !isUnid &&
            parsedCond !== null &&
            REPAIRABLE_CONDITIONS.has(parsedCond.condition);
          const repairCost = canRepair ? estimateRepairDomars(catalogArt, marketData) : 0;

          let estSellText = "";
          if (catalogArt) {
            const cLabel = parsedCond ? parsedCond.condition : "Fair";
            estSellText = `~${estimateSellDomars(catalogArt, cLabel, marketData)} Domars`;
          } else {
            const commonMatch = (marketData.common_items || []).find(
              (c) => String(c.item || "").toLowerCase() === String(entry.name || "").trim().toLowerCase()
            );
            if (commonMatch) {
              estSellText = `~${Math.max(1, Math.round(Number(commonMatch.domars) * 0.5))} Domars`;
            } else {
              estSellText = "~5 Domars";
            }
          }

          const actionButtons = [];
          if (isUnid) {
            actionButtons.push(
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-primary btn-chip",
                  disabled: state.tradeBusy,
                  onClick: () => {
                    ctx.audio?.playSfx("panel_shift");
                    if (typeof options.onExamineRelic === "function") {
                      options.onExamineRelic({
                        inventoryIndex: idx,
                        itemUid: entry.item_uid || null,
                        relicName: entry.name,
                        notes: entry.notes || "",
                        conditionObj: parsedCond,
                      });
                    } else if (typeof ctx.navigate === "function") {
                      ctx.navigate("#haven/bench");
                    }
                  },
                },
                "Examine at Bench"
              )
            );
          }

          if (canRepair) {
            const canAffordRepair = Number(activeChar.domars || 0) >= repairCost;
            actionButtons.push(
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-primary btn-chip",
                  disabled: state.tradeBusy || awayFromHaven || !canAffordRepair,
                  title: awayFromHaven
                    ? lockReason
                    : canAffordRepair
                      ? `Upgrade condition for ${repairCost} Domars`
                      : `Needs ${repairCost} Domars`,
                  onClick: () =>
                    runTrade({
                      action: "repair_inventory",
                      inventory_index: idx,
                      item_uid: entry.item_uid || null,
                    }),
                },
                `Repair (${repairCost} Domars)`
              )
            );
          }

          actionButtons.push(
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary btn-chip",
                disabled: state.tradeBusy || awayFromHaven,
                title: awayFromHaven ? lockReason : `Sell ${entry.name} for ${estSellText}`,
                onClick: () =>
                  runTrade({
                    action: "sell_inventory",
                    inventory_index: idx,
                    item_uid: entry.item_uid || null,
                    quantity: 1,
                  }),
              },
              `Sell (${estSellText})`
            )
          );

          const iconTarget = catalogArt || entry;
          const iconKind = isUnid
            ? "relic"
            : catalogArt
              ? categoryFallbackKind(catalogArt.category)
              : "gear";

          packList.append(
            el(
              "li",
              { className: "char-inv-item", style: "flex-wrap: wrap;" },
              el(
                "div",
                { className: "item-with-icon", style: "flex: 1 1 260px;" },
                buildItemIcon(iconTarget, iconKind, "is-sm"),
                el(
                  "div",
                  {},
                  el(
                    "div",
                    { className: "card-meta", style: "align-items: center;" },
                    el("strong", {}, entry.name),
                    el("span", { className: "badge" }, `×${entry.quantity ?? 1}`),
                    shotsLabel ? el("span", { className: "badge" }, shotsLabel) : null,
                    parsedCond
                      ? el(
                          "span",
                          {
                            className: REPAIRABLE_CONDITIONS.has(parsedCond.condition)
                              ? "badge badge-gold"
                              : "badge badge-ok",
                          },
                          `${parsedCond.condition} (${parsedCond.chance_of_functioning}%)`
                        )
                      : null
                  ),
                  entry.notes
                    ? el("div", { className: "muted", style: "font-size: 0.8rem; margin-top: 2px;" }, entry.notes)
                    : null
                )
              ),
              el("div", { className: "card-meta" }, ...actionButtons)
            )
          );
        });
      }

      tradeNodes.push(
        el(
          "section",
          { className: "panel" },
          el(
            "div",
            { className: "char-sheet-header", style: "margin-bottom: 10px;" },
            el("h2", { style: "margin: 0;" }, "Explorer's Pack (Sell & Repair)"),
            el("span", { className: "badge" }, `${invEntries.length} slot${invEntries.length === 1 ? "" : "s"}`)
          ),
          packList
        )
      );
    }

    // 3. Common Items Market
    const explorerDomars = activeChar ? Number(activeChar.domars || 0) : 0;
    const commonRows = (marketData.common_items || []).map((entry) => {
      const canAfford = Boolean(activeChar) && explorerDomars >= Number(entry.domars || 0);
      return el(
        "tr",
        {},
        el(
          "td",
          {},
          el(
            "div",
            { className: "item-with-icon" },
            buildItemIcon(entry.item, "supply", "is-sm"),
            el("span", {}, entry.item)
          )
        ),
        el("td", {}, el("strong", {}, `${entry.domars} domars`)),
        el("td", {}, `${entry.gold} gold`),
        !isRefereeMode
          ? el(
              "td",
              {},
              activeChar
                ? el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-primary btn-chip",
                      disabled: state.tradeBusy || awayFromHaven || !canAfford,
                      title: awayFromHaven
                        ? lockReason
                        : canAfford
                          ? `Buy ${entry.item}`
                          : `Needs ${entry.domars} domars`,
                      onClick: () => runTrade({ action: "buy_common", item_name: entry.item, quantity: 1 }),
                    },
                    "Buy"
                  )
                : el("span", { className: "muted", style: "font-size: 0.82rem;" }, "Select Explorer")
            )
          : null
      );
    });

    tradeNodes.push(
      el(
        "section",
        { className: "panel", style: "overflow-x: auto;" },
        el("h2", {}, "Common Items Market"),
        el(
          "table",
          { className: "data-table" },
          el(
            "thead",
            {},
            el(
              "tr",
              {},
              el("th", {}, "Item"),
              el("th", {}, "Domars"),
              el("th", {}, "Gold Pieces"),
              !isRefereeMode ? el("th", {}, "Action") : null
            )
          ),
          el("tbody", {}, ...commonRows)
        )
      )
    );

    // 4. Ancient Artifacts Exchange
    const marketSearchInput = el("input", {
      id: "market-artifact-search",
      type: "search",
      placeholder: "Search artifacts to buy or appraise…",
      value: state.marketSearch,
      autocomplete: "off",
    });

    const marketCatSelect = el(
      "select",
      { id: "market-artifact-category" },
      el("option", { value: "", selected: state.marketCategory === "" }, `All categories (${marketData.artifacts.length})`),
      ...(catalog.categories || []).map((cat) =>
        el(
          "option",
          { value: cat.id, selected: state.marketCategory === cat.id },
          `${cat.label} (${cat.count})`
        )
      )
    );

    const marketCountEl = el("p", { className: "count", role: "status", "aria-live": "polite" });
    const marketTbody = el("tbody", {});
    const marketEmptyEl = el(
      "p",
      { className: "empty", hidden: true },
      "No artifacts match your search or category filter."
    );

    function renderMarketRows() {
      const q = state.marketSearch.trim();
      const cat = state.marketCategory;
      const filtered = (marketData.artifacts || []).filter((item) =>
        artifactMatches(item, q, cat)
      );
      clearEl(marketTbody);

      for (const art of filtered) {
        const buyCost = Number(art.buy_domars || 0);
        const canAfford = Boolean(activeChar) && explorerDomars >= buyCost;
        marketTbody.append(
          el(
            "tr",
            {},
            el(
              "td",
              {},
              el(
                "div",
                { className: "item-with-icon" },
                buildItemIcon(art, categoryFallbackKind(art.category), "is-sm"),
                el(
                  "div",
                  {},
                  el("strong", {}, art.name),
                  el(
                    "div",
                    { className: "muted", style: "font-size: 0.78rem;" },
                    String(art.category || "").replace(/_/g, " ")
                  )
                )
              )
            ),
            el(
              "td",
              { style: "white-space: nowrap;" },
              el("span", { className: chartBadgeClass(art.chart) }, `Chart ${art.chart}`)
            ),
            el(
              "td",
              { style: "white-space: nowrap;" },
              el("span", { className: "badge badge-gold" }, `${art.condition || "Good"} (${art.condition_chance ?? 60}%)`)
            ),
            el("td", { style: "white-space: nowrap;" }, el("strong", {}, `${art.buy_domars} domars`)),
            el("td", { style: "white-space: nowrap;" }, `${art.sell_domars} domars`),
            !isRefereeMode
              ? el(
                  "td",
                  {},
                  activeChar
                    ? el(
                        "button",
                        {
                          type: "button",
                          className: "btn btn-primary btn-chip",
                          disabled: state.tradeBusy || awayFromHaven || !canAfford,
                          title: awayFromHaven
                            ? lockReason
                            : canAfford
                              ? `Buy ${art.name} for ${buyCost} domars`
                              : `Needs ${buyCost} domars`,
                          onClick: () => runTrade({ action: "buy_artifact", item_name: art.name, quantity: 1 }),
                        },
                        "Buy"
                      )
                    : el("span", { className: "muted", style: "font-size: 0.82rem;" }, "Select Explorer")
                )
              : null
          )
        );
      }

      const total = (marketData.artifacts || []).length;
      marketCountEl.textContent =
        filtered.length === total ? `${total} artifacts` : `${filtered.length} of ${total} artifacts`;
      marketEmptyEl.hidden = filtered.length > 0;
    }

    marketSearchInput.addEventListener("input", () => {
      state.marketSearch = marketSearchInput.value;
      renderMarketRows();
    });
    marketCatSelect.addEventListener("change", () => {
      state.marketCategory = marketCatSelect.value;
      renderMarketRows();
    });
    renderMarketRows();

    tradeNodes.push(
      el(
        "section",
        { className: "panel", style: "overflow-x: auto;" },
        el("h2", {}, "Ancient Artifacts Exchange"),
        el(
          "p",
          { className: "muted", style: "margin-top: 0;" },
          "Identified relics traded in Good (60% works) condition. Prices scale by Artifact Class and Examination Chart."
        ),
        el(
          "div",
          { className: "toolbar", style: "margin-bottom: 12px;" },
          el(
            "div",
            { className: "toolbar-inner" },
            el(
              "div",
              { className: "toolbar-controls" },
              el("div", { className: "field-inline field-search" }, el("label", { for: "market-artifact-search" }, "Find"), marketSearchInput),
              el("div", { className: "field-inline field-species" }, el("label", { for: "market-artifact-category" }, "Category"), marketCatSelect)
            ),
            marketCountEl
          )
        ),
        el(
          "table",
          { className: "data-table catalog-table" },
          el(
            "thead",
            {},
            el(
              "tr",
              {},
              el("th", {}, "Artifact"),
              el("th", {}, "Chart"),
              el("th", {}, "Stock Condition"),
              el("th", {}, "Buy Domars"),
              el("th", {}, "Sell Domars"),
              !isRefereeMode ? el("th", {}, "Action") : null
            )
          ),
          marketTbody
        ),
        marketEmptyEl
      )
    );

    container.append(el("div", { className: "world-tab-stack" }, ...tradeNodes));
  }

  let unsubChar = null;
  if (typeof ctx.onActiveCharacterChange === "function" && !options.character && !isRefereeMode) {
    unsubChar = ctx.onActiveCharacterChange((sheet) => {
      if (destroyed || !container.isConnected) {
        if (typeof unsubChar === "function") unsubChar();
        return;
      }
      currentChar = sheet || null;
      render();
    });
  }

  render();

  return {
    destroy() {
      destroyed = true;
      if (typeof unsubChar === "function") {
        unsubChar();
        unsubChar = null;
      }
    },
    refreshCharacter(sheet) {
      currentChar = sheet || null;
      render();
    },
  };
}

function renderArtifactCatalogPanel(host, catalog, ctx, onExamineItem) {
  clearEl(host);

  const searchInput = el("input", {
    id: "artifact-catalog-search",
    type: "search",
    placeholder: "Search name, power source, damage, or notes…",
    autocomplete: "off",
  });

  const catSelect = el(
    "select",
    { id: "artifact-catalog-category" },
    el("option", { value: "" }, `All categories (${catalog.items.length})`),
    ...catalog.categories.map((cat) =>
      el("option", { value: cat.id }, `${cat.label} (${cat.count})`)
    )
  );

  const countEl = el("p", {
    className: "count",
    role: "status",
    "aria-live": "polite",
  });

  const toolbar = el(
    "div",
    { className: "toolbar", style: "margin-bottom: 16px;" },
    el(
      "div",
      { className: "toolbar-inner" },
      el(
        "div",
        { className: "toolbar-controls" },
        el("div", { className: "field-inline field-search" }, el("label", { for: "artifact-catalog-search" }, "Find"), searchInput),
        el("div", { className: "field-inline field-species" }, el("label", { for: "artifact-catalog-category" }, "Category"), catSelect)
      ),
      countEl
    )
  );

  const tableBody = el("tbody", {});
  const table = el(
    "table",
    { className: "data-table catalog-table" },
    el(
      "thead",
      {},
      el(
        "tr",
        {},
        el("th", {}, "Artifact"),
        el("th", {}, "Chart"),
        el("th", {}, "WC / AC"),
        el("th", {}, "Power"),
        el("th", {}, "Range"),
        el("th", {}, "Damage / Effect"),
        el("th", {}, "Actions")
      )
    ),
    tableBody
  );

  const emptyEl = el(
    "p",
    { className: "empty", hidden: true },
    "No artifacts match your search or category filter."
  );

  const tablePanel = el("section", { className: "panel", style: "overflow-x: auto;" }, table, emptyEl);

  function renderRows() {
    const q = searchInput.value.trim();
    const cat = catSelect.value;
    const filtered = catalog.items.filter((item) => artifactMatches(item, q, cat));
    clearEl(tableBody);

    for (const item of filtered) {
      const wcAc = [];
      if (item.weapon_class !== null && item.weapon_class !== undefined) {
        wcAc.push(`WC ${item.weapon_class}`);
      }
      if (item.armor_class !== null && item.armor_class !== undefined) {
        wcAc.push(`AC ${item.armor_class}`);
      }

      const inspectBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-chip",
          onClick: (event) => openArtifactModal(item, event.currentTarget, ctx, onExamineItem),
        },
        "Inspect"
      );

      const examBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-chip",
          onClick: () => onExamineItem(item),
        },
        "Examine"
      );

      tableBody.append(
        el(
          "tr",
          {},
          el(
            "td",
            {},
            el(
              "div",
              { className: "item-with-icon" },
              buildItemIcon(item, categoryFallbackKind(item.category), "is-sm"),
              el(
                "div",
                {},
                el("strong", {}, item.name),
                el("div", { className: "muted", style: "font-size: 0.78rem;" }, item.category.replace(/_/g, " "))
              )
            )
          ),
          el("td", { style: "white-space: nowrap;" }, el("span", { className: chartBadgeClass(item.chart) }, `Chart ${item.chart}`)),
          el("td", {}, wcAc.length > 0 ? wcAc.join(" · ") : "—"),
          el("td", {}, item.power_source || "—"),
          el("td", {}, item.range || "—"),
          el("td", {}, item.damage || item.weight_or_notes || "—"),
          el("td", {}, el("div", { style: "display: flex; gap: 6px; flex-wrap: wrap;" }, inspectBtn, examBtn))
        )
      );
    }

    const total = catalog.items.length;
    countEl.textContent =
      filtered.length === total ? `${total} artifacts` : `${filtered.length} of ${total} artifacts`;
    emptyEl.hidden = filtered.length > 0;
  }

  searchInput.addEventListener("input", renderRows);
  catSelect.addEventListener("change", renderRows);
  renderRows();

  host.append(toolbar, tablePanel);
}

export async function mountArtifactLab(container, ctx) {
  const { apiJson } = ctx;
  const isRefereeMode = Boolean(ctx.refereeMode || ctx.mode === "referee");
  const isEmbedded = Boolean(ctx.embedded);

  let activeChildController = null;
  function cleanupChild() {
    if (activeChildController && typeof activeChildController.destroy === "function") {
      activeChildController.destroy();
      activeChildController = null;
    }
  }

  artifactLabModule._cleanup = cleanupChild;

  const returnCtx = !isEmbedded && typeof ctx.getReturnContext === "function" ? ctx.getReturnContext() : null;
  const breadcrumb =
    returnCtx && returnCtx.route
      ? renderReturnBreadcrumb(returnCtx.label || "Back", returnCtx.route, () => {
          if (typeof ctx.returnFromSubflow === "function") {
            ctx.returnFromSubflow("#haven");
          } else {
            ctx.navigate?.(returnCtx.route);
          }
        })
      : null;

  const headerNode = isEmbedded
    ? null
    : renderSceneBanner({
        imageUrl: "/assets/images/ui/web/artifacts-hero.webp",
        eyebrow: isRefereeMode
          ? "Referee Reference · 1978 Artifacts"
          : "Gamma World · First Edition Artifacts",
        title: isRefereeMode ? "1978 Artifact Catalog & Examination Charts" : "Artifact Examination Bench",
        subtitle: isRefereeMode
          ? "Browse all 80 First Edition artifacts, test Charts A/B/C, generate 2471 mystery prompts, and consult Domars pricing."
          : "Walk the 1978 Examination Charts (A, B, and C), uncover Pre-Collapse relics in cloaked mystery mode, and trade at Haven.",
        compact: true,
        tone: isRefereeMode ? "referee" : "haven",
        actions: isRefereeMode
          ? []
          : [
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary btn-sm",
                  onClick: () => ctx.navigate?.("#haven/bench"),
                },
                "Open Haven Outpost"
              ),
            ],
      });

  const subtabBar = el("div", { className: "subtab-bar", role: "tablist" });
  const bodyHost = el("div", { className: "characters-body" });

  const topNodes = [breadcrumb, headerNode, subtabBar, bodyHost].filter(Boolean);
  container.append(...topNodes);

  let assets;
  try {
    bodyHost.append(el("p", { className: "muted" }, "Loading artifact archives…"));
    assets = await ensureArtifactAssets(apiJson);
  } catch (err) {
    clearEl(bodyHost);
    bodyHost.append(
      el("div", { className: "char-banner char-banner-error" }, `Failed to load artifacts: ${err.message}`)
    );
    return;
  }

  const pendingLab = !isRefereeMode && ctx.consumePendingArtifactLab ? ctx.consumePendingArtifactLab() : null;
  if (pendingLab && pendingLab.examinerCharId && ctx.setActiveCharacter) {
    const currentActive = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
    if (!currentActive || currentActive.id !== pendingLab.examinerCharId) {
      await ctx.setActiveCharacter(pendingLab.examinerCharId);
    }
  }

  let activeTab = pendingLab ? "lab" : isRefereeMode ? "catalog" : "lab";
  let examinerOptions = pendingLab
    ? {
        item: pendingLab.item || pendingLab.salvage?.matched_item || null,
        salvage: pendingLab.salvage || null,
        condition: pendingLab.condition || pendingLab.salvage?.condition || null,
        cloaked: pendingLab.cloaked !== false,
        inventoryIndex: pendingLab.inventoryIndex ?? null,
        expectedRelicName: pendingLab.relicName || null,
        allowManualSelect: true,
      }
    : {
        allowManualSelect: true,
      };

  const tabs = isRefereeMode
    ? [
        { id: "catalog", label: `Artifact Catalog (${assets.catalog.items.length})` },
        { id: "lab", label: "Charts A/B/C & Mystery Prompts" },
        { id: "exchange", label: "Domars Price Guide" },
      ]
    : [
        { id: "lab", label: "Interactive Examination Bench" },
        { id: "catalog", label: `Artifact Catalog (${assets.catalog.items.length})` },
        { id: "exchange", label: "Wasteland Trading Post" },
      ];

  function renderTabs() {
    clearEl(subtabBar);
    for (const tab of tabs) {
      const isActive = activeTab === tab.id;
      subtabBar.append(
        el(
          "button",
          {
            type: "button",
            role: "tab",
            "aria-selected": String(isActive),
            className: isActive ? "btn btn-primary" : "btn btn-secondary",
            onClick: () => {
              activeTab = tab.id;
              ctx.audio?.playSfx("panel_shift");
              renderView();
            },
          },
          tab.label
        )
      );
    }
  }

  async function renderView() {
    cleanupChild();
    renderTabs();
    clearEl(bodyHost);

    if (activeTab === "lab") {
      activeChildController = await renderInlineArtifactExaminer(bodyHost, ctx, {
        ...examinerOptions,
        refereeMode: isRefereeMode,
        allowSell: !isRefereeMode,
        allowManualSelect: true,
        locationLabel: isRefereeMode ? "Referee Flowchart Simulator" : "Artifact Examination Bench",
        onNavigateToMarket: () => {
          activeTab = "exchange";
          renderView();
        },
      });
    } else if (activeTab === "catalog") {
      renderArtifactCatalogPanel(bodyHost, assets.catalog, ctx, (chosenItem) => {
        examinerOptions = {
          item: chosenItem,
          cloaked: false,
          allowManualSelect: true,
        };
        activeTab = "lab";
        renderView();
      });
    } else {
      activeChildController = await renderHavenTradingPostPanel(bodyHost, ctx, {
        refereeMode: isRefereeMode,
        onExamineRelic: ({ inventoryIndex, relicName, conditionObj }) => {
          examinerOptions = {
            inventoryIndex,
            expectedRelicName: relicName,
            condition: conditionObj,
            cloaked: true,
            allowManualSelect: true,
          };
          activeTab = "lab";
          renderView();
        },
      });
    }
  }

  await renderView();
}

export const artifactLabModule = {
  title: "Artifact Lab",
  mount: mountArtifactLab,
  unmount() {
    if (typeof this._cleanup === "function") {
      this._cleanup();
      this._cleanup = null;
    }
  },
};
