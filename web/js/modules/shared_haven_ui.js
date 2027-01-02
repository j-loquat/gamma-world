/**
 * Broken Spindle Shared Haven Locker & Fallen Explorer Rescue Beacons UI.
 *
 * Strictly zero-CDN, zero-innerHTML Safe-DOM module matching 1978 Gamma World
 * styling. Compatible with real browsers and `tests/frontend_regression.mjs`.
 */

import {
  buildItemIcon,
  el,
  formatItemShotsLabel,
  getInitials,
  isExplorerFallen,
  showToast,
} from "/web/js/ui_shared.js?v=20";
import {
  downloadColonyBundle,
  openImportColonyBundleModal,
} from "/web/js/modules/dossier_print_ui.js?v=20";

function playSfx(ctx, cue) {
  try {
    if (ctx?.audio && typeof ctx.audio.playSfx === "function") {
      ctx.audio.playSfx(cue);
    }
  } catch {
    // ignore audio errors
  }
}

function fmtNum(val) {
  return Math.max(0, Math.floor(Number(val || 0))).toLocaleString("en-US");
}

function isExplorerInStasis(sheet) {
  const hazards = Array.isArray(sheet?.active_hazards) ? sheet.active_hazards : [];
  return hazards.some(
    (h) => h && String(h.kind || "").trim().toLowerCase() === "stasis"
  );
}

function isUnidentifiedRelicItem(item) {
  if (!item || typeof item !== "object") return false;
  if (
    item.relic_artifact_id ||
    item.relic_condition ||
    item.relic_chart ||
    item.relic_examined
  ) {
    return true;
  }
  return String(item.name || "")
    .trim()
    .toLowerCase()
    .startsWith("unidentified ancient relic");
}

function buildItemMetaPills(item) {
  const pills = [];
  const qty = Math.max(0, Number(item?.quantity ?? 1));
  if (qty > 1) {
    pills.push(el("span", { className: "badge" }, `×${qty}`));
  }
  const shotsLabel = formatItemShotsLabel(item);
  if (shotsLabel) {
    pills.push(el("span", { className: "badge badge-barrier" }, shotsLabel));
  }
  const cond = String(item?.item_condition || "").trim();
  if (cond) {
    pills.push(el("span", { className: "badge badge-gold" }, cond));
  }
  if (isUnidentifiedRelicItem(item)) {
    pills.push(el("span", { className: "badge badge-gold" }, "Relic"));
  }
  return pills;
}

function buildBeaconAvatar(beacon) {
  const name = String(beacon?.fallen_char_name || "Explorer");
  const initials = getInitials(name);
  const src = beacon?.fallen_portrait_url || null;
  const fallback = el(
    "span",
    { className: "rescue-beacon-initials", "aria-hidden": "true", hidden: Boolean(src) },
    initials
  );
  if (!src) {
    return el("div", { className: "rescue-beacon-avatar", title: name }, fallback);
  }
  const img = el("img", {
    className: "rescue-beacon-portrait",
    src,
    alt: name,
    loading: "lazy",
    onError: () => {
      img.hidden = true;
      fallback.hidden = false;
    },
  });
  return el("div", { className: "rescue-beacon-avatar", title: name }, img, fallback);
}

function isConflictError(err) {
  return (
    err?.status === 409 ||
    /stale locker_revision|no longer in the broken spindle|already been withdrawn|already been resolved|conflict/i.test(
      String(err?.message || "")
    )
  );
}

/**
 * Renders the Broken Spindle Shared Colony Locker panel inside Haven Quartermaster & Market.
 */
