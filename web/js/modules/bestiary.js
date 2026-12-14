let cachedCreatures = null;

function creatureMatches(creature, query, species) {
  if (species && creature.base_species !== species) {
    return false;
  }
  if (!query) {
    return true;
  }
  const q = query.toLowerCase();
  if (
    creature.name.toLowerCase().includes(q) ||
    creature.base_species.toLowerCase().includes(q) ||
    (creature.description || "").toLowerCase().includes(q)
  ) {
    return true;
  }
  return (creature.special_abilities || []).some(
    (ability) =>
      ability.name.toLowerCase().includes(q) ||
      ability.description.toLowerCase().includes(q)
  );
}

function buildEncounterSection(creature, ctx) {
  const { el, clearEl, apiJson } = ctx;
  const hasWild = /\([^)]*\d+\s*[-–]\s*\d+[^)]*\)/.test(
    creature.stats.number_appearing || ""
  );
  let lastRolledWild = false;
  let lastRolledIndividuals = null;
  const resultHost = el("div", {
    className: "encounter-result",
    hidden: true,
    role: "status",
    "aria-live": "polite",
  });

  async function rollEncounter(wild) {
    lastRolledWild = Boolean(wild);
    lastRolledIndividuals = null;
    resultHost.hidden = false;
    clearEl(resultHost);
    resultHost.append(el("p", { className: "muted" }, "Rolling encounter…"));
    try {
      const data = await apiJson(`/api/creatures/${creature.slug}/roll-encounter`, {
        method: "POST",
        body: JSON.stringify({ wild }),
      });
      lastRolledIndividuals = Array.isArray(data.individuals) ? data.individuals : null;
      clearEl(resultHost);

      const modeLabel = data.wild ? " (wild)" : "";
      const hpTypeLabel = data.is_fixed_hp ? "fixed HP" : "rolled d6/HD";
      resultHost.append(
        el(
          "p",
          { className: "encounter-summary" },
          `Rolled ${data.count} ${data.name}${modeLabel} · Total HP: ${data.total_hp} (${hpTypeLabel})`
        )
      );

      const list = el("ul", { className: "encounter-list" });
      for (const ind of data.individuals) {
        const detail = data.is_fixed_hp
          ? "fixed"
          : `[${ind.rolls.join(", ")}]`;
        list.append(
          el(
            "li",
            { className: "encounter-pill", title: detail },
            `#${ind.index}: `,
            el("strong", {}, `${ind.hp} HP`)
          )
        );
      }
      resultHost.append(list);
    } catch (err) {
      clearEl(resultHost);
      resultHost.append(el("p", { className: "dice-error" }, err.message));
    }
  }

  const actions = el(
    "div",
    { className: "encounter-actions" },
    el(
      "button",
      {
        type: "button",
        className: "btn btn-primary",
        onClick: () => rollEncounter(false),
      },
      "Roll Encounter"
    )
  );

  if (hasWild) {
    actions.append(
      el(
        "button",
        {
          type: "button",
          className: "btn btn-secondary",
          onClick: () => rollEncounter(true),
        },
        "Roll Wild Group"
      )
    );
  }

  if (typeof ctx.onAddToTracker === "function") {
    actions.append(
      el(
        "button",
        {
          type: "button",
          className: "btn btn-primary",
          onClick: async (ev) => {
            const btn = ev.currentTarget;
            btn.disabled = true;
            try {
              let rolled = lastRolledIndividuals;
              if (!Array.isArray(rolled) || rolled.length === 0) {
                const data = await apiJson(`/api/creatures/${creature.slug}/roll-encounter`, {
                  method: "POST",
                  body: JSON.stringify({ wild: false }),
                });
                rolled = Array.isArray(data.individuals) ? data.individuals : [];
              }
              ctx.onAddToTracker(creature, rolled);
              if (typeof ctx.closeDialog === "function") {
                ctx.closeDialog();
              }
            } catch (err) {
              resultHost.hidden = false;
              clearEl(resultHost);
              resultHost.append(el("p", { className: "dice-error" }, err.message));
            } finally {
              btn.disabled = false;
            }
          },
        },
        "Add to HP Tracker"
      )
    );
  } else if (typeof ctx.launchCombat === "function" && !ctx.refereeMode) {
    actions.append(
      el(
        "button",
        {
          type: "button",
          className: "btn btn-combat-launch",
          onClick: () =>
            ctx.launchCombat({
              creatureSlug: creature.slug,
              wild: lastRolledWild,
              individuals: lastRolledIndividuals,
            }),
        },
        "Fight in Combat Arena"
      )
    );
  }

  return el("div", { className: "encounter-box" }, actions, resultHost);
}

