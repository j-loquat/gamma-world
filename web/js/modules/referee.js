let cachedReference = null;

function formatSigned(value) {
  const num = Number(value || 0);
  if (num > 0) {
    return `+${num}`;
  }
  return String(num);
}

function makePill(el, label, value) {
  return el(
    "span",
    { className: "char-mod-pill" },
    el("span", { className: "char-mod-label" }, label),
    el("strong", { className: "char-mod-val" }, String(value))
  );
}

function makeNumberOptions(el, min, max, defaultValue) {
  const opts = [];
  for (let i = min; i <= max; i += 1) {
    opts.push(
      el(
        "option",
        { value: String(i), selected: i === defaultValue },
        String(i)
      )
    );
  }
  return opts;
}

function renderEncounterResult(host, data, ctx) {
  const { el, clearEl } = ctx;
  clearEl(host);

  const headerBadges = el(
    "div",
    { className: "card-meta" },
    el("span", { className: "badge badge-gold" }, `d20 Roll: ${data.roll}`),
    el("span", { className: "badge" }, data.terrain_label),
    el("span", { className: "badge" }, data.encounter_type)
  );

  host.append(
    el("h3", {}, data.name),
    headerBadges
  );

  if (data.note) {
    host.append(el("p", { className: "muted" }, data.note));
  }

  if (data.creature && data.encounter_roll) {
    const c = data.creature;
    const roll = data.encounter_roll;

    const image = el("img", {
      className: "detail-image",
      src: c.image || c.image_url,
      alt: c.name,
    });

    const statsList = el(
      "dl",
      { className: "stats" },
      el("div", {}, el("dt", {}, "Armor Class"), el("dd", {}, c.stats.armor_class)),
      el("div", {}, el("dt", {}, "Movement"), el("dd", {}, c.stats.movement)),
      el("div", {}, el("dt", {}, "Hit Dice / HP"), el("dd", {}, c.stats.hit_dice)),
      el("div", {}, el("dt", {}, "Appearing"), el("dd", {}, c.stats.number_appearing))
    );

    const hpTypeLabel = roll.is_fixed_hp ? "fixed HP" : "rolled d6/HD";
    const summaryLine = el(
      "p",
      { className: "encounter-summary" },
      `Appearing: ${roll.count} ${c.name} · Total HP: ${roll.total_hp} (${hpTypeLabel})`
    );

    const pillList = el("ul", { className: "encounter-list" });
    for (const ind of roll.individuals) {
      const detail = roll.is_fixed_hp ? "fixed" : `[${ind.rolls.join(", ")}]`;
      pillList.append(
        el(
          "li",
          { className: "encounter-pill", title: detail },
          `#${ind.index}: `,
          el("strong", {}, `${ind.hp} HP`)
        )
      );
    }

    const encounterBoxChildren = [summaryLine, pillList];
    if (c.slug && typeof ctx.launchCombat === "function") {
      encounterBoxChildren.push(
        el(
          "div",
          { className: "encounter-actions", style: "margin-top: 12px;" },
          el(
            "button",
            {
              type: "button",
              className: "btn btn-combat-launch",
              onClick: () =>
                ctx.launchCombat({
                  creatureSlug: c.slug,
                  wild: Boolean(roll.wild),
                  individuals: Array.isArray(roll.individuals) ? roll.individuals : null,
                }),
            },
            "Fight in Combat Arena"
          )
        )
      );
    }

    const details = el(
      "div",
      { className: "details" },
      el("p", { className: "card-species" }, c.base_species),
      statsList,
      el("div", { className: "encounter-box" }, ...encounterBoxChildren),
      el("p", { className: "description" }, c.description)
    );

    host.append(el("div", { className: "creature-detail-grid" }, image, details));
    return;
  }

  if (data.alliance) {
    host.append(buildAllianceDetailBlock(data.alliance, el));
    return;
  }

  if (data.robot && data.robot.archetype) {
    const arch = data.robot.archetype;
    const mode = data.robot.operational_mode;
    const statsList = el(
      "dl",
      { className: "stats" },
      el("div", {}, el("dt", {}, "Category"), el("dd", {}, arch.category || "Robot")),
      el("div", {}, el("dt", {}, "Armor Class"), el("dd", {}, String(arch.armor_class ?? "—"))),
      el("div", {}, el("dt", {}, "Hit Points"), el("dd", {}, String(arch.hit_points ?? "—"))),
      el("div", {}, el("dt", {}, "Mode"), el("dd", {}, mode ? mode.name : "Standard"))
    );
    host.append(
      statsList,
      el("p", { className: "description" }, arch.description || "")
    );
    if (mode) {
      host.append(el("p", { className: "muted" }, `${mode.name}: ${mode.description}`));
    }
    return;
  }

  if (data.tribesmen) {
    host.append(
      el(
        "div",
        { className: "char-mod-grid" },
        makePill(el, "Band Size", data.tribesmen.count),
        makePill(el, "Composition", data.tribesmen.composition)
      )
    );
  }
}

function buildAllianceDetailBlock(alliance, el) {
  const aliasesText =
    alliance.aliases && alliance.aliases.length > 0
      ? `Also known as: ${alliance.aliases.join(", ")}`
      : "";

  return el(
    "div",
    { className: "encounter-box" },
    el("h4", {}, alliance.name),
    aliasesText ? el("p", { className: "muted" }, aliasesText) : null,
    el("p", {}, alliance.summary),
    el(
      "dl",
      { className: "stats" },
      el("div", {}, el("dt", {}, "Goals"), el("dd", {}, alliance.goals)),
      el("div", {}, el("dt", {}, "Locations"), el("dd", {}, alliance.headquarters_or_locations)),
      el("div", {}, el("dt", {}, "Secret Sign"), el("dd", {}, alliance.secret_sign)),
      el("div", {}, el("dt", {}, "Attitude"), el("dd", {}, alliance.attitude))
    ),
    el("p", { className: "muted" }, `Membership: ${alliance.membership}`)
  );
}

function mapCharacterTypeForReaction(characterType) {
  if (!characterType) return "PSH";
  const lower = String(characterType).toLowerCase();
  if (lower.includes("pure") || lower === "psh") return "PSH";
  if (lower.includes("animal")) return "Mutated Animal";
  return "Humanoid";
}

function clampStat(val, min = 3, max = 18) {
  const num = Number(val);
  if (Number.isNaN(num)) return min;
  return Math.max(min, Math.min(max, Math.round(num)));
}

