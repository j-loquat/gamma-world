/**
 * Combat Aftermath Banners, Salvage/Relic Examination Wiring, Last Exchange
 * Strip, Combat Log Renderer, and Post-Combat Reward Actions.
 *
 * Strictly zero-CDN, zero-innerHTML Safe-DOM module matching 1978 Gamma World
 * styling. Accepts explicit state and callbacks with zero hidden globals.
 */

import {
  buildItemIcon as buildSharedItemIcon,
  clearEl,
  el,
  getCompanionCurrentHp,
  getCompanionMaxHp,
  isCompanionDestroyed,
  renderStatusPill,
  showToast,
} from "/web/js/ui_shared.js?v=20";
import { openFieldArtifactExaminerModal } from "/web/js/modules/artifact_lab.js?v=20";
import { formatBondUpdateText } from "/web/js/modules/logistics_ui.js?v=20";
import {
  cloneExplorerSheet,
  deepClone,
  findAftermathRelicIndex,
  makeStatPill,
} from "/web/js/modules/combat_helpers.js?v=20";

/**
 * Open the field artifact examiner modal for a relic dropped in combat salvage.
 */
export function openAftermathRelicExaminerModal({
  ctx,
  state,
  aftermath,
  triggerEl = null,
  onAfterExamine,
}) {
  const idx = findAftermathRelicIndex(state.explorer, aftermath);
  const salvage = aftermath?.salvage || null;
  ctx.audio?.playSfx("artifact_ping");
  openFieldArtifactExaminerModal(ctx, {
    character: state.explorer,
    inventoryIndex: idx,
    expectedRelicName: aftermath?.relic_name || state.explorer?.inventory?.[idx]?.name || null,
    item: idx === null ? salvage?.matched_item || null : null,
    salvage: idx === null ? salvage : null,
    condition: salvage?.condition || null,
    locationLabel: "Field Inspection",
    allowSell: false,
    trigger: triggerEl,
    onComplete: async (res) => {
      state.aftermathRelicExamined = true;
      state.aftermathExaminedName = res?.artifact_name || "Ancient Artifact";
      if (res?.character) {
        state.explorer = cloneExplorerSheet(res.character);
        if (typeof ctx.refreshActiveExplorerHud === "function") {
          ctx.refreshActiveExplorerHud(res.character);
        }
      }
      if (res?.experience_status && state.aftermath) {
        state.aftermath = {
          ...state.aftermath,
          experience_status: res.experience_status,
        };
      }
      if (typeof onAfterExamine === "function") {
        onAfterExamine(res);
      }
    },
  });
}

