# Gamma World (1st Edition) Companion — Architecture & API Reference

## Architecture Overview

Gamma World v2.1 separates deterministic 1978 game rules (`app/engine/`), canonical rulebook data (`data/`), FastAPI HTTP transport (`app/server/`), and a zero-build, zero-CDN vanilla HTML/CSS/ES-module frontend (`web/`).

- **Startup & State**: `app/server/app.py` uses a FastAPI `lifespan` context manager to load immutable `GameData` (`app/engine/data_store.py`), `CharacterStore` (`app/engine/character_store.py`), `WorkshopStore` (`app/engine/workshop_store.py`), and `CampaignStore` (`app/engine/campaign_store.py`, storing Referee session prep packets in `campaigns/`) onto `app.state`. No mutable module globals are used.
- **Static Mounts**: Only `/web` (`web/`), `/assets/images` (`assets/images/`), and `/assets/portraits` (`characters/portraits/`) are mounted. Repository source files, `campaigns/`, `workshop_creatures/`, and `.env` are never served.
- **Asset Organization**:
  - `assets/images/creatures/<slug>.png` — 48 creature portraits (1254x1254 PNG).
  - `assets/images/characters/<char_id>.png` — Saved character portraits (plus uploaded portraits in `characters/portraits/`).
  - `assets/images/npcs/<short_id>.png` — 4 bespoke Haven Outpost NPC portraits (`tilda.png`, `doc_vex.png`, `rustjaw.png`, `orla.png`).
  - `assets/images/robots/*.webp` — 18 robotic archetype portraits + 3 companion tier portraits.
  - `assets/images/scenes/*.webp` — 13 vintage 1978 Gamma World 16:9 panoramic wasteland terrain, POI, Mech-Land, and World Atlas scene illustrations.
  - `assets/images/ui/` — Classic cover art (`cover-art.png`) and module hero banners (`ui/web/*.webp`).
  - `assets/images/items/` — Artifact and inventory item icons (`mystery-relic.webp` plus identified relic WebP art).

## Frontend Two-Mode Architecture (`web/`)

The shell (`web/index.html`, `web/js/app.js`, `web/js/ui_shared.js`, `web/js/audio.js`, `web/styles/theme.css`) cleanly separates solo playable wasteland adventuring from physical-tabletop Referee administration:

- **Primary Default Experience — Play & Explore (`data-mode="play"`)**:
  - Persistent **Explorer Command HUD Strip** (`#explorer-hud`) showing portrait, primary Explorer Title, live HP bar, AC, XP, Domars, Companion Robot pill, alert pills (`★ Bonus Ready`, unidentified relics, hazards), and Quick Explorer Switcher modal.
  - **`#haven` (`web/js/modules/haven.js`) — Haven Outpost (Always-Home Base)**: 5 district tabs (`#haven/cantina`, `#haven/market`, `#haven/bench`, `#haven/bays`, `#haven/gate`), Homecoming Debrief Celebration Card after every expedition return, Pre-Departure Readiness strip, 1-click Frontier Starter Kit claim, 4 voiced NPC portraits, Old Rustjaw's Curiosity Appraiser + inline Wasteland Trading Post, inline 1978 Artifact Examination Bench, Doc Vex's Med-Bay & Companion Robot Bay, and the 8-Sector Frontier Deploy Gate.
  - **`#wasteland` (`web/js/modules/expedition.js`) — Wasteland Expedition Cockpit**: 37-hex axial SVG map with fog of war, duralloy highway, rumor beacons, mechanical weather badges, panoramic 16:9 scene & vignette event stage, Companion Robot radio banter, inline Field Artifact Examination modal (`openFieldArtifactExaminerModal` with `allowSell: false` — never bouncing to `#artifact-lab`), tabbed Field Pack / Contracts / Journal drawer, seamless Haven `(0, 0)` drop-in, and clean Return Home debrief loop.
  - **`#combat` (`web/js/modules/combat.js`) — Integrated Wasteland Adventure Combat**: Inherits sector scene art & weather context via `launchCombat` (`expeditionContext`), hides all Referee-only override buttons in Play Mode, drives hit-flash & procedural SFX cues, auto-claims aftermath salvage, examines dropped relics inline in a modal, and flows cleanly back to `#wasteland` or `#haven/bays`.
  - **`#explorer` (`web/js/modules/characters.js`) — Camp Welcome, Roster, Creator & Active Sheet**: Deep-link subroutes `#explorer/welcome`, `#explorer/roster`, `#explorer/create` (with offline 1978 Origin/Bio generator & Starter Kit toggle), and `#explorer/sheet` (auto-opening the active explorer with 1-click pack Equip and inline relic examination).
  - **`#world` (`web/js/modules/world.js`) — 2471 AD World Atlas & Lore Codex**: Deep-link subroutes `#world/sectors` (8 illustrated Frontier Sectors with `completed_sectors` badges and 1-click `gw_selected_sector_v1` handoff to `#haven/gate`), `#world/chronicle` (5 eras + Haven NPC portrait cards), `#world/alliances` (13 Cryptic Alliances standing board), and `#world/slates` (24 Ancient Data-Slates in retro `.crt-terminal` readouts).
  - **Mountable Inline Artifact Components (`web/js/modules/artifact_lab.js`)**: Exports `renderInlineArtifactExaminer`, `openFieldArtifactExaminerModal`, and `renderHavenTradingPostPanel` for seamless in-place examination and trading inside Haven, Wasteland, Combat, and Explorer Sheet, while preserving `artifactLabModule` for Referee Reference Library and legacy `#artifact-lab`.

