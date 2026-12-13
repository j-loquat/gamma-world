/**
 * Gamma World v2 — Characters Module (Generator + Roster & Playable Sheets + Dual-Mode AI).
 * Strictly uses safe DOM creation (el) — never innerHTML.
 */

const CHARACTER_TYPES = ["Pure Strain Human", "Humanoid", "Mutated Animal"];

let cachedOutfitter = null;
let cachedArtifactNames = null;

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

const REPAIRABLE_CONDITIONS = new Set(["Obviously Broken", "Poor", "Fair", "Good"]);

const COMPANION_TIER_META = [
  {
    id: "utility",
    label: "Field Utility",
    hint: "AC 3 · Claw & Vibrosaw",
    imageUrl: "/assets/images/robots/companion-utility.webp",
  },
  {
    id: "medical_recon",
    label: "Medical & Recon",
    hint: "AC 3 · 1d6 Patch & Sensors",
    imageUrl: "/assets/images/robots/companion-medical-recon.webp",
  },
  {
    id: "security",
    label: "Security Escort",
    hint: "AC 2 · Energy Screen & Laser",
    imageUrl: "/assets/images/robots/companion-security.webp",
  },
];

function resolveCompanionImageUrl(comp) {
  if (
    comp &&
    comp.image_url &&
    comp.image_url !== "/assets/images/ui/web/workshop-hero.webp"
  ) {
    return comp.image_url;
  }
  const tier = String(comp?.tier || "").trim().toLowerCase();
  const match = COMPANION_TIER_META.find((t) => t.id === tier);
  if (match) return match.imageUrl;
  const text = `${comp?.classification || ""} ${comp?.chassis_type || ""} ${comp?.name || ""}`.toLowerCase();
  if (text.includes("security") || text.includes("military") || text.includes("escort")) {
    return "/assets/images/robots/companion-security.webp";
  }
  if (text.includes("med") || text.includes("recon") || text.includes("ecology")) {
    return "/assets/images/robots/companion-medical-recon.webp";
  }
  return "/assets/images/robots/companion-utility.webp";
}

const BASE_XP_MILESTONES = [
  3000, 6000, 12000, 25000, 50000, 100000, 200000, 500000, 1000000,
];

function formatXpNumber(value) {
  return Math.max(0, Math.floor(Number(value || 0))).toLocaleString("en-US");
}

function computeLocalExperienceStatus(sheet) {
  const xp = Math.max(0, Math.floor(Number(sheet?.xp || 0)));
  const earned = [];
  for (const m of BASE_XP_MILESTONES) {
    if (xp >= m) {
      earned.push(m);
    }
  }
  let extraM = 2000000;
  while (xp >= extraM) {
    earned.push(extraM);
    extraM += 1000000;
  }

  const rawClaimed = Array.isArray(sheet?.xp_milestones_claimed)
    ? sheet.xp_milestones_claimed
        .map((v) => Number(v))
        .filter((v) => Number.isFinite(v) && v > 0)
    : [];
  const claimedSet = new Set(rawClaimed);
  const claimed = Array.from(claimedSet).sort((a, b) => a - b);
  const pending = earned.filter((m) => !claimedSet.has(m));

  let prevMilestone = 0;
  let nextMilestone = BASE_XP_MILESTONES[0];
  let foundNext = false;
  for (const m of BASE_XP_MILESTONES) {
    if (xp < m) {
      nextMilestone = m;
      foundNext = true;
      break;
    }
    prevMilestone = m;
  }
  if (!foundNext) {
    const extraSteps = Math.floor((xp - 1000000) / 1000000);
    prevMilestone = 1000000 + extraSteps * 1000000;
    nextMilestone = prevMilestone + 1000000;
  }

  const span = Math.max(1, nextMilestone - prevMilestone);
  const progressPct = Math.max(
    0,
    Math.min(100, Math.round(((xp - prevMilestone) / span) * 100))
  );
  const xpToNext = Math.max(0, nextMilestone - xp);

  return {
    xp,
    earned_milestones: earned,
    claimed_milestones: claimed,
    pending_milestones: pending,
    pending_count: pending.length,
    prev_milestone: prevMilestone,
    next_milestone: nextMilestone,
    xp_to_next: xpToNext,
    progress_pct: progressPct,
    xp_to_hit_bonus: Math.max(0, Number(sheet?.xp_to_hit_bonus || 0)),
    xp_non_energy_dmg_per_die: Math.max(0, Number(sheet?.xp_non_energy_dmg_per_die || 0)),
    bonus_history: Array.isArray(sheet?.xp_bonus_history) ? sheet.xp_bonus_history : [],
  };
}

function conditionFromPercent(pct) {
  if (pct <= 0) return "Obviously Broken";
  if (pct <= 20) return "Poor";
  if (pct <= 40) return "Fair";
  if (pct <= 60) return "Good";
  if (pct <= 80) return "Excellent";
  return "Perfect";
}

function parseConditionFromNotes(notes) {
  if (!notes || typeof notes !== "string") return null;
  const labelMatch = notes.match(/\b(obviously\s+broken|poor|fair|good|excellent|perfect)\b/i);
  const pctMatch = notes.match(/(?:\(\s*(\d{1,3})\s*%\s*(?:works)?\s*\)|\b(\d{1,3})\s*%\s*works\b)/i);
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

function isUnidentifiedRelicName(name) {
  return String(name || "").trim().toLowerCase().startsWith("unidentified ancient relic");
}

function clearanceBadgeMeta(status) {
  const norm = String(status || "").toLowerCase();
  if (norm === "authorized") {
    return { label: "Authorized", className: "badge badge-ok" };
  }
  if (norm === "cautious") {
    return { label: "Cautious", className: "badge badge-gold" };
  }
  if (norm === "hostile") {
    return { label: "Hostile", className: "badge badge-danger" };
  }
  return { label: "Unverified", className: "badge" };
}

const COMPANION_TIER_LABELS = {
  utility: "Field Utility",
  medical_recon: "Medical & Recon",
  security: "Security Escort",
};

const COMPANION_FEATURE_LABELS = {
  sensor_targeting: "Sensor Targeting (+1 Hit)",
  medical_patch: "Medical Patch (1d6)",
  frontline_guard: "Frontline Guard",
  mental_poison_immune: "Mental/Poison Immune",
  energy_screen: "Energy Screen",
};

function getCompanionMaxHp(comp) {
  return Math.max(1, Number(comp?.max_hp ?? comp?.hit_points ?? 1));
}

function getCompanionCurrentHp(comp) {
  if (comp?.current_hp !== undefined && comp?.current_hp !== null) {
    return Math.max(0, Number(comp.current_hp));
  }
  if (comp?.hit_points !== undefined && comp?.hit_points !== null) {
    return Math.max(0, Number(comp.hit_points));
  }
  return getCompanionMaxHp(comp);
}

function getCompanionScreenMaxHp(comp) {
  const rawMax = Number(comp?.energy_screen_max_hp ?? 0);
  const rawCur = Number(comp?.energy_screen_hp ?? 0);
  return Math.max(0, rawMax || rawCur);
}

function getCompanionScreenHp(comp) {
  return Math.max(0, Number(comp?.energy_screen_hp ?? 0));
}

function isCompanionDestroyed(comp) {
  if (!comp) return true;
  return (
    String(comp.status || "active").toLowerCase() === "destroyed" ||
    getCompanionCurrentHp(comp) <= 0
  );
}

function getCompanionDegradationTier(comp) {
  const maxHp = getCompanionMaxHp(comp);
  const curHp = getCompanionCurrentHp(comp);
  if (curHp <= 0 || isCompanionDestroyed(comp)) return 4;
  const threshold = Math.max(
    1,
    Number(comp?.quarter_hp_threshold || Math.floor(maxHp / 4) || 1)
  );
  const lost = Math.max(0, maxHp - curHp);
  return Math.min(3, Math.floor(lost / threshold));
}

function getCompanionFeatureLabels(comp) {
  if (Array.isArray(comp?.feature_labels) && comp.feature_labels.length > 0) {
    return comp.feature_labels.map((lbl) => String(lbl)).filter(Boolean);
  }
  if (Array.isArray(comp?.features) && comp.features.length > 0) {
    return comp.features
      .map((f) => COMPANION_FEATURE_LABELS[f] || String(f).replace(/_/g, " "))
      .filter(Boolean);
  }
  return [];
}

function buildCompanionMeter(el, { label, current, max, variant = "chassis" }) {
  const safeMax = Math.max(1, Number(max || 1));
  const safeCur = Math.max(0, Number(current || 0));
  const pct = Math.max(0, Math.min(100, Math.round((safeCur / safeMax) * 100)));
  let fillTone = "hp-ok";
  if (variant === "screen") {
    fillTone = "is-screen";
  } else if (safeCur <= 0 || pct <= 25) {
    fillTone = "hp-danger";
  } else if (pct <= 50) {
    fillTone = "hp-warn";
  }

  return el(
    "div",
    { className: "companion-meter-block" },
    el(
      "div",
      { className: "companion-meter-head" },
      el("span", { className: "companion-meter-label" }, label),
      el("strong", { className: `companion-meter-val ${fillTone}` }, `${safeCur} / ${safeMax} HP`)
    ),
    el(
      "div",
      {
        className: "companion-hp-track",
        role: "progressbar",
        "aria-label": label,
        "aria-valuenow": String(safeCur),
        "aria-valuemin": "0",
        "aria-valuemax": String(safeMax),
      },
      el("div", {
        className: `companion-hp-fill ${fillTone}`,
        style: `width: ${pct}%;`,
      })
    )
  );
}

const OUTFITTER_CATEGORIES = [
  { key: "primitive_weapons", label: "Primitive Weapons", isArmor: false },
  { key: "primitive_armors", label: "Primitive Armor", isArmor: true },
  { key: "artifact_weapons", label: "Artifact Weapons", isArmor: false },
  { key: "artifact_armors", label: "Artifact Armor", isArmor: true },
];

function fmtSigned(value) {
  const n = Number(value || 0);
  if (n > 0) return `+${n}`;
  return String(n);
}

function buildItemIcon(el, src, alt, className = "item-icon") {
  return el("img", {
    className,
    src,
    alt: alt || "",
    loading: "lazy",
    onError: (event) => {
      event.currentTarget.hidden = true;
    },
  });
}

const MAX_PORTRAIT_CLIENT_BYTES = 8 * 1024 * 1024;
const ALLOWED_PORTRAIT_MIME_TYPES = new Set([
  "image/png",
  "image/jpeg",
  "image/webp",
  "image/gif",
]);

async function copyTextToClipboard(text) {
  if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    await navigator.clipboard.writeText(text);
    return true;
  }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  const ok = document.execCommand("copy");
  document.body.removeChild(ta);
  return ok;
}

async function readTextFromClipboard() {
  if (navigator.clipboard && typeof navigator.clipboard.readText === "function") {
    return await navigator.clipboard.readText();
  }
  return null;
}

async function readImageFileFromClipboard() {
  if (!navigator.clipboard || typeof navigator.clipboard.read !== "function") {
    return null;
  }
  const items = await navigator.clipboard.read();
  for (const item of items) {
    const imgType = item.types.find((t) => ALLOWED_PORTRAIT_MIME_TYPES.has(t) || t.startsWith("image/"));
    if (imgType) {
      const blob = await item.getType(imgType);
      const ext = imgType.split("/")[1] || "png";
      return new File([blob], `pasted-portrait.${ext}`, { type: imgType });
    }
  }
  return null;
}

function createPortraitDropzone({
  el,
  clearEl,
  initialUrl = null,
  altText = "Character portrait",
  inputId = "portrait-file-input",
  pendingDataUrl = null,
  hintText = "Upload, drag & drop, or click here and press Ctrl+V to paste a PNG, JPEG, or WebP portrait (max 8 MB).",
  onChange = () => {},
  onError = () => {},
  quickSaveLabel = null,
  onQuickSave = null,
}) {
  let currentPending = pendingDataUrl || null;
  const previewWrap = el("div", { className: "char-portrait-preview-wrap" });
  const uploadStatus = el("p", { className: "muted char-upload-hint" }, hintText);

  const fileInput = el("input", {
    type: "file",
    accept: "image/png,image/jpeg,image/webp,image/gif",
    className: "sr-only",
    id: inputId,
  });

  const clearBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-chip btn-sm",
      hidden: !currentPending,
      onClick: () => {
        currentPending = null;
        fileInput.value = "";
        onChange(null, null);
        uploadStatus.textContent = hintText;
        renderPreview();
      },
    },
    "Clear Staged"
  );

  const quickSaveBtn =
    quickSaveLabel && typeof onQuickSave === "function"
      ? el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            hidden: !currentPending,
            onClick: async () => {
              if (!currentPending) return;
              quickSaveBtn.disabled = true;
              try {
                await onQuickSave(currentPending);
              } finally {
                quickSaveBtn.disabled = false;
              }
            },
          },
          quickSaveLabel
        )
      : null;

  function renderPreview() {
    clearEl(previewWrap);
    const activeSrc = currentPending || initialUrl;
    if (activeSrc) {
      previewWrap.append(
        el("img", {
          className: "char-sheet-portrait",
          src: activeSrc,
          alt: altText,
        })
      );
    } else {
      previewWrap.append(
        el(
          "div",
          { className: "char-sheet-portrait char-portrait-placeholder" },
          el("span", { className: "muted" }, "No Portrait Yet")
        )
      );
    }
    clearBtn.hidden = !currentPending;
    if (quickSaveBtn) {
      quickSaveBtn.hidden = !currentPending;
    }
  }

  function ingestImageFile(file, sourceLabel = null) {
    if (!file) return;
    const mime = String(file.type || "").toLowerCase();
    const looksLikeImage =
      ALLOWED_PORTRAIT_MIME_TYPES.has(mime) ||
      /\.(png|jpe?g|webp|gif)$/i.test(String(file.name || ""));
    if (!looksLikeImage) {
      const msg = "Portrait must be a PNG, JPEG, WebP, or GIF image.";
      uploadStatus.textContent = msg;
      onError(msg);
      return;
    }
    if (file.size > MAX_PORTRAIT_CLIENT_BYTES) {
      const msg = "Portrait exceeds the 8 MB limit.";
      uploadStatus.textContent = msg;
      onError(msg);
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      currentPending = String(reader.result || "");
      const displayName = sourceLabel || file.name || "pasted image";
      const sizeKb = Math.max(1, Math.round(file.size / 1024));
      uploadStatus.textContent = `Ready to save: ${displayName} (${sizeKb} KB).`;
      renderPreview();
      onChange(currentPending, displayName);
    };
    reader.onerror = () => {
      const msg = "Could not read image file.";
      uploadStatus.textContent = msg;
      onError(msg);
    };
    reader.readAsDataURL(file);
  }

  function handlePasteEvent(event) {
    const dt = event.clipboardData;
    if (!dt) return;
    const items = Array.from(dt.items || []);
    const imgItem = items.find((item) => item.kind === "file" && item.type.startsWith("image/"));
    if (imgItem) {
      event.preventDefault();
      const file = imgItem.getAsFile();
      ingestImageFile(file, "clipboard image");
      return;
    }
    const files = Array.from(dt.files || []);
    const imgFile = files.find((f) => String(f.type || "").startsWith("image/"));
    if (imgFile) {
      event.preventDefault();
      ingestImageFile(imgFile, imgFile.name || "clipboard image");
    }
  }

  async function triggerPasteButton() {
    try {
      const file = await readImageFileFromClipboard();
      if (file) {
        ingestImageFile(file, "clipboard image");
        return;
      }
      dropZone.focus();
      uploadStatus.textContent =
        "No image found via Clipboard API — press Ctrl+V (or Cmd+V) right here to paste a copied image.";
    } catch {
      dropZone.focus();
      uploadStatus.textContent =
        "Clipboard prompt ready — press Ctrl+V (or Cmd+V) right here to paste your copied image.";
    }
  }

  fileInput.addEventListener("change", () => ingestImageFile(fileInput.files?.[0]));

  const pasteImgBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-secondary btn-sm",
      onClick: triggerPasteButton,
    },
    "Paste Image"
  );

  const dropZone = el(
    "div",
    {
      className: "char-portrait-box",
      tabindex: "0",
      "aria-label": "Portrait upload, drag and drop, or paste box",
      onDragover: (e) => {
        e.preventDefault();
        dropZone.classList.add("is-dragover");
      },
      onDragleave: () => dropZone.classList.remove("is-dragover"),
      onDrop: (e) => {
        e.preventDefault();
        dropZone.classList.remove("is-dragover");
        ingestImageFile(e.dataTransfer?.files?.[0]);
      },
      onPaste: handlePasteEvent,
    },
    previewWrap,
    fileInput,
    el(
      "div",
      { className: "char-portrait-controls" },
      el(
        "label",
        { for: inputId, className: "btn btn-secondary btn-sm char-upload-btn" },
        "Upload Image"
      ),
      pasteImgBtn,
      clearBtn,
      quickSaveBtn
    ),
    uploadStatus
  );

  renderPreview();
  return {
    el: dropZone,
    triggerPaste: triggerPasteButton,
    ingestFile: ingestImageFile,
    getPendingDataUrl: () => currentPending,
    resetPending: () => {
      currentPending = null;
      fileInput.value = "";
      uploadStatus.textContent = hintText;
      renderPreview();
    },
  };
}