function openCreatureModal(creature, trigger, ctx) {
  const { el, openDialog } = ctx;

  const statItems = [
    ["Armor Class", creature.stats.armor_class],
    ["Movement", creature.stats.movement],
    ["Hit Dice / HP", creature.stats.hit_dice],
    ["Number Appearing", creature.stats.number_appearing],
  ];

  const statsList = el(
    "dl",
    { className: "stats" },
    ...statItems.map(([label, value]) =>
      el("div", {}, el("dt", {}, label), el("dd", {}, value))
    )
  );

  const abilitiesList = el("ul", { className: "abilities" });
  for (const ability of creature.special_abilities || []) {
    abilitiesList.append(
      el(
        "li",
        {},
        el("strong", {}, ability.name),
        document.createTextNode(ability.description)
      )
    );
  }

  const image = el("img", {
    className: "detail-image",
    src: creature.image_url,
    alt: creature.name,
  });

  const details = el(
    "div",
    { className: "details" },
    statsList,
    buildEncounterSection(creature, ctx),
    el("h3", {}, "Description"),
    el("p", { className: "description" }, creature.description),
    el("h3", {}, "Special abilities"),
    abilitiesList
  );

  const content = el("div", { className: "creature-detail-grid" }, image, details);

  openDialog({
    title: creature.name,
    subtitle: creature.base_species,
    content,
    trigger,
  });
}

export const bestiaryModule = {
  title: "Bestiary",

  async mount(container, ctx) {
    const { el, clearEl, apiJson } = ctx;

    const hero = ctx.embedded
      ? null
      : el(
          "section",
          { className: "module-hero" },
          el("p", { className: "eyebrow" }, "Gamma World · First Edition Bestiary"),
          el("h1", {}, "The creatures of Gamma World"),
          el(
            "p",
            { className: "module-intro" },
            "Field guide to the mutated fauna, flora, and androids of 2471 AD. Filter by name, species, or special ability to inspect stats and roll tabletop encounters."
          )
        );

    const searchInput = el("input", {
      id: "bestiary-search",
      type: "search",
      placeholder: "Search name, species, or abilities…",
      autocomplete: "off",
      "aria-controls": "bestiary-grid",
    });

    const speciesSelect = el(
      "select",
      {
        id: "bestiary-species",
        "aria-controls": "bestiary-grid",
      },
      el("option", { value: "" }, "All species")
    );

    const countEl = el("p", {
      className: "count",
      role: "status",
      "aria-live": "polite",
    });

    const toolbar = el(
      "div",
      { className: "toolbar" },
      el(
        "div",
        { className: "toolbar-inner" },
        el(
          "div",
          { className: "toolbar-controls" },
          el(
            "div",
            { className: "field-inline field-search" },
            el("label", { for: "bestiary-search" }, "Find"),
            searchInput
          ),
          el(
            "div",
            { className: "field-inline field-species" },
            el("label", { for: "bestiary-species" }, "Species"),
            speciesSelect
          )
        ),
        countEl
      )
    );

    const gridEl = el("div", {
      id: "bestiary-grid",
      className: "grid",
      "aria-label": "Creature portraits",
    });

    const emptyEl = el(
      "p",
      { className: "empty", hidden: true },
      "No creatures match your filters. Try another search term or species."
    );

    if (hero) {
      container.append(hero);
    }
    container.append(toolbar, gridEl, emptyEl);

    if (!cachedCreatures) {
      countEl.textContent = "Loading bestiary…";
      try {
        cachedCreatures = await apiJson("/api/creatures");
      } catch (err) {
        countEl.textContent = "Failed to load creatures";
        emptyEl.hidden = false;
        emptyEl.textContent = err.message;
        return;
      }
    }

    const speciesList = Array.from(
      new Set(cachedCreatures.map((c) => c.base_species))
    ).sort((a, b) => a.localeCompare(b));

    for (const sp of speciesList) {
      speciesSelect.append(el("option", { value: sp }, sp));
    }

    function renderGrid() {
      const query = searchInput.value.trim();
      const species = speciesSelect.value;
      const filtered = cachedCreatures.filter((c) =>
        creatureMatches(c, query, species)
      );

      clearEl(gridEl);
      for (const creature of filtered) {
        const card = el(
          "button",
          {
            type: "button",
            className: "card",
            onClick: (event) =>
              openCreatureModal(creature, event.currentTarget, ctx),
          },
          el("img", {
            src: creature.image_url,
            alt: creature.name,
            loading: "lazy",
          }),
          el(
            "span",
            { className: "card-copy" },
            el("span", { className: "card-name" }, creature.name),
            el("span", { className: "card-species" }, creature.base_species),
            el(
              "span",
              { className: "card-meta" },
              el("span", { className: "badge" }, `AC ${creature.stats.armor_class}`),
              el("span", { className: "badge badge-gold" }, `HD ${creature.stats.hit_dice}`)
            )
          )
        );
        gridEl.append(card);
      }

      const total = cachedCreatures.length;
      countEl.textContent =
        filtered.length === total
          ? `${total} creatures`
          : `${filtered.length} of ${total} creatures`;
      emptyEl.hidden = filtered.length > 0;
    }

    searchInput.addEventListener("input", renderGrid);
    speciesSelect.addEventListener("change", renderGrid);
    renderGrid();
  },
};
