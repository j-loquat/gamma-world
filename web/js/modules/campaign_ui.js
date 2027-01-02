/**
 * Solo Campaign Control UI — Mutually Exclusive Start / End Controls.
 *
 * Strictly enforces:
 *   - Inactive campaign: ONLY Start Campaign is rendered (never End or Reset).
 *   - Active campaign: ONLY End Campaign is rendered (never Start or Reset).
 *
 * Safe DOM rendering only (zero innerHTML, never passes null to native append()).
 */

import { clearPlayCombatSnapshotForChar } from "/web/js/combat_storage.js?v=20";
import { renderCampaignCartridgeRack } from "/web/js/modules/cartridge_rack_ui.js?v=20";
import { openChronicleZineModal } from "/web/js/modules/dossier_print_ui.js?v=20";
import {
  buildAllianceMedallion,
  buildNpcAvatar,
  el,
  renderStatusPill,
  showToast,
} from "/web/js/ui_shared.js?v=20";

export const DEFAULT_CAMPAIGN_TITLE = "The 2471 Apocalypse Signal";

const CARTRIDGE_CODE_BY_PRESET = {
  "apocalypse-signal-2471": "GW-01",
  "mech-lands-rebellion": "GW-02",
  "green-tide-bramble": "GW-03",
  "endless-frontier": "GW-∞",
};

const NG_PLUS_SHORT_LABELS = {
  standard: "Standard",
  veteran: "NG+1 Veteran",
  deathlands: "NG+2 Deathlands",
};

const NPC_QUEST_AVATAR_META = {
  "quest-tilda": {
    name: "Caravan Master Tilda",
    portrait_url: "/assets/images/npcs/tilda.png",
    glyph: "⚑",
  },
  "quest-orla": {
    name: "Shaman Orla",
    portrait_url: "/assets/images/npcs/orla.png",
    glyph: "✦",
  },
  "quest-vex": {
    name: "Doc Vex",
    portrait_url: "/assets/images/npcs/doc_vex.png",
    glyph: "✚",
  },
  "quest-rustjaw": {
    name: "Old Rustjaw",
    portrait_url: "/assets/images/npcs/rustjaw.png",
    glyph: "⚙",
  },
};

const CLEARED_ITEMS = [
  "Campaign progress & Act spine",
  "Cryptic Alliance faction standings & regional clocks",
  "Haven Outpost upgrades & homecoming debrief",
  "Active wasteland expedition & tomb delve",
  "Campaign journal",
  "Completed sectors",
  "Campaign Data-Slates",
];

const KEPT_ITEMS = [
  "Attributes, HP, & AC",
  "XP, milestones, & combat bonuses",
  "Mutations & defects",
  "Domars & Gold",
  "Equipped gear & full pack inventory",
  "Companion Robot",
  "Motor Pool vehicles",
  "Backstory, notes, & portrait",
  "Explorer Titles",
];

export function hasActiveSoloCampaign(character) {
  return Boolean(
    character &&
      typeof character === "object" &&
      character.solo_campaign &&
      typeof character.solo_campaign === "object"
  );
}

export function getCampaignDisplayMeta(character, summary = null) {
  const sc = hasActiveSoloCampaign(character) ? character.solo_campaign : null;
  const src = sc || (summary && typeof summary === "object" ? summary : null);
  const title =
    String(src?.title || summary?.title || DEFAULT_CAMPAIGN_TITLE).trim() ||
    DEFAULT_CAMPAIGN_TITLE;
  const act = Math.max(
    1,
    Number(sc?.spine?.act ?? sc?.act ?? summary?.act ?? 1) || 1
  );
  const actTitle = String(
    sc?.spine?.act_title ?? sc?.act_title ?? summary?.act_title ?? ""
  ).trim();
  const campaignDay = Math.max(
    1,
    Number(sc?.campaign_day ?? summary?.campaign_day ?? 1) || 1
  );
  const prosperityObj = sc?.haven_prosperity ?? summary?.haven_prosperity ?? null;
  const prosperityTier = Math.max(0, Number(prosperityObj?.tier ?? 0) || 0);
  const prosperityLabel = String(
    prosperityObj?.label || "Frontier Camp"
  ).trim();
  const rawRev = sc?.campaign_revision ?? summary?.campaign_revision;
  const revision =
    rawRev !== null && rawRev !== undefined && Number.isInteger(Number(rawRev)) && Number(rawRev) >= 0
      ? Number(rawRev)
      : null;

  const presetId = String(
    sc?.preset_id || summary?.preset_id || "apocalypse-signal-2471"
  ).trim();
  const presetCode = CARTRIDGE_CODE_BY_PRESET[presetId] || "GW-01";
  const presetName = String(
    summary?.preset_name || sc?.preset_name || title
  ).trim();
  const ngPlusTier = String(
    sc?.ng_plus_tier || summary?.ng_plus_tier || "standard"
  )
    .trim()
    .toLowerCase();
  const ngPlusLabel =
    NG_PLUS_SHORT_LABELS[ngPlusTier] ||
    String(summary?.ng_plus_label || "Standard").trim();
  const rawSeedCode = sc?.seed_code ?? summary?.seed_code ?? null;
  const seedCode = rawSeedCode ? String(rawSeedCode).trim().toUpperCase() : "";
  const rawMods = sc?.rules_modifiers || summary?.rules_modifiers || {};
  const rulesModifiers = {
    harsh_wastes: Boolean(rawMods?.harsh_wastes),
    mutant_bloom: Boolean(rawMods?.mutant_bloom),
  };
  const isEndless = Boolean(sc?.is_endless ?? summary?.is_endless ?? presetId === "endless-frontier");
  const endlessTier = Math.max(
    1,
    Number(sc?.endless_tier ?? summary?.endless_tier ?? 1) || 1
  );
  const endlessVaultsCleared = Math.max(
    0,
    Number(sc?.endless_vaults_cleared ?? summary?.endless_vaults_cleared ?? 0) || 0
  );
  const finaleSectorId = sc?.finale_sector_id ?? summary?.finale_sector_id ?? null;

  return {
    title,
    act,
    actTitle,
    campaignDay,
    prosperityTier,
    prosperityLabel,
    revision,
    presetId,
    presetCode,
    presetName,
    ngPlusTier,
    ngPlusLabel,
    seedCode,
    rulesModifiers,
    isEndless,
    endlessTier,
    endlessVaultsCleared,
    finaleSectorId,
  };
}

function playSfx(ctx, cue) {
  try {
    if (ctx?.audio && typeof ctx.audio.playSfx === "function") {
      ctx.audio.playSfx(cue);
    }
  } catch {
    // ignore audio errors
  }
}

export async function startExplorerCampaign(
  ctx,
  charId,
  {
    title = "",
    presetId = "",
    ngPlusTier = "standard",
    seedCode = "",
    rulesModifiers = null,
  } = {}
) {
  if (!charId) {
    throw new Error("No active explorer selected.");
  }
  const apiJson = ctx?.apiJson || ctx?.api;
  if (typeof apiJson !== "function") {
    throw new Error("API client unavailable.");
  }

  const trimmedTitle = String(title || "").trim();
  const trimmedPreset = String(presetId || "").trim();
  const trimmedTier = String(ngPlusTier || "standard").trim().toLowerCase();
  const trimmedSeed = String(seedCode || "").trim();
  const payload = {};
  if (trimmedTitle) payload.title = trimmedTitle;
  if (trimmedPreset) payload.preset_id = trimmedPreset;
  if (trimmedTier) payload.ng_plus_tier = trimmedTier;
  if (trimmedSeed) payload.seed_code = trimmedSeed;
  if (rulesModifiers && typeof rulesModifiers === "object") {
    payload.rules_modifiers = {
      harsh_wastes: Boolean(rulesModifiers.harsh_wastes),
      mutant_bloom: Boolean(rulesModifiers.mutant_bloom),
    };
  }

  try {
    const res = await apiJson(`/api/campaign/${encodeURIComponent(charId)}/start`, {
      method: "POST",
      body: JSON.stringify(payload),
    });

    if (res?.character && typeof ctx?.setActiveCharacter === "function") {
      await ctx.setActiveCharacter(res.character);
    } else if (typeof ctx?.refreshActiveExplorerHud === "function" && res?.character) {
      ctx.refreshActiveExplorerHud(res.character);
    }
    if (typeof ctx?.refreshRoster === "function") {
      ctx.refreshRoster().catch(() => {});
    }

    const startedTitle =
      res?.campaign?.title ||
      res?.character?.solo_campaign?.title ||
      trimmedTitle ||
      DEFAULT_CAMPAIGN_TITLE;
    playSfx(ctx, "artifact_ping");
    showToast(`Campaign started: ${startedTitle}`, "gold", 3400);
    return res;
  } catch (err) {
    if (err?.status === 409) {
      showToast(
        err.message || "A campaign is already active for this explorer. Syncing state.",
        "warn",
        3800
      );
      if (typeof ctx?.setActiveCharacter === "function") {
        await ctx.setActiveCharacter(charId);
      }
      if (typeof ctx?.refreshRoster === "function") {
        ctx.refreshRoster().catch(() => {});
      }
      return null;
    }
    playSfx(ctx, "hazard_alarm");
    showToast(err?.message || "Could not start campaign.", "danger", 3600);
    throw err;
  }
}