function renderVictoryAftermathBanner({
  state,
  playMode,
  onClaimAftermath,
  onRollAftermathBonus,
  onEndCombat,
  onOpenRelicExaminer,
}) {
  const isVictory = state.outcome === "victory";
  const isStandDown = isVictory && Boolean(state.stoodDownByClearance);
  const defeatedCount = state.monsters.filter((m) => !m.alive || m.current_hp <= 0).length;
  const stageNum =
    state.robotClearance?.explorer_stage_id || state.robotClearance?.robot_stage || 1;
  const heading = isStandDown
    ? "Robot Stood Down!"
    : isVictory
      ? "Victory!"
      : "Foes Retreated!";
  const summary = isStandDown
    ? `Stage ${stageNum} I.D. verified — ${state.creature.name} obeyed stand-down order without bloodshed.`
    : isVictory
      ? `All ${state.totalInitialCount} ${state.creature.name} defeated in ${state.meleeRound} round(s).`
      : `Remaining ${state.creature.name} broke morale and fled (${defeatedCount} defeated).`;

  const returnDestHash = state.fromExpedition
    ? "#wasteland"
    : state.returnRoute || "#haven";
  const returnDestLabel = state.fromExpedition
    ? "Return to Wasteland →"
    : state.returnLabel || "Return to Haven Outpost →";

  const headerActionNodes = [];
  const aftermathDone = Boolean(state.aftermath || state.aftermathClaimed);
  if (playMode) {
    if (!aftermathDone && state.explorer?.id) {
      headerActionNodes.push(
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            disabled: state.busy || state.claimingAftermath,
            onClick: onClaimAftermath,
          },
          state.busy || state.claimingAftermath
            ? "Claiming Spoils…"
            : "Claim XP & Roll Salvage"
        )
      );
    } else {
      headerActionNodes.push(
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            disabled: state.busy || state.claimingAftermath,
            onClick: () =>
              onEndCombat({
                saveWounds: false,
                returnToExpedition: Boolean(state.fromExpedition),
                victoryReturn: Boolean(state.fromExpedition),
                targetRoute: returnDestHash,
              }),
          },
          returnDestLabel
        )
      );
    }
  } else {
    headerActionNodes.push(
      el(
        "button",
        {
          type: "button",
          className: "btn btn-primary",
          disabled: state.busy || state.claimingAftermath || aftermathDone,
          onClick: onClaimAftermath,
        },
        aftermathDone
          ? "Rewards Claimed"
          : state.claimingAftermath
            ? "Claiming Spoils…"
            : "Claim XP, Save HP & Roll Salvage"
      )
    );
    if (aftermathDone) {
      headerActionNodes.push(
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary",
            disabled: state.busy || state.claimingAftermath,
            onClick: () =>
              onEndCombat({
                saveWounds: false,
                returnToExpedition: Boolean(state.fromExpedition),
                victoryReturn: Boolean(state.fromExpedition),
              }),
          },
          state.fromExpedition ? "Return to Wasteland →" : "Close Encounter"
        )
      );
    }
  }

  const bannerChildren = [
    el(
      "div",
      { className: "combat-aftermath-header" },
      el(
        "div",
        {},
        el(
          "p",
          { className: "eyebrow" },
          isStandDown ? "Security Override" : isVictory ? "Encounter Cleared" : "Morale Broken"
        ),
        el("h2", { className: "combat-aftermath-title" }, heading),
        el("p", { className: "muted" }, summary)
      ),
      el("div", { className: "combat-aftermath-actions" }, ...headerActionNodes)
    ),
  ];

  if (state.aftermath) {
    const af = state.aftermath;
    const salvage = af.salvage;
    const domarsFound = Number(af.domars_found || 0);
    const rewardPills = el(
      "div",
      { className: "char-mod-grid combat-aftermath-pills" },
      makeStatPill(el, "1E XP Awarded", `+${af.xp_awarded} XP`),
      domarsFound > 0 ? makeStatPill(el, "Domars Stash", `+${domarsFound} Domars`) : null,
      makeStatPill(el, "Defeated Foes", af.defeated_count),
      makeStatPill(
        el,
        "Explorer HP",
        af.saved
          ? `${state.explorer.current_hp}/${state.explorer.max_hp} (Saved)`
          : `${state.explorer.current_hp}/${state.explorer.max_hp} (Unsaved)`
      ),
      state.companionRobot
        ? makeStatPill(
            el,
            "Companion",
            isCompanionDestroyed(state.companionRobot)
              ? `${state.companionRobot.name} (DESTROYED)`
              : `${state.companionRobot.name} (${getCompanionCurrentHp(state.companionRobot)}/${getCompanionMaxHp(state.companionRobot)} HP)`
          )
        : null,
      af.companion_bond_update
        ? makeStatPill(
            el,
            "Bond XP",
            af.companion_bond_update.rank_up
              ? `+${af.companion_bond_update.xp_awarded ?? 0} · Rank Up!`
              : `+${af.companion_bond_update.xp_awarded ?? 0} XP`
          )
        : null
    );
    bannerChildren.push(rewardPills);

    const xpStatus = af.experience_status || null;
    const pendingBonusCount = Number(xpStatus?.pending_count || 0);
    if (xpStatus && pendingBonusCount > 0 && state.explorer?.id) {
      bannerChildren.push(
        el(
          "div",
          { className: "xp-milestone-alert", role: "status" },
          el(
            "div",
            { className: "xp-milestone-copy" },
            el(
              "strong",
              {},
              `Experience Milestone Reached! (${pendingBonusCount} Bonus Roll${pendingBonusCount === 1 ? "" : "s"} Pending)`
            ),
            el(
              "span",
              { className: "muted" },
              `${state.explorer.name} reached ${Number(xpStatus.xp || 0).toLocaleString("en-US")} XP.`
            )
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              disabled: state.busy || state.aftermathBonusBusy,
              onClick: onRollAftermathBonus,
            },
            "Roll 1978 Experience Bonus (1d10)"
          )
        )
      );
    }

    if (state.aftermathRolledBonuses.length > 0) {
      for (const b of state.aftermathRolledBonuses) {
        bannerChildren.push(
          el(
            "div",
            { className: "xp-bonus-result", role: "status" },
            el("span", { className: "badge badge-gold" }, `1d10 = ${b.roll}`),
            el(
              "span",
              { className: "badge" },
              `${Number(b.milestone || 0).toLocaleString("en-US")} XP Milestone`
            ),
            el("strong", {}, b.summary || b.effect || "Experience bonus applied.")
          )
        );
      }
    }

    if (salvage) {
      const matched = salvage.matched_item;
      const relicIdx = findAftermathRelicIndex(state.explorer, af);
      const hasRelicDrop = Boolean(matched || af.relic_name || relicIdx !== null);
      const condLabel = salvage.condition ? salvage.condition.condition : "Unknown";
      const condPct = salvage.condition?.chance_of_functioning;
      const condText =
        condPct !== undefined && condPct !== null
          ? `Condition: ${condLabel} (${condPct}% works)`
          : `Condition: ${condLabel}`;

      let salvageTitle = salvage.description;
      let salvageNote = condText;
      let salvageIconTarget = salvage.description || "Salvage";
      let salvageIconKind = "curiosity";

      if (domarsFound > 0) {
        salvageTitle = `Coin Pouch Converted (+${domarsFound} Domars)`;
        salvageNote = `${salvage.description} · Added directly to your explorer's purse.`;
        salvageIconKind = "supply";
      } else if (hasRelicDrop) {
        salvageTitle = state.aftermathRelicExamined
          ? `Identified Relic: ${state.aftermathExaminedName || "Ancient Artifact"}`
          : `Unidentified Ancient Relic (Chart ${matched?.chart || "A"})`;
        salvageNote = state.aftermathRelicExamined
          ? "Examined in field and added to your loadout."
          : `${condText} · Cloaked until examined via Charts A/B/C`;
        salvageIconTarget = state.aftermathRelicExamined
          ? state.aftermathExaminedName || "Artifact"
          : "Unidentified Ancient Relic";
        salvageIconKind = "relic";
      }

      let salvageActionNode = null;
      if (hasRelicDrop && !state.aftermathRelicExamined && domarsFound === 0) {
        salvageActionNode = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            onClick: (e) => onOpenRelicExaminer(af, e.currentTarget),
          },
          "❖ Examine Dropped Relic Now"
        );
      } else if (state.aftermathRelicExamined) {
        salvageActionNode = renderStatusPill("✓ Identified in Field", "ok");
      } else if (!playMode && !domarsFound) {
        salvageActionNode = el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary btn-chip",
            onClick: (e) => onOpenRelicExaminer(af, e.currentTarget),
          },
          "Inspect Relic"
        );
      }

      bannerChildren.push(
        el(
          "div",
          { className: "combat-salvage-card" },
          el(
            "div",
            { className: "item-with-icon", style: "flex: 1 1 240px; min-width: 0;" },
            buildSharedItemIcon(salvageIconTarget, salvageIconKind, ""),
            el(
              "div",
              { className: "combat-salvage-copy" },
              el("span", { className: "badge badge-gold" }, `Salvage · d100 = ${salvage.roll}`),
              el("strong", {}, salvageTitle),
              el("span", { className: "muted" }, salvageNote)
            )
          ),
          salvageActionNode
        )
      );
    }
  }

  return el("section", { className: "panel combat-aftermath-banner" }, ...bannerChildren);
}

