/**
 * Gamma World v2 — Phase 4: Mutant Creature & Robot Workshop Module.
 * Strictly uses safe DOM creation (el / clearEl) — zero innerHTML.
 */

let cachedRobotsData = null;
let cachedPlantMutations = null;

function isEmbeddedInMcpHost() {
  try {
    return window.parent !== window;
  } catch {
    return true;
  }
}

function sendMcpUserMessage(text) {
  const payload = {
    jsonrpc: "2.0",
    id: `gw-workshop-${Date.now()}`,
    method: "ui/message",
    params: {
      role: "user",
      content: [{ type: "text", text }],
    },
  };
  window.parent.postMessage(payload, "*");
}

async function copyTextToClipboard(text) {
  if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    await navigator.clipboard.writeText(text);
    return true;
  }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  const ok = document.execCommand("copy");
  document.body.removeChild(ta);
  return ok;
}

function buildPortraitPromptBox(el, promptText, subjectLabel) {
  const feedbackEl = el("p", {
    className: "char-ai-feedback muted",
    role: "status",
    "aria-live": "polite",
    hidden: true,
  });

  const promptArea = el("textarea", {
    rows: "5",
    readonly: true,
    "aria-label": `${subjectLabel} portrait prompt`,
  });
  promptArea.value = promptText;

  const copyBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-primary",
      onClick: async () => {
        try {
          await copyTextToClipboard(promptText);
          feedbackEl.hidden = false;
          feedbackEl.textContent = "Portrait prompt copied to clipboard.";
        } catch {
          feedbackEl.hidden = false;
          feedbackEl.textContent = "Select the prompt text below to copy manually.";
        }
      },
    },
    "Copy Portrait Prompt"
  );

  const mcpBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-secondary",
      onClick: async () => {
        if (isEmbeddedInMcpHost()) {
          sendMcpUserMessage(promptText);
          feedbackEl.hidden = false;
          feedbackEl.textContent = "Portrait request sent to Antigravity.";
        } else {
          try {
            await copyTextToClipboard(promptText);
            feedbackEl.hidden = false;
            feedbackEl.textContent =
              "Not inside an Antigravity MCP host — prompt copied to clipboard instead.";
          } catch {
            feedbackEl.hidden = false;
            feedbackEl.textContent =
              "Open inside Antigravity or copy the prompt text below.";
          }
        }
      },
    },
    "Request Portrait via Antigravity"
  );

  return el(
    "div",
    { className: "char-prompt-output" },
    el("h3", {}, "Portrait Art Prompt (1978 Bestiary Style)"),
    el("div", { className: "char-ai-actions" }, copyBtn, mcpBtn),
    feedbackEl,
    promptArea
  );
}

function renderTableDataElement(el, tableData) {
  if (!Array.isArray(tableData) || tableData.length === 0) {
    return null;
  }

  const first = tableData[0];
  if (first && typeof first === "object" && "dieRoll" in first) {
    const tbody = el("tbody");
    for (const row of tableData) {
      tbody.append(
        el(
          "tr",
          {},
          el("td", {}, String(row.dieRoll)),
          el("td", {}, String(row.color || "")),
          el("td", {}, String(row.effect || ""))
        )
      );
    }
    return el(
      "table",
      { className: "data-table" },
      el(
        "thead",
        {},
        el(
          "tr",
          {},
          el("th", {}, "d8"),
          el("th", {}, "Color"),
          el("th", {}, "Effect")
        )
      ),
      tbody
    );
  }

  if (first && typeof first === "object" && "penetration" in first) {
    const list = el("ul", { className: "char-log-list" });
    for (const row of tableData) {
      if (row.penetration) {
        list.append(el("li", {}, String(row.penetration)));
      }
    }
    return list;
  }

  return null;
}

