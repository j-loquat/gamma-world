import {
  buildItemIcon as buildSharedItemIcon,
  clearEl,
  el,
  getCompanionMaxHp,
  getInitials,
  isCompanionDestroyed,
  renderSceneBanner,
  showToast,
} from "/web/js/ui_shared.js?v=20";
import {
  normalizeTacticalState,
  renderTacticalArenaStage,
  renderTacticalControlsStrip,
  spawnFloatingCombatChip,
} from "/web/js/modules/combat_arena_ui.js?v=20";
import {
  FALLBACK_WEAPON,
  UNARMED_FALLBACK_WEAPON,
  badgeClassFromTone,
  buildAbsorptionBar,
  buildCombatSnapshot,
  buildCompanionCombatStrip,
  buildEndCombatRevertPatch,
  buildEnemyEnergyScreenBar,
  buildExpeditionContextFromSheet,
  buildForceFieldBar,
  buildHpBar,
  buildLeechedBar,
  buildResetCombatFields,
  cloneExplorerSheet,
  collectMonsterTraits,
  computeWeaponFatiguePenalty,
  consumeStoredExpeditionContext,
  countStimDosesInInventory,
  deepClone,
  extractRestoredCombatFields,
  formatAttackRoutineSummary,
  formatStageRoman,
  getMentalButtonLabel,
  getPackActionLabel,
  getPackActionType,
  hasMediKitInInventory,
  inferToneFromText,
  isEscalatingMentalPower,
  isRangedWeaponClient,
  isSelfTargetedMentalPower,
  makeStatPill,
  resolvePackFallbackKind,
  resolveWeaponIconUrl,
  syncUsableInventoryWithPack,
} from "/web/js/modules/combat_helpers.js?v=20";
import {
  openAftermathRelicExaminerModal,
  renderCombatBanner,
  renderCombatLogPanel,
  renderLastExchangeStrip,
  rollCombatAftermathBonus,
  submitCombatAftermath,
  syncExpeditionCombatReturn,
  syncHavenSiegeCombatReturn,
} from "/web/js/modules/combat_aftermath_ui.js?v=20";
import {
  buildCombatEncounterKey,
  clearFinishedPlayCombatSnapshotForChar,
  clearPlayCombatSnapshotForChar,
  clearRefereeCombatSnapshot,
  doesPlayCombatSnapshotMatch,
  getActivePlayCombatSnapshot,
  isPlayCombatDefeatPendingSync,
  isPlayCombatSnapshotUnresolved,
  readRawCombatSnapshot,
  writePlayCombatSnapshot,
  writeRefereeCombatSnapshot,
} from "/web/js/combat_storage.js?v=20";

export {
  buildCombatEncounterKey,
  clearFinishedPlayCombatSnapshotForChar,
  clearPlayCombatSnapshotForChar,
  doesPlayCombatSnapshotMatch,
  getActivePlayCombatSnapshot,
  isPlayCombatDefeatPendingSync,
  isPlayCombatSnapshotUnresolved,
};

let cachedCreatures = null;


let activeUnsubscribe = null;