- **Discrete Tabletop Mode — Referee Tools (`data-mode="referee"`)**:
  - Toggled via `#mode-toggle-btn` (`Referee Tools` / `← Play & Explore`), switching to a drafting-board dark slate palette and hiding the player Explorer HUD.
  - **`#referee/live` (`web/js/modules/referee.js`) — Run the Table (Live Session)**: Full interactive 1978 Referee Screen matrices (Physical I & II, Mental, Radiation, Poison, Cross-Type Charisma, 2d6 Reaction, Artifact Condition, 5-Stage Robot ID), Persistent Live Tabletop Encounter & HP Tracker (`localStorage` key `gw_referee_live_tracker_v1` surviving reloads, active-combat overwrite confirmation dialog with Replace/Append/Cancel, direct encounter loading from the active Prep Packet, Energy Screen & combatant notes), Multi-PC Group Radiation/Poison Resolver, Quick Mutation/Salvage roller with CRT 2471 mystery prompts, and Batch Session XP Awarder.
  - **`#referee/prep` (`web/js/modules/referee.js`) — Campaign Prep (Before Session)**: 1978 Location & Ruin Generator, Artifact Hoard & Player Handout Builder, NPC & Cryptic Alliance Envoy Forge, Persistent Session Prep Binder (`CampaignStore` CRUD, `▶ Load Into Live HP Tracker` encounter handoff, printable Markdown export, and dedicated `#gw-print-packet-root` split-page `@media print` sheet separating Referee Eyes Only from Spoiler-Free Player Handouts), and embedded Reference Library (48-creature Bestiary, Mutant & Robot Workshop in tabletop-only mode with direct Live HP Tracker handoff across mutants, saved creations, and all 18 robotic archetypes, 80-item Artifact Vault & Charts, and 13 Cryptic Alliances GM Dossier).

- **Procedural Zero-CDN Soundscape (`web/js/audio.js`)**: Persists user audio preference in `gw_sound_pref_v1`, arms safely for first user gesture unlock, and synthesizes Haven hearth, Wasteland biome, Combat, and Referee ambience plus tactile Web Audio SFX cues.

## REST API Endpoints

