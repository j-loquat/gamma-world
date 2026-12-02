/**
 * Gamma World v2 — Characters Module (Generator + Roster & Playable Sheets + Dual-Mode AI).
 * Strictly uses safe DOM creation (el) — never innerHTML.
 */

const CHARACTER_TYPES = ["Pure Strain Human", "Humanoid", "Mutated Animal"];

let cachedOutfitter = null;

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

function isEmbeddedInMcpHost() {
  try {
    return window.parent !== window;
  } catch {
    return true;
  }
}

function sendMcpUserMessage(text) {
  const payload = {
    jsonrpc: "2.0",
    id: `gw-msg-${Date.now()}`,
    method: "ui/message",
    params: {
      role: "user",
      content: [{ type: "text", text }],
    },
  };
  window.parent.postMessage(payload, "*");
}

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
      selectablePhysical: [],
      selectableMental: [],
      selectablePhysicalDefects: [],
      selectableMentalDefects: [],
      slotSelections: {},
      outfitterOpen: false,
      outfitterCategory: "primitive_weapons",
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

        const saveBtn = el(
          "button",
          {
            type: "button",
            className: "btn btn-primary",
            onClick: async () => {
              state.errorBanner = "";
              saveBtn.disabled = true;
              try {
                const saved = await apiJson("/api/characters", {
                  method: "POST",
                  body: JSON.stringify({ character: ch }),
                });
                await loadRoster();
                await syncGlobalRoster(saved.id);
                state.selectedSheet = saved;
                state.activeTab = "roster";
                state.statusBanner = `Saved "${saved.name}" to your roster.`;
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
          renderGenerationLog(el, ch.generation_log)
        );
        target.append(completePanel);
      }
    }

    /* ---------------- ROSTER & PLAY SHEET TAB ---------------- */

    function renderPlaySheet(target, sheet) {
      renderBanners(target);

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
              renderBody();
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
              renderBody();
            }
          },
        },
        "Delete"
      );

      // Portrait column with drag/upload PNG
      const portraitImg = draft.portrait_url
        ? el("img", {
            className: "char-sheet-portrait",
            src: `${draft.portrait_url}?t=${draft.updated_at || 1}`,
            alt: draft.name,
          })
        : el(
            "div",
            { className: "char-sheet-portrait char-portrait-placeholder" },
            el("span", { className: "muted" }, "No Portrait Yet")
          );

      const uploadStatus = el("p", { className: "muted char-upload-hint" }, "Drop a PNG here or choose a file (max 2 MB).");
      const fileInput = el("input", {
        type: "file",
        accept: "image/png",
        className: "sr-only",
        id: "sheet-portrait-file",
      });

      function handlePortraitFile(file) {
        if (!file) return;
        if (file.type !== "image/png") {
          state.errorBanner = "Portrait must be a PNG image.";
          renderBody();
          return;
        }
        if (file.size > 2 * 1024 * 1024) {
          state.errorBanner = "Portrait exceeds 2 MB limit.";
          renderBody();
          return;
        }
        const reader = new FileReader();
        reader.onload = () => {
          pendingPortraitB64 = String(reader.result || "");
          uploadStatus.textContent = `Ready to save: ${file.name} (click Save Changes).`;
          if (portraitImg.tagName === "IMG") {
            portraitImg.src = pendingPortraitB64;
          }
        };
        reader.readAsDataURL(file);
      }

      fileInput.addEventListener("change", () => handlePortraitFile(fileInput.files?.[0]));

      const dropZone = el(
        "div",
        {
          className: "char-portrait-box",
          onDragover: (e) => {
            e.preventDefault();
            dropZone.classList.add("is-dragover");
          },
          onDragleave: () => dropZone.classList.remove("is-dragover"),
          onDrop: (e) => {
            e.preventDefault();
            dropZone.classList.remove("is-dragover");
            handlePortraitFile(e.dataTransfer?.files?.[0]);
          },
        },
        portraitImg,
        fileInput,
        el(
          "label",
          { for: "sheet-portrait-file", className: "btn btn-secondary char-upload-btn" },
          "Upload Portrait PNG"
        ),
        uploadStatus
      );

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
      for (const h of healModes) {
        const btn = el(
          "button",
          {
            type: "button",
            className: "btn btn-secondary",
            onClick: async () => {
              state.errorBanner = "";
              state.statusBanner = "";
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
                renderBody();
              }
            },
          },
          h.label
        );
        healButtons.push(btn);
      }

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
          renderBody();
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

      // Inventory manager
      const invListEl = el("ul", { className: "char-inv-list" });
      function renderInventoryList() {
        clearEl(invListEl);
        if (!draft.inventory.length) {
          invListEl.append(el("li", { className: "muted" }, "No gear recorded yet."));
          return;
        }
        draft.inventory.forEach((item, idx) => {
          invListEl.append(
            el(
              "li",
              { className: "char-inv-item" },
              el(
                "span",
                {},
                el("strong", {}, `${item.name}`),
                ` × ${item.quantity}`,
                item.notes ? ` — ${item.notes}` : ""
              ),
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

      // Dual-Mode AI Panel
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
            await copyTextToClipboard(res.prompt);
            aiFeedback.textContent = `Copied ${kind} prompt to clipboard! Paste into Antigravity, Gemini, or any AI tool.`;
          }
          promptOutputBox.hidden = false;
          clearEl(promptOutputBox);
          promptOutputBox.append(
            el("label", {}, `Generated ${kind === "portrait" ? "Portrait" : "Backstory"} Prompt`),
            el("textarea", { rows: "6", readonly: true }, res.prompt)
          );
          return res.prompt;
        } catch (err) {
          aiFeedback.textContent = err.message;
          return null;
        }
      }

      const aiActions = el("div", { className: "char-ai-actions" });

      if (isEmbeddedInMcpHost()) {
        aiActions.append(
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              onClick: async () => {
                const prompt = await fetchAndShowPrompt("backstory", false);
                if (prompt) {
                  sendMcpUserMessage(
                    `Please write a Gamma World 1E backstory for ${draft.name} (id: ${draft.id}) and save it using update_character.\n\n${prompt}`
                  );
                  aiFeedback.textContent = "Sent backstory request to your Antigravity agent!";
                }
              },
            },
            "Ask Antigravity: Write Backstory"
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-primary",
              onClick: async () => {
                const prompt = await fetchAndShowPrompt("portrait", false);
                if (prompt) {
                  sendMcpUserMessage(
                    `Please generate a Gamma World 1E portrait PNG for ${draft.name} (id: ${draft.id}) matching our bestiary style.\n\n${prompt}`
                  );
                  aiFeedback.textContent = "Sent portrait request to your Antigravity agent!";
                }
              },
            },
            "Ask Antigravity: Generate Portrait"
          )
        );
      }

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
            onClick: () => fetchAndShowPrompt("portrait", true),
          },
          "Copy Portrait Prompt"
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
        el("h3", {}, "AI Backstory & Portrait Studio"),
        el(
          "p",
          { className: "muted" },
          isEmbeddedInMcpHost()
            ? "Connected to Antigravity MCP App host — use your subscription directly, or copy prompts."
            : "Zero-cost Copy-Prompt workflow: copy a tailored 1E prompt, paste into Antigravity or Gemini, then paste the backstory back or drop a PNG portrait."
        ),
        aiActions,
        aiFeedback,
        promptOutputBox
      );

      const topBar = el(
        "div",
        { className: "char-sheet-topbar" },
        backBtn,
        el("div", { className: "char-sheet-top-actions" }, saveChangesBtn, deleteBtn)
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
          playFieldsGrid,
          restHealBar,
          renderAttributesAndModifiers(el, draft.attributes, draft.modifiers)
        )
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
        el("div", { className: "char-field" }, el("label", {}, "Backstory"), backstoryTextarea),
        el("div", { className: "char-field" }, el("label", {}, "Campaign Notes"), notesTextarea)
      );

      target.append(
        topBar,
        el("section", { className: "panel" }, sheetMain),
        gearPanel,
        mutationsPanel,
        invPanel,
        narrativePanel,
        aiPanel,
        renderGenerationLog(el, draft.generation_log)
      );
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
      await loadRoster();
    } catch (err) {
      state.errorBanner = err.message;
    }
    renderBody();
  },
};
