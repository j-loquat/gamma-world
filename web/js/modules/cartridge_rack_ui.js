/**
 * Vintage 1978 Boxed-Module Campaign Cartridge Rack UI.
 *
 * Renders the 4 playable campaign cartridges (GW-01, GW-02, GW-03, GW-∞),
 * Victor-Title-locked Fractured-Timeline New Game+ tiers, custom seed input,
 * and optional campaign modifiers (Harsh Wastes, Mutant Bloom).
 *
 * Strictly Safe DOM via el() and clearEl() — zero innerHTML, zero null appends.
 */

import {
  clearEl,
  el,
  renderStatusPill,
} from "/web/js/ui_shared.js?v=20";

export const DEFAULT_PRESET_ID = "apocalypse-signal-2471";

const CARTRIDGE_TAGS = {
  "apocalypse-signal-2471": [
    "Starport Omega",
    "6 Alliance Clocks",
    "3 Endings",
  ],
  "mech-lands-rebellion": [
    "Think-Tank AI",
    "Robot Surge",
    "Cell Salvage",
  ],
  "green-tide-bramble": [
    "44 Plant Mutations",
    "Mutant Bloom ON",
    "Prime Seed Vault",
  ],
  "endless-frontier": [
    "Scaling Tiers",
    "Seeded Clocks",
    "No Fixed End",
  ],
};

function buildFallbackCatalog() {
  return {
    presets: [
      {
        id: "apocalypse-signal-2471",
        code: "GW-01",
        module_label: "Classic Module I",
        name: "The 2471 Apocalypse Signal",
        tagline:
          "Trace the April 17, 2322 ghost transmission to Starport Omega before rival Cryptic Alliances unlock the Apocalypse Core.",
        cover_image: "/assets/images/scenes/sector-starport-omega.webp",
        is_endless: false,
        default_rules_modifiers: { harsh_wastes: false, mutant_bloom: false },
      },
      {
        id: "mech-lands-rebellion",
        code: "GW-02",
        module_label: "Boxed Module II",
        name: "Rebellion of the Mech-Lands",
        tagline:
          "A rogue Pre-Cataclysm Think-Tank awakens dormant Borg-Units across Mech-Land Fringe 44 while rival factions race for the Master Agro-Brain.",
        cover_image: "/assets/images/scenes/poi-mech-land.webp",
        is_endless: false,
        default_rules_modifiers: { harsh_wastes: false, mutant_bloom: false },
      },
      {
        id: "green-tide-bramble",
        code: "GW-03",
        module_label: "Boxed Module III",
        name: "The Green Tide of Bramble Verge",
        tagline:
          "An unsealed 2322 botanical ark spills sentient mutant flora across the frontier, awakening all 44 vegetable mutations.",
        cover_image: "/assets/images/scenes/sector-bramble-verge.webp",
        is_endless: false,
        default_rules_modifiers: { harsh_wastes: false, mutant_bloom: true },
      },
      {
        id: "endless-frontier",
        code: "GW-∞",
        module_label: "Module IV · Sandbox",
        name: "Endless Frontier (2471 Sandbox)",
        tagline:
          "An infinite wasteland frontier with no fixed ending: scale Vault difficulty with each sector clear and track custom seed codes.",
        cover_image: "/assets/images/scenes/world-atlas-hero.webp",
        is_endless: true,
        default_rules_modifiers: { harsh_wastes: false, mutant_bloom: false },
      },
    ],
    ng_plus_tiers: [
      {
        id: "standard",
        label: "Timeline I: Standard Frontier",
        short_label: "Standard",
        required_victor_titles: 0,
        unlocked: true,
        enemy_hp_mult: 1.0,
        xp_mult: 1.0,
        domars_mult: 1.0,
        rad_intensity_bonus: 0,
        vault_dc_bonus: 0,
        description: "Canonical 1978 wasteland baseline. Always unlocked.",
      },
      {
        id: "veteran",
        label: "Timeline II: Fractured Veteran (NG+1)",
        short_label: "Veteran NG+1",
        required_victor_titles: 1,
        unlocked: false,
        enemy_hp_mult: 1.25,
        xp_mult: 1.25,
        domars_mult: 1.25,
        rad_intensity_bonus: 0,
        vault_dc_bonus: 1,
        description:
          "1.25× enemy HP, +1 Vault DC, 1.25× XP and Domars. Requires 1+ Campaign Victor Title.",
      },
      {
        id: "deathlands",
        label: "Timeline III: Apocalypse Deathlands (NG+2)",
        short_label: "Deathlands NG+2",
        required_victor_titles: 2,
        unlocked: false,
        enemy_hp_mult: 1.5,
        xp_mult: 1.5,
        domars_mult: 1.5,
        rad_intensity_bonus: 1,
        vault_dc_bonus: 2,
        description:
          "1.50× enemy HP, +1 radiation intensity, +2 Vault DC, 1.50× XP and Domars. Requires 2+ Campaign Victor Titles.",
      },
    ],
    modifiers: [
      {
        id: "harsh_wastes",
        label: "Harsh Wastes",
        badge: "+25% XP",
        description:
          "Wild camps restore -2 HP (min 1) and Haven rest costs 10 Domars, in exchange for +25% XP.",
        default: false,
      },
      {
        id: "mutant_bloom",
        label: "Mutant Bloom",
        badge: "44 Flora Mutations",
        description:
          "Injects wild mutant flora encounters drawing from all 44 vegetable mutations in data/plant_mutations.json.",
        default: false,
      },
    ],
    earned_victor_titles: 0,
    earned_victor_title_names: [],
  };
}

