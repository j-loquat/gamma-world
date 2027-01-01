/**
 * Haven Defense Sieges ("The Red Siren") & Recurring Wasteland Nemeses UI Builders.
 *
 * Strictly zero-CDN, zero-innerHTML Safe-DOM module matching 1978 Gamma World
 * styling. Compatible with real browsers and `tests/frontend_regression.mjs`.
 */

import {
  buildAllianceMedallion,
  el,
  renderStatusPill,
  showToast,
} from "/web/js/ui_shared.js?v=20";

const SELECTED_SECTOR_STORAGE_KEY = "gw_selected_sector_v1";

const PHASE_STEP_LABELS = [
  "P1 Perimeter",
  "P2 Palisade",
  "P3 Courtyard",
  "P4 Vanguard",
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

function buildReadinessPills(defenses) {
  if (!defenses || typeof defenses !== "object") return [];
  const pills = [];
  const facilityDefs = [
    ["watchtower", "Watchtower"],
    ["robot_bay", "Robot Bay"],
    ["med_bay", "Med-Bay"],
    ["archive_hearth", "Archive"],
    ["solar_bench", "Solar Bench"],
  ];
  for (const [key, label] of facilityDefs) {
    const info = defenses[key];
    const rank = Number(info?.rank || 0);
    if (rank >= 1) {
      const autoTag = info?.auto_pass ? " · Auto" : "";
      pills.push(
        el(
          "span",
          {
            className: `badge ${info?.auto_pass ? "badge-ok" : "badge-gold"}`,
            title: info?.summary || "",
          },
          `${label} R${rank}${autoTag}`
        )
      );
    }
  }
  if (defenses.companion_robot?.name) {
    pills.push(
      el(
        "span",
        {
          className: "badge badge-barrier",
          title: defenses.companion_robot.summary || "",
        },
        `Companion: ${defenses.companion_robot.name}`
      )
    );
  }
  if (defenses.motor_pool_rig?.name) {
    pills.push(
      el(
        "span",
        {
          className: "badge badge-gold",
          title: defenses.motor_pool_rig.summary || "",
        },
        `Motor Pool: ${defenses.motor_pool_rig.name}`
      )
    );
  }
  if (pills.length === 0) {
    pills.push(el("span", { className: "badge badge-muted" }, "Basic Militia Only"));
  }
  return pills;
}

function gateMeterToneClass(current, max) {
  const safeMax = Math.max(1, Number(max || 1));
  const pct = Math.max(0, Math.min(100, Math.round((Number(current || 0) / safeMax) * 100)));
  if (pct < 40) return { cls: "is-danger", pct };
  if (pct < 70) return { cls: "is-warn", pct };
  return { cls: "is-ok", pct };
}

function launchVanguardCombat(ctx, siege, creature, currentPhase) {
  if (!ctx || typeof ctx.launchCombat !== "function" || !creature) return;
  const sceneImage =
    currentPhase?.scene_image ||
    "/assets/images/scenes/haven-tier-2-beacon.webp";
  playSfx(ctx, "hazard_alarm");
  ctx.launchCombat({
    creatureSlug: creature.slug,
    customCreature: creature,
    mode: "play",
    fromExpedition: false,
    returnRoute: "#haven",
    returnLabel: "Return to Haven Siege →",
    expeditionContext: {
      is_haven_siege: true,
      siege_id: siege.siege_id,
      scene_image: sceneImage,
      sector_name: "Haven Outpost — Broken Spindle Gate",
      terrain: "ruins",
      terrain_label: "Haven Gatehouse",
      landmark: "Broken Spindle Gatehouse",
      encounter_type: "siege_vanguard",
    },
  });
}

async function syncSiegeResponse(res, ctx, onBeforeSync, onUpdated, { skipUpdated = false } = {}) {
  if (typeof onBeforeSync === "function") {
    onBeforeSync(res);
  }
  if (res?.character) {
    if (typeof ctx?.refreshActiveExplorerHud === "function") {
      ctx.refreshActiveExplorerHud(res.character);
    }
    if (typeof ctx?.setActiveCharacter === "function") {
      await ctx.setActiveCharacter(res.character);
    }
  }
  if (!skipUpdated && typeof onUpdated === "function") {
    await onUpdated(res);
  }
}

function buildNemesisStatusInfo(nemesis) {
  const status = String(nemesis?.status || "roaming").toLowerCase();
  const grudge = Number(nemesis?.grudge_level || 0);
  const scars = Array.isArray(nemesis?.scars) ? nemesis.scars : [];
  if (status === "defeated") {
    return { label: "Bounty Claimed ✓", cls: "badge badge-ok" };
  }
  if (status === "vendetta" || grudge >= 3) {
    return { label: "Blood Vendetta", cls: "badge badge-danger" };
  }
  if (status === "scarred" || (grudge >= 1 && scars.length > 0)) {
    return { label: "Scarred · Grudge", cls: "badge badge-warn" };
  }
  if (grudge >= 1) {
    return { label: nemesis?.grudge_label || "Grudge", cls: "badge badge-warn" };
  }
  return { label: nemesis?.grudge_label || "Rival", cls: "badge badge-gold" };
}

/**
 * Reusable crimson sector pill for Haven Deploy Gate and World Atlas sector cards.
 */
export function buildNemesisSectorPill(nemesis) {
  if (!nemesis || typeof nemesis !== "object") return null;
  if (String(nemesis.status || "").toLowerCase() === "defeated") return null;
  const leader = nemesis.leader_name || nemesis.display_name || "Rival Crew";
  const bounty = Number(nemesis.bounty_domars || 0);
  const grudge = nemesis.grudge_label || "Rival";
  return el(
    "span",
    {
      className: "badge badge-danger sector-nemesis-badge",
      title: `${nemesis.display_name || leader} · ${grudge} · Bounty ${bounty} Domars`,
    },
    `☠ RIVAL: ${leader} · ${bounty}D`
  );
}

/**
 * Render the Red Siren alert banner, proactive sortie prompt, or active 4-phase siege console.
 */
export function renderRedSirenAndSiegeConsole({
  character,
  haven,
  ctx,
  onBeforeSync,
  onUpdated,
}) {
  const siegeStatus = haven?.siege_status;
  if (!siegeStatus?.has_active_campaign || !character?.id) {
    return null;
  }

  const charId = character.id;
  const atHaven = Boolean(siegeStatus.at_haven);
  const defenses = siegeStatus.haven_defenses || {};
  const activeSiege = siegeStatus.active_siege || null;

  // --- STATE A: Active 4-Phase Haven Siege ---
  if (
    activeSiege &&
    (activeSiege.status === "active" || activeSiege.status === "awaiting_vanguard_combat")
  ) {
    const phases = Array.isArray(activeSiege.phases) ? activeSiege.phases : [];
    const phaseIdx = Math.max(0, Math.min(Math.max(0, phases.length - 1), Number(activeSiege.phase_index || 0)));
    const currentPhase = phases[phaseIdx] || {
      title: `Phase ${phaseIdx + 1}`,
      prompt: "Hold Broken Spindle's gatehouse!",
      scene_image: "/assets/images/scenes/haven-tier-2-beacon.webp",
    };
    const gateHp = Math.max(0, Number(activeSiege.gate_integrity ?? 0));
    const maxGate = Math.max(1, Number(activeSiege.max_gate_integrity ?? 10));
    const gateMeter = gateMeterToneClass(gateHp, maxGate);
    const titlePrefix = activeSiege.is_red_siren ? "RED SIREN" : "Perimeter Sortie";
    const awaitingCombat = activeSiege.status === "awaiting_vanguard_combat";
    const logEntries = Array.isArray(activeSiege.log) ? [...activeSiege.log].reverse() : [];
    const choices = Array.isArray(activeSiege.pending_choices) ? activeSiege.pending_choices : [];
    let consoleBusy = false;

    const consoleEl = el("section", {
      id: "haven-siege-console",
      className: `haven-siege-console card${activeSiege.is_red_siren ? " is-red-siren" : ""}`,
      "aria-label": "Haven Defense Siege Console",
    });

    function setButtonsBusy(isBusy) {
      consoleBusy = isBusy;
      for (const btn of consoleEl.querySelectorAll("button")) {
        if (isBusy) {
          btn.disabled = true;
        }
      }
    }

    async function handleSiegeChoice(choiceId) {
      if (consoleBusy || !choiceId) return;
      setButtonsBusy(true);
      try {
        const res = await ctx.apiJson(`/api/siege/${encodeURIComponent(charId)}/action`, {
          method: "POST",
          body: JSON.stringify({ choice_id: choiceId }),
        });

        if (res?.launch_combat_creature) {
          await syncSiegeResponse(res, ctx, onBeforeSync, onUpdated, { skipUpdated: true });
          launchVanguardCombat(
            ctx,
            res.siege || activeSiege,
            res.launch_combat_creature,
            currentPhase
          );
          return;
        }

        if (res?.resolved) {
          if (res.outcome === "victory") {
            playSfx(ctx, "fanfare_milestone");
            const reward = res.rewards || res.siege_summary || {};
            const titles = Array.isArray(reward.titles_unlocked) && reward.titles_unlocked.length > 0
              ? ` · Title: ${reward.titles_unlocked.join(", ")}`
              : "";
            showToast(
              `Siege Victory! +${reward.xp_awarded || 0} XP, +${reward.domars_awarded || 0} Domars${titles}`,
              "gold",
              5200
            );
          } else if (res.outcome === "truce") {
            playSfx(ctx, "coin_clink");
            showToast(res.summary || "Ceasefire truce arranged at the gate.", "warn", 4200);
          } else {
            playSfx(ctx, "hazard_alarm");
            showToast(res.summary || "Broken Spindle's perimeter was breached.", "danger", 4600);
          }
        } else if (res?.phase_succeeded === false) {
          playSfx(ctx, "hazard_alarm");
          showToast("Raiders press the breach! Gate Integrity dropped.", "warn", 3400);
        } else {
          playSfx(ctx, "discovery");
          showToast("Defense line holds — advancing to next siege phase!", "ok", 2800);
        }

        await syncSiegeResponse(res, ctx, onBeforeSync, onUpdated);
      } catch (err) {
        playSfx(ctx, "hazard_alarm");
        showToast(err?.message || "Failed to execute siege action.", "danger", 3600);
        if (typeof onUpdated === "function") {
          await onUpdated(null);
        }
      }
    }

    async function handleAbandonSiege() {
      if (consoleBusy) return;
      setButtonsBusy(true);
      try {
        const res = await ctx.apiJson(`/api/siege/${encodeURIComponent(charId)}/abandon`, {
          method: "POST",
        });
        playSfx(ctx, "hazard_alarm");
        showToast(res?.summary || "Withdrew from the gate and paid tribute.", "warn", 4200);
        await syncSiegeResponse(res, ctx, onBeforeSync, onUpdated);
      } catch (err) {
        playSfx(ctx, "hazard_alarm");
        showToast(err?.message || "Could not abandon siege.", "danger", 3600);
        if (typeof onUpdated === "function") {
          await onUpdated(null);
        }
      }
    }

    const phaseTrack = el(
      "div",
      { className: "siege-phase-track", role: "list", "aria-label": "Siege Phases" },
      ...PHASE_STEP_LABELS.map((label, idx) => {
        const stateCls =
          idx < phaseIdx ? "is-done" : idx === phaseIdx ? "is-current" : "is-upcoming";
        return el(
          "span",
          {
            className: `siege-phase-step ${stateCls}`,
            role: "listitem",
            "aria-current": idx === phaseIdx ? "step" : "false",
          },
          idx < phaseIdx ? `✓ ${label}` : label
        );
      })
    );

    const gateMeterEl = el(
      "div",
      { className: "siege-gate-meter" },
      el(
        "div",
        { className: "siege-gate-meter-head" },
        el("span", { className: "siege-gate-label" }, "Gate Integrity"),
        el("strong", { className: `siege-gate-value ${gateMeter.cls}` }, `Gate Integrity: ${gateHp} / ${maxGate}`)
      ),
      el(
        "div",
        {
          className: "siege-gate-track",
          role: "progressbar",
          "aria-valuenow": String(gateHp),
          "aria-valuemin": "0",
          "aria-valuemax": String(maxGate),
          "aria-label": "Haven Gate Integrity",
        },
        el("div", {
          className: `siege-gate-fill ${gateMeter.cls}`,
          style: `width: ${gateMeter.pct}%;`,
        })
      )
    );

    const actionArea = awaitingCombat
      ? el(
          "div",
          { className: "siege-vanguard-await" },
          el(
            "p",
            { className: "siege-vanguard-note" },
            `Your duel against ${activeSiege.vanguard_creature?.name || "the Gatehouse Vanguard"} is underway in the Combat Arena.`
          ),
          el(
            "div",
            { className: "siege-choice-grid" },
            el(
              "button",
              {
                type: "button",
                id: "siege-reenter-vanguard-btn",
                className: "btn btn-danger siege-choice-btn",
                onClick: () =>
                  launchVanguardCombat(
                    ctx,
                    activeSiege,
                    activeSiege.vanguard_creature,
                    currentPhase
                  ),
              },
              el("span", { className: "badge badge-danger" }, "Arena Duel"),
              el("strong", {}, "⚔ Fight Gatehouse Vanguard (Combat Arena)"),
              el(
                "span",
                { className: "siege-choice-hint" },
                "Re-enter the duel directly with your stored Vanguard encounter."
              )
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary siege-abandon-btn",
                "data-siege-abandon": "true",
                onClick: handleAbandonSiege,
              },
              "Abandon Gate (Pay Tribute)"
            )
          )
        )
      : el(
          "div",
          { className: "siege-actions-wrap" },
          el(
            "div",
            { className: "siege-choice-grid" },
            ...choices.map((choice) => {
              const style = String(choice.style || "secondary").toLowerCase();
              const btnCls =
                style === "danger"
                  ? "btn btn-danger"
                  : style === "primary"
                    ? "btn btn-primary"
                    : "btn btn-secondary";
              const tagCls =
                style === "danger"
                  ? "badge badge-danger"
                  : choice.tag === "Facility" || choice.tag === "Auto-Rally"
                    ? "badge badge-ok"
                    : choice.tag === "Vehicle" || choice.tag === "Companion"
                      ? "badge badge-barrier"
                      : "badge badge-gold";
              return el(
                "button",
                {
                  type: "button",
                  className: `${btnCls} siege-choice-btn`,
                  "data-siege-choice": choice.id,
                  disabled: Boolean(choice.disabled),
                  onClick: () => handleSiegeChoice(choice.id),
                },
                el("span", { className: tagCls }, choice.tag || "Action"),
                el("strong", { className: "siege-choice-label" }, choice.label || choice.id),
                choice.hint
                  ? el("span", { className: "siege-choice-hint" }, choice.hint)
                  : null
              );
            })
          ),
          el(
            "div",
            { className: "siege-footer-bar" },
            el(
              "div",
              { className: "siege-defenses-strip" },
              ...buildReadinessPills(defenses)
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary btn-sm",
                "data-siege-abandon": "true",
                onClick: handleAbandonSiege,
              },
              "Withdraw & Pay Tribute"
            )
          )
        );

    const logDrawer =
      logEntries.length > 0
        ? el(
            "details",
            { className: "siege-battle-log", open: true },
            el(
              "summary",
              { className: "siege-log-summary" },
              `Siege Battle Log (${logEntries.length})`
            ),
            el(
              "ol",
              { className: "siege-log-list" },
              ...logEntries.map((entry) => {
                const tone = String(entry.outcome || "alert").toLowerCase();
                return el(
                  "li",
                  { className: `siege-log-entry is-${tone}` },
                  el("strong", {}, entry.headline || "Siege Update"),
                  entry.detail ? el("span", { className: "muted" }, entry.detail) : null
                );
              })
            )
          )
        : null;

    consoleEl.append(
      el(
        "div",
        { className: "siege-header" },
        el(
          "div",
          { className: "siege-title-group" },
          buildAllianceMedallion(
            {
              name: activeSiege.alliance_name || activeSiege.alliance_id,
              emblem_url: activeSiege.emblem_url,
            },
            { className: "siege-faction-emblem" }
          ),
          el(
            "div",
            { className: "siege-title-copy" },
            el(
              "div",
              { className: "siege-eyebrow-row" },
              el(
                "span",
                { className: `badge ${activeSiege.is_red_siren ? "badge-danger red-siren-beacon" : "badge-warn"}` },
                activeSiege.is_red_siren
                  ? "⚠ RED SIREN · ACTIVE SIEGE"
                  : "DEFENSE SORTIE"
              ),
              el("span", { className: "muted siege-alliance-name" }, activeSiege.alliance_name || "")
            ),
            el(
              "h2",
              { className: "siege-title" },
              `${titlePrefix}: ${activeSiege.clock_label || "Incoming Column"}`
            )
          )
        ),
        phaseTrack
      ),
      gateMeterEl,
      el(
        "div",
        { className: "siege-phase-card" },
        currentPhase.scene_image
          ? el(
              "div",
              { className: "siege-phase-banner" },
              el("img", {
                className: "siege-phase-img",
                src: currentPhase.scene_image,
                alt: currentPhase.title || "Haven Siege Phase",
                loading: "eager",
                onError: (ev) => {
                  ev.currentTarget.parentElement.hidden = true;
                },
              })
            )
          : null,
        el(
          "div",
          { className: "siege-phase-body" },
          el("h3", { className: "siege-phase-title" }, currentPhase.title || `Phase ${phaseIdx + 1}`),
          el("p", { className: "siege-phase-prompt" }, currentPhase.prompt || ""),
          actionArea
        )
      ),
      logDrawer
    );

    return consoleEl;
  }

  // --- Shared launcher for State B (Red Siren) and State C (Sortie) ---
  async function handleStartSiege(clockId, containerEl) {
    if (!clockId || !atHaven) return;
    for (const btn of containerEl.querySelectorAll("button")) {
      btn.disabled = true;
    }
    try {
      const res = await ctx.apiJson(`/api/siege/${encodeURIComponent(charId)}/start`, {
        method: "POST",
        body: JSON.stringify({ clock_id: clockId }),
      });
      playSfx(ctx, "hazard_alarm");
      showToast(
        `Battle stations! ${res.siege?.clock_label || "Defense"} underway at Broken Spindle Gate!`,
        "danger",
        3800
      );
      await syncSiegeResponse(res, ctx, onBeforeSync, onUpdated);
    } catch (err) {
      playSfx(ctx, "hazard_alarm");
      showToast(err?.message || "Failed to launch Haven Defense Siege.", "danger", 3600);
      if (typeof onUpdated === "function") {
        await onUpdated(null);
      }
    }
  }

  // --- STATE B: Red Siren Armed (urgent 6/6 clocks) ---
  const urgentClocks = Array.isArray(siegeStatus.urgent_clocks) ? siegeStatus.urgent_clocks : [];
  if (siegeStatus.red_siren_active && urgentClocks.length > 0) {
    const banner = el("section", {
      id: "haven-red-siren-banner",
      className: "red-siren-banner card",
      role: "alert",
    });

    const clockRows = urgentClocks.map((clk) =>
      el(
        "div",
        { className: "siege-clock-row is-urgent" },
        buildAllianceMedallion(
          {
            name: clk.alliance_name || clk.alliance_id,
            emblem_url: clk.emblem_url,
          },
          { className: "siege-faction-emblem" }
        ),
        el(
          "div",
          { className: "siege-clock-copy" },
          el(
            "div",
            { className: "siege-clock-head" },
            el("strong", { className: "siege-clock-label" }, clk.label || clk.clock_id),
            el("span", { className: "badge badge-danger" }, `${clk.segments}/${clk.max_segments} FULL`)
          ),
          el("span", { className: "muted siege-clock-sub" }, clk.alliance_name || ""),
          clk.effect_summary
            ? el("p", { className: "siege-clock-effect" }, clk.effect_summary)
            : null
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-danger siege-start-btn",
            "data-start-siege-clock": clk.clock_id,
            disabled: !atHaven,
            title: atHaven
              ? `Sound battle stations against ${clk.alliance_name}`
              : "Return to Haven Outpost (0, 0) to defend Broken Spindle.",
            onClick: () => handleStartSiege(clk.clock_id, banner),
          },
          "Sound Battle Stations · Defend Haven!"
        )
      )
    );

    banner.append(
      el(
        "div",
        { className: "red-siren-head" },
        el(
          "span",
          { className: "badge badge-danger red-siren-beacon" },
          "⚠ RED SIREN · HAVEN UNDER SIEGE"
        ),
        !atHaven
          ? el("span", { className: "badge badge-warn" }, "Return to Haven to Defend")
          : null
      ),
      el(
        "p",
        { className: "red-siren-copy" },
        "Hostile faction pressure has breached full capacity. Rally Broken Spindle's towers, relays, and defenders to throw back their Vanguard!"
      ),
      el("div", { className: "siege-clock-list" }, ...clockRows),
      el(
        "div",
        { className: "siege-defenses-strip" },
        el("span", { className: "muted siege-defenses-label" }, "Defense Readiness:"),
        ...buildReadinessPills(defenses)
      )
    );

    return banner;
  }

  // --- STATE C: Proactive Sortie Available (4–5/6 threat clocks) ---
  const sortieClocks = Array.isArray(siegeStatus.sortie_eligible_clocks)
    ? siegeStatus.sortie_eligible_clocks
    : [];
  if (sortieClocks.length > 0) {
    const sortieBanner = el("section", {
      id: "haven-sortie-banner",
      className: "haven-sortie-banner card",
      role: "status",
    });

    const clockRows = sortieClocks.map((clk) =>
      el(
        "div",
        { className: "siege-clock-row is-sortie" },
        buildAllianceMedallion(
          {
            name: clk.alliance_name || clk.alliance_id,
            emblem_url: clk.emblem_url,
          },
          { className: "siege-faction-emblem is-sm" }
        ),
        el(
          "div",
          { className: "siege-clock-copy" },
          el(
            "div",
            { className: "siege-clock-head" },
            el("strong", { className: "siege-clock-label" }, clk.label || clk.clock_id),
            el("span", { className: "badge badge-warn" }, `${clk.segments}/${clk.max_segments}`)
          ),
          el("span", { className: "muted siege-clock-sub" }, clk.alliance_name || "")
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary btn-sm siege-start-btn",
            "data-start-siege-clock": clk.clock_id,
            disabled: !atHaven,
            title: atHaven
              ? `Intercept ${clk.alliance_name} before their clock reaches 6/6.`
              : "Return to Haven Outpost (0, 0) to launch a sortie.",
            onClick: () => handleStartSiege(clk.clock_id, sortieBanner),
          },
          "Intercept Approaching Column (Sortie)"
        )
      )
    );

    sortieBanner.append(
      el(
        "div",
        { className: "red-siren-head" },
        el("span", { className: "badge badge-warn" }, "Perimeter Watch · Approaching Threat"),
        el("span", { className: "muted" }, "Launch a proactive sortie before the Red Siren sounds")
      ),
      el("div", { className: "siege-clock-list" }, ...clockRows)
    );

    return sortieBanner;
  }

  return null;
}

