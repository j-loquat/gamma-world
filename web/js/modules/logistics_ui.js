/**
 * Deeper Wasteland Logistics & Companion Robot Bond UI.
 *
 * Character-scoped controls (work inside and outside an active Solo Campaign):
 *   - Trail Rations, 1978 Energy Cells (consumable & reusable Solar/Atomic),
 *     Ammo Clips, and Haven Solar Bench reloading for weapons and robot screens.
 *   - Companion Robot Bond progression (Ranks 1-5) and permanent installable
 *     Chassis Modules (up to 3 slots per companion, gated by Robot Bay Rank).
 *
 * Strictly zero-CDN, zero-innerHTML, and never passes null to native append().
 */

import { buildItemIcon, el, renderStatusPill, showToast } from "/web/js/ui_shared.js?v=20";

function playSfx(ctx, cue) {
  try {
    if (ctx?.audio && typeof ctx.audio.playSfx === "function") {
      ctx.audio.playSfx(cue);
    }
  } catch {
    // ignore audio errors
  }
}

export function isTrailRationName(name) {
  const lower = String(name || "").trim().toLowerCase();
  if (!lower) return false;
  return lower.includes("trail ration") || lower === "rations" || lower === "ration";
}

export function countTrailRationsFromInventory(inventory) {
  if (!Array.isArray(inventory)) return 0;
  let total = 0;
  for (const item of inventory) {
    if (!item || typeof item !== "object") continue;
    const qty = Number(item.quantity ?? 0);
    if (!Number.isFinite(qty) || qty <= 0) continue;
    if (isTrailRationName(item.name)) {
      total += qty;
    }
  }
  return total;
}

export function countLogisticsCellsAndClips(inventory) {
  const out = { cells: 0, clips: 0, reusableCells: 0 };
  if (!Array.isArray(inventory)) return out;
  for (const item of inventory) {
    if (!item || typeof item !== "object") continue;
    const qty = Number(item.quantity ?? 0);
    if (!Number.isFinite(qty) || qty <= 0) continue;
    const lower = String(item.name || "").trim().toLowerCase();
    if (lower.includes("energy cell")) {
      out.cells += qty;
      if (lower.includes("solar") || lower.includes("atomic")) {
        out.reusableCells += qty;
      }
    } else if (
      lower.includes("ammo clip") ||
      lower.includes("slug clip") ||
      lower.includes("slugs") ||
      lower.includes("cartridges") ||
      lower.includes("arrows") ||
      lower.includes("bolts") ||
      lower.includes("black powder")
    ) {
      out.clips += qty;
    }
  }
  return out;
}

export function formatBondUpdateText(bondUpdate) {
  if (!bondUpdate || typeof bondUpdate !== "object") return "";
  const compName = String(bondUpdate.companion_name || "Companion").trim();
  const xp = Math.max(0, Number(bondUpdate.xp_awarded ?? 0));
  const title = String(bondUpdate.bond_title || "").trim();
  if (bondUpdate.rank_up) {
    return `${compName}: +${xp} Bond XP · Rank Up! -> ${title || `Rank ${bondUpdate.new_rank ?? ""}`}`;
  }
  return `${compName}: +${xp} Bond XP`;
}

export async function fetchLogisticsStatus(ctx, charId) {
  if (!charId) {
    throw new Error("No active explorer selected.");
  }
  const apiJson = ctx?.apiJson || ctx?.api;
  if (typeof apiJson !== "function") {
    throw new Error("API client unavailable.");
  }
  return await apiJson(`/api/logistics/${encodeURIComponent(charId)}`);
}