function buildTierMultiplierChips(tier) {
  const hpMult = Number(tier?.enemy_hp_mult ?? 1.0);
  const xpMult = Number(tier?.xp_mult ?? 1.0);
  const domarsMult = Number(tier?.domars_mult ?? 1.0);
  const radBonus = Number(tier?.rad_intensity_bonus ?? 0);
  const vaultDc = Number(tier?.vault_dc_bonus ?? 0);

  if (hpMult === 1.0 && xpMult === 1.0 && radBonus === 0 && vaultDc === 0) {
    return [el("span", { className: "badge" }, "1.0× Baseline")];
  }

  const chips = [
    el("span", { className: "badge badge-danger" }, `×${hpMult.toFixed(2)} Enemy HP`),
  ];
  if (radBonus > 0) {
    chips.push(el("span", { className: "badge badge-warn" }, `+${radBonus} Rad`));
  }
  if (vaultDc > 0) {
    chips.push(el("span", { className: "badge" }, `+${vaultDc} Vault DC`));
  }
  const rewardLabel =
    xpMult === domarsMult
      ? `×${xpMult.toFixed(2)} XP & Domars`
      : `×${xpMult.toFixed(2)} XP · ×${domarsMult.toFixed(2)}D`;
  chips.push(el("span", { className: "badge badge-gold" }, rewardLabel));
  return chips;
}

async function fetchPresetsCatalog(ctx, charId) {
  const url = charId
    ? `/api/campaign/presets?char_id=${encodeURIComponent(charId)}`
    : "/api/campaign/presets";
  const apiJson = ctx?.apiJson || ctx?.api;
  if (typeof apiJson === "function") {
    return apiJson(url);
  }
  const resp = await fetch(url);
  if (!resp.ok) {
    throw new Error(`Could not load campaign cartridges (${resp.status}).`);
  }
  return resp.json();
}

