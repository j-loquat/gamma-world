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

const CONDITION_LOWER_MAP = {
  "obviously broken": "Obviously Broken",
  poor: "Poor",
  fair: "Fair",
  good: "Good",
  excellent: "Excellent",
  perfect: "Perfect",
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

function conditionFromPercent(pct) {
  if (pct <= 0) return "Obviously Broken";
  if (pct <= 20) return "Poor";
  if (pct <= 40) return "Fair";
  if (pct <= 60) return "Good";
  if (pct <= 80) return "Excellent";
  return "Perfect";
}

function parseConditionFromNotes(notes) {
  if (!notes || typeof notes !== "string") return null;
  const labelMatch = notes.match(/\b(obviously\s+broken|poor|fair|good|excellent|perfect)\b/i);
  const pctMatch = notes.match(/(?:\(\s*(\d{1,3})\s*%\s*(?:works)?\s*\)|\b(\d{1,3})\s*%\s*works\b)/i);
  let label = null;
  if (labelMatch) {
    const key = labelMatch[1].toLowerCase().replace(/\s+/g, " ");
    label = CONDITION_LOWER_MAP[key] || null;
  }
  let pct = null;
  if (pctMatch) {
    const raw = pctMatch[1] ?? pctMatch[2];
    const parsed = parseInt(raw, 10);
    if (!Number.isNaN(parsed) && parsed >= 0 && parsed <= 100) {
      pct = parsed;
    }
  }
  if (label && pct !== null) {
    return { condition: label, chance_of_functioning: pct };
  }
  if (label) {
    return { condition: label, chance_of_functioning: CONDITION_INFO[label].chance };
  }
  if (pct !== null) {
    return { condition: conditionFromPercent(pct), chance_of_functioning: pct };
  }
  return null;
}

function parseChartFromText(text) {
  if (!text || typeof text !== "string") return null;
  const m = text.match(/\bChart\s+([ABC])\b/i);
  return m ? m[1].toUpperCase() : null;
}

function isUnidentifiedRelicName(name) {
  return String(name || "").trim().toLowerCase().startsWith("unidentified ancient relic");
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

function resolveArtifactIconUrl(item) {
  if (!item) return MYSTERY_ICON_URL;
  return item.image_url || `/assets/images/items/${item.id}.webp`;
}

function buildItemIcon(el, src, alt, className = "item-icon") {
  return el("img", {
    className,
    src,
    alt: alt || "",
    loading: "lazy",
    onError: (event) => {
      event.currentTarget.hidden = true;
    },
  });
}

function computeInModifier(inScore, hasGenius) {
  const score = Number.isFinite(inScore) ? inScore : 10;
  let inMod = 0;
  if (score > 15) {
    inMod = -(score - 15);
  } else if (score < 7) {
    inMod = 7 - score;
  }
  const geniusMod = hasGenius ? -1 : 0;
  return {
    inMod,
    geniusMod,
    totalMod: inMod + geniusMod,
  };
}

function formatMod(value) {
  return value >= 0 ? `+${value}` : `${value}`;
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

async function copyTextToClipboard(text) {
  if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    await navigator.clipboard.writeText(text);
    return true;
  }
  return false;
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

function formatXpNum(value) {
  return Math.max(0, Math.floor(Number(value || 0))).toLocaleString("en-US");
}

function openArtifactModal(item, trigger, ctx, onExamine) {
  const { el, openDialog, closeDialog } = ctx;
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

  const actions = el(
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
      "Examine in Lab"
    )
  );

  const body = el(
    "div",
    { className: "details" },
    el(
      "div",
      { className: "item-modal-hero" },
      buildItemIcon(el, resolveArtifactIconUrl(item), item.name, "item-icon-lg"),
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

export async function mountArtifactLab(container, ctx) {
  const { el, clearEl, apiJson } = ctx;

  const hero = el(
    "section",
    { className: "module-hero" },
    el("p", { className: "eyebrow" }, "Gamma World · First Edition Artifacts"),
    el("h1", {}, "Artifact Examination Lab"),
    el(
      "p",
      { className: "module-intro" },
      "Walk the Examination Charts (A, B, and C), salvage Ancient relics in cloaked mystery mode, browse all 80 artifacts, and consult the Domars trade exchange."
    )
  );

  const subtabBar = el("div", { className: "subtab-bar", role: "tablist" });
  const bodyHost = el("div", { className: "characters-body" });
  container.append(hero, subtabBar, bodyHost);

  if (!cachedCatalog || !cachedCharts || !cachedMarket) {
    bodyHost.append(el("p", { className: "muted" }, "Loading artifact archives…"));
    try {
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
    } catch (err) {
      clearEl(bodyHost);
      bodyHost.append(
        el("div", { className: "char-banner char-banner-error" }, `Failed to load artifacts: ${err.message}`)
      );
      return;
    }
  }

  // Sync with global Active Explorer roster
  function applyActiveCharacterToLab(sheet) {
    if (!sheet || !sheet.attributes) return;
    const attrIn = sheet.attributes.intelligence ?? sheet.attributes.in ?? sheet.attributes.IN;
    if (typeof attrIn === "number") {
      state.inScore = attrIn;
    }
    const mental = Array.isArray(sheet.mental_mutations) ? sheet.mental_mutations : [];
    state.hasGenius = mental.some((m) =>
      String(m.name || "").toLowerCase().includes("genius")
    );
  }

  let savedCharacters = ctx.getRoster ? ctx.getRoster() : [];
  if (savedCharacters.length === 0) {
    try {
      const charsRes = await apiJson("/api/characters");
      if (Array.isArray(charsRes)) {
        savedCharacters = charsRes;
      }
    } catch {
      savedCharacters = [];
    }
  }

  // Shared Lab State
  const state = {
    activeTab: "lab",
    selectedItem: cachedCatalog.items[0] || null,
    condition: { roll: 8, dice: [4, 4], condition: "Fair", chance_of_functioning: 40 },
    cloakedMystery: false,
    chartId: (cachedCatalog.items[0] && cachedCatalog.items[0].chart) || "A",
    inScore: 12,
    hasGenius: false,
    currentNode: "S",
    trail: [{ id: "S", label: "Start (S)", shape: "square" }],
    logs: [],
    terminal: false,
    lastOutcome: null,
    lastStep: null,
    salvageResult: null,
    mysteryPrompt: "",
    promptFeedback: "",
    labError: "",
    explorerSwitchWarning: "",
    equippedOnCharId: null,
    examinerCharId: null,
    pendingInventoryIndex: null,
    pendingRelicName: null,
    sourceInventoryIndex: null,
    sourceRelicName: null,
    claimFeedback: "",
    claimXpAwarded: 0,
    claimNewXp: null,
    claimExperienceStatus: null,
    claimRolledBonuses: [],
    claimBonusBusy: false,
    claimedThisSession: false,
    claimBusy: false,
    tradeFeedback: "",
    tradeError: "",
    tradeBusy: false,
    marketSearch: "",
    marketCategory: "",
  };

  const initialActive = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
  if (initialActive) {
    state.examinerCharId = initialActive.id || null;
    applyActiveCharacterToLab(initialActive);
  }

  function handleActiveExplorerSwitch(sheet) {
    const nextId = sheet && sheet.id ? String(sheet.id) : null;
    if (
      state.examinerCharId &&
      nextId !== state.examinerCharId &&
      (state.pendingInventoryIndex !== null || state.pendingRelicName)
    ) {
      state.pendingInventoryIndex = null;
      state.pendingRelicName = null;
      state.sourceInventoryIndex = null;
      state.sourceRelicName = null;
      state.explorerSwitchWarning =
        "Active Explorer changed — cleared the previous explorer's pack slot link so claims cannot target another explorer's inventory.";
    }
    state.examinerCharId = nextId;
    if (sheet) {
      applyActiveCharacterToLab(sheet);
    }
  }

  function resetExamination(chartId) {
    const targetChart = (chartId || state.chartId || "A").toUpperCase();
    const chartDef = cachedCharts.charts[targetChart] || cachedCharts.charts.A;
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
    state.equippedOnCharId = null;
    state.claimFeedback = "";
    state.claimXpAwarded = 0;
    state.claimNewXp = null;
    state.claimExperienceStatus = null;
    state.claimRolledBonuses = [];
    state.claimBonusBusy = false;
    state.claimedThisSession = false;
  }

  function selectArtifactForLab(
    item,
    conditionObj = null,
    enableMystery = false,
    { sourceInventoryIndex = null, sourceRelicName = null, examinerCharId = undefined } = {}
  ) {
    state.selectedItem = item;
    if (conditionObj) {
      state.condition = conditionObj;
    }
    state.cloakedMystery = enableMystery;
    state.mysteryPrompt = "";
    state.promptFeedback = "";
    state.explorerSwitchWarning = "";
    const resolvedIdx =
      Number.isInteger(sourceInventoryIndex) && sourceInventoryIndex >= 0
        ? sourceInventoryIndex
        : null;
    const resolvedRelicName = sourceRelicName ? String(sourceRelicName) : null;
    state.pendingInventoryIndex = resolvedIdx;
    state.pendingRelicName = resolvedRelicName;
    state.sourceInventoryIndex = resolvedIdx;
    state.sourceRelicName = resolvedRelicName;
    if (examinerCharId !== undefined) {
      state.examinerCharId = examinerCharId ? String(examinerCharId) : null;
    } else if (resolvedIdx !== null || resolvedRelicName) {
      const current = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
      state.examinerCharId = current && current.id ? String(current.id) : null;
    }
    resetExamination(item.chart || "A");
  }

  async function loadMysteryRelicFromPack({
    inventoryIndex = null,
    relicName = null,
    notes = "",
    conditionObj = null,
    preferredChart = null,
    examinerCharId = undefined,
  } = {}) {
    const combinedText = `${relicName || ""} ${notes || ""}`;
    const targetChart =
      (preferredChart && String(preferredChart).toUpperCase()) ||
      parseChartFromText(relicName) ||
      parseChartFromText(notes) ||
      null;
    const parsedCond =
      conditionObj ||
      parseConditionFromNotes(notes) ||
      parseConditionFromNotes(relicName) ||
      { roll: 8, dice: [4, 4], condition: "Fair", chance_of_functioning: 40 };

    let chosenItem = null;
    // Check explicit d100=90 salvage link -> Mark V Blaster
    if (/\bd100\s*=\s*90\b/i.test(combinedText)) {
      chosenItem = findCatalogArtifact(cachedCatalog, "mark-v-blaster");
    }

    if (!chosenItem) {
      try {
        const rolled = await apiJson("/api/artifacts/roll-random", {
          method: "POST",
          body: JSON.stringify({}),
        });
        const rolledCatalog = findCatalogArtifact(cachedCatalog, rolled?.item?.id);
        if (rolledCatalog && (!targetChart || String(rolledCatalog.chart).toUpperCase() === targetChart)) {
          chosenItem = rolledCatalog;
        }
      } catch {
        // Fallback to local chart-matched catalog selection below
      }
    }

    if (!chosenItem) {
      const pool = targetChart
        ? cachedCatalog.items.filter((i) => String(i.chart || "A").toUpperCase() === targetChart)
        : cachedCatalog.items;
      const sourcePool = pool.length > 0 ? pool : cachedCatalog.items;
      chosenItem = sourcePool[Math.floor(Math.random() * sourcePool.length)] || cachedCatalog.items[0];
    }

    state.salvageResult = null;
    selectArtifactForLab(chosenItem, parsedCond, true, {
      sourceInventoryIndex: inventoryIndex,
      sourceRelicName: relicName,
      examinerCharId,
    });
  }

  // Consume any pending handoff from Combat Arena salvage or Character Sheet
  const pendingLab = ctx.consumePendingArtifactLab ? ctx.consumePendingArtifactLab() : null;
  if (pendingLab) {
    state.activeTab = "lab";
    if (pendingLab.examinerCharId && ctx.setActiveCharacter) {
      const currentActive = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
      if (!currentActive || currentActive.id !== pendingLab.examinerCharId) {
        const loadedSheet = await ctx.setActiveCharacter(pendingLab.examinerCharId);
        if (loadedSheet) {
          applyActiveCharacterToLab(loadedSheet);
        }
      }
    }
    const resolvedExaminerId =
      pendingLab.examinerCharId ||
      (ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id : null) ||
      null;
    state.examinerCharId = resolvedExaminerId ? String(resolvedExaminerId) : null;
    if (pendingLab.salvage) {
      state.salvageResult = pendingLab.salvage;
    }
    const targetItem = pendingLab.item || pendingLab.salvage?.matched_item || null;
    const targetCondition = pendingLab.condition || pendingLab.salvage?.condition || null;
    const pendingIdx =
      Number.isInteger(pendingLab.inventoryIndex) && pendingLab.inventoryIndex >= 0
        ? pendingLab.inventoryIndex
        : null;
    const pendingRelicName = pendingLab.relicName || null;

    if (targetItem) {
      const catalogMatch =
        findCatalogArtifact(cachedCatalog, targetItem.id) ||
        findCatalogArtifact(cachedCatalog, targetItem.name) ||
        targetItem;
      selectArtifactForLab(catalogMatch, targetCondition, pendingLab.cloaked !== false, {
        sourceInventoryIndex: pendingIdx,
        sourceRelicName: pendingRelicName,
        examinerCharId: state.examinerCharId,
      });
    } else if (pendingRelicName || pendingIdx !== null) {
      const activeForNotes = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
      const invSlot =
        activeForNotes && Array.isArray(activeForNotes.inventory) && pendingIdx !== null
          ? activeForNotes.inventory[pendingIdx]
          : null;
      await loadMysteryRelicFromPack({
        inventoryIndex: pendingIdx,
        relicName: pendingRelicName || invSlot?.name || null,
        notes: invSlot?.notes || "",
        conditionObj: targetCondition,
        examinerCharId: state.examinerCharId,
      });
    } else if (targetCondition) {
      state.condition = targetCondition;
    }
  }

  const tabs = [
    { id: "lab", label: "Interactive Examination Lab" },
    { id: "catalog", label: `Artifact Catalog (${cachedCatalog.items.length})` },
    { id: "exchange", label: "Wasteland Trading Post" },
  ];

  function renderTabs() {
    clearEl(subtabBar);
    for (const tab of tabs) {
      const isActive = state.activeTab === tab.id;
      subtabBar.append(
        el(
          "button",
          {
            type: "button",
            role: "tab",
            "aria-selected": String(isActive),
            className: isActive ? "btn btn-primary" : "btn btn-secondary",
            onClick: () => {
              state.activeTab = tab.id;
              renderView();
            },
          },
          tab.label
        )
      );
    }
  }

  function renderLabView() {
    const chartDef = cachedCharts.charts[state.chartId] || cachedCharts.charts.A;
    const nodeDef = chartDef.nodes[state.currentNode] || chartDef.nodes[chartDef.start_node];
    const mods = computeInModifier(state.inScore, state.hasGenius);

    // 1. Setup & Artifact Selection Panel
    const isCloakedActive = state.cloakedMystery && state.lastOutcome !== "figured_out";
    const itemSelect = isCloakedActive
      ? el(
          "input",
          {
            id: "lab-artifact-select",
            type: "text",
            readonly: true,
            value: `Unknown Ancient Relic (Chart ${state.chartId} · Cloaked)`,
          }
        )
      : el(
          "select",
          {
            id: "lab-artifact-select",
            onChange: (event) => {
              const found = cachedCatalog.items.find((i) => i.id === event.target.value);
              if (found) {
                selectArtifactForLab(found, null, state.cloakedMystery);
                renderView();
              }
            },
          },
          ...cachedCatalog.items.map((item) =>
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
          renderView();
        },
      },
      ...["A", "B", "C"].map((cid) =>
        el(
          "option",
          { value: cid, selected: state.chartId === cid },
          cachedCharts.charts[cid].title
        )
      )
    );

    const activeChar = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
    const statsLockedToChar = Boolean(activeChar && activeChar.attributes);

    // Compact strip: Unidentified Relics in Active Explorer's Pack
    let packRelicsPanel = null;
    if (activeChar && Array.isArray(activeChar.inventory)) {
      const unidentifiedEntries = activeChar.inventory
        .map((entry, idx) => ({ entry, idx }))
        .filter(({ entry }) => isUnidentifiedRelicName(entry?.name));

      if (unidentifiedEntries.length > 0) {
        const relicItems = unidentifiedEntries.map(({ entry, idx }) => {
          const parsedChart =
            parseChartFromText(entry.name) || parseChartFromText(entry.notes) || "A";
          const parsedCond =
            parseConditionFromNotes(entry.notes) || parseConditionFromNotes(entry.name);
          const isLoaded =
            state.pendingInventoryIndex === idx &&
            (!state.examinerCharId || state.examinerCharId === activeChar.id);

          const examRelicBtn = el(
            "button",
            {
              type: "button",
              className: isLoaded ? "btn btn-secondary btn-chip" : "btn btn-primary btn-chip",
              onClick: async () => {
                examRelicBtn.disabled = true;
                try {
                  await loadMysteryRelicFromPack({
                    inventoryIndex: idx,
                    relicName: entry.name,
                    notes: entry.notes || "",
                    conditionObj: parsedCond,
                    preferredChart: parsedChart,
                    examinerCharId: activeChar.id,
                  });
                  renderView();
                } catch (err) {
                  state.labError = err.message;
                  renderView();
                }
              },
            },
            isLoaded ? "Reload Relic" : "Examine"
          );

          return el(
            "li",
            {
              className: "char-inv-item",
              style: isLoaded ? "border-color: var(--gold);" : "",
            },
            el(
              "div",
              { className: "card-meta", style: "align-items: center; gap: 8px;" },
              el("strong", {}, entry.name),
              entry.quantity > 1 ? el("span", { className: "badge" }, `×${entry.quantity}`) : null,
              el("span", { className: chartBadgeClass(parsedChart) }, `Chart ${parsedChart}`),
              parsedCond
                ? el(
                    "span",
                    { className: "badge badge-gold" },
                    `${parsedCond.condition} (${parsedCond.chance_of_functioning}%)`
                  )
                : null,
              isLoaded ? el("span", { className: "badge badge-ok" }, "Loaded in Lab") : null
            ),
            examRelicBtn
          );
        });

        packRelicsPanel = el(
          "section",
          { className: "panel lab-relic-strip" },
          el(
            "div",
            { className: "char-sheet-header", style: "margin-bottom: 10px;" },
            el("h2", { style: "margin: 0; font-size: 1.05rem;" }, "Unidentified Relics in Active Explorer's Pack"),
            el(
              "span",
              { className: "badge badge-gold" },
              `${activeChar.name} · ${unidentifiedEntries.length} relic${unidentifiedEntries.length === 1 ? "" : "s"}`
            )
          ),
          el("ul", { className: "char-inv-list", style: "margin: 0;" }, ...relicItems)
        );
      }
    }

    const inInput = el("input", {
      id: "lab-in-score",
      type: "number",
      min: "3",
      max: "25",
      value: String(state.inScore),
      disabled: statsLockedToChar,
      onInput: (event) => {
        const parsed = parseInt(event.target.value, 10);
        if (!Number.isNaN(parsed) && parsed >= 1 && parsed <= 30) {
          state.inScore = parsed;
          renderView();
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
        renderView();
      },
    });

    const mysteryCheckbox = el("input", {
      id: "lab-mystery-toggle",
      type: "checkbox",
      checked: state.cloakedMystery,
      onChange: (event) => {
        state.cloakedMystery = event.target.checked;
        renderView();
      },
    });

    const rosterList = (ctx.getRoster && ctx.getRoster().length > 0) ? ctx.getRoster() : savedCharacters;
    let charPickerField = null;
    if (rosterList.length > 0) {
      const charSelect = el(
        "select",
        {
          id: "lab-char-picker",
          onChange: async (event) => {
            const cid = event.target.value;
            if (ctx.setActiveCharacter) {
              await ctx.setActiveCharacter(cid);
            }
          },
        },
        el("option", { value: "" }, "Manual IN entry"),
        ...rosterList.map((c) =>
          el(
            "option",
            { value: c.id, selected: activeChar && activeChar.id === c.id },
            `${c.name} (${c.character_type || "Explorer"})`
          )
        )
      );
      charPickerField = el(
        "div",
        { className: "char-field" },
        el("label", { for: "lab-char-picker" }, "Examining Explorer (from Roster)"),
        charSelect
      );
    }

    const salvageRandomBtn = el(
      "button",
      {
        type: "button",
        className: "btn btn-primary",
        onClick: async () => {
          state.labError = "";
          try {
            const res = await apiJson("/api/artifacts/roll-random", {
              method: "POST",
              body: JSON.stringify({}),
            });
            selectArtifactForLab(res.item, res.condition, true);
            state.salvageResult = null;
            renderView();
          } catch (err) {
            state.labError = err.message;
            renderView();
          }
        },
      },
      "Salvage Random Ancient Gadget"
    );

    const ruinsSalvageBtn = el(
      "button",
      {
        type: "button",
        className: "btn btn-secondary",
        onClick: async () => {
          state.labError = "";
          try {
            const res = await apiJson("/api/artifacts/roll-salvage", {
              method: "POST",
              body: JSON.stringify({}),
            });
            state.salvageResult = res;
            if (res.matched_item) {
              selectArtifactForLab(res.matched_item, res.condition, state.cloakedMystery);
            } else if (!state.selectedItem) {
              state.condition = res.condition;
            }
            renderView();
          } catch (err) {
            state.labError = err.message;
            renderView();
          }
        },
      },
      "Roll 1d100 Ruins Salvage"
    );

    const promptBtn = el(
      "button",
      {
        type: "button",
        className: "btn btn-secondary",
        disabled: !state.selectedItem,
        onClick: async () => {
          if (!state.selectedItem) return;
          state.promptFeedback = "Generating 2471 mystery prompt…";
          renderView();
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
              ? "Copied 2471 mystery prompt to clipboard! Paste into Gemini or Antigravity."
              : "2471 mystery prompt ready below (select and copy).";
          } catch (err) {
            state.promptFeedback = `Prompt error: ${err.message}`;
          }
          renderView();
        },
      },
      "Copy 2471 Mystery Prompt"
    );

    const modPills = el(
      "div",
      { className: "char-mod-grid" },
      el(
        "span",
        { className: "char-mod-pill" },
        el("span", { className: "char-mod-label" }, "1E IN Modifier"),
        el("strong", { className: "char-mod-val" }, formatMod(mods.inMod))
      ),
      el(
        "span",
        { className: "char-mod-pill" },
        el("span", { className: "char-mod-label" }, "Genius Bonus"),
        el("strong", { className: "char-mod-val" }, formatMod(mods.geniusMod))
      ),
      el(
        "span",
        { className: "char-mod-pill" },
        el("span", { className: "char-mod-label" }, "Total Diagram Roll Mod"),
        el("strong", { className: "char-mod-val" }, formatMod(mods.totalMod))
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

    const setupPanel = el(
      "section",
      { className: "panel" },
      el("h2", {}, "1. Artifact & Examiner Setup"),
      el(
        "div",
        { className: "char-form-grid" },
        el(
          "div",
          { className: "char-field" },
          el("label", { for: "lab-artifact-select" }, "Selected Artifact"),
          itemSelect
        ),
        el(
          "div",
          { className: "char-field" },
          el("label", { for: "lab-chart-select" }, "Examination Chart"),
          chartSelect
        ),
        el(
          "div",
          { className: "char-field" },
          el("label", { for: "lab-in-score" }, "Intelligence (IN)"),
          inInput
        ),
        charPickerField
      ),
      el(
        "div",
        { className: "char-form-actions" },
        el(
          "label",
          { className: "char-checkbox-row", for: "lab-genius-toggle" },
          geniusCheckbox,
          "Scientific Genius Capability (-1 on diagram rolls)"
        ),
        el(
          "label",
          { className: "char-checkbox-row", for: "lab-mystery-toggle" },
          mysteryCheckbox,
          "Cloaked Mystery Mode (hide modern name until Figured Out)"
        )
      ),
      modPills,
      el(
        "div",
        { className: "char-form-actions" },
        salvageRandomBtn,
        ruinsSalvageBtn,
        promptBtn
      ),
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
            if (cloakSalvage) {
              return el(
                "div",
                { className: "char-banner", style: "margin-top: 14px;" },
                el("strong", {}, `1d100 Salvage Roll #${sr.roll}: `),
                `Unidentified Ancient Relic loaded into Examination Lab (Cloaked Mode active)${condSummary}`
              );
            }
            return el(
              "div",
              { className: "char-banner", style: "margin-top: 14px;" },
              el("strong", {}, `1d100 Salvage Roll #${sr.roll}: `),
              sr.description,
              condSummary,
              sr.matched_item
                ? ` · Matched Catalog Item: ${sr.matched_item.name}`
                : ""
            );
          })()
        : null,
      state.promptFeedback
        ? el("p", { className: "char-ai-feedback muted", style: "margin-top: 10px;" }, state.promptFeedback)
        : null,
      state.mysteryPrompt
        ? el(
            "div",
            { className: "char-prompt-output", style: "margin-top: 8px;" },
            el("label", { for: "mystery-prompt-text", className: "muted" }, "2471 Tribal-Perspective Prompt (Spoiler-Free)"),
            el("textarea", {
              id: "mystery-prompt-text",
              rows: "7",
              readonly: true,
              value: state.mysteryPrompt,
            }, state.mysteryPrompt)
          )
        : null
    );

    // 2. Active Relic Banner (Cloaked vs Revealed)
    const isRevealed = !state.cloakedMystery || state.lastOutcome === "figured_out";
    const activeIconSrc = isRevealed
      ? resolveArtifactIconUrl(state.selectedItem)
      : (cachedCharts?.mystery_image_url || MYSTERY_ICON_URL);
    const activeIconAlt = isRevealed
      ? state.selectedItem?.name || "Artifact"
      : "Cloaked Ancient Relic";
    const relicHeader = state.selectedItem
      ? el(
          "section",
          { className: "panel" },
          el(
            "div",
            { className: "char-sheet-header" },
            el(
              "div",
              { className: "item-with-icon" },
              buildItemIcon(el, activeIconSrc, activeIconAlt, "item-icon-lg"),
              el(
                "div",
                {},
                el("p", { className: "eyebrow" }, isRevealed ? "Identified Artifact" : "Cloaked Ancient Relic"),
                el(
                  "h2",
                  { style: "margin-bottom: 6px;" },
                  isRevealed ? state.selectedItem.name : "Unidentified Pre-Collapse Gadget"
                ),
                el(
                  "p",
                  { className: "muted", style: "margin: 0;" },
                  isRevealed
                    ? state.selectedItem.description
                    : "Modern identity concealed. Step through the Examination Chart to figure out how this relic works, or generate a 2471 Mystery Prompt."
                )
              )
            ),
            el(
              "div",
              { className: "card-meta" },
              el("span", { className: chartBadgeClass(state.chartId) }, `Chart ${state.chartId}`),
              state.condition
                ? el("span", { className: "badge badge-gold" }, `${state.condition.condition} (${state.condition.chance_of_functioning}%)`)
                : null
            )
          )
        )
      : null;

    // 3. Interactive Flowchart Stepper Panel
    const trailList = el("ul", { className: "encounter-list", style: "margin-bottom: 16px;" });
    state.trail.forEach((step, idx) => {
      const isCurrent = idx === state.trail.length - 1;
      trailList.append(
        el(
          "li",
          {
            className: "encounter-pill",
            style: isCurrent ? "border-color: var(--gold);" : "",
          },
          el("span", { className: "muted" }, `${idx + 1}. `),
          el("strong", {}, step.label)
        )
      );
    });

    let outcomeBanner = null;
    let claimActionBox = null;
    if (state.terminal && state.lastOutcome === "figured_out") {
      const explorerPrefix = activeChar ? `${activeChar.name} has` : "You have";
      outcomeBanner = el(
        "div",
        { className: "char-banner char-banner-ok", role: "status", style: "margin-bottom: 14px;" },
        el("strong", {}, "Figured Out (F)! "),
        state.selectedItem
          ? `${explorerPrefix} mastered the ${state.selectedItem.name}. Roll ${state.condition.chance_of_functioning}% condition check when activating it. XP is awarded even if it is inoperative.`
          : `${explorerPrefix} determined how to operate this artifact!`
      );

      const catalogItem = state.selectedItem
        ? findCatalogArtifact(cachedCatalog, state.selectedItem.id || state.selectedItem.name)
        : null;

      if (activeChar && activeChar.id && catalogItem) {
        const condLabel = (state.condition && state.condition.condition) || "Fair";
        const condChance =
          state.condition && state.condition.chance_of_functioning !== undefined
            ? state.condition.chance_of_functioning
            : (CONDITION_INFO[condLabel]?.chance ?? 40);
        const estSell = estimateSellDomars(catalogItem, condLabel, cachedMarket);
        const canEquip = isEquippableArtifact(catalogItem);
        const identificationXp = Number(
          catalogItem.identification_xp ?? state.selectedItem?.identification_xp ?? 0
        );

        async function handleClaim(action) {
          if (state.claimBusy || state.claimedThisSession) return;
          if (state.examinerCharId && activeChar.id !== state.examinerCharId) {
            state.pendingInventoryIndex = null;
            state.pendingRelicName = null;
            state.sourceInventoryIndex = null;
            state.sourceRelicName = null;
            state.examinerCharId = activeChar.id;
          }
          state.claimBusy = true;
          state.labError = "";
          renderView(true);
          try {
            const payload = {
              char_id: activeChar.id,
              item_id_or_name: catalogItem.id || catalogItem.name,
              condition: condLabel,
              action,
              inventory_index: state.pendingInventoryIndex,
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
            state.pendingInventoryIndex = null;
            state.pendingRelicName = null;
            state.sourceInventoryIndex = null;
            state.sourceRelicName = null;
            state.explorerSwitchWarning = "";
            if (ctx.setActiveCharacter) {
              await ctx.setActiveCharacter(activeChar.id);
            }
            if (ctx.refreshRoster) {
              await ctx.refreshRoster();
            }
          } catch (err) {
            state.labError = err.message;
          } finally {
            state.claimBusy = false;
            renderView(true);
          }
        }

        async function handleClaimRollBonus() {
          if (state.claimBonusBusy || !activeChar?.id) return;
          state.claimBonusBusy = true;
          state.labError = "";
          renderView(true);
          try {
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
            if (ctx.setActiveCharacter) {
              await ctx.setActiveCharacter(activeChar.id);
            }
            if (ctx.refreshRoster) {
              await ctx.refreshRoster();
            }
          } catch (err) {
            state.labError = err.message;
          } finally {
            state.claimBonusBusy = false;
            renderView(true);
          }
        }

        const claimButtons = [
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              disabled: state.claimBusy || state.claimedThisSession,
              onClick: () => handleClaim("stash"),
            },
            "Stash in Pack"
          ),
        ];

        if (canEquip) {
          claimButtons.push(
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary",
                disabled: state.claimBusy || state.claimedThisSession,
                onClick: () => handleClaim("equip"),
              },
              "Equip to Loadout"
            )
          );
        }

        claimButtons.push(
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary",
              disabled: state.claimBusy || state.claimedThisSession,
              onClick: () => handleClaim("sell"),
            },
            `Sell for ~${estSell} Domars`
          )
        );

        let claimConfirmBanner = null;
        if (state.claimFeedback) {
          const xpBadgeText =
            state.claimXpAwarded > 0
              ? state.claimNewXp !== null
                ? `+${formatXpNum(state.claimXpAwarded)} XP awarded · Total: ${formatXpNum(state.claimNewXp)} XP`
                : `+${formatXpNum(state.claimXpAwarded)} XP awarded`
              : "";
          claimConfirmBanner = el(
            "div",
            { className: "char-banner char-banner-ok", style: "margin-bottom: 10px;" },
            el("span", {}, state.claimFeedback),
            xpBadgeText
              ? el(
                  "span",
                  { className: "badge badge-gold", style: "margin-left: 8px;" },
                  xpBadgeText
                )
              : null
          );
        }

        const pendingBonusCount = Number(state.claimExperienceStatus?.pending_count || 0);
        const claimMilestoneBanner =
          state.claimedThisSession && pendingBonusCount > 0
            ? el(
                "div",
                { className: "xp-milestone-alert", role: "status" },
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
                    className: "btn btn-primary",
                    disabled: state.claimBonusBusy,
                    onClick: handleClaimRollBonus,
                  },
                  `Roll 1978 Experience Bonus (1d10) · ${pendingBonusCount} Pending`
                )
              )
            : null;

        const claimRolledBonusNodes = state.claimRolledBonuses.map((b) =>
          el(
            "div",
            { className: "xp-bonus-result", role: "status" },
            el("span", { className: "badge badge-gold" }, `1d10 = ${b.roll}`),
            el("span", { className: "badge" }, `${formatXpNum(b.milestone)} XP Milestone`),
            el("strong", {}, b.summary || b.effect || "Experience bonus applied.")
          )
        );

        claimActionBox = el(
          "div",
          {
            className: "char-slot-card lab-claim-box",
            style: "margin-bottom: 16px; border-color: var(--gold);",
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
                { className: "muted", style: "margin: 2px 0 0; font-size: 0.85rem;" },
                `Explorer: ${activeChar.name} · Current Purse: ${activeChar.domars ?? 0} Domars`
              )
            ),
            el(
              "div",
              { className: "card-meta" },
              identificationXp > 0
                ? el(
                    "span",
                    { className: "badge badge-gold" },
                    `Identification Reward: +${formatXpNum(identificationXp)} XP`
                  )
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
          el("div", { className: "char-form-actions" }, ...claimButtons)
        );
      }
    } else if (state.terminal && state.lastOutcome === "mishap") {
      const victimNote = activeChar
        ? ` (${activeChar.name} currently has ${activeChar.current_hp}/${activeChar.max_hp} HP.)`
        : "";
      outcomeBanner = el(
        "div",
        { className: "char-banner char-banner-error", role: "status", style: "margin-bottom: 16px;" },
        el("strong", {}, "Mishap (Skull & Crossbones)! "),
        `Roll condition % to see if the artifact activates and harms you or companions. If inoperative, there is a 10% chance it shorts out or explodes. You must restart examination at Start (S).${victimNote}`
      );
    }

    async function executeOneStep() {
      const res = await apiJson("/api/artifacts/examine/step", {
        method: "POST",
        body: JSON.stringify({
          chart_id: state.chartId,
          current_node: state.currentNode,
          in_score: state.inScore,
          has_genius_capability: state.hasGenius,
        }),
      });
      state.lastStep = res;
      state.currentNode = res.next_node;
      state.terminal = res.terminal;
      state.lastOutcome = res.outcome;
      state.trail.push({
        id: res.next_node,
        label: res.next_label,
        shape: res.next_shape,
      });
      const turnNumber = state.logs.length + 1;
      state.logs.push(`Turn ${turnNumber}: ${res.log_entry}`);
      return res;
    }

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
          try {
            await executeOneStep();
            renderView(true);
          } catch (err) {
            state.labError = err.message;
            renderView(true);
          }
        },
      },
      state.terminal ? "Examination Complete" : `Roll 1d10 Step (${formatMod(mods.totalMod)})`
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
          try {
            const maxTurns = 50;
            let steps = 0;
            while (!state.terminal && steps < maxTurns) {
              await executeOneStep();
              steps += 1;
            }
            if (!state.terminal && steps >= maxTurns) {
              state.labError = `Stopped after ${maxTurns} turns without reaching a terminal result.`;
            }
            renderView(true);
          } catch (err) {
            state.labError = err.message;
            renderView(true);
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
        onClick: () => {
          resetExamination(state.chartId);
          renderView(true);
        },
      },
      "Restart at Start (S)"
    );

    let outcomesTable = null;
    if (nodeDef && Array.isArray(nodeDef.outcomes) && nodeDef.outcomes.length > 0) {
      const tbody = el(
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
      );
      outcomesTable = el(
        "table",
        { className: "data-table", style: "margin-top: 14px;" },
        el(
          "thead",
          {},
          el("tr", {}, el("th", {}, "Adj. 1d10"), el("th", {}, "Outcome"), el("th", {}, "Next Node"))
        ),
        tbody
      );
    }

    const logDrawer = el(
      "details",
      { className: "char-log-drawer", open: state.logs.length > 0 },
      el("summary", {}, `Examination Roll Log (${state.logs.length} rolls · 5 rolls/hour)`),
      state.logs.length > 0
        ? el(
            "ol",
            { className: "char-log-list" },
            ...state.logs.map((entry) => el("li", {}, entry))
          )
        : el("p", { className: "muted", style: "margin: 8px 0 0;" }, "No rolls taken yet. Click Roll 1d10 Step to begin.")
    );

    const stepperPanel = el(
      "section",
      { className: "panel" },
      el(
        "div",
        { className: "char-sheet-header", style: "margin-bottom: 12px;" },
        el(
          "div",
          {},
          el("h2", { style: "margin-bottom: 4px;" }, `2. ${chartDef.title}`),
          el("p", { className: "muted", style: "margin: 0;" }, chartDef.description)
        ),
        el(
          "span",
          { className: shapeBadgeClass(nodeDef.shape, state.lastOutcome) },
          `${nodeDef.label} · ${shapeLabel(nodeDef.shape)}`
        )
      ),
      state.explorerSwitchWarning
        ? el("div", { className: "char-banner", role: "status", style: "margin-bottom: 12px;" }, state.explorerSwitchWarning)
        : null,
      state.labError
        ? el("div", { className: "char-banner char-banner-error", style: "margin-bottom: 12px;" }, state.labError)
        : null,
      outcomeBanner,
      claimActionBox,
      el("p", { style: "margin: 0 0 12px;" }, el("strong", {}, "Current Step: "), nodeDef.prompt),
      state.lastStep
        ? el(
            "div",
            { className: "char-mod-grid" },
            el("span", { className: "char-mod-pill" }, el("span", { className: "char-mod-label" }, "Last 1d10"), el("strong", { className: "char-mod-val" }, String(state.lastStep.raw_roll))),
            el("span", { className: "char-mod-pill" }, el("span", { className: "char-mod-label" }, "Modifier"), el("strong", { className: "char-mod-val" }, formatMod(state.lastStep.modifier))),
            el("span", { className: "char-mod-pill" }, el("span", { className: "char-mod-label" }, "Adjusted"), el("strong", { className: "char-mod-val" }, String(state.lastStep.adjusted_roll))),
            el("span", { className: "char-mod-pill" }, el("span", { className: "char-mod-label" }, "Result"), el("strong", { className: "char-mod-val" }, state.lastStep.effect))
          )
        : null,
      el("div", { className: "char-form-actions", style: "margin-bottom: 16px;" }, rollStepBtn, rollUntilBtn, restartBtn),
      el("h3", { style: "margin-bottom: 8px; font-size: 1rem; color: var(--gold);" }, "Visited Node Trail"),
      trailList,
      outcomesTable,
      logDrawer
    );

    const labNodes = [packRelicsPanel, setupPanel, relicHeader, stepperPanel].filter(Boolean);
    bodyHost.append(...labNodes);
  }

  function renderCatalogView() {
    const searchInput = el("input", {
      id: "artifact-catalog-search",
      type: "search",
      placeholder: "Search name, power source, damage, or notes…",
      autocomplete: "off",
    });

    const catSelect = el(
      "select",
      { id: "artifact-catalog-category" },
      el("option", { value: "" }, `All categories (${cachedCatalog.items.length})`),
      ...cachedCatalog.categories.map((cat) =>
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
          el(
            "div",
            { className: "field-inline field-search" },
            el("label", { for: "artifact-catalog-search" }, "Find"),
            searchInput
          ),
          el(
            "div",
            { className: "field-inline field-species" },
            el("label", { for: "artifact-catalog-category" }, "Category"),
            catSelect
          )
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
      const filtered = cachedCatalog.items.filter((item) => artifactMatches(item, q, cat));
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
            onClick: (event) =>
              openArtifactModal(item, event.currentTarget, ctx, (chosen) => {
                selectArtifactForLab(chosen, null, false);
                state.activeTab = "lab";
                renderView();
              }),
          },
          "Inspect"
        );

        const examBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-chip",
            onClick: () => {
              selectArtifactForLab(item, null, false);
              state.activeTab = "lab";
              renderView();
            },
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
                buildItemIcon(el, resolveArtifactIconUrl(item), item.name, "item-icon"),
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

      const total = cachedCatalog.items.length;
      countEl.textContent =
        filtered.length === total ? `${total} artifacts` : `${filtered.length} of ${total} artifacts`;
      emptyEl.hidden = filtered.length > 0;
    }

    searchInput.addEventListener("input", renderRows);
    catSelect.addEventListener("change", renderRows);
    renderRows();

    bodyHost.append(toolbar, tablePanel);
  }

  function renderExchangeView() {
    const activeChar = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
    const marketData = cachedMarket || {
      common_items: cachedCatalog.common_items || [],
      artifacts: (cachedCatalog.items || []).map((item) => {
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
      currency_exchange: cachedCatalog.currency_exchange || {
        domars_per_gold: 5,
        note: "One 1-ounce gold piece equals 5 domars in trade value.",
      },
    };

    const rate = (marketData.currency_exchange && marketData.currency_exchange.domars_per_gold) || 5;
    const note =
      (marketData.currency_exchange && marketData.currency_exchange.note) ||
      "One 1-ounce gold piece equals 5 domars in trade value.";

    async function runTrade(payload) {
      if (!activeChar || !activeChar.id || state.tradeBusy) return;
      state.tradeBusy = true;
      state.tradeError = "";
      state.tradeFeedback = "";
      renderView(true);
      try {
        const res = await apiJson("/api/artifacts/trade", {
          method: "POST",
          body: JSON.stringify({ char_id: activeChar.id, ...payload }),
        });
        state.tradeFeedback = res.message || "Transaction complete.";
        if (ctx.setActiveCharacter) {
          await ctx.setActiveCharacter(activeChar.id);
        }
        if (ctx.refreshRoster) {
          await ctx.refreshRoster();
        }
      } catch (err) {
        state.tradeError = err.message;
      } finally {
        state.tradeBusy = false;
        renderView(true);
      }
    }

    const tradeNodes = [];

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

    // 1. Active Explorer Purse & Currency Exchange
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

    const explorerBalanceBar = activeChar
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
                  disabled: state.tradeBusy,
                  onClick: () => runTrade({ action: "convert_gold", quantity: 1 }),
                },
                `Convert 1 Gold → ${rate} Domars`
              )
            : el("span", { className: "muted", style: "font-size: 0.85rem;" }, "No gold pieces to convert.")
        )
      : el(
          "div",
          { className: "char-banner", style: "margin-bottom: 14px;" },
          "Select an Active Explorer in the header bar to buy gear, sell loot, repair damaged artifacts, or convert gold."
        );

    const converterPanel = el(
      "section",
      { className: "panel" },
      el("h2", {}, "Wasteland Trading Post · Purse & Exchange"),
      explorerBalanceBar,
      el("p", { className: "muted" }, note),
      el(
        "div",
        { className: "char-form-grid" },
        el(
          "div",
          { className: "char-field" },
          el("label", { for: "exchange-domars" }, "Domars"),
          domarsInput
        ),
        el(
          "div",
          { className: "char-field" },
          el("label", { for: "exchange-gold" }, "Gold Pieces (1 oz)"),
          goldInput
        )
      )
    );
    tradeNodes.push(converterPanel);

    // 2. Explorer's Pack (Sell & Repair)
    if (activeChar) {
      const invEntries = Array.isArray(activeChar.inventory) ? activeChar.inventory : [];
      const packList = el("ul", { className: "char-inv-list", style: "margin: 0;" });
      if (invEntries.length === 0) {
        packList.append(el("li", { className: "muted" }, "Explorer's pack is currently empty."));
      } else {
        invEntries.forEach((entry, idx) => {
          const parsedCond = parseConditionFromNotes(entry.notes);
          const catalogArt = findCatalogArtifact(cachedCatalog, entry.name);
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
                  onClick: async () => {
                    await loadMysteryRelicFromPack({
                      inventoryIndex: idx,
                      relicName: entry.name,
                      notes: entry.notes || "",
                      conditionObj: parsedCond,
                      examinerCharId: activeChar.id,
                    });
                    state.activeTab = "lab";
                    renderView();
                  },
                },
                "Examine"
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
                  disabled: state.tradeBusy || !canAffordRepair,
                  title: canAffordRepair
                    ? `Upgrade condition for ${repairCost} Domars`
                    : `Needs ${repairCost} Domars`,
                  onClick: () => runTrade({ action: "repair_inventory", inventory_index: idx }),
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
                disabled: state.tradeBusy,
                onClick: () => runTrade({ action: "sell_inventory", inventory_index: idx, quantity: 1 }),
              },
              `Sell (${estSellText})`
            )
          );

          packList.append(
            el(
              "li",
              { className: "char-inv-item", style: "flex-wrap: wrap;" },
              el(
                "div",
                { style: "flex: 1 1 260px;" },
                el(
                  "div",
                  { className: "card-meta", style: "align-items: center;" },
                  el("strong", {}, entry.name),
                  el("span", { className: "badge" }, `×${entry.quantity ?? 1}`),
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
        el("td", {}, entry.item),
        el("td", {}, el("strong", {}, `${entry.domars} domars`)),
        el("td", {}, `${entry.gold} gold`),
        el(
          "td",
          {},
          activeChar
            ? el(
                "button",
                {
                  type: "button",
                  className: "btn btn-primary btn-chip",
                  disabled: state.tradeBusy || !canAfford,
                  title: canAfford ? `Buy ${entry.item}` : `Needs ${entry.domars} domars`,
                  onClick: () =>
                    runTrade({ action: "buy_common", item_name: entry.item, quantity: 1 }),
                },
                "Buy"
              )
            : el("span", { className: "muted", style: "font-size: 0.82rem;" }, "Select Explorer")
        )
      );
    });

    const commonPanel = el(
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
            el("th", {}, "Action")
          )
        ),
        el("tbody", {}, ...commonRows)
      )
    );
    tradeNodes.push(commonPanel);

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
      ...(cachedCatalog.categories || []).map((cat) =>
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
                buildItemIcon(el, resolveArtifactIconUrl(art), art.name, "item-icon-sm"),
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
            el(
              "td",
              {},
              activeChar
                ? el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-primary btn-chip",
                      disabled: state.tradeBusy || !canAfford,
                      title: canAfford ? `Buy ${art.name} for ${buyCost} domars` : `Needs ${buyCost} domars`,
                      onClick: () =>
                        runTrade({ action: "buy_artifact", item_name: art.name, quantity: 1 }),
                    },
                    "Buy"
                  )
                : el("span", { className: "muted", style: "font-size: 0.82rem;" }, "Select Explorer")
            )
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

    const marketPanel = el(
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
            el(
              "div",
              { className: "field-inline field-search" },
              el("label", { for: "market-artifact-search" }, "Find"),
              marketSearchInput
            ),
            el(
              "div",
              { className: "field-inline field-species" },
              el("label", { for: "market-artifact-category" }, "Category"),
              marketCatSelect
            )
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
            el("th", {}, "Action")
          )
        ),
        marketTbody
      ),
      marketEmptyEl
    );
    tradeNodes.push(marketPanel);

    bodyHost.append(...tradeNodes);
  }

  function renderView(preserveScroll = false) {
    const savedScrollY = preserveScroll ? window.scrollY : null;
    renderTabs();
    clearEl(bodyHost);
    if (state.activeTab === "lab") {
      renderLabView();
    } else if (state.activeTab === "catalog") {
      renderCatalogView();
    } else {
      renderExchangeView();
    }
    if (savedScrollY !== null) {
      window.scrollTo({ top: savedScrollY, behavior: "instant" });
    }
  }

  if (ctx.onActiveCharacterChange) {
    artifactLabModule._cleanup = ctx.onActiveCharacterChange((sheet) => {
      handleActiveExplorerSwitch(sheet);
      if (state.activeTab === "lab" || state.activeTab === "exchange") {
        renderView(true);
      }
    });
  }

  renderView();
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
