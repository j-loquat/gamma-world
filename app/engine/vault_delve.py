"""1978 Gamma World 'Tombs of the Ancients' 4-room Vault Delve Engine.

Pure Python rules module (no FastAPI imports). All public functions are
non-mutating: they return ``(result_dict, updated_character)`` without altering
the caller's ``CharacterSheet`` instance.
"""

from __future__ import annotations

import copy
import hashlib
import random
import uuid
from typing import Any

from app.engine.artifacts import roll_random_artifact, roll_salvage
from app.engine.campaign_presets import (
    build_mutant_flora_encounter,
    get_preset_finale_vault,
)
from app.engine.characters import CharacterSheet, InventoryItem, default_campaign_stats
from app.engine.data_store import GameData
from app.engine.dice import roll_dice
from app.engine.experience import award_experience, get_experience_status
from app.engine.inventory_state import generate_item_uid, validate_domar_addition
from app.engine.logistics import award_companion_bond_xp
from app.engine.solo_campaign import (
    get_active_campaign,
    get_active_campaign_modifiers,
    has_active_campaign,
    record_endless_vault_clear,
    recover_signal_fragment,
    sync_campaign_spine_progress,
)
from app.engine.survival import (
    apply_poison_exposure,
    apply_radiation_exposure,
    is_explorer_in_stasis,
)
from app.engine.workshop import (
    build_combat_creature_from_robot,
    evaluate_robot_clearance,
    get_active_companion_robot,
)
from app.engine.world_lore import (
    adjust_faction_reputation,
    discover_lore_entry,
    ensure_expedition_living_fields,
    evaluate_alliance_standing,
    get_sector_profile,
    refresh_explorer_titles,
    resolve_scene_image,
    sync_sector_contract_progress,
)

SECTOR_INSTALLATION_ARCHETYPES: dict[str, str] = {
    "sector-7-shattered-spire": "Orbital Relay Command Bunker",
    "glass-crater-basin": "Hardened Isotope Research Silo",
    "bramble-verge": "Subterranean Botanical Gene-Vault",
    "rustbelt-deadlands": "Automated Cybernetics Foundry",
    "old-metro-floodplain": "Sunken Mass-Transit Control Hub",
    "cinder-ridge-sector": "Mountain Military Fortification",
    "mech-land-fringe-44": "Central Agro-Brain Robotics Core",
    "starport-omega-deadzone": "Sealed Starship Hangar Archive",
}
DEFAULT_INSTALLATION_TITLE = "Pre-Cataclysm Sub-Surface Archive"

