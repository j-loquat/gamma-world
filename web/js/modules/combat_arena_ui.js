/**
 * Tactical Combat Arena Stage, Controls Strip & Floating Feedback Chips.
 *
 * Strictly zero-CDN, zero-innerHTML Safe-DOM module matching 1978 Gamma World
 * dark forest & antique gold styling. Compatible with both real browsers and the
 * Node `tests/frontend_regression.mjs` Safe-DOM harness.
 */

import {
  el,
  getCompanionCurrentHp,
  getCompanionMaxHp,
  getInitials,
  isCompanionDestroyed,
  resolveCompanionPortraitUrl,
} from "/web/js/ui_shared.js?v=20";

export const TERRAIN_SCENE_FALLBACK = {
  clear: "/assets/images/scenes/terrain-clear.webp",
  forest: "/assets/images/scenes/terrain-forest.webp",
  mountains: "/assets/images/scenes/terrain-mountains.webp",
  desert: "/assets/images/scenes/terrain-desert.webp",
  water_areas: "/assets/images/scenes/terrain-water_areas.webp",
  ruins: "/assets/images/scenes/terrain-ruins.webp",
  radioactive_zones: "/assets/images/scenes/terrain-radioactive_zones.webp",
  vault: "/assets/images/scenes/vault-corridor-depowered.webp",
};

const WORLD_HERO_FALLBACK = "/assets/images/scenes/world-atlas-hero.webp";

export const RANGE_BAND_ORDER = ["melee", "mid", "long"];

export const RANGE_BAND_META = {
  melee: {
    id: "melee",
    label: "Melee · 0–5m",
    shortLabel: "Melee",
    distance: "0–5m",
    tooltip:
      "Blade reach and grapple range. Melee strikes land cleanly; longarms feel cramped (-1 To-Hit).",
  },
  mid: {
    id: "mid",
    label: "Mid · 15–30m",
    shortLabel: "Mid",
    distance: "15–30m",
    tooltip:
      "Prime fire-lane sweet spot (+1 ranged To-Hit). Melee attackers must lunge to close (-1 To-Hit).",
  },
  long: {
    id: "long",
    label: "Long · 60m+",
    shortLabel: "Long",
    distance: "60m+",
    tooltip:
      "Open killing ground. Rifles and bows hold steady; short-range arms suffer -2 and melee foes must sprint.",
  },
};

const MANEUVER_BUTTONS = [
  {
    id: "advance_charge",
    label: "⚡ Charge",
    tooltip:
      "Advance / Charge: close 1 range band, +1 melee To-Hit and +2 melee dmg on next swing, -1 AC until next turn.",
  },
  {
    id: "take_cover",
    label: "🛡 Cover",
    tooltip: "Take Biome Cover: hunker behind nearby shelter for +2 Cover AC for 2 rounds.",
  },
  {
    id: "aim_steady",
    label: "🎯 Aim",
    tooltip: "Aim Steady: brace sights or focus intent for +2 To-Hit on next ranged or mental attack.",
  },
  {
    id: "fall_back",
    label: "↩ Fall Back",
    tooltip:
      "Fall Back & Kite: open 1 range band and +1 evasion AC this round (DX check 2d6+mod >= 7 from Melee unless a living robot guards the line).",
  },
];

function sanitizeWeatherId(raw) {
  const clean = String(raw || "clear_sky")
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9_]/g, "");
  return clean || "clear_sky";
}

function sanitizeBand(raw) {
  const clean = String(raw || "mid").trim().toLowerCase();
  return RANGE_BAND_ORDER.includes(clean) ? clean : "mid";
}

function formatWeatherLabel(weatherMeta, weatherId) {
  if (weatherMeta && weatherMeta.label) {
    const glyph = weatherMeta.glyph ? `${weatherMeta.glyph} ` : "";
    return `${glyph}${weatherMeta.label}`.trim();
  }
  const map = {
    dust_squall: "Dust Squall",
    acid_drizzle: "Acid Drizzle",
    ion_static: "Ion Static",
    phosphor_fog: "Phosphor Fog",
    spore_drift: "Spore Drift",
  };
  return map[weatherId] || "";
}