export const combatModule = {
  title: "Combat Arena",

  unmount() {
    document.body.classList.remove("is-combat-active");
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
      workshopCreations: [],
      selectedCreatureSlug: "",
      wild: false,
      active: false,
      setupDrawerOpen: false,
      autoCounterAttack: true,
      checkArtifactCondition: false,
      robotClearance: null,
      stoodDownByClearance: false,
      openingAmbushPending: false,
      outcome: null, // null | "victory" | "retreated" | "defeat"
      explorerDefeated: false,
      explorerParalyzed: false,
      paralysisTurnsRemaining: 0,
      stimDoseActive: false,
      forceFieldHp: 0,
      forceFieldMaxHp: 0,
      lastMentalBlastRound: null,
      combatModifiers: null,
      usedPowers: [],
      absorptionHp: 0,
      absorptionMaxHp: 0,
      leechedHp: 0,
      leechedMaxHp: 0,
      incapacitatedTurns: 0,
      bleeding: false,
      cryoPyroStreak: 1,
      lastStreakPower: null,
      mindBoosterActive: false,
      mindBoosterBonus: 0,
      painReducerActive: false,
      antiRadActive: false,
      energyCloakActive: false,
      evasionTurns: 0,
      evasionPenalty: 0,
      evasionSource: "",
      acBuffBonus: 0,
      acBuffTurns: 0,
      lightWaveActive: false,
      willForceActive: false,
      mentalPhysicalDoubleActive: false,
      initialCharId: null,
      switchedExplorerWarning: "",
      initialExplorerHp: null,
      initialWeaponSnapshot: null,
      initialInventorySnapshot: null,
      initialArmorSnapshot: undefined,
      initialArmorClass: null,
      meleeRound: 1,
      fatigueRound: 1,
      exchangeSeq: 0,
      creature: null,
      profile: null,
      encounter: null,
      totalInitialCount: 0,
      initiative: null,
      monsters: [],
      targetIndex: null,
      explorer: cloneExplorerSheet(ctx.getActiveCharacter ? ctx.getActiveCharacter() : null),
      companionRobot: null,
      companionMedicalPatchUsed: false,
      usableInventory: [],
      selectedWeaponId: null,
      selectedPhysicalPowerName: "",
      selectedMutationName: "",
      abilitiesOpen: false,
      aftermath: null,
      combatId: null,
      encounterKey: "",
      claimingAftermath: false,
      aftermathClaimed: false,
      aftermathBonusBusy: false,
      aftermathRolledBonuses: [],
      aftermathRelicExamined: false,
      aftermathExaminedName: "",
      combatMode: ctx.mode || (ctx.getAppMode ? ctx.getAppMode() : "play"),
      fromExpedition: false,
      expeditionSector: null,
      expeditionContext: null,
      returnRoute: null,
      returnLabel: null,
      expeditionReturnSynced: false,
      isHavenSiege: false,
      siegeReturnSynced: false,
      flashExplorer: false,
      flashMonsterIndices: new Set(),
      sceneBannerSignature: "",
      tactical: normalizeTacticalState(null, null),
      vehicleContext: null,
      vehicleShieldHp: 0,
      isRobot: false,
      hijackEligible: false,
      operationalMode: null,
      securityStage: null,
      hijackCooldown: 0,
      hijackRecruitChecked: false,
      pendingFloatChips: [],
      log: [], // { roundLabel, tone, flavor, mechanics, text, exchangeId }
    };

    function queueFloatChip(target, text, tone = "gold", delayMs = 0) {
      if (!text) return;
      state.pendingFloatChips.push({ target, text, tone, delayMs });
    }

    function refreshStanceLabel() {
      if (state.tactical.cover_turns > 0) {
        state.tactical.stance_label = "In Cover";
      } else if (state.tactical.charge_damage_bonus > 0 || state.tactical.charge_hit_bonus > 0) {
        state.tactical.stance_label = "Charging";
      } else if (state.tactical.aim_hit_bonus > 0) {
        state.tactical.stance_label = "Aiming";
      } else if (state.tactical.evade_ac_bonus > 0) {
        state.tactical.stance_label = "Evading";
      } else {
        state.tactical.stance_label = "Ready";
      }
    }

    function isPlayMode() {
      if (state.fromExpedition || state.expeditionContext) return true;
      const mode = state.combatMode || ctx.mode || (ctx.getAppMode ? ctx.getAppMode() : "play");
      return mode !== "referee";
    }

    function syncCombatAtmosphere() {
      if (typeof ctx.setAtmosphericContext !== "function") return;
      const ec = state.expeditionContext;
      let watchMood = null;
      if (ec?.watch_label) {
        const low = String(ec.watch_label).toLowerCase();
        if (low.includes("night")) watchMood = "night";
        else if (low.includes("dusk")) watchMood = "dusk";
        else if (low.includes("dawn")) watchMood = "dawn";
        else watchMood = "day";
      }
      const playActive = isPlayMode();
      ctx.setAtmosphericContext({
        location: playActive ? "combat" : "referee",
        terrain: playActive ? state.tactical?.terrain_key || ec?.terrain || null : null,
        weather: playActive ? ec?.weather?.id || state.tactical?.weather_id || "clear_sky" : "clear_sky",
        watch: watchMood,
      });
    }

    function syncExplorerHudQuietly(sheetOverride = null) {
      if (!isPlayMode() || typeof ctx.refreshActiveExplorerHud !== "function") return;
      const target = sheetOverride || state.explorer;
      if (target && target.id) {
        ctx.refreshActiveExplorerHud(target);
      }
    }

    function triggerElementHitFlash(node) {
      if (!node || !node.classList) return;
      node.classList.remove("is-hit-flash");
      void node.offsetWidth;
      node.classList.add("is-hit-flash");
      window.setTimeout(() => {
        if (node.isConnected) {
          node.classList.remove("is-hit-flash");
        }
      }, 460);
    }

    function openAftermathRelicExaminer(af, triggerEl = null) {
      openAftermathRelicExaminerModal({
        ctx,
        state,
        aftermath: af,
        triggerEl,
        onAfterExamine: () => renderAll(),
      });
    }

    function resetCombatState() {
      Object.assign(state, buildResetCombatFields());
    }

    function explorerHasTotalCarapace() {
      if (state.combatModifiers) {
        return Boolean(state.combatModifiers.has_total_carapace);
      }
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

    function isExplorerIncapacitated() {
      return Number(state.incapacitatedTurns || 0) > 0;
    }

    function isPowerUsed(name) {
      const key = String(name || "").trim().toLowerCase();
      if (!key) return false;
      return state.usedPowers.some((p) => String(p || "").trim().toLowerCase() === key);
    }

    function markPowerUsed(name) {
      const clean = String(name || "").trim();
      if (!clean || isPowerUsed(clean)) return;
      state.usedPowers.push(clean);
    }

    function resetCryoPyroStreak() {
      state.cryoPyroStreak = 1;
      state.lastStreakPower = null;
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

    function getActivePhysicalPowers() {
      if (
        state.combatModifiers &&
        Array.isArray(state.combatModifiers.active_physical_powers)
      ) {
        return state.combatModifiers.active_physical_powers;
      }
      return [];
    }

    function ensureSelectedPhysicalPower() {
      const powers = getActivePhysicalPowers();
      if (powers.length === 0) {
        state.selectedPhysicalPowerName = "";
        return null;
      }
      const existing = powers.find((p) => p.name === state.selectedPhysicalPowerName);
      if (existing && !isPowerUsed(existing.name)) {
        return existing;
      }
      const firstAvailable = powers.find((p) => !isPowerUsed(p.name));
      const chosen = firstAvailable || existing || powers[0];
      state.selectedPhysicalPowerName = chosen.name;
      return chosen;
    }

    function getActiveMentalPowers() {
      if (
        state.combatModifiers &&
        Array.isArray(state.combatModifiers.active_mental_powers)
      ) {
        return state.combatModifiers.active_mental_powers;
      }
      const raw = state.explorer?.mental_mutations || [];
      return raw
        .filter((m) => m && !m.is_defect && m.name)
        .map((m) => ({
          name: m.name,
          kind: String(m.name).toLowerCase().includes("force field")
            ? "active_defense"
            : "active_attack",
          summary: m.description || "",
          rule: null,
        }));
    }

    function ensureSelectedMutation() {
      const powers = getActiveMentalPowers();
      if (powers.length === 0) {
        state.selectedMutationName = "";
        return null;
      }
      const existing = powers.find((p) => p.name === state.selectedMutationName);
      if (existing && !isPowerUsed(existing.name)) {
        return existing;
      }
      const firstAvailable = powers.find((p) => !isPowerUsed(p.name));
      const chosen = firstAvailable || existing || powers[0];
      state.selectedMutationName = chosen.name;
      return chosen;
    }

    function getLivingMonsters() {
      return state.monsters.filter((m) => m.alive && m.current_hp > 0);
    }

    function hasLivingMonsters() {
      return getLivingMonsters().length > 0;
    }

    function isCompanionActive() {
      return Boolean(state.companionRobot && !isCompanionDestroyed(state.companionRobot));
    }

    function serializeLivingMonsters() {
      return getLivingMonsters().map((m) => ({
        index: m.index,
        label: m.label,
        name: m.label || state.creature?.name || "Monster",
        hp: m.current_hp,
        max_hp: m.max_hp,
        current_hp: m.current_hp,
        alive: m.alive,
        ac: m.ac,
        immunities: state.profile?.immunities || [],
        stunned_turns: Number(m.stunned_turns || 0),
        tear_gas_turns: Number(m.tear_gas_turns || 0),
        energy_screen_hp: Number(m.energy_screen_hp || 0),
        energy_screen_max_hp: Number(m.energy_screen_max_hp || 0),
      }));
    }

    function applyAffectedMonsters(affectedMonsters, fallbackTarget, resObj) {
      let damaged = false;
      let screenHit = false;
      if (Array.isArray(affectedMonsters) && affectedMonsters.length > 0) {
        for (const aff of affectedMonsters) {
          const m = state.monsters.find((item) => item.index === aff.index);
          if (!m) continue;
          const prevHp = Number(m.current_hp || 0);
          const prevScreen = Number(m.energy_screen_hp || 0);
          const nextScreenHp =
            aff.new_energy_screen_hp ??
            aff.target_new_energy_screen_hp ??
            aff.energy_screen_hp ??
            (affectedMonsters.length === 1
              ? (resObj?.target_new_energy_screen_hp ?? resObj?.new_energy_screen_hp)
              : undefined);
          if (nextScreenHp !== undefined && nextScreenHp !== null) {
            m.energy_screen_hp = Math.max(0, Number(nextScreenHp));
            if (m.energy_screen_hp < prevScreen) {
              screenHit = true;
              state.flashMonsterIndices.add(m.index);
            }
          }
          const nextHp = aff.new_hp ?? aff.target_new_hp ?? aff.current_hp ?? aff.hp;
          if (nextHp !== undefined && nextHp !== null) {
            m.current_hp = Math.max(0, Number(nextHp));
            if (m.current_hp < prevHp) {
              damaged = true;
              state.flashMonsterIndices.add(m.index);
            }
          }
          if (aff.defeated || m.current_hp <= 0) {
            m.alive = false;
            m.current_hp = 0;
            if (prevHp > 0) {
              damaged = true;
              state.flashMonsterIndices.add(m.index);
            }
          }
          if (m.alive) {
            const stunVal = Number(aff.stunned_turns ?? aff.target_stunned_turns ?? 0);
            if (stunVal > 0) {
              m.stunned_turns = Math.max(Number(m.stunned_turns || 0), stunVal);
            }
            const gasVal = Number(aff.tear_gas_turns ?? aff.target_tear_gas_turns ?? 0);
            if (gasVal > 0) {
              m.tear_gas_turns = Math.max(Number(m.tear_gas_turns || 0), gasVal);
            }
          }
        }
        return { damaged, screenHit };
      }

      if (fallbackTarget && resObj) {
        const prevHp = Number(fallbackTarget.current_hp || 0);
        const prevScreen = Number(fallbackTarget.energy_screen_hp || 0);
        const nextScreenHp =
          resObj.target_new_energy_screen_hp ?? resObj.new_energy_screen_hp;
        if (nextScreenHp !== undefined && nextScreenHp !== null) {
          fallbackTarget.energy_screen_hp = Math.max(0, Number(nextScreenHp));
          if (fallbackTarget.energy_screen_hp < prevScreen) {
            screenHit = true;
            state.flashMonsterIndices.add(fallbackTarget.index);
          }
        }
        const nextHp = resObj.target_new_hp ?? resObj.new_target_hp;
        if (nextHp !== undefined && nextHp !== null) {
          fallbackTarget.current_hp = Math.max(0, Number(nextHp));
          if (fallbackTarget.current_hp < prevHp) {
            damaged = true;
            state.flashMonsterIndices.add(fallbackTarget.index);
          }
          if (resObj.target_defeated || fallbackTarget.current_hp <= 0) {
            fallbackTarget.alive = false;
            fallbackTarget.current_hp = 0;
          }
        }
        if (fallbackTarget.alive) {
          const stunVal = Number(resObj.target_stunned_turns || 0);
          if (stunVal > 0) {
            fallbackTarget.stunned_turns = Math.max(
              Number(fallbackTarget.stunned_turns || 0),
              stunVal
            );
          }
          const gasVal = Number(resObj.target_tear_gas_turns || 0);
          if (gasVal > 0) {
            fallbackTarget.tear_gas_turns = Math.max(
              Number(fallbackTarget.tear_gas_turns || 0),
              gasVal
            );
          }
        }
      }
      return { damaged, screenHit };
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

    function clearPersistedCombatState(modeOverride = null, charIdOverride = null) {
      const targetMode = modeOverride || (isPlayMode() ? "play" : "referee");
      if (targetMode === "referee") {
        clearRefereeCombatSnapshot();
        return;
      }
      const targetCharId =
        charIdOverride !== null && charIdOverride !== undefined
          ? charIdOverride
          : state.initialCharId || state.explorer?.id || null;
      clearPlayCombatSnapshotForChar(targetCharId || "__adhoc__");
    }

    function persistCombatState() {
      if (!state.active || !state.creature || !state.profile) {
        return;
      }
      try {
        const targetMode = isPlayMode() ? "play" : "referee";
        const computedEncounterKey =
          state.encounterKey ||
          buildCombatEncounterKey({
            charId: state.initialCharId || state.explorer?.id || "",
            expeditionId: state.expeditionContext?.expedition_id || "",
            encounterId: state.expeditionContext?.encounter_id || "",
            sectorName: state.expeditionContext?.sector_name || state.expeditionSector || "",
            q: state.expeditionContext?.q,
            r: state.expeditionContext?.r,
            creatureSlug: state.selectedCreatureSlug || state.creature?.slug || "",
            encounterType: state.expeditionContext?.encounter_type || "",
          });
        state.encounterKey = computedEncounterKey;

        const snapshot = buildCombatSnapshot(state, targetMode, computedEncounterKey);
        if (targetMode === "referee") {
          writeRefereeCombatSnapshot(snapshot);
        } else {
          writePlayCombatSnapshot(state.initialCharId || state.explorer?.id || null, snapshot);
          if (typeof ctx.refreshActiveExplorerHud === "function") {
            ctx.refreshActiveExplorerHud();
          }
        }
      } catch {
        // Ignore storage quota or serialization issues
      }
    }

    function restorePersistedCombatState(modeOverride = null, charIdOverride = null) {
      const targetMode = modeOverride || (isPlayMode() ? "play" : "referee");
      const resolvedCharId =
        targetMode === "play"
          ? charIdOverride !== null && charIdOverride !== undefined
            ? charIdOverride
            : ctx.getActiveCharacter
              ? ctx.getActiveCharacter()?.id || null
              : null
          : null;
      const snap =
        targetMode === "play"
          ? readRawCombatSnapshot("play", resolvedCharId || "__adhoc__")
          : readRawCombatSnapshot("referee");
      if (!snap) return false;

      resetCombatState();
      Object.assign(state, extractRestoredCombatFields(snap, targetMode));

      ensureSelectedWeapon();
      ensureSelectedPhysicalPower();
      ensureSelectedMutation();
      ensureTargetSelected();

      const activeGlobal = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
      const activeGlobalId = activeGlobal ? activeGlobal.id : null;
      if (
        (state.initialCharId && activeGlobalId !== state.initialCharId) ||
        (!state.initialCharId && activeGlobalId !== null)
      ) {
        state.switchedExplorerWarning = `Combat is locked to ${state.explorer?.name || "this explorer"}. End or Flee this fight before switching explorers.`;
      } else {
        state.switchedExplorerWarning = "";
      }

      return true;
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
        "Choose an explorer from your roster (or fight in Manual mode), select any of the 48 Gamma World creatures or your saved Workshop creations above, and press Start Combat. You can also launch directly from the Bestiary, Workshop, or Referee Workbench."
      )
    );

    const playEmptyStateEl = el("div", { className: "combat-play-empty", hidden: true });
    const sceneStripHostEl = el("div", { className: "combat-scene-strip-host" });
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
    const actionBarEl = el("section", { className: "panel combat-action-bar is-sticky" });
    const logPanelEl = el("section", { className: "panel combat-log-panel" });

    const arenaRegionEl = el(
      "div",
      { className: "combat-arena-region", hidden: true },
      sceneStripHostEl,
      bannerHostEl,
      lastExchangeEl,
      actionBarEl,
      arenaGridEl,
      logPanelEl
    );

    container.append(hero, setupBarEl, emptyStateEl, playEmptyStateEl, arenaRegionEl);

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

    async function refreshWorkshopCreations() {
      try {
        const res = await apiJson("/api/workshop/saved");
        state.workshopCreations = Array.isArray(res?.items) ? res.items : [];
      } catch {
        state.workshopCreations = [];
      }
    }

    function renderCreatureSelect() {
      clearEl(creatureSelectEl);

      const bestiaryGroup = el("optgroup", {
        label: `Official Bestiary (${state.creatures.length})`,
      });
      for (const c of state.creatures) {
        bestiaryGroup.append(
          el(
            "option",
            { value: c.slug, selected: c.slug === state.selectedCreatureSlug },
            `${c.name} (AC ${c.stats.armor_class} · HD ${c.stats.hit_dice})`
          )
        );
      }
      creatureSelectEl.append(bestiaryGroup);

      if (Array.isArray(state.workshopCreations) && state.workshopCreations.length > 0) {
        const wsGroup = el("optgroup", {
          label: `Workshop Creations (${state.workshopCreations.length})`,
        });
        for (const item of state.workshopCreations) {
          const isRobot = item.workshop_kind === "robot";
          const acVal = item.combat_profile?.armor_class ?? item.stats?.armor_class ?? "?";
          const hdVal = item.combat_profile?.hit_dice ?? item.stats?.hit_dice ?? "?";
          const detailText = isRobot
            ? `Robot · AC ${acVal} · Stage ${formatStageRoman(item.security_stage || 1)}`
            : `Mutant · AC ${acVal} · HD ${hdVal}`;
          wsGroup.append(
            el(
              "option",
              { value: item.slug, selected: item.slug === state.selectedCreatureSlug },
              `${item.name} (${detailText})`
            )
          );
        }
        creatureSelectEl.append(wsGroup);
      }

      const allSlugs = new Set([
        ...state.creatures.map((c) => c.slug),
        ...state.workshopCreations.map((c) => c.slug),
      ]);
      if (state.selectedCreatureSlug && allSlugs.has(state.selectedCreatureSlug)) {
        creatureSelectEl.value = state.selectedCreatureSlug;
      } else if (state.creatures.length > 0) {
        state.selectedCreatureSlug = state.creatures[0].slug;
        creatureSelectEl.value = state.selectedCreatureSlug;
      } else if (state.workshopCreations.length > 0) {
        state.selectedCreatureSlug = state.workshopCreations[0].slug;
        creatureSelectEl.value = state.selectedCreatureSlug;
      }
    }

    /* --- Section renderers --- */
    function renderPlayEmptyState() {
      clearEl(playEmptyStateEl);
      if (state.active || !isPlayMode()) {
        playEmptyStateEl.hidden = true;
        return;
      }
      playEmptyStateEl.hidden = false;

      const activeChar = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
      const hasExp = Boolean(activeChar?.expedition_state);
      const navActions = [];
      if (activeChar && hasExp) {
        navActions.push(
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              onClick: () => ctx.navigate("#wasteland"),
            },
            "Return to Wasteland"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary",
              onClick: () => ctx.navigate("#haven"),
            },
            "Visit Haven Outpost"
          )
        );
      } else if (activeChar) {
        navActions.push(
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              onClick: () => ctx.navigate("#haven/gate"),
            },
            "Prepare at Haven Gate"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary",
              onClick: () => ctx.navigate("#haven"),
            },
            "Enter Haven Outpost"
          )
        );
      } else {
        navActions.push(
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              onClick: () => ctx.navigate("#explorer/welcome"),
            },
            "Choose or Roll Explorer"
          )
        );
      }

      const emptyBanner = renderSceneBanner({
        imageUrl: "/assets/images/ui/web/combat-hero.webp",
        eyebrow: "Gamma World · 2471 AD · Perimeter Clear",
        title: "No Active Ambush",
        subtitle: hasExp
          ? `${activeChar.name}'s perimeter in ${activeChar.expedition_state.sector_name || "the wasteland"} is quiet. Step back onto your sector chart to press deeper into the ruins.`
          : "All is quiet inside the stockade. Combat erupts naturally when wasteland beasts, raiders, or rogue Ancient robots cross your trail during an Expedition.",
        compact: true,
        actions: navActions,
      });

      const practiceSelect = el(
        "select",
        {
          id: "combat-practice-creature-select",
          onChange: (e) => {
            state.selectedCreatureSlug = e.currentTarget.value;
          },
        },
        ...state.creatures.map((c) =>
          el(
            "option",
            { value: c.slug, selected: c.slug === state.selectedCreatureSlug },
            `${c.name} (AC ${c.stats.armor_class} · HD ${c.stats.hit_dice})`
          )
        )
      );

      const practiceDetails = el(
        "details",
        { className: "panel", style: "margin-top: 12px;" },
        el(
          "summary",
          { style: "cursor: pointer; font-weight: 600; color: var(--gold);" },
          "Quick Practice Skirmish (Optional Sparring Test)"
        ),
        el(
          "div",
          { style: "margin-top: 12px; display: flex; flex-direction: column; gap: 10px;" },
          el(
            "p",
            { className: "muted", style: "margin: 0; font-size: 0.86rem;" },
            activeChar
              ? `Test ${activeChar.name}'s equipped weapons, mutations, and Companion Robot in a standalone 1978 skirmish against a Bestiary foe.`
              : "Select or create an Explorer first to run a practice skirmish."
          ),
          el(
            "div",
            { style: "display: flex; align-items: center; gap: 10px; flex-wrap: wrap;" },
            practiceSelect,
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary",
                disabled: state.busy || !activeChar || !state.selectedCreatureSlug,
                onClick: () =>
                  startNewCombat(state.selectedCreatureSlug, false, null, {
                    fromExpedition: false,
                    combatMode: "play",
                    returnRoute: hasExp ? "#wasteland" : "#haven",
                    returnLabel: hasExp ? "Return to Wasteland" : "Return to Haven Outpost",
                  }),
              },
              "Start Practice Skirmish"
            )
          )
        )
      );

      playEmptyStateEl.append(emptyBanner);
      if (state.error) {
        playEmptyStateEl.append(
          el("div", { className: "char-banner char-banner-error", role: "alert" }, state.error)
        );
      }
      if (state.creatures.length > 0) {
        playEmptyStateEl.append(practiceDetails);
      }
    }

    function renderSceneStrip() {
      if (!state.active) {
        if (state.sceneBannerSignature !== "") {
          state.sceneBannerSignature = "";
          clearEl(sceneStripHostEl);
        }
        return;
      }

      const ec =
        state.expeditionContext ||
        (state.fromExpedition
          ? buildExpeditionContextFromSheet(state.explorer, state.expeditionSector)
          : null);
      const target = ensureTargetSelected();
      const living = getLivingMonsters();
      const weatherMeta = ec?.weather || null;

      clearEl(sceneStripHostEl);
      sceneStripHostEl.append(
        renderTacticalArenaStage({
          combatState: ec && !state.expeditionContext ? { ...state, expeditionContext: ec } : state,
          character: state.explorer,
          companion: isCompanionActive() ? state.companionRobot : null,
          targetMonster: target,
          livingMonsters: living,
          totalMonsters: state.totalInitialCount || state.monsters.length,
          weatherMeta,
          busy: state.busy,
          onSelectTarget: (monIndex) => {
            if (state.busy || state.outcome) return;
            state.targetIndex = monIndex;
            persistCombatState();
            renderAll();
          },
        })
      );
      state.sceneBannerSignature = "arena-stage";
    }

    function renderSetupState() {
      const playMode = isPlayMode();
      document.body.classList.toggle("is-combat-active", Boolean(state.active));
      syncCombatAtmosphere();

      if (playMode) {
        hero.hidden = true;
        setupBarEl.hidden = true;
        emptyStateEl.hidden = true;
        renderPlayEmptyState();
      } else {
        playEmptyStateEl.hidden = true;
        hero.hidden = Boolean(state.active);
        setupBarEl.classList.toggle("is-compact", state.active);
        setupBarEl.hidden = Boolean(state.active && !state.setupDrawerOpen);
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
      }

      arenaRegionEl.hidden = !state.active;
      renderSceneStrip();
    }

    function renderBanner() {
      renderCombatBanner({
        bannerHostEl,
        state,
        playMode: isPlayMode(),
        isExplorerIncapacitated,
        onClaimAftermath: handleClaimAftermath,
        onRollAftermathBonus: handleRollAftermathBonus,
        onEndCombat: handleEndCombat,
        onOpenRelicExaminer: openAftermathRelicExaminer,
        onClearParalysis: () => {
          state.explorerParalyzed = false;
          state.paralysisTurnsRemaining = 0;
          state.exchangeSeq += 1;
          pushLog(`R${state.meleeRound}`, "Referee cleared paralysis status.", "info");
          renderAll();
        },
        onToggleSetupDrawer: () => {
          state.setupDrawerOpen = !state.setupDrawerOpen;
          renderSetupState();
          renderBanner();
          if (state.setupDrawerOpen) {
            refreshWorkshopCreations().then(renderCreatureSelect);
          }
        },
      });
    }

    function renderLastExchange() {
      renderLastExchangeStrip({ lastExchangeEl, logPanelEl, state });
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
      const effectivePs =
        (basePs + (state.stimDoseActive ? 3 : 0)) * (state.mentalPhysicalDoubleActive ? 2 : 1);
      const fatiguePenalty = computeWeaponFatiguePenalty(
        selectedWeapon,
        state.fatigueRound,
        effectivePs,
        Boolean(state.mentalPhysicalDoubleActive)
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

      const armorBadgeText = ex.equipped_armor
        ? `AC ${ex.armor_class} · ${ex.equipped_armor.name}`
        : `AC ${ex.armor_class}`;

      const header = el(
        "div",
        { className: "combat-panel-header" },
        portraitNode,
        el(
          "div",
          { className: "combat-panel-title-wrap" },
          el(
            "div",
            { className: "combat-panel-title-line" },
            el("h2", { className: "combat-panel-title" }, ex.name || "Manual Explorer"),
            el("span", { className: "muted combat-panel-sub" }, ex.character_type || "Explorer")
          ),
          el(
            "div",
            { className: "combat-badges-row" },
            el("span", { className: "badge badge-gold" }, armorBadgeText),
            ex.equipped_shield ? el("span", { className: "badge" }, "Shield (-1 AC)") : null,
            ex.id
              ? el("span", { className: "badge" }, `XP ${ex.xp || 0}`)
              : el("span", { className: "badge" }, "Manual")
          )
        )
      );

      /* Active Combat Status Badges + Passive Mutation Badges */
      const statusBadges = [];
      if (state.explorerParalyzed) {
        const pBadge =
          state.paralysisTurnsRemaining > 0
            ? `Paralyzed (${state.paralysisTurnsRemaining}t)`
            : "Paralyzed";
        statusBadges.push(el("span", { className: "badge badge-danger" }, pBadge));
      }
      if (isExplorerIncapacitated()) {
        statusBadges.push(
          el("span", { className: "badge badge-warn" }, `Incapacitated (${state.incapacitatedTurns}t)`)
        );
      }
      if (state.bleeding) {
        statusBadges.push(el("span", { className: "badge badge-danger" }, "Bleeding (-1/r)"));
      }
      if (state.willForceActive) {
        statusBadges.push(
          el(
            "span",
            { className: "badge badge-gold", title: "Next weapon hit deals 2x damage." },
            "Will Force (2x)"
          )
        );
      }
      if (state.mentalPhysicalDoubleActive) {
        statusBadges.push(
          el(
            "span",
            {
              className: "badge badge-gold",
              title: "Mental Control over Physical State: doubled PS & DX for combat.",
            },
            "2x PS/DX"
          )
        );
      }
      if (state.evasionTurns > 0) {
        const evLabel = state.evasionSource || "Invisibility";
        const evPen = Number(state.evasionPenalty || 2);
        statusBadges.push(
          el(
            "span",
            {
              className: "badge badge-barrier",
              title: `${evLabel}: enemies suffer -${evPen} to hit for ${state.evasionTurns} more turn(s).`,
            },
            `${evLabel} (-${evPen} foe · ${state.evasionTurns}t)`
          )
        );
      }
      if (state.lightWaveActive) {
        statusBadges.push(
          el(
            "span",
            { className: "badge badge-barrier", title: "Light Wave Manipulation negates laser attacks." },
            "Light Wave"
          )
        );
      }
      if (state.painReducerActive) {
        statusBadges.push(
          el(
            "span",
            {
              className: "badge badge-ok",
              title: "Pain Reducer: -2 physical damage and cancels pain vulnerability.",
            },
            "Pain Reducer"
          )
        );
      }
      if (state.mindBoosterActive) {
        const bonus = Number(state.mindBoosterBonus || 2);
        statusBadges.push(
          el("span", { className: "badge badge-barrier" }, `Mind Booster (+${bonus} MS)`)
        );
      }
      if (state.antiRadActive) {
        statusBadges.push(
          el(
            "span",
            { className: "badge badge-ok", title: "Anti-Radiation Serum blocks radiation attacks." },
            "Anti-Rad"
          )
        );
      }
      if (state.energyCloakActive) {
        statusBadges.push(
          el(
            "span",
            {
              className: "badge badge-barrier",
              title: "Energy Cloak halves incoming energy, laser, and radiation damage.",
            },
            "Energy Cloak"
          )
        );
      }
      if (state.acBuffTurns > 0 && state.acBuffBonus > 0) {
        statusBadges.push(
          el(
            "span",
            {
              className: "badge badge-barrier",
              title: `Temporary AC improvement of ${state.acBuffBonus} for ${state.acBuffTurns} turn(s).`,
            },
            `AC +${state.acBuffBonus} (${state.acBuffTurns}t)`
          )
        );
      }
      if (state.stimDoseActive) {
        statusBadges.push(
          el("span", { className: "badge badge-gold" }, "Stim Dose (+3 PS, +1 DX)")
        );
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

      const passiveBadges = Array.isArray(state.combatModifiers?.passive_badges)
        ? state.combatModifiers.passive_badges
        : null;
      if (passiveBadges && passiveBadges.length > 0) {
        for (const pb of passiveBadges) {
          if (!pb || !pb.label) continue;
          statusBadges.push(
            el(
              "span",
              {
                className: badgeClassFromTone(pb.tone),
                title: pb.detail || pb.label,
              },
              pb.label
            )
          );
        }
      } else if (!state.combatModifiers && explorerHasTotalCarapace()) {
        statusBadges.push(
          el("span", { className: "badge badge-ok" }, "Total Carapace (1/2 Dmg)")
        );
      }

      const nonCombatMuts = Array.isArray(state.combatModifiers?.non_combat_mutations)
        ? state.combatModifiers.non_combat_mutations
        : [];
      if (nonCombatMuts.length > 0) {
        statusBadges.push(
          el(
            "span",
            {
              className: "badge badge-muted",
              title: `Non-combat: ${nonCombatMuts.join(", ")}`,
            },
            `Non-combat (${nonCombatMuts.length})`
          )
        );
      }

      const statusRow =
        statusBadges.length > 0
          ? el("div", { className: "combat-status-pills" }, ...statusBadges)
          : null;

      const effectiveDxVal =
        (baseDx + (state.stimDoseActive ? 1 : 0)) * (state.mentalPhysicalDoubleActive ? 2 : 1);
      const effectivePsVal =
        effectivePs * (state.mentalPhysicalDoubleActive ? 2 : 1);
      const baseMs = attrs.mental_strength ?? 10;
      const effectiveMsVal = Math.min(
        18,
        Number(state.combatModifiers?.effective_ms ?? baseMs) + Number(state.mindBoosterBonus || 0)
      );

      const dxDisplay =
        effectiveDxVal !== baseDx
          ? `${effectiveDxVal}${state.mentalPhysicalDoubleActive ? " (2x)" : " (+1)"}`
          : baseDx;
      const psDisplay =
        effectivePsVal !== basePs
          ? `${effectivePsVal}${state.mentalPhysicalDoubleActive ? " (2x)" : " (+3)"}`
          : basePs;
      const msDisplay =
        effectiveMsVal !== baseMs
          ? `${effectiveMsVal} (${effectiveMsVal > baseMs ? "+" : ""}${effectiveMsVal - baseMs})`
          : baseMs;

      const statPills = el(
        "div",
        { className: "char-mod-grid combat-stat-pills" },
        makeStatPill(el, "DX", dxDisplay),
        makeStatPill(el, "PS", psDisplay),
        makeStatPill(el, "MS", msDisplay),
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
        const wFatigue = computeWeaponFatiguePenalty(
          w,
          state.fatigueRound,
          effectivePs,
          Boolean(state.mentalPhysicalDoubleActive)
        );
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
              persistCombatState();
              renderExplorerPanel();
              renderActionBar();
            },
          },
          el(
            "span",
            { className: "item-with-icon" },
            buildSharedItemIcon(
              { id: w.id, name: w.name, image_url: resolveWeaponIconUrl(w) },
              "weapon",
              "is-sm"
            ),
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

      const hasUsablePack =
        Array.isArray(state.usableInventory) && state.usableInventory.length > 0;
      const weaponHeaderNode = !hasUsablePack
        ? (() => {
            const weaponCondInput = el("input", {
              id: "combat-weapon-cond-toggle",
              type: "checkbox",
              disabled: state.busy,
            });
            weaponCondInput.checked = Boolean(state.checkArtifactCondition);
            weaponCondInput.addEventListener("change", () => {
              state.checkArtifactCondition = weaponCondInput.checked;
              persistCombatState();
              renderExplorerPanel();
            });
            return el(
              "div",
              { className: "combat-subhead-row" },
              el("h3", { className: "combat-subhead" }, "Active Weapon"),
              el(
                "div",
                { className: "combat-subhead-meta" },
                el(
                  "label",
                  {
                    className: `combat-pack-cond-toggle${state.checkArtifactCondition ? " is-on" : ""}`,
                    for: "combat-weapon-cond-toggle",
                    title: "Roll 1d100 vs artifact condition % on equipped artifact weapon attacks",
                  },
                  weaponCondInput,
                  el("span", {}, "Check Condition")
                )
              )
            );
          })()
        : el("h3", { className: "combat-subhead" }, "Active Weapon");

      const weaponsSectionChildren = [weaponHeaderNode, weaponButtons];

      if (!hasEquippedWeapons) {
        weaponsSectionChildren.push(
          el(
            "p",
            { className: "combat-outfitter-hint muted" },
            "No weapons equipped yet — using Improvised Club (WC 1 · 1-6). ",
            el(
              "a",
              { href: isPlayMode() ? "#haven/market" : "#explorer/sheet" },
              isPlayMode() ? "Visit Haven Quartermaster →" : "Equip Gear on Explorer Sheet →"
            )
          )
        );
      }

      /* Combat Pack (Usable Inventory) */
      let packSection = null;
      if (Array.isArray(state.usableInventory) && state.usableInventory.length > 0) {
        const playMode = isPlayMode();
      const combatEnded = Boolean(state.outcome);
        const explorerFallen = isExplorerFallen();
        const explorerParalyzed = Boolean(state.explorerParalyzed);
        const explorerIncapacitated = isExplorerIncapacitated();
        const target = ensureTargetSelected();
        const packList = el("div", { className: "combat-pack-list" });

        for (const item of state.usableInventory) {
          const actionType = getPackActionType(item);
          const legacyType = String(item.usable_type || "").toLowerCase();
          const isStim =
            legacyType === "stim_dose" ||
            String(item.display_name || item.inventory_name || "")
              .toLowerCase()
              .includes("stim dose");
          let btnLabel = getPackActionLabel(actionType);
          let btnClass = "btn btn-chip combat-pack-btn";
          let btnDisabled =
            state.busy || combatEnded || explorerFallen || explorerParalyzed || explorerIncapacitated;

          if (actionType === "throw_aoe" || actionType === "throw") {
            if (explorerParalyzed) {
              btnLabel = "Paralyzed";
            } else if (explorerIncapacitated) {
              btnLabel = "Incapacitated";
            }
            btnClass += " combat-pack-throw";
            btnDisabled =
              state.busy ||
              combatEnded ||
              explorerFallen ||
              explorerParalyzed ||
              explorerIncapacitated ||
              !target;
          } else if (actionType === "heal") {
            btnClass += " combat-pack-heal";
            const atFullHp = Number(ex.current_hp) >= Number(ex.max_hp);
            btnDisabled =
              state.busy ||
              (combatEnded && state.outcome !== "defeat") ||
              explorerIncapacitated ||
              atFullHp;
          } else if (actionType === "cure") {
            btnClass += " combat-pack-cure";
            btnDisabled = state.busy || combatEnded || explorerFallen || explorerIncapacitated;
          } else if (actionType === "buff") {
            if (isStim && state.stimDoseActive) {
              btnLabel = "Active";
            }
            btnClass += " combat-pack-stim";
            btnDisabled =
              state.busy ||
              combatEnded ||
              explorerFallen ||
              explorerParalyzed ||
              explorerIncapacitated ||
              (isStim && state.stimDoseActive);
          } else if (actionType === "defensive") {
            btnClass += " combat-pack-defensive";
            btnDisabled =
              state.busy ||
              combatEnded ||
              explorerFallen ||
              explorerParalyzed ||
              explorerIncapacitated;
          } else if (actionType === "reload") {
            btnClass += " combat-pack-reload";
            const itemNameLow = String(item.display_name || item.inventory_name || "").toLowerCase();
            const wantsPowered =
              item.target_is_powered !== undefined && item.target_is_powered !== null
                ? Boolean(item.target_is_powered)
                : itemNameLow.includes("energy cell");
            const hasDepletedMatch = (Array.isArray(ex.equipped_weapons) ? ex.equipped_weapons : []).some(
              (w) =>
                w &&
                Boolean(w.is_powered) === wantsPowered &&
                Number(w.max_shots || 0) > 0 &&
                w.shots_remaining !== null &&
                w.shots_remaining !== undefined &&
                Number(w.shots_remaining) < Number(w.max_shots)
            );
            if (!hasDepletedMatch) {
              btnLabel = "All Full";
            }
            btnDisabled =
              state.busy ||
              combatEnded ||
              explorerFallen ||
              explorerParalyzed ||
              explorerIncapacitated ||
              !hasDepletedMatch;
          } else if (actionType === "equip_weapon" || actionType === "equip_armor") {
            btnClass += " combat-pack-equip";
            btnDisabled =
              state.busy ||
              combatEnded ||
              explorerFallen ||
              explorerParalyzed ||
              explorerIncapacitated;
          }

          const itemTitle = item.display_name || item.inventory_name || "Pack Item";
          const itemSummary = item.summary || item.notes || "";
          const condChance =
            item.condition_chance !== null && item.condition_chance !== undefined
              ? Number(item.condition_chance)
              : null;
          const showCondBadge = condChance !== null && Number.isFinite(condChance) && condChance < 100;
          const condBadgeTitle = item.condition_label
            ? `Condition: ${item.condition_label} (${condChance}% chance of functioning)`
            : `${condChance}% chance of functioning`;

          packList.append(
            el(
              "div",
              { className: "combat-pack-row" },
                el(
                  "div",
                  { className: "item-with-icon combat-pack-info" },
                  buildSharedItemIcon(
                    {
                      id: item.catalog_id || undefined,
                      name: itemTitle,
                      image_url: item.image_url || item.weapon?.image_url || undefined,
                    },
                    resolvePackFallbackKind(item),
                    "is-sm"
                  ),
                  el(
                  "div",
                  { className: "combat-pack-copy" },
                  el(
                    "div",
                    { className: "combat-pack-title-line" },
                    el("strong", {}, itemTitle),
                    el("span", { className: "badge badge-gold" }, `x${item.quantity ?? 1}`),
                    item.reusable
                      ? el("span", { className: "badge badge-barrier" }, "Reusable")
                      : null,
                    showCondBadge
                      ? el(
                          "span",
                          { className: "badge badge-warn", title: condBadgeTitle },
                          `${condChance}%`
                        )
                      : null
                  ),
                  itemSummary
                    ? el("span", { className: "muted combat-pack-summary", title: itemSummary }, itemSummary)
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

        const condToggleInput = el("input", {
          id: "combat-pack-cond-toggle",
          type: "checkbox",
          disabled: state.busy,
        });
        condToggleInput.checked = Boolean(state.checkArtifactCondition);
        condToggleInput.addEventListener("change", () => {
          state.checkArtifactCondition = condToggleInput.checked;
          persistCombatState();
          renderExplorerPanel();
        });

        const condToggleEl = el(
          "label",
          {
            className: `combat-pack-cond-toggle${state.checkArtifactCondition ? " is-on" : ""}`,
            for: "combat-pack-cond-toggle",
            title: "Roll 1d100 vs artifact condition % on artifact weapon attacks or pack item use",
          },
          condToggleInput,
          el("span", {}, "Check Condition")
        );

        packSection = el(
          "div",
          { className: "combat-section-block combat-pack-section" },
          el(
            "div",
            { className: "combat-subhead-row" },
            el("h3", { className: "combat-subhead" }, "Combat Pack"),
            el(
              "div",
              { className: "combat-subhead-meta" },
              condToggleEl,
              el("span", { className: "badge" }, `${state.usableInventory.length} usable`)
            )
          ),
          packList
        );
      }

      const explorerChildren = [
        header,
        buildHpBar(el, ex.current_hp, ex.max_hp),
      ];
      if (state.forceFieldHp > 0) {
        explorerChildren.push(buildForceFieldBar(el, state.forceFieldHp, state.forceFieldMaxHp));
      }
      if (state.absorptionHp > 0) {
        explorerChildren.push(buildAbsorptionBar(el, state.absorptionHp, state.absorptionMaxHp));
      }
      if (state.leechedHp > 0) {
        explorerChildren.push(buildLeechedBar(el, state.leechedHp, state.leechedMaxHp));
      }
      if (statusRow) {
        explorerChildren.push(statusRow);
      }
      explorerPanelEl.classList.toggle("has-companion", Boolean(state.companionRobot));
      if (state.companionRobot) {
        explorerChildren.push(buildCompanionCombatStrip(el, state.companionRobot));
      }
      explorerChildren.push(
        statPills,
        el("div", { className: "combat-section-block" }, ...weaponsSectionChildren)
      );
      if (packSection) {
        explorerChildren.push(packSection);
      }

      explorerPanelEl.append(...explorerChildren);
      if (state.flashExplorer) {
        state.flashExplorer = false;
        triggerElementHitFlash(explorerPanelEl);
      }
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
          onError: (ev) => {
            ev.currentTarget.hidden = true;
          },
        }),
        el(
          "div",
          { className: "combat-panel-title-wrap" },
          el(
            "div",
            { className: "combat-panel-title-line" },
            el("h2", { className: "combat-panel-title" }, c.name),
            el("span", { className: "muted combat-panel-sub" }, c.base_species || "Mutant Creature")
          ),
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

      let clearanceStrip = null;
      const rc = state.robotClearance;
      if (rc && rc.applicable) {
        const rawStatus = String(rc.status || "hostile").toLowerCase();
        const statusTone =
          rawStatus === "authorized"
            ? "authorized"
            : rawStatus === "cautious"
              ? "cautious"
              : "hostile";
        const stageLabel = formatStageRoman(rc.explorer_stage_id || rc.robot_stage || 1);
        const statusText =
          statusTone === "authorized"
            ? `Authorized · Stage ${stageLabel}`
            : statusTone === "cautious"
              ? "Cautious · PSH"
              : "Hostile · Unauthorized";
        const canStandDownNow =
          Boolean(rc.can_stand_down) &&
          !state.outcome &&
          !isExplorerFallen() &&
          livingCount > 0;
        const standDownBtn = canStandDownNow
          ? el(
              "button",
              {
                type: "button",
                className: "btn btn-chip combat-clearance-btn",
                disabled: state.busy,
                title: rc.summary || "Transmit Stage I.D. security override to power down this unit peacefully.",
                onClick: handleRobotStandDown,
              },
              "Issue Stand-Down Order (Stage I.D.)"
            )
          : null;

        clearanceStrip = el(
          "div",
          {
            className: `combat-clearance-strip clearance-${statusTone}`,
            title: rc.summary || statusText,
          },
          el(
            "div",
            { className: "combat-clearance-copy" },
            el("strong", { className: "combat-clearance-label" }, statusText),
            rc.summary
              ? el("span", { className: "combat-clearance-summary" }, rc.summary)
              : null
          ),
          standDownBtn
        );
      }

      /* Structured Attack Routine, Traits & Tactics */
      const routineSummaryText = formatAttackRoutineSummary(p);
      const traits = collectMonsterTraits(p);

      const profileBoxChildren = [
        el(
          "div",
          { className: "combat-routine-line" },
          el("span", { className: "combat-routine-label" }, "Attacks"),
          el("strong", { className: "combat-routine-value" }, routineSummaryText)
        ),
      ];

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
            { className: "combat-tactics-note", title: p.special_tactics },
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

        const conditionPills = [];
        if (isAlive && Number(m.stunned_turns || 0) > 0) {
          conditionPills.push(
            el("span", { className: "badge badge-warn" }, `Stunned (${m.stunned_turns}t)`)
          );
        }
        if (isAlive && Number(m.tear_gas_turns || 0) > 0) {
          conditionPills.push(
            el("span", { className: "badge badge-barrier" }, `Tear Gas -2 (${m.tear_gas_turns}t)`)
          );
        }

        const hasEnergyScreen = Number(m.energy_screen_max_hp || 0) > 0;
        const energyScreenBar = hasEnergyScreen
          ? buildEnemyEnergyScreenBar(el, m.energy_screen_hp, m.energy_screen_max_hp)
          : null;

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
              persistCombatState();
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
              {
                className: `badge${
                  isTargeted
                    ? " badge-gold"
                    : m.stood_down
                      ? " badge-ok"
                      : !isAlive
                        ? " badge-danger"
                        : ""
                }`,
              },
              m.stood_down ? "Stood Down" : !isAlive ? "Defeated" : isTargeted ? "Target" : `AC ${m.ac}`
            )
          ),
          energyScreenBar,
          buildHpBar(el, m.current_hp, m.max_hp),
          conditionPills.length > 0
            ? el("div", { className: "combat-target-conditions" }, ...conditionPills)
            : null
        );
        targetsGrid.append(card);
        if (state.flashMonsterIndices.has(m.index)) {
          triggerElementHitFlash(card);
        }
      }
      state.flashMonsterIndices.clear();

      const panelChildren = [header];
      if (clearanceStrip) {
        panelChildren.push(clearanceStrip);
      }
      panelChildren.push(
        monsterProfileBox,
        el("h3", { className: "combat-subhead" }, "Select Target"),
        targetsGrid
      );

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

      const playMode = isPlayMode();
      const combatEnded = Boolean(state.outcome);
      const explorerFallen = isExplorerFallen();
      const explorerParalyzed = Boolean(state.explorerParalyzed);
      const explorerIncapacitated = isExplorerIncapacitated();
      const target = ensureTargetSelected();
      const selectedWeapon = ensureSelectedWeapon();
      const hasAmmoTrack =
        selectedWeapon.shots_remaining !== null &&
        selectedWeapon.shots_remaining !== undefined;
      const outOfAmmo = hasAmmoTrack && selectedWeapon.shots_remaining <= 0;
      const basePs = state.explorer.attributes?.physical_strength ?? 10;
      const effectivePs =
        (basePs + (state.stimDoseActive ? 3 : 0)) * (state.mentalPhysicalDoubleActive ? 2 : 1);
      const fatiguePenalty = computeWeaponFatiguePenalty(
        selectedWeapon,
        state.fatigueRound,
        effectivePs,
        Boolean(state.mentalPhysicalDoubleActive)
      );
      const fatiguedExhausted =
        fatiguePenalty > 0 && fatiguePenalty >= Number(selectedWeapon.weapon_class || 1);

      const canAttack =
        !state.busy &&
        !combatEnded &&
        !explorerFallen &&
        !explorerParalyzed &&
        !explorerIncapacitated &&
        Boolean(target) &&
        !outOfAmmo &&
        !fatiguedExhausted;
      const canRest =
        !state.busy &&
        !combatEnded &&
        !explorerFallen &&
        !explorerParalyzed &&
        !explorerIncapacitated &&
        getLivingMonsters().length > 0;
      const cnScore = state.explorer.attributes?.constitution ?? 10;

      let primaryActionBtn = null;
      let incapacitatedClearBtn = null;
      let emergencyFallbackBtn = null;
      let restHoldBtn = null;

      if (explorerParalyzed && !combatEnded && !explorerFallen) {
        primaryActionBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            disabled: state.busy,
            onClick: handleParalysisTurn,
          },
          `Struggle Against Paralysis (1d20 <= CN ${cnScore} · ${state.paralysisTurnsRemaining || 1}t)`
        );
      } else if (explorerIncapacitated && !combatEnded && !explorerFallen) {
        primaryActionBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-warn-primary",
            disabled: state.busy,
            onClick: handleIncapacitatedTurn,
          },
          `Endure Incapacitated Turn (${state.incapacitatedTurns}t left)`
        );
        incapacitatedClearBtn = !playMode
          ? el(
              "button",
              {
                type: "button",
                className: "btn btn-chip",
                disabled: state.busy,
                title: "Referee override: clear incapacitated status immediately.",
                onClick: () => {
                  state.incapacitatedTurns = 0;
                  state.exchangeSeq += 1;
                  pushLog(`R${state.meleeRound}`, "Referee cleared incapacitated status.", "info");
                  renderAll();
                },
              },
              "Clear (Referee)"
            )
          : null;
      } else if (fatiguedExhausted && !combatEnded && !explorerFallen) {
        primaryActionBtn = el(
          "button",
          {
            type: "button",
            id: "combat-rest-primary-btn",
            className: "btn btn-warn-primary",
            disabled: !canRest,
            title:
              "1978 p.21 Fatigue Recovery: rest 1 melee turn to lessen weapon fatigue by 1 and take a +1 AC defensive guard.",
            onClick: handleRestTurn,
          },
          "Catch Breath (-1 Fatigue · +1 AC)"
        );
        if (target) {
          emergencyFallbackBtn = el(
            "button",
            {
              type: "button",
              id: "combat-unarmed-fallback-btn",
              className: "btn btn-secondary btn-chip",
              disabled: state.busy || combatEnded || explorerFallen,
              title: "Emergency bare-handed strike (WC 1, 1d4 damage, no weapon fatigue).",
              onClick: () => handleWeaponAttack(UNARMED_FALLBACK_WEAPON),
            },
            "Unarmed Strike (1d4)"
          );
        }
      } else if (outOfAmmo && !combatEnded && !explorerFallen) {
        primaryActionBtn = el(
          "button",
          {
            type: "button",
            id: "combat-rest-primary-btn",
            className: "btn btn-warn-primary",
            disabled: !canRest,
            title:
              "Selected weapon is out of ammo. Hold position with +1 AC defensive guard while any companion robot fights.",
            onClick: handleRestTurn,
          },
          "Rest / Hold (+1 AC)"
        );
        if (target) {
          emergencyFallbackBtn = el(
            "button",
            {
              type: "button",
              id: "combat-unarmed-fallback-btn",
              className: "btn btn-secondary btn-chip",
              disabled: state.busy || combatEnded || explorerFallen,
              title: "Emergency bare-handed strike (WC 1, 1d4 damage, no ammo needed).",
              onClick: () => handleWeaponAttack(UNARMED_FALLBACK_WEAPON),
            },
            "Unarmed Strike (1d4)"
          );
        }
      } else {
        primaryActionBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            disabled: !canAttack,
            onClick: () => handleWeaponAttack(),
          },
          explorerFallen
            ? "Explorer Fallen"
            : target
              ? `Attack #${target.index} with ${selectedWeapon.name}`
              : "Attack with Weapon"
        );
        if (!combatEnded && !explorerFallen) {
          restHoldBtn = el(
            "button",
            {
              type: "button",
              id: "combat-rest-turn-btn",
              className: "btn btn-secondary btn-chip",
              disabled: !canRest,
              title:
                fatiguePenalty > 0
                  ? "1978 p.21: Sit out this turn to lessen weapon fatigue by 1 and take a +1 AC defensive guard."
                  : "Sit out your attack in a +1 AC defensive guard while waiting on cooldowns or letting your companion robot fight.",
              onClick: handleRestTurn,
            },
            fatiguePenalty > 0 ? "Catch Breath (-1)" : "Rest / Hold"
          );
        }
      }

      const endLabel = state.fromExpedition
        ? state.aftermath
          ? "Return to Wasteland"
          : "Flee to Wasteland"
        : playMode
          ? state.aftermath
            ? "Return to Haven"
            : "Retreat"
          : state.explorer.id && !state.aftermath
            ? "Flee / Save"
            : "End Combat";

      let autoToggleEl = null;
      if (!playMode) {
        const autoToggleInput = el("input", {
          id: "combat-auto-counter-toggle",
          type: "checkbox",
          disabled: state.busy,
        });
        autoToggleInput.checked = Boolean(state.autoCounterAttack);
        autoToggleInput.addEventListener("change", () => {
          state.autoCounterAttack = autoToggleInput.checked;
          persistCombatState();
          renderActionBar();
        });

        autoToggleEl = el(
          "label",
          {
            className: `combat-auto-toggle${state.autoCounterAttack ? " is-on" : ""}`,
            for: "combat-auto-counter-toggle",
            title:
              "When enabled, living monsters automatically counter-attack right after each explorer attack, throw, paralysis check, or mutation power.",
          },
          autoToggleInput,
          el("span", {}, "Auto Counter")
        );
      }

      const showProminentMonsterBtn = !state.autoCounterAttack || state.openingAmbushPending;
      const showMonsterTurnBtn = !playMode || state.openingAmbushPending;
      const monsterTurnBtnLabel = state.openingAmbushPending
        ? "Resolve Ambush"
        : state.autoCounterAttack
          ? "Monster Turn"
          : "Resolve Monster Turn";

      const monsterTurnBtn = showMonsterTurnBtn
        ? el(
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
          )
        : null;

      const fleeEndBtn =
        playMode && (combatEnded || explorerFallen)
          ? null
          : el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary combat-end-btn",
                disabled: state.busy,
                title: state.fromExpedition
                  ? state.aftermath
                    ? "Return to your Wasteland Expedition map."
                    : "Flee combat, save current wounds and companion status, and return to your Wasteland Expedition map."
                  : state.explorer.id && !state.aftermath
                    ? "Retreat and save current wounds to your Explorer sheet."
                    : "Close this combat session.",
                onClick: () =>
                  handleEndCombat({
                    saveWounds: !state.aftermath,
                    returnToExpedition: Boolean(state.fromExpedition),
                    victoryReturn: Boolean(state.fromExpedition && state.aftermath),
                    targetRoute: state.fromExpedition
                      ? "#wasteland"
                      : playMode
                        ? state.returnRoute || "#haven"
                        : null,
                  }),
              },
              endLabel
            );

      const discardRefereeBtn =
        !playMode && !state.aftermath
          ? el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary",
                disabled: state.busy,
                title:
                  "Referee scenario reset: closes combat without saving HP, ammo, armor, or inventory changes.",
                onClick: () =>
                  handleEndCombat({
                    saveWounds: false,
                    discardChanges: true,
                    endExpeditionOnDiscard: Boolean(state.fromExpedition),
                  }),
              },
              "Discard"
            )
          : null;

      const primaryRow = el(
        "div",
        { className: "combat-action-row" },
        primaryActionBtn,
        emergencyFallbackBtn,
        restHoldBtn,
        incapacitatedClearBtn,
        autoToggleEl,
        monsterTurnBtn,
        fleeEndBtn,
        discardRefereeBtn
      );

      const secondaryRowItems = [];

      const physicalPowers = getActivePhysicalPowers();
      if (physicalPowers.length > 0) {
        const chosenPhys = ensureSelectedPhysicalPower();
        const physUsed = chosenPhys ? isPowerUsed(chosenPhys.name) : false;
        const physKind = chosenPhys ? String(chosenPhys.kind || "") : "";
        const physIsBuff = physKind === "active_buff";
        const physIsHeal = physKind === "active_heal";
        const physIsSelf = physIsBuff || physIsHeal;
        const physSelect = el(
          "select",
          {
            id: "combat-physical-select",
            className: "combat-mental-select combat-power-select",
            disabled:
              state.busy || combatEnded || explorerFallen || explorerParalyzed || explorerIncapacitated,
          },
          ...physicalPowers.map((p) => {
            const used = isPowerUsed(p.name);
            return el(
              "option",
              {
                value: p.name,
                selected: chosenPhys && p.name === chosenPhys.name,
                disabled: used,
              },
              used ? `${p.name} (Used)` : p.name
            );
          })
        );
        physSelect.addEventListener("change", () => {
          state.selectedPhysicalPowerName = physSelect.value;
          renderActionBar();
        });

        const physBtnLabel = explorerParalyzed
          ? "Paralyzed"
          : explorerIncapacitated
            ? "Incapacitated"
            : physUsed
              ? "Used"
              : physIsHeal
                ? "Heal Self"
                : physIsBuff
                  ? "Activate Buff"
                  : "Use Power";

        secondaryRowItems.push(
          el(
            "div",
            { className: "combat-physical-group" },
            el("label", { className: "sr-only", for: "combat-physical-select" }, "Physical Power"),
            physSelect,
            el(
              "button",
              {
                type: "button",
                className: physIsSelf ? "btn btn-secondary combat-barrier-btn" : "btn btn-secondary",
                disabled:
                  state.busy ||
                  combatEnded ||
                  explorerFallen ||
                  explorerParalyzed ||
                  explorerIncapacitated ||
                  !chosenPhys ||
                  physUsed ||
                  (!physIsSelf && !target),
                title: chosenPhys?.summary || "Use active physical mutation power.",
                onClick: handlePhysicalPower,
              },
              physBtnLabel
            )
          )
        );
      }

      const mentalPowers = getActiveMentalPowers();
      if (mentalPowers.length > 0) {
        const chosenPower = ensureSelectedMutation();
        const chosenName = chosenPower ? chosenPower.name : "";
        const mentalUsed = chosenPower ? isPowerUsed(chosenName) : false;
        const blastRecharging = isMentalBlastOnCooldown(chosenName);
        const isSelfMental = isSelfTargetedMentalPower(chosenPower);
        const lowerChosen = String(chosenName || "").toLowerCase();
        const isBarrierStyled =
          lowerChosen.includes("force field") ||
          lowerChosen.includes("absorption") ||
          lowerChosen.includes("light wave") ||
          chosenPower?.kind === "active_defense" ||
          chosenPower?.kind === "active_buff";

        const mutSelect = el(
          "select",
          {
            id: "combat-mental-select",
            className: "combat-mental-select combat-power-select",
            disabled:
              state.busy || combatEnded || explorerFallen || explorerParalyzed || explorerIncapacitated,
          },
          ...mentalPowers.map((p) => {
            const used = isPowerUsed(p.name);
            let optionLabel = p.name;
            if (used) {
              optionLabel = `${p.name} (Used)`;
            } else if (
              isEscalatingMentalPower(p) &&
              state.lastStreakPower &&
              state.lastStreakPower.toLowerCase() === String(p.name).toLowerCase()
            ) {
              const streakDice = Math.min(10, Math.max(1, Number(state.cryoPyroStreak || 1)));
              optionLabel = `${p.name} (${streakDice}d6)`;
            }
            return el(
              "option",
              {
                value: p.name,
                selected: p.name === chosenName,
                disabled: used,
              },
              optionLabel
            );
          })
        );
        mutSelect.addEventListener("change", () => {
          state.selectedMutationName = mutSelect.value;
          renderActionBar();
        });

        const mentalBtnLabel = getMentalButtonLabel(chosenPower, {
          paralyzed: explorerParalyzed,
          incapacitated: explorerIncapacitated,
          used: mentalUsed,
          blastRecharging,
        });

        secondaryRowItems.push(
          el(
            "div",
            { className: "combat-mental-group" },
            el("label", { className: "sr-only", for: "combat-mental-select" }, "Mental Power"),
            mutSelect,
            el(
              "button",
              {
                type: "button",
                className: isBarrierStyled ? "btn btn-secondary combat-barrier-btn" : "btn btn-secondary",
                disabled:
                  state.busy ||
                  combatEnded ||
                  explorerFallen ||
                  explorerParalyzed ||
                  explorerIncapacitated ||
                  !chosenPower ||
                  mentalUsed ||
                  blastRecharging ||
                  (!isSelfMental && !target),
                title: chosenPower?.summary || "Use active mental mutation power.",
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
      const canUseMediKit =
        isWoundedRoster && !explorerIncapacitated && (!combatEnded || state.outcome === "defeat");
      const canUseStimDose =
        !combatEnded &&
        !explorerFallen &&
        !explorerParalyzed &&
        !explorerIncapacitated &&
        !state.stimDoseActive;

      if (canUseMediKit || canUseStimDose || state.stimDoseActive) {
        const fieldItems = [];
        if (canUseMediKit) {
          const hasMediKit = hasMediKitInInventory(state.explorer);
          fieldItems.push(
            el(
              "button",
              {
                type: "button",
                className: "btn btn-chip combat-heal-btn",
                disabled: state.busy || !hasMediKit,
                title: hasMediKit
                  ? "Use a Medi-Kit from inventory to heal 3d6 HP."
                  : "Requires a Medi-Kit in explorer inventory",
                onClick: () => handleHeal("medi_kit"),
              },
              "Use Medi-Kit (3d6)"
            )
          );
        }
        if (canUseStimDose) {
          const stimCount = countStimDosesInInventory(state.explorer);
          fieldItems.push(
            el(
              "button",
              {
                type: "button",
                className: "btn btn-chip combat-heal-btn",
                disabled: state.busy || stimCount === 0,
                title:
                  stimCount > 0
                    ? "1978 1E Stim Dose: consumes 1 Stim Dose from pack for +3 PS and +1 DX (1 hour; must rest 4 hours afterward or lose 1 PS permanently)."
                    : "Requires a Stim Dose in explorer inventory",
                onClick: handleUseStimDose,
              },
              stimCount === 0 ? "Stim Dose (0)" : `Stim Dose (${stimCount}) · +3 PS/+1 DX`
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

      const tacticalStrip = !combatEnded
        ? renderTacticalControlsStrip({
            tactical: state.tactical,
            currentRound: state.meleeRound,
            busy: state.busy,
            locked: combatEnded || explorerFallen || explorerParalyzed || explorerIncapacitated,
            onManeuver: handleTacticalManeuver,
            onProp: handleTerrainProp,
          })
        : null;

      let hijackBarEl = null;
      if (state.hijackEligible && !combatEnded) {
        const modeRaw = String(state.operationalMode || "programmed");
        const modeLabel = modeRaw.replace(/\b\w/g, (ch) => ch.toUpperCase());
        const stageLabel = state.securityStage ?? state.creature?.security_stage ?? 2;
        const cooldown = Math.max(0, Number(state.hijackCooldown || 0));
        const canBindCompanion = !isCompanionActive();

        const recruitCheckbox = canBindCompanion
          ? el("input", {
              type: "checkbox",
              id: "combat-hijack-recruit",
              checked: Boolean(state.hijackRecruitChecked),
              disabled: state.busy || cooldown > 0,
              onChange: () => {
                state.hijackRecruitChecked = Boolean(recruitCheckbox.checked);
              },
            })
          : null;
        if (recruitCheckbox) {
          recruitCheckbox.checked = Boolean(state.hijackRecruitChecked);
        }

        const hijackBtnLabel =
          cooldown > 0
            ? `⚡ Override Recharging (${cooldown} rd)`
            : "⚡ Hijack / Override Robot";

        hijackBarEl = el(
          "div",
          { id: "combat-hijack-bar", className: "combat-hijack-bar" },
          el(
            "div",
            { className: "combat-hijack-meta" },
            el(
              "span",
              { className: "badge robot-mode-pill" },
              `🤖 Mode: ${modeLabel} · Stage ${stageLabel}`
            ),
            cooldown > 0
              ? el(
                  "span",
                  { className: "badge badge-warn" },
                  `Cooldown: ${cooldown} rd`
                )
              : null
          ),
          el(
            "div",
            { className: "combat-hijack-controls" },
            recruitCheckbox
              ? el(
                  "label",
                  { className: "combat-hijack-recruit-label", for: "combat-hijack-recruit" },
                  recruitCheckbox,
                  "Bind as Companion"
                )
              : null,
            el(
              "button",
              {
                type: "button",
                id: "combat-hijack-robot-btn",
                className: "btn btn-secondary btn-sm combat-hijack-btn",
                disabled:
                  state.busy ||
                  explorerFallen ||
                  explorerParalyzed ||
                  explorerIncapacitated ||
                  !target ||
                  !state.explorer?.id ||
                  cooldown > 0,
                title:
                  cooldown > 0
                    ? `Anti-tamper lockout active (${cooldown} round(s) remaining).`
                    : !state.explorer?.id
                      ? "Save or select an explorer to attempt robotic hijack."
                      : "Attempt a 1978 robotic hijack / Stage I.D. override.",
                onClick: handleHijackRobot,
              },
              hijackBtnLabel
            )
          )
        );
      }

      if (tacticalStrip) {
        actionBarEl.append(tacticalStrip);
      }
      actionBarEl.append(primaryRow);
      if (hijackBarEl) {
        actionBarEl.append(hijackBarEl);
      }
      if (secondaryRowItems.length > 0) {
        actionBarEl.append(
          el("div", { className: "combat-action-row combat-action-row-secondary" }, ...secondaryRowItems)
        );
      }
    }

    function renderLog() {
      renderCombatLogPanel({ logPanelEl, state });
    }

    function renderAll() {
      renderSetupState();
      renderBanner();
      renderLastExchange();
      renderExplorerPanel();
      renderMonstersPanel();
      renderActionBar();
      renderLog();
      if (state.active) {
        persistCombatState();
        if (state.pendingFloatChips.length > 0) {
          const queued = state.pendingFloatChips.splice(0, state.pendingFloatChips.length);
          for (const chipSpec of queued) {
            spawnFloatingCombatChip(sceneStripHostEl, chipSpec);
          }
        }
      }
    }

    /* --- Automatic Companion Robot Turn Resolver (caller manages state.busy) --- */
    async function runCompanionAutoTurn({
      roundLabel,
      exchangeId = state.exchangeSeq,
    } = {}) {
      if (
        !state.companionRobot ||
        state.companionRobot.status === "destroyed" ||
        Number(state.companionRobot.current_hp || 0) <= 0 ||
        state.outcome ||
        !hasLivingMonsters()
      ) {
        return { acted: false };
      }

      const tag = roundLabel || `R${state.meleeRound}`;
      const payload = {
        companion_robot: state.companionRobot,
        living_monsters: serializeLivingMonsters(),
        target_index: state.targetIndex,
        explorer_name: state.explorer.name || "Explorer",
        explorer_hp: Number(state.explorer.current_hp ?? 0),
        explorer_max_hp: Number(state.explorer.max_hp ?? 1),
        medical_patch_used: Boolean(state.companionMedicalPatchUsed),
      };

      const res = await apiJson("/api/combat/companion-turn", {
        method: "POST",
        body: JSON.stringify(payload),
      });

      if (!res || !res.acted) {
        return res || { acted: false };
      }

      if (res.companion_robot) {
        state.companionRobot = deepClone(res.companion_robot);
      }
      if (res.medical_patch_used !== undefined) {
        state.companionMedicalPatchUsed = Boolean(res.medical_patch_used);
      }

      if (res.action_kind === "medical_patch" && Number(res.explorer_healed || 0) > 0) {
        ctx.audio?.playSfx("heal_chime");
        const nextExplorerHp =
          res.new_explorer_hp !== undefined && res.new_explorer_hp !== null
            ? Number(res.new_explorer_hp)
            : Math.min(
                Number(state.explorer.max_hp || 1),
                Number(state.explorer.current_hp || 0) + Number(res.explorer_healed || 0)
              );
        state.explorer.current_hp = nextExplorerHp;
        queueFloatChip("player", `+${Number(res.explorer_healed)} HP`, "ok");
        if (state.explorer.current_hp > 0) {
          state.explorerDefeated = false;
          if (state.outcome === "defeat") {
            state.outcome = null;
          }
        }
        persistCombatState();
        syncExplorerHudQuietly();
      } else if (res.action_kind === "attack") {
        ctx.audio?.playSfx("companion_chirp");
        const targetMon =
          state.monsters.find((m) => m.index === res.target_index) || ensureTargetSelected();
        if (targetMon) {
          const prevHp = Number(targetMon.current_hp || 0);
          const prevScreen = Number(targetMon.energy_screen_hp || 0);
          const nextScreenHp = res.target_new_energy_screen_hp ?? res.new_energy_screen_hp;
          if (nextScreenHp !== undefined && nextScreenHp !== null) {
            targetMon.energy_screen_hp = Math.max(0, Number(nextScreenHp));
            if (targetMon.energy_screen_hp < prevScreen) {
              ctx.audio?.playSfx("shield_block");
              state.flashMonsterIndices.add(targetMon.index);
              queueFloatChip("enemy", `🛡 Screen -${prevScreen - targetMon.energy_screen_hp}`, "barrier", 120);
            }
          }
          if (res.target_new_hp !== undefined && res.target_new_hp !== null) {
            targetMon.current_hp = Math.max(0, Number(res.target_new_hp));
            if (targetMon.current_hp < prevHp) {
              state.flashMonsterIndices.add(targetMon.index);
              queueFloatChip("enemy", `-${prevHp - targetMon.current_hp} HP`, "gold", 160);
            }
          }
          if (res.target_defeated || targetMon.current_hp <= 0) {
            targetMon.alive = false;
            targetMon.current_hp = 0;
            state.flashMonsterIndices.add(targetMon.index);
            queueFloatChip("enemy", "DEFEATED!", "gold", 260);
          } else if (Number(res.target_stunned_turns || 0) > 0) {
            targetMon.stunned_turns =
              Number(targetMon.stunned_turns || 0) + Number(res.target_stunned_turns);
          }
        }
        ensureTargetSelected();
      }

      const compTone =
        res.action_kind === "medical_patch"
          ? "heal"
          : res.hit
            ? "hit"
            : "miss";
      pushLogEntry({
        roundLabel: tag,
        tone: compTone,
        flavor: res.flavor_line || "",
        mechanics: res.mechanics_line || res.summary || "",
        text:
          res.log ||
          res.summary ||
          `${state.companionRobot?.name || "Companion Robot"} acted in support.`,
        exchangeId,
      });

      if (!hasLivingMonsters() && !state.outcome) {
        state.outcome = "victory";
        ctx.audio?.playSfx("victory");
        pushLogEntry({
          roundLabel: tag,
          tone: "victory",
          flavor: `All ${state.creature.name} lie defeated across the wasteland!`,
          mechanics: "Victory · Claim 1E XP, save HP, and roll salvage above",
          text: `All ${state.creature.name} defeated! Claim XP and roll salvage above.`,
          exchangeId,
        });
        await maybeAutoClaimVictoryAftermath();
      }

      return res;
    }

    /* --- Shared Monster Turn Resolver (caller manages state.busy) --- */
    async function executeMonsterTurn({
      roundLabel,
      isOpeningAmbush = false,
      exchangeId = state.exchangeSeq,
      extraAcGuardBonus = 0,
    } = {}) {
      const living = getLivingMonsters();
      if (living.length === 0 || state.outcome || isExplorerFallen()) {
        state.openingAmbushPending = false;
        return;
      }

      const tag = roundLabel || `R${state.meleeRound}`;
      const mods = state.combatModifiers;
      const baseMs = Number(mods?.effective_ms ?? state.explorer.attributes?.mental_strength ?? 10);
      const effectiveMs = Math.min(18, baseMs + Number(state.mindBoosterBonus || 0));

      const payload = {
        creature_slug: state.creature.slug,
        living_monsters: serializeLivingMonsters(),
        total_initial_count: state.totalInitialCount,
        character_name: state.explorer.name || "the explorer",
        character_ac: state.explorer.armor_class,
        character_cn: state.explorer.attributes?.constitution ?? 10,
        character_ms: effectiveMs,
        character_hp: state.explorer.current_hp,
        character_max_hp: state.explorer.max_hp,
        force_field_hp: state.forceFieldHp || 0,
        vehicle_shield_hp: Math.max(0, Number(state.vehicleShieldHp || 0)),
        vehicle_name: state.vehicleContext?.name || null,
        absorption_hp: state.absorptionHp || 0,
        leeched_hp: state.leechedHp || 0,
        character_bleeding: Boolean(state.bleeding),
        evasion_penalty: state.evasionTurns > 0 ? Number(state.evasionPenalty || 0) : 0,
        ac_buff_bonus:
          (state.acBuffTurns > 0 ? Number(state.acBuffBonus || 0) : 0) +
          Math.max(0, Number(extraAcGuardBonus || 0)),
        light_wave_active: Boolean(state.lightWaveActive),
        pain_reducer_active: Boolean(state.painReducerActive),
        anti_radiation_active: Boolean(state.antiRadActive),
        energy_cloak_active: Boolean(state.energyCloakActive),
        has_total_carapace: explorerHasTotalCarapace(),
        companion_robot: isCompanionActive() ? state.companionRobot : null,
        range_band: state.tactical.range_band,
        enemy_hit_penalty:
          state.tactical.enemy_blind_turns > 0 ? Number(state.tactical.enemy_blind_penalty || 0) : 0,
        tactical_ac_delta:
          (state.tactical.cover_turns > 0 ? Number(state.tactical.cover_ac_bonus || 0) : 0) +
          Number(state.tactical.evade_ac_bonus || 0) -
          Number(state.tactical.charge_ac_penalty || 0),
        save_hp: false,
      };
      if (mods) {
        payload.has_physical_reflection = Boolean(mods.has_physical_reflection);
        payload.has_mental_reflection = Boolean(mods.has_mental_reflection);
        payload.has_hemophilia = Boolean(mods.has_hemophilia);
        payload.has_no_poison_resistance = Boolean(mods.has_no_poison_resistance);
        payload.regen_per_turn = Number(mods.regen_per_turn || 0);
        payload.incoming_damage_mult = Number(mods.incoming_damage_mult ?? 1.0);
      }
      if (state.explorer.id) {
        payload.char_id = state.explorer.id;
      }

      const prevExplorerHp = Number(state.explorer.current_hp ?? 0);
      const prevForceFieldHp = Number(state.forceFieldHp ?? 0);
      const prevAbsorptionHp = Number(state.absorptionHp ?? 0);
      const prevCompScreenHp = Number(state.companionRobot?.energy_screen_hp ?? 0);

      const res = await apiJson("/api/combat/monster-turn", {
        method: "POST",
        body: JSON.stringify(payload),
      });

      state.openingAmbushPending = false;
      state.explorer.current_hp = res.new_character_hp;
      if (res.companion_robot) {
        state.companionRobot = deepClone(res.companion_robot);
      }
      if (res.companion_destroyed && state.companionRobot) {
        state.companionRobot.current_hp = 0;
        state.companionRobot.hit_points = 0;
        state.companionRobot.status = "destroyed";
      }
      if (res.remaining_force_field_hp !== undefined && res.remaining_force_field_hp !== null) {
        state.forceFieldHp = Math.max(0, Number(res.remaining_force_field_hp));
        if (state.forceFieldHp === 0) {
          state.forceFieldMaxHp = 0;
        }
      }
      if (res.remaining_absorption_hp !== undefined && res.remaining_absorption_hp !== null) {
        state.absorptionHp = Math.max(0, Number(res.remaining_absorption_hp));
        if (state.absorptionHp === 0) {
          state.absorptionMaxHp = 0;
        }
      }
      if (res.remaining_leeched_hp !== undefined && res.remaining_leeched_hp !== null) {
        state.leechedHp = Math.max(0, Number(res.remaining_leeched_hp));
        if (state.leechedHp === 0) {
          state.leechedMaxHp = 0;
        }
      }
      if (res.character_bleeding !== undefined) {
        state.bleeding = Boolean(res.character_bleeding);
      }

      const vehShieldAbsorbed = Math.max(0, Number(res.vehicle_shield_absorbed || 0));
      if (res.remaining_vehicle_shield_hp !== undefined && res.remaining_vehicle_shield_hp !== null) {
        state.vehicleShieldHp = Math.max(0, Number(res.remaining_vehicle_shield_hp));
      }

      const barrierBlocked =
        vehShieldAbsorbed > 0 ||
        state.forceFieldHp < prevForceFieldHp ||
        state.absorptionHp < prevAbsorptionHp ||
        Number(state.companionRobot?.energy_screen_hp ?? 0) < prevCompScreenHp ||
        (Array.isArray(res.log_lines) &&
          res.log_lines.some((ln) => /force field|absorption|energy screen|light wave|energy cloak|powered armor|vehicle.*shield/i.test(String(ln))));

      const lostExplorerHp = Math.max(0, prevExplorerHp - Number(state.explorer.current_hp ?? 0));
      if (vehShieldAbsorbed > 0) {
        queueFloatChip(
          "player",
          `🛡 -${vehShieldAbsorbed} ${state.vehicleContext?.name || "Vehicle"}`,
          "barrier",
          lostExplorerHp > 0 ? 40 : 180
        );
      }
      if (Number(state.explorer.current_hp) < prevExplorerHp) {
        state.flashExplorer = true;
        ctx.audio?.playSfx("monster_hit");
        queueFloatChip("player", `-${lostExplorerHp} HP`, "danger", 180);
      } else if (barrierBlocked) {
        ctx.audio?.playSfx("shield_block");
        if (vehShieldAbsorbed === 0) {
          queueFloatChip("player", "🛡 Absorbed", "barrier", 180);
        }
      } else {
        queueFloatChip("player", "EVADED", "ok", 180);
      }
      if (res.range_band) {
        state.tactical.range_band = String(res.range_band);
      }
      if (state.tactical.cover_turns > 0) {
        state.tactical.cover_turns = Math.max(0, state.tactical.cover_turns - 1);
        if (state.tactical.cover_turns === 0) {
          state.tactical.cover_ac_bonus = 0;
        }
      }
      if (state.tactical.enemy_blind_turns > 0) {
        state.tactical.enemy_blind_turns = Math.max(0, state.tactical.enemy_blind_turns - 1);
        if (state.tactical.enemy_blind_turns === 0) {
          state.tactical.enemy_blind_penalty = 0;
        }
      }
      state.tactical.charge_ac_penalty = 0;
      state.tactical.evade_ac_bonus = 0;
      refreshStanceLabel();
      syncExplorerHudQuietly();

      if (Array.isArray(res.monsters_status)) {
        for (const ms of res.monsters_status) {
          const m = state.monsters.find((item) => item.index === ms.index);
          if (!m) continue;
          const nextScreenHp =
            ms.energy_screen_hp ?? ms.new_energy_screen_hp ?? ms.target_new_energy_screen_hp;
          if (nextScreenHp !== undefined && nextScreenHp !== null) {
            m.energy_screen_hp = Math.max(0, Number(nextScreenHp));
          }
          const nextHp = ms.hp ?? ms.current_hp ?? ms.new_hp;
          if (nextHp !== undefined && nextHp !== null) {
            m.current_hp = Math.max(0, Number(nextHp));
            if (m.current_hp <= 0) {
              m.alive = false;
            }
          }
          if (ms.stunned_turns !== undefined && ms.stunned_turns !== null) {
            m.stunned_turns = Math.max(0, Number(ms.stunned_turns));
          }
          if (ms.tear_gas_turns !== undefined && ms.tear_gas_turns !== null) {
            m.tear_gas_turns = Math.max(0, Number(ms.tear_gas_turns));
          }
        }
      }

      if (state.evasionTurns > 0) {
        state.evasionTurns = Math.max(0, state.evasionTurns - 1);
        if (state.evasionTurns === 0) {
          state.evasionPenalty = 0;
          state.evasionSource = "";
        }
      }
      if (state.acBuffTurns > 0) {
        state.acBuffTurns = Math.max(0, state.acBuffTurns - 1);
        if (state.acBuffTurns === 0) {
          state.acBuffBonus = 0;
        }
      }
      if (state.hijackCooldown > 0) {
        state.hijackCooldown = Math.max(0, Number(state.hijackCooldown) - 1);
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
        persistCombatState();
        syncExplorerHudQuietly();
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

      const seenLogTexts = new Set();
      if (Array.isArray(res.log_entries) && res.log_entries.length > 0) {
        for (const entry of res.log_entries) {
          const fallbackText = entry.text || entry.flavor || entry.mechanics || "";
          if (fallbackText) seenLogTexts.add(String(fallbackText).trim());
          if (entry.flavor) seenLogTexts.add(String(entry.flavor).trim());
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
          if (line) seenLogTexts.add(String(line).trim());
          pushLogEntry({
            roundLabel: tag,
            tone: inferToneFromText(line),
            text: line,
            exchangeId,
          });
        }
      }

      if (res.monster_range_note && !seenLogTexts.has(String(res.monster_range_note).trim())) {
        seenLogTexts.add(String(res.monster_range_note).trim());
        pushLogEntry({
          roundLabel: tag,
          tone: "info",
          flavor: res.monster_range_note,
          mechanics: `Range band is now ${String(state.tactical.range_band || "mid").toUpperCase()}`,
          text: res.monster_range_note,
          exchangeId,
        });
      }

      if (Array.isArray(res.condition_events) && res.condition_events.length > 0) {
        for (const ev of res.condition_events) {
          if (!ev) continue;
          if (typeof ev === "string") {
            const clean = ev.trim();
            if (!clean || seenLogTexts.has(clean)) continue;
            seenLogTexts.add(clean);
            pushLogEntry({
              roundLabel: tag,
              tone: inferToneFromText(clean),
              text: clean,
              exchangeId,
            });
          } else if (typeof ev === "object") {
            const evFlavor = String(ev.flavor || ev.flavor_line || "").trim();
            const evMech = String(ev.mechanics || ev.mechanics_line || "").trim();
            const evText = String(ev.text || ev.log || ev.summary || evFlavor || evMech || "").trim();
            if (!evText || seenLogTexts.has(evText) || (evFlavor && seenLogTexts.has(evFlavor))) {
              continue;
            }
            seenLogTexts.add(evText);
            pushLogEntry({
              roundLabel: tag,
              tone: ev.tone || inferToneFromText(evText),
              flavor: evFlavor,
              mechanics: evMech,
              text: evText,
              exchangeId,
            });
          }
        }
      }

      if (res.companion_destroyed) {
        const robotName = state.companionRobot?.name || "Companion Robot";
        const robotMaxHp = getCompanionMaxHp(state.companionRobot);
        pushLogEntry({
          roundLabel: tag,
          tone: "danger",
          flavor: `${robotName} DESTROYED! You can roll a new companion robot on your Character Sheet after combat.`,
          mechanics: `Companion Destroyed · 0 / ${robotMaxHp} HP · Slot unlocked on Character Sheet`,
          text: `${robotName} DESTROYED! You can roll a new companion robot on your Character Sheet after combat.`,
          exchangeId,
        });
      }

      if (newlyParalyzedTurns > 0 && !state.outcome) {
        ctx.audio?.playSfx("hazard_alarm");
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
        ctx.audio?.playSfx("hazard_alarm");
        pushLogEntry({
          roundLabel: tag,
          tone: "danger",
          flavor: `${state.explorer.name} collapses in the dust!`,
          mechanics: "HP <= 0 · Attacks locked until stabilized or evacuated to Haven",
          text: `${state.explorer.name} has fallen! Stabilize with a Medi-Kit or evacuate to Haven Med-Bay above.`,
          exchangeId,
        });
      } else if (getLivingMonsters().length === 0) {
        state.outcome = "victory";
        ctx.audio?.playSfx("victory");
        pushLogEntry({
          roundLabel: tag,
          tone: "victory",
          flavor: `All ${state.creature.name} lie defeated across the wasteland!`,
          mechanics: "Victory · Claim 1E XP, save HP, and roll salvage above",
          text: `All ${state.creature.name} defeated! Claim XP and roll salvage above.`,
          exchangeId,
        });
        await maybeAutoClaimVictoryAftermath();
      } else if (res.morale && res.morale.retreated) {
        state.outcome = "retreated";
        ctx.audio?.playSfx("victory");
        await maybeAutoClaimVictoryAftermath();
      } else {
        ensureTargetSelected();
      }
    }

    /* --- Action handlers --- */
    async function startNewCombat(
      creatureSlug,
      wildFlag,
      individuals = null,
      {
        fromExpedition = false,
        expeditionSector = null,
        expeditionContext = null,
        combatMode = null,
        returnRoute = null,
        returnLabel = null,
        encounterKey = "",
        customCreature = null,
      } = {}
    ) {
      if (!creatureSlug || state.busy) return;
      const targetMode =
        combatMode ||
        (fromExpedition ? "play" : ctx.mode || (ctx.getAppMode ? ctx.getAppMode() : "play"));
      const activeSheet = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
      clearPersistedCombatState(targetMode, activeSheet?.id || null);
      state.busy = true;
      state.error = "";
      renderSetupState();

      try {
        const payload = {
          creature_slug: creatureSlug,
          wild: Boolean(wildFlag),
        };
        if (customCreature && typeof customCreature === "object") {
          payload.custom_creature = customCreature;
        }
        if (activeSheet && activeSheet.id) {
          payload.char_id = activeSheet.id;
        }
        if (Array.isArray(individuals) && individuals.length > 0) {
          payload.encounter_individuals = individuals;
        }
        const launchExpCtx =
          expeditionContext ||
          (fromExpedition
            ? buildExpeditionContextFromSheet(activeSheet, expeditionSector)
            : null);
        if (launchExpCtx?.terrain) {
          payload.terrain = launchExpCtx.terrain;
        }
        if (launchExpCtx?.weather?.id) {
          payload.weather_id = launchExpCtx.weather.id;
        }
        if (launchExpCtx?.scene_image) {
          payload.scene_image = launchExpCtx.scene_image;
        }
        payload.is_vault_delve = Boolean(launchExpCtx?.is_vault_delve);
        if (launchExpCtx?.is_vault_delve && launchExpCtx.vault_room_role) {
          payload.vault_room_role = launchExpCtx.vault_room_role;
        }

        const res = await apiJson("/api/combat/start", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        resetCombatState();
        state.active = true;
        state.combatId = res.combat_id || null;
        state.combatMode = targetMode;
        if (state.combatMode !== "referee" || fromExpedition) {
          state.autoCounterAttack = true;
        }
        state.initialCharId = activeSheet?.id || null;
        state.switchedExplorerWarning = "";
        state.fromExpedition = Boolean(fromExpedition);
        state.expeditionSector =
          expeditionSector || expeditionContext?.sector_name || activeSheet?.expedition_state?.sector_name || null;
        state.expeditionContext = launchExpCtx ? { ...launchExpCtx } : null;
        state.tactical = normalizeTacticalState(res.tactical_arena || null, state.expeditionContext);
        state.vehicleContext = res.vehicle_context ? deepClone(res.vehicle_context) : null;
        state.vehicleShieldHp = Math.max(0, Number(res.vehicle_context?.shield_hp || 0));
        state.encounterKey =
          encounterKey ||
          buildCombatEncounterKey({
            charId: activeSheet?.id || "",
            expeditionId: state.expeditionContext?.expedition_id || "",
            encounterId: state.expeditionContext?.encounter_id || "",
            sectorName: state.expeditionContext?.sector_name || state.expeditionSector || "",
            q: state.expeditionContext?.q,
            r: state.expeditionContext?.r,
            creatureSlug,
            encounterType: state.expeditionContext?.encounter_type || "",
          });
        state.returnRoute = returnRoute || (state.fromExpedition ? "#wasteland" : null);
        state.returnLabel = returnLabel || (state.fromExpedition ? "Return to Wasteland" : null);
        state.expeditionReturnSynced = false;
        state.isHavenSiege = Boolean(launchExpCtx?.is_haven_siege);
        state.siegeReturnSynced = false;
        state.setupDrawerOpen = false;
        syncCombatAtmosphere();
        state.meleeRound = res.melee_round || 1;
        state.fatigueRound = 1;
        state.exchangeSeq = 1;
        state.creature = res.creature;
        state.profile = res.profile;
        state.encounter = res.encounter;
        state.totalInitialCount = res.total_initial_count;
        state.initiative = res.initiative;
        state.robotClearance =
          res.robot_clearance && res.robot_clearance.applicable ? res.robot_clearance : null;
        state.isRobot = Boolean(
          res.is_robot ||
            res.hijack_eligible ||
            res.creature?.workshop_kind === "robot" ||
            res.creature?.security_stage !== undefined && res.creature?.security_stage !== null
        );
        state.hijackEligible = Boolean(res.hijack_eligible ?? state.isRobot);
        state.operationalMode = res.operational_mode || res.creature?.operational_mode || (state.isRobot ? "programmed" : null);
        state.securityStage =
          res.security_stage !== undefined && res.security_stage !== null
            ? Number(res.security_stage)
            : res.creature?.security_stage !== undefined && res.creature?.security_stage !== null
              ? Number(res.creature.security_stage)
              : state.isRobot
                ? 2
                : null;
        state.hijackCooldown = 0;
        state.hijackRecruitChecked = false;
        state.combatModifiers = res.combat_modifiers || res.character?.combat_modifiers || null;
        state.monsters = (res.monsters || []).map((m) => ({
          ...m,
          stunned_turns: Number(m.stunned_turns || 0),
          tear_gas_turns: Number(m.tear_gas_turns || 0),
          energy_screen_hp: Number(m.energy_screen_hp || 0),
          energy_screen_max_hp: Number(m.energy_screen_max_hp || 0),
        }));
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
        state.companionRobot = res.companion_robot ? deepClone(res.companion_robot) : null;
        state.companionMedicalPatchUsed = false;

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
          persistCombatState();
          syncExplorerHudQuietly();
        }
        state.selectedWeaponId = null;
        ensureSelectedWeapon();
        ensureSelectedPhysicalPower();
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

        if (
          state.openingAmbushPending &&
          state.autoCounterAttack &&
          !state.robotClearance?.can_stand_down
        ) {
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

    async function handleRobotStandDown() {
      if (
        state.busy ||
        state.outcome ||
        isExplorerFallen() ||
        !state.robotClearance?.can_stand_down
      ) {
        return;
      }

      state.busy = true;
      try {
        const rc = state.robotClearance;
        const stageNum = rc.explorer_stage_id || rc.robot_stage || 1;
        const stageRoman = formatStageRoman(stageNum);
        const robotStageRoman = formatStageRoman(rc.robot_stage || 1);

        for (const m of state.monsters) {
          if (m.alive && m.current_hp > 0) {
            m.stood_down = true;
            m.alive = false;
          }
        }

        state.stoodDownByClearance = true;
        state.openingAmbushPending = false;
        state.outcome = "victory";
        const exchangeId = ++state.exchangeSeq;
        ctx.audio?.playSfx("victory");

        pushLogEntry({
          roundLabel: `R${state.meleeRound}`,
          tone: "victory",
          flavor: `${state.explorer.name} transmits Stage ${stageRoman} I.D. clearance — ${state.creature.name} disengages weapons and enters standby mode!`,
          mechanics: `1978 Security Override · Stage ${stageRoman} I.D. >= Unit Stage ${robotStageRoman} · Encounter resolved without bloodshed`,
          text: `Security Override: ${state.creature.name} obeyed Stage ${stageRoman} I.D. stand-down order.`,
          exchangeId,
        });

        await maybeAutoClaimVictoryAftermath();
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

        resetCryoPyroStreak();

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
          ctx.audio?.playSfx("heal_chime");
          state.explorerParalyzed = false;
          state.paralysisTurnsRemaining = 0;
          await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });
        } else {
          ctx.audio?.playSfx("hazard_alarm");
          state.paralysisTurnsRemaining = Math.max(1, Number(res.turns_remaining || 1));
          await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });
          if (
            state.autoCounterAttack &&
            !state.outcome &&
            !isExplorerFallen() &&
            hasLivingMonsters()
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

    async function handleIncapacitatedTurn() {
      if (state.busy || state.outcome || isExplorerFallen() || !isExplorerIncapacitated()) return;

      const roundTag = `R${state.meleeRound}`;
      state.busy = true;
      state.error = "";
      renderActionBar();

      try {
        const exchangeId = ++state.exchangeSeq;
        const payload = {
          character_name: state.explorer.name || "Explorer",
          turns_remaining: Math.max(1, Number(state.incapacitatedTurns || 1)),
          melee_round: state.meleeRound,
        };
        if (state.explorer.id) {
          payload.char_id = state.explorer.id;
        }

        const res = await apiJson("/api/combat/incapacitated-turn", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        resetCryoPyroStreak();

        pushLogEntry({
          roundLabel: roundTag,
          tone: res.recovered ? "heal" : "hazard",
          flavor: res.flavor_line || "",
          mechanics: res.mechanics_line || res.summary || "",
          text: res.log_line || res.log || res.summary || "Endured incapacitated turn.",
          exchangeId,
        });

        state.meleeRound += 1;

        if (res.recovered || Number(res.turns_remaining || 0) <= 0) {
          state.incapacitatedTurns = 0;
        } else {
          state.incapacitatedTurns = Math.max(0, Number(res.turns_remaining));
        }

        await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });

        if (
          state.autoCounterAttack &&
          !state.outcome &&
          !isExplorerFallen() &&
          hasLivingMonsters()
        ) {
          await executeMonsterTurn({ roundLabel: roundTag, exchangeId });
        }
      } catch (err) {
        state.error = err.message || "Incapacitated turn failed.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleRestTurn() {
      if (
        state.busy ||
        state.outcome ||
        isExplorerFallen() ||
        state.explorerParalyzed ||
        isExplorerIncapacitated() ||
        getLivingMonsters().length === 0
      ) {
        return;
      }

      const selectedWeapon = ensureSelectedWeapon();
      const roundTag = `R${state.meleeRound}`;

      state.busy = true;
      state.error = "";
      renderActionBar();

      try {
        const exchangeId = ++state.exchangeSeq;
        const payload = {
          character_name: state.explorer.name || "Explorer",
          melee_round: state.meleeRound,
          fatigue_round: state.fatigueRound,
          ps_bonus: state.stimDoseActive ? 3 : 0,
          physical_strength: state.explorer.attributes?.physical_strength ?? 10,
          mental_physical_double: Boolean(state.mentalPhysicalDoubleActive),
          weapon: selectedWeapon,
        };
        if (state.explorer.id) {
          payload.char_id = state.explorer.id;
        }

        const res = await apiJson("/api/combat/rest-turn", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        state.fatigueRound = Math.max(1, Number(res.new_fatigue_round || 1));
        resetCryoPyroStreak();

        pushLogEntry({
          roundLabel: roundTag,
          tone: res.fatigue_before > 0 ? "heal" : "info",
          flavor: res.flavor_line || "",
          mechanics: res.mechanics_line || "",
          text: res.log_line || res.summary || "",
          exchangeId,
        });

        state.meleeRound += 1;

        await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });
        if (
          state.autoCounterAttack &&
          !state.outcome &&
          !isExplorerFallen() &&
          hasLivingMonsters()
        ) {
          await executeMonsterTurn({
            roundLabel: roundTag,
            exchangeId,
            extraAcGuardBonus: Number(res.ac_guard_bonus || 1),
          });
        }
      } catch (err) {
        state.error = err.message || "Rest turn failed.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleTacticalManeuver(maneuverId) {
      if (
        !state.active ||
        !maneuverId ||
        state.busy ||
        state.outcome ||
        isExplorerFallen() ||
        state.explorerParalyzed ||
        isExplorerIncapacitated()
      ) {
        return;
      }
      if (
        state.tactical.maneuver_used_round !== null &&
        Number(state.tactical.maneuver_used_round) === Number(state.meleeRound)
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
          maneuver: maneuverId,
          range_band: state.tactical.range_band,
          has_living_companion: isCompanionActive(),
          terrain_label:
            state.expeditionContext?.terrain_label ||
            (state.tactical.is_vault_delve ? "Ancient Vault" : "Wasteland"),
          character_name: state.explorer?.name || "Explorer",
          character_dx:
            Number(state.explorer?.attributes?.dexterity ?? 10) +
            (state.stimDoseActive ? 1 : 0),
        };
        if (state.explorer?.id) {
          payload.char_id = state.explorer.id;
        }

        const res = await apiJson("/api/combat/maneuver", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        state.tactical.maneuver_used_round = state.meleeRound;
        if (res.new_range_band) {
          state.tactical.range_band = String(res.new_range_band);
        }
        if (maneuverId === "advance_charge") {
          state.tactical.charge_hit_bonus = Math.max(0, Number(res.hit_bonus || 0));
          state.tactical.charge_damage_bonus = Math.max(0, Number(res.damage_bonus || 0));
          state.tactical.charge_ac_penalty = Math.max(0, Number(res.ac_penalty || 0));
        } else if (maneuverId === "take_cover") {
          state.tactical.cover_ac_bonus = Math.max(0, Number(res.ac_bonus || 2));
          state.tactical.cover_turns = Math.max(0, Number(res.cover_turns || 2));
        } else if (maneuverId === "aim_steady") {
          state.tactical.aim_hit_bonus = Math.max(0, Number(res.hit_bonus || 2));
        } else if (maneuverId === "fall_back" && res.success) {
          state.tactical.evade_ac_bonus = Math.max(0, Number(res.ac_bonus || 1));
        }
        if (res.stance_label) {
          state.tactical.stance_label = String(res.stance_label);
        } else {
          refreshStanceLabel();
        }

        ctx.audio?.playSfx("panel_shift");
        pushLogEntry({
          roundLabel: roundTag,
          tone: res.success === false ? "warn" : "barrier",
          flavor: res.flavor || "",
          mechanics: res.summary || res.roll_detail || "",
          text: res.summary || `${state.explorer?.name || "Explorer"} shifts position.`,
          exchangeId,
        });
        if (Array.isArray(res.floating_chips)) {
          res.floating_chips.forEach((chip, idx) => {
            queueFloatChip(chip.target || "player", chip.text, chip.tone || "gold", idx * 140);
          });
        }
        persistCombatState();
      } catch (err) {
        state.error = err.message || "Tactical maneuver failed.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleTerrainProp(propId) {
      if (
        !state.active ||
        !propId ||
        state.busy ||
        state.outcome ||
        isExplorerFallen() ||
        state.explorerParalyzed ||
        isExplorerIncapacitated()
      ) {
        return;
      }
      const prop = (state.tactical.terrain_props || []).find((p) => p.id === propId);
      if (!prop || prop.used) {
        return;
      }

      const target = ensureTargetSelected();
      const roundTag = `R${state.meleeRound}`;
      state.busy = true;
      state.error = "";
      renderActionBar();

      try {
        const exchangeId = ++state.exchangeSeq;
        const res = await apiJson("/api/combat/terrain-prop", {
          method: "POST",
          body: JSON.stringify({
            prop_id: propId,
            terrain: state.tactical.terrain_key || state.expeditionContext?.terrain || null,
            is_vault_delve: Boolean(state.tactical.is_vault_delve),
            range_band: state.tactical.range_band,
            living_monsters: serializeLivingMonsters(),
            target_index: target ? target.index : 0,
            character_name: state.explorer?.name || "Explorer",
          }),
        });

        prop.used = true;
        if (res.new_range_band) {
          state.tactical.range_band = String(res.new_range_band);
        }
        if (Number(res.cover_turns || 0) > 0) {
          state.tactical.cover_turns = Math.max(
            state.tactical.cover_turns,
            Number(res.cover_turns)
          );
          state.tactical.cover_ac_bonus = Math.max(
            state.tactical.cover_ac_bonus,
            Number(res.ac_bonus || 2)
          );
        }
        if (Number(res.enemy_blind_turns || 0) > 0) {
          state.tactical.enemy_blind_turns = Math.max(
            state.tactical.enemy_blind_turns,
            Number(res.enemy_blind_turns)
          );
          state.tactical.enemy_blind_penalty = Math.max(
            state.tactical.enemy_blind_penalty,
            Number(res.enemy_hit_penalty || 2)
          );
        }
        refreshStanceLabel();

        if (Array.isArray(res.affected_monsters) && res.affected_monsters.length > 0) {
          applyAffectedMonsters(res.affected_monsters, target, res);
        } else if (Array.isArray(res.living_monsters)) {
          applyAffectedMonsters(res.living_monsters, target, res);
        }

        ctx.audio?.playSfx(Number(res.total_damage || 0) > 0 ? "hit" : "artifact_ping");
        pushLogEntry({
          roundLabel: roundTag,
          tone: Number(res.total_damage || 0) > 0 ? "hit" : "barrier",
          flavor: res.flavor || "",
          mechanics: res.summary || "",
          text: res.summary || `${state.explorer?.name || "Explorer"} triggers ${prop.name}.`,
          exchangeId,
        });
        if (Array.isArray(res.floating_chips)) {
          res.floating_chips.forEach((chip, idx) => {
            queueFloatChip(chip.target || "enemy", chip.text, chip.tone || "gold", idx * 140);
          });
        }

        if (getLivingMonsters().length === 0) {
          state.outcome = "victory";
          ctx.audio?.playSfx("victory");
          pushLogEntry({
            roundLabel: roundTag,
            tone: "victory",
            flavor: `All ${state.creature.name} lie defeated across the wasteland!`,
            mechanics: "Victory · Claim 1E XP, save HP, and roll salvage above",
            text: `All ${state.creature.name} defeated! Claim XP and roll salvage above.`,
            exchangeId,
          });
          await maybeAutoClaimVictoryAftermath();
        } else {
          ensureTargetSelected();
        }
        persistCombatState();
      } catch (err) {
        state.error = err.message || "Failed to activate battlefield prop.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleWeaponAttack(weaponOverride = null) {
      const target = ensureTargetSelected();
      if (
        !target ||
        state.busy ||
        state.outcome ||
        isExplorerFallen() ||
        state.explorerParalyzed ||
        isExplorerIncapacitated()
      ) {
        return;
      }

      const isEmergencyOverride =
        weaponOverride && typeof weaponOverride === "object" && weaponOverride.id;
      const weapon = isEmergencyOverride ? weaponOverride : ensureSelectedWeapon();
      const usingFallback =
        Boolean(isEmergencyOverride) || (state.explorer.equipped_weapons || []).length === 0;
      const roundTag = `R${state.meleeRound}`;

      state.busy = true;
      state.error = "";
      renderActionBar();

      try {
        const exchangeId = ++state.exchangeSeq;
        const weaponIsRanged = isRangedWeaponClient(weapon);
        const tacHitBonus =
          Number(state.tactical.aim_hit_bonus || 0) +
          (weaponIsRanged ? 0 : Number(state.tactical.charge_hit_bonus || 0));
        const tacDmgBonus = weaponIsRanged ? 0 : Number(state.tactical.charge_damage_bonus || 0);
        const payload = {
          target_ac: target.ac,
          target_hp: target.current_hp,
          target_energy_screen_hp: Number(target?.energy_screen_hp || 0),
          melee_round: state.meleeRound,
          fatigue_round: state.fatigueRound,
          ps_bonus: state.stimDoseActive ? 3 : 0,
          dx_bonus: state.stimDoseActive ? 1 : 0,
          target_immunities: state.profile?.immunities || [],
          target_name: target.label || state.creature?.name || "the target",
          save_ammo: Boolean(state.explorer.id && !usingFallback),
          check_malfunction: Boolean(state.checkArtifactCondition),
          will_force_active: Boolean(state.willForceActive),
          mental_physical_double: Boolean(state.mentalPhysicalDoubleActive),
          intuition_active: true,
          range_band: state.tactical.range_band,
          tactical_hit_bonus: tacHitBonus,
          tactical_damage_bonus: tacDmgBonus,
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

        const prevTargetHp = Number(target.current_hp || 0);
        const prevTargetScreen = Number(target.energy_screen_hp || 0);

        const res = await apiJson("/api/combat/player-attack", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        const nextScreenHp = res.target_new_energy_screen_hp ?? res.new_energy_screen_hp;
        if (nextScreenHp !== undefined && nextScreenHp !== null) {
          target.energy_screen_hp = Math.max(0, Number(nextScreenHp));
        }
        const nextTargetHp = res.new_target_hp ?? res.target_new_hp;
        if (nextTargetHp !== undefined && nextTargetHp !== null) {
          target.current_hp = Math.max(0, Number(nextTargetHp));
        }
        if (res.target_defeated || target.current_hp <= 0) {
          target.alive = false;
          target.current_hp = 0;
        } else if (Number(res.target_stunned_turns || 0) > 0) {
          target.stunned_turns = Math.max(
            Number(target.stunned_turns || 0),
            Number(res.target_stunned_turns)
          );
        }

        if (res.range_band) {
          state.tactical.range_band = String(res.range_band);
        }
        state.tactical.aim_hit_bonus = 0;
        if (!weaponIsRanged) {
          state.tactical.charge_hit_bonus = 0;
          state.tactical.charge_damage_bonus = 0;
        }
        refreshStanceLabel();

        const screenAbsorbed = target.energy_screen_hp < prevTargetScreen;
        const scrAmt = Math.max(0, Number(res.screen_absorbed ?? (prevTargetScreen - target.energy_screen_hp)));
        const hpLost = Math.max(0, prevTargetHp - target.current_hp);
        const targetDamaged = target.current_hp < prevTargetHp || screenAbsorbed;
        if (targetDamaged) {
          state.flashMonsterIndices.add(target.index);
        }
        if (res.malfunctioned || res.can_attack === false) {
          ctx.audio?.playSfx("hazard_alarm");
          queueFloatChip("enemy", "JAMMED", "warn");
        } else if (screenAbsorbed && hpLost <= 0) {
          ctx.audio?.playSfx("shield_block");
          queueFloatChip("enemy", `🛡 Screen -${scrAmt}`, "barrier");
        } else if (res.hit) {
          ctx.audio?.playSfx(weapon?.is_powered ? "laser" : "hit");
          if (scrAmt > 0) {
            queueFloatChip("enemy", `🛡 Screen -${scrAmt}`, "barrier", 0);
          }
          const isCrit = Number(res.raw_roll) >= 20 || Boolean(res.instant_kill);
          queueFloatChip(
            "enemy",
            isCrit ? `★ CRIT! -${hpLost || res.damage || 0} HP` : `-${hpLost || res.damage || 0} HP`,
            isCrit ? "gold" : "danger",
            scrAmt > 0 ? 120 : 0
          );
          if (res.target_defeated || target.current_hp <= 0) {
            queueFloatChip("enemy", "DEFEATED!", "gold", 240);
          }
        } else {
          ctx.audio?.playSfx("dice_clack");
          queueFloatChip("enemy", "MISS", "muted");
        }

        if (res.consumed_will_force) {
          state.willForceActive = false;
        }
        resetCryoPyroStreak();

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

        const atkTone =
          res.malfunctioned || res.can_attack === false
            ? "hazard"
            : res.hit
              ? "hit"
              : "miss";
        const atkMechanics = [
          res.mechanics_line || "",
          res.range_note && !(res.mechanics_line || "").includes(res.range_note)
            ? res.range_note
            : "",
        ]
          .filter(Boolean)
          .join(" · ");
        pushLogEntry({
          roundLabel: roundTag,
          tone: atkTone,
          flavor: res.flavor_line || "",
          mechanics: atkMechanics,
          text: res.log_line || "",
          exchangeId,
        });

        if (!res.out_of_ammo) {
          state.meleeRound += 1;
          if (
            res.can_attack !== false &&
            !weapon.is_powered &&
            weapon.fatigue_key &&
            !state.mentalPhysicalDoubleActive
          ) {
            state.fatigueRound += 1;
          }
        }

        if (getLivingMonsters().length === 0) {
          state.outcome = "victory";
          ctx.audio?.playSfx("victory");
          pushLogEntry({
            roundLabel: roundTag,
            tone: "victory",
            flavor: `All ${state.creature.name} lie defeated across the wasteland!`,
            mechanics: "Victory · Claim 1E XP, save HP, and roll salvage above",
            text: `All ${state.creature.name} defeated! Claim XP and roll salvage above.`,
            exchangeId,
          });
          await maybeAutoClaimVictoryAftermath();
        } else {
          ensureTargetSelected();
          if (res.can_attack !== false && !res.out_of_ammo) {
            await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });
          }
          if (
            state.autoCounterAttack &&
            !state.outcome &&
            !isExplorerFallen() &&
            hasLivingMonsters() &&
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

    async function handlePhysicalPower() {
      const target = ensureTargetSelected();
      const chosenPhys = ensureSelectedPhysicalPower();
      const powerName = chosenPhys ? chosenPhys.name : "";
      const physKind = chosenPhys ? String(chosenPhys.kind || "") : "";
      const isSelfPhys = physKind === "active_buff" || physKind === "active_heal";
      if (
        !powerName ||
        (!isSelfPhys && !target) ||
        state.busy ||
        state.outcome ||
        isExplorerFallen() ||
        state.explorerParalyzed ||
        isExplorerIncapacitated() ||
        isPowerUsed(powerName)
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
          mutation_name: powerName,
          target_ac: target ? target.ac : state.profile?.armor_class ?? 10,
          target_hp: target ? target.current_hp : 10,
          target_energy_screen_hp: Number(target?.energy_screen_hp || 0),
          target_cn: 10,
          target_name: target?.label || state.creature?.name || "the target",
          target_immunities: state.profile?.immunities || [],
          living_monsters: serializeLivingMonsters(),
          melee_round: state.meleeRound,
          used_powers: [...state.usedPowers],
        };
        if (state.explorer.id) {
          payload.char_id = state.explorer.id;
        } else {
          payload.character = state.explorer;
        }

        const res = await apiJson("/api/combat/player-physical", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        if (res.blocked_reason) {
          pushLogEntry({
            roundLabel: roundTag,
            tone: "hazard",
            flavor: res.flavor_line || "",
            mechanics: res.mechanics_line || res.summary || "",
            text: res.log_line || res.log || res.blocked_reason,
            exchangeId,
          });
          return;
        }

        const physImpact = applyAffectedMonsters(res.affected_monsters, target, res);

        const healedHp = Math.max(0, Number(res.healed_hp || 0));
        if (
          res.new_character_hp !== undefined &&
          res.new_character_hp !== null &&
          Number.isFinite(Number(res.new_character_hp))
        ) {
          state.explorer.current_hp = Math.min(
            Number(state.explorer.max_hp || 9999),
            Math.max(0, Number(res.new_character_hp))
          );
          syncExplorerHudQuietly();
        }
        if (healedHp > 0) {
          queueFloatChip("player", `+${healedHp} HP`, "ok");
        }

        const barrierGain = Math.max(0, Number(res.barrier_hp_gained || 0));
        if (barrierGain > 0) {
          state.forceFieldHp = Math.max(0, Number(state.forceFieldHp || 0)) + barrierGain;
          state.forceFieldMaxHp = Math.max(
            Number(state.forceFieldMaxHp || 0),
            state.forceFieldHp
          );
          queueFloatChip("player", `🛡 +${barrierGain} Adaptive Barrier`, "barrier");
        }

        if (Number(res.evasion_turns_gained || 0) > 0) {
          state.evasionTurns = Math.max(state.evasionTurns, Number(res.evasion_turns_gained));
          state.evasionPenalty = Math.max(state.evasionPenalty, Number(res.evasion_penalty || 2));
          state.evasionSource = res.canonical_name || powerName || "Invisibility";
        }
        if (Number(res.ac_buff_bonus || 0) > 0 && Number(res.ac_buff_turns || 0) > 0) {
          state.acBuffBonus = Math.max(state.acBuffBonus, Number(res.ac_buff_bonus));
          state.acBuffTurns = Math.max(state.acBuffTurns, Number(res.ac_buff_turns));
        }

        if (res.power_marked_used) {
          markPowerUsed(res.canonical_name || res.mutation_name || powerName);
          ensureSelectedPhysicalPower();
        }
        resetCryoPyroStreak();

        let physTone = res.hit ? "hit" : "miss";
        if (res.kind === "active_heal" || healedHp > 0) {
          physTone = "heal";
          ctx.audio?.playSfx("heal_chime");
        } else if (
          res.kind === "active_buff" ||
          barrierGain > 0 ||
          Number(res.evasion_turns_gained || 0) > 0 ||
          Number(res.ac_buff_bonus || 0) > 0
        ) {
          physTone = "barrier";
          ctx.audio?.playSfx("shield_block");
        } else if (physImpact.screenHit) {
          ctx.audio?.playSfx("shield_block");
        } else if (res.hit || physImpact.damaged) {
          ctx.audio?.playSfx("signature");
        } else {
          ctx.audio?.playSfx("dice_clack");
        }

        pushLogEntry({
          roundLabel: roundTag,
          tone: physTone,
          flavor: res.flavor_line || "",
          mechanics: res.mechanics_line || res.summary || "",
          text: res.log_line || res.log || res.summary || `${state.explorer.name} used ${powerName}.`,
          exchangeId,
        });

        state.meleeRound += 1;

        if (getLivingMonsters().length === 0) {
          state.outcome = "victory";
          ctx.audio?.playSfx("victory");
          pushLogEntry({
            roundLabel: roundTag,
            tone: "victory",
            flavor: `All ${state.creature.name} lie defeated across the wasteland!`,
            mechanics: "Victory · Claim 1E XP, save HP, and roll salvage above",
            text: `All ${state.creature.name} defeated! Claim XP and roll salvage above.`,
            exchangeId,
          });
          await maybeAutoClaimVictoryAftermath();
        } else {
          ensureTargetSelected();
          await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });
          if (
            state.autoCounterAttack &&
            !state.outcome &&
            !isExplorerFallen() &&
            hasLivingMonsters()
          ) {
            await executeMonsterTurn({ roundLabel: roundTag, exchangeId });
          }
        }
      } catch (err) {
        state.error = err.message || "Physical mutation power failed.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleHijackRobot() {
      const target = ensureTargetSelected();
      if (
        !state.hijackEligible ||
        !target ||
        !state.explorer?.id ||
        state.busy ||
        state.outcome ||
        isExplorerFallen() ||
        state.explorerParalyzed ||
        isExplorerIncapacitated() ||
        Number(state.hijackCooldown || 0) > 0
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
          char_id: state.explorer.id,
          target_index: target.index,
          creature_slug: state.creature?.slug || state.selectedCreatureSlug || null,
          operational_mode: state.operationalMode || "programmed",
          security_stage:
            state.securityStage !== null && state.securityStage !== undefined
              ? Number(state.securityStage)
              : 2,
          monsters: deepClone(state.monsters),
          custom_creature: state.creature || null,
          recruit_if_vacant: Boolean(state.hijackRecruitChecked),
        };

        const res = await apiJson("/api/combat/hijack-robot", {
          method: "POST",
          body: JSON.stringify(payload),
        });

        if (Array.isArray(res.monsters)) {
          state.monsters = res.monsters.map((m) => ({
            ...m,
            stunned_turns: Number(m.stunned_turns || 0),
            tear_gas_turns: Number(m.tear_gas_turns || 0),
            energy_screen_hp: Number(m.energy_screen_hp || 0),
            energy_screen_max_hp: Number(m.energy_screen_max_hp || 0),
          }));
        }
        state.hijackCooldown = Math.max(0, Number(res.hijack_cooldown ?? 0));

        if (res.character) {
          if (
            res.character.current_hp !== undefined &&
            res.character.current_hp !== null
          ) {
            state.explorer.current_hp = Math.max(0, Number(res.character.current_hp));
          }
          if (Array.isArray(res.character.companions)) {
            state.explorer.companions = deepClone(res.character.companions);
          }
          if (res.recruited_companion) {
            state.companionRobot = deepClone(res.recruited_companion);
            state.hijackRecruitChecked = false;
          }
          if (typeof ctx.setActiveCharacter === "function") {
            await ctx.setActiveCharacter(res.character);
          }
          syncExplorerHudQuietly(res.character);
        } else if (res.recruited_companion) {
          state.companionRobot = deepClone(res.recruited_companion);
          state.hijackRecruitChecked = false;
        }

        const entries = Array.isArray(res.log_entries) ? res.log_entries : [];
        if (entries.length > 0) {
          for (const entry of entries) {
            pushLogEntry({
              roundLabel: roundTag,
              tone: entry.tone || (res.success ? "hit" : "hazard"),
              flavor: entry.flavor || "",
              mechanics: entry.mechanics || entry.text || "",
              text: entry.text || entry.mechanics || "",
              exchangeId,
            });
          }
        } else {
          pushLogEntry({
            roundLabel: roundTag,
            tone: res.success ? "hit" : "hazard",
            flavor: res.flavor_line || "",
            mechanics: res.mechanics_line || "",
            text: res.mechanics_line || "Robot hijack attempt resolved.",
            exchangeId,
          });
        }

        if (res.success) {
          ctx.audio?.playSfx("artifact_ping");
          queueFloatChip("enemy", "⚡ HIJACKED!", "ok");
          showToast(res.mechanics_line || "Robotic unit hijacked!", "ok", 3400);
        } else {
          ctx.audio?.playSfx("hazard_alarm");
          const dmg = Math.max(0, Number(res.feedback_damage || 0));
          if (dmg > 0) {
            queueFloatChip("player", `⚡ -${dmg} Shock`, "danger");
          }
          showToast(res.mechanics_line || "Robot override failed!", "danger", 3400);
        }

        if (Number(state.explorer.current_hp) <= 0) {
          state.explorerDefeated = true;
          state.outcome = "defeat";
          syncExplorerHudQuietly();
        } else if (getLivingMonsters().length === 0) {
          state.outcome = "victory";
          ctx.audio?.playSfx("victory");
          pushLogEntry({
            roundLabel: roundTag,
            tone: "victory",
            flavor: `All ${state.creature?.name || "hostile units"} neutralized or hijacked!`,
            mechanics: "Victory · Claim 1E XP, save HP, and roll salvage above",
            text: `All ${state.creature?.name || "hostile units"} neutralized! Claim XP and roll salvage above.`,
            exchangeId,
          });
          await maybeAutoClaimVictoryAftermath();
        } else {
          ensureTargetSelected();
        }

        persistCombatState();
      } catch (err) {
        state.error = err?.message || "Robot hijack attempt failed.";
        showToast(state.error, "danger", 3400);
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleMentalAttack() {
      const target = ensureTargetSelected();
      const chosenPower = ensureSelectedMutation();
      const mutationName = chosenPower ? chosenPower.name : "";
      const isSelfPower = isSelfTargetedMentalPower(chosenPower);
      if (
        (!isSelfPower && !target) ||
        !mutationName ||
        state.busy ||
        state.outcome ||
        isExplorerFallen() ||
        state.explorerParalyzed ||
        isExplorerIncapacitated() ||
        isPowerUsed(mutationName) ||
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
        const isSameStreak =
          state.lastStreakPower &&
          state.lastStreakPower.toLowerCase() === String(mutationName).toLowerCase();
        const streakToSend = isSameStreak ? Math.max(1, Number(state.cryoPyroStreak || 1)) : 1;

        const payload = {
          mutation_name: mutationName,
          target_ms: state.profile.mental_strength,
          target_hp: target ? target.current_hp : 10,
          target_energy_screen_hp: Number(target?.energy_screen_hp || 0),
          melee_round: state.meleeRound,
          last_mental_blast_round: state.lastMentalBlastRound,
          target_immunities: state.profile?.immunities || [],
          target_name: target?.label || state.creature?.name || "the target",
          used_powers: [...state.usedPowers],
          concentration_streak: streakToSend,
          living_monsters: serializeLivingMonsters(),
          ms_bonus: Number(state.mindBoosterBonus || 0),
          character_hp: Number(state.explorer.current_hp ?? 0),
          character_max_hp: Number(state.explorer.max_hp ?? 1),
          tactical_hit_bonus: Number(state.tactical.aim_hit_bonus || 0),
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
        ctx.audio?.playSfx("signature");

        if (res.blocked_reason || res.cooldown_blocked || res.on_cooldown || res.can_attack === false) {
          pushLogEntry({
            roundLabel: roundTag,
            tone: "hazard",
            flavor: res.flavor_line || "",
            mechanics: res.mechanics_line || res.summary || "",
            text: res.log_line || res.log || res.blocked_reason || "Mental power cannot be used right now.",
            exchangeId,
          });
          return;
        }

        state.tactical.aim_hit_bonus = 0;
        refreshStanceLabel();

        if (res.backfired) {
          const selfDmg = Math.max(0, Number(res.self_damage || 0));
          if (res.new_character_hp !== undefined && res.new_character_hp !== null) {
            state.explorer.current_hp = Math.max(0, Number(res.new_character_hp));
          } else if (selfDmg > 0) {
            state.explorer.current_hp = Math.max(0, Number(state.explorer.current_hp || 0) - selfDmg);
          }
          state.flashExplorer = true;
          ctx.audio?.playSfx("hazard_alarm");
          queueFloatChip("player", selfDmg > 0 ? `BACKFIRE -${selfDmg} HP` : "BACKFIRE!", "danger");
          syncExplorerHudQuietly();
          if (res.power_marked_used) {
            markPowerUsed(res.canonical_name || res.mutation_name || mutationName);
            ensureSelectedMutation();
          }
          resetCryoPyroStreak();

          const defeatedByBackfire = Number(state.explorer.current_hp) <= 0;
          if (defeatedByBackfire) {
            state.explorerDefeated = true;
            state.outcome = "defeat";
            persistCombatState();
            syncExplorerHudQuietly();
          }

          pushLogEntry({
            roundLabel: roundTag,
            tone: defeatedByBackfire ? "danger" : "hazard",
            flavor: res.flavor_line || "",
            mechanics: res.mechanics_line || res.summary || "",
            text: res.log_line || res.log || `${mutationName} backfired!`,
            exchangeId,
          });

          state.meleeRound += 1;

          if (defeatedByBackfire) {
            pushLogEntry({
              roundLabel: roundTag,
              tone: "danger",
              flavor: `${state.explorer.name} collapses in the dust!`,
              mechanics: "HP <= 0 · Mental backfire proved fatal",
              text: `${state.explorer.name} has fallen! Save wounds or discard the encounter above.`,
              exchangeId,
            });
          } else {
            await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });
            if (
              state.autoCounterAttack &&
              !state.outcome &&
              hasLivingMonsters()
            ) {
              await executeMonsterTurn({ roundLabel: roundTag, exchangeId });
            }
          }
          return;
        }

        const mentalImpact = applyAffectedMonsters(res.affected_monsters, target, res);
        if (mentalImpact.screenHit) {
          queueFloatChip("enemy", "🛡 Screen Hit", "barrier");
        }
        if (mentalImpact.damaged && !mentalImpact.screenHit) {
          const dmgVal = Math.max(0, Number(res.damage || 0));
          queueFloatChip("enemy", dmgVal > 0 ? `-${dmgVal} HP` : "HIT!", "gold");
        } else if (!isSelfPower && !res.hit && !mentalImpact.damaged && !mentalImpact.screenHit) {
          queueFloatChip("enemy", "RESISTED", "muted");
        }

        const ffGained = Number(res.force_field_hp_gained ?? res.force_field_hp ?? 0);
        if (ffGained > 0) {
          state.forceFieldHp = ffGained;
          state.forceFieldMaxHp = Math.max(state.forceFieldMaxHp, ffGained);
        }

        const absGained = Number(res.absorption_hp_gained || 0);
        if (absGained > 0) {
          state.absorptionHp = absGained;
          state.absorptionMaxHp = Math.max(state.absorptionMaxHp, absGained);
        }

        const leechGained = Number(res.leeched_hp_gained || 0);
        if (leechGained > 0) {
          state.leechedHp = Number(state.leechedHp || 0) + leechGained;
          state.leechedMaxHp = Math.max(state.leechedMaxHp, state.leechedHp);
        }

        if (res.new_character_hp !== undefined && res.new_character_hp !== null) {
          state.explorer.current_hp = Math.max(0, Number(res.new_character_hp));
        } else if (Number(res.healed_hp || 0) > 0) {
          state.explorer.current_hp = Math.min(
            Number(state.explorer.max_hp || 1),
            Number(state.explorer.current_hp || 0) + Number(res.healed_hp)
          );
        }

        if (res.caster_hp_dropped_to !== undefined && res.caster_hp_dropped_to !== null) {
          state.explorer.current_hp = Math.min(
            Number(state.explorer.current_hp || 0),
            Math.max(0, Number(res.caster_hp_dropped_to))
          );
        }

        if (Number(res.caster_incapacitated_turns || 0) > 0) {
          state.incapacitatedTurns = Math.max(
            state.incapacitatedTurns,
            Number(res.caster_incapacitated_turns)
          );
        }

        if (res.light_wave_activated) {
          state.lightWaveActive = true;
        }
        if (res.will_force_activated) {
          state.willForceActive = true;
        }
        if (res.mental_physical_double_activated) {
          state.mentalPhysicalDoubleActive = true;
        }
        if (Number(res.evasion_turns_gained || 0) > 0) {
          state.evasionTurns = Math.max(state.evasionTurns, Number(res.evasion_turns_gained));
          state.evasionPenalty = Math.max(state.evasionPenalty, Number(res.evasion_penalty || 2));
          state.evasionSource = res.light_wave_activated
            ? "Light Wave"
            : String(mutationName).toLowerCase().includes("teleport")
              ? "Teleport"
              : "Invisibility";
        }

        if (
          res.next_concentration_streak !== undefined &&
          res.next_concentration_streak !== null &&
          Number(res.next_concentration_streak) > 1
        ) {
          state.cryoPyroStreak = Math.min(10, Number(res.next_concentration_streak));
          state.lastStreakPower = res.canonical_name || res.mutation_name || mutationName;
        } else {
          resetCryoPyroStreak();
        }

        if (
          res.mental_blast_used ||
          String(mutationName).toLowerCase().includes("mental blast")
        ) {
          state.lastMentalBlastRound = state.meleeRound;
        }

        if (res.power_marked_used) {
          markPowerUsed(res.canonical_name || res.mutation_name || mutationName);
          ensureSelectedMutation();
        }

        if (Number(state.explorer.current_hp) <= 0) {
          state.explorerDefeated = true;
          state.outcome = "defeat";
          persistCombatState();
          syncExplorerHudQuietly();
        }

        let mentalTone = res.hit ? "hit" : "miss";
        if (
          ffGained > 0 ||
          absGained > 0 ||
          res.light_wave_activated ||
          res.will_force_activated ||
          res.mental_physical_double_activated ||
          Number(res.evasion_turns_gained || 0) > 0
        ) {
          mentalTone = "barrier";
          ctx.audio?.playSfx("shield_block");
        } else if (Number(res.healed_hp || 0) > 0 || leechGained > 0) {
          mentalTone = "heal";
          ctx.audio?.playSfx("heal_chime");
        } else if (Number(res.caster_incapacitated_turns || 0) > 0) {
          mentalTone = "hazard";
          ctx.audio?.playSfx("hazard_alarm");
        }
        syncExplorerHudQuietly();

        pushLogEntry({
          roundLabel: roundTag,
          tone: mentalTone,
          flavor: res.flavor_line || "",
          mechanics: res.mechanics_line || res.summary || "",
          text: res.log_line || res.log || res.summary || `${state.explorer.name} used ${mutationName}.`,
          exchangeId,
        });

        state.meleeRound += 1;

        if (getLivingMonsters().length === 0) {
          state.outcome = "victory";
          ctx.audio?.playSfx("victory");
          pushLogEntry({
            roundLabel: roundTag,
            tone: "victory",
            flavor: `All ${state.creature.name} lie defeated across the wasteland!`,
            mechanics: "Victory · Claim 1E XP, save HP, and roll salvage above",
            text: `All ${state.creature.name} defeated! Claim XP and roll salvage above.`,
            exchangeId,
          });
          await maybeAutoClaimVictoryAftermath();
        } else if (state.outcome === "defeat") {
          ctx.audio?.playSfx("hazard_alarm");
          pushLogEntry({
            roundLabel: roundTag,
            tone: "danger",
            flavor: `${state.explorer.name} collapses in the dust!`,
            mechanics: "HP <= 0 · Attacks locked until stabilized or evacuated to Haven",
            text: `${state.explorer.name} has fallen! Stabilize with a Medi-Kit or evacuate to Haven Med-Bay above.`,
            exchangeId,
          });
        } else {
          ensureTargetSelected();
          await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });
          if (
            state.autoCounterAttack &&
            !state.outcome &&
            !isExplorerFallen() &&
            hasLivingMonsters()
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
      const actionType = getPackActionType(item);
      const legacyType = String(item.usable_type || "").toLowerCase();
      const isStimItem =
        legacyType === "stim_dose" ||
        String(item.display_name || item.inventory_name || "")
          .toLowerCase()
          .includes("stim dose");
      const target = ensureTargetSelected();

      if (actionType === "throw" || actionType === "throw_aoe") {
        if (
          state.outcome ||
          isExplorerFallen() ||
          state.explorerParalyzed ||
          isExplorerIncapacitated() ||
          !target
        ) {
          return;
        }
      } else if (actionType === "heal") {
        if ((state.outcome && state.outcome !== "defeat") || isExplorerIncapacitated()) return;
      } else if (actionType === "cure") {
        if (state.outcome || isExplorerFallen() || isExplorerIncapacitated()) return;
      } else if (actionType === "buff") {
        if (
          state.outcome ||
          isExplorerFallen() ||
          state.explorerParalyzed ||
          isExplorerIncapacitated() ||
          (isStimItem && state.stimDoseActive)
        ) {
          return;
        }
      } else {
        if (
          state.outcome ||
          isExplorerFallen() ||
          state.explorerParalyzed ||
          isExplorerIncapacitated()
        ) {
          return;
        }
      }

      const roundTag = `R${state.meleeRound}`;
      state.busy = true;
      state.error = "";
      renderExplorerPanel();
      renderActionBar();

      try {
        const exchangeId = ++state.exchangeSeq;

        const prevWeaponIds = new Set(
          (state.explorer.equipped_weapons || []).map((w) => w.id)
        );
        const currentCombatPlayerHp = Math.max(
          0,
          Math.round(Number(state.explorer.current_hp ?? 0))
        );
        const preservedCombatHp = currentCombatPlayerHp;

        const activeConditions = [];
        if (state.explorerParalyzed) activeConditions.push("paralyzed");
        if (state.bleeding) activeConditions.push("bleeding");
        if (isExplorerIncapacitated()) activeConditions.push("incapacitated");

        const payload = {
          inventory_index: item.inventory_index,
          item_uid: item.item_uid || null,
          expected_revision: state.explorer?.inventory_revision ?? null,
          current_combat_hp: currentCombatPlayerHp,
          target_ac: target ? target.ac : state.profile?.armor_class ?? 10,
          target_hp: target ? target.current_hp : 10,
          target_energy_screen_hp: Number(target?.energy_screen_hp || 0),
          target_cn: 10,
          living_monsters: serializeLivingMonsters(),
          active_conditions: activeConditions,
          melee_round: state.meleeRound,
          ps_bonus: state.stimDoseActive ? 3 : 0,
          dx_bonus: state.stimDoseActive ? 1 : 0,
          target_immunities: state.profile?.immunities || [],
          target_name: target?.label || state.creature?.name || "the target",
          check_malfunction: Boolean(state.checkArtifactCondition),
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

        const resolvedAction = getPackActionType({
          action_type: res.action_type,
          usable_type: res.usable_type || item.usable_type,
        });
        const actionRes = res.action_result || {};

        if (Array.isArray(res.usable_inventory)) {
          state.usableInventory = res.usable_inventory;
        } else if (Array.isArray(res.character?.inventory)) {
          state.usableInventory = syncUsableInventoryWithPack(
            state.usableInventory,
            res.character.inventory
          );
        }

        const healedAmt = Number(res.healed_hp ?? actionRes.healed_hp ?? 0);
        const isHealingOutcome = !res.malfunctioned && (resolvedAction === "heal" || healedAmt > 0);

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
          if (
            res.character.inventory_revision !== undefined &&
            res.character.inventory_revision !== null
          ) {
            state.explorer.inventory_revision = res.character.inventory_revision;
          }
          // Never let stale res.character.current_hp overwrite live combat HP
          state.explorer.current_hp = preservedCombatHp;
        }

        if (res.malfunctioned) {
          ctx.audio?.playSfx("hazard_alarm");
          resetCryoPyroStreak();
          const malfRoll =
            res.malfunction_roll !== undefined && res.malfunction_roll !== null
              ? res.malfunction_roll
              : null;
          const condPct =
            res.condition_chance !== undefined && res.condition_chance !== null
              ? res.condition_chance
              : null;
          const fallbackMechanics =
            malfRoll !== null && condPct !== null
              ? `Artifact Malfunction · d100=${malfRoll} > ${condPct}% condition`
              : res.summary || "Artifact failed condition check";

          pushLogEntry({
            roundLabel: roundTag,
            tone: "hazard",
            flavor: res.flavor_line || actionRes.flavor_line || "",
            mechanics: res.mechanics_line || actionRes.mechanics_line || fallbackMechanics,
            text:
              res.log_line ||
              res.log ||
              `${res.item_name || item.display_name || "Artifact"} sputtered and malfunctioned!`,
            exchangeId,
          });

          state.meleeRound += 1;

          await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });

          if (
            state.autoCounterAttack &&
            !state.outcome &&
            !isExplorerFallen() &&
            hasLivingMonsters()
          ) {
            await executeMonsterTurn({ roundLabel: roundTag, exchangeId });
          }

          if (state.explorer.id && ctx.refreshRoster) {
            await ctx.refreshRoster();
          }
          return;
        }

        // Apply cured conditions (Cur-In Dose, etc.)
        const curedConditions = res.cured_conditions || actionRes.cured_conditions || [];
        if (Array.isArray(curedConditions)) {
          for (const cond of curedConditions) {
            const lc = String(cond || "").toLowerCase();
            if (lc.includes("paraly")) {
              state.explorerParalyzed = false;
              state.paralysisTurnsRemaining = 0;
            }
            if (lc.includes("bleed")) {
              state.bleeding = false;
            }
            if (lc.includes("incap")) {
              state.incapacitatedTurns = 0;
            }
          }
        }

        // Apply medical / device buffs (Pain Reducer, Mind Booster, Anti-Rad, Energy Cloak, Stim Dose)
        const buffApplied = res.buff_applied || actionRes.buff_applied;
        if (buffApplied && typeof buffApplied === "object") {
          if (buffApplied.pain_reducer) {
            state.painReducerActive = true;
          }
          if (Number(buffApplied.ms_bonus || 0) > 0) {
            state.mindBoosterActive = true;
            state.mindBoosterBonus = Math.max(
              Number(state.mindBoosterBonus || 0),
              Number(buffApplied.ms_bonus)
            );
          }
          if (buffApplied.anti_radiation) {
            state.antiRadActive = true;
          }
          if (buffApplied.energy_cloak) {
            state.energyCloakActive = true;
          }
          if (
            buffApplied.stim_dose ||
            Number(buffApplied.ps_bonus || 0) > 0 ||
            Number(buffApplied.dx_bonus || 0) > 0
          ) {
            state.stimDoseActive = true;
          }
        }

        // Apply Force Field barrier from Portent or defensive device
        const ffGained = Number(
          res.force_field_hp_gained ??
            actionRes.force_field_hp_gained ??
            res.force_field_hp ??
            actionRes.force_field_hp ??
            0
        );
        if (ffGained > 0) {
          state.forceFieldHp = Math.max(Number(state.forceFieldHp || 0), ffGained);
          state.forceFieldMaxHp = Math.max(Number(state.forceFieldMaxHp || 0), state.forceFieldHp);
        }

        resetCryoPyroStreak();

        const affectedMonsters = res.affected_monsters || actionRes.affected_monsters;
        const isThrowOutcome =
          resolvedAction === "throw" ||
          resolvedAction === "throw_aoe" ||
          (Array.isArray(affectedMonsters) && affectedMonsters.length > 0);

        if (isThrowOutcome) {
          const throwImpact = applyAffectedMonsters(affectedMonsters, target, { ...actionRes, ...res });

          const throwHit =
            res.hit !== undefined
              ? res.hit
              : actionRes.hit !== undefined
                ? actionRes.hit
                : Array.isArray(affectedMonsters) && affectedMonsters.length > 0;
          if (actionRes.can_attack === false || res.can_attack === false) {
            ctx.audio?.playSfx("hazard_alarm");
          } else if (throwImpact.screenHit) {
            ctx.audio?.playSfx("shield_block");
          } else if (throwHit || throwImpact.damaged) {
            ctx.audio?.playSfx("hit");
          } else {
            ctx.audio?.playSfx("dice_clack");
          }
          const throwTone =
            actionRes.can_attack === false || res.can_attack === false
              ? "hazard"
              : throwHit
                ? "hit"
                : "miss";
          pushLogEntry({
            roundLabel: roundTag,
            tone: throwTone,
            flavor: res.flavor_line || actionRes.flavor_line || "",
            mechanics: res.mechanics_line || actionRes.mechanics_line || res.summary || "",
            text:
              res.log_line ||
              res.log ||
              actionRes.log_line ||
              `${state.explorer.name} used ${res.item_name || item.display_name}.`,
            exchangeId,
          });

          state.meleeRound += 1;

          if (getLivingMonsters().length === 0) {
            state.outcome = "victory";
            ctx.audio?.playSfx("victory");
            pushLogEntry({
              roundLabel: roundTag,
              tone: "victory",
              flavor: `All ${state.creature.name} lie defeated across the wasteland!`,
              mechanics: "Victory · Claim 1E XP, save HP, and roll salvage above",
              text: `All ${state.creature.name} defeated! Claim XP and roll salvage above.`,
              exchangeId,
            });
            await maybeAutoClaimVictoryAftermath();
          } else {
            ensureTargetSelected();
            await runCompanionAutoTurn({ roundLabel: roundTag, exchangeId });
            if (
              state.autoCounterAttack &&
              !state.outcome &&
              !isExplorerFallen() &&
              hasLivingMonsters()
            ) {
              await executeMonsterTurn({ roundLabel: roundTag, exchangeId });
            }
          }
        } else if (isHealingOutcome) {
          ctx.audio?.playSfx("heal_chime");
          const nextMax = Math.max(
            1,
            Number(actionRes.max_hp ?? res.character?.max_hp ?? state.explorer.max_hp ?? 1)
          );
          const nextHp =
            res.new_combat_hp !== undefined && res.new_combat_hp !== null
              ? Number(res.new_combat_hp)
              : actionRes.new_combat_hp !== undefined && actionRes.new_combat_hp !== null
                ? Number(actionRes.new_combat_hp)
                : Math.min(nextMax, preservedCombatHp + Math.max(0, healedAmt));
          state.explorer.current_hp = Math.max(0, Math.min(nextMax, nextHp));
          state.explorer.max_hp = nextMax;
          if (state.explorer.current_hp > 0) {
            state.explorerDefeated = false;
            if (state.outcome === "defeat") {
              state.outcome = null;
            }
          }
          persistCombatState();
          syncExplorerHudQuietly();
          pushLogEntry({
            roundLabel: roundTag,
            tone: "heal",
            flavor: res.flavor_line || actionRes.flavor_line || "",
            mechanics: res.mechanics_line || actionRes.mechanics_line || res.summary || "",
            text: res.log_line || res.log || actionRes.note || `Used ${res.item_name}.`,
            exchangeId,
          });
        } else if (resolvedAction === "cure") {
          ctx.audio?.playSfx("heal_chime");
          pushLogEntry({
            roundLabel: roundTag,
            tone: "heal",
            flavor: res.flavor_line || actionRes.flavor_line || "",
            mechanics: res.mechanics_line || actionRes.mechanics_line || res.summary || "",
            text: res.log_line || res.log || `Used ${res.item_name}.`,
            exchangeId,
          });
        } else if (resolvedAction === "defensive" || ffGained > 0) {
          ctx.audio?.playSfx("shield_block");
          pushLogEntry({
            roundLabel: roundTag,
            tone: "barrier",
            flavor: res.flavor_line || actionRes.flavor_line || "",
            mechanics: res.mechanics_line || actionRes.mechanics_line || res.summary || "",
            text: res.log_line || res.log || `Activated ${res.item_name}.`,
            exchangeId,
          });
        } else if (resolvedAction === "buff" || String(res.usable_type || "") === "stim_dose") {
          ctx.audio?.playSfx("heal_chime");
          if (isStimItem || String(res.usable_type || "") === "stim_dose") {
            state.stimDoseActive = true;
          }
          pushLogEntry({
            roundLabel: roundTag,
            tone: "heal",
            flavor: res.flavor_line || actionRes.flavor_line || "",
            mechanics: res.mechanics_line || actionRes.mechanics_line || res.summary || "",
            text: res.log_line || res.log || `${state.explorer.name} used ${res.item_name}.`,
            exchangeId,
          });
        } else if (resolvedAction === "reload" || res.reloaded || actionRes.reloaded) {
          const itemNameLow = String(res.item_name || item.display_name || item.inventory_name || "").toLowerCase();
          ctx.audio?.playSfx(itemNameLow.includes("cell") ? "artifact_ping" : "panel_shift");
          ensureSelectedWeapon();
          persistCombatState();
          const reloadMsg =
            res.log_line ||
            res.log ||
            actionRes.summary ||
            res.summary ||
            `Reloaded using ${res.item_name || item.display_name}.`;
          showToast(reloadMsg, res.reusable_cell || actionRes.reusable_cell ? "gold" : "ok", 3200);
          pushLogEntry({
            roundLabel: roundTag,
            tone: "barrier",
            flavor: res.flavor_line || actionRes.flavor_line || "",
            mechanics: res.mechanics_line || actionRes.mechanics_line || res.summary || "",
            text: reloadMsg,
            exchangeId,
          });
        } else {
          ctx.audio?.playSfx("panel_shift");
          if (resolvedAction === "equip_weapon") {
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
            flavor: res.flavor_line || actionRes.flavor_line || "",
            mechanics: res.mechanics_line || actionRes.mechanics_line || res.summary || "",
            text: res.log_line || res.log || `Equipped ${res.item_name}.`,
            exchangeId,
          });
        }

        if (state.explorer.id && ctx.refreshRoster) {
          await ctx.refreshRoster();
        }
      } catch (err) {
        if (err?.status === 409 && state.explorer?.id) {
          const preservedCombatHp = Math.max(
            0,
            Math.round(Number(state.explorer.current_hp ?? 0))
          );
          try {
            const fresh = await apiJson(
              `/api/characters/${encodeURIComponent(state.explorer.id)}`
            );
            if (fresh && typeof fresh === "object") {
              if (Array.isArray(fresh.inventory)) {
                state.explorer.inventory = deepClone(fresh.inventory);
              }
              if (Array.isArray(fresh.usable_inventory)) {
                state.usableInventory = fresh.usable_inventory;
              } else if (Array.isArray(fresh.inventory)) {
                state.usableInventory = syncUsableInventoryWithPack(
                  state.usableInventory,
                  fresh.inventory
                );
              }
              if (Array.isArray(fresh.equipped_weapons)) {
                state.explorer.equipped_weapons = fresh.equipped_weapons.map((w) => ({ ...w }));
              }
              if ("equipped_armor" in fresh) {
                state.explorer.equipped_armor = fresh.equipped_armor
                  ? { ...fresh.equipped_armor }
                  : null;
              }
              if ("equipped_shield" in fresh) {
                state.explorer.equipped_shield = Boolean(fresh.equipped_shield);
              }
              if (fresh.armor_class !== undefined && fresh.armor_class !== null) {
                state.explorer.armor_class = fresh.armor_class;
              }
              if (
                fresh.inventory_revision !== undefined &&
                fresh.inventory_revision !== null
              ) {
                state.explorer.inventory_revision = fresh.inventory_revision;
              }
              state.explorer.current_hp = preservedCombatHp;
              ensureSelectedWeapon();
            }
          } catch {
            // Keep existing combat state if refresh fails
          }
          const msg = "Pack changed — refreshed latest inventory.";
          state.error = msg;
          showToast(msg, "warn");
          persistCombatState();
        } else {
          state.error = err.message || "Failed to use Combat Pack item.";
        }
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleUseStimDose() {
      const stimCount = countStimDosesInInventory(state.explorer);
      if (
        state.busy ||
        state.outcome ||
        isExplorerFallen() ||
        state.explorerParalyzed ||
        isExplorerIncapacitated() ||
        state.stimDoseActive ||
        stimCount <= 0
      ) {
        return;
      }

      const roundTag = `R${state.meleeRound}`;
      const preservedCombatHp = Number(state.explorer.current_hp ?? 0);

      if (!state.explorer.id) {
        // Manual non-persisted explorer with pack item
        const idx = (state.explorer.inventory || []).findIndex(
          (it) => it && Number(it.quantity ?? 1) > 0 && String(it.name || "").toLowerCase().includes("stim dose")
        );
        if (idx < 0) return;
        const nextQty = Number(state.explorer.inventory[idx].quantity ?? 1) - 1;
        if (nextQty <= 0) {
          state.explorer.inventory.splice(idx, 1);
        } else {
          state.explorer.inventory[idx].quantity = nextQty;
        }
        state.usableInventory = syncUsableInventoryWithPack(
          state.usableInventory,
          state.explorer.inventory
        );
        state.stimDoseActive = true;
        ctx.audio?.playSfx("heal_chime");
        const exchangeId = ++state.exchangeSeq;
        pushLogEntry({
          roundLabel: roundTag,
          tone: "heal",
          flavor: `${state.explorer.name} slams a Stim Dose auto-injector—adrenaline surges through mutated muscle!`,
          mechanics: "+3 PS, +1 DX for this encounter / 1 hour (rest 4 hrs afterward or -1 PS permanently)",
          text: `${state.explorer.name} injects a Stim Dose (+3 Physical Strength, +1 Dexterity for this combat session / 1 hour). Reminder: must rest 4 hours afterward or permanently lose 1 PS.`,
          exchangeId,
        });
        renderAll();
        return;
      }

      state.busy = true;
      state.error = "";
      renderActionBar();
      try {
        const exchangeId = ++state.exchangeSeq;
        const res = await apiJson("/api/combat/heal", {
          method: "POST",
          body: JSON.stringify({
            char_id: state.explorer.id,
            mode: "stim_dose",
          }),
        });

        state.stimDoseActive = true;
        if (Array.isArray(res.character?.inventory)) {
          state.explorer.inventory = deepClone(res.character.inventory);
          state.usableInventory = Array.isArray(res.usable_inventory)
            ? res.usable_inventory
            : syncUsableInventoryWithPack(state.usableInventory, res.character.inventory);
        }
        state.explorer.current_hp = preservedCombatHp;
        ctx.audio?.playSfx("heal_chime");
        syncExplorerHudQuietly();
        pushLogEntry({
          roundLabel: roundTag,
          tone: "heal",
          flavor:
            res.flavor_line ||
            `${state.explorer.name} slams a Stim Dose auto-injector—adrenaline surges through mutated muscle!`,
          mechanics:
            res.mechanics_line ||
            "+3 PS, +1 DX for this encounter / 1 hour (1 Stim Dose consumed · rest 4 hrs afterward or -1 PS permanently)",
          text:
            res.note ||
            `${state.explorer.name} injects a Stim Dose (+3 Physical Strength, +1 Dexterity for this combat session / 1 hour).`,
          exchangeId,
        });
        if (ctx.refreshRoster) {
          await ctx.refreshRoster();
        }
      } catch (err) {
        state.error = err.message || "Could not inject Stim Dose.";
        showToast(state.error, "danger", 3200);
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleHeal(mode) {
      if (
        !state.explorer.id ||
        state.busy ||
        (state.outcome && state.outcome !== "defeat")
      ) {
        return;
      }
      if (mode === "medi_kit" && !hasMediKitInInventory(state.explorer)) {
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
        ctx.audio?.playSfx("heal_chime");
        syncExplorerHudQuietly();
        if (Array.isArray(res.character?.inventory)) {
          state.explorer.inventory = deepClone(res.character.inventory);
          state.usableInventory = Array.isArray(res.usable_inventory)
            ? res.usable_inventory
            : syncUsableInventoryWithPack(state.usableInventory, res.character.inventory);
        } else if (Array.isArray(res.usable_inventory)) {
          state.usableInventory = res.usable_inventory;
        }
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

    async function performClaimAftermath() {
      await submitCombatAftermath({
        state,
        ctx,
        apiJson,
        persistCombatState,
        pushLogEntry,
      });
    }

    async function maybeAutoClaimVictoryAftermath() {
      if (
        !isPlayMode() ||
        !state.active ||
        !state.explorer?.id ||
        state.aftermath ||
        state.aftermathClaimed ||
        state.claimingAftermath ||
        (state.outcome !== "victory" && state.outcome !== "retreated")
      ) {
        return;
      }
      try {
        await performClaimAftermath();
      } catch (err) {
        state.error = err.message || "Could not automatically claim combat aftermath.";
      }
    }

    async function handleClaimAftermath() {
      if (
        !state.active ||
        state.busy ||
        state.claimingAftermath ||
        state.aftermathClaimed ||
        state.aftermath
      ) {
        return;
      }
      state.busy = true;
      state.error = "";
      renderBanner();

      try {
        await performClaimAftermath();
      } catch (err) {
        state.error = err.message || "Failed to claim combat aftermath.";
      } finally {
        state.busy = false;
        renderAll();
      }
    }

    async function handleRollAftermathBonus() {
      if (!state.explorer?.id || !state.aftermath || state.aftermathBonusBusy) return;
      state.aftermathBonusBusy = true;
      state.error = "";
      renderBanner();

      try {
        await rollCombatAftermathBonus({
          state,
          ctx,
          apiJson,
          pushLogEntry,
        });
      } catch (err) {
        state.error = err.message || "Failed to roll experience bonus.";
      } finally {
        state.aftermathBonusBusy = false;
        renderAll();
      }
    }

    async function handleEndCombat({
      saveWounds = true,
      discardChanges = false,
      returnToExpedition = false,
      victoryReturn = false,
      endExpeditionOnDiscard = false,
      defeatEndedExpedition = false,
      targetRoute = null,
    } = {}) {
      if (state.busy) return;
      state.busy = true;
      state.error = "";
      renderActionBar();

      const closingMode = isPlayMode() ? "play" : "referee";
      const wasFromExpedition = Boolean(state.fromExpedition);
      const wasHavenSiege = Boolean(state.isHavenSiege);
      const creatureName = state.creature?.name || "wasteland foe";
      const xpAwardedVal = Number(state.aftermath?.xp_awarded || 0);
      const targetId = state.initialCharId || null;
      const canPersistTarget = Boolean(
        targetId && state.explorer && state.explorer.id === targetId
      );
      const resolvedNavTarget =
        targetRoute ||
        ((defeatEndedExpedition || (wasHavenSiege && (state.outcome === "defeat" || state.explorerDefeated))) && isPlayMode()
          ? "#haven/bays"
          : wasHavenSiege
            ? "#haven"
            : wasFromExpedition && (returnToExpedition || victoryReturn || endExpeditionOnDiscard)
              ? "#wasteland"
              : null);

      try {
        if (canPersistTarget && !state.aftermath && !state.aftermathClaimed) {
          if (discardChanges) {
            const revertPatch = buildEndCombatRevertPatch(state);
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
            if (state.companionRobot) {
              await apiJson("/api/combat/sync-companion", {
                method: "POST",
                body: JSON.stringify({
                  char_id: targetId,
                  companion_robot_state: state.companionRobot,
                }),
              });
            }
          }
        }

        if (wasFromExpedition && canPersistTarget) {
          if (endExpeditionOnDiscard) {
            try {
              await apiJson("/api/expedition/end", {
                method: "POST",
                body: JSON.stringify({
                  char_id: targetId,
                  reason: `Combat against ${creatureName} discarded`,
                }),
              });
            } catch {
              // Ignore if expedition was already ended
            }
          } else if (defeatEndedExpedition && !state.expeditionReturnSynced) {
            const synced = await syncExpeditionCombatReturn({
              apiJson,
              charId: targetId,
              outcome: "defeat",
              creatureName,
              expeditionContext: state.expeditionContext,
              combatId: state.combatId,
            });
            if (synced) {
              state.expeditionReturnSynced = true;
            }
          } else if (
            (victoryReturn || state.outcome === "victory" || state.outcome === "retreated") &&
            !state.expeditionReturnSynced
          ) {
            const synced = await syncExpeditionCombatReturn({
              apiJson,
              charId: targetId,
              outcome: "victory",
              creatureName,
              xpAwarded: xpAwardedVal,
              expeditionContext: state.expeditionContext,
              combatId: state.combatId,
            });
            if (synced) {
              state.expeditionReturnSynced = true;
            }
          } else if (
            returnToExpedition &&
            !state.aftermath &&
            !state.aftermathClaimed &&
            !state.expeditionReturnSynced
          ) {
            const synced = await syncExpeditionCombatReturn({
              apiJson,
              charId: targetId,
              outcome: "fled",
              creatureName,
              expeditionContext: state.expeditionContext,
              combatId: state.combatId,
            });
            if (synced) {
              state.expeditionReturnSynced = true;
            }
          }
        }

        if (wasHavenSiege && canPersistTarget && !state.siegeReturnSynced) {
          const siegeOutcome =
            state.outcome === "victory" || state.outcome === "retreated" || victoryReturn
              ? "victory"
              : defeatEndedExpedition || state.outcome === "defeat" || state.explorerDefeated
                ? "defeat"
                : "fled";
          const siegeSynced = await syncHavenSiegeCombatReturn({
            apiJson,
            charId: targetId,
            outcome: siegeOutcome,
          });
          if (siegeSynced) {
            state.siegeReturnSynced = true;
          }
        }

        if (canPersistTarget) {
          if (ctx.refreshRoster) {
            await ctx.refreshRoster();
          }
          if (ctx.getActiveCharacter && ctx.setActiveCharacter) {
            const activeNow = ctx.getActiveCharacter();
            if (activeNow && activeNow.id === targetId) {
              const latestSheet = await ctx.setActiveCharacter(targetId);
              if (latestSheet && typeof ctx.refreshActiveExplorerHud === "function") {
                ctx.refreshActiveExplorerHud(latestSheet);
              }
            }
          }
        }

        const closingCharId = state.initialCharId || state.explorer?.id || null;
        resetCombatState();
        state.active = false;
        state.initialCharId = null;
        state.switchedExplorerWarning = "";
        state.fromExpedition = false;
        state.expeditionSector = null;
        state.expeditionContext = null;
        state.returnRoute = null;
        state.returnLabel = null;
        state.expeditionReturnSynced = false;
        state.isHavenSiege = false;
        state.siegeReturnSynced = false;
        state.setupDrawerOpen = false;
        state.initialExplorerHp = null;
        state.initialWeaponSnapshot = null;
        state.initialInventorySnapshot = null;
        state.initialArmorSnapshot = undefined;
        state.initialArmorClass = null;
        state.usableInventory = [];
        state.exchangeSeq = 0;
        state.creature = null;
        state.profile = null;
        state.encounter = null;
        state.monsters = [];
        state.log = [];
        state.error = "";
        clearPersistedCombatState(closingMode, closingCharId);

        if (resolvedNavTarget) {
          document.body.classList.remove("is-combat-active");
          ctx.audio?.playSfx("panel_shift");
          if (typeof ctx.navigate === "function") {
            ctx.navigate(resolvedNavTarget);
          } else {
            window.location.hash = resolvedNavTarget;
          }
          return;
        }
        state.explorer = cloneExplorerSheet(
          ctx.getActiveCharacter ? ctx.getActiveCharacter() : null
        );
        ensureSelectedWeapon();
        await refreshWorkshopCreations();
        renderCreatureSelect();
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
        if (!state.active) {
          if (isPlayMode() && nextId && restorePersistedCombatState("play", nextId)) {
            state.switchedExplorerWarning = "";
            renderCreatureSelect();
            renderAll();
            syncExplorerHudQuietly();
            if (state.outcome === "defeat") {
              showToast("Resumed defeated combat — stabilize or evacuate to Haven.", "danger", 3600);
            } else {
              showToast(`Resumed active combat (Round ${state.meleeRound})`, "gold", 3000);
            }
            return;
          }
          state.switchedExplorerWarning = "";
          state.explorer = cloneExplorerSheet(sheet);
          state.combatModifiers = null;
          state.selectedWeaponId = null;
          state.selectedPhysicalPowerName = "";
          state.selectedMutationName = "";
          ensureSelectedWeapon();
          ensureSelectedPhysicalPower();
          ensureSelectedMutation();
          if (isPlayMode()) {
            renderPlayEmptyState();
          }
          return;
        }
        if (
          isPlayMode() &&
          ((state.initialCharId && nextId !== state.initialCharId) ||
            (!state.initialCharId && nextId !== null))
        ) {
          persistCombatState();
          if (nextId && restorePersistedCombatState("play", nextId)) {
            state.switchedExplorerWarning = "";
            renderCreatureSelect();
            renderAll();
            syncExplorerHudQuietly();
            if (state.outcome === "defeat") {
              showToast("Resumed defeated combat — stabilize or evacuate to Haven.", "danger", 3600);
            } else {
              showToast(`Resumed active combat (Round ${state.meleeRound})`, "gold", 3000);
            }
            return;
          }
          resetCombatState();
          state.active = false;
          state.initialCharId = null;
          state.switchedExplorerWarning = "";
          state.fromExpedition = false;
          state.expeditionSector = null;
          state.expeditionContext = null;
          state.returnRoute = null;
          state.returnLabel = null;
          state.expeditionReturnSynced = false;
          state.isHavenSiege = false;
          state.siegeReturnSynced = false;
          state.creature = null;
          state.profile = null;
          state.encounter = null;
          state.monsters = [];
          state.log = [];
          state.explorer = cloneExplorerSheet(sheet);
          state.combatModifiers = null;
          state.selectedWeaponId = null;
          state.selectedPhysicalPowerName = "";
          state.selectedMutationName = "";
          ensureSelectedWeapon();
          ensureSelectedPhysicalPower();
          ensureSelectedMutation();
          document.body.classList.remove("is-combat-active");
          renderAll();
          return;
        }
        if (state.initialCharId && nextId !== state.initialCharId) {
          state.switchedExplorerWarning = `Combat is locked to ${state.explorer?.name || "this explorer"}. End or Flee this fight before switching explorers.`;
          renderBanner();
          return;
        }
        if (!state.initialCharId && nextId !== null) {
          state.switchedExplorerWarning = `Combat is locked to ${state.explorer?.name || "Manual Explorer"}. End or Flee this fight before switching explorers.`;
          renderBanner();
          return;
        }
        state.switchedExplorerWarning = "";
        if (sheet && state.initialCharId && nextId === state.initialCharId) {
          const preservedHp = state.explorer?.current_hp;
          const preservedWeapons = state.explorer?.equipped_weapons;
          const preservedInventory = state.explorer?.inventory;
          const preservedArmor = state.explorer?.equipped_armor;
          const preservedShield = state.explorer?.equipped_shield;
          const preservedAc = state.explorer?.armor_class;
          const refreshed = cloneExplorerSheet(sheet);
          if (preservedHp !== undefined && preservedHp !== null) {
            refreshed.current_hp = preservedHp;
          }
          if (Array.isArray(preservedWeapons)) {
            refreshed.equipped_weapons = preservedWeapons;
          }
          if (Array.isArray(preservedInventory)) {
            refreshed.inventory = preservedInventory;
          }
          if (preservedArmor !== undefined) {
            refreshed.equipped_armor = preservedArmor;
          }
          if (preservedShield !== undefined) {
            refreshed.equipped_shield = preservedShield;
          }
          if (preservedAc !== undefined && preservedAc !== null) {
            refreshed.armor_class = preservedAc;
          }
          state.explorer = refreshed;
          ensureSelectedWeapon();
          ensureSelectedPhysicalPower();
          ensureSelectedMutation();
          renderExplorerPanel();
          renderActionBar();
        }
        renderBanner();
      });
    }

    /* --- Load creatures & Workshop creations, then consume any pending launch handoff --- */
    renderExplorerSelect();

    const loadTasks = [refreshWorkshopCreations()];
    if (!cachedCreatures) {
      loadTasks.push(
        apiJson("/api/creatures")
          .then((list) => {
            cachedCreatures = Array.isArray(list)
              ? [...list].sort((a, b) => a.name.localeCompare(b.name))
              : [];
          })
          .catch((err) => {
            state.error = err.message || "Failed to load creatures.";
            cachedCreatures = [];
          })
      );
    }
    await Promise.all(loadTasks);

    state.creatures = cachedCreatures || [];
    const pending = ctx.consumePendingCombat ? ctx.consumePendingCombat() : null;
    const storedExpeditionCtx = pending?.fromExpedition ? consumeStoredExpeditionContext() : null;
    const activeSheetAtMount = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
    let resumedExistingCombat = false;
    let resolvedPendingEncounterKey = "";
    let resolvedPendingExpCtx = null;
    let resolvedPendingMode = state.combatMode;

    if (pending && pending.creatureSlug) {
      resolvedPendingMode =
        pending.mode || (pending.fromExpedition ? "play" : state.combatMode);
      resolvedPendingExpCtx =
        pending.expeditionContext ||
        storedExpeditionCtx ||
        (pending.fromExpedition
          ? buildExpeditionContextFromSheet(activeSheetAtMount, pending.expeditionSector)
          : null);
      const pendingSector =
        resolvedPendingExpCtx?.sector_name ||
        pending.expeditionSector ||
        activeSheetAtMount?.expedition_state?.sector_name ||
        "";
      const pendingQ =
        resolvedPendingExpCtx?.q !== undefined && resolvedPendingExpCtx?.q !== null
          ? resolvedPendingExpCtx.q
          : activeSheetAtMount?.expedition_state?.current_q;
      const pendingR =
        resolvedPendingExpCtx?.r !== undefined && resolvedPendingExpCtx?.r !== null
          ? resolvedPendingExpCtx.r
          : activeSheetAtMount?.expedition_state?.current_r;
      resolvedPendingEncounterKey =
        pending.encounterKey ||
        buildCombatEncounterKey({
          charId: activeSheetAtMount?.id || "",
          expeditionId: resolvedPendingExpCtx?.expedition_id || "",
          encounterId: resolvedPendingExpCtx?.encounter_id || "",
          sectorName: pendingSector,
          q: pendingQ,
          r: pendingR,
          creatureSlug: pending.creatureSlug,
          encounterType: resolvedPendingExpCtx?.encounter_type || "",
        });

      const existingPlaySnap =
        resolvedPendingMode !== "referee"
          ? getActivePlayCombatSnapshot({
              charId: activeSheetAtMount?.id || null,
              expeditionId: resolvedPendingExpCtx?.expedition_id || "",
              encounterId: resolvedPendingExpCtx?.encounter_id || "",
              encounterKey: resolvedPendingEncounterKey,
              sectorName: pendingSector,
              q: pendingQ,
              r: pendingR,
              creatureSlug: pending.creatureSlug,
            })
          : null;
      const matchesExistingPlay =
        existingPlaySnap &&
        doesPlayCombatSnapshotMatch(existingPlaySnap, {
          charId: activeSheetAtMount?.id || null,
          expeditionId: resolvedPendingExpCtx?.expedition_id || "",
          encounterId: resolvedPendingExpCtx?.encounter_id || "",
          encounterKey: resolvedPendingEncounterKey,
          sectorName: pendingSector,
          q: pendingQ,
          r: pendingR,
          creatureSlug: pending.creatureSlug,
        });

      if (matchesExistingPlay && restorePersistedCombatState("play", activeSheetAtMount?.id || null)) {
        resumedExistingCombat = true;
        if (!state.encounterKey && resolvedPendingEncounterKey) {
          state.encounterKey = resolvedPendingEncounterKey;
        }
        if (pending.returnRoute) {
          state.returnRoute = pending.returnRoute;
        }
        if (pending.returnLabel) {
          state.returnLabel = pending.returnLabel;
        }
        syncExplorerHudQuietly();
        if (state.outcome === "defeat") {
          showToast("Resumed defeated combat — stabilize or evacuate to Haven.", "danger", 3600);
        } else {
          showToast(`Resumed active combat (Round ${state.meleeRound})`, "gold", 3000);
        }
      } else {
        clearPersistedCombatState(resolvedPendingMode, activeSheetAtMount?.id || null);
        state.selectedCreatureSlug = pending.creatureSlug;
        state.wild = Boolean(pending.wild);
        state.combatMode = resolvedPendingMode;
      }
    } else {
      const targetRestoreMode =
        state.combatMode === "referee" ? "referee" : "play";
      if (!restorePersistedCombatState(targetRestoreMode, activeSheetAtMount?.id || null)) {
        if (state.creatures.length > 0) {
          state.selectedCreatureSlug = state.creatures[0].slug;
        } else if (state.workshopCreations.length > 0) {
          state.selectedCreatureSlug = state.workshopCreations[0].slug;
        }
      } else if (targetRestoreMode === "play") {
        syncExplorerHudQuietly();
        if (state.outcome === "defeat") {
          showToast("Resumed defeated combat — stabilize or evacuate to Haven.", "danger", 3600);
        }
      }
    }

    renderCreatureSelect();
    renderAll();

    if (pending && pending.creatureSlug && !resumedExistingCombat) {
      await startNewCombat(
        pending.creatureSlug,
        Boolean(pending.wild),
        pending.individuals || null,
        {
          fromExpedition: Boolean(pending.fromExpedition),
          expeditionSector:
            pending.expeditionSector || resolvedPendingExpCtx?.sector_name || null,
          expeditionContext: resolvedPendingExpCtx || null,
          combatMode: resolvedPendingMode,
          returnRoute: pending.returnRoute || (pending.fromExpedition ? "#wasteland" : null),
          returnLabel:
            pending.returnLabel || (pending.fromExpedition ? "Return to Wasteland" : null),
          encounterKey: resolvedPendingEncounterKey,
          customCreature: pending.customCreature || null,
        }
      );
    }
  },
};
