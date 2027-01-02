/**
 * Vintage 1978 Character Dossier Print, Illustrated Chronicle Zine & Portable Bundles UI.
 *
 * Strictly zero-CDN, zero-build, zero-innerHTML Safe-DOM module using el() and clearEl().
 * Reuses the isolated #gw-print-packet-root / body.is-printing-packet print mechanism
 * from web/styles/print.css and guarantees 100% offline operation without API keys.
 */

import {
  buildAllianceMedallion,
  clearEl,
  copyTextToClipboard,
  el,
  formatItemShotsLabel,
  getActiveCompanion,
  getCompanionCurrentHp,
  getCompanionMaxHp,
  getInitials,
  parseConditionFromNotes,
  renderStatusPill,
  showToast,
} from "/web/js/ui_shared.js?v=20";

const PRINT_ROOT_ID = "gw-print-packet-root";

function getApiJson(ctx) {
  const fn = ctx?.apiJson || ctx?.api;
  if (typeof fn !== "function") {
    throw new Error("API client unavailable.");
  }
  return fn;
}

function getDialogFns(ctx) {
  return {
    openDialog: ctx?.openDialog || ctx?.openModal || null,
    closeDialog: ctx?.closeDialog || ctx?.closeModal || null,
  };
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

function fmtSigned(value) {
  const n = Number(value || 0);
  if (!Number.isFinite(n)) return "0";
  return n > 0 ? `+${n}` : String(n);
}

function fmtNum(value) {
  const n = Number(value || 0);
  if (!Number.isFinite(n)) return "0";
  return Math.max(0, Math.floor(n)).toLocaleString("en-US");
}

function slugifyFilename(value, fallback = "explorer") {
  const slug = String(value || "")
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return slug || fallback;
}

function isUnidentifiedRelic(item) {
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

function triggerTextDownload(filename, content, mimeType = "application/json") {
  if (
    typeof Blob !== "function" ||
    typeof URL === "undefined" ||
    typeof URL.createObjectURL !== "function"
  ) {
    return false;
  }
  const blob = new Blob([String(content ?? "")], { type: mimeType });
  const objectUrl = URL.createObjectURL(blob);
  const link = el("a", {
    href: objectUrl,
    download: filename,
    hidden: true,
  });
  document.body.append(link);
  try {
    if (typeof link.click === "function") {
      link.click();
    }
  } finally {
    link.remove();
    if (typeof URL.revokeObjectURL === "function") {
      window.setTimeout(() => {
        try {
          URL.revokeObjectURL(objectUrl);
        } catch {
          // ignore revoke errors
        }
      }, 250);
    }
  }
  return true;
}

function cleanupPrintPacketRoot() {
  const existing = document.getElementById(PRINT_ROOT_ID);
  if (existing) {
    existing.remove();
  }
  document.body.classList.remove("is-printing-packet");
}

function printElementIsolated(buildNodeFn, ariaLabel = "Printable Document") {
  cleanupPrintPacketRoot();
  const root = el(
    "section",
    {
      id: PRINT_ROOT_ID,
      className: "print-packet-root",
      "aria-label": ariaLabel,
    },
    buildNodeFn()
  );
  document.body.append(root);
  document.body.classList.add("is-printing-packet");

  let cleaned = false;
  const finishCleanup = () => {
    if (cleaned) return;
    cleaned = true;
    cleanupPrintPacketRoot();
  };
  window.addEventListener("afterprint", finishCleanup, { once: true });
  try {
    window.print();
  } catch (err) {
    finishCleanup();
    throw err;
  }
}

function buildPortraitBox(portraitUrl, name, frameClass, imgClass, initialsClass) {
  const label = String(name || "Explorer");
  const initials = el(
    "span",
    { className: initialsClass, "aria-hidden": "true", hidden: Boolean(portraitUrl) },
    getInitials(label)
  );
  if (!portraitUrl) {
    return el("div", { className: frameClass, title: label }, initials);
  }
  const img = el("img", {
    className: imgClass,
    src: String(portraitUrl),
    alt: label,
    loading: "eager",
    onError: () => {
      img.hidden = true;
      initials.hidden = false;
    },
  });
  return el("div", { className: frameClass, title: label }, img, initials);
}

function collectDossierTitles(character) {
  const seen = new Set();
  const titles = [];
  const epilogueTitle = String(
    character?.solo_campaign?.spine?.epilogue?.victor_title || ""
  ).trim();
  for (const raw of Array.isArray(character?.explorer_titles) ? character.explorer_titles : []) {
    const clean = String(raw || "").trim();
    if (!clean || seen.has(clean.toLowerCase())) continue;
    seen.add(clean.toLowerCase());
    titles.push({
      label: clean,
      isVictor: Boolean(epilogueTitle && clean.toLowerCase() === epilogueTitle.toLowerCase()),
    });
  }
  if (epilogueTitle && !seen.has(epilogueTitle.toLowerCase())) {
    titles.push({ label: epilogueTitle, isVictor: true });
  }
  return titles;
}

function buildDossierHpBoxes(maxHp) {
  const safeMax = Math.max(1, Math.floor(Number(maxHp || 1)));
  const boxes = [];
  if (safeMax <= 60) {
    for (let i = 1; i <= safeMax; i += 1) {
      boxes.push(el("span", { className: "print-hp-checkbox dossier-hp-box" }, `☐ ${i}`));
    }
    return boxes;
  }
  const stepSize = safeMax <= 150 ? 5 : safeMax <= 300 ? 10 : 25;
  for (let mark = stepSize; mark < safeMax; mark += stepSize) {
    boxes.push(el("span", { className: "print-hp-checkbox dossier-hp-box" }, `☐ ${mark}`));
  }
  boxes.push(el("span", { className: "print-hp-checkbox dossier-hp-box" }, `☐ ${safeMax}`));
  return boxes;
}

function buildMutationSection(title, entries) {
  const list = Array.isArray(entries) ? entries.filter((m) => m && m.name) : [];
  return el(
    "div",
    { className: "dossier-mutation-group" },
    el("h4", { className: "dossier-mini-head" }, title),
    list.length > 0
      ? el(
          "ul",
          { className: "dossier-mutation-list" },
          ...list.map((m) => {
            const metaParts = [];
            if (m.number !== null && m.number !== undefined && m.number !== "") {
              metaParts.push(`#${m.number}`);
            }
            return el(
              "li",
              { className: `dossier-mutation-item${m.is_defect ? " is-defect" : ""}` },
              el(
                "div",
                { className: "dossier-mutation-title-row" },
                el("strong", {}, String(m.name)),
                metaParts.length > 0
                  ? el("span", { className: "dossier-mutation-num" }, metaParts.join(" "))
                  : null,
                m.is_defect
                  ? el("span", { className: "dossier-defect-tag" }, "[Defect]")
                  : null
              ),
              m.description
                ? el("p", { className: "dossier-mutation-desc" }, String(m.description))
                : null
            );
          })
        )
      : el("p", { className: "dossier-empty-note" }, "None recorded.")
  );
}

/**
 * Build the Vintage 1978 Two-Column Character Dossier DOM for screen preview and isolated print.
 */
export function buildCharacterDossierDom(character) {
  const c = character && typeof character === "object" ? character : {};
  const attrs = c.attributes || {};
  const mods = c.modifiers || {};
  const name = String(c.name || "Unnamed Wanderer");
  const charType = String(c.character_type || "Humanoid");
  const isPlant = charType === "Sentient Plant";
  const species = String(c.base_animal_species || "").trim();
  const origin = String(c.origin || "").trim();
  const maxHp = Math.max(1, Number(c.max_hp || 1));
  const currentHp = Number(c.current_hp ?? maxHp);
  const titles = collectDossierTitles(c);

  const speciesLabel = species
    ? `${isPlant ? "Plant Species" : "Species"}: ${species}`
    : "";
  const identityLine = [charType, speciesLabel, origin ? `Origin: ${origin}` : ""]
    .filter(Boolean)
    .join(" · ");

  const masthead = el(
    "header",
    { className: "dossier-masthead" },
    el(
      "div",
      { className: "dossier-masthead-copy" },
      el(
        "p",
        { className: "dossier-kicker" },
        "GAMMA WORLD · 1ST EDITION FIELD DOSSIER · 2471 AD"
      ),
      el("h2", { className: "dossier-name" }, name),
      el("p", { className: "dossier-identity" }, identityLine),
      titles.length > 0
        ? el(
            "div",
            { className: "dossier-titles-strip", "aria-label": "Explorer Titles" },
            ...titles.map((t) =>
              el(
                "span",
                { className: `dossier-title-chip${t.isVictor ? " is-victor" : ""}` },
                t.isVictor ? `★ ${t.label}` : t.label
              )
            )
          )
        : null
    ),
    buildPortraitBox(
      c.portrait_url,
      name,
      "dossier-portrait-frame",
      "dossier-portrait-img",
      "dossier-portrait-initials"
    )
  );

  // Left Column: Attributes, Vitals & HP Grid, Equipped Gear, Companion & Fleet
  const attrRows = [
    ["MS", "Mental Strength", attrs.mental_strength ?? "—", "Mental Attack / Defense"],
    [
      "IN",
      "Intelligence",
      attrs.intelligence ?? "—",
      `Artifact Mod ${fmtSigned(mods.in_artifact_mod)}`,
    ],
    [
      "DX",
      "Dexterity",
      attrs.dexterity ?? "—",
      `To-Hit ${fmtSigned(mods.dx_to_hit_mod)}`,
    ],
    [
      "CH",
      "Charisma",
      attrs.charisma ?? "—",
      `React ${fmtSigned(mods.ch_reaction_mod)} · Followers ${mods.ch_max_followers ?? 4} · Morale ${fmtSigned(mods.ch_morale_mod)}`,
    ],
    ["CN", "Constitution", attrs.constitution ?? "—", "Poison / Radiation Check"],
    [
      "PS",
      "Physical Strength",
      attrs.physical_strength ?? "—",
      `Melee Dmg ${fmtSigned(mods.ps_damage_mod)}`,
    ],
  ];

  const attributesCard = el(
    "section",
    { className: "dossier-card" },
    el("h3", { className: "dossier-section-title" }, "Attributes & 1978 Modifiers"),
    el(
      "table",
      { className: "dossier-attr-table" },
      el(
        "thead",
        {},
        el(
          "tr",
          {},
          el("th", {}, "Stat"),
          el("th", {}, "Score"),
          el("th", {}, "Derived Modifier")
        )
      ),
      el(
        "tbody",
        {},
        ...attrRows.map(([code, fullName, score, modText]) =>
          el(
            "tr",
            {},
            el("th", { scope: "row", title: fullName }, `${code} · ${fullName}`),
            el("td", { className: "dossier-attr-score" }, String(score)),
            el("td", {}, modText)
          )
        )
      )
    ),
    el(
      "p",
      { className: "dossier-psh-row" },
      el("strong", {}, "PSH Robot Recognition: "),
      el("span", {}, mods.psh_robot_recognition ? "Yes (Automatic Recognition)" : "No")
    )
  );

  const vitalsCard = el(
    "section",
    { className: "dossier-card" },
    el("h3", { className: "dossier-section-title" }, "Vitals & Hit Point Grid"),
    el(
      "div",
      { className: "dossier-vitals-grid" },
      el(
        "div",
        { className: "dossier-vital-box" },
        el("span", { className: "dossier-vital-label" }, "AC"),
        el("strong", { className: "dossier-vital-val" }, String(c.armor_class ?? 10))
      ),
      el(
        "div",
        { className: "dossier-vital-box" },
        el("span", { className: "dossier-vital-label" }, "HP"),
        el("strong", { className: "dossier-vital-val" }, `${currentHp} / ${maxHp}`)
      ),
      el(
        "div",
        { className: "dossier-vital-box" },
        el("span", { className: "dossier-vital-label" }, "XP"),
        el("strong", { className: "dossier-vital-val" }, fmtNum(c.xp || 0))
      ),
      el(
        "div",
        { className: "dossier-vital-box" },
        el("span", { className: "dossier-vital-label" }, "Domars"),
        el("strong", { className: "dossier-vital-val" }, fmtNum(c.domars || 0))
      ),
      el(
        "div",
        { className: "dossier-vital-box" },
        el("span", { className: "dossier-vital-label" }, "Gold"),
        el("strong", { className: "dossier-vital-val" }, fmtNum(c.gold || 0))
      ),
      el(
        "div",
        { className: "dossier-vital-box" },
        el("span", { className: "dossier-vital-label" }, "Stage I.D."),
        el(
          "strong",
          { className: "dossier-vital-val" },
          c.stage_id !== null && c.stage_id !== undefined ? `Stage ${c.stage_id}` : "—"
        )
      )
    ),
    el(
      "p",
      { className: "dossier-hp-caption" },
      `Checkable HP Tracker · Current: ______ / ${maxHp}${maxHp > 60 ? " (grouped marks)" : ""}`
    ),
    el("div", { className: "dossier-hp-grid print-hp-grid" }, ...buildDossierHpBoxes(maxHp))
  );

  const weapons = Array.isArray(c.equipped_weapons) ? c.equipped_weapons : [];
  const armor = c.equipped_armor && typeof c.equipped_armor === "object" ? c.equipped_armor : null;
  const gearCard = el(
    "section",
    { className: "dossier-card" },
    el("h3", { className: "dossier-section-title" }, "Equipped Weapons & Armor"),
    weapons.length > 0
      ? el(
          "ul",
          { className: "dossier-ledger-list" },
          ...weapons.map((w) => {
            const parts = [`WC ${w.weapon_class ?? "?"}`, `Dmg ${w.damage_dice || "—"}`];
            if (w.damage_large && w.damage_large !== w.damage_dice) {
              parts.push(`Large ${w.damage_large}`);
            }
            if (w.range_m) {
              parts.push(`Range ${w.range_m}m`);
            }
            const shotsTxt = formatItemShotsLabel(w);
            if (shotsTxt) parts.push(shotsTxt);
            if (w.condition_label) parts.push(w.condition_label);
            return el(
              "li",
              { className: "dossier-ledger-row" },
              el("strong", {}, String(w.name || "Weapon")),
              el("span", { className: "dossier-ledger-meta" }, parts.join(" · "))
            );
          })
        )
      : el("p", { className: "dossier-empty-note" }, "No equipped weapons."),
    armor
      ? el(
          "p",
          { className: "dossier-armor-line" },
          el("strong", {}, "Armor: "),
          el(
            "span",
            {},
            [
              armor.name,
              `Base AC ${armor.base_ac ?? "?"}`,
              armor.is_powered ? "Powered" : null,
              armor.condition_label || null,
            ]
              .filter(Boolean)
              .join(" · ")
          )
        )
      : isPlant
        ? el(
            "p",
            { className: "dossier-armor-line" },
            el("strong", {}, "Armor: "),
            el("span", {}, "Natural Bark AC 8 · Daylight Photosynthesis")
          )
        : el(
            "p",
            { className: "dossier-empty-note" },
            "No armor equipped (unarmored AC)."
          ),
    c.equipped_shield
      ? el("p", { className: "dossier-armor-line" }, el("strong", {}, "Shield: "), "Equipped (-1 AC)")
      : null
  );

  const companion = getActiveCompanion(c);
  const motorPoolVehicles = Array.isArray(c.haven_state?.motor_pool?.vehicles)
    ? c.haven_state.motor_pool.vehicles
    : [];
  const activeVehicleUid = c.haven_state?.motor_pool?.active_vehicle_id || null;
  const assetsCard =
    companion || motorPoolVehicles.length > 0
      ? el(
          "section",
          { className: "dossier-card" },
          el("h3", { className: "dossier-section-title" }, "Companion Robot & Motor Pool Fleet"),
          companion
            ? el(
                "div",
                { className: "dossier-asset-block" },
                el(
                  "div",
                  { className: "dossier-asset-head" },
                  el("strong", {}, `⚙ ${companion.name || "Companion Robot"}`),
                  el(
                    "span",
                    { className: "dossier-ledger-meta" },
                    [
                      companion.tier ? `Tier: ${companion.tier}` : null,
                      `AC ${companion.armor_class ?? companion.ac ?? 3}`,
                      `HP ${getCompanionCurrentHp(companion)}/${getCompanionMaxHp(companion)}`,
                      companion.max_energy_screen_hp
                        ? `Screen ${companion.energy_screen_hp ?? 0}/${companion.max_energy_screen_hp}`
                        : null,
                    ]
                      .filter(Boolean)
                      .join(" · ")
                  )
                ),
                Array.isArray(companion.installed_modules) && companion.installed_modules.length > 0
                  ? el(
                      "p",
                      { className: "dossier-empty-note" },
                      `Modules: ${companion.installed_modules
                        .map((m) => (typeof m === "string" ? m : m?.name || m?.id || ""))
                        .filter(Boolean)
                        .join(", ")}`
                    )
                  : null
              )
            : null,
          motorPoolVehicles.length > 0
            ? el(
                "ul",
                { className: "dossier-ledger-list" },
                ...motorPoolVehicles.map((rig) => {
                  const isActiveRig =
                    activeVehicleUid && rig.vehicle_uid === activeVehicleUid;
                  return el(
                    "li",
                    { className: "dossier-ledger-row" },
                    el(
                      "strong",
                      {},
                      `${rig.name || "Vehicle"}${isActiveRig ? " (Active)" : ""}`
                    ),
                    el(
                      "span",
                      { className: "dossier-ledger-meta" },
                      [
                        rig.condition || null,
                        `Fuel ${rig.fuel ?? 0}/${rig.max_fuel ?? 0}`,
                        `Shield ${rig.shield_hp ?? 0}/${rig.max_shield_hp ?? 0}`,
                        rig.sprint_mode ? String(rig.sprint_mode) : null,
                      ]
                        .filter(Boolean)
                        .join(" · ")
                    )
                  );
                })
              )
            : null
        )
      : null;

  // Right Column: Mutations, Pack Inventory Ledger, Origin/Backstory/Notes
  const mutationsCard = el(
    "section",
    { className: "dossier-card" },
    el("h3", { className: "dossier-section-title" }, "Mutations & Defects"),
    buildMutationSection(
      isPlant ? "Botanical / Vegetable Mutations" : "Physical Mutations",
      c.physical_mutations
    ),
    buildMutationSection("Mental Mutations", c.mental_mutations)
  );

  const packItems = (Array.isArray(c.inventory) ? c.inventory : []).filter(
    (item) => item && Number(item.quantity ?? 1) > 0
  );
  const inventoryCard = el(
    "section",
    { className: "dossier-card" },
    el("h3", { className: "dossier-section-title" }, `Pack Inventory Ledger (${packItems.length})`),
    packItems.length > 0
      ? el(
          "ul",
          { className: "dossier-ledger-list" },
          ...packItems.map((item) => {
            const tags = [];
            const qty = Math.max(1, Number(item.quantity ?? 1));
            if (qty > 1) tags.push(`×${qty}`);
            const shots = formatItemShotsLabel(item);
            if (shots) tags.push(shots);
            const parsedCond = parseConditionFromNotes(item.notes);
            const parsedCondLabel =
              typeof parsedCond === "string"
                ? parsedCond
                : parsedCond && typeof parsedCond === "object"
                  ? String(parsedCond.label || parsedCond.condition || "")
                  : "";
            const cond = String(item.item_condition || parsedCondLabel || "").trim();
            if (cond) tags.push(cond);
            if (isUnidentifiedRelic(item)) {
              const chart = String(item.relic_chart || "").trim();
              tags.push(chart ? `Locked Relic · Chart ${chart}` : "Locked Relic");
            }
            return el(
              "li",
              { className: "dossier-ledger-row" },
              el("strong", {}, String(item.name || "Item")),
              tags.length > 0
                ? el("span", { className: "dossier-ledger-meta" }, tags.join(" · "))
                : null
            );
          })
        )
      : el("p", { className: "dossier-empty-note" }, "Pack is empty.")
  );

  const campaignTag =
    c.solo_campaign && typeof c.solo_campaign === "object"
      ? `${c.solo_campaign.title || "Solo Campaign"} · Act ${c.solo_campaign.spine?.act ?? 1} · Day ${c.solo_campaign.campaign_day ?? 1}${c.solo_campaign.seed_code ? ` · Seed ${c.solo_campaign.seed_code}` : ""}`
      : "";

  const bioCard = el(
    "section",
    { className: "dossier-card" },
    el("h3", { className: "dossier-section-title" }, "Origin, Backstory & Campaign Notes"),
    origin
      ? el("p", { className: "dossier-bio-line" }, el("strong", {}, "Origin: "), origin)
      : null,
    campaignTag
      ? el("p", { className: "dossier-bio-line" }, el("strong", {}, "Active Campaign: "), campaignTag)
      : null,
    el(
      "div",
      { className: "dossier-bio-block" },
      el("span", { className: "dossier-mini-head" }, "Backstory"),
      el(
        "p",
        { className: "dossier-prewrap" },
        String(c.backstory || "").trim() || "No field biography recorded yet."
      )
    ),
    el(
      "div",
      { className: "dossier-bio-block" },
      el("span", { className: "dossier-mini-head" }, "Campaign Notes"),
      el(
        "p",
        { className: "dossier-prewrap" },
        String(c.notes || "").trim() || "Margin notes left blank for the tabletop."
      )
    )
  );

  const twoCol = el(
    "div",
    { className: "dossier-two-col" },
    el("div", { className: "dossier-col" }, attributesCard, vitalsCard, gearCard, assetsCard),
    el("div", { className: "dossier-col" }, mutationsCard, inventoryCard, bioCard)
  );

  return el(
    "article",
    { className: "print-dossier-sheet", "aria-label": `${name} 1978 Character Dossier` },
    masthead,
    twoCol,
    el(
      "footer",
      { className: "dossier-footer" },
      "Gamma World 1st Edition Companion · Vintage Two-Column Field Dossier · 100% Offline Print Sheet"
    )
  );
}

function buildRecapParagraphs(text) {
  const blocks = String(text || "")
    .split(/\n\s*\n/)
    .map((b) => b.trim())
    .filter(Boolean);
  if (blocks.length === 0) {
    return [el("p", { className: "zine-recap-para" }, "No chronicle recap recorded yet.")];
  }
  return blocks.map((para) => el("p", { className: "zine-recap-para" }, para));
}

function buildChronicleZineDom(chronicle, { recapText = "", recapSource = "offline" } = {}) {
  const exp = chronicle?.explorer || {};
  const camp = chronicle?.campaign || {};
  const stats = chronicle?.stats || {};
  const factions = Array.isArray(chronicle?.factions) ? chronicle.factions : [];
  const sectors = Array.isArray(chronicle?.sectors) ? chronicle.sectors : [];
  const nemeses = Array.isArray(chronicle?.nemeses) ? chronicle.nemeses : [];
  const companion = chronicle?.companion_robot || null;
  const motorPool = chronicle?.motor_pool || { vehicles: [] };
  const vehicles = Array.isArray(motorPool.vehicles) ? motorPool.vehicles : [];
  const highlights = Array.isArray(chronicle?.journal_highlights)
    ? chronicle.journal_highlights
    : [];
  const epilogue = camp.epilogue && typeof camp.epilogue === "object" ? camp.epilogue : null;

  const titleBadges = [];
  if (camp.preset_code) {
    titleBadges.push(el("span", { className: "zine-code-pill" }, String(camp.preset_code)));
  }
  if (camp.ng_plus_label) {
    titleBadges.push(
      el("span", { className: "zine-badge" }, String(camp.ng_plus_label))
    );
  }
  if (camp.seed_code) {
    titleBadges.push(
      el("span", { className: "zine-badge" }, `Seed ${String(camp.seed_code)}`)
    );
  }
  if (camp.has_active_campaign) {
    titleBadges.push(
      el(
        "span",
        { className: "zine-badge" },
        `Day ${camp.campaign_day ?? 1} · ${camp.act_title || `Act ${camp.act ?? 1}`}`
      )
    );
  }

  const allTitles = [];
  const seenTitles = new Set();
  for (const t of [...(exp.explorer_titles || []), ...(exp.victor_titles || [])]) {
    const clean = String(t || "").trim();
    if (!clean || seenTitles.has(clean.toLowerCase())) continue;
    seenTitles.add(clean.toLowerCase());
    allTitles.push(clean);
  }

  const coverImg = camp.cover_image
    ? el("img", {
        className: "zine-cover-img",
        src: String(camp.cover_image),
        alt: String(camp.title || "Campaign Cover"),
        loading: "eager",
        onError: (ev) => {
          ev.currentTarget.hidden = true;
        },
      })
    : null;

  const coverPlate = el(
    "header",
    { className: "zine-cover-plate" },
    coverImg ? el("div", { className: "zine-cover-art-wrap" }, coverImg) : null,
    el(
      "div",
      { className: "zine-cover-body" },
      el("p", { className: "dossier-kicker" }, "GAMMA WORLD · ILLUSTRATED CAMPAIGN CHRONICLE ZINE"),
      el("h2", { className: "zine-cover-title" }, String(camp.title || "Wasteland Chronicle")),
      titleBadges.length > 0
        ? el("div", { className: "zine-badge-row" }, ...titleBadges)
        : null,
      el(
        "div",
        { className: "zine-explorer-strip" },
        buildPortraitBox(
          exp.portrait_url,
          exp.name,
          "zine-portrait-frame",
          "zine-portrait-img",
          "zine-portrait-initials"
        ),
        el(
          "div",
          { className: "zine-explorer-meta" },
          el("strong", { className: "zine-explorer-name" }, String(exp.name || "Explorer")),
          el(
            "p",
            { className: "zine-explorer-sub" },
            [
              exp.character_type || "Explorer",
              exp.base_animal_species || "",
              exp.origin ? `Origin: ${exp.origin}` : "",
            ]
              .filter(Boolean)
              .join(" · ")
          ),
          allTitles.length > 0
            ? el(
                "div",
                { className: "dossier-titles-strip" },
                ...allTitles.map((t) =>
                  el("span", { className: "dossier-title-chip is-victor" }, `★ ${t}`)
                )
              )
            : null
        )
      )
    )
  );

  const recapBadgeText =
    recapSource === "gemini_api" ? "Gemini Flash Polished" : "Offline Pulp Edition";
  const recapSection = el(
    "section",
    { className: "zine-section zine-recap-section" },
    el(
      "div",
      { className: "zine-section-head" },
      el("h3", { className: "dossier-section-title" }, "Pulp Chronicle Recap"),
      el("span", { className: "zine-badge" }, recapBadgeText)
    ),
    el(
      "div",
      { className: "zine-recap-columns", id: "zine-recap-prose" },
      ...buildRecapParagraphs(recapText || chronicle?.offline_recap || "")
    )
  );

  const telemetryItems = [
    ["Expeditions", stats.expeditions_completed ?? 0],
    ["Vaults Breached", stats.vaults_breached ?? 0],
    ["Combats Won", stats.combats_won ?? 0],
    ["Sieges Defended", stats.sieges_won ?? 0],
    ["Relics Identified", stats.relics_identified ?? 0],
    ["Domars Earned", fmtNum(stats.domars_earned ?? 0)],
    [
      "Data-Slates",
      `${stats.unlocked_lore_count ?? 0}/${stats.total_lore_count ?? 0}`,
    ],
  ];
  const telemetryStrip = el(
    "section",
    { className: "zine-section", "aria-label": "Career Telemetry" },
    el("h3", { className: "dossier-section-title" }, "Career Telemetry"),
    el(
      "div",
      { className: "zine-telemetry-grid" },
      ...telemetryItems.map(([label, val]) =>
        el(
          "div",
          { className: "zine-stat-tile" },
          el("span", { className: "zine-stat-label" }, label),
          el("strong", { className: "zine-stat-val" }, String(val))
        )
      )
    )
  );

  const alliancesSection =
    factions.length > 0
      ? el(
          "section",
          { className: "zine-section" },
          el("h3", { className: "dossier-section-title" }, "Cryptic Alliance Standing Ledger"),
          el(
            "div",
            { className: "zine-medallion-row" },
            ...factions.map((fac) =>
              el(
                "article",
                { className: "zine-alliance-card" },
                buildAllianceMedallion(fac, { className: "zine-alliance-emblem" }),
                el(
                  "div",
                  { className: "zine-alliance-copy" },
                  el("strong", {}, String(fac.name || fac.id)),
                  el(
                    "span",
                    { className: "dossier-ledger-meta" },
                    `${fac.standing || "Neutral"} (${fmtSigned(fac.reputation)})`
                  )
                )
              )
            )
          )
        )
      : null;

  const sectorsCard = el(
    "section",
    { className: "dossier-card" },
    el("h3", { className: "dossier-section-title" }, "Cleared Sectors & Boons"),
    sectors.length > 0
      ? el(
          "ul",
          { className: "dossier-ledger-list" },
          ...sectors.map((sec) =>
            el(
              "li",
              { className: "dossier-ledger-row" },
              el(
                "div",
                { className: "zine-row-head" },
                el("strong", {}, String(sec.sector_name || sec.sector_id)),
                el(
                  "span",
                  { className: "zine-badge" },
                  sec.vault_cleared ? "Vault Cleared" : "Visited"
                )
              ),
              sec.boon_name
                ? el(
                    "span",
                    { className: "dossier-ledger-meta" },
                    `Boon: ${sec.boon_name}${sec.boon_summary ? ` — ${sec.boon_summary}` : ""}`
                  )
                : null
            )
          )
        )
      : el("p", { className: "dossier-empty-note" }, "No frontier sectors logged yet.")
  );

  const nemesesCard = el(
    "section",
    { className: "dossier-card" },
    el("h3", { className: "dossier-section-title" }, "Wasteland Nemeses Dossier"),
    nemeses.length > 0
      ? el(
          "div",
          { className: "zine-nemesis-list" },
          ...nemeses.map((nem) =>
            el(
              "article",
              { className: "zine-nemesis-card" },
              nem.portrait_url
                ? buildPortraitBox(
                    nem.portrait_url,
                    nem.display_name,
                    "zine-nemesis-portrait",
                    "zine-portrait-img",
                    "zine-portrait-initials"
                  )
                : null,
              el(
                "div",
                { className: "zine-nemesis-copy" },
                el("strong", {}, String(nem.display_name || "Rival Crew")),
                el(
                  "span",
                  { className: "dossier-ledger-meta" },
                  [
                    String(nem.status || "roaming").toUpperCase(),
                    nem.grudge_label || null,
                    `Bounty ${fmtNum(nem.bounty_domars || 0)}D`,
                    nem.current_sector_name || null,
                  ]
                    .filter(Boolean)
                    .join(" · ")
                ),
                Array.isArray(nem.scars) && nem.scars.length > 0
                  ? el(
                      "span",
                      { className: "zine-nemesis-scars" },
                      `Scars: ${nem.scars.join(", ")}`
                    )
                  : null
              )
            )
          )
        )
      : el("p", { className: "dossier-empty-note" }, "No rival crews logged yet.")
  );

  const assetsSection =
    companion || vehicles.length > 0
      ? el(
          "section",
          { className: "zine-section" },
          el("h3", { className: "dossier-section-title" }, "Companion Robot & Motor Pool"),
          el(
            "div",
            { className: "dossier-two-col" },
            companion
              ? el(
                  "div",
                  { className: "dossier-card" },
                  el("strong", {}, `⚙ ${companion.name || "Companion Robot"}`),
                  el(
                    "p",
                    { className: "dossier-ledger-meta" },
                    `${companion.tier || "Unit"} · HP ${companion.current_hp ?? 0}/${companion.max_hp ?? 0}`
                  )
                )
              : null,
            vehicles.length > 0
              ? el(
                  "div",
                  { className: "dossier-card" },
                  ...vehicles.map((veh) =>
                    el(
                      "p",
                      { className: "dossier-bio-line" },
                      el("strong", {}, `${veh.name || "Vehicle"}: `),
                      `${veh.condition || "—"} · Fuel ${veh.fuel ?? 0}/${veh.max_fuel ?? 0} · Shield ${veh.shield_hp ?? 0}/${veh.max_shield_hp ?? 0}`
                    )
                  )
                )
              : null
          )
        )
      : null;

  const epiloguePlate =
    epilogue && (epilogue.headline || epilogue.narrative)
      ? el(
          "section",
          { className: "zine-epilogue-plate" },
          epilogue.image_url
            ? el(
                "div",
                { className: "zine-epilogue-art-wrap" },
                el("img", {
                  className: "zine-epilogue-img",
                  src: String(epilogue.image_url),
                  alt: String(epilogue.headline || "Campaign Epilogue"),
                  loading: "eager",
                  onError: (ev) => {
                    const parent = ev.currentTarget.parentElement;
                    if (parent) parent.hidden = true;
                  },
                })
              )
            : null,
          el(
            "div",
            { className: "zine-epilogue-copy" },
            el(
              "p",
              { className: "dossier-kicker" },
              `CAMPAIGN EPILOGUE${epilogue.completed_day ? ` · DAY ${epilogue.completed_day}` : ""}`
            ),
            el(
              "h3",
              { className: "zine-epilogue-headline" },
              String(epilogue.headline || epilogue.title || "Finale Complete")
            ),
            epilogue.victor_title
              ? el(
                  "span",
                  { className: "dossier-title-chip is-victor" },
                  `★ ${String(epilogue.victor_title)}`
                )
              : null,
            epilogue.narrative
              ? el("p", { className: "zine-epilogue-narrative" }, String(epilogue.narrative))
              : null
          )
        )
      : null;

  const journalSection = el(
    "section",
    { className: "zine-section" },
    el(
      "h3",
      { className: "dossier-section-title" },
      `Field Journal Highlights (${highlights.length})`
    ),
    highlights.length > 0
      ? el(
          "ol",
          { className: "zine-journal-list" },
          ...highlights.map((entry) => {
            const day = entry.day !== undefined && entry.day !== null ? `Day ${entry.day}` : "Log";
            const watch = entry.watch_label || (entry.watch ? `W${entry.watch}` : "");
            const heading = String(entry.title || entry.event_type || "Milestone");
            const body = String(entry.flavor || entry.mechanics || "").trim();
            return el(
              "li",
              { className: "zine-journal-item" },
              el(
                "div",
                { className: "zine-journal-head" },
                el("span", { className: "zine-journal-stamp" }, [day, watch].filter(Boolean).join(" · ")),
                el("strong", {}, heading)
              ),
              body ? el("p", { className: "zine-journal-body" }, body) : null
            );
          })
        )
      : el("p", { className: "dossier-empty-note" }, "No field journal milestones recorded yet.")
  );

  return el(
    "article",
    { className: "print-zine-booklet", "aria-label": "Illustrated Campaign Chronicle Zine" },
    coverPlate,
    recapSection,
    telemetryStrip,
    alliancesSection,
    el("div", { className: "dossier-two-col zine-middle-grid" }, sectorsCard, nemesesCard),
    assetsSection,
    epiloguePlate,
    journalSection,
    el(
      "footer",
      { className: "dossier-footer" },
      "Gamma World 1st Edition Companion · Illustrated Chronicle Zine · Generated 100% Offline"
    )
  );
}

/**
 * Open the Vintage 1978 Two-Column Character Dossier Print Preview modal.
 */
export function openCharacterDossierPrintModal({ character, ctx }) {
  const { openDialog } = getDialogFns(ctx);
  if (!character || typeof openDialog !== "function") {
    return null;
  }

  const printBtn = el(
    "button",
    {
      type: "button",
      id: "print-dossier-now-btn",
      className: "btn btn-primary btn-sm",
      onClick: () => {
        playSfx(ctx, "panel_shift");
        printElementIsolated(
          () => buildCharacterDossierDom(character),
          `${character.name || "Explorer"} 1978 Character Dossier`
        );
      },
    },
    "🖨 Print / Save PDF Dossier"
  );

  const exportBtn = el(
    "button",
    {
      type: "button",
      id: "dossier-export-bundle-btn",
      className: "btn btn-secondary btn-sm",
      onClick: async () => {
        try {
          await downloadExplorerBundle(character.id, character.name, ctx);
        } catch (err) {
          showToast(err?.message || "Could not export explorer bundle.", "danger", 3400);
        }
      },
    },
    "📦 Export Portable Bundle (.json)"
  );

  const zineBtn = el(
    "button",
    {
      type: "button",
      id: "dossier-open-zine-btn",
      className: "btn btn-secondary btn-sm",
      onClick: () => {
        openChronicleZineModal({ character, ctx });
      },
    },
    "📖 Open Chronicle Zine"
  );

  const previewRoot = el(
    "div",
    { id: "dossier-preview-root", className: "dossier-modal-preview" },
    el("div", { className: "dossier-action-bar" }, printBtn, exportBtn, zineBtn),
    buildCharacterDossierDom(character)
  );

  openDialog({
    title: "1978 Field Dossier · Print Preview",
    subtitle: `${character.name || "Explorer"} · ${character.character_type || "Character"}`,
    content: previewRoot,
  });
  return previewRoot;
}

/**
 * Open the Illustrated Campaign Chronicle Zine modal (100% offline, optional BYOK AI recap).
 */
export function openChronicleZineModal({ character, ctx }) {
  const { openDialog } = getDialogFns(ctx);
  if (!character?.id || typeof openDialog !== "function") {
    return null;
  }

  const root = el(
    "div",
    { id: "chronicle-zine-root", className: "dossier-modal-preview" },
    el("p", { className: "muted" }, "Compiling Illustrated Campaign Chronicle Zine…")
  );

  openDialog({
    title: "Illustrated Campaign Chronicle Zine",
    subtitle: `${character.name || "Explorer"} · 2471 AD Field Archive`,
    content: root,
  });

  (async () => {
    try {
      const apiJson = getApiJson(ctx);
      const res = await apiJson(
        `/api/bundles/chronicle/${encodeURIComponent(character.id)}`
      );
      const chronicle = res?.chronicle || {};
      const recapPrompt = String(res?.recap_prompt || "");
      const byokConfigured = res?.byok_configured === true;
      let currentRecap = String(chronicle.offline_recap || "");
      let recapSource = "offline";

      const promptBox = el("textarea", {
        id: "zine-prompt-fallback",
        className: "zine-prompt-fallback",
        rows: "6",
        readonly: true,
        hidden: true,
        "aria-label": "Chronicle Recap Prompt",
      });
      promptBox.value = recapPrompt;

      const zineSlot = el("div", { className: "zine-preview-slot" });
      const paintZine = () => {
        clearEl(zineSlot);
        zineSlot.append(
          buildChronicleZineDom(chronicle, { recapText: currentRecap, recapSource })
        );
      };
      paintZine();

      const printBtn = el(
        "button",
        {
          type: "button",
          id: "print-zine-now-btn",
          className: "btn btn-primary btn-sm",
          onClick: () => {
            playSfx(ctx, "panel_shift");
            printElementIsolated(
              () =>
                buildChronicleZineDom(chronicle, {
                  recapText: currentRecap,
                  recapSource,
                }),
              `${character.name || "Explorer"} Chronicle Zine`
            );
          },
        },
        "🖨 Print / Save PDF Zine"
      );

      const mdBtn = el(
        "button",
        {
          type: "button",
          id: "download-zine-md-btn",
          className: "btn btn-secondary btn-sm",
          onClick: () => {
            const filename = `${slugifyFilename(character.name, "explorer")}-chronicle.md`;
            const mdText = String(chronicle.markdown_export || "");
            triggerTextDownload(filename, mdText, "text/markdown;charset=utf-8");
            showToast(`Downloaded ${filename}.`, "ok", 2800);
          },
        },
        "⬇ Download Markdown (.md)"
      );

      const copyPromptBtn = el(
        "button",
        {
          type: "button",
          id: "copy-zine-prompt-btn",
          className: "btn btn-secondary btn-sm",
          onClick: async (ev) => {
            promptBox.hidden = false;
            const ok = await copyTextToClipboard(recapPrompt, ev.currentTarget);
            showToast(
              ok
                ? "Copied Chronicle Recap prompt to clipboard."
                : "Prompt ready below for manual copy.",
              ok ? "ok" : "gold",
              2800
            );
          },
        },
        "📋 Copy Chronicle Prompt"
      );

      const actionButtons = [printBtn, mdBtn, copyPromptBtn];

      if (byokConfigured) {
        const aiBtn = el(
          "button",
          {
            type: "button",
            id: "ai-zine-recap-btn",
            className: "btn btn-secondary btn-sm",
            onClick: async () => {
              if (aiBtn.disabled) return;
              const prev = aiBtn.textContent;
              aiBtn.disabled = true;
              aiBtn.textContent = "Polishing…";
              try {
                const aiRes = await apiJson(
                  `/api/bundles/chronicle/${encodeURIComponent(character.id)}/ai-recap`,
                  { method: "POST" }
                );
                if (aiRes?.recap) {
                  currentRecap = String(aiRes.recap);
                  recapSource = String(aiRes.mode || "gemini_api");
                  paintZine();
                  playSfx(ctx, "artifact_ping");
                  showToast("Chronicle recap polished with Gemini Flash.", "gold", 3000);
                } else {
                  promptBox.hidden = false;
                  showToast(
                    aiRes?.detail || "Use Copy Chronicle Prompt instead.",
                    "warn",
                    3400
                  );
                }
              } catch (err) {
                promptBox.hidden = false;
                showToast(
                  err?.message || "Gemini Flash unavailable — copy the prompt below.",
                  "warn",
                  3400
                );
              } finally {
                aiBtn.disabled = false;
                aiBtn.textContent = prev;
              }
            },
          },
          "✨ Polish Recap (Gemini Flash)"
        );
        actionButtons.push(aiBtn);
      }

      clearEl(root);
      root.append(
        el("div", { className: "dossier-action-bar" }, ...actionButtons),
        promptBox,
        zineSlot
      );
    } catch (err) {
      clearEl(root);
      root.append(
        el(
          "div",
          { className: "char-banner char-banner-error", role: "alert" },
          err?.message || "Could not compile Illustrated Chronicle Zine."
        )
      );
    }
  })();

  return root;
}

/**
 * Download an explorer's portable JSON bundle (sheet + optional embedded PNG portrait).
 */
export async function downloadExplorerBundle(charId, charName, ctx) {
  if (!charId) {
    throw new Error("Missing explorer identifier.");
  }
  const apiJson = getApiJson(ctx);
  const bundle = await apiJson(
    `/api/bundles/explorer/${encodeURIComponent(charId)}`
  );
  const filename = `${slugifyFilename(charName || bundle?.summary?.name, "explorer")}-explorer-bundle.json`;
  triggerTextDownload(filename, JSON.stringify(bundle, null, 2), "application/json");
  playSfx(ctx, "panel_shift");
  showToast(`Exported explorer bundle: ${filename}`, "ok", 3000);
  return bundle;
}

async function readFileIntoTextarea(fileInput, textarea, errorBox) {
  const file = fileInput?.files?.[0];
  if (!file) return;
  try {
    let text = "";
    if (typeof file.text === "function") {
      text = await file.text();
    } else if (typeof FileReader === "function") {
      text = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => reject(new Error("Could not read selected JSON file."));
        reader.readAsText(file);
      });
    }
    textarea.value = text;
    if (errorBox) {
      errorBox.hidden = true;
      errorBox.textContent = "";
    }
  } catch (err) {
    if (errorBox) {
      errorBox.textContent = err?.message || "Could not read JSON file.";
      errorBox.hidden = false;
    }
  }
}