### Core & Bestiary (`app/server/app.py`)
- `GET /` — Serves `web/index.html`.
- `GET /api/health` — Returns version, creature count (`48`), and loaded datasets.
- `GET /api/creatures?q=&species=` — Lists and filters all 48 creatures.
- `GET /api/creatures/{slug}` — Single creature detail.
- `POST /api/creatures/{slug}/roll-encounter` — Rolls number appearing and individual HP (d6 per HD, or fixed HP for Android subtypes).
- `POST /api/dice/roll` — General dice roller (`NdS+M`, `A-B`, integers).

### Characters, Onboarding & AI Bridge (`app/server/routers/characters.py`)
- `POST /api/characters/generate` — Rolls a 1E character (PSH, Humanoid, Mutated Animal) via Method 1 or Method 2.
- `POST /api/characters/finalize` — Resolves Pick Any / Method 2 mutation and defect choices.
- `POST /api/characters/generate-bio` — 100% offline 1978 Wasteland Origin, Backstory, and Quirk generator (accepts `char_id` or inline draft traits, optional `apply_to_character=true` and `seed`).
- `GET /api/characters` — Lists enriched `CharacterSummary` cards (`?q=&type=`) including `origin`, `domars`, `has_expedition`, `active_sector`, `companion_name`, `companion_tier`, `explorer_titles`, `pending_milestones`, `unidentified_relic_count`, `active_hazard_count`, `expeditions_completed`, and `backstory_preview`.
- `GET /api/characters/{char_id}` — Loads a full playable `CharacterSheet` (backward-compatible defaults for `origin`, `completed_sectors`, `campaign_stats`, and `haven_state`).
- `POST /api/characters` — Saves a character sheet, optional base64 portrait (PNG, JPEG, WebP, or GIF up to 8 MiB, normalized to PNG in `characters/portraits/`), and optional `include_starter_kit: bool`.
- `POST /api/characters/{char_id}/starter-kit` — One-time Haven Frontier Starter Kit grant (equips Spear/Club + Dagger and Cured Hide/Furs if unarmored, recalculates AC, adds 1x Medi-Kit + 1x Field Antidote, tops Domars to >= 60, logs journal entry; returns 400 if already claimed).
- `PUT /api/characters/{char_id}` — Updates live play-sheet fields (`origin`, HP, AC, XP, Domars, Gold, Stage ID, equipment, inventory, notes, backstory, `active_hazards`, `campaign_journal`, `expedition_state`, `faction_reputation`, `discovered_lore`, `explorer_titles`, `completed_sectors`, `campaign_stats`, `haven_state`).
- `DELETE /api/characters/{char_id}` — Deletes a character (`{deleted: true}`).
- `GET /api/characters/{char_id}/experience` — Returns 1978 Experience Bonus Matrix status (`earned_milestones`, `pending_milestones`, `next_milestone`, `progress_pct`, permanent combat bonuses, and `bonus_history`).
- `POST /api/characters/{char_id}/experience/roll-bonus` — Rolls 1d10 on the 1978 Experience Bonus Matrix for the next pending milestone (3,000 through 1,000,000+ XP), applies attribute gains (18-cap no-reroll rule) or permanent combat bonuses, and persists the sheet.
- `POST /api/characters/{char_id}/experience/award` — Awards Referee session or story XP (`amount`, `reason`) and returns updated `experience_status`.
- `POST /api/characters/prompt` — Builds ready-to-paste 1E backstory or portrait prompts.
- `POST /api/characters/ai-backstory` — Optional BYOK Gemini (`gemini-2.5-flash`) backstory route; returns 503 with `{mode: "copy_prompt", prompt}` if `GOOGLE_API_KEY` is unset.

