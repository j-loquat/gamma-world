/**
 * Wasteland Motor Pool & Road-Warrior Convoy UI Module.
 *
 * Strictly zero-CDN, zero-innerHTML Safe-DOM module matching 1978 Gamma World
 * dark forest & amber-gold styling. Never passes null to native append().
 */

import { el, isExplorerFallen, showToast } from "/web/js/ui_shared.js?v=20";

const ALCOHOL_FUEL_TOKENS = [
  "alcohol fuel canister",
  "alcohol fuel",
  "alcohol canister",
  "refined alcohol",
  "fuel canister",
];

function playSfx(ctx, cue) {
  try {
    if (ctx?.audio && typeof ctx.audio.playSfx === "function") {
      ctx.audio.playSfx(cue);
    }
  } catch {
    // ignore audio errors
  }
}

function getApiJson(ctx) {
  if (typeof ctx?.apiJson === "function") return ctx.apiJson;
  if (typeof ctx?.api === "function") return ctx.api;
  throw new Error("API client unavailable.");
}

function formatFuelKindLabel(fuelKind) {
  const key = String(fuelKind || "").trim().toLowerCase();
  if (key === "solar_atomic") return "Solar-Atomic";
  if (key === "solar_alcohol") return "Solar/Alcohol";
  if (key === "energy_cell") return "Energy Cell";
  if (key === "reactor") return "Reactor Core";
  if (key === "forage") return "Forage / Rations";
  return "Alcohol Fuel";
}

function formatSprintBadge(sprintMode) {
  const mode = String(sprintMode || "").trim().toLowerCase();
  if (mode === "flight") return "⚡ Flight 2-Hex Sprint";
  if (mode === "all_terrain") return "All-Terrain Sprint";
  if (mode === "highway") return "Highway Sprint";
  return "";
}

function isAlcoholFuelName(name) {
  const low = String(name || "").trim().toLowerCase();
  if (!low || low.includes("combustion") || low.includes("buggy")) return false;
  return ALCOHOL_FUEL_TOKENS.some((tok) => low.includes(tok));
}

function hasMatchingPackFuel(char, fuelKind) {
  const key = String(fuelKind || "").trim().toLowerCase();
  if (key === "solar_atomic") return true;
  if (key === "reactor") return false;
  const inv = Array.isArray(char?.inventory) ? char.inventory : [];
  for (const item of inv) {
    if (!item || typeof item !== "object") continue;
    const qty = Number(item.quantity ?? 0);
    if (!Number.isFinite(qty) || qty <= 0) continue;
    const name = String(item.name || "").trim().toLowerCase();
    if (!name) continue;
    if (key === "forage" && (name.includes("trail ration") || name === "rations" || name === "ration")) {
      return true;
    }
    if (key === "energy_cell" && name.includes("energy cell")) {
      return true;
    }
    if ((key === "alcohol" || key === "solar_alcohol") && isAlcoholFuelName(name)) {
      return true;
    }
  }
  return false;
}

function buildCapabilityPills(rig, { compact = false } = {}) {
  const pills = [];
  const sprintText = formatSprintBadge(rig?.sprint_mode);
  if (sprintText) {
    pills.push(
      el(
        "span",
        { className: "badge badge-gold motor-cap-pill" },
        compact ? "2-Hex Sprint" : sprintText
      )
    );
  }
  if (rig?.rad_sealed) {
    pills.push(el("span", { className: "badge badge-ok motor-cap-pill" }, compact ? "Rad-Sealed" : "☢ Rad-Sealed"));
  }
  if (rig?.weather_sealed) {
    pills.push(
      el(
        "span",
        { className: "badge badge-barrier motor-cap-pill" },
        compact ? "Weather-Sealed" : "☂ Weather-Sealed"
      )
    );
  }
  if (rig?.water_skim && !compact) {
    pills.push(el("span", { className: "badge badge-barrier motor-cap-pill" }, "Water-Skim"));
  }
  const maxShield = Math.max(0, Number(rig?.max_shield_hp ?? 0));
  const curShield = Math.max(0, Number(rig?.shield_hp ?? 0));
  if (compact && maxShield > 0) {
    pills.push(
      el("span", { className: "badge badge-barrier motor-cap-pill" }, `Shield ${curShield} HP`)
    );
  }
  const cargo = Math.max(0, Number(rig?.cargo_bonus ?? 0));
  if (cargo > 0) {
    pills.push(
      el(
        "span",
        { className: "badge motor-cap-pill" },
        compact ? `Cargo +${cargo}` : `📦 Cargo +${cargo}`
      )
    );
  }
  const recon = Math.max(0, Number(rig?.recon_bonus ?? 0));
  if (recon > 0 && !compact) {
    pills.push(el("span", { className: "badge badge-gold motor-cap-pill" }, `🔭 +${recon} Recon`));
  }
  return pills;
}

