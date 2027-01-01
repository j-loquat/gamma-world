"""Vintage 1978 Campaign Cartridges, Fractured-Timeline NG+, and Mutant Flora Generator.

Pure Python declarative registry and generator (zero FastAPI imports). All public
functions are deterministic when given an explicit ``random.Random`` instance and
never mutate caller-owned ``CharacterSheet`` objects.
"""

from __future__ import annotations

import copy
import random
import re
import zlib
from typing import Any

from app.engine.characters import CharacterSheet
from app.engine.data_store import GameData
from app.engine.dice import roll_dice

DEFAULT_CAMPAIGN_PRESET_ID = "apocalypse-signal-2471"
DEFAULT_CAMPAIGN_TITLE = "The 2471 Apocalypse Signal"

ALL_ALLIANCE_DISPLAY_NAMES: dict[str, str] = {
    "brotherhood-of-thought": "Brotherhood of Thought",
    "seekers": "Seekers",
    "knights-of-genetic-purity": "Knights of Genetic Purity",
    "friends-of-entropy": "Friends of Entropy",
    "the-iron-society": "The Iron Society",
    "zoopremisists": "Zoopremisists",
    "healers": "Healers",
    "restorationists": "Restorationists",
    "the-followers-of-the-voice": "Followers of the Voice",
    "the-ranks-of-the-fit": "The Ranks of the Fit",
    "the-archivists": "The Archivists",
    "the-radioactivists": "The Radioactivists",
    "the-created": "The Created",
}

APOCALYPSE_SIGNAL_CLOCK_SPECS: tuple[dict[str, Any], ...] = (
    {
        "id": "restorationist-archive-dig",
        "label": "Restorationist Archive Dig",
        "alliance_id": "restorationists",
        "target_sectors": ("sector-7-shattered-spire", "starport-omega-deadzone"),
        "alignment": "ambitious",
        "effect_summary": (
            "When complete (6/6), Restorationist hoarding adds a +15% artifact buy cost surcharge at the Trading Post."
        ),
        "active_modifiers": {"artifact_buy_surcharge_pct": 15},
    },
    {
        "id": "iron-society-blockade",
        "label": "Iron Society Blockade",
        "alliance_id": "the-iron-society",
        "target_sectors": ("rustbelt-deadlands", "old-metro-floodplain"),
        "alignment": "hostile",
        "effect_summary": (
            "When complete (6/6), Iron Society raids impose a +20% Haven Med-Bay supply cost surcharge."
        ),
        "active_modifiers": {"haven_supply_surcharge_pct": 20},
    },
    {
        "id": "purist-genetic-sweep",
        "label": "Purist Genetic Sweep",
        "alliance_id": "knights-of-genetic-purity",
        "target_sectors": ("bramble-verge", "cinder-ridge-sector"),
        "alignment": "hostile",
        "effect_summary": (
            "When complete (6/6), Purist patrols raise threat level to hot in Bramble Verge and Cinder Ridge."
        ),
        "active_modifiers": {"target_sector_threat": "hot"},
    },
    {
        "id": "archivist-relic-monopoly",
        "label": "Archivist Relic Monopoly",
        "alliance_id": "the-archivists",
        "target_sectors": ("glass-crater-basin", "starport-omega-deadzone"),
        "alignment": "ambitious",
        "effect_summary": (
            "When complete (6/6), Archivist price controls reduce curiosity sell payouts by -15%."
        ),
        "active_modifiers": {"curiosity_payout_penalty_pct": 15},
    },
    {
        "id": "brotherhood-relay-accord",
        "label": "Brotherhood Relay Accord",
        "alliance_id": "brotherhood-of-thought",
        "target_sectors": ("bramble-verge", "sector-7-shattered-spire"),
        "alignment": "cooperative",
        "effect_summary": (
            "When complete (6/6), Brotherhood couriers grant +10% bonus Domars on all Sector Contracts."
        ),
        "active_modifiers": {"contract_domars_bonus_pct": 10},
    },
    {
        "id": "voice-machine-awakening",
        "label": "Voice Machine Awakening",
        "alliance_id": "the-followers-of-the-voice",
        "target_sectors": ("mech-land-fringe-44", "rustbelt-deadlands"),
        "alignment": "ambitious",
        "effect_summary": (
            "When complete (6/6), awakened relay networks raise robotic threat alerts in Mech-Land Fringe 44 and Rustbelt Deadlands."
        ),
        "active_modifiers": {"robotic_threat_boost": True},
    },
)

APOCALYPSE_SIGNAL_FINALE_VAULT: dict[str, Any] = {
    "archetype_id": "apocalypse_core_finale",
    "title": "Starport Omega: The Apocalypse Core",
    "sector_id": "starport-omega-deadzone",
    "operational_state": "active",
    "operational_state_label": "Act IV Finale Vault",
    "operational_state_summary": (
        "Omega Clearance unlocks the blast-sealed starport beneath April 17, 2322. "
        "Override the Stage IV airlock, walk the Orbital Telemetry Hall, cross the Sentinel Gantry, "
        "and confront the Sealed Apocalypse Core."
    ),
    "security_stage": 4,
    "uses_plant_guardians": False,
    "rooms": (
        {
            "code": "R1",
            "role": "entry",
            "name": "Blast Apron Airlock (Stage IV Seal)",
            "description": (
                "Scorched shuttle blast doors tower beneath fused launch concrete. Your forged Omega Clearance "
                "transponder hums in sync with the Stage IV biometric lock."
            ),
            "scene_image": "/assets/images/scenes/finale-r1-blast-apron.webp",
        },
        {
            "code": "R2",
            "role": "corridor",
            "name": "2322 Orbital Telemetry Hall",
            "description": (
                "Ghostly phosphor holos replay the final telemetry of April 17, 2322: stalled orbital launches, "
                "blinding fusion blooms, and emergency lockdown codes echoing through cold steel."
            ),
            "scene_image": "/assets/images/scenes/finale-r2-telemetry-hall.webp",
        },
        {
            "code": "R3",
            "role": "auxiliary",
            "name": "Sentinel Gantry & Reactor Bridge",
            "description": (
                "Suspended catwalks span humming plasma conduits beneath sweeping turret eyes. Disabling this "
                "junction opens a safe extraction shaft — or a clear shot at the Apocalypse Core."
            ),
            "scene_image": "/assets/images/scenes/finale-r3-sentinel-gantry.webp",
        },
        {
            "code": "R4",
            "role": "core",
            "name": "The Sealed Apocalypse Core",
            "description": (
                "Inside an armored containment cradle sleeps the intact 2322 master archive of The Apocalypse. "
                "Conquer this chamber to decide the fate of 2471 AD."
            ),
            "scene_image": "/assets/images/scenes/finale-r4-apocalypse-core.webp",
        },
    ),
}