function createRosterPickerBar(ctx, selectId, labelText, onCharacterApplied) {
  const { el, clearEl } = ctx;
  const selectEl = el("select", { id: selectId });
  const summaryHost = el("div", { className: "active-char-bar-stats" });

  function syncOptionsAndApply() {
    const roster = ctx.getRoster ? ctx.getRoster() : [];
    const active = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
    const activeId = active ? active.id : "";

    clearEl(selectEl);
    selectEl.append(el("option", { value: "" }, "Manual / No character"));
    for (const item of roster) {
      selectEl.append(
        el(
          "option",
          { value: item.id, selected: item.id === activeId },
          `${item.name} (${item.character_type})`
        )
      );
    }

    clearEl(summaryHost);
    if (active && active.attributes) {
      const a = active.attributes;
      summaryHost.append(
        el("span", { className: "badge badge-gold" }, active.name),
        el("span", { className: "muted" }, `HP ${active.current_hp}/${active.max_hp}`),
        el("span", { className: "muted" }, `AC ${active.armor_class}`),
        el(
          "span",
          { className: "muted" },
          `CH ${a.charisma} · DX ${a.dexterity} · CN ${a.constitution} · MS ${a.mental_strength}`
        )
      );
      if (onCharacterApplied) {
        onCharacterApplied(active);
      }
    } else {
      summaryHost.append(
        el("span", { className: "muted" }, "Pick a saved explorer to auto-fill stats and track outcomes.")
      );
      if (onCharacterApplied) {
        onCharacterApplied(null);
      }
    }
  }

  selectEl.addEventListener("change", () => {
    if (ctx.setActiveCharacter) {
      ctx.setActiveCharacter(selectEl.value);
    }
  });

  syncOptionsAndApply();
  const unsubscribe = ctx.onActiveCharacterChange
    ? ctx.onActiveCharacterChange(() => syncOptionsAndApply())
    : () => {};

  const bar = el(
    "div",
    { className: "active-char-bar" },
    el(
      "div",
      { className: "char-field", style: "margin: 0; flex: 1 1 220px; min-width: 0; max-width: 100%;" },
      el("label", { for: selectId }, labelText),
      selectEl
    ),
    summaryHost
  );

  return { bar, unsubscribe };
}