function normalizeTerrainKey(raw, isVaultDelve = false) {
  if (isVaultDelve) return "vault";
  const key = String(raw || "clear").trim().toLowerCase().replace(/[\s-]+/g, "_");
  if (TERRAIN_SCENE_FALLBACK[key]) return key;
  if (key.includes("rad")) return "radioactive_zones";
  if (key.includes("water") || key.includes("swamp") || key.includes("river")) return "water_areas";
  if (key.includes("mountain") || key.includes("ridge") || key.includes("hill")) return "mountains";
  if (key.includes("ruin")) return "ruins";
  if (key.includes("forest") || key.includes("wood")) return "forest";
  if (key.includes("desert") || key.includes("waste")) return "desert";
  return "clear";
}

export function normalizeTacticalState(rawTactical = null, expeditionContext = null) {
  const src = rawTactical && typeof rawTactical === "object" ? rawTactical : {};
  const ec = expeditionContext && typeof expeditionContext === "object" ? expeditionContext : {};
  const isVault = Boolean(src.is_vault_delve ?? ec.is_vault_delve ?? false);
  const terrainKey = normalizeTerrainKey(src.terrain_key || ec.terrain || "clear", isVault);
  const weatherId = sanitizeWeatherId(src.weather_id || ec.weather?.id || "clear_sky");
  const props = Array.isArray(src.terrain_props)
    ? src.terrain_props
        .filter((p) => p && typeof p === "object" && p.id)
        .map((p) => ({
          id: String(p.id),
          name: String(p.name || p.id),
          icon: String(p.icon || "✦"),
          kind: String(p.kind || "cover"),
          summary: String(p.summary || ""),
          flavor: String(p.flavor || ""),
          used: Boolean(p.used),
        }))
    : [];

  return {
    range_band: sanitizeBand(src.range_band || "mid"),
    terrain_props: props,
    maneuver_used_round:
      src.maneuver_used_round !== undefined && src.maneuver_used_round !== null
        ? Number(src.maneuver_used_round)
        : null,
    cover_turns: Math.max(0, Number(src.cover_turns || 0)),
    cover_ac_bonus: Math.max(0, Number(src.cover_ac_bonus || 0)),
    aim_hit_bonus: Math.max(0, Number(src.aim_hit_bonus || 0)),
    charge_hit_bonus: Math.max(0, Number(src.charge_hit_bonus || 0)),
    charge_damage_bonus: Math.max(0, Number(src.charge_damage_bonus || 0)),
    charge_ac_penalty: Math.max(0, Number(src.charge_ac_penalty || 0)),
    evade_ac_bonus: Math.max(0, Number(src.evade_ac_bonus || 0)),
    enemy_blind_turns: Math.max(0, Number(src.enemy_blind_turns || 0)),
    enemy_blind_penalty: Math.max(0, Number(src.enemy_blind_penalty || 0)),
    scene_image: src.scene_image || ec.scene_image || null,
    terrain_key: terrainKey,
    weather_id: weatherId,
    is_vault_delve: isVault,
    vault_room_role: src.vault_room_role || ec.vault_room_role || null,
    stance_label: String(src.stance_label || "Ready"),
  };
}

function hpToneClass(cur, max) {
  const pct = max > 0 ? Math.round((cur / max) * 100) : 0;
  if (cur <= 0 || pct <= 25) return "is-danger";
  if (pct <= 50) return "is-warn";
  return "is-ok";
}