APOCALYPSE_SIGNAL_FINALE_CHOICES: tuple[dict[str, str], ...] = (
    {
        "choice": "seal_core",
        "label": "Seal the Apocalypse Core Forever",
        "victor_title": "Warden of the 2322 Seal",
        "image_url": "/assets/images/scenes/epilogue-seal-core.webp",
        "summary": "+1,000 XP, +300 Domars, pulls back all active hostile Faction Clocks (-2 segments).",
        "domars": "300",
        "headline": "The Apocalypse Core Sleeps Forever",
        "narrative": (
            "You drove the final lock-bolt through the 2322 cradle beneath Starport Omega and vented the launch "
            "keys into dead rock. No ambitious warlord or rogue relay will wake the fire that broke April 17th again. "
            "Across the frontier, scouts toast the Warden who closed the Black Years."
        ),
    },
    {
        "choice": "patron_handover",
        "label": "Transfer the Archive to Your Patron Alliance",
        "victor_title": "Herald of the New Order",
        "image_url": "/assets/images/scenes/epilogue-patron-handover.webp",
        "summary": "+1,000 XP, +400 Domars, +35 standing with your Patron Alliance.",
        "domars": "400",
        "headline": "A New Order Claims the 2322 Archive",
        "narrative": (
            "Couriers in encrypted banners descended the blast apron before dawn to haul the intact Starport Omega "
            "memory cores away under heavy escort. With your backing, your Patron Alliance commands the finest "
            "Pre-Cataclysm archive since the Great Disaster, reshaping the balance of 2471 AD."
        ),
    },
    {
        "choice": "haven_broadcast",
        "label": "Broadcast Golden Age Schematics to Haven",
        "victor_title": "Architect of the Dawn",
        "image_url": "/assets/images/scenes/epilogue-haven-broadcast.webp",
        "summary": "+1,000 XP, +250 Domars, upgrades Haven facilities toward Bastion of 2471.",
        "domars": "250",
        "headline": "Golden Age Schematics Flood the Frontier",
        "narrative": (
            "Instead of hoarding Starport Omega's secrets, you opened the orbital relay wide toward Haven Outpost. "
            "Blueprint packets for hydroponics, water filtration, and clean broadcast power cascaded across the "
            "palisade. Tomorrow morning, Haven Outpost wakes as a true beacon of a rebuilt world."
        ),
    },
)

MECH_LANDS_CLOCK_SPECS: tuple[dict[str, Any], ...] = (
    {
        "id": "created-chassis-uprising",
        "label": "Created Chassis Uprising",
        "alliance_id": "the-created",
        "target_sectors": ("mech-land-fringe-44", "rustbelt-deadlands"),
        "alignment": "hostile",
        "effect_summary": (
            "When complete (6/6), awakened Borg-Units raise robotic threat alerts in Mech-Land Fringe 44 and Rustbelt Deadlands."
        ),
        "active_modifiers": {"robotic_threat_boost": True},
    },
    {
        "id": "voice-master-link",
        "label": "Voice Master Link",
        "alliance_id": "the-followers-of-the-voice",
        "target_sectors": ("mech-land-fringe-44", "sector-7-shattered-spire"),
        "alignment": "ambitious",
        "effect_summary": (
            "When complete (6/6), Voice relay hijacks add a +15% artifact buy cost surcharge at the Trading Post."
        ),
        "active_modifiers": {"artifact_buy_surcharge_pct": 15},
    },
    {
        "id": "iron-foundry-siege",
        "label": "Iron Foundry Siege",
        "alliance_id": "the-iron-society",
        "target_sectors": ("rustbelt-deadlands", "cinder-ridge-sector"),
        "alignment": "hostile",
        "effect_summary": (
            "When complete (6/6), Iron Society raids impose a +20% Haven Med-Bay supply cost surcharge."
        ),
        "active_modifiers": {"haven_supply_surcharge_pct": 20},
    },
    {
        "id": "restorationist-override",
        "label": "Restorationist Override",
        "alliance_id": "restorationists",
        "target_sectors": ("old-metro-floodplain", "mech-land-fringe-44"),
        "alignment": "ambitious",
        "effect_summary": (
            "When complete (6/6), Restorationist salvage levies reduce curiosity sell payouts by -15%."
        ),
        "active_modifiers": {"curiosity_payout_penalty_pct": 15},
    },
    {
        "id": "archivist-code-vault",
        "label": "Archivist Code Vault",
        "alliance_id": "the-archivists",
        "target_sectors": ("sector-7-shattered-spire", "rustbelt-deadlands"),
        "alignment": "cooperative",
        "effect_summary": (
            "When complete (6/6), Archivist cipher support grants +10% bonus Domars on all Sector Contracts."
        ),
        "active_modifiers": {"contract_domars_bonus_pct": 10},
    },
    {
        "id": "seeker-emp-crusade",
        "label": "Seeker EMP Crusade",
        "alliance_id": "seekers",
        "target_sectors": ("mech-land-fringe-44", "glass-crater-basin"),
        "alignment": "hostile",
        "effect_summary": (
            "When complete (6/6), Seeker purge squads raise threat level to hot in Mech-Land Fringe 44 and Glass Crater Basin."
        ),
        "active_modifiers": {"target_sector_threat": "hot"},
    },
)

MECH_LANDS_FINALE_VAULT: dict[str, Any] = {
    "archetype_id": "master_agro_brain_citadel",
    "title": "Mech-Land Fringe 44: Master Agro-Brain Citadel",
    "sector_id": "mech-land-fringe-44",
    "operational_state": "active",
    "operational_state_label": "Act IV Finale Vault",
    "operational_state_summary": (
        "Bypass the rogue Think-Tank perimeter in Mech-Land Fringe 44. Cross the automated harvester yard, "
        "thread the live laser corridor, neutralize the Sentinel Gantry, and confront the Master Agro-Brain."
    ),
    "security_stage": 4,
    "uses_plant_guardians": False,
    "rooms": (
        {
            "code": "R1",
            "role": "entry",
            "name": "Harvester Assembly Yard (Stage IV Gate)",
            "description": (
                "Towering automated combine hulls stand motionless around a humming duralloy checkpoint. "
                "Blue optic arcs sweep your forged clearance badge across the rusted concrete apron."
            ),
            "scene_image": "/assets/images/scenes/poi-mech-land.webp",
        },
        {
            "code": "R2",
            "role": "corridor",
            "name": "Think-Tank Laser Conduit",
            "description": (
                "Mirror-slick ceramic walls channel pulsing crimson grid beams above servo patrol tracks. "
                "Synthesized chimes echo with harvest directives last updated in April 2322."
            ),
            "scene_image": "/assets/images/scenes/vault-laser-corridor.webp",
        },
        {
            "code": "R3",
            "role": "auxiliary",
            "name": "Sentinel Gantry & Borg Bay",
            "description": (
                "Suspended catwalks overlook cradle bays brimming with dormant Borg-Units and plasma bus bars. "
                "Severing the relay junction opens a clean extraction shaft or a shot at the Master Agro-Brain."
            ),
            "scene_image": "/assets/images/scenes/finale-r3-sentinel-gantry.webp",
        },
        {
            "code": "R4",
            "role": "core",
            "name": "Chamber of the Master Agro-Brain",
            "description": (
                "Banks of sapphire logic cylinders pulse beneath armored blast glass as the rogue Pre-Cataclysm "
                "Think-Tank marshals every harvester on the frontier. Decide the fate of the Mech-Lands."
            ),
            "scene_image": "/assets/images/scenes/vault-reactor-core.webp",
        },
    ),
}