function buildEncountersTab(reference, ctx, registerCleanup) {
  const { el, clearEl, apiJson } = ctx;
  const wrapper = el("div", { className: "characters-body" });

  // 1. Wilderness Terrain Encounter Panel
  let selectedTerrain = reference.terrains[0]?.id || "clear";
  const terrainSelect = el(
    "select",
    { id: "ref-terrain-select" },
    ...reference.terrains.map((t) =>
      el("option", { value: t.id, selected: t.id === selectedTerrain }, t.label)
    )
  );
  terrainSelect.addEventListener("change", () => {
    selectedTerrain = terrainSelect.value;
  });

  const encounterResultHost = el("div", {
    className: "encounter-result",
    hidden: true,
    role: "status",
    "aria-live": "polite",
  });

  async function runTerrainRoll(terrainId) {
    selectedTerrain = terrainId;
    terrainSelect.value = terrainId;
    encounterResultHost.hidden = false;
    clearEl(encounterResultHost);
    encounterResultHost.append(el("p", { className: "muted" }, "Rolling wilderness encounter…"));
    try {
      const result = await apiJson("/api/referee/encounter", {
        method: "POST",
        body: JSON.stringify({ terrain: terrainId }),
      });
      renderEncounterResult(encounterResultHost, result, ctx);
    } catch (err) {
      clearEl(encounterResultHost);
      encounterResultHost.append(el("p", { className: "dice-error" }, err.message));
    }
  }

  const quickTerrainButtons = el(
    "div",
    { className: "char-form-actions" },
    ...reference.terrains.map((t) =>
      el(
        "button",
        {
          type: "button",
          className: "btn btn-chip",
          onClick: () => runTerrainRoll(t.id),
        },
        t.label
      )
    )
  );

  const terrainPanel = el(
    "section",
    { className: "panel" },
    el("h2", {}, "Wilderness Encounter Runner"),
    el(
      "p",
      { className: "muted" },
      "Select one of the seven Gamma World terrains to roll 1d20 on the Encounters Table."
    ),
    el(
      "div",
      { className: "char-form-grid" },
      el(
        "div",
        { className: "char-field" },
        el("label", { for: "ref-terrain-select" }, "Terrain"),
        terrainSelect
      )
    ),
    el(
      "div",
      { className: "char-form-actions" },
      el(
        "button",
        {
          type: "button",
          className: "btn btn-primary",
          onClick: () => runTerrainRoll(terrainSelect.value),
        },
        "Roll Encounter"
      )
    ),
    quickTerrainButtons,
    encounterResultHost
  );

  // 2. Inline Reaction Roll Widget
  const chSelect = el(
    "select",
    { id: "ref-reaction-ch" },
    ...makeNumberOptions(el, 3, 18, 12)
  );
  const pcTypeSelect = el(
    "select",
    { id: "ref-reaction-pc" },
    ...reference.character_types.map((t) => el("option", { value: t }, t))
  );
  const npcTypeSelect = el(
    "select",
    { id: "ref-reaction-npc" },
    ...reference.character_types.map((t) => el("option", { value: t }, t))
  );
  const offerSelect = el(
    "select",
    { id: "ref-reaction-offer" },
    el("option", { value: "-2" }, "-2 (Insulting / Taboo)"),
    el("option", { value: "-1" }, "-1 (Unfavorable)"),
    el("option", { value: "0", selected: true }, "0 (None)"),
    el("option", { value: "1" }, "+1 (Helpful Offer)"),
    el("option", { value: "2" }, "+2 (Generous Offer)")
  );

  const reactionResultHost = el("div", {
    className: "encounter-result",
    hidden: true,
    role: "status",
    "aria-live": "polite",
  });

  async function runReactionRoll() {
    reactionResultHost.hidden = false;
    clearEl(reactionResultHost);
    reactionResultHost.append(el("p", { className: "muted" }, "Rolling 2d6 reaction…"));
    try {
      const res = await apiJson("/api/referee/reaction", {
        method: "POST",
        body: JSON.stringify({
          charisma: Number(chSelect.value),
          pc_type: pcTypeSelect.value,
          npc_type: npcTypeSelect.value,
          offer_modifier: Number(offerSelect.value),
        }),
      });
      clearEl(reactionResultHost);
      const bannerClass = res.no_further_attempt
        ? "char-banner char-banner-error"
        : res.clamped_roll >= 9
          ? "char-banner char-banner-ok"
          : "char-banner";

      reactionResultHost.append(
        el("div", { className: bannerClass }, el("strong", {}, res.reaction)),
        el(
          "div",
          { className: "char-mod-grid" },
          makePill(el, "2d6 Roll", `${res.raw_roll} [${res.rolls.join(", ")}]`),
          makePill(el, "CH Mod", formatSigned(res.charisma_modifier)),
          makePill(el, "Inter-Type", formatSigned(res.inter_type_modifier)),
          makePill(el, "Offer", formatSigned(res.offer_modifier)),
          makePill(el, "Modified Total", `${res.modified_roll} (table ${res.clamped_roll})`)
        )
      );
      if (res.no_further_attempt) {
        reactionResultHost.append(
          el(
            "p",
            { className: "muted" },
            "No further attempt may be made to entice, hire, or otherwise interact with the being."
          )
        );
      }
    } catch (err) {
      clearEl(reactionResultHost);
      reactionResultHost.append(el("p", { className: "dice-error" }, err.message));
    }
  }

  const reactionCharPicker = createRosterPickerBar(
    ctx,
    "ref-reaction-roster-char",
    "Speaking Explorer (from Roster)",
    (sheet) => {
      const locked = Boolean(sheet && sheet.attributes);
      chSelect.disabled = locked;
      pcTypeSelect.disabled = locked;
      if (locked) {
        if (typeof sheet.attributes.charisma === "number") {
          chSelect.value = String(clampStat(sheet.attributes.charisma, 3, 18));
        }
        pcTypeSelect.value = mapCharacterTypeForReaction(sheet.character_type);
      }
    }
  );
  if (registerCleanup) {
    registerCleanup(reactionCharPicker.unsubscribe);
  }

  const reactionPanel = el(
    "section",
    { className: "panel" },
    el("h2", {}, "Reaction Roll"),
    el(
      "p",
      { className: "muted" },
      "Roll 2d6 plus Charisma and Inter-Type Charisma modifiers to determine NPC or creature attitude."
    ),
    reactionCharPicker.bar,
    el(
      "div",
      { className: "char-form-grid" },
      el("div", { className: "char-field" }, el("label", { for: "ref-reaction-ch" }, "Charisma (CH)"), chSelect),
      el("div", { className: "char-field" }, el("label", { for: "ref-reaction-pc" }, "PC Type"), pcTypeSelect),
      el("div", { className: "char-field" }, el("label", { for: "ref-reaction-npc" }, "NPC Type"), npcTypeSelect),
      el("div", { className: "char-field" }, el("label", { for: "ref-reaction-offer" }, "Offer Modifier"), offerSelect)
    ),
    el(
      "div",
      { className: "char-form-actions" },
      el(
        "button",
        {
          type: "button",
          className: "btn btn-primary",
          onClick: runReactionRoll,
        },
        "Roll Reaction (2d6)"
      )
    ),
    reactionResultHost
  );

  // 3. Inline 75% Cryptic Alliance Daily Check
  const allianceCheckHost = el("div", {
    className: "encounter-result",
    hidden: true,
    role: "status",
    "aria-live": "polite",
  });

  async function runAllianceCheck() {
    allianceCheckHost.hidden = false;
    clearEl(allianceCheckHost);
    allianceCheckHost.append(el("p", { className: "muted" }, "Checking 75% Cryptic Alliance encounter…"));
    try {
      const res = await apiJson("/api/referee/alliance-check", {
        method: "POST",
        body: JSON.stringify({}),
      });
      clearEl(allianceCheckHost);
      const badgeClass = res.encountered ? "badge badge-gold" : "badge";
      allianceCheckHost.append(
        el(
          "div",
          { className: "char-mod-grid" },
          makePill(el, "d100 Roll", res.roll),
          makePill(el, "Threshold", `<= ${res.chance_percent}%`),
          el("span", { className: badgeClass }, res.encountered ? "Alliance Encountered" : "No Alliance Contact")
        )
      );
      if (res.encountered && res.alliance) {
        allianceCheckHost.append(buildAllianceDetailBlock(res.alliance, el));
      } else {
        allianceCheckHost.append(
          el("p", { className: "muted" }, "No representatives of a Cryptic Alliance cross the party's path today.")
        );
      }
    } catch (err) {
      clearEl(allianceCheckHost);
      allianceCheckHost.append(el("p", { className: "dice-error" }, err.message));
    }
  }

  const allianceCheckPanel = el(
    "section",
    { className: "panel" },
    el("h2", {}, "Cryptic Alliance Proximity Check (75%/Day)"),
    el(
      "p",
      { className: "muted" },
      reference.alliance_encounter_chance?.rule ||
        "Parties near a Cryptic Alliance territory have a 75% chance per day of encountering representatives."
    ),
    el(
      "div",
      { className: "char-form-actions" },
      el(
        "button",
        {
          type: "button",
          className: "btn btn-secondary",
          onClick: runAllianceCheck,
        },
        "Roll 75% Alliance Check"
      )
    ),
    allianceCheckHost
  );

  wrapper.append(terrainPanel, reactionPanel, allianceCheckPanel);
  return wrapper;
}