function buildRigIcon(rig, className = "motor-rig-icon") {
  const src = rig?.icon_url || "/assets/images/items/other-vehicle.webp";
  return el("img", {
    className,
    src,
    alt: rig?.name || "Vehicle",
    loading: "lazy",
    onError: (ev) => {
      ev.currentTarget.hidden = true;
    },
  });
}

function buildMeterBar({ label, current, max, tone = "fuel" }) {
  const safeMax = Math.max(1, Number(max || 1));
  const safeCur = Math.max(0, Math.min(safeMax, Number(current || 0)));
  const pct = Math.max(0, Math.min(100, Math.round((safeCur / safeMax) * 100)));
  let fillTone = tone;
  if (tone === "hull") {
    fillTone = safeCur <= 0 || pct <= 25 ? "is-danger" : pct <= 50 ? "is-warn" : "is-hull";
  } else {
    fillTone = safeCur <= 0 || pct <= 20 ? "is-danger" : pct <= 45 ? "is-warn" : "is-fuel";
  }
  return el(
    "div",
    { className: "motor-meter-block" },
    el(
      "div",
      { className: "motor-meter-head" },
      el("span", { className: "motor-meter-label" }, label),
      el("strong", { className: `motor-meter-val ${fillTone}` }, `${safeCur} / ${safeMax}`)
    ),
    el(
      "div",
      {
        className: "motor-meter-track",
        role: "progressbar",
        "aria-label": label,
        "aria-valuenow": String(safeCur),
        "aria-valuemin": "0",
        "aria-valuemax": String(safeMax),
      },
      el("div", {
        className: `motor-meter-fill ${fillTone}`,
        style: `width: ${pct}%;`,
      })
    )
  );
}

function conditionBadgeClass(condition) {
  const key = String(condition || "").trim().toLowerCase();
  if (key === "perfect" || key === "excellent") return "badge badge-gold";
  if (key === "good") return "badge badge-ok";
  if (key === "fair") return "badge badge-warn";
  return "badge badge-danger";
}

async function runVehicleMutation({
  ctx,
  char,
  path,
  body,
  sfx = "panel_shift",
  toastTone = "ok",
  onUpdated,
  setBusy,
}) {
  if (!char?.id) return null;
  if (typeof setBusy === "function") setBusy(true);
  try {
    const apiJson = getApiJson(ctx);
    const res = await apiJson(path, {
      method: "POST",
      body: JSON.stringify(body || {}),
    });
    if (res?.character && typeof ctx?.setActiveCharacter === "function") {
      await ctx.setActiveCharacter(res.character);
    } else if (res?.character && typeof ctx?.refreshActiveExplorerHud === "function") {
      ctx.refreshActiveExplorerHud(res.character);
    }
    playSfx(ctx, sfx);
    if (res?.summary) {
      showToast(res.summary, toastTone, 3600);
    }
    if (typeof onUpdated === "function") {
      await onUpdated(res);
    }
    return res;
  } catch (err) {
    playSfx(ctx, "hazard_alarm");
    showToast(err?.message || "Motor Pool action failed.", "danger", 3600);
    return null;
  } finally {
    if (typeof setBusy === "function") setBusy(false);
  }
}

/**
 * Build the Haven Motor Pool & Convoy Bay panel for `#haven/bays`.
 */
