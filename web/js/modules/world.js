/**
 * World & Lore Atlas (2471 AD) — Interactive 1978 Gamma World Frontier Sectors,
 * Chronicle of the Ancients, 13 Cryptic Alliances Reputation Board,
 * 24 Collectible Ancient Data-Slates (CRT Glass-Slate Terminals),
 * and Living Haven Outpost Integration.
 *
 * Safe DOM rendering only (zero innerHTML, never pass null to native .append()).
 */

import {
  buildAllianceMedallion,
  buildNpcAvatar,
  clearEl,
  el,
  getActiveCompanion,
  renderSceneBanner,
  renderStatusPill,
  showToast,
} from "/web/js/ui_shared.js?v=20";
import {
  hasActiveSoloCampaign,
  renderFactionClocksPanel,
  startExplorerCampaign,
} from "/web/js/modules/campaign_ui.js?v=20";
import {
  buildNemesisSectorPill,
  renderNemesesWantedBoard,
} from "/web/js/modules/haven_siege_ui.js?v=20";

const SELECTED_SECTOR_STORAGE_KEY = "gw_selected_sector_v1";

const COG_NPC_PROFILE = {
  name: "Cog",
  role: "Robot Bay Tinker",
  portrait_url: "/assets/images/npcs/cog.webp",
  glyph: "⚙",
};

let activeWorldSession = null;

function reputationPercent(score) {
  const clamped = Math.max(-100, Math.min(100, Number(score || 0)));
  return Math.round(((clamped + 100) / 200) * 100);
}

function standingBadgeClass(standing) {
  const s = String(standing || "Neutral").toLowerCase();
  if (s === "allied" || s === "trusted" || s === "respected") return "badge badge-ok";
  if (s === "hostile" || s === "hunted") return "badge badge-danger";
  if (s === "wary") return "badge badge-warn";
  return "badge";
}

function standingAccentBorder(standing) {
  const s = String(standing || "Neutral").toLowerCase();
  if (s === "allied" || s === "trusted") return "border-color: rgba(120, 196, 148, 0.58);";
  if (s === "respected") return "border-color: rgba(215, 180, 120, 0.58);";
  if (s === "wary") return "border-color: rgba(230, 169, 92, 0.56);";
  if (s === "hostile" || s === "hunted") return "border-color: rgba(217, 117, 108, 0.65);";
  return "";
}

function standingFilterGroup(standing) {
  const s = String(standing || "Neutral").toLowerCase();
  if (s === "allied" || s === "trusted" || s === "respected") return "favorable";
  if (s === "hostile" || s === "hunted" || s === "wary") return "hostile";
  return "neutral";
}

function difficultyVariant(difficulty) {
  const d = String(difficulty || "Frontier").toLowerCase();
  if (d === "deadzone") return "danger";
  if (d === "hazardous") return "warn";
  return "ok";
}

