/**
 * Tombs of the Ancients — Multi-Room Vault Delve Interactive Panel.
 *
 * Safe DOM rendering only (zero innerHTML, zero outerHTML, never pass null to .append()).
 */

import {
  countUnidentifiedRelics,
  el,
  renderSceneBanner,
  renderStatusPill,
} from "/web/js/ui_shared.js?v=20";
import { isPlayCombatDefeatPendingSync } from "/web/js/modules/combat.js?v=20";

const ROMAN_STAGES = {
  1: "I",
  2: "II",
  3: "III",
  4: "IV",
  5: "V",
};

const OPERATIONAL_STATE_META = {
  depowered: {
    className: "is-depowered",
    label: "Depowered Tomb",
  },
  active: {
    className: "is-active",
    label: "Active Facility",
  },
  manned: {
    className: "is-manned",
    label: "Manned Outpost",
  },
};

const ALERT_LEVEL_META = {
  stealth: {
    className: "is-stealth",
    label: "Stealth",
  },
  cautious: {
    className: "is-cautious",
    label: "Cautious",
  },
  lockdown: {
    className: "is-lockdown",
    label: "Lockdown",
  },
};

const TAG_KIND_CLASS_MAP = {
  mutation: "is-mutation",
  companion: "is-companion",
  tech: "is-tech",
  social: "is-social",
  combat: "is-combat",
  risk: "is-risk",
  extract: "is-extract",
};

const TAG_LABEL_FALLBACK = {
  mutation: "Mutation",
  companion: "Companion",
  tech: "Tech",
  social: "Social",
  combat: "Combat",
  risk: "Risk",
  extract: "Extract",
};

function formatSecurityStage(stage) {
  if (stage === null || stage === undefined || stage === "") {
    return null;
  }
  const num = Number(stage);
  if (Number.isInteger(num) && ROMAN_STAGES[num]) {
    return `Stage ${ROMAN_STAGES[num]} I.D.`;
  }
  const cleaned = String(stage).replace(/^stage\s+/i, "").replace(/\s*i\.?d\.?$/i, "").trim();
  return cleaned ? `Stage ${cleaned} I.D.` : null;
}

function normalizeHaulList(val) {
  if (Array.isArray(val)) {
    const names = val
      .map((entry) => {
        if (!entry) return "";
        if (typeof entry === "string") return entry.trim();
        return String(entry.name || entry.title || entry.label || "").trim();
      })
      .filter(Boolean);
    return { count: names.length, names };
  }
  const n = Number(val || 0);
  return { count: Number.isFinite(n) && n > 0 ? Math.floor(n) : 0, names: [] };
}

function buildHaulTray(delve, character, { hasGuardian, loading, onExamineRelic }) {
  const haul = delve.haul && typeof delve.haul === "object" ? delve.haul : {};
  const xp = Math.max(0, Number(haul.xp || 0));
  const domars = Math.max(0, Number(haul.domars || 0));
  const relics = normalizeHaulList(haul.relics);
  const supplies = normalizeHaulList(haul.supplies);
  const loreSlates = normalizeHaulList(haul.lore_slates);
  const packRelics = countUnidentifiedRelics(character?.inventory);

  const relicsLabel =
    relics.names.length > 0
      ? `Relics: ${relics.count} (${relics.names.join(", ")})`
      : `Relics: ${relics.count}`;

  const chips = [
    el("span", { className: "vault-haul-chip badge badge-gold" }, `XP: +${xp.toLocaleString()}`),
    el("span", { className: "vault-haul-chip badge" }, `Domars: +${domars.toLocaleString()}`),
    el(
      "span",
      {
        className: relics.count > 0 ? "vault-haul-chip badge badge-gold" : "vault-haul-chip badge",
        title: relics.names.length > 0 ? relics.names.join(", ") : "Ancient relics recovered in this delve",
      },
      relicsLabel
    ),
    el(
      "span",
      {
        className: "vault-haul-chip badge",
        title: supplies.names.length > 0 ? supplies.names.join(", ") : "Field supplies recovered in this delve",
      },
      `Supplies: ${supplies.count}`
    ),
    el(
      "span",
      {
        className: loreSlates.count > 0 ? "vault-haul-chip badge badge-barrier" : "vault-haul-chip badge",
        title: loreSlates.names.length > 0 ? loreSlates.names.join(", ") : "Data-slates decoded in this delve",
      },
      `Lore Slates: ${loreSlates.count}`
    ),
  ];

  const showExamine =
    !hasGuardian &&
    relics.count > 0 &&
    packRelics > 0 &&
    typeof onExamineRelic === "function";

  return el(
    "div",
    { className: "vault-delve-haul", "aria-label": "Delve haul summary" },
    el("span", { className: "eyebrow vault-delve-haul-label" }, "Secured Haul"),
    el("div", { className: "vault-delve-haul-chips" }, ...chips),
    showExamine
      ? el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary btn-sm",
            disabled: Boolean(loading),
            onClick: (e) => onExamineRelic(e.currentTarget),
          },
          "Examine Relic"
        )
      : null
  );
}