function formatSlugLabel(raw) {
  const txt = String(raw || "").trim();
  if (!txt) return "";
  if (txt.includes(" ") && txt !== txt.toLowerCase()) return txt;
  return txt
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

function clockAlignmentTone(alignment) {
  const val = String(alignment || "").trim().toLowerCase();
  if (val === "beneficial" || val === "ally" || val === "supportive" || val === "positive") {
    return "ok";
  }
  if (val === "hostile" || val === "threat" || val === "menace" || val === "hazard" || val === "negative") {
    return "danger";
  }
  if (val === "volatile" || val === "contested" || val === "mixed") {
    return "warn";
  }
  return "default";
}

function clockStatusMeta(status, alignment) {
  const raw = String(status || "dormant").trim().toLowerCase();
  if (raw === "completed" || raw === "complete" || raw === "resolved") {
    const tone = clockAlignmentTone(alignment) === "ok" ? "ok" : "danger";
    return { label: "Completed", tone };
  }
  if (raw === "active" || raw === "advancing" || raw === "escalating") {
    return { label: "Active", tone: "warn" };
  }
  return { label: "Dormant", tone: "muted" };
}

export async function upgradeHavenFacility(
  ctx,
  charId,
  facilityId,
  { expectedRevision = null, onBeforeSync = null } = {}
) {
  if (!charId || !facilityId) {
    throw new Error("Missing explorer or facility identifier.");
  }
  const apiJson = ctx?.apiJson || ctx?.api;
  if (typeof apiJson !== "function") {
    throw new Error("API client unavailable.");
  }

  const body = { facility_id: String(facilityId) };
  if (Number.isInteger(expectedRevision) && expectedRevision >= 0) {
    body.expected_revision = expectedRevision;
  }

  try {
    const res = await apiJson(
      `/api/campaign/${encodeURIComponent(charId)}/haven-upgrade`,
      {
        method: "POST",
        body: JSON.stringify(body),
      }
    );

    if (typeof onBeforeSync === "function") {
      onBeforeSync(res);
    }
    if (res?.character && typeof ctx?.setActiveCharacter === "function") {
      await ctx.setActiveCharacter(res.character);
    } else if (typeof ctx?.refreshActiveExplorerHud === "function" && res?.character) {
      ctx.refreshActiveExplorerHud(res.character);
    }
    if (typeof ctx?.refreshRoster === "function") {
      ctx.refreshRoster().catch(() => {});
    }

    playSfx(ctx, "artifact_ping");
    const facLabel = res?.facility_name || formatSlugLabel(facilityId);
    const rankTxt =
      res?.new_rank !== undefined && res?.max_rank !== undefined
        ? ` to Rank ${res.new_rank}/${res.max_rank}`
        : "";
    const costTxt = res?.cost_domars ? ` (-${res.cost_domars}D)` : "";
    showToast(`Upgraded ${facLabel}${rankTxt}${costTxt}.`, "gold", 3600);
    return res;
  } catch (err) {
    if (err?.status === 409) {
      showToast(
        err.message || "Haven state changed in another view. Syncing latest campaign.",
        "warn",
        3800
      );
      if (typeof ctx?.setActiveCharacter === "function") {
        await ctx.setActiveCharacter(charId);
      }
      if (typeof ctx?.refreshRoster === "function") {
        ctx.refreshRoster().catch(() => {});
      }
      return null;
    }
    playSfx(ctx, "hazard_alarm");
    showToast(err?.message || "Could not upgrade Haven facility.", "danger", 3600);
    throw err;
  }
}

export async function runFactionClockAction(
  ctx,
  charId,
  clockId,
  action,
  { expectedRevision = null, onBeforeSync = null } = {}
) {
  if (!charId || !clockId) {
    throw new Error("Missing explorer or faction clock identifier.");
  }
  const normalizedAction = String(action || "").trim().toLowerCase();
  if (normalizedAction !== "disrupt" && normalizedAction !== "support") {
    throw new Error("Clock action must be 'disrupt' or 'support'.");
  }
  const apiJson = ctx?.apiJson || ctx?.api;
  if (typeof apiJson !== "function") {
    throw new Error("API client unavailable.");
  }

  const body = { clock_id: String(clockId), action: normalizedAction };
  if (Number.isInteger(expectedRevision) && expectedRevision >= 0) {
    body.expected_revision = expectedRevision;
  }

  try {
    const res = await apiJson(
      `/api/campaign/${encodeURIComponent(charId)}/clock-action`,
      {
        method: "POST",
        body: JSON.stringify(body),
      }
    );

    if (typeof onBeforeSync === "function") {
      onBeforeSync(res);
    }
    if (res?.character && typeof ctx?.setActiveCharacter === "function") {
      await ctx.setActiveCharacter(res.character);
    } else if (typeof ctx?.refreshActiveExplorerHud === "function" && res?.character) {
      ctx.refreshActiveExplorerHud(res.character);
    }
    if (typeof ctx?.refreshRoster === "function") {
      ctx.refreshRoster().catch(() => {});
    }

    const completed = String(res?.status || "").toLowerCase() === "completed";
    playSfx(ctx, completed ? "artifact_ping" : "panel_shift");
    const fallbackVerb = normalizedAction === "disrupt" ? "Disrupted" : "Supported";
    const msg =
      res?.summary ||
      `${fallbackVerb} ${formatSlugLabel(clockId)} (${res?.new_segments ?? 0}/${res?.max_segments ?? 6}).`;
    showToast(msg, completed ? "gold" : "ok", 3800);
    return res;
  } catch (err) {
    if (err?.status === 409) {
      showToast(
        err.message || "Faction clock changed in another view. Syncing latest campaign.",
        "warn",
        3800
      );
      if (typeof ctx?.setActiveCharacter === "function") {
        await ctx.setActiveCharacter(charId);
      }
      if (typeof ctx?.refreshRoster === "function") {
        ctx.refreshRoster().catch(() => {});
      }
      return null;
    }
    playSfx(ctx, "hazard_alarm");
    showToast(err?.message || "Could not run faction clock operation.", "danger", 3600);
    throw err;
  }
}

export function renderHavenUpgradesDrawer({
  character = null,
  haven = null,
  ctx = null,
  defaultOpen = false,
  onChanged = null,
  onBeforeSync = null,
  onToggle = null,
} = {}) {
  if (!character?.id || !haven || typeof haven !== "object") {
    return null;
  }
  const catalog = Array.isArray(haven.facility_catalog) ? haven.facility_catalog : [];
  if (catalog.length === 0) {
    return null;
  }

  const prosperity =
    haven.haven_prosperity ||
    character?.solo_campaign?.haven_prosperity || {
      tier: 0,
      label: "Frontier Camp",
      total_ranks: 0,
      max_ranks: 15,
    };
  const totalRanks = Math.max(0, Number(prosperity.total_ranks ?? 0));
  const maxRanks = Math.max(1, Number(prosperity.max_ranks ?? 15));
  const tierLabel = String(prosperity.label || "Frontier Camp").trim();
  const tierTone = totalRanks >= 9 ? "gold" : totalRanks >= 3 ? "ok" : "default";

  const activeBoons = Array.isArray(haven.frontier_memory?.active_boons)
    ? haven.frontier_memory.active_boons
    : [];
  const meta = getCampaignDisplayMeta(character, haven.campaign || null);
  const atHaven = haven.in_active_expedition ? Boolean(haven.at_haven) : true;

  const cards = catalog.map((f) => {
    const facId = String(f.id || "");
    const rank = Math.max(0, Number(f.rank ?? 0));
    const facMaxRank = Math.max(1, Number(f.max_rank ?? 3));
    const isMax = rank >= facMaxRank;
    const cost = Math.max(0, Number(f.next_cost_domars ?? 0));
    const canUpgrade = Boolean(f.can_upgrade) && atHaven && !isMax;

    const pips = el(
      "div",
      {
        className: "rank-pips",
        role: "img",
        "aria-label": `Rank ${rank} of ${facMaxRank}`,
      },
      ...Array.from({ length: facMaxRank }, (_, idx) =>
        el("span", {
          className: `rank-pip${idx < rank ? " is-filled" : ""}`,
        })
      )
    );

    let footerAction;
    if (isMax) {
      footerAction = el("span", { className: "badge badge-gold" }, "Max Rank");
    } else {
      const btn = el(
        "button",
        {
          type: "button",
          className: "btn btn-primary btn-sm",
          "data-upgrade-facility": facId,
          disabled: !canUpgrade,
          title: !atHaven
            ? "Return to Haven hex (0, 0) to build outpost upgrades."
            : canUpgrade
              ? `Upgrade ${f.name} to Rank ${rank + 1} for ${cost} Domars`
              : `Requires ${cost} Domars at Haven Outpost`,
        },
        `Upgrade · ${cost}D`
      );
      btn.addEventListener("click", async () => {
        if (btn.disabled) return;
        const prevText = btn.textContent;
        btn.disabled = true;
        btn.textContent = "Building…";
        try {
          const res = await upgradeHavenFacility(ctx, character.id, facId, {
            expectedRevision: meta.revision,
            onBeforeSync,
          });
          if (typeof onChanged === "function") {
            await onChanged(res);
          }
        } catch {
          btn.disabled = !canUpgrade;
          btn.textContent = prevText;
        }
      });
      footerAction = btn;
    }

    const currentPerk = String(f.current_effect || "").trim();
    const nextPerk = String(f.next_effect || "").trim();

    const thumbNode = f.image_url
      ? el(
          "div",
          { className: "facility-card-thumb" },
          el("img", {
            src: String(f.image_url),
            alt: String(f.name || formatSlugLabel(facId)),
            loading: "lazy",
            onError: (ev) => {
              const parent = ev.currentTarget?.parentElement;
              if (parent) parent.hidden = true;
            },
          })
        )
      : null;

    return el(
      "article",
      {
        className: `facility-upgrade-card${rank > 0 ? " is-built" : ""}${isMax ? " is-max" : ""}`,
        "data-facility-id": facId,
      },
      thumbNode,
      el(
        "div",
        { className: "facility-upgrade-head" },
        el(
          "div",
          { className: "facility-upgrade-meta" },
          el("strong", { className: "facility-upgrade-name" }, f.name || formatSlugLabel(facId)),
          f.patron ? el("span", { className: "facility-upgrade-patron muted" }, f.patron) : null
        ),
        pips
      ),
      el(
        "div",
        { className: "facility-upgrade-effects" },
        el(
          "p",
          { className: "facility-effect-current" },
          currentPerk || (rank > 0 ? "Facility online." : "Not yet built.")
        ),
        !isMax && nextPerk
          ? el("p", { className: "facility-effect-next muted" }, `Next: ${nextPerk}`)
          : null
      ),
      el(
        "div",
        { className: "facility-upgrade-footer" },
        el("span", { className: "badge" }, `Rank ${rank}/${facMaxRank}`),
        footerAction
      )
    );
  });

  const boonsStrip =
    activeBoons.length > 0
      ? el(
          "div",
          { className: "active-boons-strip", "aria-label": "Active Sector Boons" },
          el("span", { className: "active-boons-label muted" }, "Active Sector Boons:"),
          ...activeBoons.map((b) =>
            el(
              "span",
              {
                className: "badge badge-barrier active-boon-pill",
                title: `${b.sector_name ? `${b.sector_name}: ` : ""}${b.summary || ""}`.trim(),
              },
              `★ ${b.name || formatSlugLabel(b.id)}${b.summary ? ` · ${b.summary}` : ""}`
            )
          )
        )
      : null;

  const drawer = el(
    "details",
    {
      className: "panel char-log-drawer haven-upgrades-drawer",
      id: "haven-upgrades-drawer",
      open: Boolean(defaultOpen),
    },
    el(
      "summary",
      { className: "haven-upgrades-summary" },
      el(
        "span",
        { className: "haven-upgrades-summary-main" },
        el("strong", { className: "haven-upgrades-title" }, "Haven Outpost Upgrades"),
        renderStatusPill(tierLabel, tierTone),
        renderStatusPill(`${totalRanks}/${maxRanks}`, "default"),
        renderStatusPill(
          `${activeBoons.length} Boon${activeBoons.length === 1 ? "" : "s"}`,
          activeBoons.length > 0 ? "barrier" : "muted"
        )
      )
    ),
    el(
      "div",
      { className: "haven-upgrades-body" },
      !atHaven
        ? el(
            "p",
            { className: "muted haven-upgrades-note" },
            "Return to Haven hex (0, 0) to build outpost upgrades."
          )
        : null,
      el("div", { className: "haven-upgrades-grid" }, ...cards),
      boonsStrip
    )
  );

  if (typeof onToggle === "function") {
    drawer.addEventListener("toggle", () => {
      onToggle(Boolean(drawer.open));
    });
  }

  return drawer;
}

export function renderFactionClocksPanel({
  character = null,
  clocks = [],
  ctx = null,
  atHaven = true,
  expectedRevision = null,
  onChanged = null,
  onBeforeSync = null,
} = {}) {
  if (!Array.isArray(clocks) || clocks.length === 0) {
    return null;
  }

  const meta = getCampaignDisplayMeta(character);
  const rev =
    expectedRevision !== null && expectedRevision !== undefined
      ? expectedRevision
      : meta.revision;
  const activeCount = clocks.filter(
    (c) => String(c.status || "").toLowerCase() === "active"
  ).length;
  const completedCount = clocks.filter(
    (c) => String(c.status || "").toLowerCase() === "completed"
  ).length;

  const cards = clocks.map((clk) => {
    const clockId = String(clk.id || "");
    const segments = Math.max(0, Number(clk.segments ?? 0));
    const maxSeg = Math.max(1, Number(clk.max_segments ?? 6));
    const alignmentRaw = String(clk.alignment || "neutral").trim();
    const alignmentTone = clockAlignmentTone(alignmentRaw);
    const statusInfo = clockStatusMeta(clk.status, alignmentRaw);
    const targetList = Array.isArray(clk.target_sectors)
      ? clk.target_sectors.map((s) => formatSlugLabel(s)).filter(Boolean)
      : [];
    const allianceLabel = clk.alliance_label || formatSlugLabel(clk.alliance_id || "Faction");

    const segBar = el(
      "div",
      {
        className: `clock-segments-bar is-${alignmentTone}`,
        role: "meter",
        "aria-label": `${clk.label || clockId}: ${segments} of ${maxSeg}`,
        "aria-valuemin": "0",
        "aria-valuemax": String(maxSeg),
        "aria-valuenow": String(segments),
      },
      ...Array.from({ length: maxSeg }, (_, idx) =>
        el("span", {
          className: `clock-seg${idx < segments ? " is-filled" : ""}`,
        })
      )
    );

    let footerContent;
    if (clk.requires_archive_hearth) {
      footerContent = el(
        "p",
        { className: "faction-clock-hint muted" },
        "Build Orla's Archive Hearth (Rank 1) at Haven to run Clock Ops"
      );
    } else if (!atHaven) {
      footerContent = el(
        "p",
        { className: "faction-clock-hint muted" },
        "Return to Haven to launch Clock Ops"
      );
    } else {
      const disruptCost = Math.max(0, Number(clk.disrupt_cost_domars ?? 0));
      const supportCost = Math.max(0, Number(clk.support_cost_domars ?? 0));
      const canDisrupt = Boolean(clk.can_disrupt) && Boolean(character?.id);
      const canSupport = Boolean(clk.can_support) && Boolean(character?.id);

      const disruptBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-secondary btn-sm",
          "data-clock-action": "disrupt",
          "data-clock-id": clockId,
          disabled: !canDisrupt,
        },
        `Disrupt · ${disruptCost}D`
      );
      const supportBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-primary btn-sm",
          "data-clock-action": "support",
          "data-clock-id": clockId,
          disabled: !canSupport,
        },
        `Support · ${supportCost}D`
      );

      const triggerOp = async (opAction, activeBtn, siblingBtn) => {
        if (activeBtn.disabled || !character?.id) return;
        const prevActiveText = activeBtn.textContent;
        const prevSibDisabled = siblingBtn.disabled;
        activeBtn.disabled = true;
        siblingBtn.disabled = true;
        activeBtn.textContent = opAction === "disrupt" ? "Disrupting…" : "Supporting…";
        try {
          const res = await runFactionClockAction(ctx, character.id, clockId, opAction, {
            expectedRevision: rev,
            onBeforeSync,
          });
          if (typeof onChanged === "function") {
            await onChanged(res);
          }
        } catch {
          activeBtn.disabled = opAction === "disrupt" ? !canDisrupt : !canSupport;
          siblingBtn.disabled = prevSibDisabled;
          activeBtn.textContent = prevActiveText;
        }
      };

      disruptBtn.addEventListener("click", () => triggerOp("disrupt", disruptBtn, supportBtn));
      supportBtn.addEventListener("click", () => triggerOp("support", supportBtn, disruptBtn));

      footerContent = el(
        "div",
        { className: "faction-clock-actions" },
        disruptBtn,
        supportBtn
      );
    }

    return el(
      "article",
      {
        className: `faction-clock-card is-${statusInfo.label.toLowerCase()}`,
        "data-clock-id": clockId,
      },
      el(
        "div",
        { className: "faction-clock-head" },
        el(
          "div",
          { className: "faction-clock-head-row" },
          buildAllianceMedallion(
            {
              id: clk.alliance_id,
              name: allianceLabel,
              emblem_url: clk.emblem_url,
              emblem: clk.emblem,
            },
            {
              className: "faction-clock-emblem",
              fallbackGlyph: clk.emblem || "⚑",
            }
          ),
          el(
            "div",
            { className: "faction-clock-head-copy" },
            el("strong", { className: "faction-clock-label" }, clk.label || formatSlugLabel(clockId)),
            el(
              "div",
              { className: "faction-clock-badges" },
              el("span", { className: "badge" }, allianceLabel),
              el(
                "span",
                {
                  className:
                    alignmentTone === "ok"
                      ? "badge badge-ok"
                      : alignmentTone === "danger"
                        ? "badge badge-danger"
                        : alignmentTone === "warn"
                          ? "badge badge-warn"
                          : "badge",
                },
                formatSlugLabel(alignmentRaw)
              ),
              renderStatusPill(statusInfo.label, statusInfo.tone)
            )
          )
        )
      ),
      el(
        "div",
        { className: "clock-progress-row" },
        segBar,
        el("span", { className: "clock-seg-count" }, `${segments}/${maxSeg}`)
      ),
      targetList.length > 0
        ? el("p", { className: "clock-targets muted" }, `Targets: ${targetList.join(", ")}`)
        : null,
      clk.effect_summary
        ? el("p", { className: "clock-effect-summary muted" }, clk.effect_summary)
        : null,
      el("div", { className: "faction-clock-footer" }, footerContent)
    );
  });

  return el(
    "section",
    {
      className: "faction-clocks-panel",
      id: "faction-clocks-panel",
      "aria-label": "Regional Faction Clocks",
    },
    el(
      "div",
      { className: "faction-clocks-head" },
      el(
        "div",
        {},
        el("p", { className: "eyebrow", style: "margin: 0;" }, "Regional Agendas · 2471 AD"),
        el("h3", { className: "faction-clocks-title" }, "Faction Clocks Board")
      ),
      el(
        "div",
        { className: "card-meta" },
        renderStatusPill(`${activeCount} Active`, activeCount > 0 ? "warn" : "muted"),
        renderStatusPill(`${completedCount} Completed`, completedCount > 0 ? "gold" : "muted")
      )
    ),
    el("div", { className: "faction-clocks-grid" }, ...cards)
  );
}