function renderAttributesAndModifiers(el, attributes, modifiers) {
  const statPairs = [
    ["MS", "Mental Strength", attributes.mental_strength],
    ["IN", "Intelligence", attributes.intelligence],
    ["DX", "Dexterity", attributes.dexterity],
    ["CH", "Charisma", attributes.charisma],
    ["CN", "Constitution", attributes.constitution],
    ["PS", "Physical Strength", attributes.physical_strength],
  ];

  const statGrid = el(
    "div",
    { className: "char-stat-grid" },
    ...statPairs.map(([abbr, label, val]) =>
      el(
        "div",
        { className: "char-stat-box", title: label },
        el("span", { className: "char-stat-abbr" }, abbr),
        el("strong", { className: "char-stat-val" }, String(val)),
        el("span", { className: "char-stat-label" }, label)
      )
    )
  );

  const modItems = [
    ["IN Artifact Roll", fmtSigned(modifiers.in_artifact_mod)],
    ["DX To-Hit", fmtSigned(modifiers.dx_to_hit_mod)],
    ["PS Damage", fmtSigned(modifiers.ps_damage_mod)],
    ["CH Reaction", fmtSigned(modifiers.ch_reaction_mod)],
    ["Max Followers", String(modifiers.ch_max_followers)],
    ["Follower Morale", fmtSigned(modifiers.ch_morale_mod)],
  ];

  const modRow = el(
    "div",
    { className: "char-mod-grid" },
    ...modItems.map(([label, val]) =>
      el(
        "div",
        { className: "char-mod-pill" },
        el("span", { className: "char-mod-label" }, label),
        el("strong", { className: "char-mod-val" }, val)
      )
    )
  );

  const wrapper = el("div", { className: "char-stats-section" }, statGrid, modRow);
  if (modifiers.psh_robot_recognition) {
    wrapper.append(
      el(
        "p",
        { className: "char-psh-note" },
        el("span", { className: "badge badge-gold" }, "PSH Privilege"),
        " Recognized by Ancient robots and automated security installations."
      )
    );
  }
  return wrapper;
}

function renderMutationsList(el, title, mutations) {
  const list = el("ul", { className: "char-mutation-list" });
  if (!mutations || mutations.length === 0) {
    list.append(el("li", { className: "muted" }, "None"));
  } else {
    for (const mut of mutations) {
      list.append(
        el(
          "li",
          { className: "char-mutation-item" },
          el(
            "div",
            { className: "char-mutation-head" },
            el("strong", {}, mut.name),
            mut.is_defect
              ? el("span", { className: "badge badge-danger" }, "Defect")
              : el("span", { className: "badge badge-ok" }, "Mutation")
          ),
          el("p", { className: "muted char-mutation-desc" }, mut.description || "")
        )
      );
    }
  }
  return el("div", { className: "char-mutation-col" }, el("h3", {}, title), list);
}

function renderGenerationLog(el, lines) {
  if (!lines || lines.length === 0) {
    return null;
  }
  const ul = el(
    "ul",
    { className: "char-log-list" },
    ...lines.map((line) => el("li", {}, line))
  );
  return el(
    "details",
    { className: "char-log-drawer" },
    el("summary", {}, `Generation Log (${lines.length} steps)`),
    ul
  );
}

function hasInventoryItem(inventory, targetName) {
  const norm = String(targetName || "").trim().toLowerCase();
  if (!norm || !Array.isArray(inventory)) {
    return false;
  }
  return inventory.some(
    (item) =>
      item &&
      String(item.name || "").trim().toLowerCase() === norm &&
      Number(item.quantity ?? 0) > 0
  );
}

function hasMediKit(inventory) {
  return (
    hasInventoryItem(inventory, "Medi-Kit") ||
    hasInventoryItem(inventory, "Medikit") ||
    hasInventoryItem(inventory, "Medical Kit")
  );
}

function isSheetFallen(charData) {
  if (!charData) return false;
  if (Number(charData?.current_hp ?? 0) <= 0) {
    return true;
  }
  const hazards = Array.isArray(charData?.active_hazards)
    ? charData.active_hazards
    : [];
  return hazards.some(
    (h) =>
      h &&
      (Boolean(h.fatal) ||
        Boolean(h.lethal_expired) ||
        h.note === "radiation_fatal")
  );
}

function formatSurvivalBanner(res, fallback = "Survival action completed.") {
  const flavor = typeof res?.flavor_line === "string" ? res.flavor_line.trim() : "";
  const summary = typeof res?.summary === "string" ? res.summary.trim() : "";
  if (flavor && summary && flavor !== summary) {
    return `${flavor} — ${summary}`;
  }
  return flavor || summary || fallback;
}

function renderCampaignJournal(el, entries) {
  const list = Array.isArray(entries) ? entries : [];
  const ordered = [...list];

  const headerRow = el(
    "div",
    { className: "survival-actions", style: "margin: 10px 0 12px; justify-content: space-between; align-items: center;" },
    el(
      "span",
      { className: "muted", style: "font-size: 0.85rem;" },
      list.length > 0
        ? `Showing ${list.length} wasteland chronicle entr${list.length === 1 ? "y" : "ies"} (most recent first).`
        : "No wasteland expedition entries logged yet."
    ),
    el(
      "a",
      {
        href: "#expedition",
        className: "btn btn-primary btn-sm",
        style: "text-decoration: none;",
      },
      "Continue Wasteland Expedition"
    )
  );

  const entryCards = ordered.map((entry) => {
    const badges = [];
    if (entry.day !== undefined && entry.day !== null) {
      badges.push(el("span", { className: "badge badge-gold" }, `Day ${entry.day}`));
    }
    const watchText =
      entry.watch_label ||
      (entry.watch !== undefined && entry.watch !== null ? `Watch ${entry.watch}` : "");
    if (watchText) {
      badges.push(el("span", { className: "badge" }, String(watchText)));
    }
    if (entry.hex_coord) {
      badges.push(el("span", { className: "badge" }, `Hex ${entry.hex_coord}`));
    }
    if (entry.terrain) {
      badges.push(el("span", { className: "badge" }, String(entry.terrain)));
    }
    if (entry.event_type) {
      badges.push(
        el(
          "span",
          { className: "badge badge-ok" },
          String(entry.event_type).replace(/_/g, " ")
        )
      );
    }

    const mechanicsText =
      typeof entry.mechanics === "string"
        ? entry.mechanics.trim()
        : entry.mechanics && typeof entry.mechanics === "object"
          ? Object.entries(entry.mechanics)
              .map(([k, v]) => `${k.replace(/_/g, " ")}: ${v}`)
              .join(" · ")
          : "";

    return el(
      "div",
      { className: "char-slot-card" },
      el(
        "div",
        { className: "char-mutation-head", style: "margin-bottom: 6px; flex-wrap: wrap; gap: 6px;" },
        el("strong", {}, entry.title || "Expedition Entry"),
        badges.length > 0 ? el("div", { className: "card-meta" }, ...badges) : null
      ),
      entry.flavor ? el("p", { className: "char-mutation-desc", style: "margin: 0 0 4px;" }, entry.flavor) : null,
      mechanicsText
        ? el("p", { className: "muted char-mutation-desc", style: "margin: 0; font-size: 0.82rem;" }, mechanicsText)
        : null
    );
  });

  const listEl =
    entryCards.length > 0
      ? el("div", { className: "char-slot-list" }, ...entryCards)
      : el(
          "p",
          { className: "muted", style: "margin: 4px 0 0;" },
          "Launch a Wasteland Expedition to explore hexes, survive hazards, and record your journey."
        );

  return el(
    "details",
    { className: "char-log-drawer" },
    el("summary", {}, `Campaign Journal (${list.length})`),
    headerRow,
    listEl
  );
}

