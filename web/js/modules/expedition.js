/**
 * Wasteland Expedition — Interactive 1978 Gamma World Hex Crawl & Solo Mini-Adventure.
 *
 * Safe DOM rendering only (zero innerHTML, SVG via createElementNS, never pass null to .append()).
 */

const SVG_NS = "http://www.w3.org/2000/svg";
const MAP_WIDTH = 560;
const MAP_HEIGHT = 490;
const MAP_CENTER_X = 280;
const MAP_CENTER_Y = 245;
const HEX_SIZE = 38;

const WATCH_LABELS = {
  1: "Dawn",
  2: "Morning",
  3: "Midday",
  4: "Afternoon",
  5: "Dusk",
  6: "Night",
};

const TERRAIN_META = {
  clear: { label: "Clear Plains", short: "Plains" },
  forest: { label: "Mutated Forest", short: "Forest" },
  mountains: { label: "Crag Mountains", short: "Mountains" },
  desert: { label: "Alkali Desert", short: "Desert" },
  water_areas: { label: "Brackish Marsh", short: "Water" },
  ruins: { label: "Ancient Ruins", short: "Ruins" },
  radioactive_zones: { label: "Radioactive Zone", short: "Rad Zone" },
};

const POI_META = {
  settlement: { glyph: "★", label: "Settlement" },
  ruin_cache: { glyph: "❖", label: "Ruins Cache" },
  alliance_outpost: { glyph: "⚑", label: "Cryptic Alliance" },
  rad_hotspot: { glyph: "☢", label: "Rad Hotspot" },
  medical_bunker: { glyph: "✚", label: "Medical Bunker" },
  vault_objective: { glyph: "♛", label: "Vault Objective" },
};

const PRESET_SECTORS = [
  "Sector 7: The Shattered Spire",
  "Glass Crater Basin",
  "Bramble Verge",
  "Rustbelt Deadlands",
  "Old Metro Floodplain",
  "Cinder Ridge Sector",
];