function formatBiomeLabel(biome) {
  return String(biome || "clear")
    .replace(/_/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

function formatMemorySlug(val) {
  const txt = String(val || "").trim();
  if (!txt) return "";
  if (txt.includes(" ") && txt !== txt.toLowerCase()) return txt;
  return txt
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

function summarizeSectorCompletions(char, sector) {
  const completed = Array.isArray(char?.completed_sectors) ? char.completed_sectors : [];
  const secId = String(sector?.id || "").trim().toLowerCase();
  const secName = String(sector?.name || "").trim().toLowerCase();

  let runs = 0;
  let vaultBreached = false;
  let bestHexes = 0;

  for (const entry of completed) {
    if (!entry) continue;
    if (typeof entry === "string") {
      const needle = entry.trim().toLowerCase();
      if (needle === secId || needle === secName) {
        runs += 1;
      }
      continue;
    }
    const eId = String(entry.sector_id || entry.id || "").trim().toLowerCase();
    const eName = String(entry.sector_name || entry.name || "").trim().toLowerCase();
    if ((secId && eId === secId) || (secName && eName === secName)) {
      runs += 1;
      if (entry.objective_completed || entry.vault_breached || entry.outcome === "vault_cleared") {
        vaultBreached = true;
      }
      bestHexes = Math.max(bestHexes, Number(entry.hexes_charted || 0));
    }
  }

  const activeExp = char?.expedition_state || null;
  const activeName = String(activeExp?.sector_name || "").trim().toLowerCase();
  const activeId = String(activeExp?.sector_id || activeExp?.sector_profile_id || "").trim().toLowerCase();
  const isActive = Boolean(
    activeExp && ((secId && activeId === secId) || (secName && activeName === secName))
  );

  return { runs, vaultBreached, bestHexes, isActive };
}

function countUniqueCompletedSectors(char, sectors) {
  if (!char || !Array.isArray(sectors) || sectors.length === 0) return 0;
  let total = 0;
  for (const sector of sectors) {
    if (summarizeSectorCompletions(char, sector).runs > 0) {
      total += 1;
    }
  }
  return total;
}

function resolveInitialTab(subroute) {
  const sub = String(subroute || "").trim().toLowerCase();
  if (sub === "chronicle" || sub === "eras" || sub === "history") return "chronicle";
  if (sub === "alliances" || sub === "factions") return "alliances";
  if (sub === "slates" || sub === "lore" || sub === "codex") return "slates";
  if (sub === "nemeses" || sub === "bounties" || sub === "rivals") return "nemeses";
  return "sectors";
}

export const worldModule = {
  title: "World & Lore",

  unmount() {
    if (activeWorldSession) {
      activeWorldSession.mounted = false;
      if (typeof activeWorldSession.unsubscribeChar === "function") {
        activeWorldSession.unsubscribeChar();
      }
      activeWorldSession = null;
    }
  },

  async mount(container, ctx) {
    this.unmount();

    ctx.setAtmosphericContext?.({ location: "haven", watch: "day" });

    const state = {
      mounted: true,
      character: ctx.getActiveCharacter(),
      codex: null,
      loading: true,
      loadSeq: 0,
      error: null,
      activeTab: resolveInitialTab(ctx.subroute),
      slateFilter: "all",
      allianceFilter: "all",
      allianceSearch: "",
      worldEventsOpen: false,
      unsubscribeChar: null,
    };
    activeWorldSession = state;

    const { apiJson } = ctx;

    function prepareSectorAtHavenGate(sector) {
      try {
        sessionStorage.setItem(SELECTED_SECTOR_STORAGE_KEY, String(sector.id));
      } catch {
        // ignore storage restrictions
      }
      ctx.audio?.playSfx("panel_shift");
      showToast(`Charted ${sector.name} for Haven Gate deployment.`, "gold", 2800);
      if (typeof ctx.navigate === "function") {
        ctx.navigate("#haven/gate");
      } else {
        window.location.hash = "#haven/gate";
      }
    }

    async function loadCodex(charSheet) {
      const seq = ++state.loadSeq;
      state.character = charSheet || null;
      state.loading = true;
      state.error = null;
      render();
      try {
        const query = charSheet?.id
          ? `?char_id=${encodeURIComponent(charSheet.id)}`
          : "";
        const data = await apiJson(`/api/world/codex${query}`);
        if (!state.mounted || seq !== state.loadSeq) return;
        state.codex = data;
      } catch (err) {
        if (!state.mounted || seq !== state.loadSeq) return;
        state.error = err.message || "Could not load 2471 AD World Codex.";
      } finally {
        if (state.mounted && seq === state.loadSeq) {
          state.loading = false;
          render();
        }
      }
    }

    function renderExplorerSpotlight(char, codex) {
      if (!char || !char.id) {
        const roster = ctx.getRoster ? ctx.getRoster() : [];
        return el(
          "section",
          { className: "panel world-spotlight-panel" },
          el(
            "div",
            { className: "world-spotlight-empty" },
            el("p", { className: "eyebrow" }, "2471 AD Living Chronicle"),
            el("h2", {}, "Step Into the Gamma World"),
            el(
              "p",
              { className: "muted" },
              "Select an Active Explorer to track charted Frontier Sectors, see how all 13 Cryptic Alliances judge their bloodline, mutations, and Companion Robot, and decrypt Ancient Data-Slates uncovered across the Death Lands."
            ),
            el(
              "div",
              { className: "expedition-choice-row" },
              roster.length > 0
                ? el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-primary",
                      onClick: () => ctx.setActiveCharacter(roster[0].id),
                    },
                    `Select ${roster[0].name}`
                  )
                : el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-primary",
                      onClick: () => ctx.navigate?.("#explorer/create"),
                    },
                    "+ Roll New Explorer"
                  ),
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary",
                  onClick: () => ctx.navigate?.("#haven"),
                },
                "Enter Haven Outpost"
              )
            )
          )
        );
      }

      const titles = Array.isArray(char.explorer_titles) ? char.explorer_titles : [];
      const muts = [
        ...(char.physical_mutations || []),
        ...(char.mental_mutations || []),
      ];
      const activeComp = getActiveCompanion(char);
      const hasExp = Boolean(char.expedition_state);
      const inCampaign = Boolean(codex?.has_active_campaign ?? hasActiveSoloCampaign(char));
      const unlockedCount = codex?.unlocked_count ?? 3;
      const totalCount = codex?.total_lore_count ?? 24;
      const sectors = Array.isArray(codex?.sectors) ? codex.sectors : [];
      const chartedSectors = countUniqueCompletedSectors(char, sectors);
      const rawBio = (char.backstory || "").trim();
      const snippet = rawBio
        ? rawBio.length > 290
          ? `${rawBio.slice(0, 290).replace(/\s+\S*$/, "")}…`
          : rawBio
        : "A wasteland pioneer carving legend across the Death Lands of 2471 AD.";

      return el(
        "section",
        { className: "panel world-spotlight-panel" },
        el(
          "div",
          { className: "world-spotlight-grid" },
          char.portrait_url
            ? el("img", {
                className: "world-spotlight-portrait",
                src: char.portrait_url,
                alt: char.name || "Explorer portrait",
              })
            : null,
          el(
            "div",
            { className: "world-spotlight-copy" },
            el("p", { className: "eyebrow" }, `Active Explorer · ${char.character_type}`),
            el("h2", {}, char.name || "Explorer"),
            titles.length > 0
              ? el(
                  "div",
                  { className: "card-meta" },
                  ...titles.map((t) => el("span", { className: "badge badge-gold" }, t))
                )
              : null,
            el("p", { className: "expedition-event-flavor world-spotlight-bio" }, snippet),
            el(
              "div",
              { className: "card-meta" },
              el("span", { className: "badge badge-ok" }, `HP ${char.current_hp}/${char.max_hp}`),
              el("span", { className: "badge badge-gold" }, `${Number(char.xp ?? 0).toLocaleString()} XP`),
              el("span", { className: "badge" }, `${char.domars ?? 0} Domars`),
              el("span", { className: "badge badge-ok" }, `Sectors Charted: ${chartedSectors}/${sectors.length || 8}`),
              el("span", { className: "badge badge-barrier" }, `Data-Slates: ${unlockedCount}/${totalCount}`),
              activeComp
                ? el("span", { className: "badge badge-barrier" }, `Escort: ${activeComp.name}`)
                : null,
              ...muts.slice(0, 4).map((m) =>
                el("span", { className: m.is_defect ? "badge badge-danger" : "badge" }, m.name)
              )
            ),
            el(
              "div",
              { className: "expedition-choice-row" },
              hasExp
                ? el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-primary",
                      onClick: () => ctx.navigate?.("#wasteland"),
                    },
                    `Resume Expedition: ${char.expedition_state?.sector_name || "Active Sector"}`
                  )
                : inCampaign
                  ? el(
                      "button",
                      {
                        type: "button",
                        className: "btn btn-primary",
                        onClick: () => ctx.navigate?.("#haven/gate"),
                      },
                      "Prepare Expedition at Haven Gate"
                    )
                  : el(
                      "button",
                      {
                        type: "button",
                        className: "btn btn-primary",
                        onClick: () => ctx.navigate?.("#haven"),
                      },
                      "Open Haven Outpost"
                    ),
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary",
                  onClick: () => ctx.navigate?.("#haven"),
                },
                "Return to Haven Outpost"
              ),
              el(
                "button",
                {
                  type: "button",
                  className: "btn btn-secondary",
                  onClick: () => ctx.navigate?.("#explorer/sheet"),
                },
                "Explorer Sheet"
              )
            )
          )
        )
      );
    }

    function renderSectorsTab(codex, char) {
      const sectors = Array.isArray(codex?.sectors) ? codex.sectors : [];
      const weatherList = Array.isArray(codex?.weather_conditions) ? codex.weather_conditions : [];
      const inCampaign = Boolean(
        char && (codex?.has_active_campaign ?? hasActiveSoloCampaign(char))
      );
      const worldEvents = Array.isArray(codex?.frontier_memory?.world_events)
        ? codex.frontier_memory.world_events
        : Array.isArray(codex?.world_events)
          ? codex.world_events
          : [];
      const chartedCount = countUniqueCompletedSectors(char, sectors);

      const sectorCards = sectors.map((sector) => {
        const comp = summarizeSectorCompletions(char, sector);
        const mem = inCampaign && sector.memory && typeof sector.memory === "object" ? sector.memory : null;
        const radRange = Array.isArray(sector.rad_range) && sector.rad_range.length >= 2
          ? `Rad ${sector.rad_range[0]}–${sector.rad_range[1]}`
          : "Rad 6–10";

        let statusPill;
        if (comp.isActive) {
          statusPill = renderStatusPill("● Active Expedition", "pulse");
        } else if (comp.vaultBreached) {
          statusPill = renderStatusPill(
            comp.runs > 1 ? `★ Vault Breached (${comp.runs}×)` : "★ Vault Breached",
            "gold"
          );
        } else if (comp.runs > 0) {
          statusPill = renderStatusPill(
            comp.bestHexes > 0 ? `✓ Charted (${comp.bestHexes} hexes)` : "✓ Charted",
            "ok"
          );
        } else {
          statusPill = renderStatusPill("Uncharted Frontier", "muted");
        }

        const spineStatus = codex?.spine_status || null;
        const spineFragments = Array.isArray(spineStatus?.signal_fragments)
          ? spineStatus.signal_fragments
          : [];
        const isEndless = Boolean(spineStatus?.is_endless);
        const finaleSectorId = spineStatus?.finale_sector_id
          ? String(spineStatus.finale_sector_id).trim().toLowerCase()
          : "";
        const sectorIdNorm = String(sector.id || "").trim().toLowerCase();
        const isFinaleSector = Boolean(
          inCampaign &&
            spineStatus &&
            !isEndless &&
            spineStatus.omega_clearance &&
            !spineStatus.finale_completed &&
            (finaleSectorId
              ? sectorIdNorm === finaleSectorId
              : Boolean(sector.is_finale_sector))
        );
        const signalRecovered = Boolean(
          inCampaign &&
            !isEndless &&
            (sector.signal_fragment_recovered ||
              spineFragments.some(
                (f) =>
                  f &&
                  String(f.sector_id || "").trim().toLowerCase() === sectorIdNorm
              ))
        );

        const memoryPills = [];
        if (isFinaleSector) {
          memoryPills.push(
            el("span", { className: "badge badge-gold sector-finale-badge" }, "★ ACT IV FINALE")
          );
        }
        const sectorNemesisPill =
          inCampaign && sector.nemesis ? buildNemesisSectorPill(sector.nemesis) : null;
        if (sectorNemesisPill) {
          memoryPills.push(sectorNemesisPill);
        }
        if (signalRecovered) {
          memoryPills.push(
            el("span", { className: "badge badge-ok" }, "Signal Recovered ✓")
          );
        }
        if (mem) {
          const deployed = Math.max(0, Number(mem.times_deployed ?? 0));
          if (deployed > 0) {
            memoryPills.push(el("span", { className: "badge" }, `Deployed ${deployed}x`));
          }
          if (mem.vault_cleared) {
            memoryPills.push(el("span", { className: "badge badge-gold" }, "Vault Cleared"));
          }
          if (mem.boon_unlocked && mem.sector_boon?.name) {
            memoryPills.push(
              el(
                "span",
                {
                  className: "badge badge-barrier",
                  title: mem.sector_boon.summary || "",
                },
                `Boon: ${mem.sector_boon.name}`
              )
            );
          }
          if (mem.controlling_faction) {
            memoryPills.push(
              el(
                "span",
                { className: "badge badge-warn" },
                `Faction: ${formatMemorySlug(mem.controlling_faction)}`
              )
            );
          }
          if (mem.threat_level) {
            const threatLow = String(mem.threat_level).toLowerCase();
            const threatCls =
              threatLow === "high" || threatLow === "critical" || threatLow === "severe"
                ? "badge badge-danger"
                : threatLow === "elevated" || threatLow === "moderate"
                  ? "badge badge-warn"
                  : "badge";
            memoryPills.push(
              el("span", { className: threatCls }, `Threat: ${formatMemorySlug(mem.threat_level)}`)
            );
          }
          if (Array.isArray(mem.remembered_landmarks) && mem.remembered_landmarks.length > 0) {
            const lmCount = mem.remembered_landmarks.length;
            memoryPills.push(
              el(
                "span",
                { className: "badge badge-ok" },
                `${lmCount} Landmark${lmCount === 1 ? "" : "s"}`
              )
            );
          }
        }

        const cardBorderStyle = comp.isActive
          ? "border-color: var(--gold); box-shadow: 0 0 18px rgba(215, 180, 120, 0.2);"
          : isFinaleSector
            ? "border-color: rgba(215, 180, 120, 0.72); box-shadow: 0 0 16px rgba(215, 180, 120, 0.16);"
            : comp.vaultBreached
              ? "border-color: rgba(215, 180, 120, 0.62);"
              : comp.runs > 0
                ? "border-color: rgba(120, 196, 148, 0.45);"
                : "";

        return el(
          "article",
          {
            className: "sector-atlas-card",
            style: `cursor: default; ${cardBorderStyle}`,
          },
          sector.scene_image
            ? el("img", {
                className: "sector-atlas-thumb",
                src: sector.scene_image,
                alt: sector.name,
                loading: "lazy",
              })
            : null,
          el(
            "div",
            { className: "sector-atlas-copy", style: "flex: 1 1 auto; gap: 8px; padding: 12px 14px;" },
            el(
              "div",
              { className: "card-meta", style: "justify-content: space-between; align-items: center;" },
              renderStatusPill(sector.difficulty || "Frontier", difficultyVariant(sector.difficulty)),
              statusPill
            ),
            el("strong", { style: "font-size: 1.05rem;" }, sector.name),
            el("p", { className: "expedition-event-flavor", style: "font-size: 0.88rem;" }, sector.tagline || ""),
            sector.vibe
              ? el("p", { className: "muted", style: "margin: 0; font-size: 0.8rem;" }, sector.vibe)
              : null,
            memoryPills.length > 0
              ? el("div", { className: "sector-memory-pills" }, ...memoryPills)
              : null,
            el(
              "div",
              { className: "card-meta", style: "margin-top: auto; padding-top: 6px;" },
              el("span", { className: "badge" }, formatBiomeLabel(sector.primary_biome)),
              el("span", { className: "badge badge-warn" }, radRange)
            ),
            el(
              "div",
              { className: "expedition-choice-row", style: "margin-top: 4px;" },
              comp.isActive
                ? el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-primary btn-sm",
                      style: "width: 100%;",
                      onClick: () => ctx.navigate?.("#wasteland"),
                    },
                    "Resume Active Expedition"
                  )
                : el(
                    "button",
                    {
                      type: "button",
                      className: "btn btn-primary btn-sm",
                      style: "width: 100%;",
                      onClick: () => prepareSectorAtHavenGate(sector),
                    },
                    "Prepare Expedition at Haven Gate"
                  )
            )
          )
        );
      });

      const weatherPanel =
        weatherList.length > 0
          ? el(
              "section",
              { className: "panel" },
              el("p", { className: "eyebrow" }, "Atmospheric Telemetry · 2471 AD"),
              el("h3", { style: "margin-top: 0;" }, "Wasteland Weather Conditions"),
              el(
                "div",
                { className: "haven-npc-grid" },
                ...weatherList.map((w) =>
                  el(
                    "article",
                    { className: "haven-npc-card" },
                    el(
                      "div",
                      { className: "haven-npc-head" },
                      el("span", { className: "haven-npc-glyph" }, w.glyph || "☀"),
                      el("strong", {}, w.label)
                    ),
                    el("p", { className: "muted haven-npc-hint" }, w.atmosphere || ""),
                    w.hint
                      ? el("p", { style: "margin: 0; font-size: 0.78rem; color: var(--gold);" }, w.hint)
                      : null
                  )
                )
              )
            )
          : null;

      const worldEventsDrawer =
        inCampaign && worldEvents.length > 0
          ? el(
              "details",
              {
                className: "panel char-log-drawer world-events-drawer",
                id: "frontier-world-events-drawer",
                open: Boolean(state.worldEventsOpen),
              },
              el(
                "summary",
                { className: "haven-upgrades-summary" },
                el(
                  "span",
                  { className: "haven-upgrades-summary-main" },
                  el("strong", { className: "haven-upgrades-title" }, "Frontier World Events"),
                  renderStatusPill(`${worldEvents.length} Logged`, "gold")
                )
              ),
              el(
                "ul",
                { className: "world-events-list" },
                ...worldEvents.map((ev) =>
                  el(
                    "li",
                    { className: "world-event-item" },
                    el(
                      "div",
                      { className: "card-meta" },
                      ev.day !== undefined && ev.day !== null
                        ? el("span", { className: "badge badge-gold" }, `Day ${ev.day}`)
                        : null,
                      el("strong", {}, ev.headline || "Frontier Event")
                    ),
                    ev.detail ? el("p", { className: "muted" }, ev.detail) : null
                  )
                )
              )
            )
          : null;
      if (worldEventsDrawer) {
        worldEventsDrawer.addEventListener("toggle", () => {
          state.worldEventsOpen = Boolean(worldEventsDrawer.open);
        });
      }

      return el(
        "div",
        { className: "world-tab-stack" },
        worldEventsDrawer,
        el(
          "section",
          { className: "panel" },
          el(
            "div",
            { className: "haven-hub-header" },
            el(
              "div",
              {},
              el("p", { className: "eyebrow", style: "margin: 0;" }, "Cartographic Survey · Beyond Haven Outpost"),
              el("h2", { style: "margin: 2px 0 4px;" }, "8 Frontier Wasteland Sectors"),
              el(
                "p",
                { className: "muted", style: "margin: 0; font-size: 0.88rem;" },
                "Choose any frontier zone to pre-chart your route and step straight to Haven Gate for outfitting and deployment."
              )
            ),
            el(
              "div",
              { className: "card-meta" },
              renderStatusPill(
                `${chartedCount} of ${sectors.length} Charted`,
                chartedCount > 0 ? "ok" : "default"
              )
            )
          ),
          el("div", { className: "sector-atlas-grid" }, ...sectorCards)
        ),
        weatherPanel
      );
    }

    function renderChronicleTab(codex) {
      const eras = Array.isArray(codex?.eras) ? codex.eras : [];
      const npcs = Array.isArray(codex?.haven_npcs) ? codex.haven_npcs : [];
      return el(
        "div",
        { className: "world-tab-stack" },
        el(
          "div",
          { className: "world-era-grid" },
          ...eras.map((era, idx) =>
            el(
              "article",
              { className: "panel world-era-card" },
              era.scene_image
                ? el("img", {
                    className: "world-era-img",
                    src: era.scene_image,
                    alt: era.title,
                    loading: "lazy",
                  })
                : null,
              el(
                "div",
                { className: "world-era-body" },
                el("span", { className: "badge badge-gold" }, `${idx + 1}. ${era.era}`),
                el("h3", {}, era.title),
                el("p", { className: "expedition-event-flavor" }, era.summary)
              )
            )
          )
        ),
        npcs.length > 0
          ? el(
              "section",
              { className: "panel" },
              el(
                "div",
                { className: "haven-hub-header", style: "margin-bottom: 12px;" },
                el(
                  "div",
                  {},
                  el("p", { className: "eyebrow", style: "margin: 0;" }, "Frontier Sanctuary"),
                  el("h3", { style: "margin: 2px 0 0;" }, "Notable Figures of Haven Outpost")
                ),
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    onClick: () => ctx.navigate?.("#haven/cantina"),
                  },
                  "Visit Haven Cantina"
                )
              ),
              el(
                "div",
                { className: "haven-npc-grid" },
                ...npcs.map((npc) =>
                  el(
                    "article",
                    { className: "haven-npc-portrait-card" },
                    el(
                      "div",
                      { className: "haven-npc-head" },
                      npc.short_id === "doc_vex"
                        ? el(
                            "div",
                            { className: "haven-npc-avatar-pair", "aria-label": "Doc Vex and Cog" },
                            buildNpcAvatar(npc, "haven-npc-avatar"),
                            buildNpcAvatar(COG_NPC_PROFILE, "haven-npc-avatar haven-npc-avatar-cohost")
                          )
                        : buildNpcAvatar(npc, "haven-npc-avatar"),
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
                        style: "margin-top: auto;",
                        onClick: () => {
                          ctx.audio?.playSfx("panel_shift");
                          ctx.navigate?.("#haven/cantina");
                        },
                      },
                      `Speak with ${String(npc.name || "NPC").split(" ")[0]} in Haven`
                    )
                  )
                )
              )
            )
          : null
      );
    }

    function renderAlliancesTab(codex, char) {
      const allAlliances = Array.isArray(codex?.alliances) ? codex.alliances : [];
      const inCampaign = Boolean(
        char && (codex?.has_active_campaign ?? hasActiveSoloCampaign(char))
      );
      const cardsHost = el("div", { className: "world-alliance-grid" });
      const emptyNotice = el(
        "section",
        { className: "panel", hidden: true },
        el("p", { className: "muted" }, "No Cryptic Alliances match that filter.")
      );

      let campaignNotice = null;
      if (char && !inCampaign) {
        const startWorldBtn = el(
          "button",
          {
            type: "button",
            id: "world-start-campaign-btn",
            className: "btn btn-primary btn-sm",
          },
          "Start Campaign"
        );
        startWorldBtn.addEventListener("click", async () => {
          if (startWorldBtn.disabled) return;
          startWorldBtn.disabled = true;
          startWorldBtn.textContent = "Starting…";
          try {
            const res = await startExplorerCampaign(ctx, char.id);
            if (!res && state.mounted) {
              await loadCodex(ctx.getActiveCharacter?.() || char);
            }
          } catch {
            if (state.mounted) {
              startWorldBtn.disabled = false;
              startWorldBtn.textContent = "Start Campaign";
            }
          }
        });

        campaignNotice = el(
          "section",
          { className: "campaign-notice-banner", role: "status" },
          el(
            "div",
            { className: "campaign-notice-copy" },
            el("strong", {}, "Cryptic Alliance standings are campaign-scoped"),
            el(
              "p",
              { className: "muted" },
              `Reputation meters and faction clocks only exist inside an active solo campaign. Showing canonical 1978 species & trait compatibility for ${char.name || "your explorer"}.`
            )
          ),
          startWorldBtn
        );
      }

      function paintAllianceCards() {
        clearEl(cardsHost);
        const q = state.allianceSearch.trim().toLowerCase();
        const filtered = allAlliances.filter((a) => {
          if (
            inCampaign &&
            state.allianceFilter !== "all" &&
            standingFilterGroup(a.standing) !== state.allianceFilter
          ) {
            return false;
          }
          if (!q) return true;
          const hay = `${a.name || ""} ${(a.aliases || []).join(" ")} ${a.summary || ""} ${a.secret_sign || ""} ${a.headquarters_or_locations || ""}`.toLowerCase();
          return hay.includes(q);
        });

        for (const a of filtered) {
          const allianceInCampaign = Boolean(
            inCampaign &&
              a.in_campaign &&
              a.reputation !== null &&
              a.reputation !== undefined
          );
          const pct = allianceInCampaign ? reputationPercent(a.reputation) : 0;
          const reasons = Array.isArray(a.explorer_verdict) ? a.explorer_verdict : [];
          const repNum = allianceInCampaign ? Number(a.reputation) : null;
          const reactNum = Number(a.reaction_mod || 0);

          cardsHost.append(
            el(
              "article",
              {
                className: "panel world-alliance-card",
                style: allianceInCampaign ? standingAccentBorder(a.standing) : "",
              },
              el(
                "div",
                { className: "world-alliance-head" },
                buildAllianceMedallion(a, {
                  className: "world-alliance-emblem",
                  fallbackGlyph: a.emblem || "⚑",
                }),
                el(
                  "div",
                  { className: "world-alliance-title" },
                  el("h3", {}, a.name),
                  a.aliases?.length
                    ? el("span", { className: "muted" }, `Also known as: ${a.aliases.join(", ")}`)
                    : null
                ),
                allianceInCampaign
                  ? el(
                      "span",
                      { className: standingBadgeClass(a.standing) },
                      `${a.standing} (${repNum >= 0 ? "+" : ""}${repNum})`
                    )
                  : el("span", { className: "badge badge-muted" }, "No Campaign")
              ),
              el("p", { className: "expedition-event-flavor" }, a.summary || ""),
              el(
                "div",
                { className: "world-alliance-meta" },
                el("p", {}, el("strong", {}, "Goals: "), a.goals || ""),
                el("p", {}, el("strong", {}, "Secret Sign: "), a.secret_sign || "None specified."),
                el("p", {}, el("strong", {}, "Territory: "), a.headquarters_or_locations || "")
              ),
              el(
                "div",
                { className: "world-rep-box" },
                el(
                  "div",
                  { className: "world-rep-head" },
                  el(
                    "span",
                    { className: "eyebrow" },
                    char ? `How They View ${char.name}` : "1978 Standing"
                  ),
                  el(
                    "span",
                    { className: reactNum < 0 ? "badge badge-danger" : reactNum > 0 ? "badge badge-ok" : "badge badge-gold" },
                    `Parley Reaction: ${reactNum >= 0 ? "+" : ""}${reactNum}`
                  )
                ),
                allianceInCampaign
                  ? el(
                      "div",
                      { className: "combat-hp-track world-rep-track" },
                      el("div", {
                        className: `combat-hp-fill ${repNum < 0 ? "hp-danger" : "hp-ok"}`,
                        style: `width: ${pct}%;`,
                      })
                    )
                  : el(
                      "p",
                      { className: "muted campaign-no-meter-note" },
                      "No active campaign — start a campaign to track reputation and faction clocks."
                    ),
                reasons.length > 0
                  ? el("ul", { className: "world-verdict-list" }, ...reasons.map((r) => el("li", {}, r)))
                  : null
              )
            )
          );
        }

        cardsHost.hidden = filtered.length === 0;
        emptyNotice.hidden = filtered.length > 0;
      }

      const searchInput = el("input", {
        type: "search",
        placeholder: "Filter alliance, secret sign, or territory…",
        value: state.allianceSearch,
        autocomplete: "off",
        onInput: (ev) => {
          state.allianceSearch = ev.currentTarget.value;
          paintAllianceCards();
        },
      });

      const filterButtons = inCampaign
        ? [
            { id: "all", label: `All (${allAlliances.length})` },
            {
              id: "favorable",
              label: `Favorable (${allAlliances.filter((a) => standingFilterGroup(a.standing) === "favorable").length})`,
            },
            {
              id: "neutral",
              label: `Neutral (${allAlliances.filter((a) => standingFilterGroup(a.standing) === "neutral").length})`,
            },
            {
              id: "hostile",
              label: `Wary / Hostile (${allAlliances.filter((a) => standingFilterGroup(a.standing) === "hostile").length})`,
            },
          ].map((f) =>
            el(
              "button",
              {
                type: "button",
                className: `btn ${state.allianceFilter === f.id ? "btn-primary" : "btn-secondary"} btn-sm`,
                onClick: () => {
                  state.allianceFilter = f.id;
                  render();
                },
              },
              f.label
            )
          )
        : [
            el(
              "span",
              { className: "badge badge-muted" },
              `All (${allAlliances.length})`
            ),
          ];

      const filterBar = el(
        "div",
        { className: "panel", style: "padding: 12px 14px;" },
        el(
          "div",
          { className: "haven-hub-header" },
          el(
            "div",
            { className: "subtab-bar", style: "margin: 0;" },
            ...filterButtons
          ),
          el("div", { style: "min-width: 220px; flex: 0 1 280px;" }, searchInput)
        ),
        el(
          "p",
          { className: "muted", style: "margin: 8px 0 0; font-size: 0.8rem;" },
          inCampaign
            ? "Standing shifts your 1978 Reaction Modifier when encountering Wasteland envoys, patrols, and faction checkpoints on expeditions."
            : "Showing canonical 1978 compatibility reasons. Start a solo campaign to track live faction standings."
        )
      );

      const factionClocks = Array.isArray(codex?.faction_clocks) ? codex.faction_clocks : [];
      const activeExp = char?.expedition_state || null;
      const atHaven =
        !activeExp ||
        (Number(activeExp.current_q ?? 0) === 0 && Number(activeExp.current_r ?? 0) === 0);
      const clocksPanel =
        inCampaign && factionClocks.length > 0
          ? renderFactionClocksPanel({
              character: char,
              clocks: factionClocks,
              ctx,
              atHaven,
              expectedRevision: char?.solo_campaign?.campaign_revision ?? null,
              onChanged: async (res) => {
                if (state.mounted && !state.loading) {
                  await loadCodex(res?.character || ctx.getActiveCharacter?.() || char);
                }
              },
            })
          : null;

      paintAllianceCards();

      return el(
        "div",
        { className: "world-tab-stack" },
        campaignNotice,
        clocksPanel,
        filterBar,
        cardsHost,
        emptyNotice
      );
    }

    function renderSlatesTab(codex) {
      const allSlates = Array.isArray(codex?.lore_slates) ? codex.lore_slates : [];
      const unlockedTotal = codex?.unlocked_count ?? allSlates.filter((s) => s.unlocked).length;
      const filtered = allSlates.filter((s) => {
        if (state.slateFilter === "unlocked") return s.unlocked;
        if (state.slateFilter === "locked") return !s.unlocked;
        return true;
      });

      return el(
        "div",
        { className: "world-tab-stack" },
        el(
          "div",
          { className: "subtab-bar" },
          ...[
            { id: "all", label: `All Data-Slates (${allSlates.length})` },
            { id: "unlocked", label: `Decrypted (${unlockedTotal})` },
            {
              id: "locked",
              label: `Encrypted Signals (${Math.max(0, allSlates.length - unlockedTotal)})`,
            },
          ].map((f) =>
            el(
              "button",
              {
                type: "button",
                className: `btn ${state.slateFilter === f.id ? "btn-primary" : "btn-secondary"} btn-sm`,
                onClick: () => {
                  state.slateFilter = f.id;
                  render();
                },
              },
              f.label
            )
          )
        ),
        el(
          "div",
          { className: "world-slate-grid" },
          ...filtered.map((slate) =>
            slate.unlocked
              ? el(
                  "article",
                  { className: "panel world-slate-card is-unlocked crt-terminal" },
                  el(
                    "div",
                    { className: "world-slate-head" },
                    el(
                      "span",
                      {
                        className: "badge badge-ok",
                        style: "font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;",
                      },
                      `● ${slate.code}`
                    ),
                    el(
                      "span",
                      {
                        className: "muted",
                        style: "font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.72rem;",
                      },
                      `${slate.era}${slate.category ? ` · ${slate.category}` : ""}`
                    )
                  ),
                  el("h3", { style: "color: #d9f7e3;" }, slate.title),
                  el(
                    "p",
                    {
                      className: "world-slate-excerpt",
                      style: "color: #c8ebd4;",
                    },
                    slate.excerpt || ""
                  )
                )
              : el(
                  "article",
                  { className: "panel world-slate-card is-locked" },
                  el(
                    "div",
                    { className: "world-slate-head" },
                    el(
                      "span",
                      {
                        className: "badge",
                        style: "font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;",
                      },
                      `◌ ${slate.code}`
                    ),
                    el("span", { className: "muted" }, slate.era)
                  ),
                  el("h3", {}, "Encrypted Ancient Signal"),
                  el(
                    "p",
                    { className: "muted world-slate-hint" },
                    `Field Lead: ${slate.hint || "Explore wasteland ruins and Ancient vaults to recover this archive."}`
                  )
                )
          )
        )
      );
    }

    function renderNemesesTab(codex, char) {
      const inCampaign = Boolean(
        char && (codex?.has_active_campaign ?? hasActiveSoloCampaign(char))
      );
      const nemesesList = Array.isArray(codex?.nemeses) ? codex.nemeses : [];
      if (!inCampaign || nemesesList.length === 0) {
        return el(
          "section",
          { className: "panel" },
          el("p", { className: "eyebrow" }, "Broken Spindle Bounty Ledger"),
          el("h3", { style: "margin-top: 0;" }, "Rival Scavenger Crews & Wasteland Nemeses"),
          el(
            "p",
            { className: "muted" },
            "Start a solo campaign at Haven Outpost to track the three recurring named rival scavenger crews patrolling the frontier, their battle scars, grudges, and live bounties."
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary btn-sm",
              onClick: () => ctx.navigate?.("#haven"),
            },
            "Go to Haven Outpost"
          )
        );
      }
      const board = renderNemesesWantedBoard({
        nemeses: nemesesList,
        character: char,
        ctx,
        compact: false,
      });
      return el("div", { className: "world-tab-stack" }, board);
    }

    function render() {
      if (!state.mounted) return;
      clearEl(container);

      const char = state.character;
      const hasExp = Boolean(char?.expedition_state);
      const inCampaign = Boolean(
        char && (state.codex?.has_active_campaign ?? hasActiveSoloCampaign(char))
      );
      const sectors = Array.isArray(state.codex?.sectors) ? state.codex.sectors : [];
      const unlockedCount = state.codex?.unlocked_count ?? 0;
      const totalLore = state.codex?.total_lore_count ?? 24;
      const chartedCount = countUniqueCompletedSectors(char, sectors);

      const bannerBadges = [
        renderStatusPill(`Year ${state.codex?.year || 2471} AD`, "gold"),
        renderStatusPill(`${sectors.length || 8} Frontier Sectors`, "ok"),
        renderStatusPill("13 Cryptic Alliances", "default"),
        renderStatusPill(`Data-Slates ${unlockedCount}/${totalLore}`, "barrier"),
      ];
      if (char && chartedCount > 0) {
        bannerBadges.push(renderStatusPill(`${chartedCount} Charted`, "gold"));
      }

      const bannerActions = hasExp
        ? [
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary btn-sm",
                onClick: () => ctx.navigate?.("#wasteland"),
              },
              "Resume Expedition"
            ),
            el(
              "button",
              {
                type: "button",
                className: "btn btn-secondary btn-sm",
                onClick: () => ctx.navigate?.("#haven"),
              },
              "Haven Outpost"
            ),
          ]
        : [
            el(
              "button",
              {
                type: "button",
                className: "btn btn-primary btn-sm",
                onClick: () => ctx.navigate?.("#haven"),
              },
              "Return to Haven Outpost"
            ),
            inCampaign
              ? el(
                  "button",
                  {
                    type: "button",
                    className: "btn btn-secondary btn-sm",
                    onClick: () => ctx.navigate?.("#haven/gate"),
                  },
                  "Haven Gate"
                )
              : null,
          ].filter(Boolean);

      container.append(
        renderSceneBanner({
          imageUrl: state.codex?.hero_image || "/assets/images/scenes/world-atlas-hero.webp",
          eyebrow: "Gamma World · 2471 AD Frontier Atlas & Codex",
          title: "The Wasteland Atlas & Lore Codex",
          subtitle:
            "Survey the 8 Frontier Sectors around Haven Outpost, trace the April 17 Apocalypse, track all 13 Cryptic Alliances, and decrypt Pre-Collapse Data-Slates.",
          badges: bannerBadges,
          actions: bannerActions,
          tone: "haven",
        })
      );

      if (state.error) {
        container.append(el("div", { className: "expedition-banner is-danger" }, state.error));
      }

      if (state.loading && !state.codex) {
        container.append(
          el("section", { className: "panel" }, el("p", { className: "muted" }, "Decrypting 2471 AD archives…"))
        );
        return;
      }

      container.append(renderExplorerSpotlight(state.character, state.codex));

      const nemesesList = Array.isArray(state.codex?.nemeses) ? state.codex.nemeses : [];
      const claimedNemCount = nemesesList.filter(
        (n) => String(n?.status || "").toLowerCase() === "defeated"
      ).length;
      const nemesesTabLabel =
        inCampaign && nemesesList.length > 0
          ? `Rival Crews & Bounties (${claimedNemCount}/${nemesesList.length})`
          : "Rival Crews & Bounties";

      const tabs = [
        { id: "sectors", label: `Frontier Sectors (${sectors.length || 8})` },
        { id: "chronicle", label: "Chronicle of 2471 AD" },
        { id: "alliances", label: "13 Cryptic Alliances & Standing" },
        { id: "slates", label: `Ancient Data-Slates (${unlockedCount}/${totalLore})` },
        { id: "nemeses", label: nemesesTabLabel },
      ];

      container.append(
        el(
          "div",
          { className: "subtab-bar world-main-tabs", role: "tablist" },
          ...tabs.map((t) =>
            el(
              "button",
              {
                type: "button",
                role: "tab",
                "aria-selected": String(state.activeTab === t.id),
                className: `btn ${state.activeTab === t.id ? "btn-primary" : "btn-secondary"}`,
                onClick: () => {
                  state.activeTab = t.id;
                  ctx.audio?.playSfx("panel_shift");
                  render();
                },
              },
              t.label
            )
          )
        )
      );

      if (state.activeTab === "sectors") {
        container.append(renderSectorsTab(state.codex, state.character));
      } else if (state.activeTab === "chronicle") {
        container.append(renderChronicleTab(state.codex));
      } else if (state.activeTab === "alliances") {
        container.append(renderAlliancesTab(state.codex, state.character));
      } else if (state.activeTab === "nemeses") {
        container.append(renderNemesesTab(state.codex, state.character));
      } else {
        container.append(renderSlatesTab(state.codex));
      }
    }

    state.unsubscribeChar = ctx.onActiveCharacterChange((nextChar) => {
      if (!state.mounted) return;
      loadCodex(nextChar);
    });

    await loadCodex(state.character);
  },
};