MECH_LANDS_FINALE_CHOICES: tuple[dict[str, str], ...] = (
    {
        "choice": "seal_core",
        "label": "Purge the Master Agro-Brain",
        "victor_title": "Breaker of the Machine Grid",
        "image_url": "/assets/images/scenes/epilogue-seal-core.webp",
        "summary": "+1,000 XP, +300 Domars, pulls back all active hostile Faction Clocks (-2 segments).",
        "domars": "300",
        "headline": "The Rogue Machine Grid Falls Silent",
        "narrative": (
            "You drove the kill-switch deep into the Master Agro-Brain's core bus and purged centuries of runaway "
            "directive code. Across Mech-Land Fringe 44 and Rustbelt Deadlands, war-drones powered down mid-stride. "
            "Caravan scouts forever salute the Breaker who ended the mechanical uprising."
        ),
    },
    {
        "choice": "patron_handover",
        "label": "Grant Machine Sovereignty to Your Patron",
        "victor_title": "Voice of the Iron Dawn",
        "image_url": "/assets/images/scenes/epilogue-patron-handover.webp",
        "summary": "+1,000 XP, +400 Domars, +35 standing with your Patron Alliance.",
        "domars": "400",
        "headline": "Iron Sovereignty Changes Hands",
        "narrative": (
            "Encrypted command keys flashed across the Think-Tank console as your Patron Alliance claimed direct "
            "link to every automated chassis in the sector. Steel couriers march beside your banner now, ushering "
            "in an uncompromising Iron Dawn across 2471 AD."
        ),
    },
    {
        "choice": "haven_broadcast",
        "label": "Rewire Harvesters to Feed Haven",
        "victor_title": "Steward of the Mech-Lands",
        "image_url": "/assets/images/scenes/epilogue-haven-broadcast.webp",
        "summary": "+1,000 XP, +250 Domars, upgrades Haven facilities toward Bastion of 2471.",
        "domars": "250",
        "headline": "Automated Plows March Home to Haven",
        "narrative": (
            "Rather than wrecking the Think-Tank, you rewrote its primal harvest loops to serve Haven Outpost. "
            "Before dusk, gleaming cargo bots and soil-tillers rolled cleanly toward the palisade gates. "
            "Hungry years fade into memory beneath the Steward of the Mech-Lands."
        ),
    },
)

GREEN_TIDE_CLOCK_SPECS: tuple[dict[str, Any], ...] = (
    {
        "id": "zoopremisist-wild-bloom",
        "label": "Zoopremisist Wild Bloom",
        "alliance_id": "zoopremisists",
        "target_sectors": ("bramble-verge", "old-metro-floodplain"),
        "alignment": "ambitious",
        "effect_summary": (
            "When complete (6/6), aggressive mutant flora spreads, raising threat level to hot in Bramble Verge and Old Metro Floodplain."
        ),
        "active_modifiers": {"target_sector_threat": "hot"},
    },
    {
        "id": "purist-defoliant-burn",
        "label": "Purist Defoliant Burn",
        "alliance_id": "knights-of-genetic-purity",
        "target_sectors": ("bramble-verge", "cinder-ridge-sector"),
        "alignment": "hostile",
        "effect_summary": (
            "When complete (6/6), Purist chemical sweeps impose a +20% Haven Med-Bay supply cost surcharge."
        ),
        "active_modifiers": {"haven_supply_surcharge_pct": 20},
    },
    {
        "id": "entropy-blight-release",
        "label": "Entropy Blight Release",
        "alliance_id": "friends-of-entropy",
        "target_sectors": ("bramble-verge", "glass-crater-basin"),
        "alignment": "hostile",
        "effect_summary": (
            "When complete (6/6), blight-spoiled salvage reduces curiosity sell payouts by -15%."
        ),
        "active_modifiers": {"curiosity_payout_penalty_pct": 15},
    },
    {
        "id": "radioactivist-isotope-grove",
        "label": "Radioactivist Isotope Grove",
        "alliance_id": "the-radioactivists",
        "target_sectors": ("glass-crater-basin", "bramble-verge"),
        "alignment": "ambitious",
        "effect_summary": (
            "When complete (6/6), glowing spore groves add a +15% artifact buy cost surcharge at the Trading Post."
        ),
        "active_modifiers": {"artifact_buy_surcharge_pct": 15},
    },
    {
        "id": "healer-antitoxin-network",
        "label": "Healer Antitoxin Network",
        "alliance_id": "healers",
        "target_sectors": ("bramble-verge", "sector-7-shattered-spire"),
        "alignment": "cooperative",
        "effect_summary": (
            "When complete (6/6), Healer apothecary couriers grant +10% bonus Domars on all Sector Contracts."
        ),
        "active_modifiers": {"contract_domars_bonus_pct": 10},
    },
    {
        "id": "brotherhood-canopy-study",
        "label": "Brotherhood Canopy Study",
        "alliance_id": "brotherhood-of-thought",
        "target_sectors": ("bramble-verge", "old-metro-floodplain"),
        "alignment": "cooperative",
        "effect_summary": (
            "When complete (6/6), Brotherhood botanists grant +10% bonus Domars on all Sector Contracts."
        ),
        "active_modifiers": {"contract_domars_bonus_pct": 10},
    },
)

GREEN_TIDE_FINALE_VAULT: dict[str, Any] = {
    "archetype_id": "prime_seed_vault",
    "title": "Bramble Verge: The Prime Seed Vault",
    "sector_id": "bramble-verge",
    "operational_state": "depowered",
    "operational_state_label": "Act IV Finale Vault",
    "operational_state_summary": (
        "An unsealed 2322 botanical ark breathes beneath tangled duralloy roots. "
        "Push past living mutant flora guardians in every chamber to claim the Prime Seed Vault."
    ),
    "security_stage": 4,
    "uses_plant_guardians": True,
    "rooms": (
        {
            "code": "R1",
            "role": "entry",
            "name": "Overgrown Conservatory Gate",
            "description": (
                "Thick iron-hard vines pry wide a cracked greenhouse blast lock. Luminous pollen drifts "
                "through stagnant mist as roots groan beneath your boots."
            ),
            "scene_image": "/assets/images/scenes/sector-bramble-verge.webp",
        },
        {
            "code": "R2",
            "role": "corridor",
            "name": "Root-Split Hydroponic Gallery",
            "description": (
                "Dark glass trays spill bioluminescent creepers across dead service conduits. "
                "Sentient blossoms turn gently toward body heat and vibration."
            ),
            "scene_image": "/assets/images/scenes/vault-corridor-depowered.webp",
        },
        {
            "code": "R3",
            "role": "auxiliary",
            "name": "Botanical Telemetry Annex",
            "description": (
                "Cracked monitors display germination curves from April 2322 beside an overgrown extraction shaft. "
                "Clearing this deck secures safe exit — or direct entry into the Prime Seed Chamber."
            ),
            "scene_image": "/assets/images/scenes/vault-command-annex.webp",
        },
        {
            "code": "R4",
            "role": "core",
            "name": "The Prime Seed Core",
            "description": (
                "Wrapped inside pulsing luminous roots rests the master cryo-bank of Earth's 2322 biosphere. "
                "Overcome its sentient botanical guardian and decide the fate of the Green Tide."
            ),
            "scene_image": "/assets/images/scenes/vault-reactor-core.webp",
        },
    ),
}