export function renderSharedHavenLockerPanel({
  character,
  sharedHaven,
  ctx,
  onUpdated,
}) {
  if (!character || !character.id || !sharedHaven) {
    return null;
  }

  const charId = character.id;
  const charIdEnc = encodeURIComponent(charId);
  const lockerRev = Number(sharedHaven.locker_revision ?? 0);
  const slotCount = Number(
    sharedHaven.slot_count ?? (Array.isArray(sharedHaven.items) ? sharedHaven.items.length : 0)
  );
  const maxSlots = Number(sharedHaven.max_slots ?? 40);
  const domars = Math.max(0, Number(sharedHaven.domars ?? 0));
  const items = Array.isArray(sharedHaven.items) ? sharedHaven.items : [];
  const inventory = Array.isArray(character.inventory) ? character.inventory : [];
  const recentTransfers = Array.isArray(sharedHaven.recent_transfers)
    ? sharedHaven.recent_transfers.slice(0, 5)
    : [];
  const atHaven = sharedHaven.at_haven !== false;
  const invRev = Number(character.inventory_revision ?? 0);

  let busy = false;

  async function runLockerMutation(url, body, { successSfx = "coin_clink" } = {}) {
    if (busy || typeof ctx?.apiJson !== "function") return;
    busy = true;
    try {
      const res = await ctx.apiJson(url, {
        method: "POST",
        body: JSON.stringify(body),
      });
      if (res?.character && typeof ctx.setActiveCharacter === "function") {
        await ctx.setActiveCharacter(res.character);
      }
      playSfx(ctx, successSfx);
      showToast(res?.summary || "Shared Colony Locker updated.", "gold", 3400);
      await onUpdated?.(res);
    } catch (err) {
      playSfx(ctx, "hazard_alarm");
      if (isConflictError(err)) {
        showToast(
          err?.message || "Shared Locker changed in another view — resyncing.",
          "warn",
          3800
        );
        await onUpdated?.(null);
      } else {
        showToast(err?.message || "Shared Colony Locker transfer failed.", "danger", 3600);
      }
    } finally {
      busy = false;
    }
  }

  // Colony Treasury controls
  const domarsInput = el("input", {
    type: "number",
    id: "shared-locker-domars-input",
    className: "shared-treasury-input",
    min: "1",
    step: "1",
    value: "50",
    "aria-label": "Colony Treasury Domars amount",
    disabled: !atHaven,
  });

  function readTransferAmount() {
    const parsed = Math.floor(Number(domarsInput.value));
    if (!Number.isFinite(parsed) || parsed < 1) {
      showToast("Enter at least 1 Domar to transfer.", "warn", 2600);
      return null;
    }
    return parsed;
  }

  const depositDomarsBtn = el(
    "button",
    {
      type: "button",
      id: "shared-locker-domars-deposit",
      className: "btn btn-primary btn-sm",
      disabled: !atHaven || Number(character.domars || 0) <= 0,
      onClick: () => {
        const amount = readTransferAmount();
        if (!amount) return;
        runLockerMutation(
          `/api/shared-haven/${charIdEnc}/domars`,
          {
            direction: "deposit",
            amount,
            expected_locker_revision: lockerRev,
          },
          { successSfx: "coin_clink" }
        );
      },
    },
    "Deposit Domars"
  );

  const withdrawDomarsBtn = el(
    "button",
    {
      type: "button",
      id: "shared-locker-domars-withdraw",
      className: "btn btn-secondary btn-sm",
      disabled: !atHaven || domars <= 0,
      onClick: () => {
        const amount = readTransferAmount();
        if (!amount) return;
        runLockerMutation(
          `/api/shared-haven/${charIdEnc}/domars`,
          {
            direction: "withdraw",
            amount,
            expected_locker_revision: lockerRev,
          },
          { successSfx: "coin_clink" }
        );
      },
    },
    "Withdraw Domars"
  );

  const treasuryBar = el(
    "div",
    { className: "shared-treasury-bar" },
    el(
      "div",
      { className: "shared-treasury-meta" },
      el("span", { className: "shared-treasury-label" }, "Colony Treasury Transfer"),
      el(
        "span",
        { className: "muted shared-treasury-balance" },
        `Purse: ${fmtNum(character.domars || 0)}D · Locker: ${fmtNum(domars)}D`
      )
    ),
    el(
      "div",
      { className: "shared-treasury-controls" },
      domarsInput,
      depositDomarsBtn,
      withdrawDomarsBtn
    )
  );

  // Stored items grid
  const lockerGrid =
    items.length > 0
      ? el(
          "div",
          { className: "shared-locker-grid" },
          ...items.map((item) => {
            const uid = String(item.locker_item_uid || "");
            const metaPills = buildItemMetaPills(item);
            return el(
              "article",
              { className: "shared-locker-item" },
              el(
                "div",
                { className: "shared-locker-item-head" },
                buildItemIcon(item, "gear", "is-sm"),
                el(
                  "div",
                  { className: "shared-locker-item-info" },
                  el("strong", { className: "shared-locker-item-name" }, item.name || "Item"),
                  metaPills.length > 0
                    ? el("div", { className: "shared-item-pills" }, ...metaPills)
                    : null
                )
              ),
              el(
                "div",
                { className: "shared-locker-item-foot" },
                el(
                  "span",
                  { className: "muted shared-locker-origin" },
                  `Left by ${item.deposited_by_name || "Explorer"}`
                ),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    dataset: { lockerWithdraw: uid },
                    disabled: !atHaven || !uid,
                    onClick: () =>
                      runLockerMutation(
                        `/api/shared-haven/${charIdEnc}/withdraw-item`,
                        {
                          locker_item_uid: uid,
                          quantity: 1,
                          expected_locker_revision: lockerRev,
                        },
                        { successSfx: "panel_shift" }
                      ),
                  },
                  "Withdraw"
                )
              )
            );
          })
        )
      : el(
          "p",
          { className: "muted shared-locker-empty" },
          "No colony items stored yet. Deposit spare weapons, vehicles, energy cells, or unidentified relics below for any explorer on your roster."
        );

  // Deposit from active explorer's pack
  const packRows = [];
  inventory.forEach((item, idx) => {
    if (!item || typeof item !== "object" || Number(item.quantity ?? 1) <= 0) {
      return;
    }
    const depositKey = item.item_uid || String(idx);
    const metaPills = buildItemMetaPills(item);
    packRows.push(
      el(
        "li",
        { className: "shared-deposit-row" },
        el(
          "div",
          { className: "shared-locker-item-head" },
          buildItemIcon(item, "gear", "is-sm"),
          el(
            "div",
            { className: "shared-locker-item-info" },
            el("strong", { className: "shared-locker-item-name" }, item.name || "Item"),
            metaPills.length > 0
              ? el("div", { className: "shared-item-pills" }, ...metaPills)
              : null
          )
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            dataset: { lockerDeposit: String(depositKey) },
            disabled: !atHaven,
            onClick: () =>
              runLockerMutation(
                `/api/shared-haven/${charIdEnc}/deposit-item`,
                {
                  item_uid: item.item_uid || null,
                  inventory_index: idx,
                  quantity: 1,
                  expected_inventory_revision: invRev,
                  expected_locker_revision: lockerRev,
                },
                { successSfx: "panel_shift" }
              ),
          },
          "Deposit"
        )
      )
    );
  });

  const depositDrawer = el(
    "details",
    { className: "shared-deposit-drawer", open: true },
    el(
      "summary",
      { className: "shared-deposit-summary" },
      `Deposit from ${character.name || "Explorer"}'s Pack (${packRows.length} item${packRows.length === 1 ? "" : "s"})`
    ),
    packRows.length > 0
      ? el("ul", { className: "shared-deposit-list" }, ...packRows)
      : el(
          "p",
          { className: "muted shared-locker-empty" },
          "Your explorer's pack is empty."
        )
  );

  // Recent colony ledger
  const ledgerSection =
    recentTransfers.length > 0
      ? el(
          "div",
          { className: "shared-ledger-block" },
          el("p", { className: "eyebrow shared-ledger-title" }, "Recent Colony Ledger"),
          el(
            "ul",
            { className: "shared-ledger-list" },
            ...recentTransfers.map((entry) =>
              el(
                "li",
                { className: "shared-ledger-row" },
                el("span", { className: "shared-ledger-text" }, entry.summary || entry.action || "Transfer recorded")
              )
            )
          )
        )
      : null;

  return el(
    "section",
    {
      id: "shared-haven-locker-panel",
      className: "shared-haven-panel card panel",
    },
    el(
      "div",
      { className: "shared-haven-head" },
      el(
        "div",
        { className: "shared-haven-titles" },
        el("p", { className: "eyebrow" }, "Persistent Colony Storage"),
        el("h2", {}, "Broken Spindle Shared Colony Locker")
      ),
      el(
        "div",
        { className: "shared-haven-badges" },
        el("span", { className: "badge badge-barrier" }, `${slotCount}/${maxSlots} Slots`),
        el("span", { className: "badge badge-gold" }, `💰 ${fmtNum(domars)} Domars`),
        el(
          "button",
          {
            type: "button",
            id: "shared-locker-export-btn",
            className: "btn btn-secondary btn-sm",
            onClick: async () => {
              try {
                await downloadColonyBundle(ctx);
              } catch (err) {
                showToast(err?.message || "Could not export colony locker.", "danger", 3400);
              }
            },
          },
          "📦 Export Locker"
        ),
        el(
          "button",
          {
            type: "button",
            id: "shared-locker-import-btn",
            className: "btn btn-secondary btn-sm",
            onClick: () =>
              openImportColonyBundleModal({
                ctx,
                onImported: async (res) => {
                  await onUpdated?.(res);
                },
              }),
          },
          "📥 Import Locker"
        )
      )
    ),
    el(
      "p",
      { className: "shared-haven-notice muted" },
      "Colony sharing lets explorers pass gear, relics, and Domars through Broken Spindle while keeping every explorer's solo campaign and faction standings strictly independent."
    ),
    !atHaven
      ? el(
          "p",
          { className: "expedition-banner is-warn", role: "status" },
          "Return to Haven hex (0, 0) to deposit or withdraw from the Shared Colony Locker."
        )
      : null,
    treasuryBar,
    lockerGrid,
    depositDrawer,
    ledgerSection
  );
}