### Artifact Lab & Wasteland Trading Post (`app/server/routers/artifacts.py`)
- `GET /api/artifacts` — Lists all 80 artifacts, categories, and Common Items Domars exchange.
- `GET /api/artifacts/market` — Returns Trading Post catalog pricing (`buy_domars`, `sell_domars`, `repair_domars`) for common items and all 80 artifacts.
- `GET /api/artifacts/charts` — Returns Examination Flowcharts A, B, and C.
- `POST /api/artifacts/roll-salvage` — Rolls 1d100 salvage + 2d6 condition.
- `POST /api/artifacts/roll-random` — Rolls a random artifact by category + 2d6 condition.
- `POST /api/artifacts/inspect-relic` — Validates an owned cloaked `Unidentified Ancient Relic` (`char_id`, `inventory_index`), locks its canonical `relic_artifact_id`, `relic_condition`, and `relic_chart` onto the character sheet so identity never changes on reopen, and returns non-spoiler examination details (`chart`, `condition`, `complexity`, `mystery_prompt`, `intelligence`, `has_genius_capability`, `has_molecular_understanding`, `locked: true`).
- `POST /api/artifacts/examine/step` — Executes one Chart A/B/C step with 1E Intelligence, Genius Capability (`-1`), and **Molecular Understanding** (auto-detected from optional `char_id` or `has_molecular_understanding`: auto-identifies Chart A straight to terminal node `F`, grants `-2` on Charts B and C); accepts optional `inventory_index` to enforce server-locked relic charts and includes `revealed_artifact` only when terminal node `F` is reached.
- `POST /api/artifacts/mystery-prompt` — Builds a spoiler-free 2471 physical description prompt.
- `POST /api/artifacts/claim-identified` — Enforces ownership of a real cloaked `Unidentified Ancient Relic` (`inventory_index`, matching any locked `relic_artifact_id`) unless `referee_override=true`, claims via `stash`, `equip` (stowing replaced armor/shields safely into inventory), or `sell`, awards official 1978 p.42 Identification XP, updates `campaign_stats.relics_identified`, `campaign_journal`, and Explorer Titles, and returns updated `experience_status` and `character`.
- `POST /api/artifacts/trade` — Executes Wasteland Trading Post transactions (`buy_common`, `buy_artifact`, `sell_inventory`, `repair_inventory`, `convert_gold` at canonical 1 Gold = 5 Domars) on a saved character.

### Workshop (`app/server/routers/workshop.py`)
- `POST /api/workshop/mutant-creature` — Generates a 1–10 generation mutant animal, humanoid, or sentient plant + portrait prompt.
- `GET /api/workshop/plant-mutations` — Lists all 44 vegetable mutations (`?q=`).
- `GET /api/workshop/robots` — Lists all 18 robotic archetypes (with portrait URLs), Design Checklist, 5-Stage I.D. security tiers, and operational modes.
- `POST /api/workshop/robots/build` — Builds a custom robot with 1978 `KPH * 2.8` meters/turn conversion.
- `GET /api/workshop/saved` / `GET /api/workshop/saved/{slug}` / `POST /api/workshop/saved` / `DELETE /api/workshop/saved/{slug}` — CRUD persistence for custom mutant creatures and robots in `WorkshopStore`.
- `POST /api/workshop/assign-robot` & `DELETE /api/workshop/assign-robot/{char_id}/{robot_slug}` — Assigns or releases a single active companion robot with 5-Stage Robot I.D. clearance and persisted battle state.
- `POST /api/workshop/roll-companion` — Rolls and assigns a balanced 1978 companion robot (`random`, `utility`, `medical_recon`, or `security` tier).
- `POST /api/workshop/repair-companion` — Repairs a surviving damaged companion robot's Chassis HP and Energy Screen using Domars.

