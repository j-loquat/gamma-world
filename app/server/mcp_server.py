"""Gamma World v2 Antigravity MCP App Server (SEP-1865 + com.google.antigravity/ui)."""

from __future__ import annotations

import os
import random
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from app import __version__
from app.engine.artifacts import (
    build_mystery_artifact_prompt,
    roll_artifact_condition,
    roll_salvage,
    step_examination,
)
from app.engine.character_store import CharacterStore, CharacterUpdateRequest
from app.engine.characters import (
    AttributeRollMethod,
    CharacterSheet,
    CharacterType,
    GenerateCharacterRequest,
    MutationSelectionMethod,
    generate_character as engine_generate_character,
)
from app.engine.combat import start_combat as engine_start_combat
from app.engine.creatures import (
    get_creature as engine_get_creature,
    list_creatures as engine_list_creatures,
    roll_creature_encounter,
)
from app.engine.data_store import load_game_data
from app.engine.encounters import roll_terrain_encounter
from app.engine.matrices import resolve_poison, resolve_radiation
from app.engine.workshop import generate_mutant_creature as engine_generate_mutant_creature
from app.server.ai_bridge import build_backstory_prompt, build_portrait_prompt
from app.server.config import Settings, load_settings

APP_URI = "ui://gamma-world/app.html"

PANE_META: dict[str, Any] = {
    "ui": {"resourceUri": APP_URI},
    "com.google.antigravity/ui": {
        "entrypoints": [
            {"type": "aux_pane", "title": "Gamma World"},
            {"type": "global", "title": "Gamma World"},
        ]
    },
}

APP_AND_MODEL_META: dict[str, Any] = {
    "ui": {"visibility": ["model", "app"]},
}


def _render_mcp_app_html() -> str:
    """Return a self-contained single-file HTML MCP App (dark forest & gold theme)."""
    override_path = os.environ.get("GW_MCP_APP_HTML")
    if override_path and Path(override_path).is_file():
        return Path(override_path).read_text(encoding="utf-8")

    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Gamma World 1E Companion</title>