GREEN_TIDE_FINALE_CHOICES: tuple[dict[str, str], ...] = (
    {
        "choice": "seal_core",
        "label": "Cryo-Seal the Prime Seed Vault",
        "victor_title": "Pruner of the Green Tide",
        "image_url": "/assets/images/scenes/epilogue-seal-core.webp",
        "summary": "+1,000 XP, +300 Domars, pulls back all active hostile Faction Clocks (-2 segments).",
        "domars": "300",
        "headline": "The Green Tide Recedes Beneath Frost",
        "narrative": (
            "Nitrogen frost screamed across the conservatory trays as you slammed the cryo-lock shut on the "
            "Prime Seed Vault. The runaway spores withered within hours across Bramble Verge, leaving traders "
            "to toast the Pruner who tamed the living forest."
        ),
    },
    {
        "choice": "patron_handover",
        "label": "Surrender the Botanical Ark to Your Patron",
        "victor_title": "Symbiont of the Canopy",
        "image_url": "/assets/images/scenes/epilogue-patron-handover.webp",
        "summary": "+1,000 XP, +400 Domars, +35 standing with your Patron Alliance.",
        "domars": "400",
        "headline": "The Canopy Mind Chooses a Patron",
        "narrative": (
            "Sealed cryo-canisters of living 2322 flora traveled under guarded banners out of Bramble Verge. "
            "Your Patron Alliance now commands bio-engineered crops, toxins, and healing sap unseen since "
            "before the Black Years, naming you Symbiont of the Canopy."
        ),
    },
    {
        "choice": "haven_broadcast",
        "label": "Cultivate Clean Crops for Haven Outpost",
        "victor_title": "Keeper of the Seed Ark",
        "image_url": "/assets/images/scenes/epilogue-haven-broadcast.webp",
        "summary": "+1,000 XP, +250 Domars, upgrades Haven facilities toward Bastion of 2471.",
        "domars": "250",
        "headline": "Clean Harvests Bloom Around Haven",
        "narrative": (
            "You carried uncorrupted grain, medicinal roots, and hardy orchard stock straight home to Haven Outpost. "
            "Within one season, emerald terraces crowned the palisade wall. Generations yet unborn will remember "
            "the Keeper who saved the Seed Ark."
        ),
    },
)

CAMPAIGN_PRESET_ORDER: tuple[str, ...] = (
    "apocalypse-signal-2471",
    "mech-lands-rebellion",
    "green-tide-bramble",
    "endless-frontier",
)

CAMPAIGN_PRESETS: dict[str, dict[str, Any]] = {
    "apocalypse-signal-2471": {
        "id": "apocalypse-signal-2471",
        "code": "GW-01",
        "module_label": "Classic Module I",
        "name": "The 2471 Apocalypse Signal",
        "default_title": "The 2471 Apocalypse Signal",
        "tagline": (
            "Trace the April 17, 2322 ghost transmission to Starport Omega before rival "
            "Cryptic Alliances unlock the Apocalypse Core."
        ),
        "cover_image": "/assets/images/scenes/sector-starport-omega.webp",
        "is_endless": False,
        "finale_sector_id": "starport-omega-deadzone",
        "act_titles": {
            1: "Act I: Static on the Duralloy Line",
            2: "Act II: Triangulating 2322",
            3: "Act III: The Faction Convergence",
            4: "Act IV: Starport Omega — The Apocalypse Core",
        },
        "clock_specs": APOCALYPSE_SIGNAL_CLOCK_SPECS,
        "finale_vault": APOCALYPSE_SIGNAL_FINALE_VAULT,
        "finale_choices": APOCALYPSE_SIGNAL_FINALE_CHOICES,
        "world_modifiers": {
            "robot_encounter_weight_bonus": 0.0,
            "energy_cell_salvage_bonus": False,
            "mutant_bloom_default": False,
        },
    },
    "mech-lands-rebellion": {
        "id": "mech-lands-rebellion",
        "code": "GW-02",
        "module_label": "Boxed Module II",
        "name": "Rebellion of the Mech-Lands",
        "default_title": "Rebellion of the Mech-Lands",
        "tagline": (
            "A rogue Pre-Cataclysm Think-Tank awakens dormant Borg-Units across Mech-Land Fringe 44 "
            "while machine cults and scrap barons race for the Master Agro-Brain."
        ),
        "cover_image": "/assets/images/scenes/poi-mech-land.webp",
        "is_endless": False,
        "finale_sector_id": "mech-land-fringe-44",
        "act_titles": {
            1: "Act I: Silent Harvesters",
            2: "Act II: Decoding the Think-Tank",
            3: "Act III: Siege of the Machine Grid",
            4: "Act IV: Mech-Land Fringe 44 — The Master Agro-Brain",
        },
        "clock_specs": MECH_LANDS_CLOCK_SPECS,
        "finale_vault": MECH_LANDS_FINALE_VAULT,
        "finale_choices": MECH_LANDS_FINALE_CHOICES,
        "world_modifiers": {
            "robot_encounter_weight_bonus": 0.25,
            "energy_cell_salvage_bonus": True,
            "mutant_bloom_default": False,
        },
    },
    "green-tide-bramble": {
        "id": "green-tide-bramble",
        "code": "GW-03",
        "module_label": "Boxed Module III",
        "name": "The Green Tide of Bramble Verge",
        "default_title": "The Green Tide of Bramble Verge",
        "tagline": (
            "An unsealed 2322 botanical ark spills sentient mutant flora across the frontier, "
            "awakening all 44 vegetable mutations of the Gamma World biosphere."
        ),
        "cover_image": "/assets/images/scenes/sector-bramble-verge.webp",
        "is_endless": False,
        "finale_sector_id": "bramble-verge",
        "act_titles": {
            1: "Act I: Spores on the Duralloy Wind",
            2: "Act II: Mapping the Canopy Mind",
            3: "Act III: The Botanical Schism",
            4: "Act IV: Bramble Verge — The Prime Seed Vault",
        },
        "clock_specs": GREEN_TIDE_CLOCK_SPECS,
        "finale_vault": GREEN_TIDE_FINALE_VAULT,
        "finale_choices": GREEN_TIDE_FINALE_CHOICES,
        "world_modifiers": {
            "robot_encounter_weight_bonus": 0.0,
            "energy_cell_salvage_bonus": False,
            "mutant_bloom_default": True,
        },
    },
    "endless-frontier": {
        "id": "endless-frontier",
        "code": "GW-∞",
        "module_label": "Module IV · Sandbox",
        "name": "Endless Frontier (2471 Sandbox)",
        "default_title": "Endless Frontier (2471 Sandbox)",
        "tagline": (
            "An infinite wasteland frontier with no fixed ending: scale Vault difficulty with each "
            "sector clear, track custom seed codes, and push veteran builds to the limit."
        ),
        "cover_image": "/assets/images/scenes/world-atlas-hero.webp",
        "is_endless": True,
        "finale_sector_id": None,
        "act_titles": {
            1: "Tier I: Uncharted Frontier",
            2: "Tier II: Veteran Trailblazer",
            3: "Tier III: Apex Pathfinder",
            4: "Tier IV: Legend of 2471",
        },
        "clock_specs": (),
        "finale_vault": None,
        "finale_choices": (),
        "world_modifiers": {
            "robot_encounter_weight_bonus": 0.0,
            "energy_cell_salvage_bonus": False,
            "mutant_bloom_default": False,
        },
    },
}