function buildMatricesTab(reference, ctx, registerCleanup) {
  const { el, clearEl, apiJson } = ctx;
  const wrapper = el("div", { className: "characters-body" });

  // --- Physical Attack Matrix I & II ---
  let physMode = "matrix1";
  const wcSelect = el(
    "select",
    { id: "ref-phys-wc" },
    ...reference.weapon_classes.map((wc) =>
      el("option", { value: String(wc.class) }, `WC ${wc.class}: ${wc.description}`)
    )
  );
  const hdSelect = el(
    "select",
    { id: "ref-phys-hd" },
    ...reference.hit_dice_brackets.map((b) =>
      el("option", { value: b }, `HD ${b}`)
    )
  );
  const acSelect = el(
    "select",
    { id: "ref-phys-ac" },
    ...reference.armor_classes.map((ac) =>
      el(
        "option",
        { value: String(ac.class), selected: ac.class === 6 },
        `AC ${ac.class}: ${ac.description}`
      )
    )
  );
  const dxSelect = el(
    "select",
    { id: "ref-phys-dx" },
    ...makeNumberOptions(el, 3, 18, 10)
  );
  const fatigueInput = el("input", {
    id: "ref-phys-fatigue",
    type: "number",
    min: "0",
    max: "15",
    value: "0",
  });

  const wcField = el("div", { className: "char-field" }, el("label", { for: "ref-phys-wc" }, "Weapon Class (1-16)"), wcSelect);
  const dxField = el("div", { className: "char-field" }, el("label", { for: "ref-phys-dx" }, "Dexterity (DX)"), dxSelect);
  const fatigueField = el("div", { className: "char-field" }, el("label", { for: "ref-phys-fatigue" }, "Fatigue Penalty"), fatigueInput);
  const hdField = el("div", { className: "char-field", hidden: true }, el("label", { for: "ref-phys-hd" }, "Creature Hit Dice"), hdSelect);

  const m1Toggle = el("button", { type: "button", className: "btn btn-primary" }, "Matrix I (Armed)");
  const m2Toggle = el("button", { type: "button", className: "btn btn-secondary" }, "Matrix II (Unarmed Creature)");

  function setPhysMode(nextMode) {
    physMode = nextMode;
    const isM1 = nextMode === "matrix1";
    m1Toggle.className = isM1 ? "btn btn-primary" : "btn btn-secondary";
    m2Toggle.className = isM1 ? "btn btn-secondary" : "btn btn-primary";
    wcField.hidden = !isM1;
    dxField.hidden = !isM1;
    fatigueField.hidden = !isM1;
    hdField.hidden = isM1;
  }

  m1Toggle.addEventListener("click", () => setPhysMode("matrix1"));
  m2Toggle.addEventListener("click", () => setPhysMode("matrix2"));

  const physResultHost = el("div", {
    className: "encounter-result",
    hidden: true,
    role: "status",
    "aria-live": "polite",
  });

  async function runPhysicalAttack() {
    physResultHost.hidden = false;
    clearEl(physResultHost);
    physResultHost.append(el("p", { className: "muted" }, "Rolling physical attack…"));
    try {
      const payload =
        physMode === "matrix1"
          ? {
              mode: "matrix1",
              weapon_class: Number(wcSelect.value),
              target_ac: Number(acSelect.value),
              dx_score: Number(dxSelect.value),
              fatigue_penalty: Number(fatigueInput.value || 0),
            }
          : {
              mode: "matrix2",
              attacker_hd: hdSelect.value,
              target_ac: Number(acSelect.value),
            };
      const res = await apiJson("/api/referee/combat/physical", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      clearEl(physResultHost);

      if (res.can_attack === false) {
        physResultHost.append(
          el("div", { className: "char-banner char-banner-error" }, res.note)
        );
        return;
      }

      const bannerClass = res.hit
        ? "char-banner char-banner-ok"
        : "char-banner char-banner-error";
      const pills = [
        makePill(el, "Needed", `${res.needed_roll}+`),
        makePill(el, "Raw 1d20", res.raw_roll),
      ];
      if (physMode === "matrix1") {
        pills.push(makePill(el, "DX Mod", formatSigned(res.dx_modifier)));
        pills.push(makePill(el, "Modified Roll", res.modified_roll));
        if (res.fatigue_penalty > 0) {
          pills.push(makePill(el, "Effective WC", res.effective_weapon_class));
        }
      } else {
        pills.push(makePill(el, "HD Bracket", res.hd_bracket));
      }

      physResultHost.append(
        el("div", { className: bannerClass }, el("strong", {}, res.hit ? "HIT!" : "MISS")),
        el("div", { className: "char-mod-grid" }, ...pills)
      );
      if (res.note) {
        physResultHost.append(el("p", { className: "muted" }, res.note));
      }
    } catch (err) {
      clearEl(physResultHost);
      physResultHost.append(el("p", { className: "dice-error" }, err.message));
    }
  }

  const physPanel = el(
    "section",
    { className: "panel" },
    el("h2", {}, "Physical Attack Matrices (I & II)"),
    el("div", { className: "subtab-bar" }, m1Toggle, m2Toggle),
    el(
      "div",
      { className: "char-form-grid" },
      wcField,
      hdField,
      el("div", { className: "char-field" }, el("label", { for: "ref-phys-ac" }, "Target Armor Class"), acSelect),
      dxField,
      fatigueField
    ),
    el(
      "div",
      { className: "char-form-actions" },
      el("button", { type: "button", className: "btn btn-primary", onClick: runPhysicalAttack }, "Resolve Physical Attack")
    ),
    physResultHost
  );

  // --- Mental Attack Matrix ---
  const attMsSelect = el("select", { id: "ref-mental-att" }, ...makeNumberOptions(el, 3, 18, 12));
  const defMsSelect = el("select", { id: "ref-mental-def" }, ...makeNumberOptions(el, 3, 18, 10));
  const mentalResultHost = el("div", {
    className: "encounter-result",
    hidden: true,
    role: "status",
    "aria-live": "polite",
  });

  async function runMentalAttack() {
    mentalResultHost.hidden = false;
    clearEl(mentalResultHost);
    mentalResultHost.append(el("p", { className: "muted" }, "Resolving mental attack…"));
    try {
      const res = await apiJson("/api/referee/combat/mental", {
        method: "POST",
        body: JSON.stringify({
          attacker_ms: Number(attMsSelect.value),
          defender_ms: Number(defMsSelect.value),
        }),
      });
      clearEl(mentalResultHost);

      let verdict = res.hit ? "MENTAL ATTACK HITS!" : "MENTAL ATTACK FAILS";
      if (res.auto_hit) {
        verdict = "AUTOMATIC HIT (A)";
      } else if (res.no_effect) {
        verdict = "NO EFFECT (NE) — IMPOSSIBLE";
      }
      const bannerClass = res.hit
        ? "char-banner char-banner-ok"
        : "char-banner char-banner-error";

      const pills = [
        makePill(el, "Attacker MS", res.attacker_ms),
        makePill(el, "Defender MS", res.defender_ms),
        makePill(el, "Matrix Result", res.needed_roll),
      ];
      if (res.raw_roll !== null && res.raw_roll !== undefined) {
        pills.push(makePill(el, "1d20 Roll", res.raw_roll));
      }

      mentalResultHost.append(
        el("div", { className: bannerClass }, el("strong", {}, verdict)),
        el("div", { className: "char-mod-grid" }, ...pills),
        el("p", { className: "muted" }, res.note)
      );
    } catch (err) {
      clearEl(mentalResultHost);
      mentalResultHost.append(el("p", { className: "dice-error" }, err.message));
    }
  }

  const mentalPanel = el(
    "section",
    { className: "panel" },
    el("h2", {}, "Mental Attack Matrix"),
    el(
      "div",
      { className: "char-form-grid" },
      el("div", { className: "char-field" }, el("label", { for: "ref-mental-att" }, "Attacker Mental Strength (3-18)"), attMsSelect),
      el("div", { className: "char-field" }, el("label", { for: "ref-mental-def" }, "Defender Mental Strength (3-18)"), defMsSelect)
    ),
    el(
      "div",
      { className: "char-form-actions" },
      el("button", { type: "button", className: "btn btn-primary", onClick: runMentalAttack }, "Resolve Mental Attack")
    ),
    mentalResultHost
  );

  // --- Poison Matrix ---
  const poisonIntSelect = el("select", { id: "ref-poison-int" }, ...makeNumberOptions(el, 3, 18, 10));
  const poisonConSelect = el("select", { id: "ref-poison-con" }, ...makeNumberOptions(el, 3, 18, 12));
  const poisonResultHost = el("div", {
    className: "encounter-result",
    hidden: true,
    role: "status",
    "aria-live": "polite",
  });

  async function runPoisonCheck() {
    poisonResultHost.hidden = false;
    clearEl(poisonResultHost);
    poisonResultHost.append(el("p", { className: "muted" }, "Checking Poison Matrix…"));
    try {
      const res = await apiJson("/api/referee/hazard/poison", {
        method: "POST",
        body: JSON.stringify({
          intensity: Number(poisonIntSelect.value),
          constitution: Number(poisonConSelect.value),
        }),
      });
      clearEl(poisonResultHost);

      const bannerClass = res.is_death
        ? "char-banner char-banner-error"
        : res.outcome === "no_effect"
          ? "char-banner char-banner-ok"
          : "char-banner";

      const pills = [
        makePill(el, "Intensity", res.intensity),
        makePill(el, "Constitution", res.constitution),
        makePill(el, "Cell", res.result_code),
      ];
      if (res.damage_dice) {
        pills.push(makePill(el, "Damage", `${res.damage_total} HP (${res.damage_dice})`));
      }

      poisonResultHost.append(
        el("div", { className: bannerClass }, el("strong", {}, res.label)),
        el("div", { className: "char-mod-grid" }, ...pills),
        el("p", { className: "muted" }, res.note)
      );
      if (res.antidote_rule) {
        poisonResultHost.append(el("p", { className: "muted" }, `Antidote: ${res.antidote_rule}`));
      }
      const activeForPoison = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
      if (activeForPoison && activeForPoison.id) {
        const targetId = activeForPoison.id;
        const targetName = activeForPoison.name || "Explorer";
        const resolvedIntensity = clampStat(res.intensity ?? poisonIntSelect.value, 3, 18);
        const paralyticCheckId = `ref-poison-paralytic-${Date.now()}`;
        const paralyticCheck = el("input", {
          id: paralyticCheckId,
          type: "checkbox",
        });
        const confirmHost = el("div", {
          hidden: true,
          style: "margin-top: 10px;",
          role: "status",
          "aria-live": "polite",
        });

        const applyBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            onClick: async () => {
              applyBtn.disabled = true;
              paralyticCheck.disabled = true;
              confirmHost.hidden = false;
              clearEl(confirmHost);
              confirmHost.append(
                el("p", { className: "muted", style: "margin: 0;" }, `Applying Intensity ${resolvedIntensity} poison to ${targetName}…`)
              );
              try {
                const survRes = await apiJson("/api/expedition/survival/poison", {
                  method: "POST",
                  body: JSON.stringify({
                    char_id: targetId,
                    intensity: resolvedIntensity,
                    source: `Referee Poison Matrix (Intensity ${resolvedIntensity})`,
                    paralytic: Boolean(paralyticCheck.checked),
                    prebuilt_matrix_result: res,
                  }),
                });
                if (ctx.setActiveCharacter) {
                  await ctx.setActiveCharacter(targetId);
                }
                if (ctx.refreshRoster) {
                  await ctx.refreshRoster();
                }

                const updatedChar = survRes.character || null;
                const hpDisplay = updatedChar
                  ? `${updatedChar.current_hp}/${updatedChar.max_hp} HP`
                  : `${survRes.new_hp ?? "?"} HP`;
                const flavorText =
                  typeof survRes.flavor_line === "string" ? survRes.flavor_line.trim() : "";
                const summaryText =
                  typeof survRes.summary === "string" ? survRes.summary.trim() : "";
                const primaryLine = flavorText || summaryText || `Applied poison exposure to ${targetName}.`;
                const isHazardous =
                  Boolean(survRes.hazard_added) ||
                  survRes.outcome === "death_window" ||
                  survRes.outcome === "paralytic";

                const confirmPills = [
                  makePill(el, "Explorer", updatedChar?.name || targetName),
                  makePill(el, "Resulting HP", hpDisplay),
                  makePill(el, "Outcome", String(survRes.outcome || "resolved").replace(/_/g, " ")),
                ];
                if (Number(survRes.damage_taken || 0) > 0) {
                  confirmPills.push(makePill(el, "Damage Taken", `-${survRes.damage_taken} HP`));
                }
                if (survRes.hazard_added) {
                  const windowRounds =
                    survRes.antidote_window_rounds ?? survRes.hazard_added.rounds_remaining ?? 2;
                  const hazLabel =
                    survRes.hazard_added.kind === "paralytic_poison"
                      ? `Paralytic (${windowRounds} rds)`
                      : `Lethal Poison (${windowRounds}-rd Antidote Window)`;
                  confirmPills.push(makePill(el, "Hazard Added", hazLabel));
                }

                clearEl(confirmHost);
                confirmHost.append(
                  el(
                    "div",
                    {
                      className: isHazardous
                        ? "char-banner char-banner-error"
                        : "char-banner char-banner-ok",
                    },
                    el("strong", {}, primaryLine)
                  ),
                  el("div", { className: "char-mod-grid" }, ...confirmPills)
                );
                if (flavorText && summaryText && flavorText !== summaryText) {
                  confirmHost.append(
                    el("p", { className: "muted", style: "margin: 6px 0 0;" }, summaryText)
                  );
                }
                applyBtn.textContent = `Applied to ${updatedChar?.name || targetName}`;
              } catch (err) {
                applyBtn.disabled = false;
                paralyticCheck.disabled = false;
                clearEl(confirmHost);
                confirmHost.append(el("p", { className: "dice-error" }, err.message));
              }
            },
          },
          `Apply to Active Explorer (${targetName})`
        );

        poisonResultHost.append(
          el(
            "div",
            { className: "char-slot-card survival-hazard-card", style: "margin-top: 12px;" },
            el(
              "div",
              {
                className: "survival-actions",
                style: "display: flex; flex-wrap: wrap; align-items: center; gap: 12px;",
              },
              el(
                "label",
                {
                  className: "char-checkbox-row",
                  for: paralyticCheckId,
                  style: "margin: 0;",
                },
                paralyticCheck,
                "Paralytic poison"
              ),
              applyBtn
            ),
            confirmHost
          )
        );
      }
    } catch (err) {
      clearEl(poisonResultHost);
      poisonResultHost.append(el("p", { className: "dice-error" }, err.message));
    }
  }

  const poisonPanel = el(
    "section",
    { className: "panel" },
    el("h2", {}, "Poison Matrix"),
    el(
      "div",
      { className: "char-form-grid" },
      el("div", { className: "char-field" }, el("label", { for: "ref-poison-int" }, "Poison Intensity (3-18)"), poisonIntSelect),
      el("div", { className: "char-field" }, el("label", { for: "ref-poison-con" }, "Victim Constitution (3-18)"), poisonConSelect)
    ),
    el(
      "div",
      { className: "char-form-actions" },
      el("button", { type: "button", className: "btn btn-primary", onClick: runPoisonCheck }, "Resolve Poison")
    ),
    poisonResultHost
  );

  // --- Radiation Matrix ---
  const radIntSelect = el("select", { id: "ref-rad-int" }, ...makeNumberOptions(el, 3, 18, 8));
  const radConSelect = el("select", { id: "ref-rad-con" }, ...makeNumberOptions(el, 3, 18, 10));
  const radRollMutCheck = el("input", {
    id: "ref-rad-mut-check",
    type: "checkbox",
    checked: true,
  });
  const radResultHost = el("div", {
    className: "encounter-result",
    hidden: true,
    role: "status",
    "aria-live": "polite",
  });

  async function runRadiationCheck() {
    radResultHost.hidden = false;
    clearEl(radResultHost);
    radResultHost.append(el("p", { className: "muted" }, "Checking Radiation Matrix…"));
    try {
      const res = await apiJson("/api/referee/hazard/radiation", {
        method: "POST",
        body: JSON.stringify({
          intensity: Number(radIntSelect.value),
          constitution: Number(radConSelect.value),
          roll_mutation_on_m: radRollMutCheck.checked,
        }),
      });
      clearEl(radResultHost);

      const bannerClass =
        res.result_code === "D"
          ? "char-banner char-banner-error"
          : res.outcome === "no_effect"
            ? "char-banner char-banner-ok"
            : "char-banner";

      const pills = [
        makePill(el, "Intensity", res.intensity),
        makePill(el, "Constitution", res.constitution),
        makePill(el, "Cell", res.result_code),
      ];
      if (res.damage_dice) {
        pills.push(makePill(el, "Damage", `${res.damage_total} HP (${res.damage_dice})`));
      }
      if (res.death_check) {
        pills.push(
          makePill(
            el,
            "Survival d100",
            `${res.death_check.roll} (${res.death_check.result})`
          )
        );
      }

      radResultHost.append(
        el("div", { className: bannerClass }, el("strong", {}, res.label)),
        el("div", { className: "char-mod-grid" }, ...pills),
        el("p", { className: "muted" }, res.note)
      );

      const activeForRad = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
      const radTargetId = activeForRad ? activeForRad.id : null;
      const radTargetName = activeForRad ? activeForRad.name || "Explorer" : "";
      if (radTargetId) {
        const resolvedRadIntensity = clampStat(res.intensity ?? radIntSelect.value, 3, 18);
        const immediateCheckId = `ref-rad-immediate-${Date.now()}`;
        const immediateCheck = el("input", {
          id: immediateCheckId,
          type: "checkbox",
        });
        const radConfirmHost = el("div", {
          hidden: true,
          style: "margin-top: 10px;",
          role: "status",
          "aria-live": "polite",
        });

        const applyRadBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            onClick: async () => {
              applyRadBtn.disabled = true;
              immediateCheck.disabled = true;
              radConfirmHost.hidden = false;
              clearEl(radConfirmHost);
              radConfirmHost.append(
                el(
                  "p",
                  { className: "muted", style: "margin: 0;" },
                  `Applying Intensity ${resolvedRadIntensity} radiation to ${radTargetName}…`
                )
              );
              try {
                const survRes = await apiJson("/api/expedition/survival/radiation", {
                  method: "POST",
                  body: JSON.stringify({
                    char_id: radTargetId,
                    intensity: resolvedRadIntensity,
                    source: `Referee Radiation Matrix (Intensity ${resolvedRadIntensity})`,
                    immediate_manifest: Boolean(immediateCheck.checked),
                    prebuilt_matrix_result: res,
                  }),
                });
                if (ctx.setActiveCharacter) {
                  await ctx.setActiveCharacter(radTargetId);
                }
                if (ctx.refreshRoster) {
                  await ctx.refreshRoster();
                }

                const updatedChar = survRes.character || null;
                const hpDisplay = updatedChar
                  ? `${updatedChar.current_hp}/${updatedChar.max_hp} HP`
                  : `${survRes.new_hp ?? "?"} HP`;
                const flavorText =
                  typeof survRes.flavor_line === "string" ? survRes.flavor_line.trim() : "";
                const summaryText =
                  typeof survRes.summary === "string" ? survRes.summary.trim() : "";
                const primaryLine =
                  flavorText || summaryText || `Applied radiation exposure to ${radTargetName}.`;
                const isSevere =
                  survRes.outcome === "death" ||
                  survRes.outcome === "mutational_defect" ||
                  Boolean(survRes.is_death) ||
                  Boolean(survRes.radiation_fatal);

                const confirmPills = [
                  makePill(el, "Explorer", updatedChar?.name || radTargetName),
                  makePill(el, "Resulting HP", hpDisplay),
                  makePill(el, "Outcome", String(survRes.outcome || "resolved").replace(/_/g, " ")),
                ];
                if (Number(survRes.damage_taken || 0) > 0) {
                  confirmPills.push(makePill(el, "Damage Taken", `-${survRes.damage_taken} HP`));
                }
                if (survRes.mutation_manifested && survRes.mutation_manifested.name) {
                  confirmPills.push(
                    makePill(el, "Mutation Manifested", survRes.mutation_manifested.name)
                  );
                } else if (survRes.mutation_pending) {
                  const pendMut = survRes.mutation_pending.mutation || survRes.rolled_mutation || {};
                  const days = survRes.mutation_pending.days_remaining ?? 7;
                  confirmPills.push(
                    makePill(
                      el,
                      "Pending Mutation",
                      `${pendMut.name || "Mutation"} (${days}d timer)`
                    )
                  );
                } else if (survRes.rolled_mutation && survRes.rolled_mutation.name) {
                  confirmPills.push(makePill(el, "Mutation", survRes.rolled_mutation.name));
                }

                clearEl(radConfirmHost);
                radConfirmHost.append(
                  el(
                    "div",
                    {
                      className: isSevere
                        ? "char-banner char-banner-error"
                        : "char-banner char-banner-ok",
                    },
                    el("strong", {}, primaryLine)
                  ),
                  el("div", { className: "char-mod-grid" }, ...confirmPills)
                );
                if (flavorText && summaryText && flavorText !== summaryText) {
                  radConfirmHost.append(
                    el("p", { className: "muted", style: "margin: 6px 0 0;" }, summaryText)
                  );
                }

                const appliedMut =
                  survRes.mutation_manifested ||
                  survRes.mutation_pending?.mutation ||
                  survRes.rolled_mutation;
                if (appliedMut && appliedMut.name) {
                  radConfirmHost.append(
                    el(
                      "div",
                      { className: "encounter-box", style: "margin-top: 8px;" },
                      el(
                        "div",
                        { className: "char-mutation-head" },
                        el(
                          "strong",
                          {},
                          survRes.mutation_manifested
                            ? `Manifested: ${appliedMut.name}`
                            : `Pending (${survRes.mutation_pending?.days_remaining ?? 7}d): ${appliedMut.name}`
                        ),
                        el(
                          "span",
                          {
                            className: appliedMut.is_defect
                              ? "badge badge-danger"
                              : "badge badge-gold",
                          },
                          `${appliedMut.category || "mutation"}${appliedMut.is_defect ? " · defect" : ""}`
                        )
                      ),
                      appliedMut.description
                        ? el("p", { className: "char-mutation-desc" }, appliedMut.description)
                        : null
                    )
                  );
                }

                applyRadBtn.textContent = `Applied to ${updatedChar?.name || radTargetName}`;
              } catch (err) {
                applyRadBtn.disabled = false;
                immediateCheck.disabled = false;
                clearEl(radConfirmHost);
                radConfirmHost.append(el("p", { className: "dice-error" }, err.message));
              }
            },
          },
          `Apply to Active Explorer (${radTargetName})`
        );

        radResultHost.append(
          el(
            "div",
            { className: "char-slot-card survival-hazard-card", style: "margin-top: 12px;" },
            el(
              "div",
              {
                className: "survival-actions",
                style: "display: flex; flex-wrap: wrap; align-items: center; gap: 12px;",
              },
              el(
                "label",
                {
                  className: "char-checkbox-row",
                  for: immediateCheckId,
                  style: "margin: 0;",
                },
                immediateCheck,
                "Manifest mutation immediately (unchecked = 7-day 1978 timer)"
              ),
              applyRadBtn
            ),
            radConfirmHost
          )
        );
      }

      if (res.rolled_mutation) {
        const mut = res.rolled_mutation;
        const mutBox = el(
          "div",
          { className: "encounter-box" },
          el(
            "div",
            { className: "char-mutation-head" },
            el("strong", {}, `Rolled Mutation Preview: ${mut.name}`),
            el(
              "span",
              { className: mut.is_defect ? "badge badge-danger" : "badge badge-gold" },
              `${mut.category}${mut.is_defect ? " · defect" : ""}`
            )
          ),
          el("p", { className: "char-mutation-desc" }, mut.description || "")
        );
        radResultHost.append(mutBox);
      }
    } catch (err) {
      clearEl(radResultHost);
      radResultHost.append(el("p", { className: "dice-error" }, err.message));
    }
  }

  const radPanel = el(
    "section",
    { className: "panel" },
    el("h2", {}, "Radiation Matrix"),
    el(
      "div",
      { className: "char-form-grid" },
      el("div", { className: "char-field" }, el("label", { for: "ref-rad-int" }, "Radiation Intensity (3-18)"), radIntSelect),
      el("div", { className: "char-field" }, el("label", { for: "ref-rad-con" }, "Victim Constitution (3-18)"), radConSelect)
    ),
    el(
      "label",
      { className: "char-checkbox-row", for: "ref-rad-mut-check" },
      radRollMutCheck,
      "Auto-roll random mutation preview when M triggers"
    ),
    el(
      "div",
      { className: "char-form-actions" },
      el("button", { type: "button", className: "btn btn-primary", onClick: runRadiationCheck }, "Resolve Radiation")
    ),
    radResultHost
  );

  const matricesCharPicker = createRosterPickerBar(
    ctx,
    "ref-matrices-roster-char",
    "Active Explorer for Combat & Hazards",
    (sheet) => {
      const locked = Boolean(sheet && sheet.attributes);
      dxSelect.disabled = locked;
      attMsSelect.disabled = locked;
      poisonConSelect.disabled = locked;
      radConSelect.disabled = locked;
      if (!locked) return;
      const a = sheet.attributes;
      if (typeof a.dexterity === "number") dxSelect.value = String(clampStat(a.dexterity, 3, 18));
      if (typeof a.mental_strength === "number") attMsSelect.value = String(clampStat(a.mental_strength, 3, 18));
      if (typeof a.constitution === "number") {
        const cnStr = String(clampStat(a.constitution, 3, 18));
        poisonConSelect.value = cnStr;
        radConSelect.value = cnStr;
      }
    }
  );
  if (registerCleanup) {
    registerCleanup(matricesCharPicker.unsubscribe);
  }

  wrapper.append(matricesCharPicker.bar, physPanel, mentalPanel, poisonPanel, radPanel);
  return wrapper;
}

