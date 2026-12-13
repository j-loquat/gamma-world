# Gamma World (1st Edition) Companion — Architecture & API Reference

## Architecture Overview

Gamma World v2.0 separates deterministic 1978 game rules (`app/engine/`), canonical data (`data/`), FastAPI HTTP transport (`app/server/`), and the zero-build vanilla frontend (`web/`).

- **Startup & State**: `app/server/app.py` uses a FastAPI `lifespan` context manager to load immutable `GameData` (`app/engine/data_store.py`), `CharacterStore` (`app/engine/character_store.py`), and `WorkshopStore` (`app/engine/workshop_store.py`) onto `app.state`.
- **Static Mounts**: Only `/web` (`web/`), `/assets/images` (`assets/images/`), and `/assets/portraits` (`characters/portraits/`) are mounted. Repository source files and `.env` are never served.
- **Asset Organization**:
  - `assets/images/creatures/<slug>.png` — 48 creature portraits (1254x1254 PNG).
  - `assets/images/characters/<char_id>.png` — Saved character portraits.
  - `assets/images/scenes/*.webp` — 13 vintage 1978 Gamma World 16:9 panoramic wasteland terrain, POI, Mech-Land, and World Atlas scene illustrations.
  - `assets/images/ui/*.png` — Style reference and UI artwork.
  - `assets/images/items/` — Reserved for inventory and artifact item icons.
- **Shared Frontend Shell**: `web/js/app.js` provides a hash router (`#expedition` default, `#world`, `#characters`, `#combat`, `#artifact-lab`, `#bestiary`, `#workshop`, `#referee`), a shared Active Explorer store with live top-bar portrait avatar synced across modules, safe DOM builder (`el()`), accessible `<dialog>` helper, Dice Tray, zero-CDN procedural Web Audio wasteland soundscape (`web/js/audio.js`, toggled via `Sound: Off / On`), `launchCombat()`, and `launchArtifactLab()` handoffs.

## REST API Endpoints

### Core & Bestiary (`app/server/app.py`)
- `GET /` — Serves `web/index.html`.
- `GET /api/health` — Returns version, creature count, and loaded datasets.
- `GET /api/creatures?q=&species=` — Lists and filters all 48 creatures.
- `GET /api/creatures/{slug}` — Single creature detail.
- `POST /api/creatures/{slug}/roll-encounter` — Rolls number appearing and individual HP (d6 per HD, or fixed HP for Android subtypes).
- `POST /api/dice/roll` — General dice roller (`NdS+M`, `A-B`, integers).

### Characters & AI Bridge (`app/server/routers/characters.py`)
- `POST /api/characters/generate` — Rolls a 1E character (PSH, Humanoid, Mutated Animal) via Method 1 or Method 2.
- `POST /api/characters/finalize` — Resolves Pick Any / Method 2 mutation and defect choices.
- `GET /api/characters` — Lists saved characters (`?q=&type=`).
- `GET /api/characters/{char_id}` — Loads a full playable `CharacterSheet`.
- `POST /api/characters` — Saves a character sheet and optional base64 portrait (PNG, JPEG, WebP, or GIF up to 8 MiB, normalized to PNG in `characters/portraits/`).
- `PUT /api/characters/{char_id}` — Updates live play-sheet fields (HP, AC, XP, Domars, Gold, Stage ID, equipment, inventory, notes, backstory, `active_hazards`, `campaign_journal`, `expedition_state`, `faction_reputation`, `discovered_lore`, `explorer_titles`).
- `DELETE /api/characters/{char_id}` — Deletes a character (`{deleted: true}`).
- `GET /api/characters/{char_id}/experience` — Returns 1978 Experience Bonus Matrix status (`earned_milestones`, `pending_milestones`, `next_milestone`, `progress_pct`, permanent combat bonuses, and `bonus_history`).
- `POST /api/characters/{char_id}/experience/roll-bonus` — Rolls 1d10 on the 1978 Experience Bonus Matrix for the next pending milestone (3,000 through 1,000,000+ XP), applies attribute gains (with 18-cap no-reroll rule and derived modifier recalculation) or permanent combat bonuses, and persists the sheet.
- `POST /api/characters/{char_id}/experience/award` — Awards Referee session or story XP (`amount`, `reason`), saves the character, and returns updated `experience_status`.
- `POST /api/characters/prompt` — Builds ready-to-paste 1E backstory or portrait prompts.
- `POST /api/characters/ai-backstory` — Optional BYOK Gemini (`gemini-2.5-flash`) backstory route; returns 503 with `{mode: "copy_prompt", prompt}` if `GOOGLE_API_KEY` is unset.