export async function reloadGearAction(
  ctx,
  charId,
  payload,
  { onBeforeSync = null } = {}
) {
  if (!charId || !payload || typeof payload !== "object") {
    throw new Error("Missing explorer or reload parameters.");
  }
  const apiJson = ctx?.apiJson || ctx?.api;
  if (typeof apiJson !== "function") {
    throw new Error("API client unavailable.");
  }

  try {
    const res = await apiJson(`/api/logistics/${encodeURIComponent(charId)}/reload`, {
      method: "POST",
      body: JSON.stringify(payload),
    });

    if (typeof onBeforeSync === "function") {
      onBeforeSync(res);
    }
    if (res?.character && typeof ctx?.setActiveCharacter === "function") {
      await ctx.setActiveCharacter(res.character);
    } else if (res?.character && typeof ctx?.refreshActiveExplorerHud === "function") {
      ctx.refreshActiveExplorerHud(res.character);
    }
    if (typeof ctx?.refreshRoster === "function") {
      ctx.refreshRoster().catch(() => {});
    }

    const isEnergy = payload.source === "cell" || payload.target_kind === "companion_screen";
    playSfx(ctx, isEnergy ? "artifact_ping" : "panel_shift");
    const targetName = String(res?.target_name || "gear");
    const fallbackMsg = res?.reusable_cell
      ? `Recharged ${targetName} (${res?.shots_after ?? 0}/${res?.max_shots ?? 0}) using reusable cell.`
      : `Reloaded ${targetName} (${res?.shots_after ?? 0}/${res?.max_shots ?? 0}).`;
    showToast(res?.summary || fallbackMsg, res?.reusable_cell ? "gold" : "ok", 3600);
    return res;
  } catch (err) {
    if (err?.status === 409) {
      showToast(
        err.message || "Gear or pack changed in another view. Syncing latest state.",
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
    showToast(err?.message || "Could not reload gear.", "danger", 3600);
    throw err;
  }
}

export async function installCompanionModuleAction(
  ctx,
  charId,
  moduleId,
  { expectedRevision = null, onBeforeSync = null } = {}
) {
  if (!charId || !moduleId) {
    throw new Error("Missing explorer or module identifier.");
  }
  const apiJson = ctx?.apiJson || ctx?.api;
  if (typeof apiJson !== "function") {
    throw new Error("API client unavailable.");
  }

  const body = { module_id: String(moduleId) };
  if (Number.isInteger(expectedRevision) && expectedRevision >= 0) {
    body.expected_revision = expectedRevision;
  }

  try {
    const res = await apiJson(
      `/api/logistics/${encodeURIComponent(charId)}/companion/install-module`,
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
    } else if (res?.character && typeof ctx?.refreshActiveExplorerHud === "function") {
      ctx.refreshActiveExplorerHud(res.character);
    }
    if (typeof ctx?.refreshRoster === "function") {
      ctx.refreshRoster().catch(() => {});
    }

    playSfx(ctx, "artifact_ping");
    const modName = String(res?.module_name || moduleId);
    const costTxt = Number(res?.cost_domars || 0) > 0 ? ` (-${res.cost_domars}D)` : "";
    showToast(`Installed ${modName}${costTxt}.`, "gold", 3600);
    return res;
  } catch (err) {
    if (err?.status === 409) {
      showToast(
        err.message || "Robot Bay state changed in another view. Syncing latest state.",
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
    showToast(err?.message || "Could not install chassis module.", "danger", 3600);
    throw err;
  }
}

export function renderLogisticsReloadPanel({
  character = null,
  logistics = null,
  ctx = null,
  compact = false,
  onChanged = null,
  onBeforeSync = null,
} = {}) {
  if (!character?.id || !logistics || typeof logistics !== "object") {
    return null;
  }

  const rationsCount = Math.max(0, Number(logistics.rations_count ?? 0));
  const energyCells = Array.isArray(logistics.energy_cells) ? logistics.energy_cells : [];
  const ammoClips = Array.isArray(logistics.ammo_clips) ? logistics.ammo_clips : [];
  const totalCells = energyCells.reduce((sum, item) => sum + Math.max(0, Number(item?.quantity ?? 0)), 0);
  const totalClips = ammoClips.reduce((sum, item) => sum + Math.max(0, Number(item?.quantity ?? 0)), 0);
  const firstCell = energyCells[0] || null;
  const firstClip = ammoClips[0] || null;
  const firstCellReusable = Boolean(firstCell?.reusable);
  const atHaven = Boolean(logistics.at_haven);
  const solarBenchRank = Math.max(0, Number(logistics.solar_bench_rank ?? 0));
  const rawRev = logistics.inventory_revision;
  const expectedRevision =
    rawRev !== null && rawRev !== undefined && Number.isInteger(Number(rawRev)) && Number(rawRev) >= 0
      ? Number(rawRev)
      : null;

  const makeSupplyPill = (iconItem, fallbackKind, label, variant = "default") => {
    const tone = String(variant || "default").trim().toLowerCase();
    return el(
      "span",
      { className: `status-pill is-${tone} logistics-supply-pill` },
      buildItemIcon(iconItem, fallbackKind, "logistics-pill-icon"),
      el("span", { className: "logistics-pill-text" }, label)
    );
  };

  const supplyPills = [
    makeSupplyPill(
      "Trail Rations",
      "supply",
      `Trail Rations: ${rationsCount}`,
      rationsCount > 0 ? "ok" : "warn"
    ),
    makeSupplyPill(
      firstCell || "Chemical Energy Cell",
      "energy",
      `Energy Cells: ${totalCells}${firstCellReusable && totalCells > 0 ? " (Reusable)" : ""}`,
      totalCells > 0 ? "barrier" : "muted"
    ),
    makeSupplyPill(
      firstClip || "Ammo Clip",
      "weapon",
      `Ammo Clips: ${totalClips}`,
      totalClips > 0 ? "default" : "muted"
    ),
  ];
  if (atHaven) {
    supplyPills.push(
      renderStatusPill(`Solar Bench R${solarBenchRank}`, solarBenchRank > 0 ? "gold" : "muted")
    );
  }

  const makeReloadButton = ({ label, busyLabel, attrs, payload, className, disabled = false, title = "" }) => {
    const btn = el(
      "button",
      {
        type: "button",
        className,
        disabled: Boolean(disabled),
        title: title || undefined,
        ...attrs,
      },
      label
    );
    btn.addEventListener("click", async () => {
      if (btn.disabled) return;
      const prevText = btn.textContent;
      btn.disabled = true;
      btn.textContent = busyLabel;
      try {
        const res = await reloadGearAction(ctx, character.id, payload, { onBeforeSync });
        if (typeof onChanged === "function") {
          await onChanged(res);
        }
      } catch {
        btn.disabled = Boolean(disabled);
        btn.textContent = prevText;
      }
    });
    return btn;
  };

  const weaponRows = [];
  const reloadableWeapons = Array.isArray(logistics.reloadable_weapons)
    ? logistics.reloadable_weapons
    : [];

  for (const w of reloadableWeapons) {
    const uid = String(w.item_uid || "");
    const shotsCur = Math.max(0, Number(w.shots_remaining ?? 0));
    const shotsMax = Math.max(1, Number(w.max_shots ?? 1));
    const needsReload = Boolean(w.needs_reload);
    const benchCost = Math.max(0, Number(w.haven_reload_cost ?? 0));
    const actions = [];

    if (needsReload) {
      if (w.is_powered && w.can_use_cell) {
        const cellPayload = {
          target_kind: "weapon",
          weapon_uid: uid || undefined,
          weapon_id: w.id || undefined,
          source: "cell",
        };
        if (firstCell?.item_uid) cellPayload.cell_uid = firstCell.item_uid;
        if (expectedRevision !== null) cellPayload.expected_revision = expectedRevision;
        actions.push(
          makeReloadButton({
            label: "Recharge (Cell)",
            busyLabel: "Charging…",
            className: "btn btn-primary btn-chip",
            attrs: {
              "data-reload-weapon": uid,
              "data-reload-source": "cell",
            },
            payload: cellPayload,
            title: firstCellReusable
              ? `Uses reusable ${firstCell?.name || "Energy Cell"} (not consumed)`
              : `Consumes 1 ${firstCell?.name || "Energy Cell"}`,
          })
        );
        if (firstCellReusable) {
          actions.push(el("span", { className: "badge badge-barrier logistics-reusable-tag" }, "Reusable"));
        }
      }
      if (!w.is_powered && w.can_use_ammo) {
        const ammoPayload = {
          target_kind: "weapon",
          weapon_uid: uid || undefined,
          weapon_id: w.id || undefined,
          source: "ammo",
        };
        if (firstClip?.item_uid) ammoPayload.cell_uid = firstClip.item_uid;
        if (expectedRevision !== null) ammoPayload.expected_revision = expectedRevision;
        actions.push(
          makeReloadButton({
            label: "Reload (Clip)",
            busyLabel: "Reloading…",
            className: "btn btn-primary btn-chip",
            attrs: {
              "data-reload-weapon": uid,
              "data-reload-source": "ammo",
            },
            payload: ammoPayload,
            title: `Consumes 1 ${firstClip?.name || "Ammo Clip"}`,
          })
        );
      }
      if (atHaven) {
        const benchPayload = {
          target_kind: "weapon",
          weapon_uid: uid || undefined,
          weapon_id: w.id || undefined,
          source: "haven_bench",
        };
        if (expectedRevision !== null) benchPayload.expected_revision = expectedRevision;
        actions.push(
          makeReloadButton({
            label: `Bench (${benchCost === 0 ? "FREE" : `${benchCost}D`})`,
            busyLabel: "Bench…",
            className: "btn btn-secondary btn-chip",
            disabled: !w.can_use_haven_bench,
            attrs: {
              "data-reload-weapon": uid,
              "data-reload-source": "haven_bench",
            },
            payload: benchPayload,
            title:
              benchCost === 0
                ? "Free recharge at Rustjaw's Solar Bench"
                : `Recharge at Rustjaw's Solar Bench for ${benchCost} Domars`,
          })
        );
      }
      if (actions.length === 0) {
        actions.push(
          el(
            "span",
            { className: "badge badge-muted" },
            w.is_powered ? "Needs Cell" : "Needs Clip"
          )
        );
      }
    } else {
      actions.push(renderStatusPill("Full", "ok"));
    }

    weaponRows.push(
      el(
        "div",
        {
          className: `logistics-weapon-row${needsReload ? " is-depleted" : ""}`,
          "data-reload-weapon-uid": uid,
        },
        el(
          "div",
          { className: "logistics-weapon-meta" },
          el(
            "div",
            { className: "logistics-weapon-head" },
            buildItemIcon(
              w,
              w.is_powered ? "energy" : "weapon",
              "is-sm logistics-weapon-icon"
            ),
            el("strong", { className: "logistics-weapon-name" }, w.name || "Weapon")
          ),
          el(
            "span",
            {
              className: `badge${shotsCur <= 0 ? " badge-danger" : needsReload ? " badge-warn" : " badge-ok"}`,
            },
            `${shotsCur}/${shotsMax} shots`
          ),
          w.is_powered ? el("span", { className: "badge badge-barrier" }, "Powered") : null
        ),
        el("div", { className: "logistics-weapon-actions" }, ...actions)
      )
    );
  }

  const cs = logistics.companion_screen;
  if (cs && cs.available) {
    const scrCur = Math.max(0, Number(cs.current_hp ?? 0));
    const scrMax = Math.max(1, Number(cs.max_hp ?? 1));
    const needsRecharge = Boolean(cs.needs_recharge);
    const scrCost = Math.max(0, Number(cs.haven_cost ?? 0));
    const scrActions = [];

    if (needsRecharge) {
      if (cs.can_use_cell) {
        const scrCellPayload = {
          target_kind: "companion_screen",
          source: "cell",
        };
        if (firstCell?.item_uid) scrCellPayload.cell_uid = firstCell.item_uid;
        if (expectedRevision !== null) scrCellPayload.expected_revision = expectedRevision;
        scrActions.push(
          makeReloadButton({
            label: "Recharge (Cell)",
            busyLabel: "Charging…",
            className: "btn btn-primary btn-chip",
            attrs: { "data-reload-screen": "cell" },
            payload: scrCellPayload,
            title: firstCellReusable
              ? `Uses reusable ${firstCell?.name || "Energy Cell"} (not consumed)`
              : `Consumes 1 ${firstCell?.name || "Energy Cell"}`,
          })
        );
        if (firstCellReusable) {
          scrActions.push(el("span", { className: "badge badge-barrier logistics-reusable-tag" }, "Reusable"));
        }
      }
      if (atHaven) {
        const scrBenchPayload = {
          target_kind: "companion_screen",
          source: "haven_bench",
        };
        if (expectedRevision !== null) scrBenchPayload.expected_revision = expectedRevision;
        scrActions.push(
          makeReloadButton({
            label: `Bench (${scrCost === 0 ? "FREE" : `${scrCost}D`})`,
            busyLabel: "Bench…",
            className: "btn btn-secondary btn-chip",
            disabled: !cs.can_use_haven_bench,
            attrs: { "data-reload-screen": "haven_bench" },
            payload: scrBenchPayload,
            title:
              scrCost === 0
                ? "Free companion screen recharge at Haven"
                : `Recharge companion screen for ${scrCost} Domars`,
          })
        );
      }
      if (scrActions.length === 0) {
        scrActions.push(el("span", { className: "badge badge-muted" }, "Needs Cell"));
      }
    } else {
      scrActions.push(renderStatusPill("Full", "ok"));
    }

    weaponRows.push(
      el(
        "div",
        {
          className: `logistics-weapon-row is-companion-screen${needsRecharge ? " is-depleted" : ""}`,
        },
        el(
          "div",
          { className: "logistics-weapon-meta" },
          el(
            "div",
            { className: "logistics-weapon-head" },
            buildItemIcon(
              { id: "energy-cell-charger", name: "Companion Energy Screen" },
              "energy",
              "is-sm logistics-weapon-icon"
            ),
            el("strong", { className: "logistics-weapon-name" }, "Companion Energy Screen")
          ),
          el(
            "span",
            {
              className: `badge${scrCur <= 0 ? " badge-danger" : needsRecharge ? " badge-warn" : " badge-barrier"}`,
            },
            `${scrCur}/${scrMax} Screen`
          )
        ),
        el("div", { className: "logistics-weapon-actions" }, ...scrActions)
      )
    );
  }

  const listNode =
    weaponRows.length > 0
      ? el("div", { className: "logistics-weapon-list" }, ...weaponRows)
      : el(
          "p",
          { className: "muted logistics-empty-note" },
          "No reloadable weapons equipped."
        );

  return el(
    "section",
    {
      className: `${compact ? "logistics-reload-panel is-compact" : "panel logistics-reload-panel"}`,
      id: "logistics-reload-panel",
      "aria-label": "Logistics and Reload Bench",
    },
    el(
      "div",
      { className: "logistics-panel-head" },
      el(
        "div",
        { className: "logistics-panel-title-wrap" },
        compact
          ? el("strong", { className: "logistics-panel-title" }, "Field Reload Kit")
          : el(
              "div",
              {},
              el("p", { className: "eyebrow", style: "margin: 0;" }, "Rations, Cells & Ammo"),
              el("h2", { className: "logistics-panel-heading" }, "Logistics & Solar Reload Bench")
            )
      ),
      el("div", { className: "logistics-supply-pills" }, ...supplyPills)
    ),
    listNode
  );
}

export function renderCompanionBondPanel({
  character = null,
  logistics = null,
  ctx = null,
  allowInstall = true,
  onChanged = null,
  onBeforeSync = null,
} = {}) {
  const bond = logistics?.companion_bond;
  if (!bond || typeof bond !== "object") {
    return null;
  }

  const bondXp = Math.max(0, Number(bond.bond_xp ?? 0));
  const bondRank = Math.max(1, Number(bond.bond_rank ?? 1));
  const bondTitle = String(bond.bond_title || "Linked Unit").trim();
  const nextRankXp =
    bond.next_rank_xp !== null && bond.next_rank_xp !== undefined
      ? Number(bond.next_rank_xp)
      : null;
  const pct = Math.max(0, Math.min(100, Math.round(Number(bond.progress_pct ?? (nextRankXp ? 0 : 100)))));
  const expCount = Math.max(0, Number(bond.expeditions_together ?? 0));
  const vaultRooms = Math.max(0, Number(bond.vault_rooms_together ?? 0));
  const perks = Array.isArray(bond.perks) ? bond.perks.filter(Boolean) : [];
  const installedIds = Array.isArray(bond.installed_modules) ? bond.installed_modules : [];
  const maxModules = Math.max(1, Number(bond.max_modules ?? 3));
  const catalog = Array.isArray(bond.module_catalog) ? bond.module_catalog : [];
  const modNameById = new Map(catalog.map((m) => [String(m.id || ""), String(m.name || m.id || "")]));
  const rawCampRev = logistics?.campaign_revision;
  const campaignRevision =
    rawCampRev !== null && rawCampRev !== undefined && Number.isInteger(Number(rawCampRev)) && Number(rawCampRev) >= 0
      ? Number(rawCampRev)
      : null;

  const xpLabel = nextRankXp ? `${bondXp} / ${nextRankXp} XP` : `${bondXp} MAX XP`;

  const moduleBadges = installedIds.map((modId) =>
    el(
      "span",
      { className: "badge badge-barrier" },
      `⚙ ${modNameById.get(String(modId)) || String(modId)}`
    )
  );

  let modulesGrid = null;
  if (allowInstall && catalog.length > 0 && character?.id) {
    const cards = catalog.map((m) => {
      const modId = String(m.id || "");
      const installed = Boolean(m.installed);
      const lockReason = m.lock_reason ? String(m.lock_reason) : "";
      const cost = Math.max(0, Number(m.cost_domars ?? 0));
      const canInstall = Boolean(m.can_install);

      let footer;
      if (installed) {
        footer = el("span", { className: "badge badge-ok" }, "Installed ✓");
      } else if (lockReason) {
        footer = el("span", { className: "companion-module-lock muted" }, lockReason);
      } else {
        const btn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-chip",
            "data-install-module": modId,
            disabled: !canInstall,
            title: canInstall
              ? `Install ${m.name} for ${cost} Domars`
              : `Requires ${cost} Domars and an open Chassis slot`,
          },
          `Install · ${cost}D`
        );
        btn.addEventListener("click", async () => {
          if (btn.disabled) return;
          const prevText = btn.textContent;
          btn.disabled = true;
          btn.textContent = "Installing…";
          try {
            const res = await installCompanionModuleAction(ctx, character.id, modId, {
              expectedRevision: campaignRevision,
              onBeforeSync,
            });
            if (typeof onChanged === "function") {
              await onChanged(res);
            }
          } catch {
            btn.disabled = !canInstall;
            btn.textContent = prevText;
          }
        });
        footer = btn;
      }

      return el(
        "article",
        {
          className: `companion-module-card${installed ? " is-installed" : ""}${lockReason && !installed ? " is-locked" : ""}`,
          "data-module-id": modId,
        },
        el(
          "div",
          { className: "companion-module-head" },
          el("strong", { className: "companion-module-name" }, m.name || modId),
          el("span", { className: "badge badge-gold" }, `Tier ${m.tier ?? 1}`)
        ),
        el("p", { className: "companion-module-summary muted" }, m.summary || ""),
        el("div", { className: "companion-module-footer" }, footer)
      );
    });

    modulesGrid = el("div", { className: "companion-modules-grid" }, ...cards);
  }

  return el(
    "section",
    {
      className: "companion-bond-panel",
      id: "companion-bond-panel",
      "aria-label": "Companion Robot Bond and Chassis Modules",
    },
    el(
      "div",
      { className: "companion-bond-head" },
      el("strong", { className: "companion-bond-name" }, bond.name || "Companion Robot"),
      el("span", { className: "badge badge-gold" }, `Rank ${bondRank} · ${bondTitle}`)
    ),
    el(
      "div",
      { className: "bond-xp-wrap" },
      el(
        "div",
        { className: "bond-xp-meta" },
        el("span", { className: "muted" }, "Permanent Companion Bond"),
        el("strong", {}, xpLabel)
      ),
      el(
        "div",
        {
          className: "bond-xp-bar",
          role: "progressbar",
          "aria-label": "Companion Bond XP",
          "aria-valuenow": String(bondXp),
          "aria-valuemin": "0",
          "aria-valuemax": String(nextRankXp || bondXp || 100),
        },
        el("div", {
          className: "bond-xp-fill",
          style: `width: ${pct}%;`,
        })
      )
    ),
    el(
      "div",
      { className: "card-meta companion-bond-stats" },
      el("span", { className: "badge" }, `Expeditions: ${expCount}`),
      el("span", { className: "badge" }, `Vault Rooms: ${vaultRooms}`),
      ...perks.map((perk) => el("span", { className: "badge badge-ok" }, perk))
    ),
    el(
      "div",
      { className: "companion-installed-strip" },
      el("span", { className: "badge badge-gold" }, `Chassis Modules ${installedIds.length}/${maxModules}`),
      ...moduleBadges
    ),
    modulesGrid
  );
}
