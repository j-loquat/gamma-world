/**
 * Gamma World v2 — Phase 4: Mutant Creature & Robot Workshop Module.
 * Strictly uses safe DOM creation (el / clearEl) — zero innerHTML.
 */

import { resolveCompanionPortraitUrl } from "/web/js/ui_shared.js?v=20";

let cachedRobotsData = null;
let cachedPlantMutations = null;
let activeWorkshopUnsubscribe = null;

function resolveArchetypeRobotImage(robot) {
  if (!robot) return "/assets/images/robots/companion-utility.webp";
  if (robot.image_url && robot.image_url !== "/assets/images/ui/web/workshop-hero.webp") {
    return robot.image_url;
  }
  const cat = String(robot.category || "").toLowerCase();
  const name = String(robot.name || "").toLowerCase();
  const combined = `${cat} ${name}`;
  if (
    combined.includes("security") ||
    combined.includes("military") ||
    combined.includes("borg") ||
    combined.includes("war") ||
    combined.includes("defense") ||
    combined.includes("attack") ||
    combined.includes("enforcer") ||
    combined.includes("death")
  ) {
    return "/assets/images/robots/companion-security.webp";
  }
  if (
    combined.includes("med") ||
    combined.includes("ecology") ||
    combined.includes("recon") ||
    combined.includes("scout") ||
    combined.includes("science") ||
    combined.includes("think") ||
    combined.includes("supervisory")
  ) {
    return "/assets/images/robots/companion-medical-recon.webp";
  }
  return resolveCompanionPortraitUrl({
    name: robot.name,
    classification: robot.category,
    chassis_type: robot.category,
  });
}

const STAGE_ROMAN = { 1: "I", 2: "II", 3: "III", 4: "IV", 5: "V" };

function formatStageRoman(stage) {
  const num = Number(stage);
  return STAGE_ROMAN[num] || String(stage || "I");
}

function formatAssignRobotError(err) {
  const raw = String(err?.message || "").trim();
  if (!raw) {
    return "Could not assign companion robot. Release or fight until your current companion is destroyed before assigning another.";
  }
  if (/already has an active companion/i.test(raw) && !/destroyed|released/i.test(raw)) {
    return `${raw} Release or fight until your current companion is destroyed before assigning another.`;
  }
  return raw;
}

function extractSavedHpLabel(item) {
  const srcStats = item?.source_data?.stats;
  if (srcStats && srcStats.hit_points !== undefined && srcStats.hit_points !== null) {
    return `${srcStats.hit_points} HP`;
  }
  if (item?.source_data?.hit_points !== undefined && item?.source_data?.hit_points !== null) {
    return `${item.source_data.hit_points} HP`;
  }
  const rawHd = String(item?.stats?.hit_dice || "");
  if (/hit\s*points?|hp/i.test(rawHd)) {
    return rawHd;
  }
  const hd = item?.combat_profile?.hit_dice ?? item?.stats?.hit_dice;
  return hd ? `${hd}d6` : "—";
}

function parseFixedHpNumber(rawVal) {
  if (typeof rawVal === "number" && Number.isFinite(rawVal) && rawVal > 0) {
    return Math.round(rawVal);
  }
  if (typeof rawVal === "string") {
    const m = rawVal.match(/(\d+)\s*(?:hit\s*points?|hp)/i);
    if (m) {
      const n = Number(m[1]);
      if (Number.isFinite(n) && n > 0) return n;
    }
  }
  return null;
}

function buildArchetypeTrackerPayload(robot) {
  const hasNumericHp = robot?.hit_points !== null && robot?.hit_points !== undefined && Number(robot.hit_points) > 0;
  const maxHp = hasNumericHp ? Math.max(1, Number(robot.hit_points)) : 100;
  const ac =
    robot?.armor_class !== null && robot?.armor_class !== undefined
      ? robot.armor_class
      : "1 (Bunker)";
  const hd =
    robot?.hit_dice !== null && robot?.hit_dice !== undefined
      ? String(robot.hit_dice)
      : hasNumericHp
        ? `${maxHp} HP`
        : "Installation";
  return {
    name: robot?.name || "Robotic Unit",
    sourceName: robot?.name || "Robotic Unit",
    ac,
    hd,
    max_hp: maxHp,
    current_hp: maxHp,
    energy_screen_hp: Math.max(0, Number(robot?.energy_screen_hp || 0)),
    notes: hasNumericHp
      ? `${robot?.category || "Classic"} Robotic Archetype`
      : "Immobile Installation — Referee may adjust structural HP",
  };
}

function buildMutantTrackerPayload(creature) {
  const stats = creature?.stats || {};
  const maxHp = Math.max(1, Number(stats.hit_points ?? 15));
  return {
    name: creature?.name || "Mutant Creature",
    sourceName: creature?.name || "Mutant Creature",
    ac: stats.armor_class ?? "—",
    hd: stats.hit_dice ?? "—",
    max_hp: maxHp,
    current_hp: maxHp,
    energy_screen_hp: 0,
    notes: `${creature?.generations || 1}-Gen ${creature?.base_species || creature?.base_type || "Mutant"}`,
  };
}

