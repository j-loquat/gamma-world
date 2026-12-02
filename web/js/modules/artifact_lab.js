let cachedCatalog = null;
let cachedCharts = null;

const MYSTERY_ICON_URL = "/assets/images/items/mystery-relic.webp";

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

function openArtifactModal(item, trigger, ctx, onExamine) {
  const { el, openDialog, closeDialog } = ctx;

  const statRows = [
    ["Examination Chart", `Chart ${item.chart || "A"}`],
    ["Category", (item.category || "").replace(/_/g, " ")],
    ["Weapon Class", item.weapon_class !== null && item.weapon_class !== undefined ? String(item.weapon_class) : "—"],
    ["Armor Class", item.armor_class !== null && item.armor_class !== undefined ? String(item.armor_class) : "—"],
    ["Power Source", item.power_source || "None / N/A"],
    ["Shots / Duration", item.shots_or_duration || "—"],
    ["Range", item.range || "—"],
    ["Damage / Effect", item.damage || "—"],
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

  if (!cachedCatalog || !cachedCharts) {
    bodyHost.append(el("p", { className: "muted" }, "Loading artifact archives…"));
    try {
      const [catalogRes, chartsRes] = await Promise.all([
        apiJson("/api/artifacts"),
        apiJson("/api/artifacts/charts"),
      ]);
      cachedCatalog = catalogRes;
      cachedCharts = chartsRes;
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
    equippedOnCharId: null,
  };

  const initialActive = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
  if (initialActive) {
    applyActiveCharacterToLab(initialActive);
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
  }

  function selectArtifactForLab(item, conditionObj = null, enableMystery = false) {
    state.selectedItem = item;
    if (conditionObj) {
      state.condition = conditionObj;
    }
    state.cloakedMystery = enableMystery;
    state.mysteryPrompt = "";
    state.promptFeedback = "";
    resetExamination(item.chart || "A");
  }

  // Consume any pending handoff from Combat Arena salvage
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
    if (pendingLab.salvage) {
      state.salvageResult = pendingLab.salvage;
    }
    const targetItem = pendingLab.item || pendingLab.salvage?.matched_item || null;
    const targetCondition = pendingLab.condition || pendingLab.salvage?.condition || null;
    if (targetItem) {
      const catalogMatch =
        cachedCatalog.items.find((i) => i.id === targetItem.id) ||
        cachedCatalog.items.find(
          (i) => String(i.name || "").toLowerCase() === String(targetItem.name || "").toLowerCase()
        ) ||
        targetItem;
      selectArtifactForLab(catalogMatch, targetCondition, pendingLab.cloaked !== false);
    } else if (targetCondition) {
      state.condition = targetCondition;
    }
  }

  const tabs = [
    { id: "lab", label: "Interactive Examination Lab" },
    { id: "catalog", label: `Artifact Catalog (${cachedCatalog.items.length})` },
    { id: "exchange", label: "Common Items & Domars" },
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
              const sheet = await ctx.setActiveCharacter(cid);
              if (sheet) applyActiveCharacterToLab(sheet);
              renderView();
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
    if (state.terminal && state.lastOutcome === "figured_out") {
      const explorerPrefix = activeChar ? `${activeChar.name} has` : "You have";
      const bannerChildren = [
        el("strong", {}, "Figured Out (F)! "),
        state.selectedItem
          ? `${explorerPrefix} mastered the ${state.selectedItem.name}. Roll ${state.condition.chance_of_functioning}% condition check when activating it. XP is awarded even if it is inoperative.`
          : `${explorerPrefix} determined how to operate this artifact!`,
      ];
      const updateChar = ctx.updateCharacterById || ctx.updateActiveCharacter;
      if (activeChar && activeChar.id && state.selectedItem && updateChar) {
        const targetCharId = activeChar.id;
        const targetCharName = activeChar.name;
        const relicName = state.selectedItem.name;
        const relicNotes = `Chart ${state.chartId} · ${state.condition.condition} (${state.condition.chance_of_functioning}%)`;
        const addInvBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary",
            style: "margin-left: 12px;",
            onClick: async () => {
              addInvBtn.disabled = true;
              try {
                const latest = await apiJson(`/api/characters/${encodeURIComponent(targetCharId)}`);
                const currentInv = Array.isArray(latest.inventory) ? latest.inventory : [];
                const nextInv = [
                  ...currentInv,
                  {
                    name: relicName,
                    quantity: 1,
                    notes: relicNotes,
                  },
                ];
                const saved = ctx.updateCharacterById
                  ? await ctx.updateCharacterById(targetCharId, { inventory: nextInv })
                  : await ctx.updateActiveCharacter({ inventory: nextInv });
                addInvBtn.textContent = `Added to ${saved.name}'s Inventory`;
              } catch (err) {
                addInvBtn.disabled = false;
                state.labError = err.message;
                renderView();
              }
            },
          },
          `Add to ${targetCharName}'s Inventory`
        );
        bannerChildren.push(addInvBtn);
      }
      const hasWeaponClass =
        state.selectedItem &&
        state.selectedItem.weapon_class !== null &&
        state.selectedItem.weapon_class !== undefined;
      const hasArmorClass =
        state.selectedItem &&
        state.selectedItem.armor_class !== null &&
        state.selectedItem.armor_class !== undefined;
      if (activeChar && state.selectedItem && (hasWeaponClass || hasArmorClass)) {
        const alreadyEquipped = state.equippedOnCharId === activeChar.id;
        const equipAction = hasWeaponClass ? "equip_weapon" : "equip_armor";
        const equipBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            style: "margin-left: 8px;",
            disabled: alreadyEquipped,
            onClick: async () => {
              equipBtn.disabled = true;
              state.labError = "";
              try {
                await apiJson("/api/combat/equip", {
                  method: "POST",
                  body: JSON.stringify({
                    char_id: activeChar.id,
                    action: equipAction,
                    item_id: state.selectedItem.id,
                    spend_domars: false,
                  }),
                });
                state.equippedOnCharId = activeChar.id;
                equipBtn.textContent = `Equipped on ${activeChar.name}`;
                if (ctx.setActiveCharacter) {
                  await ctx.setActiveCharacter(activeChar.id);
                }
              } catch (err) {
                state.labError = err.message;
                equipBtn.disabled = false;
                renderView(true);
              }
            },
          },
          alreadyEquipped ? `Equipped on ${activeChar.name}` : `Equip on ${activeChar.name}`
        );
        bannerChildren.push(equipBtn);
      }
      outcomeBanner = el(
        "div",
        { className: "char-banner char-banner-ok", role: "status", style: "margin-bottom: 16px;" },
        ...bannerChildren
      );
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
      state.labError
        ? el("div", { className: "char-banner char-banner-error", style: "margin-bottom: 12px;" }, state.labError)
        : null,
      outcomeBanner,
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

    bodyHost.append(setupPanel, relicHeader, stepperPanel);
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
    const rate = (cachedCatalog.currency_exchange && cachedCatalog.currency_exchange.domars_per_gold) || 5;
    const note =
      (cachedCatalog.currency_exchange && cachedCatalog.currency_exchange.note) ||
      "One 1-ounce gold piece equals 5 domars in trade value.";

    const domarsInput = el("input", {
      id: "exchange-domars",
      type: "number",
      min: "0",
      step: "5",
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

    const converterPanel = el(
      "section",
      { className: "panel" },
      el("h2", {}, "Domars & Gold Currency Exchange"),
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

    const rows = cachedCatalog.common_items.map((entry) =>
      el(
        "tr",
        {},
        el("td", {}, entry.item),
        el("td", {}, el("strong", {}, `${entry.domars} domars`)),
        el("td", {}, `${entry.gold} gold`)
      )
    );

    const tablePanel = el(
      "section",
      { className: "panel", style: "overflow-x: auto;" },
      el("h2", {}, "Common Items Trade Values"),
      el(
        "table",
        { className: "data-table" },
        el(
          "thead",
          {},
          el("tr", {}, el("th", {}, "Item"), el("th", {}, "Domars"), el("th", {}, "Gold Pieces"))
        ),
        el("tbody", {}, ...rows)
      )
    );

    bodyHost.append(converterPanel, tablePanel);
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
      if (sheet) {
        applyActiveCharacterToLab(sheet);
      }
      if (state.activeTab === "lab") {
        renderView();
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