function svgEl(tag, attrs = {}, ...children) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) {
      continue;
    }
    if (key === "className") {
      node.setAttribute("class", String(value));
    } else if (key === "dataset" && typeof value === "object") {
      for (const [dKey, dVal] of Object.entries(value)) {
        node.dataset[dKey] = String(dVal);
      }
    } else if (key.startsWith("on") && typeof value === "function") {
      node.addEventListener(key.slice(2).toLowerCase(), value);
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

function hexDistance(q1, r1, q2, r2) {
  return (
    Math.abs(q1 - q2) +
    Math.abs(q1 + r1 - q2 - r2) +
    Math.abs(r1 - r2)
  ) / 2;
}

function axialToPixel(q, r) {
  const x = MAP_CENTER_X + HEX_SIZE * Math.sqrt(3) * (q + r / 2);
  const y = MAP_CENTER_Y + HEX_SIZE * 1.5 * r;
  return { x, y };
}

function buildHexPoints(cx, cy, radius = HEX_SIZE - 1.5) {
  const pts = [];
  for (let i = 0; i < 6; i += 1) {
    const angleRad = ((60 * i - 30) * Math.PI) / 180;
    const px = cx + radius * Math.cos(angleRad);
    const py = cy + radius * Math.sin(angleRad);
    pts.push(`${px.toFixed(1)},${py.toFixed(1)}`);
  }
  return pts.join(" ");
}

function getInitials(name) {
  const words = String(name || "EX")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (words.length === 0) return "EX";
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return (words[0][0] + words[words.length - 1][0]).toUpperCase();
}

function formatTerrainLabel(terrain) {
  const meta = TERRAIN_META[terrain];
  if (meta) return meta.label;
  return String(terrain || "wasteland")
    .replace(/_/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

function formatWatchLabel(watch, watchLabel) {
  if (watchLabel) return String(watchLabel);
  return WATCH_LABELS[Number(watch)] || "Dawn";
}

function getActiveCompanion(character) {
  if (!character || !Array.isArray(character.companions)) {
    return null;
  }
  for (const entry of character.companions) {
    if (!entry || typeof entry !== "object") continue;
    const status = String(entry.status || "active").toLowerCase();
    const hp = Number(entry.current_hp ?? entry.hp ?? 0);
    if (status === "active" && hp > 0) {
      return entry;
    }
  }
  return null;
}

function resolveCompanionPortraitUrl(comp) {
  if (
    comp &&
    comp.image_url &&
    comp.image_url !== "/assets/images/ui/web/workshop-hero.webp"
  ) {
    return comp.image_url;
  }
  const tier = String(comp?.tier || "").trim().toLowerCase();
  if (tier === "security") return "/assets/images/robots/companion-security.webp";
  if (tier === "medical_recon") {
    return "/assets/images/robots/companion-medical-recon.webp";
  }
  if (tier === "utility") return "/assets/images/robots/companion-utility.webp";
  const text = `${comp?.classification || ""} ${comp?.chassis_type || ""} ${comp?.name || ""}`.toLowerCase();
  if (text.includes("security") || text.includes("military") || text.includes("escort")) {
    return "/assets/images/robots/companion-security.webp";
  }
  if (text.includes("med") || text.includes("recon") || text.includes("ecology")) {
    return "/assets/images/robots/companion-medical-recon.webp";
  }
  return "/assets/images/robots/companion-utility.webp";
}

function companionHasFeature(comp, featureKey) {
  if (!comp) return false;
  const list = Array.isArray(comp.features) ? comp.features : [];
  return list.some((f) => {
    if (typeof f === "string") return f === featureKey;
    return f && (f.id === featureKey || f.key === featureKey || f.code === featureKey);
  });
}

function hasCurInDose(character) {
  if (!character || !Array.isArray(character.inventory)) return false;
  return character.inventory.some(
    (item) =>
      item &&
      Number(item.quantity ?? 0) > 0 &&
      String(item.name || "").trim().toLowerCase().includes("cur-in")
  );
}

function hasInventoryRelic(character, relicName) {
  const target = String(relicName || "").trim().toLowerCase();
  if (!target || !character || !Array.isArray(character.inventory)) {
    return false;
  }
  return character.inventory.some(
    (item) =>
      item &&
      Number(item.quantity ?? 0) > 0 &&
      String(item.name || "").trim().toLowerCase() === target
  );
}

function isExplorerFallen(char) {
  if (!char) return false;
  if (Number(char?.current_hp ?? 0) <= 0) {
    return true;
  }
  const hazards = Array.isArray(char?.active_hazards) ? char.active_hazards : [];
  return hazards.some(
    (h) =>
      h &&
      (Boolean(h.fatal) ||
        Boolean(h.lethal_expired) ||
        h.note === "radiation_fatal")
  );
}

function findFirstPoisonHazard(character) {
  const hazards = Array.isArray(character?.active_hazards)
    ? character.active_hazards
    : [];
  return (
    hazards.find(
      (h) => h && (h.kind === "poisoned" || h.kind === "paralytic_poison")
    ) || null
  );
}

const BLOCKING_ENCOUNTER_TYPES = new Set(["encounter", "ambush", "robot", "alliance"]);

function isEncounterBlocking(ev, expedition) {
  const target = ev || expedition?.pending_event || null;
  if (!target || target.resolved) return false;
  const kind = String(target.event_type || "").trim().toLowerCase();
  return (
    BLOCKING_ENCOUNTER_TYPES.has(kind) &&
    Array.isArray(target.choices) &&
    target.choices.length > 0
  );
}

function findCurrentHex(expedition) {
  if (!expedition || !Array.isArray(expedition.hexes)) return null;
  return (
    expedition.hexes.find(
      (h) =>
        Number(h.q) === Number(expedition.current_q) &&
        Number(h.r) === Number(expedition.current_r)
    ) || null
  );
}

function formatHexReadout(hex, expedition) {
  if (!hex) return "Click any glowing adjacent hex to march (+1 Watch).";
  const dist = hexDistance(
    Number(expedition.current_q),
    Number(expedition.current_r),
    Number(hex.q),
    Number(hex.r)
  );
  const coord = `(${hex.q}, ${hex.r})`;
  if (!hex.scouted && !hex.visited) {
    return dist === 1
      ? `Uncharted Hex ${coord} · Click to explore (+1 Watch)`
      : `Uncharted Hex ${coord} · Shrouded in fog`;
  }
  const terrainName = formatTerrainLabel(hex.terrain);
  const poi = hex.poi ? POI_META[hex.poi] : null;
  const poiPart = poi
    ? ` · ${poi.glyph} ${hex.poi_label || poi.label}${hex.cleared ? " (Cleared)" : ""}`
    : "";
  const statusPart =
    dist === 0
      ? " · Current Position"
      : dist === 1
        ? " · Click to march (+1 Watch)"
        : hex.visited
          ? " · Visited"
          : " · Scouted";
  return `${terrainName} ${coord}${poiPart}${statusPart}`;
}

function buildHeroWithArt(el, title, intro) {
  const img = el("img", {
    className: "module-hero-art",
    src: "/assets/images/ui/web/expedition-hero.webp",
    alt: "Scout and companion robot overlooking the Gamma World wasteland",
    loading: "eager",
    decoding: "async",
  });
  img.style.objectPosition = "28% center";
  const wrap = el("div", { className: "module-hero-art-wrap" }, img);
  img.addEventListener("error", () => {
    wrap.hidden = true;
  });
  return el(
    "section",
    { className: "module-hero module-hero-with-art" },
    el(
      "div",
      { className: "module-hero-copy" },
      el("p", { className: "eyebrow" }, "Gamma World · First Edition"),
      el("h1", {}, title),
      el("p", { className: "module-intro" }, intro)
    ),
    wrap
  );
}

let activeSession = null;

export const expeditionModule = {
  title: "Wasteland Expedition",

  unmount() {
    if (activeSession) {
      activeSession.mounted = false;
      if (typeof activeSession.unsubscribeChar === "function") {
        activeSession.unsubscribeChar();
      }
      activeSession = null;
    }
  },

  async mount(container, ctx) {
    this.unmount();

    const state = {
      mounted: true,
      container,
      ctx,
      character: ctx.getActiveCharacter(),
      expedition: null,
      activeEvent: null,
      experienceStatus: null,
      loadedCharId: null,
      loading: false,
      busyAction: "",
      errorMessage: null,
      noticeBanner: null,
      customSectorName: "",
      showNewSectorForm: false,
      confirmingEndExpedition: false,
      unsubscribeChar: null,
    };
    activeSession = state;

    const { el, clearEl, apiJson } = ctx;

    async function syncCharacterFromResponse(res, fallbackCharId) {
      if (res && res.experience_status) {
        state.experienceStatus = res.experience_status;
      }
      if (res && res.character) {
        state.character = res.character;
        if (res.ended) {
          state.expedition = null;
        } else if (res.expedition) {
          state.expedition = res.expedition;
        } else if (res.character.expedition_state !== undefined) {
          state.expedition = res.character.expedition_state;
        }
        state.loadedCharId = res.character.id || fallbackCharId;
      } else if (res && res.ended) {
        state.expedition = null;
      } else if (res && res.expedition) {
        state.expedition = res.expedition;
      }

      const targetId = state.character?.id || fallbackCharId;
      if (targetId) {
        try {
          await ctx.setActiveCharacter(targetId);
          await ctx.refreshRoster();
        } catch {
          // Keep local response state if background roster refresh fails
        }
      }
    }

    async function loadExpeditionForCharacter(charSheet) {
      if (!charSheet || !charSheet.id) {
        state.character = null;
        state.expedition = null;
        state.activeEvent = null;
        state.experienceStatus = null;
        state.confirmingEndExpedition = false;
        state.loadedCharId = null;
        state.errorMessage = null;
        render();
        return;
      }

      state.character = charSheet;
      state.loadedCharId = charSheet.id;
      state.loading = true;
      state.busyAction = "Loading sector telemetry…";
      state.errorMessage = null;
      render();

      try {
        const res = await apiJson(
          `/api/expedition/${encodeURIComponent(charSheet.id)}`
        );
        if (!state.mounted || state.loadedCharId !== charSheet.id) return;
        if (res.character) {
          state.character = res.character;
        }
        state.expedition = res.has_expedition ? res.expedition : null;
        state.activeEvent = state.expedition?.pending_event || null;
        state.experienceStatus = res.experience_status || null;
        state.confirmingEndExpedition = false;
      } catch (err) {
        if (!state.mounted) return;
        state.errorMessage = err.message || "Could not load expedition state.";
        state.expedition = charSheet.expedition_state || null;
        state.activeEvent = state.expedition?.pending_event || null;
      } finally {
        if (state.mounted) {
          state.loading = false;
          state.busyAction = "";
          render();
        }
      }
    }

    async function runExpeditionRequest(url, payload, busyLabel, onSuccess) {
      if (state.loading) return;
      state.loading = true;
      state.busyAction = busyLabel;
      state.errorMessage = null;
      render();
      try {
        const res = await apiJson(url, {
          method: "POST",
          body: JSON.stringify(payload),
        });
        if (!state.mounted) return;
        onSuccess(res);
        await syncCharacterFromResponse(res, payload.char_id);
      } catch (err) {
        if (!state.mounted) return;
        state.errorMessage = err.message || "Expedition action failed.";
      } finally {
        if (state.mounted) {
          state.loading = false;
          state.busyAction = "";
          render();
        }
      }
    }

    async function handleStartExpedition(sectorNameOverride = null) {
      const char = state.character;
      if (!char || !char.id) return;
      const chosenSector =
        sectorNameOverride !== null
          ? String(sectorNameOverride).trim()
          : state.customSectorName.trim();
      const body = { char_id: char.id };
      if (chosenSector) {
        body.sector_name = chosenSector;
      }
      await runExpeditionRequest(
        "/api/expedition/start",
        body,
        "Charting new sector…",
        (res) => {
          state.expedition = res.expedition || res.character?.expedition_state || null;
          state.activeEvent = res.event || state.expedition?.pending_event || null;
          state.showNewSectorForm = false;
          state.confirmingEndExpedition = false;
          state.customSectorName = "";
          state.noticeBanner = res.flavor_line
            ? { tone: "gold", text: res.flavor_line }
            : null;
        }
      );
    }

    async function handleTravel(targetQ, targetR) {
      const char = state.character;
      if (!char || !char.id || isExplorerFallen(char)) return;
      await runExpeditionRequest(
        "/api/expedition/travel",
        { char_id: char.id, target_q: targetQ, target_r: targetR },
        `Marching to (${targetQ}, ${targetR})…`,
        (res) => {
          state.expedition = res.expedition || res.character?.expedition_state || state.expedition;
          state.activeEvent = res.event || state.expedition?.pending_event || null;
          if (
            Array.isArray(res.manifested_mutations) &&
            res.manifested_mutations.length > 0
          ) {
            const names = res.manifested_mutations
              .map((m) => m.name || String(m))
              .join(", ");
            state.noticeBanner = {
              tone: "warn",
              text: `Radiation mutation manifested during travel: ${names}!`,
            };
          } else {
            state.noticeBanner = null;
          }
        }
      );
    }

    async function handleScavenge() {
      const char = state.character;
      if (!char || !char.id) return;
      await runExpeditionRequest(
        "/api/expedition/scavenge",
        { char_id: char.id },
        "Scavenging hex…",
        (res) => {
          state.expedition = res.expedition || res.character?.expedition_state || state.expedition;
          state.activeEvent = res.event || state.expedition?.pending_event || null;
          state.noticeBanner = null;
        }
      );
    }

    async function handleCamp() {
      const char = state.character;
      if (!char || !char.id) return;
      await runExpeditionRequest(
        "/api/expedition/camp",
        { char_id: char.id },
        "Making camp until Dawn…",
        (res) => {
          state.expedition = res.expedition || res.character?.expedition_state || state.expedition;
          state.activeEvent = res.event || state.expedition?.pending_event || null;
          const parts = [];
          if (Number(res.healed_hp || 0) > 0) {
            parts.push(`Recovered +${res.healed_hp} HP.`);
          }
          if (res.ambushed) {
            parts.push("Night ambush!");
          }
          if (
            Array.isArray(res.manifested_mutations) &&
            res.manifested_mutations.length > 0
          ) {
            const names = res.manifested_mutations
              .map((m) => m.name || String(m))
              .join(", ");
            parts.push(`Mutation manifested: ${names}!`);
          }
          state.noticeBanner =
            parts.length > 0
              ? { tone: res.ambushed ? "danger" : "ok", text: parts.join(" ") }
              : null;
        }
      );
    }

    async function handleAntidote({ useCurIn = false, intensity = null, hazardId = null } = {}) {
      const char = state.character;
      if (!char || !char.id) return;
      const body = { char_id: char.id };
      if (useCurIn) {
        body.use_cur_in_dose = true;
      } else if (intensity !== null && intensity !== undefined) {
        body.antidote_intensity = Number(intensity);
      }
      if (hazardId) {
        body.hazard_id = hazardId;
      }
      await runExpeditionRequest(
        "/api/expedition/survival/antidote",
        body,
        useCurIn ? "Administering Cur-In Dose…" : "Administering Antidote…",
        (res) => {
          state.noticeBanner = {
            tone: res.succeeded ? "ok" : "danger",
            text: res.flavor_line || res.summary || "Antidote treatment resolved.",
          };
          if (state.activeEvent && state.activeEvent.event_type === "poison") {
            state.activeEvent = {
              ...state.activeEvent,
              resolved: true,
              choices: [],
              mechanics_line: res.summary || state.activeEvent.mechanics_line,
            };
          }
        }
      );
    }

    async function handleMedicalDevice(deviceMode) {
      const char = state.character;
      if (!char || !char.id) return;
      await runExpeditionRequest(
        "/api/expedition/survival/medical",
        { char_id: char.id, device_mode: deviceMode },
        "Activating medical procedure…",
        (res) => {
          state.noticeBanner = {
            tone: deviceMode === "manifest_mutations" ? "warn" : "ok",
            text: res.flavor_line || res.summary || "Medical treatment completed.",
          };
        }
      );
    }

    async function handleRollXpBonus() {
      const char = state.character;
      if (!char || !char.id) return;
      await runExpeditionRequest(
        `/api/characters/${encodeURIComponent(char.id)}/experience/roll-bonus`,
        {},
        "Rolling 1978 Experience Bonus Matrix…",
        (res) => {
          const b = res.bonus || res;
          const milestoneTxt = Number(b.milestone || 0).toLocaleString();
          const rollTxt = b.roll !== undefined ? `1d10 = ${b.roll}` : "Bonus rolled";
          const detail = b.summary || b.effect || "Experience bonus applied.";
          state.noticeBanner = {
            tone: "gold",
            text: `1978 XP Milestone (${milestoneTxt} XP · ${rollTxt}): ${detail}`,
          };
        }
      );
    }

    async function handleEndExpedition() {
      const char = state.character;
      if (!char || !char.id) return;
      await runExpeditionRequest(
        "/api/expedition/end",
        { char_id: char.id },
        "Returning to Haven Outpost…",
        (res) => {
          state.expedition = null;
          state.activeEvent = null;
          state.showNewSectorForm = false;
          state.confirmingEndExpedition = false;
          state.noticeBanner = {
            tone: "gold",
            text: res.flavor_line || res.summary || "Expedition ended. All progress and gear saved to your Character Sheet.",
          };
        }
      );
    }

    async function handleEventChoice(choice, ev) {
      const char = state.character;
      if (!char || !char.id || !choice) return;
      const choiceId = String(choice.id || "");

      if (choiceId === "fight_arena") {
        const slug = ev.creature_slug || ev.encounter?.creature_slug;
        if (!slug) {
          state.errorMessage = "Encounter creature slug is missing for Combat Arena handoff.";
          render();
          return;
        }
        ctx.launchCombat({
          creatureSlug: slug,
          individuals: ev.encounter_roll?.individuals || null,
          fromExpedition: true,
          expeditionSector: state.expedition?.sector_name || null,
        });
        return;
      }

      if (choiceId === "examine_lab") {
        if (ev.relic_name && !hasInventoryRelic(char, ev.relic_name)) {
          return;
        }
        ctx.launchArtifactLab({
          item: ev.matched_item || ev.salvage?.matched_item || null,
          salvage: ev.salvage || null,
          condition: ev.salvage?.condition || null,
          cloaked: true,
          examinerCharId: char.id,
          inventoryIndex:
            Number.isInteger(ev.inventory_index) ? ev.inventory_index : null,
          relicName: ev.relic_name || null,
        });
        return;
      }

      if (choiceId === "use_antidote") {
        const poisonHaz = findFirstPoisonHazard(char);
        const targetIntensity =
          ev.poison_intensity ?? ev.hazard_intensity ?? ev.intensity ?? poisonHaz?.intensity ?? 8;
        await handleAntidote({
          useCurIn: false,
          intensity: targetIntensity,
          hazardId: ev.hazard_id || poisonHaz?.id || null,
        });
        return;
      }

      if (choiceId === "use_cur_in") {
        const poisonHaz = findFirstPoisonHazard(char);
        await handleAntidote({
          useCurIn: true,
          hazardId: ev.hazard_id || poisonHaz?.id || null,
        });
        return;
      }

      await runExpeditionRequest(
        "/api/expedition/resolve-choice",
        { char_id: char.id, choice_id: choiceId },
        "Resolving field decision…",
        (res) => {
          state.expedition = res.expedition || res.character?.expedition_state || state.expedition;
          if (res.event) {
            state.activeEvent = res.event;
          } else if (choiceId === "dismiss") {
            state.activeEvent = state.activeEvent
              ? { ...state.activeEvent, resolved: true, choices: [] }
              : null;
          }
          const bits = [];
          if (Number(res.xp_awarded || 0) > 0) {
            bits.push(`+${res.xp_awarded} XP`);
          }
          if (Number(res.domars_delta || 0) > 0) {
            bits.push(`+${res.domars_delta} Domars`);
          } else if (Number(res.domars_delta || 0) < 0) {
            bits.push(`${res.domars_delta} Domars`);
          }
          if (res.experience_status?.pending_milestones?.length > 0) {
            bits.push("1978 XP Milestone unlocked — roll your 1d10 bonus!");
          }
          if (bits.length > 0) {
            state.noticeBanner = { tone: "gold", text: bits.join(" · ") };
          } else {
            state.noticeBanner = null;
          }
        }
      );
    }

    function renderNoExplorerView() {
      const roster = ctx.getRoster();
      const selectId = "expedition-inline-explorer-select";
      const selectNode = el(
        "select",
        {
          id: selectId,
          className: "expedition-picker-select",
        },
        el("option", { value: "" }, "Select a saved Explorer…"),
        ...roster.map((c) =>
          el(
            "option",
            { value: c.id },
            `${c.name} (${c.character_type} · HP ${c.current_hp}/${c.max_hp})`
          )
        )
      );

      const loadBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-primary",
          disabled: roster.length === 0,
          onClick: () => {
            if (selectNode.value) {
              ctx.setActiveCharacter(selectNode.value);
            }
          },
        },
        "Deploy Explorer"
      );

      selectNode.addEventListener("change", () => {
        if (selectNode.value) {
          ctx.setActiveCharacter(selectNode.value);
        }
      });

      container.append(
        buildHeroWithArt(
          el,
          "Wasteland Expedition",
          "Chart a 37-hex Gamma World sector, brave radiation craters and Ancient ruins, parley with Cryptic Alliances, and breach the outer Vault Spire."
        ),
        el(
          "section",
          { className: "panel expedition-empty-panel" },
          el("h2", {}, "Select a Saved Explorer"),
          el(
            "p",
            { className: "muted" },
            roster.length > 0
              ? "Expedition maps, survival hazards, salvage, and your Campaign Journal save automatically to your active Explorer."
              : "You have no saved Explorers in your roster yet. Roll and save an Explorer in the Characters module first."
          ),
          el(
            "div",
            { className: "expedition-picker-row" },
            roster.length > 0 ? selectNode : null,
            roster.length > 0 ? loadBtn : null,
            el(
              "a",
              { className: "btn btn-secondary", href: "#characters" },
              roster.length > 0 ? "Open Character Roster" : "Create New Explorer"
            )
          )
        )
      );
    }

    function renderSurvivalStrip(char) {
      const hazards = Array.isArray(char?.active_hazards)
        ? char.active_hazards
        : [];
      if (hazards.length === 0) return null;
      const curInAvailable = hasCurInDose(char);

      const cards = hazards.map((hazard) => {
        const kind = String(hazard.kind || "hazard");
        if (kind === "poisoned" || kind === "paralytic_poison") {
          const isParalytic = kind === "paralytic_poison";
          const intensity = hazard.intensity ?? "?";
          const rounds = hazard.rounds_remaining ?? (isParalytic ? 3 : 2);
          const label = isParalytic
            ? `Paralytic Poison · I${intensity} · ${rounds}r`
            : `Poisoned · I${intensity} · ${rounds}r window!`;
          return el(
            "div",
            { className: "survival-hazard-card is-danger" },
            el(
              "div",
              { className: "survival-hazard-info" },
              el("span", { className: "badge badge-danger" }, label),
              hazard.source
                ? el("span", { className: "muted survival-hazard-src" }, hazard.source)
                : null
            ),
            el(
              "div",
              { className: "survival-actions" },
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary btn-sm",
                  disabled: state.loading,
                  onClick: () =>
                    handleAntidote({
                      useCurIn: false,
                      intensity: Number(hazard.intensity || 8),
                      hazardId: hazard.id || null,
                    }),
                },
                "Antidote"
              ),
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-primary btn-sm",
                  disabled: state.loading || !curInAvailable,
                  title: curInAvailable
                    ? "Use 1 Cur-In Dose from inventory (100% cure, 0 damage)"
                    : "Requires a Cur-In Dose in Explorer inventory",
                  onClick: () =>
                    handleAntidote({
                      useCurIn: true,
                      hazardId: hazard.id || null,
                    }),
                },
                "Cur-In"
              )
            )
          );
        }

        if (kind === "pending_mutation") {
          const days = hazard.days_remaining ?? 7;
          const mutName = hazard.mutation?.name
            ? `: ${hazard.mutation.name}`
            : "";
          return el(
            "div",
            { className: "survival-hazard-card is-warn" },
            el(
              "div",
              { className: "survival-hazard-info" },
              el("span", { className: "badge badge-warn" }, `Pending Mutation · ${days}d`),
              mutName
                ? el("span", { className: "survival-hazard-src" }, mutName.slice(2))
                : null
            ),
            el(
              "div",
              { className: "survival-actions" },
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary btn-sm",
                  disabled: state.loading,
                  onClick: () => handleMedicalDevice("manifest_mutations"),
                },
                "Manifest"
              )
            )
          );
        }

        if (kind === "stasis") {
          return el(
            "div",
            { className: "survival-hazard-card is-stasis" },
            el(
              "div",
              { className: "survival-hazard-info" },
              el("span", { className: "badge badge-barrier" }, "Stasis"),
              el("span", { className: "muted survival-hazard-src" }, "Hazard timers paused")
            ),
            el(
              "div",
              { className: "survival-actions" },
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary btn-sm",
                  disabled: state.loading,
                  onClick: () => handleMedicalDevice("stasis_chamber"),
                },
                "Exit Stasis"
              )
            )
          );
        }

        return el(
          "div",
          { className: "survival-hazard-card" },
          el("span", { className: "badge badge-warn" }, kind.replace(/_/g, " ")),
          hazard.note ? el("span", { className: "muted" }, hazard.note) : null
        );
      });

      return el(
        "div",
        { className: "survival-panel expedition-survival-strip" },
        el(
          "div",
          { className: "survival-panel-head" },
          el("span", { className: "eyebrow" }, "Active Survival Hazards"),
          el(
            "span",
            { className: "badge badge-danger" },
            `${hazards.length} Active`
          )
        ),
        el("div", { className: "survival-hazard-list" }, ...cards)
      );
    }

    function renderJournalSection(char, compact = true) {
      const entries = Array.isArray(char?.campaign_journal)
        ? char.campaign_journal
        : [];
      return el(
        "section",
        {
          className: `panel expedition-journal-panel${compact ? " is-compact" : ""}`,
        },
        el(
          "div",
          { className: "expedition-journal-head" },
          el("h3", {}, "Campaign Journal"),
          el("span", { className: "badge badge-gold" }, `${entries.length} entries`)
        ),
        entries.length === 0
          ? el(
              "p",
              { className: "muted expedition-journal-empty" },
              "No field log entries recorded yet. March across the sector to chronicle your expedition."
            )
          : el(
              "div",
              { className: "expedition-journal-list" },
              ...entries.map((entry) => {
                const watchTxt = formatWatchLabel(entry.watch, entry.watch_label);
                return el(
                  "article",
                  { className: "expedition-journal-entry" },
                  el(
                    "div",
                    { className: "expedition-journal-meta" },
                    el(
                      "span",
                      { className: "badge badge-gold" },
                      `Day ${entry.day ?? 1} · ${watchTxt}`
                    ),
                    entry.terrain
                      ? el(
                          "span",
                          { className: "badge" },
                          formatTerrainLabel(entry.terrain)
                        )
                      : null,
                    entry.hex_coord
                      ? el("span", { className: "muted expedition-journal-coord" }, entry.hex_coord)
                      : null
                  ),
                  entry.title
                    ? el("h4", { className: "expedition-journal-title" }, entry.title)
                    : null,
                  entry.flavor
                    ? el("p", { className: "expedition-journal-flavor" }, entry.flavor)
                    : null,
                  entry.mechanics
                    ? el("p", { className: "expedition-journal-mech" }, entry.mechanics)
                    : null
                );
              })
            )
      );
    }

    function renderLaunchSectorView(char) {
      const comp = getActiveCompanion(char);
      const hasSensors = companionHasFeature(comp, "sensor_targeting");
      const sectorInput = el("input", {
        type: "text",
        value: state.customSectorName,
        placeholder: "Leave blank for random 1978 Gamma Sector…",
        maxLength: "80",
        onInput: (e) => {
          state.customSectorName = e.currentTarget.value;
        },
      });

      const form = el(
        "form",
        {
          className: "expedition-launch-form",
          onSubmit: (e) => {
            e.preventDefault();
            handleStartExpedition();
          },
        },
        sectorInput,
        el(
          "button",
          {
            type: "submit",
            className: "btn btn-primary",
            disabled: state.loading,
          },
          state.loading ? state.busyAction || "Charting…" : "Chart Sector & Begin Expedition"
        )
      );

      const presetRow = el(
        "div",
        { className: "expedition-preset-chips" },
        ...PRESET_SECTORS.map((name) =>
          el(
            "button",
            {
              type: "button",
              className: "btn btn-chip",
              disabled: state.loading,
              onClick: () => {
                state.customSectorName = name;
                handleStartExpedition(name);
              },
            },
            name
          )
        )
      );

      const survivalNode = renderSurvivalStrip(char);
      const xpCalloutNode = renderXpMilestoneCallout(char);

      container.append(
        buildHeroWithArt(
          el,
          "Wasteland Expedition",
          `Chart a 37-hex frontier sector for ${char.name}. Explore ruins, negotiate with Cryptic Alliances, survive 1978 radiation & poison hazards, and breach the Ancient Vault Spire.`
        )
      );

      if (state.errorMessage) {
        container.append(
          el("div", { className: "expedition-banner is-danger" }, state.errorMessage)
        );
      }

      if (state.noticeBanner) {
        container.append(
          el(
            "div",
            { className: `expedition-banner is-${state.noticeBanner.tone || "gold"}` },
            state.noticeBanner.text
          )
        );
      }

      container.append(
        el(
          "section",
          { className: "panel expedition-launch-panel" },
          el(
            "div",
            { className: "expedition-launch-head" },
            el("h2", {}, `Ready to Deploy: ${char.name}`),
            el(
              "div",
              { className: "card-meta" },
              el("span", { className: "badge badge-gold" }, char.character_type),
              el("span", { className: "badge badge-ok" }, `HP ${char.current_hp}/${char.max_hp}`),
              el("span", { className: "badge" }, `AC ${char.armor_class}`),
              el("span", { className: "badge" }, `${char.domars ?? 0} Domars`),
              comp
                ? el(
                    "span",
                    { className: "badge badge-barrier" },
                    `Companion: ${comp.name}${hasSensors ? " (+2 Scout Ring)" : ""}`
                  )
                : null
            )
          ),
          el(
            "p",
            { className: "muted" },
            "Enter a custom sector designation or pick a classic 1978 wasteland region below."
          ),
          form,
          presetRow
        )
      );

      if (xpCalloutNode) {
        container.append(xpCalloutNode);
      }

      if (survivalNode) {
        container.append(survivalNode);
      }

      if (Array.isArray(char.campaign_journal) && char.campaign_journal.length > 0) {
        container.append(renderJournalSection(char, false));
      }
    }

    function renderHexMapPanel(char, expedition) {
      const hexes = Array.isArray(expedition.hexes) ? expedition.hexes : [];
      const curQ = Number(expedition.current_q ?? 0);
      const curR = Number(expedition.current_r ?? 0);
      const curHex = findCurrentHex(expedition);
      const activeComp = getActiveCompanion(char);
      const fallenLocked = isExplorerFallen(char);
      const encounterLocked = isEncounterBlocking(state.activeEvent, expedition);
      const travelLocked = fallenLocked || encounterLocked;

      const defaultReadout = fallenLocked
        ? "Explorer is fallen (0 HP / fatal affliction). Stabilize in Medical Bay or End Expedition."
        : encounterLocked
          ? "Encounter in progress! Resolve the active encounter before marching onward."
          : formatHexReadout(curHex, expedition);

      const readoutEl = el(
        "p",
        { className: "expedition-map-readout", "aria-live": "polite" },
        defaultReadout
      );

      // Sort hexes so reachable and current hexes paint last (crisp strokes on top)
      const sortedHexes = [...hexes].sort((a, b) => {
        const da = hexDistance(curQ, curR, Number(a.q), Number(a.r));
        const db = hexDistance(curQ, curR, Number(b.q), Number(b.r));
        const rank = (d) => (d === 0 ? 3 : d === 1 ? 2 : 1);
        return rank(da) - rank(db);
      });

      const hexNodes = [];
      for (const hex of sortedHexes) {
        const q = Number(hex.q);
        const r = Number(hex.r);
        const dist = hexDistance(curQ, curR, q, r);
        const isCurrent = dist === 0;
        const isReachable = dist === 1 && !travelLocked;
        const isFog = !hex.scouted && !hex.visited;
        const { x, y } = axialToPixel(q, r);

        const classes = ["hex-tile", `terrain-${hex.terrain || "clear"}`];
        if (isFog) classes.push("is-fog");
        if (hex.scouted) classes.push("is-scouted");
        if (hex.visited) classes.push("is-visited");
        if (hex.cleared || hex.scavenged) classes.push("is-cleared");
        if (isReachable) classes.push("is-reachable");
        if (isCurrent) classes.push("is-current");

        const titleText = fallenLocked
          ? "Explorer is fallen (0 HP / fatal affliction). Stabilize in Medical Bay or End Expedition."
          : encounterLocked
            ? "Resolve the active encounter before marching to another hex."
            : formatHexReadout(hex, expedition);
        const gAttrs = {
          className: classes.join(" "),
          dataset: { q: String(q), r: String(r) },
          onMouseenter: () => {
            readoutEl.textContent = titleText;
          },
          onMouseleave: () => {
            readoutEl.textContent = defaultReadout;
          },
        };

        if (isReachable && !state.loading) {
          gAttrs.role = "button";
          gAttrs.tabindex = "0";
          gAttrs["aria-label"] = `Travel to ${titleText}`;
          gAttrs.onClick = () => handleTravel(q, r);
          gAttrs.onKeydown = (e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              handleTravel(q, r);
            }
          };
        }

        const gChildren = [
          svgEl("title", {}, titleText),
          svgEl("polygon", {
            className: "hex-poly",
            points: buildHexPoints(x, y, HEX_SIZE - 1.5),
          }),
        ];

        if (isFog) {
          gChildren.push(
            svgEl(
              "text",
              {
                className: "hex-fog-glyph",
                x: x.toFixed(1),
                y: (y + 4).toFixed(1),
                "text-anchor": "middle",
              },
              "?"
            )
          );
        } else {
          const poi = hex.poi ? POI_META[hex.poi] : null;
          if (poi && !isCurrent) {
            gChildren.push(
              svgEl(
                "text",
                {
                  className: `hex-poi-glyph poi-${hex.poi}${hex.cleared ? " is-cleared" : ""}`,
                  x: x.toFixed(1),
                  y: (y + 5).toFixed(1),
                  "text-anchor": "middle",
                },
                poi.glyph
              )
            );
          } else if (poi && isCurrent) {
            gChildren.push(
              svgEl(
                "text",
                {
                  className: `hex-poi-corner poi-${hex.poi}`,
                  x: x.toFixed(1),
                  y: (y + 24).toFixed(1),
                  "text-anchor": "middle",
                },
                poi.glyph
              )
            );
          } else if (!isCurrent) {
            gChildren.push(
              svgEl(
                "text",
                {
                  className: "hex-coord-label",
                  x: x.toFixed(1),
                  y: (y + 3).toFixed(1),
                  "text-anchor": "middle",
                },
                `${q},${r}`
              )
            );
          }
        }

        hexNodes.push(svgEl("g", gAttrs, ...gChildren));
      }

      // Explorer marker on (curQ, curR)
      const curPos = axialToPixel(curQ, curR);
      const markerChildren = [
        svgEl("circle", {
          className: "hex-explorer-pulse",
          cx: curPos.x.toFixed(1),
          cy: curPos.y.toFixed(1),
          r: "16",
        }),
        svgEl("circle", {
          className: "hex-explorer-badge",
          cx: curPos.x.toFixed(1),
          cy: curPos.y.toFixed(1),
          r: "13",
        }),
        svgEl(
          "text",
          {
            className: "hex-explorer-initials",
            x: curPos.x.toFixed(1),
            y: (curPos.y + 4).toFixed(1),
            "text-anchor": "middle",
          },
          getInitials(char.name)
        ),
      ];

      if (activeComp) {
        markerChildren.push(
          svgEl(
            "g",
            { className: "hex-companion-marker" },
            svgEl("title", {}, `Companion Robot: ${activeComp.name}`),
            svgEl("circle", {
              className: "hex-companion-dot",
              cx: (curPos.x + 12).toFixed(1),
              cy: (curPos.y - 11).toFixed(1),
              r: "5.5",
            })
          )
        );
      }

      const svgNode = svgEl(
        "svg",
        {
          className: `hex-map-svg${state.loading ? " is-busy" : ""}`,
          viewBox: `0 0 ${MAP_WIDTH} ${MAP_HEIGHT}`,
          role: "img",
          "aria-label": `${expedition.sector_name || "Wasteland Sector"} 37-hex exploration map`,
        },
        svgEl(
          "defs",
          {},
          svgEl(
            "radialGradient",
            { id: "hex-radar-bg", cx: "50%", cy: "50%", r: "56%" },
            svgEl("stop", { offset: "0%", "stop-color": "#1b281f" }),
            svgEl("stop", { offset: "100%", "stop-color": "#0d1410" })
          )
        ),
        svgEl("rect", {
          x: "0",
          y: "0",
          width: String(MAP_WIDTH),
          height: String(MAP_HEIGHT),
          rx: "8",
          fill: "url(#hex-radar-bg)",
        }),
        svgEl("g", { className: "hex-grid-layer" }, ...hexNodes),
        svgEl("g", { className: "hex-marker-layer" }, ...markerChildren)
      );

      // Legend strip
      const terrainLegend = el(
        "div",
        { className: "expedition-legend-row" },
        ...Object.entries(TERRAIN_META).map(([key, meta]) =>
          el(
            "span",
            { className: "expedition-legend-item" },
            el("span", { className: `expedition-swatch terrain-${key}` }),
            meta.short
          )
        )
      );

      const poiLegend = el(
        "div",
        { className: "expedition-legend-row is-poi" },
        ...Object.entries(POI_META).map(([key, meta]) =>
          el(
            "span",
            { className: `expedition-legend-poi poi-${key}` },
            el("span", { className: "expedition-legend-glyph" }, meta.glyph),
            meta.label
          )
        )
      );

      return el(
        "section",
        { className: "panel expedition-map-panel" },
        el(
          "div",
          { className: "expedition-map-top" },
          el(
            "span",
            { className: "badge badge-gold" },
            `Hex (${curQ}, ${curR}) · ${formatTerrainLabel(curHex?.terrain)}`
          ),
          curHex?.poi
            ? el(
                "span",
                { className: "badge" },
                `${POI_META[curHex.poi]?.glyph || ""} ${curHex.poi_label || POI_META[curHex.poi]?.label || curHex.poi}`
              )
            : null,
          fallenLocked
            ? el("span", { className: "badge badge-danger" }, "Explorer Fallen · Travel Locked")
            : encounterLocked
              ? el("span", { className: "badge badge-danger" }, "Encounter Active · Travel Locked")
              : null
        ),
        el("div", { className: "hex-map-stage" }, svgNode),
        readoutEl,
        el("div", { className: "expedition-legend" }, terrainLegend, poiLegend)
      );
    }

    function renderExplorerStrip(char) {
      const safeMax = Math.max(1, Number(char.max_hp || 1));
      const safeCur = Number(char.current_hp ?? 0);
      const pct = Math.max(0, Math.min(100, Math.round((safeCur / safeMax) * 100)));
      const hpTone =
        safeCur <= 0 || pct <= 25
          ? "hp-danger"
          : pct <= 50
            ? "hp-warn"
            : "hp-ok";

      const avatar = char.portrait_url
        ? el("img", {
            className: "expedition-avatar-img",
            src: char.portrait_url,
            alt: char.name || "Explorer portrait",
            onError: (e) => {
              e.currentTarget.hidden = true;
            },
          })
        : el(
            "div",
            { className: "expedition-avatar-initials", "aria-hidden": "true" },
            getInitials(char.name)
          );

      const comp = getActiveCompanion(char);
      let compStrip = null;
      if (comp) {
        const compMaxHp = Math.max(1, Number(comp.max_hp ?? comp.hp ?? 1));
        const compCurHp = Math.max(0, Number(comp.current_hp ?? comp.hp ?? 0));
        const compPct = Math.max(
          0,
          Math.min(100, Math.round((compCurHp / compMaxHp) * 100))
        );
        const perks = [];
        if (companionHasFeature(comp, "sensor_targeting")) {
          perks.push("+2 Scout Ring");
        }
        if (companionHasFeature(comp, "medical_patch")) {
          perks.push("2d6 Camp Heal");
        }
        compStrip = el(
          "div",
          { className: "companion-combat-strip expedition-companion-mini" },
          el("img", {
            className: "companion-portrait-strip",
            src: resolveCompanionPortraitUrl(comp),
            alt: comp.name || "Companion Robot",
            onError: (e) => {
              e.currentTarget.hidden = true;
            },
          }),
          el(
            "div",
            { className: "companion-strip-main" },
            el(
              "div",
              { className: "companion-strip-head" },
              el(
                "div",
                { className: "companion-strip-id" },
                el("span", { className: "companion-strip-tag" }, "Escort"),
                el("strong", { className: "companion-strip-name" }, comp.name || "Companion")
              ),
              ...perks.map((p) => el("span", { className: "badge badge-barrier" }, p))
            ),
            el(
              "div",
              { className: "companion-strip-bars" },
              el(
                "div",
                { className: "combat-hp-track companion-hp-track companion-bar-chassis" },
                el("div", {
                  className: "combat-hp-fill hp-ok",
                  style: `width: ${compPct}%;`,
                })
              ),
              el("span", { className: "companion-hp-num" }, `HP ${compCurHp}/${compMaxHp}`)
            )
          )
        );
      }

      const survivalNode = renderSurvivalStrip(char);
      const xpCalloutNode = renderXpMilestoneCallout(char);

      return el(
        "section",
        { className: "panel expedition-explorer-strip" },
        el(
          "div",
          { className: "expedition-explorer-row" },
          avatar,
          el(
            "div",
            { className: "expedition-explorer-meta" },
            el(
              "div",
              { className: "expedition-explorer-title" },
              el("strong", {}, char.name || "Explorer"),
              el("span", { className: "muted" }, char.character_type || "")
            ),
            el(
              "div",
              { className: "expedition-hp-row" },
              el(
                "div",
                {
                  className: "combat-hp-track expedition-hp-track",
                  role: "progressbar",
                  "aria-valuenow": String(Math.max(0, safeCur)),
                  "aria-valuemin": "0",
                  "aria-valuemax": String(safeMax),
                },
                el("div", {
                  className: `combat-hp-fill ${hpTone}`,
                  style: `width: ${pct}%;`,
                })
              ),
              el(
                "span",
                { className: `expedition-hp-val ${hpTone}` },
                `HP ${safeCur}/${safeMax}`
              )
            )
          ),
          el(
            "div",
            { className: "expedition-explorer-stats" },
            el("span", { className: "badge badge-gold" }, `${char.domars ?? 0} Domars`),
            el("span", { className: "badge" }, `${char.xp ?? 0} XP`),
            el("span", { className: "badge" }, `AC ${char.armor_class ?? 10}`)
          )
        ),
        xpCalloutNode,
        compStrip,
        survivalNode
      );
    }

    function renderXpMilestoneCallout(char) {
      const pending = Array.isArray(state.experienceStatus?.pending_milestones)
        ? state.experienceStatus.pending_milestones
        : [];
      if (!char || !char.id || pending.length === 0) {
        return null;
      }
      const nextMilestone = Number(pending[0] || 0);
      return el(
        "div",
        { className: "expedition-xp-callout", role: "status" },
        el(
          "div",
          { className: "expedition-xp-callout-copy" },
          el(
            "span",
            { className: "badge badge-gold" },
            `${nextMilestone.toLocaleString()} XP Milestone`
          ),
          el(
            "span",
            { className: "expedition-xp-callout-text" },
            pending.length === 1
              ? "1978 Experience Bonus ready to roll."
              : `${pending.length} Experience Bonuses ready to roll.`
          )
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary btn-sm",
            disabled: state.loading,
            onClick: handleRollXpBonus,
          },
          "Roll 1978 XP Bonus (1d10)"
        )
      );
    }

    function renderEventCard(char, expedition) {
      const curHex = findCurrentHex(expedition);
      const ev = state.activeEvent || expedition.pending_event || null;
      const watchTxt = formatWatchLabel(expedition.watch, expedition.watch_label);

      if (!ev) {
        const terrainName = formatTerrainLabel(curHex?.terrain);
        const poiLabel = curHex?.poi_label || (curHex?.poi ? POI_META[curHex.poi]?.label : null);
        return el(
          "section",
          { className: "panel expedition-event-card" },
          el(
            "div",
            { className: "expedition-event-head" },
            el("h2", {}, poiLabel ? `${poiLabel} (${terrainName})` : terrainName),
            el(
              "div",
              { className: "card-meta" },
              el("span", { className: "badge badge-gold" }, `Day ${expedition.day ?? 1} · ${watchTxt}`),
              el("span", { className: "badge" }, terrainName)
            )
          ),
          el(
            "p",
            { className: "expedition-event-flavor" },
            "The wasteland stretches quiet under the broken sky of 2471 AD. Select an adjacent hex on the sector chart to press onward, scavenge this sector, or pitch camp."
          )
        );
      }

      const flavorText = ev.flavor_line || ev.flavor || "";
      const mechanicsText = ev.mechanics_line || ev.mechanics || "";
      const eventTerrain = ev.terrain || curHex?.terrain;
      const choices = Array.isArray(ev.choices) ? ev.choices : [];

      const creatureSlug = ev.creature_slug || ev.encounter?.creature_slug || null;
      const creatureName = ev.creature_name || ev.encounter?.creature_name || null;
      const creatureImgSrc =
        ev.creature_image ||
        ev.creature_image_url ||
        (creatureSlug ? `/assets/images/creatures/${creatureSlug}.png` : null);

      let creatureBlock = null;
      if (creatureImgSrc || creatureName) {
        const count = ev.encounter_roll?.individuals?.length || ev.encounter_roll?.count || null;
        creatureBlock = el(
          "div",
          { className: "expedition-encounter-media" },
          creatureImgSrc
            ? el("img", {
                className: "expedition-creature-portrait",
                src: creatureImgSrc,
                alt: creatureName || "Encountered wasteland creature",
                onError: (e) => {
                  e.currentTarget.hidden = true;
                },
              })
            : null,
          el(
            "div",
            { className: "expedition-encounter-meta" },
            creatureName ? el("strong", {}, creatureName) : null,
            count
              ? el("span", { className: "badge badge-danger" }, `${count} encountered`)
              : null,
            ev.gm_balance?.total_hp
              ? el(
                  "span",
                  {
                    className: "badge badge-ok",
                    title: `GM level-set for ${ev.gm_balance.tier_label || "Solo"}`,
                  },
                  `GM Scaled · ${ev.gm_balance.total_hp} HP`
                )
              : null,
            (ev.reaction?.reaction || ev.reaction?.attitude)
              ? el(
                  "span",
                  { className: "badge badge-warn" },
                  `Reaction: ${ev.reaction.reaction || ev.reaction.attitude}`
                )
              : null
          )
        );
      }

      const choiceButtons = choices.map((choice) => {
        const style = String(choice.style || "secondary").toLowerCase();
        let btnClass = "btn btn-secondary";
        if (style === "primary") btnClass = "btn btn-primary";
        else if (style === "danger") btnClass = "btn btn-danger";

        const isCurIn = choice.id === "use_cur_in";
        const isExamineLab = choice.id === "examine_lab";
        const relicAlreadyClaimed =
          isExamineLab &&
          Boolean(ev.relic_name) &&
          !hasInventoryRelic(char, ev.relic_name);
        const disabled =
          state.loading ||
          (isCurIn && !hasCurInDose(char)) ||
          relicAlreadyClaimed;

        let buttonLabel = choice.label || choice.id;
        let buttonTitle;
        if (isCurIn && !hasCurInDose(char)) {
          buttonTitle = "Requires a Cur-In Dose in inventory";
        } else if (relicAlreadyClaimed) {
          buttonLabel = "Relic Already Claimed";
          buttonTitle = "This relic has already been identified or removed from your pack.";
        }

        return el(
          "button",
          {
            type: "button",
            className: btnClass,
            disabled,
            title: buttonTitle,
            onClick: () => handleEventChoice(choice, ev),
          },
          buttonLabel
        );
      });

      return el(
        "section",
        {
          className: `panel expedition-event-card event-type-${ev.event_type || "travel"}`,
        },
        el(
          "div",
          { className: "expedition-event-head" },
          el("h2", {}, ev.title || "Wasteland Event"),
          el(
            "div",
            { className: "card-meta" },
            el("span", { className: "badge badge-gold" }, `Day ${expedition.day ?? 1} · ${watchTxt}`),
            eventTerrain
              ? el("span", { className: "badge" }, formatTerrainLabel(eventTerrain))
              : null
          )
        ),
        creatureBlock,
        flavorText
          ? el("p", { className: "expedition-event-flavor" }, flavorText)
          : null,
        mechanicsText
          ? el("p", { className: "expedition-event-mechanics" }, mechanicsText)
          : null,
        choiceButtons.length > 0
          ? el("div", { className: "expedition-choice-row" }, ...choiceButtons)
          : null
      );
    }

    function renderFallenCallout(char) {
      if (!isExplorerFallen(char)) return null;
      return el(
        "div",
        {
          className: "expedition-banner is-danger expedition-fallen-callout",
          role: "alert",
        },
        el(
          "div",
          { className: "expedition-fallen-copy" },
          el("strong", {}, "Explorer Fallen — Travel, Scavenging & Camp Locked"),
          el(
            "span",
            {},
            `${char.name || "Explorer"} is fallen (0 HP / fatal affliction). Stabilize immediately via Rejuv-Chamber, Life Ray, or Medi-Kit in the Medical Bay, or End Expedition to return to base.`
          )
        ),
        el(
          "a",
          {
            className: "btn btn-primary btn-sm",
            href: "#characters",
          },
          "Open Medical Bay (#characters)"
        )
      );
    }

    function renderFieldActionBar(char, expedition) {
      const curHex = findCurrentHex(expedition);
      const isSettlement = curHex?.poi === "settlement";
      const alreadyScavenged = Boolean(curHex?.scavenged);
      const fallenLocked = isExplorerFallen(char);
      const encounterLocked = isEncounterBlocking(state.activeEvent, expedition);
      const endExpeditionLocked = encounterLocked && !fallenLocked;
      const scavengeDisabled =
        state.loading || fallenLocked || encounterLocked || isSettlement || alreadyScavenged;

      let scavengeTitle = "Search current hex for Ancient relics, Domars, or supplies (+1 Watch)";
      if (fallenLocked) {
        scavengeTitle =
          "Explorer is fallen (0 HP / fatal affliction). Stabilize in Medical Bay or End Expedition.";
      } else if (encounterLocked) {
        scavengeTitle = "Resolve the active encounter first before scavenging this hex.";
      } else if (isSettlement) {
        scavengeTitle = "Haven Outpost is a safe settlement — visit the Trading Post on your Character Sheet";
      } else if (alreadyScavenged) {
        scavengeTitle = "This hex has already been picked clean";
      }

      let campTitle = "Rest until Dawn (+1 Day, heals HP, ticks pending mutations)";
      if (fallenLocked) {
        campTitle =
          "Cannot make camp while fallen (0 HP / fatal affliction). Stabilize in Medical Bay or End Expedition.";
      } else if (encounterLocked) {
        campTitle = "Resolve the active encounter first before making camp.";
      }

      return el(
        "section",
        { className: "panel expedition-actions" },
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            disabled: scavengeDisabled,
            title: scavengeTitle,
            onClick: handleScavenge,
          },
          alreadyScavenged
            ? "Hex Scavenged"
            : isSettlement
              ? "Safe Haven"
              : "Scavenge Hex"
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary",
            disabled: state.loading || fallenLocked || encounterLocked,
            title: campTitle,
            onClick: handleCamp,
          },
          "Make Camp (Rest & Heal)"
        ),
        state.confirmingEndExpedition && !endExpeditionLocked
          ? el(
              "div",
              { className: "expedition-end-confirm" },
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-danger",
                  disabled: state.loading,
                  onClick: handleEndExpedition,
                },
                "Confirm End Expedition"
              ),
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary",
                  disabled: state.loading,
                  onClick: () => {
                    state.confirmingEndExpedition = false;
                    render();
                  },
                },
                "Cancel"
              )
            )
          : el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary",
                disabled: state.loading || endExpeditionLocked,
                title: endExpeditionLocked
                  ? "Resolve the active encounter first (or Fight in Combat Arena to Flee / Discard & End Expedition)."
                  : "Return to Haven Outpost and close this map. All XP, inventory, mutations, companion robot, and journal entries remain saved on your Character Sheet so you can launch a new sector whenever you want.",
                onClick: () => {
                  state.confirmingEndExpedition = true;
                  render();
                },
              },
              "End Expedition"
            ),
        fallenLocked
          ? el(
              "span",
              { className: "muted", style: "width: 100%; font-size: 0.8rem;" },
              "Explorer is fallen — stabilize in Medical Bay or End Expedition to return to Haven Outpost."
            )
          : encounterLocked
            ? el(
                "span",
                { className: "muted", style: "width: 100%; font-size: 0.8rem;" },
                "Resolve the active encounter above before traveling, scavenging, camping, or ending the expedition."
              )
            : null
      );
    }

    function renderCockpitHeader(expedition) {
      const watchTxt = formatWatchLabel(expedition.watch, expedition.watch_label);
      const objectiveDone = Boolean(expedition.objective_completed);

      return el(
        "header",
        { className: "expedition-cockpit-header" },
        el(
          "div",
          { className: "expedition-cockpit-row" },
          el(
            "div",
            { className: "expedition-cockpit-title" },
            el("span", { className: "eyebrow" }, "Wasteland Expedition"),
            el("h1", {}, expedition.sector_name || "Uncharted Gamma Sector")
          ),
          el(
            "div",
            { className: "expedition-cockpit-badges" },
            el(
              "span",
              { className: "badge badge-gold" },
              `Day ${expedition.day ?? 1} · ${watchTxt}`
            ),
            el(
              "span",
              { className: "badge" },
              `Steps: ${expedition.steps_taken ?? 0}`
            ),
            el(
              "span",
              { className: objectiveDone ? "badge badge-ok" : "badge badge-warn" },
              objectiveDone ? "♛ Vault Breached" : "♛ Objective: Ancient Vault"
            )
          )
        )
      );
    }

    function renderActiveCockpit(char, expedition) {
      const cockpit = el(
        "div",
        { className: "expedition-cockpit" },
        renderCockpitHeader(expedition),
        state.errorMessage
          ? el("div", { className: "expedition-banner is-danger" }, state.errorMessage)
          : null,
        state.noticeBanner
          ? el(
              "div",
              { className: `expedition-banner is-${state.noticeBanner.tone || "gold"}` },
              state.noticeBanner.text
            )
          : null,
        el(
          "div",
          { className: "expedition-grid" },
          renderHexMapPanel(char, expedition),
          el(
            "div",
            { className: "expedition-side-col" },
            renderExplorerStrip(char),
            renderFallenCallout(char),
            renderEventCard(char, expedition),
            renderFieldActionBar(char, expedition),
            renderJournalSection(char, true)
          )
        )
      );
      container.append(cockpit);
    }

    function render() {
      if (!state.mounted) return;
      clearEl(container);

      const char = state.character;
      if (!char || !char.id) {
        renderNoExplorerView();
        return;
      }

      if (!state.expedition) {
        renderLaunchSectorView(char);
        return;
      }

      renderActiveCockpit(char, state.expedition);
    }

    state.unsubscribeChar = ctx.onActiveCharacterChange((nextChar) => {
      if (!state.mounted) return;
      const nextId = nextChar?.id || null;
      if (nextId !== state.loadedCharId) {
        state.activeEvent = null;
        state.noticeBanner = null;
        state.errorMessage = null;
        state.showNewSectorForm = false;
        loadExpeditionForCharacter(nextChar);
      } else if (nextChar) {
        state.character = nextChar;
        if (nextChar.expedition_state) {
          state.expedition = nextChar.expedition_state;
        }
        render();
      }
    });

    if (state.character && state.character.id) {
      await loadExpeditionForCharacter(state.character);
    } else {
      render();
    }
  },
};
