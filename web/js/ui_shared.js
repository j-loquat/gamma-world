/**
 * Shared Safe-DOM UI Primitives & Domain Helpers for Gamma World 1st Edition Companion.
 *
 * Strictly zero-CDN, zero-innerHTML, and never passes null to native Element.prototype.append().
 */

const MYSTERY_ICON_URL = "/assets/images/items/mystery-relic.webp";

const CONDITION_CHANCE_MAP = {
  "Obviously Broken": 0,
  Poor: 20,
  Fair: 40,
  Good: 60,
  Excellent: 80,
  Perfect: 100,
};

const CONDITION_LOWER_MAP = {
  "obviously broken": "Obviously Broken",
  poor: "Poor",
  fair: "Fair",
  good: "Good",
  excellent: "Excellent",
  perfect: "Perfect",
};

const BASE_XP_MILESTONES = [
  3000, 6000, 12000, 25000, 50000, 100000, 200000, 500000, 1000000,
];

const FALLBACK_GLYPHS = {
  weapon: "⚔",
  armor: "🛡",
  shield: "🛡",
  medical: "✚",
  med: "✚",
  relic: "❖",
  artifact: "⚡",
  energy: "⚡",
  robot: "⚙",
  curiosity: "◈",
  supply: "✦",
  gear: "◆",
};

/**
 * Safe DOM element builder — never uses innerHTML and safely skips null/undefined/false children.
 */
export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) {
      continue;
    }
    if (key === "className") {
      node.className = String(value);
    } else if (key === "dataset" && typeof value === "object") {
      for (const [dKey, dVal] of Object.entries(value)) {
        if (dVal !== null && dVal !== undefined) {
          node.dataset[dKey] = String(dVal);
        }
      }
    } else if (key.startsWith("on") && typeof value === "function") {
      node.addEventListener(key.slice(2).toLowerCase(), value);
    } else if (value === true) {
      node.setAttribute(key, "");
    } else {
      node.setAttribute(key, String(value));
    }
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) {
      continue;
    }
    node.append(
      child instanceof Node ? child : document.createTextNode(String(child))
    );
  }
  return node;
}

export function clearEl(node) {
  if (!node) return;
  while (node.firstChild) {
    node.removeChild(node.firstChild);
  }
}

export function getInitials(name) {
  const words = String(name || "EX")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (words.length === 0) return "EX";
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return (words[0][0] + words[words.length - 1][0]).toUpperCase();
}

export function resolveCompanionPortraitUrl(companion) {
  if (
    companion &&
    companion.image_url &&
    companion.image_url !== "/assets/images/ui/web/workshop-hero.webp"
  ) {
    return companion.image_url;
  }
  const tier = String(companion?.tier || "").trim().toLowerCase();
  if (tier === "security") return "/assets/images/robots/companion-security.webp";
  if (tier === "medical_recon") {
    return "/assets/images/robots/companion-medical-recon.webp";
  }
  if (tier === "utility") return "/assets/images/robots/companion-utility.webp";

  const text = `${companion?.classification || ""} ${companion?.chassis_type || ""} ${companion?.name || ""}`.toLowerCase();
  if (text.includes("security") || text.includes("military") || text.includes("escort") || text.includes("borg")) {
    return "/assets/images/robots/companion-security.webp";
  }
  if (text.includes("med") || text.includes("recon") || text.includes("ecology") || text.includes("scout")) {
    return "/assets/images/robots/companion-medical-recon.webp";
  }
  return "/assets/images/robots/companion-utility.webp";
}

export function getCompanionMaxHp(companion) {
  return Math.max(1, Number(companion?.max_hp ?? companion?.hit_points ?? 1));
}

export function getCompanionCurrentHp(companion) {
  if (companion?.current_hp !== undefined && companion?.current_hp !== null) {
    return Math.max(0, Number(companion.current_hp));
  }
  if (companion?.hit_points !== undefined && companion?.hit_points !== null) {
    return Math.max(0, Number(companion.hit_points));
  }
  return getCompanionMaxHp(companion);
}

export function isCompanionDestroyed(companion) {
  if (!companion) return true;
  return (
    String(companion.status || "active").toLowerCase() === "destroyed" ||
    getCompanionCurrentHp(companion) <= 0
  );
}

export function getCompanionDegradationTier(companion) {
  const maxHp = getCompanionMaxHp(companion);
  const curHp = getCompanionCurrentHp(companion);
  if (curHp <= 0 || isCompanionDestroyed(companion)) return 4;
  const threshold = Math.max(
    1,
    Number(companion?.quarter_hp_threshold || Math.floor(maxHp / 4) || 1)
  );
  const lost = Math.max(0, maxHp - curHp);
  return Math.min(3, Math.floor(lost / threshold));
}