export const charactersModule = {
  title: "Characters",

  async mount(container, ctx) {
    const { el, clearEl, apiJson } = ctx;

    const state = {
      activeTab: "roster", // "generator" | "roster"
      roster: [],
      searchQuery: "",
      typeFilter: "",
      selectedSheet: null,
      // Generator state
      genStatus: "idle", // "idle" | "pending_choices" | "complete"
      genIntermediate: null,
      genCharacter: null,
      genPortraitB64: null,
      selectablePhysical: [],
      selectableMental: [],
      selectablePhysicalDefects: [],
      selectableMentalDefects: [],
      slotSelections: {},
      outfitterOpen: false,
      outfitterCategory: "primitive_weapons",
      xpBonusNotice: null, // { charId, bonus }
      statusBanner: "",
      errorBanner: "",
    };

    const hero = el(
      "section",
      { className: "module-hero" },
      el("p", { className: "eyebrow" }, "Gamma World · First Edition Characters"),
      el("h1", {}, "Mutants & Pure Strain Humans"),
      el(
        "p",
        { className: "module-intro" },
        "Roll Gamma World 1st Edition characters with derived modifiers, manage playable sheets, and craft backstories or portraits."
      )
    );

    const tabBar = el("div", { className: "subtab-bar", role: "tablist" });
    const tabRosterBtn = el(
      "button",
      {
        type: "button",
        role: "tab",
        className: "btn subtab-btn",
        onClick: () => {
          state.activeTab = "roster";
          state.statusBanner = "";
          state.errorBanner = "";
          renderBody();
        },
      },
      "Roster & Play Sheets"
    );
    const tabGenBtn = el(
      "button",
      {
        type: "button",
        role: "tab",
        className: "btn subtab-btn",
        onClick: () => {
          state.activeTab = "generator";
          state.statusBanner = "";
          state.errorBanner = "";
          renderBody();
        },
      },
      "Character Generator"
    );
    tabBar.append(tabRosterBtn, tabGenBtn);

    const bodyHost = el("div", { className: "characters-body" });
    container.append(hero, tabBar, bodyHost);

    async function loadRoster() {
      const params = new URLSearchParams();
      if (state.searchQuery.trim()) params.set("q", state.searchQuery.trim());
      if (state.typeFilter) params.set("type", state.typeFilter);
      const qs = params.toString() ? `?${params.toString()}` : "";
      state.roster = await apiJson(`/api/characters${qs}`);
    }

    async function syncGlobalRoster(updatedId = null) {
      if (ctx.refreshRoster) {
        await ctx.refreshRoster();
      }
      if (updatedId && ctx.getActiveCharacter?.()?.id === updatedId && ctx.setActiveCharacter) {
        await ctx.setActiveCharacter(updatedId);
      }
    }

    async function openCharacterSheet(charId) {
      state.errorBanner = "";
      state.statusBanner = "";
      state.xpBonusNotice = null;
      try {
        state.selectedSheet = await apiJson(`/api/characters/${encodeURIComponent(charId)}`);
        state.activeTab = "roster";
        renderBody();
      } catch (err) {
        state.errorBanner = err.message;
        renderBody();
      }
    }

    function updateTabAria() {
      tabRosterBtn.setAttribute("aria-selected", String(state.activeTab === "roster"));
      tabGenBtn.setAttribute("aria-selected", String(state.activeTab === "generator"));
      tabRosterBtn.className =
        state.activeTab === "roster" ? "btn btn-primary subtab-btn" : "btn btn-secondary subtab-btn";
      tabGenBtn.className =
        state.activeTab === "generator" ? "btn btn-primary subtab-btn" : "btn btn-secondary subtab-btn";
    }

    function renderBanners(target) {
      if (state.errorBanner) {
        target.append(el("div", { className: "char-banner char-banner-error", role: "alert" }, state.errorBanner));
      }
      if (state.statusBanner) {
        target.append(el("div", { className: "char-banner char-banner-ok", role: "status" }, state.statusBanner));
      }
    }

    /* ---------------- GENERATOR TAB ---------------- */

    function renderGeneratorTab(target) {
      renderBanners(target);

      const nameInput = el("input", {
        type: "text",
        id: "gen-name",
        placeholder: "e.g. Zora the Scavenger",
        value: state.genCharacter?.name || state.genIntermediate?.name || "",
      });

      const selectedType =
        state.genCharacter?.character_type ||
        state.genIntermediate?.character_type ||
        "Humanoid";
      const typeSelect = el(
        "select",
        { id: "gen-type" },
        ...CHARACTER_TYPES.map((t) =>
          el("option", { value: t, selected: t === selectedType }, t)
        )
      );

      const speciesInput = el("input", {
        type: "text",
        id: "gen-species",
        placeholder: "e.g. Wolf, Raccoon, Bear, Hawk",
        value:
          state.genCharacter?.base_animal ||
          state.genIntermediate?.base_animal ||
          "",
      });
      const speciesField = el(
        "div",
        { className: "char-field", hidden: selectedType !== "Mutated Animal" },
        el("label", { for: "gen-species" }, "Base Animal Species"),
        speciesInput
      );

      const attrSelect = el(
        "select",
        { id: "gen-attr-method" },
        el("option", { value: "4d6_drop_lowest", selected: true }, "Heroic (4d6 drop lowest)"),
        el("option", { value: "3d6" }, "Classic 1E (3d6)")
      );

      const mutSelect = el(
        "select",
        { id: "gen-mut-method" },
        el("option", { value: "method_1", selected: true }, "Method 1: Random d100 Tables"),
        el("option", { value: "method_2" }, "Method 2: Player Choice + Referee Defects")
      );

      const chooseDefectsCheckbox = el("input", {
        type: "checkbox",
        id: "gen-choose-defects",
      });
      const chooseDefectsField = el(
        "label",
        { className: "char-checkbox-row", hidden: true },
        chooseDefectsCheckbox,
        " Pick Method 2 defects manually (Referee / Player choice)"
      );

      function syncFormVisibility() {
        const isAnimal = typeSelect.value === "Mutated Animal";
        const isPSH = typeSelect.value === "Pure Strain Human";
        speciesField.hidden = !isAnimal;
        mutSelect.disabled = isPSH;
        chooseDefectsField.hidden = isPSH || mutSelect.value !== "method_2";
      }

      typeSelect.addEventListener("change", syncFormVisibility);
      mutSelect.addEventListener("change", syncFormVisibility);
      syncFormVisibility();

      const rollBtn = el(
        "button",
        { type: "submit", className: "btn btn-primary" },
        "Roll Character"
      );

      const form = el(
        "form",
        {
          className: "panel char-gen-form",
          onSubmit: async (event) => {
            event.preventDefault();
            state.errorBanner = "";
            state.statusBanner = "";
            rollBtn.disabled = true;
            try {
              const payload = {
                name: nameInput.value.trim(),
                character_type: typeSelect.value,
                base_animal_species:
                  typeSelect.value === "Mutated Animal" ? speciesInput.value.trim() || null : null,
                attribute_method: attrSelect.value,
                mutation_method: mutSelect.value,
                choose_defects: Boolean(chooseDefectsCheckbox.checked),
              };
              const res = await apiJson("/api/characters/generate", {
                method: "POST",
                body: JSON.stringify(payload),
              });
              state.genStatus = res.status;
              state.genCharacter = res.character || null;
              state.genPortraitB64 = null;
              state.genIntermediate = res.intermediate || null;
              state.selectablePhysical = res.selectable_physical || [];
              state.selectableMental = res.selectable_mental || [];
              state.selectablePhysicalDefects = res.selectable_physical_defects || [];
              state.selectableMentalDefects = res.selectable_mental_defects || [];
              state.slotSelections = {};
              renderBody();
            } catch (err) {
              state.errorBanner = err.message;
              renderBody();
            } finally {
              rollBtn.disabled = false;
            }
          },
        },
        el("h2", {}, "1E Character Generator"),
        el(
          "div",
          { className: "char-form-grid" },
          el(
            "div",
            { className: "char-field" },
            el("label", { for: "gen-name" }, "Character Name"),
            nameInput
          ),
          el(
            "div",
            { className: "char-field" },
            el("label", { for: "gen-type" }, "Character Type"),
            typeSelect
          ),
          speciesField,
          el(
            "div",
            { className: "char-field" },
            el("label", { for: "gen-attr-method" }, "Attribute Roll Mode"),
            attrSelect
          ),
          el(
            "div",
            { className: "char-field" },
            el("label", { for: "gen-mut-method" }, "Mutation Generation"),
            mutSelect
          )
        ),
        chooseDefectsField,
        el("div", { className: "char-form-actions" }, rollBtn)
      );

      target.append(form);

      if (state.genStatus === "pending_choices" && state.genIntermediate) {
        const inter = state.genIntermediate;
        const previewPanel = el("section", { className: "panel char-gen-result" });
        previewPanel.append(
          el(
            "div",
            { className: "char-sheet-header" },
            el(
              "div",
              {},
              el("h2", {}, inter.name || "Unnamed Mutant"),
              el(
                "p",
                { className: "muted" },
                `${inter.character_type}${inter.base_animal_species ? ` (${inter.base_animal_species})` : ""} · Max HP ${inter.max_hp} · Starting Domars ${inter.domars}`
              )
            )
          ),
          renderAttributesAndModifiers(el, inter.attributes, inter.modifiers),
          el("h3", {}, "Resolve Mutation Slots")
        );

        const slotList = el("div", { className: "char-slot-list" });
        const assignedByCat = {
          physical: new Set(
            inter.mutation_slots
              .filter((s) => s.category === "physical" && s.assigned_mutation)
              .map((s) => s.assigned_mutation.name)
          ),
          mental: new Set(
            inter.mutation_slots
              .filter((s) => s.category === "mental" && s.assigned_mutation)
              .map((s) => s.assigned_mutation.name)
          ),
        };

        for (const slot of inter.mutation_slots) {
          const slotCard = el("div", { className: "char-slot-card" });
          const headerText = `${slot.category === "physical" ? "Physical" : "Mental"} Slot ${slot.slot_index}`;

          if (!slot.is_choice_required && slot.assigned_mutation) {
            slotCard.append(
              el(
                "div",
                { className: "char-mutation-head" },
                el("strong", {}, `${headerText}: ${slot.assigned_mutation.name}`),
                slot.assigned_mutation.is_defect
                  ? el("span", { className: "badge badge-danger" }, "Assigned Defect")
                  : el("span", { className: "badge badge-gold" }, "Rolled")
              ),
              el("p", { className: "muted char-mutation-desc" }, slot.assigned_mutation.description)
            );
          } else {
            const pool =
              slot.category === "physical"
                ? slot.is_defect_slot
                  ? state.selectablePhysicalDefects
                  : state.selectablePhysical
                : slot.is_defect_slot
                  ? state.selectableMentalDefects
                  : state.selectableMental;

            const descEl = el("p", { className: "muted char-mutation-desc" }, "Choose a mutation to inspect its rules.");
            const selectEl = el(
              "select",
              {
                className: "char-slot-select",
                onChange: () => {
                  state.slotSelections[slot.slot_id] = selectEl.value;
                  const match = pool.find((m) => m.name === selectEl.value);
                  descEl.textContent = match ? match.description : "Choose a mutation to inspect its rules.";
                },
              },
              el(
                "option",
                { value: "" },
                slot.is_defect_slot ? "— Select a Defect —" : "— Select a Mutation —"
              ),
              ...pool.map((m) => {
                const alreadyAssigned = assignedByCat[slot.category].has(m.name);
                return el(
                  "option",
                  {
                    value: m.name,
                    disabled: alreadyAssigned,
                    selected: state.slotSelections[slot.slot_id] === m.name,
                  },
                  `${m.number ? `${m.number}. ` : ""}${m.name}${alreadyAssigned ? " (already assigned)" : ""}`
                );
              })
            );

            if (state.slotSelections[slot.slot_id]) {
              const current = pool.find((m) => m.name === state.slotSelections[slot.slot_id]);
              if (current) descEl.textContent = current.description;
            }

            slotCard.append(
              el(
                "div",
                { className: "char-mutation-head" },
                el("strong", {}, headerText),
                slot.is_defect_slot
                  ? el("span", { className: "badge badge-danger" }, "Choose Defect")
                  : el("span", { className: "badge badge-ok" }, "Player Choice")
              ),
              selectEl,
              descEl
            );
          }
          slotList.append(slotCard);
        }

        const finalizeBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            onClick: async () => {
              state.errorBanner = "";
              finalizeBtn.disabled = true;
              try {
                const sheet = await apiJson("/api/characters/finalize", {
                  method: "POST",
                  body: JSON.stringify({
                    intermediate: state.genIntermediate,
                    selections: state.slotSelections,
                  }),
                });
                state.genCharacter = sheet;
                state.genStatus = "complete";
                state.statusBanner = "Mutations finalized. Ready to save to your roster.";
                renderBody();
              } catch (err) {
                state.errorBanner = err.message;
                renderBody();
              } finally {
                finalizeBtn.disabled = false;
              }
            },
          },
          "Finalize Character"
        );

        previewPanel.append(
          slotList,
          el("div", { className: "char-form-actions" }, finalizeBtn),
          renderGenerationLog(el, inter.generation_log)
        );
        target.append(previewPanel);
      }

      if (state.genStatus === "complete" && state.genCharacter) {
        const ch = state.genCharacter;
        const saveNameInput = el("input", {
          type: "text",
          value: ch.name || "",
          placeholder: "Enter character name before saving…",
          onInput: () => {
            ch.name = saveNameInput.value;
          },
        });

        const genPromptBox = el("div", { className: "char-prompt-output", hidden: true });
        const genStudioFeedback = el(
          "p",
          { className: "muted char-ai-feedback", role: "status", "aria-live": "polite" },
          ""
        );

        const genBackstoryTextarea = el(
          "textarea",
          {
            id: "gen-backstory-textarea",
            rows: "6",
            placeholder:
              "Paste the backstory you generated elsewhere, or write your explorer's origin here before saving…",
            onInput: () => {
              ch.backstory = genBackstoryTextarea.value;
            },
          },
          ch.backstory || ""
        );

        async function fetchGenPrompt(kind) {
          genStudioFeedback.textContent = "Building 1E prompt…";
          try {
            const res = await apiJson("/api/characters/prompt", {
              method: "POST",
              body: JSON.stringify({ character: ch, kind }),
            });
            try {
              await copyTextToClipboard(res.prompt);
              genStudioFeedback.textContent = `Copied ${kind} prompt to clipboard! Generate it in your favorite AI tool, then paste the result back below.`;
            } catch {
              genStudioFeedback.textContent = `Generated ${kind} prompt below — select and copy it into your AI tool.`;
            }
            genPromptBox.hidden = false;
            clearEl(genPromptBox);
            genPromptBox.append(
              el("label", {}, `Generated ${kind === "portrait" ? "Portrait Concept" : "Backstory"} Prompt`),
              el("textarea", { rows: "5", readonly: true }, res.prompt)
            );
          } catch (err) {
            genStudioFeedback.textContent = err.message;
          }
        }

        const genPortraitWidget = createPortraitDropzone({
          el,
          clearEl,
          initialUrl: ch.portrait_url || null,
          altText: ch.name || "New character portrait",
          inputId: "gen-portrait-file",
          pendingDataUrl: state.genPortraitB64,
          hintText:
            "Upload, drag & drop, or click this box and press Ctrl+V to paste a PNG, JPEG, or WebP portrait (saved alongside your character).",
          onChange: (dataUrl) => {
            state.genPortraitB64 = dataUrl;
          },
          onError: (msg) => {
            genStudioFeedback.textContent = msg;
          },
        });

        const genStudioSection = el(
          "div",
          { className: "char-gen-studio" },
          el("h3", { style: "margin: 0 0 6px;" }, "Backstory & Portrait Studio"),
          el(
            "p",
            { className: "muted", style: "margin: 0 0 12px; font-size: 0.88rem;" },
            "Copy a tailored 1978 prompt into any AI tool, paste your generated backstory below, and upload, drag, or paste a portrait image before saving."
          ),
          el(
            "div",
            { className: "char-gen-studio-grid" },
            el(
              "div",
              { className: "char-gen-portrait-col" },
              el(
                "div",
                { className: "char-ai-actions", style: "margin-top: 0;" },
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    onClick: () => fetchGenPrompt("portrait"),
                  },
                  "Copy Portrait Prompt"
                )
              ),
              genPortraitWidget.el
            ),
            el(
              "div",
              { className: "char-gen-backstory-col" },
              el(
                "div",
                { className: "char-ai-actions", style: "margin-top: 0;" },
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    onClick: () => fetchGenPrompt("backstory"),
                  },
                  "Copy Backstory Prompt"
                ),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    onClick: async () => {
                      try {
                        const clipText = await readTextFromClipboard();
                        if (clipText && clipText.trim()) {
                          ch.backstory = clipText.trim();
                          genBackstoryTextarea.value = ch.backstory;
                          genStudioFeedback.textContent =
                            "Pasted backstory from clipboard! Copy Portrait Prompt now to include your backstory in the portrait concept.";
                          return;
                        }
                      } catch {
                        // Fall back to direct textarea focus for Ctrl+V
                      }
                      genBackstoryTextarea.focus();
                      genStudioFeedback.textContent =
                        "Backstory box focused — press Ctrl+V (or Cmd+V) to paste your generated text.";
                    },
                  },
                  "Paste Backstory"
                ),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    onClick: async () => {
                      genStudioFeedback.textContent = "Calling Gemini API (BYOK)…";
                      try {
                        const resp = await fetch("/api/characters/ai-backstory", {
                          method: "POST",
                          headers: { "Content-Type": "application/json" },
                          body: JSON.stringify({ character: ch }),
                        });
                        const data = await resp.json();
                        if (resp.ok && data.backstory) {
                          ch.backstory = data.backstory;
                          genBackstoryTextarea.value = data.backstory;
                          genStudioFeedback.textContent = `Generated backstory via ${data.model}.`;
                        } else {
                          genStudioFeedback.textContent =
                            data.detail || "API key not configured — copy the prompt below instead.";
                          if (data.prompt) {
                            genPromptBox.hidden = false;
                            clearEl(genPromptBox);
                            genPromptBox.append(
                              el("label", {}, "Ready-to-Paste Backstory Prompt"),
                              el("textarea", { rows: "5", readonly: true }, data.prompt)
                            );
                          }
                        }
                      } catch (err) {
                        genStudioFeedback.textContent = err.message;
                      }
                    },
                  },
                  "Generate via Gemini API (BYOK)"
                )
              ),
              el(
                "div",
                { className: "char-field" },
                el("label", { for: "gen-backstory-textarea" }, "Character Backstory (Paste or Edit)"),
                genBackstoryTextarea
              ),
              genStudioFeedback,
              genPromptBox
            )
          )
        );

        const saveBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            onClick: async () => {
              state.errorBanner = "";
              saveBtn.disabled = true;
              try {
                const savePayload = { character: ch };
                if (state.genPortraitB64) {
                  savePayload.portrait_base64 = state.genPortraitB64;
                }
                const saved = await apiJson("/api/characters", {
                  method: "POST",
                  body: JSON.stringify(savePayload),
                });
                state.genPortraitB64 = null;
                await loadRoster();
                await syncGlobalRoster(saved.id);
                state.selectedSheet = saved;
                state.activeTab = "roster";
                state.statusBanner = saved.portrait_url
                  ? `Saved "${saved.name}" and portrait to your roster.`
                  : `Saved "${saved.name}" to your roster.`;
                renderBody();
              } catch (err) {
                state.errorBanner = err.message;
                renderBody();
              } finally {
                saveBtn.disabled = false;
              }
            },
          },
          "Save to Roster & Open Sheet"
        );

        const completePanel = el(
          "section",
          { className: "panel char-gen-result" },
          el(
            "div",
            { className: "char-sheet-header" },
            el(
              "div",
              {},
              el("h2", {}, ch.name || "Ready to Save"),
              el(
                "p",
                { className: "muted" },
                `${ch.character_type}${ch.base_animal_species ? ` (${ch.base_animal_species})` : ""} · HP ${ch.max_hp} · AC ${ch.armor_class} · ${ch.domars} Domars`
              )
            ),
            el("div", { className: "char-save-inline" }, saveNameInput, saveBtn)
          ),
          renderAttributesAndModifiers(el, ch.attributes, ch.modifiers),
          el(
            "div",
            { className: "char-mutations-grid" },
            renderMutationsList(el, "Physical Mutations", ch.physical_mutations),
            renderMutationsList(el, "Mental Mutations", ch.mental_mutations)
          ),
          genStudioSection,
          renderGenerationLog(el, ch.generation_log)
        );
        target.append(completePanel);
      }
    }

    /* ---------------- ROSTER & PLAY SHEET TAB ---------------- */

    function renderPlaySheet(target, sheet) {
      const inlineErrorBannerEl = el("div", {
        className: "char-inline-banner-host",
        "aria-live": "polite",
      });

      function renderInlineBanners() {
        clearEl(inlineErrorBannerEl);
        if (state.errorBanner) {
          inlineErrorBannerEl.append(
            el(
              "div",
              { className: "char-banner char-banner-error", role: "alert" },
              state.errorBanner
            )
          );
        }
        if (state.statusBanner) {
          inlineErrorBannerEl.append(
            el(
              "div",
              { className: "char-banner char-banner-ok", role: "status" },
              state.statusBanner
            )
          );
        }
      }

      renderInlineBanners();
      target.append(inlineErrorBannerEl);

      const draft = structuredClone(sheet);
      let pendingPortraitB64 = null;

      function buildDraftPayload() {
        const clampedAc = Math.max(1, Math.min(10, Number(draft.armor_class) || 10));
        draft.armor_class = clampedAc;
        const payload = {
          name: draft.name,
          current_hp: Number(draft.current_hp),
          max_hp: Number(draft.max_hp),
          armor_class: clampedAc,
          xp: Number(draft.xp),
          domars: Number(draft.domars),
          gold: Number(draft.gold),
          stage_id:
            draft.stage_id === "" || draft.stage_id === null
              ? null
              : Number(draft.stage_id),
          inventory: draft.inventory,
          notes: draft.notes,
          backstory: draft.backstory,
        };
        if (pendingPortraitB64) {
          payload.portrait_base64 = pendingPortraitB64;
        }
        return payload;
      }

      function hasUnsavedDraftChanges() {
        if (pendingPortraitB64) {
          return true;
        }
        const scalarKeys = [
          "name",
          "current_hp",
          "max_hp",
          "armor_class",
          "xp",
          "domars",
          "gold",
          "stage_id",
          "notes",
          "backstory",
        ];
        for (const key of scalarKeys) {
          const prevVal = sheet[key] ?? null;
          const nextVal = draft[key] === "" ? null : (draft[key] ?? null);
          if (String(prevVal) !== String(nextVal)) {
            return true;
          }
        }
        return JSON.stringify(sheet.inventory || []) !== JSON.stringify(draft.inventory || []);
      }

      async function flushDraftIfDirty() {
        if (!hasUnsavedDraftChanges()) {
          return sheet;
        }
        const updated = await apiJson(
          `/api/characters/${encodeURIComponent(sheet.id)}`,
          {
            method: "PUT",
            body: JSON.stringify(buildDraftPayload()),
          }
        );
        state.selectedSheet = updated;
        pendingPortraitB64 = null;
        return updated;
      }

      const backBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-secondary",
          onClick: async () => {
            state.selectedSheet = null;
            state.xpBonusNotice = null;
            state.statusBanner = "";
            state.errorBanner = "";
            await loadRoster();
            renderBody();
          },
        },
        "← Back to Roster"
      );

      const saveChangesBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-primary",
          onClick: async () => {
            state.errorBanner = "";
            state.statusBanner = "";
            renderInlineBanners();
            saveChangesBtn.disabled = true;
            try {
              const updated = await apiJson(
                `/api/characters/${encodeURIComponent(sheet.id)}`,
                {
                  method: "PUT",
                  body: JSON.stringify(buildDraftPayload()),
                }
              );
              state.selectedSheet = updated;
              pendingPortraitB64 = null;
              await loadRoster();
              await syncGlobalRoster(updated.id);
              state.statusBanner = "Character sheet saved.";
              renderBody();
            } catch (err) {
              state.errorBanner = err.message;
              state.statusBanner = "";
              renderInlineBanners();
            } finally {
              saveChangesBtn.disabled = false;
            }
          },
        },
        "Save Changes"
      );

      let confirmDelete = false;
      const deleteBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-danger",
          onClick: async () => {
            if (!confirmDelete) {
              confirmDelete = true;
              deleteBtn.textContent = "Confirm Delete?";
              return;
            }
            deleteBtn.disabled = true;
            try {
              await apiJson(`/api/characters/${encodeURIComponent(sheet.id)}`, {
                method: "DELETE",
              });
              state.selectedSheet = null;
              await loadRoster();
              await syncGlobalRoster();
              state.statusBanner = `Deleted "${sheet.name}".`;
              renderBody();
            } catch (err) {
              state.errorBanner = err.message;
              state.statusBanner = "";
              renderInlineBanners();
              deleteBtn.disabled = false;
            }
          },
        },
        "Delete"
      );

      // Portrait column with upload, drag-and-drop, and clipboard paste (PNG, JPEG, WebP, GIF)
      const sheetPortraitWidget = createPortraitDropzone({
        el,
        clearEl,
        initialUrl: draft.portrait_url
          ? `${draft.portrait_url}?t=${draft.updated_at || 1}`
          : null,
        altText: draft.name,
        inputId: "sheet-portrait-file",
        pendingDataUrl: pendingPortraitB64,
        hintText:
          "Upload, drag & drop, or click here and press Ctrl+V to paste a PNG, JPEG, or WebP portrait (max 8 MB).",
        onChange: (dataUrl) => {
          pendingPortraitB64 = dataUrl;
          if (dataUrl && state.errorBanner) {
            state.errorBanner = "";
            renderInlineBanners();
          }
        },
        onError: (msg) => {
          state.errorBanner = msg;
          state.statusBanner = "";
          renderInlineBanners();
        },
        quickSaveLabel: "Save Portrait Now",
        onQuickSave: async () => {
          state.errorBanner = "";
          state.statusBanner = "";
          renderInlineBanners();
          try {
            const updated = await apiJson(
              `/api/characters/${encodeURIComponent(sheet.id)}`,
              {
                method: "PUT",
                body: JSON.stringify(buildDraftPayload()),
              }
            );
            state.selectedSheet = updated;
            pendingPortraitB64 = null;
            await loadRoster();
            await syncGlobalRoster(updated.id);
            state.statusBanner = `Saved portrait for "${updated.name}".`;
            renderBody();
          } catch (err) {
            state.errorBanner = err.message || "Failed to save portrait.";
            state.statusBanner = "";
            renderInlineBanners();
          }
        },
      });
      const dropZone = sheetPortraitWidget.el;

      // Editable play-sheet fields
      function numField(label, key, min = 0, max = null) {
        const attrs = {
          type: "number",
          min: String(min),
          value: draft[key] ?? "",
          onInput: () => {
            draft[key] = input.value === "" ? null : Number(input.value);
          },
        };
        if (max !== null && max !== undefined) {
          attrs.max = String(max);
        }
        const input = el("input", attrs);
        return el("div", { className: "char-field" }, el("label", {}, label), input);
      }

      const currentHpInput = el("input", {
        type: "number",
        value: String(draft.current_hp),
        onInput: () => {
          draft.current_hp = Number(currentHpInput.value);
          syncHealButtonsAvailability();
        },
      });
      const hpControl = el(
        "div",
        { className: "char-field" },
        el("label", {}, "Current HP"),
        el(
          "div",
          { className: "char-hp-stepper" },
          el(
            "button",
            {
              type: "button",
              className: "btn btn-chip",
              onClick: () => {
                draft.current_hp = Number(draft.current_hp) - 1;
                currentHpInput.value = String(draft.current_hp);
                syncHealButtonsAvailability();
              },
            },
            "-1"
          ),
          currentHpInput,
          el(
            "button",
            {
              type: "button",
              className: "btn btn-chip",
              onClick: () => {
                draft.current_hp = Number(draft.current_hp) + 1;
                currentHpInput.value = String(draft.current_hp);
                syncHealButtonsAvailability();
              },
            },
            "+1"
          )
        )
      );

      const playFieldsGrid = el(
        "div",
        { className: "char-play-grid" },
        hpControl,
        numField("Max HP", "max_hp", 1),
        numField("Armor Class (1-10)", "armor_class", 1, 10),
        numField("Experience (XP)", "xp", 0),
        numField("Domars", "domars", 0),
        numField("Gold", "gold", 0),
        numField("Stage ID", "stage_id", 0)
      );

      // Rest & Healing Bar (1978 1E HP recovery; Stim Dose boosts combat stats in the Arena)
      const healModes = [
        { mode: "rest_day", label: "Rest 1 Day (1d6)" },
        { mode: "medi_kit", label: "Medi-Kit (3d6)" },
      ];
      const healButtons = [];
      const healButtonsByMode = {};

      function syncHealButtonsAvailability() {
        const fallen = isSheetFallen(draft);
        const ownsMediKit = hasMediKit(draft.inventory);
        const restBtn = healButtonsByMode.rest_day;
        if (restBtn) {
          restBtn.disabled = !sheet.id || fallen;
          restBtn.title = fallen
            ? "Explorer is fallen (0 HP or fatal affliction). Stabilize with Rejuv-Chamber, Life Ray, or Medi-Kit."
            : "Rest 1 full day to recover 1d6 HP.";
        }
        const mediBtn = healButtonsByMode.medi_kit;
        if (mediBtn) {
          mediBtn.disabled = !sheet.id || !ownsMediKit;
          mediBtn.title = ownsMediKit
            ? "Use a Medi-Kit from inventory to recover 3d6 HP."
            : "Requires a Medi-Kit in inventory";
        }
      }

      for (const h of healModes) {
        const btn = el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary",
            onClick: async () => {
              state.errorBanner = "";
              state.statusBanner = "";
              renderInlineBanners();
              healButtons.forEach((b) => {
                b.disabled = true;
              });
              try {
                await flushDraftIfDirty();
                const res = await apiJson("/api/combat/heal", {
                  method: "POST",
                  body: JSON.stringify({ char_id: sheet.id, mode: h.mode }),
                });
                if (res.character) {
                  state.selectedSheet = res.character;
                }
                const rollsText = Array.isArray(res.rolls) ? res.rolls.join(", ") : "";
                state.statusBanner = `Healed +${res.healed} HP (rolled [${rollsText}] = ${res.rolled_total}) via ${res.label} — HP ${res.current_hp}/${res.max_hp}.`;
                await loadRoster();
                await syncGlobalRoster(sheet.id);
                renderBody();
              } catch (err) {
                state.errorBanner = err.message;
                state.statusBanner = "";
                renderInlineBanners();
                syncHealButtonsAvailability();
              }
            },
          },
          h.label
        );
        healButtons.push(btn);
        healButtonsByMode[h.mode] = btn;
      }
      syncHealButtonsAvailability();

      const restHealBar = el(
        "div",
        { className: "char-form-actions", style: "margin-top: 12px;" },
        el(
          "span",
          {
            className: "muted",
            style: "font-size: 0.82rem; text-transform: uppercase; letter-spacing: 0.05em;",
          },
          "Rest & Healing:"
        ),
        ...healButtons
      );

      // Equipped Combat Gear & Outfitter
      async function runEquipAction(payload, successBuilder) {
        state.errorBanner = "";
        state.statusBanner = "";
        renderInlineBanners();
        try {
          await flushDraftIfDirty();
          const updated = await apiJson("/api/combat/equip", {
            method: "POST",
            body: JSON.stringify({ char_id: sheet.id, ...payload }),
          });
          state.selectedSheet = updated;
          state.statusBanner = successBuilder(updated);
          await loadRoster();
          await syncGlobalRoster(updated.id);
          renderBody();
        } catch (err) {
          state.errorBanner = err.message;
          state.statusBanner = "";
          renderInlineBanners();
        }
      }

      const equippedArmor = sheet.equipped_armor || null;
      const armorCardChildren = [
        el(
          "div",
          { className: "char-mutation-head" },
          el("strong", {}, "Equipped Armor"),
          equippedArmor
            ? el("span", { className: "badge badge-gold" }, `AC ${equippedArmor.base_ac}`)
            : el("span", { className: "badge" }, "Unarmored (AC 10)")
        ),
      ];
      if (equippedArmor) {
        const armorIconSrc =
          equippedArmor.image_url || `/assets/images/items/${equippedArmor.id}.webp`;
        const armorMeta = el(
          "div",
          { className: "item-with-icon" },
          buildItemIcon(el, armorIconSrc, equippedArmor.name, "item-icon"),
          el(
            "div",
            {},
            el(
              "div",
              { className: "card-meta" },
              el("strong", {}, equippedArmor.name),
              equippedArmor.is_powered ? el("span", { className: "badge badge-ok" }, "Powered") : null
            ),
            equippedArmor.notes
              ? el("p", { className: "muted char-mutation-desc" }, equippedArmor.notes)
              : null
          )
        );
        armorCardChildren.push(armorMeta);
        armorCardChildren.push(
          el(
            "div",
            { className: "char-form-actions", style: "margin-top: 4px;" },
            el(
              "button",
              {
                type: "button",
                className: "btn btn-chip",
                onClick: () =>
                  runEquipAction(
                    { action: "unequip_armor" },
                    (u) => `Unequipped ${equippedArmor.name}. Effective AC is now ${u.armor_class}.`
                  ),
              },
              "Unequip Armor"
            )
          )
        );
      } else {
        armorCardChildren.push(
          el(
            "p",
            { className: "muted char-mutation-desc" },
            "No armor worn. Equip armor from the Outfitter below."
          )
        );
      }
      const armorCard = el("div", { className: "char-slot-card" }, ...armorCardChildren);

      const shieldEquipped = Boolean(sheet.equipped_shield);
      const shieldCard = el(
        "div",
        { className: "char-slot-card" },
        el(
          "div",
          { className: "char-mutation-head" },
          el("strong", {}, "Shield"),
          shieldEquipped
            ? el("span", { className: "badge badge-ok" }, "Equipped (-1 AC)")
            : el("span", { className: "badge" }, "Not Equipped")
        ),
        el(
          "div",
          { className: "item-with-icon" },
          buildItemIcon(el, "/assets/images/items/shield.webp", "Shield", "item-icon"),
          el(
            "p",
            { className: "muted char-mutation-desc", style: "margin: 0;" },
            "Improves Armor Class by -1 (minimum AC 1)."
          )
        ),
        el(
          "div",
          { className: "char-form-actions", style: "margin-top: 4px;" },
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary",
              onClick: () =>
                runEquipAction(
                  { action: "toggle_shield", spend_domars: false },
                  (u) =>
                    u.equipped_shield
                      ? `Equipped Shield. Effective AC is now ${u.armor_class}.`
                      : `Unequipped Shield. Effective AC is now ${u.armor_class}.`
                ),
            },
            "Toggle Shield"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-chip",
              disabled: shieldEquipped,
              onClick: () =>
                runEquipAction(
                  { action: "toggle_shield", spend_domars: true },
                  (u) =>
                    `Bought & equipped Shield for 50 Domars (AC ${u.armor_class}, ${u.domars} Domars left).`
                ),
            },
            "Buy Shield (50 Domars)"
          )
        )
      );

      const equippedWeapons = Array.isArray(sheet.equipped_weapons) ? sheet.equipped_weapons : [];
      const equippedWeaponsList = el("ul", { className: "char-inv-list" });
      if (equippedWeapons.length === 0) {
        equippedWeaponsList.append(
          el(
            "li",
            { className: "muted" },
            "No weapons equipped. Open the Gear Outfitter below to arm this explorer."
          )
        );
      } else {
        for (const w of equippedWeapons) {
          const weaponBadges = [
            el("span", { className: "badge badge-gold" }, `WC ${w.weapon_class}`),
            el("span", { className: "badge" }, `DMG ${w.damage_dice}`),
          ];
          if (w.damage_large) {
            weaponBadges.push(el("span", { className: "badge" }, `vs Large ${w.damage_large}`));
          }
          if (w.range_m !== null && w.range_m !== undefined) {
            weaponBadges.push(el("span", { className: "badge" }, `${w.range_m}m`));
          }
          if (w.shots_remaining !== null && w.shots_remaining !== undefined) {
            const shotsLabel =
              w.max_shots !== null && w.max_shots !== undefined
                ? `Shots ${w.shots_remaining}/${w.max_shots}`
                : `Shots ${w.shots_remaining}`;
            weaponBadges.push(el("span", { className: "badge badge-ok" }, shotsLabel));
          }
          const weaponIconSrc = w.image_url || `/assets/images/items/${w.id}.webp`;
          equippedWeaponsList.append(
            el(
              "li",
              { className: "char-inv-item" },
              el(
                "div",
                { className: "item-with-icon" },
                buildItemIcon(el, weaponIconSrc, w.name, "item-icon"),
                el(
                  "div",
                  { className: "card-meta", style: "align-items: center;" },
                  el("strong", {}, w.name),
                  ...weaponBadges
                )
              ),
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-chip",
                  onClick: () =>
                    runEquipAction(
                      { action: "unequip_weapon", item_id: w.id },
                      () => `Unequipped ${w.name}.`
                    ),
                },
                "Unequip"
              )
            )
          );
        }
      }

      const outfitterContent = el("div", { style: "margin-top: 12px;" });

      async function renderOutfitterDrawerContent() {
        clearEl(outfitterContent);
        if (!cachedOutfitter) {
          outfitterContent.append(el("p", { className: "muted" }, "Loading Outfitter catalog…"));
          try {
            cachedOutfitter = await apiJson("/api/combat/outfitter");
          } catch (err) {
            clearEl(outfitterContent);
            outfitterContent.append(
              el("div", { className: "char-banner char-banner-error" }, `Failed to load Outfitter: ${err.message}`)
            );
            return;
          }
        }

        clearEl(outfitterContent);
        const filterBar = el(
          "div",
          { className: "subtab-bar", style: "margin-bottom: 12px;" },
          ...OUTFITTER_CATEGORIES.map((cat) => {
            const count = Array.isArray(cachedOutfitter[cat.key]) ? cachedOutfitter[cat.key].length : 0;
            const isActive = state.outfitterCategory === cat.key;
            return el(
              "button",
              {
                type: "button",
                className: isActive ? "btn btn-primary" : "btn btn-secondary",
                onClick: () => {
                  state.outfitterCategory = cat.key;
                  renderOutfitterDrawerContent();
                },
              },
              `${cat.label} (${count})`
            );
          })
        );

        const activeCat =
          OUTFITTER_CATEGORIES.find((c) => c.key === state.outfitterCategory) ||
          OUTFITTER_CATEGORIES[0];
        const items = Array.isArray(cachedOutfitter[activeCat.key])
          ? cachedOutfitter[activeCat.key]
          : [];

        const catalogList = el("ul", { className: "char-inv-list" });
        if (items.length === 0) {
          catalogList.append(el("li", { className: "muted" }, "No items in this category."));
        } else {
          for (const item of items) {
            const badges = [];
            if (activeCat.isArmor) {
              badges.push(el("span", { className: "badge badge-gold" }, `AC ${item.base_ac}`));
            } else {
              badges.push(el("span", { className: "badge badge-gold" }, `WC ${item.weapon_class}`));
              badges.push(el("span", { className: "badge" }, `DMG ${item.damage_dice}`));
              if (item.range_m !== null && item.range_m !== undefined) {
                badges.push(el("span", { className: "badge" }, `${item.range_m}m`));
              }
              if (item.max_shots !== null && item.max_shots !== undefined) {
                badges.push(el("span", { className: "badge" }, `${item.max_shots} shots`));
              }
            }
            if (item.is_powered) {
              badges.push(el("span", { className: "badge badge-ok" }, item.power_source || "Powered"));
            }
            if (item.domars_cost > 0) {
              badges.push(el("span", { className: "badge badge-gold" }, `${item.domars_cost} Domars`));
            }

            const actionName = activeCat.isArmor ? "equip_armor" : "equip_weapon";
            const actionBtns = [];
            if (item.domars_cost > 0) {
              actionBtns.push(
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary",
                    onClick: () =>
                      runEquipAction(
                        { action: actionName, item_id: item.id, spend_domars: true },
                        (u) =>
                          `Bought & equipped ${item.name} for ${item.domars_cost} Domars (AC ${u.armor_class}, ${u.domars} Domars left).`
                      ),
                  },
                  `Buy (${item.domars_cost} Domars)`
                )
              );
            }
            actionBtns.push(
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary",
                  onClick: () =>
                    runEquipAction(
                      { action: actionName, item_id: item.id, spend_domars: false },
                      (u) => `Equipped ${item.name} (AC ${u.armor_class}).`
                    ),
                },
                "Equip (Found)"
              )
            );

            const itemIconSrc = item.image_url || `/assets/images/items/${item.id}.webp`;
            catalogList.append(
              el(
                "li",
                { className: "char-inv-item", style: "flex-wrap: wrap;" },
                el(
                  "div",
                  { className: "item-with-icon", style: "flex: 1 1 280px;" },
                  buildItemIcon(el, itemIconSrc, item.name, "item-icon"),
                  el(
                    "div",
                    {},
                    el(
                      "div",
                      { className: "card-meta", style: "align-items: center; margin-bottom: 4px;" },
                      el("strong", {}, item.name),
                      ...badges
                    ),
                    item.notes
                      ? el("div", { className: "muted", style: "font-size: 0.8rem;" }, item.notes)
                      : null
                  )
                ),
                el("div", { className: "card-meta" }, ...actionBtns)
              )
            );
          }
        }

        outfitterContent.append(filterBar, catalogList);
      }

      const outfitterDetails = el(
        "details",
        { className: "char-log-drawer", open: state.outfitterOpen },
        el("summary", {}, "Gear Outfitter & Armory"),
        outfitterContent
      );
      outfitterDetails.addEventListener("toggle", () => {
        state.outfitterOpen = outfitterDetails.open;
        if (outfitterDetails.open) {
          renderOutfitterDrawerContent();
        }
      });
      if (state.outfitterOpen) {
        renderOutfitterDrawerContent();
      }

      const gearPanel = el(
        "section",
        { className: "panel" },
        el(
          "div",
          { className: "char-sheet-header", style: "margin-bottom: 14px;" },
          el("h3", { style: "margin: 0;" }, "Equipped Combat Gear & Outfitter"),
          el(
            "div",
            { className: "card-meta" },
            el("span", { className: "badge badge-gold" }, `Effective AC ${sheet.armor_class}`),
            el("span", { className: "badge" }, `${sheet.domars} Domars`)
          )
        ),
        el("div", { className: "char-form-grid" }, armorCard, shieldCard),
        el(
          "h4",
          { style: "margin: 14px 0 8px; color: var(--gold); font-size: 0.95rem;" },
          `Equipped Weapons (${equippedWeapons.length})`
        ),
        equippedWeaponsList,
        outfitterDetails
      );

      // Companion Robot section (1 Active Ally + Wreck Recovery + Inline Roll-Up)
      const companions = Array.isArray(sheet.companions) ? sheet.companions : [];
      const activeCompanion = companions.find((comp) => !isCompanionDestroyed(comp)) || null;
      const destroyedCompanions = companions.filter((comp) => isCompanionDestroyed(comp));
      const destroyedWreck =
        destroyedCompanions.length > 0
          ? destroyedCompanions[destroyedCompanions.length - 1]
          : null;

      let companionsBody = null;

      if (activeCompanion) {
        const comp = activeCompanion;
        const robotSlug = comp.slug || comp.id || "";
        const clearance = comp.clearance || {};
        const clearanceMeta = clearanceBadgeMeta(clearance.status);
        const curHp = getCompanionCurrentHp(comp);
        const maxHp = getCompanionMaxHp(comp);
        const screenHp = getCompanionScreenHp(comp);
        const screenMax = getCompanionScreenMaxHp(comp);
        const degradationTier = getCompanionDegradationTier(comp);
        const killsCount = Math.max(0, Number(comp.kills || 0));
        const isDamaged = curHp < maxHp || (screenMax > 0 && screenHp < screenMax);
        const tierLabel = COMPANION_TIER_LABELS[comp.tier] || "";
        const weaponsList =
          Array.isArray(comp.weapons) && comp.weapons.length > 0
            ? comp.weapons.join(", ")
            : "Standard manipulators";
        const sensorsList = Array.isArray(comp.sensors)
          ? comp.sensors.filter(Boolean).join(", ")
          : typeof comp.sensors === "string"
            ? comp.sensors
            : "";
        const featureLabels = getCompanionFeatureLabels(comp);

        const actionButtons = [];

        if (isDamaged && sheet.id) {
          const repairBtn = el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-chip btn-sm",
              onClick: async () => {
                repairBtn.disabled = true;
                state.errorBanner = "";
                state.statusBanner = "";
                try {
                  await flushDraftIfDirty();
                  const res = await apiJson("/api/workshop/repair-companion", {
                    method: "POST",
                    body: JSON.stringify({ char_id: sheet.id }),
                  });
                  if (res.character) {
                    state.selectedSheet = res.character;
                  }
                  const parts = [];
                  if (Number(res.repaired_hp || 0) > 0) {
                    parts.push(`+${res.repaired_hp} Chassis HP`);
                  }
                  if (Number(res.repaired_screen || 0) > 0) {
                    parts.push(`+${res.repaired_screen} Screen HP`);
                  }
                  const repairedSummary = parts.length > 0 ? parts.join(", ") : "restored";
                  const costText =
                    res.cost_domars !== undefined && res.cost_domars !== null
                      ? ` for ${res.cost_domars} Domars (${res.new_domars ?? res.character?.domars ?? "?"} Domars left)`
                      : "";
                  state.statusBanner = `Field repaired "${res?.companion?.name || comp.name}": ${repairedSummary}${costText}.`;
                  await loadRoster();
                  await syncGlobalRoster(sheet.id);
                  renderBody();
                } catch (err) {
                  state.errorBanner = err.message || "Field repair failed.";
                  state.statusBanner = "";
                  renderInlineBanners();
                  repairBtn.disabled = false;
                }
              },
            },
            "Field Repair"
          );
          actionButtons.push(repairBtn);
        }

        const releaseBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-danger btn-chip btn-sm",
            disabled: !sheet.id || !robotSlug,
            onClick: async () => {
              releaseBtn.disabled = true;
              state.errorBanner = "";
              state.statusBanner = "";
              try {
                await flushDraftIfDirty();
                const updated = await apiJson(
                  `/api/workshop/assign-robot/${encodeURIComponent(sheet.id)}/${encodeURIComponent(robotSlug)}`,
                  { method: "DELETE" }
                );
                state.selectedSheet = updated;
                state.statusBanner = `Released / decommissioned companion robot "${comp.name}". Slot unlocked for a new companion.`;
                await loadRoster();
                await syncGlobalRoster(sheet.id);
                renderBody();
              } catch (err) {
                state.errorBanner = err.message || "Failed to release companion robot.";
                state.statusBanner = "";
                renderInlineBanners();
                releaseBtn.disabled = false;
              }
            },
          },
          "Release / Decommission"
        );
        actionButtons.push(releaseBtn);

        const statBadges = [
          el("span", { className: "badge badge-gold" }, `AC ${comp.armor_class ?? "—"}`),
          comp.hit_dice !== undefined && comp.hit_dice !== null
            ? el("span", { className: "badge" }, `HD ${comp.hit_dice}`)
            : null,
          el("span", { className: "badge badge-gold" }, `Stage ${comp.security_stage ?? 1} I.D.`),
          el("span", { className: clearanceMeta.className }, clearanceMeta.label),
          degradationTier > 0
            ? el(
                "span",
                {
                  className: "badge badge-warn",
                  title: "1978 1E Robot Degradation: -1 combat penalty per 1/4 HP lost.",
                },
                `Degraded -${degradationTier}`
              )
            : null,
          killsCount > 0
            ? el("span", { className: "badge badge-gold" }, `Kills: ${killsCount}`)
            : null,
        ];

        const metersGrid = el(
          "div",
          { className: "companion-meters-grid" },
          buildCompanionMeter(el, {
            label: "Chassis HP",
            current: curHp,
            max: maxHp,
            variant: "chassis",
          }),
          screenMax > 0
            ? buildCompanionMeter(el, {
                label: "Energy Screen",
                current: screenHp,
                max: screenMax,
                variant: "screen",
              })
            : null
        );

        const featureRow =
          featureLabels.length > 0
            ? el(
                "div",
                { className: "card-meta companion-feature-pills" },
                ...featureLabels.map((lbl) =>
                  el("span", { className: "badge badge-barrier" }, lbl)
                )
              )
            : null;

        companionsBody = el(
          "div",
          { className: "char-slot-card companion-active-card" },
          el(
            "div",
            { className: "char-sheet-header", style: "margin-bottom: 8px;" },
            el(
              "div",
              { className: "companion-active-id" },
              buildItemIcon(
                el,
                resolveCompanionImageUrl(comp),
                comp.name || "Companion Robot",
                "companion-portrait-lg"
              ),
              el(
                "div",
                {},
                el("strong", { className: "companion-active-name" }, comp.name || "Companion Robot"),
                el(
                  "div",
                  { className: "muted", style: "font-size: 0.82rem;" },
                  `${comp.classification || comp.chassis_type || "Robotic Unit"}${tierLabel ? ` · ${tierLabel}` : ""}`
                )
              )
            ),
            el("div", { className: "card-meta" }, ...actionButtons)
          ),
          el("div", { className: "card-meta", style: "margin-bottom: 8px;" }, ...statBadges),
          metersGrid,
          el(
            "p",
            { className: "muted char-mutation-desc", style: "margin: 8px 0 4px;" },
            el("strong", {}, "Weapons: "),
            weaponsList
          ),
          sensorsList
            ? el(
                "p",
                { className: "muted char-mutation-desc", style: "margin: 0 0 6px;" },
                el("strong", {}, "Sensors: "),
                sensorsList
              )
            : null,
          featureRow,
          clearance.summary
            ? el(
                "p",
                { className: "muted char-mutation-desc", style: "margin: 6px 0 0; font-size: 0.8rem;" },
                clearance.summary
              )
            : null,
          el(
            "p",
            { className: "muted companion-active-note" },
            "Active companion fights automatically beside you in the Combat Arena until destroyed or released."
          )
        );
      } else {
        const emptyChildren = [];

        if (destroyedWreck) {
          const wreckSlug = destroyedWreck.slug || destroyedWreck.id || "";
          const wreckMaxHp = getCompanionMaxHp(destroyedWreck);
          const wreckKills = Math.max(0, Number(destroyedWreck.kills || 0));
          const clearWreckBtn =
            sheet.id && wreckSlug
              ? el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-chip btn-sm",
                    onClick: async () => {
                      clearWreckBtn.disabled = true;
                      state.errorBanner = "";
                      state.statusBanner = "";
                      try {
                        await flushDraftIfDirty();
                        const updated = await apiJson(
                          `/api/workshop/assign-robot/${encodeURIComponent(sheet.id)}/${encodeURIComponent(wreckSlug)}`,
                          { method: "DELETE" }
                        );
                        state.selectedSheet = updated;
                        state.statusBanner = `Cleared wreckage of "${destroyedWreck.name}".`;
                        await loadRoster();
                        await syncGlobalRoster(sheet.id);
                        renderBody();
                      } catch (err) {
                        state.errorBanner = err.message || "Failed to clear wreck.";
                        state.statusBanner = "";
                        renderInlineBanners();
                        clearWreckBtn.disabled = false;
                      }
                    },
                  },
                  "Clear Wreck"
                )
              : null;

          emptyChildren.push(
            el(
              "div",
              { className: "companion-wreck-banner", role: "status" },
              buildItemIcon(
                el,
                resolveCompanionImageUrl(destroyedWreck),
                `${destroyedWreck.name || "Companion Robot"} wreckage`,
                "companion-portrait-wreck"
              ),
              el(
                "span",
                { className: "companion-wreck-text" },
                `Destroyed in Combat: ${destroyedWreck.name || "Companion Robot"} (0 / ${wreckMaxHp} HP · ${wreckKills} kills) — Slot unlocked for a new companion robot!`
              ),
              clearWreckBtn
            )
          );
        }

        const compNameInput = el("input", {
          type: "text",
          id: "char-companion-name",
          placeholder: "Optional callsign (auto-named if blank)",
          maxlength: "80",
        });

        const compTierSelect = el(
          "select",
          { id: "char-companion-tier", "aria-label": "Companion Robot Chassis Tier" },
          el("option", { value: "random", selected: true }, "Random 1E Chassis"),
          el("option", { value: "utility" }, "Field Utility"),
          el("option", { value: "medical_recon" }, "Medical & Recon"),
          el("option", { value: "security" }, "Security Escort")
        );

        const tierCards = new Map();
        const updateTierCardHighlights = () => {
          const selected = compTierSelect.value || "random";
          for (const [tierId, cardEl] of tierCards.entries()) {
            const isSelected = selected === tierId;
            const isRandomPool = selected === "random";
            cardEl.classList.toggle("is-selected", isSelected);
            cardEl.classList.toggle("is-random-pool", isRandomPool);
            cardEl.setAttribute("aria-pressed", String(isSelected));
          }
        };

        const tierGallery = el(
          "div",
          { className: "companion-tier-gallery", role: "group", "aria-label": "Companion Robot Chassis Tiers" },
          ...COMPANION_TIER_META.map((tierInfo) => {
            const cardBtn = el(
              "button",
              {
                type: "button",
                className: "companion-tier-card is-random-pool",
                "aria-pressed": "false",
                onClick: () => {
                  compTierSelect.value =
                    compTierSelect.value === tierInfo.id ? "random" : tierInfo.id;
                  updateTierCardHighlights();
                },
              },
              buildItemIcon(el, tierInfo.imageUrl, tierInfo.label, "companion-tier-thumb"),
              el(
                "span",
                { className: "companion-tier-meta" },
                el("strong", {}, tierInfo.label),
                el("span", { className: "muted" }, tierInfo.hint)
              )
            );
            tierCards.set(tierInfo.id, cardBtn);
            return cardBtn;
          })
        );

        compTierSelect.addEventListener("change", updateTierCardHighlights);
        updateTierCardHighlights();

        const rollCompanionBtn = el(
          "button",
          {
            type: "submit",
            className: "btn btn-primary",
            disabled: !sheet.id,
          },
          "Roll & Save Companion Robot"
        );

        const rollForm = el(
          "form",
          {
            className: "companion-roll-form",
            onSubmit: async (event) => {
              event.preventDefault();
              if (!sheet.id) return;
              rollCompanionBtn.disabled = true;
              state.errorBanner = "";
              state.statusBanner = "";
              try {
                await flushDraftIfDirty();
                const payload = {
                  char_id: sheet.id,
                  tier: compTierSelect.value || "random",
                };
                const trimmedName = compNameInput.value.trim();
                if (trimmedName) {
                  payload.name = trimmedName;
                }
                const res = await apiJson("/api/workshop/roll-companion", {
                  method: "POST",
                  body: JSON.stringify(payload),
                });
                if (res.character) {
                  state.selectedSheet = res.character;
                }
                const rolledName = res?.companion?.name || "Companion Robot";
                const rolledClass = res?.companion?.classification || "Robotic Unit";
                state.statusBanner = `Rolled & saved companion robot "${rolledName}" (${rolledClass}).`;
                await loadRoster();
                if (ctx.refreshRoster) {
                  await ctx.refreshRoster();
                }
                if (ctx.setActiveCharacter) {
                  await ctx.setActiveCharacter(sheet.id);
                }
                renderBody();
              } catch (err) {
                state.errorBanner = err.message || "Failed to roll companion robot.";
                state.statusBanner = "";
                renderInlineBanners();
              } finally {
                rollCompanionBtn.disabled = false;
              }
            },
          },
          el("span", { className: "companion-roll-label" }, "Roll Up Companion Robot"),
          compNameInput,
          compTierSelect,
          rollCompanionBtn
        );

        emptyChildren.push(
          tierGallery,
          rollForm,
          el(
            "p",
            { className: "muted", style: "margin: 8px 0 0; font-size: 0.82rem;" },
            "Click a chassis card above or pick Random 1E Chassis, or build & assign a custom robotic unit in the ",
            el("a", { href: "#workshop" }, "Mutant & Robot Workshop"),
            "."
          )
        );

        companionsBody = el("div", { className: "companion-empty-wrap" }, ...emptyChildren);
      }

      const companionStatusBadge = activeCompanion
        ? el("span", { className: "badge badge-ok" }, "Active Ally")
        : destroyedWreck
          ? el("span", { className: "badge badge-danger" }, "Destroyed · Slot Open")
          : el("span", { className: "badge" }, "Slot Open");

      const companionsPanel = el(
        "section",
        { className: "panel" },
        el(
          "div",
          { className: "char-sheet-header", style: "margin-bottom: 12px;" },
          el("h3", { style: "margin: 0;" }, "Companion Robot"),
          companionStatusBadge
        ),
        companionsBody
      );

      // Survival & Medical Bay (1978 1E Hazards, Antidotes, Pending Mutations & High-Tech Medical Devices)
      const activeHazards = Array.isArray(sheet.active_hazards) ? sheet.active_hazards : [];
      const inStasis = activeHazards.some((h) => h && h.kind === "stasis");
      const survivalActionButtons = [];
      const curInDoseButtons = [];

      function syncCurInDoseAvailability() {
        const hasCurIn = hasInventoryItem(draft.inventory, "Cur-In Dose");
        for (const btn of curInDoseButtons) {
          btn.disabled = !sheet.id || !hasCurIn;
          btn.title = hasCurIn
            ? "Consume 1 Cur-In Dose from inventory (100% cure, 0 HP damage)."
            : "Requires a Cur-In Dose in explorer inventory.";
        }
      }

      async function runSurvivalAction(endpoint, payload, fallbackMessage) {
        if (!sheet.id) return;
        state.errorBanner = "";
        state.statusBanner = "";
        for (const btn of survivalActionButtons) {
          btn.disabled = true;
        }
        try {
          await flushDraftIfDirty();
          const res = await apiJson(endpoint, {
            method: "POST",
            body: JSON.stringify({ char_id: sheet.id, ...payload }),
          });
          if (res && res.character) {
            state.selectedSheet = res.character;
          }
          state.statusBanner = formatSurvivalBanner(res, fallbackMessage);
          await loadRoster();
          if (ctx.refreshRoster) {
            await ctx.refreshRoster();
          }
          if (ctx.setActiveCharacter) {
            await ctx.setActiveCharacter(sheet.id);
          }
          renderBody();
        } catch (err) {
          state.errorBanner = err.message || "Survival action failed.";
          state.statusBanner = "";
          renderInlineBanners();
          for (const btn of survivalActionButtons) {
            btn.disabled = !sheet.id;
          }
          if (stasisBarBtn) {
            stasisBarBtn.disabled = !sheet.id || inStasis;
          }
          syncCurInDoseAvailability();
        }
      }

      const nonStasisHazardCount = activeHazards.filter(
        (h) => h && String(h.kind || "").toLowerCase() !== "stasis"
      ).length;
      const survivalStatusBadge =
        nonStasisHazardCount === 0 && !inStasis
          ? el("span", { className: "badge badge-ok" }, "Clear")
          : nonStasisHazardCount === 0 && inStasis
            ? el("span", { className: "badge badge-gold" }, "In Stasis")
            : el(
                "span",
                { className: "badge badge-danger" },
                `${nonStasisHazardCount} Active Hazard${nonStasisHazardCount === 1 ? "" : "s"}${inStasis ? " · Stasis" : ""}`
              );

      const hazardCards = [];
      for (const hazard of activeHazards) {
        if (!hazard || typeof hazard !== "object") continue;
        const kind = String(hazard.kind || "").toLowerCase();

        if (kind === "poisoned" || kind === "paralytic_poison") {
          const isParalytic = kind === "paralytic_poison";
          const poisonIntensity = Math.max(
            3,
            Math.min(18, Math.round(Number(hazard.intensity ?? 10)))
          );
          const roundsLeft = hazard.rounds_remaining ?? (isParalytic ? 3 : 2);
          const antidoteInputId = `surv-antidote-int-${hazard.id || poisonIntensity}`;
          const antidoteIntInput = el("input", {
            id: antidoteInputId,
            type: "number",
            min: "3",
            max: "18",
            step: "1",
            value: String(poisonIntensity),
            "aria-label": "Antidote Intensity (3-18)",
            style: "width: 78px; padding: 6px 10px;",
          });

          const administerBtn = el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              disabled: !sheet.id,
              onClick: () => {
                const rawVal = Math.round(Number(antidoteIntInput.value));
                const clampedVal = Number.isFinite(rawVal)
                  ? Math.max(3, Math.min(18, rawVal))
                  : poisonIntensity;
                const payload = {
                  antidote_intensity: clampedVal,
                  use_cur_in_dose: false,
                };
                if (hazard.id) {
                  payload.hazard_id = hazard.id;
                }
                runSurvivalAction(
                  "/api/expedition/survival/antidote",
                  payload,
                  "Antidote treatment administered."
                );
              },
            },
            "Administer Antidote"
          );

          const curInBtn = el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              disabled: !sheet.id || !hasInventoryItem(draft.inventory, "Cur-In Dose"),
              onClick: () => {
                const payload = { use_cur_in_dose: true };
                if (hazard.id) {
                  payload.hazard_id = hazard.id;
                }
                runSurvivalAction(
                  "/api/expedition/survival/antidote",
                  payload,
                  "Cur-In Dose administered."
                );
              },
            },
            "Use Cur-In Dose"
          );

          survivalActionButtons.push(administerBtn, curInBtn);
          curInDoseButtons.push(curInBtn);

          hazardCards.push(
            el(
              "div",
              { className: "char-slot-card survival-hazard-card" },
              el(
                "div",
                { className: "char-mutation-head", style: "flex-wrap: wrap; gap: 6px;" },
                el("strong", {}, isParalytic ? "Paralytic Poison" : "Lethal Poison"),
                el(
                  "div",
                  { className: "card-meta" },
                  el("span", { className: "badge badge-danger" }, `Intensity ${poisonIntensity}`),
                  el(
                    "span",
                    { className: "badge badge-warn" },
                    isParalytic
                      ? `2-Round Antidote Window · Paralyzed ${roundsLeft} rd${roundsLeft === 1 ? "" : "s"}`
                      : `2-Round Antidote Window (${roundsLeft} rd${roundsLeft === 1 ? "" : "s"} left)`
                  )
                )
              ),
              hazard.source
                ? el(
                    "p",
                    { className: "muted char-mutation-desc", style: "margin: 4px 0;" },
                    `Source: ${hazard.source}`
                  )
                : null,
              el(
                "p",
                { className: "muted char-mutation-desc", style: "margin: 4px 0 8px;" },
                "2-round 1978 Antidote Window: matching antidote intensity succeeds (100%, converts to 2d6 HP); mismatched intensity reduces chance by 10% per step (50% base, 5%-95%). Cur-In Dose neutralizes completely for 0 HP."
              ),
              el(
                "div",
                { className: "survival-actions", style: "display: flex; flex-wrap: wrap; align-items: center; gap: 8px;" },
                el(
                  "label",
                  { for: antidoteInputId, className: "muted", style: "font-size: 0.84rem;" },
                  "Antidote Intensity:"
                ),
                antidoteIntInput,
                administerBtn,
                curInBtn
              )
            )
          );
        } else if (kind === "pending_mutation") {
          const mut = hazard.mutation && typeof hazard.mutation === "object" ? hazard.mutation : {};
          const daysLeft = hazard.days_remaining ?? 7;
          const mutName = mut.name || "Unknown Mutation";
          const mutCat = mut.category || "physical";
          const manifestBtn = el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              disabled: !sheet.id,
              onClick: () =>
                runSurvivalAction(
                  "/api/expedition/survival/medical",
                  { device_mode: "manifest_mutations" },
                  `Manifested pending mutation: ${mutName}.`
                ),
            },
            "Manifest Now"
          );
          survivalActionButtons.push(manifestBtn);

          hazardCards.push(
            el(
              "div",
              { className: "char-slot-card survival-hazard-card" },
              el(
                "div",
                { className: "char-mutation-head", style: "flex-wrap: wrap; gap: 6px;" },
                el(
                  "strong",
                  {},
                  `Pending Radiation Mutation (manifests in ${daysLeft}d): ${mutName} (${mutCat})`
                ),
                el(
                  "div",
                  { className: "card-meta" },
                  el(
                    "span",
                    { className: mut.is_defect ? "badge badge-danger" : "badge badge-gold" },
                    mut.is_defect ? `${mutCat} · Defect` : mutCat
                  ),
                  el("span", { className: "badge badge-warn" }, `${daysLeft}d timer`)
                )
              ),
              hazard.source
                ? el(
                    "p",
                    { className: "muted char-mutation-desc", style: "margin: 4px 0;" },
                    `Source: ${hazard.source}`
                  )
                : null,
              mut.description
                ? el(
                    "p",
                    { className: "muted char-mutation-desc", style: "margin: 4px 0 8px;" },
                    mut.description
                  )
                : null,
              el(
                "div",
                { className: "survival-actions", style: "display: flex; flex-wrap: wrap; gap: 8px;" },
                manifestBtn
              )
            )
          );
        } else if (kind === "stasis") {
          const exitStasisBtn = el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              disabled: !sheet.id,
              onClick: () =>
                runSurvivalAction(
                  "/api/expedition/survival/medical",
                  { device_mode: "stasis_chamber" },
                  "Exited Stasis Chamber."
                ),
            },
            "Exit Stasis"
          );
          survivalActionButtons.push(exitStasisBtn);

          hazardCards.push(
            el(
              "div",
              { className: "char-slot-card survival-hazard-card" },
              el(
                "div",
                { className: "char-mutation-head", style: "flex-wrap: wrap; gap: 6px;" },
                el("strong", {}, "Suspended in Stasis Chamber (all hazard timers paused)"),
                el("span", { className: "badge badge-gold" }, "Stasis Active")
              ),
              hazard.note
                ? el(
                    "p",
                    { className: "muted char-mutation-desc", style: "margin: 4px 0 8px;" },
                    hazard.note
                  )
                : null,
              el(
                "div",
                { className: "survival-actions", style: "display: flex; flex-wrap: wrap; gap: 8px;" },
                exitStasisBtn
              )
            )
          );
        } else {
          const isRadSickness = kind === "radiation_sickness";
          const title = isRadSickness
            ? "Radiation Sickness"
            : kind
              ? kind.replace(/_/g, " ")
              : "Active Hazard";
          const miscBadges = [];
          if (hazard.intensity !== undefined && hazard.intensity !== null) {
            miscBadges.push(
              el("span", { className: "badge badge-danger" }, `Intensity ${hazard.intensity}`)
            );
          }
          if (hazard.fatal || hazard.lethal_pending) {
            miscBadges.push(el("span", { className: "badge badge-danger" }, "Fatal / Critical"));
          } else {
            miscBadges.push(el("span", { className: "badge badge-warn" }, "Active"));
          }

          hazardCards.push(
            el(
              "div",
              { className: "char-slot-card survival-hazard-card" },
              el(
                "div",
                { className: "char-mutation-head", style: "flex-wrap: wrap; gap: 6px;" },
                el("strong", {}, title),
                el("div", { className: "card-meta" }, ...miscBadges)
              ),
              hazard.source
                ? el(
                    "p",
                    { className: "muted char-mutation-desc", style: "margin: 4px 0;" },
                    `Source: ${hazard.source}`
                  )
                : null,
              hazard.note
                ? el(
                    "p",
                    { className: "muted char-mutation-desc", style: "margin: 4px 0;" },
                    hazard.note === "radiation_fatal"
                      ? "Lethal radiation dose — requires Rejuv-Chamber or Life Ray to stabilize and restore."
                      : hazard.note
                  )
                : null
            )
          );
        }
      }

      syncCurInDoseAvailability();

      const rejuvBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-secondary btn-sm",
          disabled: !sheet.id,
          onClick: () =>
            runSurvivalAction(
              "/api/expedition/survival/medical",
              { device_mode: "rejuv_chamber" },
              "Rejuv-Chamber treatment complete."
            ),
        },
        "Rejuv-Chamber (Full Heal & Purge)"
      );
      const stasisBarBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-secondary btn-sm",
          disabled: !sheet.id || inStasis,
          title: inStasis
            ? "Use the Exit Stasis button on the Stasis Chamber card above to resume."
            : "Place explorer in suspended animation (pauses all hazard timers).",
          onClick: () =>
            runSurvivalAction(
              "/api/expedition/survival/medical",
              { device_mode: "stasis_chamber" },
              "Entered Stasis Chamber."
            ),
        },
        inStasis ? "Stasis Active" : "Stasis Chamber"
      );
      const lifeRayBtn = el(
        "button",
        {
          type: "button",
          className: sheet.current_hp <= 0 ? "btn btn-primary btn-sm" : "btn btn-secondary btn-sm",
          disabled: !sheet.id,
          onClick: () =>
            runSurvivalAction(
              "/api/expedition/survival/medical",
              { device_mode: "life_ray" },
              "Life Ray treatment complete."
            ),
        },
        "Life Ray (Revive / Restore)"
      );
      survivalActionButtons.push(rejuvBtn, stasisBarBtn, lifeRayBtn);

      const survivalHazardsHost =
        hazardCards.length > 0
          ? el("div", { className: "char-slot-list", style: "margin-bottom: 12px;" }, ...hazardCards)
          : el(
              "p",
              { className: "muted", style: "margin: 0 0 12px;" },
              "No active poisons, radiation sickness, or pending mutations. Explorer vitals are clear."
            );

      const medicalDevicesBar = el(
        "div",
        {
          className: "survival-actions",
          style: "display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding-top: 10px; border-top: 1px solid var(--line);",
        },
        el(
          "span",
          {
            className: "muted",
            style: "font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.05em;",
          },
          "Ancient Medical Devices:"
        ),
        rejuvBtn,
        stasisBarBtn,
        lifeRayBtn
      );

      const survivalPanel = el(
        "section",
        { className: "panel survival-panel" },
        el(
          "div",
          { className: "char-sheet-header", style: "margin-bottom: 12px;" },
          el("h3", { style: "margin: 0;" }, "Survival & Medical Bay"),
          survivalStatusBadge
        ),
        survivalHazardsHost,
        medicalDevicesBar
      );

      // Inventory manager
      async function runInventoryTrade(payload) {
        state.errorBanner = "";
        state.statusBanner = "";
        renderInlineBanners();
        try {
          await flushDraftIfDirty();
          const res = await apiJson("/api/artifacts/trade", {
            method: "POST",
            body: JSON.stringify({ char_id: sheet.id, ...payload }),
          });
          if (res.character) {
            state.selectedSheet = res.character;
          }
          state.statusBanner = res.message || "Inventory updated.";
          await loadRoster();
          await syncGlobalRoster(sheet.id);
          renderBody();
        } catch (err) {
          state.errorBanner = err.message;
          state.statusBanner = "";
          renderInlineBanners();
        }
      }

      const invListEl = el("ul", { className: "char-inv-list" });
      function renderInventoryList() {
        syncCurInDoseAvailability();
        syncHealButtonsAvailability();
        clearEl(invListEl);
        if (!draft.inventory.length) {
          invListEl.append(el("li", { className: "muted" }, "No gear recorded yet."));
          return;
        }
        draft.inventory.forEach((item, idx) => {
          const isUnidentified = isUnidentifiedRelicName(item.name);
          const parsedCond = parseConditionFromNotes(item.notes);
          const isKnownArtifact =
            !cachedArtifactNames ||
            cachedArtifactNames.has(String(item.name || "").trim().toLowerCase());
          const canRepair =
            Boolean(sheet.id) &&
            !isUnidentified &&
            isKnownArtifact &&
            parsedCond !== null &&
            REPAIRABLE_CONDITIONS.has(parsedCond.condition);

          const itemActions = [];

          if (isUnidentified) {
            itemActions.push(
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-primary btn-chip btn-sm",
                  onClick: async () => {
                    const labCond = parsedCond || parseConditionFromNotes(item.name);
                    try {
                      await flushDraftIfDirty();
                    } catch {
                      // continue to lab
                    }
                    if (typeof ctx.launchArtifactLab === "function") {
                      ctx.launchArtifactLab({
                        cloaked: true,
                        examinerCharId: sheet.id,
                        inventoryIndex: idx,
                        relicName: item.name,
                        condition: labCond,
                      });
                    } else {
                      window.location.hash = "#artifact-lab";
                    }
                  },
                },
                "Lab"
              )
            );
          }

          if (sheet.id) {
            itemActions.push(
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary btn-chip btn-sm",
                  onClick: () =>
                    runInventoryTrade({
                      action: "sell_inventory",
                      inventory_index: idx,
                      quantity: 1,
                    }),
                },
                "Sell"
              )
            );
          }

          if (canRepair) {
            itemActions.push(
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary btn-chip btn-sm",
                  onClick: () =>
                    runInventoryTrade({
                      action: "repair_inventory",
                      inventory_index: idx,
                    }),
                },
                "Repair"
              )
            );
          }

          itemActions.push(
            el(
              "button",
              {
                type: "button",
                className: "btn btn-chip",
                onClick: () => {
                  draft.inventory.splice(idx, 1);
                  renderInventoryList();
                },
              },
              "Remove"
            )
          );

          invListEl.append(
            el(
              "li",
              { className: "char-inv-item", style: "flex-wrap: wrap;" },
              el(
                "span",
                { style: "flex: 1 1 240px;" },
                el("strong", {}, `${item.name}`),
                ` × ${item.quantity}`,
                item.notes ? ` — ${item.notes}` : ""
              ),
              el("div", { className: "card-meta", style: "gap: 6px;" }, ...itemActions)
            )
          );
        });
      }
      renderInventoryList();

      const invNameIn = el("input", { type: "text", placeholder: "Item name (e.g. Blaster Pistol)" });
      const invQtyIn = el("input", { type: "number", min: "1", value: "1", className: "char-inv-qty" });
      const invNotesIn = el("input", { type: "text", placeholder: "Notes (charges, damage…)" });
      const invAddForm = el(
        "form",
        {
          className: "char-inv-form",
          onSubmit: (e) => {
            e.preventDefault();
            const nm = invNameIn.value.trim();
            if (!nm) return;
            draft.inventory.push({
              name: nm,
              quantity: Math.max(1, Number(invQtyIn.value) || 1),
              notes: invNotesIn.value.trim(),
            });
            invNameIn.value = "";
            invQtyIn.value = "1";
            invNotesIn.value = "";
            renderInventoryList();
          },
        },
        invNameIn,
        invQtyIn,
        invNotesIn,
        el("button", { type: "submit", className: "btn btn-secondary" }, "Add Gear")
      );

      // Backstory & Notes
      const backstoryTextarea = el(
        "textarea",
        {
          rows: "7",
          placeholder: "Paste or write your character's Gamma World 2471 backstory…",
          onInput: () => {
            draft.backstory = backstoryTextarea.value;
          },
        },
        draft.backstory || ""
      );

      const notesTextarea = el(
        "textarea",
        {
          rows: "4",
          placeholder: "Session notes, cryptic alliances, radiation exposure, artifact notes…",
          onInput: () => {
            draft.notes = notesTextarea.value;
          },
        },
        draft.notes || ""
      );

      // Backstory & Portrait Studio (Copy-Prompt + Paste Back + Optional BYOK Gemini API)
      const promptOutputBox = el("div", { className: "char-prompt-output", hidden: true });
      const aiFeedback = el("p", { className: "muted char-ai-feedback" }, "");

      async function fetchAndShowPrompt(kind, autoCopy = true) {
        aiFeedback.textContent = "Building 1E prompt…";
        try {
          const res = await apiJson("/api/characters/prompt", {
            method: "POST",
            body: JSON.stringify({ character: draft, kind }),
          });
          if (autoCopy) {
            try {
              await copyTextToClipboard(res.prompt);
              aiFeedback.textContent = `Copied ${kind} prompt to clipboard! Paste it into Gemini or any AI tool, then paste the result back here.`;
            } catch {
              aiFeedback.textContent = `Generated ${kind} prompt below — select and copy it into your AI tool.`;
            }
          }
          promptOutputBox.hidden = false;
          clearEl(promptOutputBox);
          promptOutputBox.append(
            el("label", {}, `Generated ${kind === "portrait" ? "Portrait Concept" : "Backstory"} Prompt`),
            el("textarea", { rows: "6", readonly: true }, res.prompt)
          );
          return res.prompt;
        } catch (err) {
          aiFeedback.textContent = err.message;
          return null;
        }
      }

      async function pasteBackstoryIntoSheet() {
        try {
          const clipText = await readTextFromClipboard();
          if (clipText && clipText.trim()) {
            draft.backstory = clipText.trim();
            backstoryTextarea.value = draft.backstory;
            aiFeedback.textContent =
              "Pasted backstory from clipboard! Click Save Changes at the top to persist it.";
            backstoryTextarea.focus();
            return;
          }
        } catch {
          // Fall back to direct textarea focus for Ctrl+V
        }
        backstoryTextarea.focus();
        aiFeedback.textContent =
          "Backstory field focused — press Ctrl+V (or Cmd+V) to paste your generated backstory.";
      }

      const aiActions = el("div", { className: "char-ai-actions" });

      aiActions.append(
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary",
            onClick: () => fetchAndShowPrompt("backstory", true),
          },
          "Copy Backstory Prompt"
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary",
            onClick: pasteBackstoryIntoSheet,
          },
          "Paste Backstory"
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary",
            onClick: () => fetchAndShowPrompt("portrait", true),
          },
          "Copy Portrait Prompt"
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary",
            onClick: () => {
              sheetPortraitWidget.triggerPaste();
              sheetPortraitWidget.el.scrollIntoView({ behavior: "smooth", block: "center" });
            },
          },
          "Paste Portrait Image"
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary",
            onClick: async () => {
              aiFeedback.textContent = "Calling Gemini API (BYOK)…";
              try {
                const resp = await fetch("/api/characters/ai-backstory", {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({ character: draft }),
                });
                const data = await resp.json();
                if (resp.ok && data.backstory) {
                  draft.backstory = data.backstory;
                  backstoryTextarea.value = data.backstory;
                  aiFeedback.textContent = `Generated backstory via ${data.model}. Click Save Changes to persist.`;
                } else {
                  aiFeedback.textContent = data.detail || "API key not configured — use Copy Prompt mode.";
                  if (data.prompt) {
                    promptOutputBox.hidden = false;
                    clearEl(promptOutputBox);
                    promptOutputBox.append(
                      el("label", {}, "Ready-to-Paste Backstory Prompt"),
                      el("textarea", { rows: "6", readonly: true }, data.prompt)
                    );
                  }
                }
              } catch (err) {
                aiFeedback.textContent = err.message;
              }
            },
          },
          "Generate via Gemini API (BYOK)"
        )
      );

      const aiPanel = el(
        "section",
        { className: "panel char-ai-panel" },
        el("h3", {}, "Backstory & Portrait Studio"),
        el(
          "p",
          { className: "muted" },
          "Zero-cost Copy-Prompt workflow: copy a tailored 1E prompt into Gemini or any AI tool, paste the generated backstory back in, and upload, drag, or paste a PNG, JPEG, or WebP portrait at the top of the sheet."
        ),
        aiActions,
        aiFeedback,
        promptOutputBox
      );

      const deployExpeditionBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-secondary",
          onClick: async () => {
            if (sheet.id && typeof ctx.setActiveCharacter === "function") {
              await ctx.setActiveCharacter(sheet.id);
            }
            window.location.hash = "#expedition";
          },
        },
        sheet.expedition_state ? "Resume Expedition" : "Deploy on Expedition"
      );

      const topBar = el(
        "div",
        { className: "char-sheet-topbar" },
        backBtn,
        el("div", { className: "char-sheet-top-actions" }, deployExpeditionBtn, saveChangesBtn, deleteBtn)
      );

      const earnedTitles = Array.isArray(sheet.explorer_titles) ? sheet.explorer_titles : [];
      const factionEntries =
        sheet.faction_reputation && typeof sheet.faction_reputation === "object"
          ? Object.entries(sheet.faction_reputation)
          : [];
      const unlockedSlates = Array.isArray(sheet.discovered_lore)
        ? sheet.discovered_lore.length + 3
        : 3;

      const legendStrip = el(
        "div",
        { className: "char-legend-strip" },
        ...earnedTitles.map((t) => el("span", { className: "badge badge-gold" }, t)),
        el("span", { className: "badge badge-barrier" }, `Lore Slates: ${unlockedSlates}/24`),
        ...factionEntries.slice(0, 4).map(([fid, score]) =>
          el(
            "span",
            {
              className:
                Number(score) >= 15
                  ? "badge badge-ok"
                  : Number(score) < 0
                    ? "badge badge-danger"
                    : "badge",
            },
            `${fid.replace(/-/g, " ")}: ${Number(score) >= 0 ? "+" : ""}${score}`
          )
        ),
        el(
          "a",
          {
            className: "badge char-world-link",
            href: "#world",
          },
          "View Standing in World Codex →"
        )
      );

      const sheetMain = el(
        "div",
        { className: "char-sheet-layout" },
        dropZone,
        el(
          "div",
          { className: "char-sheet-details" },
          el("h2", { className: "char-sheet-title" }, draft.name),
          el(
            "p",
            { className: "muted" },
            `${draft.character_type}${draft.base_animal_species ? ` · ${draft.base_animal_species}` : ""}`
          ),
          legendStrip,
          playFieldsGrid,
          restHealBar,
          renderAttributesAndModifiers(el, draft.attributes, draft.modifiers)
        )
      );

      // Experience & 1978 Bonus Matrix Panel
      const xpStatus = computeLocalExperienceStatus(sheet);
      const xpPermanentBadges = [];
      if (xpStatus.xp_to_hit_bonus > 0) {
        xpPermanentBadges.push(
          el(
            "span",
            { className: "badge badge-gold" },
            `+${xpStatus.xp_to_hit_bonus} Physical To-Hit`
          )
        );
      }
      if (xpStatus.xp_non_energy_dmg_per_die > 0) {
        xpPermanentBadges.push(
          el(
            "span",
            { className: "badge badge-gold" },
            `+${xpStatus.xp_non_energy_dmg_per_die}/Die Non-Energy Damage`
          )
        );
      }

      const xpProgressSummary = `${formatXpNumber(xpStatus.xp)} / ${formatXpNumber(xpStatus.next_milestone)} XP · ${formatXpNumber(xpStatus.xp_to_next)} XP to next Bonus Matrix roll`;
      const xpProgressBlock = el(
        "div",
        { className: "xp-progress-block" },
        el(
          "div",
          { className: "xp-progress-meta" },
          el("span", {}, xpProgressSummary),
          el("strong", { className: "xp-progress-pct" }, `${xpStatus.progress_pct}%`)
        ),
        el(
          "div",
          {
            className: "xp-progress-track",
            role: "progressbar",
            "aria-label": "Progress to next 1978 Experience Bonus Matrix milestone",
            "aria-valuenow": String(xpStatus.progress_pct),
            "aria-valuemin": "0",
            "aria-valuemax": "100",
          },
          el("div", {
            className: "xp-progress-fill",
            style: `width: ${xpStatus.progress_pct}%;`,
          })
        )
      );

      let xpMilestoneBanner = null;
      if (xpStatus.pending_count > 0 && sheet.id) {
        const nextUnclaimed = xpStatus.pending_milestones[0];
        const rollBonusBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            onClick: async () => {
              state.errorBanner = "";
              state.statusBanner = "";
              rollBonusBtn.disabled = true;
              try {
                await flushDraftIfDirty();
                const res = await apiJson(
                  `/api/characters/${encodeURIComponent(sheet.id)}/experience/roll-bonus`,
                  {
                    method: "POST",
                    body: JSON.stringify({}),
                  }
                );
                if (res.character) {
                  state.selectedSheet = res.character;
                }
                if (res.bonus) {
                  state.xpBonusNotice = { charId: sheet.id, bonus: res.bonus };
                }
                await loadRoster();
                await syncGlobalRoster(sheet.id);
                renderBody();
              } catch (err) {
                state.errorBanner = err.message;
                state.statusBanner = "";
                renderInlineBanners();
                rollBonusBtn.disabled = false;
              }
            },
          },
          `Roll 1978 Experience Bonus (1d10) · ${xpStatus.pending_count} Pending`
        );
        xpMilestoneBanner = el(
          "div",
          { className: "xp-milestone-alert", role: "status" },
          el(
            "div",
            { className: "xp-milestone-copy" },
            el("strong", {}, "Experience Milestone Reached!"),
            el(
              "span",
              { className: "muted" },
              `Unclaimed milestone: ${formatXpNumber(nextUnclaimed)} XP (${xpStatus.pending_count} Bonus Matrix roll${xpStatus.pending_count === 1 ? "" : "s"} ready).`
            )
          ),
          rollBonusBtn
        );
      }

      let xpBonusNoticeEl = null;
      if (
        state.xpBonusNotice &&
        state.xpBonusNotice.charId === sheet.id &&
        state.xpBonusNotice.bonus
      ) {
        const b = state.xpBonusNotice.bonus;
        xpBonusNoticeEl = el(
          "div",
          { className: "xp-bonus-result", role: "status" },
          el("span", { className: "badge badge-gold" }, `1d10 = ${b.roll}`),
          el("span", { className: "badge" }, `${formatXpNumber(b.milestone)} XP Milestone`),
          el("strong", {}, b.summary || b.effect || "Experience bonus applied.")
        );
      }

      const awardAmountInput = el("input", {
        type: "number",
        min: "1",
        step: "1",
        placeholder: "XP amount (e.g. 500)",
        "aria-label": "Referee XP award amount",
      });
      const awardReasonInput = el("input", {
        type: "text",
        placeholder: "Reason (optional, e.g. Ruins exploration)",
        "aria-label": "Referee XP award reason",
      });
      const awardSubmitBtn = el(
        "button",
        { type: "submit", className: "btn btn-secondary" },
        "Award XP"
      );
      const xpAwardForm = el(
        "form",
        {
          className: "xp-award-row",
          onSubmit: async (event) => {
            event.preventDefault();
            const amount = Math.floor(Number(awardAmountInput.value));
            if (!Number.isFinite(amount) || amount < 1) {
              state.errorBanner = "Enter a positive XP amount to award.";
              state.statusBanner = "";
              renderInlineBanners();
              return;
            }
            const reason = awardReasonInput.value.trim();
            state.errorBanner = "";
            state.statusBanner = "";
            renderInlineBanners();
            awardSubmitBtn.disabled = true;
            try {
              await flushDraftIfDirty();
              const res = await apiJson(
                `/api/characters/${encodeURIComponent(sheet.id)}/experience/award`,
                {
                  method: "POST",
                  body: JSON.stringify({ amount, reason }),
                }
              );
              if (res.character) {
                state.selectedSheet = res.character;
              }
              const reasonSuffix = res.reason ? ` (${res.reason})` : "";
              state.statusBanner = `Awarded +${formatXpNumber(res.xp_awarded)} XP${reasonSuffix} — Total: ${formatXpNumber(res.new_xp)} XP.`;
              await loadRoster();
              await syncGlobalRoster(sheet.id);
              renderBody();
            } catch (err) {
              state.errorBanner = err.message;
              state.statusBanner = "";
              renderInlineBanners();
            } finally {
              awardSubmitBtn.disabled = false;
            }
          },
        },
        el("span", { className: "xp-award-label" }, "Referee XP Award"),
        awardAmountInput,
        awardReasonInput,
        awardSubmitBtn
      );

      let xpHistoryBlock = null;
      if (xpStatus.bonus_history.length > 0) {
        const historyItems = xpStatus.bonus_history.map((entry) =>
          el(
            "li",
            { className: "xp-history-item" },
            el("span", { className: "badge badge-gold" }, `${formatXpNumber(entry.milestone)} XP`),
            el("span", { className: "badge" }, `1d10 = ${entry.roll}`),
            entry.applied === false
              ? el("span", { className: "badge badge-warn" }, "Cap 18")
              : null,
            el("span", { className: "xp-history-summary" }, entry.summary || entry.effect || "")
          )
        );
        xpHistoryBlock = el(
          "div",
          { className: "xp-history-section" },
          el(
            "h4",
            { className: "xp-history-heading" },
            `Bonus Matrix History (${xpStatus.bonus_history.length})`
          ),
          el("ul", { className: "xp-history-list" }, ...historyItems)
        );
      }

      const experiencePanel = el(
        "section",
        { className: "panel xp-panel" },
        el(
          "div",
          { className: "char-sheet-header xp-panel-header" },
          el("h3", { style: "margin: 0;" }, "Experience & 1978 Bonus Matrix"),
          xpPermanentBadges.length > 0
            ? el("div", { className: "card-meta" }, ...xpPermanentBadges)
            : el(
                "span",
                { className: "badge" },
                `${xpStatus.claimed_milestones.length} Bonus${xpStatus.claimed_milestones.length === 1 ? "" : "es"} Claimed`
              )
        ),
        xpProgressBlock,
        xpMilestoneBanner,
        xpBonusNoticeEl,
        sheet.id ? xpAwardForm : null,
        xpHistoryBlock
      );

      const mutationsPanel = el(
        "section",
        { className: "panel" },
        el(
          "div",
          { className: "char-mutations-grid" },
          renderMutationsList(el, "Physical Mutations", draft.physical_mutations),
          renderMutationsList(el, "Mental Mutations", draft.mental_mutations)
        )
      );

      const invPanel = el(
        "section",
        { className: "panel" },
        el("h3", {}, "Inventory & Gear"),
        invListEl,
        invAddForm
      );

      const narrativePanel = el(
        "section",
        { className: "panel char-narrative-panel" },
        el(
          "div",
          { className: "char-field" },
          el(
            "div",
            { className: "char-field-head" },
            el("label", {}, "Backstory"),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-chip btn-sm",
                onClick: pasteBackstoryIntoSheet,
              },
              "Paste from Clipboard"
            )
          ),
          backstoryTextarea
        ),
        el("div", { className: "char-field" }, el("label", {}, "Campaign Notes"), notesTextarea)
      );

      const campaignJournalEl = renderCampaignJournal(el, sheet.campaign_journal);
      const genLogEl = renderGenerationLog(el, draft.generation_log);
      const sheetNodes = [
        topBar,
        el("section", { className: "panel" }, sheetMain),
        experiencePanel,
        gearPanel,
        companionsPanel,
        survivalPanel,
        mutationsPanel,
        invPanel,
        narrativePanel,
        aiPanel,
        campaignJournalEl,
        genLogEl,
      ].filter(Boolean);
      target.append(...sheetNodes);
    }

    function renderRosterTab(target) {
      if (state.selectedSheet) {
        renderPlaySheet(target, state.selectedSheet);
        return;
      }

      renderBanners(target);

      const searchInput = el("input", {
        type: "search",
        placeholder: "Search characters by name, mutation, or backstory…",
        value: state.searchQuery,
      });

      const typeFilterSelect = el(
        "select",
        {},
        el("option", { value: "", selected: state.typeFilter === "" }, "All types"),
        ...CHARACTER_TYPES.map((t) =>
          el("option", { value: t, selected: state.typeFilter === t }, t)
        )
      );

      const countEl = el("p", { className: "count" }, `${state.roster.length} characters`);
      const grid = el("div", { className: "grid" });

      function paintCards() {
        clearEl(grid);
        countEl.textContent = `${state.roster.length} character${state.roster.length === 1 ? "" : "s"}`;
        if (!state.roster.length) {
          grid.append(
            el(
              "p",
              { className: "empty" },
              "No characters match this filter. Switch to the Generator tab to roll one."
            )
          );
          return;
        }
        for (const item of state.roster) {
          const media = item.portrait_url
            ? el("img", { src: item.portrait_url, alt: item.name, loading: "lazy" })
            : el(
                "div",
                { className: "char-card-placeholder" },
                el("span", { className: "muted" }, item.character_type)
              );

          const card = el(
            "button",
            {
              type: "button",
              className: "card",
              onClick: () => openCharacterSheet(item.id),
            },
            media,
            el(
              "span",
              { className: "card-copy" },
              el("span", { className: "card-name" }, item.name),
              el(
                "span",
                { className: "card-species" },
                `${item.character_type}${item.base_animal_species ? ` · ${item.base_animal_species}` : ""}`
              ),
              el(
                "span",
                { className: "card-meta" },
                el("span", { className: "badge badge-gold" }, `HP ${item.current_hp}/${item.max_hp}`),
                el("span", { className: "badge" }, `AC ${item.armor_class}`),
                el("span", { className: "badge" }, `${item.mutation_count} mut`)
              )
            )
          );
          grid.append(card);
        }
      }

      let debounceId = null;
      async function triggerFilter() {
        state.searchQuery = searchInput.value;
        state.typeFilter = typeFilterSelect.value;
        try {
          await loadRoster();
          paintCards();
        } catch (err) {
          state.errorBanner = err.message;
          renderBody();
        }
      }

      searchInput.addEventListener("input", () => {
        clearTimeout(debounceId);
        debounceId = setTimeout(triggerFilter, 180);
      });
      typeFilterSelect.addEventListener("change", triggerFilter);

      const toolbar = el(
        "section",
        { className: "toolbar" },
        el(
          "div",
          { className: "toolbar-inner" },
          el(
            "div",
            { className: "toolbar-controls" },
            el("div", { className: "field-inline field-search" }, searchInput),
            el("div", { className: "field-inline field-species" }, typeFilterSelect)
          ),
          countEl
        )
      );

      paintCards();
      target.append(toolbar, grid);
    }

    function renderBody() {
      updateTabAria();
      clearEl(bodyHost);
      if (state.activeTab === "generator") {
        renderGeneratorTab(bodyHost);
      } else {
        renderRosterTab(bodyHost);
      }
    }

    try {
      const loadTasks = [loadRoster()];
      if (!cachedArtifactNames) {
        loadTasks.push(
          apiJson("/api/artifacts")
            .then((res) => {
              if (res && Array.isArray(res.items)) {
                cachedArtifactNames = new Set(
                  res.items.map((i) => String(i.name || "").trim().toLowerCase())
                );
              }
            })
            .catch(() => {})
        );
      }
      await Promise.all(loadTasks);
    } catch (err) {
      state.errorBanner = err.message;
    }
    renderBody();
  },
};
