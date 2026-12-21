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

from app.engine.characters import CharacterSheet, default_campaign_stats
from app.engine.inventory_state import is_explorer_at_haven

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
        "act_title": DEFAULT_ACT_TITLE,
        "signal_fragments": [],
        "completed_beats": [],
        "active_quests": [],
        "omega_clearance": False,
        "finale_choice": None,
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
    raw["spine"] = {
        "act": max(1, int(spine.get("act") or default_spine["act"])),
        "act_title": str(spine.get("act_title") or default_spine["act_title"]),
        "signal_fragments": list(spine.get("signal_fragments")) if isinstance(spine.get("signal_fragments"), list) else [],
        "completed_beats": list(spine.get("completed_beats")) if isinstance(spine.get("completed_beats"), list) else [],
        "active_quests": list(spine.get("active_quests")) if isinstance(spine.get("active_quests"), list) else [],
        "omega_clearance": bool(spine.get("omega_clearance", False)),
        "finale_choice": spine.get("finale_choice"),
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
    result = {
        "upgraded": True,
        "facility_id": clean_fid,
        "facility_name": spec["name"],
        "new_rank": new_rank,
        "max_rank": HAVEN_MAX_FACILITY_RANK,
        "cost_domars": cost,
        "haven_prosperity": copy.deepcopy(new_prosperity),
        "effect_summary": effect_summary,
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
        view.append(
            {
                "id": cid,
                "label": spec["label"],
                "alliance_id": spec["alliance_id"],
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
