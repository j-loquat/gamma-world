/**
 * Gamma World 1st Edition Companion — Explorer Onboarding, Roster, Creator & Play Sheet.
 *
 * Handles subroutes:
 *   - #explorer / #explorer/sheet (auto-opens active Explorer Play Sheet immediately)
 *   - #explorer/welcome           (first-run Camp Welcome hero with classic cover art)
 *   - #explorer/roster            (visual portrait Explorer Picker with rich telemetry)
 *   - #explorer/create            (streamlined 1978 Method 1/2 Generator + Offline Bio + Starter Kit)
 *
 * Strictly zero-CDN, zero-innerHTML, and never passes null to native append().
 */

import {
  buildItemIcon,
  clearEl,
  computePendingMilestoneCount,
  copyTextToClipboard,
  countUnidentifiedRelics,
  el,
  formatItemShotsLabel,
  getActiveCompanion,
  getCompanionCurrentHp,
  getCompanionMaxHp,
  getInitials,
  isExplorerAtHaven,
  isExplorerFallen,
  isUnidentifiedRelicName,
  parseConditionFromNotes,
  renderStatusPill,
  resolveCompanionPortraitUrl,
  showToast,
} from "/web/js/ui_shared.js?v=20";
import { openFieldArtifactExaminerModal } from "/web/js/modules/artifact_lab.js?v=20";
import {
  hasActiveSoloCampaign,
  renderCampaignControlCard,
} from "/web/js/modules/campaign_ui.js?v=20";
import {
  countLogisticsCellsAndClips,
  fetchLogisticsStatus,
  renderCompanionBondPanel,
} from "/web/js/modules/logistics_ui.js?v=20";
import {
  downloadExplorerBundle,
  openCharacterDossierPrintModal,
  openChronicleZineModal,
  openImportExplorerBundleModal,
} from "/web/js/modules/dossier_print_ui.js?v=20";

const CHARACTER_TYPES = [
  "Pure Strain Human",
  "Humanoid",
  "Mutated Animal",
  "Sentient Plant",
];
const TIME_FIELD_MANIPULATION = "Time Field Manipulation";
const HEIGHTENED_INTELLIGENCE = "Heightened Intelligence";
const REPAIRABLE_CONDITIONS = new Set(["Obviously Broken", "Poor", "Fair", "Good"]);
const BASE_XP_MILESTONES = [
  3000, 6000, 12000, 25000, 50000, 100000, 200000, 500000, 1000000,
];
const MAX_PORTRAIT_CLIENT_BYTES = 8 * 1024 * 1024;
const ALLOWED_PORTRAIT_MIME_TYPES = new Set([
  "image/png",
  "image/jpeg",
  "image/webp",
  "image/gif",
]);

const PLAY_EDITABLE_FIELDS = new Set(["name", "origin", "backstory", "notes", "stage_id"]);
const REFEREE_EDITABLE_FIELDS = new Set([
  "name",
  "origin",
  "backstory",
  "notes",
  "stage_id",
  "current_hp",
  "max_hp",
  "armor_class",
  "xp",
  "domars",
  "gold",
  "inventory",
]);

const OUTFITTER_CATEGORIES = [
  { key: "primitive_weapons", label: "Primitive Weapons", isArmor: false },
  { key: "primitive_armors", label: "Primitive Armor", isArmor: true },
  { key: "artifact_weapons", label: "Artifact Weapons", isArmor: false },
  { key: "artifact_armors", label: "Artifact Armor", isArmor: true },
];

let cachedOutfitter = null;
let cachedArtifactNames = null;

function playSfx(ctx, cue) {
  try {
    if (ctx?.audio && typeof ctx.audio.playSfx === "function") {
      ctx.audio.playSfx(cue);
    }
  } catch {
    // ignore audio errors
  }
}

function formatXpNumber(value) {
  return Math.max(0, Math.floor(Number(value || 0))).toLocaleString("en-US");
}

function fmtSigned(value) {
  const n = Number(value || 0);
  if (n > 0) return `+${n}`;
  return String(n);
}

function normalizeName(str) {
  return String(str || "").trim().toLowerCase();
}

function slugifyName(str) {
  return normalizeName(str)
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

function stripParens(str) {
  return normalizeName(str).replace(/\s*\([^)]*\)/g, "").trim();
}

function matchEquippableCatalogEntry(catalog, itemName) {
  if (!catalog || !itemName) return null;
  const target = normalizeName(itemName);
  if (!target || isUnidentifiedRelicName(target)) return null;
  const slugTarget = slugifyName(target);

  if (
    catalog.shield &&
    (target === "shield" || target === "wooden shield" || target === "metal shield")
  ) {
    return { kind: "shield", item: catalog.shield };
  }

  for (const group of ["primitive_weapons", "artifact_weapons"]) {
    const list = Array.isArray(catalog[group]) ? catalog[group] : [];
    for (const entry of list) {
      const idLow = normalizeName(entry.id);
      const nameLow = normalizeName(entry.name);
      const baseLow = stripParens(entry.name);
      if (
        target === idLow ||
        target === nameLow ||
        target === baseLow ||
        slugTarget === idLow
      ) {
        return { kind: "weapon", item: entry };
      }
    }
  }

  for (const group of ["primitive_armors", "artifact_armors"]) {
    const list = Array.isArray(catalog[group]) ? catalog[group] : [];
    for (const entry of list) {
      const idLow = normalizeName(entry.id);
      const nameLow = normalizeName(entry.name);
      const baseLow = stripParens(entry.name);
      if (
        target === idLow ||
        target === nameLow ||
        target === baseLow ||
        slugTarget === idLow
      ) {
        return { kind: "armor", item: entry };
      }
    }
  }

  if (target === "armor") {
    const sheath = (catalog.primitive_armors || []).find(
      (a) => normalizeName(a.id) === "sheath-metal-armor"
    );
    if (sheath) return { kind: "armor", item: sheath };
  }
  return null;
}

