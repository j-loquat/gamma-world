/**
 * 2471 Amber Terminal Command Palette (Ctrl+K), Global & Context Hotkeys,
 * and Keyboard Shortcuts Cheat-Sheet for Gamma World 1st Edition Companion.
 *
 * Strictly zero-CDN, no raw HTML injection, and safe-DOM only via el().
 */

import {
  buildAllianceMedallion,
  buildItemIcon,
  clearEl,
  el,
} from "/web/js/ui_shared.js?v=20";

const SELECTED_SECTOR_STORAGE_KEY = "gw_selected_sector_v1";
const MAX_RENDERED_RESULTS = 18;

const CHART_COMPLEXITY_LABELS = {
  A: "Simple · Chart A",
  B: "Intermediate · Chart B",
  C: "Complex · Chart C",
};

const CATEGORY_ORDER = [
  "Quick Actions",
  "Saved Explorers",
  "Frontier Sectors",
  "Cryptic Alliances",
  "Bestiary Creatures",
  "Ancient Artifacts",
];

function normalizeText(value) {
  return String(value ?? "").trim().toLowerCase();
}

function formatCategoryLabel(raw) {
  return String(raw || "artifact")
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

function resolveArtifactIconKind(item) {
  const cat = normalizeText(item?.category);
  if (cat.includes("pistol") || cat.includes("rifle") || cat.includes("weapon") || cat.includes("grenade") || cat.includes("bomb") || cat.includes("melee")) {
    return "weapon";
  }
  if (cat.includes("armor") || cat.includes("shield")) {
    return "armor";
  }
  if (cat.includes("med") || cat.includes("chem") || cat.includes("pharm")) {
    return "medical";
  }
  if (cat.includes("robot") || cat.includes("borg")) {
    return "robot";
  }
  if (cat.includes("power") || cat.includes("energy")) {
    return "energy";
  }
  return "artifact";
}

function resolveArtifactChartLabel(item) {
  const raw = String(item?.chart || item?.complexity || "").trim().toUpperCase();
  if (CHART_COMPLEXITY_LABELS[raw]) return CHART_COMPLEXITY_LABELS[raw];
  if (raw) return `Chart ${raw}`;
  return "Ancient Tech";
}

function isEditableTarget(target) {
  const checkNode = (node) => {
    if (!node || typeof node !== "object") return false;
    const tag = String(node.tagName || "").toUpperCase();
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") {
      return true;
    }
    if (node.isContentEditable) return true;
    if (typeof node.getAttribute === "function") {
      const ce = node.getAttribute("contenteditable");
      if (ce === "" || ce === "true" || ce === "plaintext-only") {
        return true;
      }
    }
    return false;
  };
  return checkNode(target) || checkNode(document.activeElement);
}

function hasOpenDialog() {
  const openDlg = document.querySelector("dialog[open]");
  return Boolean(openDlg);
}

function isCommandPaletteOpen() {
  const root = document.getElementById("command-palette-root");
  if (!root || !root.isConnected) return false;
  const dlg = typeof root.closest === "function" ? root.closest("dialog") : null;
  if (!dlg) return true;
  return Boolean(dlg.open || dlg.hasAttribute?.("open"));
}