export async function runCampaignSpineAction(
  ctx,
  charId,
  payload = {},
  { expectedRevision = null, onBeforeSync = null } = {}
) {
  if (!charId) {
    throw new Error("Missing explorer identifier.");
  }
  const action = String(payload?.action || "").trim().toLowerCase();
  if (!action) {
    throw new Error("Missing campaign spine action.");
  }
  const apiJson = ctx?.apiJson || ctx?.api;
  if (typeof apiJson !== "function") {
    throw new Error("API client unavailable.");
  }

  const body = { action };
  for (const [k, v] of Object.entries(payload)) {
    if (k === "action" || v === undefined || v === null || v === "") continue;
    body[k] = v;
  }
  if (
    body.expected_revision === undefined &&
    Number.isInteger(expectedRevision) &&
    expectedRevision >= 0
  ) {
    body.expected_revision = expectedRevision;
  }

  try {
    const res = await apiJson(
      `/api/campaign/${encodeURIComponent(charId)}/spine-action`,
      {
        method: "POST",
        body: JSON.stringify(body),
      }
    );

    if (typeof onBeforeSync === "function") {
      onBeforeSync(res);
    }
    if (res?.character && typeof ctx?.setActiveCharacter === "function") {
      await ctx.setActiveCharacter(res.character);
    } else if (typeof ctx?.refreshActiveExplorerHud === "function" && res?.character) {
      ctx.refreshActiveExplorerHud(res.character);
    }
    if (typeof ctx?.refreshRoster === "function") {
      ctx.refreshRoster().catch(() => {});
    }

    const rewardParts = [];
    if (Number(res?.xp_awarded || 0) > 0) {
      rewardParts.push(`+${Number(res.xp_awarded).toLocaleString("en-US")} XP`);
    }
    if (Number(res?.domars_awarded || 0) > 0) {
      rewardParts.push(`+${Number(res.domars_awarded).toLocaleString("en-US")}D`);
    }
    const rewardSuffix = rewardParts.length > 0 ? ` (${rewardParts.join(" · ")})` : "";

    if (action === "resolve_finale") {
      playSfx(ctx, "fanfare_milestone");
      const victorTitle = res?.spine_status?.epilogue?.victor_title || "";
      const finaleMsg =
        res?.summary ||
        `Campaign Finale Resolved: ${res?.title || res?.spine_status?.finale_vault_title || "Act IV Finale Complete"}${victorTitle ? ` · ${victorTitle}` : ""}`;
      showToast(`${finaleMsg}${rewardSuffix}`, "gold", 5600);
    } else if (res?.act_advanced) {
      playSfx(ctx, "fanfare_milestone");
      const newAct = res?.new_act || res?.spine_status?.act || "";
      const actHeadline = res?.title || res?.spine_status?.act_title || "Campaign Advanced";
      const hasActPrefix = /^act\s+[0-9ivx]+/i.test(String(actHeadline).trim());
      const toastHeadline = hasActPrefix
        ? `★ ${actHeadline} Unlocked`
        : `★ Act ${newAct} Unlocked: ${actHeadline}`;
      showToast(
        `${toastHeadline}${rewardSuffix}`,
        "gold",
        4800
      );
    } else if (action === "claim_npc_quest") {
      playSfx(ctx, "artifact_ping");
      const msg = res?.summary || res?.title || "Haven story stage claimed.";
      showToast(`${msg}${rewardSuffix}`, "gold", 4000);
    } else {
      playSfx(ctx, "discovery");
      const msg = res?.summary || res?.title || "Campaign milestone updated.";
      showToast(`${msg}${rewardSuffix}`, "gold", 4000);
    }

    return res;
  } catch (err) {
    if (err?.status === 409) {
      showToast(
        err.message || "Campaign state changed in another view. Syncing latest campaign.",
        "warn",
        3800
      );
      if (typeof ctx?.setActiveCharacter === "function") {
        await ctx.setActiveCharacter(charId);
      }
      if (typeof ctx?.refreshRoster === "function") {
        ctx.refreshRoster().catch(() => {});
      }
      return null;
    }
    playSfx(ctx, "hazard_alarm");
    showToast(err?.message || "Could not complete campaign spine action.", "danger", 3800);
    throw err;
  }
}