/**
 * Render the Wasteland Nemeses Wanted Board for Haven Cantina and World Atlas.
 */
export function renderNemesesWantedBoard({
  nemeses,
  character,
  ctx,
  compact = false,
}) {
  if (!Array.isArray(nemeses) || nemeses.length === 0) {
    return null;
  }

  const defeatedCount = nemeses.filter(
    (n) => String(n?.status || "").toLowerCase() === "defeated"
  ).length;
  const inExpedition = Boolean(character?.expedition_state);

  const cards = nemeses.map((n) => {
    const isDefeated = String(n.status || "").toLowerCase() === "defeated";
    const statusInfo = buildNemesisStatusInfo(n);
    const scars = Array.isArray(n.scars) ? n.scars : [];
    const sectorName = n.current_sector_name || n.current_sector_id || "Unknown Sector";

    return el(
      "article",
      {
        className: `nemesis-card${isDefeated ? " is-defeated" : ""}`,
        "data-nemesis-id": n.nemesis_id,
      },
      el(
        "div",
        { className: "nemesis-card-head" },
        el(
          "div",
          { className: "nemesis-portrait-wrap" },
          n.portrait_url
            ? el("img", {
                className: "nemesis-portrait",
                src: n.portrait_url,
                alt: n.leader_name || n.display_name || "Rival Leader",
                loading: "lazy",
                onError: (ev) => {
                  ev.currentTarget.hidden = true;
                },
              })
            : null,
          buildAllianceMedallion(
            {
              name: n.alliance_id || n.crew_name,
              emblem_url: n.emblem_url,
            },
            { className: "nemesis-alliance-emblem" }
          )
        ),
        el(
          "div",
          { className: "nemesis-id-block" },
          el(
            "strong",
            { className: "nemesis-name" },
            n.display_name || `${n.leader_name} & ${n.crew_name}`
          ),
          n.epithet
            ? el("span", { className: "muted nemesis-epithet" }, n.epithet)
            : null,
          el(
            "div",
            { className: "nemesis-badges-row" },
            el("span", { className: statusInfo.cls }, statusInfo.label),
            el(
              "span",
              { className: "badge badge-gold nemesis-bounty-pill" },
              `💰 ${Number(n.bounty_domars || 0)} Domars`
            )
          )
        )
      ),
      el(
        "div",
        { className: "nemesis-location-row" },
        el(
          "span",
          { className: `badge ${isDefeated ? "badge-muted" : "badge-barrier"}` },
          isDefeated ? `Last Seen: ${sectorName}` : `📍 Patrols: ${sectorName}`
        )
      ),
      scars.length > 0
        ? el(
            "div",
            { className: "nemesis-scars-row", "aria-label": "Battle Scars" },
            ...scars.map((scar) =>
              el("span", { className: "nemesis-scar-pill" }, `Scar: ${scar}`)
            )
          )
        : null,
      n.taunt_line
        ? el("blockquote", { className: "nemesis-taunt" }, `“${n.taunt_line}”`)
        : null,
      !isDefeated && !inExpedition
        ? el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm nemesis-hunt-btn",
              onClick: () => {
                try {
                  sessionStorage.setItem(
                    SELECTED_SECTOR_STORAGE_KEY,
                    String(n.current_sector_id || "")
                  );
                } catch {
                  // ignore storage errors
                }
                playSfx(ctx, "panel_shift");
                ctx?.navigate?.("#haven/gate");
              },
            },
            `Hunt in ${sectorName} →`
          )
        : null
    );
  });

  return el(
    "section",
    {
      id: "wasteland-nemeses-board",
      className: `nemeses-board${compact ? " is-compact" : ""}`,
      "aria-label": "Wasteland Rival Crews and Bounties",
    },
    el(
      "div",
      { className: "nemeses-board-head" },
      el(
        "div",
        {},
        el("p", { className: "eyebrow", style: "margin: 0;" }, "Broken Spindle Bounty Ledger"),
        el("h3", { className: "nemeses-board-title" }, "Rival Scavenger Crews & Nemeses")
      ),
      renderStatusPill(
        `${defeatedCount}/${nemeses.length} Claimed`,
        defeatedCount === nemeses.length ? "ok" : "danger"
      )
    ),
    el("div", { className: "nemeses-grid" }, ...cards)
  );
}