export function renderHavenMotorPoolPanel({
  char,
  motorPool,
  ctx,
  onUpdated = null,
  lockedReason = "",
} = {}) {
  const pool = motorPool && typeof motorPool === "object" ? motorPool : {};
  const vehicles = Array.isArray(pool.vehicles) ? pool.vehicles : [];
  const detected = Array.isArray(pool.detected_inventory_vehicles)
    ? pool.detected_inventory_vehicles
    : [];
  const activeVeh = pool.active_vehicle || null;
  const frontierCatalog = Array.isArray(pool.frontier_catalog) ? pool.frontier_catalog : [];
  const fuelStock = pool.fuel_stock || {};
  const explorerDomars = Number(pool.explorer_domars ?? char?.domars ?? 0);
  const atHaven = pool.at_haven !== false && !lockedReason;
  const disabledHint = lockedReason || (pool.at_haven === false ? "Return to Haven Outpost (0, 0) to service vehicles." : "");

  const root = el("section", {
    id: "haven-motor-pool-panel",
    className: "motor-pool-panel card",
    "aria-label": "Wasteland Motor Pool & Convoy Bay",
  });

  const actionButtons = [];
  const prevDisabledMap = new Map();
  function setPanelBusy(flag) {
    for (const btn of actionButtons) {
      if (!btn) continue;
      if (flag) {
        if (!prevDisabledMap.has(btn)) {
          prevDisabledMap.set(btn, Boolean(btn.disabled));
        }
        btn.disabled = true;
      } else if (prevDisabledMap.has(btn)) {
        btn.disabled = prevDisabledMap.get(btn);
        prevDisabledMap.delete(btn);
      }
    }
  }

  function trackBtn(btn) {
    actionButtons.push(btn);
    return btn;
  }

  const doPost = (suffix, body, opts = {}) =>
    runVehicleMutation({
      ctx,
      char,
      path: `/api/vehicles/${encodeURIComponent(char.id)}/${suffix}`,
      body,
      onUpdated,
      setBusy: setPanelBusy,
      ...opts,
    });

  // Header & Fuel Stock Chips
  const header = el(
    "div",
    { className: "motor-pool-header" },
    el(
      "div",
      { className: "motor-pool-title-group" },
      el("p", { className: "eyebrow", style: "margin: 0;" }, "Road-Warrior Convoy Garage"),
      el("h2", { className: "motor-pool-heading" }, "Wasteland Motor Pool & Convoy Bay")
    ),
    el(
      "div",
      { className: "motor-fuel-stock-chips" },
      el("span", { className: "badge motor-stock-chip" }, `Alcohol Fuel: ${Number(fuelStock.alcohol_canisters || 0)}`),
      el("span", { className: "badge motor-stock-chip" }, `Energy Cells: ${Number(fuelStock.consumable_cells || 0)}`),
      el("span", { className: "badge badge-gold motor-stock-chip" }, `Solar/Atomic Cells: ${Number(fuelStock.reusable_cells || 0)}`),
      el("span", { className: "badge motor-stock-chip" }, `Rations: ${Number(fuelStock.trail_rations || 0)}`)
    )
  );

  // Pack Vehicles Callout
  let packCallout = null;
  if (detected.length > 0) {
    const packRows = detected.map((v) => {
      const btn = trackBtn(
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            dataset: { motorAction: "commission", catalogId: v.catalog_id || "" },
            disabled: !atHaven,
            title: disabledHint || `Move ${v.name} from pack into Motor Pool`,
            onClick: () =>
              doPost(
                "commission",
                {
                  item_uid: v.item_uid,
                  inventory_index: v.inventory_index,
                  expected_inventory_revision: char?.inventory_revision ?? null,
                },
                { sfx: "discovery", toastTone: "gold" }
              ),
          },
          "Commission into Motor Pool"
        )
      );
      return el(
        "div",
        { className: "motor-pack-row" },
        buildRigIcon(v, "motor-rig-icon is-sm"),
        el(
          "div",
          { className: "motor-pack-copy" },
          el(
            "div",
            { className: "motor-pack-title-row" },
            el("strong", {}, v.name || "Identified Vehicle"),
            el("span", { className: conditionBadgeClass(v.condition) }, v.condition || "Good")
          ),
          el("p", { className: "muted motor-pack-tagline" }, v.spec?.tagline || "Ready for Motor Pool commissioning.")
        ),
        btn
      );
    });
    packCallout = el(
      "div",
      { className: "motor-pack-callout", role: "region", "aria-label": "Vehicles in Pack" },
      el(
        "div",
        { className: "motor-pack-callout-head" },
        el("strong", {}, `${detected.length} Identified Vehicle${detected.length === 1 ? "" : "s"} in Pack`),
        el("span", { className: "badge badge-gold" }, "Ready to Commission")
      ),
      el("div", { className: "motor-pack-list" }, ...packRows)
    );
  }

  // Active Convoy Rig Card
  let activeRigCard = null;
  if (activeVeh) {
    const fuel = Math.max(0, Number(activeVeh.fuel ?? 0));
    const maxFuel = Math.max(1, Number(activeVeh.max_fuel ?? 1));
    const hull = Math.max(0, Number(activeVeh.hull_hp ?? 0));
    const maxHull = Math.max(1, Number(activeVeh.max_hull_hp ?? 1));
    const shield = Math.max(0, Number(activeVeh.shield_hp ?? 0));
    const maxShield = Math.max(0, Number(activeVeh.max_shield_hp ?? 0));
    const isBroken = activeVeh.status === "broken_down" || hull <= 0;
    const refuelCost = Math.max(0, Number(activeVeh.refuel_cost_domars ?? 0));
    const repairCost = Math.max(0, Number(activeVeh.repair_cost_domars ?? 0));
    const tuneCost = Math.max(0, Number(activeVeh.tune_cost_domars ?? 0));
    const needsRepair = isBroken || hull < maxHull || shield < maxShield;
    const canRefuel = atHaven && fuel < maxFuel && explorerDomars >= refuelCost;
    const canRepair = atHaven && needsRepair && explorerDomars >= repairCost;
    const canTune = atHaven && Boolean(activeVeh.can_tune_condition) && explorerDomars >= tuneCost;

    const refuelLabel =
      fuel >= maxFuel
        ? "Fuel Full"
        : refuelCost === 0
          ? "Refuel (Free)"
          : `Refuel (${refuelCost}D)`;

    activeRigCard = el(
      "div",
      { className: `motor-active-card${isBroken ? " is-broken" : ""}` },
      el(
        "div",
        { className: "motor-active-head" },
        buildRigIcon(activeVeh, "motor-rig-icon is-lg"),
        el(
          "div",
          { className: "motor-active-identity" },
          el(
            "div",
            { className: "motor-active-title-row" },
            el("span", { className: "eyebrow", style: "margin: 0;" }, "Active Convoy Rig"),
            el("span", { className: isBroken ? "badge badge-danger" : "badge badge-ok" }, isBroken ? "Broken Down" : "Operational"),
            el("span", { className: conditionBadgeClass(activeVeh.condition) }, activeVeh.condition || "Good")
          ),
          el("h3", { className: "motor-active-name" }, activeVeh.name || "Active Vehicle"),
          el(
            "div",
            { className: "motor-cap-row" },
            maxShield > 0
              ? el("span", { className: "badge badge-barrier motor-shield-pill" }, `🛡 ${shield}/${maxShield} Shield`)
              : null,
            ...buildCapabilityPills(activeVeh),
            el("span", { className: "badge motor-cap-pill" }, formatFuelKindLabel(activeVeh.fuel_kind))
          )
        )
      ),
      el(
        "div",
        { className: "motor-meters-grid" },
        buildMeterBar({ label: "Fuel", current: fuel, max: maxFuel, tone: "fuel" }),
        buildMeterBar({ label: "Hull", current: hull, max: maxHull, tone: "hull" })
      ),
      el(
        "div",
        { className: "motor-action-row" },
        trackBtn(
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              dataset: { motorAction: "refuel" },
              disabled: !canRefuel,
              title: disabledHint || (fuel >= maxFuel ? "Tank is already full." : refuelCost > explorerDomars ? `Need ${refuelCost} Domars.` : "Refuel to full at Haven."),
              onClick: () =>
                doPost(
                  "refuel",
                  { vehicle_uid: activeVeh.vehicle_uid, use_inventory_item: false },
                  { sfx: "coin_clink" }
                ),
            },
            refuelLabel
          )
        ),
        needsRepair
          ? trackBtn(
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary btn-sm",
                  dataset: { motorAction: "repair" },
                  disabled: !canRepair,
                  title: disabledHint || (repairCost > explorerDomars ? `Need ${repairCost} Domars.` : "Restore hull and shields."),
                  onClick: () =>
                    doPost(
                      "repair",
                      { vehicle_uid: activeVeh.vehicle_uid, tune_condition: false },
                      { sfx: "heal_chime" }
                    ),
                },
                repairCost === 0 ? "Repair (Free)" : `Repair (${repairCost}D)`
              )
            )
          : null,
        activeVeh.can_tune_condition
          ? trackBtn(
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary btn-sm",
                  dataset: { motorAction: "tune" },
                  disabled: !canTune,
                  title: disabledHint || (tuneCost > explorerDomars ? `Need ${tuneCost} Domars.` : `Upgrade rig condition to ${activeVeh.next_condition}.`),
                  onClick: () =>
                    doPost(
                      "repair",
                      { vehicle_uid: activeVeh.vehicle_uid, tune_condition: true },
                      { sfx: "artifact_ping", toastTone: "gold" }
                    ),
                },
                `Tune to ${activeVeh.next_condition} (${tuneCost}D)`
              )
            )
          : null,
        trackBtn(
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              dataset: { motorAction: "on-foot" },
              disabled: !atHaven,
              title: disabledHint || "Leave active rig parked at Haven and deploy on foot.",
              onClick: () =>
                doPost("select", { vehicle_uid: null }, { sfx: "panel_shift" }),
            },
            "Deploy on Foot"
          )
        )
      )
    );
  } else if (vehicles.length > 0) {
    activeRigCard = el(
      "div",
      { className: "motor-on-foot-banner" },
      el("span", {}, "Currently Deploying on Foot (1 hex/watch). Select a rig below to hitch it for expeditions.")
    );
  }

  // Garage Fleet Grid
  let fleetSection = null;
  if (vehicles.length > 0) {
    const fleetCards = vehicles.map((rig) => {
      const isAct = Boolean(rig.is_active || (activeVeh && rig.vehicle_uid === activeVeh.vehicle_uid));
      const isBroken = rig.status === "broken_down" || Number(rig.hull_hp || 0) <= 0;
      const needsRepair =
        isBroken ||
        Number(rig.hull_hp || 0) < Number(rig.max_hull_hp || 1) ||
        Number(rig.shield_hp || 0) < Number(rig.max_shield_hp || 0);
      const refuelCost = Math.max(0, Number(rig.refuel_cost_domars ?? 0));
      const repairCost = Math.max(0, Number(rig.repair_cost_domars ?? 0));
      return el(
        "article",
        { className: `motor-fleet-card${isAct ? " is-active" : ""}${isBroken ? " is-broken" : ""}` },
        el(
          "div",
          { className: "motor-fleet-head" },
          buildRigIcon(rig, "motor-rig-icon is-sm"),
          el(
            "div",
            { className: "motor-fleet-title" },
            el("strong", {}, rig.name),
            el(
              "div",
              { className: "motor-cap-row" },
              isAct ? el("span", { className: "badge badge-gold" }, "Active") : null,
              el("span", { className: conditionBadgeClass(rig.condition) }, rig.condition || "Good"),
              el("span", { className: isBroken ? "badge badge-danger" : "badge badge-ok" }, isBroken ? "Broken" : "Ready")
            )
          )
        ),
        el(
          "div",
          { className: "motor-fleet-stats muted" },
          `Fuel ${rig.fuel}/${rig.max_fuel} · Hull ${rig.hull_hp}/${rig.max_hull_hp}${Number(rig.max_shield_hp || 0) > 0 ? ` · Shield ${rig.shield_hp}/${rig.max_shield_hp}` : ""}`
        ),
        el(
          "div",
          { className: "motor-fleet-actions" },
          !isAct
            ? trackBtn(
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary btn-sm",
                    dataset: { motorAction: "select" },
                    disabled: !atHaven,
                    title: disabledHint || `Select ${rig.name} as active rig`,
                    onClick: () =>
                      doPost("select", { vehicle_uid: rig.vehicle_uid }, { sfx: "panel_shift" }),
                  },
                  "Select Active"
                )
              )
            : null,
          Number(rig.fuel || 0) < Number(rig.max_fuel || 1)
            ? trackBtn(
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    disabled: !atHaven || explorerDomars < refuelCost,
                    onClick: () =>
                      doPost(
                        "refuel",
                        { vehicle_uid: rig.vehicle_uid, use_inventory_item: false },
                        { sfx: "coin_clink" }
                      ),
                  },
                  refuelCost === 0 ? "Refuel (Free)" : `Refuel (${refuelCost}D)`
                )
              )
            : null,
          needsRepair
            ? trackBtn(
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    disabled: !atHaven || explorerDomars < repairCost,
                    onClick: () =>
                      doPost(
                        "repair",
                        { vehicle_uid: rig.vehicle_uid, tune_condition: false },
                        { sfx: "heal_chime" }
                      ),
                  },
                  repairCost === 0 ? "Repair (Free)" : `Repair (${repairCost}D)`
                )
              )
            : null,
          rig.category === "ancient"
            ? trackBtn(
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    dataset: { motorAction: "decommission" },
                    disabled: !atHaven,
                    title: disabledHint || "Stow rig back into pack inventory.",
                    onClick: () =>
                      doPost("decommission", { vehicle_uid: rig.vehicle_uid }, { sfx: "panel_shift" }),
                  },
                  "Decommission to Pack"
                )
              )
            : null
        )
      );
    });

    fleetSection = el(
      "div",
      { className: "motor-fleet-section" },
      el("h3", { className: "motor-subhead" }, `Garage Fleet (${vehicles.length})`),
      el("div", { className: "motor-fleet-grid" }, ...fleetCards)
    );
  }

  // Frontier Motor Pool Outfitter
  const openByDefault = vehicles.length === 0 && detected.length === 0;
  const frontierCards = frontierCatalog.map((spec) => {
    const cost = Math.max(0, Number(spec.effective_cost_domars ?? spec.cost_domars ?? 0));
    const canBuy = atHaven && explorerDomars >= cost;
    return el(
      "article",
      { className: "motor-frontier-card" },
      buildRigIcon(spec, "motor-rig-icon is-sm"),
      el(
        "div",
        { className: "motor-frontier-copy" },
        el("strong", {}, spec.name),
        el("p", { className: "muted motor-pack-tagline" }, spec.tagline || ""),
        el(
          "div",
          { className: "motor-cap-row" },
          el("span", { className: "badge" }, `Fuel ${spec.max_fuel} (${formatFuelKindLabel(spec.fuel_kind)})`),
          el("span", { className: "badge" }, `Hull ${spec.hull_max}`),
          Number(spec.shield_max || 0) > 0
            ? el("span", { className: "badge badge-barrier" }, `Shield ${spec.shield_max}`)
            : null,
          ...buildCapabilityPills(spec, { compact: true })
        )
      ),
      trackBtn(
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            dataset: { motorAction: "buy-frontier", catalogId: spec.catalog_id },
            disabled: !canBuy,
            title: disabledHint || (explorerDomars < cost ? `Need ${cost} Domars.` : `Purchase ${spec.name}`),
            onClick: () =>
              doPost("buy-frontier", { catalog_id: spec.catalog_id }, { sfx: "coin_clink", toastTone: "gold" }),
          },
          `Buy (${cost}D)`
        )
      )
    );
  });

  const frontierDrawer = el(
    "details",
    { className: "motor-pool-frontier-drawer", open: openByDefault },
    el(
      "summary",
      { className: "motor-frontier-summary" },
      el("span", {}, "Frontier Motor Pool Outfitter"),
      el("span", { className: "badge badge-gold" }, `${frontierCatalog.length} Transports`)
    ),
    el("div", { className: "motor-frontier-grid" }, ...frontierCards)
  );

  root.append(
    header,
    ...(packCallout ? [packCallout] : []),
    ...(activeRigCard ? [activeRigCard] : []),
    ...(fleetSection ? [fleetSection] : []),
    frontierDrawer
  );

  return root;
}