function renderDefeatAftermathBanner({ state, playMode, onEndCombat }) {
  const defeatActions = playMode
    ? [
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            disabled: state.busy,
            onClick: () =>
              onEndCombat({
                saveWounds: true,
                defeatEndedExpedition: Boolean(state.fromExpedition),
                targetRoute: "#haven/bays",
              }),
          },
          "Evacuate to Haven Med-Bay →"
        ),
      ]
    : [
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            disabled: state.busy,
            onClick: () => onEndCombat({ saveWounds: true }),
          },
          state.explorer.id ? "End Combat & Save Wounds" : "End Combat"
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary",
            disabled: state.busy,
            onClick: () => onEndCombat({ saveWounds: false, discardChanges: true }),
          },
          "Discard Encounter (Referee)"
        ),
      ];
  return el(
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
          playMode
            ? "Attacks are locked while fallen. Stabilize with a Medi-Kit in your pack, or evacuate back to Doc Vex's Med-Bay in Haven Outpost."
            : "Attacks are locked while fallen. Save wounds to the sheet, use a Medi-Kit to stabilize, or discard the encounter."
        )
      ),
      el("div", { className: "combat-aftermath-actions" }, ...defeatActions)
    )
  );
}

/**
 * Render the combat banner host (aftermath victory/retreat, defeat, status alerts,
 * switched-explorer warning, and round initiative strip).
 */