### Tabletop Referee Screen & Campaign Prep (`app/server/routers/referee.py`)
- `GET /api/referee/reference` — Returns 7 terrains, 13 Cryptic Alliances, weapon/armor classes, and matrix metadata.
- `GET /api/referee/matrices` — Returns complete 1978 Referee Screen grids (`physical_matrix_1`, `physical_matrix_2`, `mental_matrix`, `radiation_matrix`, `poison_matrix`, `charisma_tables`, and `quick_rules` incl. 2d6 reaction & artifact condition tables).
- `POST /api/referee/encounter` — Rolls 1d20 wilderness encounter on a terrain.
- `POST /api/referee/encounter-card` — Builds a complete tabletop live-session combat card with rolled monster count, individual HP arrays, AC, HD, Morale, attacks, and tactics.
- `POST /api/referee/reaction` & `POST /api/referee/alliance-check` — Rolls 2d6 Reaction checks (with Cross-Type Charisma) and 75%/day Cryptic Alliance checks.
- `POST /api/referee/combat/physical` & `POST /api/referee/combat/mental` — Resolves Physical Attack Matrix I/II and Mental Attack Matrix lookups.
- `POST /api/referee/hazard/poison` & `POST /api/referee/hazard/radiation` — Single-target 1978 Poison and Radiation Matrix resolution.
- `POST /api/referee/group-hazard` — Resolves a Radiation or Poison exposure across multiple saved PCs or ad-hoc targets simultaneously, optionally persisting results onto saved sheets.
- `POST /api/referee/quick-mutation` — Rolls random 1978 physical, mental, or defect mutations on the fly for live tabletop play.
- `POST /api/referee/batch-xp` — Awards session or milestone XP across multiple saved party characters in one call.
- `POST /api/referee/prep/location` — Generates a 1978 adventure location or ruin (`village`, `ancient_building`, `mech_land`, `fortification`, `spaceport`, `random`) with read-aloud box, eyes-only Referee notes, radiation/population/defenses, and caches.
- `POST /api/referee/prep/hoard` — Generates a multi-item artifact & salvage hoard (`tier`: `scout|ruin|vault`) with spoiler-free Player Handout clues and Eyes-Only Referee key.
- `POST /api/referee/prep/npc` — Forges a 1978 NPC or Cryptic Alliance Envoy with attributes, HP/AC, weapon/armor, mutations, alliance sign, demeanor, motivation, and rumor hook.
- `GET /api/referee/packets`, `POST /api/referee/packets`, `GET /api/referee/packets/{slug}`, `PUT /api/referee/packets/{slug}`, `DELETE /api/referee/packets/{slug}`, `GET /api/referee/packets/{slug}/export` — Full Session Prep Packet binder CRUD and printable Markdown export via `CampaignStore`.

### Equipment Outfitter & Combat Arena (`app/server/routers/combat.py`)
- `GET /api/combat/outfitter` — Returns structured 1978 weapons, armors, shields, and canonical medical supplies (Medi-Kit = 35 Domars, matching Haven).
- `POST /api/combat/equip` — Buys or equips weapons, armor, or shield onto a character sheet and recalculates AC.
- `POST /api/combat/equip-inventory` — Equips an already-owned weapon, armor, or shield directly from `character.inventory` (`inventory_index`), stowing the previous item back into pack and recalculating AC.
- `POST /api/combat/heal` — Rest 1 Day (`1d6`) or Medi-Kit (`3d6`, consuming 1 canonical stacked Medi-Kit); `stim_dose` requires and consumes 1 owned `Stim Dose` from inventory (HTTP 400 if absent, unless `referee_override=true`) and returns 1E temporary `+3 PS` / `+1 DX` boost details.
- `POST /api/combat/start` — Initializes an Explorer vs. Monsters encounter across official Bestiary creatures, official `data/robots.json` robot archetypes, and saved `WorkshopStore` creations, returning a unique `combat_id` for idempotent aftermath settlement.
- `POST /api/combat/player-attack`, `/player-physical`, `/player-mental`, `/monster-turn`, `/companion-turn`, `/sync-companion`, `/use-inventory`, `/paralysis-check`, `/incapacitated-turn`, `/rest-turn` — Full 1978 tactical combat engine (Matrix I/II, Mental Matrix, Powered Armor & Force Field absorption, weapon fatigue & Catch Breath, companion robot degradation); `/use-inventory` accepts `current_combat_hp` so combat healing (`Medi-Kit`) calculates strictly from live combat HP (`new_combat_hp`, `healed_hp`).
- `POST /api/combat/aftermath` — Accepts `combat_id` for HTTP `409 Conflict` idempotency against duplicate claims, awards 1978 XP, saves remaining HP & companion state, rolls 1d100 salvage (auto-converting Domar/coin pouches including `(5d10 x 10)`, binding immutable `relic_artifact_id` on cloaked Unidentified Ancient Relic drops), and returns updated `character` and `experience_status`.