function deriveShortVaultLabel(vaultTitle, fallback = "Finale Vault") {
  const raw = String(vaultTitle || "").trim();
  if (!raw) return fallback;
  const afterColon = raw.includes(":") ? raw.split(":").slice(1).join(":").trim() : raw;
  return afterColon.replace(/^the\s+/i, "").trim() || fallback;
}

const SPINE_ACT_STEPS = [
  { num: 1, roman: "I", label: "First Breach" },
  { num: 2, roman: "II", label: "2322 Signal" },
  { num: 3, roman: "III", label: "Convergence" },
  { num: 4, roman: "IV", label: "Finale Core" },
];

const EPILOGUE_SCENE_BY_CHOICE = {
  seal_core: "/assets/images/scenes/epilogue-seal-core.webp",
  patron_handover: "/assets/images/scenes/epilogue-patron-handover.webp",
  haven_broadcast: "/assets/images/scenes/epilogue-haven-broadcast.webp",
};

export function renderCampaignSpinePanel({
  character = null,
  spineStatus = null,
  ctx = null,
  defaultOpen = false,
  onChanged = null,
  onBeforeSync = null,
  onToggle = null,
} = {}) {
  if (!spineStatus || typeof spineStatus !== "object" || !hasActiveSoloCampaign(character)) {
    return null;
  }

  const meta = getCampaignDisplayMeta(character);
  const isEndless = Boolean(spineStatus.is_endless ?? meta.isEndless);
  const endlessTier = Math.max(
    1,
    Number(spineStatus.endless_tier ?? meta.endlessTier ?? 1) || 1
  );
  const endlessVaultsCleared = Math.max(
    0,
    Number(spineStatus.endless_vaults_cleared ?? meta.endlessVaultsCleared ?? 0) || 0
  );
  const endlessRewardPct = Math.round((endlessTier - 1) * 15);
  const endlessRewardMult = (1.0 + 0.15 * (endlessTier - 1)).toFixed(2);
  const finaleSectorName = String(
    spineStatus.finale_sector_name || ""
  ).trim();
  const finaleVaultTitle = String(
    spineStatus.finale_vault_title || "The Apocalypse Core"
  ).trim();
  const finaleVaultShort = deriveShortVaultLabel(finaleVaultTitle, "Omega Core");

  const act = Math.max(1, Math.min(4, Number(spineStatus.act ?? meta.act ?? 1) || 1));
  const actTitle = String(spineStatus.act_title || meta.actTitle || `Act ${act}`).trim();
  const nextObjective = String(spineStatus.next_objective || "").trim();
  const nextHint = String(spineStatus.next_action_hint || "").trim();

  const fragments = Array.isArray(spineStatus.signal_fragments)
    ? spineStatus.signal_fragments
    : [];
  const fragmentsCount = Number.isFinite(Number(spineStatus.fragments_count))
    ? Math.max(0, Number(spineStatus.fragments_count))
    : fragments.length;
  const fragmentsNeeded = Math.max(1, Number(spineStatus.fragments_needed ?? 3));

  const canDecrypt = Boolean(spineStatus.can_decrypt_signal);
  const decryptLockReason = spineStatus.decrypt_lock_reason
    ? String(spineStatus.decrypt_lock_reason).trim()
    : null;

  const npcQuests = Array.isArray(spineStatus.npc_quests) ? spineStatus.npc_quests : [];
  const convOptions = Array.isArray(spineStatus.convergence_options)
    ? spineStatus.convergence_options
    : [];
  const omegaClearance = Boolean(spineStatus.omega_clearance);
  const finaleVaultCleared = Boolean(spineStatus.finale_vault_cleared);
  const finaleCompleted = Boolean(spineStatus.finale_completed);
  const finaleReady = finaleVaultCleared && !finaleCompleted;
  const finaleChoices = Array.isArray(spineStatus.finale_choices)
    ? spineStatus.finale_choices
    : [];
  const epilogue =
    spineStatus.epilogue && typeof spineStatus.epilogue === "object"
      ? spineStatus.epilogue
      : null;

  const hasClaimableQuest = npcQuests.some((q) => Boolean(q?.can_claim));
  const hasActionableConvergence =
    !isEndless && act === 3 && !omegaClearance && convOptions.some((o) => Boolean(o?.available));
  const isActionReady =
    (!isEndless && canDecrypt) ||
    hasClaimableQuest ||
    hasActionableConvergence ||
    (!isEndless && finaleReady);
  const isOpen = Boolean(
    defaultOpen || (!isEndless && (canDecrypt || finaleReady))
  );

  const runActionAndNotify = async (payload, btn, pendingLabel, restoreFn) => {
    if (!character?.id || (btn && btn.disabled)) return;
    const prevText = btn ? btn.textContent : "";
    if (btn) {
      btn.disabled = true;
      btn.textContent = pendingLabel;
    }
    try {
      const res = await runCampaignSpineAction(ctx, character.id, payload, {
        expectedRevision: meta.revision,
        onBeforeSync,
      });
      if (typeof onChanged === "function") {
        await onChanged(res);
      }
    } catch {
      if (typeof restoreFn === "function") {
        restoreFn();
      } else if (btn) {
        btn.disabled = false;
        btn.textContent = prevText;
      }
    }
  };

  // 4-Act Stepper (hidden in Endless Frontier sandbox)
  const actStepper = isEndless
    ? el(
        "section",
        {
          className: "endless-frontier-panel",
          "aria-label": "Endless Frontier Tier Progress",
        },
        el(
          "div",
          { className: "endless-stats-grid" },
          el(
            "div",
            { className: "endless-stat-card" },
            el("span", { className: "eyebrow" }, "Current Frontier Tier"),
            el("strong", { className: "endless-stat-value" }, `Tier ${endlessTier}`)
          ),
          el(
            "div",
            { className: "endless-stat-card" },
            el("span", { className: "eyebrow" }, "Vaults Cleared"),
            el("strong", { className: "endless-stat-value" }, String(endlessVaultsCleared))
          ),
          el(
            "div",
            { className: "endless-stat-card" },
            el("span", { className: "eyebrow" }, "Reward Scaling"),
            el("strong", { className: "endless-stat-value" }, `×${endlessRewardMult} (+${endlessRewardPct}%)`)
          ),
          el(
            "div",
            { className: "endless-stat-card" },
            el("span", { className: "eyebrow" }, "Vault DC Offset"),
            el("strong", { className: "endless-stat-value" }, `+${Math.max(0, endlessTier - 1)} DC`)
          )
        ),
        el(
          "p",
          { className: "muted endless-tier-note" },
          `${endlessVaultsCleared % 3}/3 distinct Vault clears toward Tier ${endlessTier + 1} · Deploy to any sector infinitely.`
        )
      )
    : el(
        "ol",
        { className: "spine-act-stepper", "aria-label": "4-Act Campaign Progress" },
        ...SPINE_ACT_STEPS.map((step) => {
          const isDone = step.num < act || (step.num === 4 && finaleCompleted);
          const isCurrent = step.num === act && !(step.num === 4 && finaleCompleted);
          const cls = ["spine-act-step"];
          if (isDone) cls.push("is-done");
          if (isCurrent) cls.push("is-current");
          const stepLabel = step.num === 4 ? finaleVaultShort : step.label;
          return el(
            "li",
            {
              className: cls.join(" "),
              "aria-current": isCurrent ? "step" : null,
            },
            el(
              "span",
              { className: "spine-act-num", "aria-hidden": "true" },
              isDone ? "✓" : step.roman
            ),
            el("span", { className: "spine-act-label" }, stepLabel)
          );
        })
      );

  // Signal Fragments pills (story cartridges only)
  const fragmentNodes = isEndless
    ? []
    : fragments.map((frag) =>
        el(
          "span",
          {
            className: `badge ${frag.decrypted ? "badge-gold" : "badge-barrier"} spine-fragment-pill`,
            title: [frag.sector_name, frag.title].filter(Boolean).join(" · "),
          },
          `${frag.decrypted ? "★" : "◉"} ${frag.code || frag.id || "SIG-2322"}${frag.sector_name ? ` · ${frag.sector_name}` : ""}`
        )
      );
  if (!isEndless && fragmentsCount < fragmentsNeeded) {
    for (let i = fragments.length; i < fragmentsNeeded; i += 1) {
      fragmentNodes.push(
        el(
          "span",
          { className: "badge spine-fragment-pill is-empty" },
          `◌ Fragment ${i + 1}/${fragmentsNeeded}`
        )
      );
    }
  }

  const objectiveBox = el(
    "div",
    { className: "spine-objective-box" },
    el(
      "div",
      { className: "spine-objective-copy" },
      el(
        "strong",
        { className: "spine-objective-text" },
        nextObjective || (finaleCompleted ? "Campaign Complete — Free Roam Active" : "Continue exploring the 2471 frontier.")
      ),
      nextHint ? el("span", { className: "spine-objective-hint muted" }, nextHint) : null
    ),
    fragmentNodes.length > 0
      ? el(
          "div",
          { className: "spine-fragments-strip", "aria-label": "Signal Fragments" },
          ...fragmentNodes
        )
      : null
  );

  // Act II Decrypt Bar (story cartridges only)
  let decryptBar = null;
  if (!isEndless && act === 2 && fragmentsCount >= fragmentsNeeded) {
    const decryptBtn = el(
      "button",
      {
        type: "button",
        id: "spine-decrypt-btn",
        className: "btn btn-primary btn-sm",
        disabled: !canDecrypt || !character?.id,
      },
      "Decrypt 2322 Signal"
    );
    decryptBtn.addEventListener("click", () => {
      runActionAndNotify(
        { action: "decrypt_signal" },
        decryptBtn,
        "Decrypting…",
        () => {
          decryptBtn.disabled = !canDecrypt || !character?.id;
          decryptBtn.textContent = "Decrypt 2322 Signal";
        }
      );
    });

    decryptBar = el(
      "div",
      { className: "spine-decrypt-bar" },
      el(
        "div",
        { className: "spine-decrypt-copy" },
        el(
          "strong",
          { className: "spine-decrypt-title" },
          "All 3 Signal Fragments Ready for Decryption"
        ),
        !canDecrypt && decryptLockReason
          ? el("p", { className: "spine-lock-note muted" }, decryptLockReason)
          : el(
              "p",
              { className: "spine-decrypt-sub muted" },
              "Cross-reference the 2322 transmissions at Haven to unlock Act III: Convergence."
            )
      ),
      decryptBtn
    );
  }

  // Act III Convergence Grid (story cartridges only)
  let convergenceSection = null;
  if (!isEndless && act === 3 && !omegaClearance && convOptions.length > 0) {
    const convCards = convOptions.map((opt) => {
      const pathId = String(opt?.path || "");
      const available = Boolean(opt?.available) && Boolean(character?.id);
      const costDomars = Math.max(0, Number(opt?.cost_domars || 0));
      const eligibleAlliances = Array.isArray(opt?.eligible_alliances)
        ? opt.eligible_alliances
        : [];
      const isPatron = pathId === "patron_alliance";

      let patronSelect = null;
      if (isPatron && eligibleAlliances.length > 0) {
        patronSelect = el(
          "select",
          {
            id: "spine-patron-select",
            className: "spine-patron-select",
            "aria-label": "Select Patron Cryptic Alliance",
          },
          ...eligibleAlliances.map((a) => {
            const rep = Number(a?.reputation ?? 0);
            const repTxt = `${rep >= 0 ? "+" : ""}${rep}`;
            return el(
              "option",
              { value: String(a?.id || "") },
              `${a?.name || formatSlugLabel(a?.id)} (${repTxt})`
            );
          })
        );
      }

      const btnLabel =
        costDomars > 0
          ? `${opt?.label || "Forge Path"} · ${costDomars}D`
          : String(opt?.label || "Forge Path");
      const convBtn = el(
        "button",
        {
          type: "button",
          className: `btn ${available ? "btn-primary" : "btn-secondary"} btn-sm`,
          "data-convergence-path": pathId,
          disabled: !available,
        },
        btnLabel
      );
      convBtn.addEventListener("click", () => {
        const actionPayload = { action: "forge_convergence", path: pathId };
        if (isPatron && patronSelect && patronSelect.value) {
          actionPayload.alliance_id = patronSelect.value;
        }
        runActionAndNotify(actionPayload, convBtn, "Forging…", () => {
          convBtn.disabled = !available;
          convBtn.textContent = btnLabel;
        });
      });

      return el(
        "article",
        {
          className: `spine-convergence-card${available ? " is-available" : " is-locked"}`,
          "data-convergence-card": pathId,
        },
        el("strong", { className: "spine-convergence-title" }, opt?.label || formatSlugLabel(pathId)),
        opt?.summary ? el("p", { className: "spine-convergence-summary muted" }, opt.summary) : null,
        patronSelect,
        !opt?.available && opt?.lock_reason
          ? el("p", { className: "spine-lock-note muted" }, opt.lock_reason)
          : null,
        el("div", { className: "spine-convergence-footer" }, convBtn)
      );
    });

    convergenceSection = el(
      "section",
      { className: "spine-convergence-section", "aria-label": "Act III Convergence Paths" },
      el(
        "p",
        { className: "eyebrow spine-section-eyebrow" },
        `Act III · Forge Clearance for ${finaleSectorName || finaleVaultShort}`
      ),
      el("div", { className: "spine-convergence-grid" }, ...convCards)
    );
  }

  // Act IV Finale Decision Panel (story cartridges only)
  let finalePanel = null;
  if (!isEndless && finaleReady) {
    const choiceCards = finaleChoices.map((fc) => {
      const choiceKey = String(fc?.choice || "");
      const imageUrl =
        String(fc?.image_url || "").trim() ||
        EPILOGUE_SCENE_BY_CHOICE[choiceKey.toLowerCase()] ||
        "";
      const thumbNode = imageUrl
        ? el(
            "div",
            { className: "spine-finale-choice-thumb" },
            el("img", {
              src: imageUrl,
              alt: fc?.label || formatSlugLabel(choiceKey),
              loading: "lazy",
              onError: (ev) => {
                const parent = ev.currentTarget?.parentElement;
                if (parent) parent.hidden = true;
              },
            })
          )
        : null;
      const chooseBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-primary btn-sm",
          "data-finale-choice": choiceKey,
          disabled: !character?.id,
        },
        `Choose: ${fc?.label || formatSlugLabel(choiceKey)}`
      );
      chooseBtn.addEventListener("click", () => {
        runActionAndNotify(
          { action: "resolve_finale", finale_choice: choiceKey },
          chooseBtn,
          "Resolving…",
          () => {
            chooseBtn.disabled = !character?.id;
            chooseBtn.textContent = `Choose: ${fc?.label || formatSlugLabel(choiceKey)}`;
          }
        );
      });

      return el(
        "article",
        { className: "spine-finale-choice-card" },
        thumbNode,
        el(
          "div",
          { className: "spine-finale-choice-head" },
          el("strong", { className: "spine-finale-choice-title" }, fc?.label || formatSlugLabel(choiceKey)),
          fc?.victor_title
            ? el("span", { className: "badge badge-gold" }, `Title: ${fc.victor_title}`)
            : null
        ),
        fc?.summary ? el("p", { className: "spine-finale-choice-summary muted" }, fc.summary) : null,
        el("div", { className: "spine-finale-choice-footer" }, chooseBtn)
      );
    });

    finalePanel = el(
      "section",
      {
        id: "campaign-finale-panel",
        className: "spine-finale-panel",
        "aria-label": "Act IV Finale Decision",
      },
      el("p", { className: "eyebrow spine-section-eyebrow" }, `★ Act IV Finale · ${finaleVaultShort} Secured`),
      el("h3", { className: "spine-finale-heading" }, `Choose the Fate of ${finaleVaultTitle}`),
      el("div", { className: "spine-finale-choices" }, ...choiceCards)
    );
  }

  // Epilogue Celebration Card (story cartridges only)
  let epilogueCard = null;
  if (!isEndless && finaleCompleted && epilogue) {
    const epilogueImageUrl =
      String(epilogue.image_url || "").trim() ||
      EPILOGUE_SCENE_BY_CHOICE[String(epilogue.choice || "").toLowerCase()] ||
      "";
    const epilogueArtNode = epilogueImageUrl
      ? el(
          "div",
          { className: "spine-epilogue-art" },
          el("img", {
            src: epilogueImageUrl,
            alt: epilogue.headline || epilogue.title || "Campaign Epilogue",
            loading: "lazy",
            onError: (ev) => {
              const parent = ev.currentTarget?.parentElement;
              if (parent) parent.hidden = true;
            },
          })
        )
      : null;
    epilogueCard = el(
      "section",
      {
        id: "campaign-epilogue-card",
        className: "spine-epilogue-card",
        "aria-label": "Campaign Epilogue",
      },
      epilogueArtNode,
      el(
        "div",
        { className: "spine-epilogue-head" },
        el(
          "div",
          { className: "spine-epilogue-titles" },
          el(
            "p",
            { className: "eyebrow spine-section-eyebrow" },
            `Campaign Complete${epilogue.completed_day ? ` · Day ${epilogue.completed_day}` : ""}`
          ),
          el(
            "h3",
            { className: "spine-epilogue-headline" },
            epilogue.headline || epilogue.title || meta.title
          )
        ),
        epilogue.victor_title
          ? el("span", { className: "badge badge-gold spine-victor-badge" }, `★ ${epilogue.victor_title}`)
          : null
      ),
      epilogue.narrative
        ? el("p", { className: "spine-epilogue-narrative" }, epilogue.narrative)
        : null,
      el(
        "p",
        { className: "spine-epilogue-note muted" },
        "Keep exploring the 2471 wasteland in free roam, or click End Campaign anytime while keeping your permanent Victor Title on your explorer."
      ),
      el(
        "div",
        { className: "spine-zine-footer" },
        el(
          "button",
          {
            type: "button",
            id: "spine-chronicle-zine-btn",
            className: "btn btn-primary btn-sm",
            onClick: () => openChronicleZineModal({ character, ctx }),
          },
          "📖 Illustrated Chronicle Zine (Print / PDF)"
        )
      )
    );
  }

  // Compact 4-row NPC Story Chains
  let npcQuestSection = null;
  if (npcQuests.length > 0) {
    const doneQuests = npcQuests.filter((q) => Boolean(q?.all_completed)).length;
    const rows = npcQuests.map((q) => {
      const qId = String(q?.id || "");
      const stagesDone = Math.max(0, Number(q?.stages_completed ?? 0));
      const totalStages = Math.max(1, Number(q?.total_stages ?? 3));
      const allDone = Boolean(q?.all_completed);
      const canClaim = Boolean(q?.can_claim);
      const progress = Math.max(0, Number(q?.progress ?? 0));
      const target = Math.max(0, Number(q?.target ?? 0));

      let actionNode;
      if (canClaim) {
        const claimBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            "data-claim-npc-quest": qId,
            disabled: !character?.id,
          },
          "Claim Reward"
        );
        claimBtn.addEventListener("click", () => {
          runActionAndNotify(
            { action: "claim_npc_quest", quest_id: qId },
            claimBtn,
            "Claiming…",
            () => {
              claimBtn.disabled = !character?.id;
              claimBtn.textContent = "Claim Reward";
            }
          );
        });
        actionNode = claimBtn;
      } else if (allDone) {
        actionNode = el("span", { className: "badge badge-ok" }, "Complete ✓");
      } else if (target > 0) {
        actionNode = el("span", { className: "badge" }, `${Math.min(progress, target)}/${target}`);
      } else {
        actionNode = null;
      }

      const rowCls = ["npc-quest-row"];
      if (canClaim) rowCls.push("is-claimable");
      if (allDone) rowCls.push("is-complete");

      const stageDesc = allDone
        ? "All story stages completed."
        : [
            q?.current_stage_title ? String(q.current_stage_title) : "",
            q?.objective ? String(q.objective) : "",
          ]
            .filter(Boolean)
            .join(": ");

      const avatarMeta = NPC_QUEST_AVATAR_META[qId] || null;
      const avatarNode = avatarMeta
        ? buildNpcAvatar(avatarMeta, "npc-quest-avatar")
        : null;

      return el(
        "div",
        {
          className: rowCls.join(" "),
          "data-npc-quest-id": qId,
        },
        avatarNode,
        el(
          "div",
          { className: "npc-quest-main" },
          el(
            "div",
            { className: "npc-quest-meta" },
            q?.patron ? el("span", { className: "badge" }, String(q.patron)) : null,
            el("strong", { className: "npc-quest-title" }, String(q?.title || formatSlugLabel(qId))),
            el(
              "span",
              { className: `badge${allDone ? " badge-ok" : canClaim ? " badge-gold" : ""}` },
              `Stage ${stagesDone}/${totalStages}`
            )
          ),
          stageDesc ? el("span", { className: "npc-quest-objective muted" }, stageDesc) : null,
          !allDone && q?.reward_summary
            ? el("span", { className: "npc-quest-reward" }, `Reward: ${q.reward_summary}`)
            : null
        ),
        actionNode ? el("div", { className: "npc-quest-actions" }, actionNode) : null
      );
    });

    npcQuestSection = el(
      "section",
      { className: "npc-quest-section", "aria-label": "Haven NPC Story Chains" },
      el(
        "div",
        { className: "npc-quest-head" },
        el("span", { className: "eyebrow spine-section-eyebrow" }, "Haven NPC Story Chains"),
        el("span", { className: "badge" }, `${doneQuests}/${npcQuests.length} Complete`)
      ),
      el("div", { className: "npc-quest-list" }, ...rows)
    );
  }

  const drawer = el(
    "details",
    {
      className: "panel char-log-drawer campaign-spine-drawer",
      id: "campaign-spine-drawer",
      open: isOpen,
    },
    el(
      "summary",
      { className: "haven-upgrades-summary campaign-spine-summary" },
      el(
        "span",
        { className: "haven-upgrades-summary-main" },
        el(
          "strong",
          { className: "haven-upgrades-title" },
          isEndless
            ? `Endless Frontier · Tier ${endlessTier}`
            : /^act\s+[0-9ivx]+/i.test(String(actTitle || "").trim())
              ? actTitle
              : `Act ${act} · ${actTitle}`
        ),
        isEndless
          ? renderStatusPill(`Vaults Cleared: ${endlessVaultsCleared}`, endlessVaultsCleared > 0 ? "gold" : "default")
          : renderStatusPill(
              `Fragments ${fragmentsCount}/${fragmentsNeeded}`,
              fragmentsCount >= fragmentsNeeded ? "gold" : "default"
            ),
        isEndless
          ? renderStatusPill(`Reward Scaling: ×${endlessRewardMult}`, "barrier")
          : finaleCompleted && epilogue?.victor_title
            ? renderStatusPill(`★ ${epilogue.victor_title}`, "gold")
            : omegaClearance
              ? renderStatusPill(
                  meta.presetId === "mech-lands-rebellion"
                    ? "Think-Tank Clearance"
                    : meta.presetId === "green-tide-bramble"
                      ? "Canopy Clearance"
                      : "Omega Clearance",
                  "ok"
                )
              : null,
        isActionReady ? renderStatusPill("★ Action Ready", "gold") : null
      )
    ),
    el(
      "div",
      { className: "campaign-spine-body" },
      actStepper,
      finalePanel,
      epilogueCard,
      objectiveBox,
      decryptBar,
      convergenceSection,
      npcQuestSection,
      !epilogueCard
        ? el(
            "div",
            { className: "spine-zine-footer" },
            el(
              "button",
              {
                type: "button",
                id: "spine-chronicle-zine-btn",
                className: "btn btn-secondary btn-sm",
                onClick: () => openChronicleZineModal({ character, ctx }),
              },
              "📖 Illustrated Chronicle Zine (Print / PDF)"
            )
          )
        : null
    )
  );

  if (typeof onToggle === "function") {
    drawer.addEventListener("toggle", () => {
      onToggle(Boolean(drawer.open));
    });
  }

  return drawer;
}