/**
 * Compact active-vehicle selector strip rendered inside Haven Deploy Gate (`#haven/gate`).
 */
export function renderDeployGateVehicleStrip({
  char,
  motorPool,
  ctx,
  onUpdated = null,
} = {}) {
  const pool = motorPool && typeof motorPool === "object" ? motorPool : {};
  const vehicles = Array.isArray(pool.vehicles) ? pool.vehicles : [];
  const detected = Array.isArray(pool.detected_inventory_vehicles)
    ? pool.detected_inventory_vehicles
    : [];
  const activeVeh = pool.active_vehicle || null;
  const atHaven = pool.at_haven !== false;

  const summaryNode = activeVeh
    ? el(
        "div",
        { className: "deploy-gate-veh-main" },
        buildRigIcon(activeVeh, "motor-rig-icon is-xs"),
        el(
          "div",
          { className: "deploy-gate-veh-info" },
          el(
            "div",
            { className: "deploy-gate-veh-title" },
            el("strong", {}, activeVeh.name),
            el(
              "span",
              { className: activeVeh.status === "broken_down" ? "badge badge-danger" : "badge badge-ok" },
              `Fuel ${activeVeh.fuel}/${activeVeh.max_fuel}`
            )
          ),
          el("div", { className: "motor-cap-row" }, ...buildCapabilityPills(activeVeh, { compact: true }))
        )
      )
    : el(
        "div",
        { className: "deploy-gate-veh-main" },
        el("span", { className: "deploy-gate-foot-glyph", "aria-hidden": "true" }, "🥾"),
        el("strong", {}, "On Foot — 1 hex/watch")
      );

  const selectEl =
    vehicles.length > 0
      ? el(
          "select",
          {
            className: "deploy-gate-veh-select",
            "aria-label": "Select deployment vehicle",
            disabled: !atHaven,
            onChange: async (ev) => {
              const nextUid = ev.currentTarget.value || null;
              await runVehicleMutation({
                ctx,
                char,
                path: `/api/vehicles/${encodeURIComponent(char.id)}/select`,
                body: { vehicle_uid: nextUid },
                sfx: "panel_shift",
                onUpdated,
              });
            },
          },
          el("option", { value: "", selected: !activeVeh }, "On Foot — 1 hex/watch"),
          ...vehicles.map((rig) =>
            el(
              "option",
              {
                value: rig.vehicle_uid,
                selected: Boolean(activeVeh && activeVeh.vehicle_uid === rig.vehicle_uid),
              },
              `${rig.name} (${rig.fuel}/${rig.max_fuel} Fuel)`
            )
          )
        )
      : null;

  const jumpLabel =
    detected.length > 0
      ? `${detected.length} Pack Vehicle${detected.length === 1 ? "" : "s"} Ready to Commission · Motor Pool Bay →`
      : "Motor Pool Bay →";

  const jumpBtn = el(
    "button",
    {
      type: "button",
      className: detected.length > 0 ? "btn btn-primary btn-sm" : "btn btn-secondary btn-sm",
      onClick: () => {
        playSfx(ctx, "panel_shift");
        if (typeof ctx?.navigate === "function") {
          ctx.navigate("#haven/bays");
        }
      },
    },
    jumpLabel
  );

  return el(
    "div",
    {
      id: "deploy-gate-vehicle-strip",
      className: "deploy-gate-vehicle-strip",
      role: "region",
      "aria-label": "Convoy Vehicle Deployment",
    },
    summaryNode,
    el("div", { className: "deploy-gate-veh-actions" }, selectEl, jumpBtn)
  );
}