export function getActiveCompanion(sheet) {
  if (!sheet || !Array.isArray(sheet.companions)) {
    return null;
  }
  for (const entry of sheet.companions) {
    if (!entry || typeof entry !== "object") continue;
    if (!isCompanionDestroyed(entry)) {
      return entry;
    }
  }
  return null;
}

function conditionFromPercent(pct) {
  if (pct <= 0) return "Obviously Broken";
  if (pct <= 20) return "Poor";
  if (pct <= 40) return "Fair";
  if (pct <= 60) return "Good";
  if (pct <= 80) return "Excellent";
  return "Perfect";
}

export function parseConditionFromNotes(notes) {
  if (!notes || typeof notes !== "string") return null;
  const labelMatch = notes.match(
    /\b(obviously\s+broken|poor|fair|good|excellent|perfect)\b/i
  );
  const pctMatch = notes.match(
    /(?:\(\s*(\d{1,3})\s*%\s*(?:works)?\s*\)|\b(\d{1,3})\s*%\s*works\b)/i
  );
  let label = null;
  if (labelMatch) {
    const key = labelMatch[1].toLowerCase().replace(/\s+/g, " ");
    label = CONDITION_LOWER_MAP[key] || null;
  }
  let pct = null;
  if (pctMatch) {
    const raw = pctMatch[1] ?? pctMatch[2];
    const parsed = parseInt(raw, 10);
    if (!Number.isNaN(parsed) && parsed >= 0 && parsed <= 100) {
      pct = parsed;
    }
  }
  if (label && pct !== null) {
    return { condition: label, chance_of_functioning: pct };
  }
  if (label) {
    return { condition: label, chance_of_functioning: CONDITION_CHANCE_MAP[label] };
  }
  if (pct !== null) {
    return { condition: conditionFromPercent(pct), chance_of_functioning: pct };
  }
  return null;
}

export function isUnidentifiedRelicName(name) {
  return String(name || "")
    .trim()
    .toLowerCase()
    .startsWith("unidentified ancient relic");
}

export function countUnidentifiedRelics(inventory) {
  if (!Array.isArray(inventory)) return 0;
  let total = 0;
  for (const item of inventory) {
    if (!item || typeof item !== "object") continue;
    const qty = Number(item.quantity ?? 1);
    if (qty > 0 && isUnidentifiedRelicName(item.name)) {
      total += qty;
    }
  }
  return total;
}

export function isExplorerFallen(sheet) {
  if (!sheet) return false;
  if (Number(sheet?.current_hp ?? 0) <= 0) {
    return true;
  }
  const hazards = Array.isArray(sheet?.active_hazards) ? sheet.active_hazards : [];
  return hazards.some(
    (h) =>
      h &&
      (Boolean(h.fatal) ||
        Boolean(h.lethal_expired) ||
        h.note === "radiation_fatal")
  );
}

export function isExplorerAtHaven(sheet) {
  if (!sheet || !sheet.expedition_state || typeof sheet.expedition_state !== "object") {
    return true;
  }
  const exp = sheet.expedition_state;
  const curQ = Number(exp.current_q ?? 0);
  const curR = Number(exp.current_r ?? 0);
  if (Array.isArray(exp.hexes)) {
    const currentHex = exp.hexes.find(
      (h) => h && Number(h.q) === curQ && Number(h.r) === curR
    );
    if (currentHex) {
      return String(currentHex.poi || "").trim().toLowerCase() === "settlement";
    }
  }
  return curQ === 0 && curR === 0;
}

export function formatItemShotsLabel(item) {
  if (item && item.shots_remaining !== null && item.shots_remaining !== undefined) {
    if (item.max_shots !== null && item.max_shots !== undefined) {
      return `${item.shots_remaining}/${item.max_shots} shots`;
    }
    return `${item.shots_remaining} shots`;
  }
  return "";
}

export function computePendingMilestoneCount(sheet) {
  if (!sheet) return 0;
  if (typeof sheet.pending_milestones === "number") {
    return Math.max(0, sheet.pending_milestones);
  }
  if (Array.isArray(sheet.pending_milestones)) {
    return sheet.pending_milestones.length;
  }
  const xp = Math.max(0, Math.floor(Number(sheet.xp || 0)));
  const earned = [];
  for (const m of BASE_XP_MILESTONES) {
    if (xp >= m) earned.push(m);
  }
  let extraM = 2000000;
  while (xp >= extraM) {
    earned.push(extraM);
    extraM += 1000000;
  }
  const claimedSet = new Set(
    Array.isArray(sheet.xp_milestones_claimed)
      ? sheet.xp_milestones_claimed
          .map((v) => Number(v))
          .filter((v) => Number.isFinite(v) && v > 0)
      : []
  );
  return earned.filter((m) => !claimedSet.has(m)).length;
}