/**
 * Open modal to validate and import a portable Explorer Bundle JSON as a fresh unique explorer.
 */
export function openImportExplorerBundleModal({ ctx, onImported } = {}) {
  const { openDialog, closeDialog } = getDialogFns(ctx);
  if (typeof openDialog !== "function") {
    return null;
  }

  const errorBox = el("div", {
    className: "char-banner char-banner-error",
    role: "alert",
    hidden: true,
  });

  const fileInput = el("input", {
    type: "file",
    id: "import-bundle-file",
    className: "bundle-file-input",
    accept: ".json,application/json",
  });

  const jsonInput = el("textarea", {
    id: "import-bundle-json",
    className: "bundle-json-textarea",
    rows: "8",
    placeholder: "Paste exported gamma-world-1e-explorer-bundle JSON here…",
    "aria-label": "Explorer Bundle JSON",
  });

  const nameInput = el("input", {
    type: "text",
    id: "import-bundle-name",
    className: "bundle-name-input",
    maxlength: "120",
    placeholder: "Optional new explorer name (leave blank to keep original)",
    "aria-label": "Optional rename for imported explorer",
  });

  fileInput.addEventListener("change", () => {
    readFileIntoTextarea(fileInput, jsonInput, errorBox);
  });

  const cancelBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-secondary",
      onClick: () => closeDialog?.(),
    },
    "Cancel"
  );

  const submitBtn = el(
    "button",
    {
      type: "submit",
      id: "import-bundle-submit-btn",
      className: "btn btn-primary",
    },
    "Import Explorer"
  );

  const form = el(
    "form",
    { id: "import-explorer-bundle-form", className: "bundle-import-form" },
    el(
      "p",
      { className: "muted bundle-import-note" },
      "Imports always allocate a brand-new unique explorer ID so existing Camp Roster saves are never overwritten."
    ),
    el(
      "div",
      { className: "field" },
      el("label", { for: "import-bundle-file" }, "Choose Explorer Bundle (.json)"),
      fileInput
    ),
    el(
      "div",
      { className: "field" },
      el("label", { for: "import-bundle-json" }, "Or Paste Bundle JSON"),
      jsonInput
    ),
    el(
      "div",
      { className: "field" },
      el("label", { for: "import-bundle-name" }, "Optional Rename"),
      nameInput
    ),
    errorBox,
    el("div", { className: "char-form-actions" }, cancelBtn, submitBtn)
  );

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    errorBox.hidden = true;
    errorBox.textContent = "";

    const rawText = String(jsonInput.value || "").trim();
    if (!rawText) {
      errorBox.textContent = "Select a .json bundle file or paste valid explorer bundle JSON.";
      errorBox.hidden = false;
      return;
    }

    let parsedBundle;
    try {
      parsedBundle = JSON.parse(rawText);
    } catch {
      errorBox.textContent = "Invalid JSON syntax. Check the pasted bundle and try again.";
      errorBox.hidden = false;
      return;
    }

    submitBtn.disabled = true;
    cancelBtn.disabled = true;
    submitBtn.textContent = "Importing…";

    try {
      const apiJson = getApiJson(ctx);
      const trimmedName = String(nameInput.value || "").trim();
      const res = await apiJson("/api/bundles/explorer/import", {
        method: "POST",
        body: JSON.stringify({
          bundle: parsedBundle,
          new_name: trimmedName || null,
        }),
      });
      if (!res?.character) {
        throw new Error("Server returned an unexpected import response.");
      }
      if (typeof ctx?.refreshRoster === "function") {
        await ctx.refreshRoster().catch(() => {});
      }
      if (typeof ctx?.setActiveCharacter === "function") {
        await ctx.setActiveCharacter(res.character);
      }
      playSfx(ctx, "artifact_ping");
      showToast(`Imported explorer: ${res.character.name}`, "gold", 3200);
      closeDialog?.();
      await onImported?.(res.character);
    } catch (err) {
      errorBox.textContent = err?.message || "Explorer bundle import failed.";
      errorBox.hidden = false;
      playSfx(ctx, "hazard_alarm");
      showToast(errorBox.textContent, "danger", 3400);
      submitBtn.disabled = false;
      cancelBtn.disabled = false;
      submitBtn.textContent = "Import Explorer";
    }
  });

  openDialog({
    title: "Import Portable Explorer Bundle",
    subtitle: "Add an exported explorer JSON into your Camp Roster",
    content: form,
  });
  return form;
}