function buildPortraitBox({ imageUrl, fallbackUrl = null, alt, initials, isEnemy = false }) {
  const wrapClass = `arena-portrait${isEnemy ? " is-enemy" : ""}`;
  const initialsEl = el("span", { className: "arena-portrait-initials", "aria-hidden": "true" }, initials);
  if (!imageUrl) {
    return el("div", { className: wrapClass }, initialsEl);
  }
  let triedFallback = false;
  const imgEl = el("img", {
    className: "arena-portrait-img",
    src: imageUrl,
    alt: alt || "Combatant",
    loading: "eager",
    decoding: "async",
  });
  initialsEl.hidden = true;
  imgEl.addEventListener("error", () => {
    if (!triedFallback && fallbackUrl && fallbackUrl !== imageUrl) {
      triedFallback = true;
      imgEl.setAttribute("src", fallbackUrl);
      return;
    }
    imgEl.hidden = true;
    initialsEl.hidden = false;
  });
  return el("div", { className: wrapClass }, imgEl, initialsEl);
}

function resolveEnemyImage(creature) {
  if (!creature || typeof creature !== "object") {
    return { primary: null, fallback: null };
  }
  if (creature.image_url) {
    const isRobot = Boolean(
      creature.is_robot ||
        String(creature.species_type || "").toLowerCase().includes("robot") ||
        String(creature.classification || "").toLowerCase().includes("robot")
    );
    return {
      primary: String(creature.image_url),
      fallback: isRobot ? resolveCompanionPortraitUrl(creature) : null,
    };
  }
  const slug = String(creature.slug || "").trim().toLowerCase();
  const isRobot = Boolean(
    creature.is_robot ||
      String(creature.species_type || "").toLowerCase().includes("robot") ||
      String(creature.classification || "").toLowerCase().includes("robot")
  );
  if (slug && /^[a-z0-9_-]+$/.test(slug) && !isRobot) {
    return {
      primary: `/assets/images/creatures/${slug}.png`,
      fallback: null,
    };
  }
  if (isRobot) {
    return {
      primary: resolveCompanionPortraitUrl(creature),
      fallback: null,
    };
  }
  return { primary: null, fallback: null };
}

function resolveEffectiveExplorerAc(character, combatState, tactical) {
  const baseAc = Number(character?.armor_class ?? 10);
  const acBuff =
    Number(combatState?.acBuffTurns || 0) > 0 ? Number(combatState?.acBuffBonus || 0) : 0;
  const coverBonus = tactical.cover_turns > 0 ? tactical.cover_ac_bonus : 0;
  const evadeBonus = tactical.evade_ac_bonus;
  const chargePenalty = tactical.charge_ac_penalty;
  // 1978 descending AC: lower is tougher, clamped 1..10.
  return Math.max(1, Math.min(10, baseAc - Math.abs(acBuff) - coverBonus - evadeBonus + chargePenalty));
}

