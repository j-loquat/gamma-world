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
import { el, renderStatusPill, showToast } from "/web/js/ui_shared.js?v=20";

export const DEFAULT_CAMPAIGN_TITLE = "The 2471 Apocalypse Signal";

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

  return {
    title,
    act,
    actTitle,
    campaignDay,
    prosperityTier,
    prosperityLabel,
    revision,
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
  { title = "" } = {}
) {
  if (!charId) {
    throw new Error("No active explorer selected.");
  }
  const apiJson = ctx?.apiJson || ctx?.api;
  if (typeof apiJson !== "function") {
    throw new Error("API client unavailable.");
  }

  const trimmedTitle = String(title || "").trim();
  const payload = trimmedTitle ? { title: trimmedTitle } : {};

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

    return el(
      "article",
      {
        className: `facility-upgrade-card${rank > 0 ? " is-built" : ""}${isMax ? " is-max" : ""}`,
        "data-facility-id": facId,
      },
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
  heading = "",
  description = "",
  extraActions = [],
} = {}) {
  if (!character || !character.id) {
    return null;
  }

  const active = hasActiveSoloCampaign(character);

  if (!active) {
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
        className: compact ? "btn btn-primary btn-sm" : "btn btn-primary",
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

    const validExtras = (Array.isArray(extraActions) ? extraActions : []).filter(Boolean);

    if (compact) {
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

    return el(
      "section",
      {
        className: "campaign-control-card is-inactive is-launch",
        "aria-label": "Solo Campaign Launch",
      },
      el(
        "div",
        { className: "campaign-control-copy" },
        el("p", { className: "eyebrow campaign-control-eyebrow" }, "Gamma World · 2471 AD"),
        el("h2", { className: "campaign-control-heading" }, heading || "Solo Campaign · Not Started"),
        el(
          "p",
          { className: "campaign-control-desc muted" },
          description ||
            "Starting a solo campaign opens Haven Outpost's five districts, tracks Cryptic Alliance standings, and unlocks Wasteland Deployment."
        )
      ),
      el(
        "div",
        { className: "campaign-launch-form" },
        el(
          "label",
          { className: "campaign-title-label", for: "campaign-title-input" },
          "Campaign Title (optional)"
        ),
        el(
          "div",
          { className: "campaign-control-actions" },
          titleInput,
          startBtn,
          ...validExtras
        )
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
          renderStatusPill(`Act ${meta.act}`, "gold"),
          renderStatusPill(`Day ${meta.campaignDay}`, "ok"),
          renderStatusPill(meta.prosperityLabel, "default")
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
