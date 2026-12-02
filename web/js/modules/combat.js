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

function resolveWeaponIconUrl(weapon) {
  if (!weapon) return "/assets/images/items/club.webp";
  if (weapon.image_url) return weapon.image_url;
  if (weapon.id === "improvised-club") return "/assets/images/items/club.webp";
  return `/assets/images/items/${weapon.id}.webp`;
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

function makeStatPill(el, label, value) {
  return el(
    "span",
    { className: "char-mod-pill" },
    el("span", { className: "char-mod-label" }, label),
    el("strong", { className: "char-mod-val" }, String(value))
  );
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
      outcome: null, // null | "victory" | "retreated" | "defeat"
      explorerDefeated: false,
      explorerParalyzed: false,
      stimDoseActive: false,
      lastMentalBlastRound: null,
      initialExplorerHp: null,
      initialWeaponSnapshot: null,
      meleeRound: 1,
      creature: null,
      profile: null,
      encounter: null,
      totalInitialCount: 0,
      initiative: null,
      monsters: [],
      targetIndex: null,
      explorer: cloneExplorerSheet(ctx.getActiveCharacter ? ctx.getActiveCharacter() : null),
      selectedWeaponId: null,
      selectedMutationName: "",
      abilitiesOpen: false,
      aftermath: null,
      log: [], // { roundLabel, tone, text }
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

    function pushLog(roundLabel, text, tone = "info") {
      state.log.push({ roundLabel, text, tone });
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
            const salvageTitle = matched ? matched.name : salvage.description;
            const condLabel = salvage.condition ? salvage.condition.condition : "Unknown";
            bannerChildren.push(
              el(
                "div",
                { className: "combat-salvage-card" },
                el(
                  "div",
                  { className: "combat-salvage-copy" },
                  el("span", { className: "badge badge-gold" }, `Salvage · d100 = ${salvage.roll}`),
                  el("strong", {}, salvageTitle),
                  el("span", { className: "muted" }, `Condition: ${condLabel}`)
                ),
                el(
                  "a",
                  { className: "btn btn-secondary btn-chip", href: "#artifact-lab" },
                  "Inspect in Artifact Lab →"
                )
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
            { className: "panel combat-aftermath-banner" },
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
        bannerHostEl.append(
          el(
            "div",
            { className: "char-banner char-banner-error combat-status-banner" },
            el("strong", {}, `${state.explorer.name} is paralyzed by venom! `),
            el("span", {}, "Non-lethal paralytic poison active (see creature paralysis rules). "),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-chip",
                style: "margin-left: 8px;",
                onClick: () => {
                  state.explorerParalyzed = false;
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
            el("span", { className: "badge" }, firstLabel),
            el("span", { className: "muted" }, state.initiative.note)
          )
        );
      }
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
            ex.id ? el("span", { className: "badge" }, `XP ${ex.xp || 0}`) : el("span", { className: "badge" }, "Manual"),
            state.stimDoseActive
              ? el("span", { className: "badge badge-gold" }, "Stim Dose (+3 PS, +1 DX)")
              : null,
            explorerHasTotalCarapace()
              ? el("span", { className: "badge" }, "Total Carapace (1/2 Phys Dmg)")
              : null
          )
        )
      );

      const baseDx = attrs.dexterity ?? 10;
      const basePs = attrs.physical_strength ?? 10;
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
        const ammoText = hasAmmoTrack
          ? `Shots: ${w.shots_remaining}${w.max_shots ? `/${w.max_shots}` : ""}`
          : w.is_ranged
            ? "Ranged"
            : "Melee";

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
              el("span", { className: "muted" }, `WC ${w.weapon_class} · ${w.damage_dice}`)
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

      explorerPanelEl.append(
        header,
        buildHpBar(el, ex.current_hp, ex.max_hp),
        statPills,
        el("div", { className: "combat-section-block" }, ...weaponsSectionChildren),
        defenseSummary
      );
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

      const attackSummary = el(
        "p",
        { className: "combat-attack-summary muted" },
        p.attacks_summary || `HD ${p.hit_dice}, ${p.damage_dice} damage`
      );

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
        attackSummary,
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
      const target = ensureTargetSelected();
      const selectedWeapon = ensureSelectedWeapon();
      const hasAmmoTrack =
        selectedWeapon.shots_remaining !== null &&
        selectedWeapon.shots_remaining !== undefined;
      const outOfAmmo = hasAmmoTrack && selectedWeapon.shots_remaining <= 0;

      const canAttack =
        !state.busy && !combatEnded && !explorerFallen && Boolean(target) && !outOfAmmo;
      const attackLabel = explorerFallen
        ? "Explorer Fallen"
        : target
          ? `Attack #${target.index} with ${selectedWeapon.name}`
          : "Attack with Weapon";

      const endLabel =
        state.explorer.id && !state.aftermath
          ? "Flee / End (Save Wounds)"
          : "End Combat";

      const primaryRow = el(
        "div",
        { className: "combat-action-row" },
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            disabled: !canAttack,
            onClick: handleWeaponAttack,
          },
          attackLabel
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-danger-outline",
            disabled: state.busy || combatEnded || explorerFallen || getLivingMonsters().length === 0,
            onClick: handleMonsterTurn,
          },
          "Resolve Monster Turn"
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
                title: "Referee scenario reset: closes combat without saving HP or ammo changes.",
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
        const mutSelect = el(
          "select",
          {
            id: "combat-mental-select",
            className: "combat-mental-select",
            disabled: state.busy || combatEnded || explorerFallen,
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
                className: "btn btn-secondary",
                disabled:
                  state.busy || combatEnded || explorerFallen || !target || !chosen || blastRecharging,
                onClick: handleMentalAttack,
              },
              blastRecharging ? "Mental Blast (Recharging)" : "Mental Attack"
            )
          )
        );
      }

      const isWoundedRoster =
        Boolean(state.explorer.id) &&
        Number(state.explorer.current_hp) < Number(state.explorer.max_hp);
      const canUseMediKit = isWoundedRoster && (!combatEnded || state.outcome === "defeat");
      const canUseStimDose = !combatEnded && !explorerFallen && !state.stimDoseActive;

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
                title: "1978 1E Stim Dose: +3 PS and +1 DX for 1 hour; must rest 4 hours afterward or lose 1 PS permanently.",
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
          secondaryRowItems.push(
            el("div", { className: "combat-heal-group" }, ...fieldItems)
          );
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
      for (const entry of state.log) {
        list.append(
          el(
            "li",
            { className: `combat-log-entry combat-log-${entry.tone}` },
            el("span", { className: "combat-log-round" }, entry.roundLabel),
            el("span", { className: "combat-log-text" }, entry.text)
          )
        );
      }

      logPanelEl.append(
        el(
          "div",
          { className: "combat-log-header" },
          el("h3", { className: "combat-subhead" }, "Combat Log"),
          el("span", { className: "muted" }, `${state.log.length} entries`)
        ),
        list
      );
    }

    function renderAll() {
      renderSetupState();
      renderBanner();
      renderExplorerPanel();
      renderMonstersPanel();
      renderActionBar();
      renderLog();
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
        state.stimDoseActive = false;
        state.lastMentalBlastRound = null;
        state.aftermath = null;
        state.meleeRound = res.melee_round || 1;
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
        }
        state.initialExplorerHp = state.explorer.current_hp;
        state.initialWeaponSnapshot = (state.explorer.equipped_weapons || []).map((w) => ({ ...w }));
        if (Number(state.explorer.current_hp) <= 0) {
          state.explorerDefeated = true;
          state.outcome = "defeat";
        }
        state.selectedWeaponId = null;
        ensureSelectedWeapon();
        ensureSelectedMutation();
        state.abilitiesOpen = false;
        state.log = (res.log || []).map((line) => ({
          roundLabel: "Setup",
          text: line,
          tone: "info",
        }));
      } catch (err) {
        state.error = err.message || "Failed to start combat.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleWeaponAttack() {
      const target = ensureTargetSelected();
      if (!target || state.busy || state.outcome || isExplorerFallen()) return;

      const weapon = ensureSelectedWeapon();
      const usingFallback = (state.explorer.equipped_weapons || []).length === 0;
      const roundTag = `R${state.meleeRound}`;

      state.busy = true;
      state.error = "";
      renderActionBar();

      try {
        const payload = {
          target_ac: target.ac,
          target_hp: target.current_hp,
          melee_round: state.meleeRound,
          ps_bonus: state.stimDoseActive ? 3 : 0,
          dx_bonus: state.stimDoseActive ? 1 : 0,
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

        pushLog(roundTag, res.log_line, res.hit ? "hit" : "miss");
        state.meleeRound += 1;

        if (getLivingMonsters().length === 0) {
          state.outcome = "victory";
          pushLog(
            `R${state.meleeRound - 1}`,
            `All ${state.creature.name} defeated! Claim XP and roll salvage above.`,
            "victory"
          );
        } else {
          ensureTargetSelected();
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
        isMentalBlastOnCooldown(mutationName)
      ) {
        return;
      }

      const roundTag = `R${state.meleeRound}`;
      state.busy = true;
      state.error = "";
      renderActionBar();

      try {
        const payload = {
          mutation_name: mutationName,
          target_ms: state.profile.mental_strength,
          target_hp: target.current_hp,
          melee_round: state.meleeRound,
          last_mental_blast_round: state.lastMentalBlastRound,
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

        if (
          String(mutationName).toLowerCase().includes("mental blast") &&
          res.can_attack !== false
        ) {
          state.lastMentalBlastRound = state.meleeRound;
        }

        pushLog(roundTag, res.log_line, res.hit ? "hit" : "miss");
        if (res.can_attack !== false) {
          state.meleeRound += 1;
        }

        if (getLivingMonsters().length === 0) {
          state.outcome = "victory";
          pushLog(
            `R${state.meleeRound - 1}`,
            `All ${state.creature.name} defeated! Claim XP and roll salvage above.`,
            "victory"
          );
        } else {
          ensureTargetSelected();
        }
      } catch (err) {
        state.error = err.message || "Mental attack failed.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    function handleUseStimDose() {
      if (state.busy || state.outcome || isExplorerFallen() || state.stimDoseActive) return;
      state.stimDoseActive = true;
      pushLog(
        `R${state.meleeRound}`,
        `${state.explorer.name} injects a Stim Dose (+3 Physical Strength, +1 Dexterity for this combat session / 1 hour). Reminder: must rest 4 hours afterward or permanently lose 1 PS.`,
        "heal"
      );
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

        pushLog(roundTag, res.note, "heal");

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

      const roundTag = `R${state.meleeRound}`;
      state.busy = true;
      state.error = "";
      renderActionBar();

      try {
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
          character_ac: state.explorer.armor_class,
          character_cn: state.explorer.attributes?.constitution ?? 10,
          character_hp: state.explorer.current_hp,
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

        state.explorer.current_hp = res.new_character_hp;
        if (res.character_paralyzed) {
          state.explorerParalyzed = true;
        }
        if (res.character_defeated || res.hazard_death) {
          state.explorerDefeated = true;
          state.outcome = "defeat";
        }

        for (const line of res.log_lines || []) {
          let tone = "info";
          if (line.includes("RETREATS") || line.includes("HOLDS")) {
            tone = "morale";
          } else if (line.includes("Poison") || line.includes("Radiation") || line.includes("PARALYZED")) {
            tone = "hazard";
          } else if (line.includes("HITS")) {
            tone = "danger";
          } else if (line.includes("MISSES")) {
            tone = "miss";
          }
          pushLog(roundTag, line, tone);
        }

        if (state.outcome === "defeat") {
          pushLog(
            roundTag,
            `${state.explorer.name} has fallen! Save wounds or discard the encounter above.`,
            "danger"
          );
        } else if (res.morale && res.morale.retreated) {
          state.outcome = "retreated";
        }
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

        pushLog("End", res.log_line, "victory");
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
        state.outcome = null;
        state.explorerDefeated = false;
        state.explorerParalyzed = false;
        state.stimDoseActive = false;
        state.lastMentalBlastRound = null;
        state.initialExplorerHp = null;
        state.initialWeaponSnapshot = null;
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
