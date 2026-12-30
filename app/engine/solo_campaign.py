"""Pure Python solo campaign lifecycle and campaign-scoped state engine.

No FastAPI imports. All public functions are deterministic when given an
explicit ``random.Random`` instance and never mutate caller-owned
``CharacterSheet`` instances.
"""

from __future__ import annotations

import copy
import random
import time
import uuid
from typing import Any

from app.engine.characters import CharacterSheet, InventoryItem, default_campaign_stats
from app.engine.experience import award_experience
from app.engine.inventory_state import (
    MAX_CURRENCY_VALUE,
    generate_item_uid,
    is_explorer_at_haven,
)

DEFAULT_CAMPAIGN_PRESET_ID = "apocalypse-signal-2471"
DEFAULT_CAMPAIGN_TITLE = "The 2471 Apocalypse Signal"
CAMPAIGN_SCHEMA_VERSION = 1
HAVEN_MAX_FACILITY_RANK = 3
HAVEN_MAX_TOTAL_RANKS = 15
MAX_WORLD_EVENTS = 25
MAX_JOURNAL_ENTRIES = 120
MAX_REMEMBERED_LANDMARKS = 6

HAVEN_FACILITY_IDS: tuple[str, ...] = (
    "med_bay",
    "solar_bench",
    "robot_bay",
    "watchtower",
    "archive_hearth",
)

HAVEN_FACILITY_SPECS: tuple[dict[str, Any], ...] = (
    {
        "id": "med_bay",
        "name": "Med-Bay & Apothecary",
        "patron": "Doc Vex & Cog",
        "image_url": "/assets/images/scenes/facility-med-bay.webp",
        "costs": (90, 180, 320),
        "rank_effects": (
            "R1: -20% Med-Bay supply prices; Rejuv-Chamber 40 Domars.",
            "R2: -30% Med-Bay supply prices; Rejuv-Chamber 35 Domars; free evacuation stabilization (min 25% HP on fallen_evac).",
            "R3: -50% Field Antidote & Anti-Radiation Serum, -35% other supplies; Rejuv-Chamber 25 Domars; -1 wilderness radiation intensity.",
        ),
    },
    {
        "id": "solar_bench",
        "name": "Solar Charger & Salvage Bench",
        "patron": "Old Rustjaw",
        "image_url": "/assets/images/scenes/facility-solar-bench.webp",
        "costs": (80, 170, 300),
        "rank_effects": (
            "R1: +10% curiosity payouts; -10% artifact repair cost.",
            "R2: +20% curiosity payouts; -25% artifact repair cost.",
            "R3: +30% curiosity payouts; -40% artifact repair cost; unlocks free Haven cell recharge.",
        ),
    },
    {
        "id": "robot_bay",
        "name": "Robot Servicing Bay",
        "patron": "Cog",
        "image_url": "/assets/images/scenes/facility-robot-bay.webp",
        "costs": (85, 175, 310),
        "rank_effects": (
            "R1: -25% companion robot repair cost; unlocks Tier 1 Modules.",
            "R2: -35% companion robot repair cost; free Energy Screen recharge on Haven rest; unlocks Tier 2 Modules.",
            "R3: -50% companion robot repair cost; free Energy Screen recharge on Haven rest; unlocks Tier 3 Modules.",
        ),
    },
    {
        "id": "watchtower",
        "name": "Watchtower & Recon Network",
        "patron": "Caravan Master Tilda",
        "image_url": "/assets/images/scenes/facility-watchtower.webp",
        "costs": (75, 160, 290),
        "rank_effects": (
            "R1: Rumors 50% off (8 Domars); +15% Sector Contract Domar payouts.",
            "R2: Auto-reveals 1 extra POI on deployment; rumors 50% off (8 Domars); +25% contract Domars.",
            "R3: Free rumors (0 Domars); +1 starting recon radius (min 2 solo, 3 with companion); +35% contract Domars.",
        ),
    },
    {
        "id": "archive_hearth",
        "name": "Archive Hearth & Relay Dish",
        "patron": "Shaman Orla",
        "image_url": "/assets/images/scenes/facility-archive-hearth.webp",
        "costs": (85, 175, 300),
        "rank_effects": (
            "R1: Exposes live Faction Clock threats & unlocks Faction Clock Disrupt/Support operations (55/45 Domars, ±1 segment).",
            "R2: -1 roll bonus on Chart B/C Artifact Examination at Haven Bench; cheaper Clock ops (40/35 Domars, ±1 segment).",
            "R3: -1 Chart B/C Haven Bench bonus; high-impact Clock ops (30/25 Domars, ±2 segments).",
        ),
    },
)

_HAVEN_FACILITY_BY_ID: dict[str, dict[str, Any]] = {
    spec["id"]: spec for spec in HAVEN_FACILITY_SPECS
}

PERMANENT_EXPLORER_FLAG_KEYS: tuple[str, ...] = (
    "starter_kit_claimed",
    "snovi_consumed",
    "has_rad_detector",
)