### Artifact Lab & Wasteland Trading Post (`app/server/routers/artifacts.py`)
- `GET /api/artifacts` — Lists all 80 artifacts, categories, and Common Items Domars exchange.
- `GET /api/artifacts/market` — Returns Trading Post catalog pricing (`buy_domars`, `sell_domars`, `repair_domars`) for common items and all 80 artifacts.
- `GET /api/artifacts/charts` — Returns Examination Flowcharts A, B, and C.
- `POST /api/artifacts/roll-salvage` — Rolls 1d100 salvage + 2d6 condition.
- `POST /api/artifacts/roll-random` — Rolls a random artifact by category + 2d6 condition.
- `POST /api/artifacts/examine/step` — Executes one Chart A/B/C step with 1E Intelligence and Genius Capability modifiers.
- `POST /api/artifacts/mystery-prompt` — Builds a spoiler-free 2471 physical description prompt.
- `POST /api/artifacts/claim-identified` — Validates `inventory_index` / `expected_relic_name` against an actual cloaked `Unidentified Ancient Relic` (rejecting mismatched/already-claimed slots with 400), replaces or adds cleanly on a saved character via `stash`, `equip` (preserving damaged artifact condition in notes), or `sell` for Domars, awards official 1978 page 42 Artifact Identification XP (`xp_awarded`), and returns updated `experience_status`.
- `POST /api/artifacts/trade` — Executes Wasteland Trading Post transactions (`buy_common`, `buy_artifact`, `sell_inventory`, `repair_inventory`, `convert_gold` at canonical 1 Gold = 5 Domars) on a saved character.

### Workshop (`app/server/routers/workshop.py`)
- `POST /api/workshop/mutant-creature` — Generates a 1–10 generation mutant animal, humanoid, or sentient plant + portrait prompt.
- `GET /api/workshop/plant-mutations` — Lists all 44 vegetable mutations (`?q=`).
- `GET /api/workshop/robots` — Lists all 18 robotic archetypes, Design Checklist, 5-Stage I.D. security tiers, and operational modes.
- `POST /api/workshop/robots/build` — Builds a custom robot with 1978 `KPH * 2.8` meters/turn conversion.
- `GET /api/workshop/saved` — Lists saved custom mutant creatures and custom robots from `WorkshopStore` (`?kind=mutant_creature|robot`).
- `GET /api/workshop/saved/{slug}` — Fetches a single saved custom Workshop creation with combat-ready `combat_profile`.
- `POST /api/workshop/saved` — Persists a generated mutant creature or custom robot to `WorkshopStore` with structured `combat_profile`.
- `DELETE /api/workshop/saved/{slug}` — Removes a saved custom Workshop creation.
- `POST /api/workshop/assign-robot` — Assigns a custom or archetype robot to a saved explorer's single active companion slot with 5-Stage Robot I.D. clearance evaluation (preserves persisted damage and kill records on saved Workshop robots, rejects destroyed wrecks and second active companions with 400).
- `DELETE /api/workshop/assign-robot/{char_id}/{robot_slug}` — Releases an assigned companion robot from a saved character sheet and persists its latest battle state (`current_hp`, `energy_screen_hp`, `kills`, `status`) back to `WorkshopStore` when applicable.
- `POST /api/workshop/roll-companion` — Rolls up and saves a balanced 1978 field companion robot (`random`, `utility`, `medical_recon`, or `security` tier) to a character sheet when no active companion is present.
- `POST /api/workshop/repair-companion` — Repairs a surviving damaged companion robot's Chassis HP and Energy Screen using Domars (rejects destroyed wrecks).