ALL_VICTOR_TITLES: tuple[str, ...] = (
    "Warden of the 2322 Seal",
    "Herald of the New Order",
    "Architect of the Dawn",
    "Breaker of the Machine Grid",
    "Voice of the Iron Dawn",
    "Steward of the Mech-Lands",
    "Pruner of the Green Tide",
    "Symbiont of the Canopy",
    "Keeper of the Seed Ark",
)

NG_PLUS_TIER_ORDER: tuple[str, ...] = ("standard", "veteran", "deathlands")

NG_PLUS_TIERS: dict[str, dict[str, Any]] = {
    "standard": {
        "id": "standard",
        "label": "Timeline I: Standard Frontier",
        "short_label": "Standard",
        "min_victor_titles": 0,
        "enemy_hp_mult": 1.0,
        "xp_mult": 1.0,
        "domars_mult": 1.0,
        "rad_intensity_bonus": 0,
        "vault_dc_bonus": 0,
        "description": "Canonical 1978 wasteland baseline. Always unlocked.",
    },
    "veteran": {
        "id": "veteran",
        "label": "Timeline II: Fractured Veteran (NG+1)",
        "short_label": "Veteran NG+1",
        "min_victor_titles": 1,
        "enemy_hp_mult": 1.25,
        "xp_mult": 1.25,
        "domars_mult": 1.25,
        "rad_intensity_bonus": 0,
        "vault_dc_bonus": 1,
        "description": "1.25x enemy HP, +1 Vault DC, 1.25x XP and Domars. Requires 1+ Campaign Victor Title.",
    },
    "deathlands": {
        "id": "deathlands",
        "label": "Timeline III: Apocalypse Deathlands (NG+2)",
        "short_label": "Deathlands NG+2",
        "min_victor_titles": 2,
        "enemy_hp_mult": 1.50,
        "xp_mult": 1.50,
        "domars_mult": 1.50,
        "rad_intensity_bonus": 1,
        "vault_dc_bonus": 2,
        "description": "1.50x enemy HP, +1 radiation intensity, +2 Vault DC, 1.50x XP and Domars. Requires 2+ Campaign Victor Titles.",
    },
}

OPTIONAL_RULES_MODIFIER_SPECS: tuple[dict[str, Any], ...] = (
    {
        "id": "harsh_wastes",
        "label": "Harsh Wastes",
        "badge": "+25% XP",
        "description": (
            "Wild camps without Haven shelter restore -2 HP (min 1) and Haven rest costs 10 Domars, "
            "in exchange for +25% bonus XP across combat and expeditions."
        ),
        "default": False,
    },
    {
        "id": "mutant_bloom",
        "label": "Mutant Bloom",
        "badge": "44 Flora Mutations",
        "description": (
            "Injects wild mutant flora encounters drawing from all 44 vegetable mutations in "
            "data/plant_mutations.json inside any campaign cartridge."
        ),
        "default": False,
    },
)

_ALL_SECTOR_IDS: tuple[str, ...] = (
    "sector-7-shattered-spire",
    "glass-crater-basin",
    "bramble-verge",
    "rustbelt-deadlands",
    "old-metro-floodplain",
    "cinder-ridge-sector",
    "mech-land-fringe-44",
    "starport-omega-deadzone",
)

_ENDLESS_CLOCK_TEMPLATES: tuple[dict[str, Any], ...] = (
    {
        "suffix": "relic-levy",
        "title_tail": "Relic Levy",
        "alignment": "ambitious",
        "active_modifiers": {"artifact_buy_surcharge_pct": 15},
        "effect_template": "When complete (6/6), {alliance} stockpiling adds a +15% artifact buy cost surcharge at the Trading Post.",
    },
    {
        "suffix": "supply-raids",
        "title_tail": "Supply Raids",
        "alignment": "hostile",
        "active_modifiers": {"haven_supply_surcharge_pct": 20},
        "effect_template": "When complete (6/6), {alliance} raids impose a +20% Haven Med-Bay supply cost surcharge.",
    },
    {
        "suffix": "sector-surge",
        "title_tail": "Border Surge",
        "alignment": "hostile",
        "active_modifiers": {"target_sector_threat": "hot"},
        "effect_template": "When complete (6/6), {alliance} patrols raise threat level to hot in target sectors.",
    },
    {
        "suffix": "market-controls",
        "title_tail": "Salvage Controls",
        "alignment": "ambitious",
        "active_modifiers": {"curiosity_payout_penalty_pct": 15},
        "effect_template": "When complete (6/6), {alliance} price controls reduce curiosity sell payouts by -15%.",
    },
    {
        "suffix": "courier-accord",
        "title_tail": "Courier Accord",
        "alignment": "cooperative",
        "active_modifiers": {"contract_domars_bonus_pct": 10},
        "effect_template": "When complete (6/6), {alliance} couriers grant +10% bonus Domars on all Sector Contracts.",
    },
    {
        "suffix": "relay-alert",
        "title_tail": "Relay Alert",
        "alignment": "ambitious",
        "active_modifiers": {"robotic_threat_boost": True},
        "effect_template": "When complete (6/6), {alliance} transmissions raise robotic threat alerts in target sectors.",
    },
)