function computeLocalExperienceStatus(sheet) {
  const xp = Math.max(0, Math.floor(Number(sheet?.xp || 0)));
  const earned = [];
  for (const m of BASE_XP_MILESTONES) {
    if (xp >= m) earned.push(m);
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

function hasInventoryItem(inventory, targetName) {
  const norm = normalizeName(targetName);
  if (!norm || !Array.isArray(inventory)) return false;
  return inventory.some(
    (item) =>
      item && normalizeName(item.name) === norm && Number(item.quantity ?? 0) > 0
  );
}

function hasMediKit(inventory) {
  return (
    hasInventoryItem(inventory, "Medi-Kit") ||
    hasInventoryItem(inventory, "Medikit") ||
    hasInventoryItem(inventory, "Medical Kit")
  );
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
    const imgType = item.types.find(
      (t) => ALLOWED_PORTRAIT_MIME_TYPES.has(t) || t.startsWith("image/")
    );
    if (imgType) {
      const blob = await item.getType(imgType);
      const ext = imgType.split("/")[1] || "png";
      return new File([blob], `pasted-portrait.${ext}`, { type: imgType });
    }
  }
  return null;
}

function createPortraitDropzone({
  initialUrl = null,
  altText = "Explorer portrait",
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
          el("span", { className: "muted" }, getInitials(altText))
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
    const imgItem = items.find(
      (item) => item.kind === "file" && item.type.startsWith("image/")
    );
    if (imgItem) {
      event.preventDefault();
      ingestImageFile(imgItem.getAsFile(), "clipboard image");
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
    getPendingDataUrl: () => currentPending,
  };
}

function renderAttributesAndModifiers(attributes, modifiers) {
  if (!attributes || !modifiers) return null;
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
        el("strong", { className: "char-stat-val" }, String(val ?? 10)),
        el("span", { className: "char-stat-label" }, label)
      )
    )
  );

  const modItems = [
    ["IN Artifact Roll", fmtSigned(modifiers.in_artifact_mod)],
    ["DX To-Hit", fmtSigned(modifiers.dx_to_hit_mod)],
    ["PS Damage", fmtSigned(modifiers.ps_damage_mod)],
    ["CH Reaction", fmtSigned(modifiers.ch_reaction_mod)],
    ["Max Followers", String(modifiers.ch_max_followers ?? 0)],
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

function renderMutationsList(title, mutations) {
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

function renderGenerationLog(lines) {
  if (!lines || lines.length === 0) return null;
  return el(
    "details",
    { className: "char-log-drawer" },
    el("summary", {}, `1978 Generation Log (${lines.length} steps)`),
    el("ul", { className: "char-log-list" }, ...lines.map((line) => el("li", {}, line)))
  );
}

function buildHpBar(curHp, maxHp, compact = false) {
  const safeMax = Math.max(1, Number(maxHp || 1));
  const safeCur = Math.max(0, Number(curHp || 0));
  const pct = Math.max(0, Math.min(100, Math.round((safeCur / safeMax) * 100)));
  const tone = safeCur <= 0 || pct <= 25 ? "hp-danger" : pct <= 50 ? "hp-warn" : "hp-ok";

  return el(
    "div",
    { className: "companion-meter-block", style: compact ? "gap: 3px;" : "" },
    el(
      "div",
      { className: "companion-meter-head" },
      el("span", { className: "companion-meter-label" }, safeCur <= 0 ? "FALLEN" : "HP"),
      el("strong", { className: `companion-meter-val ${tone}` }, `${safeCur}/${safeMax}`)
    ),
    el(
      "div",
      {
        className: "companion-hp-track",
        role: "progressbar",
        "aria-label": "Hit points",
        "aria-valuenow": String(safeCur),
        "aria-valuemin": "0",
        "aria-valuemax": String(safeMax),
      },
      el("div", { className: `companion-hp-fill ${tone}`, style: `width: ${pct}%;` })
    )
  );
}

export const charactersModule = {
  title: "Explorer",

  async mount(container, ctx) {
    const { apiJson } = ctx;

    if (ctx.setAtmosphericContext) {
      ctx.setAtmosphericContext({ location: "haven" });
    }

    const rawSub = normalizeName(ctx.subroute);
    let initialView = "sheet";
    if (rawSub === "welcome") initialView = "welcome";
    else if (rawSub === "roster") initialView = "roster";
    else if (rawSub === "create") initialView = "create";
    else initialView = "sheet";

    const state = {
      view: initialView, // "welcome" | "roster" | "create" | "sheet"
      sheetTab: "overview", // "overview" | "gear" | "mutations" | "journal"
      roster: [],
      searchQuery: "",
      typeFilter: "",
      selectedSheet: null,
      loadedCharId: null,
      loadSeq: 0,
      draft: null,
      draftCharId: null,
      dirtyFields: new Set(),
      pendingPortraitB64: null,
      outfitterOpen: false,
      outfitterCategory: "primitive_weapons",
      xpBonusNotice: null,
      confirmDelete: false,
      // Generator state
      genStatus: "idle", // "idle" | "pending_choices" | "complete"
      genName: "",
      genCharType: "Humanoid",
      genSpecies: "",
      genAttrMethod: "4d6_drop_lowest",
      genMutMethod: "method_1",
      genChooseDefects: false,
      genIntermediate: null,
      genCharacter: null,
      genQuirk: "",
      genPortraitB64: null,
      genIncludeStarterKit: true,
      selectablePhysical: [],
      selectableMental: [],
      selectablePhysicalDefects: [],
      selectableMentalDefects: [],
      selectablePlant: [],
      selectablePlantDefects: [],
      slotSelections: {},
      logistics: null,
      logisticsCharId: null,
      logisticsLoadedKey: null,
      logisticsErrorKey: null,
      logisticsLoading: false,
      busy: false,
      statusBanner: "",
      errorBanner: "",
    };

    const bodyHost = el("div", { className: "characters-body haven-stage" });
    clearEl(container);
    container.append(bodyHost);

    let isMounted = true;

    async function loadRoster() {
      const params = new URLSearchParams();
      if (state.searchQuery.trim()) params.set("q", state.searchQuery.trim());
      if (state.typeFilter) params.set("type", state.typeFilter);
      const qs = params.toString() ? `?${params.toString()}` : "";
      const list = await apiJson(`/api/characters${qs}`);
      state.roster = Array.isArray(list) ? list : [];
      return state.roster;
    }

    async function loadOutfitterAndArtifacts() {
      const tasks = [];
      if (!cachedOutfitter) {
        tasks.push(
          apiJson("/api/combat/outfitter")
            .then((res) => {
              if (res) cachedOutfitter = res;
            })
            .catch(() => {})
        );
      }
      if (!cachedArtifactNames) {
        tasks.push(
          apiJson("/api/artifacts")
            .then((res) => {
              if (res && Array.isArray(res.items)) {
                cachedArtifactNames = new Set(
                  res.items.map((i) => normalizeName(i.name))
                );
              }
            })
            .catch(() => {})
        );
      }
      if (tasks.length > 0) await Promise.all(tasks);
    }

    function isRefereeMode() {
      return Boolean(
        (ctx.getAppMode && ctx.getAppMode() === "referee") || ctx.mode === "referee"
      );
    }

    function setLoadedSheet(sheet) {
      state.selectedSheet = sheet;
      state.loadedCharId = sheet?.id || null;
      state.draft = sheet ? structuredClone(sheet) : null;
      state.draftCharId = sheet?.id || null;
      state.dirtyFields = new Set();
      state.pendingPortraitB64 = null;
      state.confirmDelete = false;
      if (state.logisticsCharId !== (sheet?.id || null)) {
        state.logistics = null;
        state.logisticsCharId = null;
        state.logisticsLoadedKey = null;
        state.logisticsErrorKey = null;
      }
    }

    function mergeServerSheetPreservingOtherDirty(updatedSheet, clearedKeys = []) {
      if (!updatedSheet || !updatedSheet.id) return;
      const prevDraft =
        state.draft && state.draftCharId === updatedSheet.id ? state.draft : null;
      const nextDirty = new Set(state.dirtyFields);
      for (const key of clearedKeys) {
        nextDirty.delete(key);
        if (key === "portrait_base64") {
          state.pendingPortraitB64 = null;
        }
      }
      const nextDraft = structuredClone(updatedSheet);
      if (prevDraft) {
        for (const key of nextDirty) {
          if (key === "portrait_base64") continue;
          if (key in prevDraft) {
            nextDraft[key] =
              typeof prevDraft[key] === "object" && prevDraft[key] !== null
                ? structuredClone(prevDraft[key])
                : prevDraft[key];
          }
        }
      }
      state.selectedSheet = updatedSheet;
      state.loadedCharId = updatedSheet.id;
      state.draft = nextDraft;
      state.draftCharId = updatedSheet.id;
      state.dirtyFields = nextDirty;
      state.confirmDelete = false;
      if (ctx.refreshActiveExplorerHud) {
        ctx.refreshActiveExplorerHud(updatedSheet);
      }
    }

    async function loadLogisticsForSheet(sheet) {
      const charId = sheet?.id;
      if (!charId || !isMounted || state.logisticsLoading) return;
      const rev = Number.isInteger(Number(sheet.inventory_revision))
        ? Number(sheet.inventory_revision)
        : 0;
      const key = `${charId}:${rev}`;
      if (state.logisticsLoadedKey === key && state.logisticsCharId === charId && state.logistics) {
        return;
      }
      if (state.logisticsErrorKey === key) return;
      state.logisticsLoading = true;
      try {
        const data = await fetchLogisticsStatus(ctx, charId);
        const activeIdNow = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
        if (!isMounted || (activeIdNow && activeIdNow !== charId) || state.selectedSheet?.id !== charId) {
          return;
        }
        state.logistics = data;
        state.logisticsCharId = charId;
        state.logisticsLoadedKey = key;
        state.logisticsErrorKey = null;
        if (state.view === "sheet" && state.sheetTab === "overview") {
          renderBody();
        }
      } catch {
        if (isMounted) {
          state.logisticsErrorKey = key;
        }
      } finally {
        state.logisticsLoading = false;
      }
    }

    async function loadSheetForChar(charId, fallbackSheet = null) {
      if (!charId) {
        setLoadedSheet(null);
        renderBody();
        return null;
      }
      const seq = ++state.loadSeq;
      const targetCharId = charId;
      state.loadedCharId = null;
      try {
        const fresh = await apiJson(`/api/characters/${encodeURIComponent(targetCharId)}`).catch(
          () => fallbackSheet
        );
        const activeIdNow = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
        if (!isMounted || seq !== state.loadSeq || (activeIdNow && activeIdNow !== targetCharId)) {
          return null;
        }
        if (fresh && fresh.id === targetCharId) {
          setLoadedSheet(fresh);
          if (ctx.refreshActiveExplorerHud) {
            ctx.refreshActiveExplorerHud(fresh);
          }
          loadLogisticsForSheet(fresh);
        }
        renderBody();
        return fresh;
      } catch (err) {
        const activeIdNow = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
        if (!isMounted || seq !== state.loadSeq || (activeIdNow && activeIdNow !== targetCharId)) {
          return null;
        }
        state.errorBanner = err.message || "Failed to load explorer sheet.";
        renderBody();
        return null;
      }
    }

    function guardSheetActionChar(expectedCharId) {
      const activeId = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
      const actionCharId = state.loadedCharId || expectedCharId || null;
      if (!actionCharId || (activeId && actionCharId !== activeId)) {
        if (activeId && isMounted) {
          showToast("Active explorer changed — reloading Explorer Sheet.", "warn", 2600);
          loadSheetForChar(activeId, ctx.getActiveCharacter ? ctx.getActiveCharacter() : null);
        }
        return null;
      }
      return actionCharId;
    }

    async function syncAfterSheetMutation(
      updatedSheet,
      { refreshGlobalRoster = true, clearedKeys = null } = {}
    ) {
      if (updatedSheet && updatedSheet.id) {
        if (Array.isArray(clearedKeys)) {
          mergeServerSheetPreservingOtherDirty(updatedSheet, clearedKeys);
        } else {
          setLoadedSheet(updatedSheet);
          if (ctx.refreshActiveExplorerHud) {
            ctx.refreshActiveExplorerHud(updatedSheet);
          }
        }
      }
      if (refreshGlobalRoster && ctx.refreshRoster) {
        ctx.refreshRoster().catch(() => {});
      }
      loadRoster().catch(() => {});
    }

    function switchView(nextView) {
      state.view = nextView;
      state.errorBanner = "";
      state.statusBanner = "";
      const targetHash = `#explorer/${nextView}`;
      try {
        if (window.location.hash !== targetHash) {
          window.history.replaceState(null, "", targetHash);
        }
      } catch {
        // ignore
      }
      playSfx(ctx, "panel_shift");
      renderBody();
    }

    function renderBanners(target) {
      if (state.errorBanner) {
        target.append(
          el("div", { className: "char-banner char-banner-error", role: "alert" }, state.errorBanner)
        );
      }
      if (state.statusBanner) {
        target.append(
          el("div", { className: "char-banner char-banner-ok", role: "status" }, state.statusBanner)
        );
      }
    }

    /* ==================== SUBROUTE 1: CAMP WELCOME ==================== */

    function renderWelcomeView(target) {
      const hasRoster = state.roster.length > 0;
      const activeChar = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;

      const pillars = [
        {
          icon: "⚔",
          title: "Roll & Equip Your Explorer",
          desc: "Generate a Pure Strain Human, Humanoid, Mutated Animal, or Sentient Plant with 1978 tables and Haven's free Frontier Starter Kit.",
        },
        {
          icon: "⬡",
          title: "Chart the Crazy 2471 Wasteland",
          desc: "Traverse 37-hex frontier sectors, brave glowing Deathlands, outwit Cryptic Alliances, and battle mutant beasts & Ancient robots.",
        },
        {
          icon: "★",
          title: "Return Home to Haven & Grow Stronger",
          desc: "Examine mystery relics at Haven's bench, sell pre-Collapse oddities to Old Rustjaw, claim 1978 XP bonuses, and recruit a companion robot.",
        },
      ];

      const pillarGrid = el(
        "div",
        {
          style:
            "display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 10px; margin-top: 6px;",
        },
        ...pillars.map((p) =>
          el(
            "div",
            {
              style:
                "padding: 11px 12px; border-radius: 8px; border: 1px solid rgba(215, 180, 120, 0.25); background: rgba(12, 19, 15, 0.72);",
            },
            el(
              "div",
              { style: "display: flex; align-items: center; gap: 7px; margin-bottom: 4px;" },
              el("span", { style: "color: var(--gold); font-size: 1rem;" }, p.icon),
              el("strong", { style: "font-size: 0.88rem; color: #f6e7c4;" }, p.title)
            ),
            el("p", { className: "muted", style: "margin: 0; font-size: 0.8rem; line-height: 1.42;" }, p.desc)
          )
        )
      );

      const actionButtons = [
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            style: "padding: 11px 18px; font-size: 0.96rem;",
            onClick: () => ctx.navigate("#explorer/create"),
          },
          hasRoster ? "+ Roll a New Explorer →" : "Create Your First Explorer →"
        ),
      ];

      if (hasRoster) {
        actionButtons.push(
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary",
              onClick: () => ctx.navigate("#explorer/roster"),
            },
            `Choose Existing Explorer (${state.roster.length})`
          )
        );
      }

      if (activeChar && activeChar.id) {
        actionButtons.push(
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary",
              onClick: () =>
                ctx.navigate(activeChar.expedition_state ? "#wasteland" : "#haven"),
            },
            activeChar.expedition_state
              ? `Resume ${activeChar.name}'s Sector`
              : `Enter Haven as ${activeChar.name}`
          )
        );
      }

      actionButtons.push(
        el(
          "button",
          {
            type: "button",
            id: "roster-import-bundle-btn",
            className: "btn btn-secondary",
            onClick: () =>
              openImportExplorerBundleModal({
                ctx,
                onImported: async (importedChar) => {
                  await loadRoster().catch(() => {});
                  if (importedChar) {
                    setLoadedSheet(importedChar);
                    switchView("sheet");
                  }
                },
              }),
          },
          "📥 Import Explorer Bundle"
        )
      );

      const heroSection = el(
        "section",
        { className: "welcome-hero" },
        el(
          "div",
          { className: "welcome-grid" },
          el(
            "div",
            { className: "welcome-copy" },
            el("p", { className: "eyebrow", style: "margin: 0;" }, "Gamma World · 1st Edition · 2471 AD"),
            el("h1", {}, "Welcome to the Ruins of 2471"),
            el(
              "p",
              { className: "welcome-lead" },
              "One hundred and fifty years after the Shadow Years shattered the old world, strange mutants, pure strain humans, and sentient beasts step beyond the lantern-lit palisades of Haven Outpost to uncover forgotten Ancient technology."
            ),
            pillarGrid,
            el("div", { className: "welcome-actions" }, ...actionButtons)
          ),
          el(
            "div",
            { className: "welcome-cover-wrap" },
            el("img", {
              className: "welcome-cover-art",
              src: "/assets/images/ui/cover-art.png",
              alt: "Gamma World 1978 wasteland explorer cover art",
              loading: "eager",
            })
          )
        )
      );

      target.append(heroSection);
    }

    /* ==================== SUBROUTE 2: EXPLORER ROSTER PICKER ==================== */

    function renderRosterView(target) {
      renderBanners(target);

      const activeId = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id : null;

      const headerBar = el(
        "section",
        { className: "panel", style: "padding: 14px 18px;" },
        el(
          "div",
          { className: "char-sheet-header" },
          el(
            "div",
            {},
            el("p", { className: "eyebrow", style: "margin: 0;" }, "Haven Camp Roster"),
            el("h1", { style: "margin: 2px 0 0; font-size: 1.45rem;" }, "Choose Your Explorer")
          ),
          el(
            "div",
            { className: "card-meta" },
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary",
                onClick: () => ctx.navigate("#explorer/create"),
              },
              "+ Roll New Explorer"
            ),
            el(
              "button",
              {
                type: "button",
                id: "roster-import-bundle-btn",
                className: "btn btn-secondary",
                onClick: () =>
                  openImportExplorerBundleModal({
                    ctx,
                    onImported: async (importedChar) => {
                      await loadRoster().catch(() => {});
                      if (importedChar) {
                        setLoadedSheet(importedChar);
                      }
                      renderView();
                    },
                  }),
              },
              "📥 Import Explorer Bundle"
            ),
            activeId
              ? el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary",
                    onClick: () => ctx.navigate("#explorer/sheet"),
                  },
                  "Active Sheet"
                )
              : null
          )
        )
      );

      const searchInput = el("input", {
        type: "search",
        placeholder: "Search explorers by name, origin, mutation, or backstory…",
        value: state.searchQuery,
      });

      const typeFilterSelect = el(
        "select",
        { "aria-label": "Filter by character type" },
        el("option", { value: "", selected: state.typeFilter === "" }, "All types"),
        ...CHARACTER_TYPES.map((t) =>
          el("option", { value: t, selected: state.typeFilter === t }, t)
        )
      );

      const countEl = el("p", { className: "count" }, `${state.roster.length} explorers`);
      const grid = el(
        "div",
        {
          style:
            "display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 16px;",
        }
      );

      function paintCards() {
        clearEl(grid);
        countEl.textContent = `${state.roster.length} explorer${state.roster.length === 1 ? "" : "s"}`;

        if (state.roster.length === 0) {
          grid.append(
            el(
              "section",
              { className: "panel", style: "grid-column: 1 / -1; text-align: center; padding: 28px;" },
              el("h2", { style: "margin-top: 0;" }, "No Explorers Match"),
              el(
                "p",
                { className: "muted" },
                "Clear your search filter or roll a brand-new 1978 Gamma World pioneer."
              ),
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-primary",
                  onClick: () => ctx.navigate("#explorer/create"),
                },
                "+ Roll New Explorer"
              )
            )
          );
          return;
        }

        for (const item of state.roster) {
          const isActive = item.id === activeId;
          const titles = Array.isArray(item.explorer_titles) ? item.explorer_titles : [];
          const primaryTitle = titles.length > 0 ? titles[titles.length - 1] : null;
          const pendingXp = Number(item.pending_milestones || 0);
          const relicCount = Number(item.unidentified_relic_count || 0);
          const hazardCount = Number(item.active_hazard_count || 0);
          const expCompleted = Number(item.expeditions_completed || 0);

          const avatarNode = item.portrait_url
            ? el("img", {
                src: item.portrait_url,
                alt: item.name,
                loading: "lazy",
                style:
                  "width: 72px; height: 72px; border-radius: 10px; object-fit: cover; border: 1.5px solid rgba(215, 180, 120, 0.55); flex-shrink: 0;",
              })
            : el(
                "div",
                {
                  style:
                    "width: 72px; height: 72px; border-radius: 10px; border: 1.5px solid rgba(215, 180, 120, 0.4); background: #0d1510; display: flex; align-items: center; justify-content: center; font-family: Georgia, serif; font-size: 1.35rem; color: var(--gold); flex-shrink: 0;",
                },
                getInitials(item.name)
              );

          const statusPills = [];
          if (item.has_active_campaign) {
            statusPills.push(
              renderStatusPill(
                item.campaign_act ? `Campaign · Act ${item.campaign_act}` : "Active Campaign",
                "gold"
              )
            );
          } else {
            statusPills.push(renderStatusPill("Free Explorer", "muted"));
          }
          if (pendingXp > 0) {
            statusPills.push(
              renderStatusPill(
                `★ BONUS READY${pendingXp > 1 ? ` (${pendingXp})` : ""}`,
                "pulse"
              )
            );
          }
          if (item.has_expedition) {
            statusPills.push(
              renderStatusPill(`⚑ ${item.active_sector || "Active Sector"}`, "ok")
            );
          }
          if (item.companion_name) {
            statusPills.push(renderStatusPill(`⚙ ${item.companion_name}`, "barrier"));
          }
          if (relicCount > 0) {
            statusPills.push(
              renderStatusPill(`❖ ${relicCount} Relic${relicCount === 1 ? "" : "s"}`, "gold")
            );
          }
          if (hazardCount > 0) {
            statusPills.push(
              renderStatusPill(`☢ ${hazardCount} Hazard${hazardCount === 1 ? "" : "s"}`, "danger")
            );
          }
          if (expCompleted > 0) {
            statusPills.push(
              renderStatusPill(
                `${expCompleted} Run${expCompleted === 1 ? "" : "s"}`,
                "default"
              )
            );
          }

          const card = el(
            "article",
            {
              className: "panel",
              style: [
                "display: flex; flex-direction: column; gap: 11px;",
                isActive
                  ? "border-color: var(--gold); box-shadow: 0 0 0 1px rgba(215, 180, 120, 0.35);"
                  : "",
              ].join(" "),
            },
            el(
              "div",
              { style: "display: flex; align-items: flex-start; gap: 12px;" },
              avatarNode,
              el(
                "div",
                { style: "min-width: 0; flex: 1 1 auto;" },
                el(
                  "div",
                  { className: "card-meta", style: "margin-bottom: 3px;" },
                  el("strong", { style: "font-size: 1.08rem; color: #f8e8c4;" }, item.name),
                  isActive ? el("span", { className: "badge badge-gold" }, "Active") : null
                ),
                primaryTitle
                  ? el("div", { style: "margin-bottom: 4px;" }, el("span", { className: "badge badge-gold" }, primaryTitle))
                  : null,
                el(
                  "div",
                  { className: "muted", style: "font-size: 0.82rem;" },
                  `${item.character_type || "Explorer"}${item.base_animal_species ? ` · ${item.base_animal_species}` : ""}`
                ),
                item.origin
                  ? el(
                      "div",
                      { style: "font-size: 0.79rem; color: var(--gold); margin-top: 2px;" },
                      item.origin
                    )
                  : null
              )
            ),
            buildHpBar(item.current_hp, item.max_hp, true),
            el(
              "div",
              { className: "card-meta" },
              el("span", { className: "badge" }, `AC ${item.armor_class ?? 10}`),
              el("span", { className: "badge badge-gold" }, `${formatXpNumber(item.domars)} Domars`),
              el("span", { className: "badge" }, `${formatXpNumber(item.xp)} XP`),
              el("span", { className: "badge" }, `${item.mutation_count ?? 0} Mut`)
            ),
            statusPills.length > 0
              ? el("div", { className: "card-meta" }, ...statusPills)
              : null,
            item.backstory_preview
              ? el(
                  "p",
                  {
                    className: "muted",
                    style:
                      "margin: 0; font-size: 0.8rem; line-height: 1.44; font-style: italic; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;",
                  },
                  item.backstory_preview
                )
              : null,
            el(
              "div",
              { className: "card-meta", style: "margin-top: auto; padding-top: 6px; justify-content: space-between;" },
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-primary btn-sm",
                  onClick: async () => {
                    playSfx(ctx, "panel_shift");
                    const sheet = await ctx.setActiveCharacter(item.id);
                    if (sheet) {
                      showToast(`Playing as ${sheet.name}`, "gold", 2600);
                      ctx.navigate(item.has_expedition || sheet.expedition_state ? "#wasteland" : "#haven");
                    }
                  },
                },
                item.has_expedition ? "Play Explorer (Resume Sector) →" : "Play Explorer (Enter Haven) →"
              ),
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary btn-sm",
                  onClick: async () => {
                    playSfx(ctx, "panel_shift");
                    const sheet = await ctx.setActiveCharacter(item.id);
                    if (sheet) {
                      setLoadedSheet(sheet);
                      switchView("sheet");
                    }
                  },
                },
                "View Sheet"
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
      target.append(headerBar, toolbar, grid);
    }

    /* ==================== SUBROUTE 3: EXPLORER CREATOR ==================== */

    function renderCreateView(target) {
      renderBanners(target);

      const headerBar = el(
        "section",
        { className: "panel", style: "padding: 14px 18px;" },
        el(
          "div",
          { className: "char-sheet-header" },
          el(
            "div",
            {},
            el("p", { className: "eyebrow", style: "margin: 0;" }, "Gamma World · 1978 1st Edition Rules"),
            el("h1", { style: "margin: 2px 0 0; font-size: 1.45rem;" }, "Roll a New Wasteland Explorer")
          ),
          el(
            "div",
            { className: "card-meta" },
            state.roster.length > 0
              ? el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    onClick: () => ctx.navigate("#explorer/roster"),
                  },
                  "← Back to Roster"
                )
              : el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    onClick: () => ctx.navigate("#explorer/welcome"),
                  },
                  "← Welcome"
                )
          )
        )
      );
      target.append(headerBar);

      const nameInput = el("input", {
        type: "text",
        id: "gen-name",
        placeholder: "e.g. Zora the Scavenger",
        value: state.genName,
        onInput: () => {
          state.genName = nameInput.value;
        },
      });

      const selectedType = state.genCharType || "Humanoid";
      const typeSelect = el(
        "select",
        { id: "gen-type" },
        ...CHARACTER_TYPES.map((t) =>
          el("option", { value: t, selected: t === selectedType }, t)
        )
      );
      typeSelect.value = selectedType;

      const speciesInput = el("input", {
        type: "text",
        id: "gen-species",
        placeholder:
          selectedType === "Sentient Plant"
            ? "e.g., Sun-Lotus Vine, Iron-Bark Oak, Briar-Fern, Thorn-Cactus"
            : "e.g. Wolf, Raccoon, Bear, Hawk",
        value: state.genSpecies,
        onInput: () => {
          state.genSpecies = speciesInput.value;
        },
      });
      const speciesLabel = el(
        "label",
        { for: "gen-species" },
        selectedType === "Sentient Plant" ? "Base Plant Species" : "Base Animal Species"
      );
      const speciesField = el(
        "div",
        {
          className: "char-field",
          hidden: selectedType !== "Mutated Animal" && selectedType !== "Sentient Plant",
        },
        speciesLabel,
        speciesInput
      );

      const selectedAttrMethod = state.genAttrMethod || "4d6_drop_lowest";
      const attrSelect = el(
        "select",
        {
          id: "gen-attr-method",
          onChange: () => {
            state.genAttrMethod = attrSelect.value;
          },
        },
        el(
          "option",
          { value: "4d6_drop_lowest", selected: selectedAttrMethod === "4d6_drop_lowest" },
          "Heroic (4d6 drop lowest)"
        ),
        el(
          "option",
          { value: "3d6", selected: selectedAttrMethod === "3d6" },
          "Classic 1E (3d6)"
        )
      );
      attrSelect.value = selectedAttrMethod;

      const selectedMutMethod = state.genMutMethod || "method_1";
      const mutSelect = el(
        "select",
        { id: "gen-mut-method" },
        el(
          "option",
          { value: "method_1", selected: selectedMutMethod === "method_1" },
          "Method 1: Random d100 Tables"
        ),
        el(
          "option",
          { value: "method_2", selected: selectedMutMethod === "method_2" },
          "Method 2: Player Choice + Referee Defects"
        )
      );
      mutSelect.value = selectedMutMethod;

      const chooseDefectsCheckbox = el("input", {
        type: "checkbox",
        id: "gen-choose-defects",
        checked: Boolean(state.genChooseDefects),
        onChange: () => {
          state.genChooseDefects = Boolean(chooseDefectsCheckbox.checked);
        },
      });
      chooseDefectsCheckbox.checked = Boolean(state.genChooseDefects);
      const chooseDefectsField = el(
        "label",
        { className: "char-checkbox-row", hidden: true },
        chooseDefectsCheckbox,
        " Pick Method 2 defects manually (Referee / Player choice)"
      );

      function syncFormVisibility() {
        state.genCharType = typeSelect.value;
        state.genMutMethod = mutSelect.value;
        const isAnimal = typeSelect.value === "Mutated Animal";
        const isPlant = typeSelect.value === "Sentient Plant";
        const isPSH = typeSelect.value === "Pure Strain Human";
        speciesField.hidden = !(isAnimal || isPlant);
        speciesLabel.textContent = isPlant ? "Base Plant Species" : "Base Animal Species";
        speciesInput.placeholder = isPlant
          ? "e.g., Sun-Lotus Vine, Iron-Bark Oak, Briar-Fern, Thorn-Cactus"
          : "e.g. Wolf, Raccoon, Bear, Hawk";
        mutSelect.disabled = isPSH;
        chooseDefectsField.hidden = isPSH || mutSelect.value !== "method_2";
      }

      typeSelect.addEventListener("change", syncFormVisibility);
      mutSelect.addEventListener("change", syncFormVisibility);
      syncFormVisibility();

      const rollBtn = el(
        "button",
        { type: "submit", className: "btn btn-primary" },
        state.genStatus === "idle" ? "Roll 1978 Explorer" : "Re-Roll Explorer"
      );

      const form = el(
        "form",
        {
          className: "panel char-gen-form",
          onSubmit: async (event) => {
            event.preventDefault();
            state.errorBanner = "";
            state.statusBanner = "";
            state.genName = nameInput.value;
            state.genCharType = typeSelect.value;
            state.genSpecies = speciesInput.value;
            state.genAttrMethod = attrSelect.value;
            state.genMutMethod = mutSelect.value;
            state.genChooseDefects = Boolean(chooseDefectsCheckbox.checked);
            rollBtn.disabled = true;
            try {
              playSfx(ctx, "dice_clack");
              const payload = {
                name: state.genName.trim(),
                character_type: state.genCharType,
                base_animal_species:
                  state.genCharType === "Mutated Animal" ||
                  state.genCharType === "Sentient Plant"
                    ? state.genSpecies.trim() || null
                    : null,
                attribute_method: state.genAttrMethod,
                mutation_method: state.genMutMethod,
                choose_defects: state.genChooseDefects,
              };
              const res = await apiJson("/api/characters/generate", {
                method: "POST",
                body: JSON.stringify(payload),
              });
              state.genStatus = res.status;
              state.genCharacter = res.character || null;
              state.genQuirk = "";
              state.genPortraitB64 = null;
              state.genIntermediate = res.intermediate || null;
              state.selectablePhysical = res.selectable_physical || [];
              state.selectableMental = res.selectable_mental || [];
              state.selectablePhysicalDefects = res.selectable_physical_defects || [];
              state.selectableMentalDefects = res.selectable_mental_defects || [];
              state.selectablePlant = res.selectable_plant || [];
              state.selectablePlantDefects = res.selectable_plant_defects || [];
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
        el("h2", {}, "Step 1 · Roll Attributes & Mutations"),
        el(
          "div",
          { className: "char-form-grid" },
          el("div", { className: "char-field" }, el("label", { for: "gen-name" }, "Explorer Name"), nameInput),
          el("div", { className: "char-field" }, el("label", { for: "gen-type" }, "Character Type"), typeSelect),
          speciesField,
          el("div", { className: "char-field" }, el("label", { for: "gen-attr-method" }, "Attribute Roll Mode"), attrSelect),
          el("div", { className: "char-field" }, el("label", { for: "gen-mut-method" }, "Mutation Method"), mutSelect)
        ),
        chooseDefectsField,
        el("div", { className: "char-form-actions" }, rollBtn)
      );

      target.append(form);

      // Method 2 Pending Mutation Slot Picker
      if (state.genStatus === "pending_choices" && state.genIntermediate) {
        const inter = state.genIntermediate;
        const previewPanel = el("section", { className: "panel char-gen-result" });
        const previewHeaderNodes = [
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
          renderAttributesAndModifiers(inter.attributes, inter.modifiers),
          el("h3", {}, "Step 2 · Resolve Method 2 Mutation Slots"),
        ].filter(Boolean);
        previewPanel.append(...previewHeaderNodes);

        const slotList = el("div", { className: "char-slot-list" });
        const assignedByCat = {
          physical: new Set(
            inter.mutation_slots
              .filter((s) => s.category === "physical" && s.assigned_mutation)
              .map((s) => s.assigned_mutation.name)
          ),
          plant: new Set(
            inter.mutation_slots
              .filter((s) => s.category === "plant" && s.assigned_mutation)
              .map((s) => s.assigned_mutation.name)
          ),
          mental: new Set(
            inter.mutation_slots
              .filter((s) => s.category === "mental" && s.assigned_mutation)
              .map((s) => s.assigned_mutation.name)
          ),
        };

        const explorerIn = Number(inter.attributes?.intelligence ?? 0);
        const hasIn18 = explorerIn >= 18;
        const mentalSlotControls = [];

        function hasHeightenedIntelligenceForSlot(excludeSlotId) {
          if (assignedByCat.mental.has(HEIGHTENED_INTELLIGENCE)) {
            return true;
          }
          return inter.mutation_slots.some(
            (s) =>
              s.category === "mental" &&
              !s.is_defect_slot &&
              s.slot_id !== excludeSlotId &&
              state.slotSelections[s.slot_id] === HEIGHTENED_INTELLIGENCE
          );
        }

        function syncMentalSlotPrereqs() {
          for (const control of mentalSlotControls) {
            const { slot, optionMeta, warningEl } = control;
            if (slot.is_defect_slot) continue;
            const eligibleForTfm =
              hasIn18 && hasHeightenedIntelligenceForSlot(slot.slot_id);
            let hasTfmOption = false;

            for (const { opt, mutation } of optionMeta) {
              if (mutation.name !== TIME_FIELD_MANIPULATION) continue;
              hasTfmOption = true;
              const prefix = mutation.number ? `${mutation.number}. ` : "";
              const alreadyAssigned = assignedByCat.mental.has(mutation.name);
              if (alreadyAssigned) {
                opt.disabled = true;
                opt.setAttribute("disabled", "");
                opt.textContent = `${prefix}${mutation.name} (already assigned)`;
              } else if (!hasIn18) {
                opt.disabled = true;
                opt.setAttribute("disabled", "");
                opt.textContent = `${prefix}${mutation.name} (requires IN 18+)`;
              } else if (!eligibleForTfm) {
                opt.disabled = true;
                opt.setAttribute("disabled", "");
                opt.textContent = `${prefix}${mutation.name} (requires Heightened Intelligence)`;
              } else {
                opt.disabled = false;
                opt.removeAttribute("disabled");
                opt.textContent = `${prefix}${mutation.name}`;
              }
            }

            const selectedTfm =
              state.slotSelections[slot.slot_id] === TIME_FIELD_MANIPULATION;
            if (selectedTfm && !eligibleForTfm) {
              warningEl.hidden = false;
              warningEl.style.setProperty("color", "var(--danger)");
              warningEl.textContent = !hasIn18
                ? `Warning: Time Field Manipulation requires IN 18+ and Heightened Intelligence (current IN is ${explorerIn}).`
                : "Warning: Time Field Manipulation requires Heightened Intelligence in another mental slot before finalizing.";
            } else if (!hasIn18) {
              warningEl.hidden = false;
              warningEl.style.removeProperty("color");
              warningEl.textContent = `1978 rule: Time Field Manipulation requires IN 18+ and Heightened Intelligence (unavailable at IN ${explorerIn}).`;
            } else if (
              hasTfmOption &&
              !eligibleForTfm &&
              state.slotSelections[slot.slot_id] !== HEIGHTENED_INTELLIGENCE
            ) {
              warningEl.hidden = false;
              warningEl.style.removeProperty("color");
              warningEl.textContent =
                "1978 rule: Select Heightened Intelligence in another mental slot to unlock Time Field Manipulation.";
            } else {
              warningEl.hidden = true;
              warningEl.style.removeProperty("color");
              warningEl.textContent = "";
            }
          }
        }

        if (
          inter.character_type === "Sentient Plant" ||
          inter.mutation_slots.some((s) => s.category === "plant")
        ) {
          slotList.append(
            el(
              "div",
              { className: "plant-type-header" },
              el("h4", { className: "plant-section-title" }, "Botanical / Vegetable Mutations"),
              el(
                "span",
                { className: "badge plant-type-badge" },
                "🌱 Natural Bark AC 8 · Daylight Photosynthesis"
              )
            )
          );
        }

        for (const slot of inter.mutation_slots) {
          const slotCard = el("div", { className: "char-slot-card" });
          const isPlantSlot =
            slot.category === "plant" ||
            (inter.character_type === "Sentient Plant" && slot.category === "physical");
          const catKey = assignedByCat[slot.category] ? slot.category : isPlantSlot ? "plant" : "physical";
          const headerText = isPlantSlot
            ? `Botanical / Vegetable Mutation Slot ${slot.slot_index}`
            : `${slot.category === "physical" ? "Physical" : "Mental"} Slot ${slot.slot_index}`;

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
              el("p", { className: "muted char-mutation-desc" }, slot.assigned_mutation.description || "")
            );
          } else {
            const plantPool = slot.is_defect_slot
              ? state.selectablePlantDefects
              : state.selectablePlant;
            const pool = isPlantSlot
              ? plantPool.length > 0
                ? plantPool
                : slot.is_defect_slot
                  ? state.selectablePhysicalDefects
                  : state.selectablePhysical
              : slot.category === "physical"
                ? slot.is_defect_slot
                  ? state.selectablePhysicalDefects
                  : state.selectablePhysical
                : slot.is_defect_slot
                  ? state.selectableMentalDefects
                  : state.selectableMental;

            const descEl = el(
              "p",
              { className: "muted char-mutation-desc" },
              "Choose a mutation to inspect its 1978 rules."
            );
            const warningEl = el("p", {
              className: "muted char-mutation-prereq",
              hidden: true,
              style: "margin: 6px 0 0; font-size: 0.82rem;",
            });
            const optionMeta = pool.map((m) => {
              const alreadyAssigned = assignedByCat[catKey].has(m.name);
              const opt = el(
                "option",
                {
                  value: m.name,
                  disabled: alreadyAssigned,
                  selected: state.slotSelections[slot.slot_id] === m.name,
                },
                `${m.number ? `${m.number}. ` : ""}${m.name}${alreadyAssigned ? " (already assigned)" : ""}`
              );
              return { opt, mutation: m };
            });

            const selectEl = el(
              "select",
              {
                className: "char-slot-select",
                dataset: { slotId: slot.slot_id },
                onChange: () => {
                  state.slotSelections[slot.slot_id] = selectEl.value;
                  const match = pool.find((m) => m.name === selectEl.value);
                  descEl.textContent = match
                    ? match.description
                    : "Choose a mutation to inspect its 1978 rules.";
                  if (slot.category === "mental" && !slot.is_defect_slot) {
                    syncMentalSlotPrereqs();
                  }
                },
              },
              el(
                "option",
                { value: "" },
                slot.is_defect_slot ? "— Select a Defect —" : "— Select a Mutation —"
              ),
              ...optionMeta.map((item) => item.opt)
            );

            if (state.slotSelections[slot.slot_id]) {
              const current = pool.find((m) => m.name === state.slotSelections[slot.slot_id]);
              if (current) descEl.textContent = current.description;
            }

            if (slot.category === "mental" && !slot.is_defect_slot) {
              mentalSlotControls.push({ slot, optionMeta, warningEl });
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
              warningEl,
              descEl
            );
          }
          slotList.append(slotCard);
        }
        syncMentalSlotPrereqs();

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
                state.statusBanner = "Mutations finalized! Add an origin & bio below, then arrive at Haven Outpost.";
                playSfx(ctx, "panel_shift");
                renderBody();
              } catch (err) {
                state.errorBanner = err.message;
                renderBody();
              } finally {
                finalizeBtn.disabled = false;
              }
            },
          },
          "Finalize Mutations →"
        );

        const logNode = renderGenerationLog(inter.generation_log);
        const appendList = [
          slotList,
          el("div", { className: "char-form-actions" }, finalizeBtn),
          logNode,
        ].filter(Boolean);
        previewPanel.append(...appendList);
        target.append(previewPanel);
      }

      // Finalized Explorer Preview, Offline 1978 Bio Generator & Starter Kit Arrival
      if (state.genStatus === "complete" && state.genCharacter) {
        const ch = state.genCharacter;

        const saveNameInput = el("input", {
          type: "text",
          value: ch.name || "",
          placeholder: "Enter explorer name…",
          onInput: () => {
            ch.name = saveNameInput.value;
          },
        });

        const genOriginInput = el("input", {
          type: "text",
          id: "gen-origin-input",
          value: ch.origin || "",
          placeholder: "e.g. Exile of the Broken Spindle · River-City Tinker",
          onInput: () => {
            ch.origin = genOriginInput.value;
          },
        });

        const genBackstoryTextarea = el(
          "textarea",
          {
            id: "gen-backstory-textarea",
            rows: "5",
            placeholder: "Click 'Generate 1978 Wasteland Origin & Bio (Offline)' or write your explorer's story…",
            onInput: () => {
              ch.backstory = genBackstoryTextarea.value;
            },
          },
          ch.backstory || ""
        );

        const genPromptBox = el("div", { className: "char-prompt-output", hidden: true });
        const genStudioFeedback = el(
          "p",
          { className: "muted char-ai-feedback", role: "status", "aria-live": "polite" },
          state.genQuirk ? `Signature Quirk: ${state.genQuirk}` : ""
        );

        const offlineBioBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            onClick: async () => {
              offlineBioBtn.disabled = true;
              genStudioFeedback.textContent = "Rolling 1978 Wasteland Origin & Bio…";
              try {
                playSfx(ctx, "dice_clack");
                const bio = await apiJson("/api/characters/generate-bio", {
                  method: "POST",
                  body: JSON.stringify({
                    name: ch.name || "",
                    character_type: ch.character_type,
                    base_animal_species: ch.base_animal_species || null,
                    physical_mutations: ch.physical_mutations || [],
                    mental_mutations: ch.mental_mutations || [],
                    attributes: ch.attributes || null,
                    apply_to_character: false,
                  }),
                });
                ch.origin = bio.origin || "";
                ch.backstory = bio.backstory || "";
                state.genQuirk = bio.quirk || "";
                genOriginInput.value = ch.origin;
                genBackstoryTextarea.value = ch.backstory;
                genStudioFeedback.textContent = bio.quirk
                  ? `Generated 1978 Bio! Quirk: ${bio.quirk}`
                  : "Generated 1978 Wasteland Origin & Bio (100% offline).";
                showToast("Generated 1978 Origin & Backstory!", "gold", 2600);
              } catch (err) {
                genStudioFeedback.textContent = err.message;
              } finally {
                offlineBioBtn.disabled = false;
              }
            },
          },
          "✦ Generate 1978 Wasteland Origin & Bio (Offline)"
        );

        async function fetchGenPrompt(kind) {
          genStudioFeedback.textContent = "Building 1E prompt…";
          try {
            const res = await apiJson("/api/characters/prompt", {
              method: "POST",
              body: JSON.stringify({ character: ch, kind }),
            });
            const copied = await copyTextToClipboard(res.prompt);
            genStudioFeedback.textContent = copied
              ? `Copied ${kind} prompt to clipboard!`
              : `Generated ${kind} prompt below.`;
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
          initialUrl: ch.portrait_url || null,
          altText: ch.name || "New Explorer",
          inputId: "gen-portrait-file",
          pendingDataUrl: state.genPortraitB64,
          hintText:
            "Optional: upload, drag & drop, or paste (Ctrl+V) a portrait image before arriving at Haven.",
          onChange: (dataUrl) => {
            state.genPortraitB64 = dataUrl;
          },
          onError: (msg) => {
            genStudioFeedback.textContent = msg;
          },
        });

        const starterKitCheckbox = el("input", {
          type: "checkbox",
          id: "gen-starter-kit",
          checked: state.genIncludeStarterKit,
          onChange: () => {
            state.genIncludeStarterKit = Boolean(starterKitCheckbox.checked);
          },
        });

        const saveBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            style: "padding: 10px 18px; font-size: 0.95rem;",
            onClick: async () => {
              state.errorBanner = "";
              saveBtn.disabled = true;
              try {
                const savePayload = {
                  character: ch,
                  include_starter_kit: Boolean(state.genIncludeStarterKit),
                };
                if (state.genPortraitB64) {
                  savePayload.portrait_base64 = state.genPortraitB64;
                }
                const saved = await apiJson("/api/characters", {
                  method: "POST",
                  body: JSON.stringify(savePayload),
                });
                state.genPortraitB64 = null;
                state.genStatus = "idle";
                state.genName = "";
                state.genCharacter = null;
                state.genIntermediate = null;
                state.genQuirk = "";
                state.slotSelections = {};
                await loadRoster();
                if (ctx.refreshRoster) {
                  await ctx.refreshRoster();
                }
                if (ctx.setActiveCharacter) {
                  await ctx.setActiveCharacter(saved.id);
                }
                if (ctx.refreshActiveExplorerHud) {
                  ctx.refreshActiveExplorerHud(saved);
                }
                playSfx(ctx, "fanfare_milestone");
                showToast(
                  `Welcome to Haven Outpost, ${saved.name}!${state.genIncludeStarterKit ? " Frontier Starter Kit equipped." : ""}`,
                  "gold",
                  4400
                );
                ctx.navigate("#haven");
              } catch (err) {
                state.errorBanner = err.message;
                renderBody();
              } finally {
                saveBtn.disabled = false;
              }
            },
          },
          "Save & Arrive at Haven Outpost →"
        );

        const genStudioSection = el(
          "div",
          { className: "char-gen-studio" },
          el("h3", { style: "margin: 0 0 6px;" }, "Origin, Backstory & Portrait Studio"),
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
                offlineBioBtn,
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    onClick: () => fetchGenPrompt("backstory"),
                  },
                  "Copy Prompt"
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
                          genStudioFeedback.textContent = "Pasted backstory from clipboard!";
                          return;
                        }
                      } catch {
                        // fallback to focus
                      }
                      genBackstoryTextarea.focus();
                      genStudioFeedback.textContent = "Press Ctrl+V (or Cmd+V) to paste backstory.";
                    },
                  },
                  "Paste"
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
                            data.detail || "API key not configured — use Offline 1978 Bio or Copy Prompt.";
                        }
                      } catch (err) {
                        genStudioFeedback.textContent = err.message;
                      }
                    },
                  },
                  "BYOK Gemini"
                )
              ),
              el(
                "div",
                { className: "char-field" },
                el("label", { for: "gen-origin-input" }, "Wasteland Origin"),
                genOriginInput
              ),
              el(
                "div",
                { className: "char-field" },
                el("label", { for: "gen-backstory-textarea" }, "Explorer Backstory"),
                genBackstoryTextarea
              ),
              genStudioFeedback,
              genPromptBox
            )
          )
        );

        const starterKitBox = el(
          "label",
          {
            className: "char-checkbox-row",
            style:
              "margin: 14px 0 4px; padding: 10px 14px; border-radius: 8px; border: 1px solid rgba(215, 180, 120, 0.4); background: rgba(215, 180, 120, 0.08);",
          },
          starterKitCheckbox,
          el(
            "span",
            {},
            el("strong", { style: "color: var(--gold);" }, " Equip Haven Frontier Starter Kit on Arrival"),
            " — Free Spear/Club, Dagger, Cured Hide/Furs Armor, Medi-Kit, Field Antidote & ≥60 Domars!"
          )
        );

        const isGenPlant = ch.character_type === "Sentient Plant";
        const completeNodes = [
          el(
            "div",
            { className: "char-sheet-header" },
            el(
              "div",
              {},
              el("h2", {}, ch.name || "Ready to Enter 2471"),
              el(
                "p",
                { className: "muted" },
                `${ch.character_type}${ch.base_animal_species ? ` · ${isGenPlant ? "Plant Species" : "Species"}: ${ch.base_animal_species}` : ""} · HP ${ch.max_hp} · AC ${ch.armor_class} · ${ch.domars} Domars`
              ),
              isGenPlant
                ? el(
                    "span",
                    { className: "badge plant-type-badge" },
                    "🌱 Natural Bark AC 8 · Daylight Photosynthesis"
                  )
                : null
            ),
            el("div", { className: "char-save-inline" }, saveNameInput, saveBtn)
          ),
          starterKitBox,
          renderAttributesAndModifiers(ch.attributes, ch.modifiers),
          el(
            "div",
            { className: "char-mutations-grid" },
            renderMutationsList(
              isGenPlant ? "Botanical / Vegetable Mutations" : "Physical Mutations",
              ch.physical_mutations
            ),
            renderMutationsList("Mental Mutations", ch.mental_mutations)
          ),
          genStudioSection,
          renderGenerationLog(ch.generation_log),
        ].filter(Boolean);

        target.append(el("section", { className: "panel char-gen-result" }, ...completeNodes));
      }
    }

    /* ==================== SUBROUTE 4: ACTIVE EXPLORER PLAY SHEET ==================== */

    function renderSheetView(target) {
      const sheet = state.selectedSheet;
      if (!sheet || !sheet.id) {
        if (state.roster.length > 0) {
          renderRosterView(target);
        } else {
          renderWelcomeView(target);
        }
        return;
      }

      if (!state.draft || state.draftCharId !== sheet.id) {
        state.draft = structuredClone(sheet);
        state.draftCharId = sheet.id;
        state.dirtyFields = new Set();
      }
      const draft = state.draft;
      const refMode = isRefereeMode();
      const allowedEditableKeys = refMode ? REFEREE_EDITABLE_FIELDS : PLAY_EDITABLE_FIELDS;

      function normalizeFieldValue(key, rawVal) {
        if (key === "armor_class") {
          const clamped = Math.max(1, Math.min(10, Number(rawVal) || 10));
          draft.armor_class = clamped;
          return clamped;
        }
        if (key === "stage_id") {
          return rawVal === "" || rawVal === null || rawVal === undefined
            ? null
            : Number(rawVal);
        }
        if (
          key === "current_hp" ||
          key === "max_hp" ||
          key === "xp" ||
          key === "domars" ||
          key === "gold"
        ) {
          return Number(rawVal);
        }
        if (key === "origin" || key === "notes" || key === "backstory") {
          return rawVal ?? "";
        }
        if (key === "name") {
          return String(rawVal || "").trim();
        }
        return rawVal;
      }

      function markDirty(key) {
        if (allowedEditableKeys.has(key)) {
          state.dirtyFields.add(key);
        }
      }

      function buildPartialPatch(explicitKeys = null, { includeStagedPortrait = true } = {}) {
        const patch = {};
        const candidateKeys = Array.isArray(explicitKeys)
          ? explicitKeys
          : Array.from(state.dirtyFields);

        for (const key of candidateKeys) {
          if (!allowedEditableKeys.has(key)) continue;
          const nextVal = normalizeFieldValue(key, draft[key]);
          if (key === "name" && !nextVal) continue;
          if (explicitKeys) {
            patch[key] = nextVal;
          } else {
            const prevVal = sheet[key] ?? null;
            if (key === "inventory") {
              if (JSON.stringify(sheet.inventory || []) !== JSON.stringify(draft.inventory || [])) {
                patch.inventory = draft.inventory;
              }
            } else if (String(prevVal) !== String(nextVal ?? null)) {
              patch[key] = nextVal;
            }
          }
        }

        if (includeStagedPortrait && state.pendingPortraitB64) {
          patch.portrait_base64 = state.pendingPortraitB64;
        }
        return patch;
      }

      async function persistPartialPatch(
        patch,
        { showFeedback = true, successLabel = null, rerender = true } = {}
      ) {
        const actionCharId = guardSheetActionChar(sheet.id);
        if (!actionCharId) return null;
        if (!patch || Object.keys(patch).length === 0) {
          return state.selectedSheet;
        }

        const updated =
          typeof ctx.updateCharacterById === "function"
            ? await ctx.updateCharacterById(actionCharId, patch)
            : await apiJson(`/api/characters/${encodeURIComponent(actionCharId)}`, {
                method: "PUT",
                body: JSON.stringify(patch),
              });

        const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
        if (!isMounted || (activeAfter && activeAfter !== actionCharId)) {
          return updated;
        }

        const clearedKeys = Object.keys(patch);
        await syncAfterSheetMutation(updated, {
          refreshGlobalRoster: typeof ctx.updateCharacterById !== "function",
          clearedKeys,
        });
        if (showFeedback) {
          playSfx(ctx, "panel_shift");
          state.statusBanner = successLabel || `Saved "${updated.name}".`;
          showToast(state.statusBanner, "ok", 2600);
        }
        if (rerender) {
          renderBody();
        }
        return updated;
      }

      async function flushDraftIfDirty() {
        const safeKeys = Array.from(state.dirtyFields).filter((k) =>
          PLAY_EDITABLE_FIELDS.has(k)
        );
        const patch = buildPartialPatch(safeKeys.length > 0 ? safeKeys : [], {
          includeStagedPortrait: true,
        });
        if (Object.keys(patch).length === 0) return state.selectedSheet || sheet;
        return await persistPartialPatch(patch, { showFeedback: false, rerender: false });
      }

      async function saveSectionNow(explicitKeys = null, { includeStagedPortrait = true, successLabel = null } = {}) {
        const patch = buildPartialPatch(explicitKeys, { includeStagedPortrait });
        if (Object.keys(patch).length === 0) {
          showToast("No unsaved changes to save.", "gold", 2200);
          return;
        }
        state.errorBanner = "";
        state.statusBanner = "";
        state.busy = true;
        renderBody();
        try {
          await persistPartialPatch(patch, {
            showFeedback: true,
            successLabel,
            rerender: false,
          });
        } catch (err) {
          state.errorBanner = err.message;
          showToast(state.errorBanner, "danger", 3400);
        } finally {
          state.busy = false;
          renderBody();
        }
      }

      async function saveSheetNow() {
        await saveSectionNow(null, { includeStagedPortrait: true });
      }

      const xpStatus = computeLocalExperienceStatus(sheet);
      const relicCount = countUnidentifiedRelics(sheet.inventory);
      const hasExp = Boolean(sheet.expedition_state);

      // Compact Top Bar with 4 Tabs + Quick Navigation Links
      const tabDefs = [
        {
          id: "overview",
          label: "Overview & XP",
          badge: xpStatus.pending_count > 0 ? `★ ${xpStatus.pending_count}` : "",
          badgeClass: "badge badge-gold",
        },
        {
          id: "gear",
          label: "Gear & Pack",
          badge: relicCount > 0 ? `❖ ${relicCount}` : "",
          badgeClass: "badge badge-gold",
        },
        {
          id: "mutations",
          label: "Mutations & Bio",
          badge: "",
          badgeClass: "badge",
        },
        {
          id: "journal",
          label: "Journal & Legacy",
          badge: (sheet.campaign_journal || []).length > 0 ? String(sheet.campaign_journal.length) : "",
          badgeClass: "badge",
        },
      ];

      const topNav = el(
        "section",
        { className: "panel", style: "padding: 12px 16px;" },
        el(
          "div",
          { className: "char-sheet-header", style: "margin-bottom: 10px;" },
          el(
            "div",
            {},
            el(
              "div",
              { className: "card-meta" },
              el("h1", { style: "margin: 0; font-size: 1.4rem; color: #f8e8c4;" }, sheet.name),
              sheet.origin
                ? el("span", { className: "badge badge-gold" }, sheet.origin)
                : null
            ),
            el(
              "div",
              { className: "muted", style: "font-size: 0.82rem; margin-top: 2px;" },
              `${sheet.character_type}${sheet.base_animal_species ? ` · ${sheet.character_type === "Sentient Plant" ? "Plant Species" : "Species"}: ${sheet.base_animal_species}` : ""}`
            ),
            sheet.character_type === "Sentient Plant"
              ? el(
                  "span",
                  { className: "badge plant-type-badge", style: "margin-top: 5px;" },
                  "🌱 Natural Bark AC 8 · Daylight Photosynthesis"
                )
              : null
          ),
          el(
            "div",
            { className: "card-meta" },
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary btn-sm",
                onClick: () => {
                  playSfx(ctx, "panel_shift");
                  ctx.navigate(hasExp ? "#wasteland" : "#haven");
                },
              },
              hasExp ? "← Back to Wasteland" : "← Return to Haven"
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary btn-sm",
                onClick: () => ctx.navigate("#explorer/roster"),
              },
              "Switch Explorer"
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary btn-sm",
                onClick: () => ctx.navigate("#explorer/create"),
              },
              "+ New Explorer"
            ),
            el(
              "button",
              {
                type: "button",
                id: "sheet-print-dossier-btn",
                className: "btn btn-secondary btn-sm",
                onClick: () =>
                  openCharacterDossierPrintModal({
                    character: state.selectedSheet || sheet,
                    ctx,
                  }),
              },
              "🖨 Print 1978 Dossier"
            ),
            el(
              "button",
              {
                type: "button",
                id: "sheet-chronicle-zine-btn",
                className: "btn btn-secondary btn-sm",
                onClick: () =>
                  openChronicleZineModal({
                    character: state.selectedSheet || sheet,
                    ctx,
                  }),
              },
              "📖 Chronicle Zine"
            ),
            el(
              "button",
              {
                type: "button",
                id: "sheet-export-bundle-btn",
                className: "btn btn-secondary btn-sm",
                onClick: async () => {
                  try {
                    const targetSheet = state.selectedSheet || sheet;
                    await downloadExplorerBundle(targetSheet.id, targetSheet.name, ctx);
                  } catch (err) {
                    showToast(err?.message || "Could not export explorer bundle.", "danger", 3400);
                  }
                },
              },
              "📦 Export Bundle"
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary btn-sm",
                disabled: state.busy,
                onClick: saveSheetNow,
              },
              "Save Changes"
            )
          )
        ),
        el(
          "nav",
          { className: "haven-district-tabs", role: "tablist", "aria-label": "Explorer Sheet Sections" },
          ...tabDefs.map((t) => {
            const active = state.sheetTab === t.id;
            return el(
              "button",
              {
                type: "button",
                role: "tab",
                "aria-selected": String(active),
                className: `haven-district-tab${active ? " is-active" : ""}`,
                onClick: () => {
                  state.sheetTab = t.id;
                  playSfx(ctx, "panel_shift");
                  renderBody();
                },
              },
              el("span", {}, t.label),
              t.badge ? el("span", { className: t.badgeClass }, t.badge) : null
            );
          })
        )
      );

      target.append(topNav);
      const campaignControlCard = renderCampaignControlCard({
        character: sheet,
        ctx,
        compact: true,
        onChanged: async ({ result }) => {
          if (result?.character) {
            await syncAfterSheetMutation(result.character);
          } else {
            await loadSheetForChar(sheet.id, null);
          }
          renderBody();
        },
      });
      if (campaignControlCard) {
        target.append(campaignControlCard);
      }
      renderBanners(target);

      /* ---------- SHEET TAB 1: OVERVIEW & XP ---------- */
      if (state.sheetTab === "overview") {
        const stats = sheet.campaign_stats || {};
        const titles = Array.isArray(sheet.explorer_titles) ? sheet.explorer_titles : [];
        const comp = getActiveCompanion(sheet);
        const hazardsCount = (sheet.active_hazards || []).filter(
          (h) => h && normalizeName(h.kind) !== "stasis"
        ).length;
        const eqWeaponsCheck = Array.isArray(sheet.equipped_weapons) ? sheet.equipped_weapons : [];
        const depletedWeaponsCount = eqWeaponsCheck.filter(
          (w) =>
            w &&
            w.max_shots !== null &&
            w.max_shots !== undefined &&
            Number(w.max_shots) > 0 &&
            w.shots_remaining !== null &&
            w.shots_remaining !== undefined &&
            Number(w.shots_remaining) < Number(w.max_shots)
        ).length;
        const ammoReadiness = countLogisticsCellsAndClips(sheet.inventory);
        const sheetRevNum = Number.isInteger(Number(sheet.inventory_revision))
          ? Number(sheet.inventory_revision)
          : 0;
        const sheetLogKey = `${sheet.id}:${sheetRevNum}`;
        if (comp && state.logisticsLoadedKey !== sheetLogKey && state.logisticsErrorKey !== sheetLogKey) {
          loadLogisticsForSheet(sheet);
        }

        const portraitThumb = sheet.portrait_url
          ? el("img", {
              src: `${sheet.portrait_url}?t=${sheet.updated_at || 1}`,
              alt: sheet.name,
              style:
                "width: 112px; height: 112px; border-radius: 12px; object-fit: cover; border: 1.5px solid rgba(215, 180, 120, 0.6); flex-shrink: 0; cursor: pointer;",
              title: "Click to update portrait in Mutations & Bio",
              onClick: () => {
                state.sheetTab = "mutations";
                playSfx(ctx, "panel_shift");
                renderBody();
              },
            })
          : el(
              "button",
              {
                type: "button",
                style:
                  "width: 112px; height: 112px; border-radius: 12px; border: 1.5px dashed rgba(215, 180, 120, 0.45); background: #0d1510; color: var(--gold); font-family: Georgia, serif; font-size: 1.8rem; cursor: pointer; flex-shrink: 0;",
                title: "Upload a portrait in Mutations & Bio",
                onClick: () => {
                  state.sheetTab = "mutations";
                  playSfx(ctx, "panel_shift");
                  renderBody();
                },
              },
              getInitials(sheet.name)
            );

        const campaignStatsGrid = el(
          "div",
          { className: "debrief-stats-grid", style: "margin-top: 10px;" },
          el(
            "div",
            { className: "debrief-stat" },
            el("span", { className: "debrief-stat-label" }, "Expeditions"),
            el("strong", { className: "debrief-stat-val" }, String(stats.expeditions_completed ?? 0))
          ),
          el(
            "div",
            { className: "debrief-stat" },
            el("span", { className: "debrief-stat-label" }, "Vaults Breached"),
            el("strong", { className: "debrief-stat-val" }, String(stats.vaults_breached ?? 0))
          ),
          el(
            "div",
            { className: "debrief-stat" },
            el("span", { className: "debrief-stat-label" }, "Combats Won"),
            el("strong", { className: "debrief-stat-val" }, String(stats.combats_won ?? 0))
          ),
          el(
            "div",
            { className: "debrief-stat" },
            el("span", { className: "debrief-stat-label" }, "Relics Identified"),
            el("strong", { className: "debrief-stat-val" }, String(stats.relics_identified ?? 0))
          )
        );

        // Editable Play Vitals (Referee Mode) vs Read-Only Vitals + Identity (Play Mode)
        function numField(label, key, min = 0, max = null) {
          const attrs = {
            type: "number",
            min: String(min),
            value: draft[key] ?? "",
            onInput: () => {
              draft[key] = input.value === "" ? null : Number(input.value);
              markDirty(key);
            },
          };
          if (max !== null && max !== undefined) attrs.max = String(max);
          const input = el("input", attrs);
          return el("div", { className: "char-field" }, el("label", {}, label), input);
        }

        function readonlyVitalCard(label, valueText) {
          return el(
            "div",
            { className: "char-field" },
            el("label", {}, label),
            el(
              "div",
              {
                className: "char-mod-pill",
                style: "justify-content: space-between; min-height: 36px; align-items: center;",
              },
              el("strong", { className: "char-mod-val" }, String(valueText))
            )
          );
        }

        const nameInputField = el("input", {
          type: "text",
          id: "sheet-name-input",
          value: draft.name || "",
          placeholder: "Explorer Name",
          onInput: () => {
            draft.name = nameInputField.value;
            markDirty("name");
          },
        });

        const currentHpInput = el("input", {
          type: "number",
          value: String(draft.current_hp),
          onInput: () => {
            draft.current_hp = Number(currentHpInput.value);
            markDirty("current_hp");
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
                  markDirty("current_hp");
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
                  markDirty("current_hp");
                },
              },
              "+1"
            )
          )
        );

        async function runQuickHeal(mode) {
          const actionCharId = guardSheetActionChar(sheet.id);
          if (!actionCharId) return;
          state.errorBanner = "";
          state.statusBanner = "";
          state.busy = true;
          renderBody();
          try {
            await flushDraftIfDirty();
            const res = await apiJson("/api/combat/heal", {
              method: "POST",
              body: JSON.stringify({ char_id: actionCharId, mode }),
            });
            const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
            if (!isMounted || (activeAfter && activeAfter !== actionCharId)) {
              state.busy = false;
              return;
            }
            playSfx(ctx, "heal_chime");
            const msg = res.note || `Healed +${res.healed} HP (${res.current_hp}/${res.max_hp}).`;
            state.statusBanner = msg;
            showToast(msg, "ok", 3200);
            await syncAfterSheetMutation(res.character || null, { clearedKeys: [] });
          } catch (err) {
            state.errorBanner = err.message;
            showToast(state.errorBanner, "danger", 3400);
          } finally {
            state.busy = false;
            renderBody();
          }
        }

        const overviewPanel = el(
          "section",
          { className: "panel" },
          el(
            "div",
            { style: "display: flex; align-items: flex-start; gap: 18px; flex-wrap: wrap;" },
            portraitThumb,
            el(
              "div",
              { style: "flex: 1 1 320px;" },
              el(
                "div",
                { className: "card-meta", style: "margin-bottom: 8px;" },
                ...(titles.length > 0
                  ? titles.map((t) => el("span", { className: "badge badge-gold" }, `★ ${t}`))
                  : [el("span", { className: "badge" }, "Wasteland Pioneer")]),
                comp
                  ? renderStatusPill(
                      `⚙ ${comp.name} (${getCompanionCurrentHp(comp)}/${getCompanionMaxHp(comp)} HP)`,
                      "barrier",
                      () => ctx.navigate("#haven/bays")
                    )
                  : renderStatusPill("⚙ Recruit Companion at Haven", "muted", () =>
                      ctx.navigate("#haven/bays")
                    ),
                hazardsCount > 0
                  ? renderStatusPill(
                      `☢ ${hazardsCount} Active Hazard${hazardsCount === 1 ? "" : "s"}`,
                      "danger",
                      () => ctx.navigate("#haven/bays")
                    )
                  : null,
                depletedWeaponsCount > 0
                  ? renderStatusPill(
                      `⚡ ${depletedWeaponsCount} Depleted Weapon${depletedWeaponsCount === 1 ? "" : "s"} · ${ammoReadiness.cells} Cell${ammoReadiness.cells === 1 ? "" : "s"} / ${ammoReadiness.clips} Clip${ammoReadiness.clips === 1 ? "" : "s"}`,
                      "warn",
                      () => ctx.navigate("#haven/market")
                    )
                  : null
              ),
              campaignStatsGrid
            )
          ),
          refMode
            ? el(
                "div",
                { className: "char-play-grid", style: "margin-top: 14px;" },
                el(
                  "div",
                  { className: "char-field" },
                  el("label", { for: "sheet-name-input" }, "Explorer Name"),
                  nameInputField
                ),
                hpControl,
                numField("Max HP", "max_hp", 1),
                numField("Armor Class (1-10)", "armor_class", 1, 10),
                numField("Experience (XP)", "xp", 0),
                numField("Domars", "domars", 0),
                numField("Gold", "gold", 0),
                numField("Stage ID", "stage_id", 0)
              )
            : el(
                "div",
                { className: "char-play-grid", style: "margin-top: 14px;" },
                el(
                  "div",
                  { className: "char-field" },
                  el("label", { for: "sheet-name-input" }, "Explorer Name"),
                  nameInputField
                ),
                numField("Stage ID", "stage_id", 0, 5),
                readonlyVitalCard("Hit Points", `${sheet.current_hp ?? 0} / ${sheet.max_hp ?? 1}`),
                readonlyVitalCard("Armor Class", `AC ${sheet.armor_class ?? 10}`),
                readonlyVitalCard("Experience", `${formatXpNumber(sheet.xp)} XP`),
                readonlyVitalCard("Domars", `${formatXpNumber(sheet.domars)} d`),
                readonlyVitalCard("Gold", `${formatXpNumber(sheet.gold)} gp`)
              ),
          el(
            "div",
            { className: "char-form-actions", style: "margin-top: 12px;" },
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary btn-sm",
                disabled: state.busy,
                onClick: () =>
                  saveSectionNow(["name", "stage_id"], {
                    includeStagedPortrait: false,
                    successLabel: "Saved Explorer Identity.",
                  }),
              },
              "Save Identity"
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary btn-sm",
                disabled: state.busy || isExplorerFallen(sheet),
                onClick: () => runQuickHeal("rest_day"),
              },
              "Rest 1 Day (1d6)"
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary btn-sm",
                disabled: state.busy || !hasMediKit(sheet.inventory),
                onClick: () => runQuickHeal("medi_kit"),
              },
              "Use Medi-Kit (3d6)"
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-chip btn-sm",
                onClick: () => ctx.navigate("#haven/bays"),
              },
              "Open Haven Med-Bay →"
            )
          ),
          renderAttributesAndModifiers(draft.attributes, draft.modifiers)
        );

        // 1978 Experience Bonus Matrix Panel
        const xpPermanentBadges = [];
        if (xpStatus.xp_to_hit_bonus > 0) {
          xpPermanentBadges.push(
            el("span", { className: "badge badge-gold" }, `+${xpStatus.xp_to_hit_bonus} Physical To-Hit`)
          );
        }
        if (xpStatus.xp_non_energy_dmg_per_die > 0) {
          xpPermanentBadges.push(
            el("span", { className: "badge badge-gold" }, `+${xpStatus.xp_non_energy_dmg_per_die}/Die Non-Energy Damage`)
          );
        }

        const xpProgressBlock = el(
          "div",
          { className: "xp-progress-block" },
          el(
            "div",
            { className: "xp-progress-meta" },
            el(
              "span",
              {},
              `${formatXpNumber(xpStatus.xp)} / ${formatXpNumber(xpStatus.next_milestone)} XP · ${formatXpNumber(xpStatus.xp_to_next)} XP to next Bonus Matrix roll`
            ),
            el("strong", { className: "xp-progress-pct" }, `${xpStatus.progress_pct}%`)
          ),
          el(
            "div",
            {
              className: "xp-progress-track",
              role: "progressbar",
              "aria-valuenow": String(xpStatus.progress_pct),
              "aria-valuemin": "0",
              "aria-valuemax": "100",
            },
            el("div", { className: "xp-progress-fill", style: `width: ${xpStatus.progress_pct}%;` })
          )
        );

        let xpMilestoneBanner = null;
        if (xpStatus.pending_count > 0) {
          const nextUnclaimed = xpStatus.pending_milestones[0];
          const rollBonusBtn = el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              disabled: state.busy,
              onClick: async () => {
                const actionCharId = guardSheetActionChar(sheet.id);
                if (!actionCharId) return;
                state.errorBanner = "";
                state.busy = true;
                renderBody();
                try {
                  await flushDraftIfDirty();
                  const res = await apiJson(
                    `/api/characters/${encodeURIComponent(actionCharId)}/experience/roll-bonus`,
                    { method: "POST", body: JSON.stringify({}) }
                  );
                  const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
                  if (!isMounted || (activeAfter && activeAfter !== actionCharId)) {
                    state.busy = false;
                    return;
                  }
                  playSfx(ctx, "fanfare_milestone");
                  if (res.bonus) {
                    state.xpBonusNotice = { charId: actionCharId, bonus: res.bonus };
                    showToast(
                      `1978 XP Bonus (1d10 = ${res.bonus.roll}): ${res.bonus.summary || res.bonus.effect}`,
                      "gold",
                      4800
                    );
                  }
                  await syncAfterSheetMutation(res.character || null, { clearedKeys: [] });
                } catch (err) {
                  state.errorBanner = err.message;
                  showToast(state.errorBanner, "danger", 3400);
                } finally {
                  state.busy = false;
                  renderBody();
                }
              },
            },
            `★ Roll 1d10 Bonus! (${xpStatus.pending_count} Pending)`
          );
          xpMilestoneBanner = el(
            "div",
            { className: "xp-milestone-alert", role: "status" },
            el(
              "div",
              { className: "xp-milestone-copy" },
              el("strong", {}, "1978 Experience Milestone Reached!"),
              el(
                "span",
                { className: "muted" },
                `Unclaimed milestone: ${formatXpNumber(nextUnclaimed)} XP (${xpStatus.pending_count} roll${xpStatus.pending_count === 1 ? "" : "s"} ready).`
              )
            ),
            rollBonusBtn
          );
        }

        let xpBonusNoticeEl = null;
        if (state.xpBonusNotice && state.xpBonusNotice.charId === sheet.id && state.xpBonusNotice.bonus) {
          const b = state.xpBonusNotice.bonus;
          xpBonusNoticeEl = el(
            "div",
            { className: "xp-bonus-result", role: "status" },
            el("span", { className: "badge badge-gold" }, `1d10 = ${b.roll}`),
            el("span", { className: "badge" }, `${formatXpNumber(b.milestone)} XP`),
            el("strong", {}, b.summary || b.effect || "Experience bonus applied.")
          );
        }

        const xpAwardForm = refMode
          ? (() => {
              const awardAmountInput = el("input", {
                type: "number",
                min: "1",
                step: "1",
                placeholder: "XP amount (e.g. 500)",
              });
              const awardReasonInput = el("input", {
                type: "text",
                placeholder: "Reason (optional)",
              });
              return el(
                "form",
                {
                  className: "xp-award-row",
                  onSubmit: async (ev) => {
                    ev.preventDefault();
                    const actionCharId = guardSheetActionChar(sheet.id);
                    if (!actionCharId) return;
                    const amount = Math.floor(Number(awardAmountInput.value));
                    if (!Number.isFinite(amount) || amount < 1) {
                      state.errorBanner = "Enter a positive XP amount to award.";
                      renderBody();
                      return;
                    }
                    state.busy = true;
                    renderBody();
                    try {
                      await flushDraftIfDirty();
                      const res = await apiJson(
                        `/api/characters/${encodeURIComponent(actionCharId)}/experience/award`,
                        {
                          method: "POST",
                          body: JSON.stringify({ amount, reason: awardReasonInput.value.trim() }),
                        }
                      );
                      const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
                      if (!isMounted || (activeAfter && activeAfter !== actionCharId)) {
                        state.busy = false;
                        return;
                      }
                      playSfx(ctx, "fanfare_milestone");
                      state.statusBanner = `Awarded +${formatXpNumber(res.xp_awarded)} XP (Total: ${formatXpNumber(res.new_xp)} XP).`;
                      showToast(state.statusBanner, "gold", 3200);
                      await syncAfterSheetMutation(res.character || null, { clearedKeys: [] });
                    } catch (err) {
                      state.errorBanner = err.message;
                    } finally {
                      state.busy = false;
                      renderBody();
                    }
                  },
                },
                el("span", { className: "xp-award-label" }, "Award Referee XP"),
                awardAmountInput,
                awardReasonInput,
                el("button", { type: "submit", className: "btn btn-secondary btn-sm", disabled: state.busy }, "Award XP")
              );
            })()
          : null;

        const xpHistoryBlock =
          xpStatus.bonus_history.length > 0
            ? el(
                "div",
                { className: "xp-history-section" },
                el("h4", { className: "xp-history-heading" }, `Bonus Matrix History (${xpStatus.bonus_history.length})`),
                el(
                  "ul",
                  { className: "xp-history-list" },
                  ...xpStatus.bonus_history.map((entry) =>
                    el(
                      "li",
                      { className: "xp-history-item" },
                      el("span", { className: "badge badge-gold" }, `${formatXpNumber(entry.milestone)} XP`),
                      el("span", { className: "badge" }, `1d10 = ${entry.roll}`),
                      entry.applied === false ? el("span", { className: "badge badge-warn" }, "Cap 18") : null,
                      el("span", { className: "xp-history-summary" }, entry.summary || entry.effect || "")
                    )
                  )
                )
              )
            : null;

        const experiencePanel = el(
          "section",
          { className: "panel xp-panel" },
          el(
            "div",
            { className: "char-sheet-header xp-panel-header" },
            el("h2", { style: "margin: 0; font-size: 1.15rem;" }, "Experience & 1978 Bonus Matrix"),
            xpPermanentBadges.length > 0
              ? el("div", { className: "card-meta" }, ...xpPermanentBadges)
              : el("span", { className: "badge" }, `${xpStatus.claimed_milestones.length} Claimed`)
          ),
          xpProgressBlock,
          xpMilestoneBanner,
          xpBonusNoticeEl,
          xpAwardForm,
          xpHistoryBlock
        );

        const sheetBondPanel =
          comp &&
          state.logistics &&
          state.logisticsCharId === sheet.id &&
          state.logistics.companion_bond
            ? renderCompanionBondPanel({
                character: sheet,
                logistics: state.logistics,
                ctx,
                allowInstall: false,
              })
            : null;
        const compFallbackModules = Array.isArray(comp?.installed_modules)
          ? comp.installed_modules
          : [];
        const companionSheetCard = comp
          ? el(
              "section",
              { className: "panel companion-sheet-card", id: "sheet-companion-card" },
              el(
                "div",
                { className: "char-sheet-header", style: "margin-bottom: 10px;" },
                el(
                  "div",
                  { style: "display: flex; align-items: center; gap: 10px; min-width: 0;" },
                  el("img", {
                    className: "companion-portrait-strip",
                    src: resolveCompanionPortraitUrl(comp),
                    alt: comp.name || "Companion Robot",
                    onError: (ev) => {
                      ev.currentTarget.hidden = true;
                    },
                  }),
                  el(
                    "div",
                    { style: "min-width: 0;" },
                    el("p", { className: "eyebrow", style: "margin: 0;" }, "Permanent Companion Robot"),
                    el("h2", { style: "margin: 2px 0 0; font-size: 1.08rem;" }, comp.name || "Companion Robot")
                  )
                ),
                el(
                  "div",
                  { className: "card-meta" },
                  el(
                    "span",
                    { className: "badge badge-gold" },
                    `${getCompanionCurrentHp(comp)}/${getCompanionMaxHp(comp)} HP`
                  ),
                  el("span", { className: "badge" }, `AC ${comp.armor_class ?? "—"}`),
                  el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-chip btn-sm",
                      onClick: () => ctx.navigate("#haven/bays"),
                    },
                    "Robot Bay →"
                  )
                )
              ),
              sheetBondPanel ||
                el(
                  "div",
                  { className: "card-meta" },
                  el(
                    "span",
                    { className: "badge badge-gold" },
                    `Rank ${comp.bond_rank ?? 1} · ${comp.bond_title || "Linked Unit"}`
                  ),
                  el("span", { className: "badge" }, `${Number(comp.bond_xp ?? 0)} Bond XP`),
                  el(
                    "span",
                    { className: "badge badge-gold" },
                    `Chassis Modules ${compFallbackModules.length}/3`
                  ),
                  ...compFallbackModules.map((modId) =>
                    el("span", { className: "badge badge-barrier" }, `⚙ ${String(modId)}`)
                  )
                )
            )
          : null;

        target.append(overviewPanel, ...(companionSheetCard ? [companionSheetCard] : []), experiencePanel);
        return;
      }

      /* ---------- SHEET TAB 2: GEAR & PACK ---------- */
      if (state.sheetTab === "gear") {
        const starterUnclaimed = !Boolean(sheet.haven_state?.starter_kit_claimed);
        const atHaven = isExplorerAtHaven(sheet);
        const tradeLocked = !refMode && !atHaven;
        const tradeLockTitle = "Return to Haven (0, 0) to buy, sell, or repair.";

        if (starterUnclaimed) {
          target.append(
            el(
              "section",
              {
                className: "panel xp-milestone-alert",
                style: "display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;",
              },
              el(
                "div",
                {},
                el("strong", { style: "color: #fce2ac;" }, "Free Haven Frontier Starter Kit Available!"),
                el(
                  "div",
                  { className: "muted", style: "font-size: 0.84rem;" },
                  "Claim Spear/Club + Dagger, Cured Hide/Furs Armor, 1x Medi-Kit, 1x Field Antidote & ≥60 Domars."
                )
              ),
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-primary btn-sm",
                  disabled: state.busy,
                  onClick: async () => {
                    const actionCharId = guardSheetActionChar(sheet.id);
                    if (!actionCharId) return;
                    state.busy = true;
                    renderBody();
                    try {
                      await flushDraftIfDirty();
                      const res = await apiJson(
                        `/api/characters/${encodeURIComponent(actionCharId)}/starter-kit`,
                        { method: "POST" }
                      );
                      const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
                      if (!isMounted || (activeAfter && activeAfter !== actionCharId)) {
                        state.busy = false;
                        return;
                      }
                      playSfx(ctx, "coin_clink");
                      const msg = res.message || "Starter Kit claimed!";
                      state.statusBanner = msg;
                      showToast(msg, "gold", 4000);
                      await syncAfterSheetMutation(res.character || null, { clearedKeys: [] });
                    } catch (err) {
                      state.errorBanner = err.message;
                      showToast(state.errorBanner, "danger", 3400);
                    } finally {
                      state.busy = false;
                      renderBody();
                    }
                  },
                },
                "★ Claim Starter Kit"
              )
            )
          );
        }

        async function runEquipAction(endpoint, payload, sfx = "panel_shift") {
          const actionCharId = guardSheetActionChar(sheet.id);
          if (!actionCharId) return;
          state.errorBanner = "";
          state.statusBanner = "";
          state.busy = true;
          renderBody();
          try {
            const flushed = await flushDraftIfDirty();
            const expectedRev =
              flushed?.inventory_revision ??
              state.selectedSheet?.inventory_revision ??
              sheet.inventory_revision ??
              null;
            const res = await apiJson(endpoint, {
              method: "POST",
              body: JSON.stringify({
                char_id: actionCharId,
                expected_revision: expectedRev,
                ...payload,
              }),
            });
            const activeAfter = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
            if (!isMounted || (activeAfter && activeAfter !== actionCharId)) {
              state.busy = false;
              return;
            }
            const updated = res?.character || (res?.id ? res : null);
            playSfx(ctx, sfx);
            const msg =
              res?.message ||
              (updated ? `Gear updated — Effective AC ${updated.armor_class}.` : "Gear updated.");
            state.statusBanner = msg;
            showToast(msg, "ok", 3000);
            await syncAfterSheetMutation(updated, { clearedKeys: [] });
          } catch (err) {
            if (err?.status === 409) {
              const msg = "Pack changed in another view — refreshed latest inventory.";
              try {
                const fresh = await apiJson(
                  `/api/characters/${encodeURIComponent(actionCharId)}`
                );
                if (fresh && fresh.id) {
                  await syncAfterSheetMutation(fresh, { clearedKeys: [] });
                }
              } catch {
                // Keep best-effort state if refresh fails
              }
              state.errorBanner = msg;
              showToast(msg, "warn", 3600);
            } else {
              state.errorBanner = err.message;
              showToast(state.errorBanner, "danger", 3400);
            }
          } finally {
            state.busy = false;
            renderBody();
          }
        }

        const equippedArmor = sheet.equipped_armor || null;
        const shieldEquipped = Boolean(sheet.equipped_shield);
        const equippedWeapons = Array.isArray(sheet.equipped_weapons) ? sheet.equipped_weapons : [];

        const armorCard = el(
          "div",
          { className: "char-slot-card" },
          el(
            "div",
            { className: "char-mutation-head" },
            el("strong", {}, "Equipped Armor"),
            equippedArmor
              ? el("span", { className: "badge badge-gold" }, `Base AC ${equippedArmor.base_ac}`)
              : el("span", { className: "badge" }, "Unarmored (AC 10)")
          ),
          equippedArmor
            ? el(
                "div",
                { className: "item-with-icon", style: "margin: 8px 0;" },
                buildItemIcon(equippedArmor, "armor"),
                el(
                  "div",
                  {},
                  el("strong", {}, equippedArmor.name),
                  equippedArmor.notes
                    ? el("div", { className: "muted", style: "font-size: 0.8rem;" }, equippedArmor.notes)
                    : null
                )
              )
            : el("p", { className: "muted char-mutation-desc" }, "No armor worn."),
          equippedArmor
            ? el(
                "button",
                {
                  type: "button",
                  className: "btn btn-chip btn-sm",
                  disabled: state.busy,
                  onClick: () => runEquipAction("/api/combat/equip", { action: "unequip_armor" }),
                },
                "Unequip Armor"
              )
            : null
        );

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
            { className: "item-with-icon", style: "margin: 8px 0;" },
            buildItemIcon("Shield", "shield"),
            el("p", { className: "muted char-mutation-desc", style: "margin: 0;" }, "Improves Armor Class by -1 (min AC 1).")
          ),
          el(
            "div",
            { className: "card-meta" },
            shieldEquipped || refMode
              ? el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    disabled: state.busy,
                    onClick: () =>
                      runEquipAction("/api/combat/equip", { action: "toggle_shield", spend_domars: false }),
                  },
                  shieldEquipped ? "Unequip Shield" : "Equip Shield (Referee)"
                )
              : null,
            !shieldEquipped
              ? el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-chip btn-sm",
                    disabled: state.busy || tradeLocked || Number(sheet.domars || 0) < 50,
                    title: tradeLocked ? tradeLockTitle : undefined,
                    onClick: () =>
                      runEquipAction(
                        "/api/combat/equip",
                        {
                          action: "toggle_shield",
                          spend_domars: true,
                          referee_override: Boolean(refMode),
                        },
                        "coin_clink"
                      ),
                  },
                  "Buy Shield (50d)"
                )
              : null
          )
        );

        const weaponsList = el(
          "ul",
          { className: "char-inv-list" },
          ...(equippedWeapons.length > 0
            ? equippedWeapons.map((w) =>
                el(
                  "li",
                  { className: "char-inv-item", style: "flex-wrap: wrap;" },
                  el(
                    "div",
                    { className: "item-with-icon" },
                    buildItemIcon(w, "weapon", "is-sm"),
                    el(
                      "div",
                      { className: "card-meta" },
                      el("strong", {}, w.name),
                      el("span", { className: "badge badge-gold" }, `WC ${w.weapon_class}`),
                      el("span", { className: "badge" }, `DMG ${w.damage_dice}`),
                      w.range_m != null ? el("span", { className: "badge" }, `${w.range_m}m`) : null,
                      w.shots_remaining != null
                        ? el("span", { className: "badge badge-ok" }, `Shots ${w.shots_remaining}/${w.max_shots ?? w.shots_remaining}`)
                        : null
                    )
                  ),
                  el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-chip btn-sm",
                      disabled: state.busy,
                      onClick: () =>
                        runEquipAction("/api/combat/equip", {
                          action: "unequip_weapon",
                          item_id: w.id,
                          item_uid: w.item_uid || null,
                        }),
                    },
                    "Unequip"
                  )
                )
              )
            : [el("li", { className: "muted" }, "No weapons equipped. Equip one from your pack below or visit Haven's Market.")])
        );

        const eqDepleted = equippedWeapons.filter(
          (w) =>
            w &&
            w.max_shots !== null &&
            w.max_shots !== undefined &&
            Number(w.max_shots) > 0 &&
            w.shots_remaining !== null &&
            w.shots_remaining !== undefined &&
            Number(w.shots_remaining) < Number(w.max_shots)
        ).length;
        const eqAmmoStats = countLogisticsCellsAndClips(sheet.inventory);
        const equippedPanel = el(
          "section",
          { className: "panel" },
          el(
            "div",
            { className: "char-sheet-header", style: "margin-bottom: 12px;" },
            el("h2", { style: "margin: 0; font-size: 1.15rem;" }, "Equipped Combat Loadout"),
            el(
              "div",
              { className: "card-meta" },
              el("span", { className: "badge badge-gold" }, `Effective AC ${sheet.armor_class}`),
              el("span", { className: "badge" }, `${formatXpNumber(sheet.domars)} Domars`),
              eqDepleted > 0
                ? el(
                    "span",
                    { className: "badge badge-warn sheet-ammo-readiness-note" },
                    `${eqDepleted} Depleted · ${eqAmmoStats.cells} Cells / ${eqAmmoStats.clips} Clips`
                  )
                : null,
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-chip btn-sm",
                  onClick: () => ctx.navigate("#haven/market"),
                },
                "Visit Haven Market →"
              )
            )
          ),
          el("div", { className: "char-form-grid" }, armorCard, shieldCard),
          el("h3", { style: "margin: 14px 0 8px; font-size: 0.95rem; color: var(--gold);" }, `Equipped Weapons (${equippedWeapons.length})`),
          weaponsList
        );

        // Inventory & Pack List (with buildItemIcon, 1-click Equip, 1-click Inline Examine Relic!)
        const invListEl = el("ul", { className: "char-inv-list" });
        const invItems = Array.isArray(draft.inventory) ? draft.inventory : [];
        if (invItems.length === 0) {
          invListEl.append(el("li", { className: "muted" }, "Pack is currently empty."));
        } else {
          invItems.forEach((item, idx) => {
            const isUnid = isUnidentifiedRelicName(item.name);
            const parsedCond = parseConditionFromNotes(item.notes);
            const shotsLabel = formatItemShotsLabel(item);
            const equipMatch = matchEquippableCatalogEntry(cachedOutfitter, item.name);
            const isKnownArt =
              !cachedArtifactNames || cachedArtifactNames.has(normalizeName(item.name));
            const canRepair =
              !isUnid &&
              isKnownArt &&
              parsedCond !== null &&
              REPAIRABLE_CONDITIONS.has(parsedCond.condition);

            const iconKind = isUnid
              ? "relic"
              : equipMatch
                ? equipMatch.kind
                : /medi|antidote|serum|cur-in/i.test(item.name)
                  ? "medical"
                  : "gear";

            const rowBtns = [];

            if (equipMatch) {
              rowBtns.push(
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary btn-sm",
                    disabled: state.busy,
                    onClick: () =>
                      runEquipAction(
                        "/api/combat/equip-inventory",
                        { inventory_index: idx, item_uid: item.item_uid || null },
                        "panel_shift"
                      ),
                  },
                  "Equip"
                )
              );
            }

            if (isUnid) {
              rowBtns.push(
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary btn-sm",
                    disabled: state.busy,
                    onClick: async () => {
                      try {
                        await flushDraftIfDirty();
                      } catch {
                        // continue
                      }
                      if (typeof openFieldArtifactExaminerModal === "function") {
                        openFieldArtifactExaminerModal(ctx, {
                          character: state.selectedSheet,
                          inventoryIndex: idx,
                          expectedRelicName: item.name,
                          locationLabel: hasExp ? "Field Inspection" : "Haven Artifact Bench",
                          allowSell: !hasExp,
                          onComplete: async (res) => {
                            await syncAfterSheetMutation(res?.character || null);
                            renderBody();
                          },
                        });
                      } else {
                        ctx.navigate("#haven/bench");
                      }
                    },
                  },
                  "Examine Relic"
                )
              );
            }

            if (canRepair) {
              rowBtns.push(
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    disabled: state.busy || tradeLocked,
                    title: tradeLocked ? tradeLockTitle : undefined,
                    onClick: () =>
                      runEquipAction(
                        "/api/artifacts/trade",
                        {
                          action: "repair_inventory",
                          inventory_index: idx,
                          item_uid: item.item_uid || null,
                          referee_override: Boolean(refMode),
                        },
                        "coin_clink"
                      ),
                  },
                  "Repair"
                )
              );
            }

            rowBtns.push(
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary btn-sm",
                  disabled: state.busy || tradeLocked,
                  title: tradeLocked ? tradeLockTitle : undefined,
                  onClick: () =>
                    runEquipAction(
                      "/api/artifacts/trade",
                      {
                        action: "sell_inventory",
                        inventory_index: idx,
                        item_uid: item.item_uid || null,
                        quantity: 1,
                        referee_override: Boolean(refMode),
                      },
                      "coin_clink"
                    ),
                },
                "Sell"
              )
            );
            if (refMode) {
              rowBtns.push(
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-chip btn-sm",
                    disabled: state.busy,
                    onClick: () => {
                      draft.inventory.splice(idx, 1);
                      markDirty("inventory");
                      renderBody();
                    },
                  },
                  "Remove"
                )
              );
            }

            invListEl.append(
              el(
                "li",
                { className: "char-inv-item", style: "flex-wrap: wrap; gap: 10px;" },
                el(
                  "div",
                  { className: "item-with-icon", style: "flex: 1 1 260px;" },
                  buildItemIcon(equipMatch?.item || item, iconKind, "is-sm"),
                  el(
                    "div",
                    {},
                    el(
                      "div",
                      { className: "card-meta" },
                      el("strong", {}, item.name),
                      el("span", { className: "badge" }, `×${item.quantity ?? 1}`),
                      shotsLabel ? el("span", { className: "badge" }, shotsLabel) : null,
                      parsedCond
                        ? el(
                            "span",
                            {
                              className: REPAIRABLE_CONDITIONS.has(parsedCond.condition)
                                ? "badge badge-gold"
                                : "badge badge-ok",
                            },
                            `${parsedCond.condition} (${parsedCond.chance_of_functioning}%)`
                          )
                        : null
                    ),
                    item.notes
                      ? el("div", { className: "muted", style: "font-size: 0.79rem; margin-top: 2px;" }, item.notes)
                      : null
                  )
                ),
                el("div", { className: "card-meta" }, ...rowBtns)
              )
            );
          });
        }

        const invAddForm = refMode
          ? (() => {
              const invNameIn = el("input", {
                type: "text",
                placeholder: "Add custom item (e.g. Blaster Pistol)",
              });
              const invQtyIn = el("input", {
                type: "number",
                min: "1",
                value: "1",
                className: "char-inv-qty",
              });
              const invNotesIn = el("input", {
                type: "text",
                placeholder: "Notes (charges, condition…)",
              });
              return el(
                "form",
                {
                  className: "char-inv-form",
                  onSubmit: (ev) => {
                    ev.preventDefault();
                    const nm = invNameIn.value.trim();
                    if (!nm) return;
                    draft.inventory.push({
                      name: nm,
                      quantity: Math.max(1, Number(invQtyIn.value) || 1),
                      notes: invNotesIn.value.trim(),
                    });
                    markDirty("inventory");
                    renderBody();
                  },
                },
                invNameIn,
                invQtyIn,
                invNotesIn,
                el("button", { type: "submit", className: "btn btn-secondary btn-sm" }, "Add to Pack (Referee)")
              );
            })()
          : null;

        // Collapsible Quick Outfitter Drawer (Referee free-grant hidden in Play Mode)
        const outfitterHost = el("div", { style: "margin-top: 10px;" });
        const paintOutfitter = () => {
          clearEl(outfitterHost);
          if (!cachedOutfitter) {
            outfitterHost.append(el("p", { className: "muted" }, "Outfitter catalog unavailable."));
            return;
          }
          const activeCat =
            OUTFITTER_CATEGORIES.find((c) => c.key === state.outfitterCategory) ||
            OUTFITTER_CATEGORIES[0];
          const items = Array.isArray(cachedOutfitter[activeCat.key])
            ? cachedOutfitter[activeCat.key]
            : [];
          outfitterHost.append(
            el(
              "div",
              { className: "subtab-bar", style: "margin-bottom: 10px;" },
              ...OUTFITTER_CATEGORIES.map((cat) =>
                el(
                  "button",
                  {
                    type: "button",
                    className: state.outfitterCategory === cat.key ? "btn btn-primary btn-sm" : "btn btn-secondary btn-sm",
                    onClick: () => {
                      state.outfitterCategory = cat.key;
                      paintOutfitter();
                    },
                  },
                  cat.label
                )
              )
            ),
            el(
              "ul",
              { className: "char-inv-list", style: "max-height: 300px; overflow-y: auto;" },
              ...items.map((it) => {
                const actName = activeCat.isArmor ? "equip_armor" : "equip_weapon";
                return el(
                  "li",
                  { className: "char-inv-item", style: "flex-wrap: wrap;" },
                  el(
                    "div",
                    { className: "item-with-icon" },
                    buildItemIcon(it, activeCat.isArmor ? "armor" : "weapon", "is-sm"),
                    el(
                      "div",
                      { className: "card-meta" },
                      el("strong", {}, it.name),
                      activeCat.isArmor
                        ? el("span", { className: "badge badge-gold" }, `AC ${it.base_ac}`)
                        : el("span", { className: "badge badge-gold" }, `WC ${it.weapon_class} · ${it.damage_dice}`),
                      it.domars_cost > 0
                        ? el("span", { className: "badge" }, `${it.domars_cost}d`)
                        : el("span", { className: "badge" }, "Salvage Only")
                    )
                  ),
                  el(
                    "div",
                    { className: "card-meta" },
                    it.domars_cost > 0
                      ? el(
                          "button",
                          {
                            type: "button",
                            className: "btn btn-primary btn-sm",
                            disabled: state.busy || tradeLocked || Number(sheet.domars || 0) < it.domars_cost,
                            title: tradeLocked ? tradeLockTitle : undefined,
                            onClick: () =>
                              runEquipAction(
                                "/api/combat/equip",
                                {
                                  action: actName,
                                  item_id: it.id,
                                  spend_domars: true,
                                  referee_override: Boolean(refMode),
                                },
                                "coin_clink"
                              ),
                          },
                          `Buy (${it.domars_cost}d)`
                        )
                      : !refMode
                        ? el("span", { className: "muted", style: "font-size: 0.78rem;" }, "Salvage in Ruins / Haven Trade")
                        : null,
                    refMode
                      ? el(
                          "button",
                          {
                            type: "button",
                            className: "btn btn-secondary btn-sm",
                            disabled: state.busy,
                            onClick: () =>
                              runEquipAction("/api/combat/equip", {
                                action: actName,
                                item_id: it.id,
                                spend_domars: false,
                                referee_override: true,
                              }),
                          },
                          "Equip (Found)"
                        )
                      : null
                  )
                );
              })
            )
          );
        };

        const outfitterDetails = el(
          "details",
          { className: "panel char-log-drawer", open: state.outfitterOpen },
          el(
            "summary",
            { style: "cursor: pointer; color: var(--gold); font-weight: 600;" },
            refMode ? "Quick 1978 Gear Outfitter Catalog (Referee)" : "Haven Quartermaster Standard Gear (Buy with Domars)"
          ),
          outfitterHost
        );
        outfitterDetails.addEventListener("toggle", () => {
          state.outfitterOpen = outfitterDetails.open;
          if (outfitterDetails.open) paintOutfitter();
        });
        if (state.outfitterOpen) paintOutfitter();

        const packPanel = el(
          "section",
          { className: "panel" },
          el(
            "div",
            { className: "char-sheet-header", style: "margin-bottom: 10px;" },
            el("h2", { style: "margin: 0; font-size: 1.15rem;" }, `Explorer's Pack (${invItems.length} slot${invItems.length === 1 ? "" : "s"})`),
            refMode
              ? el("span", { className: "muted", style: "font-size: 0.8rem;" }, "Click Save Changes after adding/removing custom tabletop items.")
              : el("span", { className: "muted", style: "font-size: 0.8rem;" }, "Equip owned gear, examine Ancient relics, or trade at Haven Market.")
          ),
          invListEl,
          invAddForm
        );

        target.append(equippedPanel, packPanel, outfitterDetails);
        return;
      }

      /* ---------- SHEET TAB 3: MUTATIONS & BIO ---------- */
      if (state.sheetTab === "mutations") {
        const mutationsPanel = el(
          "section",
          { className: "panel" },
          el(
            "div",
            { className: "char-mutations-grid" },
            renderMutationsList(
              draft.character_type === "Sentient Plant"
                ? "Botanical / Vegetable Mutations"
                : "Physical Mutations & Defects",
              draft.physical_mutations
            ),
            renderMutationsList("Mental Mutations & Defects", draft.mental_mutations)
          )
        );

        const originInput = el("input", {
          type: "text",
          id: "sheet-origin-input",
          value: draft.origin || "",
          placeholder: "e.g. Former Archivist Scribe · River-City Outrider",
          onInput: () => {
            draft.origin = originInput.value;
            markDirty("origin");
          },
        });

        const backstoryTextarea = el(
          "textarea",
          {
            id: "sheet-backstory-textarea",
            rows: "7",
            placeholder: "Write or generate your explorer's 2471 AD Gamma World backstory…",
            onInput: () => {
              draft.backstory = backstoryTextarea.value;
              markDirty("backstory");
            },
          },
          draft.backstory || ""
        );

        const notesTextarea = el(
          "textarea",
          {
            id: "sheet-notes-textarea",
            rows: "4",
            placeholder: "Campaign notes, contacts, secrets…",
            onInput: () => {
              draft.notes = notesTextarea.value;
              markDirty("notes");
            },
          },
          draft.notes || ""
        );

        const promptOutputBox = el("div", { className: "char-prompt-output", hidden: true });
        const aiFeedback = el("p", { className: "muted char-ai-feedback" }, "");

        async function fetchAndShowPrompt(kind) {
          aiFeedback.textContent = "Building 1E prompt…";
          try {
            const res = await apiJson("/api/characters/prompt", {
              method: "POST",
              body: JSON.stringify({ character: draft, kind }),
            });
            const copied = await copyTextToClipboard(res.prompt);
            aiFeedback.textContent = copied
              ? `Copied ${kind} prompt to clipboard!`
              : `Generated ${kind} prompt below.`;
            promptOutputBox.hidden = false;
            clearEl(promptOutputBox);
            promptOutputBox.append(
              el("label", {}, `Generated ${kind === "portrait" ? "Portrait Concept" : "Backstory"} Prompt`),
              el("textarea", { rows: "5", readonly: true }, res.prompt)
            );
          } catch (err) {
            aiFeedback.textContent = err.message;
          }
        }

        const genOfflineBioBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            disabled: state.busy,
            onClick: async () => {
              const actionCharId = guardSheetActionChar(sheet.id);
              if (!actionCharId) return;
              // Capture live unsaved notes DOM value BEFORE calling generate-bio so it is never discarded
              const liveNotesValue = notesTextarea.value;
              draft.notes = liveNotesValue;
              if (liveNotesValue !== (state.selectedSheet?.notes || "")) {
                markDirty("notes");
              }

              genOfflineBioBtn.disabled = true;
              aiFeedback.textContent = "Generating & saving offline 1978 Bio…";
              try {
                playSfx(ctx, "dice_clack");
                const res = await apiJson("/api/characters/generate-bio", {
                  method: "POST",
                  body: JSON.stringify({
                    char_id: actionCharId,
                    apply_to_character: false,
                  }),
                });
                const activeAfterGen = ctx.getActiveCharacter ? ctx.getActiveCharacter()?.id || null : null;
                if (!isMounted || (activeAfterGen && activeAfterGen !== actionCharId)) {
                  return;
                }
                const nextOrigin = res.origin || draft.origin || "";
                const nextBackstory = res.backstory || draft.backstory || "";
                draft.origin = nextOrigin;
                draft.backstory = nextBackstory;

                // Persist ONLY { origin, backstory } via partial PUT while keeping unsaved notes intact
                await persistPartialPatch(
                  { origin: nextOrigin, backstory: nextBackstory },
                  {
                    showFeedback: false,
                    rerender: false,
                  }
                );
                if (state.draft) {
                  state.draft.notes = liveNotesValue;
                }
                const msg = res.quirk
                  ? `Saved Offline 1978 Bio! Quirk: ${res.quirk}`
                  : "Saved Offline 1978 Origin & Backstory!";
                state.statusBanner = msg;
                showToast(msg, "gold", 3600);
                renderBody();
              } catch (err) {
                aiFeedback.textContent = err.message;
                genOfflineBioBtn.disabled = false;
              }
            },
          },
          "✦ Generate Offline 1978 Bio"
        );

        const portraitWidget = createPortraitDropzone({
          initialUrl: draft.portrait_url
            ? `${draft.portrait_url}?t=${draft.updated_at || 1}`
            : null,
          altText: draft.name,
          inputId: "sheet-portrait-file",
          pendingDataUrl: state.pendingPortraitB64,
          onChange: (dataUrl) => {
            state.pendingPortraitB64 = dataUrl;
          },
          onError: (msg) => {
            state.errorBanner = msg;
            renderBody();
          },
          quickSaveLabel: "Save Portrait Now",
          onQuickSave: async (stagedDataUrl) => {
            if (!stagedDataUrl) return;
            state.pendingPortraitB64 = stagedDataUrl;
            await saveSectionNow([], {
              includeStagedPortrait: true,
              successLabel: `Saved portrait for "${sheet.name}".`,
            });
          },
        });

        const deleteBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-danger btn-sm",
            disabled: state.busy,
            onClick: async () => {
              if (!state.confirmDelete) {
                state.confirmDelete = true;
                renderBody();
                return;
              }
              const actionCharId = guardSheetActionChar(sheet.id);
              if (!actionCharId) return;
              state.busy = true;
              renderBody();
              try {
                await apiJson(`/api/characters/${encodeURIComponent(actionCharId)}`, {
                  method: "DELETE",
                });
                setLoadedSheet(null);
                await loadRoster();
                if (ctx.refreshRoster) {
                  await ctx.refreshRoster();
                }
                if (state.roster.length > 0 && ctx.setActiveCharacter) {
                  await ctx.setActiveCharacter(state.roster[0].id);
                  ctx.navigate("#explorer/roster");
                } else if (ctx.setActiveCharacter) {
                  await ctx.setActiveCharacter(null);
                  ctx.navigate("#explorer/welcome");
                }
                showToast(`Deleted "${sheet.name}".`, "warn", 3000);
              } catch (err) {
                state.errorBanner = err.message;
                state.busy = false;
                renderBody();
              }
            },
          },
          state.confirmDelete ? `Confirm Delete "${sheet.name}"?` : "Delete Explorer"
        );

        const bioAndPortraitPanel = el(
          "section",
          { className: "panel" },
          el(
            "div",
            { className: "char-sheet-header", style: "margin-bottom: 12px;" },
            el("h2", { style: "margin: 0; font-size: 1.15rem;" }, "Origin, Backstory & Portrait"),
            el("div", { className: "card-meta" }, genOfflineBioBtn, deleteBtn)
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
                    onClick: () => fetchAndShowPrompt("portrait"),
                  },
                  "Copy Portrait Prompt"
                )
              ),
              portraitWidget.el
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
                    onClick: () => fetchAndShowPrompt("backstory"),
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
                        const clip = await readTextFromClipboard();
                        if (clip && clip.trim()) {
                          draft.backstory = clip.trim();
                          markDirty("backstory");
                          backstoryTextarea.value = draft.backstory;
                          aiFeedback.textContent = "Pasted backstory from clipboard! Click Save Origin, Bio & Notes to persist.";
                          return;
                        }
                      } catch {
                        // fallback
                      }
                      backstoryTextarea.focus();
                      aiFeedback.textContent = "Press Ctrl+V (or Cmd+V) to paste.";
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
                          markDirty("backstory");
                          backstoryTextarea.value = data.backstory;
                          aiFeedback.textContent = `Generated via ${data.model}. Click Save Origin, Bio & Notes to persist.`;
                        } else {
                          aiFeedback.textContent =
                            data.detail || "API key not configured — use Offline 1978 Bio or Copy Prompt.";
                        }
                      } catch (err) {
                        aiFeedback.textContent = err.message;
                      }
                    },
                  },
                  "BYOK Gemini"
                )
              ),
              el(
                "div",
                { className: "char-field" },
                el(
                  "div",
                  {
                    style:
                      "display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 4px;",
                  },
                  el("label", { for: "sheet-origin-input", style: "margin: 0;" }, "Origin"),
                  el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-secondary btn-sm",
                      disabled: state.busy,
                      onClick: () => {
                        draft.origin = originInput.value;
                        saveSectionNow(["origin"], {
                          includeStagedPortrait: false,
                          successLabel: `Saved Origin for "${sheet.name}".`,
                        });
                      },
                    },
                    "Save Origin"
                  )
                ),
                originInput
              ),
              el(
                "div",
                { className: "char-field" },
                el(
                  "div",
                  {
                    style:
                      "display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 4px;",
                  },
                  el("label", { for: "sheet-backstory-textarea", style: "margin: 0;" }, "Backstory"),
                  el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-secondary btn-sm",
                      disabled: state.busy,
                      onClick: () => {
                        draft.backstory = backstoryTextarea.value;
                        saveSectionNow(["backstory"], {
                          includeStagedPortrait: false,
                          successLabel: `Saved Backstory for "${sheet.name}".`,
                        });
                      },
                    },
                    "Save Backstory"
                  )
                ),
                backstoryTextarea
              ),
              el(
                "div",
                { className: "char-field" },
                el(
                  "div",
                  {
                    style:
                      "display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 4px;",
                  },
                  el("label", { for: "sheet-notes-textarea", style: "margin: 0;" }, "Campaign Notes"),
                  el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-secondary btn-sm",
                      disabled: state.busy,
                      onClick: () => {
                        draft.notes = notesTextarea.value;
                        saveSectionNow(["notes"], {
                          includeStagedPortrait: false,
                          successLabel: `Saved Notes for "${sheet.name}".`,
                        });
                      },
                    },
                    "Save Notes"
                  )
                ),
                notesTextarea
              ),
              el(
                "div",
                { className: "char-form-actions" },
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-primary btn-sm",
                    disabled: state.busy,
                    onClick: () => {
                      const bioFields = [
                        { key: "origin", label: "Origin", input: originInput },
                        { key: "backstory", label: "Backstory", input: backstoryTextarea },
                        { key: "notes", label: "Notes", input: notesTextarea },
                      ];
                      const dirtyKeys = [];
                      const savedParts = [];
                      for (const field of bioFields) {
                        if (state.dirtyFields.has(field.key)) {
                          draft[field.key] = field.input.value;
                          dirtyKeys.push(field.key);
                          savedParts.push(field.label);
                        }
                      }
                      const hasPortrait = Boolean(state.pendingPortraitB64);
                      if (dirtyKeys.length === 0 && !hasPortrait) {
                        const msg = "No unsaved changes in Origin, Bio, or Notes.";
                        state.statusBanner = msg;
                        aiFeedback.textContent = msg;
                        showToast(msg, "gold", 2200);
                        return;
                      }
                      if (hasPortrait) savedParts.push("Portrait");
                      saveSectionNow(dirtyKeys, {
                        includeStagedPortrait: true,
                        successLabel: `Saved ${savedParts.join(", ")} for "${sheet.name}".`,
                      });
                    },
                  },
                  "Save Origin, Bio & Notes"
                )
              ),
              aiFeedback,
              promptOutputBox
            )
          )
        );

        target.append(mutationsPanel, bioAndPortraitPanel);
        return;
      }

      /* ---------- SHEET TAB 4: JOURNAL & LEGACY ---------- */
      const inCampaign = hasActiveSoloCampaign(sheet);
      const completedSectors = Array.isArray(sheet.completed_sectors) ? sheet.completed_sectors : [];
      const factionEntries =
        inCampaign && sheet.faction_reputation && typeof sheet.faction_reputation === "object"
          ? Object.entries(sheet.faction_reputation)
          : [];
      const unlockedSlates = Array.isArray(sheet.discovered_lore)
        ? sheet.discovered_lore.length + 3
        : 3;
      const journalEntries = Array.isArray(sheet.campaign_journal) ? sheet.campaign_journal : [];

      const trophiesPanel = el(
        "section",
        { className: "panel" },
        el(
          "div",
          { className: "char-sheet-header", style: "margin-bottom: 10px;" },
          el("h2", { style: "margin: 0; font-size: 1.15rem;" }, `Completed Sectors & Frontier Trophies (${completedSectors.length})`),
          el(
            "button",
            { type: "button", className: "btn btn-secondary btn-sm", onClick: () => ctx.navigate("#haven/gate") },
            "Open Deploy Gate →"
          )
        ),
        completedSectors.length > 0
          ? el(
              "div",
              { className: "char-slot-list" },
              ...[...completedSectors].reverse().map((sec) => {
                const isVault = Boolean(sec.objective_completed) || sec.outcome === "vault_victory";
                const isEvac = sec.outcome === "fallen_evac";
                return el(
                  "div",
                  { className: "char-slot-card", style: "display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;" },
                  el(
                    "div",
                    {},
                    el("strong", {}, sec.sector_name || sec.sector_id || "Frontier Sector"),
                    el(
                      "div",
                      { className: "muted", style: "font-size: 0.8rem;" },
                      `Days: ${sec.days_elapsed ?? 1} · Hexes Charted: ${sec.hexes_charted ?? 0} · Steps: ${sec.steps_taken ?? 0}`
                    )
                  ),
                  el(
                    "span",
                    { className: isVault ? "badge badge-gold" : isEvac ? "badge badge-danger" : "badge badge-ok" },
                    isVault ? "★ Vault Breached" : isEvac ? "Evacuated" : "⚑ Safe Return"
                  )
                );
              })
            )
          : el(
              "p",
              { className: "muted", style: "margin: 0;" },
              "No completed expeditions logged yet. Deploy from Haven Gate to earn sector trophies!"
            )
      );

      const standingsPanel = el(
        "section",
        { className: "panel" },
        el(
          "div",
          { className: "char-sheet-header", style: "margin-bottom: 10px;" },
          el("h2", { style: "margin: 0; font-size: 1.15rem;" }, "Cryptic Alliance Standing & Lore Archive"),
          el(
            "div",
            { className: "card-meta" },
            el(
              "button",
              { type: "button", className: "btn btn-chip btn-sm", onClick: () => ctx.navigate("#world/alliances") },
              "13 Alliances →"
            ),
            el(
              "button",
              { type: "button", className: "btn btn-chip btn-sm", onClick: () => ctx.navigate("#world/slates") },
              `Data-Slates (${unlockedSlates}/24) →`
            )
          )
        ),
        !inCampaign
          ? el(
              "p",
              { className: "muted", style: "margin: 0;" },
              "Faction standings are tracked inside an active campaign."
            )
          : factionEntries.length > 0
            ? el(
                "div",
                { className: "card-meta" },
                ...factionEntries.map(([fid, score]) =>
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
                )
              )
            : el(
                "p",
                { className: "muted", style: "margin: 0;" },
                "Neutral standing across all 13 Cryptic Alliances. Encounter wasteland envoys to build reputation."
              )
      );

      const journalCards = journalEntries.map((entry) => {
        const badges = [];
        if (entry.day != null) badges.push(el("span", { className: "badge badge-gold" }, `Day ${entry.day}`));
        const watchTxt = entry.watch_label || (entry.watch != null ? `Watch ${entry.watch}` : "");
        if (watchTxt) badges.push(el("span", { className: "badge" }, String(watchTxt)));
        if (entry.hex_coord) badges.push(el("span", { className: "badge" }, `Hex ${entry.hex_coord}`));
        if (entry.event_type) {
          badges.push(el("span", { className: "badge badge-ok" }, String(entry.event_type).replace(/_/g, " ")));
        }

        const mechText =
          typeof entry.mechanics === "string"
            ? entry.mechanics.trim()
            : entry.mechanics && typeof entry.mechanics === "object"
              ? Object.entries(entry.mechanics)
                  .map(([k, v]) => `${k.replace(/_/g, " ")}: ${v}`)
                  .join(" · ")
              : "";

        return el(
          "article",
          { className: "char-slot-card" },
          el(
            "div",
            { className: "char-mutation-head", style: "margin-bottom: 5px; flex-wrap: wrap; gap: 6px;" },
            el("strong", {}, entry.title || "Chronicle Entry"),
            badges.length > 0 ? el("div", { className: "card-meta" }, ...badges) : null
          ),
          entry.flavor ? el("p", { style: "margin: 0 0 4px; font-size: 0.87rem; line-height: 1.48;" }, entry.flavor) : null,
          mechText ? el("p", { className: "muted", style: "margin: 0; font-size: 0.8rem;" }, mechText) : null
        );
      });

      const journalPanel = el(
        "section",
        { className: "panel" },
        el(
          "div",
          { className: "char-sheet-header", style: "margin-bottom: 10px;" },
          el("h2", { style: "margin: 0; font-size: 1.15rem;" }, `Campaign Journal (${journalEntries.length})`),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              onClick: () => ctx.navigate(hasExp ? "#wasteland" : inCampaign ? "#haven/gate" : "#haven"),
            },
            hasExp ? "Continue Expedition →" : inCampaign ? "Start Expedition →" : "Start Campaign in Haven →"
          )
        ),
        journalCards.length > 0
          ? el(
              "div",
              { className: "char-slot-list", style: "max-height: 520px; overflow-y: auto; padding-right: 4px;" },
              ...journalCards
            )
          : el(
              "p",
              { className: "muted", style: "margin: 0;" },
              "Your 2471 AD wasteland chronicle begins the moment you step beyond Haven's palisade."
            )
      );

      const genLog = renderGenerationLog(draft.generation_log);
      const legacyNodes = [trophiesPanel, standingsPanel, journalPanel, genLog].filter(Boolean);
      target.append(...legacyNodes);
    }

    function renderBody() {
      if (!isMounted) return;
      clearEl(bodyHost);
      if (state.view === "welcome") {
        renderWelcomeView(bodyHost);
      } else if (state.view === "roster") {
        renderRosterView(bodyHost);
      } else if (state.view === "create") {
        renderCreateView(bodyHost);
      } else {
        renderSheetView(bodyHost);
      }
    }

    // React cleanly when top HUD switches active explorer while viewing sheet
    let unsubscribeChar = null;
    if (ctx.onActiveCharacterChange) {
      unsubscribeChar = ctx.onActiveCharacterChange((nextSheet) => {
        if (!isMounted) return;
        const nextId = nextSheet?.id || null;
        if (nextId && nextId !== state.selectedSheet?.id) {
          if (state.view === "sheet") {
            loadSheetForChar(nextId, nextSheet);
          } else {
            setLoadedSheet(nextSheet);
            if (state.view === "roster") {
              renderBody();
            }
          }
        }
      });
    }

    charactersModule._cleanup = () => {
      isMounted = false;
      if (typeof unsubscribeChar === "function") {
        unsubscribeChar();
        unsubscribeChar = null;
      }
    };

    // Initial bootstrap: load roster + outfitter + auto-open active explorer immediately for #explorer / #explorer/sheet!
    bodyHost.append(
      el("section", { className: "panel" }, el("p", { className: "muted" }, "Loading Explorer dossier…"))
    );

    try {
      await Promise.all([loadRoster(), loadOutfitterAndArtifacts()]);
      if (!isMounted) return;

      const activeChar = ctx.getActiveCharacter ? ctx.getActiveCharacter() : null;
      if (state.view === "sheet") {
        if (activeChar && activeChar.id) {
          await loadSheetForChar(activeChar.id, activeChar);
          return;
        } else if (state.roster.length > 0) {
          state.view = "roster";
        } else {
          state.view = "welcome";
        }
      } else if (activeChar && activeChar.id) {
        setLoadedSheet(activeChar);
      }
    } catch (err) {
      if (!isMounted) return;
      state.errorBanner = err.message || "Failed to load explorer roster.";
    }

    renderBody();
  },

  unmount() {
    if (typeof this._cleanup === "function") {
      this._cleanup();
      this._cleanup = null;
    }
  },
};

export default charactersModule;