function allianceMatches(alliance, query) {
  if (!query) {
    return true;
  }
  const q = query.toLowerCase();
  const fields = [
    alliance.name,
    ...(alliance.aliases || []),
    alliance.summary,
    alliance.goals,
    alliance.membership,
    alliance.headquarters_or_locations,
    alliance.secret_sign,
    alliance.attitude,
  ];
  return fields.some((field) => String(field || "").toLowerCase().includes(q));
}

function buildAlliancesTab(reference, ctx) {
  const { el, clearEl, openDialog } = ctx;
  const alliances = reference.alliances || [];
  const wrapper = el("div", { className: "characters-body" });

  const searchInput = el("input", {
    id: "ref-alliance-search",
    type: "search",
    placeholder: "Search alliance name, goals, sign, or attitude…",
    autocomplete: "off",
  });

  const countEl = el("p", {
    className: "count",
    role: "status",
    "aria-live": "polite",
  });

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
          el("label", { for: "ref-alliance-search" }, "Filter"),
          searchInput
        )
      ),
      countEl
    )
  );

  const listHost = el("div", { className: "char-mutations-grid" });
  const emptyEl = el(
    "p",
    { className: "empty", hidden: true },
    "No Cryptic Alliances match your search."
  );

  function renderAlliances() {
    const query = searchInput.value.trim();
    const filtered = alliances.filter((a) => allianceMatches(a, query));
    clearEl(listHost);

    for (const alliance of filtered) {
      const aliasBadges = (alliance.aliases || []).map((alias) =>
        el("span", { className: "badge badge-gold" }, alias)
      );

      const card = el(
        "article",
        { className: "panel" },
        el("h3", {}, alliance.name),
        aliasBadges.length > 0 ? el("div", { className: "card-meta" }, ...aliasBadges) : null,
        el("p", {}, alliance.summary),
        el(
          "dl",
          { className: "stats" },
          el("div", {}, el("dt", {}, "Goals"), el("dd", {}, alliance.goals)),
          el("div", {}, el("dt", {}, "Locations"), el("dd", {}, alliance.headquarters_or_locations)),
          el("div", {}, el("dt", {}, "Secret Sign"), el("dd", {}, alliance.secret_sign)),
          el("div", {}, el("dt", {}, "Attitude"), el("dd", {}, alliance.attitude))
        ),
        el(
          "div",
          { className: "char-form-actions" },
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary",
              onClick: (event) =>
                openDialog({
                  title: alliance.name,
                  subtitle:
                    alliance.aliases && alliance.aliases.length > 0
                      ? `Cryptic Alliance · ${alliance.aliases.join(", ")}`
                      : "Cryptic Alliance Dossier",
                  content: buildAllianceDetailBlock(alliance, el),
                  trigger: event.currentTarget,
                }),
            },
            "Inspect Full Dossier"
          )
        )
      );

      listHost.append(card);
    }

    countEl.textContent =
      filtered.length === alliances.length
        ? `${alliances.length} Cryptic Alliances`
        : `${filtered.length} of ${alliances.length} Cryptic Alliances`;
    emptyEl.hidden = filtered.length > 0;
  }

  searchInput.addEventListener("input", renderAlliances);
  renderAlliances();

  wrapper.append(toolbar, listHost, emptyEl);
  return wrapper;
}