_FLORA_ARCHETYPES: tuple[dict[str, Any], ...] = (
    {
        "slug_suffix": "spore-stalker-vine",
        "name": "Spore-Stalker Vine",
        "image_url": "/assets/images/creatures/crep-plant.png",
        "base_ac": 7,
        "base_hd": 3,
        "base_dmg": "1d6",
        "attack_name": "Lashing Vine",
        "attack_type": "melee",
        "flavor_kind": "tentacle",
    },
    {
        "slug_suffix": "iron-root-strangler",
        "name": "Iron-Root Strangler",
        "image_url": "/assets/images/creatures/blight.png",
        "base_ac": 5,
        "base_hd": 4,
        "base_dmg": "1d8",
        "attack_name": "Crushing Root",
        "attack_type": "melee",
        "flavor_kind": "tentacle",
    },
    {
        "slug_suffix": "aromatic-carnivore-bloom",
        "name": "Aromatic Carnivore Bloom",
        "image_url": "/assets/images/creatures/parn.png",
        "base_ac": 6,
        "base_hd": 3,
        "base_dmg": "1d8",
        "attack_name": "Snapping Petals",
        "attack_type": "melee",
        "flavor_kind": "bite",
    },
    {
        "slug_suffix": "canopy-lasher",
        "name": "Canopy Lasher",
        "image_url": "/assets/images/creatures/crep-plant.png",
        "base_ac": 6,
        "base_hd": 4,
        "base_dmg": "1d6",
        "attack_name": "Thorned Tendril",
        "attack_type": "melee",
        "flavor_kind": "sting",
    },
)

_INTENSITY_RE = re.compile(r"intensity\s+(\d+)", re.IGNORECASE)
_DAMAGE_DICE_RE = re.compile(r"(\d+d\d+(?:\s*[+-]\s*\d+)?)", re.IGNORECASE)


def get_campaign_preset(preset_id: str | None) -> dict[str, Any]:
    """Return a validated campaign preset dict, defaulting None/blank to ``apocalypse-signal-2471``."""
    key = str(preset_id or "").strip().lower() or DEFAULT_CAMPAIGN_PRESET_ID
    preset = CAMPAIGN_PRESETS.get(key)
    if preset is None:
        valid = ", ".join(CAMPAIGN_PRESET_ORDER)
        raise ValueError(f"Unknown campaign preset {preset_id!r}. Valid presets: {valid}.")
    return preset