APOCALYPSE_CORE_FINALE_ARCHETYPE: dict[str, Any] = {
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

OPERATIONAL_STATES: dict[str, dict[str, str]] = {
    "depowered": {
        "label": "Depowered Tomb",
        "summary": (
            "Emergency glow-strips died centuries ago. Corroded bulkheads, dead relays, "
            "and mutant scavengers haunt the silent dark shafts."
        ),
    },
    "active": {
        "label": "Active Facility",
        "summary": (
            "Broadcast power still hums through duralloy conduits. Five-Stage Robot I.D. "
            "locks, laser grids, and tireless Security Robots hold the decks."
        ),
    },
    "manned": {
        "label": "Manned Outpost",
        "summary": (
            "A Cryptic Alliance expedition camps behind sandbagged airlocks. Diplomacy, "
            "subterfuge, sabotage, or steel will open the vault."
        ),
    },
}

_STATE_WEIGHTS_BY_SECTOR: dict[str, tuple[tuple[str, int], ...]] = {
    "sector-7-shattered-spire": (("depowered", 35), ("active", 35), ("manned", 30)),
    "glass-crater-basin": (("depowered", 50), ("active", 30), ("manned", 20)),
    "bramble-verge": (("depowered", 50), ("active", 30), ("manned", 20)),
    "rustbelt-deadlands": (("depowered", 25), ("active", 50), ("manned", 25)),
    "old-metro-floodplain": (("depowered", 50), ("active", 30), ("manned", 20)),
    "cinder-ridge-sector": (("depowered", 25), ("active", 50), ("manned", 25)),
    "mech-land-fringe-44": (("depowered", 25), ("active", 50), ("manned", 25)),
    "starport-omega-deadzone": (("depowered", 35), ("active", 35), ("manned", 30)),
}
_DEFAULT_STATE_WEIGHTS: tuple[tuple[str, int], ...] = (
    ("depowered", 34),
    ("active", 33),
    ("manned", 33),
)

_ALERT_ORDER: tuple[str, ...] = ("stealth", "cautious", "lockdown")
_ALERT_LABELS: dict[str, str] = {
    "stealth": "Stealth",
    "cautious": "Cautious",
    "lockdown": "Lockdown",
}

_WATCH_LABELS: dict[int, str] = {
    1: "Dawn",
    2: "Morning",
    3: "Midday",
    4: "Afternoon",
    5: "Dusk",
    6: "Night",
}

_BLOCKING_EVENT_TYPES: frozenset[str] = frozenset({"encounter", "ambush", "robot", "alliance"})
_MAX_JOURNAL_ENTRIES = 120
_STAGE_ROMAN: dict[int, str] = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V"}

# Curated 1978 guardians verified against data/creatures.json and data/robots.json.
_GUARDIAN_POOLS: dict[str, dict[int, tuple[str, ...]]] = {
    "depowered": {
        0: ("zarn", "podog"),
        1: ("badder", "terl"),
        2: ("hoop", "android-worker"),
        3: ("hisser", "android-warrior", "sleeth"),
    },
    "active": {
        0: ("engineering-bot-light-duty", "general-household-robotoid"),
        1: ("engineering-bot-standard", "security-robotoid"),
        2: ("security-robotoid", "supervisory-borg"),
        3: ("supervisory-borg", "defense-attack-borg"),
    },
    "manned": {
        0: ("ark", "arn", "podog"),
        1: ("badder", "brutorz", "android-worker"),
        2: ("hoop", "yexil", "android-worker"),
        3: ("android-warrior", "android-thinker", "sleeth"),
    },
}

_ROOM_BLUEPRINTS: dict[str, tuple[dict[str, str], ...]] = {
    "depowered": (
        {
            "code": "R1",
            "role": "entry",
            "name": "Collapsed Outer Airlock",
            "description": (
                "A buckled duralloy blast door leans half off its corroded track. Cold air "
                "breathes up from unlit shafts dusted with ancient rust and pawprints."
            ),
            "scene_image": "/assets/images/scenes/poi-vault.webp",
        },
        {
            "code": "R2",
            "role": "corridor",
            "name": "Dead-Power Service Gallery",
            "description": (
                "Sagging conduit trays frame a dark subterranean gallery littered with dead "
                "power cells, snapped trip-wires, and scavenger bone heaps."
            ),
            "scene_image": "/assets/images/scenes/vault-corridor-depowered.webp",
        },
        {
            "code": "R3",
            "role": "auxiliary",
            "name": "Dust-Choked Auxiliary Annex",
            "description": (
                "Cracked consoles surround a dry coolant basin and a sealed side escape hatch "
                "leading back to the surface. Clearing this deck secures a safe exit."
            ),
            "scene_image": "/assets/images/scenes/vault-command-annex.webp",
        },
        {
            "code": "R4",
            "role": "core",
            "name": "Sealed Core Archive Vault",
            "description": (
                "Beyond a foot-thick pressure wheel sleeps the untouched heart of the Tomb: "
                "an Ancient vault plinth gleaming faintly beneath centuries of fallout dust."
            ),
            "scene_image": "/assets/images/scenes/vault-reactor-core.webp",
        },
    ),
    "active": (
        {
            "code": "R1",
            "role": "entry",
            "name": "Checkpoint Blast Airlock",
            "description": (
                "Pale amber strip-lights flare awake as a stenciled scanner eye tracks you "
                "above the Five-Stage Robot I.D. gate. Broadcast power hums through the floor."
            ),
            "scene_image": "/assets/images/scenes/poi-vault.webp",
        },
        {
            "code": "R2",
            "role": "corridor",
            "name": "Laser-Grid Security Corridor",
            "description": (
                "Mirror-slick ceramic walls reflect pulsing red aperture beams and ceiling "
                "turret tracks. Somewhere ahead, servo feet click in a patrol loop."
            ),
            "scene_image": "/assets/images/scenes/vault-laser-corridor.webp",
        },
        {
            "code": "R3",
            "role": "auxiliary",
            "name": "Reactor Sub-Station Deck",
            "description": (
                "Thick insulated cables feed humming relay banks beside an auxiliary lift shaft "
                "back to daylight. Disabling or clearing this hub unlocks safe extraction."
            ),
            "scene_image": "/assets/images/scenes/vault-command-annex.webp",
        },
        {
            "code": "R4",
            "role": "core",
            "name": "Armored Core Command Vault",
            "description": (
                "A hexagonal blast iris guards the preserved Core cradle. Inside sit untouched "
                "high-complexity Ancient artifacts pulsing beneath active containment glass."
            ),
            "scene_image": "/assets/images/scenes/vault-reactor-core.webp",
        },
    ),
    "manned": (
        {
            "code": "R1",
            "role": "entry",
            "name": "Sandbagged Gatehouse Airlock",
            "description": (
                "Painted faction banners droop beside salvaged floodlights and stacked ammo crates. "
                "Armed sentries watch the outer threshold with suspicious eyes."
            ),
            "scene_image": "/assets/images/scenes/poi-alliance-outpost.webp",
        },
        {
            "code": "R2",
            "role": "corridor",
            "name": "Occupied Sub-Level Gallery",
            "description": (
                "Canvas tarps divide the Ancient hall into supply pens, rattle-wire alarms, and "
                "watch posts rigged with salvaged lanterns and crossbow rests."
            ),
            "scene_image": "/assets/images/scenes/vault-corridor-depowered.webp",
        },
        {
            "code": "R3",
            "role": "auxiliary",
            "name": "Alliance Command War Room",
            "description": (
                "Officers huddle over glowing acetate maps while a side ventilation shaft offers "
                "a clean rope route to the surface. Securing this room completes the main objective."
            ),
            "scene_image": "/assets/images/scenes/vault-command-annex.webp",
        },
        {
            "code": "R4",
            "role": "core",
            "name": "Contested Core Reliquary",
            "description": (
                "Flares hiss around the faction's prized prize: a still-cracked Pre-Cataclysm Core "
                "strongbox defended by the expedition's fiercest champion."
            ),
            "scene_image": "/assets/images/scenes/vault-reactor-core.webp",
        },
    ),
}

_MUTATION_FAMILY_RULES: tuple[tuple[str, tuple[str, ...], str, str], ...] = (
    (
        "telekinetic",
        ("telekinesis", "repulsion field", "force field", "magnetic control", "density control"),
        "project unseen pressure to shift locks and deflect beams",
        "Silent vectors bend rusted tumblers and part live interlocks without leaving a scratch.",
    ),
    (
        "intellect",
        (
            "molecular understanding",
            "genius capability",
            "heightened intelligence",
            "dual brain",
            "heightened brain talent",
            "intuition",
            "precognition",
        ),
        "decode the Pre-Cataclysm interlock logic at a glance",
        "Every glyph, dial, and relay trace snaps into crystal-clear sequence inside your mind.",
    ),
    (
        "agility",
        (
            "heightened dexterity",
            "chameleon",
            "increased speed",
            "heightened balance",
            "wings",
            "shapechange",
            "light wave manipulation",
            "planar travel",
            "phas",
        ),
        "slip cleanly past sensors and tripwires",
        "With uncanny grace and muted silhouette, you ghost straight past the security sweep.",
    ),
    (
        "energy",
        (
            "electrical generation",
            "heat generation",
            "light generation",
            "radiated eyes",
            "pyrokinesis",
            "cryokinesis",
            "absorption",
            "molecular disruption",
            "electr",
            "laser",
            "energy",
        ),
        "surge or ground the lock circuitry directly",
        "A calibrated burst pops the relay bus cleanly before the klaxon can even spool up.",
    ),
    (
        "psychic",
        (
            "mental blast",
            "telepathy",
            "empathy",
            "illusion generation",
            "mental control",
            "mass mind",
            "radar/sonar",
            "fear impulse",
            "hostility field",
            "sound imitation",
        ),
        "cloud sentry minds or sense hidden threats",
        "Phantom echoes and calm psychic pressure steer attention cleanly away from the breach.",
    ),
    (
        "might",
        (
            "heightened strength",
            "partial carapace",
            "regeneration",
            "heightened constitution",
            "quills/spines",
            "oversized body parts",
            "multiple body parts",
        ),
        "brace through hazards and pry jammed bulkheads",
        "Ancient hinges groan and give way cleanly under your mutated physique.",
    ),
)

_DEFAULT_FALLBACK_ALLIANCES: tuple[dict[str, str], ...] = (
    {"id": "restorationists", "name": "Restorationists", "secret_sign": "Three tapped fingers"},
    {"id": "the-archivists", "name": "The Archivists", "secret_sign": "Raised palm triangle"},
    {"id": "the-iron-society", "name": "The Iron Society", "secret_sign": "Clenched iron fist"},
    {"id": "knights-of-genetic-purity", "name": "Knights of Genetic Purity", "secret_sign": "Double salute"},
    {"id": "the-followers-of-the-voice", "name": "The Followers of the Voice", "secret_sign": "Two cupped ears"},
)


def _resolve_rng(rng: random.Random | None) -> random.Random:
    return rng if rng is not None else random.Random()


def _stable_blueprint_seed(sector_id: str, expedition_seed: int, q: int, r: int) -> int:
    token = f"{sector_id}|{int(expedition_seed)}|{int(q)}|{int(r)}".encode("utf-8")
    digest = hashlib.sha256(token).hexdigest()
    return int(digest[:12], 16)


def _clamp_attr(val: int) -> int:
    return max(3, min(18, int(val)))


def _attr_mod(val: int) -> int:
    return max(-2, min(3, (_clamp_attr(val) - 10) // 2))


def _is_fallen(character: CharacterSheet) -> bool:
    if int(character.current_hp) <= 0:
        return True
    for hazard in character.active_hazards:
        if not isinstance(hazard, dict):
            continue
        if (
            bool(hazard.get("fatal"))
            or bool(hazard.get("lethal_expired"))
            or str(hazard.get("note") or "").strip().lower() == "radiation_fatal"
        ):
            return True
    return False


def _find_hex(expedition: dict[str, Any], q: int, r: int) -> dict[str, Any] | None:
    for entry in expedition.get("hexes", []):
        if int(entry.get("q", 999)) == int(q) and int(entry.get("r", 999)) == int(r):
            return entry
    return None


def _has_blocking_non_delve_event(expedition: dict[str, Any]) -> dict[str, Any] | None:
    pending = expedition.get("pending_event")
    if not isinstance(pending, dict) or bool(pending.get("resolved")):
        return None
    event_type = str(pending.get("event_type") or "").strip().lower()
    choices = pending.get("choices")
    if event_type in _BLOCKING_EVENT_TYPES and isinstance(choices, list) and len(choices) > 0:
        return pending
    return None


def _bump_stat(character: CharacterSheet, key: str, delta: int = 1) -> CharacterSheet:
    stats = default_campaign_stats()
    if isinstance(character.campaign_stats, dict):
        for k, v in character.campaign_stats.items():
            if isinstance(v, int):
                stats[k] = v
    stats[key] = max(0, int(stats.get(key, 0)) + int(delta))
    return character.model_copy(update={"campaign_stats": stats})


def _append_journal(
    character: CharacterSheet,
    *,
    day: int,
    watch: int,
    hex_coord: str,
    terrain: str,
    event_type: str,
    title: str,
    flavor: str,
    mechanics: str,
) -> list[dict[str, Any]]:
    existing = copy.deepcopy(character.campaign_journal)
    entry: dict[str, Any] = {
        "id": f"jrnl-{uuid.uuid4().hex[:8]}",
        "day": int(day),
        "watch": int(watch),
        "watch_label": _WATCH_LABELS.get(int(watch), "Morning"),
        "hex_coord": str(hex_coord),
        "terrain": str(terrain),
        "event_type": str(event_type),
        "title": str(title),
        "flavor": str(flavor),
        "mechanics": str(mechanics),
    }
    return [entry, *existing][:_MAX_JOURNAL_ENTRIES]


def _pick_weighted(rng: random.Random, weights: tuple[tuple[str, int], ...]) -> str:
    total = sum(w for _, w in weights)
    roll = rng.randint(1, total)
    cursor = 0
    for key, weight in weights:
        cursor += weight
        if roll <= cursor:
            return key
    return weights[0][0]


def _resolve_sector_key(sector_id: str | None, sector_name: str | None) -> tuple[str, str]:
    raw_id = (sector_id or "").strip().lower()
    if raw_id in SECTOR_INSTALLATION_ARCHETYPES:
        profile = get_sector_profile(raw_id)
        return raw_id, str(sector_name or profile.get("name") or raw_id)
    profile = get_sector_profile(sector_name or raw_id)
    resolved_id = str(profile.get("id") or "sector-7-shattered-spire").strip().lower()
    resolved_name = str(sector_name or profile.get("name") or "Sector 7: The Shattered Spire")
    return resolved_id, resolved_name


def _pick_alliance(data: GameData | None, rng: random.Random) -> dict[str, Any]:
    raw_alliances: list[dict[str, Any]] = []
    if data is not None and isinstance(data.alliances, dict):
        raw_alliances = [
            dict(a) for a in (data.alliances.get("alliances") or []) if isinstance(a, dict)
        ]
    pool = raw_alliances or [dict(a) for a in _DEFAULT_FALLBACK_ALLIANCES]
    return copy.deepcopy(rng.choice(pool))


def _resolve_alliance_by_id(data: GameData | None, faction_id: str | None) -> dict[str, Any] | None:
    needle = str(faction_id or "").strip().lower()
    if not needle:
        return None
    if data is not None and isinstance(data.alliances, dict):
        for entry in data.alliances.get("alliances") or []:
            if isinstance(entry, dict) and str(entry.get("id") or "").strip().lower() == needle:
                return dict(entry)
    for entry in _DEFAULT_FALLBACK_ALLIANCES:
        if entry["id"].lower() == needle:
            return dict(entry)
    return None


def _alert_index(level: str | None) -> int:
    clean = str(level or "stealth").strip().lower()
    return _ALERT_ORDER.index(clean) if clean in _ALERT_ORDER else 0


def _escalate_alert(delve: dict[str, Any], steps: int = 1) -> str:
    idx = min(len(_ALERT_ORDER) - 1, _alert_index(delve.get("alert_level")) + max(0, int(steps)))
    new_level = _ALERT_ORDER[idx]
    delve["alert_level"] = new_level
    delve["alert_label"] = _ALERT_LABELS[new_level]
    return new_level


def is_vault_delve_active(expedition: dict[str, Any] | None) -> bool:
    """Return True when the explorer is currently inside an in-progress Tomb delve."""
    if not isinstance(expedition, dict):
        return False
    active = expedition.get("active_delve")
    return isinstance(active, dict) and str(active.get("status") or "").strip().lower() == "in_progress"


def preview_vault_installation(
    *,
    sector_id: str | None = None,
    sector_name: str | None = None,
    seed: int = 1978,
    q: int = 0,
    r: int = 0,
    data: GameData | None = None,
) -> dict[str, Any]:
    """Deterministically preview a Vault's 1978 installation archetype and operational state."""
    resolved_id, resolved_name = _resolve_sector_key(sector_id, sector_name)
    title = SECTOR_INSTALLATION_ARCHETYPES.get(resolved_id, DEFAULT_INSTALLATION_TITLE)
    bp_rng = random.Random(_stable_blueprint_seed(resolved_id, seed, q, r))
    weights = _STATE_WEIGHTS_BY_SECTOR.get(resolved_id, _DEFAULT_STATE_WEIGHTS)
    op_state = _pick_weighted(bp_rng, weights)
    state_meta = OPERATIONAL_STATES[op_state]
    security_stage = bp_rng.randint(2, 4) if op_state == "active" else bp_rng.randint(1, 3)

    faction_id: str | None = None
    faction_name: str | None = None
    if op_state == "manned":
        alliance = _pick_alliance(data, bp_rng)
        faction_id = str(alliance.get("id") or "").strip().lower() or None
        faction_name = str(alliance.get("name") or "Cryptic Alliance").strip()

    return {
        "sector_id": resolved_id,
        "sector_name": resolved_name,
        "title": title,
        "operational_state": op_state,
        "operational_state_label": state_meta["label"],
        "operational_state_summary": state_meta["summary"],
        "security_stage": security_stage,
        "faction_id": faction_id,
        "faction_name": faction_name,
    }


def _match_character_mutation(character: CharacterSheet) -> dict[str, str] | None:
    """Find the explorer's best non-defect mutation for Tomb delving."""
    for mut in (*character.mental_mutations, *character.physical_mutations):
        if mut.is_defect:
            continue
        raw_name = mut.name.strip()
        if not raw_name:
            continue
        low = raw_name.lower()
        if "defenselessness" in low or "poor " in low or "no resistance" in low:
            continue
        for family, keywords, verb, success_line in _MUTATION_FAMILY_RULES:
            if any(kw in low for kw in keywords):
                return {
                    "family": family,
                    "name": raw_name,
                    "verb": verb,
                    "success_line": success_line,
                }
    return None


def _living_companion(character: CharacterSheet) -> dict[str, Any] | None:
    robot = get_active_companion_robot(character)
    if robot is None:
        return None
    hp = int(robot.get("current_hp") or robot.get("hp") or 0)
    if hp <= 0 or bool(robot.get("destroyed")):
        return None
    return robot


def _get_finale_vault_spec(
    character: CharacterSheet | None,
    sector_id: str | None,
) -> dict[str, Any] | None:
    if character is None:
        return None
    campaign = get_active_campaign(character)
    if campaign is None or bool(campaign.get("is_endless")):
        return None
    target_sector = str(campaign.get("finale_sector_id") or "").strip().lower()
    if not target_sector or str(sector_id or "").strip().lower() != target_sector:
        return None
    spine = campaign.get("spine") or {}
    if not bool(spine.get("omega_clearance")) or bool(spine.get("finale_completed")):
        return None
    spec = get_preset_finale_vault(campaign.get("preset_id"))
    return spec if spec is not None else copy.deepcopy(APOCALYPSE_CORE_FINALE_ARCHETYPE)


def _is_finale_vault_eligible(
    character: CharacterSheet | None,
    sector_id: str | None,
) -> bool:
    return _get_finale_vault_spec(character, sector_id) is not None


def _build_room_choices(
    character: CharacterSheet,
    delve: dict[str, Any],
    room_index: int,
    data: GameData | None = None,
) -> list[dict[str, Any]]:
    """Generate 2 to 4 dynamic character-aware choices for the active Vault room."""
    op_state = str(delve.get("operational_state") or "depowered")
    security_stage = max(1, min(5, int(delve.get("security_stage") or 2)))
    roman_stage = _STAGE_ROMAN.get(security_stage, str(security_stage))
    alert_idx = _alert_index(delve.get("alert_level"))
    vault_dc_bonus = int(get_active_campaign_modifiers(character)["vault_dc_bonus"])
    room_dc = 7 + (1 if room_index >= 2 else 0) + (1 if alert_idx >= 2 else 0) + vault_dc_bonus
    is_finale = bool(delve.get("is_finale_vault"))

    choices: list[dict[str, Any]] = []
    mut_match = _match_character_mutation(character)
    companion = _living_companion(character)
    clearance = evaluate_robot_clearance(character, security_stage)
    char_stage = character.stage_id

    # 0. Bespoke Act IV Finale Vault options
    if is_finale and room_index == 0:
        choices.append(
            {
                "id": "omega_bypass",
                "label": "Broadcast Omega Clearance (Auto-Pass Seal)",
                "tag": "Omega",
                "tag_kind": "tech",
                "style": "primary",
                "hint": "Uses Act III Omega Clearance · Instant silent bypass of Stage IV airlock",
                "disabled": False,
                "disabled_reason": None,
            }
        )
    elif is_finale and room_index == 1:
        in_mod = _attr_mod(character.attributes.intelligence)
        bonus = 3 if int(character.attributes.intelligence) >= 14 else 2
        choices.append(
            {
                "id": "omega_lore_decode",
                "label": "Decode 2322 Ghost Telemetry (IN Check)",
                "tag": "2322 Log",
                "tag_kind": "tech",
                "style": "primary",
                "hint": f"IN check 2d6 {in_mod + bonus:+d} vs {room_dc} · Unlocks April 17 records",
                "disabled": False,
                "disabled_reason": None,
            }
        )

    # 1. Mutation specialized choice
    if mut_match is not None:
        choices.append(
            {
                "id": "mut_bypass",
                "label": f"Channel {mut_match['name']}",
                "tag": "Mutation",
                "tag_kind": "mutation",
                "style": "primary",
                "hint": f"Use {mut_match['name']} (+3 bonus vs {room_dc}) · Stealth preserved",
                "disabled": False,
                "disabled_reason": None,
            }
        )

    # 2. Companion Robot choice
    if companion is not None:
        robot_name = str(companion.get("name") or "Companion Robot").strip()
        features = {str(f).strip().lower() for f in (companion.get("features") or [])}
        comp_action = (
            "Broadcast Clearance Signal"
            if op_state == "active"
            else ("Scout Tripwires & Flanking" if op_state == "depowered" else "Relay Distraction Sweep")
        )
        comp_bonus = 3 if "sensor_targeting" in features else 2
        if int(companion.get("security_stage") or 0) >= security_stage and op_state == "active":
            comp_bonus += 2
        choices.append(
            {
                "id": "companion_assist",
                "label": f"Send {robot_name}: {comp_action}",
                "tag": "Companion",
                "tag_kind": "companion",
                "style": "primary" if not choices else "secondary",
                "hint": f"Robot assist (+{comp_bonus} vs {room_dc}) · Shields explorer on fail",
                "disabled": False,
                "disabled_reason": None,
            }
        )

    # 3. Social parley for Manned Outpost
    if op_state == "manned":
        alliance = _resolve_alliance_by_id(data, delve.get("faction_id")) or {
            "id": str(delve.get("faction_id") or ""),
            "name": str(delve.get("faction_name") or "Cryptic Alliance"),
        }
        standing = evaluate_alliance_standing(alliance, character)
        ch_mod = _attr_mod(character.attributes.charisma)
        rep_mod = int(standing.get("reaction_mod") or 0)
        choices.append(
            {
                "id": "faction_parley",
                "label": f"Parley with {alliance.get('name', 'Alliance')} ({standing.get('standing', 'Neutral')})",
                "tag": "Parley",
                "tag_kind": "social",
                "style": "primary" if not choices else "secondary",
                "hint": f"2d6 {ch_mod:+d} CH {rep_mod:+d} Standing vs {room_dc} · Keeps peace",
                "disabled": False,
                "disabled_reason": None,
            }
        )

    # 4. 5-Stage Robot I.D. / Tech choice
    if op_state == "active" or len(choices) < 2 or room_index in (0, 2, 3):
        if char_stage is not None and int(char_stage) >= security_stage and op_state == "active":
            tech_label = f"Stage {_STAGE_ROMAN.get(int(char_stage), str(char_stage))} I.D. Override (Auto-Pass)"
            tech_hint = f"Meets Stage {roman_stage} security · Instant silent bypass"
        elif op_state == "active":
            in_mod = _attr_mod(character.attributes.intelligence)
            psh_note = " +2 PSH" if clearance.get("is_psh") else ""
            tech_label = f"Spoof Stage {roman_stage} Security Relay"
            tech_hint = f"IN check 2d6 {in_mod:+d}{psh_note} vs {room_dc} · Low alert"
        else:
            in_mod = _attr_mod(character.attributes.intelligence)
            tech_label = "Bypass Locks & Diagnostics (IN Check)"
            tech_hint = f"IN check 2d6 {in_mod:+d} vs {room_dc} · Quiet technical entry"
        choices.append(
            {
                "id": "tech_override",
                "label": tech_label,
                "tag": f"Stage {roman_stage}" if op_state == "active" else "Tech",
                "tag_kind": "tech",
                "style": "primary" if not choices else "secondary",
                "hint": tech_hint,
                "disabled": False,
                "disabled_reason": None,
            }
        )

    # 5. Combat guardian & physical force choices
    include_guardian = room_index >= 1 or alert_idx >= 2
    if include_guardian:
        choices.append(
            {
                "id": "fight_guardian",
                "label": "Engage Vault Guardian in Combat Arena",
                "tag": "Combat",
                "tag_kind": "combat",
                "style": "danger",
                "hint": "Launch turn-based battle · Victory clears this room",
                "disabled": False,
                "disabled_reason": None,
            }
        )
    else:
        ps_dx = max(_attr_mod(character.attributes.physical_strength), _attr_mod(character.attributes.dexterity))
        choices.append(
            {
                "id": "force_push",
                "label": "Force the Bulkhead (PS/DX Push)",
                "tag": "Force",
                "tag_kind": "risk",
                "style": "secondary",
                "hint": f"2d6 {ps_dx:+d} vs {room_dc} · Noisy (may raise Alert)",
                "disabled": False,
                "disabled_reason": None,
            }
        )

    # Trim smartly to at most 4 choices while preserving core tactical variety.
    if len(choices) > 4:
        priority_ids: list[str] = []
        if is_finale and room_index == 0:
            priority_ids.append("omega_bypass")
        elif is_finale and room_index == 1:
            priority_ids.append("omega_lore_decode")
        if include_guardian:
            priority_ids.append("fight_guardian")
        else:
            priority_ids.append("force_push")
        if op_state == "manned":
            priority_ids.append("faction_parley")
        if mut_match is not None:
            priority_ids.append("mut_bypass")
        if companion is not None:
            priority_ids.append("companion_assist")
        priority_ids.append("tech_override")
        keep = set(priority_ids[:4])
        choices = [c for c in choices if c["id"] in keep][:4]

    # Guarantee at least 2 choices per room.
    if len(choices) < 2:
        choices.append(
            {
                "id": "force_push",
                "label": "Push Forward Carefully (PS/DX Check)",
                "tag": "Force",
                "tag_kind": "risk",
                "style": "secondary",
                "hint": f"2d6 vs {room_dc} · Direct approach",
                "disabled": False,
                "disabled_reason": None,
            }
        )

    return choices


def _refresh_active_room_choices(
    character: CharacterSheet,
    delve: dict[str, Any],
    data: GameData | None = None,
) -> None:
    cur_idx = int(delve.get("current_room_index", 0))
    for room in delve.get("rooms", []):
        r_idx = int(room.get("index", 0))
        if room.get("status") == "cleared":
            room["choices"] = []
        elif r_idx == cur_idx and delve.get("status") == "in_progress":
            room["status"] = "current"
            room["choices"] = _build_room_choices(character, delve, r_idx, data=data)
        else:
            room["status"] = "locked"
            room["choices"] = []


def _append_delve_log(
    delve: dict[str, Any],
    *,
    room_code: str,
    title: str,
    flavor: str,
    mechanics: str,
    tone: str = "info",
) -> None:
    entry = {
        "room": room_code,
        "title": title,
        "flavor": flavor,
        "mechanics": mechanics,
        "tone": tone,
    }
    delve["log"] = [entry, *(delve.get("log") or [])][:24]


def _estimate_single_hp(creature: dict[str, Any]) -> int:
    import re

    stats = creature.get("stats") if isinstance(creature.get("stats"), dict) else {}
    raw_hd = str(stats.get("hit_dice") or creature.get("hit_points") or "3").strip()
    fixed_match = re.search(r"(\d+)\s*(?:hit\s*points?|hp)", raw_hd, re.IGNORECASE)
    if fixed_match:
        return max(4, int(fixed_match.group(1)))
    range_match = re.match(r"^\s*(\d+)\s*[-–]\s*(\d+)", raw_hd)
    if range_match:
        avg_hd = (int(range_match.group(1)) + int(range_match.group(2))) / 2.0
        return max(4, int(round(avg_hd * 3.5)))
    num_match = re.match(r"^\s*(\d+)", raw_hd)
    if num_match:
        return max(4, int(round(int(num_match.group(1)) * 3.5)))
    return 14


def _party_single_hp_cap(character: CharacterSheet) -> tuple[int, str]:
    base_hp = max(12, int(character.max_hp))
    ac_bonus = max(0, min(9, 10 - int(character.armor_class))) * 3
    best_wc = max((int(w.weapon_class) for w in character.equipped_weapons), default=1)
    weapon_bonus = 15 if best_wc >= 10 else (8 if best_wc >= 7 else (4 if best_wc >= 4 else 0))
    mut_count = sum(
        1 for m in (*character.physical_mutations, *character.mental_mutations) if not m.is_defect
    )
    mut_bonus = min(20, mut_count * 4)
    comp = _living_companion(character)
    comp_bonus = 0
    tier_label = "Solo Scout"
    if comp is not None:
        comp_hp = max(0, int(comp.get("current_hp") or comp.get("hp") or 0))
        comp_scr = max(0, int(comp.get("energy_screen_hp") or comp.get("energy_screen_max_hp") or 0))
        comp_bonus = int(round(comp_hp * 0.85 + comp_scr * 0.5 + 10))
        r_name = str(comp.get("name") or "Companion").strip()
        tier_label = f"Solo + {r_name}"
    raw_power = base_hp + ac_bonus + weapon_bonus + mut_bonus + comp_bonus
    wounded_scale = 0.85 if character.current_hp < (character.max_hp * 0.5) else 1.0
    effective_power = max(16, int(round(raw_power * wounded_scale)))
    if comp is None and effective_power >= 65:
        tier_label = "Seasoned Solo"
    return max(14, min(85, int(round(effective_power * 0.85)))), tier_label


def _pick_guardian_for_room(
    data: GameData | None,
    character: CharacterSheet,
    delve: dict[str, Any],
    room_index: int,
    rng: random.Random,
) -> dict[str, Any]:
    camp_mods = get_active_campaign_modifiers(character)
    enemy_hp_mult = float(camp_mods["enemy_hp_mult"])

    if (
        bool(delve.get("uses_plant_guardians"))
        and data is not None
        and data.plant_mutations
    ):
        flora = build_mutant_flora_encounter(
            data,
            terrain="forest",
            difficulty=min(5, room_index + 2),
            rng=rng,
        )
        hp_cap, tier_label = _party_single_hp_cap(character)
        raw_hp = int(flora.get("hp_rolled") or flora["stats"].get("hit_points") or 20)
        room_scale = 0.72 + (0.14 * min(3, max(0, int(room_index))))
        base_hp = max(8, min(raw_hp, int(round(hp_cap * room_scale))))
        if int(room_index) == 3:
            base_hp = max(14, min(raw_hp, hp_cap))
        target_hp = max(8, round(base_hp * enemy_hp_mult))
        return {
            "creature_slug": flora["slug"],
            "creature_name": flora["name"],
            "creature_image": flora["image_url"],
            "custom_creature": flora,
            "is_mutant_flora": True,
            "encounter_roll": {
                "count": 1,
                "total_hp": target_hp,
                "individuals": [{"index": 1, "hp": target_hp, "rolls": []}],
            },
            "gm_balance": {
                "balanced": True,
                "adjusted": target_hp != raw_hp,
                "tier_label": tier_label,
                "max_total_hp": max(hp_cap, target_hp),
                "max_single_hp": max(hp_cap, target_hp),
                "total_hp": target_hp,
                "count": 1,
            },
        }

    op_state = str(delve.get("operational_state") or "depowered")
    room_pool = _GUARDIAN_POOLS.get(op_state, _GUARDIAN_POOLS["depowered"])
    slug_candidates = room_pool.get(min(3, max(0, int(room_index))), room_pool[1])
    chosen_slug = rng.choice(slug_candidates)

    creatures_by_slug: dict[str, dict[str, Any]] = {}
    robots_by_id: dict[str, dict[str, Any]] = {}
    if data is not None:
        for c in data.creatures:
            if isinstance(c, dict) and c.get("slug"):
                creatures_by_slug[str(c["slug"]).lower()] = c
        robot_list = (data.robots or {}).get("archetypes", []) if isinstance(data.robots, dict) else []
        for r in robot_list:
            if isinstance(r, dict) and r.get("id"):
                robots_by_id[str(r["id"]).lower()] = r

    creature_name = chosen_slug.replace("-", " ").title()
    creature_image: str | None = None
    raw_hp = 20

    if chosen_slug in creatures_by_slug:
        c = creatures_by_slug[chosen_slug]
        creature_name = str(c.get("name") or creature_name)
        creature_image = c.get("image") or c.get("image_url")
        raw_hp = _estimate_single_hp(c)
    elif chosen_slug in robots_by_id:
        r = robots_by_id[chosen_slug]
        built = build_combat_creature_from_robot(r, slug=str(r["id"]))
        creature_name = str(r.get("name") or creature_name)
        creature_image = built.get("image_url")
        raw_hp = int(r.get("hit_points") or 40)
    elif creatures_by_slug:
        fallback = next(iter(creatures_by_slug.values()))
        chosen_slug = str(fallback["slug"])
        creature_name = str(fallback.get("name") or chosen_slug)
        creature_image = fallback.get("image") or fallback.get("image_url")
        raw_hp = _estimate_single_hp(fallback)

    hp_cap, tier_label = _party_single_hp_cap(character)
    room_scale = 0.72 + (0.14 * min(3, max(0, int(room_index))))
    base_hp = max(8, min(raw_hp, int(round(hp_cap * room_scale))))
    if int(room_index) == 3:
        base_hp = max(14, min(raw_hp, hp_cap))
    target_hp = max(8, round(base_hp * enemy_hp_mult))

    return {
        "creature_slug": chosen_slug,
        "creature_name": creature_name,
        "creature_image": creature_image,
        "encounter_roll": {
            "count": 1,
            "total_hp": target_hp,
            "individuals": [{"index": 1, "hp": target_hp, "rolls": []}],
        },
        "gm_balance": {
            "balanced": True,
            "adjusted": target_hp != raw_hp,
            "tier_label": tier_label,
            "max_total_hp": max(hp_cap, target_hp),
            "max_single_hp": max(hp_cap, target_hp),
            "total_hp": target_hp,
            "count": 1,
        },
    }


def _roll_vault_artifact(
    data: GameData | None,
    *,
    charts: tuple[str, ...] | None,
    rng: random.Random,
) -> dict[str, Any]:
    """Roll a cloaked Ancient Relic, optionally restricted to higher-tier charts (e.g. B or C)."""
    if charts:
        allowed = {ch.strip().upper() for ch in charts}
        # Load items directly from GameData or default artifacts.json via roll_random_artifact fallback.
        items_pool: list[dict[str, Any]] = []
        if data is not None and isinstance(data.artifacts, dict):
            items_pool = [
                it
                for it in (data.artifacts.get("items") or [])
                if isinstance(it, dict) and str(it.get("chart") or "A").strip().upper() in allowed
            ]
        if not items_pool:
            from app.engine.artifacts import _load_default_artifacts

            default_data = _load_default_artifacts()
            items_pool = [
                it
                for it in (default_data.get("items") or [])
                if isinstance(it, dict) and str(it.get("chart") or "A").strip().upper() in allowed
            ]
        if items_pool:
            picked_item = dict(rng.choice(items_pool))
            cond_roll = roll_dice(2, 6, rng=rng)
            if cond_roll <= 2:
                cond_label, pct = "Obviously Broken", 0
            elif cond_roll <= 4:
                cond_label, pct = "Poor", 20
            elif cond_roll <= 7:
                cond_label, pct = "Fair", 40
            elif cond_roll <= 10:
                cond_label, pct = "Good", 60
            elif cond_roll == 11:
                cond_label, pct = "Excellent", 80
            else:
                cond_label, pct = "Perfect", 100
            return {
                "roll": None,
                "description": str(picked_item.get("name") or "Ancient Relic"),
                "matched_item": picked_item,
                "condition": {
                    "roll": cond_roll,
                    "condition": cond_label,
                    "chance_of_functioning": pct,
                },
                "mystery_image_url": "/assets/images/items/mystery-relic.webp",
            }

    salvage = roll_salvage(rng=rng, data=data)
    if not salvage.get("matched_item"):
        rand_art = roll_random_artifact(data, rng=rng)
        return {
            "roll": None,
            "description": str(rand_art["item"]["name"]),
            "matched_item": rand_art["item"],
            "condition": rand_art["condition"],
            "mystery_image_url": rand_art["mystery_image_url"],
        }
    return salvage


def _store_cloaked_relic(
    character: CharacterSheet,
    salvage: dict[str, Any],
    *,
    source_label: str,
) -> tuple[CharacterSheet, int, str]:
    """Append a cloaked Ancient Relic with immutable binding, fresh UID, and bumped revision."""
    matched = salvage["matched_item"]
    chart_label = str(matched.get("chart") or "A").strip().upper()[:8]
    artifact_id = str(matched.get("id") or "").strip()[:120]
    cond_info = salvage.get("condition") or {}
    cond = str(cond_info.get("condition") or "Fair")[:80]
    pct = int(cond_info.get("chance_of_functioning", 40))
    roll_val = salvage.get("roll")
    if roll_val is not None:
        relic_name = f"Unidentified Ancient Relic (Chart {chart_label}, d100={roll_val})"
    else:
        relic_name = f"Unidentified Ancient Relic (Chart {chart_label}, Vault)"
    notes = (
        f"{source_label} · Condition: {cond} ({pct}% works). "
        "Examine in Artifact Lab to identify."
    )
    copied_inv = [item.model_copy() for item in character.inventory]
    copied_inv.append(
        InventoryItem(
            name=relic_name[:160],
            quantity=1,
            notes=notes[:500],
            item_uid=generate_item_uid("inv"),
            relic_artifact_id=artifact_id,
            relic_condition=cond,
            relic_chart=chart_label,
            relic_examined=False,
        )
    )
    inv_idx = len(copied_inv) - 1
    updated = character.model_copy(
        update={
            "inventory": copied_inv,
            "inventory_revision": int(character.inventory_revision) + 1,
        }
    )
    return updated, inv_idx, relic_name


def _add_supply_item(
    character: CharacterSheet,
    name: str,
    notes: str,
    quantity: int = 1,
) -> tuple[CharacterSheet, int]:
    copied = [item.model_copy() for item in character.inventory]
    norm = name.strip().lower()
    for idx, entry in enumerate(copied):
        if entry.name.strip().lower() == norm and entry.notes.strip() == notes.strip():
            copied[idx] = entry.model_copy(update={"quantity": entry.quantity + quantity})
            return (
                character.model_copy(
                    update={
                        "inventory": copied,
                        "inventory_revision": int(character.inventory_revision) + 1,
                    }
                ),
                idx,
            )
    copied.append(
        InventoryItem(
            name=name[:160],
            quantity=quantity,
            notes=notes[:500],
            item_uid=generate_item_uid("inv"),
        )
    )
    return (
        character.model_copy(
            update={
                "inventory": copied,
                "inventory_revision": int(character.inventory_revision) + 1,
            }
        ),
        len(copied) - 1,
    )


def _add_domars(character: CharacterSheet, delta: int, context: str) -> CharacterSheet:
    if delta <= 0:
        return character
    new_total = validate_domar_addition(character.domars, delta, context=context)
    updated = character.model_copy(update={"domars": new_total})
    return _bump_stat(updated, "domars_earned", delta)


def _build_fresh_delve(
    data: GameData | None,
    expedition: dict[str, Any],
    current_hex: dict[str, Any],
    *,
    character: CharacterSheet | None = None,
) -> dict[str, Any]:
    resolved_sector_id, resolved_sector_name = _resolve_sector_key(
        str(expedition.get("sector_id") or ""),
        str(expedition.get("sector_name") or ""),
    )
    finale_spec = _get_finale_vault_spec(character, resolved_sector_id)
    if finale_spec is not None:
        spec = finale_spec
        rooms: list[dict[str, Any]] = []
        for idx, bp in enumerate(spec["rooms"]):
            rooms.append(
                {
                    "index": idx,
                    "code": bp["code"],
                    "name": bp["name"],
                    "role": bp["role"],
                    "status": "current" if idx == 0 else "locked",
                    "description": bp["description"],
                    "scene_image": bp["scene_image"],
                    "resolved_outcome": None,
                    "choices": [],
                }
            )
        return {
            "delve_id": f"delve-{uuid.uuid4().hex[:10]}",
            "archetype_id": spec["archetype_id"],
            "is_finale_vault": True,
            "uses_plant_guardians": bool(spec.get("uses_plant_guardians", False)),
            "title": spec["title"],
            "sector_id": resolved_sector_id,
            "sector_name": resolved_sector_name,
            "operational_state": spec["operational_state"],
            "operational_state_label": spec["operational_state_label"],
            "operational_state_summary": spec["operational_state_summary"],
            "security_stage": spec["security_stage"],
            "faction_id": None,
            "faction_name": None,
            "alert_level": "stealth",
            "alert_label": "Stealth",
            "status": "in_progress",
            "current_room_index": 0,
            "total_rooms": 4,
            "can_extract_complete": False,
            "pending_guardian_combat": None,
            "haul": {
                "xp": 0,
                "domars": 0,
                "relics": [],
                "supplies": [],
                "lore_slates": [],
            },
            "rooms": rooms,
            "log": [],
        }

    preview = preview_vault_installation(
        sector_id=str(expedition.get("sector_id") or ""),
        sector_name=str(expedition.get("sector_name") or ""),
        seed=int(expedition.get("seed") or 1978),
        q=int(current_hex.get("q", 0)),
        r=int(current_hex.get("r", 0)),
        data=data,
    )
    op_state = preview["operational_state"]
    blueprints = _ROOM_BLUEPRINTS[op_state]
    rooms: list[dict[str, Any]] = []
    for idx, bp in enumerate(blueprints):
        rooms.append(
            {
                "index": idx,
                "code": bp["code"],
                "name": bp["name"],
                "role": bp["role"],
                "status": "current" if idx == 0 else "locked",
                "description": bp["description"],
                "scene_image": bp["scene_image"],
                "resolved_outcome": None,
                "choices": [],
            }
        )
    return {
        "delve_id": f"delve-{uuid.uuid4().hex[:10]}",
        "title": preview["title"],
        "sector_id": preview["sector_id"],
        "sector_name": preview["sector_name"],
        "operational_state": op_state,
        "operational_state_label": preview["operational_state_label"],
        "operational_state_summary": preview["operational_state_summary"],
        "security_stage": preview["security_stage"],
        "faction_id": preview["faction_id"],
        "faction_name": preview["faction_name"],
        "alert_level": "stealth",
        "alert_label": "Stealth",
        "status": "in_progress",
        "current_room_index": 0,
        "total_rooms": 4,
        "can_extract_complete": False,
        "pending_guardian_combat": None,
        "haul": {
            "xp": 0,
            "domars": 0,
            "relics": [],
            "supplies": [],
            "lore_slates": [],
        },
        "rooms": rooms,
        "log": [],
    }


def _build_delve_event(
    delve: dict[str, Any],
    *,
    expedition: dict[str, Any],
    current_hex: dict[str, Any],
    title: str,
    flavor_line: str,
    mechanics_line: str,
    rng: random.Random,
    resolved: bool = True,
    choices: list[dict[str, Any]] | None = None,
    inventory_index: int | None = None,
    relic_name: str | None = None,
    matched_item: dict[str, Any] | None = None,
) -> dict[str, Any]:
    day = int(expedition.get("day", 1))
    watch = int(expedition.get("watch", 1))
    cur_q = int(current_hex.get("q", expedition.get("current_q", 0)))
    cur_r = int(current_hex.get("r", expedition.get("current_r", 0)))
    terrain = str(current_hex.get("terrain") or "ruins")
    cur_idx = min(3, max(0, int(delve.get("current_room_index", 0))))
    room_img = delve["rooms"][cur_idx]["scene_image"] if delve.get("rooms") else resolve_scene_image(terrain, poi="vault_objective")
    ev: dict[str, Any] = {
        "id": f"evt-{rng.getrandbits(32):08x}",
        "event_type": "vault_objective",
        "title": title,
        "terrain": terrain,
        "terrain_label": terrain.replace("_", " ").title(),
        "scene_image": room_img,
        "landmark_name": delve["title"],
        "hex_coord": f"({cur_q}, {cur_r})",
        "day": day,
        "watch": watch,
        "watch_label": _WATCH_LABELS.get(watch, "Morning"),
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "resolved": resolved,
        "choices": choices if choices is not None else [],
    }
    if inventory_index is not None:
        ev["inventory_index"] = inventory_index
    if relic_name is not None:
        ev["relic_name"] = relic_name
    if matched_item is not None:
        ev["matched_item"] = matched_item
    return ev


def _build_delve_summary(
    delve: dict[str, Any],
    *,
    completed: bool,
    withdrawn_early: bool,
    finale_unlocked_now: bool = False,
    signal_fragment_recovered: dict[str, Any] | None = None,
) -> dict[str, Any]:
    haul = delve.get("haul") or {}
    cleared_count = sum(1 for r in (delve.get("rooms") or []) if r.get("status") == "cleared")
    return {
        "delve_id": delve.get("delve_id"),
        "archetype_id": delve.get("archetype_id"),
        "is_finale_vault": bool(delve.get("is_finale_vault")),
        "title": delve.get("title"),
        "operational_state": delve.get("operational_state"),
        "operational_state_label": delve.get("operational_state_label"),
        "faction_name": delve.get("faction_name"),
        "alert_level": delve.get("alert_level"),
        "alert_label": delve.get("alert_label"),
        "rooms_cleared": cleared_count,
        "total_rooms": 4,
        "core_breached": cleared_count >= 4,
        "completed": completed,
        "withdrawn_early": withdrawn_early,
        "finale_unlocked_now": finale_unlocked_now,
        "signal_fragment_recovered": copy.deepcopy(signal_fragment_recovered) if isinstance(signal_fragment_recovered, dict) else None,
        "haul": copy.deepcopy(haul),
    }


def _save_progress_on_hex(current_hex: dict[str, Any], delve: dict[str, Any]) -> None:
    current_hex["delve_progress"] = {
        "delve_id": delve["delve_id"],
        "archetype_id": delve.get("archetype_id"),
        "is_finale_vault": bool(delve.get("is_finale_vault")),
        "uses_plant_guardians": bool(delve.get("uses_plant_guardians")),
        "title": delve["title"],
        "sector_id": delve["sector_id"],
        "sector_name": delve["sector_name"],
        "operational_state": delve["operational_state"],
        "operational_state_label": delve["operational_state_label"],
        "operational_state_summary": delve["operational_state_summary"],
        "security_stage": delve["security_stage"],
        "faction_id": delve.get("faction_id"),
        "faction_name": delve.get("faction_name"),
        "alert_level": delve["alert_level"],
        "alert_label": delve["alert_label"],
        "current_room_index": delve["current_room_index"],
        "can_extract_complete": bool(delve.get("can_extract_complete")),
        "haul": copy.deepcopy(delve.get("haul") or {}),
        "rooms": copy.deepcopy(delve.get("rooms") or []),
        "log": copy.deepcopy(delve.get("log") or []),
    }


def _award_room_rewards(
    data: GameData | None,
    character: CharacterSheet,
    delve: dict[str, Any],
    room_index: int,
    *,
    stealth_bonus: bool,
    rng: random.Random,
) -> tuple[CharacterSheet, int, int, str | None, int | None, dict[str, Any] | None, list[str]]:
    """Grant one-time rewards when clearing a Vault room."""
    working = character
    is_finale_core = room_index == 3 and bool(delve.get("is_finale_vault"))
    base_xp_by_room = {0: 100, 1: 125, 2: 200, 3: 1000 if is_finale_core else 400}
    camp_mods = get_active_campaign_modifiers(working)
    vault_xp_mult = float(camp_mods["vault_xp_mult"])
    domars_mult = float(camp_mods["domars_mult"])
    xp_gain = round((base_xp_by_room.get(room_index, 100) + (25 if stealth_bonus else 0)) * vault_xp_mult)
    xp_res, working = award_experience(
        working,
        xp_gain,
        reason=f"Cleared {delve['title']} R{room_index + 1}",
    )
    xp_total = int(xp_res["xp_awarded"])
    domars_gain = 0
    relic_name: str | None = None
    inv_idx: int | None = None
    matched_item: dict[str, Any] | None = None
    extras: list[str] = []

    if room_index == 0:
        domars_gain = round(rng.randint(10, 25) * domars_mult)
        working = _add_domars(working, domars_gain, "Vault airlock cache")
    elif room_index == 1:
        domars_gain = round(rng.randint(15, 35) * domars_mult)
        working = _add_domars(working, domars_gain, "Vault corridor salvage")
        sup_name, sup_notes = rng.choice(
            (
                ("Anti-Radiation Serum", "Pre-Cataclysm radiation chelator recovered from Vault corridor."),
                ("Field Antidote", "Sealed field antidote kit recovered from Vault corridor."),
                ("Cur-In Dose", "Pre-Cataclysm universal poison cure from Vault corridor."),
            )
        )
        working, inv_idx = _add_supply_item(working, sup_name, sup_notes, quantity=1)
        delve["haul"]["supplies"].append(sup_name)
        extras.append(f"+1x {sup_name}")
    elif room_index == 2:
        domars_gain = round(rng.randint(25, 50) * domars_mult)
        working = _add_domars(working, domars_gain, "Vault auxiliary strongbox")
        lore_choice = "slate-stage-id-protocol" if delve["operational_state"] == "active" else "slate-tomb-security"
        slate, lore_xp, working = discover_lore_entry(working, lore_id=lore_choice, rng=rng)
        if slate:
            xp_total += lore_xp
            delve["haul"]["lore_slates"].append(str(slate["title"]))
            extras.append(f"Lore: {slate['title']}")
        # Auxiliary chamber drops an Ancient Relic if explorer hasn't found one yet in this delve.
        if rng.random() < 0.5 or not delve["haul"]["relics"]:
            salvage = _roll_vault_artifact(data, charts=None, rng=rng)
            working, inv_idx, relic_name = _store_cloaked_relic(
                working, salvage, source_label=f"{delve['title']} Auxiliary Relic"
            )
            matched_item = salvage.get("matched_item")
            delve["haul"]["relics"].append(relic_name)
            extras.append(f"Relic: {relic_name}")
    else:
        # Room 4 (Core Vault): guaranteed Chart B or C Ancient Relic (Chart C for Finale Core!) + big bonus Domars + Lore!
        raw_domars = rng.randint(100, 180) if is_finale_core else rng.randint(60, 120)
        domars_gain = round(raw_domars * domars_mult)
        working = _add_domars(working, domars_gain, "Vault Core prize")
        salvage = _roll_vault_artifact(data, charts=("C",) if is_finale_core else ("B", "C"), rng=rng)
        working, inv_idx, relic_name = _store_cloaked_relic(
            working, salvage, source_label=f"{delve['title']} Core Relic"
        )
        matched_item = salvage.get("matched_item")
        delve["haul"]["relics"].append(relic_name)
        extras.append(f"Core Relic: {relic_name}")
        for lore_id in ("slate-vault-echoes", "slate-tomb-security"):
            slate, lore_xp, working = discover_lore_entry(working, lore_id=lore_id, rng=rng)
            if slate:
                xp_total += lore_xp
                delve["haul"]["lore_slates"].append(str(slate["title"]))
                extras.append(f"Lore: {slate['title']}")
                break

    bond_update, working = award_companion_bond_xp(
        working,
        10,
        reason=f"Cleared {delve['title']} R{room_index + 1}",
        increment_vault_rooms=1,
    )
    if bond_update is not None:
        rank_note = f" -> Rank {bond_update['new_rank']} {bond_update['bond_title']}!" if bond_update["rank_up"] else ""
        extras.append(f"Bond +{bond_update['xp_awarded']} XP{rank_note}")

    delve["haul"]["xp"] = int(delve["haul"].get("xp", 0)) + xp_total
    delve["haul"]["domars"] = int(delve["haul"].get("domars", 0)) + domars_gain
    return working, xp_total, domars_gain, relic_name, inv_idx, matched_item, extras


def _complete_vault_delve(
    data: GameData | None,
    character: CharacterSheet,
    expedition: dict[str, Any],
    current_hex: dict[str, Any],
    delve: dict[str, Any],
    *,
    via_extraction: bool,
    rng: random.Random,
    lead_flavor: str,
    lead_mechanics: str,
    relic_name: str | None = None,
    inventory_index: int | None = None,
    matched_item: dict[str, Any] | None = None,
) -> tuple[CharacterSheet, dict[str, Any], dict[str, Any], int, str | None, int | None]:
    """Finalize Vault objective completion cleanly and clear active_delve."""
    working = character
    bonus_xp = 0

    # Guarantee at least 1 cloaked Ancient Relic if somehow none was recovered yet.
    if not delve["haul"].get("relics"):
        salvage = _roll_vault_artifact(data, charts=("B", "C") if not via_extraction else None, rng=rng)
        working, inventory_index, relic_name = _store_cloaked_relic(
            working, salvage, source_label=f"{delve['title']} Vault Relic"
        )
        matched_item = salvage.get("matched_item")
        delve["haul"]["relics"].append(relic_name)

    if via_extraction:
        vault_xp_mult = float(get_active_campaign_modifiers(working)["vault_xp_mult"])
        xp_res, working = award_experience(
            working,
            round(150 * vault_xp_mult),
            reason=f"Extracted with objective data from {delve['title']}",
        )
        bonus_xp = int(xp_res["xp_awarded"])
        delve["haul"]["xp"] = int(delve["haul"].get("xp", 0)) + bonus_xp

    cargo_haul_note = ""
    active_vehicle = expedition.get("active_vehicle")
    if (
        isinstance(active_vehicle, dict)
        and str(active_vehicle.get("status") or "operational") == "operational"
        and int(active_vehicle.get("cargo_bonus") or 0) >= 1
    ):
        cargo_bonus = int(active_vehicle["cargo_bonus"])
        haul_domars = 15 * cargo_bonus
        working = _add_domars(working, haul_domars, "Vault vehicle cargo haul bonus")
        delve["haul"]["domars"] = int(delve["haul"].get("domars", 0)) + haul_domars
        cargo_haul_note = (
            f" {active_vehicle.get('name', 'Vehicle')} cargo haul: +{haul_domars} bonus Domars "
            f"(+{cargo_bonus} cargo)."
        )

    working = _bump_stat(working, "vaults_breached", 1)
    current_hex["cleared"] = True
    current_hex["scavenged"] = True
    current_hex.pop("delve_progress", None)
    expedition["objective_completed"] = True
    expedition["vault_installation_name"] = str(delve.get("title") or "")
    if delve.get("faction_id"):
        expedition["vault_faction_id"] = str(delve["faction_id"]).strip().lower()
    delve["status"] = "completed"
    delve["pending_guardian_combat"] = None
    for room in delve.get("rooms", []):
        room["choices"] = []
    expedition["active_delve"] = None
    sync_sector_contract_progress(expedition)

    signal_fragment_recovered: dict[str, Any] | None = None
    finale_unlocked_now = False
    if has_active_campaign(working):
        delve_sector_id = str(delve.get("sector_id") or expedition.get("sector_id") or "")
        delve_sector_name = str(delve.get("sector_name") or expedition.get("sector_name") or "")
        active_camp_check = get_active_campaign(working)
        if active_camp_check is not None and bool(active_camp_check.get("is_endless")):
            _, working = record_endless_vault_clear(
                working,
                str(delve.get("delve_id") or f"{delve_sector_id}-{uuid.uuid4().hex[:6]}"),
                delve_sector_id,
            )
        else:
            signal_fragment_recovered, working = recover_signal_fragment(
                working,
                delve_sector_id,
                delve_sector_name,
            )
        if not via_extraction and bool(delve.get("is_finale_vault")):
            active_camp = get_active_campaign(working)
            if active_camp is not None and not bool(active_camp["spine"].get("finale_vault_cleared")):
                active_camp["spine"]["finale_vault_cleared"] = True
                beats = list(active_camp["spine"].get("completed_beats") or [])
                if "finale_vault_cleared" not in beats:
                    beats.append("finale_vault_cleared")
                active_camp["spine"]["completed_beats"] = beats
                active_camp["campaign_revision"] = max(1, int(active_camp.get("campaign_revision") or 1)) + 1
                memory = active_camp.setdefault("frontier_memory", {"sectors": {}, "world_events": []})
                events = list(memory.get("world_events") or [])
                events.append(
                    {
                        "id": f"wev-{uuid.uuid4().hex[:8]}",
                        "day": int(active_camp.get("campaign_day") or 1),
                        "tag": "FINALE CORE BREACHED",
                        "headline": f"{delve['title']} Conquered!",
                        "detail": (
                            f"Choose the fate of {delve['title']}: claim +1,000 XP and your permanent Victor Title."
                        ),
                        "sector_id": delve_sector_id,
                    }
                )
                memory["world_events"] = events[-25:]
                working = working.model_copy(deep=True, update={"solo_campaign": active_camp})
                finale_unlocked_now = True
        _, working = sync_campaign_spine_progress(working)

    frag_note = (
        f" Signal Fragment recovered: {signal_fragment_recovered['code']} ({signal_fragment_recovered['title']})."
        if signal_fragment_recovered is not None
        else ""
    )
    finale_note = (
        f" FINALE UNLOCKED: Choose the fate of {delve['title']} to claim +1,000 XP and your permanent Victor Title!"
        if finale_unlocked_now
        else ""
    )
    full_mechanics = f"{lead_mechanics}{cargo_haul_note}{frag_note}{finale_note}"

    delve_summary = _build_delve_summary(
        delve,
        completed=True,
        withdrawn_early=False,
        finale_unlocked_now=finale_unlocked_now,
        signal_fragment_recovered=signal_fragment_recovered,
    )
    choices: list[dict[str, Any]] = []
    if relic_name is not None or delve["haul"].get("relics"):
        choices.append(
            {
                "id": "examine_lab",
                "label": "Examine Vault Relic in Artifact Lab",
                "style": "primary",
            }
        )
    choices.append(
        {
            "id": "dismiss",
            "label": "Continue to Finale Destiny" if finale_unlocked_now else "Continue Exploring Sector",
            "style": "primary" if finale_unlocked_now else "secondary",
        }
    )

    title = (
        f"Vault Objective Secured: {delve['title']}"
        if via_extraction
        else f"Core Vault Conquered: {delve['title']}!"
    )
    event = _build_delve_event(
        delve,
        expedition=expedition,
        current_hex=current_hex,
        title=title,
        flavor_line=lead_flavor,
        mechanics_line=full_mechanics,
        rng=rng,
        resolved=True,
        choices=choices,
        inventory_index=inventory_index,
        relic_name=relic_name or (delve["haul"]["relics"][-1] if delve["haul"].get("relics") else None),
        matched_item=matched_item,
    )
    expedition["pending_event"] = copy.deepcopy(event)
    return working, delve_summary, event, bonus_xp, relic_name, inventory_index


def _spawn_guardian_combat(
    data: GameData | None,
    character: CharacterSheet,
    expedition: dict[str, Any],
    current_hex: dict[str, Any],
    delve: dict[str, Any],
    room_index: int,
    *,
    reason_flavor: str,
    rng: random.Random,
) -> tuple[dict[str, Any], dict[str, Any]]:
    guardian = _pick_guardian_for_room(data, character, delve, room_index, rng)
    enc_id = f"enc-vault-{rng.getrandbits(32):08x}"
    room = delve["rooms"][room_index]
    guardian_meta: dict[str, Any] = {
        "encounter_id": enc_id,
        "creature_slug": guardian["creature_slug"],
        "creature_name": guardian["creature_name"],
        "room_index": room_index,
        "room_code": room["code"],
        "encounter_roll": guardian["encounter_roll"],
        "gm_balance": guardian["gm_balance"],
    }
    delve["pending_guardian_combat"] = guardian_meta
    room["choices"] = []

    day = int(expedition.get("day", 1))
    watch = int(expedition.get("watch", 1))
    cur_q = int(current_hex.get("q", 0))
    cur_r = int(current_hex.get("r", 0))
    terrain = str(current_hex.get("terrain") or "ruins")
    combat_event: dict[str, Any] = {
        "id": enc_id,
        "event_type": "encounter",
        "title": f"Vault Guardian: {guardian['creature_name']} ({room['code']})",
        "terrain": terrain,
        "terrain_label": terrain.replace("_", " ").title(),
        "scene_image": room["scene_image"],
        "landmark_name": delve["title"],
        "hex_coord": f"({cur_q}, {cur_r})",
        "day": day,
        "watch": watch,
        "watch_label": _WATCH_LABELS.get(watch, "Morning"),
        "flavor_line": reason_flavor,
        "mechanics_line": (
            f"Vault Alert: {delve['alert_label']} · {guardian['creature_name']} blocks {room['code']} "
            f"({guardian['encounter_roll']['total_hp']} HP). Defeat it in the Combat Arena to clear {room['code']}!"
        ),
        "resolved": False,
        "vault_delve_guardian": True,
        "is_mutant_flora": bool(guardian.get("is_mutant_flora", False)),
        "custom_creature": copy.deepcopy(guardian.get("custom_creature")) if guardian.get("custom_creature") else None,
        "room_index": room_index,
        "room_code": room["code"],
        "creature_slug": guardian["creature_slug"],
        "creature_name": guardian["creature_name"],
        "creature_image": guardian["creature_image"],
        "encounter_roll": guardian["encounter_roll"],
        "gm_balance": guardian["gm_balance"],
        "target_name": guardian["creature_name"],
        "choices": [
            {
                "id": "fight_arena",
                "label": f"Engage {guardian['creature_name']} in Combat Arena",
                "style": "danger",
            }
        ],
    }
    combat_handoff = {
        "expedition_id": expedition.get("expedition_id"),
        "encounter_id": enc_id,
        "creature_slug": guardian["creature_slug"],
        "creature_name": guardian["creature_name"],
        "is_mutant_flora": bool(guardian.get("is_mutant_flora", False)),
        "custom_creature": copy.deepcopy(guardian.get("custom_creature")) if guardian.get("custom_creature") else None,
        "room_index": room_index,
        "room_code": room["code"],
        "encounter_roll": guardian["encounter_roll"],
        "gm_balance": guardian["gm_balance"],
    }
    expedition["pending_event"] = copy.deepcopy(combat_event)
    return combat_event, combat_handoff


def start_vault_delve(
    data: GameData | None,
    character: CharacterSheet,
    *,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Enter (or resume) the 4-room Tomb of the Ancients delve on the current Vault hex."""
    if not isinstance(character.expedition_state, dict):
        raise ValueError("Character does not have an active expedition. Start one first.")
    if is_explorer_in_stasis(character):
        raise ValueError("Explorer is suspended in a Stasis Chamber. Exit stasis before entering a Vault.")
    if _is_fallen(character):
        raise ValueError("Explorer is fallen (0 HP or fatal affliction). Stabilize or evacuate to Haven first.")

    expedition = ensure_expedition_living_fields(copy.deepcopy(character.expedition_state))
    if is_vault_delve_active(expedition):
        raise ValueError("A Tomb of the Ancients delve is already in progress.")
    blocking = _has_blocking_non_delve_event(expedition)
    if blocking is not None:
        raise ValueError(
            f"Resolve {blocking.get('title') or 'the active encounter'} before entering the Vault."
        )

    cur_q = int(expedition.get("current_q", 0))
    cur_r = int(expedition.get("current_r", 0))
    current_hex = _find_hex(expedition, cur_q, cur_r)
    if current_hex is None or current_hex.get("poi") != "vault_objective":
        raise ValueError("Move onto an Ancient Vault objective hex before starting a Vault delve.")
    if current_hex.get("cleared") or expedition.get("objective_completed"):
        raise ValueError("This Ancient Vault has already been breached and cleared.")

    generator = _resolve_rng(rng)
    working_char = character.model_copy(deep=True)
    saved_progress = current_hex.get("delve_progress")

    resolved_sec_id, _ = _resolve_sector_key(
        str(expedition.get("sector_id") or ""),
        str(expedition.get("sector_name") or ""),
    )
    finale_eligible = _is_finale_vault_eligible(working_char, resolved_sec_id)

    if (
        isinstance(saved_progress, dict)
        and isinstance(saved_progress.get("rooms"), list)
        and (not finale_eligible or bool(saved_progress.get("is_finale_vault")))
    ):
        delve = copy.deepcopy(saved_progress)
        delve["status"] = "in_progress"
        delve["total_rooms"] = 4
        delve["pending_guardian_combat"] = None
        delve["alert_label"] = _ALERT_LABELS.get(str(delve.get("alert_level") or "stealth"), "Stealth")
        resumed = True
    else:
        delve = _build_fresh_delve(data, expedition, current_hex, character=working_char)
        resumed = False

    _refresh_active_room_choices(working_char, delve, data=data)
    cur_idx = min(3, max(0, int(delve.get("current_room_index", 0))))
    room = delve["rooms"][cur_idx]

    if resumed:
        flavor_line = (
            f"Returning to {delve['title']}, {working_char.name or 'Explorer'} slips past the "
            f"previously cleared decks straight back to {room['code']}: {room['name']}."
        )
        mechanics_line = (
            f"Resumed {delve['operational_state_label']} delve at {room['code']} "
            f"(Alert: {delve['alert_label']}). Already-cleared rooms stay secured."
        )
    else:
        faction_bit = f" Held by {delve['faction_name']}." if delve.get("faction_name") else ""
        flavor_line = (
            f"{working_char.name or 'Explorer'} cracks the weather-sealed threshold of {delve['title']}. "
            f"{delve['operational_state_summary']}"
        )
        mechanics_line = (
            f"Entered {delve['title']} ({delve['operational_state_label']} · Stage "
            f"{_STAGE_ROMAN.get(delve['security_stage'], delve['security_stage'])} I.D.){faction_bit} "
            f"Alert: {delve['alert_label']}."
        )

    _append_delve_log(
        delve,
        room_code=room["code"],
        title=f"{'Resumed' if resumed else 'Entered'} {delve['title']}",
        flavor=flavor_line,
        mechanics=mechanics_line,
        tone="info",
    )
    expedition["active_delve"] = copy.deepcopy(delve)
    event = _build_delve_event(
        delve,
        expedition=expedition,
        current_hex=current_hex,
        title=f"{delve['title']} · {room['code']}",
        flavor_line=flavor_line,
        mechanics_line=mechanics_line,
        rng=generator,
        resolved=False,
        choices=[],
    )
    expedition["pending_event"] = copy.deepcopy(event)

    day = int(expedition.get("day", 1))
    watch = int(expedition.get("watch", 1))
    updated_journal = _append_journal(
        working_char,
        day=day,
        watch=watch,
        hex_coord=f"({cur_q}, {cur_r})",
        terrain=str(current_hex.get("terrain") or "ruins"),
        event_type="vault_objective",
        title=f"{'Resumed' if resumed else 'Entered'} {delve['title']}",
        flavor=flavor_line,
        mechanics=mechanics_line,
    )
    updated_char = refresh_explorer_titles(
        working_char.model_copy(
            deep=True,
            update={"expedition_state": expedition, "campaign_journal": updated_journal},
        )
    )
    return (
        {
            "delve": delve,
            "expedition": expedition,
            "event": event,
            "flavor_line": flavor_line,
            "summary": mechanics_line,
        },
        updated_char,
    )


def perform_vault_delve_action(
    data: GameData | None,
    character: CharacterSheet,
    choice_id: str,
    *,
    crt_hack_bonus: int = 0,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Resolve one room choice inside an active Tomb of the Ancients delve."""
    if not isinstance(character.expedition_state, dict):
        raise ValueError("Character does not have an active expedition.")
    expedition = ensure_expedition_living_fields(copy.deepcopy(character.expedition_state))
    if not is_vault_delve_active(expedition):
        raise ValueError("No active Tomb of the Ancients delve in progress.")
    if is_explorer_in_stasis(character):
        raise ValueError("Explorer is suspended in a Stasis Chamber.")
    if _is_fallen(character):
        raise ValueError("Explorer is fallen (0 HP or fatal affliction). Withdraw or evacuate to Haven.")

    delve = copy.deepcopy(expedition["active_delve"])
    if isinstance(delve.get("pending_guardian_combat"), dict):
        raise ValueError("Defeat or flee the active Vault Guardian before taking another room action.")

    cur_q = int(expedition.get("current_q", 0))
    cur_r = int(expedition.get("current_r", 0))
    current_hex = _find_hex(expedition, cur_q, cur_r)
    if current_hex is None:
        raise ValueError("Current Vault hex could not be located.")

    cur_idx = int(delve.get("current_room_index", 0))
    if cur_idx < 0 or cur_idx >= len(delve["rooms"]):
        raise ValueError("Invalid Vault room index.")
    room = delve["rooms"][cur_idx]

    cleaned_choice = (choice_id or "").strip().lower()
    allowed_ids = {str(c.get("id") or "").strip().lower() for c in (room.get("choices") or [])}
    if cleaned_choice not in allowed_ids:
        raise ValueError(f"Choice '{choice_id}' is not available in room {room['code']}.")

    generator = _resolve_rng(rng)
    working_char = character.model_copy(deep=True)
    explorer_name = working_char.name or "Explorer"
    op_state = str(delve.get("operational_state") or "depowered")
    security_stage = max(1, min(5, int(delve.get("security_stage") or 2)))
    alert_idx = _alert_index(delve.get("alert_level"))
    vault_dc_bonus = int(get_active_campaign_modifiers(working_char)["vault_dc_bonus"])
    room_dc = 7 + (1 if cur_idx >= 2 else 0) + (1 if alert_idx >= 2 else 0) + vault_dc_bonus

    combat_triggered = False
    combat_handoff: dict[str, Any] | None = None
    completed = False
    delve_summary: dict[str, Any] | None = None
    xp_awarded = 0
    domars_delta = 0
    damage_taken = 0
    relic_recovered: str | None = None
    inv_idx: int | None = None
    matched_item: dict[str, Any] | None = None
    outcome = "failed"
    flavor_line = ""
    mechanics_line = ""
    event: dict[str, Any]

    # Direct Guardian Combat choice
    if cleaned_choice == "fight_guardian":
        combat_triggered = True
        outcome = "guardian_combat"
        reason_flavor = (
            f"{explorer_name} steps clear of cover inside {room['name']} and challenges the "
            "lurking Vault Guardian head-on!"
        )
        event, combat_handoff = _spawn_guardian_combat(
            data,
            working_char,
            expedition,
            current_hex,
            delve,
            cur_idx,
            reason_flavor=reason_flavor,
            rng=generator,
        )
        flavor_line = reason_flavor
        mechanics_line = str(event["mechanics_line"])
        _append_delve_log(
            delve,
            room_code=room["code"],
            title=f"Guardian Engaged: {combat_handoff['creature_name']}",
            flavor=flavor_line,
            mechanics=mechanics_line,
            tone="danger",
        )
        expedition["active_delve"] = copy.deepcopy(delve)
    else:
        succeeded = False
        stealth_kept = True
        check_detail = ""
        auto_success = False
        shielded_by_companion = False
        bonus_extras: list[str] = []

        if cleaned_choice == "omega_bypass":
            succeeded = True
            auto_success = True
            check_detail = "Omega Clearance Override (Auto-Pass Seal)"
            flavor_line = (
                f"{explorer_name}'s Act III Omega Clearance transponder floods the Blast Apron Airlock with "
                "authentic 2322 command harmonics. Massive duralloy doors whisper wide in silence."
            )
        elif cleaned_choice == "omega_lore_decode":
            in_mod = _attr_mod(working_char.attributes.intelligence)
            bonus = 3 if int(working_char.attributes.intelligence) >= 14 else 2
            raw = roll_dice(2, 6, rng=generator)
            total = raw + in_mod + bonus
            succeeded = total >= room_dc
            check_detail = f"2322 Telemetry Decode 2d6={raw} ({in_mod + bonus:+d}) = {total} vs {room_dc}"
            if succeeded:
                slate, lore_xp, working_char = discover_lore_entry(
                    working_char, lore_id="slate-spaceport-bay-9", rng=generator
                )
                if slate:
                    delve["haul"]["xp"] = int(delve["haul"].get("xp", 0)) + int(lore_xp)
                    delve["haul"]["lore_slates"].append(str(slate["title"]))
                    bonus_extras.append(f"Lore: {slate['title']} (+{lore_xp} XP)")
                flavor_line = (
                    f"{explorer_name} synchronizes the flickering April 17, 2322 orbital tape with Haven's "
                    "decrypted carrier wave, opening the shuttered telemetry hall untouched."
                )
            else:
                flavor_line = (
                    "Corrupted April 17 telemetry shrieks through the speakers — static overload trips "
                    "the warning klaxons along the gantry!"
                )
        elif cleaned_choice == "mut_bypass":
            mut = _match_character_mutation(working_char) or {
                "name": "Mutant Instinct",
                "verb": "bypass the hazard",
                "success_line": "Instinct guides you cleanly through the Ancient lock.",
            }
            raw = roll_dice(2, 6, rng=generator)
            total = raw + 3
            succeeded = total >= room_dc
            check_detail = f"{mut['name']} 2d6={raw} (+3) = {total} vs {room_dc}"
            if succeeded:
                flavor_line = f"Using {mut['name']}, {explorer_name} moves to {mut['verb']}. {mut['success_line']}"
            else:
                flavor_line = (
                    f"{explorer_name}'s {mut['name']} flickers out of sync with the Ancient mechanism — "
                    "sparks pop and warning relays chirp!"
                )
        elif cleaned_choice == "companion_assist":
            comp = _living_companion(working_char)
            robot_name = str((comp or {}).get("name") or "Companion Robot").strip()
            features = {str(f).strip().lower() for f in ((comp or {}).get("features") or [])}
            comp_bonus = 3 if "sensor_targeting" in features else 2
            if int((comp or {}).get("security_stage") or 0) >= security_stage and op_state == "active":
                comp_bonus += 2
            shielded_by_companion = True
            raw = roll_dice(2, 6, rng=generator)
            total = raw + comp_bonus
            succeeded = total >= room_dc
            check_detail = f"{robot_name} assist 2d6={raw} (+{comp_bonus}) = {total} vs {room_dc}"
            if succeeded:
                flavor_line = (
                    f"{robot_name} threads an optical probe into {room['name']}, silencing interlocks "
                    f"and sweeping a clean lane for {explorer_name}."
                )
            else:
                flavor_line = (
                    f"{robot_name} intercepts a defensive pulse in {room['name']}, shielding "
                    f"{explorer_name} from the worst of it while alarm chimes echo deeper down!"
                )
        elif cleaned_choice == "tech_override":
            clearance = evaluate_robot_clearance(working_char, security_stage)
            if working_char.stage_id is not None and int(working_char.stage_id) >= security_stage and op_state == "active":
                succeeded = True
                auto_success = True
                check_detail = (
                    f"Stage {_STAGE_ROMAN.get(int(working_char.stage_id), working_char.stage_id)} "
                    f"I.D. automatically overrides Stage {_STAGE_ROMAN.get(security_stage, security_stage)} lock"
                )
                flavor_line = (
                    f"{explorer_name} flashes a high-clearance Pre-Cataclysm transponder. "
                    f"The {room['name']} bulkhead chimes softly and parts without a whisper."
                )
            else:
                in_mod = _attr_mod(working_char.attributes.intelligence)
                psh_bonus = 2 if (op_state == "active" and clearance.get("is_psh")) else 0
                hack_mod = max(-1, min(2, int(crt_hack_bonus)))
                raw = roll_dice(2, 6, rng=generator)
                total = raw + in_mod + psh_bonus + hack_mod
                succeeded = total >= room_dc
                crt_note = ""
                if hack_mod > 0:
                    crt_note = f", CRT Terminal Override (+{hack_mod})"
                elif hack_mod < 0:
                    crt_note = f", CRT Static Interference ({hack_mod:+d})"
                check_detail = (
                    f"IN/Stage check 2d6={raw} ({in_mod + psh_bonus + hack_mod:+d}) "
                    f"= {total} vs {room_dc}{crt_note}"
                )
                if succeeded:
                    if hack_mod > 0:
                        flavor_line = (
                            f"Syncing through a CRT Terminal Override (+{hack_mod}), "
                            f"{explorer_name} bridges the control circuit and unlatches "
                            f"{room['name']} cleanly."
                        )
                    else:
                        flavor_line = (
                            f"Working swiftly across worn toggle banks, {explorer_name} bridges the "
                            f"control circuit and unlatches {room['name']} cleanly."
                        )
                else:
                    static_clause = (
                        f" after CRT static interference ({hack_mod:+d})"
                        if hack_mod < 0
                        else ""
                    )
                    flavor_line = (
                        f"A lockout diode flashes crimson! The terminal in {room['name']} bucks "
                        f"with static feedback{static_clause} and escalates facility security."
                    )
        elif cleaned_choice == "faction_parley":
            alliance = _resolve_alliance_by_id(data, delve.get("faction_id")) or {
                "id": str(delve.get("faction_id") or ""),
                "name": str(delve.get("faction_name") or "Cryptic Alliance"),
            }
            standing = evaluate_alliance_standing(alliance, working_char)
            ch_mod = _attr_mod(working_char.attributes.charisma)
            rep_mod = int(standing.get("reaction_mod") or 0)
            raw = roll_dice(2, 6, rng=generator)
            total = raw + ch_mod + rep_mod
            succeeded = total >= room_dc
            check_detail = (
                f"Parley 2d6={raw} ({ch_mod:+d} CH, {rep_mod:+d} Standing) = {total} vs {room_dc}"
            )
            if succeeded:
                if alliance.get("id"):
                    _rep_s, _rep_l, working_char = adjust_faction_reputation(
                        working_char, str(alliance["id"]), 8
                    )
                flavor_line = (
                    f"Showing calm respect beneath {alliance.get('name', 'the faction')}'s banner, "
                    f"{explorer_name} talks the sentries into waving them deeper into {room['name']}."
                )
            else:
                flavor_line = (
                    f"The {alliance.get('name', 'faction')} lookout narrows their eyes and slams "
                    f"the steel shutter in {room['name']}, shouting for backup!"
                )
        else:
            # force_push
            ps_mod = max(
                _attr_mod(working_char.attributes.physical_strength),
                _attr_mod(working_char.attributes.dexterity),
            )
            raw = roll_dice(2, 6, rng=generator)
            total = raw + ps_mod
            succeeded = total >= room_dc
            stealth_kept = False
            check_detail = f"PS/DX Force 2d6={raw} ({ps_mod:+d}) = {total} vs {room_dc}"
            if succeeded:
                _escalate_alert(delve, 1)
                flavor_line = (
                    f"Steel shrieks as {explorer_name} wrenches past the obstruction in {room['name']}. "
                    "The noise rattles distant pipes — the Tomb grows wary."
                )
            else:
                flavor_line = (
                    f"The rusted lock kicks back hard in {room['name']}, bruising {explorer_name} "
                    "and echoing down every shaft!"
                )

        if succeeded:
            outcome = "room_cleared"
            room["status"] = "cleared"
            room["resolved_outcome"] = cleaned_choice
            room["choices"] = []
            (
                working_char,
                xp_awarded,
                domars_delta,
                relic_recovered,
                inv_idx,
                matched_item,
                extras,
            ) = _award_room_rewards(
                data,
                working_char,
                delve,
                cur_idx,
                stealth_bonus=(stealth_kept and delve.get("alert_level") == "stealth"),
                rng=generator,
            )
            reward_bits = [f"+{xp_awarded} XP"]
            if domars_delta > 0:
                reward_bits.append(f"+{domars_delta} Domars")
            reward_bits.extend(extras)
            reward_bits.extend(bonus_extras)
            mechanics_line = f"{check_detail} -> {'AUTO-PASS' if auto_success else 'SUCCESS'}! {', '.join(reward_bits)}."

            _append_delve_log(
                delve,
                room_code=room["code"],
                title=f"Cleared {room['code']}: {room['name']}",
                flavor=flavor_line,
                mechanics=mechanics_line,
                tone="success",
            )

            if cur_idx == 2:
                delve["can_extract_complete"] = True
                delve["current_room_index"] = 3
                _refresh_active_room_choices(working_char, delve, data=data)
                mechanics_line += " Safe Exit Ready — extract now to complete the Vault objective OR push into the Sealed Core (R4)!"
                expedition["active_delve"] = copy.deepcopy(delve)
                event = _build_delve_event(
                    delve,
                    expedition=expedition,
                    current_hex=current_hex,
                    title=f"{delve['title']} · Safe Exit Ready!",
                    flavor_line=flavor_line,
                    mechanics_line=mechanics_line,
                    rng=generator,
                    resolved=False,
                    choices=[],
                    inventory_index=inv_idx,
                    relic_name=relic_recovered,
                    matched_item=matched_item,
                )
                expedition["pending_event"] = copy.deepcopy(event)
            elif cur_idx >= 3:
                completed = True
                (
                    working_char,
                    delve_summary,
                    event,
                    _b_xp,
                    relic_recovered,
                    inv_idx,
                ) = _complete_vault_delve(
                    data,
                    working_char,
                    expedition,
                    current_hex,
                    delve,
                    via_extraction=False,
                    rng=generator,
                    lead_flavor=flavor_line,
                    lead_mechanics=mechanics_line,
                    relic_name=relic_recovered,
                    inventory_index=inv_idx,
                    matched_item=matched_item,
                )
            else:
                delve["current_room_index"] = cur_idx + 1
                _refresh_active_room_choices(working_char, delve, data=data)
                expedition["active_delve"] = copy.deepcopy(delve)
                event = _build_delve_event(
                    delve,
                    expedition=expedition,
                    current_hex=current_hex,
                    title=f"{delve['title']} · Entered R{cur_idx + 2}",
                    flavor_line=flavor_line,
                    mechanics_line=mechanics_line,
                    rng=generator,
                    resolved=False,
                    choices=[],
                    inventory_index=inv_idx,
                    relic_name=relic_recovered,
                    matched_item=matched_item,
                )
                expedition["pending_event"] = copy.deepcopy(event)
        else:
            # Failure escalates alert, deals hazard damage, and may summon a guardian!
            new_alert = _escalate_alert(delve, 1)
            raw_dmg = roll_dice(1, 4 + (2 if cur_idx >= 2 else 0), rng=generator)
            if new_alert == "lockdown":
                raw_dmg += 2
            if shielded_by_companion:
                raw_dmg = max(1, raw_dmg // 2)
            damage_taken = raw_dmg
            new_hp = max(0, int(working_char.current_hp) - damage_taken)
            working_char = working_char.model_copy(update={"current_hp": new_hp})

            rad_note = ""
            if (
                delve.get("sector_id") == "glass-crater-basin"
                and cur_idx >= 2
                and data is not None
                and new_hp > 0
                and generator.random() < 0.35
            ):
                rad_res, working_char = apply_radiation_exposure(
                    data, working_char, intensity=6, source=f"{delve['title']} leak", rng=generator
                )
                rad_note = f" Radiation leak: {rad_res['summary']}"
            elif op_state == "depowered" and cur_idx == 1 and data is not None and new_hp > 0 and generator.random() < 0.25:
                pois_res, working_char = apply_poison_exposure(
                    data, working_char, intensity=5, source="Rusted toxin vent", rng=generator
                )
                rad_note = f" Vapor leak: {pois_res['summary']}"

            outcome = "check_failed"
            mechanics_line = (
                f"{check_detail} -> FAILED! Took {damage_taken} HP trap/backlash damage "
                f"(HP {working_char.current_hp}/{working_char.max_hp}). Alert escalated to "
                f"{delve['alert_label']}.{rad_note}"
            )

            if _is_fallen(working_char):
                _append_delve_log(
                    delve,
                    room_code=room["code"],
                    title=f"Fallen in {room['code']}",
                    flavor=flavor_line,
                    mechanics=mechanics_line,
                    tone="danger",
                )
                _save_progress_on_hex(current_hex, delve)
                expedition["active_delve"] = None
                delve["status"] = "withdrawn"
                event = _build_delve_event(
                    delve,
                    expedition=expedition,
                    current_hex=current_hex,
                    title="Fallen Inside the Tomb",
                    flavor_line=f"{flavor_line} {explorer_name} collapses beside the bulkhead — evacuate to Haven clinic!",
                    mechanics_line=mechanics_line,
                    rng=generator,
                    resolved=True,
                    choices=[],
                )
                expedition["pending_event"] = copy.deepcopy(event)
            elif (
                (cur_idx == 3 and op_state in ("active", "manned"))
                or new_alert == "lockdown"
            ) and cur_idx >= 1:
                combat_triggered = True
                outcome = "guardian_triggered"
                reason_flavor = (
                    f"{flavor_line} Warning klaxons cut through {room['name']} — a Vault Guardian rushes in!"
                )
                event, combat_handoff = _spawn_guardian_combat(
                    data,
                    working_char,
                    expedition,
                    current_hex,
                    delve,
                    cur_idx,
                    reason_flavor=reason_flavor,
                    rng=generator,
                )
                mechanics_line = f"{mechanics_line} {event['mechanics_line']}"
                _append_delve_log(
                    delve,
                    room_code=room["code"],
                    title=f"Alarm Triggered: {combat_handoff['creature_name']}",
                    flavor=reason_flavor,
                    mechanics=mechanics_line,
                    tone="danger",
                )
                expedition["active_delve"] = copy.deepcopy(delve)
            else:
                _refresh_active_room_choices(working_char, delve, data=data)
                _append_delve_log(
                    delve,
                    room_code=room["code"],
                    title=f"Setback in {room['code']}",
                    flavor=flavor_line,
                    mechanics=mechanics_line,
                    tone="warn",
                )
                expedition["active_delve"] = copy.deepcopy(delve)
                event = _build_delve_event(
                    delve,
                    expedition=expedition,
                    current_hex=current_hex,
                    title=f"{delve['title']} · {room['code']} Alert ({delve['alert_label']})",
                    flavor_line=flavor_line,
                    mechanics_line=mechanics_line,
                    rng=generator,
                    resolved=False,
                    choices=[],
                )
                expedition["pending_event"] = copy.deepcopy(event)

    day = int(expedition.get("day", 1))
    watch = int(expedition.get("watch", 1))
    updated_journal = _append_journal(
        working_char,
        day=day,
        watch=watch,
        hex_coord=f"({cur_q}, {cur_r})",
        terrain=str(current_hex.get("terrain") or "ruins"),
        event_type="vault_objective",
        title=f"{delve['title']} · {room['code']}",
        flavor=flavor_line,
        mechanics=mechanics_line,
    )
    updated_char = refresh_explorer_titles(
        working_char.model_copy(
            deep=True,
            update={"expedition_state": expedition, "campaign_journal": updated_journal},
        )
    )
    return (
        {
            "delve": delve,
            "delve_summary": delve_summary,
            "completed": completed,
            "finale_unlocked_now": bool((delve_summary or {}).get("finale_unlocked_now")),
            "signal_fragment_recovered": (delve_summary or {}).get("signal_fragment_recovered"),
            "combat_triggered": combat_triggered,
            "combat_handoff": combat_handoff,
            "outcome": outcome,
            "flavor_line": flavor_line,
            "mechanics_line": mechanics_line,
            "xp_awarded": xp_awarded,
            "domars_delta": domars_delta,
            "damage_taken": damage_taken,
            "relic_recovered": relic_recovered,
            "inventory_index": inv_idx,
            "expedition": expedition,
            "event": event,
            "experience_status": get_experience_status(updated_char),
        },
        updated_char,
    )


def extract_vault_delve(
    data: GameData | None,
    character: CharacterSheet,
    *,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Withdraw early (saving progress for later) or extract safely after R3 to complete the Vault."""
    if not isinstance(character.expedition_state, dict):
        raise ValueError("Character does not have an active expedition.")
    expedition = ensure_expedition_living_fields(copy.deepcopy(character.expedition_state))
    if not is_vault_delve_active(expedition):
        raise ValueError("No active Tomb of the Ancients delve to extract from.")

    delve = copy.deepcopy(expedition["active_delve"])
    if isinstance(delve.get("pending_guardian_combat"), dict):
        raise ValueError("Resolve or flee the active Vault Guardian encounter before extracting.")

    cur_q = int(expedition.get("current_q", 0))
    cur_r = int(expedition.get("current_r", 0))
    current_hex = _find_hex(expedition, cur_q, cur_r)
    if current_hex is None:
        raise ValueError("Current Vault hex could not be located.")

    generator = _resolve_rng(rng)
    working_char = character.model_copy(deep=True)
    explorer_name = working_char.name or "Explorer"
    can_complete = bool(delve.get("can_extract_complete"))

    if can_complete:
        flavor_line = (
            f"{explorer_name} climbs the auxiliary escape shaft out of {delve['title']} with "
            "secured Pre-Cataclysm haul intact — leaving the sealed Core for bold legends."
        )
        mechanics_line = (
            f"Safe Extraction Complete! Objective accomplished in {delve['title']} "
            f"(+{delve['haul'].get('xp', 0) + 150} total delve XP including +150 extraction bonus)."
        )
        (
            working_char,
            delve_summary,
            event,
            xp_awarded,
            relic_recovered,
            inv_idx,
        ) = _complete_vault_delve(
            data,
            working_char,
            expedition,
            current_hex,
            delve,
            via_extraction=True,
            rng=generator,
            lead_flavor=flavor_line,
            lead_mechanics=mechanics_line,
        )
        objective_completed = True
    else:
        _save_progress_on_hex(current_hex, delve)
        delve["status"] = "withdrawn"
        expedition["active_delve"] = None
        cleared_cnt = sum(1 for r in (delve.get("rooms") or []) if r.get("status") == "cleared")
        flavor_line = (
            f"{explorer_name} slips back up the outer shaft of {delve['title']} into daylight, "
            "marking the cleared decks so they can regroup and return later."
        )
        mechanics_line = (
            f"Withdrew early from {delve['title']} ({cleared_cnt}/4 rooms cleared). "
            "Haul kept and progress saved — re-enter anytime to resume from "
            f"R{int(delve.get('current_room_index', 0)) + 1}."
        )
        delve_summary = _build_delve_summary(delve, completed=False, withdrawn_early=True)
        event = _build_delve_event(
            delve,
            expedition=expedition,
            current_hex=current_hex,
            title=f"Withdrew from {delve['title']}",
            flavor_line=flavor_line,
            mechanics_line=mechanics_line,
            rng=generator,
            resolved=True,
            choices=[
                {
                    "id": "enter_vault_delve",
                    "label": f"Re-Enter {delve['title']} (Resume R{int(delve.get('current_room_index', 0)) + 1})",
                    "style": "primary",
                },
                {"id": "dismiss", "label": "Hold Surface Position", "style": "secondary"},
            ],
        )
        expedition["pending_event"] = copy.deepcopy(event)
        xp_awarded = 0
        relic_recovered = None
        inv_idx = None
        objective_completed = False

    day = int(expedition.get("day", 1))
    watch = int(expedition.get("watch", 1))
    updated_journal = _append_journal(
        working_char,
        day=day,
        watch=watch,
        hex_coord=f"({cur_q}, {cur_r})",
        terrain=str(current_hex.get("terrain") or "ruins"),
        event_type="vault_objective",
        title=str(event["title"]),
        flavor=flavor_line,
        mechanics=mechanics_line,
    )
    updated_char = refresh_explorer_titles(
        working_char.model_copy(
            deep=True,
            update={"expedition_state": expedition, "campaign_journal": updated_journal},
        )
    )
    return (
        {
            "extracted": True,
            "objective_completed": objective_completed,
            "delve_summary": delve_summary,
            "finale_unlocked_now": bool((delve_summary or {}).get("finale_unlocked_now")),
            "signal_fragment_recovered": (delve_summary or {}).get("signal_fragment_recovered"),
            "flavor_line": flavor_line,
            "mechanics_line": mechanics_line,
            "xp_awarded": xp_awarded,
            "relic_recovered": relic_recovered,
            "inventory_index": inv_idx,
            "expedition": expedition,
            "event": event,
            "experience_status": get_experience_status(updated_char),
        },
        updated_char,
    )


def resolve_delve_guardian_combat_return(
    data: GameData | None,
    character: CharacterSheet,
    expedition: dict[str, Any],
    *,
    outcome: str,
    creature_name: str,
    xp_awarded: int = 0,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Integrate a Combat Arena victory or flee back into the active Tomb of the Ancients delve."""
    generator = _resolve_rng(rng)
    working_char = character.model_copy(deep=True)
    delve = copy.deepcopy(expedition["active_delve"])
    guardian = copy.deepcopy(delve.get("pending_guardian_combat") or {})
    room_idx = min(3, max(0, int(guardian.get("room_index", delve.get("current_room_index", 0)))))
    room = delve["rooms"][room_idx]
    cur_q = int(expedition.get("current_q", 0))
    cur_r = int(expedition.get("current_r", 0))
    current_hex = _find_hex(expedition, cur_q, cur_r) or {"q": cur_q, "r": cur_r, "terrain": "ruins"}
    explorer_name = working_char.name or "Explorer"
    foe = (creature_name or "").strip() or str(guardian.get("creature_name") or "Vault Guardian")

    delve["pending_guardian_combat"] = None
    delve_summary: dict[str, Any] | None = None
    relic_recovered: str | None = None
    inv_idx: int | None = None
    completed = False

    if outcome == "victory":
        room["status"] = "cleared"
        room["resolved_outcome"] = f"defeated_{guardian.get('creature_slug', 'guardian')}"
        room["choices"] = []
        (
            working_char,
            room_xp,
            domars_gain,
            relic_recovered,
            inv_idx,
            matched_item,
            extras,
        ) = _award_room_rewards(
            data,
            working_char,
            delve,
            room_idx,
            stealth_bonus=False,
            rng=generator,
        )
        flavor_line = (
            f"Silence falls back over {room['name']} as {explorer_name} stands victorious over {foe}, "
            "claiming the secured deck."
        )
        reward_bits = [f"+{room_xp} room XP"]
        if xp_awarded > 0:
            reward_bits.append(f"+{int(xp_awarded)} combat XP")
        if domars_gain > 0:
            reward_bits.append(f"+{domars_gain} Domars")
        reward_bits.extend(extras)
        mechanics_line = f"Defeated {foe} in {room['code']}! {', '.join(reward_bits)}."

        _append_delve_log(
            delve,
            room_code=room["code"],
            title=f"Defeated {foe}",
            flavor=flavor_line,
            mechanics=mechanics_line,
            tone="success",
        )
        if room_idx == 2:
            delve["can_extract_complete"] = True
            delve["current_room_index"] = 3
            _refresh_active_room_choices(working_char, delve, data=data)
            mechanics_line += " Safe Exit Ready — extract now OR push into the Sealed Core (R4)!"
            expedition["active_delve"] = copy.deepcopy(delve)
            event = _build_delve_event(
                delve,
                expedition=expedition,
                current_hex=current_hex,
                title=f"Guardian Defeated: {room['code']} Clear (Safe Exit Ready!)",
                flavor_line=flavor_line,
                mechanics_line=mechanics_line,
                rng=generator,
                resolved=False,
                choices=[],
                inventory_index=inv_idx,
                relic_name=relic_recovered,
                matched_item=matched_item,
            )
            expedition["pending_event"] = copy.deepcopy(event)
        elif room_idx >= 3:
            completed = True
            (
                working_char,
                delve_summary,
                event,
                _b_xp,
                relic_recovered,
                inv_idx,
            ) = _complete_vault_delve(
                data,
                working_char,
                expedition,
                current_hex,
                delve,
                via_extraction=False,
                rng=generator,
                lead_flavor=flavor_line,
                lead_mechanics=mechanics_line,
                relic_name=relic_recovered,
                inventory_index=inv_idx,
                matched_item=matched_item,
            )
        else:
            delve["current_room_index"] = room_idx + 1
            _refresh_active_room_choices(working_char, delve, data=data)
            expedition["active_delve"] = copy.deepcopy(delve)
            event = _build_delve_event(
                delve,
                expedition=expedition,
                current_hex=current_hex,
                title=f"Guardian Defeated: Entered R{room_idx + 2}",
                flavor_line=flavor_line,
                mechanics_line=mechanics_line,
                rng=generator,
                resolved=False,
                choices=[],
                inventory_index=inv_idx,
                relic_name=relic_recovered,
                matched_item=matched_item,
            )
            expedition["pending_event"] = copy.deepcopy(event)
    else:
        # Fled: escalate Alert to lockdown, keep explorer at current room!
        delve["alert_level"] = "lockdown"
        delve["alert_label"] = _ALERT_LABELS["lockdown"]
        _refresh_active_room_choices(working_char, delve, data=data)
        flavor_line = (
            f"{explorer_name} breaks contact from {foe} and bolts back behind a blast door in "
            f"{room['code']}. Klaxons howl — the Vault is now in full Lockdown!"
        )
        mechanics_line = (
            f"Fled from {foe} in {room['code']}. Alert locked at Lockdown. Choose another approach "
            "or withdraw to the surface."
        )
        _append_delve_log(
            delve,
            room_code=room["code"],
            title=f"Fled from {foe}",
            flavor=flavor_line,
            mechanics=mechanics_line,
            tone="warn",
        )
        expedition["active_delve"] = copy.deepcopy(delve)
        event = _build_delve_event(
            delve,
            expedition=expedition,
            current_hex=current_hex,
            title=f"Fled from {foe} · {room['code']} Lockdown",
            flavor_line=flavor_line,
            mechanics_line=mechanics_line,
            rng=generator,
            resolved=False,
            choices=[],
        )
        expedition["pending_event"] = copy.deepcopy(event)

    day = int(expedition.get("day", 1))
    watch = int(expedition.get("watch", 1))
    updated_journal = _append_journal(
        working_char,
        day=day,
        watch=watch,
        hex_coord=f"({cur_q}, {cur_r})",
        terrain=str(current_hex.get("terrain") or "ruins"),
        event_type="combat_return",
        title=str(event["title"]),
        flavor=flavor_line,
        mechanics=mechanics_line,
    )
    updated_char = refresh_explorer_titles(
        working_char.model_copy(
            deep=True,
            update={"expedition_state": expedition, "campaign_journal": updated_journal},
        )
    )
    return (
        {
            "outcome": outcome,
            "expedition_ended": False,
            "expedition": expedition,
            "delve": delve,
            "delve_summary": delve_summary,
            "completed": completed,
            "finale_unlocked_now": bool((delve_summary or {}).get("finale_unlocked_now")),
            "signal_fragment_recovered": (delve_summary or {}).get("signal_fragment_recovered"),
            "event": event,
            "flavor_line": flavor_line,
            "summary": mechanics_line,
            "relic_recovered": relic_recovered,
            "inventory_index": inv_idx,
            "experience_status": get_experience_status(updated_char),
        },
        updated_char,
    )