function renderMutationGroup(el, heading, mutations) {
  const list = el("ul", { className: "char-mutation-list" });
  if (!mutations || mutations.length === 0) {
    list.append(el("li", { className: "muted" }, "None"));
  } else {
    for (const mut of mutations) {
      const badges = [];
      if (mut.roll !== null && mut.roll !== undefined) {
        badges.push(el("span", { className: "badge" }, `d100: ${mut.roll}`));
      }
      if (mut.is_defect) {
        badges.push(el("span", { className: "badge badge-danger" }, "Defect"));
      } else {
        badges.push(el("span", { className: "badge badge-ok" }, "Mutation"));
      }

      const itemChildren = [
        el(
          "div",
          { className: "char-mutation-head" },
          el("strong", {}, mut.name),
          el("span", { className: "card-meta" }, ...badges)
        ),
        el("p", { className: "char-mutation-desc muted" }, mut.description),
      ];

      if (mut.resolved_table_summary) {
        itemChildren.push(
          el(
            "p",
            { className: "char-psh-note" },
            el("span", { className: "badge badge-gold" }, "Resolved Table"),
            ` ${mut.resolved_table_summary}`
          )
        );
      }

      const tableNode = renderTableDataElement(el, mut.table_data);
      if (tableNode) {
        itemChildren.push(tableNode);
      }

      list.append(el("li", { className: "char-mutation-item" }, ...itemChildren));
    }
  }

  return el("div", {}, el("h3", {}, heading), list);
}

function openRobotArchetypeModal(robot, trigger, ctx) {
  const { el, openDialog } = ctx;

  const statItems = [
    ["Category", robot.category || "—"],
    ["Armor Class", robot.armor_class !== null && robot.armor_class !== undefined ? String(robot.armor_class) : "N/A"],
    ["Hit Dice", robot.hit_dice !== null && robot.hit_dice !== undefined ? String(robot.hit_dice) : "Fixed / Special"],
    ["Hit Points", robot.hit_points !== null && robot.hit_points !== undefined ? String(robot.hit_points) : "Installation"],
    ["Energy Screen", robot.energy_screen_hp ? `${robot.energy_screen_hp} HP` : "None"],
    ["Dimensions", robot.dimensions || "—"],
  ];

  const statsList = el(
    "dl",
    { className: "stats" },
    ...statItems.map(([label, value]) =>
      el("div", {}, el("dt", {}, label), el("dd", {}, value))
    )
  );

  const specList = el(
    "ul",
    { className: "abilities" },
    el("li", {}, el("strong", {}, "Power Sources"), document.createTextNode(robot.power_sources || "—")),
    el("li", {}, el("strong", {}, "Sensors"), document.createTextNode(robot.sensors || "—")),
    el("li", {}, el("strong", {}, "Control"), document.createTextNode(robot.control || "—")),
    el("li", {}, el("strong", {}, "Movement"), document.createTextNode(robot.movement || "—"))
  );

  const content = el(
    "div",
    { className: "details" },
    statsList,
    el("h3", {}, "Technical Specifications"),
    specList,
    el("h3", {}, "Equipment & Armament"),
    el("p", { className: "description" }, robot.description || "")
  );

  openDialog({
    title: robot.name,
    subtitle: `${robot.category} Robotic Unit · 1978 1st Edition`,
    content,
    trigger,
  });
}

