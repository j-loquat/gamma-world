# Gamma World (1st Edition) Field Companion

<p align="center">
  <img src="assets/images/ui/cover-art-readme.png" alt="Gamma World 1st Edition Field Companion" width="380">
</p>

A local-first, unified two-mode web companion faithful to the original 1978 TSR *Gamma World* 1st Edition rules. Runs 100% offline with zero external CDN dependencies and zero required API keys.

## Two Focused Modes

### Play & Explore (Default Solo Wasteland RPG)
- **Explorer Creation & Onboarding (`#explorer`)**: Full 1978 character generator (Pure Strain Human, Humanoid, Mutated Animal; 3d6 or 4d6-drop-lowest; Method 1 random d100 tables and Method 2 pick-any with defect assignment; automatic derived IN, DX, PS, and CH modifiers), offline 1978 Wasteland Origin & Backstory generator, one-time Haven Frontier Starter Kit, persistent Explorer Command HUD, 1978 Experience Bonus Matrix, custom portrait upload/paste studio, and live play sheets.
- **Living Haven Outpost (`#haven`)**: Always-home frontier base organized into 5 districts (Cantina, Market, Artifact Bench, Med & Robot Bays, Frontier Gate) with 4 illustrated voiced NPCs (Tilda, Doc Vex, Old Rustjaw, Shaman Orla), Homecoming Debrief celebration cards after each expedition, Pre-Departure Readiness strip, Old Rustjaw's Curiosity Appraiser + inline Wasteland Trading Post, and Doc Vex's Med-Bay & Companion Robot Bay.
- **8-Sector 37-Hex Wasteland Exploration (`#wasteland`)**: 8 distinct Frontier Sectors with 13 vintage 1978 panoramic scene illustrations, 84+ named landmarks, fog of war, duralloy highways, 6 mechanical weather states, 16 bespoke Wasteland Vignettes, Signature Mutation & Trait choices, Companion Robot radio banter, Sector Contracts, Campfire Reflections, and 1978 Radiation/Poison/Antidote survival protocols.
- **Integrated Wasteland Combat (`#combat`)**: Single-screen Explorer + Companion Robot vs. Monsters cockpit inheriting sector scene art and weather, Physical Matrices I & II, Mental Attack Matrix, Powered Armor & Energy Screen absorption, weapon fatigue & Catch Breath, persistent mid-combat continuity, and inline post-combat salvage & relic examination.
- **Inline 1978 Artifact Flowchart Examination**: Interactive Charts A, B, and C embedded directly inside Haven, Wasteland, Combat, and Explorer Sheet, supporting Genius Capability, Molecular Understanding, server-locked mystery relics, spoiler-free 2471 sensory prompts, and official p.42 Identification XP.
- **2471 World Atlas & Lore Codex (`#world`)**: 8 Frontier Sector profiles with completion badges and one-click deploy handoff, illustrated 5-era Chronicle, 13 Cryptic Alliances standing board with canonical 1978 trait verdicts, and 24 collectible Ancient Data-Slates.
- **Procedural Zero-CDN Web Audio**: Optional synthesized Haven hearth, wasteland biome ambience, combat cues, and tactile UI sound effects with zero external audio files.

### Referee Tools (Discrete Physical Tabletop Companion)
Toggle **Referee Tools** in the top bar to switch into a dark drafting-board workspace built for running physical-dice 1978 tabletop sessions:
- **Run the Table (`#referee/live`)**: Full interactive 1978 Referee Screen (Physical Matrices I & II, Mental Attack Matrix, Radiation & Poison Matrices, Cross-Type Charisma, 2d6 Reaction Roller, Weapons Damage & Fatigue, Encumbrance, 5-Stage Robot I.D., Artifact Condition), Persistent Live Encounter & Paper-Dice HP Tracker (auto-persisted across browser reloads, confirmation guard before overwriting active combat, direct encounter loading from Session Prep Packets, Energy Screen & combatant notes), Multi-PC Group Radiation/Poison Resolver, Quick Mutation & 1d100 Salvage Roller, and Batch Session XP Awarder.
- **Campaign Prep (`#referee/prep`)**: 1978 Wasteland Location & Fortification Generator (with canonical 25% Defense/Attack Borg guard checks), Treasure Hoards & Spoiler-Free 2471 Player Handouts, Tabletop NPC & Cryptic Alliance Envoy Forge, Reference Library (48 illustrated Bestiary creatures, 1–10 generation Mutant & Robot Workshop with 44 plant mutations and 18 illustrated robotic archetypes feeding straight into the Live HP Tracker, 80-item Artifact Vault, 13 Cryptic Alliances GM Dossier), and Persistent Session Prep Packets Binder with Markdown export and clean split-page printing (Referee Eyes Only + page-broken Spoiler-Free Player Handouts).