export function openEndCampaignConfirmModal(
  ctx,
  character,
  { onEnded = null, trigger = null } = {}
) {
  if (!character?.id || !hasActiveSoloCampaign(character)) {
    return;
  }
  const openDialog = ctx?.openDialog || ctx?.openModal;
  const closeDialog = ctx?.closeDialog || ctx?.closeModal;
  const apiJson = ctx?.apiJson || ctx?.api;
  if (typeof openDialog !== "function" || typeof apiJson !== "function") {
    return;
  }

  const charId = character.id;
  const meta = getCampaignDisplayMeta(character);
  const errorBox = el("div", {
    className: "char-banner char-banner-error",
    role: "alert",
    hidden: true,
  });

  const cancelBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-secondary",
      onClick: () => {
        if (typeof closeDialog === "function") closeDialog();
      },
    },
    "Keep Playing"
  );

  const confirmBtn = el(
    "button",
    {
      type: "button",
      id: "confirm-end-campaign-btn",
      className: "btn btn-danger",
    },
    "End Campaign"
  );

  confirmBtn.addEventListener("click", async () => {
    confirmBtn.disabled = true;
    cancelBtn.disabled = true;
    confirmBtn.textContent = "Ending…";
    errorBox.hidden = true;
    errorBox.textContent = "";

    const body = {};
    if (meta.revision !== null) {
      body.expected_revision = meta.revision;
    }

    try {
      const res = await apiJson(`/api/campaign/${encodeURIComponent(charId)}/end`, {
        method: "POST",
        body: JSON.stringify(body),
      });

      clearPlayCombatSnapshotForChar(charId);

      if (res?.character && typeof ctx?.setActiveCharacter === "function") {
        await ctx.setActiveCharacter(res.character);
      } else if (typeof ctx?.refreshActiveExplorerHud === "function" && res?.character) {
        ctx.refreshActiveExplorerHud(res.character);
      }
      if (typeof ctx?.refreshRoster === "function") {
        ctx.refreshRoster().catch(() => {});
      }

      playSfx(ctx, "panel_shift");
      const prevTitle = res?.previous_campaign_title || meta.title;
      showToast(
        `Campaign ended: ${prevTitle}. ${character.name || "Your explorer"} is ready for a new journey.`,
        "gold",
        4000
      );

      if (typeof closeDialog === "function") closeDialog();
      if (typeof onEnded === "function") {
        await onEnded(res);
      }
    } catch (err) {
      if (err?.status === 409) {
        showToast(
          err.message || "Campaign state changed in another view. Reloading explorer.",
          "warn",
          4000
        );
        if (typeof closeDialog === "function") closeDialog();
        if (typeof ctx?.setActiveCharacter === "function") {
          await ctx.setActiveCharacter(charId);
        }
        if (typeof ctx?.refreshRoster === "function") {
          ctx.refreshRoster().catch(() => {});
        }
        if (typeof onEnded === "function") {
          await onEnded(null);
        }
        return;
      }

      confirmBtn.disabled = false;
      cancelBtn.disabled = false;
      confirmBtn.textContent = "End Campaign";
      const msg = err?.message || "Could not end campaign.";
      errorBox.textContent = msg;
      errorBox.hidden = false;
      playSfx(ctx, "hazard_alarm");
      showToast(msg, "danger", 3600);
    }
  });

  const modalContent = el(
    "div",
    { className: "campaign-end-modal" },
    el(
      "p",
      { className: "campaign-end-intro" },
      `Ending "${meta.title}" (Act ${meta.act} · Day ${meta.campaignDay}) clears campaign progress while keeping ${character.name || "your explorer"} intact for future adventures.`
    ),
    el(
      "div",
      { className: "campaign-end-grid" },
      el(
        "section",
        { className: "campaign-end-col is-cleared", "aria-label": "Cleared on Campaign End" },
        el("h3", { className: "campaign-end-col-title" }, "Cleared on Campaign End"),
        el(
          "ul",
          { className: "campaign-end-list" },
          ...CLEARED_ITEMS.map((item) => el("li", {}, item))
        )
      ),
      el(
        "section",
        { className: "campaign-end-col is-kept", "aria-label": "Kept on Your Explorer" },
        el("h3", { className: "campaign-end-col-title" }, "Kept on Your Explorer"),
        el(
          "ul",
          { className: "campaign-end-list" },
          ...KEPT_ITEMS.map((item) => el("li", {}, item))
        )
      )
    ),
    errorBox,
    el(
      "div",
      { className: "campaign-end-actions" },
      cancelBtn,
      confirmBtn
    )
  );

  openDialog({
    title: "End Solo Campaign",
    subtitle: `${character.name || "Explorer"} · ${meta.title}`,
    content: modalContent,
    trigger,
  });
}