### Referee Workbench (`app/server/routers/referee.py`)
- `GET /api/referee/reference` — Returns 7 terrains, 13 Cryptic Alliances, weapon/armor classes, and matrix metadata.
- `POST /api/referee/encounter` — Rolls 1d20 wilderness encounter on a terrain.
- `POST /api/referee/reaction` — Rolls 2d6 + Charisma + Inter-Type Charisma modifiers.
- `POST /api/referee/alliance-check` — Rolls the 75%/day Cryptic Alliance check.
- `POST /api/referee/combat/physical` — Resolves Physical Attack Matrix I or II.
- `POST /api/referee/combat/mental` — Resolves Mental Attack Matrix.
- `POST /api/referee/hazard/poison` — Resolves Poison Matrix.
- `POST /api/referee/hazard/radiation` — Resolves Radiation Matrix with automatic mutation rolls on `M`.

### Equipment Outfitter & Combat Arena (`app/server/routers/combat.py`)
- `GET /api/combat/outfitter` — Returns structured 1978 weapons, armors, shields, and medical items.
- `POST /api/combat/equip` — Buys or equips weapons, armor, or shield onto a character sheet and recalculates AC (preserving `Heightened Dexterity`, `Total Carapace`, and natural mutation AC bonuses).
- `POST /api/combat/heal` — Rest 1 Day (`1d6`, blocked when fallen at 0 HP or fatal hazard) or Medi-Kit (`3d6`, requires and consumes 1 Medi-Kit from inventory unless `referee_override=true`); `stim_dose` returns 1E temporary `+3 PS` / `+1 DX` combat boost details without granting free HP.
- `POST /api/combat/start` — Initializes an Explorer vs. Monsters encounter with 1E initiative (including parsed enemy Dexterity, `Increased Speed`, and Robot Stage I.D. clearance bonuses), initializes enemy robot `energy_screen_hp`, resolves either official Bestiary creatures or saved `WorkshopStore` mutants/robots, computes `combat_modifiers` via `app/engine/combat_catalog.py`, evaluates `robot_clearance` for robotic units, injects Powered Battle/Attack/Assault Armor built-in Hydraulic Punch weapons, and returns `combat_profile`, stacked `usable_inventory` (with parsed `condition_chance`), and initial `log_entries`.
- `POST /api/combat/player-attack` — Resolves weapon attack on Matrix I with fatigue, PS damage, ammo tracking, optional `check_malfunction` for damaged equipped artifacts, enemy `target_energy_screen_hp` absorption, Stim Dose bonuses, passive mutation modifiers (`Taller`, `Heightened Strength`, `Intuition`, `Heightened Precision`, `Vision Defect`), active buffs (`Will Force`, `Mental Control over Physical State`), artifact riders (Stun Ray/Rifle/Whip, Slug Thrower, Needler, Fusion Rifle), immunity checks, and prebuilt 1978 narration.
- `POST /api/combat/player-physical` — Resolves active physical mutations (`Heat Generation`, `Electrical Generation`, `Sonic Attack Ability`, `Quills/Spines`, `Radiated Eyes`, `Gas Generation - Musk`, `Light Generation`, `Chameleon Powers`, `Density Control`) with encounter-use limits, AoE monster targeting, and prebuilt narration.
- `POST /api/combat/player-mental` — Resolves combat-usable mental mutations on the Mental Attack Matrix with encounter-use locks, `Anti-reflection` 25% backfire checks, `Mind Booster` MS bonus, `Force Field Generation` (`5d6`), `Absorption`, `Total Healing`, `Life Leech` AoE temp HP, `Death Field Generation` AoE + `1d20` caster incapacitation, `Cryokinesis`/`Pyrokinesis` escalating concentration streaks (`1d6` to `10d6`), `Molecular Disruption`, `Will Force`, `Mental Control over Physical State`, `Light Wave Manipulation`, `Teleportation`, and stun/control powers.
- `POST /api/combat/monster-turn` — Resolves living monsters' structured `combat_profile` routines on Matrix II / Mental Matrix with Powered Armor per-turn energy absorption, optional `companion_robot` target splitting (Energy Screen -> Chassis HP absorption, Mental/Poison/Radiation immunity, permanent destruction at 0 HP), monster `stunned_turns` skips, `tear_gas_turns` aim penalties, explorer evasion/AC buffs, `Light Wave` laser negation, `Physical`/`Mental Reflection`, `Anti-Radiation Serum`, `Energy Cloak`, `Pain Reducer`, `No Resistance to Poison`, strict `powered_armor_energy -> force_field_hp -> absorption_hp -> leeched_hp -> character_hp` absorption, `Hemophilia` bleeding ticks, `Regeneration` ticks, fearless/Android morale holds, and prebuilt narration.
- `POST /api/combat/companion-turn` — Executes the explorer's active companion robot's automatic combat turn (Medical Patch healing below 50% HP once per encounter, or Matrix II weapon attack with Sensor Targeting +1, stun riders, and 1978 quarter-HP subsystem degradation).
- `POST /api/combat/sync-companion` — Persists surviving companion robot HP, Energy Screen, kills, or permanent destruction onto a saved character sheet on Flee or Defeat.
- `POST /api/combat/use-inventory` — Uses or equips matched Combat Pack items from `character.inventory` across all 80 artifacts and common gear (`Mutation Bomb` AoE, grenades/bombs/missiles, `Medi-Kit`, `Stim Dose`, `Accelera Dose`, `Cur-In Dose`, `Pain Reducer`, `Mind Booster`, `Anti-Radiation Serum`, `Energy Cloak`, `Portent`, weapons, armor), supports stacked duplicate entries and optional `check_malfunction` 1d100 condition rolls, excludes `non_combat` items, and returns updated `usable_inventory`.
- `POST /api/combat/paralysis-check` — Resolves a per-round Constitution recovery check (`1d20 <= CN`) for a paralyzed explorer while attacks remain locked.
- `POST /api/combat/incapacitated-turn` — Steps an explorer through a turn of `Death Field Generation` incapacitation while attacks remain locked and monsters auto-attack.
- `POST /api/combat/rest-turn` — Lets an explorer sit out their attack to Catch Breath (1978 p.21: reduces weapon fatigue by 1 per rested turn, recovering an exhausted WC 0 weapon back to WC 1+) and take a `+1 AC` defensive guard while any active companion robot still fights automatically.
- `POST /api/combat/aftermath` — Awards 1978 XP, saves remaining HP and optional `companion_robot_state` (surviving HP/kills or permanent destruction), returns `experience_status`, and rolls 1d100 salvage (cloaking matched Ancient artifact identities until examined in the Artifact Lab).