<style>
:root {
  --bg: var(--color-background-primary, #101914);
  --panel: var(--color-background-secondary, #19251d);
  --panel-2: var(--color-background-tertiary, #213026);
  --ink: var(--color-text-primary, #f1eadc);
  --muted: var(--color-text-secondary, #b4bbaa);
  --line: var(--color-border-primary, #354435);
  --gold: #d7b478;
  --danger: #d9756c;
  --ok: #78c494;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font: 14px/1.55 var(--font-sans, system-ui, -apple-system, "Segoe UI", sans-serif);
}
header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--line);
  background: var(--bg);
  position: sticky;
  top: 0;
  z-index: 5;
}
.brand { font-family: Georgia, serif; font-size: 1.1rem; color: var(--gold); }
.tabs { display: flex; gap: 6px; flex-wrap: wrap; }
button, input, select, textarea { font: inherit; color: inherit; }
.btn {
  padding: 6px 12px;
  border-radius: 6px;
  border: 1px solid var(--line);
  background: var(--panel);
  cursor: pointer;
}
.btn:hover { border-color: var(--gold); }
.btn-primary { background: var(--gold); border-color: var(--gold); color: #101914; font-weight: 600; }
main { padding: 16px; display: flex; flex-direction: column; gap: 14px; }
.panel {
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--panel);
  padding: 14px 16px;
}
.muted { color: var(--muted); }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 12px; }
.card {
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--panel-2);
  padding: 12px;
  text-align: left;
  cursor: pointer;
}
.card:hover { border-color: var(--gold); }
.card h3 { margin: 0 0 4px; font-family: Georgia, serif; font-size: 1.05rem; color: var(--ink); }
.badge {
  display: inline-block;
  padding: 2px 7px;
  border-radius: 4px;
  border: 1px solid var(--line);
  font-size: 0.75rem;
  color: var(--gold);
  margin-right: 4px;
}
.row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
input[type="text"], input[type="search"], input[type="number"], select, textarea {
  border: 1px solid var(--line);
  border-radius: 6px;
  background: var(--bg);
  padding: 6px 10px;
}
textarea { width: 100%; }
.stats-row { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 6px; margin: 10px 0; }
.stat { text-align: center; padding: 6px; border: 1px solid var(--line); border-radius: 6px; background: var(--bg); }
.stat span { display: block; font-size: 0.7rem; color: var(--gold); }
.stat strong { font-family: Georgia, serif; font-size: 1.15rem; }
#status { font-size: 0.82rem; color: var(--ok); }
</style>
</head>
<body>
<header>
  <span class="brand">Gamma World · 1E</span>
  <div class="tabs">
    <button id="tab-chars" class="btn btn-primary" type="button">Characters</button>
    <button id="tab-gen" class="btn" type="button">Generator</button>
    <button id="tab-bestiary" class="btn" type="button">Bestiary</button>
  </div>
</header>
<main>
  <div id="status" role="status">Connecting to Antigravity host…</div>
  <div id="view"></div>
</main>
<script>
(() => {
  const statusEl = document.getElementById("status");
  const viewEl = document.getElementById("view");
  const pending = new Map();
  let nextId = 1;
  let hostCaps = {};
  let activeTab = "characters";
  let currentCharacters = [];
  let currentCreatures = [];

  function el(tag, attrs = {}, ...children) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "className") n.className = String(v);
      else if (k.startsWith("on") && typeof v === "function") n.addEventListener(k.slice(2).toLowerCase(), v);
      else if (v === true) n.setAttribute(k, "");
      else n.setAttribute(k, String(v));
    }
    for (const c of children.flat()) {
      if (c === null || c === undefined || c === false) continue;
      n.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return n;
  }

  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }

  function rpcRequest(method, params = {}) {
    return new Promise((resolve, reject) => {
      const id = nextId++;
      pending.set(id, { resolve, reject });
      window.parent.postMessage({ jsonrpc: "2.0", id, method, params }, "*");
      setTimeout(() => {
        if (pending.has(id)) {
          pending.delete(id);
          reject(new Error("Host RPC timeout: " + method));
        }
      }, 15000);
    });
  }

  function rpcNotify(method, params = {}) {
    window.parent.postMessage({ jsonrpc: "2.0", method, params }, "*");
  }

  async function callTool(name, args = {}) {
    const res = await rpcRequest("tools/call", { name, arguments: args });
    if (res && res.structuredContent) return res.structuredContent;
    const textPart = res && Array.isArray(res.content) ? res.content.find((p) => p.type === "text") : null;
    if (textPart) {
      try { return JSON.parse(textPart.text); } catch { return { text: textPart.text }; }
    }
    return res || {};
  }

  async function sendToConversation(text) {
    if (!hostCaps.message) {
      statusEl.textContent = "This surface has no active conversation. Copy the prompt manually.";
      return;
    }
    await rpcRequest("ui/message", { role: "user", content: [{ type: "text", text }] });
    statusEl.textContent = "Sent request to your Antigravity conversation!";
  }

  window.addEventListener("message", (event) => {
    const msg = event.data;
    if (!msg || typeof msg !== "object" || msg.jsonrpc !== "2.0") return;
    if (msg.id !== undefined && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) reject(new Error(msg.error.message || "RPC error"));
      else resolve(msg.result);
      return;
    }
    if (msg.method === "ui/notifications/tool-result" && msg.params && msg.params.structuredContent) {
      const sc = msg.params.structuredContent;
      if (Array.isArray(sc.characters)) currentCharacters = sc.characters;
      if (sc.active_tab) activeTab = sc.active_tab;
      render();
    }
    if (msg.method === "ui/notifications/host-context-changed" && msg.params && msg.params.styles && msg.params.styles.variables) {
      for (const [k, v] of Object.entries(msg.params.styles.variables)) {
        document.documentElement.style.setProperty(k, String(v));
      }
    }
  });

  function setTab(tab) {
    activeTab = tab;
    document.getElementById("tab-chars").className = tab === "characters" ? "btn btn-primary" : "btn";
    document.getElementById("tab-gen").className = tab === "generator" ? "btn btn-primary" : "btn";
    document.getElementById("tab-bestiary").className = tab === "bestiary" ? "btn btn-primary" : "btn";
    render();
  }

  async function openSheet(charId) {
    statusEl.textContent = "Loading character sheet…";
    const data = await callTool("list_characters", {});
    const match = (data.characters || []).find((c) => c.id === charId);
    const prompts = await callTool("get_character_prompts", { char_id: charId });
    clear(viewEl);
    if (!match) {
      viewEl.append(el("p", { className: "muted" }, "Character not found."));
      return;
    }
    const hpIn = el("input", { type: "number", value: String(match.current_hp) });
    const xpIn = el("input", { type: "number", value: String(match.xp) });
    const acIn = el("input", { type: "number", value: String(match.armor_class) });
    const saveBtn = el("button", {
      type: "button",
      className: "btn btn-primary",
      onClick: async () => {
        await callTool("update_character", {
          char_id: charId,
          current_hp: Number(hpIn.value),
          xp: Number(xpIn.value),
          armor_class: Number(acIn.value),
        });
        statusEl.textContent = "Saved changes for " + match.name + ".";
      },
    }, "Save Sheet");

    const aiRow = el("div", { className: "row" });
    if (hostCaps.message) {
      aiRow.append(
        el("button", {
          type: "button",
          className: "btn btn-primary",
          onClick: () => sendToConversation(
            "Write a Gamma World 1E backstory for " + match.name + " (id: " + charId + ") and persist it with update_character.\\n\\n" + (prompts.backstory_prompt || "")
          ),
        }, "Ask Antigravity: Write Backstory"),
        el("button", {
          type: "button",
          className: "btn",
          onClick: () => sendToConversation(
            "Generate a Gamma World 1E portrait PNG for " + match.name + " (id: " + charId + ").\\n\\n" + (prompts.portrait_prompt || "")
          ),
        }, "Ask Antigravity: Generate Portrait")
      );
    }

    viewEl.append(
      el("div", { className: "row" },
        el("button", { type: "button", className: "btn", onClick: () => setTab("characters") }, "← Roster"),
        saveBtn
      ),
      el("section", { className: "panel" },
        el("h3", {}, match.name),
        el("p", { className: "muted" }, match.character_type + (match.base_animal_species ? " · " + match.base_animal_species : "")),
        el("div", { className: "row" },
          el("label", {}, "HP ", hpIn),
          el("label", {}, "AC ", acIn),
          el("label", {}, "XP ", xpIn)
        ),
        el("div", { style: "margin-top:12px" }, aiRow)
      ),
      el("section", { className: "panel" },
        el("strong", {}, "Backstory Prompt"),
        el("textarea", { rows: "5", readonly: true }, prompts.backstory_prompt || "")
      )
    );
    statusEl.textContent = "Viewing " + match.name;
  }

  async function renderCharacters() {
    clear(viewEl);
    if (!currentCharacters.length) {
      try {
        const res = await callTool("list_characters", {});
        currentCharacters = res.characters || [];
      } catch (e) {
        viewEl.append(el("p", { className: "muted" }, e.message));
        return;
      }
    }
    const grid = el("div", { className: "grid" });
    for (const c of currentCharacters) {
      grid.append(
        el("button", { type: "button", className: "card", onClick: () => openSheet(c.id) },
          el("h3", {}, c.name),
          el("div", { className: "muted" }, c.character_type),
          el("div", { style: "margin-top:6px" },
            el("span", { className: "badge" }, "HP " + c.current_hp + "/" + c.max_hp),
            el("span", { className: "badge" }, "AC " + c.armor_class)
          )
        )
      );
    }
    viewEl.append(grid);
  }

  function renderGenerator() {
    clear(viewEl);
    const nameIn = el("input", { type: "text", placeholder: "Character name" });
    const typeSel = el("select", {},
      el("option", { value: "Humanoid" }, "Humanoid"),
      el("option", { value: "Pure Strain Human" }, "Pure Strain Human"),
      el("option", { value: "Mutated Animal" }, "Mutated Animal")
    );
    const out = el("div");
    viewEl.append(
      el("section", { className: "panel" },
        el("div", { className: "row" },
          nameIn,
          typeSel,
          el("button", {
            type: "button",
            className: "btn btn-primary",
            onClick: async () => {
              statusEl.textContent = "Rolling 1E character…";
              const res = await callTool("generate_character", {
                name: nameIn.value.trim(),
                character_type: typeSel.value,
              });
              clear(out);
              const ch = res.character || res.intermediate;
              if (!ch) return;
              const a = ch.attributes;
              out.append(
                el("div", { className: "stats-row" },
                  ...[["MS", a.mental_strength], ["IN", a.intelligence], ["DX", a.dexterity], ["CH", a.charisma], ["CN", a.constitution], ["PS", a.physical_strength]]
                    .map(([k, v]) => el("div", { className: "stat" }, el("span", {}, k), el("strong", {}, String(v))))
                ),
                el("p", { className: "muted" }, "Status: " + res.status + " · Max HP: " + ch.max_hp + " · Domars: " + ch.domars)
              );
              if (res.character) {
                out.append(
                  el("button", {
                    type: "button",
                    className: "btn btn-primary",
                    onClick: async () => {
                      const saved = await callTool("save_character", { character: res.character });
                      currentCharacters = [];
                      statusEl.textContent = "Saved " + (saved.character?.name || "character") + "!";
                    },
                  }, "Save to Roster")
                );
              }
              statusEl.textContent = "Character rolled.";
            },
          }, "Roll Character")
        ),
        out
      )
    );
  }

  async function renderBestiary() {
    clear(viewEl);
    if (!currentCreatures.length) {
      const res = await callTool("list_creatures", {});
      currentCreatures = res.creatures || [];
    }
    const qIn = el("input", { type: "search", placeholder: "Filter creatures…" });
    const listHost = el("div", { className: "grid" });
    const encOut = el("div", { className: "panel", hidden: true });

    function draw() {
      clear(listHost);
      const q = qIn.value.trim().toLowerCase();
      const filtered = currentCreatures.filter((c) => !q || c.name.toLowerCase().includes(q) || c.base_species.toLowerCase().includes(q));
      for (const c of filtered.slice(0, 36)) {
        listHost.append(
          el("button", {
            type: "button",
            className: "card",
            onClick: async () => {
              const rolled = await callTool("roll_encounter", { slug: c.slug });
              encOut.hidden = false;
              clear(encOut);
              encOut.append(
                el("strong", {}, rolled.name + " Encounter: "),
                document.createTextNode(rolled.count + " appearing · Total HP " + rolled.total_hp)
              );
            },
          },
            el("h3", {}, c.name),
            el("div", { className: "muted" }, c.base_species),
            el("span", { className: "badge" }, "AC " + c.stats.armor_class),
            el("span", { className: "badge" }, "HD " + c.stats.hit_dice)
          )
        );
      }
    }
    qIn.addEventListener("input", draw);
    draw();
    viewEl.append(qIn, encOut, listHost);
  }

  function render() {
    if (activeTab === "generator") renderGenerator();
    else if (activeTab === "bestiary") renderBestiary();
    else renderCharacters();
  }

  document.getElementById("tab-chars").addEventListener("click", () => setTab("characters"));
  document.getElementById("tab-gen").addEventListener("click", () => setTab("generator"));
  document.getElementById("tab-bestiary").addEventListener("click", () => setTab("bestiary"));

  async function init() {
    try {
      const res = await rpcRequest("ui/initialize", {
        appInfo: { name: "Gamma World 1E", version: "2.0.0" },
        appCapabilities: {},
        protocolVersion: "2026-01-26",
      });
      hostCaps = (res && res.hostCapabilities) || {};
      rpcNotify("ui/notifications/initialized", {});
      statusEl.textContent = hostCaps.message
        ? "Connected to Antigravity (conversation AI enabled)."
        : "Connected to Antigravity (standalone view).";
    } catch {
      statusEl.textContent = "Preview mode (no MCP host detected).";
    }
    render();
  }
  init();
})();
</script>
</body>
</html>
"""


def create_mcp_server(settings: Settings | None = None) -> MCPServer:
    """Build and configure the Gamma World v2 MCP App server."""
    resolved = settings if settings is not None else load_settings()
    game_data = load_game_data(resolved.data_dir)
    store = CharacterStore(
        characters_dir=resolved.characters_dir,
        legacy_characters_dir=resolved.legacy_characters_dir,
        game_data=game_data,
        images_dir=resolved.images_dir,
    )

    mcp = MCPServer(
        name="gamma-world",
        instructions=(
            "Gamma World 1st Edition (1978) Companion MCP server. "
            "Use open_gamma_world to launch the interactive UI in the side pane or sidebar, "
            "or call creature and character tools directly."
        ),
    )

    @mcp.resource(
        APP_URI,
        name="Gamma World Companion App",
        mime_type="text/html;profile=mcp-app",
        meta={"ui": {"prefersBorder": False}},
    )
    def gamma_world_app_html() -> str:
        return _render_mcp_app_html()

    @mcp.tool(
        name="open_gamma_world",
        title="Gamma World",
        description="Open the Gamma World 1E interactive Companion UI (bestiary, character generator, and playable sheets).",
        meta=PANE_META,
    )
    def open_gamma_world(
        tab: str = "characters",
        character_id: str | None = None,
        creature_slug: str | None = None,
    ) -> dict[str, Any]:
        characters = [c.model_dump(mode="json") for c in store.list_characters()]
        return {
            "version": __version__,
            "active_tab": tab,
            "character_id": character_id,
            "creature_slug": creature_slug,
            "creature_count": len(game_data.creatures),
            "character_count": len(characters),
            "characters": characters,
        }

    @mcp.tool(
        name="list_creatures",
        title="List Gamma World Creatures",
        description="List or search creatures from the 1978 Gamma World 1E bestiary.",
        meta=APP_AND_MODEL_META,
    )
    def list_creatures(q: str | None = None, species: str | None = None) -> dict[str, Any]:
        matches = engine_list_creatures(game_data, query=q, species=species)
        return {"count": len(matches), "creatures": matches}

    @mcp.tool(
        name="get_creature",
        title="Get Gamma World Creature",
        description="Retrieve full 1E stats, description, and special abilities for a creature by slug.",
        meta=APP_AND_MODEL_META,
    )
    def get_creature(slug: str) -> dict[str, Any]:
        creature = engine_get_creature(game_data, slug)
        if creature is None:
            raise ValueError(f"Creature '{slug}' not found.")
        return {"creature": creature}

    @mcp.tool(
        name="roll_encounter",
        title="Roll Creature Encounter",
        description="Roll number appearing and individual Hit Points (d6 per HD) for a Gamma World creature.",
        meta=APP_AND_MODEL_META,
    )
    def roll_encounter(
        slug: str,
        wild: bool = False,
        seed: int | None = None,
    ) -> dict[str, Any]:
        creature = engine_get_creature(game_data, slug)
        if creature is None:
            raise ValueError(f"Creature '{slug}' not found.")
        rng = random.Random(seed) if seed is not None else random.Random()
        return roll_creature_encounter(creature, rng=rng, wild=wild)

    @mcp.tool(
        name="generate_character",
        title="Generate 1E Character",
        description="Roll a 1978 Gamma World 1E character (PSH, Humanoid, or Mutated Animal) with derived modifiers.",
        meta=APP_AND_MODEL_META,
    )
    def generate_character(
        name: str = "",
        character_type: str = "Humanoid",
        base_animal_species: str | None = None,
        attribute_method: str = "4d6_drop_lowest",
        mutation_method: str = "method_1",
        choose_defects: bool = False,
        seed: int | None = None,
    ) -> dict[str, Any]:
        req = GenerateCharacterRequest(
            name=name,
            character_type=CharacterType(character_type),
            base_animal_species=base_animal_species,
            attribute_method=AttributeRollMethod(attribute_method),
            mutation_method=MutationSelectionMethod(mutation_method),
            choose_defects=choose_defects,
            seed=seed,
        )
        rng = random.Random(seed) if seed is not None else random.Random()
        result = engine_generate_character(req, game_data, rng=rng)
        return result.model_dump(mode="json")

    @mcp.tool(
        name="list_characters",
        title="List Saved Characters",
        description="List all saved Gamma World v2 characters with optional search or type filter.",
        meta=APP_AND_MODEL_META,
    )
    def list_characters(q: str | None = None, character_type: str | None = None) -> dict[str, Any]:
        items = [c.model_dump(mode="json") for c in store.list_characters(query=q, character_type=character_type)]
        return {"count": len(items), "characters": items}

    @mcp.tool(
        name="save_character",
        title="Save Character",
        description="Persist a generated or edited Gamma World character sheet to the v2 roster.",
        meta=APP_AND_MODEL_META,
    )
    def save_character(
        character: dict[str, Any],
        portrait_base64: str | None = None,
    ) -> dict[str, Any]:
        sheet = CharacterSheet.model_validate(character)
        saved = store.save_character(sheet, portrait_base64=portrait_base64)
        return {"character": saved.model_dump(mode="json")}

    @mcp.tool(
        name="update_character",
        title="Update Character Play Sheet",
        description="Update live play-sheet fields (HP, AC, XP, domars, gold, stage_id, notes, backstory, portrait) for a saved character.",
        meta=APP_AND_MODEL_META,
    )
    def update_character(
        char_id: str,
        current_hp: int | None = None,
        max_hp: int | None = None,
        armor_class: int | None = None,
        xp: int | None = None,
        domars: int | None = None,
        gold: int | None = None,
        stage_id: int | None = None,
        notes: str | None = None,
        backstory: str | None = None,
        portrait_base64: str | None = None,
    ) -> dict[str, Any]:
        patch_data = {
            k: v
            for k, v in {
                "current_hp": current_hp,
                "max_hp": max_hp,
                "armor_class": armor_class,
                "xp": xp,
                "domars": domars,
                "gold": gold,
                "stage_id": stage_id,
                "notes": notes,
                "backstory": backstory,
                "portrait_base64": portrait_base64,
            }.items()
            if v is not None
        }
        updated = store.update_character(char_id, CharacterUpdateRequest(**patch_data))
        if updated is None:
            raise ValueError(f"Character '{char_id}' not found.")
        return {"character": updated.model_dump(mode="json")}

    @mcp.tool(
        name="get_character_prompts",
        title="Get Character AI Prompts",
        description="Build ready-to-use 1E backstory and portrait art prompts for a saved character.",
        meta=APP_AND_MODEL_META,
    )
    def get_character_prompts(char_id: str) -> dict[str, Any]:
        sheet = store.get_character(char_id)
        if sheet is None:
            raise ValueError(f"Character '{char_id}' not found.")
        return {
            "char_id": char_id,
            "name": sheet.name,
            "backstory_prompt": build_backstory_prompt(sheet, world_backstory=game_data.backstory),
            "portrait_prompt": build_portrait_prompt(sheet),
        }

    @mcp.tool(
        name="roll_salvage_artifact",
        title="Roll Ancient Salvage",
        description="Roll 1d100 on the 1978 Gamma World salvage table with 2d6 condition and a spoiler-free 2471 mystery description prompt.",
        meta=APP_AND_MODEL_META,
    )
    def roll_salvage_artifact(seed: int | None = None) -> dict[str, Any]:
        rng = random.Random(seed) if seed is not None else random.Random()
        salvage = roll_salvage(game_data, rng=rng)
        condition = roll_artifact_condition(game_data, rng=rng)
        item = salvage.get("matched_item")
        mystery_prompt = (
            build_mystery_artifact_prompt(item, condition=condition) if item else ""
        )
        return {
            "salvage": salvage,
            "condition": condition,
            "mystery_prompt": mystery_prompt,
        }

    @mcp.tool(
        name="step_artifact_examination",
        title="Step Artifact Examination Chart",
        description="Execute one 1978 Examination Flowchart step (Chart A, B, or C) using Intelligence and optional Genius Capability.",
        meta=APP_AND_MODEL_META,
    )
    def step_artifact_examination(
        chart_id: str = "A",
        current_node: str = "S",
        in_score: int = 12,
        has_genius_capability: bool = False,
        seed: int | None = None,
    ) -> dict[str, Any]:
        rng = random.Random(seed) if seed is not None else random.Random()
        return step_examination(
            game_data,
            chart_id=chart_id,
            current_node=current_node,
            in_score=in_score,
            has_genius_capability=has_genius_capability,
            rng=rng,
        )

    @mcp.tool(
        name="generate_mutant_creature",
        title="Generate Mutant Creature or Sentient Plant",
        description="Generate a 1-10 generation 1978 mutant animal, humanoid, or sentient plant with mutations, stats, and portrait prompt.",
        meta=APP_AND_MODEL_META,
    )
    def generate_mutant_creature(
        base_type: str = "plant",
        generations: int | None = None,
        base_species: str | None = None,
        seed: int | None = None,
    ) -> dict[str, Any]:
        rng = random.Random(seed) if seed is not None else random.Random()
        return engine_generate_mutant_creature(
            game_data,
            base_type=base_type,
            generations=generations,
            base_species=base_species,
            rng=rng,
        )

    @mcp.tool(
        name="roll_wilderness_encounter",
        title="Roll Wilderness Encounter",
        description="Roll 1d20 on the 1978 7-terrain Encounters Table (clear, woods, desert, mountains, swamp, ruins, radioactive).",
        meta=APP_AND_MODEL_META,
    )
    def roll_wilderness_encounter(
        terrain: str = "ruins",
        seed: int | None = None,
    ) -> dict[str, Any]:
        rng = random.Random(seed) if seed is not None else random.Random()
        return roll_terrain_encounter(game_data, terrain=terrain, rng=rng)

    @mcp.tool(
        name="resolve_hazard",
        title="Resolve Poison or Radiation Matrix",
        description="Resolve a 1978 Poison or Radiation Matrix check (intensity 3-18 vs constitution 3-18), with automatic mutation rolls on Radiation M results.",
        meta=APP_AND_MODEL_META,
    )
    def resolve_hazard(
        hazard_type: str = "radiation",
        intensity: int = 8,
        constitution: int = 10,
        seed: int | None = None,
    ) -> dict[str, Any]:
        rng = random.Random(seed) if seed is not None else random.Random()
        if hazard_type.lower() == "poison":
            return resolve_poison(game_data, intensity=intensity, constitution=constitution, rng=rng)
        return resolve_radiation(
            game_data,
            intensity=intensity,
            constitution=constitution,
            roll_mutation_on_m=True,
            rng=rng,
        )

    @mcp.tool(
        name="start_combat_encounter",
        title="Start Combat Encounter",
        description="Start a 1978 Gamma World combat encounter between a creature slug and an optional saved character ID.",
        meta=APP_AND_MODEL_META,
    )
    def start_combat_encounter(
        creature_slug: str,
        char_id: str | None = None,
        wild: bool = False,
        seed: int | None = None,
    ) -> dict[str, Any]:
        rng = random.Random(seed) if seed is not None else random.Random()
        sheet = store.get_character(char_id) if char_id else None
        return engine_start_combat(
            game_data,
            creature_slug=creature_slug,
            character=sheet,
            wild=wild,
            rng=rng,
        )

    return mcp


def main() -> None:
    server = create_mcp_server()
    server.run()


if __name__ == "__main__":
    main()