export function renderCombatBanner({
  bannerHostEl,
  state,
  playMode,
  isExplorerIncapacitated,
  onClaimAftermath,
  onRollAftermathBonus,
  onEndCombat,
  onOpenRelicExaminer,
  onClearParalysis,
  onToggleSetupDrawer,
}) {
  clearEl(bannerHostEl);
  if (!state.active) {
    return;
  }

  if (state.switchedExplorerWarning) {
    bannerHostEl.append(
      el(
        "div",
        {
          className: "char-banner combat-banner-warn combat-status-banner",
          role: "alert",
        },
        state.switchedExplorerWarning
      )
    );
  }

  if (state.outcome === "victory" || state.outcome === "retreated") {
    bannerHostEl.append(
      renderVictoryAftermathBanner({
        state,
        playMode,
        onClaimAftermath,
        onRollAftermathBonus,
        onEndCombat,
        onOpenRelicExaminer,
      })
    );
    return;
  }

  if (state.outcome === "defeat" || state.explorerDefeated) {
    bannerHostEl.append(
      renderDefeatAftermathBanner({
        state,
        playMode,
        onEndCombat,
      })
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
          "Attacks are locked while immobilized. Use Struggle Against Paralysis below to roll a CN recovery check each round while foes press their attack."
        ),
        !playMode
          ? el(
              "button",
              {
                type: "button",
                className: "btn btn-chip",
                style: "margin-left: 8px;",
                onClick: onClearParalysis,
              },
              "Clear Paralysis (Referee)"
            )
          : null
      )
    );
  } else if (isExplorerIncapacitated()) {
    bannerHostEl.append(
      el(
        "div",
        { className: "char-banner combat-banner-warn combat-status-banner" },
        el(
          "strong",
          {},
          `${state.explorer.name} is incapacitated (${state.incapacitatedTurns}t left)! `
        ),
        el(
          "span",
          {},
          "Offensive actions are locked. Endure each turn below while foes act."
        )
      )
    );
  }

  if (state.error && !state.setupDrawerOpen) {
    bannerHostEl.append(
      el("div", { className: "char-banner char-banner-error combat-status-banner" }, state.error)
    );
  }

  if (state.initiative) {
    const firstLabel =
      state.initiative.first_actor === "player"
        ? "Explorer First"
        : "Foes First";
    const setupToggleBtn = !playMode
      ? el(
          "button",
          {
            type: "button",
            className: "btn btn-chip combat-setup-toggle-btn",
            onClick: onToggleSetupDrawer,
          },
          state.setupDrawerOpen ? "Hide Setup ▴" : "Setup / Switch ▾"
        )
      : null;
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
          state.openingAmbushPending ? "Ambush Ready" : firstLabel
        ),
        el("span", { className: "muted combat-init-note" }, state.initiative.note),
        setupToggleBtn
      )
    );
  }
}

/**
 * Render the compact Last Exchange combat log preview strip.
 */
export function renderLastExchangeStrip({ lastExchangeEl, logPanelEl, state }) {
  clearEl(lastExchangeEl);
  if (!state.active || state.log.length === 0) {
    lastExchangeEl.hidden = true;
    return;
  }

  const latestEntries = state.log.filter((entry) => entry.exchangeId === state.exchangeSeq);
  const displaySource = latestEntries.length > 0 ? latestEntries : [state.log[state.log.length - 1]];
  const maxVisible = state.companionRobot && displaySource.length >= 3 ? 3 : 2;
  const visibleItems = displaySource.slice(-maxVisible).reverse();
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

  const logJumpBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-chip combat-log-jump-btn",
      onClick: () => {
        logPanelEl.scrollIntoView({ behavior: "smooth", block: "start" });
      },
    },
    hiddenCount > 0
      ? `+${hiddenCount} more · Full Log ↓ (${state.log.length})`
      : `Full Log ↓ (${state.log.length})`
  );

  lastExchangeEl.hidden = false;
  lastExchangeEl.append(
    el(
      "div",
      { className: "combat-exchange-head" },
      el("span", { className: "combat-exchange-eyebrow" }, "Last Exchange"),
      el("span", { className: "badge badge-gold" }, roundBadge),
      logJumpBtn
    ),
    el(
      "div",
      {
        className: `combat-exchange-list${
          itemNodes.length >= 3 ? " is-trio" : itemNodes.length === 2 ? " is-pair" : ""
        }`,
      },
      ...itemNodes
    )
  );
}