function resolveCurrentRouteKey(ctx) {
  const hash = String(window.location?.hash || "").replace(/^#\/?/, "").trim().toLowerCase();
  if (hash) {
    const parts = hash.split("/").filter(Boolean);
    const head = parts[0] || "";
    const sub = parts[1] || "";
    if (head === "combat") return "combat";
    if (head === "wasteland" || head === "expedition") return "wasteland";
    if (head === "referee") {
      return sub === "prep" || sub === "workshop" || sub === "artifacts" || sub === "bestiary"
        ? "referee-prep"
        : "referee-live";
    }
    return head;
  }
  const mode = typeof ctx.getAppMode === "function" ? ctx.getAppMode() : "play";
  return mode === "referee" ? "referee-live" : "haven";
}

function scoreEntry(entry, query) {
  if (!query) return 100 - entry.priority;
  const title = normalizeText(entry.title);
  const subtitle = normalizeText(entry.subtitle);
  const keywords = normalizeText(entry.keywords);
  const meta = normalizeText(entry.meta);

  if (title === query) return 1000 - entry.priority;
  if (title.startsWith(query)) return 800 - entry.priority;
  if (title.includes(query)) return 620 - entry.priority;
  if (keywords.includes(query)) return 460 - entry.priority;
  if (subtitle.includes(query)) return 360 - entry.priority;
  if (meta.includes(query)) return 260 - entry.priority;

  const tokens = query.split(/\s+/).filter(Boolean);
  if (tokens.length > 1) {
    const haystack = `${title} ${subtitle} ${keywords} ${meta}`;
    if (tokens.every((tok) => haystack.includes(tok))) {
      return 300 - entry.priority;
    }
  }
  return -1;
}

function safeClick(node) {
  if (!node || node.disabled) return false;
  node.click();
  return true;
}

function getEnabledButtons(root, selector) {
  if (!root || typeof root.querySelectorAll !== "function") return [];
  return Array.from(root.querySelectorAll(selector)).filter((btn) => !btn.disabled);
}

/**
 * Initialize the 2471 Amber Terminal Command Palette and global/context hotkeys.
 */
export function initCommandPaletteAndHotkeys(ctx) {
  const safeCtx = ctx || {};
  const apiJson = safeCtx.apiJson || safeCtx.api;
  const openDialog = safeCtx.openDialog || safeCtx.openModal;
  const closeDialog = safeCtx.closeDialog || safeCtx.closeModal;

  const cache = {
    creatures: null,
    artifacts: null,
    codex: null,
    codexCharId: "__unloaded__",
    inFlight: null,
    loadWarnings: [],
  };

  let paletteSessionSeq = 0;

  async function ensureDatasetsLoaded(onUpdate) {
    if (typeof apiJson !== "function") {
      return;
    }
    const activeChar = safeCtx.getActiveCharacter?.() || null;
    const activeCharId = activeChar?.id ? String(activeChar.id) : "";
    const needCreatures = !Array.isArray(cache.creatures);
    const needArtifacts = !Array.isArray(cache.artifacts);
    const needCodex = !cache.codex || cache.codexCharId !== activeCharId;

    if (!needCreatures && !needArtifacts && !needCodex) {
      return;
    }
    if (cache.inFlight) {
      await cache.inFlight;
      return;
    }

    const warnings = [];
    const tasks = [];

    if (needCreatures) {
      tasks.push(
        apiJson("/api/creatures")
          .then((res) => {
            cache.creatures = Array.isArray(res) ? res : [];
          })
          .catch(() => {
            cache.creatures = [];
            warnings.push("Bestiary unavailable");
          })
      );
    }

    if (needArtifacts) {
      tasks.push(
        apiJson("/api/artifacts")
          .then((res) => {
            cache.artifacts = Array.isArray(res?.items)
              ? res.items
              : Array.isArray(res)
                ? res
                : [];
          })
          .catch(() => {
            cache.artifacts = [];
            warnings.push("Artifacts unavailable");
          })
      );
    }

    if (needCodex) {
      const query = activeCharId
        ? `?char_id=${encodeURIComponent(activeCharId)}`
        : "";
      tasks.push(
        apiJson(`/api/world/codex${query}`)
          .then((res) => {
            cache.codex = res && typeof res === "object" ? res : { sectors: [], alliances: [] };
            cache.codexCharId = activeCharId;
          })
          .catch(() => {
            cache.codex = { sectors: [], alliances: [] };
            cache.codexCharId = activeCharId;
            warnings.push("World Codex unavailable");
          })
      );
    }

    cache.inFlight = Promise.allSettled(tasks).finally(() => {
      cache.loadWarnings = warnings;
      cache.inFlight = null;
      if (typeof onUpdate === "function") {
        onUpdate();
      }
    });

    await cache.inFlight;
  }

  async function runQuickRoll(expression) {
    safeCtx.audio?.playSfx?.("dice_clack");
    if (typeof safeCtx.runDiceRoll === "function") {
      safeCtx.openDiceTray?.(true);
      await safeCtx.runDiceRoll(expression);
      return;
    }
    safeCtx.openDiceTray?.(true);
    if (typeof apiJson === "function") {
      try {
        const res = await apiJson("/api/dice/roll", {
          method: "POST",
          body: JSON.stringify({ expression }),
        });
        safeCtx.showToast?.(`Rolled ${expression}: ${res.total} (${res.detail})`, "gold", 3000);
      } catch (err) {
        safeCtx.showToast?.(err?.message || `Roll ${expression} failed.`, "danger", 2600);
      }
    }
  }

  function openCreatureQuickView(creature, trigger = null) {
    if (!creature || typeof openDialog !== "function") return;
    const stats = creature.stats || {};
    const statItems = [
      ["Armor Class", stats.armor_class ?? "—"],
      ["Movement", stats.movement ?? "—"],
      ["Hit Dice / HP", stats.hit_dice ?? "—"],
      ["Appearing", stats.number_appearing ?? "—"],
    ];

    const statsList = el(
      "dl",
      { className: "stats cp-detail-stats" },
      ...statItems.map(([label, val]) =>
        el("div", {}, el("dt", {}, label), el("dd", {}, String(val)))
      )
    );

    const abilities = Array.isArray(creature.special_abilities)
      ? creature.special_abilities
      : [];
    const abilitiesList =
      abilities.length > 0
        ? el(
            "ul",
            { className: "abilities" },
            ...abilities.map((ab) =>
              el(
                "li",
                {},
                el("strong", {}, `${ab.name || "Ability"}: `),
                document.createTextNode(String(ab.description || ""))
              )
            )
          )
        : el("p", { className: "muted" }, "No special abilities listed.");

    const imgWrap = el("div", { className: "cp-detail-media" });
    if (creature.image_url) {
      const img = el("img", {
        className: "detail-image cp-creature-img",
        src: creature.image_url,
        alt: creature.name || "Creature",
        onError: () => {
          imgWrap.hidden = true;
        },
      });
      imgWrap.append(img);
    } else {
      imgWrap.hidden = true;
    }

    const actions = el(
      "div",
      { className: "cp-detail-actions" },
      typeof safeCtx.launchCombat === "function"
        ? el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              onClick: () => {
                safeCtx.launchCombat({ creatureSlug: creature.slug });
              },
            },
            "Fight in Combat Arena"
          )
        : null,
      el(
        "button",
        {
          type: "button",
          className: "btn btn-secondary btn-sm",
          onClick: () => {
            closeDialog?.();
            safeCtx.setAppMode?.("referee");
            safeCtx.navigate?.("#referee/bestiary");
          },
        },
        "Open in Bestiary"
      ),
      el(
        "button",
        {
          type: "button",
          className: "btn btn-secondary btn-sm",
          onClick: () => openCommandPalette(),
        },
        "← Back to Palette"
      )
    );

    const content = el(
      "div",
      { className: "creature-detail-grid cp-detail-grid" },
      imgWrap,
      el(
        "div",
        { className: "details cp-detail-body" },
        statsList,
        actions,
        el("h3", {}, "Description"),
        el("p", { className: "description" }, String(creature.description || "No description recorded.")),
        el("h3", {}, "Special Abilities"),
        abilitiesList
      )
    );

    openDialog({
      title: creature.name || "Creature",
      subtitle: creature.base_species || "1978 Bestiary Entry",
      content,
      trigger,
    });
  }

  function openArtifactQuickView(item, trigger = null) {
    if (!item || typeof openDialog !== "function") return;
    const chartLabel = resolveArtifactChartLabel(item);
    const catLabel = formatCategoryLabel(item.category);
    const statRows = [
      ["Category", catLabel],
      ["Complexity", chartLabel],
    ];
    if (item.weapon_class !== null && item.weapon_class !== undefined) {
      statRows.push(["Weapon Class", `WC ${item.weapon_class}`]);
    }
    if (item.armor_class !== null && item.armor_class !== undefined) {
      statRows.push(["Armor Class", `AC ${item.armor_class}`]);
    }
    if (item.damage) statRows.push(["Damage", String(item.damage)]);
    if (item.range) statRows.push(["Range", String(item.range)]);
    if (item.power_source) statRows.push(["Power Source", String(item.power_source)]);
    if (item.shots_or_duration) statRows.push(["Shots / Duration", String(item.shots_or_duration)]);

    const statsList = el(
      "dl",
      { className: "stats cp-detail-stats" },
      ...statRows.map(([label, val]) =>
        el("div", {}, el("dt", {}, label), el("dd", {}, String(val)))
      )
    );

    const iconNode = buildItemIcon(item, resolveArtifactIconKind(item), "is-lg");

    const content = el(
      "div",
      { className: "cp-artifact-detail" },
      el(
        "div",
        { className: "cp-artifact-head" },
        iconNode,
        el(
          "div",
          { className: "cp-artifact-head-copy" },
          el("span", { className: "badge badge-gold" }, chartLabel),
          el("span", { className: "badge" }, catLabel)
        )
      ),
      statsList,
      item.weight_or_notes
        ? el("p", { className: "muted" }, el("strong", {}, "Notes: "), String(item.weight_or_notes))
        : null,
      el("h3", {}, "Rules & Description"),
      el("p", { className: "description" }, String(item.description || "No technical notes recorded.")),
      el(
        "div",
        { className: "cp-detail-actions" },
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            onClick: () => {
              closeDialog?.();
              safeCtx.navigate?.("#artifact-lab");
            },
          },
          "Open Artifact Bench"
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary btn-sm",
            onClick: () => openCommandPalette(),
          },
          "← Back to Palette"
        )
      )
    );

    openDialog({
      title: item.name || "Ancient Artifact",
      subtitle: `${catLabel} · ${chartLabel}`,
      content,
      trigger,
    });
  }

  function openAllianceQuickView(alliance, trigger = null) {
    if (!alliance || typeof openDialog !== "function") return;
    const inCampaign =
      Boolean(alliance.in_campaign) &&
      alliance.reputation !== null &&
      alliance.reputation !== undefined;
    const repNum = inCampaign ? Number(alliance.reputation) : null;
    const reactNum = Number(alliance.reaction_mod || 0);
    const aliases = Array.isArray(alliance.aliases) ? alliance.aliases : [];
    const verdict = Array.isArray(alliance.explorer_verdict) ? alliance.explorer_verdict : [];

    const medallion = buildAllianceMedallion(alliance, {
      className: "world-alliance-emblem cp-alliance-medallion-lg",
      fallbackGlyph: alliance.emblem || "⚑",
    });

    const content = el(
      "div",
      { className: "cp-alliance-detail" },
      el(
        "div",
        { className: "cp-alliance-head" },
        medallion,
        el(
          "div",
          { className: "cp-alliance-head-copy" },
          aliases.length > 0
            ? el("p", { className: "muted" }, `Also known as: ${aliases.join(", ")}`)
            : null,
          el(
            "div",
            { className: "cp-badge-row" },
            inCampaign
              ? el(
                  "span",
                  { className: "badge badge-gold" },
                  `${alliance.standing || "Standing"} (${repNum >= 0 ? "+" : ""}${repNum})`
                )
              : el("span", { className: "badge" }, "1978 Cryptic Alliance"),
            reactNum !== 0
              ? el(
                  "span",
                  { className: reactNum > 0 ? "badge badge-ok" : "badge badge-danger" },
                  `Reaction ${reactNum > 0 ? "+" : ""}${reactNum}`
                )
              : null
          )
        )
      ),
      el("p", { className: "description" }, String(alliance.summary || "")),
      el(
        "dl",
        { className: "stats cp-detail-stats" },
        alliance.goals ? el("div", {}, el("dt", {}, "Goals"), el("dd", {}, String(alliance.goals))) : null,
        alliance.secret_sign
          ? el("div", {}, el("dt", {}, "Secret Sign"), el("dd", {}, String(alliance.secret_sign)))
          : null,
        alliance.headquarters_or_locations
          ? el("div", {}, el("dt", {}, "Territory"), el("dd", {}, String(alliance.headquarters_or_locations)))
          : null,
        alliance.attitude
          ? el("div", {}, el("dt", {}, "Attitude"), el("dd", {}, String(alliance.attitude)))
          : null
      ),
      verdict.length > 0
        ? el(
            "div",
            { className: "cp-verdict-box" },
            el("h3", {}, "Standing Notes"),
            el("ul", { className: "abilities" }, ...verdict.map((line) => el("li", {}, String(line))))
          )
        : null,
      el(
        "div",
        { className: "cp-detail-actions" },
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            onClick: () => {
              closeDialog?.();
              safeCtx.navigate?.("#world/alliances");
            },
          },
          "Open in World Atlas"
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary btn-sm",
            onClick: () => openCommandPalette(),
          },
          "← Back to Palette"
        )
      )
    );

    openDialog({
      title: alliance.name || "Cryptic Alliance",
      subtitle: "2471 AD Faction Dossier",
      content,
      trigger,
    });
  }

  function buildCatalogEntries() {
    const entries = [];
    const currentMode = typeof safeCtx.getAppMode === "function" ? safeCtx.getAppMode() : "play";
    const activeChar = safeCtx.getActiveCharacter?.() || null;

    // 1. Quick Actions
    const quickDefs = [
      {
        id: "act-roll-1d20",
        title: "Roll 1d20",
        subtitle: "Attack / check roll in Dice Tray",
        meta: "Dice",
        keywords: "roll d20 die attack check",
        run: () => runQuickRoll("1d20"),
      },
      {
        id: "act-roll-2d6",
        title: "Roll 2d6",
        subtitle: "Reaction / condition roll in Dice Tray",
        meta: "Dice",
        keywords: "roll 2d6 reaction condition",
        run: () => runQuickRoll("2d6"),
      },
      {
        id: "act-roll-3d6",
        title: "Roll 3d6",
        subtitle: "Ability / Medi-Kit roll in Dice Tray",
        meta: "Dice",
        keywords: "roll 3d6 ability stat heal",
        run: () => runQuickRoll("3d6"),
      },
      {
        id: "act-roll-d100",
        title: "Roll d100",
        subtitle: "Percentile chart roll in Dice Tray",
        meta: "Dice",
        keywords: "roll d100 d% percentile chart",
        run: () => runQuickRoll("1d100"),
      },
      {
        id: "act-dice-tray",
        title: "Toggle Dice Tray",
        subtitle: "Show or hide the header dice roller (D)",
        meta: "Hotkey D",
        keywords: "dice tray roller toggle",
        run: () => {
          const btn = document.getElementById("dice-tray-toggle");
          if (btn) btn.click();
          else safeCtx.openDiceTray?.(true);
        },
      },
      {
        id: "act-sound",
        title: "Toggle Sound",
        subtitle: "Switch procedural wasteland audio and SFX",
        meta: "Audio",
        keywords: "sound audio mute ambience sfx",
        run: () => {
          const btn = document.getElementById("sound-toggle-btn");
          if (btn) btn.click();
          else safeCtx.audio?.toggle?.();
        },
      },
      {
        id: "act-mode",
        title:
          currentMode === "referee"
            ? "Switch Mode: Play & Explore"
            : "Switch Mode: Referee Tools",
        subtitle: "Switch between Play & Explore and Physical Tabletop Referee Tools",
        meta: "Mode",
        keywords: "switch mode play explore referee tools tabletop",
        run: () => {
          const next = currentMode === "referee" ? "play" : "referee";
          safeCtx.setAppMode?.(next, { navigateToDefault: true });
        },
      },
      {
        id: "act-nav-haven",
        title: "Go to Haven Outpost",
        subtitle: "Return to Broken Spindle stockade districts",
        meta: "#haven",
        keywords: "navigate haven outpost camp cantina bench bays gate",
        run: () => safeCtx.navigate?.("#haven"),
      },
      {
        id: "act-nav-wasteland",
        title: "Go to Wasteland",
        subtitle: "Open active hex sector exploration map",
        meta: "#wasteland",
        keywords: "navigate wasteland expedition hex map sector",
        run: () => safeCtx.navigate?.("#wasteland"),
      },
      {
        id: "act-nav-explorer",
        title: "Go to Explorer Sheet",
        subtitle: "Inspect stats, mutations, gear, and bio",
        meta: "#explorer/sheet",
        keywords: "navigate explorer character sheet mutations inventory",
        run: () => safeCtx.navigate?.("#explorer/sheet"),
      },
      {
        id: "act-nav-world",
        title: "Go to World Atlas",
        subtitle: "Browse 2471 lore, sectors, and Cryptic Alliances",
        meta: "#world",
        keywords: "navigate world atlas codex lore alliances sectors",
        run: () => safeCtx.navigate?.("#world"),
      },
      {
        id: "act-nav-ref-live",
        title: "Go to Run the Table",
        subtitle: "1978 Referee screen matrices and live encounter tracker",
        meta: "#referee/live",
        keywords: "navigate referee live run table matrix screen",
        run: () => {
          safeCtx.setAppMode?.("referee");
          safeCtx.navigate?.("#referee/live");
        },
      },
      {
        id: "act-nav-ref-prep",
        title: "Go to Campaign Prep",
        subtitle: "Locations, hoards, NPC forge, packets, and library",
        meta: "#referee/prep",
        keywords: "navigate referee campaign prep binder hoards npcs packets",
        run: () => {
          safeCtx.setAppMode?.("referee");
          safeCtx.navigate?.("#referee/prep");
        },
      },
      {
        id: "act-hotkeys",
        title: "Keyboard Shortcuts Cheat-Sheet (?)",
        subtitle: "View global, Combat, Referee Live, and Hex Map hotkeys",
        meta: "Hotkey ?",
        keywords: "keyboard shortcuts hotkeys help cheat sheet",
        keepOpen: true,
        run: () => openHotkeysCheatSheet(),
      },
    ];

    quickDefs.forEach((def, idx) => {
      entries.push({
        id: def.id,
        category: "Quick Actions",
        priority: idx,
        title: def.title,
        subtitle: def.subtitle,
        meta: def.meta,
        keywords: def.keywords,
        leadingNode: () => el("span", { className: "cp-item-glyph", "aria-hidden": "true" }, "▸"),
        keepOpen: Boolean(def.keepOpen),
        onSelect: def.run,
      });
    });

    // 2. Saved Explorers
    const roster = typeof safeCtx.getRoster === "function" ? safeCtx.getRoster() : [];
    (Array.isArray(roster) ? roster : []).forEach((c, idx) => {
      if (!c || !c.id) return;
      const isCurrent = activeChar && activeChar.id === c.id;
      const hpCur = Number(c.current_hp ?? 0);
      const hpMax = Math.max(1, Number(c.max_hp ?? 1));
      entries.push({
        id: `exp-${c.id}`,
        category: "Saved Explorers",
        priority: 20 + idx,
        title: c.name || "Explorer",
        subtitle: `${c.character_type || "Explorer"}${c.base_animal_species ? ` · ${c.base_animal_species}` : ""}${isCurrent ? " · Active" : ""}`,
        meta: `HP ${hpCur}/${hpMax} · AC ${c.armor_class ?? 10}`,
        keywords: `explorer character roster ${c.character_type || ""} ${c.base_animal_species || ""}`,
        leadingNode: () => el("span", { className: "cp-item-glyph", "aria-hidden": "true" }, isCurrent ? "★" : "●"),
        onSelect: async () => {
          const sheet = await safeCtx.setActiveCharacter?.(c.id);
          if (sheet) {
            safeCtx.showToast?.(`Active Explorer: ${sheet.name}`, "gold", 2200);
          }
        },
      });
    });

    // 3. Frontier Sectors
    const sectors = Array.isArray(cache.codex?.sectors) ? cache.codex.sectors : [];
    sectors.forEach((sec, idx) => {
      if (!sec || !sec.id) return;
      entries.push({
        id: `sec-${sec.id}`,
        category: "Frontier Sectors",
        priority: 40 + idx,
        title: sec.name || sec.id,
        subtitle: sec.tagline || sec.vibe || "",
        meta: `${sec.difficulty || "Sector"} · ${formatCategoryLabel(sec.primary_biome || "ruins")}`,
        keywords: `sector frontier map ${sec.difficulty || ""} ${sec.primary_biome || ""} ${sec.vibe || ""}`,
        leadingNode: () => el("span", { className: "cp-item-glyph", "aria-hidden": "true" }, "◈"),
        onSelect: () => {
          try {
            sessionStorage.setItem(SELECTED_SECTOR_STORAGE_KEY, String(sec.id));
          } catch {
            // ignore storage errors
          }
          const target =
            currentMode === "play" && activeChar?.id ? "#haven/gate" : "#world/sectors";
          safeCtx.navigate?.(target);
        },
      });
    });

    // 4. Cryptic Alliances
    const alliances = Array.isArray(cache.codex?.alliances) ? cache.codex.alliances : [];
    alliances.forEach((al, idx) => {
      if (!al || !al.id) return;
      const aliasText = Array.isArray(al.aliases) ? al.aliases.join(" ") : "";
      entries.push({
        id: `ali-${al.id}`,
        category: "Cryptic Alliances",
        priority: 60 + idx,
        title: al.name || al.id,
        subtitle: al.goals || al.summary || "",
        meta: al.in_campaign ? String(al.standing || "Alliance") : "Alliance",
        keywords: `alliance faction cryptic ${aliasText} ${al.summary || ""} ${al.secret_sign || ""}`,
        leadingNode: () =>
          buildAllianceMedallion(al, {
            className: "cp-alliance-medallion",
            fallbackGlyph: al.emblem || "⚑",
          }),
        keepOpen: true,
        onSelect: (triggerEl) => openAllianceQuickView(al, triggerEl),
      });
    });

    // 5. Bestiary Creatures
    const creatures = Array.isArray(cache.creatures) ? cache.creatures : [];
    creatures.forEach((cr, idx) => {
      if (!cr || !cr.slug) return;
      const ac = cr.stats?.armor_class ?? "?";
      const hd = cr.stats?.hit_dice ?? "?";
      entries.push({
        id: `cr-${cr.slug}`,
        category: "Bestiary Creatures",
        priority: 80 + idx,
        title: cr.name || cr.slug,
        subtitle: cr.base_species || "Mutant Creature",
        meta: `AC ${ac} · HD ${hd}`,
        keywords: `creature bestiary monster ${cr.slug} ${cr.base_species || ""} ${cr.description || ""}`,
        leadingNode: () => el("span", { className: "cp-item-glyph", "aria-hidden": "true" }, "☠"),
        keepOpen: true,
        onSelect: (triggerEl) => openCreatureQuickView(cr, triggerEl),
      });
    });

    // 6. Ancient Artifacts
    const artifacts = Array.isArray(cache.artifacts) ? cache.artifacts : [];
    artifacts.forEach((item, idx) => {
      if (!item || !item.name) return;
      const catLabel = formatCategoryLabel(item.category);
      const chartLabel = resolveArtifactChartLabel(item);
      entries.push({
        id: `art-${item.id || idx}`,
        category: "Ancient Artifacts",
        priority: 110 + idx,
        title: item.name,
        subtitle: `${catLabel}${item.damage ? ` · ${item.damage}` : ""}`,
        meta: chartLabel,
        keywords: `artifact relic tech ${item.id || ""} ${item.category || ""} ${item.chart || ""} ${item.power_source || ""} ${item.description || ""}`,
        leadingNode: () =>
          buildItemIcon(item, resolveArtifactIconKind(item), "cp-item-icon"),
        keepOpen: true,
        onSelect: (triggerEl) => openArtifactQuickView(item, triggerEl),
      });
    });

    return entries;
  }

  function openCommandPalette() {
    if (typeof openDialog !== "function") {
      return Promise.resolve();
    }

    const sessionId = ++paletteSessionSeq;
    const inputEl = el("input", {
      id: "command-palette-input",
      className: "command-palette-input",
      type: "search",
      placeholder: "Search 48 creatures, 80 artifacts, 13 alliances, sectors, rolls…",
      autocomplete: "off",
      spellcheck: "false",
      "aria-label": "Command Palette Search",
    });

    const statusEl = el(
      "div",
      { className: "command-palette-status", role: "status", "aria-live": "polite" },
      "2471 AMBER TERMINAL · READY"
    );

    const listEl = el("div", {
      className: "command-palette-list",
      role: "listbox",
      "aria-label": "Command Palette Results",
    });

    const footerEl = el(
      "div",
      { className: "command-palette-footer" },
      el("span", { className: "cp-footer-count" }, ""),
      el(
        "span",
        { className: "cp-footer-hints" },
        el("kbd", { className: "hotkey-kbd" }, "↑↓"),
        " Navigate · ",
        el("kbd", { className: "hotkey-kbd" }, "Enter"),
        " Select · ",
        el("kbd", { className: "hotkey-kbd" }, "Esc"),
        " Close"
      )
    );
    const countSpan = footerEl.querySelector(".cp-footer-count");

    const rootEl = el(
      "div",
      { id: "command-palette-root", className: "command-palette" },
      el(
        "div",
        { className: "command-palette-search-wrap" },
        el("span", { className: "command-palette-prompt", "aria-hidden": "true" }, ">_"),
        inputEl
      ),
      statusEl,
      listEl,
      footerEl
    );

    let visibleEntries = [];
    let renderedButtons = [];
    let selectedIndex = 0;

    function updateSelectedHighlight() {
      renderedButtons.forEach((btn, idx) => {
        const isSel = idx === selectedIndex;
        btn.classList.toggle("is-selected", isSel);
        btn.setAttribute("aria-selected", String(isSel));
        if (isSel && typeof btn.scrollIntoView === "function") {
          btn.scrollIntoView({ block: "nearest" });
        }
      });
    }

    function activateEntry(idx) {
      const entry = visibleEntries[idx];
      const triggerBtn = renderedButtons[idx] || inputEl;
      if (!entry) return;
      if (!entry.keepOpen) {
        closeDialog?.();
      }
      Promise.resolve(entry.onSelect(triggerBtn)).catch((err) => {
        safeCtx.showToast?.(err?.message || "Command failed.", "danger", 2600);
      });
    }

    function renderResults() {
      if (sessionId !== paletteSessionSeq || !rootEl.isConnected) return;
      const query = normalizeText(inputEl.value);
      const allEntries = buildCatalogEntries();

      let matches = [];
      if (!query) {
        const ordered = [...allEntries].sort((a, b) => a.priority - b.priority);
        matches = ordered;
      } else {
        matches = allEntries
          .map((entry) => ({ entry, score: scoreEntry(entry, query) }))
          .filter((row) => row.score >= 0)
          .sort((a, b) => b.score - a.score || a.entry.priority - b.entry.priority)
          .map((row) => row.entry);
      }

      const totalCount = matches.length;
      visibleEntries = matches.slice(0, MAX_RENDERED_RESULTS);
      if (selectedIndex >= visibleEntries.length) {
        selectedIndex = 0;
      }

      // Preserve category grouping cleanly when query is empty or matches span categories
      const groupedRows = query
        ? visibleEntries
        : [...visibleEntries].sort(
            (a, b) =>
              CATEGORY_ORDER.indexOf(a.category) - CATEGORY_ORDER.indexOf(b.category) ||
              a.priority - b.priority
          );
      visibleEntries = groupedRows;

      clearEl(listEl);
      renderedButtons = [];

      if (visibleEntries.length === 0) {
        listEl.append(
          el(
            "p",
            { className: "command-palette-empty muted" },
            `No terminal entries match "${inputEl.value.trim()}". Try a creature, artifact, alliance, sector, or roll.`
          )
        );
      } else {
        let lastCat = "";
        visibleEntries.forEach((entry, idx) => {
          if (entry.category !== lastCat) {
            lastCat = entry.category;
            listEl.append(el("div", { className: "command-palette-group" }, lastCat));
          }
          const isSel = idx === selectedIndex;
          const btn = el(
            "button",
            {
              type: "button",
              role: "option",
              "aria-selected": String(isSel),
              className: `command-palette-item${isSel ? " is-selected" : ""}`,
              dataset: { cpId: entry.id, cpCategory: entry.category },
              onMouseenter: () => {
                selectedIndex = idx;
                updateSelectedHighlight();
              },
              onClick: () => {
                selectedIndex = idx;
                activateEntry(idx);
              },
            },
            el("span", { className: "command-palette-item-lead" }, entry.leadingNode()),
            el(
              "span",
              { className: "command-palette-item-main" },
              el("span", { className: "command-palette-item-title" }, entry.title),
              entry.subtitle
                ? el("span", { className: "command-palette-item-sub" }, entry.subtitle)
                : null
            ),
            entry.meta
              ? el("span", { className: "command-palette-item-meta" }, entry.meta)
              : null
          );
          renderedButtons.push(btn);
          listEl.append(btn);
        });
      }

      if (cache.inFlight) {
        statusEl.textContent = "INDEXING ARCHIVE (CREATURES · ARTIFACTS · CODEX)…";
      } else if (cache.loadWarnings.length > 0) {
        statusEl.textContent = `ONLINE · PARTIAL INDEX (${cache.loadWarnings.join(" · ")})`;
      } else {
        const cCount = cache.creatures?.length ?? 0;
        const aCount = cache.artifacts?.length ?? 0;
        const fCount = cache.codex?.alliances?.length ?? 0;
        const sCount = cache.codex?.sectors?.length ?? 0;
        statusEl.textContent = `INDEX READY · ${cCount} CREATURES · ${aCount} ARTIFACTS · ${fCount} ALLIANCES · ${sCount} SECTORS`;
      }

      if (countSpan) {
        countSpan.textContent = `Showing ${visibleEntries.length} of ${totalCount} match${totalCount === 1 ? "" : "es"}`;
      }
    }

    inputEl.addEventListener("input", () => {
      selectedIndex = 0;
      renderResults();
    });

    rootEl.addEventListener("keydown", (event) => {
      const key = String(event.key || "");
      if (key === "ArrowDown") {
        event.preventDefault();
        if (visibleEntries.length > 0) {
          selectedIndex = (selectedIndex + 1) % visibleEntries.length;
          updateSelectedHighlight();
        }
      } else if (key === "ArrowUp") {
        event.preventDefault();
        if (visibleEntries.length > 0) {
          selectedIndex = (selectedIndex - 1 + visibleEntries.length) % visibleEntries.length;
          updateSelectedHighlight();
        }
      } else if (key === "Enter") {
        if (visibleEntries.length > 0) {
          event.preventDefault();
          event.stopPropagation();
          activateEntry(selectedIndex);
        }
      } else if (key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        closeDialog?.();
      }
    });

    openDialog({
      title: "2471 Amber Terminal · Command Palette",
      subtitle: "Jump to creatures, artifacts, alliances, sectors, explorers, or quick actions (↑↓ · Enter · Esc)",
      content: rootEl,
    });

    renderResults();
    if (typeof inputEl.focus === "function") {
      inputEl.focus();
    }

    return ensureDatasetsLoaded(() => {
      if (sessionId === paletteSessionSeq && isCommandPaletteOpen()) {
        renderResults();
      }
    });
  }

  function buildHotkeySection(title, rows) {
    return el(
      "section",
      { className: "hotkeys-section" },
      el("h3", { className: "hotkeys-section-title" }, title),
      el(
        "ul",
        { className: "hotkeys-list" },
        ...rows.map(([keys, desc]) =>
          el(
            "li",
            { className: "hotkey-row" },
            el("span", { className: "hotkey-keys" }, el("kbd", { className: "hotkey-kbd" }, keys)),
            el("span", { className: "hotkey-desc" }, desc)
          )
        )
      )
    );
  }

  function openHotkeysCheatSheet() {
    if (typeof openDialog !== "function") return;
    const grid = el(
      "div",
      { id: "hotkeys-cheat-sheet", className: "hotkeys-grid" },
      buildHotkeySection("Global Terminal", [
        ["Ctrl+K / Cmd+K", "Open or toggle 2471 Amber Command Palette"],
        ["?", "Open this Keyboard Shortcuts Cheat-Sheet"],
        ["D", "Toggle the header Dice Roller tray"],
        ["Esc", "Close active dialog or palette"],
      ]),
      buildHotkeySection("Combat Arena (#combat)", [
        ["1–4", "Select enabled weapon 1 through 4"],
        ["C", "Take Cover tactical maneuver"],
        ["A", "Aim Steady tactical maneuver"],
        ["R", "Catch Breath / Rest (+1 AC guard)"],
        ["H", "Use Medi-Kit (3d6 HP heal)"],
      ]),
      buildHotkeySection("Referee Live (#referee/live)", [
        ["1–5", "Switch 1978 Matrix / Live session tabs"],
      ]),
      buildHotkeySection("Wasteland Hex Map (#wasteland)", [
        ["Arrow Keys", "Move focus between reachable sector hexes"],
        ["Enter / Space", "Travel to the focused reachable hex"],
      ])
    );

    openDialog({
      title: "Keyboard Shortcuts Cheat-Sheet",
      subtitle: "Single-key hotkeys pause while typing or inside open dialogs",
      content: grid,
    });
  }

  function handleCombatHotkey(keyLower) {
    if (keyLower >= "1" && keyLower <= "4") {
      const idx = Number(keyLower) - 1;
      const actionBar = document.querySelector(".combat-action-bar");
      const barWeaponBtns = actionBar
        ? getEnabledButtons(actionBar, ".combat-weapon-btn")
        : [];
      const candidates =
        barWeaponBtns.length > 0
          ? barWeaponBtns
          : getEnabledButtons(document, ".combat-weapon-list .combat-weapon-btn");
      return safeClick(candidates[idx]);
    }
    if (keyLower === "c") {
      return safeClick(document.querySelector('[data-tactical-maneuver="take_cover"]'));
    }
    if (keyLower === "a") {
      return safeClick(document.querySelector('[data-tactical-maneuver="aim_steady"]'));
    }
    if (keyLower === "r") {
      const actionBar = document.querySelector(".combat-action-bar");
      const restBtn =
        document.getElementById("combat-rest-turn-btn") ||
        document.getElementById("combat-rest-primary-btn") ||
        (actionBar
          ? Array.from(actionBar.querySelectorAll("button")).find((btn) =>
              /catch breath|rest \/ hold/i.test(String(btn.textContent || ""))
            )
          : null);
      return safeClick(restBtn);
    }
    if (keyLower === "h") {
      const actionBar = document.querySelector(".combat-action-bar");
      const barHealBtn = actionBar
        ? Array.from(actionBar.querySelectorAll("button.combat-heal-btn")).find(
            (btn) => !btn.disabled && /medi-kit/i.test(String(btn.textContent || ""))
          )
        : null;
      const packHealBtn = document.querySelector(".combat-pack-heal");
      return safeClick(barHealBtn || packHealBtn);
    }
    return false;
  }

  function handleRefereeLiveHotkey(keyLower) {
    if (keyLower < "1" || keyLower > "5") return false;
    const idx = Number(keyLower) - 1;
    const matrixTabs = document.querySelectorAll(
      '[role="tablist"][aria-label="1978 Matrix Selector"] [role="tab"]'
    );
    const liveToolTabs = document.querySelectorAll(
      '[role="tablist"][aria-label="Live Session Tools"] [role="tab"]'
    );
    const tabs =
      matrixTabs.length > 0
        ? Array.from(matrixTabs)
        : liveToolTabs.length > 0
          ? Array.from(liveToolTabs)
          : Array.from(document.querySelectorAll('[role="tab"]'));
    return safeClick(tabs[idx]);
  }

  function handleHexMapArrowKey(key) {
    if (
      key !== "ArrowRight" &&
      key !== "ArrowLeft" &&
      key !== "ArrowDown" &&
      key !== "ArrowUp"
    ) {
      return false;
    }
    const active = document.activeElement;
    if (!active || typeof active.getAttribute !== "function") return false;
    const activeLabel = String(active.getAttribute("aria-label") || "");
    if (!activeLabel.startsWith("Travel to ")) return false;
    const reachable = Array.from(document.querySelectorAll('[role="button"]')).filter((node) =>
      String(node.getAttribute?.("aria-label") || "").startsWith("Travel to ")
    );
    if (reachable.length === 0) return false;
    const curIdx = reachable.indexOf(active);
    if (curIdx < 0) return false;
    const delta = key === "ArrowRight" || key === "ArrowDown" ? 1 : -1;
    const nextIdx = (curIdx + delta + reachable.length) % reachable.length;
    const next = reachable[nextIdx];
    if (next && typeof next.focus === "function") {
      next.focus();
      return true;
    }
    return false;
  }

  function attachGlobalHotkeys(event) {
    if (!event) return;
    const key = String(event.key || "");
    const keyLower = key.toLowerCase();

    // Ctrl+K / Cmd+K toggles or opens Command Palette from anywhere
    if ((event.ctrlKey || event.metaKey) && !event.altKey && keyLower === "k") {
      event.preventDefault();
      if (isCommandPaletteOpen()) {
        closeDialog?.();
      } else {
        openCommandPalette();
      }
      return;
    }

    // All other single-key hotkeys ignore modifiers, open dialogs, and editable inputs
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (hasOpenDialog()) return;
    if (isEditableTarget(event.target)) return;

    if (key === "?" || (event.shiftKey && key === "/")) {
      event.preventDefault();
      openHotkeysCheatSheet();
      return;
    }

    if (keyLower === "d" && !event.shiftKey) {
      event.preventDefault();
      const diceBtn = document.getElementById("dice-tray-toggle");
      if (diceBtn) diceBtn.click();
      else safeCtx.openDiceTray?.(true);
      return;
    }

    const route = resolveCurrentRouteKey(safeCtx);
    if (route === "combat") {
      if (handleCombatHotkey(keyLower)) {
        event.preventDefault();
      }
    } else if (route === "referee-live") {
      if (handleRefereeLiveHotkey(keyLower)) {
        event.preventDefault();
      }
    } else if (route === "wasteland") {
      if (handleHexMapArrowKey(key)) {
        event.preventDefault();
      }
    }
  }

  window.addEventListener("keydown", attachGlobalHotkeys);

  return {
    openCommandPalette,
    openHotkeysCheatSheet,
    destroy() {
      paletteSessionSeq += 1;
      window.removeEventListener("keydown", attachGlobalHotkeys);
    },
  };
}