function slugifyItemName(raw) {
  return String(raw || "")
    .trim()
    .toLowerCase()
    .replace(/['’]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

const ITEM_ICON_SLUG_ALIASES = {
  "sheath-piece-metal-armor": "sheath-metal-armor",
  "cured-hide-plant-fiber-armor": "cured-hide-armor",
  "alcohol-fuel-canister": "chemical-energy-cell",
  medi_kit: "medi-kit",
  stim_dose: "stim-dose",
};

const KNOWN_ITEM_ICON_MATCHERS = [
  { pattern: /\bmartian\s+snovi\b|\bregeneration\s+grass\b/i, slug: "martian-snovi" },
  { pattern: /\bsheath\s*\/?\s*(?:piece\s+)?metal\s+armor\b/i, slug: "sheath-metal-armor" },
  { pattern: /\bcured\s+hide\s*\/?\s*(?:plant\s+fiber\s+)?armor\b/i, slug: "cured-hide-armor" },
  { pattern: /\balcohol\s+fuel\s+canister\b/i, slug: "chemical-energy-cell" },
  { pattern: /\bfield\s+antidote\b/i, slug: "field-antidote" },
  { pattern: /\btrail\s+rations?\b/i, slug: "trail-rations" },
  { pattern: /\bammo\s+clip\b/i, slug: "ammo-clip" },
  { pattern: /\bmedi[-_ ]?kit\b/i, slug: "medi-kit" },
  { pattern: /\bstim[-_ ]?dose\b/i, slug: "stim-dose" },
  { pattern: /\bcur[- ]?in\b/i, slug: "cur-in-dose" },
  { pattern: /\banti[- ]?radiation\s+serum\b/i, slug: "anti-radiation-serum" },
  { pattern: /\bchemical\s+energy\s+cell\b/i, slug: "chemical-energy-cell" },
  { pattern: /\bsolar\s+energy\s+cell\b/i, slug: "solar-energy-cell" },
  { pattern: /\bhydrogen\s+energy\s+cell\b/i, slug: "hydrogen-energy-cell" },
  { pattern: /\batomic\s+energy\s+cell\b/i, slug: "atomic-energy-cell" },
];

function canonicalizeItemIconSlug(rawSlug) {
  const clean = String(rawSlug || "").trim().toLowerCase();
  if (!clean) return "";
  return ITEM_ICON_SLUG_ALIASES[clean] || clean;
}

function matchKnownItemIconSlug(rawName) {
  const text = String(rawName || "").trim();
  if (!text) return null;
  for (const entry of KNOWN_ITEM_ICON_MATCHERS) {
    if (entry.pattern.test(text)) {
      return entry.slug;
    }
  }
  return null;
}

function resolveItemIconUrl(nameOrItem) {
  if (!nameOrItem) return null;
  if (typeof nameOrItem === "object") {
    if (nameOrItem.image_url) return nameOrItem.image_url;
    if (isUnidentifiedRelicName(nameOrItem.name)) return MYSTERY_ICON_URL;
    if (nameOrItem.id) {
      return `/assets/images/items/${canonicalizeItemIconSlug(nameOrItem.id)}.webp`;
    }
    if (nameOrItem.catalog_id) {
      return `/assets/images/items/${canonicalizeItemIconSlug(nameOrItem.catalog_id)}.webp`;
    }
    const matchedObjSlug = matchKnownItemIconSlug(nameOrItem.name);
    if (matchedObjSlug) return `/assets/images/items/${matchedObjSlug}.webp`;
    const objName = String(nameOrItem.name || "").trim();
    const slug = canonicalizeItemIconSlug(slugifyItemName(objName));
    if (!slug || slug.length > 48 || objName.includes(" - ")) return null;
    return `/assets/images/items/${slug}.webp`;
  }
  const str = String(nameOrItem).trim();
  if (!str) return null;
  if (isUnidentifiedRelicName(str)) return MYSTERY_ICON_URL;
  const matchedSlug = matchKnownItemIconSlug(str);
  if (matchedSlug) return `/assets/images/items/${matchedSlug}.webp`;
  const slug = canonicalizeItemIconSlug(slugifyItemName(str));
  if (!slug || slug.length > 48 || str.includes(" - ")) return null;
  return `/assets/images/items/${slug}.webp`;
}

/**
 * Returns a resilient icon element (<img> with graceful styled badge fallback on 404).
 * Accepts either a string item name or an item object ({ id, name, image_url }).
 */
export function buildItemIcon(nameOrItem, fallbackKind = "gear", sizeClass = "") {
  const label =
    typeof nameOrItem === "object"
      ? String(nameOrItem?.name || "Item")
      : String(nameOrItem || "Item");
  const kindKey = String(fallbackKind || "gear").trim().toLowerCase();
  const glyph = isUnidentifiedRelicName(label)
    ? FALLBACK_GLYPHS.relic
    : FALLBACK_GLYPHS[kindKey] || FALLBACK_GLYPHS.gear;
  const src = resolveItemIconUrl(nameOrItem);

  const fallbackEl = el(
    "span",
    {
      className: `ui-item-icon-fallback kind-${kindKey}`,
      "aria-hidden": "true",
      hidden: Boolean(src),
    },
    glyph
  );

  const wrapClasses = ["ui-item-icon-wrap"];
  if (sizeClass) wrapClasses.push(sizeClass);

  if (!src) {
    return el("span", { className: wrapClasses.join(" "), title: label }, fallbackEl);
  }

  const imgEl = el("img", {
    className: "ui-item-icon-img",
    src,
    alt: label,
    loading: "lazy",
    onError: () => {
      imgEl.hidden = true;
      fallbackEl.hidden = false;
    },
  });

  return el("span", { className: wrapClasses.join(" "), title: label }, imgEl, fallbackEl);
}

/**
 * Builds an NPC portrait avatar with graceful glyph/initials fallback when PNG art is absent.
 */
export function buildNpcAvatar(npc, className = "haven-npc-avatar") {
  const name = npc?.name || "NPC";
  const src = npc?.portrait_url || null;
  const fallbackText = npc?.glyph || getInitials(name);

  const fallbackEl = el(
    "span",
    {
      className: "haven-npc-avatar-fallback",
      "aria-hidden": "true",
      hidden: Boolean(src),
    },
    fallbackText
  );

  if (!src) {
    return el("div", { className }, fallbackEl);
  }

  const imgEl = el("img", {
    className: "haven-npc-avatar-img",
    src,
    alt: name,
    loading: "lazy",
    onError: () => {
      imgEl.hidden = true;
      fallbackEl.hidden = false;
    },
  });

  return el("div", { className }, imgEl, fallbackEl);
}

/**
 * Builds a circular embossed Cryptic Alliance medallion with graceful glyph fallback.
 * Never constructs a URL from an ID so unillustrated alliances trigger zero 404 requests.
 */
export function buildAllianceMedallion(
  allianceOrId,
  { className = "world-alliance-emblem", fallbackGlyph = "⚑" } = {}
) {
  const isObj = allianceOrId && typeof allianceOrId === "object";
  const label = isObj
    ? String(
        allianceOrId.name ||
          allianceOrId.alliance_label ||
          allianceOrId.id ||
          "Cryptic Alliance"
      )
    : String(allianceOrId || "Cryptic Alliance");
  const rawSrc = isObj ? allianceOrId.emblem_url : null;
  const src =
    typeof rawSrc === "string" && rawSrc.trim().length > 0
      ? rawSrc.trim()
      : null;
  const glyph =
    (isObj && allianceOrId.emblem) || fallbackGlyph || "⚑";

  const fallbackEl = el(
    "span",
    {
      className: "alliance-medallion-fallback",
      "aria-hidden": "true",
      hidden: Boolean(src),
    },
    String(glyph)
  );

  if (!src) {
    return el("span", { className, title: label }, fallbackEl);
  }

  const imgEl = el("img", {
    className: "alliance-medallion-img",
    src,
    alt: label,
    loading: "lazy",
    onError: () => {
      imgEl.hidden = true;
      fallbackEl.hidden = false;
    },
  });

  return el("span", { className, title: label }, imgEl, fallbackEl);
}

export async function copyTextToClipboard(text, triggerBtn = null) {
  const str = String(text ?? "");
  let copied = false;

  if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    try {
      await navigator.clipboard.writeText(str);
      copied = true;
    } catch {
      copied = false;
    }
  }

  if (!copied) {
    try {
      const ta = document.createElement("textarea");
      ta.value = str;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      copied = document.execCommand("copy");
      document.body.removeChild(ta);
    } catch {
      copied = false;
    }
  }

  if (copied && triggerBtn && triggerBtn instanceof HTMLElement) {
    const prevLabel = triggerBtn.dataset.prevCopyLabel || triggerBtn.textContent;
    triggerBtn.dataset.prevCopyLabel = prevLabel;
    triggerBtn.textContent = "Copied ✓";
    triggerBtn.classList.add("is-copied");
    window.setTimeout(() => {
      if (triggerBtn.isConnected) {
        triggerBtn.textContent = prevLabel;
        triggerBtn.classList.remove("is-copied");
      }
    }, 1600);
  }

  return copied;
}

export function renderReturnBreadcrumb(label, targetHash, onReturn = null) {
  const displayLabel = label || "Back";
  const handleClick = (event) => {
    if (typeof onReturn === "function") {
      event.preventDefault();
      onReturn();
      return;
    }
    if (targetHash) {
      event.preventDefault();
      window.location.hash = targetHash.startsWith("#") ? targetHash : `#${targetHash}`;
    }
  };

  return el(
    "nav",
    { className: "return-breadcrumb", "aria-label": "Return navigation" },
    el(
      "button",
      {
        type: "button",
        className: "btn btn-secondary btn-sm return-breadcrumb-btn",
        onClick: handleClick,
      },
      `← ${displayLabel}`
    )
  );
}

export function renderStatusPill(label, variant = "default", onClick = null) {
  const tone = String(variant || "default").trim().toLowerCase();
  const cls = `status-pill is-${tone}`;
  if (typeof onClick === "function") {
    return el(
      "button",
      {
        type: "button",
        className: `${cls} is-interactive`,
        onClick,
      },
      label
    );
  }
  return el("span", { className: cls }, label);
}

export function renderSceneBanner({
  imageUrl = null,
  eyebrow = "",
  title = "",
  subtitle = "",
  badges = [],
  actions = [],
  compact = false,
  tone = "",
} = {}) {
  const classes = ["scene-banner"];
  if (compact) classes.push("is-compact");
  if (tone) classes.push(`tone-${tone}`);

  const bgWrap = imageUrl
    ? el("div", { className: "scene-banner-media", "aria-hidden": "true" })
    : null;

  if (bgWrap && imageUrl) {
    const img = el("img", {
      className: "scene-banner-img",
      src: imageUrl,
      alt: title || "Gamma World scene",
      loading: "eager",
      decoding: "async",
      onError: () => {
        bgWrap.hidden = true;
      },
    });
    bgWrap.append(img);
  }

  const validBadges = (Array.isArray(badges) ? badges : []).filter(Boolean);
  const validActions = (Array.isArray(actions) ? actions : []).filter(Boolean);

  return el(
    "section",
    { className: classes.join(" ") },
    bgWrap,
    el("div", { className: "scene-banner-vignette", "aria-hidden": "true" }),
    el(
      "div",
      { className: "scene-banner-content" },
      el(
        "div",
        { className: "scene-banner-copy" },
        eyebrow ? el("p", { className: "eyebrow" }, eyebrow) : null,
        title ? el("h1", { className: "scene-banner-title" }, title) : null,
        subtitle ? el("p", { className: "scene-banner-subtitle" }, subtitle) : null,
        validBadges.length > 0
          ? el("div", { className: "scene-banner-badges" }, ...validBadges)
          : null
      ),
      validActions.length > 0
        ? el("div", { className: "scene-banner-actions" }, ...validActions)
        : null
    )
  );
}

export function buildActiveGoalTracker({
  character = null,
  haven = null,
  expedition = null,
  activeCombat = null,
  spineStatus = null,
  context = "haven",
  onNavigate = null,
  onAction = null,
} = {}) {
  if (!character) return null;

  const isDefeatPendingSync = Boolean(
    activeCombat &&
      activeCombat.outcome === "defeat" &&
      activeCombat.fromExpedition &&
      !activeCombat.expeditionReturnSynced
  );
  const isVictoryOrRetreatPendingSync = Boolean(
    activeCombat &&
      (activeCombat.outcome === "victory" || activeCombat.outcome === "retreated") &&
      activeCombat.fromExpedition &&
      !activeCombat.expeditionReturnSynced
  );
  const isCombatInProgress = Boolean(
    activeCombat &&
      !activeCombat.outcome &&
      !activeCombat.aftermath &&
      !activeCombat.aftermathClaimed &&
      !activeCombat.expeditionReturnSynced
  );

  const navigateOrAct = (hashTarget, actionKey = null) => {
    if (actionKey && typeof onAction === "function") {
      onAction(actionKey);
      return;
    }
    if (hashTarget) {
      if (typeof onNavigate === "function") {
        onNavigate(hashTarget);
      } else {
        window.location.hash = hashTarget;
      }
    }
  };

  let tone = "ok";
  let label = "";
  let hint = "";
  let ctaLabel = "";
  let ctaHandler = null;

  const activeDelve =
    expedition?.active_delve && expedition.active_delve.status === "in_progress"
      ? expedition.active_delve
      : null;
  const hasActiveCampaign = Boolean(
    character.solo_campaign || haven?.has_active_campaign
  );
  const spine = spineStatus || haven?.spine_status || character?.solo_campaign?.spine || null;
  const spineAct = Math.max(1, Number(spine?.act ?? 1) || 1);
  const spineFragments = Number.isFinite(Number(spine?.fragments_count))
    ? Math.max(0, Number(spine.fragments_count))
    : Array.isArray(spine?.signal_fragments)
      ? spine.signal_fragments.length
      : 0;
  const spineOmega = Boolean(spine?.omega_clearance);
  const spineFinaleCleared = Boolean(spine?.finale_vault_cleared);
  const spineFinaleDone = Boolean(spine?.finale_completed);
  const spineVictorTitle = String(
    spine?.epilogue?.victor_title || spine?.victor_title || "Omega Victor"
  ).trim();

  if (isDefeatPendingSync) {
    tone = "danger";
    label = "Resolve Combat Defeat";
    hint = "Return to defeated combat to stabilize or evacuate to Haven.";
    ctaLabel = "Return to Combat →";
    ctaHandler = () => navigateOrAct("#combat");
  } else if (isCombatInProgress) {
    tone = "gold";
    label = `Combat In Progress · Round ${activeCombat.meleeRound || 1}`;
    hint = `Facing ${activeCombat.creature?.name || "wasteland foe"}.`;
    ctaLabel = "Resume Combat →";
    ctaHandler = () => navigateOrAct("#combat");
  } else if (isVictoryOrRetreatPendingSync) {
    tone = "gold";
    label = "Sync Combat Return";
    hint = "Open combat aftermath to record results back on your sector map.";
    ctaLabel = "Return to Combat →";
    ctaHandler = () => navigateOrAct("#combat");
  } else if (isExplorerFallen(character)) {
    tone = "danger";
    label = "Explorer Fallen";
    hint = "Stabilize at Doc Vex's Med-Bay or evacuate to Haven.";
    ctaLabel = "Open Med-Bay →";
    ctaHandler = () => navigateOrAct("#haven/bays", context === "haven" ? "bays" : null);
  } else if (!hasActiveCampaign && !expedition) {
    tone = "gold";
    label = "Start Your Solo Campaign";
    hint = "Open Haven Outpost's five districts, track Cryptic Alliance standings, and deploy into the 2471 wasteland.";
    ctaLabel = "Start Solo Campaign →";
    ctaHandler = () => navigateOrAct("#haven");
  } else if (activeDelve) {
    tone = "gold";
    const roomNum = Number(activeDelve.current_room_index || 0) + 1;
    const totalRooms = Number(activeDelve.total_rooms || 4);
    label = `Tomb Delve · Room ${roomNum}/${totalRooms}`;
    hint = `Inside ${activeDelve.title || "Ancient Vault"} (${activeDelve.operational_state_label || "Vault"}).`;
    if (context === "haven") {
      ctaLabel = "Return to Tomb →";
      ctaHandler = () => navigateOrAct("#wasteland");
    } else if (context === "expedition") {
      ctaLabel = "Focus Tomb ↓";
      ctaHandler = () => {
        const stage = document.getElementById("vault-delve-stage");
        if (stage && typeof stage.scrollIntoView === "function") {
          stage.scrollIntoView({ behavior: "smooth", block: "start" });
          if (typeof stage.focus === "function") {
            stage.focus({ preventScroll: true });
          }
        }
      };
    }
  } else if (expedition && !expedition.objective_completed) {
    tone = "ok";
    label = `Sector Objective · ${expedition.sector_name || "Frontier Sector"}`;
    const contractsList = Array.isArray(expedition.contracts)
      ? expedition.contracts
      : Array.isArray(haven?.contracts)
        ? haven.contracts
        : [];
    const activeContract = contractsList.find(
      (ct) => ct && ct.accepted && !ct.completed && !ct.claimed
    );
    if (activeContract) {
      const target = Math.max(1, Number(activeContract.target || 1));
      const progress = Math.min(target, Math.max(0, Number(activeContract.progress || 0)));
      hint = `Contract: ${activeContract.title || "Active Job"} (${progress}/${target}).`;
    } else {
      hint = "Locate and delve the sector's Ancient Vault.";
    }
    if (context === "haven") {
      ctaLabel = "Open Sector Map →";
      ctaHandler = () => navigateOrAct("#wasteland");
    } else {
      ctaLabel = "View Contracts";
      ctaHandler = () =>
        navigateOrAct("#haven/cantina", typeof onAction === "function" ? "contracts" : null);
    }
  } else if (expedition && expedition.objective_completed) {
    tone = "gold";
    label = "Vault Objective Secured!";
    hint =
      hasActiveCampaign && spineFinaleCleared && !spineFinaleDone
        ? "Return to Haven (0, 0) to choose the fate of the Apocalypse Core!"
        : "Return to Haven (0, 0) or End Expedition to collect contract payouts.";
    if (context === "expedition") {
      ctaLabel = "Return to Haven →";
      ctaHandler = () => navigateOrAct("#haven");
    } else {
      ctaLabel = "Step Into Sector →";
      ctaHandler = () => navigateOrAct("#wasteland");
    }
  } else if (hasActiveCampaign && spine) {
    if (spineFinaleCleared && !spineFinaleDone) {
      tone = "gold";
      label = "★ Choose the Fate of the Apocalypse Core!";
      hint =
        spine.next_action_hint ||
        "The Apocalypse Core is breached — decide its fate in your Campaign Spine at Haven.";
      ctaLabel = context === "haven" ? "Choose Finale →" : "Return to Haven →";
      ctaHandler = () => navigateOrAct("#haven", context === "haven" ? "spine" : null);
    } else if (spineFinaleDone) {
      tone = "gold";
      label = `Campaign Complete · ${spineVictorTitle} — Free Roam or End Campaign`;
      hint = "Your permanent Victor Title stays on your explorer even if you start a new campaign.";
      ctaLabel = context === "haven" ? "View Epilogue →" : "Open Haven →";
      ctaHandler = () => navigateOrAct("#haven", context === "haven" ? "spine" : null);
    } else if (spineAct === 4 && spineOmega && !spineFinaleDone) {
      tone = "gold";
      label = "Act IV: Deploy to Starport Omega Deadzone & breach the Apocalypse Core";
      hint =
        spine.next_action_hint ||
        "Starport Omega clearance is forged — launch the final assault from Haven Gate.";
      ctaLabel = "Open Deploy Gate →";
      ctaHandler = () => navigateOrAct("#haven/gate", context === "haven" ? "gate" : null);
    } else if (spineAct === 3 && !spineOmega) {
      tone = "gold";
      label = "Act III: Forge Starport Omega Clearance at Haven";
      hint =
        spine.next_action_hint ||
        "Pick a Convergence path inside your Campaign Spine drawer to unlock Act IV.";
      ctaLabel = context === "haven" ? "Open Spine →" : "Open Haven →";
      ctaHandler = () => navigateOrAct("#haven", context === "haven" ? "spine" : null);
    } else if (spineAct === 2 && spineFragments >= 3) {
      tone = "gold";
      label = "Act II: Decrypt the 2322 Signal at Haven";
      hint =
        spine.next_action_hint ||
        "All 3 Signal Fragments are ready — decrypt them inside your Campaign Spine drawer.";
      ctaLabel = context === "haven" ? "Decrypt Signal →" : "Return to Haven →";
      ctaHandler = () => navigateOrAct("#haven", context === "haven" ? "spine" : null);
    } else if (spineAct === 2) {
      const remaining = Math.max(1, 3 - spineFragments);
      tone = "ok";
      label = `Act II: Recover ${remaining} more Signal Fragment(s) from distinct Sector Vaults`;
      hint =
        spine.next_action_hint ||
        "Breach unrecovered sector vaults to assemble the 2322 transmission.";
      ctaLabel = "Open Deploy Gate →";
      ctaHandler = () => navigateOrAct("#haven/gate", context === "haven" ? "gate" : null);
    } else {
      tone = "ok";
      label = "Act I: Breach a Vault & build 1 Haven Upgrade";
      hint =
        spine.next_action_hint ||
        "Deploy from Haven Gate to breach your first Vault and upgrade an Outpost facility.";
      ctaLabel = "Open Deploy Gate →";
      ctaHandler = () => navigateOrAct("#haven/gate", context === "haven" ? "gate" : null);
    }
  } else {
    const pendingXp = Math.max(
      Number(haven?.readiness?.pending_milestones || 0),
      computePendingMilestoneCount(character)
    );
    const unclaimedContracts = (Array.isArray(haven?.contracts) ? haven.contracts : []).filter(
      (ct) => ct && ct.completed && !ct.claimed
    );
    const relicCount = Math.max(
      Number(haven?.readiness?.unidentified_relics || 0),
      (Array.isArray(haven?.unidentified_relics) ? haven.unidentified_relics : []).reduce(
        (sum, r) => sum + Number(r?.quantity || 1),
        0
      ),
      countUnidentifiedRelics(character.inventory)
    );

    if (pendingXp > 0) {
      tone = "gold";
      label = "★ 1978 XP Milestone Ready";
      hint = `${pendingXp} bonus roll${pendingXp === 1 ? "" : "s"} waiting on your Explorer Sheet.`;
      ctaLabel = "Roll XP Bonus →";
      ctaHandler = () => navigateOrAct("#explorer/sheet");
    } else if (unclaimedContracts.length > 0) {
      tone = "gold";
      label = `⚑ ${unclaimedContracts.length} Completed Contract${unclaimedContracts.length === 1 ? "" : "s"} Ready`;
      hint = "Collect your contract Domars and XP payout in the Cantina.";
      ctaLabel = "Claim Payout →";
      ctaHandler = () => navigateOrAct("#haven/cantina", context === "haven" ? "cantina" : null);
    } else if (relicCount > 0) {
      tone = "gold";
      label = "❖ Unidentified Relics Ready";
      hint = `${relicCount} relic${relicCount === 1 ? "" : "s"} ready for Shaman Orla's Examination Bench.`;
      ctaLabel = "Open Bench →";
      ctaHandler = () => navigateOrAct("#haven/bench", context === "haven" ? "bench" : null);
    } else {
      tone = "ok";
      label = "Ready to Deploy";
      hint = "Check your loadout, restock supplies, and pick a sector at the Deploy Gate.";
      ctaLabel = "Open Deploy Gate →";
      ctaHandler = () => navigateOrAct("#haven/gate", context === "haven" ? "gate" : null);
    }
  }

  return el(
    "section",
    {
      className: `active-goal-bar is-${tone}`,
      "aria-label": "Active Objective",
    },
    el(
      "div",
      { className: "active-goal-bar-main" },
      el("span", { className: "active-goal-bar-dot", "aria-hidden": "true" }),
      el(
        "div",
        { className: "active-goal-bar-copy" },
        el("strong", { className: "active-goal-bar-label" }, label),
        hint ? el("span", { className: "active-goal-bar-hint" }, hint) : null
      )
    ),
    ctaLabel && ctaHandler
      ? el(
          "button",
          {
            type: "button",
            className: `btn btn-sm active-goal-bar-cta ${tone === "danger" ? "btn-danger" : tone === "gold" ? "btn-primary" : "btn-secondary"}`,
            onClick: ctaHandler,
          },
          ctaLabel
        )
      : null
  );
}

let toastIdSeq = 0;

function ensureToastRegion() {
  let region = document.getElementById("toast-region");
  if (!region) {
    region = el("div", {
      id: "toast-region",
      className: "toast-region",
      "aria-live": "polite",
      "aria-atomic": "false",
    });
    document.body.append(region);
  }
  return region;
}

/**
 * Non-blocking atmospheric toast notification at bottom-right.
 */
export function showToast(message, variant = "gold", durationMs = 3600) {
  const text = String(message || "").trim();
  if (!text) return null;

  const region = ensureToastRegion();
  const tone = String(variant || "gold").trim().toLowerCase();
  const toastId = `toast-${++toastIdSeq}`;

  let dismissed = false;
  const dismiss = () => {
    if (dismissed) return;
    dismissed = true;
    toastEl.classList.add("is-leaving");
    window.setTimeout(() => {
      if (toastEl.isConnected) {
        toastEl.remove();
      }
    }, 220);
  };

  const toastEl = el(
    "div",
    {
      id: toastId,
      className: `toast-item is-${tone}`,
      role: tone === "danger" ? "alert" : "status",
      onClick: dismiss,
      title: "Click to dismiss",
    },
    el("span", { className: "toast-message" }, text),
    el(
      "button",
      {
        type: "button",
        className: "toast-close",
        "aria-label": "Dismiss notification",
        onClick: (e) => {
          e.stopPropagation();
          dismiss();
        },
      },
      "×"
    )
  );

  // Keep toast stack clean (max 4 visible at once)
  while (region.children.length >= 4) {
    region.firstChild.remove();
  }

  region.append(toastEl);

  if (durationMs > 0) {
    window.setTimeout(dismiss, durationMs);
  }

  return toastEl;
}