export function renderCampaignControlCard({
  character = null,
  ctx = null,
  compact = false,
  onChanged = null,
  campaignSummary = null,
  campaignPresets = null,
  heading = "",
  description = "",
  extraActions = [],
} = {}) {
  if (!character || !character.id) {
    return null;
  }

  const active = hasActiveSoloCampaign(character);

  if (!active) {
    const validExtras = (Array.isArray(extraActions) ? extraActions : []).filter(Boolean);

    if (!compact) {
      return renderCampaignCartridgeRack({
        character,
        catalog: campaignPresets,
        ctx,
        heading,
        description,
        extraActions: validExtras,
        onStartRequested: async ({
          title,
          presetId,
          ngPlusTier,
          seedCode,
          rulesModifiers,
        }) => {
          const res = await startExplorerCampaign(ctx, character.id, {
            title,
            presetId,
            ngPlusTier,
            seedCode,
            rulesModifiers,
          });
          if (typeof onChanged === "function") {
            await onChanged({ action: "start", result: res });
          }
          return res;
        },
      });
    }

    const titleInput = el("input", {
      type: "text",
      id: "campaign-title-input",
      className: "campaign-title-input",
      maxlength: "80",
      placeholder: DEFAULT_CAMPAIGN_TITLE,
      "aria-label": "Campaign title (optional)",
      autocomplete: "off",
    });

    const startBtn = el(
      "button",
      {
        type: "button",
        id: "start-campaign-btn",
        className: "btn btn-primary btn-sm",
      },
      "Start Campaign"
    );

    const handleStart = async () => {
      if (startBtn.disabled) return;
      startBtn.disabled = true;
      const prevLabel = startBtn.textContent;
      startBtn.textContent = "Starting…";
      try {
        const res = await startExplorerCampaign(ctx, character.id, {
          title: titleInput.value,
        });
        if (typeof onChanged === "function") {
          await onChanged({ action: "start", result: res });
        }
      } catch {
        startBtn.disabled = false;
        startBtn.textContent = prevLabel;
      }
    };

    startBtn.addEventListener("click", handleStart);
    titleInput.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        handleStart();
      }
    });

    return el(
      "section",
      {
        className: "campaign-control-card is-inactive is-compact",
        "aria-label": "Solo Campaign Controls",
      },
      el(
        "div",
        { className: "campaign-control-info" },
        el("span", { className: "campaign-control-dot", "aria-hidden": "true" }),
        el(
          "div",
          { className: "campaign-control-copy" },
          el("strong", { className: "campaign-control-title" }, heading || "Solo Campaign · Not Started"),
          el(
            "span",
            { className: "campaign-control-sub muted" },
            description || "Start a campaign to unlock Haven districts and faction tracking."
          )
        )
      ),
      el(
        "div",
        { className: "campaign-control-actions" },
        titleInput,
        startBtn,
        ...validExtras
      )
    );
  }

  const meta = getCampaignDisplayMeta(character, campaignSummary);

  const endBtn = el(
    "button",
    {
      type: "button",
      id: "end-campaign-btn",
      className: "btn btn-danger-outline btn-sm",
      onClick: (ev) => {
        openEndCampaignConfirmModal(ctx, character, {
          trigger: ev.currentTarget,
          onEnded: async (res) => {
            if (typeof onChanged === "function") {
              await onChanged({ action: "end", result: res });
            }
          },
        });
      },
    },
    "End Campaign"
  );

  const metaPills = [];
  metaPills.push(el("span", { className: "badge campaign-cartridge-badge" }, meta.presetCode));
  if (meta.isEndless) {
    metaPills.push(renderStatusPill(`Endless Tier ${meta.endlessTier}`, "barrier"));
  } else {
    metaPills.push(renderStatusPill(`Act ${meta.act}`, "gold"));
  }
  metaPills.push(renderStatusPill(`Day ${meta.campaignDay}`, "ok"));
  metaPills.push(renderStatusPill(meta.prosperityLabel, "default"));
  if (meta.ngPlusTier && meta.ngPlusTier !== "standard") {
    metaPills.push(
      el(
        "span",
        {
          className: `badge ${meta.ngPlusTier === "deathlands" ? "badge-danger" : "badge-warn"} campaign-ng-badge`,
        },
        meta.ngPlusLabel
      )
    );
  }
  if (meta.seedCode) {
    metaPills.push(
      el("span", { className: "badge campaign-seed-pill" }, `Seed: ${meta.seedCode}`)
    );
  }
  if (meta.rulesModifiers.harsh_wastes) {
    metaPills.push(
      el("span", { className: "badge badge-warn campaign-mod-pill" }, "Harsh Wastes")
    );
  }
  if (meta.rulesModifiers.mutant_bloom) {
    metaPills.push(
      el("span", { className: "badge badge-ok campaign-mod-pill" }, "Mutant Bloom")
    );
  }

  return el(
    "section",
    {
      className: `campaign-control-card is-active${compact ? " is-compact" : ""}`,
      "aria-label": "Active Solo Campaign",
    },
    el(
      "div",
      { className: "campaign-control-info" },
      el("span", { className: "campaign-control-dot", "aria-hidden": "true" }),
      el(
        "div",
        { className: "campaign-control-copy" },
        el(
          "div",
          { className: "campaign-control-headline" },
          el("strong", { className: "campaign-control-title" }, meta.title),
          ...metaPills
        ),
        !compact && meta.actTitle
          ? el("span", { className: "campaign-control-sub muted" }, meta.actTitle)
          : null
      )
    ),
    el(
      "div",
      { className: "campaign-control-actions" },
      endBtn
    )
  );
}