## Interface Preview

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="assets/images/ui/screenshots/expedition.png"><img src="assets/images/ui/screenshots/expedition.png" alt="Wasteland Expedition with illustrated 1978 scenes, 37-hex map, weather, radio comms, and signature mutation choices" width="100%"></a><br>
      <sub><strong>Wasteland Exploration</strong> — Illustrated 1978 scenes, living 37-hex SVG map, mechanical weather, Companion Radio Comms, and Signature Mutation choices.</sub>
    </td>
    <td width="50%" valign="top">
      <a href="assets/images/ui/screenshots/characters.png"><img src="assets/images/ui/screenshots/characters.png" alt="Gamma World Explorer Sheet with portrait, 1978 stats, and companion robot" width="100%"></a><br>
      <sub><strong>Explorer Sheets &amp; Roster</strong> — Custom portraits, 1978 attributes, derived modifiers, Experience Bonus Matrix, and companion robots.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="assets/images/ui/screenshots/combat.png"><img src="assets/images/ui/screenshots/combat.png" alt="Integrated Wasteland Combat Arena showing Explorer and Companion Robot vs. Monsters" width="100%"></a><br>
      <sub><strong>Integrated Wasteland Combat</strong> — Single-screen Explorer + Companion Robot vs. Monsters cockpit with Matrix I/II resolution and live exchange feed.</sub>
    </td>
    <td width="50%" valign="top">
      <a href="assets/images/ui/screenshots/world.png"><img src="assets/images/ui/screenshots/world.png" alt="2471 AD World Atlas showing Explorer Spotlight, Chronicle, Cryptic Alliances, and Data-Slates" width="100%"></a><br>
      <sub><strong>2471 AD World Atlas &amp; Codex</strong> — 8 Frontier Sectors, illustrated 5-era Chronicle, 13 Cryptic Alliances standing board, and 24 Ancient Data-Slates.</sub>
    </td>
  </tr>
  <tr>
    <td colspan="2" align="center" valign="top">
      <a href="assets/images/ui/screenshots/bestiary.png"><img src="assets/images/ui/screenshots/bestiary.png" alt="Gamma World Bestiary Reference Library showing illustrated 1978 creatures" width="60%"></a><br>
      <sub><strong>Referee Reference Library &amp; Bestiary</strong> — All 48 illustrated 1978 creatures with encounter HP rolling and one-click Live HP Tracker handoff.</sub>
    </td>
  </tr>
</table>

## Quick Start

Requires Python 3.12+ and [`uv`](https://docs.astral.sh/uv/).

```bash
uv run python run.py
```

Then open **http://127.0.0.1:8000** in your browser (Swagger API docs at `/docs`).

Optional flags:

```bash
uv run python run.py --port 8080 --reload
```

## Zero Required API Keys (100% Offline)

No API keys are required. Character origins, 1978 backstories, spoiler-free 2471 artifact read-alouds, and copy-ready backstory/portrait prompts run locally offline, and PNG/JPEG/WebP portraits can be uploaded, dragged, or pasted straight onto character sheets (`characters/portraits/`). Optional BYOK Gemini API support is isolated in `app/server/ai_bridge.py` if `GOOGLE_API_KEY` is configured in `.env`.

## Project Layout

- `run.py` — Local server entrypoint (`uv run python run.py`).
- `app/engine/` — Pure, deterministic 1978 rules modules with injectable RNG (`dice.py`, `data_store.py`, `creatures.py`, `characters.py`, `character_store.py`, `equipment.py`, `artifacts.py`, `workshop.py`, `workshop_store.py`, `matrices.py`, `encounters.py`, `combat.py`, `combat_catalog.py`, `combat_flavor.py`, `experience.py`, `survival.py`, `expedition.py`, `expedition_flavor.py`, `world_lore.py`, `referee_prep.py`, `campaign_store.py`).
- `app/server/` — Lean FastAPI web server (`app.py`, `config.py`, `ai_bridge.py`, `routers/`).
- `data/` — Verified 1978 1st Edition JSON datasets and `backstory.md`.
- `web/` — Zero-build, zero-CDN dark forest & gold vanilla HTML/CSS/ES modules frontend (`index.html`, `styles/theme.css`, `js/app.js`, `js/ui_shared.js`, `js/audio.js`, `js/modules/*.js`).
- `assets/images/` — Organized artwork (`creatures/`, `characters/`, `npcs/`, `robots/`, `scenes/`, `ui/`, `items/`).
- `characters/` — Saved explorer sheets (JSON) and uploaded portraits (`characters/portraits/`).
- `campaigns/` — Saved Referee Session Prep Packets (JSON, never mounted as static files).
- `tests/` — Automated pytest suite (`uv run pytest tests -v`).

## Development & Verification

```bash
uv run pytest tests -v
uv run ruff check app tests run.py
```

## RPG Game Dev Feedback Glossary

Building or playtesting an RPG companion app? See the shareable [RPG Game Dev Feedback Glossary](assets/images/ui/rpg-dev-feedback-glossary.png) infographic for 18 handy domain terms covering layout ergonomics, combat flow, rules and persistence, companion AI, and visual polish.

## Classic Gamma World References

- [Gamma World Modules (TSR Archive)](https://www.tsrarchive.com/gw/gw-adv.html): Catalog of the classic GW adventure modules and related series.
- [Gamma World Full Products List (TSR Archive)](https://www.tsrarchive.com/gw/gw2.html): Edition-by-edition index of original *Gamma World* boxed sets, rules, accessories, and modules.
