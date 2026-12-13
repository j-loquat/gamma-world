# Gamma World (1st Edition) Field Companion

<p align="center">
  <img src="assets/images/ui/cover-art-readme.png" alt="Gamma World 1st Edition Field Companion" width="380">
</p>

A local-first, modular web companion application faithful to the original TSR *Gamma World* 1st Edition rules. Runs 100% offline with zero external CDN dependencies and zero required API keys.

## Interface Preview

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="assets/images/ui/screenshots/bestiary.png"><img src="assets/images/ui/screenshots/bestiary.png" alt="Gamma World Bestiary showing illustrated 1978 creatures" width="100%"></a><br>
      <sub><strong>Bestiary</strong> — 48 illustrated 1978 creatures with search, species filters, encounter rolling, and Combat Arena launch.</sub>
    </td>
    <td width="50%" valign="top">
      <a href="assets/images/ui/screenshots/characters.png"><img src="assets/images/ui/screenshots/characters.png" alt="Gamma World Character Sheet for Zora with portrait and 1978 stats" width="100%"></a><br>
      <sub><strong>Characters &amp; Playable Sheets</strong> — Custom portraits, 1978 attributes, derived modifiers, Experience Bonus Matrix, and companion robots.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="assets/images/ui/screenshots/expedition.png"><img src="assets/images/ui/screenshots/expedition.png" alt="Wasteland Expedition 2.0 with illustrated scenes, Hex Map 2.0, weather, radio comms, and signature mutation choices" width="100%"></a><br>
      <sub><strong>Wasteland Expedition 2.0</strong> — Illustrated 1978 scenes, living Hex Map 2.0 with explorer portrait token, dynamic weather, Companion Radio Comms, Haven Outpost hub, and Signature Mutation choices.</sub>
    </td>
    <td width="50%" valign="top">
      <a href="assets/images/ui/screenshots/world.png"><img src="assets/images/ui/screenshots/world.png" alt="World & Lore Atlas showing Explorer Spotlight, titles, and 2471 AD Chronicle" width="100%"></a><br>
      <sub><strong>World &amp; Lore Atlas (2471 AD)</strong> — Explorer Spotlight with earned titles, illustrated 5-era Chronicle, 13 Cryptic Alliances standing board, and 24 collectible Ancient Data-Slates.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="assets/images/ui/screenshots/combat.png"><img src="assets/images/ui/screenshots/combat.png" alt="Combat Arena showing Zora and Sentinel-12 fighting Ark" width="100%"></a><br>
      <sub><strong>Combat Arena</strong> — Single-screen Explorer + Companion Robot vs. Monsters cockpit with live exchange feed, procedural SFX, and Matrix resolution.</sub>
    </td>
    <td width="50%" valign="top">
      <a href="assets/images/ui/screenshots/bestiary.png"><img src="assets/images/ui/screenshots/bestiary.png" alt="Gamma World Bestiary showing illustrated 1978 creatures" width="100%"></a><br>
      <sub><strong>Bestiary</strong> — 48 illustrated 1978 creatures with search, species filters, encounter rolling, and Combat Arena launch.</sub>
    </td>
  </tr>
</table>

## Modules Included