/**
 * Render the full reverse-chronological Combat Log panel.
 */
export function renderCombatLogPanel({ logPanelEl, state }) {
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
    el("div", { className: "combat-log-scroll" }, list)
  );
}

/**
 * Notify the expedition endpoint of a finished combat outcome, ignoring 409 duplicates.
 */
export async function syncExpeditionCombatReturn({
  apiJson,
  charId,
  outcome,
  creatureName,
  xpAwarded = null,
  expeditionContext = null,
  combatId = null,
}) {
  const body = {
    char_id: charId,
    outcome,
    creature_name: creatureName,
    expedition_id: expeditionContext?.expedition_id || null,
    encounter_id: expeditionContext?.encounter_id || null,
    combat_id: combatId || null,
  };
  if (xpAwarded !== null && xpAwarded !== undefined) {
    body.xp_awarded = xpAwarded;
  }
  try {
    await apiJson("/api/expedition/combat-return", {
      method: "POST",
      body: JSON.stringify(body),
    });
    return true;
  } catch (syncErr) {
    if (syncErr?.status === 409) {
      return true;
    }
    return false;
  }
}

/**
 * Notify the Haven Siege endpoint of a finished Vanguard duel outcome, ignoring 409 duplicates.
 */
export async function syncHavenSiegeCombatReturn({ apiJson, charId, outcome }) {
  if (!charId || !outcome) return false;
  try {
    await apiJson(`/api/siege/${encodeURIComponent(charId)}/combat-return`, {
      method: "POST",
      body: JSON.stringify({ outcome }),
    });
    return true;
  } catch (syncErr) {
    if (syncErr?.status === 409) {
      return true;
    }
    return false;
  }
}

/**
 * Claim post-combat XP, salvage, companion bond updates, and expedition victory sync.
 */
