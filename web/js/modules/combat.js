let cachedCreatures = null;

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

function computeWeaponFatiguePenalty(weapon, meleeRound, effectivePs) {
  if (!weapon || weapon.is_powered || !weapon.fatigue_key || meleeRound < 1) {
    return 0;
  }
  const startRound = WEAPON_FATIGUE_START_ROUND[weapon.fatigue_key];
  if (!startRound || meleeRound < startRound) {
    return 0;
  }
  const rawPenalty = meleeRound - startRound + 1;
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

function buildItemIcon(el, src, alt, className = "item-icon item-icon-sm") {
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
  };
}

function getInitials(name) {
  const words = String(name || "EX")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (words.length === 0) return "EX";
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return (words[0][0] + words[words.length - 1][0]).toUpperCase();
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

function buildForceFieldBar(el, currentHp, maxHp) {
  const safeCurrent = Math.max(0, Number(currentHp || 0));
  const safeMax = Math.max(safeCurrent, Number(maxHp || safeCurrent || 30));
  const pct = Math.max(0, Math.min(100, Math.round((safeCurrent / safeMax) * 100)));

  return el(
    "div",
    { className: "combat-barrier-block" },
    el(
      "div",
      { className: "combat-hp-header" },
      el("span", { className: "combat-barrier-label" }, "Force Field Barrier"),
      el("strong", { className: "combat-barrier-text" }, `${safeCurrent} HP`)
    ),
    el(
      "div",
      {
        className: "combat-hp-track combat-barrier-track",
        role: "progressbar",
        "aria-label": "Force Field barrier hit points",
        "aria-valuenow": String(safeCurrent),
        "aria-valuemin": "0",
        "aria-valuemax": String(safeMax),
      },
      el("div", {
        className: "combat-hp-fill combat-barrier-fill",
        style: `width: ${pct}%;`,
      })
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

function inferToneFromText(line) {
  const text = String(line || "");
  if (text.includes("RETREATS") || text.includes("HOLDS") || text.includes("morale")) {
    return "morale";
  }
  if (text.includes("Force Field") || text.includes("force field") || text.includes("barrier")) {
    return "barrier";
  }
  if (
    text.includes("Poison") ||
    text.includes("Radiation") ||
    text.includes("PARALYZED") ||
    text.includes("paralytic") ||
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
      selectedCreatureSlug: "",
      wild: false,
      active: false,
      autoCounterAttack: true,
      openingAmbushPending: false,
      outcome: null, // null | "victory" | "retreated" | "defeat"
      explorerDefeated: false,
      explorerParalyzed: false,
      paralysisTurnsRemaining: 0,
      stimDoseActive: false,
      forceFieldHp: 0,
      forceFieldMaxHp: 0,
      lastMentalBlastRound: null,
      initialExplorerHp: null,
      initialWeaponSnapshot: null,
      initialInventorySnapshot: null,
      initialArmorSnapshot: undefined,
      initialArmorClass: null,
      meleeRound: 1,
      exchangeSeq: 0,
      creature: null,
      profile: null,
      encounter: null,
      totalInitialCount: 0,
      initiative: null,
      monsters: [],
      targetIndex: null,
      explorer: cloneExplorerSheet(ctx.getActiveCharacter ? ctx.getActiveCharacter() : null),
      usableInventory: [],
      selectedWeaponId: null,
      selectedMutationName: "",
      abilitiesOpen: false,
      aftermath: null,
      log: [], // { roundLabel, tone, flavor, mechanics, text, exchangeId }
    };

    function explorerHasTotalCarapace() {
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

    function ensureSelectedMutation() {
      const mutations = state.explorer?.mental_mutations || [];
      if (mutations.length === 0) {
        state.selectedMutationName = "";
        return "";
      }
      const exists = mutations.some((m) => m.name === state.selectedMutationName);
      if (!exists) {
        state.selectedMutationName = mutations[0].name;
      }
      return state.selectedMutationName;
    }

    function getLivingMonsters() {
      return state.monsters.filter((m) => m.alive && m.current_hp > 0);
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
        "Choose an explorer from your roster (or fight in Manual mode), select any of the 48 Gamma World creatures above, and press Start Combat. You can also launch directly from the Bestiary or Referee Workbench."
      )
    );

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
    const actionBarEl = el("section", { className: "panel combat-action-bar" });
    const logPanelEl = el("section", { className: "panel combat-log-panel" });

    const arenaRegionEl = el(
      "div",
      { className: "combat-arena-region", hidden: true },
      bannerHostEl,
      lastExchangeEl,
      arenaGridEl,
      actionBarEl,
      logPanelEl
    );

    container.append(hero, setupBarEl, emptyStateEl, arenaRegionEl);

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

    function renderCreatureSelect() {
      clearEl(creatureSelectEl);
      for (const c of state.creatures) {
        creatureSelectEl.append(
          el(
            "option",
            { value: c.slug, selected: c.slug === state.selectedCreatureSlug },
            `${c.name} (AC ${c.stats.armor_class} · HD ${c.stats.hit_dice})`
          )
        );
      }
      if (state.selectedCreatureSlug) {
        creatureSelectEl.value = state.selectedCreatureSlug;
      }
    }

    /* --- Section renderers --- */
    function renderSetupState() {
      setupBarEl.classList.toggle("is-compact", state.active);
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
      arenaRegionEl.hidden = !state.active;
    }

    function renderBanner() {
      clearEl(bannerHostEl);
      if (!state.active) {
        return;
      }

      if (state.outcome === "victory" || state.outcome === "retreated") {
        const isVictory = state.outcome === "victory";
        const defeatedCount = state.monsters.filter((m) => !m.alive || m.current_hp <= 0).length;
        const heading = isVictory ? "Victory!" : "Monsters Retreated!";
        const summary = isVictory
          ? `All ${state.totalInitialCount} ${state.creature.name} defeated in ${state.meleeRound} round(s).`
          : `Remaining ${state.creature.name} broke morale and fled (${defeatedCount} defeated).`;

        const bannerChildren = [
          el(
            "div",
            { className: "combat-aftermath-header" },
            el(
              "div",
              {},
              el("p", { className: "eyebrow" }, isVictory ? "Encounter Cleared" : "Morale Broken"),
              el("h2", { className: "combat-aftermath-title" }, heading),
              el("p", { className: "muted" }, summary)
            ),
            el(
              "div",
              { className: "combat-aftermath-actions" },
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-primary",
                  disabled: state.busy || Boolean(state.aftermath),
                  onClick: handleClaimAftermath,
                },
                state.aftermath ? "Rewards Claimed" : "Claim XP, Save HP & Roll Salvage"
              )
            )
          ),
        ];

        if (state.aftermath) {
          const af = state.aftermath;
          const salvage = af.salvage;
          const rewardPills = el(
            "div",
            { className: "char-mod-grid combat-aftermath-pills" },
            makeStatPill(el, "1E XP Awarded", `+${af.xp_awarded} XP`),
            makeStatPill(el, "Defeated Foes", af.defeated_count),
            makeStatPill(
              el,
              "Explorer HP",
              af.saved
                ? `${state.explorer.current_hp}/${state.explorer.max_hp} (Saved)`
                : `${state.explorer.current_hp}/${state.explorer.max_hp} (Unsaved)`
            )
          );
          bannerChildren.push(rewardPills);

          if (salvage) {
            const matched = salvage.matched_item;
            const condLabel = salvage.condition ? salvage.condition.condition : "Unknown";
            const condPct = salvage.condition?.chance_of_functioning;
            const condText =
              condPct !== undefined && condPct !== null
                ? `Condition: ${condLabel} (${condPct}% works)`
                : `Condition: ${condLabel}`;
            const salvageTitle = matched
              ? `Unidentified Ancient Relic (Chart ${matched.chart || "A"})`
              : salvage.description;
            const salvageNote = matched
              ? `${condText} · Identity cloaked until examined in Artifact Lab`
              : condText;
            const openLabBtn = el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary btn-chip",
                onClick: () => {
                  if (typeof ctx.launchArtifactLab === "function") {
                    ctx.launchArtifactLab({
                      item: matched || null,
                      salvage,
                      condition: salvage.condition || null,
                      cloaked: Boolean(matched),
                      examinerCharId: state.explorer?.id || null,
                    });
                  } else {
                    window.location.hash = "#artifact-lab";
                  }
                },
              },
              matched ? "Examine in Artifact Lab →" : "Open Artifact Lab →"
            );
            bannerChildren.push(
              el(
                "div",
                { className: "combat-salvage-card" },
                el(
                  "div",
                  { className: "combat-salvage-copy" },
                  el("span", { className: "badge badge-gold" }, `Salvage · d100 = ${salvage.roll}`),
                  el("strong", {}, salvageTitle),
                  el("span", { className: "muted" }, salvageNote)
                ),
                openLabBtn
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
        const defeatActions = [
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
                  "Attacks are locked while fallen. Save wounds to the sheet, use a Medi-Kit to stabilize, or discard the encounter."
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
              "Attacks are locked while immobilized. Use Struggle Against Paralysis below to roll a CN recovery check each round while monsters press their attack. "
            ),
            el(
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
          )
        );
      }

      if (state.initiative) {
        const firstLabel =
          state.initiative.first_actor === "player"
            ? "Explorer Acts First"
            : "Monsters Act First";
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
              state.openingAmbushPending ? "Monsters Act First (Ambush Ready)" : firstLabel
            ),
            el("span", { className: "muted" }, state.initiative.note)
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
      const visibleItems = displaySource.slice(-3).reverse();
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

      lastExchangeEl.hidden = false;
      lastExchangeEl.append(
        el(
          "div",
          { className: "combat-exchange-head" },
          el("span", { className: "combat-exchange-eyebrow" }, "Last Exchange"),
          el("span", { className: "badge badge-gold" }, roundBadge),
          hiddenCount > 0
            ? el("span", { className: "muted combat-exchange-more" }, `+${hiddenCount} more in log below`)
            : null
        ),
        el("div", { className: "combat-exchange-list" }, ...itemNodes)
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
      const effectivePs = basePs + (state.stimDoseActive ? 3 : 0);
      const fatiguePenalty = computeWeaponFatiguePenalty(
        selectedWeapon,
        state.meleeRound,
        effectivePs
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

      const header = el(
        "div",
        { className: "combat-panel-header" },
        portraitNode,
        el(
          "div",
          { className: "combat-panel-title-wrap" },
          el("p", { className: "eyebrow" }, ex.character_type || "Explorer"),
          el("h2", { className: "combat-panel-title" }, ex.name || "Manual Explorer"),
          el(
            "div",
            { className: "combat-badges-row" },
            el("span", { className: "badge badge-gold" }, `AC ${ex.armor_class}`),
            el("span", { className: "badge" }, `Round ${state.meleeRound}`),
            ex.id
              ? el("span", { className: "badge" }, `XP ${ex.xp || 0}`)
              : el("span", { className: "badge" }, "Manual")
          )
        )
      );

      /* Active Combat Status Badges */
      const statusBadges = [];
      if (state.forceFieldHp > 0) {
        statusBadges.push(
          el("span", { className: "badge badge-barrier" }, `Force Field: ${state.forceFieldHp} HP`)
        );
      }
      if (state.stimDoseActive) {
        statusBadges.push(
          el("span", { className: "badge badge-gold" }, "Stim Dose (+3 PS, +1 DX)")
        );
      }
      if (explorerHasTotalCarapace()) {
        statusBadges.push(
          el("span", { className: "badge badge-ok" }, "Total Carapace (1/2 Phys Dmg)")
        );
      }
      if (state.explorerParalyzed) {
        const pBadge =
          state.paralysisTurnsRemaining > 0
            ? `Paralyzed (${state.paralysisTurnsRemaining}t)`
            : "Paralyzed";
        statusBadges.push(el("span", { className: "badge badge-danger" }, pBadge));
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

      const statusRow =
        statusBadges.length > 0
          ? el("div", { className: "combat-status-pills" }, ...statusBadges)
          : null;

      const dxDisplay = state.stimDoseActive ? `${baseDx + 1} (+1)` : baseDx;
      const psDisplay = state.stimDoseActive ? `${basePs + 3} (+3)` : basePs;

      const statPills = el(
        "div",
        { className: "char-mod-grid combat-stat-pills" },
        makeStatPill(el, "DX", dxDisplay),
        makeStatPill(el, "PS", psDisplay),
        makeStatPill(el, "MS", attrs.mental_strength ?? 10),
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
        const wFatigue = computeWeaponFatiguePenalty(w, state.meleeRound, effectivePs);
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
              renderExplorerPanel();
              renderActionBar();
            },
          },
          el(
            "span",
            { className: "item-with-icon" },
            buildItemIcon(el, resolveWeaponIconUrl(w), w.name, "item-icon item-icon-sm"),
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

      const weaponsSectionChildren = [
        el("h3", { className: "combat-subhead" }, "Active Weapon"),
        weaponButtons,
      ];

      if (!hasEquippedWeapons) {
        weaponsSectionChildren.push(
          el(
            "p",
            { className: "combat-outfitter-hint muted" },
            "No weapons equipped yet — using Improvised Club (WC 1 · 1-6). ",
            el("a", { href: "#characters" }, "Visit Outfitter in Characters →")
          )
        );
      }

      /* Combat Pack (Usable Inventory) */
      let packSection = null;
      if (Array.isArray(state.usableInventory) && state.usableInventory.length > 0) {
        const combatEnded = Boolean(state.outcome);
        const explorerFallen = isExplorerFallen();
        const explorerParalyzed = Boolean(state.explorerParalyzed);
        const target = ensureTargetSelected();
        const packList = el("div", { className: "combat-pack-list" });

        for (const item of state.usableInventory) {
          const type = item.usable_type;
          let btnLabel = "Use";
          let btnClass = "btn btn-chip combat-pack-btn";
          let btnDisabled = state.busy || combatEnded || explorerFallen || explorerParalyzed;

          if (type === "throwable") {
            btnLabel = explorerParalyzed
              ? "Paralyzed"
              : target
                ? `Throw at #${target.index}`
                : "Throw";
            btnClass += " combat-pack-throw";
            btnDisabled = state.busy || combatEnded || explorerFallen || explorerParalyzed || !target;
          } else if (type === "medi_kit") {
            btnLabel = "Use Pack Medi-Kit";
            btnClass += " combat-pack-heal";
            const atFullHp = Number(ex.current_hp) >= Number(ex.max_hp);
            btnDisabled =
              state.busy || (combatEnded && state.outcome !== "defeat") || atFullHp;
          } else if (type === "stim_dose") {
            btnLabel = state.stimDoseActive ? "Stim Active" : "Inject Pack Stim";
            btnClass += " combat-pack-stim";
            btnDisabled =
              state.busy || combatEnded || explorerFallen || explorerParalyzed || state.stimDoseActive;
          } else if (type === "equip_weapon" || type === "equip_armor") {
            btnLabel = "Quick-Equip";
            btnClass += " combat-pack-equip";
            btnDisabled = state.busy || combatEnded || explorerFallen || explorerParalyzed;
          }

          const itemTitle = item.display_name || item.inventory_name || "Pack Item";
          const itemSummary = item.summary || item.notes || "";

          packList.append(
            el(
              "div",
              { className: "combat-pack-row" },
              el(
                "div",
                { className: "item-with-icon combat-pack-info" },
                buildItemIcon(
                  el,
                  resolvePackIconUrl(item),
                  itemTitle,
                  "item-icon item-icon-sm"
                ),
                el(
                  "div",
                  { className: "combat-pack-copy" },
                  el(
                    "div",
                    { className: "combat-pack-title-line" },
                    el("strong", {}, itemTitle),
                    el("span", { className: "badge badge-gold" }, `x${item.quantity ?? 1}`)
                  ),
                  itemSummary
                    ? el("span", { className: "muted combat-pack-summary" }, itemSummary)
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

        packSection = el(
          "div",
          { className: "combat-section-block combat-pack-section" },
          el(
            "div",
            { className: "combat-subhead-row" },
            el("h3", { className: "combat-subhead" }, "Combat Pack"),
            el("span", { className: "badge" }, `${state.usableInventory.length} usable`)
          ),
          packList
        );
      }

      const armorText = ex.equipped_armor
        ? `${ex.equipped_armor.name} (Base AC ${ex.equipped_armor.base_ac})`
        : "Unarmored (Base AC 10)";
      const shieldText = ex.equipped_shield ? "Equipped (-1 AC)" : "None";

      const defenseSummary = el(
        "div",
        { className: "combat-defense-box" },
        el(
          "div",
          { className: "combat-defense-row" },
          el("span", { className: "muted" }, "Armor"),
          el("strong", {}, armorText)
        ),
        el(
          "div",
          { className: "combat-defense-row" },
          el("span", { className: "muted" }, "Shield"),
          el("strong", {}, shieldText)
        )
      );

      const explorerChildren = [
        header,
        buildHpBar(el, ex.current_hp, ex.max_hp),
      ];
      if (state.forceFieldHp > 0) {
        explorerChildren.push(buildForceFieldBar(el, state.forceFieldHp, state.forceFieldMaxHp));
      }
      if (statusRow) {
        explorerChildren.push(statusRow);
      }
      explorerChildren.push(
        statPills,
        el("div", { className: "combat-section-block" }, ...weaponsSectionChildren)
      );
      if (packSection) {
        explorerChildren.push(packSection);
      }
      explorerChildren.push(defenseSummary);

      explorerPanelEl.append(...explorerChildren);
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
        }),
        el(
          "div",
          { className: "combat-panel-title-wrap" },
          el("p", { className: "eyebrow" }, c.base_species || "Mutant Creature"),
          el("h2", { className: "combat-panel-title" }, c.name),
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

      /* Structured Attack Routine, Traits & Tactics */
      const routineSummaryText = formatAttackRoutineSummary(p);
      const attacks = Array.isArray(p.attacks) ? p.attacks : [];
      const traits = collectMonsterTraits(p);

      const profileBoxChildren = [
        el(
          "div",
          { className: "combat-routine-line" },
          el("span", { className: "combat-routine-label" }, "Attacks"),
          el("strong", { className: "combat-routine-value" }, routineSummaryText)
        ),
      ];

      if (attacks.length > 0) {
        const specialAttackNotes = attacks
          .filter((atk) => atk.special_note)
          .map((atk) => `${atk.name}: ${atk.special_note}`);
        if (specialAttackNotes.length > 0) {
          profileBoxChildren.push(
            el("p", { className: "combat-attack-notes muted" }, specialAttackNotes.join(" · "))
          );
        }
      }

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
            { className: "combat-tactics-note" },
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
              { className: `badge${isTargeted ? " badge-gold" : !isAlive ? " badge-danger" : ""}` },
              !isAlive ? "Defeated" : isTargeted ? "Target" : `AC ${m.ac}`
            )
          ),
          buildHpBar(el, m.current_hp, m.max_hp)
        );
        targetsGrid.append(card);
      }

      const panelChildren = [
        header,
        monsterProfileBox,
        el("h3", { className: "combat-subhead" }, "Select Target"),
        targetsGrid,
      ];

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

      const combatEnded = Boolean(state.outcome);
      const explorerFallen = isExplorerFallen();
      const explorerParalyzed = Boolean(state.explorerParalyzed);
      const target = ensureTargetSelected();
      const selectedWeapon = ensureSelectedWeapon();
      const hasAmmoTrack =
        selectedWeapon.shots_remaining !== null &&
        selectedWeapon.shots_remaining !== undefined;
      const outOfAmmo = hasAmmoTrack && selectedWeapon.shots_remaining <= 0;

      const canAttack =
        !state.busy &&
        !combatEnded &&
        !explorerFallen &&
        !explorerParalyzed &&
        Boolean(target) &&
        !outOfAmmo;
      const cnScore = state.explorer.attributes?.constitution ?? 10;
      const primaryActionBtn =
        explorerParalyzed && !combatEnded && !explorerFallen
          ? el(
              "button",
              {
                type: "button",
                className: "btn btn-primary",
                disabled: state.busy,
                onClick: handleParalysisTurn,
              },
              `Struggle Against Paralysis (1d20 <= CN ${cnScore} · ${state.paralysisTurnsRemaining || 1}t)`
            )
          : el(
              "button",
              {
                type: "button",
                className: "btn btn-primary",
                disabled: !canAttack,
                onClick: handleWeaponAttack,
              },
              explorerFallen
                ? "Explorer Fallen"
                : outOfAmmo
                  ? `${selectedWeapon.name} (Empty)`
                  : target
                    ? `Attack #${target.index} with ${selectedWeapon.name}`
                    : "Attack with Weapon"
            );

      const endLabel =
        state.explorer.id && !state.aftermath
          ? "Flee / End (Save Wounds)"
          : "End Combat";

      const autoToggleInput = el("input", {
        id: "combat-auto-counter-toggle",
        type: "checkbox",
        disabled: state.busy,
      });
      autoToggleInput.checked = Boolean(state.autoCounterAttack);
      autoToggleInput.addEventListener("change", () => {
        state.autoCounterAttack = autoToggleInput.checked;
        renderActionBar();
      });

      const autoToggleEl = el(
        "label",
        {
          className: `combat-auto-toggle${state.autoCounterAttack ? " is-on" : ""}`,
          for: "combat-auto-counter-toggle",
          title:
            "When enabled, living monsters automatically counter-attack right after each explorer attack, throw, paralysis check, or mental power.",
        },
        autoToggleInput,
        el("span", {}, "Auto Counter-Attack")
      );

      const showProminentMonsterBtn = !state.autoCounterAttack || state.openingAmbushPending;
      const monsterTurnBtnLabel = state.openingAmbushPending
        ? "Resolve Opening Ambush"
        : "Resolve Monster Turn";

      const primaryRow = el(
        "div",
        { className: "combat-action-row" },
        primaryActionBtn,
        autoToggleEl,
        el(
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
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary",
            disabled: state.busy,
            onClick: () => handleEndCombat({ saveWounds: true }),
          },
          endLabel
        ),
        !state.aftermath
          ? el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary",
                disabled: state.busy,
                title:
                  "Referee scenario reset: closes combat without saving HP, ammo, armor, or inventory changes.",
                onClick: () => handleEndCombat({ saveWounds: false, discardChanges: true }),
              },
              "Discard Encounter"
            )
          : null
      );

      const secondaryRowItems = [];

      const mentalMutations = state.explorer?.mental_mutations || [];
      if (mentalMutations.length > 0) {
        const chosen = ensureSelectedMutation();
        const blastRecharging = isMentalBlastOnCooldown(chosen);
        const isForceField = String(chosen || "").toLowerCase().includes("force field");
        const mutSelect = el(
          "select",
          {
            id: "combat-mental-select",
            className: "combat-mental-select",
            disabled: state.busy || combatEnded || explorerFallen || explorerParalyzed,
          },
          ...mentalMutations.map((m) =>
            el(
              "option",
              { value: m.name, selected: m.name === chosen },
              m.is_defect ? `${m.name} (Defect)` : m.name
            )
          )
        );
        mutSelect.addEventListener("change", () => {
          state.selectedMutationName = mutSelect.value;
          renderActionBar();
        });

        const mentalBtnLabel = explorerParalyzed
          ? "Paralyzed"
          : blastRecharging
            ? "Mental Blast (Recharging)"
            : isForceField
              ? "Raise Force Field"
              : "Mental Attack";

        secondaryRowItems.push(
          el(
            "div",
            { className: "combat-mental-group" },
            el("label", { className: "sr-only", for: "combat-mental-select" }, "Mental Mutation"),
            mutSelect,
            el(
              "button",
              {
                type: "button",
                className: isForceField ? "btn btn-secondary combat-barrier-btn" : "btn btn-secondary",
                disabled:
                  state.busy ||
                  combatEnded ||
                  explorerFallen ||
                  explorerParalyzed ||
                  !target ||
                  !chosen ||
                  blastRecharging,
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
      const canUseMediKit = isWoundedRoster && (!combatEnded || state.outcome === "defeat");
      const canUseStimDose =
        !combatEnded && !explorerFallen && !explorerParalyzed && !state.stimDoseActive;

      if (canUseMediKit || canUseStimDose || state.stimDoseActive) {
        const fieldItems = [];
        if (canUseMediKit) {
          fieldItems.push(
            el(
              "button",
              {
                type: "button",
                className: "btn btn-chip combat-heal-btn",
                disabled: state.busy,
                onClick: () => handleHeal("medi_kit"),
              },
              "Use Medi-Kit (3d6)"
            )
          );
        }
        if (canUseStimDose) {
          fieldItems.push(
            el(
              "button",
              {
                type: "button",
                className: "btn btn-chip combat-heal-btn",
                disabled: state.busy,
                title:
                  "1978 1E Stim Dose: +3 PS and +1 DX for 1 hour; must rest 4 hours afterward or lose 1 PS permanently.",
                onClick: handleUseStimDose,
              },
              "Use Stim Dose (+3 PS, +1 DX)"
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
        list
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
    }

    /* --- Shared Monster Turn Resolver (caller manages state.busy) --- */
    async function executeMonsterTurn({
      roundLabel,
      isOpeningAmbush = false,
      exchangeId = state.exchangeSeq,
    } = {}) {
      const living = getLivingMonsters();
      if (living.length === 0 || state.outcome || isExplorerFallen()) {
        state.openingAmbushPending = false;
        return;
      }

      const tag = roundLabel || `R${state.meleeRound}`;

      const payload = {
        creature_slug: state.creature.slug,
        living_monsters: living.map((m) => ({
          index: m.index,
          label: m.label,
          max_hp: m.max_hp,
          current_hp: m.current_hp,
          alive: m.alive,
          ac: m.ac,
        })),
        total_initial_count: state.totalInitialCount,
        character_name: state.explorer.name || "the explorer",
        character_ac: state.explorer.armor_class,
        character_cn: state.explorer.attributes?.constitution ?? 10,
        character_ms: state.explorer.attributes?.mental_strength ?? 10,
        character_hp: state.explorer.current_hp,
        force_field_hp: state.forceFieldHp || 0,
        has_total_carapace: explorerHasTotalCarapace(),
        save_hp: false,
      };
      if (state.explorer.id) {
        payload.char_id = state.explorer.id;
      }

      const res = await apiJson("/api/combat/monster-turn", {
        method: "POST",
        body: JSON.stringify(payload),
      });

      state.openingAmbushPending = false;
      state.explorer.current_hp = res.new_character_hp;
      if (res.remaining_force_field_hp !== undefined && res.remaining_force_field_hp !== null) {
        state.forceFieldHp = Math.max(0, Number(res.remaining_force_field_hp));
        if (state.forceFieldHp === 0) {
          state.forceFieldMaxHp = 0;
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

      if (Array.isArray(res.log_entries) && res.log_entries.length > 0) {
        for (const entry of res.log_entries) {
          const fallbackText = entry.text || entry.flavor || entry.mechanics || "";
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
          pushLogEntry({
            roundLabel: tag,
            tone: inferToneFromText(line),
            text: line,
            exchangeId,
          });
        }
      }

      if (newlyParalyzedTurns > 0 && !state.outcome) {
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
        pushLogEntry({
          roundLabel: tag,
          tone: "danger",
          flavor: `${state.explorer.name} collapses in the dust!`,
          mechanics: "HP <= 0 · Attacks locked until stabilized or encounter closed",
          text: `${state.explorer.name} has fallen! Save wounds or discard the encounter above.`,
          exchangeId,
        });
      } else if (res.morale && res.morale.retreated) {
        state.outcome = "retreated";
      }
    }

    /* --- Action handlers --- */
    async function startNewCombat(creatureSlug, wildFlag, individuals = null) {
      if (!creatureSlug || state.busy) return;
      state.busy = true;
      state.error = "";
      renderSetupState();

      try {
        const activeSheet = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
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

        const res = await apiJson("/api/combat/start", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        state.active = true;
        state.outcome = null;
        state.explorerDefeated = false;
        state.explorerParalyzed = false;
        state.paralysisTurnsRemaining = 0;
        state.stimDoseActive = false;
        state.forceFieldHp = 0;
        state.forceFieldMaxHp = 0;
        state.lastMentalBlastRound = null;
        state.aftermath = null;
        state.meleeRound = res.melee_round || 1;
        state.exchangeSeq = 1;
        state.creature = res.creature;
        state.profile = res.profile;
        state.encounter = res.encounter;
        state.totalInitialCount = res.total_initial_count;
        state.initiative = res.initiative;
        state.monsters = (res.monsters || []).map((m) => ({ ...m }));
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
        }
        state.selectedWeaponId = null;
        ensureSelectedWeapon();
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

        if (state.openingAmbushPending && state.autoCounterAttack) {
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
          state.explorerParalyzed = false;
          state.paralysisTurnsRemaining = 0;
        } else {
          state.paralysisTurnsRemaining = Math.max(1, Number(res.turns_remaining || 1));
          if (
            state.autoCounterAttack &&
            !state.outcome &&
            !isExplorerFallen() &&
            getLivingMonsters().length > 0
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

    async function handleWeaponAttack() {
      const target = ensureTargetSelected();
      if (!target || state.busy || state.outcome || isExplorerFallen() || state.explorerParalyzed) {
        return;
      }

      const weapon = ensureSelectedWeapon();
      const usingFallback = (state.explorer.equipped_weapons || []).length === 0;
      const roundTag = `R${state.meleeRound}`;

      state.busy = true;
      state.error = "";
      renderActionBar();

      try {
        const exchangeId = ++state.exchangeSeq;
        const payload = {
          target_ac: target.ac,
          target_hp: target.current_hp,
          melee_round: state.meleeRound,
          ps_bonus: state.stimDoseActive ? 3 : 0,
          dx_bonus: state.stimDoseActive ? 1 : 0,
          target_immunities: state.profile?.immunities || [],
          target_name: target.label || state.creature?.name || "the target",
          save_ammo: Boolean(state.explorer.id && !usingFallback),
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

        const res = await apiJson("/api/combat/player-attack", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        target.current_hp = res.new_target_hp;
        if (res.target_defeated || target.current_hp <= 0) {
          target.alive = false;
        }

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

        const atkTone = res.can_attack === false ? "hazard" : res.hit ? "hit" : "miss";
        pushLogEntry({
          roundLabel: roundTag,
          tone: atkTone,
          flavor: res.flavor_line || "",
          mechanics: res.mechanics_line || "",
          text: res.log_line || "",
          exchangeId,
        });

        if (!res.out_of_ammo) {
          state.meleeRound += 1;
        }

        if (getLivingMonsters().length === 0) {
          state.outcome = "victory";
          pushLogEntry({
            roundLabel: roundTag,
            tone: "victory",
            flavor: `All ${state.creature.name} lie defeated across the wasteland!`,
            mechanics: "Victory · Claim 1E XP, save HP, and roll salvage above",
            text: `All ${state.creature.name} defeated! Claim XP and roll salvage above.`,
            exchangeId,
          });
        } else {
          ensureTargetSelected();
          if (
            state.autoCounterAttack &&
            !state.outcome &&
            !isExplorerFallen() &&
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

    async function handleMentalAttack() {
      const target = ensureTargetSelected();
      const mutationName = ensureSelectedMutation();
      if (
        !target ||
        !mutationName ||
        state.busy ||
        state.outcome ||
        isExplorerFallen() ||
        state.explorerParalyzed ||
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
        const payload = {
          mutation_name: mutationName,
          target_ms: state.profile.mental_strength,
          target_hp: target.current_hp,
          melee_round: state.meleeRound,
          last_mental_blast_round: state.lastMentalBlastRound,
          target_immunities: state.profile?.immunities || [],
          target_name: target.label || state.creature?.name || "the target",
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

        target.current_hp = res.new_target_hp;
        if (res.target_defeated || target.current_hp <= 0) {
          target.alive = false;
        }

        if (res.force_field_hp && Number(res.force_field_hp) > 0) {
          state.forceFieldHp = Number(res.force_field_hp);
          state.forceFieldMaxHp = Number(res.force_field_hp);
        }

        if (
          String(mutationName).toLowerCase().includes("mental blast") &&
          res.can_attack !== false
        ) {
          state.lastMentalBlastRound = state.meleeRound;
        }

        let mentalTone = res.hit ? "hit" : "miss";
        if (res.force_field_hp && Number(res.force_field_hp) > 0) {
          mentalTone = "barrier";
        } else if (res.on_cooldown || res.can_attack === false) {
          mentalTone = "hazard";
        }

        pushLogEntry({
          roundLabel: roundTag,
          tone: mentalTone,
          flavor: res.flavor_line || "",
          mechanics: res.mechanics_line || "",
          text: res.log_line || "",
          exchangeId,
        });

        if (res.can_attack !== false) {
          state.meleeRound += 1;
        }

        if (getLivingMonsters().length === 0) {
          state.outcome = "victory";
          pushLogEntry({
            roundLabel: roundTag,
            tone: "victory",
            flavor: `All ${state.creature.name} lie defeated across the wasteland!`,
            mechanics: "Victory · Claim 1E XP, save HP, and roll salvage above",
            text: `All ${state.creature.name} defeated! Claim XP and roll salvage above.`,
            exchangeId,
          });
        } else {
          ensureTargetSelected();
          if (
            state.autoCounterAttack &&
            !state.outcome &&
            !isExplorerFallen() &&
            res.can_attack !== false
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
      const type = item.usable_type;
      const target = ensureTargetSelected();

      if (type === "throwable") {
        if (state.outcome || isExplorerFallen() || state.explorerParalyzed || !target) return;
      } else if (type === "medi_kit") {
        if (state.outcome && state.outcome !== "defeat") return;
      } else if (type === "stim_dose") {
        if (state.outcome || isExplorerFallen() || state.explorerParalyzed || state.stimDoseActive) return;
      } else {
        if (state.outcome || isExplorerFallen() || state.explorerParalyzed) return;
      }

      const roundTag = `R${state.meleeRound}`;
      state.busy = true;
      state.error = "";
      renderExplorerPanel();
      renderActionBar();

      try {
        const exchangeId = ++state.exchangeSeq;

        // Sync wounded combat HP to disk before a pack Medi-Kit heal rolls from disk state
        if (type === "medi_kit" && state.explorer.id) {
          await apiJson(`/api/characters/${encodeURIComponent(state.explorer.id)}`, {
            method: "PUT",
            body: JSON.stringify({ current_hp: state.explorer.current_hp }),
          });
        }

        const prevWeaponIds = new Set(
          (state.explorer.equipped_weapons || []).map((w) => w.id)
        );
        const preservedCombatHp = state.explorer.current_hp;

        const payload = {
          inventory_index: item.inventory_index,
          target_ac: target ? target.ac : state.profile?.armor_class ?? 10,
          target_hp: target ? target.current_hp : 10,
          melee_round: state.meleeRound,
          ps_bonus: state.stimDoseActive ? 3 : 0,
          dx_bonus: state.stimDoseActive ? 1 : 0,
          target_immunities: state.profile?.immunities || [],
          target_name: target?.label || state.creature?.name || "the target",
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

        const resolvedType = res.usable_type || type;
        const actionRes = res.action_result || {};

        if (Array.isArray(res.usable_inventory)) {
          state.usableInventory = res.usable_inventory;
        }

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
          // Preserve wounded in-arena HP for non-healing pack uses
          if (resolvedType !== "medi_kit") {
            state.explorer.current_hp = preservedCombatHp;
          }
        }

        if (resolvedType === "throwable") {
          if (
            target &&
            actionRes.new_target_hp !== undefined &&
            actionRes.new_target_hp !== null
          ) {
            target.current_hp = actionRes.new_target_hp;
            if (actionRes.target_defeated || target.current_hp <= 0) {
              target.alive = false;
            }
          }

          const throwTone =
            actionRes.can_attack === false ? "hazard" : actionRes.hit ? "hit" : "miss";
          pushLogEntry({
            roundLabel: roundTag,
            tone: throwTone,
            flavor: res.flavor_line || actionRes.flavor_line || "",
            mechanics: res.mechanics_line || actionRes.mechanics_line || "",
            text: res.log_line || actionRes.log_line || `${state.explorer.name} used ${res.item_name}.`,
            exchangeId,
          });

          state.meleeRound += 1;

          if (getLivingMonsters().length === 0) {
            state.outcome = "victory";
            pushLogEntry({
              roundLabel: roundTag,
              tone: "victory",
              flavor: `All ${state.creature.name} lie defeated across the wasteland!`,
              mechanics: "Victory · Claim 1E XP, save HP, and roll salvage above",
              text: `All ${state.creature.name} defeated! Claim XP and roll salvage above.`,
              exchangeId,
            });
          } else {
            ensureTargetSelected();
            if (state.autoCounterAttack && !state.outcome && !isExplorerFallen()) {
              await executeMonsterTurn({ roundLabel: roundTag, exchangeId });
            }
          }
        } else if (resolvedType === "medi_kit") {
          const nextHp =
            actionRes.current_hp ?? res.character?.current_hp ?? state.explorer.current_hp;
          const nextMax = actionRes.max_hp ?? res.character?.max_hp ?? state.explorer.max_hp;
          state.explorer.current_hp = nextHp;
          state.explorer.max_hp = nextMax;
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
            text: res.log_line || actionRes.note || `Used ${res.item_name}.`,
            exchangeId,
          });
        } else if (resolvedType === "stim_dose") {
          state.stimDoseActive = true;
          pushLogEntry({
            roundLabel: roundTag,
            tone: "heal",
            flavor: res.flavor_line || "",
            mechanics: res.mechanics_line || "+3 PS, +1 DX for 1 hour (must rest 4 hours afterward)",
            text: res.log_line || `${state.explorer.name} injected ${res.item_name} (+3 PS, +1 DX).`,
            exchangeId,
          });
        } else {
          if (resolvedType === "equip_weapon") {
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
            flavor: res.flavor_line || "",
            mechanics: res.mechanics_line || "",
            text: res.log_line || `Equipped ${res.item_name}.`,
            exchangeId,
          });
        }

        if (state.explorer.id && ctx.refreshRoster) {
          await ctx.refreshRoster();
        }
      } catch (err) {
        state.error = err.message || "Failed to use Combat Pack item.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    function handleUseStimDose() {
      if (
        state.busy ||
        state.outcome ||
        isExplorerFallen() ||
        state.explorerParalyzed ||
        state.stimDoseActive
      ) {
        return;
      }
      state.stimDoseActive = true;
      const exchangeId = ++state.exchangeSeq;
      pushLogEntry({
        roundLabel: `R${state.meleeRound}`,
        tone: "heal",
        flavor: `${state.explorer.name} slams a Stim Dose auto-injector—adrenaline surges through mutated muscle!`,
        mechanics: "+3 PS, +1 DX for this encounter / 1 hour (rest 4 hrs afterward or -1 PS permanently)",
        text: `${state.explorer.name} injects a Stim Dose (+3 Physical Strength, +1 Dexterity for this combat session / 1 hour). Reminder: must rest 4 hours afterward or permanently lose 1 PS.`,
        exchangeId,
      });
      renderAll();
    }

    async function handleHeal(mode) {
      if (
        !state.explorer.id ||
        state.busy ||
        (state.outcome && state.outcome !== "defeat")
      ) {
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

    async function handleClaimAftermath() {
      if (!state.active || state.busy || state.aftermath) return;
      state.busy = true;
      state.error = "";
      renderBanner();

      try {
        const exchangeId = ++state.exchangeSeq;
        const defeatedMaxHps = state.monsters
          .filter((m) => !m.alive || m.current_hp <= 0)
          .map((m) => m.max_hp);

        const payload = {
          defeated_max_hps: defeatedMaxHps,
          roll_salvage: true,
          save_to_character: Boolean(state.explorer.id),
        };
        if (state.explorer.id) {
          payload.char_id = state.explorer.id;
          payload.remaining_hp = state.explorer.current_hp;
        }

        const res = await apiJson("/api/combat/aftermath", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        state.aftermath = res;
        if (res.character) {
          state.explorer.xp = res.character.xp;
          state.explorer.current_hp = res.character.current_hp;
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
      } catch (err) {
        state.error = err.message || "Failed to claim combat aftermath.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleEndCombat({ saveWounds = true, discardChanges = false } = {}) {
      if (state.busy) return;
      state.busy = true;
      state.error = "";
      renderActionBar();

      try {
        if (state.explorer && state.explorer.id && !state.aftermath) {
          const targetId = state.explorer.id;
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
          }
          if (ctx.refreshRoster) {
            await ctx.refreshRoster();
          }
          if (ctx.getActiveCharacter && ctx.setActiveCharacter) {
            const activeNow = ctx.getActiveCharacter();
            if (activeNow && activeNow.id === targetId) {
              await ctx.setActiveCharacter(targetId);
            }
          }
        }

        state.active = false;
        state.openingAmbushPending = false;
        state.outcome = null;
        state.explorerDefeated = false;
        state.explorerParalyzed = false;
        state.paralysisTurnsRemaining = 0;
        state.stimDoseActive = false;
        state.forceFieldHp = 0;
        state.forceFieldMaxHp = 0;
        state.lastMentalBlastRound = null;
        state.initialExplorerHp = null;
        state.initialWeaponSnapshot = null;
        state.initialInventorySnapshot = null;
        state.initialArmorSnapshot = undefined;
        state.initialArmorClass = null;
        state.usableInventory = [];
        state.exchangeSeq = 0;
        state.aftermath = null;
        state.creature = null;
        state.profile = null;
        state.monsters = [];
        state.log = [];
        state.error = "";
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
        const prevId = state.explorer ? state.explorer.id : null;
        if (!state.active || nextId !== prevId) {
          state.explorer = cloneExplorerSheet(sheet);
          state.selectedWeaponId = null;
          ensureSelectedWeapon();
          ensureSelectedMutation();
          if (state.active) {
            renderExplorerPanel();
            renderActionBar();
          }
        }
      });
    }

    /* --- Load creatures & consume any pending launch handoff --- */
    renderExplorerSelect();

    if (!cachedCreatures) {
      try {
        const list = await apiJson("/api/creatures");
        cachedCreatures = Array.isArray(list)
          ? [...list].sort((a, b) => a.name.localeCompare(b.name))
          : [];
      } catch (err) {
        state.error = err.message || "Failed to load creatures.";
        cachedCreatures = [];
      }
    }

    state.creatures = cachedCreatures;
    const pending = ctx.consumePendingCombat ? ctx.consumePendingCombat() : null;

    if (pending && pending.creatureSlug) {
      state.selectedCreatureSlug = pending.creatureSlug;
      state.wild = Boolean(pending.wild);
    } else if (state.creatures.length > 0) {
      state.selectedCreatureSlug = state.creatures[0].slug;
    }

    renderCreatureSelect();
    renderAll();

    if (pending && pending.creatureSlug) {
      await startNewCombat(
        pending.creatureSlug,
        Boolean(pending.wild),
        pending.individuals || null
      );
    }
  },
};