/**
 * Compact active convoy rig status bar rendered inside the Wasteland Expedition Cockpit.
 */
export function renderExpeditionConvoyBar({
  expedition,
  char,
  ctx,
  onUpdated = null,
  locked = false,
} = {}) {
  const veh = expedition?.active_vehicle;
  if (!veh || typeof veh !== "object") {
    return null;
  }

  const fuel = Math.max(0, Number(veh.fuel ?? 0));
  const maxFuel = Math.max(1, Number(veh.max_fuel ?? 1));
  const hull = Math.max(0, Number(veh.hull_hp ?? 0));
  const maxHull = Math.max(1, Number(veh.max_hull_hp ?? 1));
  const isBroken = veh.status === "broken_down" || hull <= 0;
  const fallen = isExplorerFallen(char);
  const canFieldRefuel = fuel < maxFuel && hasMatchingPackFuel(char, veh.fuel_kind) && !fallen;
  const needsRepair = isBroken || hull < maxHull;
  const canFieldRepair = needsRepair && !fallen && !locked;

  let refuelBtn = null;
  let repairBtn = null;
  const prevDisabledMap = new Map();

  function setBusy(flag) {
    for (const btn of [refuelBtn, repairBtn]) {
      if (!btn) continue;
      if (flag) {
        if (!prevDisabledMap.has(btn)) {
          prevDisabledMap.set(btn, Boolean(btn.disabled));
        }
        btn.disabled = true;
      } else if (prevDisabledMap.has(btn)) {
        btn.disabled = prevDisabledMap.get(btn);
        prevDisabledMap.delete(btn);
      }
    }
  }

  refuelBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-secondary btn-sm",
      dataset: { convoyAction: "field-refuel" },
      disabled: !canFieldRefuel,
      title:
        fuel >= maxFuel
          ? "Fuel tank is full."
          : !hasMatchingPackFuel(char, veh.fuel_kind)
            ? `Carry matching ${formatFuelKindLabel(veh.fuel_kind)} supply to refuel in the field.`
            : "Consume matching fuel or tap reusable cell from pack.",
      onClick: () =>
        runVehicleMutation({
          ctx,
          char,
          path: `/api/vehicles/${encodeURIComponent(char.id)}/refuel`,
          body: { use_inventory_item: true },
          sfx: "artifact_ping",
          onUpdated,
          setBusy,
        }),
    },
    "Field Refuel"
  );

  if (needsRepair) {
    repairBtn = el(
      "button",
      {
        type: "button",
        className: isBroken ? "btn btn-primary btn-sm" : "btn btn-secondary btn-sm",
        dataset: { convoyAction: "field-repair" },
        disabled: !canFieldRepair,
        title: fallen
          ? "Stabilize your fallen explorer before repairing."
          : locked
            ? "Resolve active encounter or delve first."
            : "Attempt a 2d6+IN field Jury-Rig repair (+1 watch).",
        onClick: () =>
          runVehicleMutation({
            ctx,
            char,
            path: `/api/vehicles/${encodeURIComponent(char.id)}/repair`,
            body: {},
            sfx: "panel_shift",
            onUpdated,
            setBusy,
          }),
      },
      "Jury-Rig Repair (+1 Watch)"
    );
  }

  return el(
    "section",
    {
      id: "expedition-convoy-bar",
      className: `expedition-convoy-bar${isBroken ? " is-broken" : ""}`,
      "aria-label": "Active Convoy Vehicle",
    },
    el(
      "div",
      { className: "convoy-bar-identity" },
      buildRigIcon(veh, "motor-rig-icon is-sm"),
      el(
        "div",
        { className: "convoy-bar-copy" },
        el(
          "div",
          { className: "convoy-bar-title-row" },
          el("strong", {}, veh.name || "Active Rig"),
          el("span", { className: isBroken ? "badge badge-danger" : "badge badge-ok" }, isBroken ? "BROKEN DOWN" : "READY")
        ),
        el("div", { className: "motor-cap-row" }, ...buildCapabilityPills(veh, { compact: true }))
      )
    ),
    el(
      "div",
      { className: "convoy-bar-meters" },
      buildMeterBar({ label: "Fuel", current: fuel, max: maxFuel, tone: "fuel" }),
      buildMeterBar({ label: "Hull", current: hull, max: maxHull, tone: "hull" })
    ),
    el("div", { className: "convoy-bar-actions" }, refuelBtn, repairBtn)
  );
}