def compute_endless_tier(endless_vaults_cleared: int) -> int:
    """Return 1-indexed Endless Frontier tier (`1 + vaults_cleared // 3`)."""
    return 1 + (max(0, int(endless_vaults_cleared)) // 3)


def compute_endless_reward_mult(endless_tier: int) -> float:
    """Return Endless Frontier XP & Domar multiplier (`+15%` per tier above Tier I)."""
    tier = max(1, int(endless_tier))
    return round(1.0 + 0.15 * (tier - 1), 4)


def parse_campaign_seed(
    seed_input: str | int | None,
    *,
    rng: random.Random | None = None,
) -> tuple[str | None, int]:
    """Parse an integer or human-readable seed code into ``(seed_code, positive_31bit_seed_int)``."""
    if seed_input is None:
        gen = rng if rng is not None else random.Random()
        return None, gen.randint(1, 0x7FFFFFFF)
    if isinstance(seed_input, bool):
        raise ValueError("seed_code must be a string, integer, or None.")
    if isinstance(seed_input, int):
        seed_int = (abs(int(seed_input)) & 0x7FFFFFFF) or 1978
        return str(seed_input), seed_int
    cleaned = str(seed_input).strip().upper()[:80]
    if not cleaned:
        gen = rng if rng is not None else random.Random()
        return None, gen.randint(1, 0x7FFFFFFF)
    seed_int = (zlib.crc32(cleaned.encode("utf-8")) & 0x7FFFFFFF) or 1978
    return cleaned, seed_int


def build_endless_clock_specs(seed_int: int) -> tuple[dict[str, Any], ...]:
    """Build a deterministic 6-clock deck from the 13 Cryptic Alliances seeded by ``seed_int``."""
    deck_rng = random.Random(int(seed_int) ^ 0xE24D1E55)
    alliance_ids = list(ALL_ALLIANCE_DISPLAY_NAMES.keys())
    deck_rng.shuffle(alliance_ids)
    chosen_alliances = alliance_ids[:6]
    specs: list[dict[str, Any]] = []
    for idx, aid in enumerate(chosen_alliances):
        tpl = _ENDLESS_CLOCK_TEMPLATES[idx]
        short_name = ALL_ALLIANCE_DISPLAY_NAMES[aid]
        sectors = tuple(deck_rng.sample(_ALL_SECTOR_IDS, 2))
        specs.append(
            {
                "id": f"endless-{aid}-{tpl['suffix']}",
                "label": f"{short_name.replace('The ', '')} {tpl['title_tail']}",
                "alliance_id": aid,
                "target_sectors": sectors,
                "alignment": tpl["alignment"],
                "effect_summary": tpl["effect_template"].format(alliance=short_name),
                "active_modifiers": copy.deepcopy(tpl["active_modifiers"]),
            }
        )
    return tuple(specs)


def get_preset_clock_specs(
    preset_id: str | None,
    *,
    seed_int: int | None = None,
) -> tuple[dict[str, Any], ...]:
    """Return the 6 canonical Faction Clock specs for a cartridge."""
    preset = get_campaign_preset(preset_id)
    if preset["is_endless"]:
        return build_endless_clock_specs(1978 if seed_int is None else int(seed_int))
    return preset["clock_specs"]


def get_preset_act_title(preset_id: str | None, act: int) -> str:
    """Return the cartridge-aware Act or Endless Tier title for ``act`` (1..4)."""
    preset = get_campaign_preset(preset_id)
    clamped = max(1, min(4, int(act or 1)))
    return str(preset["act_titles"][clamped])


def get_preset_finale_choices(preset_id: str | None) -> tuple[dict[str, str], ...]:
    """Return the 3 finale choice specs for a story cartridge (empty for Endless)."""
    preset = get_campaign_preset(preset_id)
    return preset["finale_choices"]


def get_preset_finale_vault(preset_id: str | None) -> dict[str, Any] | None:
    """Return the bespoke 4-room finale vault archetype for a story cartridge, or None."""
    preset = get_campaign_preset(preset_id)
    vault = preset.get("finale_vault")
    return copy.deepcopy(vault) if isinstance(vault, dict) else None


def get_earned_victor_titles(character: CharacterSheet | None) -> list[str]:
    """Return canonical Campaign Victor Titles earned by ``character`` in registry order."""
    if character is None:
        return []
    held = {str(t).strip() for t in (character.explorer_titles or []) if str(t).strip()}
    return [title for title in ALL_VICTOR_TITLES if title in held]


def count_victor_titles(character: CharacterSheet | None) -> int:
    """Count distinct canonical Campaign Victor Titles held by ``character``."""
    return len(get_earned_victor_titles(character))


def validate_ng_plus_tier(
    character: CharacterSheet | None,
    tier_id: str | None,
) -> dict[str, Any]:
    """Validate an NG+ tier ID and strictly enforce its Victor Title unlock requirement."""
    key = str(tier_id or "standard").strip().lower() or "standard"
    tier = NG_PLUS_TIERS.get(key)
    if tier is None:
        valid = ", ".join(NG_PLUS_TIER_ORDER)
        raise ValueError(f"Unknown ng_plus_tier {tier_id!r}. Valid tiers: {valid}.")
    required = int(tier["min_victor_titles"])
    earned = count_victor_titles(character)
    if earned < required:
        raise ValueError(
            f"{tier['label']} is locked: requires at least {required} Campaign Victor Title(s) "
            f"(this explorer has {earned}). Complete a campaign finale first to unlock it."
        )
    return dict(tier)


def normalize_rules_modifiers(
    preset_id: str | None,
    rules_modifiers: dict[str, Any] | None = None,
) -> dict[str, bool]:
    """Normalize optional custom campaign modifiers, enforcing cartridge defaults."""
    preset = get_campaign_preset(preset_id)
    raw = rules_modifiers if isinstance(rules_modifiers, dict) else {}
    return {
        "harsh_wastes": bool(raw.get("harsh_wastes", False)),
        "mutant_bloom": bool(raw.get("mutant_bloom", False))
        or bool(preset["world_modifiers"].get("mutant_bloom_default", False)),
    }


def _extract_plant_mutation_hint(mut: dict[str, Any]) -> dict[str, Any]:
    """Parse a 1978 vegetable mutation entry into clean mechanical combat hints."""
    name = str(mut.get("name") or "Unknown Plant Mutation").strip()
    desc = str(mut.get("description") or "").strip()
    low = f"{name} {desc}".lower()
    is_defect = bool(mut.get("isDefect", False))

    hint_parts: list[str] = []
    poison_intensity: int | None = None
    radiation_intensity: int | None = None
    extra_attack: dict[str, Any] | None = None

    int_match = _INTENSITY_RE.search(desc)
    parsed_int = int(int_match.group(1)) if int_match else None
    dice_match = _DAMAGE_DICE_RE.search(desc)
    parsed_dice = dice_match.group(1).replace(" ", "") if dice_match else None

    if "adaptation" in low:
        hint_parts.append("Adapts to resist repeated energy/beam modes")
    if "aromatic" in low:
        poison_intensity = max(3, min(18, parsed_int or 8))
        hint_parts.append(f"Luring scent (Intensity {poison_intensity} save)")
    if "spore" in low or "poison" in low or "toxic" in low:
        if "poison" in low or "toxic" in low or "spore" in low:
            poison_intensity = max(3, min(18, parsed_int or 8))
            hint_parts.append(f"Toxic spore/sap hazard (Intensity {poison_intensity})")
            if "spore" in low or "thorn" in low or "shooting" in low:
                extra_attack = {
                    "name": f"{name} Spray",
                    "count": 1,
                    "damage_dice": parsed_dice or "0",
                    "attack_type": "ranged",
                    "flavor_kind": "spore" if "spore" in low else "sting",
                    "poison_intensity": poison_intensity,
                    "poison_random": False,
                    "poison_paralytic": "paraly" in low,
                    "radiation_intensity": None,
                    "radiation_random": False,
                    "mental_attack_ms": None,
                    "special_note": desc[:200] or None,
                }
    if "acid" in low or "dissolving" in low:
        hint_parts.append(f"Acid sap ({parsed_dice or '1d6'} corrosion)")
        if extra_attack is None:
            extra_attack = {
                "name": "Dissolving Sap",
                "count": 1,
                "damage_dice": parsed_dice or "1d6",
                "attack_type": "ranged",
                "flavor_kind": "acid",
                "poison_intensity": None,
                "poison_random": False,
                "poison_paralytic": False,
                "radiation_intensity": None,
                "radiation_random": False,
                "mental_attack_ms": None,
                "special_note": desc[:200] or None,
            }
    if "radiated" in low or "radiation" in low:
        radiation_intensity = max(3, min(18, parsed_int or 7))
        hint_parts.append(f"Irradiated tissue (Intensity {radiation_intensity})")
    if "electrical" in low or "heat generation" in low or "sonic" in low:
        kind = "Electrical" if "electrical" in low else ("Heat" if "heat" in low else "Sonic")
        hint_parts.append(f"{kind} discharge ({parsed_dice or '2d6'})")
        if extra_attack is None:
            extra_attack = {
                "name": f"{kind} Discharge",
                "count": 1,
                "damage_dice": parsed_dice or "2d6",
                "attack_type": "special",
                "flavor_kind": "energy",
                "poison_intensity": None,
                "poison_random": False,
                "poison_paralytic": False,
                "radiation_intensity": None,
                "radiation_random": False,
                "mental_attack_ms": None,
                "special_note": desc[:200] or None,
            }
    if "physical reflection" in low:
        hint_parts.append("Reflects physical beam/projectile energy")
    if "barbed" in low or "razor" in low or "saw-edged" in low or "thorns" in low or "carnivorous" in low:
        hint_parts.append(f"Sharp/carnivorous strike ({parsed_dice or '1d8'})")
    if "squeeze" in low or "tangle" in low or "sucker" in low:
        hint_parts.append("Grapples and restrains prey vines")
    if "extra mutation" in low:
        hint_parts.append("Table directive: roll an extra vegetable mutation")
    if "pick any one" in low:
        hint_parts.append("Table directive: choose any concrete vegetable mutation")
    if is_defect and not hint_parts:
        hint_parts.append("Botanical defect (tactical vulnerability)")
    if not hint_parts:
        hint_parts.append(f"1978 vegetable trait ({mut.get('percentage') or 'flora'})")

    return {
        "number": mut.get("number"),
        "percentage": str(mut.get("percentage") or ""),
        "name": name,
        "is_defect": is_defect,
        "description": desc,
        "hint": "; ".join(hint_parts),
        "poison_intensity": poison_intensity,
        "radiation_intensity": radiation_intensity,
        "extra_attack": extra_attack,
    }


def _is_meta_plant_directive(mut: dict[str, Any]) -> bool:
    low = str(mut.get("name") or "").strip().lower()
    return "roll an extra mutation" in low or "pick any one mutation" in low


def roll_plant_mutations(
    data: GameData,
    count: int = 2,
    *,
    rng: random.Random | None = None,
    include_defect: bool = False,
) -> list[dict[str, Any]]:
    """Roll concrete 1978 vegetable mutations from ``data.plant_mutations``, handling meta directives."""
    generator = rng if rng is not None else random.Random()
    all_entries = [dict(m) for m in (data.plant_mutations or ()) if isinstance(m, dict)]
    if not all_entries:
        return []
    concrete_non_defects = [
        m for m in all_entries if not _is_meta_plant_directive(m) and not bool(m.get("isDefect", False))
    ]
    concrete_defects = [
        m for m in all_entries if not _is_meta_plant_directive(m) and bool(m.get("isDefect", False))
    ]
    if not concrete_non_defects:
        return []

    target = max(1, min(6, int(count)))
    picked: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    attempts = 0
    while len(picked) < target and attempts < 40:
        attempts += 1
        candidate = generator.choice(all_entries)
        low_name = str(candidate.get("name") or "").strip().lower()
        if "roll an extra mutation" in low_name:
            target = min(6, target + 1)
            continue
        if "pick any one mutation" in low_name:
            available = [m for m in concrete_non_defects if str(m.get("name") or "").strip().lower() not in seen_names]
            if available:
                chosen = generator.choice(available)
                seen_names.add(str(chosen.get("name") or "").strip().lower())
                picked.append(chosen)
            continue
        if bool(candidate.get("isDefect", False)):
            continue
        if low_name in seen_names:
            continue
        seen_names.add(low_name)
        picked.append(candidate)

    if len(picked) < min(count, len(concrete_non_defects)):
        for fallback in concrete_non_defects:
            low_name = str(fallback.get("name") or "").strip().lower()
            if low_name in seen_names:
                continue
            seen_names.add(low_name)
            picked.append(fallback)
            if len(picked) >= count:
                break

    if include_defect and concrete_defects:
        picked.append(generator.choice(concrete_defects))

    return picked


def build_mutant_flora_encounter(
    data: GameData,
    *,
    terrain: str = "forest",
    difficulty: int = 1,
    rng: random.Random | None = None,
    forced_mutations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Generate a playable Combat-Arena-compatible Mutant Flora creature using 1978 plant mutations."""
    generator = rng if rng is not None else random.Random()
    diff = max(1, min(5, int(difficulty or 1)))
    archetype = generator.choice(_FLORA_ARCHETYPES)
    include_defect = generator.random() < 0.35

    if forced_mutations is not None:
        raw_mutations = [dict(m) for m in forced_mutations if isinstance(m, dict)]
    else:
        raw_mutations = roll_plant_mutations(
            data,
            count=2 if diff <= 2 else 3,
            rng=generator,
            include_defect=include_defect,
        )

    parsed_traits = [_extract_plant_mutation_hint(m) for m in raw_mutations]
    hd = max(2, int(archetype["base_hd"]) + (diff - 1))
    ac = max(3, int(archetype["base_ac"]) - (1 if diff >= 3 else 0))
    hp = max(8, roll_dice(hd, 6, rng=generator) + (diff * 2))
    slug = f"mutant-flora-{archetype['slug_suffix']}-{generator.getrandbits(20):05x}"

    attacks: list[dict[str, Any]] = [
        {
            "name": str(archetype["attack_name"]),
            "count": 1,
            "damage_dice": str(archetype["base_dmg"]) if diff <= 2 else "1d8",
            "attack_type": str(archetype["attack_type"]),
            "flavor_kind": str(archetype["flavor_kind"]),
            "poison_intensity": None,
            "poison_random": False,
            "poison_paralytic": False,
            "radiation_intensity": None,
            "radiation_random": False,
            "mental_attack_ms": None,
            "special_note": None,
        }
    ]
    special_abilities: list[dict[str, str]] = []
    mut_names: list[str] = []
    for trait in parsed_traits:
        mut_names.append(trait["name"])
        special_abilities.append(
            {
                "name": trait["name"],
                "description": f"{trait['description']} [Mechanic: {trait['hint']}]",
            }
        )
        if trait["extra_attack"] is not None and len(attacks) < 3:
            attacks.append(trait["extra_attack"])
        elif trait["poison_intensity"] is not None and attacks[0]["poison_intensity"] is None:
            attacks[0]["poison_intensity"] = trait["poison_intensity"]
        elif trait["radiation_intensity"] is not None and attacks[0]["radiation_intensity"] is None:
            attacks[0]["radiation_intensity"] = trait["radiation_intensity"]

    if mut_names:
        title_name = f"{archetype['name']} ({mut_names[0]})"
    else:
        title_name = str(archetype["name"])

    return {
        "slug": slug,
        "name": title_name[:120],
        "base_species": "Mutant Plant",
        "is_custom": True,
        "is_mutant_flora": True,
        "terrain": str(terrain or "forest"),
        "image": archetype["image_url"],
        "image_url": archetype["image_url"],
        "description": (
            f"A sentient mutated flora specimen encountered in {terrain.replace('_', ' ')} terrain. "
            f"Exhibits 1978 vegetable mutations: {', '.join(mut_names) or 'wild overgrowth'}."
        ),
        "stats": {
            "number_appearing": "1",
            "armor_class": str(ac),
            "hit_dice": f"{hp} hit points",
            "hit_points": hp,
            "movement": "3",
        },
        "combat_profile": {
            "armor_class": ac,
            "hit_dice": hd,
            "mental_strength": 6 + min(6, diff),
            "dexterity": 9 + min(4, diff),
            "morale": 11,
            "attack_mode": "multi" if len(attacks) > 1 else "all",
            "attacks": attacks,
        },
        "special_abilities": special_abilities,
        "plant_mutations": [
            {
                "number": t["number"],
                "percentage": t["percentage"],
                "name": t["name"],
                "is_defect": t["is_defect"],
                "description": t["description"],
                "hint": t["hint"],
            }
            for t in parsed_traits
        ],
        "hp_rolled": hp,
    }


def get_campaign_presets_catalog(
    character: CharacterSheet | None = None,
) -> dict[str, Any]:
    """Return all 4 Vintage 1978 campaign cartridges, NG+ tiers with unlock status, and modifiers."""
    earned_names = get_earned_victor_titles(character)
    earned_count = len(earned_names)

    presets_list: list[dict[str, Any]] = []
    for pid in CAMPAIGN_PRESET_ORDER:
        preset = CAMPAIGN_PRESETS[pid]
        presets_list.append(
            {
                "id": preset["id"],
                "code": preset["code"],
                "module_label": preset["module_label"],
                "name": preset["name"],
                "tagline": preset["tagline"],
                "cover_image": preset["cover_image"],
                "is_endless": bool(preset["is_endless"]),
                "finale_sector_id": preset["finale_sector_id"],
                "finale_vault_title": (
                    preset["finale_vault"]["title"]
                    if isinstance(preset.get("finale_vault"), dict)
                    else None
                ),
                "act_titles": dict(preset["act_titles"]),
                "world_modifiers": copy.deepcopy(preset["world_modifiers"]),
                "clock_count": 6,
                "victor_titles": [c["victor_title"] for c in preset["finale_choices"]],
                "finale_choices": [
                    {
                        "choice": c["choice"],
                        "label": c["label"],
                        "victor_title": c["victor_title"],
                        "image_url": c["image_url"],
                        "summary": c["summary"],
                    }
                    for c in preset["finale_choices"]
                ],
                "default_rules_modifiers": normalize_rules_modifiers(pid, None),
            }
        )

    tiers_list: list[dict[str, Any]] = []
    for tid in NG_PLUS_TIER_ORDER:
        tier = NG_PLUS_TIERS[tid]
        req = int(tier["min_victor_titles"])
        tiers_list.append(
            {
                **dict(tier),
                "required_victor_titles": req,
                "unlocked": earned_count >= req,
            }
        )

    return {
        "presets": presets_list,
        "ng_plus_tiers": tiers_list,
        "modifiers": [copy.deepcopy(m) for m in OPTIONAL_RULES_MODIFIER_SPECS],
        "earned_victor_titles": earned_count,
        "earned_victor_title_names": earned_names,
        "all_victor_titles": list(ALL_VICTOR_TITLES),
    }
