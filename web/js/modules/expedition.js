/**
 * Wasteland Expedition 2.0 — Living 1978 Gamma World Hex Crawl, Illustrated Scenes,
 * Weird Wasteland Vignettes, Signature Mutation Choices, & Haven Outpost Hub.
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

const WATCH_SLUGS = {
  1: "dawn",
  2: "morning",
  3: "midday",
  4: "afternoon",
  5: "dusk",
  6: "night",
};

const TERRAIN_META = {
  clear: { label: "Clear Plains", short: "Plains", scene: "/assets/images/scenes/terrain-clear.webp" },
  forest: { label: "Mutated Forest", short: "Forest", scene: "/assets/images/scenes/terrain-forest.webp" },
  mountains: { label: "Crag Mountains", short: "Mountains", scene: "/assets/images/scenes/terrain-mountains.webp" },
  desert: { label: "Alkali Desert", short: "Desert", scene: "/assets/images/scenes/terrain-desert.webp" },
  water_areas: { label: "Brackish Marsh", short: "Water", scene: "/assets/images/scenes/terrain-water_areas.webp" },
  ruins: { label: "Ancient Ruins", short: "Ruins", scene: "/assets/images/scenes/terrain-ruins.webp" },
  radioactive_zones: { label: "Radioactive Zone", short: "Rad Zone", scene: "/assets/images/scenes/terrain-radioactive_zones.webp" },
};

const POI_META = {
  settlement: { glyph: "★", label: "Haven Outpost", scene: "/assets/images/scenes/poi-settlement.webp" },
  ruin_cache: { glyph: "❖", label: "Ruins Cache", scene: "/assets/images/scenes/terrain-ruins.webp" },
  alliance_outpost: { glyph: "⚑", label: "Cryptic Alliance", scene: "/assets/images/scenes/poi-alliance-outpost.webp" },
  rad_hotspot: { glyph: "☢", label: "Rad Hotspot", scene: "/assets/images/scenes/terrain-radioactive_zones.webp" },
  medical_bunker: { glyph: "✚", label: "Medical Bunker", scene: "/assets/images/scenes/poi-medical-bunker.webp" },
  vault_objective: { glyph: "♛", label: "Vault Objective", scene: "/assets/images/scenes/poi-vault.webp" },
};

const SECTOR_PROFILES = [
  {
    name: "Sector 7: The Shattered Spire",
    tagline: "Fallen orbital relay tower ringed by overgrown highways and hidden vaults.",
    scene: "/assets/images/scenes/terrain-ruins.webp",
  },
  {
    name: "Glass Crater Basin",
    tagline: "Trinitite blast plains from April 17, 2322 haunted by Radioactivists.",
    scene: "/assets/images/scenes/terrain-radioactive_zones.webp",
  },
  {
    name: "Bramble Verge",
    tagline: "Bioluminescent iron-bark forest swallowing pre-Collapse suburbs.",
    scene: "/assets/images/scenes/terrain-forest.webp",
  },
  {
    name: "Rustbelt Deadlands",
    tagline: "Skeletal factory yards and rogue Ancient service drones.",
    scene: "/assets/images/scenes/terrain-desert.webp",
  },
  {
    name: "Old Metro Floodplain",
    tagline: "Half-drowned subway concourses and mossy river barge channels.",
    scene: "/assets/images/scenes/terrain-water_areas.webp",
  },
  {
    name: "Cinder Ridge Sector",
    tagline: "Jagged basalt highland switchbacks hiding sealed triage bunkers.",
    scene: "/assets/images/scenes/terrain-mountains.webp",
  },
  {
    name: "Mech-Land Fringe 44",
    tagline: "Automated chrome robot farms tending glowing mutated golden corn.",
    scene: "/assets/images/scenes/poi-mech-land.webp",
  },
  {
    name: "Starport Omega Deadzone",
    tagline: "Scorched shuttle aprons rumored to hold pre-Cataclysm starship gear.",
    scene: "/assets/images/scenes/poi-vault.webp",
  },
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

function compassArrow(fromQ, fromR, toQ, toR) {
  const dq = toQ - fromQ;
  const dr = toR - fromR;
  if (dq === 1 && dr === 0) return "→ E";
  if (dq === -1 && dr === 0) return "← W";
  if (dq === 1 && dr === -1) return "↗ NE";
  if (dq === 0 && dr === -1) return "↖ NW";
  if (dq === 0 && dr === 1) return "↘ SE";
  if (dq === -1 && dr === 1) return "↙ SW";
  return "•";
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

function resolveSceneUrl(ev, curHex) {
  if (ev?.scene_image) return ev.scene_image;
  if (curHex?.scene_image) return curHex.scene_image;
  if (curHex?.poi && POI_META[curHex.poi]?.scene) return POI_META[curHex.poi].scene;
  const terrain = ev?.terrain || curHex?.terrain || "clear";
  return TERRAIN_META[terrain]?.scene || "/assets/images/scenes/terrain-clear.webp";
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
      ? `Uncharted Frontier ${coord} · Click to march (+1 Watch)`
      : `Uncharted Frontier ${coord} · Shrouded in fog`;
  }
  const landmark = hex.landmark_name || formatTerrainLabel(hex.terrain);
  const terrainName = formatTerrainLabel(hex.terrain);
  const poi = hex.poi ? POI_META[hex.poi] : null;
  const poiPart = poi
    ? ` · ${poi.glyph} ${hex.poi_label || poi.label}${hex.cleared ? " (Cleared)" : ""}`
    : "";
  const rumorPart = hex.rumored ? " · Rumored Site!" : "";
  const statusPart =
    dist === 0
      ? " · Current Position"
      : dist === 1
        ? " · Click to march (+1 Watch)"
        : hex.visited
          ? " · Visited"
          : " · Scouted";
  return `${landmark} · ${terrainName} ${coord}${poiPart}${rumorPart}${statusPart}`;
}

function buildTerrainGlyph(terrain, x, y) {
  const g = svgEl("g", { className: "hex-topo-art", "aria-hidden": "true" });
  if (terrain === "mountains") {
    g.append(
      svgEl("path", {
        d: `M ${(x - 13).toFixed(1)} ${(y + 15).toFixed(1)} L ${(x - 4).toFixed(1)} ${(y + 3).toFixed(1)} L ${(x + 4).toFixed(1)} ${(y + 15).toFixed(1)} M ${(x - 1).toFixed(1)} ${(y + 15).toFixed(1)} L ${(x + 7).toFixed(1)} ${(y + 5).toFixed(1)} L ${(x + 14).toFixed(1)} ${(y + 15).toFixed(1)}`,
        fill: "none",
        stroke: "rgba(241, 234, 220, 0.28)",
        "stroke-width": "1.3",
      })
    );
  } else if (terrain === "forest") {
    g.append(
      svgEl("path", {
        d: `M ${(x - 9).toFixed(1)} ${(y + 15).toFixed(1)} L ${(x - 6).toFixed(1)} ${(y + 7).toFixed(1)} L ${(x - 3).toFixed(1)} ${(y + 15).toFixed(1)} M ${(x + 3).toFixed(1)} ${(y + 16).toFixed(1)} L ${(x + 7).toFixed(1)} ${(y + 6).toFixed(1)} L ${(x + 11).toFixed(1)} ${(y + 16).toFixed(1)}`,
        fill: "rgba(120, 196, 148, 0.22)",
        stroke: "rgba(120, 196, 148, 0.34)",
        "stroke-width": "1",
      })
    );
  } else if (terrain === "water_areas") {
    g.append(
      svgEl("path", {
        d: `M ${(x - 12).toFixed(1)} ${(y + 11).toFixed(1)} Q ${(x - 6).toFixed(1)} ${(y + 8).toFixed(1)} ${x.toFixed(1)} ${(y + 11).toFixed(1)} T ${(x + 12).toFixed(1)} ${(y + 11).toFixed(1)}`,
        fill: "none",
        stroke: "rgba(122, 212, 226, 0.32)",
        "stroke-width": "1.2",
      })
    );
  } else if (terrain === "desert") {
    g.append(
      svgEl("path", {
        d: `M ${(x - 13).toFixed(1)} ${(y + 13).toFixed(1)} Q ${(x - 2).toFixed(1)} ${(y + 7).toFixed(1)} ${(x + 13).toFixed(1)} ${(y + 13).toFixed(1)}`,
        fill: "none",
        stroke: "rgba(215, 180, 120, 0.32)",
        "stroke-width": "1.2",
      })
    );
  } else if (terrain === "ruins") {
    g.append(
      svgEl("path", {
        d: `M ${(x - 10).toFixed(1)} ${(y + 15).toFixed(1)} V ${(y + 8).toFixed(1)} H ${(x - 5).toFixed(1)} V ${(y + 15).toFixed(1)} M ${(x + 4).toFixed(1)} ${(y + 15).toFixed(1)} V ${(y + 6).toFixed(1)} H ${(x + 9).toFixed(1)} V ${(y + 15).toFixed(1)}`,
        fill: "none",
        stroke: "rgba(215, 180, 120, 0.28)",
        "stroke-width": "1.1",
      })
    );
  } else if (terrain === "radioactive_zones") {
    g.append(
      svgEl("circle", {
        cx: x.toFixed(1),
        cy: y.toFixed(1),
        r: "16",
        fill: "none",
        stroke: "rgba(196, 226, 98, 0.26)",
        "stroke-dasharray": "3 3",
        "stroke-width": "1.2",
      })
    );
  }
  return g;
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
      el("p", { className: "eyebrow" }, "Gamma World · First Edition · 2471 AD"),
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
      haven: null,
      havenOpen: true,
      havenTab: "cantina",
      havenMessage: null,
      campfireOverlay: null,
      activeEvent: null,
      experienceStatus: null,
      loadedCharId: null,
      loading: false,
      busyAction: "",
      errorMessage: null,
      noticeBanner: null,
      customSectorName: "",
      confirmingEndExpedition: false,
      unsubscribeChar: null,
    };
    activeSession = state;

    const { el, clearEl, apiJson } = ctx;

    function syncAmbience() {
      if (!ctx.audio) return;
      const exp = state.expedition;
      if (!exp) {
        ctx.audio.setAmbience("clear", 2, "settlement");
        return;
      }
      const curHex = findCurrentHex(exp);
      ctx.audio.setAmbience(curHex?.terrain || "clear", exp.watch || 2, curHex?.poi || null);
    }

    async function syncCharacterFromResponse(res, fallbackCharId) {
      if (res && res.experience_status) {
        state.experienceStatus = res.experience_status;
      }
      if (res && res.haven) {
        state.haven = res.haven;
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
      syncAmbience();
    }

    async function refreshHavenQuietly(charId) {
      if (!charId) return;
      try {
        const havenData = await apiJson(`/api/expedition/${encodeURIComponent(charId)}/haven`);
        if (state.mounted && state.loadedCharId === charId) {
          state.haven = havenData;
        }
      } catch {
        // ignore background haven refresh error
      }
    }

    async function loadExpeditionForCharacter(charSheet) {
      if (!charSheet || !charSheet.id) {
        state.character = null;
        state.expedition = null;
        state.haven = null;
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
        state.haven = res.haven || null;
        state.activeEvent = state.expedition?.pending_event || null;
        state.experienceStatus = res.experience_status || null;
        state.confirmingEndExpedition = false;
        syncAmbience();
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
        if (state.expedition && !res.haven) {
          const curHex = findCurrentHex(state.expedition);
          if (curHex?.poi === "settlement") {
            await refreshHavenQuietly(payload.char_id);
          }
        }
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
          state.confirmingEndExpedition = false;
          state.customSectorName = "";
          state.campfireOverlay = null;
          state.havenMessage = null;
          state.havenOpen = true;
          state.noticeBanner = null;
          ctx.audio?.playSfx("discovery");
        }
      );
      if (state.character?.id) {
        await refreshHavenQuietly(state.character.id);
        render();
      }
    }

    async function handleTravel(targetQ, targetR) {
      const char = state.character;
      if (!char || !char.id || isExplorerFallen(char)) return;
      ctx.audio?.playSfx("step");
      await runExpeditionRequest(
        "/api/expedition/travel",
        { char_id: char.id, target_q: targetQ, target_r: targetR },
        `Marching to (${targetQ}, ${targetR})…`,
        (res) => {
          state.expedition = res.expedition || res.character?.expedition_state || state.expedition;
          state.activeEvent = res.event || state.expedition?.pending_event || null;
          state.campfireOverlay = null;
          const evType = state.activeEvent?.event_type;
          if (evType === "radiation" || evType === "poison" || evType === "ambush") {
            ctx.audio?.playSfx("hazard");
          } else if (evType === "vault_objective" || evType === "salvage" || evType === "vignette") {
            ctx.audio?.playSfx("discovery");
          }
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
          state.campfireOverlay = null;
          state.noticeBanner = null;
          const evType = state.activeEvent?.event_type;
          ctx.audio?.playSfx(
            evType === "encounter" || evType === "radiation" || evType === "poison"
              ? "hazard"
              : "discovery"
          );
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
          state.campfireOverlay = null;
          ctx.audio?.playSfx(res.ambushed ? "hazard" : "camp");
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

    async function handleCampfireMoment(mode = "reflect") {
      const char = state.character;
      if (!char || !char.id) return;
      await runExpeditionRequest(
        "/api/expedition/campfire-moment",
        { char_id: char.id, mode },
        mode === "star_chart" ? "Consulting wasteland star-chart…" : "Listening to the wasteland night…",
        (res) => {
          state.campfireOverlay = res;
          ctx.audio?.playSfx(mode === "star_chart" ? "chime" : "camp");
        }
      );
    }

    async function handleHavenAction(action, extras = {}) {
      const char = state.character;
      if (!char || !char.id) return;
      await runExpeditionRequest(
        "/api/expedition/haven-action",
        { char_id: char.id, action, ...extras },
        "Checking Haven Outpost…",
        (res) => {
          state.haven = res.haven || state.haven;
          if (res.expedition) {
            state.expedition = res.expedition;
          }
          state.havenMessage = {
            speaker: res.speaker || "Haven Outpost",
            dialogue: res.dialogue || "",
            summary: res.summary || "",
            unlockedLore: res.unlocked_lore || null,
          };
          if (res.revealed_hex || res.unlocked_lore || action === "claim_contract") {
            ctx.audio?.playSfx("victory");
          } else {
            ctx.audio?.playSfx("discovery");
          }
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
          ctx.audio?.playSfx(res.succeeded ? "discovery" : "hazard");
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
          ctx.audio?.playSfx("discovery");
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
          ctx.audio?.playSfx("victory");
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
          state.campfireOverlay = null;
          state.confirmingEndExpedition = false;
          ctx.audio?.playSfx("camp");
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
        ctx.audio?.playSfx("hazard");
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

      const isSignature = choiceId.startsWith("sig_");
      await runExpeditionRequest(
        "/api/expedition/resolve-choice",
        { char_id: char.id, choice_id: choiceId },
        isSignature ? `Channeling ${choice.signature_source || "signature talent"}…` : "Resolving field decision…",
        (res) => {
          state.expedition = res.expedition || res.character?.expedition_state || state.expedition;
          if (res.event) {
            state.activeEvent = res.event;
          } else if (choiceId === "dismiss") {
            state.activeEvent = state.activeEvent
              ? { ...state.activeEvent, resolved: true, choices: [] }
              : null;
          }
          if (res.outcome === "vault_breached") {
            ctx.audio?.playSfx("victory");
          } else if (isSignature) {
            ctx.audio?.playSfx("signature");
          } else if (String(res.outcome || "").includes("fail") || res.outcome === "vignette_twist") {
            ctx.audio?.playSfx("hazard");
          } else if (choiceId !== "dismiss") {
            ctx.audio?.playSfx("discovery");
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
          state.noticeBanner = bits.length > 0 ? { tone: "gold", text: bits.join(" · ") } : null;
        }
      );
    }

    function openExplorerDossierDialog(char) {
      const titles = Array.isArray(char.explorer_titles) ? char.explorer_titles : [];
      const phys = Array.isArray(char.physical_mutations) ? char.physical_mutations : [];
      const ment = Array.isArray(char.mental_mutations) ? char.mental_mutations : [];
      const rep = char.faction_reputation && typeof char.faction_reputation === "object"
        ? Object.entries(char.faction_reputation)
        : [];
      const loreCount = Array.isArray(char.discovered_lore) ? char.discovered_lore.length : 0;

      const body = el(
        "div",
        { className: "dossier-dialog-body" },
        el(
          "div",
          { className: "dossier-top-row" },
          char.portrait_url
            ? el("img", {
                className: "dossier-portrait",
                src: char.portrait_url,
                alt: char.name || "Explorer",
              })
            : null,
          el(
            "div",
            { className: "dossier-summary" },
            el("p", { className: "eyebrow" }, char.character_type || "Explorer"),
            el("h3", {}, char.name || "Explorer"),
            titles.length > 0
              ? el(
                  "div",
                  { className: "card-meta" },
                  ...titles.map((t) => el("span", { className: "badge badge-gold" }, t))
                )
              : el("p", { className: "muted" }, "Frontier wanderer carving a name in 2471 AD."),
            el(
              "p",
              { className: "muted" },
              `HP ${char.current_hp}/${char.max_hp} · AC ${char.armor_class} · ${char.xp ?? 0} XP · ${char.domars ?? 0} Domars · ${loreCount + 3} Lore Slates`
            )
          )
        ),
        char.backstory
          ? el(
              "div",
              { className: "dossier-block" },
              el("h4", {}, "Wasteland Backstory"),
              el("p", { className: "expedition-event-flavor" }, char.backstory)
            )
          : null,
        el(
          "div",
          { className: "dossier-block" },
          el("h4", {}, "Mutations & Defects (Active in Field Choices)"),
          phys.length === 0 && ment.length === 0
            ? el("p", { className: "muted" }, "Pure Strain Human — legacy biometric access to Ancient tech and robots.")
            : el(
                "div",
                { className: "card-meta" },
                ...[...phys, ...ment].map((m) =>
                  el(
                    "span",
                    { className: m.is_defect ? "badge badge-danger" : "badge badge-ok" },
                    `${m.name}${m.is_defect ? " (Defect)" : ""}`
                  )
                )
              )
        ),
        rep.length > 0
          ? el(
              "div",
              { className: "dossier-block" },
              el("h4", {}, "Cryptic Alliance Standing"),
              el(
                "div",
                { className: "card-meta" },
                ...rep.map(([aid, score]) =>
                  el(
                    "span",
                    { className: Number(score) >= 15 ? "badge badge-ok" : Number(score) < 0 ? "badge badge-danger" : "badge" },
                    `${aid.replace(/-/g, " ")}: ${Number(score) >= 0 ? "+" : ""}${score}`
                  )
                )
              )
            )
          : null,
        el(
          "div",
          { className: "expedition-choice-row" },
          el(
            "a",
            {
              className: "btn btn-primary btn-sm",
              href: "#world",
              onClick: () => ctx.closeDialog(),
            },
            "Open Full World & Lore Codex"
          ),
          el(
            "a",
            {
              className: "btn btn-secondary btn-sm",
              href: "#characters",
              onClick: () => ctx.closeDialog(),
            },
            "Open Character Play Sheet"
          )
        )
      );

      ctx.openDialog({
        title: `${char.name || "Explorer"} · Field Dossier`,
        subtitle: "2471 AD Wasteland Identity, Mutations, and Standing",
        content: body,
      });
    }

    function renderNoExplorerView() {
      const roster = ctx.getRoster();
      const selectNode = el(
        "select",
        {
          id: "expedition-inline-explorer-select",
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
          "Wander a living 37-hex Gamma World frontier with dynamic weather, named ruins, Mech-Land encounters, Cryptic Alliance intrigue, signature mutation choices, and a bustling Haven Outpost."
        ),
        el(
          "section",
          { className: "panel expedition-empty-panel" },
          el("h2", {}, "Select a Saved Explorer"),
          el(
            "p",
            { className: "muted" },
            roster.length > 0
              ? "Maps, weather, faction standing, discovered Data-Slates, and your Campaign Journal save directly onto your active Explorer."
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
            ),
            el("a", { className: "btn btn-secondary", href: "#world" }, "Explore 2471 World & Lore")
          )
        )
      );
    }

    function renderSurvivalStrip(char) {
      const hazards = Array.isArray(char?.active_hazards) ? char.active_hazards : [];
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
          const mutName = hazard.mutation?.name ? `: ${hazard.mutation.name}` : "";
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
          el("span", { className: "badge badge-danger" }, `${hazards.length} Active`)
        ),
        el("div", { className: "survival-hazard-list" }, ...cards)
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
          el("span", { className: "badge badge-gold" }, `${nextMilestone.toLocaleString()} XP Milestone`),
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

    function renderJournalSection(char, compact = true) {
      const entries = Array.isArray(char?.campaign_journal) ? char.campaign_journal : [];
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
                    el("span", { className: "badge badge-gold" }, `Day ${entry.day ?? 1} · ${watchTxt}`),
                    entry.terrain
                      ? el("span", { className: "badge" }, formatTerrainLabel(entry.terrain))
                      : null,
                    entry.hex_coord
                      ? el("span", { className: "muted expedition-journal-coord" }, entry.hex_coord)
                      : null
                  ),
                  entry.title ? el("h4", { className: "expedition-journal-title" }, entry.title) : null,
                  entry.flavor ? el("p", { className: "expedition-journal-flavor" }, entry.flavor) : null,
                  entry.mechanics ? el("p", { className: "expedition-journal-mech" }, entry.mechanics) : null
                );
              })
            )
      );
    }

    function renderLaunchSectorView(char) {
      const comp = getActiveCompanion(char);
      const hasSensors = companionHasFeature(comp, "sensor_targeting");
      const titles = Array.isArray(char.explorer_titles) ? char.explorer_titles : [];
      const sectorInput = el("input", {
        type: "text",
        value: state.customSectorName,
        placeholder: "Name a custom frontier sector or pick an illustrated region below…",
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
          state.loading ? state.busyAction || "Charting…" : "Chart Sector & Deploy"
        )
      );

      const sectorCards = el(
        "div",
        { className: "sector-atlas-grid" },
        ...SECTOR_PROFILES.map((sec) =>
          el(
            "button",
            {
              type: "button",
              className: "sector-atlas-card",
              disabled: state.loading,
              onClick: () => {
                state.customSectorName = sec.name;
                handleStartExpedition(sec.name);
              },
            },
            el("img", {
              className: "sector-atlas-thumb",
              src: sec.scene,
              alt: sec.name,
              loading: "lazy",
            }),
            el(
              "div",
              { className: "sector-atlas-copy" },
              el("strong", {}, sec.name),
              el("span", { className: "muted" }, sec.tagline)
            )
          )
        )
      );

      const survivalNode = renderSurvivalStrip(char);
      const xpCalloutNode = renderXpMilestoneCallout(char);

      container.append(
        buildHeroWithArt(
          el,
          "Wasteland Expedition",
          `Send ${char.name} beyond the stockade walls of 2471 AD. Discover named landmarks, automated Mech-Lands, weird Ancient relics, and Cryptic Alliance intrigues on the road to the Vault Spire.`
        )
      );

      if (state.errorMessage) {
        container.append(el("div", { className: "expedition-banner is-danger" }, state.errorMessage));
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
            el(
              "div",
              { className: "expedition-launch-hero-id" },
              char.portrait_url
                ? el("img", {
                    className: "expedition-avatar-img",
                    src: char.portrait_url,
                    alt: char.name,
                  })
                : null,
              el(
                "div",
                {},
                el("h2", {}, `Ready to Deploy: ${char.name}`),
                titles.length > 0
                  ? el("span", { className: "muted" }, titles.join(" · "))
                  : null
              )
            ),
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
                    `Escort: ${comp.name}${hasSensors ? " (+2 Scout Ring)" : ""}`
                  )
                : null
            )
          ),
          form,
          sectorCards
        )
      );

      if (xpCalloutNode) container.append(xpCalloutNode);
      if (survivalNode) container.append(survivalNode);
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
      const hasSensorRing = companionHasFeature(activeComp, "sensor_targeting");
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

      const hexByKey = new Map();
      for (const h of hexes) {
        hexByKey.set(`${h.q},${h.r}`, h);
      }

      // Sort hexes so reachable and current hexes paint last (crisp strokes on top)
      const sortedHexes = [...hexes].sort((a, b) => {
        const da = hexDistance(curQ, curR, Number(a.q), Number(a.r));
        const db = hexDistance(curQ, curR, Number(b.q), Number(b.r));
        const rank = (d) => (d === 0 ? 3 : d === 1 ? 2 : 1);
        return rank(da) - rank(db);
      });

      const adjacentHexes = [];
      const hexNodes = [];
      for (const hex of sortedHexes) {
        const q = Number(hex.q);
        const r = Number(hex.r);
        const dist = hexDistance(curQ, curR, q, r);
        const isCurrent = dist === 0;
        const isReachable = dist === 1 && !travelLocked;
        const isFog = !hex.scouted && !hex.visited;
        const { x, y } = axialToPixel(q, r);

        if (dist === 1) {
          adjacentHexes.push(hex);
        }

        const classes = ["hex-tile", `terrain-${hex.terrain || "clear"}`];
        if (isFog) classes.push("is-fog");
        if (hex.scouted) classes.push("is-scouted");
        if (hex.visited) classes.push("is-visited");
        if (hex.cleared || hex.scavenged) classes.push("is-cleared");
        if (hex.rumored) classes.push("is-rumored");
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

        const polyFill = isFog
          ? undefined
          : `url(#grad-terrain-${hex.terrain || "clear"})`;

        const gChildren = [
          svgEl("title", {}, titleText),
          svgEl("polygon", {
            className: "hex-poly",
            points: buildHexPoints(x, y, HEX_SIZE - 1.5),
            fill: polyFill,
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
          gChildren.push(buildTerrainGlyph(hex.terrain || "clear", x, y));

          if (hex.rumored && !hex.visited) {
            gChildren.push(
              svgEl("circle", {
                className: "hex-rumor-beacon",
                cx: x.toFixed(1),
                cy: y.toFixed(1),
                r: "19",
              })
            );
          }

          const poi = hex.poi ? POI_META[hex.poi] : null;
          if (poi && !isCurrent) {
            gChildren.push(
              svgEl(
                "text",
                {
                  className: `hex-poi-glyph poi-${hex.poi}${hex.cleared ? " is-cleared" : ""}`,
                  x: x.toFixed(1),
                  y: (y + 4).toFixed(1),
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
                  y: (y + 26).toFixed(1),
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
                  y: (y - 6).toFixed(1),
                  "text-anchor": "middle",
                },
                `${q},${r}`
              )
            );
          }
        }

        hexNodes.push(svgEl("g", gAttrs, ...gChildren));
      }

      // Duralloy Highway segments between scouted highway hexes
      const highwayNodes = [];
      const highway = Array.isArray(expedition.duralloy_highway)
        ? expedition.duralloy_highway
        : [];
      for (let i = 0; i < highway.length - 1; i += 1) {
        const [q1, r1] = highway[i];
        const [q2, r2] = highway[i + 1];
        const h1 = hexByKey.get(`${q1},${r1}`);
        const h2 = hexByKey.get(`${q2},${r2}`);
        if ((h1?.scouted || h1?.visited) && (h2?.scouted || h2?.visited)) {
          const p1 = axialToPixel(q1, r1);
          const p2 = axialToPixel(q2, r2);
          highwayNodes.push(
            svgEl("line", {
              className: "hex-duralloy-road",
              x1: p1.x.toFixed(1),
              y1: p1.y.toFixed(1),
              x2: p2.x.toFixed(1),
              y2: p2.y.toFixed(1),
            })
          );
        }
      }

      // Visited breadcrumb trail
      const trailNodes = [];
      const visitedPath = Array.isArray(expedition.visited_path)
        ? expedition.visited_path
        : [];
      if (visitedPath.length >= 2) {
        const pts = visitedPath
          .map(([q, r]) => {
            const p = axialToPixel(Number(q), Number(r));
            return `${p.x.toFixed(1)},${p.y.toFixed(1)}`;
          })
          .join(" ");
        trailNodes.push(
          svgEl("polyline", {
            className: "hex-visited-trail",
            points: pts,
          })
        );
      }

      // Explorer portrait marker on (curQ, curR)
      const curPos = axialToPixel(curQ, curR);
      const clipId = `explorer-hex-clip-${String(char.id || "pc").replace(/[^a-z0-9]/gi, "")}`;
      const markerChildren = [];

      if (hasSensorRing) {
        markerChildren.push(
          svgEl("circle", {
            className: "hex-sensor-sweep",
            cx: curPos.x.toFixed(1),
            cy: curPos.y.toFixed(1),
            r: "30",
          })
        );
      }

      markerChildren.push(
        svgEl("circle", {
          className: "hex-explorer-pulse",
          cx: curPos.x.toFixed(1),
          cy: curPos.y.toFixed(1),
          r: "18",
        })
      );

      if (char.portrait_url) {
        markerChildren.push(
          svgEl("circle", {
            className: "hex-explorer-badge",
            cx: curPos.x.toFixed(1),
            cy: curPos.y.toFixed(1),
            r: "15.5",
          }),
          svgEl("image", {
            href: char.portrait_url,
            x: (curPos.x - 14.5).toFixed(1),
            y: (curPos.y - 14.5).toFixed(1),
            width: "29",
            height: "29",
            preserveAspectRatio: "xMidYMid slice",
            "clip-path": `url(#${clipId})`,
          }),
          svgEl("circle", {
            cx: curPos.x.toFixed(1),
            cy: curPos.y.toFixed(1),
            r: "15",
            fill: "none",
            stroke: "#f1eadc",
            "stroke-width": "1.6",
          })
        );
      } else {
        markerChildren.push(
          svgEl("circle", {
            className: "hex-explorer-badge",
            cx: curPos.x.toFixed(1),
            cy: curPos.y.toFixed(1),
            r: "14",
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
          )
        );
      }

      if (activeComp) {
        markerChildren.push(
          svgEl(
            "g",
            { className: "hex-companion-marker" },
            svgEl("title", {}, `Companion Robot: ${activeComp.name}`),
            svgEl("circle", {
              className: "hex-companion-dot",
              cx: (curPos.x + 14).toFixed(1),
              cy: (curPos.y - 12).toFixed(1),
              r: "6",
            })
          )
        );
      }

      const defsChildren = [
        svgEl(
          "radialGradient",
          { id: "hex-radar-bg", cx: "50%", cy: "50%", r: "58%" },
          svgEl("stop", { offset: "0%", "stop-color": "#1d2d22" }),
          svgEl("stop", { offset: "100%", "stop-color": "#0b120e" })
        ),
        svgEl(
          "clipPath",
          { id: clipId },
          svgEl("circle", {
            cx: curPos.x.toFixed(1),
            cy: curPos.y.toFixed(1),
            r: "14.5",
          })
        ),
      ];

      const terrainGradients = [
        ["clear", "#61724e", "#3d4a32"],
        ["forest", "#345f40", "#1e3a27"],
        ["mountains", "#6f6b5f", "#45423b"],
        ["desert", "#967d50", "#655334"],
        ["water_areas", "#386472", "#203b45"],
        ["ruins", "#735a66", "#483841"],
        ["radioactive_zones", "#73732c", "#45471c"],
      ];
      for (const [key, topCol, botCol] of terrainGradients) {
        defsChildren.push(
          svgEl(
            "linearGradient",
            { id: `grad-terrain-${key}`, x1: "0%", y1: "0%", x2: "100%", y2: "100%" },
            svgEl("stop", { offset: "0%", "stop-color": topCol }),
            svgEl("stop", { offset: "100%", "stop-color": botCol })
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
        svgEl("defs", {}, ...defsChildren),
        svgEl("rect", {
          x: "0",
          y: "0",
          width: String(MAP_WIDTH),
          height: String(MAP_HEIGHT),
          rx: "10",
          fill: "url(#hex-radar-bg)",
        }),
        svgEl("g", { className: "hex-grid-layer" }, ...hexNodes),
        svgEl("g", { className: "hex-overlay-layer" }, ...highwayNodes, ...trailNodes),
        svgEl("g", { className: "hex-marker-layer" }, ...markerChildren)
      );

      // Quick compass march chips for adjacent hexes
      const compassChips =
        !travelLocked && adjacentHexes.length > 0
          ? el(
              "div",
              { className: "expedition-compass-bar" },
              el("span", { className: "eyebrow expedition-compass-label" }, "Adjacent Trails"),
              el(
                "div",
                { className: "expedition-compass-chips" },
                ...adjacentHexes.map((adj) => {
                  const dir = compassArrow(curQ, curR, Number(adj.q), Number(adj.r));
                  const name =
                    adj.scouted || adj.visited
                      ? adj.poi
                        ? `${POI_META[adj.poi]?.glyph || ""} ${adj.poi_label || adj.landmark_name}`
                        : adj.landmark_name || formatTerrainLabel(adj.terrain)
                      : `Uncharted (${adj.q}, ${adj.r})`;
                  return el(
                    "button",
                    {
                      type: "button",
                      className: `btn btn-chip expedition-compass-btn${adj.rumored ? " is-rumored" : ""}`,
                      disabled: state.loading,
                      title: formatHexReadout(adj, expedition),
                      onClick: () => handleTravel(Number(adj.q), Number(adj.r)),
                    },
                    `${dir} · ${name}`
                  );
                })
              )
            )
          : null;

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

      const curLandmark = curHex?.landmark_name || formatTerrainLabel(curHex?.terrain);
      return el(
        "section",
        { className: "panel expedition-map-panel" },
        el(
          "div",
          { className: "expedition-map-top" },
          el(
            "span",
            { className: "badge badge-gold" },
            `${curLandmark} (${curQ}, ${curR})`
          ),
          curHex?.poi
            ? el(
                "span",
                { className: "badge" },
                `${POI_META[curHex.poi]?.glyph || ""} ${curHex.poi_label || POI_META[curHex.poi]?.label || curHex.poi}`
              )
            : el("span", { className: "badge" }, formatTerrainLabel(curHex?.terrain)),
          fallenLocked
            ? el("span", { className: "badge badge-danger" }, "Explorer Fallen · Travel Locked")
            : encounterLocked
              ? el("span", { className: "badge badge-danger" }, "Encounter Active · Travel Locked")
              : null
        ),
        el("div", { className: "hex-map-stage" }, svgNode),
        readoutEl,
        compassChips,
        el("div", { className: "expedition-legend" }, terrainLegend, poiLegend)
      );
    }

    function renderExplorerStrip(char) {
      const safeMax = Math.max(1, Number(char.max_hp || 1));
      const safeCur = Number(char.current_hp ?? 0);
      const pct = Math.max(0, Math.min(100, Math.round((safeCur / safeMax) * 100)));
      const hpTone =
        safeCur <= 0 || pct <= 25 ? "hp-danger" : pct <= 50 ? "hp-warn" : "hp-ok";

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

      const titles = Array.isArray(char.explorer_titles) ? char.explorer_titles : [];
      const topTitle = titles.length > 0 ? titles[titles.length - 1] : null;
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
        if (companionHasFeature(comp, "sensor_targeting")) perks.push("+2 Scout Ring");
        if (companionHasFeature(comp, "medical_patch")) perks.push("2d6 Camp Heal");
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
              el("span", { className: "muted" }, char.character_type || ""),
              topTitle ? el("span", { className: "badge badge-gold" }, topTitle) : null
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
              el("span", { className: `expedition-hp-val ${hpTone}` }, `HP ${safeCur}/${safeMax}`)
            )
          ),
          el(
            "div",
            { className: "expedition-explorer-stats" },
            el("span", { className: "badge badge-gold" }, `${char.domars ?? 0} Domars`),
            el("span", { className: "badge" }, `${char.xp ?? 0} XP`),
            el("span", { className: "badge" }, `AC ${char.armor_class ?? 10}`),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary btn-sm",
                onClick: () => openExplorerDossierDialog(char),
              },
              "Dossier"
            )
          )
        ),
        xpCalloutNode,
        compStrip,
        survivalNode
      );
    }

    function renderEventCard(char, expedition) {
      const curHex = findCurrentHex(expedition);
      const ev = state.activeEvent || expedition.pending_event || null;
      const watchTxt = formatWatchLabel(expedition.watch, expedition.watch_label);
      const sceneUrl = resolveSceneUrl(ev, curHex);
      const landmarkName = ev?.landmark_name || curHex?.landmark_name || formatTerrainLabel(curHex?.terrain);
      const landmarkHook = ev?.landmark_hook || curHex?.landmark_hook || "";

      const sceneBanner = el(
        "div",
        { className: "expedition-scene-stage" },
        el("img", {
          className: "expedition-scene-img",
          src: sceneUrl,
          alt: landmarkName,
          loading: "eager",
          onError: (e) => {
            e.currentTarget.parentElement.hidden = true;
          },
        }),
        el(
          "div",
          { className: "expedition-scene-caption" },
          el(
            "div",
            { className: "expedition-scene-caption-top" },
            el("span", { className: "expedition-scene-landmark" }, landmarkName),
            el(
              "span",
              { className: "badge badge-gold" },
              `Day ${expedition.day ?? 1} · ${watchTxt}`
            )
          ),
          landmarkHook
            ? el("p", { className: "expedition-scene-hook" }, landmarkHook)
            : null
        )
      );

      if (!ev) {
        return el(
          "section",
          { className: "panel expedition-event-card" },
          sceneBanner,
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
            el(
              "div",
              { className: "card-meta" },
              count ? el("span", { className: "badge badge-danger" }, `${count} encountered`) : null,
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
          )
        );
      }

      const dialogueBlock =
        ev.dialogue
          ? el(
              "blockquote",
              { className: "expedition-dialogue-box" },
              el(
                "div",
                { className: "expedition-dialogue-head" },
                ev.emblem ? el("span", { className: "expedition-emblem-pill" }, ev.emblem) : null,
                el("strong", {}, ev.speaker || "Wasteland Voice"),
                ev.speaker_role ? el("span", { className: "muted" }, ev.speaker_role) : null
              ),
              el("p", { className: "expedition-dialogue-quote" }, `“${ev.dialogue}”`)
            )
          : null;

      const banterBlock =
        ev.companion_banter && ev.companion_banter.line
          ? el(
              "div",
              { className: "expedition-robot-comms" },
              ev.companion_banter.portrait_url
                ? el("img", {
                    className: "expedition-comms-avatar",
                    src: ev.companion_banter.portrait_url,
                    alt: ev.companion_banter.speaker || "Companion Robot",
                  })
                : null,
              el(
                "div",
                { className: "expedition-comms-body" },
                el(
                  "span",
                  { className: "expedition-comms-tag" },
                  `${ev.companion_banter.speaker || "COMPANION"} · RADIO COMMS`
                ),
                el("p", { className: "expedition-comms-line" }, `“${ev.companion_banter.line}”`)
              )
            )
          : null;

      const campfireBlock =
        ev.campfire_reflection
          ? el(
              "div",
              { className: "expedition-campfire-note" },
              el("span", { className: "eyebrow" }, "Campfire Reflection"),
              el("p", {}, ev.campfire_reflection)
            )
          : null;

      const choiceButtons = choices.map((choice) => {
        const style = String(choice.style || "secondary").toLowerCase();
        let btnClass = "btn btn-secondary";
        if (style === "primary") btnClass = "btn btn-primary";
        else if (style === "danger") btnClass = "btn btn-danger";
        else if (style === "signature") btnClass = "btn btn-signature";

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

        const btnChildren = [];
        if (style === "signature" && choice.signature_tag) {
          btnChildren.push(
            el("span", { className: "signature-choice-tag" }, `⚡ ${choice.signature_tag}`)
          );
        }
        btnChildren.push(buttonLabel);

        return el(
          "button",
          {
            type: "button",
            className: btnClass,
            disabled,
            title: buttonTitle,
            onClick: () => handleEventChoice(choice, ev),
          },
          ...btnChildren
        );
      });

      return el(
        "section",
        {
          className: `panel expedition-event-card event-type-${ev.event_type || "travel"}`,
        },
        sceneBanner,
        el(
          "div",
          { className: "expedition-event-head" },
          el("h2", {}, ev.title || "Wasteland Event"),
          el(
            "div",
            { className: "card-meta" },
            eventTerrain ? el("span", { className: "badge" }, formatTerrainLabel(eventTerrain)) : null
          )
        ),
        creatureBlock,
        dialogueBlock,
        flavorText ? el("p", { className: "expedition-event-flavor" }, flavorText) : null,
        campfireBlock,
        banterBlock,
        mechanicsText ? el("p", { className: "expedition-event-mechanics" }, mechanicsText) : null,
        choiceButtons.length > 0
          ? el("div", { className: "expedition-choice-row" }, ...choiceButtons)
          : null
      );
    }

    function renderHavenOutpostHub(char, expedition) {
      const curHex = findCurrentHex(expedition);
      if (!curHex || curHex.poi !== "settlement") return null;
      const haven = state.haven;
      if (!haven) return null;

      const tabs = [
        { id: "cantina", label: "Cantina & Rumors" },
        { id: "contracts", label: `Contracts (${(haven.contracts || []).length})` },
        { id: "market", label: `Quartermaster & Curiosities (${(haven.curiosities || []).length})` },
      ];

      let tabBody = null;
      if (state.havenTab === "cantina") {
        const rumorCost = Number(haven.rumor_cost_domars || 15);
        const rumorsLeft = Number(haven.unrevealed_rumors_available || 0);
        tabBody = el(
          "div",
          { className: "haven-tab-body" },
          el(
            "div",
            { className: "haven-rumor-bar" },
            el(
              "div",
              {},
              el("strong", {}, "Caravan Master Tilda's Sector Rumor Board"),
              el(
                "p",
                { className: "muted" },
                rumorsLeft > 0
                  ? `Pay ${rumorCost} Domars to reveal a hidden Vault, Medical Bunker, Alliance Outpost, or Ruin Cache on your hex map (${rumorsLeft} rumors left).`
                  : "All major POIs in this sector have been charted!"
              )
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary btn-sm",
                disabled: state.loading || rumorsLeft === 0 || Number(char.domars || 0) < rumorCost,
                onClick: () => handleHavenAction("hear_rumor"),
              },
              rumorsLeft > 0 ? `Buy Rumor (${rumorCost} Domars)` : "Sector Fully Rumored"
            )
          ),
          el(
            "div",
            { className: "haven-npc-grid" },
            ...(haven.npcs || []).map((npc) =>
              el(
                "article",
                { className: "haven-npc-card" },
                el(
                  "div",
                  { className: "haven-npc-head" },
                  el("span", { className: "haven-npc-glyph" }, npc.glyph || "✦"),
                  el(
                    "div",
                    {},
                    el("strong", {}, npc.name),
                    el("span", { className: "muted" }, npc.role)
                  )
                ),
                el("p", { className: "muted haven-npc-hint" }, npc.rumor_hint || ""),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    disabled: state.loading,
                    onClick: () => handleHavenAction("talk_npc", { npc_id: npc.id }),
                  },
                  `Talk to ${npc.name.split(" ")[0]}`
                )
              )
            )
          )
        );
      } else if (state.havenTab === "contracts") {
        const contracts = Array.isArray(haven.contracts) ? haven.contracts : [];
        tabBody = el(
          "div",
          { className: "haven-tab-body haven-contract-list" },
          ...contracts.map((c) => {
            const prog = Number(c.progress || 0);
            const target = Math.max(1, Number(c.target || 1));
            const pct = Math.min(100, Math.round((prog / target) * 100));
            return el(
              "article",
              { className: `haven-contract-card${c.completed ? " is-complete" : ""}` },
              el(
                "div",
                { className: "haven-contract-head" },
                el("strong", {}, c.title),
                el(
                  "span",
                  { className: c.claimed ? "badge badge-ok" : c.completed ? "badge badge-gold" : "badge" },
                  c.claimed ? "Claimed" : c.completed ? "Ready to Claim!" : `${prog}/${target}`
                )
              ),
              el("p", { className: "muted" }, `${c.patron}: ${c.description}`),
              el(
                "div",
                { className: "combat-hp-track haven-contract-track" },
                el("div", { className: "combat-hp-fill hp-ok", style: `width: ${pct}%;` })
              ),
              el(
                "div",
                { className: "haven-contract-foot" },
                el(
                  "span",
                  { className: "badge badge-gold" },
                  `Reward: +${c.reward_domars} Domars · +${c.reward_xp} XP`
                ),
                c.claimed
                  ? null
                  : c.completed
                    ? el(
                        "button",
                        {
                          type: "button",
                          className: "btn btn-primary btn-sm",
                          disabled: state.loading,
                          onClick: () => handleHavenAction("claim_contract", { contract_id: c.id }),
                        },
                        "Claim Bounty"
                      )
                    : !c.accepted
                      ? el(
                          "button",
                          {
                            type: "button",
                            className: "btn btn-secondary btn-sm",
                            disabled: state.loading,
                            onClick: () => handleHavenAction("accept_contract", { contract_id: c.id }),
                          },
                          "Accept Contract"
                        )
                      : el("span", { className: "muted" }, "In progress")
              )
            );
          })
        );
      } else {
        const curiosities = Array.isArray(haven.curiosities) ? haven.curiosities : [];
        const supplies = Array.isArray(haven.supplies) ? haven.supplies : [];
        const repair = haven.companion_repair;
        tabBody = el(
          "div",
          { className: "haven-tab-body" },
          repair
            ? el(
                "div",
                { className: "haven-rumor-bar" },
                el(
                  "div",
                  {},
                  el("strong", {}, `Doc Vex Robot Bay · ${repair.name}`),
                  el(
                    "p",
                    { className: "muted" },
                    repair.needs_repair
                      ? `Missing ${repair.missing_hp} HP and ${repair.missing_screen} Screen. Field repair costs ${repair.cost_domars} Domars.`
                      : `${repair.name} is at full chassis and screen integrity.`
                  )
                ),
                repair.needs_repair
                  ? el(
                      "button",
                      {
                        type: "button",
                        className: "btn btn-primary btn-sm",
                        disabled: state.loading || Number(char.domars || 0) < repair.cost_domars,
                        onClick: () => handleHavenAction("repair_companion"),
                      },
                      `Repair (${repair.cost_domars} Domars)`
                    )
                  : el("span", { className: "badge badge-ok" }, "100% Ready")
              )
            : null,
          el("h4", { className: "haven-subhead" }, "Old Rustjaw's Curiosity Appraiser"),
          curiosities.length === 0
            ? el(
                "p",
                { className: "muted" },
                "No pre-Collapse salvage curiosities in pack right now. Scavenge ruins to bring Rustjaw weird treasures!"
              )
            : el(
                "div",
                { className: "haven-supply-list" },
                ...curiosities.map((cur) =>
                  el(
                    "div",
                    { className: "haven-supply-row" },
                    el(
                      "div",
                      {},
                      el("strong", {}, cur.name),
                      cur.quantity > 1 ? el("span", { className: "muted" }, ` (x${cur.quantity})`) : null
                    ),
                    el(
                      "button",
                      {
                        type: "button",
                        className: "btn btn-primary btn-sm",
                        disabled: state.loading,
                        onClick: () =>
                          handleHavenAction("sell_curiosity", {
                            inventory_index: cur.inventory_index,
                          }),
                      },
                      `Sell +${cur.offer_domars} Domars`
                    )
                  )
                )
              ),
          el("h4", { className: "haven-subhead" }, "Doc Vex's Field Apothecary"),
          el(
            "div",
            { className: "haven-supply-list" },
            ...supplies.map((sup) =>
              el(
                "div",
                { className: "haven-supply-row" },
                el(
                  "div",
                  {},
                  el("strong", {}, sup.name),
                  el("p", { className: "muted" }, sup.desc)
                ),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    disabled: state.loading || Number(char.domars || 0) < Number(sup.cost_domars || 0),
                    onClick: () => handleHavenAction("buy_supply", { item_id: sup.id }),
                  },
                  `Buy (${sup.cost_domars} Domars)`
                )
              )
            )
          )
        );
      }

      return el(
        "section",
        { className: "panel haven-hub-panel" },
        el(
          "div",
          { className: "haven-hub-header" },
          el(
            "div",
            {},
            el("span", { className: "eyebrow" }, "★ Frontier Settlement Hub"),
            el("h3", {}, "Haven Outpost · Broken Spindle Market")
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              onClick: () => {
                state.havenOpen = !state.havenOpen;
                render();
              },
            },
            state.havenOpen ? "Hide Hub" : "Enter Haven Outpost"
          )
        ),
        state.havenOpen
          ? el(
              "div",
              { className: "haven-hub-content" },
              state.havenMessage
                ? el(
                    "blockquote",
                    { className: "expedition-dialogue-box is-haven" },
                    el("strong", {}, state.havenMessage.speaker),
                    el("p", { className: "expedition-dialogue-quote" }, `“${state.havenMessage.dialogue}”`),
                    state.havenMessage.summary
                      ? el("p", { className: "muted" }, state.havenMessage.summary)
                      : null
                  )
                : null,
              el(
                "div",
                { className: "subtab-bar haven-subtabs" },
                ...tabs.map((t) =>
                  el(
                    "button",
                    {
                      type: "button",
                      className: `btn ${state.havenTab === t.id ? "btn-primary" : "btn-secondary"} btn-sm`,
                      onClick: () => {
                        state.havenTab = t.id;
                        render();
                      },
                    },
                    t.label
                  )
                )
              ),
              tabBody
            )
          : null
      );
    }

    function renderCampfireOverlay() {
      const ov = state.campfireOverlay;
      if (!ov) return null;
      return el(
        "section",
        { className: "panel expedition-campfire-overlay" },
        el(
          "div",
          { className: "expedition-event-head" },
          el("h3", {}, ov.title || "Wasteland Reflection"),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-secondary btn-sm",
              onClick: () => {
                state.campfireOverlay = null;
                render();
              },
            },
            "Close"
          )
        ),
        el("p", { className: "expedition-event-flavor" }, ov.reflection || ""),
        ov.companion_banter?.line
          ? el(
              "p",
              { className: "expedition-event-mechanics" },
              `${ov.companion_banter.speaker}: “${ov.companion_banter.line}”`
            )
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
        el("a", { className: "btn btn-primary btn-sm", href: "#characters" }, "Open Medical Bay (#characters)")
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

      return el(
        "section",
        { className: "panel expedition-actions" },
        el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            disabled: scavengeDisabled,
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
            onClick: handleCamp,
          },
          "Make Camp (+1 Day)"
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary",
            disabled: state.loading || fallenLocked,
            title: "Scan the horizon and radio static for the compass bearing to the Sector Vault Spire",
            onClick: () => handleCampfireMoment("star_chart"),
          },
          "Star-Chart Bearing"
        ),
        el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary",
            disabled: state.loading || fallenLocked,
            title: "Log an in-character campfire reflection & Companion Robot chatter",
            onClick: () => handleCampfireMoment("reflect"),
          },
          "Campfire Watch"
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
      const weather = expedition.weather || null;
      const contracts = Array.isArray(expedition.contracts) ? expedition.contracts : [];
      const readyClaims = contracts.filter((c) => c.completed && !c.claimed).length;

      return el(
        "header",
        { className: "expedition-cockpit-header" },
        el(
          "div",
          { className: "expedition-cockpit-row" },
          el(
            "div",
            { className: "expedition-cockpit-title" },
            el("span", { className: "eyebrow" }, "Wasteland Expedition · 2471 AD"),
            el("h1", {}, expedition.sector_name || "Uncharted Gamma Sector")
          ),
          el(
            "div",
            { className: "expedition-cockpit-badges" },
            el("span", { className: "badge badge-gold" }, `Day ${expedition.day ?? 1} · ${watchTxt}`),
            weather
              ? el(
                  "span",
                  {
                    className: "badge expedition-weather-badge",
                    title: `${weather.atmosphere || ""} ${weather.hint || ""}`.trim(),
                  },
                  `${weather.glyph || "☀"} ${weather.label || "Clear Sky"}`
                )
              : null,
            el("span", { className: "badge" }, `Steps: ${expedition.steps_taken ?? 0}`),
            readyClaims > 0
              ? el("span", { className: "badge badge-ok" }, `★ ${readyClaims} Contract Ready at Haven!`)
              : null,
            el(
              "span",
              { className: objectiveDone ? "badge badge-ok" : "badge badge-warn" },
              objectiveDone ? "♛ Vault Breached" : "♛ Objective: Ancient Vault"
            )
          )
        ),
        weather?.atmosphere
          ? el("p", { className: "expedition-weather-line muted" }, `${weather.atmosphere} ${weather.hint || ""}`)
          : null
      );
    }

    function renderActiveCockpit(char, expedition) {
      const watchSlug = WATCH_SLUGS[Number(expedition.watch || 2)] || "morning";
      const weatherId = expedition.weather?.id || "clear_sky";
      const cockpit = el(
        "div",
        {
          className: `expedition-cockpit watch-${watchSlug} weather-${weatherId}`,
          dataset: { watch: watchSlug, weather: weatherId },
        },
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
            renderCampfireOverlay(),
            renderHavenOutpostHub(char, expedition),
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
        state.havenMessage = null;
        state.campfireOverlay = null;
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