function buildSchematicStrip(delve) {
  const rooms = Array.isArray(delve.rooms) ? delve.rooms : [];
  const totalRooms = Math.max(rooms.length, Number(delve.total_rooms || 4));
  const currentIdx = Math.max(0, Number(delve.current_room_index || 0));

  const nodes = rooms.map((room, idx) => {
    const roomIndex = Number.isInteger(room?.index) ? room.index : idx;
    const isCore = room?.role === "core" || roomIndex === totalRooms - 1;
    const isCleared = room?.status === "cleared";
    const isCurrent = room?.status === "current" || (!isCleared && roomIndex === currentIdx);

    const classes = ["vault-room-node"];
    if (isCleared) classes.push("is-cleared");
    else if (isCurrent) classes.push("is-current");
    else classes.push("is-locked");
    if (isCore) classes.push("is-core");

    const icon = isCleared ? "✓" : isCurrent ? "◉" : isCore ? "★" : "🔒";
    const code = room?.code || `R${roomIndex + 1}`;
    const name = room?.name || (isCore ? "Sealed Core" : "Chamber");
    const statusText = isCleared
      ? "Cleared"
      : isCurrent
        ? "Current chamber"
        : isCore
          ? "Sealed Core"
          : "Sealed";

    const tooltipParts = [`${code} · ${name}`, statusText];
    if (room?.resolved_outcome) {
      tooltipParts.push(String(room.resolved_outcome));
    }

    return el(
      "div",
      {
        className: classes.join(" "),
        title: tooltipParts.join(" — "),
        "aria-current": isCurrent ? "step" : null,
      },
      el("span", { className: "vault-room-icon", "aria-hidden": "true" }, icon),
      el(
        "div",
        { className: "vault-room-copy" },
        el(
          "span",
          { className: "vault-room-code" },
          isCore && (isCleared || isCurrent) ? `${code} ★` : code
        ),
        el("span", { className: "vault-room-name" }, name)
      )
    );
  });

  return el(
    "nav",
    { className: "vault-delve-schematic", "aria-label": "Vault chamber progression" },
    ...nodes
  );
}

function buildDelveLog(delve) {
  const entries = Array.isArray(delve.log) ? delve.log : [];
  if (entries.length === 0) return null;

  const items = entries.map((entry) => {
    const tone = String(entry?.tone || "default").trim().toLowerCase();
    return el(
      "article",
      { className: `vault-log-entry tone-${tone}` },
      el(
        "div",
        { className: "vault-log-head" },
        entry?.room ? el("span", { className: "badge badge-gold" }, String(entry.room)) : null,
        entry?.title ? el("strong", { className: "vault-log-title" }, String(entry.title)) : null
      ),
      entry?.flavor ? el("p", { className: "vault-log-flavor" }, String(entry.flavor)) : null,
      entry?.mechanics ? el("p", { className: "vault-log-mechanics muted" }, String(entry.mechanics)) : null
    );
  });

  return el(
    "section",
    { className: "vault-delve-log", "aria-label": "Vault delve log" },
    el(
      "div",
      { className: "vault-delve-log-head" },
      el("span", { className: "eyebrow" }, "Delve Log"),
      el("span", { className: "badge" }, `${entries.length} ${entries.length === 1 ? "entry" : "entries"}`)
    ),
    el("div", { className: "vault-delve-log-list" }, ...items)
  );
}

