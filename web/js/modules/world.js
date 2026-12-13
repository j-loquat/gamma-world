/**
 * World & Lore Atlas (2471 AD) — Interactive 1978 Gamma World Chronicle,
 * 13 Cryptic Alliances Reputation Board, 24 Collectible Ancient Data-Slates,
 * and Explorer Story Spotlight.
 *
 * Safe DOM rendering only (zero innerHTML, never pass null to native .append()).
 */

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

    const state = {
      mounted: true,
      character: ctx.getActiveCharacter(),
      codex: null,
      loading: true,
      error: null,
      activeTab: "chronicle",
      slateFilter: "all",
      unsubscribeChar: null,
    };
    activeWorldSession = state;

    const { el, clearEl, apiJson } = ctx;

    async function loadCodex(charSheet) {
      state.character = charSheet || null;
      state.loading = true;
      state.error = null;
      render();
      try {
        const query = charSheet?.id
          ? `?char_id=${encodeURIComponent(charSheet.id)}`
          : "";
        const data = await apiJson(`/api/world/codex${query}`);
        if (!state.mounted) return;
        state.codex = data;
      } catch (err) {
        if (!state.mounted) return;
        state.error = err.message || "Could not load 2471 AD World Codex.";
      } finally {
        if (state.mounted) {
          state.loading = false;
          render();
        }
      }
    }

    function renderExplorerSpotlight(char, codex) {
      if (!char || !char.id) {
        const roster = ctx.getRoster();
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
              "Select an Active Explorer in the top bar to see how all 13 Cryptic Alliances judge their bloodline, mutations, Ancient gear, and Companion Robot — and track every Data-Slate uncovered in the wastes."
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
                : null,
              el("a", { className: "btn btn-secondary", href: "#expedition" }, "Open Wasteland Expedition"),
              el("a", { className: "btn btn-secondary", href: "#characters" }, "Open Character Roster")
            )
          )
        );
      }

      const titles = Array.isArray(char.explorer_titles) ? char.explorer_titles : [];
      const muts = [
        ...(char.physical_mutations || []),
        ...(char.mental_mutations || []),
      ];
      const activeComp = (char.companions || []).find(
        (c) => c && String(c.status || "active").toLowerCase() === "active" && Number(c.current_hp ?? c.hp ?? 0) > 0
      );
      const hasExp = Boolean(char.expedition_state);
      const unlockedCount = codex?.unlocked_count ?? 3;
      const totalCount = codex?.total_lore_count ?? 24;
      const rawBio = (char.backstory || "").trim();
      const snippet = rawBio
        ? rawBio.length > 320
          ? `${rawBio.slice(0, 320).replace(/\s+\S*$/, "")}…`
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
              el("span", { className: "badge badge-gold" }, `${char.xp ?? 0} XP`),
              el("span", { className: "badge" }, `${char.domars ?? 0} Domars`),
              el("span", { className: "badge badge-barrier" }, `Lore Slates: ${unlockedCount}/${totalCount}`),
              activeComp
                ? el("span", { className: "badge badge-barrier" }, `Escort: ${activeComp.name}`)
                : null,
              ...muts.slice(0, 4).map((m) =>
                el(
                  "span",
                  { className: m.is_defect ? "badge badge-danger" : "badge" },
                  m.name
                )
              )
            ),
            el(
              "div",
              { className: "expedition-choice-row" },
              el(
                "a",
                { className: "btn btn-primary", href: "#expedition" },
                hasExp
                  ? `Resume Expedition: ${char.expedition_state?.sector_name || "Sector"}`
                  : "Deploy on Wasteland Expedition"
              ),
              el("a", { className: "btn btn-secondary", href: "#characters" }, "View Character Sheet")
            )
          )
        )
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
              el("p", { className: "eyebrow" }, "Frontier Sanctuary"),
              el("h3", {}, "Notable Figures of Haven Outpost"),
              el(
                "div",
                { className: "haven-npc-grid" },
                ...npcs.map((npc) =>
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
                    el("p", { className: "muted haven-npc-hint" }, npc.rumor_hint || "")
                  )
                )
              )
            )
          : null
      );
    }

    function renderAlliancesTab(codex, char) {
      const alliances = Array.isArray(codex?.alliances) ? codex.alliances : [];
      return el(
        "div",
        { className: "world-alliance-grid" },
        ...alliances.map((a) => {
          const pct = reputationPercent(a.reputation);
          const reasons = Array.isArray(a.explorer_verdict) ? a.explorer_verdict : [];
          return el(
            "article",
            { className: "panel world-alliance-card" },
            el(
              "div",
              { className: "world-alliance-head" },
              el("span", { className: "world-alliance-emblem" }, a.emblem || "⚑"),
              el(
                "div",
                { className: "world-alliance-title" },
                el("h3", {}, a.name),
                a.aliases?.length
                  ? el("span", { className: "muted" }, `Also known as: ${a.aliases.join(", ")}`)
                  : null
              ),
              el(
                "span",
                { className: standingBadgeClass(a.standing) },
                `${a.standing} (${Number(a.reputation || 0) >= 0 ? "+" : ""}${a.reputation || 0})`
              )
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
                  { className: "badge badge-gold" },
                  `Reaction Mod: ${Number(a.reaction_mod || 0) >= 0 ? "+" : ""}${a.reaction_mod || 0}`
                )
              ),
              el(
                "div",
                { className: "combat-hp-track world-rep-track" },
                el("div", {
                  className: `combat-hp-fill ${Number(a.reputation || 0) < 0 ? "hp-danger" : "hp-ok"}`,
                  style: `width: ${pct}%;`,
                })
              ),
              el(
                "ul",
                { className: "world-verdict-list" },
                ...reasons.map((r) => el("li", {}, r))
              )
            )
          );
        })
      );
    }

    function renderSlatesTab(codex) {
      const allSlates = Array.isArray(codex?.lore_slates) ? codex.lore_slates : [];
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
            { id: "unlocked", label: `Recovered (${codex?.unlocked_count ?? 0})` },
            {
              id: "locked",
              label: `Unrecovered (${Math.max(0, allSlates.length - (codex?.unlocked_count ?? 0))})`,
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
            el(
              "article",
              { className: `panel world-slate-card${slate.unlocked ? " is-unlocked" : " is-locked"}` },
              el(
                "div",
                { className: "world-slate-head" },
                el("span", { className: slate.unlocked ? "badge badge-gold" : "badge" }, slate.code),
                el("span", { className: "muted" }, slate.era)
              ),
              el("h3", {}, slate.unlocked ? slate.title : "Encrypted Ancient Signal"),
              slate.unlocked
                ? el("p", { className: "world-slate-excerpt" }, slate.excerpt || "")
                : el("p", { className: "muted world-slate-hint" }, `Field Lead: ${slate.hint || "Explore wasteland ruins to recover."}`)
            )
          )
        )
      );
    }

    function render() {
      if (!state.mounted) return;
      clearEl(container);

      const heroImg = el("img", {
        className: "module-hero-art",
        src: "/assets/images/scenes/world-atlas-hero.webp",
        alt: "Panoramic view of Gamma World in 2471 AD",
        loading: "eager",
      });
      const heroWrap = el("div", { className: "module-hero-art-wrap" }, heroImg);
      heroImg.addEventListener("error", () => {
        heroWrap.hidden = true;
      });

      container.append(
        el(
          "section",
          { className: "module-hero module-hero-with-art" },
          el(
            "div",
            { className: "module-hero-copy" },
            el("p", { className: "eyebrow" }, "Gamma World · World of 2471 AD"),
            el("h1", {}, "The Wasteland Atlas & Lore Codex"),
            el(
              "p",
              { className: "module-intro" },
              "Explore the Shadow Years, the April 17 Apocalypse, all 13 Cryptic Alliances, and Ancient Data-Slates uncovered across your expeditions."
            )
          ),
          heroWrap
        )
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

      const tabs = [
        { id: "chronicle", label: "Chronicle of 2471 AD" },
        { id: "alliances", label: "13 Cryptic Alliances & Standing" },
        {
          id: "slates",
          label: `Ancient Data-Slates (${state.codex?.unlocked_count ?? 0}/${state.codex?.total_lore_count ?? 24})`,
        },
      ];

      container.append(
        el(
          "div",
          { className: "subtab-bar world-main-tabs" },
          ...tabs.map((t) =>
            el(
              "button",
              {
                type: "button",
                className: `btn ${state.activeTab === t.id ? "btn-primary" : "btn-secondary"}`,
                onClick: () => {
                  state.activeTab = t.id;
                  render();
                },
              },
              t.label
            )
          )
        )
      );

      if (state.activeTab === "chronicle") {
        container.append(renderChronicleTab(state.codex));
      } else if (state.activeTab === "alliances") {
        container.append(renderAlliancesTab(state.codex, state.character));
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