export function renderTacticalArenaStage({
  combatState,
  character,
  companion = null,
  targetMonster = null,
  livingMonsters = [],
  totalMonsters = 0,
  weatherMeta = null,
  onSelectTarget = null,
  busy = false,
} = {}) {
  const ec = combatState?.expeditionContext || null;
  const tactical = normalizeTacticalState(combatState?.tactical, ec);
  const weatherId = sanitizeWeatherId(
    weatherMeta?.id || ec?.weather?.id || tactical.weather_id || "clear_sky"
  );
  const activeBand = sanitizeBand(tactical.range_band);
  const bandMeta = RANGE_BAND_META[activeBand];
  const terrainKey = tactical.terrain_key;
  const sceneSrc =
    ec?.scene_image ||
    tactical.scene_image ||
    TERRAIN_SCENE_FALLBACK[terrainKey] ||
    WORLD_HERO_FALLBACK;

  const stageClasses = ["combat-arena-stage"];
  if (weatherId && weatherId !== "clear_sky") {
    stageClasses.push(`is-weather-${weatherId}`);
  }
  if (tactical.is_vault_delve) {
    stageClasses.push("is-vault-arena");
  }

  const backdropImg = el("img", {
    className: "arena-backdrop-img",
    src: sceneSrc,
    alt: ec?.landmark || combatState?.creature?.name || "Combat Arena Backdrop",
    loading: "eager",
    decoding: "async",
  });
  let triedWorldFallback = sceneSrc === WORLD_HERO_FALLBACK;
  backdropImg.addEventListener("error", () => {
    if (!triedWorldFallback) {
      triedWorldFallback = true;
      backdropImg.setAttribute("src", WORLD_HERO_FALLBACK);
    } else {
      backdropImg.hidden = true;
    }
  });

  const locationLabel = ec?.landmark
    ? ec.sector_name
      ? `${ec.sector_name} · ${ec.landmark}`
      : ec.landmark
    : tactical.is_vault_delve
      ? "Ancient Vault Chamber"
      : ec?.sector_name ||
        combatState?.expeditionSector ||
        (terrainKey !== "clear" ? terrainKey.replace(/_/g, " ") : "Wasteland Skirmish");
  const weatherLabel =
    weatherId !== "clear_sky" ? formatWeatherLabel(weatherMeta || ec?.weather, weatherId) : "";
  const roundNum = Math.max(1, Number(combatState?.meleeRound || 1));

  const topBar = el(
    "div",
    { className: "arena-top-bar" },
    el(
      "div",
      { className: "arena-top-group" },
      el("span", { className: "arena-meta-pill is-location" }, locationLabel),
      weatherLabel
        ? el("span", { className: `arena-meta-pill is-weather is-${weatherId}` }, weatherLabel)
        : null
    ),
    el(
      "div",
      { className: "arena-top-group arena-top-right" },
      el("span", { className: "arena-meta-pill is-round" }, `Round ${roundNum}`),
      el(
        "span",
        { className: "arena-meta-pill is-range", title: bandMeta.tooltip },
        bandMeta.label
      )
    )
  );

  // --- Player Explorer Anchor ---
  const expName = character?.name || "Explorer";
  const expMaxHp = Math.max(1, Number(character?.max_hp ?? 1));
  const expCurHp = Math.max(0, Number(character?.current_hp ?? 0));
  const expPct = Math.max(0, Math.min(100, Math.round((expCurHp / expMaxHp) * 100)));
  const expAc = resolveEffectiveExplorerAc(character, combatState, tactical);
  const expHpTone = hpToneClass(expCurHp, expMaxHp);

  const playerBadges = [];
  if (tactical.cover_turns > 0) {
    playerBadges.push(
      el(
        "span",
        { className: "arena-status-chip is-barrier" },
        `🛡 Cover +${tactical.cover_ac_bonus || 2} AC (${tactical.cover_turns}t)`
      )
    );
  }
  if (tactical.aim_hit_bonus > 0) {
    playerBadges.push(
      el("span", { className: "arena-status-chip is-ok" }, `🎯 Aim +${tactical.aim_hit_bonus}`)
    );
  }
  if (tactical.charge_damage_bonus > 0 || tactical.charge_hit_bonus > 0) {
    playerBadges.push(
      el(
        "span",
        { className: "arena-status-chip is-gold" },
        `⚡ Charge +${tactical.charge_damage_bonus || 2} Dmg`
      )
    );
  }
  if (tactical.evade_ac_bonus > 0) {
    playerBadges.push(
      el(
        "span",
        { className: "arena-status-chip is-barrier" },
        `↩ Evade +${tactical.evade_ac_bonus} AC`
      )
    );
  }
  if (tactical.charge_ac_penalty > 0) {
    playerBadges.push(
      el("span", { className: "arena-status-chip is-warn" }, `-${tactical.charge_ac_penalty} AC`)
    );
  }
  if (Number(combatState?.forceFieldHp || 0) > 0) {
    playerBadges.push(
      el("span", { className: "arena-status-chip is-barrier" }, `◈ Field ${combatState.forceFieldHp}`)
    );
  }
  if (Number(combatState?.absorptionHp || 0) > 0) {
    playerBadges.push(
      el("span", { className: "arena-status-chip is-barrier" }, `◈ Absorb ${combatState.absorptionHp}`)
    );
  }

  const vehCtx = combatState?.vehicleContext || null;
  let vehicleShieldChip = null;
  if (vehCtx && Number(vehCtx.max_shield_hp ?? vehCtx.shield_hp ?? 0) > 0) {
    const vehMax = Math.max(0, Number(vehCtx.max_shield_hp ?? vehCtx.shield_hp ?? 0));
    const vehCur = Math.max(
      0,
      Number(combatState?.vehicleShieldHp ?? vehCtx.shield_hp ?? 0)
    );
    const vehName = vehCtx.name || "Vehicle";
    const vehIcon = vehCtx.icon_url
      ? el("img", {
          className: "arena-vehicle-chip-icon",
          src: String(vehCtx.icon_url),
          alt: vehName,
          onError: (ev) => {
            ev.currentTarget.hidden = true;
          },
        })
      : null;
    vehicleShieldChip = el(
      "div",
      {
        className: `arena-vehicle-shield-chip${vehCur <= 0 ? " is-depleted" : ""}`,
        dataset: { vehicleShieldHp: String(vehCur), vehicleShieldMax: String(vehMax) },
      },
      vehIcon,
      el(
        "span",
        { className: "arena-vehicle-chip-text" },
        vehCur > 0
          ? `🛡 ${vehName} Shield ${vehCur}/${vehMax} HP`
          : `🛡 ${vehName} Shield Depleted`
      )
    );
  }

  let companionStrip = null;
  if (companion && !isCompanionDestroyed(companion)) {
    const compHp = getCompanionCurrentHp(companion);
    const compMax = getCompanionMaxHp(companion);
    const compScr = Math.max(0, Number(companion.energy_screen_hp || 0));
    const compScrMax = Math.max(0, Number(companion.energy_screen_max_hp || 0));
    const compImg = el("img", {
      className: "arena-companion-img",
      src: resolveCompanionPortraitUrl(companion),
      alt: companion.name || "Companion Robot",
    });
    compImg.addEventListener("error", () => {
      compImg.hidden = true;
    });
    companionStrip = el(
      "div",
      { className: "arena-companion-strip" },
      compImg,
      el(
        "div",
        { className: "arena-companion-info" },
        el("span", { className: "arena-companion-name" }, companion.name || "Escort Unit"),
        el(
          "span",
          { className: "arena-companion-stats" },
          `HP ${compHp}/${compMax}${compScr > 0 || compScrMax > 0 ? ` · Scr ${compScr}/${compScrMax || compScr}` : ""}`
        )
      )
    );
  }

  const playerCard = el(
    "div",
    {
      className: `arena-combatant-card is-explorer${expCurHp <= 0 ? " is-fallen" : ""}`,
      dataset: { arenaAnchor: "player" },
    },
    el(
      "div",
      { className: "arena-card-head" },
      buildPortraitBox({
        imageUrl: character?.portrait_url || null,
        alt: expName,
        initials: getInitials(expName),
      }),
      el(
        "div",
        { className: "arena-card-identity" },
        el(
          "div",
          { className: "arena-name-row" },
          el("strong", { className: "arena-combatant-name" }, expName),
          el("span", { className: "arena-ac-badge" }, `AC ${expAc}`)
        ),
        el(
          "span",
          { className: "arena-combatant-sub" },
          expCurHp <= 0
            ? "Fallen"
            : tactical.stance_label && tactical.stance_label !== "Ready"
              ? `Stance: ${tactical.stance_label}`
              : character?.character_type || "Explorer"
        ),
        el(
          "div",
          { className: "arena-hp-wrap" },
          el(
            "div",
            { className: "arena-hp-bar", role: "progressbar", "aria-valuenow": String(expCurHp), "aria-valuemin": "0", "aria-valuemax": String(expMaxHp) },
            el("div", { className: `arena-hp-fill ${expHpTone}`, style: `width: ${expPct}%;` })
          ),
          el("span", { className: `arena-hp-text ${expHpTone}` }, `${expCurHp}/${expMaxHp}`)
        )
      )
    ),
    playerBadges.length > 0 ? el("div", { className: "arena-status-row" }, ...playerBadges) : null,
    vehicleShieldChip,
    companionStrip
  );

  // --- Right Enemy Anchor ---
  const creature = combatState?.creature || null;
  const enemyImgs = resolveEnemyImage(creature);
  const livingCount = Array.isArray(livingMonsters) ? livingMonsters.length : 0;
  const totalCount = Math.max(livingCount, Number(totalMonsters || livingCount || 1));
  const target = targetMonster || (livingCount > 0 ? livingMonsters[0] : null);
  const foeName = target?.label || creature?.name || "Wasteland Foe";
  const foeMaxHp = Math.max(1, Number(target?.max_hp ?? 1));
  const foeCurHp = Math.max(0, Number(target?.current_hp ?? 0));
  const foePct = target ? Math.max(0, Math.min(100, Math.round((foeCurHp / foeMaxHp) * 100))) : 0;
  const foeScr = Math.max(0, Number(target?.energy_screen_hp || 0));
  const foeScrMax = Math.max(foeScr, Number(target?.energy_screen_max_hp || 0));
  const foeHpTone = hpToneClass(foeCurHp, foeMaxHp);
  const foeAc = target?.ac ?? combatState?.profile?.armor_class ?? 10;

  const enemyBadges = [];
  if (combatState?.isRobot || combatState?.hijackEligible) {
    const modeLabel = String(combatState.operationalMode || "programmed").replace(
      /\b\w/g,
      (ch) => ch.toUpperCase()
    );
    const stageVal = combatState.securityStage ?? creature?.security_stage ?? 2;
    enemyBadges.push(
      el(
        "span",
        { className: "arena-status-chip robot-mode-pill" },
        `🤖 Mode: ${modeLabel} · Stage ${stageVal} I.D.`
      )
    );
  }
  if (tactical.enemy_blind_turns > 0) {
    enemyBadges.push(
      el(
        "span",
        { className: "arena-status-chip is-warn" },
        `☁ Blinded -${tactical.enemy_blind_penalty || 2} (${tactical.enemy_blind_turns}t)`
      )
    );
  }
  if (target && Number(target.stunned_turns || 0) > 0) {
    enemyBadges.push(
      el("span", { className: "arena-status-chip is-gold" }, `Stunned (${target.stunned_turns}t)`)
    );
  }
  if (target && Number(target.tear_gas_turns || 0) > 0) {
    enemyBadges.push(
      el("span", { className: "arena-status-chip is-warn" }, `Gas (${target.tear_gas_turns}t)`)
    );
  }

  let targetPillsRow = null;
  if (livingCount > 1 && typeof onSelectTarget === "function") {
    targetPillsRow = el(
      "div",
      { className: "arena-target-pills" },
      ...livingMonsters.slice(0, 6).map((mon) => {
        const isSelected = target && mon.index === target.index;
        return el(
          "button",
          {
            type: "button",
            className: `arena-target-pill${isSelected ? " is-selected" : ""}`,
            disabled: Boolean(busy),
            onClick: () => onSelectTarget(mon.index),
          },
          `#${mon.index} (${mon.current_hp}/${mon.max_hp})`
        );
      })
    );
  }

  const enemyCard = el(
    "div",
    {
      className: `arena-combatant-card is-enemy${livingCount === 0 ? " is-defeated" : ""}`,
      dataset: { arenaAnchor: "enemy" },
    },
    el(
      "div",
      { className: "arena-card-head is-enemy-head" },
      buildPortraitBox({
        imageUrl: enemyImgs.primary,
        fallbackUrl: enemyImgs.fallback,
        alt: foeName,
        initials: getInitials(creature?.name || foeName),
        isEnemy: true,
      }),
      el(
        "div",
        { className: "arena-card-identity" },
        el(
          "div",
          { className: "arena-name-row" },
          el("strong", { className: "arena-combatant-name" }, foeName),
          el("span", { className: "arena-ac-badge" }, `AC ${foeAc}`)
        ),
        el(
          "span",
          { className: "arena-combatant-sub is-foe-count" },
          `${livingCount}/${totalCount} Standing`
        ),
        el(
          "div",
          { className: "arena-hp-wrap" },
          el(
            "div",
            { className: "arena-hp-bar", role: "progressbar", "aria-valuenow": String(foeCurHp), "aria-valuemin": "0", "aria-valuemax": String(foeMaxHp) },
            el("div", { className: `arena-hp-fill ${foeHpTone}`, style: `width: ${foePct}%;` })
          ),
          el("span", { className: `arena-hp-text ${foeHpTone}` }, target ? `${foeCurHp}/${foeMaxHp}` : "0/0")
        ),
        foeScr > 0
          ? el(
              "div",
              { className: "arena-screen-wrap" },
              el(
                "div",
                { className: "arena-screen-bar" },
                el("div", {
                  className: "arena-screen-fill",
                  style: `width: ${Math.max(0, Math.min(100, Math.round((foeScr / Math.max(1, foeScrMax)) * 100)))}%;`,
                })
              ),
              el("span", { className: "arena-screen-text" }, `Scr ${foeScr}/${foeScrMax}`)
            )
          : null
      )
    ),
    enemyBadges.length > 0 ? el("div", { className: "arena-status-row" }, ...enemyBadges) : null,
    targetPillsRow
  );

  const vsBadge = el(
    "div",
    { className: "arena-vs-badge", "aria-hidden": "true" },
    el("span", { className: "arena-vs-label" }, "VS"),
    el("span", { className: "arena-vs-dist" }, bandMeta.distance)
  );

  const combatantsRow = el(
    "div",
    { className: "arena-combatants-row" },
    playerCard,
    vsBadge,
    enemyCard
  );

  // --- 3-Band Tactical Distance Track ---
  const rangeTrack = el(
    "div",
    {
      className: "arena-range-track",
      role: "group",
      "aria-label": "Tactical range band",
    },
    ...RANGE_BAND_ORDER.map((bandId) => {
      const meta = RANGE_BAND_META[bandId];
      const isActive = bandId === activeBand;
      return el(
        "div",
        {
          className: `arena-range-band is-band-${bandId}${isActive ? " is-active" : ""}`,
          dataset: { rangeBand: bandId },
          "aria-current": isActive ? "true" : null,
          title: meta.tooltip,
        },
        el("span", { className: "arena-range-label" }, meta.label),
        isActive
          ? el(
              "span",
              { className: "arena-range-marker" },
              bandId === "melee" ? "⚔ Close Clash" : bandId === "mid" ? "◎ Prime Fire Lane" : "↠ Open Ground"
            )
          : null
      );
    })
  );

  return el(
    "section",
    {
      className: stageClasses.join(" "),
      dataset: { weather: weatherId, rangeBand: activeBand },
      "aria-label": "Tactical Combat Arena Stage",
    },
    el(
      "div",
      { className: "arena-backdrop" },
      backdropImg,
      el("div", { className: "arena-backdrop-vignette", "aria-hidden": "true" }),
      el("div", { className: "arena-weather-fx", "aria-hidden": "true" })
    ),
    el(
      "div",
      { className: "arena-stage-content" },
      topBar,
      combatantsRow,
      rangeTrack
    )
  );
}