### Wasteland Expedition, Living World & Survival Loop (`app/server/routers/expedition.py`, `app/server/routers/world.py`)
- `GET /api/world/codex?char_id=` — Returns the 2471 AD World Chronicle (5 eras), 8 Frontier Sector Atlas profiles, 6 atmospheric weather states, all 13 Cryptic Alliances (with live explorer standing, reaction modifiers, and 1978 lore verdicts), all 24 collectible Ancient Data-Slates (3 starter unlocked + explorer discoveries), and Haven Outpost NPC roster.
- `GET /api/expedition/{char_id}` — Returns active 37-hex sector state (auto-backfilling living landmarks, weather, duralloy highway, and sector contracts), Haven Outpost hub snapshot, active survival hazards, campaign journal, and saved explorer snapshot.
- `GET /api/expedition/{char_id}/haven` — Returns the living Haven Outpost hub state (4 Frontier NPCs with personalized greetings, live sector rumor broker, 3 dynamic Sector Contracts, Old Rustjaw's Curiosity Appraiser, Doc Vex's Field Apothecary, and Companion Robot repair quote).
- `POST /api/expedition/haven-action` — Executes Haven Outpost services (`talk_npc`, `hear_rumor`, `accept_contract`, `claim_contract`, `buy_supply`, `sell_curiosity`, `repair_companion`) when standing at Haven Outpost `(0, 0)`, revealing rumored POIs with map beacons, paying Domars & XP, unlocking lore, and logging to `campaign_journal`.
- `POST /api/expedition/campfire-moment` — Triggers an in-character Campfire Reflection (grounded in explorer mutations, defects, backstory, and Companion Robot banter) or a Wasteland Star-Chart Bearing pointing direction and hex distance toward the Sector Vault Spire.
- `POST /api/expedition/start` — Generates a deterministic 37-hex axial sector map covering all 7 canonical 1978 terrains, 84+ named landmarks, weather, duralloy highway, 3 Sector Contracts, and POIs (Haven Outpost, Ruin Caches, Cryptic Alliance Outposts, Radiation Hotspots, Ancient Medical Bunkers, and outer-ring Ancient Vault Objective), applying Companion Robot `sensor_targeting` 2-hex scouting radius.
- `POST /api/expedition/travel` — Moves to an adjacent hex, advances Watch/Day, shifts weather, lifts Fog of War, resolves POI/terrain/encounter/salvage (auto-rolling embedded domar pouches)/hazard/weird wasteland vignette events (Automated Mech-Land Farm, Civic Think-Tank Kiosk, Frozen Duralloy Convoy, Orbital Shuttle Pod, Mutant Caravan, Singing Crystal Gorge, Android Impostor, etc.) with panoramic scene art, faction-aware Cryptic Alliance envoys, Companion Robot radio banter, and character-aware Signature Mutation/Trait choices, appending to `campaign_journal`.
- `POST /api/expedition/scavenge` — Scavenges the current non-settlement hex (+1 Watch) for cloaked Ancient relics, Domars, medical supplies, or a GM-balanced lurking encounter/hazard.
- `POST /api/expedition/camp` — Rests overnight to Dawn (+1 Day), restores HP (`2d6` in settlements or with Companion Robot `medical_patch`, else `1d6`), generates an explorer campfire reflection, ticks pending mutations, and checks for GM-balanced night ambushes outside settlements.
- `POST /api/expedition/resolve-choice` — Resolves interactive field choices (`breach_vault`, `use_rejuv_bay`, `scavenge_bunker`, `accept_aid`, `trade_domars`, `parley`, `parley_alliance`, `evade`, `stage_override`, `slip_away`, `dismiss`, all `sig_*` Signature Mutation/Trait choices, and `vig_*` Weird Wasteland Vignette choices) with faction reputation updates, lore Data-Slate unlocks, Explorer Titles, and contract progress sync.
- `POST /api/expedition/end` — Ends the active expedition cleanly, logging a return-to-base entry in `campaign_journal` and clearing `expedition_state` while preserving all character XP, bonuses, inventory, mutations, companion robot, and journal entries.
- `POST /api/expedition/combat-return` — Syncs an expedition-wrapped Combat Arena result (`victory`, `fled`, or `defeat`) back to `expedition_state` and `campaign_journal` (keeping the map active on victory/flee, ending the expedition on defeat).
- `POST /api/expedition/survival/radiation` — Applies 1978 Radiation Matrix exposure directly to a saved explorer (accepting optional `prebuilt_matrix_result` from Referee Workbench to preserve exact rolled outcomes, plus `Anti-Radiation Serum` mitigation, `M` pending 7-day mutation queue, and `D` 20% defect survival vs 80% lethal) with narration and journal entry.
- `POST /api/expedition/survival/poison` — Applies 1978 Poison Matrix exposure directly to a saved explorer (accepting optional `prebuilt_matrix_result` from Referee Workbench), creating a 2-round Antidote Window on lethal `D` (which expires fatally if days pass untreated outside Stasis) or paralytic poison hazard.
- `POST /api/expedition/survival/antidote` — Treats an active poison hazard with Cur-In Dose (100% cure, 0 damage) or matched/mismatched intensity Antidote (1978 2-round window converting `D` to `2d6` damage, mismatched `50% - 10% * diff`).
- `POST /api/expedition/survival/medical` — Operates Ancient medical protocols (`rejuv_chamber`, `stasis_chamber`, `life_ray`, `manifest_mutations`) on a saved explorer and logs the result.