export function renderVaultDelvePanel({
  delve,
  character = null,
  expedition = null,
  activeCombat = null,
  loading = false,
  onAction = null,
  onExtract = null,
  onLaunchGuardianCombat = null,
  onExamineRelic = null,
  onOpenFinale = null,
  onOpenCrtHack = null,
} = {}) {
  if (!delve || typeof delve !== "object") {
    return null;
  }

  const isFinaleVault = Boolean(
    delve.is_finale_vault || delve.archetype_id === "apocalypse_core_finale"
  );
  const spine = character?.solo_campaign?.spine || null;
  const finaleReady = Boolean(
    delve.finale_unlocked_now ||
      (spine?.finale_vault_cleared && !spine?.finale_completed)
  );
  const fragRecovered =
    delve.signal_fragment_recovered && typeof delve.signal_fragment_recovered === "object"
      ? delve.signal_fragment_recovered
      : null;

  const opKey = String(delve.operational_state || "depowered").trim().toLowerCase();
  const opMeta = OPERATIONAL_STATE_META[opKey] || OPERATIONAL_STATE_META.depowered;
  const alertKey = String(delve.alert_level || "stealth").trim().toLowerCase();
  const alertMeta = ALERT_LEVEL_META[alertKey] || ALERT_LEVEL_META.stealth;
  const stageLabel = formatSecurityStage(delve.security_stage);

  const rooms = Array.isArray(delve.rooms) ? delve.rooms : [];
  const totalRooms = Math.max(rooms.length, Number(delve.total_rooms || 4));
  const currentIdx = Math.max(0, Math.min(Math.max(0, rooms.length - 1), Number(delve.current_room_index || 0)));
  const activeRoom =
    rooms.find((r) => Number(r?.index) === Number(delve.current_room_index)) ||
    rooms.find((r) => r?.status === "current") ||
    rooms[currentIdx] ||
    null;

  const guardian = delve.pending_guardian_combat || null;
  const defeatLocked = Boolean(activeCombat && isPlayCombatDefeatPendingSync(activeCombat));
  const combatInProgress = Boolean(activeCombat && !defeatLocked);
  const combatRound = activeCombat ? Math.max(1, Number(activeCombat.meleeRound || 1)) : 1;
  const canExtractComplete = Boolean(delve.can_extract_complete);

  const headerBadges = [
    isFinaleVault
      ? el(
          "span",
          { className: "badge badge-gold vault-finale-badge" },
          "★ ACT IV FINALE · THE APOCALYPSE CORE"
        )
      : null,
    fragRecovered
      ? el(
          "span",
          { className: "badge badge-barrier" },
          `Signal: ${fragRecovered.code || fragRecovered.title || "Fragment Recovered"}`
        )
      : null,
    el(
      "span",
      { className: `vault-delve-state-badge ${opMeta.className}` },
      delve.operational_state_label || opMeta.label
    ),
    stageLabel ? el("span", { className: "badge badge-barrier" }, stageLabel) : null,
    delve.faction_name
      ? el("span", { className: "badge badge-gold" }, String(delve.faction_name))
      : null,
    el(
      "span",
      { className: `vault-delve-alert ${alertMeta.className}` },
      `Alert: ${delve.alert_label || alertMeta.label}`
    ),
  ].filter(Boolean);

  const headerEl = el(
    "header",
    { className: "vault-delve-header" },
    el(
      "div",
      { className: "vault-delve-title-wrap" },
      el(
        "span",
        { className: "eyebrow" },
        `${delve.sector_name || expedition?.sector_name || "Ancient Sector"} · Tombs of the Ancients`
      ),
      el("h2", { className: "vault-delve-title" }, delve.title || "Ancient Vault"),
      delve.operational_state_summary
        ? el("p", { className: "muted vault-delve-summary" }, String(delve.operational_state_summary))
        : null
    ),
    el("div", { className: "vault-delve-badges" }, ...headerBadges)
  );

  let roomCardEl = null;
  if (activeRoom) {
    const roomNum = Number(activeRoom.index ?? currentIdx) + 1;
    const isCore = activeRoom.role === "core" || roomNum === totalRooms;
    const roomCode = activeRoom.code || `R${roomNum}`;
    const roomTitle = `${roomCode} · ${activeRoom.name || "Vault Chamber"}`;

    const roomBanner = renderSceneBanner({
      imageUrl: activeRoom.scene_image || "/assets/images/scenes/poi-vault.webp",
      eyebrow: isCore ? `Sealed Core · Chamber ${roomNum}/${totalRooms}` : `Chamber ${roomNum} of ${totalRooms}`,
      title: roomTitle,
      badges: [
        isCore ? renderStatusPill("★ High-Tier Artifact Core", "gold") : null,
        guardian
          ? renderStatusPill(
              defeatLocked
                ? "☠ Guardian Combat Defeat"
                : combatInProgress
                  ? `⚔ Guardian Combat · Rd ${combatRound}`
                  : `⚔ Guardian: ${guardian.creature_name || "Active"}`,
              defeatLocked ? "danger" : "warn"
            )
          : null,
      ].filter(Boolean),
      compact: true,
      tone: isCore ? "gold" : "",
    });

    let stageActionBody = null;
    if (guardian) {
      const guardianName = guardian.creature_name || guardian.creature_slug || "Vault Guardian";
      const btnClass = defeatLocked ? "btn btn-danger" : combatInProgress ? "btn btn-primary" : "btn btn-danger";
      const btnLabel = defeatLocked
        ? "☠ Return to Defeated Combat / Evacuate to Haven"
        : combatInProgress
          ? `⚔ Resume Guardian Combat (Round ${combatRound})`
          : `⚔ Engage Vault Guardian: ${guardianName}`;

      const floraMutations = Array.isArray(guardian.custom_creature?.plant_mutations)
        ? guardian.custom_creature.plant_mutations
        : [];
      const floraBlock =
        guardian.is_mutant_flora && floraMutations.length > 0
          ? el(
              "div",
              { className: "mutant-flora-strip", "aria-label": "Vault Guardian Plant Mutations" },
              el("span", { className: "eyebrow mutant-flora-header" }, "Mutant Flora Guardian Traits"),
              el(
                "div",
                { className: "mutant-flora-pills" },
                ...floraMutations.map((pm) =>
                  el(
                    "span",
                    {
                      className: `mutant-flora-pill${pm?.is_defect ? " is-defect" : ""}`,
                      title: String(pm?.hint || pm?.description || ""),
                    },
                    pm?.is_defect ? `Defect: ${pm?.name || "Defect"}` : String(pm?.name || "Plant Mutation")
                  )
                )
              )
            )
          : null;

      stageActionBody = el(
        "div",
        { className: "vault-delve-guardian-alert", role: "alert" },
        el(
          "p",
          { className: "expedition-event-flavor" },
          defeatLocked
            ? `Your explorer fell fighting ${guardianName} inside ${roomTitle}. Return to the defeated combat snapshot to stabilize with a Medi-Kit or evacuate to Haven.`
            : combatInProgress
              ? `Battle against ${guardianName} continues in ${roomTitle} (Round ${combatRound}). Resume the combat arena to resolve or flee.`
              : `${guardianName} bars passage inside ${roomTitle}. Defeat or flee the guardian to continue through the installation.`
        ),
        floraBlock,
        el(
          "div",
          { className: "expedition-choice-row" },
          el(
            "button",
            {
              type: "button",
              className: btnClass,
              disabled: Boolean(loading),
              onClick: () => {
                if (typeof onLaunchGuardianCombat === "function") {
                  onLaunchGuardianCombat(guardian);
                }
              },
            },
            btnLabel
          )
        )
      );
    } else {
      const choices = Array.isArray(activeRoom.choices) ? activeRoom.choices : [];
      const choiceCards = choices.map((choice) => {
        const rawKind = String(choice?.tag_kind || "tech").trim().toLowerCase();
        const tagClass = TAG_KIND_CLASS_MAP[rawKind] || "is-tech";
        const tagText = choice?.tag || TAG_LABEL_FALLBACK[rawKind] || "Action";
        const isDisabled = Boolean(loading || choice?.disabled);
        const classes = ["vault-choice-card"];
        if (choice?.style) {
          classes.push(`style-${String(choice.style).trim().toLowerCase()}`);
        }
        if (isDisabled) {
          classes.push("is-disabled");
        }
        const tooltip =
          choice?.disabled && choice?.disabled_reason
            ? String(choice.disabled_reason)
            : choice?.hint
              ? String(choice.hint)
              : undefined;

        const choiceBtn = el(
          "button",
          {
            type: "button",
            className: classes.join(" "),
            disabled: isDisabled,
            title: tooltip,
            dataset: { choiceId: choice?.id || "", tagKind: rawKind },
            onClick: () => {
              if (!isDisabled && typeof onAction === "function") {
                onAction(String(choice.id || ""));
              }
            },
          },
          el(
            "div",
            { className: "vault-choice-head" },
            el("span", { className: `vault-choice-tag ${tagClass}` }, tagText),
            choice?.disabled ? el("span", { className: "badge" }, "Unavailable") : null
          ),
          el("strong", { className: "vault-choice-label" }, String(choice?.label || choice?.id || "Act")),
          choice?.hint ? el("span", { className: "vault-choice-hint muted" }, String(choice.hint)) : null,
          choice?.disabled && choice?.disabled_reason
            ? el("span", { className: "vault-choice-reason muted" }, String(choice.disabled_reason))
            : null
        );

        const showCrtHackBtn =
          choice?.id === "tech_override" &&
          !String(choice?.label || "").includes("Auto-Pass") &&
          !choice?.disabled &&
          typeof onOpenCrtHack === "function";

        if (!showCrtHackBtn) {
          return choiceBtn;
        }

        return el(
          "div",
          { className: "vault-choice-with-crt" },
          choiceBtn,
          el(
            "button",
            {
              type: "button",
              className: "btn btn-sm vault-crt-hack-btn",
              disabled: Boolean(loading),
              dataset: { vaultCrtHack: "true" },
              onClick: () => {
                if (!loading && typeof onOpenCrtHack === "function") {
                  onOpenCrtHack({ choice, room: activeRoom, delve });
                }
              },
            },
            "🖥 Jack Into CRT Terminal (+2)"
          )
        );
      });

      stageActionBody =
        choiceCards.length > 0
          ? el("div", { className: "vault-delve-choices" }, ...choiceCards)
          : el(
              "p",
              { className: "muted" },
              "No room actions remain here. Extract to finalize your run."
            );
    }

    roomCardEl = el(
      "div",
      { className: "vault-delve-room-card" },
      roomBanner,
      activeRoom.description
        ? el("p", { className: "expedition-event-flavor vault-room-desc" }, String(activeRoom.description))
        : null,
      stageActionBody
    );
  }

  let extractionBarEl = null;
  if (!guardian) {
    if (canExtractComplete) {
      extractionBarEl = el(
        "div",
        { className: "vault-delve-extract-bar is-complete-ready", role: "status" },
        el(
          "p",
          { className: "vault-extract-copy" },
          "★ Safe Exit Ready — Extract now to complete the Vault objective with your haul, OR push into the Sealed Core (R4) for a high-tier Chart B/C Artifact!"
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            disabled: Boolean(loading),
            onClick: () => {
              if (!loading && typeof onExtract === "function") {
                onExtract();
              }
            },
          },
          "🚪 Extract & Complete Vault"
        )
      );
    } else {
      extractionBarEl = el(
        "div",
        { className: "vault-delve-extract-bar" },
        el(
          "span",
          { className: "muted vault-extract-copy" },
          "Retreat at any time to bank your haul and keep cleared chambers unlocked for later."
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary btn-sm",
            disabled: Boolean(loading),
            onClick: () => {
              if (!loading && typeof onExtract === "function") {
                onExtract();
              }
            },
          },
          "🚪 Withdraw to Surface (Keep Haul, Resume Later)"
        )
      );
    }
  }

  const finaleCtaBar = finaleReady
    ? el(
        "div",
        { className: "vault-finale-cta-bar", role: "status" },
        el(
          "p",
          { className: "vault-extract-copy" },
          "★ The Apocalypse Core is yours! Return to Haven Outpost to choose the fate of the 2322 Signal and claim your permanent Victor Title."
        ),
        el(
          "button",
          {
            type: "button",
            id: "vault-finale-destiny-btn",
            className: "btn btn-primary btn-sm",
            onClick: () => {
              if (typeof onOpenFinale === "function") {
                onOpenFinale();
              } else {
                window.location.hash = "#haven";
              }
            },
          },
          "Choose Your Finale Destiny"
        )
      )
    : null;

  return el(
    "section",
    {
      className: `panel vault-delve-panel${isFinaleVault ? " is-finale-vault" : ""}`,
      "aria-label": `${delve.title || "Ancient Vault"} delve`,
    },
    headerEl,
    finaleCtaBar,
    buildSchematicStrip(delve),
    buildHaulTray(delve, character, {
      hasGuardian: Boolean(guardian),
      loading,
      onExamineRelic,
    }),
    roomCardEl,
    extractionBarEl,
    buildDelveLog(delve)
  );
}