/**
 * Renders active SOS Distress Beacons for fallen comrades inside Haven and Deploy Gate.
 */
export function renderRescueBeaconsBanner({
  character,
  sharedHaven,
  ctx,
  onUpdated,
  compact = false,
}) {
  const eligible = Array.isArray(sharedHaven?.rescue_eligible_beacons)
    ? sharedHaven.rescue_eligible_beacons
    : [];
  const myBeacon = sharedHaven?.my_active_beacon || null;

  if (!character || !character.id || (eligible.length === 0 && !myBeacon)) {
    return null;
  }

  const charId = character.id;
  const charIdEnc = encodeURIComponent(charId);
  const selfFallen = isExplorerFallen(character);
  const selfStasis = isExplorerInStasis(character);
  const selfInExpedition = Boolean(
    character.expedition_state && typeof character.expedition_state === "object"
  );
  const blockedReason = selfFallen
    ? "Stabilize this explorer before launching a rescue expedition."
    : selfStasis
      ? "Exit stasis before launching a rescue expedition."
      : selfInExpedition
        ? "Return to Haven before launching a rescue expedition."
        : "";

  let busy = false;

  async function launchRescue(beaconId) {
    if (busy || blockedReason || typeof ctx?.apiJson !== "function") return;
    busy = true;
    try {
      const res = await ctx.apiJson(`/api/shared-haven/${charIdEnc}/launch-rescue`, {
        method: "POST",
        body: JSON.stringify({ beacon_id: beaconId }),
      });
      if (res?.character && typeof ctx.setActiveCharacter === "function") {
        await ctx.setActiveCharacter(res.character);
      }
      playSfx(ctx, "hazard_alarm");
      showToast(
        res?.flavor_line || "Rescue expedition launched! Head for the SOS hex.",
        "gold",
        4200
      );
      await onUpdated?.(res);
      if (typeof ctx?.navigate === "function") {
        ctx.navigate("#wasteland");
      }
    } catch (err) {
      playSfx(ctx, "hazard_alarm");
      if (isConflictError(err)) {
        showToast(err?.message || "Beacon status changed — refreshing Haven.", "warn", 3600);
        await onUpdated?.(null);
      } else {
        showToast(err?.message || "Could not launch rescue expedition.", "danger", 3600);
      }
    } finally {
      busy = false;
    }
  }

  async function cancelMyBeacon(beaconId) {
    if (busy || typeof ctx?.apiJson !== "function") return;
    busy = true;
    try {
      const res = await ctx.apiJson(`/api/shared-haven/${charIdEnc}/cancel-beacon`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      if (res?.character && typeof ctx.setActiveCharacter === "function") {
        await ctx.setActiveCharacter(res.character);
      }
      playSfx(ctx, "panel_shift");
      showToast("SOS Distress Beacon cancelled.", "ok", 3000);
      await onUpdated?.(res);
    } catch (err) {
      playSfx(ctx, "hazard_alarm");
      showToast(err?.message || "Could not cancel SOS Beacon.", "danger", 3400);
    } finally {
      busy = false;
    }
  }

  const myBeaconNode = myBeacon
    ? el(
        "div",
        { className: "rescue-my-beacon-box", role: "status" },
        el(
          "div",
          { className: "rescue-my-beacon-copy" },
          el("span", { className: "badge badge-danger" }, "Your SOS Active"),
          el(
            "span",
            {},
            `Broadcasting from ${myBeacon.sector_name || "Unknown Sector"} ${myBeacon.hex_coord || ""}. Switch to another Explorer at Haven to launch a rescue!`
          )
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary btn-sm",
            dataset: { cancelSosBeacon: myBeacon.beacon_id },
            onClick: () => cancelMyBeacon(myBeacon.beacon_id),
          },
          "Cancel SOS Beacon"
        )
      )
    : null;

  const beaconCards = eligible.map((b) => {
    const inProgress = b.status === "rescue_in_progress";
    const statusLabel = inProgress
      ? `Rescue Underway by ${b.rescuer_char_name || "Explorer"}`
      : "SOS Active";
    return el(
      "article",
      { className: "rescue-beacon-card" },
      el(
        "div",
        { className: "rescue-beacon-main" },
        buildBeaconAvatar(b),
        el(
          "div",
          { className: "rescue-beacon-copy" },
          el(
            "div",
            { className: "rescue-beacon-title-row" },
            el("strong", { className: "rescue-beacon-name" }, b.fallen_char_name || "Fallen Explorer"),
            el(
              "span",
              { className: `badge ${inProgress ? "badge-gold" : "badge-danger"}` },
              statusLabel
            )
          ),
          el(
            "div",
            { className: "rescue-beacon-meta muted" },
            `${b.sector_name || "Unknown Sector"} · Hex ${b.hex_coord || "(0, 0)"}`
          ),
          el(
            "div",
            { className: "rescue-beacon-threat" },
            `Threat: ${b.threat_creature_name || "Wasteland Predator"}`
          )
        )
      ),
      el(
        "button",
        {
          type: "button",
          className: "btn btn-primary btn-sm rescue-launch-btn",
          dataset: { launchRescueBeacon: b.beacon_id },
          disabled: Boolean(blockedReason),
          title: blockedReason || `Launch rescue expedition for ${b.fallen_char_name || "comrade"}`,
          onClick: () => launchRescue(b.beacon_id),
        },
        "🚑 Launch Rescue Expedition →"
      )
    );
  });

  return el(
    "section",
    {
      id: compact ? "haven-gate-rescue-beacons" : "haven-rescue-beacons-panel",
      className: `rescue-beacons-banner card${compact ? " is-compact" : ""}`,
      role: "alert",
    },
    el(
      "div",
      { className: "rescue-beacons-head" },
      el("span", { className: "rescue-sos-dot", "aria-hidden": "true" }, "🆘"),
      el(
        "div",
        { className: "rescue-beacons-titles" },
        el("p", { className: "eyebrow" }, "Emergency Transponder Relay"),
        el(
          "h2",
          {},
          compact
            ? "Active Colony SOS Beacons"
            : "Fallen Explorer Distress Beacons — Mercy Runs"
        )
      )
    ),
    myBeaconNode,
    beaconCards.length > 0
      ? el("div", { className: "rescue-beacons-list" }, ...beaconCards)
      : null
  );
}