export function renderCampaignCartridgeRack({
  character = null,
  catalog = null,
  ctx = null,
  heading = "",
  description = "",
  extraActions = [],
  onStartRequested = null,
  onStarted = null,
} = {}) {
  const charId = character?.id || "";
  const validExtras = (Array.isArray(extraActions) ? extraActions : []).filter(Boolean);

  let activeCatalog =
    catalog && Array.isArray(catalog.presets) && catalog.presets.length > 0
      ? catalog
      : null;

  const rackState = {
    presetId: DEFAULT_PRESET_ID,
    ngPlusTier: "standard",
    harshWastes: false,
    mutantBloomOptional: false,
    seedCode: "",
    customTitle: "",
    busy: false,
  };

  function getSelectedPreset() {
    const list = activeCatalog?.presets || buildFallbackCatalog().presets;
    return (
      list.find((p) => p.id === rackState.presetId) ||
      list[0] ||
      buildFallbackCatalog().presets[0]
    );
  }

  function isMutantBloomForced(preset) {
    return Boolean(
      preset?.default_rules_modifiers?.mutant_bloom ||
        preset?.world_modifiers?.mutant_bloom_default ||
        preset?.id === "green-tide-bramble"
    );
  }

  function getEffectiveMutantBloom() {
    return isMutantBloomForced(getSelectedPreset()) || rackState.mutantBloomOptional;
  }

  const rackHost = el("div", {
    className: "cartridge-rack-body",
  });

  const titleInput = el("input", {
    type: "text",
    id: "campaign-title-input",
    className: "campaign-title-input",
    maxlength: "80",
    placeholder: "The 2471 Apocalypse Signal",
    "aria-label": "Campaign title (optional)",
    autocomplete: "off",
  });

  const seedInput = el("input", {
    type: "text",
    id: "campaign-seed-code-input",
    className: "campaign-seed-input",
    maxlength: "80",
    placeholder: "Optional seed code, e.g. GW-2471-ALPHA",
    "aria-label": "Custom campaign seed code (optional)",
    autocomplete: "off",
  });

  const harshCheckbox = el("input", {
    type: "checkbox",
    id: "campaign-mod-harsh-wastes",
    className: "campaign-mod-checkbox",
  });

  const bloomCheckbox = el("input", {
    type: "checkbox",
    id: "campaign-mod-mutant-bloom",
    className: "campaign-mod-checkbox",
  });

  const bloomLockNote = el("span", {
    className: "badge badge-ok campaign-mod-forced-pill",
    hidden: true,
  }, "Locked ON by Cartridge");

  const startBtn = el(
    "button",
    {
      type: "button",
      id: "start-campaign-btn",
      className: "btn btn-primary cartridge-launch-btn",
    },
    "Start Campaign"
  );

  const selectedSummaryEl = el("span", {
    className: "cartridge-launch-summary muted",
  });

  function syncFormControls() {
    const preset = getSelectedPreset();
    const forcedBloom = isMutantBloomForced(preset);

    titleInput.setAttribute(
      "placeholder",
      preset?.name || "The 2471 Apocalypse Signal"
    );
    harshCheckbox.checked = Boolean(rackState.harshWastes);
    bloomCheckbox.checked = forcedBloom ? true : Boolean(rackState.mutantBloomOptional);
    bloomCheckbox.disabled = forcedBloom;
    bloomLockNote.hidden = !forcedBloom;

    const tierList = activeCatalog?.ng_plus_tiers || buildFallbackCatalog().ng_plus_tiers;
    const tierObj = tierList.find((t) => t.id === rackState.ngPlusTier) || tierList[0];
    const modeNote = preset?.is_endless ? "Endless Sandbox" : "4-Act Story";
    const modParts = [];
    if (rackState.harshWastes) modParts.push("Harsh Wastes");
    if (forcedBloom || rackState.mutantBloomOptional) modParts.push("Mutant Bloom");
    if (rackState.seedCode.trim()) modParts.push(`Seed ${rackState.seedCode.trim().toUpperCase()}`);
    selectedSummaryEl.textContent = [
      `${preset?.code || "GW-01"} · ${preset?.name || "The 2471 Apocalypse Signal"}`,
      modeNote,
      tierObj?.short_label || "Standard",
      ...modParts,
    ].join(" · ");
  }

  titleInput.addEventListener("input", () => {
    rackState.customTitle = titleInput.value;
  });

  seedInput.addEventListener("input", () => {
    rackState.seedCode = seedInput.value;
    syncFormControls();
  });

  harshCheckbox.addEventListener("change", () => {
    rackState.harshWastes = Boolean(harshCheckbox.checked);
    syncFormControls();
  });

  bloomCheckbox.addEventListener("change", () => {
    if (isMutantBloomForced(getSelectedPreset())) {
      bloomCheckbox.checked = true;
      return;
    }
    rackState.mutantBloomOptional = Boolean(bloomCheckbox.checked);
    syncFormControls();
  });

  async function triggerStart() {
    if (rackState.busy || startBtn.disabled) return;
    rackState.busy = true;
    const prevLabel = startBtn.textContent;
    startBtn.disabled = true;
    startBtn.textContent = "Starting…";

    const payload = {
      title: rackState.customTitle,
      presetId: rackState.presetId,
      ngPlusTier: rackState.ngPlusTier,
      seedCode: rackState.seedCode.trim(),
      rulesModifiers: {
        harsh_wastes: Boolean(rackState.harshWastes),
        mutant_bloom: Boolean(getEffectiveMutantBloom()),
      },
    };

    try {
      let res = null;
      if (typeof onStartRequested === "function") {
        res = await onStartRequested(payload);
      }
      if (typeof onStarted === "function") {
        await onStarted(res);
      }
    } catch {
      rackState.busy = false;
      startBtn.disabled = false;
      startBtn.textContent = prevLabel;
    }
  }

  startBtn.addEventListener("click", triggerStart);
  titleInput.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") {
      ev.preventDefault();
      triggerStart();
    }
  });
  seedInput.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") {
      ev.preventDefault();
      triggerStart();
    }
  });

  function renderDynamicSections(data) {
    clearEl(rackHost);
    const presets = Array.isArray(data?.presets) && data.presets.length > 0
      ? data.presets
      : buildFallbackCatalog().presets;
    const tiers = Array.isArray(data?.ng_plus_tiers) && data.ng_plus_tiers.length > 0
      ? data.ng_plus_tiers
      : buildFallbackCatalog().ng_plus_tiers;
    const earnedCount = Math.max(0, Number(data?.earned_victor_titles ?? 0) || 0);
    const earnedNames = Array.isArray(data?.earned_victor_title_names)
      ? data.earned_victor_title_names.filter(Boolean)
      : [];

    // Ensure selected preset & tier remain valid
    if (!presets.some((p) => p.id === rackState.presetId)) {
      rackState.presetId = presets[0].id;
    }
    const currentTierObj = tiers.find((t) => t.id === rackState.ngPlusTier);
    if (!currentTierObj || !currentTierObj.unlocked) {
      rackState.ngPlusTier = "standard";
    }

    const cartridgeCards = presets.map((preset) => {
      const isSelected = preset.id === rackState.presetId;
      const modeLabel = preset.is_endless ? "Endless Sandbox" : "4-Act Story";
      const modeTone = preset.is_endless ? "barrier" : "gold";
      const tags = CARTRIDGE_TAGS[preset.id] || [
        preset.is_endless ? "Infinite Play" : "6 Alliance Clocks",
      ];

      const card = el(
        "button",
        {
          type: "button",
          className: `cartridge-card${isSelected ? " is-selected" : ""}`,
          "data-preset-id": preset.id,
          "aria-pressed": isSelected ? "true" : "false",
          onClick: () => {
            rackState.presetId = preset.id;
            renderDynamicSections(data);
            syncFormControls();
          },
        },
        el(
          "div",
          { className: "cartridge-cover-wrap" },
          el("img", {
            className: "cartridge-cover",
            src: preset.cover_image || "/assets/images/scenes/world-atlas-hero.webp",
            alt: preset.name || preset.id,
            loading: "lazy",
            onError: (ev) => {
              ev.currentTarget.hidden = true;
            },
          }),
          el("div", { className: "cartridge-cover-scrim", "aria-hidden": "true" }),
          el(
            "span",
            { className: "cartridge-code-badge" },
            String(preset.code || "GW-01")
          ),
          el(
            "span",
            { className: "cartridge-mode-pill" },
            renderStatusPill(modeLabel, modeTone)
          )
        ),
        el(
          "div",
          { className: "cartridge-body" },
          el("span", { className: "eyebrow cartridge-module-label" }, preset.module_label || "1978 Module"),
          el("strong", { className: "cartridge-title" }, preset.name || preset.id),
          el("p", { className: "cartridge-tagline muted" }, preset.tagline || ""),
          el(
            "div",
            { className: "cartridge-tags" },
            ...tags.map((tag) =>
              el("span", { className: "cartridge-tag" }, tag)
            )
          )
        )
      );

      return card;
    });

    const cartridgeSection = el(
      "div",
      { className: "cartridge-rack-section" },
      el(
        "div",
        { className: "cartridge-section-head" },
        el("span", { className: "eyebrow" }, "Select Campaign Cartridge · 1978 Boxed Modules"),
        renderStatusPill("4 Cartridges", "default")
      ),
      el(
        "div",
        {
          id: "campaign-cartridge-rack",
          className: "cartridge-rack-grid",
          role: "group",
          "aria-label": "Campaign Cartridge Selector",
        },
        ...cartridgeCards
      )
    );

    const tierCards = tiers.map((tier) => {
      const unlocked = Boolean(tier.unlocked);
      const isSelected = unlocked && rackState.ngPlusTier === tier.id;
      const req = Math.max(0, Number(tier.required_victor_titles ?? tier.min_victor_titles ?? 0) || 0);
      const cls = ["ng-plus-tier-card"];
      if (isSelected) cls.push("is-selected");
      if (!unlocked) cls.push("is-locked");

      const statusBadge = unlocked
        ? isSelected
          ? el("span", { className: "badge badge-gold" }, "Selected")
          : el("span", { className: "badge badge-ok" }, "Unlocked")
        : el(
            "span",
            { className: "badge ng-plus-lock-badge" },
            `🔒 Locked · Needs ${req} Victor Title${req === 1 ? "" : "s"}`
          );

      return el(
        "button",
        {
          type: "button",
          className: cls.join(" "),
          "data-ng-plus-tier": tier.id,
          "aria-pressed": isSelected ? "true" : "false",
          disabled: !unlocked,
          title: unlocked
            ? tier.description || tier.label
            : `Complete ${req} campaign finale(s) to unlock ${tier.label}.`,
          onClick: () => {
            if (!unlocked) return;
            rackState.ngPlusTier = tier.id;
            renderDynamicSections(data);
            syncFormControls();
          },
        },
        el(
          "div",
          { className: "ng-plus-tier-head" },
          el("strong", { className: "ng-plus-tier-title" }, tier.short_label || tier.label),
          statusBadge
        ),
        el("span", { className: "ng-plus-tier-sub muted" }, tier.label || tier.id),
        el(
          "div",
          { className: "ng-plus-chips" },
          ...buildTierMultiplierChips(tier)
        )
      );
    });

    const ngPlusSection = el(
      "div",
      { className: "ng-plus-section" },
      el(
        "div",
        { className: "ng-plus-header" },
        el(
          "div",
          {},
          el("span", { className: "eyebrow" }, "Fractured-Timeline New Game+"),
          el("p", { className: "ng-plus-hint muted" }, "Higher timelines escalate enemy HP, Vault DCs, and radiation for scaled XP & Domars.")
        ),
        el(
          "span",
          {
            className: `badge ${earnedCount > 0 ? "badge-gold" : ""}`,
            id: "victor-titles-counter",
            title:
              earnedNames.length > 0
                ? `Earned Victor Titles: ${earnedNames.join(", ")}`
                : "Earn Victor Titles by finishing any story cartridge Act IV finale.",
          },
          `Victor Titles Earned: ${earnedCount}`
        )
      ),
      el(
        "div",
        {
          className: "ng-plus-tier-grid",
          role: "group",
          "aria-label": "Fractured-Timeline NG+ Tier Selector",
        },
        ...tierCards
      )
    );

    rackHost.append(cartridgeSection, ngPlusSection);
    syncFormControls();
  }

  const modifiersStrip = el(
    "div",
    { className: "campaign-modifiers-strip" },
    el(
      "div",
      { className: "campaign-seed-grid" },
      el(
        "div",
        { className: "campaign-field-group" },
        el(
          "label",
          { className: "campaign-title-label", for: "campaign-title-input" },
          "Campaign Title (optional)"
        ),
        titleInput
      ),
      el(
        "div",
        { className: "campaign-field-group" },
        el(
          "label",
          { className: "campaign-title-label", for: "campaign-seed-code-input" },
          "Custom Seed Code (optional)"
        ),
        seedInput
      )
    ),
    el(
      "div",
      { className: "campaign-mod-grid", role: "group", "aria-label": "Optional Campaign Modifiers" },
      el(
        "label",
        {
          className: "campaign-mod-card",
          for: "campaign-mod-harsh-wastes",
        },
        harshCheckbox,
        el(
          "span",
          { className: "campaign-mod-copy" },
          el(
            "span",
            { className: "campaign-mod-head" },
            el("strong", {}, "Harsh Wastes"),
            el("span", { className: "badge badge-warn" }, "+25% XP")
          ),
          el(
            "span",
            { className: "campaign-mod-desc muted" },
            "Stricter wild camp rest (-2 HP, min 1) & 10D Haven rest in exchange for +25% XP."
          )
        )
      ),
      el(
        "label",
        {
          className: "campaign-mod-card",
          for: "campaign-mod-mutant-bloom",
        },
        bloomCheckbox,
        el(
          "span",
          { className: "campaign-mod-copy" },
          el(
            "span",
            { className: "campaign-mod-head" },
            el("strong", {}, "Mutant Bloom"),
            el("span", { className: "badge badge-ok" }, "44 Flora Mutations"),
            bloomLockNote
          ),
          el(
            "span",
            { className: "campaign-mod-desc muted" },
            "Auto-ON in Green Tide; toggle ON in any other cartridge to unleash mutated 1978 flora."
          )
        )
      )
    )
  );

  const launchBar = el(
    "div",
    { className: "cartridge-launch-bar" },
    el(
      "div",
      { className: "cartridge-launch-meta" },
      el("span", { className: "eyebrow" }, "Ready to Deploy"),
      selectedSummaryEl
    ),
    el(
      "div",
      { className: "campaign-control-actions" },
      startBtn,
      ...validExtras
    )
  );

  const card = el(
    "section",
    {
      className: "campaign-control-card is-inactive is-launch is-cartridge-rack",
      "aria-label": "Solo Campaign Launch",
    },
    el(
      "div",
      { className: "campaign-control-copy" },
      el("p", { className: "eyebrow campaign-control-eyebrow" }, "Gamma World · 2471 AD"),
      el("h2", { className: "campaign-control-heading" }, heading || "Solo Campaign · Not Started"),
      el(
        "p",
        { className: "campaign-control-desc muted" },
        description ||
          "Choose a vintage 1978 campaign cartridge, pick an unlocked Fractured-Timeline NG+ tier, and launch your next expedition into 2471 AD."
      )
    ),
    rackHost,
    modifiersStrip,
    launchBar
  );

  // Render immediately from passed catalog or safe defaults so Start Campaign CTA is instant.
  renderDynamicSections(activeCatalog || buildFallbackCatalog());

  // Lazy-fetch authoritative catalog when not passed by Haven (e.g. Explorer Sheet).
  if (!activeCatalog && charId) {
    fetchPresetsCatalog(ctx, charId)
      .then((loaded) => {
        if (loaded && Array.isArray(loaded.presets) && loaded.presets.length > 0) {
          activeCatalog = loaded;
          renderDynamicSections(activeCatalog);
        }
      })
      .catch(() => {
        // Keep safe defaults rendered silently
      });
  }

  return card;
}