export async function mountReferee(container, ctx) {
  const { el, clearEl, apiJson } = ctx;

  const hero = el(
    "section",
    { className: "module-hero" },
    el("p", { className: "eyebrow" }, "Gamma World · First Edition Referee Screen"),
    el("h1", {}, "Referee Workbench"),
    el(
      "p",
      { className: "module-intro" },
      "Run wilderness encounters across all seven terrains, resolve physical, mental, poison, and radiation matrices, and consult the thirteen Cryptic Alliances."
    )
  );

  const statusBanner = el("p", { className: "muted" }, "Loading referee tables…");
  container.append(hero, statusBanner);

  if (!cachedReference) {
    try {
      cachedReference = await apiJson("/api/referee/reference");
    } catch (err) {
      clearEl(container);
      container.append(
        hero,
        el("div", { className: "char-banner char-banner-error" }, err.message)
      );
      return;
    }
  }

  statusBanner.remove();

  const tabs = [
    { id: "encounters", label: "Wilderness Encounter Runner" },
    { id: "matrices", label: "Combat & Hazard Matrices" },
    { id: "alliances", label: "Cryptic Alliances Dossier" },
  ];
  let activeTab = "encounters";

  const tabButtons = new Map();
  const tabBar = el("div", { className: "subtab-bar", role: "tablist" });
  const tabBody = el("div", { className: "characters-body" });

  let cleanups = [];
  function runCleanups() {
    for (const fn of cleanups) {
      try {
        fn();
      } catch {
        // ignore cleanup errors
      }
    }
    cleanups = [];
  }
  function registerCleanup(fn) {
    if (typeof fn === "function") cleanups.push(fn);
  }

  function renderActiveTab() {
    runCleanups();
    for (const [id, btn] of tabButtons.entries()) {
      const isActive = id === activeTab;
      btn.className = isActive ? "btn btn-primary" : "btn btn-secondary";
      btn.setAttribute("aria-selected", String(isActive));
    }
    clearEl(tabBody);
    if (activeTab === "encounters") {
      tabBody.append(buildEncountersTab(cachedReference, ctx, registerCleanup));
    } else if (activeTab === "matrices") {
      tabBody.append(buildMatricesTab(cachedReference, ctx, registerCleanup));
    } else {
      tabBody.append(buildAlliancesTab(cachedReference, ctx));
    }
  }

  refereeModule._cleanup = runCleanups;

  for (const tab of tabs) {
    const btn = el(
      "button",
      {
        type: "button",
        role: "tab",
        className: "btn btn-secondary",
        onClick: () => {
          activeTab = tab.id;
          renderActiveTab();
        },
      },
      tab.label
    );
    tabButtons.set(tab.id, btn);
    tabBar.append(btn);
  }

  container.append(tabBar, tabBody);
  renderActiveTab();
}

export const refereeModule = {
  title: "Referee Workbench",
  mount: mountReferee,
  unmount() {
    if (typeof this._cleanup === "function") {
      this._cleanup();
    }
  },
};
