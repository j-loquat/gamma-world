# Gamma World (1st Edition) Field Companion

<p align="center">
  <img src="assets/images/ui/cover-art-readme.png" alt="Gamma World 1st Edition Field Companion" width="380">
</p>

A local-first, modular companion web application and Antigravity MCP App faithful to the original TSR *Gamma World* 1st Edition rules. Runs 100% offline with zero external CDN dependencies and zero required API keys.

## Modules Included

1. **Bestiary (`#bestiary`)**: All 48 creatures from the 1978 rulebook (with Android Thinker, Worker, and Warrior fixed Hit Points verified against page 22), uncropped 1:1 portraits, instant search and species filtering, encounter HP rolling, and one-click launch into the Combat Arena.
2. **Characters & Playable Sheets (`#characters`)**: Full 1978 character generator (Pure Strain Human, Humanoid, Mutated Animal; 3d6 or 4d6-drop-lowest; Method 1 random d100 tables and Method 2 player choice with defect assignment; automatic derived IN, DX, PS, and CH modifiers), searchable roster, editable play sheets, 1978 Gear Outfitter & Armory, Rest & Healing controls, PNG portrait upload, and dual-mode AI prompt tools.
3. **Artifact Examination Lab (`#artifact-lab`)**: Interactive 1978 Examination Flowcharts (Charts A, B, and C), 2d6 Artifact Condition rolls, 100-item Salvage table, Cloaked Mystery Mode with spoiler-free 2471 prompts, Roll Until Result, 80-item Artifact Catalog, Common Items & Domars exchange, and one-click inventory/equip handoff to the active explorer.
4. **Mutant Creature & Robot Workshop (`#workshop`)**: 1-to-10 generation mutant animal, humanoid, and sentient plant builder (using all 44 vegetable mutations), searchable Plant Mutations reference, all 18 classic Robotic Unit archetypes, 5-Stage I.D. security hierarchy, and a Custom Robot Designer with 1978 KPH-to-meters/turn conversion.
5. **Referee Workbench (`#referee`)**: 7-terrain Wilderness Encounter Runner with creature artwork and Combat Arena handoff, Reaction Roll resolver with Charisma and Inter-Type modifiers, Physical Attack Matrices I & II, Mental Attack Matrix, Poison Matrix, Radiation Matrix (with automatic mutation rolls on `M`), and all 13 Cryptic Alliances.
6. **Combat Arena (`#combat`)**: Two-column Explorer vs. Monsters battle view with live HP bars, individual clickable monster targets, Physical Matrix I weapon attacks (with weapon fatigue and ammo tracking), Mental Matrix mutation attacks, Matrix II monster turns (with poison/radiation triggers and 2d6 morale checks), chronological combat log, and post-combat XP & salvage aftermath.

## Quick Start

Requires Python 3.12+ and [`uv`](https://docs.astral.sh/uv/).

```bash
uv run python run.py
```

Then open **http://127.0.0.1:8000** in your browser.

Optional flags:

```bash
uv run python run.py --port 8080 --reload
```

## Antigravity MCP App (Subscription-Backed AI, Zero API Cost)

To open the companion inside Google Antigravity and use your Antigravity subscription for backstory writing, mystery artifact descriptions, and portrait generation without paying for direct Gemini API calls, see [`plugin/README.md`](plugin/README.md).

Optional BYOK Gemini API support is also isolated in `app/server/ai_bridge.py` if `GOOGLE_API_KEY` is set in `.env`. Without a key, the app boots cleanly and offers Copy Prompt workflows everywhere.

## Project Layout

- `run.py` — Local server entrypoint (`uv run python run.py`).
- `app/engine/` — Pure, deterministic 1978 rules modules with injectable RNG (`dice.py`, `data_store.py`, `creatures.py`, `characters.py`, `character_store.py`, `equipment.py`, `artifacts.py`, `workshop.py`, `matrices.py`, `encounters.py`, `combat.py`).
- `app/server/` — Lean FastAPI app (`app.py`, `config.py`, `ai_bridge.py`, `routers/`) and Antigravity MCP App server (`mcp_server.py`).
- `data/` — Verified 1978 1st Edition JSON datasets and lore.
- `web/` — Zero-build, zero-CDN dark forest and gold vanilla HTML/CSS/ES modules frontend.
- `assets/images/` — Organized artwork (`creatures/`, `characters/`, `ui/`, `items/`).
- `characters/` — Saved character sheets (JSON) and uploaded portraits (`characters/portraits/`).
- `plugin/` — Antigravity MCP App manifest and setup guide.
- `tests/` — Automated pytest suite (`uv run pytest tests`).

## Development & Verification

```bash
uv run pytest tests -v
uv run ruff check app tests run.py
```

## RPG Game Dev Feedback Glossary

Building or playtesting an RPG companion app? See the shareable [RPG Game Dev Feedback Glossary](assets/images/ui/rpg-dev-feedback-glossary.png) infographic for 18 handy domain terms covering layout ergonomics, combat flow, rules and persistence, companion AI, and visual polish.