INITIAL_FACTION_CLOCK_SPECS: tuple[dict[str, Any], ...] = (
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

_CLOCK_SPEC_BY_ID: dict[str, dict[str, Any]] = {
    spec["id"]: spec for spec in INITIAL_FACTION_CLOCK_SPECS
}

_ALLIANCE_DISPLAY_NAMES: dict[str, str] = {
    "restorationists": "Restorationists",
    "the-iron-society": "The Iron Society",
    "knights-of-genetic-purity": "Knights of Genetic Purity",
    "the-archivists": "The Archivists",
    "brotherhood-of-thought": "Brotherhood of Thought",
    "the-followers-of-the-voice": "Followers of the Voice",
}

ALLIANCE_EMBLEM_URLS: dict[str, str] = {
    "brotherhood-of-thought": "/assets/images/alliances/brotherhood-of-thought.webp",
    "seekers": "/assets/images/alliances/seekers.webp",
    "knights-of-genetic-purity": "/assets/images/alliances/knights-of-genetic-purity.webp",
    "friends-of-entropy": "/assets/images/alliances/friends-of-entropy.webp",
    "the-iron-society": "/assets/images/alliances/the-iron-society.webp",
    "zoopremisists": "/assets/images/alliances/zoopremisists.webp",
    "healers": "/assets/images/alliances/healers.webp",
    "restorationists": "/assets/images/alliances/restorationists.webp",
    "the-followers-of-the-voice": "/assets/images/alliances/the-followers-of-the-voice.webp",
    "the-ranks-of-the-fit": "/assets/images/alliances/the-ranks-of-the-fit.webp",
    "the-archivists": "/assets/images/alliances/the-archivists.webp",
    "the-radioactivists": "/assets/images/alliances/the-radioactivists.webp",
    "the-created": "/assets/images/alliances/the-created.webp",
}

ALLIANCE_EMBLEM_GLYPHS: dict[str, str] = {
    "brotherhood-of-thought": "∞",
    "seekers": "☉",
    "knights-of-genetic-purity": "■",
    "friends-of-entropy": "†",
    "the-iron-society": "⚒",
    "zoopremisists": "🐾",
    "healers": "✚",
    "restorationists": "⚙",
    "the-followers-of-the-voice": "◈",
    "the-ranks-of-the-fit": "♛",
    "the-archivists": "❖",
    "the-radioactivists": "☢",
    "the-created": "⬡",
}


def resolve_alliance_emblem_url(alliance_id: str | None) -> str | None:
    """Return the static medallion WebP URL for an alliance ID, or None if unillustrated."""
    key = str(alliance_id or "").strip().lower()
    if not key:
        return None
    return ALLIANCE_EMBLEM_URLS.get(key)

_ARCHIVE_CLOCK_COSTS: dict[int, tuple[int, int, int]] = {
    # rank -> (disrupt_cost, support_cost, operation_power)
    0: (55, 45, 1),
    1: (55, 45, 1),
    2: (40, 35, 1),
    3: (30, 25, 2),
}

_SECTOR_ID_TO_NAME: dict[str, str] = {
    "sector-7-shattered-spire": "Sector 7: The Shattered Spire",
    "glass-crater-basin": "Glass Crater Basin",
    "bramble-verge": "Bramble Verge",
    "rustbelt-deadlands": "Rustbelt Deadlands",
    "old-metro-floodplain": "Old Metro Floodplain",
    "cinder-ridge-sector": "Cinder Ridge Sector",
    "mech-land-fringe-44": "Mech-Land Fringe 44",
    "starport-omega-deadzone": "Starport Omega Deadzone",
}

_SECTOR_NAME_TO_ID: dict[str, str] = {
    name.lower(): sid for sid, name in _SECTOR_ID_TO_NAME.items()
}

_DEADZONE_SECTOR_IDS: frozenset[str] = frozenset(
    {"glass-crater-basin", "starport-omega-deadzone"}
)

SECTOR_BOON_SPECS: dict[str, dict[str, str]] = {
    "sector-7-shattered-spire": {
        "id": "orbital-relay-telemetry",
        "name": "Orbital Relay Telemetry",
        "summary": "+1 bonus revealed POI on future deployments.",
    },
    "mech-land-fringe-44": {
        "id": "automated-ration-convoy",
        "name": "Automated Ration Convoy",
        "summary": "Delivers +1 Trail Rations to your pack after every field expedition.",
    },
    "glass-crater-basin": {
        "id": "trinitite-isotope-charts",
        "name": "Trinitite Isotope Charts",
        "summary": "-1 baseline radiation intensity in Deadzone sectors.",
    },
    "bramble-verge": {
        "id": "bioluminescent-herb-trails",
        "name": "Bioluminescent Herb Trails",
        "summary": "-15% Field Antidote and Medi-Kit prices at Haven.",
    },
    "rustbelt-deadlands": {
        "id": "salvaged-foundry-plates",
        "name": "Salvaged Foundry Plates",
        "summary": "-15% companion robot repair cost at Cog's Bay.",
    },
    "old-metro-floodplain": {
        "id": "submerged-cell-caches",
        "name": "Submerged Cell Caches",
        "summary": "+15 bonus salvage Domars upon returning from field runs.",
    },
    "cinder-ridge-sector": {
        "id": "highland-triage-network",
        "name": "Highland Triage Network",
        "summary": "-10 Domars Rejuv-Chamber fee at Haven Med-Bay.",
    },
    "starport-omega-deadzone": {
        "id": "omega-launch-telemetry",
        "name": "Omega Launch Telemetry",
        "summary": "+10% bonus XP on Vault discoveries.",
    },
}

DEFAULT_ACT_TITLE = "Act I: Static on the Duralloy Line"
DEFAULT_PROSPERITY_LABEL = "Frontier Camp"

ACT_TITLES: dict[int, str] = {
    1: "Act I: Static on the Duralloy Line",
    2: "Act II: Triangulating 2322",
    3: "Act III: The Faction Convergence",
    4: "Act IV: Starport Omega — The Apocalypse Core",
}
SIGNAL_FRAGMENTS_NEEDED = 3
NPC_QUEST_IDS: tuple[str, ...] = (
    "quest-tilda",
    "quest-orla",
    "quest-vex",
    "quest-rustjaw",
)
VALID_CONVERGENCE_PATHS: tuple[str, ...] = (
    "patron_alliance",
    "haven_coalition",
    "clock_sabotage",
)
VALID_FINALE_CHOICES: tuple[str, ...] = (
    "seal_core",
    "patron_handover",
    "haven_broadcast",
)
_STARTER_LORE_IDS: frozenset[str] = frozenset(
    {"slate-golden-age", "slate-apocalypse-2322", "slate-life-in-2471"}
)
_SIGNAL_FRAGMENT_TITLES: dict[str, str] = {
    "sector-7-shattered-spire": "Orbital Relay Burst — April 17 Vector",
    "glass-crater-basin": "Trinitite Pulse Log — First-Strike Echo",
    "bramble-verge": "Canopy Transponder — Bio-Vault Beacon",
    "rustbelt-deadlands": "Foundry Clockwork Sync — Carrier Tone",
    "old-metro-floodplain": "Sunken Concourse Ping — Transit Key",
    "cinder-ridge-sector": "Highland Bunker Cipher — Fallback Grid",
    "mech-land-fringe-44": "Agro-Brain Carrier — Star-Route Packet",
    "starport-omega-deadzone": "Launch Apron Telemetry — Omega Handshake",
}
_QUEST_ITEM_NOTES: dict[str, str] = {
    "Trail Rations": "Preserved wasteland travel rations (1 day).",
    "Field Antidote": "Wasteland emergency antitoxin for 1978 2-round poison windows.",
    "Medi-Kit": "Pre-Cataclysm trauma pack (restores 3d6 HP in combat or medical bay).",
    "Cur-In Dose": "Pre-Cataclysm universal poison cure (100% cure, 0 damage).",
    "Chemical Energy Cell": "Single-use 1978 chemical power cell.",
    "Solar Energy Cell": "Reusable solar cell (canonical sunlight recharge; not consumed).",
}
NPC_STORY_CHAIN_SPECS: tuple[dict[str, Any], ...] = (
    {
        "id": "quest-tilda",
        "title": "Tilda's Duralloy Charter",
        "patron": "Caravan Master Tilda",
        "stages": (
            {
                "stage": 1,
                "title": "First Trail Report",
                "objective": "Complete 1 field expedition",
                "reward_summary": "+60 Domars, +100 XP",
                "domars": 60,
                "xp": 100,
                "item": None,
                "bond_xp": 0,
                "unlock_slate": False,
            },
            {
                "stage": 2,
                "title": "Eyes on the Overpass",
                "objective": "Upgrade Watchtower to Rank 1+ OR deploy to 2 distinct sectors",
                "reward_summary": "+100 Domars, +150 XP (+15 Companion Bond XP if active)",
                "domars": 100,
                "xp": 150,
                "item": None,
                "bond_xp": 15,
                "unlock_slate": False,
            },
            {
                "stage": 3,
                "title": "Three-Sector Charter",
                "objective": "Clear Vaults in 3 distinct sectors",
                "reward_summary": "+180 Domars, +250 XP, +1 Trail Rations",
                "domars": 180,
                "xp": 250,
                "item": "Trail Rations",
                "bond_xp": 0,
                "unlock_slate": False,
            },
        ),
    },
    {
        "id": "quest-orla",
        "title": "Orla's Echoes of 2322",
        "patron": "Shaman Orla",
        "stages": (
            {
                "stage": 1,
                "title": "Voices in the Static",
                "objective": "Unlock 2 Data-Slates OR recover 1 Signal Fragment",
                "reward_summary": "+50 Domars, +120 XP",
                "domars": 50,
                "xp": 120,
                "item": None,
                "bond_xp": 0,
                "unlock_slate": False,
            },
            {
                "stage": 2,
                "title": "Raising the Relay Dish",
                "objective": "Upgrade Archive Hearth to Rank 1+",
                "reward_summary": "+90 Domars, +180 XP, unlocks 1 locked Data-Slate",
                "domars": 90,
                "xp": 180,
                "item": None,
                "bond_xp": 0,
                "unlock_slate": True,
            },
            {
                "stage": 3,
                "title": "The Triangulated Broadcast",
                "objective": "Reach Act III (Signal Triangulated)",
                "reward_summary": "+150 Domars, +300 XP",
                "domars": 150,
                "xp": 300,
                "item": None,
                "bond_xp": 0,
                "unlock_slate": False,
            },
        ),
    },
    {
        "id": "quest-vex",
        "title": "Doc Vex's Frontier Triage",
        "patron": "Doc Vex & Cog",
        "stages": (
            {
                "stage": 1,
                "title": "Field Clinic Foundations",
                "objective": "Upgrade Med-Bay OR Robot Bay to Rank 1+",
                "reward_summary": "+60 Domars, +100 XP, +1 Field Antidote",
                "domars": 60,
                "xp": 100,
                "item": "Field Antidote",
                "bond_xp": 0,
                "unlock_slate": False,
            },
            {
                "stage": 2,
                "title": "Proof Under Fire",
                "objective": "Win 2 combats OR survive 1 field expedition with hazards/steps >= 3",
                "reward_summary": "+95 Domars, +160 XP, +1 Medi-Kit",
                "domars": 95,
                "xp": 160,
                "item": "Medi-Kit",
                "bond_xp": 0,
                "unlock_slate": False,
            },
            {
                "stage": 3,
                "title": "Regional Beacon Hospital",
                "objective": "Reach Haven Prosperity Tier 2 (Regional Beacon)",
                "reward_summary": "+160 Domars, +250 XP, +1 Cur-In Dose",
                "domars": 160,
                "xp": 250,
                "item": "Cur-In Dose",
                "bond_xp": 0,
                "unlock_slate": False,
            },
        ),
    },
    {
        "id": "quest-rustjaw",
        "title": "Rustjaw's Relic Ledger",
        "patron": "Old Rustjaw",
        "stages": (
            {
                "stage": 1,
                "title": "First Honest Appraisal",
                "objective": "Identify 1 Ancient Relic OR sell 2 curiosities",
                "reward_summary": "+70 Domars, +100 XP",
                "domars": 70,
                "xp": 100,
                "item": None,
                "bond_xp": 0,
                "unlock_slate": False,
            },
            {
                "stage": 2,
                "title": "Power to the Bench",
                "objective": "Upgrade Solar Bench to Rank 1+",
                "reward_summary": "+110 Domars, +160 XP, +1 Chemical Energy Cell",
                "domars": 110,
                "xp": 160,
                "item": "Chemical Energy Cell",
                "bond_xp": 0,
                "unlock_slate": False,
            },
            {
                "stage": 3,
                "title": "Master Salvage Ledger",
                "objective": "Identify 3 Ancient Relics OR upgrade Solar Bench to Rank 2+",
                "reward_summary": "+190 Domars, +260 XP, +1 Solar Energy Cell",
                "domars": 190,
                "xp": 260,
                "item": "Solar Energy Cell",
                "bond_xp": 0,
                "unlock_slate": False,
            },
        ),
    },
)
_NPC_QUEST_BY_ID: dict[str, dict[str, Any]] = {
    spec["id"]: spec for spec in NPC_STORY_CHAIN_SPECS
}
_FINALE_CHOICE_SPECS: tuple[dict[str, str], ...] = (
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
EPILOGUE_SCENE_IMAGES: dict[str, str] = {
    spec["choice"]: spec["image_url"] for spec in _FINALE_CHOICE_SPECS
}
_FINALE_CHOICE_BY_ID: dict[str, dict[str, str]] = {
    spec["choice"]: spec for spec in _FINALE_CHOICE_SPECS
}


class CampaignConflictError(ValueError):
    """Raised on conflicting campaign lifecycle or campaign-scope operations (HTTP 409)."""


def _clock_status_for_segments(segments: int, max_segments: int = 6) -> str:
    if segments <= 0:
        return "dormant"
    if segments >= max_segments:
        return "completed"
    return "active"


def compute_haven_prosperity(haven_upgrades: dict[str, int] | None) -> dict[str, Any]:
    """Compute Haven Outpost prosperity tier and label from its 5 facility ranks (0..15)."""
    raw = haven_upgrades if isinstance(haven_upgrades, dict) else {}
    total_ranks = 0
    for fid in HAVEN_FACILITY_IDS:
        try:
            rank = int(raw.get(fid, 0) or 0)
        except (TypeError, ValueError):
            rank = 0
        total_ranks += max(0, min(HAVEN_MAX_FACILITY_RANK, rank))

    if total_ranks >= 9:
        tier, label = 3, "Bastion of 2471"
    elif total_ranks >= 5:
        tier, label = 2, "Regional Beacon"
    elif total_ranks >= 2:
        tier, label = 1, "Fortified Outpost"
    else:
        tier, label = 0, "Frontier Camp"

    return {
        "tier": tier,
        "label": label,
        "total_ranks": total_ranks,
        "max_ranks": HAVEN_MAX_TOTAL_RANKS,
    }


def _build_initial_faction_clocks() -> dict[str, dict[str, Any]]:
    return {
        spec["id"]: {
            "id": spec["id"],
            "label": spec["label"],
            "alliance_id": spec["alliance_id"],
            "segments": 0,
            "max_segments": 6,
            "status": "dormant",
            "alignment": spec["alignment"],
            "target_sectors": list(spec["target_sectors"]),
            "effect_summary": spec["effect_summary"],
            "active_modifiers": copy.deepcopy(spec["active_modifiers"]),
        }
        for spec in INITIAL_FACTION_CLOCK_SPECS
    }


def _build_initial_haven_upgrades() -> dict[str, int]:
    return {facility_id: 0 for facility_id in HAVEN_FACILITY_IDS}


def _build_initial_haven_prosperity() -> dict[str, Any]:
    return compute_haven_prosperity({})


def _build_initial_spine() -> dict[str, Any]:
    return {
        "act": 1,
        "act_title": ACT_TITLES[1],
        "signal_fragments": [],
        "completed_beats": [],
        "active_quests": [],
        "npc_quest_stages": {qid: 0 for qid in NPC_QUEST_IDS},
        "coalition_path": None,
        "omega_clearance": False,
        "finale_vault_cleared": False,
        "finale_choice": None,
        "finale_completed": False,
        "epilogue": None,
    }


def _short_uid(rng: random.Random | None, length: int = 10) -> str:
    if rng is not None:
        return "".join(rng.choice("0123456789abcdef") for _ in range(length))
    return uuid.uuid4().hex[:length]


def has_active_campaign(character: CharacterSheet | None) -> bool:
    """Return True strictly when the explorer has an active solo campaign."""
    if character is None:
        return False
    raw = character.solo_campaign
    if not isinstance(raw, dict) or not raw:
        return False
    status = str(raw.get("status") or "active").strip().lower()
    return status == "active"


def build_initial_solo_campaign(
    *,
    title: str | None = None,
    preset_id: str = DEFAULT_CAMPAIGN_PRESET_ID,
    rng: random.Random | None = None,
    now_ts: int | None = None,
) -> dict[str, Any]:
    """Construct a fresh schema-v1 solo campaign payload."""
    clean_title = (title or "").strip()[:120] or DEFAULT_CAMPAIGN_TITLE
    clean_preset = (preset_id or "").strip()[:80] or DEFAULT_CAMPAIGN_PRESET_ID
    started_at = int(now_ts) if now_ts is not None else int(time.time())
    campaign_id = f"cmp-{_short_uid(rng, 10)}"

    return {
        "schema_version": CAMPAIGN_SCHEMA_VERSION,
        "campaign_id": campaign_id,
        "preset_id": clean_preset,
        "title": clean_title,
        "status": "active",
        "campaign_revision": 1,
        "started_at": started_at,
        "campaign_day": 1,
        "factions": {
            "reputation": {},
            "patron_alliance_id": None,
            "clocks": _build_initial_faction_clocks(),
        },
        "haven_upgrades": _build_initial_haven_upgrades(),
        "haven_prosperity": _build_initial_haven_prosperity(),
        "frontier_memory": {
            "sectors": {},
            "world_events": [],
        },
        "spine": _build_initial_spine(),
    }


def get_active_campaign(character: CharacterSheet | None) -> dict[str, Any] | None:
    """Return a deep-copied active solo campaign with missing subkeys safely backfilled."""
    if not has_active_campaign(character):
        return None
    assert character is not None
    raw = copy.deepcopy(character.solo_campaign)
    assert isinstance(raw, dict)

    raw.setdefault("schema_version", CAMPAIGN_SCHEMA_VERSION)
    if not str(raw.get("campaign_id") or "").strip():
        raw["campaign_id"] = f"cmp-legacy-{uuid.uuid4().hex[:8]}"
    raw["preset_id"] = str(raw.get("preset_id") or "").strip() or DEFAULT_CAMPAIGN_PRESET_ID
    raw["title"] = str(raw.get("title") or "").strip() or DEFAULT_CAMPAIGN_TITLE
    raw["status"] = "active"
    raw["campaign_revision"] = max(1, int(raw.get("campaign_revision") or 1))
    raw["started_at"] = int(raw.get("started_at") or int(time.time()))
    raw["campaign_day"] = max(1, int(raw.get("campaign_day") or 1))

    factions = raw.get("factions") if isinstance(raw.get("factions"), dict) else {}
    raw_rep = factions.get("reputation") if isinstance(factions.get("reputation"), dict) else {}
    clean_rep: dict[str, int] = {}
    for k, v in raw_rep.items():
        key = str(k).strip().lower()
        if not key:
            continue
        try:
            clean_rep[key] = max(-100, min(100, int(v)))
        except (TypeError, ValueError):
            continue
    default_clocks = _build_initial_faction_clocks()
    existing_clocks = factions.get("clocks") if isinstance(factions.get("clocks"), dict) else {}
    merged_clocks: dict[str, Any] = {}
    for cid, default_clock in default_clocks.items():
        candidate = existing_clocks.get(cid)
        if isinstance(candidate, dict):
            merged = {**default_clock, **copy.deepcopy(candidate)}
            merged["id"] = cid
            merged["max_segments"] = max(1, int(merged.get("max_segments") or 6))
            merged["segments"] = max(0, min(merged["max_segments"], int(merged.get("segments") or 0)))
            merged["status"] = _clock_status_for_segments(merged["segments"], merged["max_segments"])
            merged["alignment"] = default_clock["alignment"]
            merged["target_sectors"] = list(default_clock["target_sectors"])
            merged["effect_summary"] = default_clock["effect_summary"]
            merged["active_modifiers"] = copy.deepcopy(default_clock["active_modifiers"])
            merged_clocks[cid] = merged
        else:
            merged_clocks[cid] = default_clock
    for cid, clock_data in existing_clocks.items():
        if cid not in merged_clocks and isinstance(clock_data, dict):
            merged_clocks[str(cid)] = copy.deepcopy(clock_data)
    patron = factions.get("patron_alliance_id")
    raw["factions"] = {
        "reputation": clean_rep,
        "patron_alliance_id": str(patron).strip().lower() if patron else None,
        "clocks": merged_clocks,
    }

    upgrades = raw.get("haven_upgrades") if isinstance(raw.get("haven_upgrades"), dict) else {}
    clean_upgrades = _build_initial_haven_upgrades()
    for fid in HAVEN_FACILITY_IDS:
        try:
            clean_upgrades[fid] = max(0, min(HAVEN_MAX_FACILITY_RANK, int(upgrades.get(fid, 0) or 0)))
        except (TypeError, ValueError):
            clean_upgrades[fid] = 0
    for fid, rank in upgrades.items():
        if fid not in clean_upgrades:
            try:
                clean_upgrades[str(fid)] = max(0, int(rank or 0))
            except (TypeError, ValueError):
                continue
    raw["haven_upgrades"] = clean_upgrades

    raw["haven_prosperity"] = compute_haven_prosperity(clean_upgrades)

    memory = raw.get("frontier_memory") if isinstance(raw.get("frontier_memory"), dict) else {}
    raw["frontier_memory"] = {
        "sectors": copy.deepcopy(memory.get("sectors")) if isinstance(memory.get("sectors"), dict) else {},
        "world_events": list(memory.get("world_events")) if isinstance(memory.get("world_events"), list) else [],
    }

    default_spine = _build_initial_spine()
    spine = raw.get("spine") if isinstance(raw.get("spine"), dict) else {}
    try:
        spine_act = max(1, min(4, int(spine.get("act") or default_spine["act"])))
    except (TypeError, ValueError):
        spine_act = 1
    raw_beats = spine.get("completed_beats") if isinstance(spine.get("completed_beats"), list) else []
    clean_beats: list[str] = []
    for b in raw_beats:
        bs = str(b or "").strip()
        if bs and bs not in clean_beats:
            clean_beats.append(bs)
    raw_stages = spine.get("npc_quest_stages") if isinstance(spine.get("npc_quest_stages"), dict) else {}
    clean_stages: dict[str, int] = {}
    for qid in NPC_QUEST_IDS:
        try:
            clean_stages[qid] = max(0, min(3, int(raw_stages.get(qid, 0) or 0)))
        except (TypeError, ValueError):
            clean_stages[qid] = 0
    raw_coalition = str(spine.get("coalition_path") or "").strip().lower()
    raw_finale = str(spine.get("finale_choice") or "").strip().lower()
    raw_epilogue = spine.get("epilogue")
    epilogue_copy: dict[str, Any] | None = None
    if isinstance(raw_epilogue, dict):
        epilogue_copy = copy.deepcopy(raw_epilogue)
        if not str(epilogue_copy.get("image_url") or "").strip():
            ep_choice = str(epilogue_copy.get("choice") or "").strip().lower()
            if ep_choice in EPILOGUE_SCENE_IMAGES:
                epilogue_copy["image_url"] = EPILOGUE_SCENE_IMAGES[ep_choice]
    raw["spine"] = {
        "act": spine_act,
        "act_title": str(spine.get("act_title") or ACT_TITLES.get(spine_act, DEFAULT_ACT_TITLE)),
        "signal_fragments": [
            copy.deepcopy(f)
            for f in (spine.get("signal_fragments") if isinstance(spine.get("signal_fragments"), list) else [])
            if isinstance(f, dict)
        ],
        "completed_beats": clean_beats,
        "active_quests": list(spine.get("active_quests")) if isinstance(spine.get("active_quests"), list) else [],
        "npc_quest_stages": clean_stages,
        "coalition_path": raw_coalition if raw_coalition in VALID_CONVERGENCE_PATHS else None,
        "omega_clearance": bool(spine.get("omega_clearance", False)),
        "finale_vault_cleared": bool(spine.get("finale_vault_cleared", False)),
        "finale_choice": raw_finale if raw_finale in VALID_FINALE_CHOICES else None,
        "finale_completed": bool(spine.get("finale_completed", False)),
        "epilogue": epilogue_copy,
    }

    return raw


def get_campaign_summary(character: CharacterSheet | None) -> dict[str, Any] | None:
    """Return a compact solo campaign summary, or None when no campaign is active."""
    campaign = get_active_campaign(character)
    if campaign is None or character is None:
        return None
    spine = campaign["spine"]
    rep_map = campaign["factions"]["reputation"]
    return {
        "campaign_id": campaign["campaign_id"],
        "preset_id": campaign["preset_id"],
        "title": campaign["title"],
        "status": campaign["status"],
        "campaign_revision": int(campaign["campaign_revision"]),
        "campaign_day": int(campaign["campaign_day"]),
        "act": int(spine["act"]),
        "act_title": str(spine["act_title"]),
        "haven_prosperity": copy.deepcopy(campaign["haven_prosperity"]),
        "faction_count": len(rep_map),
        "completed_sectors_count": len(character.completed_sectors or []),
    }


def get_campaign_faction_reputation(character: CharacterSheet | None) -> dict[str, int]:
    """Return campaign-scoped faction reputation, strictly {} outside an active campaign."""
    if not has_active_campaign(character):
        return {}
    campaign = get_active_campaign(character)
    if campaign is None:
        return {}
    return dict(campaign["factions"]["reputation"])


def extract_permanent_explorer_flags(character: CharacterSheet) -> dict[str, Any]:
    """Merge permanent explorer flags with legacy ``haven_state`` one-shot flags."""
    merged = (
        copy.deepcopy(character.explorer_flags)
        if isinstance(character.explorer_flags, dict)
        else {}
    )
    haven_state = character.haven_state if isinstance(character.haven_state, dict) else {}
    for key in PERMANENT_EXPLORER_FLAG_KEYS:
        if bool(merged.get(key)) or bool(haven_state.get(key)):
            merged[key] = True
    return merged


def strip_campaign_state_from_character(character: CharacterSheet) -> CharacterSheet:
    """Return a copy of ``character`` with all campaign-scoped state wiped cleanly.

    Preserves permanent explorer data including ``explorer_flags``, attributes,
    ``max_hp``, ``armor_class``, XP/milestones/bonuses, Domars, gold, stage ID,
    mutations, inventory, ``inventory_revision``, equipped gear, companions,
    ``explorer_titles``, origin, notes, backstory, portrait URL, generation log,
    and permanent ``haven_state`` idempotency guards (``released_companions`` and
    ``claimed_combat_ids``) when present.
    """
    working = character.model_copy(deep=True)
    permanent_flags = extract_permanent_explorer_flags(working)
    kept_haven_state: dict[str, Any] = {}
    if isinstance(working.haven_state, dict):
        for key in ("released_companions", "claimed_combat_ids"):
            if key in working.haven_state:
                kept_haven_state[key] = copy.deepcopy(working.haven_state[key])
    kept_hazards = [
        h
        for h in (working.active_hazards or [])
        if not (isinstance(h, dict) and str(h.get("kind") or "").strip().lower() == "stasis")
    ]
    stabilized_hp = max(1, int(working.current_hp)) if int(working.current_hp) <= 0 else int(working.current_hp)

    return working.model_copy(
        deep=True,
        update={
            "solo_campaign": None,
            "expedition_state": None,
            "faction_reputation": {},
            "completed_sectors": [],
            "campaign_journal": [],
            "campaign_stats": default_campaign_stats(),
            "discovered_lore": [],
            "haven_state": kept_haven_state,
            "explorer_flags": permanent_flags,
            "active_hazards": kept_hazards,
            "current_hp": stabilized_hp,
        },
    )


def start_solo_campaign(
    character: CharacterSheet,
    *,
    title: str | None = None,
    preset_id: str = DEFAULT_CAMPAIGN_PRESET_ID,
    rng: random.Random | None = None,
    now_ts: int | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Start a fresh solo campaign on a campaign-free explorer without mutating the caller sheet."""
    if has_active_campaign(character):
        raise CampaignConflictError(
            "An active solo campaign is already running for this explorer. End it before starting a new campaign."
        )

    cleaned = strip_campaign_state_from_character(character)
    campaign = build_initial_solo_campaign(
        title=title,
        preset_id=preset_id,
        rng=rng,
        now_ts=now_ts,
    )
    explorer_name = cleaned.name or "Explorer"
    opening_entry = {
        "id": f"jrnl-{_short_uid(rng, 8)}",
        "day": 1,
        "watch": 1,
        "watch_label": "Dawn",
        "hex_coord": "(0, 0)",
        "terrain": "clear",
        "event_type": "campaign_start",
        "title": f"Campaign Begun: {campaign['title']}",
        "flavor": (
            f"Static crackles down the duralloy relay mast overlooking Haven Outpost as "
            f"{explorer_name} signs the frontier charter. Act I of {campaign['title']} begins."
        ),
        "mechanics": (
            "Solo campaign initialized: Day 1 · Act I: Static on the Duralloy Line · "
            "Haven Outpost at Frontier Camp (Tier 0)."
        ),
    }

    updated = cleaned.model_copy(
        deep=True,
        update={
            "solo_campaign": campaign,
            "campaign_journal": [opening_entry],
            "faction_reputation": {},
        },
    )
    payload = {
        "started": True,
        "active": True,
        "can_start": False,
        "can_end": True,
        "campaign": copy.deepcopy(campaign),
    }
    return payload, updated


def end_solo_campaign(
    character: CharacterSheet,
    *,
    expected_revision: int | None = None,
    reason: str | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """End an explorer's active solo campaign and clear all campaign-scoped state."""
    if not has_active_campaign(character):
        raise CampaignConflictError(
            "This explorer does not have an active solo campaign to end."
        )
    active_campaign = get_active_campaign(character)
    assert active_campaign is not None
    current_rev = int(active_campaign["campaign_revision"])
    if expected_revision is not None and int(expected_revision) != current_rev:
        raise CampaignConflictError(
            f"Campaign revision mismatch (expected {expected_revision}, current {current_rev}). Refresh and try again."
        )

    previous_title = str(active_campaign.get("title") or DEFAULT_CAMPAIGN_TITLE)
    summary = get_campaign_summary(character)
    updated = strip_campaign_state_from_character(character)
    clean_reason = (reason or "").strip()[:160] or None

    payload = {
        "ended": True,
        "active": False,
        "can_start": True,
        "can_end": False,
        "previous_campaign_title": previous_title,
        "reason": clean_reason,
        "summary": summary,
        "preserved": [
            "Attributes, HP, AC & XP Milestones",
            "Mutations & Defects",
            "Domars, Gold & Stage I.D.",
            "Equipped Gear & Full Pack Inventory",
            "Companion Robot",
            "Backstory, Notes, Portrait & Explorer Titles",
            "Permanent Explorer Flags (Starter Kit, Snovi, Rad Detector)",
        ],
        "cleared": [
            "Campaign Progress, Act Spine & Signal Fragments",
            "Cryptic Alliance Faction Standings & Clocks",
            "Haven Outpost Upgrades, Prosperity & Debrief",
            "Active Wasteland Expedition & Hex Map",
            "Campaign Journal, Completed Sectors & Stats",
            "Campaign Data-Slates & Discovered Lore",
        ],
    }
    return payload, updated


def ensure_active_campaign_for_expedition(
    character: CharacterSheet,
    *,
    rng: random.Random | None = None,
) -> CharacterSheet:
    """Ensure ``character`` has an active solo campaign before launching an expedition.

    Unlike explicit ``start_solo_campaign``, this helper attaches a default
    campaign without stripping pre-existing explorer history or prepending an
    extra journal entry so direct expedition starts remain backward-compatible.
    """
    if has_active_campaign(character):
        return character.model_copy(deep=True)
    working = character.model_copy(deep=True)
    campaign = build_initial_solo_campaign(rng=rng)
    flags = extract_permanent_explorer_flags(working)
    return working.model_copy(
        deep=True,
        update={
            "solo_campaign": campaign,
            "explorer_flags": flags,
            "faction_reputation": {},
        },
    )


def _resolve_sector_id(sector_id: str | None = None, sector_name: str | None = None) -> str:
    raw_id = str(sector_id or "").strip().lower()
    if raw_id in _SECTOR_ID_TO_NAME:
        return raw_id
    raw_name = str(sector_name or "").strip().lower()
    if raw_name in _SECTOR_NAME_TO_ID:
        return _SECTOR_NAME_TO_ID[raw_name]
    if raw_id in _SECTOR_NAME_TO_ID:
        return _SECTOR_NAME_TO_ID[raw_id]
    return "sector-7-shattered-spire"


def _append_world_event(
    campaign: dict[str, Any],
    *,
    tag: str,
    headline: str,
    detail: str,
    sector_id: str | None = None,
    clock_id: str | None = None,
) -> dict[str, Any]:
    memory = campaign.setdefault("frontier_memory", {"sectors": {}, "world_events": []})
    events = list(memory.get("world_events") or [])
    event: dict[str, Any] = {
        "id": f"wev-{uuid.uuid4().hex[:8]}",
        "day": int(campaign.get("campaign_day") or 1),
        "tag": str(tag),
        "headline": str(headline),
        "detail": str(detail),
    }
    if sector_id:
        event["sector_id"] = str(sector_id)
    if clock_id:
        event["clock_id"] = str(clock_id)
    events.append(event)
    memory["world_events"] = events[-MAX_WORLD_EVENTS:]
    return event


def _prepend_campaign_journal(
    character: CharacterSheet,
    *,
    day: int,
    event_type: str,
    title: str,
    flavor: str,
    mechanics: str,
) -> list[dict[str, Any]]:
    existing = copy.deepcopy(character.campaign_journal or [])
    entry = {
        "id": f"jrnl-{uuid.uuid4().hex[:8]}",
        "day": max(1, int(day)),
        "watch": 1,
        "watch_label": "Dawn",
        "hex_coord": "(0, 0)",
        "terrain": "clear",
        "event_type": str(event_type),
        "title": str(title),
        "flavor": str(flavor),
        "mechanics": str(mechanics),
    }
    return [entry, *existing][:MAX_JOURNAL_ENTRIES]


def _ensure_sector_memory_entry(
    campaign: dict[str, Any],
    sector_id: str,
    sector_name: str | None = None,
) -> dict[str, Any]:
    memory = campaign.setdefault("frontier_memory", {"sectors": {}, "world_events": []})
    sectors = memory.setdefault("sectors", {})
    canonical_id = _resolve_sector_id(sector_id, sector_name)
    resolved_name = str(sector_name or _SECTOR_ID_TO_NAME.get(canonical_id) or canonical_id)
    boon_spec = copy.deepcopy(SECTOR_BOON_SPECS[canonical_id]) if canonical_id in SECTOR_BOON_SPECS else None
    existing = sectors.get(canonical_id)
    if isinstance(existing, dict):
        entry = copy.deepcopy(existing)
        entry.setdefault("sector_id", canonical_id)
        entry.setdefault("sector_name", resolved_name)
        entry.setdefault("times_deployed", 0)
        entry.setdefault("last_visited_day", None)
        entry.setdefault("vault_cleared", False)
        entry.setdefault("vault_installation_name", None)
        entry.setdefault("controlling_faction", None)
        entry.setdefault("threat_level", "contested")
        entry.setdefault("remembered_landmarks", [])
        entry.setdefault("boon_unlocked", bool(entry.get("vault_cleared")))
        entry.setdefault("sector_boon", boon_spec)
        return entry
    return {
        "sector_id": canonical_id,
        "sector_name": resolved_name,
        "times_deployed": 0,
        "last_visited_day": None,
        "vault_cleared": False,
        "vault_installation_name": None,
        "controlling_faction": None,
        "threat_level": "contested",
        "remembered_landmarks": [],
        "boon_unlocked": False,
        "sector_boon": boon_spec,
    }


def get_haven_upgrade_ranks(character: CharacterSheet | None) -> dict[str, int]:
    """Return normalized 0..3 ranks across Haven's 5 facilities (all 0 outside an active campaign)."""
    campaign = get_active_campaign(character)
    if campaign is None:
        return _build_initial_haven_upgrades()
    raw = campaign.get("haven_upgrades") or {}
    return {
        fid: max(0, min(HAVEN_MAX_FACILITY_RANK, int(raw.get(fid, 0) or 0)))
        for fid in HAVEN_FACILITY_IDS
    }


def get_completed_clock_ids(character: CharacterSheet | None) -> set[str]:
    """Return IDs of Faction Clocks at max segments (empty set outside an active campaign)."""
    campaign = get_active_campaign(character)
    if campaign is None:
        return set()
    clocks = campaign["factions"]["clocks"]
    completed: set[str] = set()
    for cid, clock in clocks.items():
        if not isinstance(clock, dict):
            continue
        max_seg = max(1, int(clock.get("max_segments") or 6))
        if int(clock.get("segments") or 0) >= max_seg:
            completed.add(str(cid))
    return completed


def get_unlocked_sector_boon_ids(character: CharacterSheet | None) -> set[str]:
    """Return IDs of unlocked Sector Boons across Persistent Frontier Memory."""
    campaign = get_active_campaign(character)
    if campaign is None:
        return set()
    sectors = campaign["frontier_memory"].get("sectors") or {}
    unlocked: set[str] = set()
    for sid, entry in sectors.items():
        if not isinstance(entry, dict):
            continue
        if bool(entry.get("boon_unlocked")) or bool(entry.get("vault_cleared")):
            boon = entry.get("sector_boon") or SECTOR_BOON_SPECS.get(str(sid))
            if isinstance(boon, dict) and boon.get("id"):
                unlocked.add(str(boon["id"]))
    return unlocked


def get_active_campaign_modifiers(character: CharacterSheet | None) -> dict[str, Any]:
    """Compute consolidated Haven, Clock, and Sector Boon modifiers (neutral at Rank 0 / inactive)."""
    ranks = get_haven_upgrade_ranks(character)
    completed_clocks = get_completed_clock_ids(character)
    boons = get_unlocked_sector_boon_ids(character)

    med_rank = ranks["med_bay"]
    solar_rank = ranks["solar_bench"]
    robot_rank = ranks["robot_bay"]
    watch_rank = ranks["watchtower"]
    archive_rank = ranks["archive_hearth"]

    supply_surcharge = 1.20 if "iron-society-blockade" in completed_clocks else 1.0
    curiosity_mult_solar = {0: 1.0, 1: 1.10, 2: 1.20, 3: 1.30}[solar_rank]
    curiosity_penalty = 0.85 if "archivist-relic-monopoly" in completed_clocks else 1.0
    repair_mult_solar = {0: 1.0, 1: 0.90, 2: 0.75, 3: 0.60}[solar_rank]
    artifact_buy_mult = 1.15 if "restorationist-archive-dig" in completed_clocks else 1.0
    robot_repair_mult_bay = {0: 1.0, 1: 0.75, 2: 0.65, 3: 0.50}[robot_rank]
    robot_repair_mult_boon = 0.85 if "salvaged-foundry-plates" in boons else 1.0
    contract_bonus_watch = {0: 0.0, 1: 0.15, 2: 0.25, 3: 0.35}[watch_rank]
    contract_bonus_clock = 0.10 if "brotherhood-relay-accord" in completed_clocks else 0.0

    rejuv_base = {0: 50, 1: 40, 2: 35, 3: 25}[med_rank]
    rejuv_boon_delta = -10 if "highland-triage-network" in boons else 0

    return {
        "ranks": ranks,
        "completed_clocks": completed_clocks,
        "boons": boons,
        "med_bay_rank": med_rank,
        "solar_bench_rank": solar_rank,
        "robot_bay_rank": robot_rank,
        "watchtower_rank": watch_rank,
        "archive_hearth_rank": archive_rank,
        "supply_surcharge_mult": supply_surcharge,
        "curiosity_payout_mult": curiosity_mult_solar * curiosity_penalty,
        "artifact_repair_mult": repair_mult_solar,
        "artifact_buy_mult": artifact_buy_mult,
        "robot_repair_mult": robot_repair_mult_bay * robot_repair_mult_boon,
        "contract_domars_mult": 1.0 + contract_bonus_watch + contract_bonus_clock,
        "rejuv_cost_domars": max(0, rejuv_base + rejuv_boon_delta),
        "rumor_cost_domars": 0 if watch_rank >= 3 else (8 if watch_rank >= 1 else 15),
        "starting_recon_radius_bonus": 1 if watch_rank >= 3 else 0,
        "bonus_deploy_pois": (1 if watch_rank >= 2 else 0) + (1 if "orbital-relay-telemetry" in boons else 0),
        "free_screen_recharge_on_rest": robot_rank >= 2,
        "evac_stabilization_active": med_rank >= 2,
        "wilderness_rad_reduction": 1 if med_rank >= 3 else 0,
        "deadzone_rad_reduction": 1 if "trinitite-isotope-charts" in boons else 0,
        "archive_bench_chart_bc_bonus": -1 if archive_rank >= 2 else 0,
        "ration_convoy_active": "automated-ration-convoy" in boons,
        "floodplain_salvage_bonus_domars": 15 if "submerged-cell-caches" in boons else 0,
        "vault_xp_mult": 1.10 if "omega-launch-telemetry" in boons else 1.0,
        "free_cell_recharge_unlocked": solar_rank >= 3,
        "has_iron_blockade": "iron-society-blockade" in completed_clocks,
        "has_archivist_monopoly": "archivist-relic-monopoly" in completed_clocks,
        "has_restorationist_dig": "restorationist-archive-dig" in completed_clocks,
        "has_brotherhood_accord": "brotherhood-relay-accord" in completed_clocks,
        "has_purist_sweep": "purist-genetic-sweep" in completed_clocks,
        "has_voice_awakening": "voice-machine-awakening" in completed_clocks,
    }


def compute_effective_supply_cost(
    base_cost: int,
    supply_id: str,
    character: CharacterSheet | None,
) -> int:
    """Compute effective Haven Med-Bay supply price with upgrades, boons, and clocks."""
    mods = get_active_campaign_modifiers(character)
    med_rank = mods["med_bay_rank"]
    sid = str(supply_id or "").strip().lower()
    if med_rank == 0:
        med_factor = 1.0
    elif med_rank == 1:
        med_factor = 0.80
    elif med_rank == 2:
        med_factor = 0.70
    else:
        med_factor = 0.50 if sid in ("field-antidote", "anti-radiation-serum") else 0.65

    boon_factor = (
        0.85
        if ("bioluminescent-herb-trails" in mods["boons"] and sid in ("field-antidote", "medi-kit"))
        else 1.0
    )
    surcharge = mods["supply_surcharge_mult"]
    if med_factor == 1.0 and boon_factor == 1.0 and surcharge == 1.0:
        return int(base_cost)
    return max(1, round(int(base_cost) * med_factor * boon_factor * surcharge))


def compute_effective_curiosity_offer(
    base_offer: int,
    character: CharacterSheet | None,
) -> int:
    """Compute effective Old Rustjaw curiosity payout with Solar Bench and Archivist clock."""
    mult = get_active_campaign_modifiers(character)["curiosity_payout_mult"]
    if abs(mult - 1.0) < 1e-9:
        return int(base_offer)
    return max(1, round(int(base_offer) * mult))


def compute_effective_robot_repair_cost(
    base_cost: int,
    character: CharacterSheet | None,
) -> int:
    """Compute effective companion robot repair cost with Robot Bay and Rustbelt boon."""
    if base_cost <= 0:
        return 0
    mult = get_active_campaign_modifiers(character)["robot_repair_mult"]
    if abs(mult - 1.0) < 1e-9:
        return int(base_cost)
    return max(1, round(int(base_cost) * mult))


def compute_effective_contract_domars(
    base_domars: int,
    character: CharacterSheet | None,
) -> int:
    """Compute effective Sector Contract Domar payout with Watchtower and Brotherhood clock."""
    mult = get_active_campaign_modifiers(character)["contract_domars_mult"]
    if abs(mult - 1.0) < 1e-9:
        return int(base_domars)
    return max(1, round(int(base_domars) * mult))


def get_haven_facility_catalog(character: CharacterSheet | None) -> list[dict[str, Any]]:
    """Return all 5 Haven Outpost upgradeable facility entries with live affordability."""
    active = has_active_campaign(character)
    at_haven = is_explorer_at_haven(character) if character is not None else False
    ranks = get_haven_upgrade_ranks(character)
    domars = int(character.domars) if character is not None else 0

    catalog: list[dict[str, Any]] = []
    for spec in HAVEN_FACILITY_SPECS:
        fid = spec["id"]
        rank = ranks[fid]
        next_cost = int(spec["costs"][rank]) if rank < HAVEN_MAX_FACILITY_RANK else None
        effects = list(spec["rank_effects"])
        catalog.append(
            {
                "id": fid,
                "name": spec["name"],
                "patron": spec["patron"],
                "image_url": str(spec["image_url"]),
                "rank": rank,
                "max_rank": HAVEN_MAX_FACILITY_RANK,
                "next_cost_domars": next_cost,
                "can_upgrade": bool(
                    active
                    and at_haven
                    and rank < HAVEN_MAX_FACILITY_RANK
                    and next_cost is not None
                    and domars >= next_cost
                ),
                "current_effect": effects[rank - 1] if rank >= 1 else "Not yet built (Rank 0).",
                "next_effect": effects[rank] if rank < HAVEN_MAX_FACILITY_RANK else "Maximum rank reached.",
                "rank_effects": effects,
            }
        )
    return catalog


def upgrade_haven_facility(
    character: CharacterSheet,
    facility_id: str,
    *,
    expected_revision: int | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Upgrade one of Haven Outpost's 5 facilities by 1 rank (pure, non-mutating)."""
    if not has_active_campaign(character):
        raise CampaignConflictError(
            "Start an active solo campaign before upgrading Haven Outpost facilities."
        )
    campaign = get_active_campaign(character)
    assert campaign is not None
    current_rev = int(campaign["campaign_revision"])
    if expected_revision is not None and int(expected_revision) != current_rev:
        raise CampaignConflictError(
            f"Campaign revision mismatch (expected {expected_revision}, current {current_rev}). Refresh and try again."
        )
    if not is_explorer_at_haven(character):
        raise ValueError(
            "Return to Haven Outpost (0, 0) before upgrading settlement facilities."
        )

    clean_fid = str(facility_id or "").strip().lower()
    spec = _HAVEN_FACILITY_BY_ID.get(clean_fid)
    if spec is None:
        valid_ids = ", ".join(HAVEN_FACILITY_IDS)
        raise ValueError(f"Unknown Haven facility {facility_id!r}. Valid IDs: {valid_ids}.")

    old_rank = max(0, min(HAVEN_MAX_FACILITY_RANK, int(campaign["haven_upgrades"].get(clean_fid, 0) or 0)))
    if old_rank >= HAVEN_MAX_FACILITY_RANK:
        raise ValueError(f"{spec['name']} is already at maximum rank ({HAVEN_MAX_FACILITY_RANK}).")

    cost = int(spec["costs"][old_rank])
    if int(character.domars) < cost:
        raise ValueError(
            f"Insufficient Domars: upgrading {spec['name']} to Rank {old_rank + 1} costs {cost} Domars "
            f"(you have {character.domars})."
        )

    new_rank = old_rank + 1
    old_prosperity = compute_haven_prosperity(campaign["haven_upgrades"])
    campaign["haven_upgrades"][clean_fid] = new_rank
    new_prosperity = compute_haven_prosperity(campaign["haven_upgrades"])
    campaign["haven_prosperity"] = new_prosperity
    campaign["campaign_revision"] = current_rev + 1

    effect_summary = str(spec["rank_effects"][new_rank - 1])
    if int(new_prosperity["tier"]) > int(old_prosperity["tier"]):
        _append_world_event(
            campaign,
            tag="HAVEN MILESTONE",
            headline=f"Haven Outpost Rises to {new_prosperity['label']}!",
            detail=(
                f"Upgrading {spec['name']} to Rank {new_rank} elevates Haven to Tier "
                f"{new_prosperity['tier']} ({new_prosperity['total_ranks']}/15 facility ranks)."
            ),
        )

    journal_entry_title = f"Haven Upgrade: {spec['name']} (Rank {new_rank})"
    updated_journal = _prepend_campaign_journal(
        character,
        day=int(campaign["campaign_day"]),
        event_type="settlement",
        title=journal_entry_title,
        flavor=(
            f"{spec['patron']} oversees crews bolting fresh duralloy and salvaging relays onto "
            f"Haven's {spec['name']}. {effect_summary}"
        ),
        mechanics=(
            f"Spent {cost} Domars to upgrade {spec['name']} to Rank {new_rank}/{HAVEN_MAX_FACILITY_RANK}. "
            f"Prosperity: {new_prosperity['label']} ({new_prosperity['total_ranks']}/{HAVEN_MAX_TOTAL_RANKS})."
        ),
    )
    updated_char = character.model_copy(
        deep=True,
        update={
            "domars": int(character.domars) - cost,
            "solo_campaign": campaign,
            "campaign_journal": updated_journal,
        },
    )
    spine_sync, updated_char = sync_campaign_spine_progress(updated_char)
    campaign = get_active_campaign(updated_char) or campaign
    result = {
        "upgraded": True,
        "facility_id": clean_fid,
        "facility_name": spec["name"],
        "new_rank": new_rank,
        "max_rank": HAVEN_MAX_FACILITY_RANK,
        "cost_domars": cost,
        "haven_prosperity": copy.deepcopy(new_prosperity),
        "effect_summary": effect_summary,
        "act_advanced": bool(spine_sync.get("act_advanced")),
        "new_act": spine_sync.get("new_act"),
        "spine_update": spine_sync,
        "spine_status": get_campaign_spine_status(updated_char),
        "campaign": copy.deepcopy(campaign),
    }
    return result, updated_char


def get_faction_clocks_view(character: CharacterSheet | None) -> list[dict[str, Any]]:
    """Return enriched regional Faction Clock views (empty list outside an active campaign)."""
    if not has_active_campaign(character):
        return []
    assert character is not None
    campaign = get_active_campaign(character)
    if campaign is None:
        return []

    at_haven = is_explorer_at_haven(character)
    archive_rank = max(0, min(HAVEN_MAX_FACILITY_RANK, int(campaign["haven_upgrades"].get("archive_hearth", 0) or 0)))
    disrupt_cost, support_cost, op_power = _ARCHIVE_CLOCK_COSTS[archive_rank]
    requires_hearth = archive_rank < 1
    domars = int(character.domars)
    clocks_map = campaign["factions"]["clocks"]

    view: list[dict[str, Any]] = []
    for spec in INITIAL_FACTION_CLOCK_SPECS:
        cid = spec["id"]
        c_state = clocks_map.get(cid) or {}
        max_seg = max(1, int(c_state.get("max_segments") or 6))
        segments = max(0, min(max_seg, int(c_state.get("segments") or 0)))
        status = _clock_status_for_segments(segments, max_seg)
        aid = spec["alliance_id"]
        view.append(
            {
                "id": cid,
                "label": spec["label"],
                "alliance_id": aid,
                "emblem": ALLIANCE_EMBLEM_GLYPHS.get(aid, "⚑"),
                "emblem_url": resolve_alliance_emblem_url(aid),
                "segments": segments,
                "max_segments": max_seg,
                "status": status,
                "alignment": spec["alignment"],
                "target_sectors": list(spec["target_sectors"]),
                "effect_summary": spec["effect_summary"],
                "can_disrupt": bool(at_haven and not requires_hearth and segments > 0 and domars >= disrupt_cost),
                "can_support": bool(at_haven and not requires_hearth and segments < max_seg and domars >= support_cost),
                "disrupt_cost_domars": disrupt_cost,
                "support_cost_domars": support_cost,
                "operation_power": op_power,
                "requires_archive_hearth": requires_hearth,
            }
        )
    return view


def _apply_clock_completion_to_sectors(
    campaign: dict[str, Any],
    spec: dict[str, Any],
) -> dict[str, Any]:
    """Update target sector memories and log a world event when a clock newly hits 6/6."""
    cid = str(spec["id"])
    aid = str(spec["alliance_id"])
    alliance_name = _ALLIANCE_DISPLAY_NAMES.get(aid, aid.replace("-", " ").title())
    sectors_map = campaign.setdefault("frontier_memory", {"sectors": {}, "world_events": []}).setdefault("sectors", {})
    for sid in spec["target_sectors"]:
        entry = _ensure_sector_memory_entry(campaign, sid)
        entry["controlling_faction"] = alliance_name
        if cid in ("purist-genetic-sweep", "iron-society-blockade", "voice-machine-awakening"):
            entry["threat_level"] = "hot"
        elif entry.get("threat_level") != "hot":
            entry["threat_level"] = "contested"
        sectors_map[sid] = entry
    return _append_world_event(
        campaign,
        tag="FACTION CLOCK",
        headline=f"{spec['label']} Completed (6/6)!",
        detail=str(spec["effect_summary"]),
        clock_id=cid,
        sector_id=str(spec["target_sectors"][0]) if spec.get("target_sectors") else None,
    )


def perform_faction_clock_action(
    character: CharacterSheet,
    clock_id: str,
    action: str,
    *,
    expected_revision: int | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Run an Archive Hearth Disrupt or Support counter-op against a regional Faction Clock."""
    if not has_active_campaign(character):
        raise CampaignConflictError(
            "Start an active solo campaign before running Faction Clock operations."
        )
    campaign = get_active_campaign(character)
    assert campaign is not None
    current_rev = int(campaign["campaign_revision"])
    if expected_revision is not None and int(expected_revision) != current_rev:
        raise CampaignConflictError(
            f"Campaign revision mismatch (expected {expected_revision}, current {current_rev}). Refresh and try again."
        )
    if not is_explorer_at_haven(character):
        raise ValueError(
            "Return to Haven Outpost (0, 0) to coordinate Archive Hearth clock operations."
        )

    archive_rank = max(0, min(HAVEN_MAX_FACILITY_RANK, int(campaign["haven_upgrades"].get("archive_hearth", 0) or 0)))
    if archive_rank < 1:
        raise ValueError(
            "Upgrade Archive Hearth & Relay Dish to Rank 1 at Haven Outpost to unlock Faction Clock Disrupt/Support operations."
        )

    clean_clock_id = str(clock_id or "").strip().lower()
    spec = _CLOCK_SPEC_BY_ID.get(clean_clock_id)
    if spec is None:
        raise ValueError(f"Unknown faction clock {clock_id!r}.")

    clean_action = str(action or "").strip().lower()
    if clean_action not in ("disrupt", "support"):
        raise ValueError(f"Unsupported clock action {action!r}. Expected 'disrupt' or 'support'.")

    clock_state = campaign["factions"]["clocks"][clean_clock_id]
    old_segments = int(clock_state.get("segments") or 0)
    max_segments = max(1, int(clock_state.get("max_segments") or 6))
    disrupt_cost, support_cost, op_power = _ARCHIVE_CLOCK_COSTS[archive_rank]

    if clean_action == "disrupt":
        if old_segments <= 0:
            raise ValueError(f"{spec['label']} is already dormant (0/{max_segments}) and cannot be disrupted further.")
        cost = disrupt_cost
        rep_delta = -5
        target_segments = max(0, old_segments - op_power)
    else:
        if old_segments >= max_segments:
            raise ValueError(f"{spec['label']} is already completed ({max_segments}/{max_segments}) and cannot be supported further.")
        cost = support_cost
        rep_delta = 8
        target_segments = min(max_segments, old_segments + op_power)

    if int(character.domars) < cost:
        raise ValueError(
            f"Insufficient Domars: {clean_action}ing {spec['label']} costs {cost} Domars "
            f"(you have {character.domars})."
        )

    actual_delta = target_segments - old_segments
    new_status = _clock_status_for_segments(target_segments, max_segments)
    clock_state["segments"] = target_segments
    clock_state["status"] = new_status

    aid = str(spec["alliance_id"]).strip().lower()
    rep_map = dict(campaign["factions"]["reputation"])
    rep_map[aid] = max(-100, min(100, int(rep_map.get(aid, 0)) + rep_delta))
    campaign["factions"]["reputation"] = rep_map
    if clean_action == "disrupt":
        beats = list(campaign["spine"].get("completed_beats") or [])
        if "clock_disrupted" not in beats:
            beats.append("clock_disrupted")
        campaign["spine"]["completed_beats"] = beats
    campaign["campaign_revision"] = current_rev + 1

    alliance_name = _ALLIANCE_DISPLAY_NAMES.get(aid, aid.replace("-", " ").title())
    verb = "Disrupted" if clean_action == "disrupt" else "Supported"
    summary = (
        f"{verb} {spec['label']} ({old_segments} -> {target_segments}/{max_segments}, {new_status}) "
        f"for {cost} Domars. {alliance_name} standing {rep_delta:+d} ({rep_map[aid]:+d})."
    )
    if new_status == "completed" and old_segments < max_segments:
        _apply_clock_completion_to_sectors(campaign, spec)
    else:
        _append_world_event(
            campaign,
            tag="CLOCK OP",
            headline=f"{verb}: {spec['label']} ({target_segments}/{max_segments})",
            detail=summary,
            clock_id=clean_clock_id,
        )

    updated_journal = _prepend_campaign_journal(
        character,
        day=int(campaign["campaign_day"]),
        event_type="alliance",
        title=f"Relay Op: {verb} {spec['label']}",
        flavor=(
            f"Shaman Orla locks Haven's relay dish onto the frontier frequencies as your agents "
            f"{clean_action} {spec['label']} across the outer sectors."
        ),
        mechanics=summary,
    )
    updated_char = character.model_copy(
        deep=True,
        update={
            "domars": int(character.domars) - cost,
            "solo_campaign": campaign,
            "faction_reputation": dict(rep_map),
            "campaign_journal": updated_journal,
        },
    )
    result = {
        "acted": True,
        "clock_id": clean_clock_id,
        "action": clean_action,
        "delta": actual_delta,
        "new_segments": target_segments,
        "max_segments": max_segments,
        "status": new_status,
        "cost_domars": cost,
        "reputation_delta": rep_delta,
        "summary": summary,
        "campaign": copy.deepcopy(campaign),
    }
    return result, updated_char


def advance_faction_clocks_after_expedition(
    character: CharacterSheet,
    *,
    sector_id: str,
    objective_completed: bool,
    vault_faction_id: str | None = None,
    rng: random.Random | None = None,
) -> tuple[list[dict[str, Any]], CharacterSheet]:
    """Deterministically advance 1-2 regional Faction Clocks after a field expedition."""
    del rng  # Deterministic priority ordering ensures repeatable outcomes across tests.
    if not has_active_campaign(character):
        return [], character.model_copy(deep=True)
    campaign = get_active_campaign(character)
    assert campaign is not None

    canonical_sector = _resolve_sector_id(sector_id)
    clocks_map = campaign["factions"]["clocks"]
    rep_map = campaign["factions"]["reputation"]
    changes: list[dict[str, Any]] = []
    skipped_ids: set[str] = set()

    # Clearing a Vault manned by a faction sets that faction's clock back by 1 instead of advancing it.
    if objective_completed and vault_faction_id:
        vfid = str(vault_faction_id).strip().lower()
        for spec in INITIAL_FACTION_CLOCK_SPECS:
            if spec["alliance_id"] != vfid:
                continue
            cid = spec["id"]
            c_state = clocks_map[cid]
            old_seg = int(c_state.get("segments") or 0)
            max_seg = max(1, int(c_state.get("max_segments") or 6))
            skipped_ids.add(cid)
            if old_seg > 0:
                new_seg = old_seg - 1
                new_status = _clock_status_for_segments(new_seg, max_seg)
                c_state["segments"] = new_seg
                c_state["status"] = new_status
                changes.append(
                    {
                        "clock_id": cid,
                        "label": spec["label"],
                        "action": "setback",
                        "delta": -1,
                        "new_segments": new_seg,
                        "max_segments": max_seg,
                        "status": new_status,
                        "completed_now": False,
                    }
                )
                _append_world_event(
                    campaign,
                    tag="VAULT SETBACK",
                    headline=f"{spec['label']} Set Back ({new_seg}/{max_seg})",
                    detail=f"Clearing a manned outpost stalled {spec['label']} operations.",
                    clock_id=cid,
                    sector_id=canonical_sector,
                )

    candidates_primary: list[dict[str, Any]] = []
    candidates_negative: list[dict[str, Any]] = []
    candidates_other: list[dict[str, Any]] = []
    brotherhood_spec: dict[str, Any] | None = None

    for spec in INITIAL_FACTION_CLOCK_SPECS:
        cid = spec["id"]
        if cid in skipped_ids:
            continue
        c_state = clocks_map[cid]
        old_seg = int(c_state.get("segments") or 0)
        max_seg = max(1, int(c_state.get("max_segments") or 6))
        if old_seg >= max_seg:
            continue
        aid = spec["alliance_id"]
        if cid == "brotherhood-relay-accord":
            brotherhood_spec = spec
        if canonical_sector in spec["target_sectors"]:
            candidates_primary.append(spec)
        elif int(rep_map.get(aid, 0)) < 0:
            candidates_negative.append(spec)
        else:
            candidates_other.append(spec)

    chosen: list[dict[str, Any]] = []
    ordered_pool = [*candidates_primary, *candidates_negative, *candidates_other]
    if ordered_pool:
        chosen.append(ordered_pool[0])

    # Advance Brotherhood accord as a 2nd clock when rep >= 10, else pick a second priority clock if available.
    if (
        brotherhood_spec is not None
        and int(rep_map.get("brotherhood-of-thought", 0)) >= 10
        and all(s["id"] != brotherhood_spec["id"] for s in chosen)
    ):
        chosen.append(brotherhood_spec)
    elif len(candidates_primary) >= 2:
        chosen.append(candidates_primary[1])
    elif candidates_negative and all(s["id"] != candidates_negative[0]["id"] for s in chosen):
        chosen.append(candidates_negative[0])

    for spec in chosen[:2]:
        cid = spec["id"]
        c_state = clocks_map[cid]
        old_seg = int(c_state.get("segments") or 0)
        max_seg = max(1, int(c_state.get("max_segments") or 6))
        new_seg = min(max_seg, old_seg + 1)
        new_status = _clock_status_for_segments(new_seg, max_seg)
        completed_now = new_seg >= max_seg and old_seg < max_seg
        c_state["segments"] = new_seg
        c_state["status"] = new_status
        change_rec: dict[str, Any] = {
            "clock_id": cid,
            "label": spec["label"],
            "action": "advance",
            "delta": new_seg - old_seg,
            "new_segments": new_seg,
            "max_segments": max_seg,
            "status": new_status,
            "completed_now": completed_now,
        }
        if completed_now:
            ev = _apply_clock_completion_to_sectors(campaign, spec)
            change_rec["world_event"] = ev
        changes.append(change_rec)

    if not changes:
        return [], character.model_copy(deep=True)

    campaign["campaign_revision"] = max(1, int(campaign.get("campaign_revision") or 1)) + 1
    updated = character.model_copy(deep=True, update={"solo_campaign": campaign})
    return changes, updated


def record_expedition_in_frontier_memory(
    character: CharacterSheet,
    expedition: dict[str, Any],
    *,
    objective_completed: bool,
    outcome: str,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Persist sector history, remembered landmarks, Vault clears, and boons in Frontier Memory."""
    if not has_active_campaign(character):
        return {}, character.model_copy(deep=True)
    campaign = get_active_campaign(character)
    assert campaign is not None

    sector_id = _resolve_sector_id(
        expedition.get("sector_id"),
        expedition.get("sector_name"),
    )
    sector_name = str(expedition.get("sector_name") or _SECTOR_ID_TO_NAME.get(sector_id) or sector_id)
    entry = _ensure_sector_memory_entry(campaign, sector_id, sector_name)
    was_boon_unlocked = bool(entry.get("boon_unlocked"))

    entry["sector_name"] = sector_name
    entry["times_deployed"] = int(entry.get("times_deployed") or 0) + 1
    entry["last_visited_day"] = int(campaign.get("campaign_day") or 1)
    if objective_completed:
        entry["vault_cleared"] = True

    installation_name = str(expedition.get("vault_installation_name") or "").strip() or None
    if not installation_name:
        for hx in expedition.get("hexes", []):
            if hx.get("poi") == "vault_objective":
                dp = hx.get("delve_progress") if isinstance(hx.get("delve_progress"), dict) else {}
                installation_name = (
                    str(dp.get("title") or hx.get("poi_label") or "").strip() or None
                )
                break
    if installation_name:
        entry["vault_installation_name"] = installation_name

    landmarks = list(entry.get("remembered_landmarks") or [])
    for hx in expedition.get("hexes", []):
        if not hx.get("visited") or hx.get("poi") == "settlement":
            continue
        lm = str(hx.get("landmark_name") or "").strip()
        if lm and lm not in landmarks:
            landmarks.append(lm)
    entry["remembered_landmarks"] = landmarks[-MAX_REMEMBERED_LANDMARKS:]

    completed_clocks = get_completed_clock_ids(character)
    hot_clock = any(
        cid in completed_clocks and sector_id in _CLOCK_SPEC_BY_ID[cid]["target_sectors"]
        for cid in ("purist-genetic-sweep", "iron-society-blockade", "voice-machine-awakening")
    )
    if hot_clock:
        entry["threat_level"] = "hot"
    elif entry["vault_cleared"] and outcome != "fallen_evac":
        entry["threat_level"] = "calm"
    elif outcome == "fallen_evac" and not entry["vault_cleared"]:
        entry["threat_level"] = "hot"
    elif not entry.get("threat_level"):
        entry["threat_level"] = "contested"

    if entry["vault_cleared"] and not entry.get("controlling_faction"):
        entry["controlling_faction"] = "Haven Coalition"

    boon_spec = copy.deepcopy(SECTOR_BOON_SPECS[sector_id]) if sector_id in SECTOR_BOON_SPECS else None
    entry["sector_boon"] = boon_spec
    entry["boon_unlocked"] = bool(entry["vault_cleared"])
    boon_unlocked_now = bool(entry["boon_unlocked"] and not was_boon_unlocked and boon_spec is not None)

    new_events: list[dict[str, Any]] = []
    if boon_unlocked_now and boon_spec is not None:
        ev = _append_world_event(
            campaign,
            tag="SECTOR BOON",
            headline=f"{sector_name} Secured: {boon_spec['name']}!",
            detail=boon_spec["summary"],
            sector_id=sector_id,
        )
        new_events.append(ev)

    campaign["frontier_memory"]["sectors"][sector_id] = entry
    campaign["campaign_revision"] = max(1, int(campaign.get("campaign_revision") or 1)) + 1
    updated = character.model_copy(deep=True, update={"solo_campaign": campaign})
    return (
        {
            "sector_memory": copy.deepcopy(entry),
            "boon_unlocked_now": boon_unlocked_now,
            "new_world_events": new_events,
        },
        updated,
    )


def get_frontier_memory_view(character: CharacterSheet | None) -> dict[str, Any]:
    """Return full Persistent Frontier Memory map, unlocked boons, and recent world events."""
    if not has_active_campaign(character):
        return {"sectors": {}, "active_boons": [], "world_events": []}
    campaign = get_active_campaign(character)
    if campaign is None:
        return {"sectors": {}, "active_boons": [], "world_events": []}

    raw_sectors = campaign["frontier_memory"].get("sectors") or {}
    sectors_view: dict[str, dict[str, Any]] = {}
    active_boons: list[dict[str, Any]] = []
    for sid, entry in raw_sectors.items():
        if not isinstance(entry, dict):
            continue
        copied = copy.deepcopy(entry)
        sectors_view[str(sid)] = copied
        if bool(copied.get("boon_unlocked")) or bool(copied.get("vault_cleared")):
            boon = copied.get("sector_boon") or SECTOR_BOON_SPECS.get(str(sid))
            if isinstance(boon, dict):
                active_boons.append(
                    {
                        **copy.deepcopy(boon),
                        "sector_id": str(sid),
                        "sector_name": str(copied.get("sector_name") or _SECTOR_ID_TO_NAME.get(str(sid), str(sid))),
                    }
                )

    events = [
        copy.deepcopy(ev)
        for ev in (campaign["frontier_memory"].get("world_events") or [])
        if isinstance(ev, dict)
    ]
    return {
        "sectors": sectors_view,
        "active_boons": active_boons,
        "world_events": events,
    }


def _safe_add_domars(current: int, amount: int) -> tuple[int, int]:
    """Add Domars capped safely at ``MAX_CURRENCY_VALUE``."""
    actual = min(max(0, int(amount)), max(0, MAX_CURRENCY_VALUE - int(current)))
    return int(current) + actual, actual


def _bump_char_stat(character: CharacterSheet, key: str, delta: int) -> CharacterSheet:
    if delta <= 0:
        return character
    stats = default_campaign_stats()
    if isinstance(character.campaign_stats, dict):
        for k, v in character.campaign_stats.items():
            if isinstance(v, int):
                stats[k] = v
    stats[key] = max(0, int(stats.get(key, 0)) + int(delta))
    return character.model_copy(update={"campaign_stats": stats})


def _add_quest_reward_item(character: CharacterSheet, item_name: str, quantity: int = 1) -> CharacterSheet:
    notes = _QUEST_ITEM_NOTES.get(item_name, "Campaign reward supply item.")
    copied = [entry.model_copy() for entry in character.inventory]
    norm = item_name.strip().lower()
    for idx, entry in enumerate(copied):
        if entry.name.strip().lower() == norm and entry.notes.strip() == notes.strip():
            copied[idx] = entry.model_copy(update={"quantity": entry.quantity + quantity})
            return character.model_copy(
                update={
                    "inventory": copied,
                    "inventory_revision": int(character.inventory_revision) + 1,
                }
            )
    copied.append(
        InventoryItem(
            name=item_name[:160],
            quantity=quantity,
            notes=notes[:500],
            item_uid=generate_item_uid("inv"),
        )
    )
    return character.model_copy(
        update={
            "inventory": copied,
            "inventory_revision": int(character.inventory_revision) + 1,
        }
    )


def recover_signal_fragment(
    character: CharacterSheet,
    sector_id: str | None,
    sector_name: str | None = None,
) -> tuple[dict[str, Any] | None, CharacterSheet]:
    """Recover a deterministic 2322 Signal Fragment when a sector Vault is cleared."""
    if not has_active_campaign(character):
        return None, character.model_copy(deep=True)
    campaign = get_active_campaign(character)
    assert campaign is not None
    canonical_id = _resolve_sector_id(sector_id, sector_name)
    resolved_name = str(sector_name or _SECTOR_ID_TO_NAME.get(canonical_id) or canonical_id)
    spine = campaign["spine"]
    fragments = list(spine.get("signal_fragments") or [])
    if any(str(f.get("sector_id") or "").strip().lower() == canonical_id for f in fragments):
        return None, character.model_copy(deep=True)

    idx = len(fragments) + 1
    fragment: dict[str, Any] = {
        "id": f"frag-{canonical_id}",
        "sector_id": canonical_id,
        "sector_name": resolved_name,
        "code": f"SIG-2322-{idx}",
        "title": _SIGNAL_FRAGMENT_TITLES.get(canonical_id, f"2322 Relay Fragment — {resolved_name}"),
        "recovered_day": int(campaign.get("campaign_day") or 1),
        "decrypted": False,
    }
    fragments.append(fragment)
    spine["signal_fragments"] = fragments
    beats = list(spine.get("completed_beats") or [])
    if "first_vault" not in beats:
        beats.append("first_vault")
    spine["completed_beats"] = beats
    campaign["campaign_revision"] = max(1, int(campaign.get("campaign_revision") or 1)) + 1

    _append_world_event(
        campaign,
        tag="SIGNAL FRAGMENT",
        headline=f"Recovered {fragment['code']} in {resolved_name}!",
        detail=f"{fragment['title']} ({len(fragments)}/{SIGNAL_FRAGMENTS_NEEDED} needed for Act II decryption).",
        sector_id=canonical_id,
    )
    updated = character.model_copy(deep=True, update={"solo_campaign": campaign})
    return copy.deepcopy(fragment), updated


def sync_campaign_spine_progress(
    character: CharacterSheet,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Auto-sync campaign spine beats and promote Act I -> Act II when conditions are met."""
    if not has_active_campaign(character):
        return (
            {"act_advanced": False, "new_act": None, "xp_awarded": 0, "beats_added": []},
            character.model_copy(deep=True),
        )
    working = character.model_copy(deep=True)
    campaign = get_active_campaign(working)
    assert campaign is not None
    spine = campaign["spine"]
    beats = list(spine.get("completed_beats") or [])
    beats_added: list[str] = []
    changed = False

    if len(spine["signal_fragments"]) >= 1 and "first_vault" not in beats:
        beats.append("first_vault")
        beats_added.append("first_vault")
        changed = True
    if int(campaign["haven_prosperity"]["total_ranks"]) >= 1 and "first_upgrade" not in beats:
        beats.append("first_upgrade")
        beats_added.append("first_upgrade")
        changed = True

    act_advanced = False
    new_act: int | None = None
    xp_awarded = 0
    if (
        int(spine["act"]) == 1
        and len(spine["signal_fragments"]) >= 1
        and int(campaign["haven_prosperity"]["total_ranks"]) >= 1
    ):
        spine["act"] = 2
        spine["act_title"] = ACT_TITLES[2]
        if "act1_complete" not in beats:
            beats.append("act1_complete")
            beats_added.append("act1_complete")
        act_advanced = True
        new_act = 2
        changed = True
        _append_world_event(
            campaign,
            tag="ACT II UNLOCKED",
            headline=ACT_TITLES[2],
            detail=(
                "With Fragment #1 recovered and Haven strengthened, Shaman Orla isolates the carrier wave. "
                "Recover 3 distinct Signal Fragments to triangulate Starport Omega."
            ),
        )

    if not changed:
        return (
            {"act_advanced": False, "new_act": None, "xp_awarded": 0, "beats_added": []},
            working,
        )

    spine["completed_beats"] = beats
    campaign["campaign_revision"] = max(1, int(campaign.get("campaign_revision") or 1)) + 1
    working = working.model_copy(deep=True, update={"solo_campaign": campaign})

    if act_advanced:
        xp_res, working = award_experience(
            working,
            250,
            reason="Act I Complete: Triangulating 2322",
        )
        xp_awarded = int(xp_res["xp_awarded"])
        updated_journal = _prepend_campaign_journal(
            working,
            day=int(campaign["campaign_day"]),
            event_type="campaign_milestone",
            title=f"Act II Unlocked: {ACT_TITLES[2]}",
            flavor=(
                "Haven's upgraded relays hum beneath the night sky as Fragment #1 locks onto a faint "
                "repeating pulse dated April 17, 2322. Two more sector Vault fragments will pinpoint its origin."
            ),
            mechanics=f"Advanced to Act II (+{xp_awarded} Story XP). Recover 3 distinct Signal Fragments.",
        )
        working = working.model_copy(deep=True, update={"campaign_journal": updated_journal})

    return (
        {
            "act_advanced": act_advanced,
            "new_act": new_act,
            "xp_awarded": xp_awarded,
            "beats_added": beats_added,
        },
        working,
    )


def _compute_spine_metrics(character: CharacterSheet, campaign: dict[str, Any]) -> dict[str, Any]:
    stats = character.campaign_stats if isinstance(character.campaign_stats, dict) else {}
    ranks = get_haven_upgrade_ranks(character)
    prosperity = campaign["haven_prosperity"]
    spine = campaign["spine"]
    fragments = list(spine.get("signal_fragments") or [])
    completed_sectors = list(character.completed_sectors or [])
    mem_sectors = (campaign.get("frontier_memory") or {}).get("sectors") or {}

    deployed_sector_ids: set[str] = set()
    cleared_vault_sector_ids: set[str] = set()
    for sid, entry in mem_sectors.items():
        if not isinstance(entry, dict):
            continue
        if int(entry.get("times_deployed") or 0) >= 1:
            deployed_sector_ids.add(str(sid).strip().lower())
        if bool(entry.get("vault_cleared")):
            cleared_vault_sector_ids.add(str(sid).strip().lower())
    for sec in completed_sectors:
        if not isinstance(sec, dict):
            continue
        sid = _resolve_sector_id(sec.get("sector_id"), sec.get("sector_name"))
        deployed_sector_ids.add(sid)
        if bool(sec.get("objective_completed")):
            cleared_vault_sector_ids.add(sid)
    for frag in fragments:
        fid = str(frag.get("sector_id") or "").strip().lower()
        if fid:
            cleared_vault_sector_ids.add(fid)

    non_starter_slates = len(
        {
            str(lid).strip()
            for lid in (character.discovered_lore or [])
            if str(lid).strip() and str(lid).strip() not in _STARTER_LORE_IDS
        }
    )
    expeditions_completed = max(int(stats.get("expeditions_completed") or 0), len(completed_sectors))
    combats_won = int(stats.get("combats_won") or 0)
    relics_identified = int(stats.get("relics_identified") or 0)
    curiosities_sold = int(stats.get("curiosities_sold") or 0)
    has_endurance_run = any(
        isinstance(e, dict) and int(e.get("steps_taken") or 0) >= 3 for e in completed_sectors
    ) or (len(completed_sectors) >= 1 and len(character.active_hazards or []) >= 1)

    return {
        "ranks": ranks,
        "prosperity_tier": int(prosperity.get("tier") or 0),
        "act": int(spine.get("act") or 1),
        "fragments_count": len(fragments),
        "expeditions_completed": expeditions_completed,
        "distinct_sectors_deployed": len(deployed_sector_ids),
        "distinct_vaults_cleared": len(cleared_vault_sector_ids),
        "unlocked_slates": non_starter_slates,
        "combats_won": combats_won,
        "has_endurance_run": has_endurance_run,
        "relics_identified": relics_identified,
        "curiosities_sold": curiosities_sold,
    }


def _evaluate_npc_quest_stage(
    quest_id: str,
    stage_num: int,
    metrics: dict[str, Any],
) -> tuple[bool, int, int]:
    """Return ``(condition_met, progress, target)`` for a given NPC quest stage (1..3)."""
    ranks = metrics["ranks"]
    if quest_id == "quest-tilda":
        if stage_num == 1:
            p = metrics["expeditions_completed"]
            return p >= 1, min(1, p), 1
        if stage_num == 2:
            met = ranks["watchtower"] >= 1 or metrics["distinct_sectors_deployed"] >= 2
            prog = 2 if met else min(2, metrics["distinct_sectors_deployed"])
            return met, prog, 2
        p = metrics["distinct_vaults_cleared"]
        return p >= 3, min(3, p), 3

    if quest_id == "quest-orla":
        if stage_num == 1:
            met = metrics["unlocked_slates"] >= 2 or metrics["fragments_count"] >= 1
            prog = 2 if met else min(2, metrics["unlocked_slates"])
            return met, prog, 2
        if stage_num == 2:
            p = ranks["archive_hearth"]
            return p >= 1, min(1, p), 1
        met = metrics["act"] >= 3
        return met, 1 if met else 0, 1

    if quest_id == "quest-vex":
        if stage_num == 1:
            met = ranks["med_bay"] >= 1 or ranks["robot_bay"] >= 1
            return met, 1 if met else 0, 1
        if stage_num == 2:
            met = metrics["combats_won"] >= 2 or metrics["has_endurance_run"]
            prog = 2 if met else min(2, metrics["combats_won"])
            return met, prog, 2
        p = metrics["prosperity_tier"]
        return p >= 2, min(2, p), 2

    if quest_id == "quest-rustjaw":
        if stage_num == 1:
            met = metrics["relics_identified"] >= 1 or metrics["curiosities_sold"] >= 2
            prog = 2 if met else min(2, metrics["curiosities_sold"])
            return met, prog, 2
        if stage_num == 2:
            p = ranks["solar_bench"]
            return p >= 1, min(1, p), 1
        met = metrics["relics_identified"] >= 3 or ranks["solar_bench"] >= 2
        prog = 3 if met else min(3, metrics["relics_identified"])
        return met, prog, 3

    return False, 0, 1


def _build_convergence_options(
    character: CharacterSheet,
    campaign: dict[str, Any],
    *,
    at_haven: bool,
) -> list[dict[str, Any]]:
    spine = campaign["spine"]
    act = int(spine["act"])
    omega_clearance = bool(spine["omega_clearance"])
    rep_map = campaign["factions"]["reputation"]
    tier = int(campaign["haven_prosperity"]["tier"])
    has_disrupted = "clock_disrupted" in (spine.get("completed_beats") or [])
    domars = int(character.domars)
    sabotage_cost = 0 if has_disrupted else 150

    eligible_alliances = [
        {
            "id": aid,
            "name": _ALLIANCE_DISPLAY_NAMES.get(aid, aid.replace("-", " ").title()),
            "reputation": int(rep),
        }
        for aid, rep in sorted(rep_map.items(), key=lambda kv: (-int(kv[1]), kv[0]))
        if int(rep) >= 15
    ]

    def _base_lock() -> str | None:
        if omega_clearance:
            return "Omega Clearance already forged."
        if act < 3:
            return "Decrypt the 2322 Signal to reach Act III first."
        if not at_haven:
            return "Return to Haven Outpost (0, 0) to forge Omega Clearance."
        return None

    base_lock = _base_lock()

    patron_lock = base_lock or (
        None
        if eligible_alliances
        else "Reach +15 reputation with any Cryptic Alliance first."
    )
    coalition_lock = base_lock or (
        None
        if tier >= 2
        else f"Upgrade Haven Prosperity to Tier 2 Regional Beacon (currently Tier {tier})."
    )
    sabotage_lock = base_lock or (
        None
        if (has_disrupted or domars >= sabotage_cost)
        else f"Disrupt any Faction Clock at Archive Hearth OR bring {sabotage_cost} Domars (you have {domars})."
    )

    return [
        {
            "path": "patron_alliance",
            "label": "Patron Alliance Strike Team",
            "summary": (
                "Enlist a trusted Cryptic Alliance (+15 rep required) to secure Starport Omega clearance "
                "and grant +10 bonus standing with that Patron."
            ),
            "available": patron_lock is None,
            "lock_reason": patron_lock,
            "cost_domars": 0,
            "eligible_alliances": eligible_alliances,
        },
        {
            "path": "haven_coalition",
            "label": "Haven Coalition Charter",
            "summary": (
                "Rally Haven Outpost as a Tier 2 Regional Beacon to forge independent Omega Clearance "
                "under your own frontier banner."
            ),
            "available": coalition_lock is None,
            "lock_reason": coalition_lock,
            "cost_domars": 0,
        },
        {
            "path": "clock_sabotage",
            "label": "Intercepted Clock Sabotage Keys",
            "summary": (
                "Free if you have disrupted any Faction Clock; otherwise pay 150 Domars on the black wire "
                "for forged Starport Omega launch codes."
            ),
            "available": sabotage_lock is None,
            "lock_reason": sabotage_lock,
            "cost_domars": sabotage_cost,
        },
    ]


def get_campaign_spine_status(character: CharacterSheet | None) -> dict[str, Any] | None:
    """Return computed 4-Act Campaign Spine status, or None outside an active campaign."""
    campaign = get_active_campaign(character)
    if campaign is None or character is None:
        return None
    spine = campaign["spine"]
    act = int(spine["act"])
    act_title = str(spine.get("act_title") or ACT_TITLES.get(act, DEFAULT_ACT_TITLE))
    at_haven = is_explorer_at_haven(character)
    fragments = copy.deepcopy(spine.get("signal_fragments") or [])
    fragments_count = len(fragments)
    archive_rank = get_haven_upgrade_ranks(character)["archive_hearth"]
    has_decrypt_cap = archive_rank >= 1 or int(character.attributes.intelligence) >= 14
    omega_clearance = bool(spine.get("omega_clearance"))
    finale_vault_cleared = bool(spine.get("finale_vault_cleared"))
    finale_completed = bool(spine.get("finale_completed"))
    epilogue = copy.deepcopy(spine.get("epilogue")) if isinstance(spine.get("epilogue"), dict) else None

    decrypt_lock_reason: str | None = None
    if act < 2:
        decrypt_lock_reason = "Complete Act I first."
    elif act >= 3:
        decrypt_lock_reason = "The 2322 Signal has already been decrypted."
    elif fragments_count < SIGNAL_FRAGMENTS_NEEDED:
        decrypt_lock_reason = (
            f"Recover {SIGNAL_FRAGMENTS_NEEDED - fragments_count} more Signal Fragment(s) from distinct Sector Vaults."
        )
    elif not at_haven:
        decrypt_lock_reason = "Return to Haven Outpost (0, 0) to decrypt the 2322 Signal."
    elif not has_decrypt_cap:
        decrypt_lock_reason = "Upgrade Archive Hearth to Rank 1+ (or have IN 14+) to decrypt the Signal."
    can_decrypt_signal = decrypt_lock_reason is None

    metrics = _compute_spine_metrics(character, campaign)
    stages_map = spine.get("npc_quest_stages") or {}
    npc_quests: list[dict[str, Any]] = []
    for q_spec in NPC_STORY_CHAIN_SPECS:
        qid = q_spec["id"]
        claimed = max(0, min(3, int(stages_map.get(qid, 0) or 0)))
        all_done = claimed >= 3
        stage_spec = q_spec["stages"][2] if all_done else q_spec["stages"][claimed]
        cond_met, prog, target = (
            (True, 1, 1)
            if all_done
            else _evaluate_npc_quest_stage(qid, int(stage_spec["stage"]), metrics)
        )
        npc_quests.append(
            {
                "id": qid,
                "title": q_spec["title"],
                "patron": q_spec["patron"],
                "stages_completed": claimed,
                "total_stages": 3,
                "all_completed": all_done,
                "current_stage_num": None if all_done else int(stage_spec["stage"]),
                "current_stage_title": "Story Chain Complete" if all_done else str(stage_spec["title"]),
                "objective": "All three stages completed." if all_done else str(stage_spec["objective"]),
                "progress": target if all_done else prog,
                "target": target,
                "reward_summary": "All rewards claimed." if all_done else str(stage_spec["reward_summary"]),
                "can_claim": bool(at_haven and not all_done and cond_met),
            }
        )

    if finale_completed and epilogue is not None:
        next_objective = f"Campaign Complete · {epilogue.get('victor_title', 'Victor')}"
        next_action_hint = (
            "Keep exploring 2471 in free roam, or click End Campaign anytime while keeping your permanent Victor Title."
        )
    elif finale_vault_cleared and not finale_completed:
        next_objective = "Choose the Fate of the Apocalypse Core!"
        next_action_hint = "Resolve your 3-way Finale choice to claim +1,000 XP and a permanent Victor Title."
    elif act == 4 and omega_clearance:
        next_objective = "Deploy to Starport Omega Deadzone & breach the Apocalypse Core"
        next_action_hint = "Travel to the Vault hex in Starport Omega Deadzone and conquer Room 4."
    elif act == 3:
        next_objective = "Forge Starport Omega Clearance at Haven"
        next_action_hint = "Pick one of the three Act III Convergence paths to unlock Act IV."
    elif act == 2 and fragments_count >= SIGNAL_FRAGMENTS_NEEDED:
        next_objective = "Decrypt the 2322 Signal at Haven"
        next_action_hint = decrypt_lock_reason or "Decrypt the 3 Signal Fragments to advance to Act III."
    elif act == 2:
        rem = SIGNAL_FRAGMENTS_NEEDED - fragments_count
        next_objective = f"Recover {rem} more Signal Fragment(s) from distinct Sector Vaults"
        next_action_hint = "Deploy to un-fragmented frontier sectors and clear their Ancient Vaults."
    else:
        next_objective = "Breach 1 Sector Vault & build 1 Haven Upgrade"
        next_action_hint = "Complete your first Vault run for Fragment #1 and upgrade any Haven facility."

    finale_choices = (
        [
            {
                "choice": spec["choice"],
                "label": spec["label"],
                "victor_title": spec["victor_title"],
                "image_url": spec["image_url"],
                "summary": spec["summary"],
            }
            for spec in _FINALE_CHOICE_SPECS
        ]
        if (finale_vault_cleared and not finale_completed)
        else []
    )

    return {
        "act": act,
        "act_title": act_title,
        "next_objective": next_objective,
        "next_action_hint": next_action_hint,
        "at_haven": at_haven,
        "signal_fragments": fragments,
        "fragments_count": fragments_count,
        "fragments_needed": SIGNAL_FRAGMENTS_NEEDED,
        "can_decrypt_signal": can_decrypt_signal,
        "decrypt_lock_reason": decrypt_lock_reason,
        "npc_quests": npc_quests,
        "convergence_options": _build_convergence_options(character, campaign, at_haven=at_haven),
        "coalition_path": spine.get("coalition_path"),
        "patron_alliance_id": campaign["factions"].get("patron_alliance_id"),
        "omega_clearance": omega_clearance,
        "finale_vault_cleared": finale_vault_cleared,
        "finale_completed": finale_completed,
        "finale_choice": spine.get("finale_choice"),
        "epilogue": epilogue,
        "finale_choices": finale_choices,
    }


def perform_campaign_spine_action(
    character: CharacterSheet,
    action: str,
    *,
    quest_id: str | None = None,
    path: str | None = None,
    alliance_id: str | None = None,
    finale_choice: str | None = None,
    expected_revision: int | None = None,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Execute one Campaign Spine action (pure, non-mutating)."""
    if not has_active_campaign(character):
        raise CampaignConflictError(
            "Start an active solo campaign before taking Campaign Spine actions."
        )
    working = character.model_copy(deep=True)
    campaign = get_active_campaign(working)
    assert campaign is not None
    current_rev = int(campaign["campaign_revision"])
    if expected_revision is not None and int(expected_revision) != current_rev:
        raise CampaignConflictError(
            f"Campaign revision mismatch (expected {expected_revision}, current {current_rev}). Refresh and try again."
        )

    clean_action = str(action or "").strip().lower()
    spine = campaign["spine"]
    at_haven = is_explorer_at_haven(working)
    xp_awarded = 0
    domars_awarded = 0
    act_advanced = False
    new_act: int | None = None
    title = ""
    summary = ""

    if clean_action == "decrypt_signal":
        if int(spine["act"]) != 2:
            raise ValueError("Decrypting the 2322 Signal requires Act II.")
        if not at_haven:
            raise ValueError("Return to Haven Outpost (0, 0) to decrypt the 2322 Signal.")
        if len(spine["signal_fragments"]) < SIGNAL_FRAGMENTS_NEEDED:
            raise ValueError(
                f"Need {SIGNAL_FRAGMENTS_NEEDED} Signal Fragments to decrypt (have {len(spine['signal_fragments'])})."
            )
        archive_rank = get_haven_upgrade_ranks(working)["archive_hearth"]
        if archive_rank < 1 and int(working.attributes.intelligence) < 14:
            raise ValueError(
                "Upgrade Archive Hearth to Rank 1+ (or reach Intelligence 14+) to decrypt the 2322 Signal."
            )

        for frag in spine["signal_fragments"]:
            frag["decrypted"] = True
        spine["act"] = 3
        spine["act_title"] = ACT_TITLES[3]
        if "signal_triangulated" not in spine["completed_beats"]:
            spine["completed_beats"].append("signal_triangulated")
        act_advanced = True
        new_act = 3

        new_domars, domars_awarded = _safe_add_domars(working.domars, 100)
        working = working.model_copy(update={"domars": new_domars})
        working = _bump_char_stat(working, "domars_earned", domars_awarded)
        xp_res, working = award_experience(working, 400, reason="Decrypted the 2322 Signal")
        xp_awarded = int(xp_res["xp_awarded"])

        title = "2322 Signal Decrypted — Act III Unlocked!"
        summary = (
            f"All {len(spine['signal_fragments'])} fragments converge on Starport Omega Deadzone. "
            f"Awarded +{xp_awarded} XP and +{domars_awarded} Domars."
        )
        _append_world_event(
            campaign,
            tag="ACT III UNLOCKED",
            headline="The 2322 Signal Pinpoints Starport Omega!",
            detail=summary,
        )
        journal_event_type = "campaign_milestone"
        journal_flavor = (
            "Shaman Orla's relay array clears the static at last: every pulse from April 17, 2322 "
            "originates beneath the cratered aprons of Starport Omega Deadzone."
        )

    elif clean_action == "claim_npc_quest":
        if not at_haven:
            raise ValueError("Return to Haven Outpost (0, 0) to claim Haven NPC Story Chain rewards.")
        clean_qid = str(quest_id or "").strip().lower()
        q_spec = _NPC_QUEST_BY_ID.get(clean_qid)
        if q_spec is None:
            raise ValueError(f"Unknown NPC quest {quest_id!r}. Valid IDs: {', '.join(NPC_QUEST_IDS)}.")
        claimed = max(0, min(3, int(spine["npc_quest_stages"].get(clean_qid, 0) or 0)))
        if claimed >= 3:
            raise ValueError(f"{q_spec['title']} is already complete (3/3).")
        stage_spec = q_spec["stages"][claimed]
        metrics = _compute_spine_metrics(working, campaign)
        cond_met, prog, target = _evaluate_npc_quest_stage(clean_qid, int(stage_spec["stage"]), metrics)
        if not cond_met:
            raise ValueError(
                f"Stage {stage_spec['stage']} of {q_spec['title']} is not ready yet "
                f"({prog}/{target}: {stage_spec['objective']})."
            )

        new_domars, domars_awarded = _safe_add_domars(working.domars, int(stage_spec["domars"]))
        working = working.model_copy(update={"domars": new_domars})
        working = _bump_char_stat(working, "domars_earned", domars_awarded)
        xp_res, working = award_experience(
            working,
            int(stage_spec["xp"]),
            reason=f"{q_spec['title']} Stage {stage_spec['stage']}",
        )
        xp_awarded = int(xp_res["xp_awarded"])

        extra_notes: list[str] = []
        item_name = stage_spec.get("item")
        if item_name:
            working = _add_quest_reward_item(working, str(item_name), quantity=1)
            extra_notes.append(f"+1 {item_name}")
        bond_xp = int(stage_spec.get("bond_xp") or 0)
        if bond_xp > 0:
            from app.engine.logistics import award_companion_bond_xp

            bond_res, working = award_companion_bond_xp(
                working,
                bond_xp,
                reason=f"{q_spec['title']} Stage {stage_spec['stage']}",
            )
            if bond_res is not None:
                extra_notes.append(f"+{bond_res['xp_awarded']} Companion Bond XP")
        if stage_spec.get("unlock_slate"):
            from app.engine.world_lore import discover_lore_entry

            slate, lore_xp, working = discover_lore_entry(working, rng=rng)
            if slate is not None:
                xp_awarded += int(lore_xp)
                extra_notes.append(f"Data-Slate: {slate['title']}")

        spine["npc_quest_stages"][clean_qid] = claimed + 1
        title = f"{q_spec['title']} — Stage {stage_spec['stage']}/3 Complete!"
        extra_str = f" · {', '.join(extra_notes)}" if extra_notes else ""
        summary = f"Claimed +{domars_awarded} Domars, +{xp_awarded} XP{extra_str}."
        journal_event_type = "settlement"
        journal_flavor = (
            f"{q_spec['patron']} marks '{stage_spec['title']}' settled in Haven's ledger and presses "
            "your reward into your pack."
        )

    elif clean_action == "forge_convergence":
        if int(spine["act"]) != 3:
            raise ValueError("Forging Omega Clearance requires Act III.")
        if bool(spine["omega_clearance"]):
            raise ValueError("Omega Clearance has already been forged.")
        if not at_haven:
            raise ValueError("Return to Haven Outpost (0, 0) to forge Starport Omega Clearance.")

        clean_path = str(path or "").strip().lower()
        if clean_path not in VALID_CONVERGENCE_PATHS:
            raise ValueError(
                f"Unknown convergence path {path!r}. Valid paths: {', '.join(VALID_CONVERGENCE_PATHS)}."
            )

        path_detail = ""
        if clean_path == "patron_alliance":
            rep_map = dict(campaign["factions"]["reputation"])
            eligible = [
                (aid, int(rep))
                for aid, rep in sorted(rep_map.items(), key=lambda kv: (-int(kv[1]), kv[0]))
                if int(rep) >= 15
            ]
            if not eligible:
                raise ValueError(
                    "Patron Alliance requires +15 reputation with at least one Cryptic Alliance."
                )
            if alliance_id:
                chosen_aid = str(alliance_id).strip().lower()
                if int(rep_map.get(chosen_aid, 0)) < 15:
                    raise ValueError(
                        f"Alliance {chosen_aid!r} does not meet the +15 reputation requirement."
                    )
            else:
                chosen_aid = eligible[0][0]
            rep_map[chosen_aid] = max(-100, min(100, int(rep_map.get(chosen_aid, 0)) + 10))
            campaign["factions"]["reputation"] = rep_map
            campaign["factions"]["patron_alliance_id"] = chosen_aid
            working = working.model_copy(update={"faction_reputation": dict(rep_map)})
            alliance_name = _ALLIANCE_DISPLAY_NAMES.get(chosen_aid, chosen_aid.replace("-", " ").title())
            path_detail = f"Forged alliance with {alliance_name} (+10 rep -> {rep_map[chosen_aid]:+d})."

        elif clean_path == "haven_coalition":
            tier = int(campaign["haven_prosperity"]["tier"])
            if tier < 2:
                raise ValueError(
                    f"Haven Coalition requires Prosperity Tier 2 Regional Beacon (currently Tier {tier})."
                )
            path_detail = f"Rallied Haven Outpost ({campaign['haven_prosperity']['label']})."

        else:
            has_disrupted = "clock_disrupted" in (spine.get("completed_beats") or [])
            cost = 0 if has_disrupted else 150
            if int(working.domars) < cost:
                raise ValueError(
                    f"Clock Sabotage requires disrupting a Faction Clock OR {cost} Domars (you have {working.domars})."
                )
            if cost > 0:
                working = working.model_copy(update={"domars": int(working.domars) - cost})
                path_detail = f"Paid {cost} Domars for intercepted Starport Omega launch codes."
            else:
                path_detail = "Leveraged disrupted Faction Clock telemetry at zero Domar cost."

        spine["coalition_path"] = clean_path
        spine["omega_clearance"] = True
        spine["act"] = 4
        spine["act_title"] = ACT_TITLES[4]
        if "omega_clearance" not in spine["completed_beats"]:
            spine["completed_beats"].append("omega_clearance")
        act_advanced = True
        new_act = 4

        xp_res, working = award_experience(working, 500, reason="Act III Convergence: Omega Clearance Forged")
        xp_awarded = int(xp_res["xp_awarded"])
        title = "Omega Clearance Forged — Act IV Unlocked!"
        summary = f"{path_detail} +{xp_awarded} Story XP. Deploy to Starport Omega Deadzone!"
        _append_world_event(
            campaign,
            tag="ACT IV UNLOCKED",
            headline="Starport Omega Open: The Apocalypse Core",
            detail=summary,
            sector_id="starport-omega-deadzone",
        )
        journal_event_type = "campaign_milestone"
        journal_flavor = (
            "Your forged Stage IV Omega Clearance transponder blinks green. The blast-sealed starport "
            "at the heart of Starport Omega Deadzone awaits your final assault."
        )

    elif clean_action == "resolve_finale":
        if int(spine["act"]) != 4 or not bool(spine["finale_vault_cleared"]):
            raise ValueError(
                "Conquer Room 4 of Starport Omega: The Apocalypse Core before resolving the Finale."
            )
        if bool(spine["finale_completed"]):
            raise ValueError("The Campaign Finale has already been resolved.")
        clean_choice = str(finale_choice or "").strip().lower()
        spec = _FINALE_CHOICE_BY_ID.get(clean_choice)
        if spec is None:
            raise ValueError(
                f"Unknown finale choice {finale_choice!r}. Valid choices: {', '.join(VALID_FINALE_CHOICES)}."
            )

        base_domars = int(spec["domars"])
        new_domars, domars_awarded = _safe_add_domars(working.domars, base_domars)
        working = working.model_copy(update={"domars": new_domars})
        working = _bump_char_stat(working, "domars_earned", domars_awarded)
        xp_res, working = award_experience(working, 1000, reason=f"Campaign Finale: {spec['label']}")
        xp_awarded = int(xp_res["xp_awarded"])

        world_effect = ""
        if clean_choice == "seal_core":
            pulled = 0
            for c_spec in INITIAL_FACTION_CLOCK_SPECS:
                if c_spec["alignment"] not in ("hostile", "ambitious"):
                    continue
                c_state = campaign["factions"]["clocks"][c_spec["id"]]
                old_seg = int(c_state.get("segments") or 0)
                if old_seg > 0:
                    new_seg = max(0, old_seg - 2)
                    c_state["segments"] = new_seg
                    c_state["status"] = _clock_status_for_segments(
                        new_seg, max(1, int(c_state.get("max_segments") or 6))
                    )
                    pulled += 1
            world_effect = f"Pulled back {pulled} active hostile/ambitious Faction Clock(s) by -2 segments."
        elif clean_choice == "patron_handover":
            rep_map = dict(campaign["factions"]["reputation"])
            target_aid = campaign["factions"].get("patron_alliance_id")
            if not target_aid:
                if rep_map:
                    target_aid = max(rep_map.items(), key=lambda kv: (int(kv[1]), kv[0]))[0]
                else:
                    target_aid = "brotherhood-of-thought"
            target_aid = str(target_aid).strip().lower()
            rep_map[target_aid] = max(-100, min(100, int(rep_map.get(target_aid, 0)) + 35))
            campaign["factions"]["reputation"] = rep_map
            campaign["factions"]["patron_alliance_id"] = target_aid
            working = working.model_copy(update={"faction_reputation": dict(rep_map)})
            alliance_name = _ALLIANCE_DISPLAY_NAMES.get(target_aid, target_aid.replace("-", " ").title())
            world_effect = f"{alliance_name} standing +35 ({rep_map[target_aid]:+d})."
        else:
            candidates = sorted(
                HAVEN_FACILITY_IDS,
                key=lambda fid: (int(campaign["haven_upgrades"].get(fid, 0) or 0), fid),
            )
            upgraded_names: list[str] = []
            for fid in candidates:
                if len(upgraded_names) >= 2:
                    break
                cur_r = int(campaign["haven_upgrades"].get(fid, 0) or 0)
                if cur_r < HAVEN_MAX_FACILITY_RANK:
                    campaign["haven_upgrades"][fid] = cur_r + 1
                    upgraded_names.append(f"{_HAVEN_FACILITY_BY_ID[fid]['name']} (R{cur_r + 1})")
            campaign["haven_prosperity"] = compute_haven_prosperity(campaign["haven_upgrades"])
            if upgraded_names:
                world_effect = (
                    f"Upgraded {', '.join(upgraded_names)} — Haven is now {campaign['haven_prosperity']['label']}."
                )
            else:
                world_effect = "Haven Outpost already stands maxed at Bastion of 2471."

        victor_title = spec["victor_title"]
        titles = list(working.explorer_titles or [])
        if victor_title not in titles:
            titles.append(victor_title)
        working = working.model_copy(update={"explorer_titles": titles})

        spine["finale_choice"] = clean_choice
        spine["finale_completed"] = True
        if "finale_resolved" not in spine["completed_beats"]:
            spine["completed_beats"].append("finale_resolved")
        spine["epilogue"] = {
            "choice": clean_choice,
            "title": spec["label"],
            "headline": spec["headline"],
            "narrative": spec["narrative"],
            "victor_title": victor_title,
            "image_url": spec["image_url"],
            "completed_day": int(campaign["campaign_day"]),
        }
        title = f"Campaign Finale Complete: {spec['headline']}"
        summary = (
            f"Earned permanent title '{victor_title}', +{xp_awarded} XP, +{domars_awarded} Domars. {world_effect}"
        )
        _append_world_event(
            campaign,
            tag="CAMPAIGN EPILOGUE",
            headline=spec["headline"],
            detail=f"{victor_title}: {world_effect}",
            sector_id="starport-omega-deadzone",
        )
        journal_event_type = "campaign_finale"
        journal_flavor = spec["narrative"]

    else:
        raise ValueError(
            f"Unknown campaign spine action {action!r}. "
            "Valid actions: decrypt_signal, claim_npc_quest, forge_convergence, resolve_finale."
        )

    campaign["campaign_revision"] = current_rev + 1
    updated_journal = _prepend_campaign_journal(
        working,
        day=int(campaign["campaign_day"]),
        event_type=journal_event_type,
        title=title,
        flavor=journal_flavor,
        mechanics=summary,
    )
    updated_char = working.model_copy(
        deep=True,
        update={
            "solo_campaign": campaign,
            "campaign_journal": updated_journal,
        },
    )
    spine_status = get_campaign_spine_status(updated_char)
    return (
        {
            "ok": True,
            "action": clean_action,
            "title": title,
            "summary": summary,
            "xp_awarded": xp_awarded,
            "domars_awarded": domars_awarded,
            "act_advanced": act_advanced,
            "new_act": new_act,
            "spine_status": spine_status,
            "campaign": copy.deepcopy(campaign),
        },
        updated_char,
    )