function buildCustomRobotTrackerPayload(robot) {
  const stats = robot?.stats || {};
  const maxHp = Math.max(1, Number(stats.hit_points ?? 25));
  return {
    name: robot?.name || "Custom Robot",
    sourceName: robot?.name || "Custom Robot",
    ac: stats.armor_class ?? "—",
    hd: stats.hit_dice ?? "—",
    max_hp: maxHp,
    current_hp: maxHp,
    energy_screen_hp: Math.max(0, Number(stats.energy_screen_hp || 0)),
    notes: robot?.classification || "Custom Robotic Unit",
  };
}

function buildSavedItemTrackerPayload(item) {
  const isRobot = item?.workshop_kind === "robot";
  const profile = item?.combat_profile || {};
  const stats = item?.stats || {};
  const srcStats = item?.source_data?.stats || {};
  const parsedHp =
    parseFixedHpNumber(srcStats.hit_points) ??
    parseFixedHpNumber(item?.source_data?.hit_points) ??
    parseFixedHpNumber(stats.hit_dice) ??
    (Number(profile.hit_dice) > 0 ? Math.max(1, Math.round(Number(profile.hit_dice) * 3.5)) : 20);
  const maxHp = Math.max(1, Number(parsedHp) || 20);
  const screenHp = Math.max(
    0,
    Number(
      item?.energy_screen_hp ??
        srcStats.energy_screen_hp ??
        item?.source_data?.energy_screen_hp ??
        0
    )
  );
  return {
    name: item?.name || (isRobot ? "Saved Robot" : "Saved Mutant"),
    sourceName: item?.name || (isRobot ? "Saved Robot" : "Saved Mutant"),
    ac: profile.armor_class ?? stats.armor_class ?? "—",
    hd: profile.hit_dice ?? stats.hit_dice ?? "—",
    max_hp: maxHp,
    current_hp: maxHp,
    energy_screen_hp: screenHp,
    notes: isRobot ? "Saved Custom Robot" : "Saved Custom Mutant",
  };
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

  return el(
    "div",
    { className: "char-prompt-output" },
    el("h3", {}, "Portrait Art Prompt (Bestiary Style)"),
    el("div", { className: "char-ai-actions" }, copyBtn),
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
  const { el, openDialog, apiJson } = ctx;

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

  const modalFeedback = el("p", {
    className: "char-ai-feedback muted",
    role: "status",
    "aria-live": "polite",
    hidden: true,
  });

  const activeChar = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;

  const fightBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-primary btn-chip",
      onClick: async (ev) => {
        const btn = ev.currentTarget;
        btn.disabled = true;
        modalFeedback.hidden = false;
        modalFeedback.textContent = "Saving robotic unit for Combat Arena…";
        try {
          const saved = await apiJson("/api/workshop/saved", {
            method: "POST",
            body: JSON.stringify({ kind: "robot", data: robot }),
          });
          if (typeof ctx.launchCombat === "function") {
            ctx.launchCombat({ creatureSlug: saved.slug });
          }
        } catch (err) {
          modalFeedback.textContent = err.message || "Failed to launch combat.";
          btn.disabled = false;
        }
      },
    },
    "Save & Fight in Arena"
  );

  const assignBtn =
    activeChar && activeChar.id
      ? el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary btn-chip",
            onClick: async (ev) => {
              const btn = ev.currentTarget;
              btn.disabled = true;
              modalFeedback.hidden = false;
              modalFeedback.setAttribute("role", "status");
              modalFeedback.className = "char-ai-feedback muted";
              modalFeedback.textContent = `Assigning ${robot.name} to ${activeChar.name}…`;
              try {
                const res = await apiJson("/api/workshop/assign-robot", {
                  method: "POST",
                  body: JSON.stringify({
                    char_id: activeChar.id,
                    robot_slug: robot.id,
                  }),
                });
                if (ctx.setActiveCharacter) {
                  await ctx.setActiveCharacter(activeChar.id);
                }
                if (ctx.refreshRoster) {
                  await ctx.refreshRoster();
                }
                const clearanceNote = res?.companion?.clearance?.summary
                  ? ` ${res.companion.clearance.summary}`
                  : "";
                modalFeedback.className = "char-ai-feedback ws-feedback-ok";
                modalFeedback.textContent = `Assigned ${res?.companion?.name || robot.name} to ${activeChar.name}.${clearanceNote}`;
              } catch (err) {
                modalFeedback.setAttribute("role", "alert");
                modalFeedback.className = "char-banner char-banner-error ws-assign-error";
                modalFeedback.textContent = formatAssignRobotError(err);
              } finally {
                btn.disabled = false;
              }
            },
          },
          `Assign to ${activeChar.name}`
        )
      : null;

  const addTrackerBtn =
    ctx.refereeMode && typeof ctx.onAddToTracker === "function"
      ? el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-chip",
            onClick: () => {
              ctx.onAddToTracker(buildArchetypeTrackerPayload(robot));
              if (typeof ctx.closeDialog === "function") {
                ctx.closeDialog();
              }
            },
          },
          "Add to Live HP Tracker"
        )
      : null;

  const robotPortrait = el("img", {
    className: "detail-image",
    src: resolveArchetypeRobotImage(robot),
    alt: robot.name,
    loading: "lazy",
  });

  const modalActions = ctx.refereeMode
    ? addTrackerBtn
      ? el("div", { className: "char-form-actions" }, addTrackerBtn)
      : null
    : el("div", { className: "char-form-actions" }, fightBtn, assignBtn);

  const content = el(
    "div",
    { className: "creature-detail-grid" },
    robotPortrait,
    el(
      "div",
      { className: "details" },
      statsList,
      modalActions,
      modalFeedback,
      el("h3", {}, "Technical Specifications"),
      specList,
      el("h3", {}, "Equipment & Armament"),
      el("p", { className: "description" }, robot.description || "")
    )
  );

  openDialog({
    title: robot.name,
    subtitle: `${robot.category} Robotic Unit · First Edition`,
    content,
    trigger,
  });
}