### Haven Outpost, Wasteland Expedition, World Atlas & Survival (`app/server/routers/expedition.py`, `app/server/routers/world.py`)
- `GET /api/world/codex?char_id=` — Returns the 2471 AD Chronicle (5 eras), all **8 Frontier Sector Atlas profiles** (including `Mech-Land Fringe 44` and `Starport Omega Deadzone`, each with `id`, `difficulty`, `primary_biome`, `scene_image`, `rad_range`, and biome weights), 6 mechanical weather conditions (`modifiers`), all 13 Cryptic Alliances with live explorer standing & verdicts, all 24 Ancient Data-Slates, and Haven's 4 NPCs (with `short_id` and `portrait_url`).
- `GET /api/expedition/{char_id}` — Returns active 37-hex sector state, Haven Outpost snapshot, active hazards, campaign journal, and saved explorer.
- `GET /api/expedition/{char_id}/haven` — Always-home Haven Outpost state (`at_haven=True` both when home between expeditions and when standing on Haven `(0, 0)` mid-run): 4 NPCs with portrait URLs & contextual greetings, `readiness`, `medical_status`, `unidentified_relics`, `total_curiosity_value` (70+ appraised curiosities with `usable_curiosity` flags), `can_recruit_companion`, `frontier_bulletin`, `last_debrief`, rumors, and contracts.
- `POST /api/expedition/haven-action` — Executes all 12 Haven services: `talk_npc` (accepts full or `short_id`, with Shaman Orla lore cooldown), `hear_rumor`, `accept_contract`, `claim_contract`, `buy_supply`, `sell_curiosity`, `sell_all_curiosities`, `use_curiosity` (`Martian Snovi`, `Radiation intensity indicator`, `Pleasure Globe`, `Mickey Mouse Film Can`), `rest_heal` (full HP + stabilization when home; `2d6` + stabilization at `(0, 0)` mid-run), `repair_companion`, `recruit_companion`, and `dismiss_debrief`.
- `POST /api/expedition/start` — Launches any of the 8 Frontier Sectors with biome-weighted 37-hex terrain, `sector_id`, `difficulty`, 84+ landmarks, mechanical weather, duralloy highway, 3 Sector Contracts, and companion sensor sweep; rejects duplicate starts while an expedition is active with HTTP `409 Conflict` unless `force_replace=true`.
- `POST /api/expedition/travel`, `/scavenge`, `/camp`, `/campfire-moment` — Full exploration loop with 16 bespoke Wasteland Vignettes, mechanical weather modifiers (Dust Squall `+1` evade, Ion Static `+1` stage override, Phosphor Fog ambush shift, Acid Drizzle camp heal penalty), wild robot combat handoffs, Signature Mutation choices, and survival narration (`narrate_survival_event`).
- `POST /api/expedition/resolve-choice` — Resolves POI, vignette, signature, and native survival treatment (`use_antidote`, `use_cur_in`, strictly verifying and consuming owned `Field Antidote` / `Cur-In Dose` stacks) choices.
- `POST /api/expedition/end` — Auto-settles completed unclaimed contracts, records `completed_sectors` and `campaign_stats.expeditions_completed`, persists `haven_state.last_debrief`, clears `expedition_state`, and returns `{debrief, contracts_settled, haven, character}`.
- `POST /api/expedition/combat-return` — Syncs combat `victory`, `fled`, or `defeat` (running the unified expedition finalizer on defeat to settle completed contracts, record history, and store a `fallen_evac` debrief) back to expedition & Haven state.
- `POST /api/expedition/survival/radiation`, `/poison`, `/antidote`, `/medical` — 1978 Radiation, Poison, Antidote Window (requires & consumes owned antidote unless `referee_override=true`), Rejuv/Stasis/Life Ray (blocked with HTTP 400 while deployed away from Haven `(0, 0)` or a `medical_bunker` POI unless `referee_override=true`), and Pending Mutation survival protocols.