1. **Bestiary (`#bestiary`)**: All 48 creatures from the 1978 rulebook (with Android Thinker, Worker, and Warrior fixed Hit Points verified against page 22), uncropped 1:1 portraits, instant search and species filtering, encounter HP rolling, and one-click launch into the Combat Arena.
2. **Characters & Playable Sheets (`#characters`)**: Full 1978 character generator (Pure Strain Human, Humanoid, Mutated Animal; 3d6 or 4d6-drop-lowest; Method 1 random d100 tables and Method 2 player choice with defect assignment; automatic derived IN, DX, PS, and CH modifiers), searchable roster, editable play sheets, 1978 Experience Bonus Matrix, Companion Robot ally management, Survival & Medical Bay, Gear Outfitter & Armory, and a Backstory & Portrait Studio supporting tailored prompt copying, pasting generated backstories, and uploading, dragging, or pasting PNG, JPEG, or WebP portraits directly onto character sheets.
3. **Artifact Examination Lab (`#artifact-lab`)**: Interactive 1978 Examination Flowcharts (Charts A, B, and C), 2d6 Artifact Condition rolls, 100-item Salvage table, Cloaked Mystery Mode with spoiler-free 2471 prompts, Roll Until Result, 80-item Artifact Catalog, Wasteland Trading Post, and one-click inventory/equip handoff to the active explorer.
4. **Mutant Creature & Robot Workshop (`#workshop`)**: 1-to-10 generation mutant animal, humanoid, and sentient plant builder (using all 44 vegetable mutations), searchable Plant Mutations reference, all 18 classic Robotic Unit archetypes, 5-Stage I.D. security hierarchy, and a Custom Robot Designer with 1978 KPH-to-meters/turn conversion.
5. **Referee Workbench (`#referee`)**: 7-terrain Wilderness Encounter Runner with creature artwork and Combat Arena handoff, Reaction Roll resolver with Charisma and Inter-Type modifiers, Physical Attack Matrices I & II, Mental Attack Matrix, Poison Matrix, Radiation Matrix (with automatic mutation rolls on `M` and one-click application to the active explorer), and all 13 Cryptic Alliances.
6. **Combat Arena (`#combat`)**: Two-column Explorer vs. Monsters cockpit with live HP bars, automatic Companion Robot escort combat, individual clickable monster targets, Physical Matrix I weapon attacks (with weapon fatigue, Catch Breath recovery, and ammo tracking), Mental and Physical mutation powers, Matrix II monster turns, chronological combat log, and post-combat XP & salvage aftermath.
7. **Wasteland Expedition (`#expedition`)**: Living 37-hex frontier adventure featuring 13 vintage 1978 panoramic scene illustrations, 84+ named wasteland landmarks, dynamic Watch lighting and 6 atmospheric weather states, living SVG Hex Map 2.0 (portrait avatar token, duralloy highway, visited trail, sensor sweep, and rumor beacons), weird interactive Gamma World vignettes (Automated Mech-Land Farms, Civic Think-Tank Kiosks, Frozen Duralloy Convoys, Orbital Shuttle Pods, Android Impostors), character-aware Signature Mutation & Trait choices, faction-aware Cryptic Alliance envoys, Companion Robot radio banter, a full Haven Outpost hub (4 NPCs, rumor broker, Sector Contracts, Old Rustjaw's Curiosity Appraiser, Doc Vex's Field Apothecary & Robot Bay), Campfire Reflections, Star-Chart Vault bearings, and an optional zero-CDN procedural Web Audio wasteland soundscape.
8. **World & Lore Atlas (`#world`)**: Interactive 2471 AD Chronicle (5 illustrated eras from the Golden Age to Present Day), Active Explorer Story Spotlight with earned wasteland titles, all 13 Cryptic Alliances with live explorer reputation bars and canonical 1978 trait verdicts, and 24 collectible Ancient Data-Slates unlocked across your expeditions.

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

## Backstory & Portrait Studio (Zero API Cost)

Every character sheet and newly rolled character includes ready-to-copy 1978 backstory and portrait concept prompts. Copy a prompt into Gemini or any AI tool of your choice, paste the generated backstory straight back into the character sheet, and upload, drag-and-drop, or paste a PNG, JPEG, or WebP portrait image directly into the portrait box (stored alongside your saved character sheets in `characters/portraits/`).

Optional BYOK Gemini API support is also isolated in `app/server/ai_bridge.py` if `GOOGLE_API_KEY` is set in `.env`. Without a key, the app boots cleanly and uses the Copy-Prompt and Paste workflow everywhere.

## Project Layout

- `run.py` — Local server entrypoint (`uv run python run.py`).
- `app/engine/` — Pure, deterministic 1978 rules modules with injectable RNG (`dice.py`, `data_store.py`, `creatures.py`, `characters.py`, `character_store.py`, `equipment.py`, `artifacts.py`, `workshop.py`, `workshop_store.py`, `matrices.py`, `encounters.py`, `combat.py`, `combat_catalog.py`, `combat_flavor.py`, `experience.py`, `survival.py`, `expedition.py`, `expedition_flavor.py`).
- `app/server/` — Lean FastAPI web server (`app.py`, `config.py`, `ai_bridge.py`, `routers/`).
- `data/` — Verified 1978 1st Edition JSON datasets and lore.
- `web/` — Zero-build, zero-CDN dark forest and gold vanilla HTML/CSS/ES modules frontend.
- `assets/images/` — Organized artwork (`creatures/`, `characters/`, `robots/`, `ui/`, `items/`).
- `characters/` — Saved character sheets (JSON) and uploaded portraits (`characters/portraits/`).
- `tests/` — Automated pytest suite (`uv run pytest tests`).

## Development & Verification

```bash
uv run pytest tests -v
uv run ruff check app tests run.py
```

## RPG Game Dev Feedback Glossary

Building or playtesting an RPG companion app? See the shareable [RPG Game Dev Feedback Glossary](assets/images/ui/rpg-dev-feedback-glossary.png) infographic for 18 handy domain terms covering layout ergonomics, combat flow, rules and persistence, companion AI, and visual polish.