export async function submitCombatAftermath({
  state,
  ctx,
  apiJson,
  persistCombatState,
  pushLogEntry,
}) {
  if (!state.active || state.aftermath || state.aftermathClaimed || state.claimingAftermath) {
    return;
  }
  state.claimingAftermath = true;
  const exchangeId = ++state.exchangeSeq;
  const defeatedMaxHps = state.monsters
    .filter((m) => !m.alive || m.current_hp <= 0)
    .map((m) => m.max_hp);

  const payload = {
    defeated_max_hps: defeatedMaxHps,
    roll_salvage: true,
    save_to_character: Boolean(state.explorer.id),
  };
  if (state.combatId) {
    payload.combat_id = state.combatId;
  }
  if (state.explorer.id) {
    payload.char_id = state.explorer.id;
    payload.remaining_hp = state.explorer.current_hp;
    if (state.companionRobot) {
      payload.companion_robot_state = state.companionRobot;
    }
  }
  if (state.fromExpedition && state.explorer?.id && !state.expeditionReturnSynced) {
    payload.sync_expedition_outcome = "victory";
    payload.creature_name = state.creature?.name || "wasteland foe";
    if (state.expeditionContext?.expedition_id) {
      payload.expedition_id = state.expeditionContext.expedition_id;
    }
    if (state.expeditionContext?.encounter_id) {
      payload.encounter_id = state.expeditionContext.encounter_id;
    }
  }

  try {
    const res = await apiJson("/api/combat/aftermath", {
      method: "POST",
      body: JSON.stringify(payload),
    });

    state.aftermath = res;
    state.aftermathClaimed = true;
    if (res.expedition_return_synced === true) {
      state.expeditionReturnSynced = true;
    }
    persistCombatState();
    if (Number(res.experience_status?.pending_count || 0) > 0) {
      ctx.audio?.playSfx("fanfare_milestone");
    } else if (res.relic_name || res.salvage?.matched_item) {
      ctx.audio?.playSfx("artifact_ping");
    } else if (Number(res.domars_found || 0) > 0) {
      ctx.audio?.playSfx("coin_clink");
    } else {
      ctx.audio?.playSfx("victory");
    }

    if (state.fromExpedition && state.explorer?.id && !state.expeditionReturnSynced) {
      const synced = await syncExpeditionCombatReturn({
        apiJson,
        charId: state.explorer.id,
        outcome: "victory",
        creatureName: state.creature?.name || "wasteland foe",
        xpAwarded: Number(res.xp_awarded || 0),
        expeditionContext: state.expeditionContext,
        combatId: state.combatId,
      });
      if (synced) {
        state.expeditionReturnSynced = true;
      }
    }
    if (state.isHavenSiege && state.explorer?.id && !state.siegeReturnSynced) {
      const siegeSynced = await syncHavenSiegeCombatReturn({
        apiJson,
        charId: state.explorer.id,
        outcome: "victory",
      });
      if (siegeSynced) {
        state.siegeReturnSynced = true;
      }
    }
    if (res.character) {
      state.explorer.xp = res.character.xp;
      state.explorer.domars = res.character.domars;
      state.explorer.current_hp = res.character.current_hp;
      if (Array.isArray(res.character.inventory)) {
        state.explorer.inventory = deepClone(res.character.inventory);
      }
      if (typeof ctx.refreshActiveExplorerHud === "function") {
        ctx.refreshActiveExplorerHud(res.character);
      }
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
    if (res.companion_bond_update && typeof res.companion_bond_update === "object") {
      const bondText = formatBondUpdateText(res.companion_bond_update);
      if (bondText) {
        showToast(bondText, res.companion_bond_update.rank_up ? "gold" : "ok", 3600);
        pushLogEntry({
          roundLabel: "Bond",
          tone: "barrier",
          text: bondText,
          exchangeId,
        });
      }
    }
    persistCombatState();
  } catch (err) {
    if (err?.status === 409 || /already.*claimed/i.test(String(err?.message || ""))) {
      state.aftermathClaimed = true;
      persistCombatState();
      showToast("Combat rewards were already claimed for this encounter.", "gold", 3000);
      return;
    }
    throw err;
  } finally {
    state.claimingAftermath = false;
  }
}

/**
 * Roll a pending 1978 Experience Bonus Matrix (1d10) milestone reward.
 */
export async function rollCombatAftermathBonus({
  state,
  ctx,
  apiJson,
  pushLogEntry,
}) {
  const res = await apiJson(
    `/api/characters/${encodeURIComponent(state.explorer.id)}/experience/roll-bonus`,
    {
      method: "POST",
      body: JSON.stringify({}),
    }
  );
  ctx.audio?.playSfx("fanfare_milestone");
  if (res.experience_status) {
    state.aftermath = {
      ...state.aftermath,
      experience_status: res.experience_status,
    };
  }
  if (res.bonus) {
    state.aftermathRolledBonuses.push(res.bonus);
    showToast(
      `1978 XP Milestone (1d10 = ${res.bonus.roll}): ${res.bonus.summary || res.bonus.effect || "Bonus applied!"}`,
      "gold",
      4200
    );
  }
  if (res.character) {
    state.explorer = cloneExplorerSheet(res.character);
    if (typeof ctx.refreshActiveExplorerHud === "function") {
      ctx.refreshActiveExplorerHud(res.character);
    }
    if (ctx.refreshRoster) {
      await ctx.refreshRoster();
    }
    if (ctx.setActiveCharacter && res.character.id) {
      await ctx.setActiveCharacter(res.character.id);
    }
  }
  if (res.bonus) {
    const exchangeId = ++state.exchangeSeq;
    pushLogEntry({
      roundLabel: "XP",
      tone: "victory",
      flavor: `1978 Experience Bonus Matrix (1d10 = ${res.bonus.roll}): ${res.bonus.summary}`,
      mechanics: `${Number(res.bonus.milestone || 0).toLocaleString("en-US")} XP Milestone claimed`,
      text: `Experience Bonus (d10=${res.bonus.roll}): ${res.bonus.summary}`,
      exchangeId,
    });
  }
}