/**
 * Download the colony-wide Broken Spindle Shared Haven Locker bundle JSON.
 */
export async function downloadColonyBundle(ctx) {
  const apiJson = getApiJson(ctx);
  const bundle = await apiJson("/api/bundles/colony");
  const filename = "broken-spindle-colony-locker.json";
  triggerTextDownload(filename, JSON.stringify(bundle, null, 2), "application/json");
  playSfx(ctx, "panel_shift");
  showToast(`Exported colony locker bundle: ${filename}`, "ok", 3000);
  return bundle;
}

/**
 * Open modal to merge or replace the Broken Spindle Shared Haven Locker from a colony bundle JSON.
 */
export function openImportColonyBundleModal({ ctx, onImported } = {}) {
  const { openDialog, closeDialog } = getDialogFns(ctx);
  if (typeof openDialog !== "function") {
    return null;
  }

  const errorBox = el("div", {
    className: "char-banner char-banner-error",
    role: "alert",
    hidden: true,
  });

  const fileInput = el("input", {
    type: "file",
    id: "import-colony-bundle-file",
    className: "bundle-file-input",
    accept: ".json,application/json",
  });

  const jsonInput = el("textarea", {
    id: "import-colony-bundle-json",
    className: "bundle-json-textarea",
    rows: "8",
    placeholder: "Paste exported gamma-world-1e-colony-bundle JSON here…",
    "aria-label": "Colony Locker Bundle JSON",
  });

  fileInput.addEventListener("change", () => {
    readFileIntoTextarea(fileInput, jsonInput, errorBox);
  });

  const mergeRadio = el("input", {
    type: "radio",
    id: "colony-mode-merge",
    name: "colony-merge-mode",
    value: "merge",
    checked: true,
  });
  const replaceRadio = el("input", {
    type: "radio",
    id: "colony-mode-replace",
    name: "colony-merge-mode",
    value: "replace",
  });

  const cancelBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-secondary",
      onClick: () => closeDialog?.(),
    },
    "Cancel"
  );

  const submitBtn = el(
    "button",
    {
      type: "submit",
      id: "import-colony-bundle-submit-btn",
      className: "btn btn-primary",
    },
    "Import Colony Locker"
  );

  const form = el(
    "form",
    { id: "import-colony-bundle-form", className: "bundle-import-form" },
    el(
      "p",
      { className: "muted bundle-import-note" },
      "Merge adds incoming Domars and items alongside your existing Broken Spindle Locker (up to 40 slots). Replace swaps locker items and Treasury while keeping active SOS rescue beacons intact."
    ),
    el(
      "div",
      { className: "field" },
      el("label", { for: "import-colony-bundle-file" }, "Choose Colony Bundle (.json)"),
      fileInput
    ),
    el(
      "div",
      { className: "field" },
      el("label", { for: "import-colony-bundle-json" }, "Or Paste Colony Bundle JSON"),
      jsonInput
    ),
    el(
      "fieldset",
      { className: "bundle-mode-fieldset" },
      el("legend", {}, "Import Mode"),
      el(
        "label",
        { className: "bundle-mode-option", for: "colony-mode-merge" },
        mergeRadio,
        el("span", {}, "Merge with Current Locker")
      ),
      el(
        "label",
        { className: "bundle-mode-option", for: "colony-mode-replace" },
        replaceRadio,
        el("span", {}, "Replace Locker")
      )
    ),
    errorBox,
    el("div", { className: "char-form-actions" }, cancelBtn, submitBtn)
  );

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    errorBox.hidden = true;
    errorBox.textContent = "";

    const rawText = String(jsonInput.value || "").trim();
    if (!rawText) {
      errorBox.textContent = "Select a .json bundle file or paste valid colony bundle JSON.";
      errorBox.hidden = false;
      return;
    }

    let parsedBundle;
    try {
      parsedBundle = JSON.parse(rawText);
    } catch {
      errorBox.textContent = "Invalid JSON syntax. Check the pasted colony bundle and try again.";
      errorBox.hidden = false;
      return;
    }

    const mergeMode = replaceRadio.checked ? "replace" : "merge";

    submitBtn.disabled = true;
    cancelBtn.disabled = true;
    submitBtn.textContent = "Importing…";

    try {
      const apiJson = getApiJson(ctx);
      const res = await apiJson("/api/bundles/colony/import", {
        method: "POST",
        body: JSON.stringify({
          bundle: parsedBundle,
          merge_mode: mergeMode,
        }),
      });
      playSfx(ctx, "coin_clink");
      showToast(
        mergeMode === "replace"
          ? "Replaced Broken Spindle Colony Locker from bundle."
          : "Merged bundle into Broken Spindle Colony Locker.",
        "gold",
        3200
      );
      closeDialog?.();
      await onImported?.(res);
    } catch (err) {
      errorBox.textContent = err?.message || "Colony bundle import failed.";
      errorBox.hidden = false;
      playSfx(ctx, "hazard_alarm");
      showToast(errorBox.textContent, "danger", 3400);
      submitBtn.disabled = false;
      cancelBtn.disabled = false;
      submitBtn.textContent = "Import Colony Locker";
    }
  });

  openDialog({
    title: "Import Colony Locker Bundle",
    subtitle: "Broken Spindle Shared Haven Storage",
    content: form,
  });
  return form;
}
