/**
 * Field Gear, Utility Mutation & Sentient Plant Innate Activation Console.
 *
 * Strictly zero-CDN, zero-innerHTML Safe-DOM module matching 1978 Gamma World
 * dark forest, botanical emerald & antique gold styling. Compatible with both
 * real browsers and `tests/frontend_regression.mjs`.
 */

import {
  buildItemIcon,
  el,
  isExplorerFallen,
  showToast,
} from "/web/js/ui_shared.js?v=20";

const NON_ARTIFACT_GLYPHS = {
  photosynthesis: "🌱",
  "weather-manipulation": "☁",
  "sensory-pulse": "◎",
  "mimicry-veil": "✦",
  "field-regeneration": "✚",
};

const KIND_LABELS = {
  artifact: "Field Artifact",
  mutation: "Utility Mutation",
  innate: "Sentient Plant",
};

function isExplorerInStasis(sheet) {
  const hazards = Array.isArray(sheet?.active_hazards) ? sheet.active_hazards : [];
  return hazards.some(
    (h) => h && String(h.kind || "").trim().toLowerCase() === "stasis"
  );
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

function buildAbilityIcon(ab) {
  const kind = String(ab?.kind || "").toLowerCase();
  if (kind === "artifact") {
    return buildItemIcon(
      { id: ab.icon_slug || ab.id, name: ab.name || "Artifact" },
      "artifact",
      "field-gear-item-icon"
    );
  }
  const glyph = NON_ARTIFACT_GLYPHS[ab?.icon_slug || ab?.id] || (kind === "innate" ? "🌱" : "✦");
  return el(
    "span",
    {
      className: `field-gear-glyph is-${kind || "mutation"}`,
      "aria-hidden": "true",
    },
    glyph
  );
}

/**
 * Render the collapsible Field Gear & Utility Powers console.
 *
 * Returns `null` when the explorer has no eligible field abilities.
 */
export function renderFieldGearConsole({
  character,
  expedition = null,
  fieldAbilities = [],
  ctx,
  onUpdated,
  compact = false,
} = {}) {
  if (!character?.id || !Array.isArray(fieldAbilities) || fieldAbilities.length === 0) {
    return null;
  }

  const readyCount = fieldAbilities.filter((ab) => Boolean(ab?.available)).length;
  const fallen = isExplorerFallen(character);
  const stasis = isExplorerInStasis(character);
  const inExpedition = Boolean(expedition && typeof expedition === "object");
  const defaultOpen = !compact && inExpedition && readyCount > 0;

  const consoleClasses = ["field-gear-console", "card"];
  if (compact) consoleClasses.push("is-compact");

  const grid = el("div", { className: "field-gear-grid" });
  const feedbackEl = el("p", {
    className: "field-gear-feedback muted",
    hidden: true,
    "aria-live": "polite",
  });

  let busy = false;

  for (const ab of fieldAbilities) {
    if (!ab || !ab.id) continue;
    const kind = String(ab.kind || "mutation").toLowerCase();
    const kindLabel = KIND_LABELS[kind] || "Utility Power";
    const blockedByCondition = fallen || stasis;
    const isEnabled = Boolean(ab.available) && !blockedByCondition;
    const disableReason = fallen
      ? "Explorer is fallen (0 HP / fatal affliction)."
      : stasis
        ? "Explorer is in medical stasis."
        : ab.disabled_reason || "Unavailable right now.";

    const activateBtn = el(
      "button",
      {
        type: "button",
        className: `btn ${isEnabled ? "btn-primary" : "btn-secondary"} btn-sm field-gear-btn`,
        dataset: { fieldAbility: String(ab.id) },
        disabled: !isEnabled,
        title: isEnabled ? ab.label || ab.name : disableReason,
      },
      isEnabled ? "Activate" : "Unavailable"
    );

    activateBtn.addEventListener("click", async () => {
      if (busy || activateBtn.disabled || !ctx?.apiJson) return;
      busy = true;
      activateBtn.disabled = true;
      const originalLabel = activateBtn.textContent;
      activateBtn.textContent = "Activating…";
      feedbackEl.hidden = true;
      try {
        const res = await ctx.apiJson("/api/expedition/use-field-gear", {
          method: "POST",
          body: JSON.stringify({
            char_id: character.id,
            ability_id: ab.id,
          }),
        });
        const weatherId = res?.expedition?.weather?.id;
        if (
          (ab.id === "weather-manipulation" || weatherId === "clear_sky") &&
          weatherId &&
          typeof ctx.setAtmosphericContext === "function"
        ) {
          ctx.setAtmosphericContext({ weather: weatherId });
        }
        if (typeof onUpdated === "function") {
          await onUpdated(res);
        }
        if (res?.character && typeof ctx.refreshActiveExplorerHud === "function") {
          ctx.refreshActiveExplorerHud(res.character);
        }
        if (res?.character && typeof ctx.setActiveCharacter === "function") {
          await ctx.setActiveCharacter(res.character);
        }
        playSfx(ctx, "artifact_ping");
        const toastMsg = res?.mechanics_line || res?.title || `${ab.name} activated!`;
        showToast(toastMsg, ab.id === "photosynthesis" ? "ok" : "gold", 3600);
      } catch (err) {
        const msg = err?.message || `Failed to activate ${ab.name || ab.id}.`;
        feedbackEl.hidden = false;
        feedbackEl.textContent = msg;
        showToast(msg, "danger", 3600);
        playSfx(ctx, "hazard_alarm");
        activateBtn.disabled = false;
        activateBtn.textContent = originalLabel;
      } finally {
        busy = false;
      }
    });

    const card = el(
      "article",
      {
        className: `field-gear-card is-${kind}${isEnabled ? " is-ready" : " is-unavailable"}`,
        dataset: { fieldGearCard: String(ab.id) },
      },
      el(
        "div",
        { className: "field-gear-card-head" },
        el("div", { className: "field-gear-icon-wrap" }, buildAbilityIcon(ab)),
        el(
          "div",
          { className: "field-gear-card-title" },
          el("strong", { className: "field-gear-name" }, ab.name || ab.id),
          el("span", { className: `badge field-gear-kind-pill is-${kind}` }, kindLabel)
        )
      ),
      el("p", { className: "field-gear-summary muted" }, ab.summary || ab.label || ""),
      !isEnabled
        ? el("p", { className: "field-gear-reason" }, disableReason)
        : null,
      el("div", { className: "field-gear-card-actions" }, activateBtn)
    );

    grid.append(card);
  }

  return el(
    "details",
    {
      id: "field-gear-console",
      className: consoleClasses.join(" "),
      open: defaultOpen,
    },
    el(
      "summary",
      { className: "field-gear-summary-bar" },
      el(
        "span",
        { className: "field-gear-title-text" },
        `Field Gear & Utility Powers (${readyCount} Ready)`
      ),
      el(
        "span",
        { className: `badge ${readyCount > 0 ? "badge-ok" : "badge-muted"}` },
        `${readyCount}/${fieldAbilities.length} Active`
      )
    ),
    el("div", { className: "field-gear-body" }, grid, feedbackEl)
  );
}