export async function mountWorkshop(container, ctx) {
  const { el, clearEl, apiJson } = ctx;

  const state = {
    activeTab: "mutants",
    lastCreature: null,
    lastRobot: null,
    robotSearch: "",
    robotCategory: "",
    plantSearch: "",
  };

  const hero = el(
    "section",
    { className: "module-hero" },
    el("p", { className: "eyebrow" }, "Gamma World · First Edition Workshop"),
    el("h1", {}, "Mutant Creature & Robot Workshop"),
    el(
      "p",
      { className: "module-intro" },
      "Generate 1–10 generation mutant animals, sentient plants, and humanoids using the 1978 PDF p.17 rules, design custom robotic units from the official Design Checklist, or browse all 44 vegetable mutations."
    )
  );

  const tabDefs = [
    { id: "mutants", label: "Mutant Creature & Plant Lab" },
    { id: "robots", label: "Robotic Unit Workshop" },
    { id: "plants", label: "Plant Mutations Reference" },
  ];

  const tabButtons = new Map();
  const subtabBar = el(
    "div",
    { className: "subtab-bar", role: "tablist", "aria-label": "Workshop sections" },
    ...tabDefs.map((tab) => {
      const btn = el(
        "button",
        {
          type: "button",
          role: "tab",
          className: "btn",
          onClick: () => {
            state.activeTab = tab.id;
            renderActiveTab();
          },
        },
        tab.label
      );
      tabButtons.set(tab.id, btn);
      return btn;
    })
  );

  const bodyHost = el("div", { className: "characters-body" });
  container.append(hero, subtabBar, bodyHost);

  function updateTabButtons() {
    for (const [id, btn] of tabButtons.entries()) {
      const active = id === state.activeTab;
      btn.setAttribute("aria-selected", String(active));
      btn.className = active ? "btn btn-primary" : "btn btn-secondary";
    }
  }

  /* ---------------- Sub-tab 1: Mutant Creature & Plant Lab ---------------- */
  function renderMutantLab(target) {
    const baseTypeSelect = el(
      "select",
      { id: "ws-base-type" },
      el("option", { value: "animal" }, "Mutated Animal"),
      el("option", { value: "plant" }, "Mutant / Sentient Plant"),
      el("option", { value: "humanoid" }, "Mutated Humanoid")
    );

    const genSelect = el(
      "select",
      { id: "ws-generations" },
      el("option", { value: "" }, "Random (1d10 · PDF p.17)"),
      ...Array.from({ length: 10 }, (_, idx) =>
        el("option", { value: String(idx + 1) }, `${idx + 1} Generation${idx === 0 ? "" : "s"}`)
      )
    );

    const speciesInput = el("input", {
      id: "ws-species",
      type: "text",
      placeholder: "Optional (e.g. Grizzly Bear, Pitcher Plant)",
      autocomplete: "off",
    });

    const seedInput = el("input", {
      id: "ws-seed",
      type: "number",
      placeholder: "Optional deterministic seed",
    });

    const errorHost = el("div", {
      className: "char-banner char-banner-error",
      hidden: true,
      role: "alert",
    });

    const resultHost = el("div", { className: "characters-body" });

    function paintCreatureResult(creature) {
      clearEl(resultHost);
      if (!creature) {
        return;
      }

      const badges = [
        el("span", { className: "badge badge-gold" }, `${creature.generations} Gen`),
        el("span", { className: "badge" }, creature.base_type.toUpperCase()),
        el(
          "span",
          { className: creature.sentient ? "badge badge-ok" : "badge" },
          creature.sentient ? "Sentient" : "Non-Sentient"
        ),
        el(
          "span",
          { className: creature.defect_count > 0 ? "badge badge-danger" : "badge" },
          `${creature.defect_count} Defect${creature.defect_count === 1 ? "" : "s"}`
        ),
      ];

      const stats = creature.stats || {};
      const statPairs = [
        ["HD", "Hit Dice", String(stats.hit_dice ?? "—")],
        ["HP", "Hit Points", String(stats.hit_points ?? "—")],
        ["AC", "Armor Class", String(stats.armor_class ?? "—")],
        ["MS", "Mental Strength", String(stats.mental_strength ?? "—")],
        ["IN", "Intelligence", String(stats.intelligence ?? "—")],
        ["MV", "Movement", String(stats.movement ?? "—")],
      ];

      const statGrid = el(
        "div",
        { className: "char-stat-grid" },
        ...statPairs.map(([abbr, label, val]) =>
          el(
            "div",
            { className: "char-stat-box", title: label },
            el("span", { className: "char-stat-abbr" }, abbr),
            el("strong", { className: "char-stat-val" }, val),
            el("span", { className: "char-stat-label" }, label)
          )
        )
      );

      const mutationColumns = [];
      if (creature.base_type === "plant") {
        mutationColumns.push(
          renderMutationGroup(el, "Plant / Vegetable Mutations", creature.plant_mutations)
        );
        mutationColumns.push(
          renderMutationGroup(el, "Mental Mutations", creature.mental_mutations)
        );
      } else {
        mutationColumns.push(
          renderMutationGroup(el, "Physical Mutations", creature.physical_mutations)
        );
        mutationColumns.push(
          renderMutationGroup(el, "Mental Mutations", creature.mental_mutations)
        );
      }

      const logList = el("ul", { className: "char-log-list" });
      for (const line of creature.generation_log || []) {
        logList.append(el("li", {}, line));
      }
      const logDrawer = el(
        "details",
        { className: "char-log-drawer" },
        el("summary", {}, `Generation Log (${(creature.generation_log || []).length} steps)`),
        logList
      );

      const viabilityBanner = creature.viability_note
        ? el(
            "p",
            {
              className: creature.viability_note.includes("Warning")
                ? "char-banner char-banner-error"
                : "char-psh-note",
            },
            creature.viability_note
          )
        : null;

      resultHost.append(
        el(
          "section",
          { className: "panel" },
          el(
            "div",
            { className: "char-sheet-header" },
            el(
              "div",
              {},
              el("h2", { className: "char-sheet-title" }, creature.name),
              el("p", { className: "muted" }, `Base stock: ${creature.base_species}`)
            ),
            el("div", { className: "card-meta" }, ...badges)
          ),
          statGrid,
          viabilityBanner,
          el("div", { className: "char-mutations-grid" }, ...mutationColumns),
          logDrawer
        ),
        el(
          "section",
          { className: "panel" },
          buildPortraitPromptBox(el, creature.portrait_prompt || "", creature.name)
        )
      );
    }

    async function handleGenerate(event) {
      event.preventDefault();
      errorHost.hidden = true;
      const payload = {
        base_type: baseTypeSelect.value,
      };
      if (genSelect.value) {
        payload.generations = Number(genSelect.value);
      }
      if (speciesInput.value.trim()) {
        payload.base_species = speciesInput.value.trim();
      }
      if (seedInput.value.trim() !== "") {
        payload.seed = Number(seedInput.value);
      }

      try {
        const creature = await apiJson("/api/workshop/mutant-creature", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        state.lastCreature = creature;
        paintCreatureResult(creature);
      } catch (err) {
        errorHost.hidden = false;
        errorHost.textContent = err.message;
      }
    }

    const form = el(
      "form",
      { className: "panel", onSubmit: handleGenerate },
      el("h2", {}, "1978 Mutant Generation Lab (PDF p. 17)"),
      el(
        "div",
        { className: "char-form-grid" },
        el(
          "div",
          { className: "char-field" },
          el("label", { for: "ws-base-type" }, "Base Organism Type"),
          baseTypeSelect
        ),
        el(
          "div",
          { className: "char-field" },
          el("label", { for: "ws-generations" }, "Generations (1–10)"),
          genSelect
        ),
        el(
          "div",
          { className: "char-field" },
          el("label", { for: "ws-species" }, "Base Species (Optional)"),
          speciesInput
        ),
        el(
          "div",
          { className: "char-field" },
          el("label", { for: "ws-seed" }, "Seed (Optional)"),
          seedInput
        )
      ),
      el(
        "div",
        { className: "char-form-actions" },
        el("button", { type: "submit", className: "btn btn-primary" }, "Generate Mutant Creature")
      )
    );

    target.append(form, errorHost, resultHost);
    if (state.lastCreature) {
      paintCreatureResult(state.lastCreature);
    }
  }

  /* ---------------- Sub-tab 2: Robotic Unit Workshop ---------------- */
  async function renderRobotsTab(target) {
    if (!cachedRobotsData) {
      target.append(el("p", { className: "muted" }, "Loading robotic archetypes and checklist…"));
      try {
        cachedRobotsData = await apiJson("/api/workshop/robots");
      } catch (err) {
        clearEl(target);
        target.append(
          el("div", { className: "char-banner char-banner-error" }, err.message)
        );
        return;
      }
      clearEl(target);
    }

    const checklist = cachedRobotsData.design_checklist || {};
    const powerSources = checklist.power_sources || { primary: [], auxiliary: [] };
    const sensorOptions = checklist.sensors || [];
    const controlOptions = checklist.control || [];
    const constructionOptions = checklist.construction || [];
    const securityData = cachedRobotsData.security_id_stages || {};
    const archetypes = cachedRobotsData.archetypes || [];
    const operationalModes = cachedRobotsData.operational_modes || [];

    // --- Custom Robot Designer ---
    const nameInput = el("input", {
      id: "ws-robot-name",
      type: "text",
      value: "MK-IV Perimeter Sentinel",
      required: true,
    });

    const powerSelect = el("select", { id: "ws-robot-power" });
    const primaryGroup = el("optgroup", { label: "Primary Power" });
    for (const p of powerSources.primary || []) {
      primaryGroup.append(el("option", { value: p.code }, `${p.code}: ${p.name}`));
    }
    const auxGroup = el("optgroup", { label: "Auxiliary Power" });
    for (const p of powerSources.auxiliary || []) {
      auxGroup.append(el("option", { value: p.code }, `${p.code}: ${p.name}`));
    }
    powerSelect.append(primaryGroup, auxGroup);

    const controlSelect = el("select", { id: "ws-robot-control" });
    for (const c of controlOptions) {
      controlSelect.append(el("option", { value: c.code }, `${c.code}: ${c.name}`));
    }

    const stageSelect = el("select", { id: "ws-robot-stage" });
    for (const st of securityData.stages || []) {
      stageSelect.append(
        el("option", { value: String(st.stage) }, `Stage ${st.roman} — ${st.authority}`)
      );
    }

    const kphInput = el("input", {
      id: "ws-robot-kph",
      type: "number",
      min: "0",
      max: "500",
      step: "1",
      value: "48",
    });

    const mTurnPreview = el(
      "span",
      { className: "badge badge-gold" },
      "134.4 m/turn (KPH × 2.8)"
    );

    kphInput.addEventListener("input", () => {
      const kph = Number(kphInput.value) || 0;
      const mpt = (kph * 2.8).toFixed(1);
      mTurnPreview.textContent = `${mpt} m/turn (KPH × 2.8)`;
    });

    const weaponsInput = el("input", {
      id: "ws-robot-weapons",
      type: "text",
      placeholder: "Comma-separated (e.g. Paralysis Rod, Laser Battery)",
    });

    const seedInput = el("input", {
      id: "ws-robot-seed",
      type: "number",
      placeholder: "Optional seed",
    });

    const sensorCheckboxes = sensorOptions.map((opt) => {
      const cb = el("input", {
        type: "checkbox",
        value: opt.code,
        checked: opt.code === "A" || opt.code === "B",
      });
      return {
        cb,
        label: el("label", { className: "char-checkbox-row" }, cb, `${opt.code}: ${opt.name}`),
      };
    });

    const constructionCheckboxes = constructionOptions.map((opt) => {
      const cb = el("input", {
        type: "checkbox",
        value: opt.code,
        checked: opt.code === "A" || opt.code === "B" || opt.code === "C",
      });
      return {
        cb,
        label: el("label", { className: "char-checkbox-row" }, cb, `${opt.code}: ${opt.name}`),
      };
    });

    const builderError = el("div", {
      className: "char-banner char-banner-error",
      hidden: true,
      role: "alert",
    });

    const robotResultHost = el("div", { className: "characters-body" });

    function paintBuiltRobot(robot) {
      clearEl(robotResultHost);
      if (!robot) {
        return;
      }
      const stats = robot.stats || {};
      const mv = robot.movement || {};
      const clearance = robot.security_clearance || {};

      const statPairs = [
        ["HD", "Hit Dice", String(stats.hit_dice ?? "—")],
        ["HP", "Hit Points", String(stats.hit_points ?? "—")],
        ["AC", "Armor Class", String(stats.armor_class ?? "—")],
        ["SCR", "Energy Screen", stats.energy_screen_hp ? `${stats.energy_screen_hp} HP` : "None"],
        ["1/4 HP", "Degradation Step", `${stats.quarter_hp_threshold ?? "—"} HP`],
        ["MOVE", `${mv.kph ?? 0} KPH`, `${mv.meters_per_turn ?? 0} m/turn`],
      ];

      const statGrid = el(
        "div",
        { className: "char-stat-grid" },
        ...statPairs.map(([abbr, label, val]) =>
          el(
            "div",
            { className: "char-stat-box", title: label },
            el("span", { className: "char-stat-abbr" }, abbr),
            el("strong", { className: "char-stat-val" }, val),
            el("span", { className: "char-stat-label" }, label)
          )
        )
      );

      const specList = el(
        "ul",
        { className: "abilities" },
        el(
          "li",
          {},
          el("strong", {}, "Power Source"),
          document.createTextNode(`${robot.power_source.code}: ${robot.power_source.name}`)
        ),
        el(
          "li",
          {},
          el("strong", {}, "Sensors"),
          document.createTextNode(robot.sensors.map((s) => `${s.code}: ${s.name}`).join(" · "))
        ),
        el(
          "li",
          {},
          el("strong", {}, "Control Mode"),
          document.createTextNode(`${robot.control_mode.code}: ${robot.control_mode.name}`)
        ),
        el(
          "li",
          {},
          el("strong", {}, "Construction"),
          document.createTextNode(
            robot.construction.map((c) => `${c.code}: ${c.name}`).join(" · ")
          )
        ),
        el(
          "li",
          {},
          el("strong", {}, "Security Clearance"),
          document.createTextNode(
            `Stage ${clearance.roman || clearance.stage} (${clearance.authority || ""}) · ${clearance.color_key_hint || ""}`
          )
        ),
        el(
          "li",
          {},
          el("strong", {}, "Armament"),
          document.createTextNode(
            robot.weapons && robot.weapons.length > 0 ? robot.weapons.join(", ") : "Unarmed"
          )
        )
      );

      robotResultHost.append(
        el(
          "section",
          { className: "panel" },
          el(
            "div",
            { className: "char-sheet-header" },
            el(
              "div",
              {},
              el("h3", { className: "char-sheet-title" }, robot.name),
              el("p", { className: "muted" }, stats.degradation_rule || "")
            ),
            el(
              "div",
              { className: "card-meta" },
              el("span", { className: "badge badge-gold" }, robot.classification),
              el("span", { className: "badge" }, `Stage ${clearance.roman || clearance.stage} I.D.`)
            )
          ),
          statGrid,
          specList
        ),
        el(
          "section",
          { className: "panel" },
          buildPortraitPromptBox(el, robot.portrait_prompt || "", robot.name)
        )
      );
    }

    async function handleBuildRobot(event) {
      event.preventDefault();
      builderError.hidden = true;
      const selectedSensors = sensorCheckboxes.filter((x) => x.cb.checked).map((x) => x.cb.value);
      const selectedConstruction = constructionCheckboxes
        .filter((x) => x.cb.checked)
        .map((x) => x.cb.value);
      const weaponsList = weaponsInput.value
        .split(",")
        .map((w) => w.trim())
        .filter(Boolean);

      const payload = {
        name: nameInput.value.trim(),
        power_source: powerSelect.value,
        sensors: selectedSensors,
        control_mode: controlSelect.value,
        construction: selectedConstruction,
        movement_kph: Number(kphInput.value) || 0,
        weapons: weaponsList,
        security_stage: Number(stageSelect.value) || 1,
      };
      if (seedInput.value.trim() !== "") {
        payload.seed = Number(seedInput.value);
      }

      try {
        const built = await apiJson("/api/workshop/robots/build", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        state.lastRobot = built;
        paintBuiltRobot(built);
      } catch (err) {
        builderError.hidden = false;
        builderError.textContent = err.message;
      }
    }

    const designerForm = el(
      "form",
      { className: "panel", onSubmit: handleBuildRobot },
      el("h2", {}, "Custom Robotic Unit Designer (1978 Design Checklist)"),
      el("p", { className: "muted" }, checklist.damage_and_armor_rules || ""),
      el(
        "div",
        { className: "char-form-grid" },
        el("div", { className: "char-field" }, el("label", { for: "ws-robot-name" }, "Unit Name"), nameInput),
        el("div", { className: "char-field" }, el("label", { for: "ws-robot-power" }, "Power Source"), powerSelect),
        el("div", { className: "char-field" }, el("label", { for: "ws-robot-control" }, "Control Mode"), controlSelect),
        el("div", { className: "char-field" }, el("label", { for: "ws-robot-stage" }, "Security I.D. Stage"), stageSelect),
        el(
          "div",
          { className: "char-field" },
          el("label", { for: "ws-robot-kph" }, "Movement Speed (KPH)"),
          kphInput,
          mTurnPreview
        ),
        el("div", { className: "char-field" }, el("label", { for: "ws-robot-weapons" }, "Weapons (Optional)"), weaponsInput),
        el("div", { className: "char-field" }, el("label", { for: "ws-robot-seed" }, "Seed (Optional)"), seedInput)
      ),
      el(
        "div",
        { className: "char-mutations-grid" },
        el("div", {}, el("h3", {}, "Sensors (A–G)"), el("div", { className: "char-slot-list" }, ...sensorCheckboxes.map((x) => x.label))),
        el("div", {}, el("h3", {}, "Construction (A–E)"), el("div", { className: "char-slot-list" }, ...constructionCheckboxes.map((x) => x.label)))
      ),
      el(
        "div",
        { className: "char-form-actions" },
        el("button", { type: "submit", className: "btn btn-primary" }, "Build Custom Robot")
      )
    );

    // --- 18 Classic Robotic Archetypes Browser ---
    const searchInput = el("input", {
      id: "ws-robot-search",
      type: "search",
      placeholder: "Search 18 robotic archetypes…",
      value: state.robotSearch,
    });

    const categories = Array.from(new Set(archetypes.map((r) => r.category))).sort((a, b) =>
      a.localeCompare(b)
    );
    const categorySelect = el(
      "select",
      { id: "ws-robot-category" },
      el("option", { value: "" }, "All categories"),
      ...categories.map((cat) => el("option", { value: cat }, cat))
    );
    categorySelect.value = state.robotCategory;

    const archetypeCountEl = el("p", { className: "count", role: "status", "aria-live": "polite" });
    const archetypeGrid = el("div", { className: "grid", "aria-label": "Robotic archetypes" });

    function paintArchetypes() {
      const q = searchInput.value.trim().toLowerCase();
      const cat = categorySelect.value;
      state.robotSearch = searchInput.value;
      state.robotCategory = cat;

      const filtered = archetypes.filter((r) => {
        if (cat && r.category !== cat) return false;
        if (!q) return true;
        return (
          r.name.toLowerCase().includes(q) ||
          r.category.toLowerCase().includes(q) ||
          (r.description || "").toLowerCase().includes(q) ||
          (r.power_sources || "").toLowerCase().includes(q)
        );
      });

      clearEl(archetypeGrid);
      for (const robot of filtered) {
        const acText =
          robot.armor_class !== null && robot.armor_class !== undefined
            ? `AC ${robot.armor_class}`
            : "Installation";
        const hpText =
          robot.hit_points !== null && robot.hit_points !== undefined
            ? `${robot.hit_points} HP`
            : "Immobile";
        const card = el(
          "button",
          {
            type: "button",
            className: "card",
            onClick: (ev) => openRobotArchetypeModal(robot, ev.currentTarget, ctx),
          },
          el(
            "span",
            { className: "card-copy" },
            el("span", { className: "card-name" }, robot.name),
            el("span", { className: "card-species" }, `${robot.category} · ${robot.dimensions || ""}`),
            el(
              "span",
              { className: "card-meta" },
              el("span", { className: "badge" }, acText),
              el("span", { className: "badge badge-gold" }, hpText),
              robot.energy_screen_hp
                ? el("span", { className: "badge badge-ok" }, `Screen ${robot.energy_screen_hp}`)
                : null
            )
          )
        );
        archetypeGrid.append(card);
      }

      archetypeCountEl.textContent =
        filtered.length === archetypes.length
          ? `${archetypes.length} robotic archetypes`
          : `${filtered.length} of ${archetypes.length} archetypes`;
    }

    searchInput.addEventListener("input", paintArchetypes);
    categorySelect.addEventListener("change", paintArchetypes);

    const archetypeToolbar = el(
      "div",
      { className: "toolbar" },
      el(
        "div",
        { className: "toolbar-inner" },
        el(
          "div",
          { className: "toolbar-controls" },
          el(
            "div",
            { className: "field-inline field-search" },
            el("label", { for: "ws-robot-search" }, "Find"),
            searchInput
          ),
          el(
            "div",
            { className: "field-inline field-species" },
            el("label", { for: "ws-robot-category" }, "Category"),
            categorySelect
          )
        ),
        archetypeCountEl
      )
    );

    // --- 5-Stage I.D. Security Hierarchy & Color Keying ---
    const stageRows = (securityData.stages || []).map((st) =>
      el(
        "tr",
        {},
        el("td", {}, `Stage ${st.roman}`),
        el("td", {}, st.name),
        el("td", {}, st.authority)
      )
    );

    const colorRows = (securityData.common_color_keying || []).map((ck) =>
      el("tr", {}, el("td", {}, ck.color), el("td", {}, ck.department))
    );

    const modeList = el(
      "ul",
      { className: "abilities" },
      ...operationalModes.map((m) =>
        el("li", {}, el("strong", {}, m.name), document.createTextNode(m.description))
      )
    );

    const securityPanel = el(
      "section",
      { className: "panel" },
      el("h2", {}, "5-Stage I.D. Security Hierarchy & Operational Modes"),
      el("p", { className: "muted" }, securityData.rule || ""),
      el(
        "div",
        { className: "char-mutations-grid" },
        el(
          "div",
          {},
          el("h3", {}, "Security Clearance Stages"),
          el(
            "table",
            { className: "data-table" },
            el("thead", {}, el("tr", {}, el("th", {}, "Stage"), el("th", {}, "Title"), el("th", {}, "Authority"))),
            el("tbody", {}, ...stageRows)
          )
        ),
        el(
          "div",
          {},
          el("h3", {}, "Common Color Keying (7 Keys)"),
          el(
            "table",
            { className: "data-table" },
            el("thead", {}, el("tr", {}, el("th", {}, "Color"), el("th", {}, "Department"))),
            el("tbody", {}, ...colorRows)
          )
        )
      ),
      el("h3", {}, "Robotic Operational Modes"),
      modeList
    );

    target.append(
      designerForm,
      builderError,
      robotResultHost,
      el("section", {}, el("h2", {}, "Classic 1E Robotic Archetypes (18 Units)"), archetypeToolbar, archetypeGrid),
      securityPanel
    );

    paintArchetypes();
    if (state.lastRobot) {
      paintBuiltRobot(state.lastRobot);
    }
  }

  /* ---------------- Sub-tab 3: Plant Mutations Reference ---------------- */
  async function renderPlantMutationsTab(target) {
    if (!cachedPlantMutations) {
      target.append(el("p", { className: "muted" }, "Loading all 44 plant mutations…"));
      try {
        const res = await apiJson("/api/workshop/plant-mutations");
        cachedPlantMutations = res.mutations || [];
      } catch (err) {
        clearEl(target);
        target.append(el("div", { className: "char-banner char-banner-error" }, err.message));
        return;
      }
      clearEl(target);
    }

    const searchInput = el("input", {
      id: "ws-plant-search",
      type: "search",
      placeholder: "Filter by name, effect, berry color, or 'defect'…",
      value: state.plantSearch,
    });

    const countEl = el("p", { className: "count", role: "status", "aria-live": "polite" });
    const listHost = el("div", { className: "characters-body" });

    function paintPlantList() {
      const q = searchInput.value.trim().toLowerCase();
      state.plantSearch = searchInput.value;

      const filtered = cachedPlantMutations.filter((mut) => {
        if (!q) return true;
        if (
          mut.name.toLowerCase().includes(q) ||
          mut.description.toLowerCase().includes(q) ||
          mut.percentage.toLowerCase().includes(q) ||
          (mut.is_defect && "defect".includes(q))
        ) {
          return true;
        }
        return (mut.table_data || []).some((row) =>
          Object.values(row || {}).some((v) => String(v).toLowerCase().includes(q))
        );
      });

      clearEl(listHost);
      if (filtered.length === 0) {
        listHost.append(
          el("p", { className: "empty" }, "No plant mutations match your search.")
        );
      } else {
        for (const mut of filtered) {
          const tableNode = renderTableDataElement(el, mut.table_data);
          const numberBadge =
            mut.number !== null && mut.number !== undefined
              ? el("span", { className: "badge" }, `#${mut.number}`)
              : el("span", { className: "badge badge-gold" }, "Special");

          listHost.append(
            el(
              "article",
              { className: "panel" },
              el(
                "div",
                { className: "char-mutation-head" },
                el("h3", {}, mut.name),
                el(
                  "span",
                  { className: "card-meta" },
                  numberBadge,
                  el("span", { className: "badge badge-gold" }, mut.percentage),
                  mut.is_defect
                    ? el("span", { className: "badge badge-danger" }, "Defect")
                    : el("span", { className: "badge badge-ok" }, "Plant Mutation")
                )
              ),
              el("p", { className: "char-mutation-desc muted" }, mut.description),
              tableNode
            )
          );
        }
      }

      countEl.textContent =
        filtered.length === cachedPlantMutations.length
          ? `${cachedPlantMutations.length} plant mutations`
          : `${filtered.length} of ${cachedPlantMutations.length} plant mutations`;
    }

    searchInput.addEventListener("input", paintPlantList);

    const toolbar = el(
      "div",
      { className: "toolbar" },
      el(
        "div",
        { className: "toolbar-inner" },
        el(
          "div",
          { className: "toolbar-controls" },
          el(
            "div",
            { className: "field-inline field-search" },
            el("label", { for: "ws-plant-search" }, "Filter"),
            searchInput
          )
        ),
        countEl
      )
    );

    target.append(toolbar, listHost);
    paintPlantList();
  }

  async function renderActiveTab() {
    updateTabButtons();
    clearEl(bodyHost);
    if (state.activeTab === "mutants") {
      renderMutantLab(bodyHost);
    } else if (state.activeTab === "robots") {
      await renderRobotsTab(bodyHost);
    } else {
      await renderPlantMutationsTab(bodyHost);
    }
  }

  await renderActiveTab();
}

export const workshopModule = {
  title: "Workshop",
  mount: mountWorkshop,
};