export function renderTacticalControlsStrip({
  tactical,
  currentRound = 1,
  busy = false,
  locked = false,
  onManeuver = null,
  onProp = null,
} = {}) {
  const safeTactical = normalizeTacticalState(tactical, null);
  const usedThisRound =
    safeTactical.maneuver_used_round !== null &&
    Number(safeTactical.maneuver_used_round) === Number(currentRound);

  const maneuverRow = el(
    "div",
    { className: "tactical-chip-row tactical-maneuver-row" },
    el(
      "div",
      { className: "tactical-row-label" },
      el("span", { className: "tactical-label-text" }, "Tactics"),
      usedThisRound
        ? el("span", { className: "badge badge-muted tactical-used-pill" }, "Round Maneuver Used")
        : el("span", { className: "badge badge-gold tactical-hint-pill" }, "1 / Round")
    ),
    el(
      "div",
      { className: "tactical-chip-group" },
      ...MANEUVER_BUTTONS.map((m) =>
        el(
          "button",
          {
            type: "button",
            className: `btn btn-chip tactical-maneuver-btn${usedThisRound ? " is-used" : ""}`,
            dataset: { tacticalManeuver: m.id },
            disabled: Boolean(busy || locked || usedThisRound),
            title: m.tooltip,
            onClick: () => {
              if (typeof onManeuver === "function") {
                onManeuver(m.id);
              }
            },
          },
          m.label
        )
      )
    )
  );

  const props = safeTactical.terrain_props || [];
  const propsRow =
    props.length > 0
      ? el(
          "div",
          { className: "tactical-chip-row tactical-props-row" },
          el(
            "div",
            { className: "tactical-row-label" },
            el("span", { className: "tactical-label-text" }, "Terrain Props")
          ),
          el(
            "div",
            { className: "tactical-chip-group" },
            ...props.map((prop) =>
              el(
                "button",
                {
                  type: "button",
                  className: `btn btn-chip tactical-prop-btn${prop.used ? " is-used" : ""}`,
                  dataset: { tacticalProp: prop.id },
                  disabled: Boolean(busy || locked || prop.used),
                  title: prop.used
                    ? `${prop.name} (already triggered this combat)`
                    : prop.summary || prop.name,
                  onClick: () => {
                    if (typeof onProp === "function") {
                      onProp(prop.id);
                    }
                  },
                },
                prop.used
                  ? `${prop.icon} ${prop.name} · ✓ Used`
                  : `${prop.icon} ${prop.name}`
              )
            )
          )
        )
      : null;

  return el("div", { className: "combat-tactical-strip" }, maneuverRow, propsRow);
}