export async function mountWorkshop(container, ctx) {
  const { el, clearEl, apiJson } = ctx;

  if (typeof activeWorkshopUnsubscribe === "function") {
    activeWorkshopUnsubscribe();
    activeWorkshopUnsubscribe = null;
  }

  const state = {
    activeTab: "mutants",
    lastCreature: null,
    lastCreatureSavedSlug: null,
    lastRobot: null,
    lastRobotSavedSlug: null,
    robotSearch: "",
    robotCategory: "",
    plantSearch: "",
    savedFilter: "",
    savedItems: [],
  };

  const hero = ctx.embedded
    ? null
    : el(
        "section",
        { className: "module-hero" },
        el("p", { className: "eyebrow" }, "Gamma World · First Edition Workshop"),
        el("h1", {}, "Mutant Creature & Robot Workshop"),
        el(
          "p",
          { className: "module-intro" },
          "Generate 1–10 generation mutant animals, sentient plants, and humanoids using the official rulebook tables, design custom robotic units from the official Design Checklist, save creations, or browse all 44 vegetable mutations."
        )
      );

  const tabDefs = [
    { id: "mutants", label: "Mutant Creature & Plant Lab" },
    { id: "robots", label: "Robotic Unit Workshop" },
    { id: "plants", label: "Plant Mutations Reference" },
    { id: "saved", label: "Saved Creations" },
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
  if (hero) {
    container.append(hero);
  }
  container.append(subtabBar, bodyHost);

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

      const saveFeedbackEl = el("p", {
        className: "char-ai-feedback muted",
        role: "status",
        "aria-live": "polite",
        hidden: !state.lastCreatureSavedSlug,
      });
      if (state.lastCreatureSavedSlug) {
        saveFeedbackEl.textContent = `Saved to Workshop Creations (${state.lastCreatureSavedSlug}).`;
      }

      let savingCreature = false;

      async function ensureCreatureSaved() {
        if (state.lastCreatureSavedSlug) {
          return { slug: state.lastCreatureSavedSlug, name: creature.name };
        }
        const saved = await apiJson("/api/workshop/saved", {
          method: "POST",
          body: JSON.stringify({
            kind: "mutant_creature",
            data: creature,
          }),
        });
        state.lastCreatureSavedSlug = saved.slug;
        return saved;
      }

      const saveRosterBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-secondary",
          onClick: async () => {
            if (savingCreature) return;
            savingCreature = true;
            saveRosterBtn.disabled = true;
            if (saveFightBtn) saveFightBtn.disabled = true;
            saveFeedbackEl.hidden = false;
            saveFeedbackEl.className = "char-ai-feedback muted";
            saveFeedbackEl.textContent = "Saving mutant creature to Workshop Roster…";
            try {
              const saved = await ensureCreatureSaved();
              saveFeedbackEl.className = "char-ai-feedback ws-feedback-ok";
              saveFeedbackEl.textContent = `Saved "${saved.name}" to Workshop Creations (${saved.slug}).`;
              saveRosterBtn.textContent = "Saved to Workshop Roster ✓";
            } catch (err) {
              saveFeedbackEl.className = "char-ai-feedback dice-error";
              saveFeedbackEl.textContent = err.message || "Failed to save mutant creature.";
            } finally {
              savingCreature = false;
              saveRosterBtn.disabled = false;
              if (saveFightBtn) saveFightBtn.disabled = false;
            }
          },
        },
        state.lastCreatureSavedSlug ? "Saved to Workshop Roster ✓" : "Save to Workshop Roster"
      );

      const saveFightBtn = ctx.refereeMode
        ? null
        : el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              onClick: async () => {
                if (savingCreature) return;
                savingCreature = true;
                saveRosterBtn.disabled = true;
                saveFightBtn.disabled = true;
                saveFeedbackEl.hidden = false;
                saveFeedbackEl.className = "char-ai-feedback muted";
                saveFeedbackEl.textContent = "Preparing Combat Arena encounter…";
                try {
                  const saved = await ensureCreatureSaved();
                  if (typeof ctx.launchCombat === "function") {
                    ctx.launchCombat({ creatureSlug: saved.slug });
                  }
                } catch (err) {
                  saveFeedbackEl.className = "char-ai-feedback dice-error";
                  saveFeedbackEl.textContent = err.message || "Failed to save and launch combat.";
                  savingCreature = false;
                  saveRosterBtn.disabled = false;
                  saveFightBtn.disabled = false;
                }
              },
            },
            "Save & Fight in Arena"
          );

      const addCreatureToTrackerBtn =
        ctx.refereeMode && typeof ctx.onAddToTracker === "function"
          ? el(
              "button",
              {
                type: "button",
                className: "btn btn-primary",
                onClick: () => {
                  ctx.onAddToTracker(buildMutantTrackerPayload(creature));
                  saveFeedbackEl.hidden = false;
                  saveFeedbackEl.className = "char-ai-feedback ws-feedback-ok";
                  saveFeedbackEl.textContent = `Added "${creature.name}" to Live HP Tracker.`;
                },
              },
              "Add to Live HP Tracker"
            )
          : null;

      const creatureActionRow = el(
        "div",
        { className: "char-form-actions ws-result-actions" },
        saveRosterBtn,
        ctx.refereeMode ? addCreatureToTrackerBtn : saveFightBtn
      );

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
          creatureActionRow,
          saveFeedbackEl,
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
        state.lastCreatureSavedSlug = null;
        paintCreatureResult(creature);
      } catch (err) {
        errorHost.hidden = false;
        errorHost.textContent = err.message;
      }
    }

    const form = el(
      "form",
      { className: "panel", onSubmit: handleGenerate },
      el("h2", {}, "Mutant Generation Lab"),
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

      const robotFeedbackEl = el("p", {
        className: "char-ai-feedback muted",
        role: "status",
        "aria-live": "polite",
        hidden: !state.lastRobotSavedSlug,
      });
      if (state.lastRobotSavedSlug) {
        robotFeedbackEl.textContent = `Saved to Workshop Creations (${state.lastRobotSavedSlug}).`;
      }

      let robotBusy = false;

      async function ensureRobotSaved() {
        if (state.lastRobotSavedSlug) {
          return { slug: state.lastRobotSavedSlug, name: robot.name };
        }
        const saved = await apiJson("/api/workshop/saved", {
          method: "POST",
          body: JSON.stringify({
            kind: "robot",
            data: robot,
          }),
        });
        state.lastRobotSavedSlug = saved.slug;
        return saved;
      }

      const activeChar = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;

      const saveRobotBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-secondary",
          onClick: async () => {
            if (robotBusy) return;
            robotBusy = true;
            saveRobotBtn.disabled = true;
            if (fightRobotBtn) fightRobotBtn.disabled = true;
            if (assignRobotBtn) assignRobotBtn.disabled = true;
            robotFeedbackEl.hidden = false;
            robotFeedbackEl.className = "char-ai-feedback muted";
            robotFeedbackEl.textContent = "Saving robotic unit to Workshop Roster…";
            try {
              const saved = await ensureRobotSaved();
              robotFeedbackEl.className = "char-ai-feedback ws-feedback-ok";
              robotFeedbackEl.textContent = `Saved "${saved.name}" to Workshop Creations (${saved.slug}).`;
              saveRobotBtn.textContent = "Saved to Roster ✓";
            } catch (err) {
              robotFeedbackEl.className = "char-ai-feedback dice-error";
              robotFeedbackEl.textContent = err.message || "Failed to save robot.";
            } finally {
              robotBusy = false;
              saveRobotBtn.disabled = false;
              if (fightRobotBtn) fightRobotBtn.disabled = false;
              if (assignRobotBtn) assignRobotBtn.disabled = !(activeChar && activeChar.id);
            }
          },
        },
        state.lastRobotSavedSlug ? "Saved to Roster ✓" : "Save Robot to Roster"
      );

      const fightRobotBtn = ctx.refereeMode
        ? null
        : el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              onClick: async () => {
                if (robotBusy) return;
                robotBusy = true;
                saveRobotBtn.disabled = true;
                fightRobotBtn.disabled = true;
                if (assignRobotBtn) assignRobotBtn.disabled = true;
                robotFeedbackEl.hidden = false;
                robotFeedbackEl.className = "char-ai-feedback muted";
                robotFeedbackEl.textContent = "Preparing Combat Arena encounter…";
                try {
                  const saved = await ensureRobotSaved();
                  if (typeof ctx.launchCombat === "function") {
                    ctx.launchCombat({ creatureSlug: saved.slug });
                  }
                } catch (err) {
                  robotFeedbackEl.className = "char-ai-feedback dice-error";
                  robotFeedbackEl.textContent = err.message || "Failed to launch Combat Arena.";
                  robotBusy = false;
                  saveRobotBtn.disabled = false;
                  fightRobotBtn.disabled = false;
                  if (assignRobotBtn) assignRobotBtn.disabled = !(activeChar && activeChar.id);
                }
              },
            },
            "Save & Fight in Arena"
          );

      const assignRobotBtn = ctx.refereeMode
        ? null
        : el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary",
              disabled: !(activeChar && activeChar.id),
              title:
                activeChar && activeChar.id
                  ? `Assign this robotic unit as a companion to ${activeChar.name}.`
                  : "Select an Active Explorer in the header to assign this robot.",
              onClick: async () => {
                const currentChar = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
                if (!currentChar || !currentChar.id || robotBusy) return;
                robotBusy = true;
                saveRobotBtn.disabled = true;
                if (fightRobotBtn) fightRobotBtn.disabled = true;
                assignRobotBtn.disabled = true;
                robotFeedbackEl.hidden = false;
                robotFeedbackEl.setAttribute("role", "status");
                robotFeedbackEl.className = "char-ai-feedback muted";
                robotFeedbackEl.textContent = `Assigning ${robot.name} to ${currentChar.name}…`;
                try {
                  const bodyPayload = state.lastRobotSavedSlug
                    ? { char_id: currentChar.id, robot_slug: state.lastRobotSavedSlug }
                    : { char_id: currentChar.id, robot_data: robot };
                  const res = await apiJson("/api/workshop/assign-robot", {
                    method: "POST",
                    body: JSON.stringify(bodyPayload),
                  });
                  if (ctx.setActiveCharacter) {
                    await ctx.setActiveCharacter(currentChar.id);
                  }
                  if (ctx.refreshRoster) {
                    await ctx.refreshRoster();
                  }
                  const clearanceNote = res?.companion?.clearance?.summary
                    ? ` ${res.companion.clearance.summary}`
                    : "";
                  robotFeedbackEl.className = "char-ai-feedback ws-feedback-ok";
                  robotFeedbackEl.textContent = `Assigned "${res?.companion?.name || robot.name}" to ${currentChar.name}.${clearanceNote}`;
                } catch (err) {
                  robotFeedbackEl.setAttribute("role", "alert");
                  robotFeedbackEl.className = "char-banner char-banner-error ws-assign-error";
                  robotFeedbackEl.textContent = formatAssignRobotError(err);
                } finally {
                  robotBusy = false;
                  saveRobotBtn.disabled = false;
                  if (fightRobotBtn) fightRobotBtn.disabled = false;
                  const nowChar = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
                  assignRobotBtn.disabled = !(nowChar && nowChar.id);
                }
              },
            },
            activeChar && activeChar.id
              ? `Assign to ${activeChar.name}`
              : "Assign to Active Explorer"
          );

      const addRobotToTrackerBtn =
        ctx.refereeMode && typeof ctx.onAddToTracker === "function"
          ? el(
              "button",
              {
                type: "button",
                className: "btn btn-primary",
                onClick: () => {
                  ctx.onAddToTracker(buildCustomRobotTrackerPayload(robot));
                  robotFeedbackEl.hidden = false;
                  robotFeedbackEl.className = "char-ai-feedback ws-feedback-ok";
                  robotFeedbackEl.textContent = `Added "${robot.name}" to Live HP Tracker.`;
                },
              },
              "Add to Live HP Tracker"
            )
          : null;

      const robotActionRow = ctx.refereeMode
        ? el(
            "div",
            { className: "char-form-actions ws-result-actions" },
            saveRobotBtn,
            addRobotToTrackerBtn
          )
        : el(
            "div",
            { className: "char-form-actions ws-result-actions" },
            saveRobotBtn,
            fightRobotBtn,
            assignRobotBtn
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
          robotActionRow,
          robotFeedbackEl,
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
        state.lastRobotSavedSlug = null;
        paintBuiltRobot(built);
      } catch (err) {
        builderError.hidden = false;
        builderError.textContent = err.message;
      }
    }

    const designerForm = el(
      "form",
      { className: "panel", onSubmit: handleBuildRobot },
      el("h2", {}, "Custom Robotic Unit Designer"),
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
      const activeChar = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
      for (const robot of filtered) {
        const acText =
          robot.armor_class !== null && robot.armor_class !== undefined
            ? `AC ${robot.armor_class}`
            : "Installation";
        const hpText =
          robot.hit_points !== null && robot.hit_points !== undefined
            ? `${robot.hit_points} HP`
            : "Immobile";

        const cardNote = el("p", {
          className: "ws-card-note muted",
          role: "status",
          hidden: true,
        });

        const mainBtn = el(
          "button",
          {
            type: "button",
            className: "ws-archetype-main",
            onClick: (ev) => openRobotArchetypeModal(robot, ev.currentTarget, ctx),
          },
          el("img", {
            src: resolveArchetypeRobotImage(robot),
            alt: robot.name,
            loading: "lazy",
          }),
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

        const buildFightBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-chip",
            onClick: async (ev) => {
              const btn = ev.currentTarget;
              btn.disabled = true;
              try {
                const saved = await apiJson("/api/workshop/saved", {
                  method: "POST",
                  body: JSON.stringify({ kind: "robot", data: robot }),
                });
                if (typeof ctx.launchCombat === "function") {
                  ctx.launchCombat({ creatureSlug: saved.slug });
                }
              } catch (err) {
                cardNote.hidden = false;
                cardNote.className = "ws-card-note dice-error";
                cardNote.textContent = err.message || "Launch failed.";
                btn.disabled = false;
              }
            },
          },
          "Build & Fight"
        );

        const assignBtn =
          activeChar && activeChar.id
            ? el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary btn-chip",
                  title: `Assign ${robot.name} to ${activeChar.name}`,
                  onClick: async (ev) => {
                    const btn = ev.currentTarget;
                    btn.disabled = true;
                    cardNote.hidden = false;
                    cardNote.setAttribute("role", "status");
                    cardNote.className = "ws-card-note muted";
                    cardNote.textContent = `Assigning to ${activeChar.name}…`;
                    try {
                      await apiJson("/api/workshop/assign-robot", {
                        method: "POST",
                        body: JSON.stringify({
                          char_id: activeChar.id,
                          robot_slug: robot.id,
                        }),
                      });
                      if (ctx.setActiveCharacter) {
                        await ctx.setActiveCharacter(activeChar.id);
                      }
                      if (ctx.refreshRoster) {
                        await ctx.refreshRoster();
                      }
                      cardNote.hidden = false;
                      cardNote.className = "ws-card-note ws-feedback-ok";
                      cardNote.textContent = `Assigned to ${activeChar.name}.`;
                    } catch (err) {
                      cardNote.hidden = false;
                      cardNote.setAttribute("role", "alert");
                      cardNote.className = "ws-card-note ws-card-note-error";
                      cardNote.textContent = formatAssignRobotError(err);
                    } finally {
                      btn.disabled = false;
                    }
                  },
                },
                "Assign to Explorer"
              )
            : null;

        const addArchetypeTrackerBtn =
          ctx.refereeMode && typeof ctx.onAddToTracker === "function"
            ? el(
                "button",
                {
                  type: "button",
                  className: "btn btn-primary btn-chip",
                  onClick: () => {
                    ctx.onAddToTracker(buildArchetypeTrackerPayload(robot));
                    cardNote.hidden = false;
                    cardNote.setAttribute("role", "status");
                    cardNote.className = "ws-card-note ws-feedback-ok";
                    cardNote.textContent = "Added to Live HP Tracker.";
                  },
                },
                "Add to Live HP Tracker"
              )
            : null;

        const cardActionsRow = ctx.refereeMode
          ? addArchetypeTrackerBtn
            ? el("div", { className: "ws-card-actions" }, addArchetypeTrackerBtn)
            : null
          : el("div", { className: "ws-card-actions" }, buildFightBtn, assignBtn);

        const card = el(
          "article",
          { className: "card ws-archetype-card" },
          mainBtn,
          cardActionsRow,
          cardNote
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

  /* ---------------- Sub-tab 4: Saved Creations ---------------- */
  async function renderSavedCreationsTab(target) {
    const filterSelect = el(
      "select",
      { id: "ws-saved-filter" },
      el("option", { value: "" }, "All Saved Creations"),
      el("option", { value: "mutant_creature" }, "Mutant Creatures"),
      el("option", { value: "robot" }, "Robotic Units")
    );
    filterSelect.value = state.savedFilter;

    const countEl = el("p", { className: "count", role: "status", "aria-live": "polite" });
    const statusBanner = el("div", {
      className: "char-banner",
      role: "status",
      hidden: true,
    });
    const listHost = el("div", { className: "ws-saved-host" });

    async function loadSavedItems() {
      clearEl(listHost);
      listHost.append(el("p", { className: "muted" }, "Loading saved Workshop creations…"));
      try {
        const res = await apiJson("/api/workshop/saved");
        state.savedItems = Array.isArray(res?.items) ? res.items : [];
        paintSavedList();
      } catch (err) {
        clearEl(listHost);
        listHost.append(
          el("div", { className: "char-banner char-banner-error" }, err.message || "Failed to load saved creations.")
        );
      }
    }

    function paintSavedList() {
      state.savedFilter = filterSelect.value;
      const items = state.savedFilter
        ? state.savedItems.filter((it) => it.workshop_kind === state.savedFilter)
        : state.savedItems;

      countEl.textContent =
        state.savedFilter
          ? `${items.length} of ${state.savedItems.length} saved creations`
          : `${state.savedItems.length} saved creation${state.savedItems.length === 1 ? "" : "s"}`;

      clearEl(listHost);
      if (items.length === 0) {
        listHost.append(
          el(
            "section",
            { className: "panel" },
            el("h2", {}, "No Saved Creations Yet"),
            el(
              "p",
              { className: "muted" },
              state.savedItems.length === 0
                ? ctx.refereeMode
                  ? "Generate a mutant creature or design a robotic unit, then click Save to Workshop Roster to store it here."
                  : "Generate a mutant creature or design a robotic unit, then click Save to Workshop Roster or Save & Fight in Arena to store it here."
                : "No saved creations match the current filter."
            ),
            el(
              "div",
              { className: "char-form-actions" },
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-primary",
                  onClick: () => {
                    state.activeTab = "mutants";
                    renderActiveTab();
                  },
                },
                "Open Mutant Lab"
              ),
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary",
                  onClick: () => {
                    state.activeTab = "robots";
                    renderActiveTab();
                  },
                },
                "Open Robot Workshop"
              )
            )
          )
        );
        return;
      }

      const activeChar = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
      const grid = el("div", { className: "ws-saved-grid" });

      for (const item of items) {
        const isRobot = item.workshop_kind === "robot";
        const profile = item.combat_profile || {};
        const stats = item.stats || {};
        const acVal = profile.armor_class ?? stats.armor_class ?? "—";
        const hdVal = profile.hit_dice ?? stats.hit_dice ?? "—";
        const hpLabel = extractSavedHpLabel(item);

        const statBadges = [
          el("span", { className: "badge badge-gold" }, `AC ${acVal}`),
          el("span", { className: "badge" }, `HD ${hdVal}`),
          el("span", { className: "badge" }, hpLabel),
        ];

        if (isRobot) {
          statBadges.push(
            el(
              "span",
              { className: "badge badge-ok" },
              `Stage ${formatStageRoman(item.security_stage || 1)} I.D.`
            )
          );
          if (Number(item.energy_screen_hp || 0) > 0) {
            statBadges.push(
              el("span", { className: "badge badge-barrier" }, `Screen ${item.energy_screen_hp} HP`)
            );
          }
        } else if (profile.mental_strength !== undefined && profile.mental_strength !== null) {
          statBadges.push(el("span", { className: "badge" }, `MS ${profile.mental_strength}`));
        }

        let summaryLabel = "";
        let summaryText = "";
        if (isRobot) {
          const weapons =
            Array.isArray(item.source_data?.weapons) && item.source_data.weapons.length > 0
              ? item.source_data.weapons
              : (profile.attacks || []).map((a) => a.name).filter(Boolean);
          summaryLabel = "Armament: ";
          summaryText = weapons.length > 0 ? weapons.join(", ") : "Standard Manipulator";
        } else {
          const mutNames = (item.special_abilities || []).map((ab) => ab.name).filter(Boolean);
          summaryLabel = "Mutations: ";
          if (mutNames.length === 0) {
            summaryText = "None recorded";
          } else if (mutNames.length <= 4) {
            summaryText = mutNames.join(", ");
          } else {
            summaryText = `${mutNames.slice(0, 4).join(", ")} (+${mutNames.length - 4} more)`;
          }
        }

        const cardFeedback = el("p", {
          className: "ws-card-note muted",
          role: "status",
          hidden: true,
        });

        const fightBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-chip",
            onClick: () => {
              if (typeof ctx.launchCombat === "function") {
                ctx.launchCombat({ creatureSlug: item.slug });
              }
            },
          },
          "Fight in Combat Arena"
        );

        const assignBtn =
          isRobot && activeChar && activeChar.id
            ? el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary btn-chip",
                  onClick: async (ev) => {
                    const btn = ev.currentTarget;
                    btn.disabled = true;
                    cardFeedback.hidden = false;
                    cardFeedback.setAttribute("role", "status");
                    cardFeedback.className = "ws-card-note muted";
                    cardFeedback.textContent = `Assigning to ${activeChar.name}…`;
                    try {
                      const res = await apiJson("/api/workshop/assign-robot", {
                        method: "POST",
                        body: JSON.stringify({
                          char_id: activeChar.id,
                          robot_slug: item.slug,
                        }),
                      });
                      if (ctx.setActiveCharacter) {
                        await ctx.setActiveCharacter(activeChar.id);
                      }
                      if (ctx.refreshRoster) {
                        await ctx.refreshRoster();
                      }
                      const clearanceSummary = res?.companion?.clearance?.summary
                        ? ` ${res.companion.clearance.summary}`
                        : "";
                      cardFeedback.className = "ws-card-note ws-feedback-ok";
                      cardFeedback.textContent = `Assigned to ${activeChar.name}.${clearanceSummary}`;
                    } catch (err) {
                      cardFeedback.setAttribute("role", "alert");
                      cardFeedback.className = "ws-card-note ws-card-note-error";
                      cardFeedback.textContent = formatAssignRobotError(err);
                    } finally {
                      btn.disabled = false;
                    }
                  },
                },
                "Assign to Explorer"
              )
            : null;

        const deleteBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-danger btn-chip",
            onClick: async (ev) => {
              const btn = ev.currentTarget;
              btn.disabled = true;
              try {
                await apiJson(`/api/workshop/saved/${encodeURIComponent(item.slug)}`, {
                  method: "DELETE",
                });
                statusBanner.hidden = false;
                statusBanner.className = "char-banner char-banner-ok";
                statusBanner.textContent = `Deleted "${item.name}" from Saved Creations.`;
                await loadSavedItems();
              } catch (err) {
                cardFeedback.hidden = false;
                cardFeedback.className = "ws-card-note dice-error";
                cardFeedback.textContent = err.message || "Delete failed.";
                btn.disabled = false;
              }
            },
          },
          "Delete"
        );

        const thumbNode = item.image_url
          ? el("img", {
              className: "ws-saved-thumb",
              src: item.image_url,
              alt: item.name,
              loading: "lazy",
              onError: (ev) => {
                ev.currentTarget.hidden = true;
              },
            })
          : null;

        const addSavedTrackerBtn =
          ctx.refereeMode && typeof ctx.onAddToTracker === "function"
            ? el(
                "button",
                {
                  type: "button",
                  className: "btn btn-primary btn-chip",
                  onClick: () => {
                    ctx.onAddToTracker(buildSavedItemTrackerPayload(item));
                    cardFeedback.hidden = false;
                    cardFeedback.setAttribute("role", "status");
                    cardFeedback.className = "ws-card-note ws-feedback-ok";
                    cardFeedback.textContent = "Added to Live HP Tracker.";
                  },
                },
                "Add to Live HP Tracker"
              )
            : null;

        const savedActionsRow = ctx.refereeMode
          ? el("div", { className: "ws-saved-actions" }, addSavedTrackerBtn, deleteBtn)
          : el("div", { className: "ws-saved-actions" }, fightBtn, assignBtn, deleteBtn);

        grid.append(
          el(
            "article",
            { className: "panel ws-saved-card" },
            el(
              "div",
              { className: "ws-saved-head" },
              thumbNode,
              el(
                "div",
                { className: "ws-saved-title-wrap" },
                el(
                  "div",
                  { className: "ws-saved-title-row" },
                  el("h3", { className: "ws-saved-title" }, item.name),
                  el(
                    "span",
                    { className: isRobot ? "badge badge-barrier" : "badge badge-gold" },
                    isRobot ? "Robot" : "Mutant"
                  )
                ),
                el(
                  "p",
                  { className: "muted ws-saved-sub" },
                  `${item.base_species || (isRobot ? "Robotic Unit" : "Mutant Creature")} · ${item.slug}`
                )
              )
            ),
            el("div", { className: "ws-saved-stats" }, ...statBadges),
            el(
              "p",
              { className: "ws-saved-summary muted" },
              el("strong", {}, summaryLabel),
              summaryText
            ),
            savedActionsRow,
            cardFeedback
          )
        );
      }

      listHost.append(grid);
    }

    filterSelect.addEventListener("change", paintSavedList);

    const refreshBtn = el(
      "button",
      {
        type: "button",
        className: "btn btn-secondary btn-chip",
        onClick: loadSavedItems,
      },
      "Refresh"
    );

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
            { className: "field-inline field-species" },
            el("label", { for: "ws-saved-filter" }, "Type"),
            filterSelect
          ),
          refreshBtn
        ),
        countEl
      )
    );

    target.append(toolbar, statusBanner, listHost);
    await loadSavedItems();
  }

  async function renderActiveTab() {
    updateTabButtons();
    clearEl(bodyHost);
    if (state.activeTab === "mutants") {
      renderMutantLab(bodyHost);
    } else if (state.activeTab === "robots") {
      await renderRobotsTab(bodyHost);
    } else if (state.activeTab === "saved") {
      await renderSavedCreationsTab(bodyHost);
    } else {
      await renderPlantMutationsTab(bodyHost);
    }
  }

  let lastKnownActiveCharId = ctx.getActiveCharacter
    ? (ctx.getActiveCharacter()?.id || null)
    : null;

  if (ctx.onActiveCharacterChange) {
    activeWorkshopUnsubscribe = ctx.onActiveCharacterChange((sheet) => {
      const nextId = sheet && sheet.id ? sheet.id : null;
      if (nextId !== lastKnownActiveCharId) {
        lastKnownActiveCharId = nextId;
        if (state.activeTab === "saved" || state.activeTab === "robots") {
          renderActiveTab();
        }
      }
    });
  }

  await renderActiveTab();
}

export const workshopModule = {
  title: "Workshop",
  mount: mountWorkshop,
  unmount() {
    if (typeof activeWorkshopUnsubscribe === "function") {
      activeWorkshopUnsubscribe();
      activeWorkshopUnsubscribe = null;
    }
  },
};