export function spawnFloatingCombatChip(
  hostEl,
  { target = "enemy", text = "", tone = "gold", delayMs = 0 } = {}
) {
  if (!hostEl || !text) return null;
  const cleanTone = String(tone || "gold").replace(/[^a-z0-9_-]/gi, "") || "gold";
  const safeTarget = String(target || "enemy").replace(/[^a-z0-9_-]/gi, "") || "enemy";
  const anchor =
    (typeof hostEl.querySelector === "function" &&
      hostEl.querySelector(`[data-arena-anchor="${safeTarget}"]`)) ||
    hostEl;

  const chip = el(
    "div",
    {
      className: `combat-float-chip is-${cleanTone}`,
      role: "status",
      "aria-live": "polite",
    },
    String(text)
  );

  const safeDelay = Math.max(0, Number(delayMs || 0));
  if (safeDelay > 0) {
    const stackShift = Math.min(48, Math.round(safeDelay / 18));
    chip.setAttribute(
      "style",
      `animation-delay: ${safeDelay}ms; transform: translate(-50%, -${stackShift}%);`
    );
  }

  anchor.append(chip);

  const setTimer =
    typeof globalThis.setTimeout === "function"
      ? globalThis.setTimeout
      : typeof window !== "undefined" && typeof window.setTimeout === "function"
        ? window.setTimeout
        : null;
  if (setTimer) {
    const timer = setTimer(() => {
      try {
        if (typeof chip.remove === "function") {
          chip.remove();
        } else if (chip.parentNode && typeof chip.parentNode.removeChild === "function") {
          chip.parentNode.removeChild(chip);
        }
      } catch {
        // ignore detached node errors
      }
    }, safeDelay + 1200);
    if (timer && typeof timer.unref === "function") {
      timer.unref();
    }
  }
  return chip;
}
