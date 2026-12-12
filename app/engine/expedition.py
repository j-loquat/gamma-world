"""1978 Gamma World 1st Edition Wasteland Hex Crawl & Expedition Engine.

Pure Python rules module (no FastAPI imports). All public functions are pure and
non-mutating: they return ``(result_dict, updated_character)`` without altering
the caller's ``CharacterSheet`` instance.
"""

from __future__ import annotations

import copy
import random
import uuid
from typing import Any

from app.engine.artifacts import roll_random_artifact, roll_salvage
from app.engine.characters import CharacterSheet, InventoryItem
from app.engine.creatures import roll_creature_encounter
from app.engine.data_store import GameData
from app.engine.dice import roll_dice
from app.engine.encounters import TERRAIN_LABELS, roll_reaction, roll_terrain_encounter
from app.engine.expedition_flavor import (
    narrate_advanced_medical,
    narrate_alliance_encounter,
    narrate_camp_rest,
    narrate_expedition_end,
    narrate_expedition_start,
    narrate_hex_travel,
    narrate_mutation_manifest,
    narrate_parley_or_evade,
    narrate_poison_event,
    narrate_radiation_event,
    narrate_scavenge,
    narrate_vault_objective,
)
from app.engine.experience import award_experience, get_experience_status
from app.engine.survival import (
    POISON_HAZARD_KINDS,
    apply_advanced_medical_device,
    apply_poison_exposure,
    apply_radiation_exposure,
    tick_survival_day,
)
from app.engine.workshop import evaluate_robot_clearance, get_active_companion_robot

WATCH_LABELS: dict[int, str] = {
    1: "Dawn",
    2: "Morning",
    3: "Midday",
    4: "Afternoon",
    5: "Dusk",
    6: "Night",
}

SECTOR_NAMES: tuple[str, ...] = (
    "Sector 7: The Shattered Spire",
    "Glass Crater Basin",
    "Bramble Verge",
    "Rustbelt Deadlands",
    "Old Metro Floodplain",
    "Cinder Ridge Sector",
)

HEX_NEIGHBOR_OFFSETS: tuple[tuple[int, int], ...] = (
    (1, 0),
    (1, -1),
    (0, -1),
    (-1, 0),
    (-1, 1),
    (0, 1),
)

CANONICAL_TERRAINS: tuple[str, ...] = (
    "clear",
    "forest",
    "mountains",
    "desert",
    "water_areas",
    "ruins",
    "radioactive_zones",
)

_TERRAIN_WEIGHTS: tuple[tuple[str, int], ...] = (
    ("clear", 22),
    ("forest", 20),
    ("mountains", 14),
    ("desert", 14),
    ("water_areas", 12),
    ("ruins", 10),
    ("radioactive_zones", 8),
)

_RUIN_CACHE_LABELS: tuple[str, ...] = (
    "Shattered Storage Vault",
    "Collapsed Transit Cache",
    "Ancient Supply Bunker",
    "Ruin Salvage Locker",
)

_ALLIANCE_OUTPOST_LABELS: tuple[str, ...] = (
    "Cryptic Alliance Post",
    "Faction Field Outpost",
    "Hidden Banner Camp",
)

_RAD_HOTSPOT_LABELS: tuple[str, ...] = (
    "Glowing Slag Crater",
    "Isotope Spill Basin",
    "Cherenkov Fallout Pit",
)

_MEDICAL_BUNKER_LABELS: tuple[str, ...] = (
    "Ancient Medical Bunker",
    "Pre-Cataclysm Triage Clinic",
)

_VAULT_OBJECTIVE_LABELS: tuple[str, ...] = (
    "Ancient Vault Spire",
    "Sealed Vault Complex",
    "Pre-Cataclysm Archive Vault",
)

_VALID_CHOICE_IDS: frozenset[str] = frozenset(
    {
        "parley",
        "evade",
        "stage_override",
        "parley_alliance",
        "accept_aid",
        "trade_domars",
        "slip_away",
        "use_rejuv_bay",
        "scavenge_bunker",
        "breach_vault",
        "dismiss",
    }
)

_BLOCKING_ENCOUNTER_TYPES: frozenset[str] = frozenset({"encounter", "ambush", "robot", "alliance"})

MAX_JOURNAL_ENTRIES = 120


def is_explorer_fallen(character: CharacterSheet) -> bool:
    """Return True if the explorer is at <= 0 HP or has an active fatal affliction."""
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


def has_blocking_encounter(expedition: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return the active unresolved encounter if it blocks map travel and hex actions."""
    if not isinstance(expedition, dict):
        return None
    pending = expedition.get("pending_event")
    if not isinstance(pending, dict):
        return None
    if pending.get("resolved", False):
        return None
    event_type = str(pending.get("event_type") or "").strip().lower()
    choices = pending.get("choices")
    if event_type in _BLOCKING_ENCOUNTER_TYPES and isinstance(choices, list) and len(choices) > 0:
        return pending
    return None


def hex_distance(q1: int, r1: int, q2: int, r2: int) -> int:
    """Return axial hex grid distance between ``(q1, r1)`` and ``(q2, r2)``."""
    return (abs(q1 - q2) + abs(q1 + r1 - q2 - r2) + abs(r1 - r2)) // 2


def format_hex_coord(q: int, r: int) -> str:
    """Format axial coordinates for journal and UI display."""
    return f"({q}, {r})"


def _resolve_rng(rng: random.Random | None) -> random.Random:
    return rng if rng is not None else random.Random()


def _clamp_attr(value: int) -> int:
    return max(3, min(18, int(value)))


def _event_id(rng: random.Random) -> str:
    return f"evt-{rng.getrandbits(32):08x}"


def _terrain_label(terrain: str) -> str:
    return TERRAIN_LABELS.get(terrain, terrain.replace("_", " ").title())


def _get_companion_info(
    character: CharacterSheet,
) -> tuple[dict[str, Any] | None, str | None, bool, bool]:
    robot = get_active_companion_robot(character)
    if robot is None:
        return None, None, False, False
    features = {str(f).strip().lower() for f in (robot.get("features") or [])}
    robot_name = str(robot.get("name") or "").strip() or None
    return (
        robot,
        robot_name,
        "sensor_targeting" in features,
        "medical_patch" in features,
    )


def _find_hex(expedition: dict[str, Any], q: int, r: int) -> dict[str, Any] | None:
    for entry in expedition.get("hexes", []):
        if int(entry.get("q", 999)) == q and int(entry.get("r", 999)) == r:
            return entry
    return None


def _reveal_around(expedition: dict[str, Any], center_q: int, center_r: int, radius: int) -> None:
    for entry in expedition.get("hexes", []):
        if hex_distance(center_q, center_r, int(entry["q"]), int(entry["r"])) <= radius:
            entry["scouted"] = True


def _stack_inventory_item(
    inventory: list[InventoryItem],
    name: str,
    notes: str = "",
    quantity: int = 1,
) -> tuple[list[InventoryItem], int]:
    copied = [item.model_copy() for item in inventory]
    norm_name = name.strip().lower()
    norm_notes = notes.strip()
    for idx, entry in enumerate(copied):
        if entry.name.strip().lower() == norm_name and entry.notes.strip() == norm_notes:
            copied[idx] = entry.model_copy(update={"quantity": entry.quantity + quantity})
            return copied, idx
    copied.append(InventoryItem(name=name[:160], quantity=quantity, notes=notes[:500]))
    return copied, len(copied) - 1


def _has_inventory_item(character: CharacterSheet, item_name: str) -> bool:
    needle = item_name.strip().lower()
    return any(
        entry.quantity > 0 and entry.name.strip().lower() == needle
        for entry in character.inventory
    )


def _store_salvage_in_inventory(
    inventory: list[InventoryItem],
    salvage: dict[str, Any],
    *,
    source_label: str = "Expedition salvage",
) -> tuple[list[InventoryItem], int, str | None]:
    """Store a cloaked Ancient Relic (if matched) or scrap salvage in inventory."""
    copied = [item.model_copy() for item in inventory]
    matched = salvage.get("matched_item")
    cond_info = salvage.get("condition") or {}
    cond = str(cond_info.get("condition") or "Fair")
    pct = int(cond_info.get("chance_of_functioning", 40))
    roll_val = salvage.get("roll")

    if isinstance(matched, dict):
        chart_label = str(matched.get("chart") or "A").strip().upper()
        if roll_val is not None:
            relic_name = f"Unidentified Ancient Relic (Chart {chart_label}, d100={roll_val})"
        else:
            relic_name = f"Unidentified Ancient Relic (Chart {chart_label}, Vault)"
        item_notes = (
            f"{source_label} · Condition: {cond} ({pct}% works). "
            "Examine in Artifact Lab to identify."
        )
        copied.append(InventoryItem(name=relic_name[:160], quantity=1, notes=item_notes[:500]))
        return copied, len(copied) - 1, relic_name

    scrap_name = str(salvage.get("description") or "Ancient Salvage Scrap").strip()[:160]
    if not scrap_name:
        scrap_name = "Ancient Salvage Scrap"
    roll_note = f"d100={roll_val}, " if roll_val is not None else ""
    item_notes = f"{source_label} ({roll_note}Condition: {cond})."
    copied.append(InventoryItem(name=scrap_name, quantity=1, notes=item_notes[:500]))
    return copied, len(copied) - 1, None


def _pick_weighted_terrain(rng: random.Random) -> str:
    total = sum(weight for _, weight in _TERRAIN_WEIGHTS)
    roll = rng.randint(1, total)
    cursor = 0
    for terrain, weight in _TERRAIN_WEIGHTS:
        cursor += weight
        if roll <= cursor:
            return terrain
    return "clear"


def _infer_robot_archetype_stage(archetype: dict[str, Any]) -> int:
    name = str(archetype.get("name") or "").lower()
    if any(tok in name for tok in ("warbot", "death machine", "think tank", "cybernetic")):
        return 5
    if any(tok in name for tok in ("security", "defense", "attack")):
        return 4
    if any(tok in name for tok in ("medical", "supervisory", "engineering")):
        return 3
    if any(tok in name for tok in ("ecology", "cargo", "transport")):
        return 2
    return 1


def _estimate_single_creature_hp(creature: dict[str, Any]) -> int:
    """Estimate average single-individual HP for GM expedition level-setting."""
    import re

    stats = creature.get("stats") if isinstance(creature.get("stats"), dict) else {}
    raw_hd = str(stats.get("hit_dice") or "3").strip()
    fixed_match = re.search(r"(\d+)\s*(?:hit\s*points?|hp)", raw_hd, re.IGNORECASE)
    if fixed_match:
        return max(1, int(fixed_match.group(1)))
    range_match = re.match(r"^\s*(\d+)\s*[-–]\s*(\d+)", raw_hd)
    if range_match:
        avg_hd = (int(range_match.group(1)) + int(range_match.group(2))) / 2.0
        return max(3, int(round(avg_hd * 3.5)))
    num_match = re.match(r"^\s*(\d+)", raw_hd)
    if num_match:
        return max(3, int(round(int(num_match.group(1)) * 3.5)))
    return 14


def compute_party_power_budget(character: CharacterSheet) -> dict[str, Any]:
    """Compute a fair 1978 GM encounter budget for a solo explorer plus optional Companion Robot."""
    base_hp = max(12, int(character.max_hp))
    ac_bonus = max(0, min(9, 10 - int(character.armor_class))) * 3
    best_wc = max((int(w.weapon_class) for w in character.equipped_weapons), default=1)
    weapon_bonus = 15 if best_wc >= 10 else (8 if best_wc >= 7 else (4 if best_wc >= 4 else 0))
    non_defect_muts = sum(
        1
        for m in (*character.physical_mutations, *character.mental_mutations)
        if not m.is_defect
    )
    mutation_bonus = min(20, non_defect_muts * 4)

    robot, robot_name, _has_sensor, _has_med = _get_companion_info(character)
    companion_bonus = 0
    if robot is not None:
        comp_hp = max(0, int(robot.get("current_hp") or robot.get("hp") or 0))
        comp_screen = max(
            0,
            int(robot.get("energy_screen_hp") or robot.get("energy_screen_max_hp") or 0),
        )
        companion_bonus = int(round(comp_hp * 0.85 + comp_screen * 0.5 + 10))

    raw_power = base_hp + ac_bonus + weapon_bonus + mutation_bonus + companion_bonus
    wounded_scale = 0.85 if character.current_hp < (character.max_hp * 0.5) else 1.0
    effective_power = max(16, int(round(raw_power * wounded_scale)))

    max_total_hp = max(16, min(175, int(round(effective_power * 0.88))))
    max_single_hp = max(14, min(85, int(round(effective_power * 0.80))))
    max_pack_size = 3 if companion_bonus > 0 else 2

    if companion_bonus > 0:
        tier_label = f"Solo + {robot_name}" if robot_name else "Solo + Companion"
    elif effective_power >= 65:
        tier_label = "Seasoned Solo"
    else:
        tier_label = "Solo Scout"

    return {
        "effective_power": effective_power,
        "max_total_hp": max_total_hp,
        "max_single_hp": max_single_hp,
        "max_pack_size": max_pack_size,
        "has_companion": companion_bonus > 0,
        "tier_label": tier_label,
    }


def balance_expedition_encounter(
    data: GameData,
    character: CharacterSheet,
    terrain: str,
    enc: dict[str, Any],
    rng: random.Random,
) -> dict[str, Any]:
    """GM-scale an expedition creature encounter so solo explorers are challenged fairly."""
    creature = enc.get("creature")
    if not isinstance(creature, dict):
        return enc

    budget = compute_party_power_budget(character)
    max_single = budget["max_single_hp"]
    max_total = budget["max_total_hp"]
    adjusted = False

    selected_creature = dict(creature)
    enc_roll = copy.deepcopy(enc.get("encounter_roll") or roll_creature_encounter(selected_creature, rng=rng))
    est_single = _estimate_single_creature_hp(selected_creature)

    if est_single > max_single:
        adjusted = True
        eligible = [
            c for c in data.creatures if _estimate_single_creature_hp(c) <= max_single
        ]
        min_floor = max(4, int(max_single * 0.35))
        sweet_spot = [c for c in eligible if _estimate_single_creature_hp(c) >= min_floor]
        pool = sweet_spot or eligible or list(data.creatures)
        picked = dict(rng.choice(pool))
        picked["image"] = picked.get("image") or picked.get("image_url")
        selected_creature = picked
        enc_roll = roll_creature_encounter(selected_creature, rng=rng)
        est_single = _estimate_single_creature_hp(selected_creature)

    individuals = list(enc_roll.get("individuals") or [])
    if not individuals:
        individuals = [{"index": 1, "hp": max(4, min(est_single, max_single)), "rolls": []}]

    pack_cap = 4 if est_single <= 12 else int(budget["max_pack_size"])
    kept: list[dict[str, Any]] = []
    running_hp = 0

    for idx, ind in enumerate(individuals):
        ind_copy = copy.deepcopy(ind)
        hp_val = max(1, int(ind_copy.get("hp", est_single)))
        if idx == 0:
            if hp_val > max_single:
                ind_copy["hp"] = max_single
                hp_val = max_single
                adjusted = True
            ind_copy["index"] = 1
            kept.append(ind_copy)
            running_hp += hp_val
            continue
        if len(kept) >= pack_cap:
            adjusted = True
            break
        if running_hp + hp_val <= max_total:
            ind_copy["index"] = len(kept) + 1
            kept.append(ind_copy)
            running_hp += hp_val
        else:
            adjusted = True
            break

    if len(kept) < len(individuals):
        adjusted = True

    enc_roll["individuals"] = kept
    enc_roll["count"] = len(kept)
    enc_roll["total_hp"] = sum(int(i["hp"]) for i in kept)

    updated_enc = dict(enc)
    updated_enc["creature"] = selected_creature
    updated_enc["name"] = selected_creature["name"]
    updated_enc["encounter_roll"] = enc_roll
    updated_enc["gm_balance"] = {
        "balanced": True,
        "adjusted": adjusted,
        "tier_label": budget["tier_label"],
        "max_total_hp": max_total,
        "max_single_hp": max_single,
        "total_hp": enc_roll["total_hp"],
        "count": len(kept),
    }
    return updated_enc


def _roll_fallback_creature_encounter(
    data: GameData,
    terrain: str,
    rng: random.Random,
) -> dict[str, Any]:
    """Roll a terrain encounter, retrying to guarantee a creature for ambushes."""
    for _ in range(6):
        enc = roll_terrain_encounter(data, terrain, rng=rng)
        if enc.get("encounter_type") in ("creature", "android") and enc.get("creature"):
            return enc
    creature = dict(rng.choice(data.creatures))
    creature["image"] = creature["image_url"]
    return {
        "terrain": terrain,
        "terrain_label": _terrain_label(terrain),
        "roll": roll_dice(1, 20, rng=rng),
        "encounter_type": "creature",
        "name": creature["name"],
        "note": "",
        "creature": creature,
        "encounter_roll": roll_creature_encounter(creature, rng=rng),
        "alliance": None,
        "robot": None,
        "tribesmen": None,
    }


def _build_alliance_event(
    data: GameData,
    character: CharacterSheet,
    *,
    day: int,
    watch: int,
    hex_coord: str,
    terrain: str,
    rng: random.Random,
    alliance: dict[str, Any] | None = None,
) -> dict[str, Any]:
    alliances = (data.alliances or {}).get("alliances", []) if isinstance(data.alliances, dict) else []
    picked = dict(alliance) if isinstance(alliance, dict) else (dict(rng.choice(alliances)) if alliances else {
        "name": "The Healers",
        "secret_sign": "Crossed palms over the heart",
        "attitude": "Compassionate toward wounded travelers",
    })
    ch_score = _clamp_attr(character.attributes.charisma)
    reaction = roll_reaction(
        data,
        charisma=ch_score,
        pc_type=character.character_type.value,
        npc_type="Humanoid",
        rng=rng,
    )
    clamped = int(reaction.get("clamped_roll", 7))
    if clamped >= 9:
        attitude_band = "friendly"
    elif clamped <= 5:
        attitude_band = "hostile"
    else:
        attitude_band = "cautious"

    explorer_name = character.name or "Explorer"
    alliance_name = str(picked.get("name") or "Cryptic Alliance")
    is_healers = "healer" in alliance_name.lower()

    flavor_line = narrate_alliance_encounter(
        explorer_name,
        alliance_name,
        attitude_band,
        secret_sign=picked.get("secret_sign"),
        rng=rng,
    )
    mechanics_line = (
        f"Cryptic Alliance: {alliance_name} · Reaction 2d6={reaction['raw_roll']} "
        f"({reaction['total_modifier']:+d}) -> {reaction['reaction']} ({attitude_band})."
    )

    choices: list[dict[str, str]] = []
    if attitude_band == "friendly" or is_healers:
        aid_label = (
            "Accept Healers Aid (2d6 HP & Cure Poison)"
            if is_healers
            else "Accept Alliance Aid (2d6 HP)"
        )
        choices.append({"id": "accept_aid", "label": aid_label, "style": "primary"})
    choices.append(
        {
            "id": "parley_alliance",
            "label": "Parley with Envoys (CH Roll · Better Trade & Aid)",
            "style": "primary" if attitude_band != "friendly" and not is_healers else "secondary",
        }
    )
    if attitude_band != "hostile":
        choices.append({"id": "trade_domars", "label": "Trade Salvage (+15-40 Domars)", "style": "secondary"})
        choices.append({"id": "slip_away", "label": "Slip Away Quietly", "style": "secondary"})
    else:
        choices.append({"id": "evade", "label": "Attempt Escape (DX Roll)", "style": "secondary"})

    return {
        "id": _event_id(rng),
        "event_type": "alliance",
        "title": f"Cryptic Alliance: {alliance_name}",
        "terrain": terrain,
        "terrain_label": _terrain_label(terrain),
        "hex_coord": hex_coord,
        "day": day,
        "watch": watch,
        "watch_label": WATCH_LABELS[watch],
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "resolved": False,
        "alliance": picked,
        "reaction": reaction,
        "attitude_band": attitude_band,
        "target_name": alliance_name,
        "choices": choices,
    }


def append_journal_entry(
    character: CharacterSheet,
    *,
    day: int,
    watch: int,
    hex_coord: str,
    terrain: str,
    event_type: str,
    title: str,
    flavor: str,
    mechanics: str = "",
) -> list[dict[str, Any]]:
    """Prepend a newest-first expedition journal entry, capped at 120 entries."""
    existing = copy.deepcopy(character.campaign_journal)
    entry: dict[str, Any] = {
        "id": f"jrnl-{uuid.uuid4().hex[:8]}",
        "day": int(day),
        "watch": int(watch),
        "watch_label": WATCH_LABELS.get(int(watch), "Morning"),
        "hex_coord": str(hex_coord),
        "terrain": str(terrain),
        "event_type": str(event_type),
        "title": str(title),
        "flavor": str(flavor),
        "mechanics": str(mechanics),
    }
    return [entry, *existing][:MAX_JOURNAL_ENTRIES]


def generate_expedition_map(
    data: GameData,
    *,
    sector_name: str | None = None,
    seed: int | None = None,
    radius: int = 3,
    sensor_scout_bonus: bool = False,
) -> dict[str, Any]:
    """Generate a deterministic axial hex-crawl sector map using all 7 canonical terrains."""
    if not isinstance(radius, int) or isinstance(radius, bool) or radius < 1 or radius > 6:
        raise ValueError(f"radius must be an integer between 1 and 6, got {radius!r}")

    available_terrains = (
        tuple((data.encounters or {}).get("terrain_table", {}).get("terrains", {}).keys())
        if isinstance(data.encounters, dict)
        else CANONICAL_TERRAINS
    )
    canonical = tuple(t for t in CANONICAL_TERRAINS if t in available_terrains) or CANONICAL_TERRAINS

    actual_seed = int(seed) if seed is not None else random.randint(1, 2**31 - 1)
    rng = random.Random(actual_seed)

    chosen_sector = (sector_name or "").strip() or rng.choice(SECTOR_NAMES)

    coords: list[tuple[int, int]] = []
    for r in range(-radius, radius + 1):
        for q in range(-radius, radius + 1):
            if hex_distance(0, 0, q, r) <= radius:
                coords.append((q, r))

    hex_by_coord: dict[tuple[int, int], dict[str, Any]] = {}
    scout_radius = 2 if sensor_scout_bonus else 1

    for q, r in coords:
        is_origin = q == 0 and r == 0
        hex_by_coord[(q, r)] = {
            "q": q,
            "r": r,
            "terrain": "clear" if is_origin else "",
            "terrain_label": _terrain_label("clear") if is_origin else "",
            "poi": "settlement" if is_origin else None,
            "poi_label": "Haven Outpost" if is_origin else None,
            "visited": is_origin,
            "scouted": hex_distance(0, 0, q, r) <= scout_radius,
            "scavenged": False,
            "cleared": False,
            "hazard_intensity": None,
        }

    outer_ring = [c for c in coords if hex_distance(0, 0, c[0], c[1]) == radius]
    non_origin = [c for c in coords if c != (0, 0)]
    rng.shuffle(outer_ring)
    rng.shuffle(non_origin)

    claimed: set[tuple[int, int]] = {(0, 0)}

    def _claim_from(pool: list[tuple[int, int]]) -> tuple[int, int] | None:
        for coord in pool:
            if coord not in claimed:
                claimed.add(coord)
                return coord
        return None

    # 1. Vault objective on outer ring (distance == radius)
    vault_coord = _claim_from(outer_ring) or _claim_from(non_origin)
    if vault_coord is not None:
        h = hex_by_coord[vault_coord]
        h["terrain"] = "ruins"
        h["poi"] = "vault_objective"
        h["poi_label"] = rng.choice(_VAULT_OBJECTIVE_LABELS)

    # 2. 3-4 ruin caches (on ruins)
    ruin_cache_count = rng.randint(3, 4)
    for idx in range(ruin_cache_count):
        coord = _claim_from(non_origin)
        if coord is None:
            break
        h = hex_by_coord[coord]
        h["terrain"] = "ruins"
        h["poi"] = "ruin_cache"
        h["poi_label"] = _RUIN_CACHE_LABELS[idx % len(_RUIN_CACHE_LABELS)]

    # 3. 2-3 radiation hotspots (on radioactive_zones, hazard_intensity 6..14)
    rad_count = rng.randint(2, 3)
    for idx in range(rad_count):
        coord = _claim_from(non_origin)
        if coord is None:
            break
        h = hex_by_coord[coord]
        h["terrain"] = "radioactive_zones"
        h["poi"] = "rad_hotspot"
        h["poi_label"] = _RAD_HOTSPOT_LABELS[idx % len(_RAD_HOTSPOT_LABELS)]
        h["hazard_intensity"] = rng.randint(4, 10)

    # 4. 2-3 Cryptic Alliance outposts
    alliance_count = rng.randint(2, 3)
    alliance_terrains = ("clear", "forest", "mountains", "desert", "ruins")
    for idx in range(alliance_count):
        coord = _claim_from(non_origin)
        if coord is None:
            break
        h = hex_by_coord[coord]
        h["terrain"] = rng.choice(alliance_terrains)
        h["poi"] = "alliance_outpost"
        h["poi_label"] = _ALLIANCE_OUTPOST_LABELS[idx % len(_ALLIANCE_OUTPOST_LABELS)]

    # 5. 1-2 Ancient Medical Bunkers
    bunker_count = rng.randint(1, 2)
    bunker_terrains = ("ruins", "mountains", "clear", "forest")
    for idx in range(bunker_count):
        coord = _claim_from(non_origin)
        if coord is None:
            break
        h = hex_by_coord[coord]
        h["terrain"] = rng.choice(bunker_terrains)
        h["poi"] = "medical_bunker"
        h["poi_label"] = _MEDICAL_BUNKER_LABELS[idx % len(_MEDICAL_BUNKER_LABELS)]

    # Ensure every canonical terrain appears at least once on the map.
    unassigned = [c for c in non_origin if not hex_by_coord[c]["terrain"]]
    present_terrains = {h["terrain"] for h in hex_by_coord.values() if h["terrain"]}
    missing_terrains = [t for t in canonical if t not in present_terrains]

    for terrain in missing_terrains:
        if not unassigned:
            break
        coord = unassigned.pop(0)
        hex_by_coord[coord]["terrain"] = terrain

    for coord in unassigned:
        hex_by_coord[coord]["terrain"] = _pick_weighted_terrain(rng)

    hexes: list[dict[str, Any]] = []
    for coord in coords:
        entry = hex_by_coord[coord]
        entry["terrain_label"] = _terrain_label(entry["terrain"])
        hexes.append(entry)

    return {
        "sector_name": chosen_sector,
        "seed": actual_seed,
        "radius": radius,
        "day": 1,
        "watch": 1,
        "watch_label": WATCH_LABELS[1],
        "current_q": 0,
        "current_r": 0,
        "steps_taken": 0,
        "objective_completed": False,
        "pending_event": None,
        "hexes": hexes,
    }


def start_expedition(
    data: GameData,
    character: CharacterSheet,
    *,
    sector_name: str | None = None,
    seed: int | None = None,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Launch a new wasteland hex-crawl expedition for an explorer."""
    if seed is not None:
        map_seed = int(seed)
        generator = rng if rng is not None else random.Random(map_seed)
    else:
        generator = _resolve_rng(rng)
        map_seed = generator.randint(1, 2**31 - 1)

    _robot, robot_name, has_sensor_targeting, _has_med_patch = _get_companion_info(character)
    expedition = generate_expedition_map(
        data,
        sector_name=sector_name,
        seed=map_seed,
        radius=3,
        sensor_scout_bonus=has_sensor_targeting,
    )

    explorer_name = character.name or "Explorer"
    flavor_line = narrate_expedition_start(
        explorer_name,
        expedition["sector_name"],
        robot_name=robot_name,
        rng=generator,
    )
    scout_note = (
        f"{robot_name} sensor sweep reveals 2-hex ring."
        if has_sensor_targeting and robot_name
        else "Adjacent hexes scouted around Haven Outpost."
    )
    mechanics_line = (
        f"Expedition launched in {expedition['sector_name']} (Seed {map_seed}) · "
        f"{len(expedition['hexes'])} sector hexes · {scout_note}"
    )

    event: dict[str, Any] = {
        "id": _event_id(generator),
        "event_type": "settlement",
        "title": f"Expedition Launched: {expedition['sector_name']}",
        "terrain": "clear",
        "terrain_label": _terrain_label("clear"),
        "hex_coord": format_hex_coord(0, 0),
        "day": 1,
        "watch": 1,
        "watch_label": WATCH_LABELS[1],
        "flavor_line": flavor_line,
        "mechanics_line": mechanics_line,
        "resolved": True,
        "choices": [],
    }
    expedition["pending_event"] = copy.deepcopy(event)

    updated_journal = append_journal_entry(
        character,
        day=1,
        watch=1,
        hex_coord=format_hex_coord(0, 0),
        terrain="clear",
        event_type="settlement",
        title=event["title"],
        flavor=flavor_line,
        mechanics=mechanics_line,
    )
    updated_character = character.model_copy(
        deep=True,
        update={
            "expedition_state": expedition,
            "campaign_journal": updated_journal,
        },
    )
    return (
        {
            "expedition": expedition,
            "event": event,
            "flavor_line": flavor_line,
        },
        updated_character,
    )


def travel_to_hex(
    data: GameData,
    character: CharacterSheet,
    target_q: int,
    target_r: int,
    *,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Travel to an adjacent hex, advance the watch, reveal fog, and roll an event."""
    if not isinstance(character.expedition_state, dict):
        raise ValueError("Character does not have an active expedition. Start one first.")
    if is_explorer_fallen(character):
        raise ValueError(
            "Explorer is fallen (0 HP or fatal affliction). "
            "Stabilize in the Medical Bay or End Expedition first."
        )

    generator = _resolve_rng(rng)
    expedition = copy.deepcopy(character.expedition_state)
    blocking = has_blocking_encounter(expedition)
    if blocking is not None:
        title = str(blocking.get("title") or "the active encounter")
        raise ValueError(
            f"Resolve {title} (Fight, Parley, or Evade) before marching to another hex."
        )
    cur_q = int(expedition.get("current_q", 0))
    cur_r = int(expedition.get("current_r", 0))

    target_hex = _find_hex(expedition, target_q, target_r)
    if target_hex is None:
        raise ValueError(f"Target hex ({target_q}, {target_r}) does not exist on this sector map.")

    dist = hex_distance(cur_q, cur_r, target_q, target_r)
    if dist > 1:
        raise ValueError(
            f"Target hex ({target_q}, {target_r}) is distance {dist} from ({cur_q}, {cur_r}); "
            "only adjacent hexes (distance <= 1) can be entered."
        )

    working_char = character.model_copy(deep=True)
    explorer_name = working_char.name or "Explorer"
    _robot, robot_name, has_sensor_targeting, _has_med_patch = _get_companion_info(working_char)

    day = int(expedition.get("day", 1))
    watch = int(expedition.get("watch", 1)) + 1
    manifested_mutations: list[dict[str, Any]] = []
    if watch > 6:
        watch = 1
        day += 1
        tick_res, working_char = tick_survival_day(data, working_char, days=1, rng=generator)
        manifested_mutations = list(tick_res.get("manifested_mutations") or [])

    watch_label = WATCH_LABELS[watch]
    expedition["day"] = day
    expedition["watch"] = watch
    expedition["watch_label"] = watch_label
    expedition["current_q"] = target_q
    expedition["current_r"] = target_r
    expedition["steps_taken"] = int(expedition.get("steps_taken", 0)) + 1

    target_hex["visited"] = True
    target_hex["scouted"] = True
    _reveal_around(expedition, target_q, target_r, 2 if has_sensor_targeting else 1)

    terrain = str(target_hex.get("terrain") or "clear")
    terrain_lbl = _terrain_label(terrain)
    poi = target_hex.get("poi")
    poi_label = str(target_hex.get("poi_label") or "").strip()
    hex_coord = format_hex_coord(target_q, target_r)

    event: dict[str, Any]

    if poi == "vault_objective" and not target_hex.get("cleared"):
        flavor_line = narrate_hex_travel(
            explorer_name,
            terrain,
            watch_label,
            poi_kind="vault_objective",
            robot_name=robot_name,
            rng=generator,
        )
        event = {
            "id": _event_id(generator),
            "event_type": "vault_objective",
            "title": poi_label or "Ancient Vault Objective",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": (
                "Sector objective located! Breach the Ancient Vault for +500 XP and a guaranteed relic."
            ),
            "resolved": False,
            "choices": [
                {
                    "id": "breach_vault",
                    "label": "Breach Ancient Vault (+500 XP & Relic)",
                    "style": "primary",
                },
                {"id": "dismiss", "label": "Hold Back", "style": "secondary"},
            ],
        }
    elif poi == "medical_bunker" and not target_hex.get("cleared"):
        flavor_line = narrate_hex_travel(
            explorer_name,
            terrain,
            watch_label,
            poi_kind="medical_bunker",
            robot_name=robot_name,
            rng=generator,
        )
        event = {
            "id": _event_id(generator),
            "event_type": "medical_bunker",
            "title": poi_label or "Ancient Medical Bunker",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": (
                "Intact Ancient clinical bunker found. Enter the Rejuv-Chamber for full heal & cure, "
                "or scavenge medical supplies."
            ),
            "resolved": False,
            "choices": [
                {
                    "id": "use_rejuv_bay",
                    "label": "Enter Rejuv-Chamber (Full Heal & Cure)",
                    "style": "primary",
                },
                {
                    "id": "scavenge_bunker",
                    "label": "Scavenge Medical Supplies",
                    "style": "secondary",
                },
            ],
        }
    elif poi == "settlement":
        flavor_line = narrate_hex_travel(
            explorer_name,
            terrain,
            watch_label,
            poi_kind="settlement",
            robot_name=robot_name,
            rng=generator,
        )
        event = {
            "id": _event_id(generator),
            "event_type": "settlement",
            "title": poi_label or "Haven Outpost",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": (
                "Safe settlement perimeter. Camp here for 2d6 HP recovery with 0% ambush chance."
            ),
            "resolved": True,
            "choices": [],
        }
    elif poi == "rad_hotspot" or (terrain == "radioactive_zones" and generator.random() < 0.55):
        intensity = int(target_hex.get("hazard_intensity") or generator.randint(5, 11))
        intensity = max(3, min(18, intensity))
        rad_res, working_char = apply_radiation_exposure(
            data,
            working_char,
            intensity=intensity,
            source=poi_label or "Radioactive Zone",
            rng=generator,
        )
        flavor_outcome = "defect" if rad_res["outcome"] == "mutational_defect" else rad_res["outcome"]
        rolled_mut = rad_res.get("rolled_mutation")
        flavor_line = narrate_radiation_event(
            explorer_name,
            intensity,
            flavor_outcome,
            damage=int(rad_res.get("damage_taken") or 0),
            mutation_name=rolled_mut.get("name") if isinstance(rolled_mut, dict) else None,
            is_defect=bool(rolled_mut.get("is_defect")) if isinstance(rolled_mut, dict) else False,
            blocked_by_serum=bool(rad_res.get("blocked_by_serum", False)),
            rng=generator,
        )
        event = {
            "id": _event_id(generator),
            "event_type": "radiation",
            "title": f"{poi_label or 'Radiation Surge'} (Intensity {intensity})",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": str(rad_res["summary"]),
            "resolved": False,
            "radiation_result": rad_res,
            "choices": [
                {"id": "dismiss", "label": "Continue Through Fallout", "style": "secondary"},
            ],
        }
    elif poi == "ruin_cache" and not target_hex.get("scavenged"):
        salvage = roll_salvage(rng=generator, data=data)
        updated_inv, inv_idx, relic_name = _store_salvage_in_inventory(
            working_char.inventory,
            salvage,
            source_label="Ruin cache salvage",
        )
        working_char = working_char.model_copy(update={"inventory": updated_inv})
        target_hex["scavenged"] = True
        matched_item = salvage.get("matched_item")
        cond_label = str(salvage["condition"]["condition"])
        display_label = relic_name or str(salvage.get("description") or "Ancient salvage")
        flavor_line = narrate_scavenge(
            explorer_name,
            terrain,
            "relic" if matched_item else "supplies",
            item_label=display_label,
            robot_name=robot_name,
            rng=generator,
        )
        choices: list[dict[str, str]] = []
        if matched_item:
            choices.append(
                {
                    "id": "examine_lab",
                    "label": "Examine Relic in Artifact Lab",
                    "style": "primary",
                }
            )
        choices.append({"id": "dismiss", "label": "Continue Expedition", "style": "secondary"})
        event = {
            "id": _event_id(generator),
            "event_type": "salvage",
            "title": f"{poi_label or 'Ancient Ruin Cache'} Discovered",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": (
                f"Recovered {display_label} (d100={salvage['roll']}, Condition: {cond_label}). "
                "Added to inventory."
            ),
            "resolved": False,
            "salvage": salvage,
            "inventory_index": inv_idx,
            "relic_name": relic_name,
            "matched_item": matched_item,
            "choices": choices,
        }
    elif poi == "alliance_outpost" and not target_hex.get("cleared"):
        event = _build_alliance_event(
            data,
            working_char,
            day=day,
            watch=watch,
            hex_coord=hex_coord,
            terrain=terrain,
            rng=generator,
        )
    else:
        event_roll = generator.random()
        if event_roll < 0.42:
            enc = roll_terrain_encounter(data, terrain, rng=generator)
            enc_type = enc.get("encounter_type")
            if enc_type in ("creature", "android") and isinstance(enc.get("creature"), dict):
                enc = balance_expedition_encounter(data, working_char, terrain, enc, generator)
                creature = enc["creature"]
                gm_balance = enc.get("gm_balance") or {}
                reaction = roll_reaction(
                    data,
                    charisma=_clamp_attr(working_char.attributes.charisma),
                    pc_type=working_char.character_type.value,
                    npc_type="Mutated Animal",
                    rng=generator,
                )
                travel_prose = narrate_hex_travel(
                    explorer_name,
                    terrain,
                    watch_label,
                    robot_name=robot_name,
                    rng=generator,
                )
                count = int((enc.get("encounter_roll") or {}).get("count") or 1)
                total_hp = int((enc.get("encounter_roll") or {}).get("total_hp") or 0)
                flavor_line = (
                    f"{travel_prose} Suddenly, {count} {creature['name']} emerges across the path "
                    f"({reaction['reaction']})!"
                )
                gm_note = (
                    f" · GM Balanced for {gm_balance.get('tier_label', 'Solo')} ({total_hp} HP total)"
                    if gm_balance
                    else ""
                )
                event = {
                    "id": _event_id(generator),
                    "event_type": "encounter",
                    "title": f"Encounter: {creature['name']}",
                    "terrain": terrain,
                    "terrain_label": terrain_lbl,
                    "hex_coord": hex_coord,
                    "day": day,
                    "watch": watch,
                    "watch_label": watch_label,
                    "flavor_line": flavor_line,
                    "mechanics_line": (
                        f"Terrain Encounter (1d20={enc['roll']}): {count}x {creature['name']} · "
                        f"Reaction: {reaction['reaction']}{gm_note}."
                    ),
                    "resolved": False,
                    "creature_slug": creature["slug"],
                    "creature_name": creature["name"],
                    "creature_image": creature.get("image") or creature.get("image_url"),
                    "encounter_roll": enc.get("encounter_roll"),
                    "gm_balance": gm_balance,
                    "reaction": reaction,
                    "target_name": creature["name"],
                    "choices": [
                        {"id": "fight_arena", "label": "Fight in Combat Arena", "style": "danger"},
                        {"id": "parley", "label": "Parley (CH Roll)", "style": "secondary"},
                        {"id": "evade", "label": "Evade (DX Roll)", "style": "secondary"},
                    ],
                }
            elif enc_type == "alliance" and isinstance(enc.get("alliance"), dict):
                event = _build_alliance_event(
                    data,
                    working_char,
                    day=day,
                    watch=watch,
                    hex_coord=hex_coord,
                    terrain=terrain,
                    rng=generator,
                    alliance=enc["alliance"],
                )
            elif enc_type == "robot" and isinstance(enc.get("robot"), dict):
                archetype = enc["robot"].get("archetype") or {}
                robot_stage = _infer_robot_archetype_stage(archetype)
                clearance = evaluate_robot_clearance(working_char, robot_stage)
                robot_title = str(enc.get("name") or "Robotic Unit")
                travel_prose = narrate_hex_travel(
                    explorer_name,
                    terrain,
                    watch_label,
                    robot_name=robot_name,
                    rng=generator,
                )
                flavor_line = (
                    f"{travel_prose} Ahead, {robot_title} pivots its sensor dome and challenges "
                    f"{explorer_name} under Stage {robot_stage} protocol!"
                )
                robot_choices: list[dict[str, str]] = []
                if clearance.get("can_stand_down") or clearance.get("status") == "authorized":
                    robot_choices.append(
                        {
                            "id": "stage_override",
                            "label": f"Issue Stage {clearance['explorer_stage_id']} Override",
                            "style": "primary",
                        }
                    )
                elif clearance.get("is_psh"):
                    robot_choices.append(
                        {
                            "id": "stage_override",
                            "label": "Attempt PSH Stage Override",
                            "style": "primary",
                        }
                    )
                robot_choices.extend(
                    [
                        {"id": "parley", "label": "Parley (CH Roll)", "style": "secondary"},
                        {"id": "evade", "label": "Evade Sensors (DX Roll)", "style": "secondary"},
                    ]
                )
                event = {
                    "id": _event_id(generator),
                    "event_type": "robot",
                    "title": robot_title,
                    "terrain": terrain,
                    "terrain_label": terrain_lbl,
                    "hex_coord": hex_coord,
                    "day": day,
                    "watch": watch,
                    "watch_label": watch_label,
                    "flavor_line": flavor_line,
                    "mechanics_line": str(clearance["summary"]),
                    "resolved": False,
                    "robot": enc["robot"],
                    "clearance": clearance,
                    "target_name": robot_title,
                    "choices": robot_choices,
                }
            elif enc_type == "tribesmen":
                reaction = roll_reaction(
                    data,
                    charisma=_clamp_attr(working_char.attributes.charisma),
                    pc_type=working_char.character_type.value,
                    npc_type="Humanoid",
                    rng=generator,
                )
                tribe_title = str(enc.get("name") or "Wasteland Tribesmen")
                travel_prose = narrate_hex_travel(
                    explorer_name,
                    terrain,
                    watch_label,
                    robot_name=robot_name,
                    rng=generator,
                )
                event = {
                    "id": _event_id(generator),
                    "event_type": "encounter",
                    "title": tribe_title,
                    "terrain": terrain,
                    "terrain_label": terrain_lbl,
                    "hex_coord": hex_coord,
                    "day": day,
                    "watch": watch,
                    "watch_label": watch_label,
                    "flavor_line": f"{travel_prose} Scouts from {tribe_title} hail the trail ({reaction['reaction']}).",
                    "mechanics_line": f"Terrain Encounter (1d20={enc['roll']}): {tribe_title} · Reaction: {reaction['reaction']}.",
                    "resolved": False,
                    "reaction": reaction,
                    "target_name": tribe_title,
                    "choices": [
                        {"id": "parley", "label": "Parley (CH Roll)", "style": "primary"},
                        {"id": "trade_domars", "label": "Barter Salvage (+15-40 Domars)", "style": "secondary"},
                        {"id": "evade", "label": "Evade (DX Roll)", "style": "secondary"},
                    ],
                }
            else:
                flavor_line = narrate_hex_travel(
                    explorer_name,
                    terrain,
                    watch_label,
                    robot_name=robot_name,
                    rng=generator,
                )
                event = {
                    "id": _event_id(generator),
                    "event_type": "travel",
                    "title": f"{terrain_lbl} Recon",
                    "terrain": terrain,
                    "terrain_label": terrain_lbl,
                    "hex_coord": hex_coord,
                    "day": day,
                    "watch": watch,
                    "watch_label": watch_label,
                    "flavor_line": flavor_line,
                    "mechanics_line": f"Entered {terrain_lbl} {hex_coord} cleanly. No immediate threats.",
                    "resolved": True,
                    "choices": [],
                }
        elif event_roll < 0.60:
            salvage = roll_salvage(rng=generator, data=data)
            updated_inv, inv_idx, relic_name = _store_salvage_in_inventory(
                working_char.inventory,
                salvage,
                source_label="Trail salvage",
            )
            working_char = working_char.model_copy(update={"inventory": updated_inv})
            matched_item = salvage.get("matched_item")
            cond_label = str(salvage["condition"]["condition"])
            display_label = relic_name or str(salvage.get("description") or "Ancient salvage")
            flavor_line = narrate_scavenge(
                explorer_name,
                terrain,
                "relic" if matched_item else "supplies",
                item_label=display_label,
                robot_name=robot_name,
                rng=generator,
            )
            salvage_choices: list[dict[str, str]] = []
            if matched_item:
                salvage_choices.append(
                    {
                        "id": "examine_lab",
                        "label": "Examine Relic in Artifact Lab",
                        "style": "primary",
                    }
                )
            salvage_choices.append(
                {"id": "dismiss", "label": "Continue Expedition", "style": "secondary"}
            )
            event = {
                "id": _event_id(generator),
                "event_type": "salvage",
                "title": "Wasteland Salvage Find",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": (
                    f"Found {display_label} (d100={salvage['roll']}, Condition: {cond_label}). "
                    "Stashed in inventory."
                ),
                "resolved": False,
                "salvage": salvage,
                "inventory_index": inv_idx,
                "relic_name": relic_name,
                "matched_item": matched_item,
                "choices": salvage_choices,
            }
        elif event_roll < 0.72:
            poison_intensity = generator.randint(4, 10)
            poison_source = (
                "mutant spore cloud"
                if terrain in ("forest", "water_areas")
                else "wasteland venom"
            )
            poison_res, working_char = apply_poison_exposure(
                data,
                working_char,
                intensity=poison_intensity,
                source=poison_source,
                rng=generator,
            )
            flavor_outcome = (
                "death_window"
                if poison_res["outcome"] == "paralytic"
                else str(poison_res["outcome"])
            )
            flavor_line = narrate_poison_event(
                explorer_name,
                poison_intensity,
                flavor_outcome,
                damage=int(poison_res.get("damage_taken") or 0),
                source=poison_source,
                rng=generator,
            )
            poison_choices: list[dict[str, str]] = []
            added_hazard = poison_res.get("hazard_added")
            if isinstance(added_hazard, dict):
                poison_choices.append(
                    {
                        "id": "use_antidote",
                        "label": f"Administer Antidote (Intensity {poison_intensity})",
                        "style": "primary",
                    }
                )
                if _has_inventory_item(working_char, "Cur-In Dose"):
                    poison_choices.append(
                        {
                            "id": "use_cur_in",
                            "label": "Inject Cur-In Dose (Full Cure)",
                            "style": "primary",
                        }
                    )
            poison_choices.append(
                {"id": "dismiss", "label": "Continue Expedition", "style": "secondary"}
            )
            event = {
                "id": _event_id(generator),
                "event_type": "poison",
                "title": f"Toxic Hazard (Intensity {poison_intensity})",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": str(poison_res["summary"]),
                "resolved": False,
                "poison_result": poison_res,
                "hazard_id": added_hazard.get("id") if isinstance(added_hazard, dict) else None,
                "poison_intensity": poison_intensity,
                "choices": poison_choices,
            }
        else:
            flavor_line = narrate_hex_travel(
                explorer_name,
                terrain,
                watch_label,
                poi_kind=poi if isinstance(poi, str) else None,
                robot_name=robot_name,
                rng=generator,
            )
            event = {
                "id": _event_id(generator),
                "event_type": "travel",
                "title": f"Crossing {terrain_lbl}",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": f"Advanced to {hex_coord} ({terrain_lbl}). Watch is now {watch_label}.",
                "resolved": True,
                "choices": [],
            }

    if manifested_mutations:
        mut_names = ", ".join(str(m.get("name", "")) for m in manifested_mutations)
        event["mechanics_line"] = f"{event['mechanics_line']} Manifested mutation(s): {mut_names}!"

    expedition["pending_event"] = copy.deepcopy(event)
    updated_journal = append_journal_entry(
        working_char,
        day=day,
        watch=watch,
        hex_coord=hex_coord,
        terrain=terrain,
        event_type=str(event["event_type"]),
        title=str(event["title"]),
        flavor=str(event["flavor_line"]),
        mechanics=str(event["mechanics_line"]),
    )
    if manifested_mutations:
        for mut in manifested_mutations:
            mut_flavor = narrate_mutation_manifest(
                explorer_name,
                str(mut.get("name") or "Unknown Mutation"),
                str(mut.get("category") or "physical"),
                is_defect=bool(mut.get("is_defect", False)),
                rng=generator,
            )
            updated_journal = append_journal_entry(
                working_char.model_copy(update={"campaign_journal": updated_journal}),
                day=day,
                watch=watch,
                hex_coord=hex_coord,
                terrain=terrain,
                event_type="mutation",
                title=f"Mutation Manifested: {mut.get('name', 'Mutation')}",
                flavor=mut_flavor,
                mechanics=f"New {mut.get('category', 'physical')} mutation permanently manifested.",
            )

    updated_character = working_char.model_copy(
        deep=True,
        update={
            "expedition_state": expedition,
            "campaign_journal": updated_journal,
        },
    )
    return (
        {
            "expedition": expedition,
            "event": event,
            "manifested_mutations": manifested_mutations,
        },
        updated_character,
    )


def scavenge_current_hex(
    data: GameData,
    character: CharacterSheet,
    *,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Scavenge the current hex for Ancient relics, Domars, supplies, or wasteland danger."""
    if not isinstance(character.expedition_state, dict):
        raise ValueError("Character does not have an active expedition. Start one first.")
    if is_explorer_fallen(character):
        raise ValueError(
            "Explorer is fallen (0 HP or fatal affliction). "
            "Stabilize in the Medical Bay or End Expedition first."
        )

    generator = _resolve_rng(rng)
    expedition = copy.deepcopy(character.expedition_state)
    blocking = has_blocking_encounter(expedition)
    if blocking is not None:
        title = str(blocking.get("title") or "the active encounter")
        raise ValueError(
            f"Resolve {title} (Fight, Parley, or Evade) before scavenging this hex."
        )
    cur_q = int(expedition.get("current_q", 0))
    cur_r = int(expedition.get("current_r", 0))
    current_hex = _find_hex(expedition, cur_q, cur_r)
    if current_hex is None:
        raise ValueError(f"Current hex ({cur_q}, {cur_r}) not found in expedition state.")

    if current_hex.get("poi") == "settlement":
        raise ValueError(
            "Haven Outpost is a safe settlement — visit the Trading Post to buy or sell gear."
        )
    if current_hex.get("scavenged"):
        raise ValueError("This hex has already been scavenged clean.")

    working_char = character.model_copy(deep=True)
    explorer_name = working_char.name or "Explorer"
    _robot, robot_name, _has_sensor, _has_med_patch = _get_companion_info(working_char)

    current_hex["scavenged"] = True
    day = int(expedition.get("day", 1))
    watch = int(expedition.get("watch", 1)) + 1
    manifested_mutations: list[dict[str, Any]] = []
    if watch > 6:
        watch = 1
        day += 1
        tick_res, working_char = tick_survival_day(data, working_char, days=1, rng=generator)
        manifested_mutations = list(tick_res.get("manifested_mutations") or [])

    watch_label = WATCH_LABELS[watch]
    expedition["day"] = day
    expedition["watch"] = watch
    expedition["watch_label"] = watch_label

    terrain = str(current_hex.get("terrain") or "ruins")
    terrain_lbl = _terrain_label(terrain)
    hex_coord = format_hex_coord(cur_q, cur_r)

    outcome_roll = generator.random()
    if outcome_roll < 0.28:
        outcome = "relic"
    elif outcome_roll < 0.52:
        outcome = "domars"
    elif outcome_roll < 0.72:
        outcome = "supplies"
    elif outcome_roll < 0.84:
        outcome = "ambush"
    elif outcome_roll < 0.93:
        outcome = "hazard"
    else:
        outcome = "nothing"

    event: dict[str, Any]
    if outcome == "relic":
        salvage = roll_salvage(rng=generator, data=data)
        updated_inv, inv_idx, relic_name = _store_salvage_in_inventory(
            working_char.inventory,
            salvage,
            source_label="Hex scavenge",
        )
        working_char = working_char.model_copy(update={"inventory": updated_inv})
        matched_item = salvage.get("matched_item")
        cond_label = str(salvage["condition"]["condition"])
        display_label = relic_name or str(salvage.get("description") or "Ancient relic")
        flavor_line = narrate_scavenge(
            explorer_name,
            terrain,
            "relic",
            item_label=display_label,
            robot_name=robot_name,
            rng=generator,
        )
        choices: list[dict[str, str]] = []
        if matched_item:
            choices.append(
                {
                    "id": "examine_lab",
                    "label": "Examine Relic in Artifact Lab",
                    "style": "primary",
                }
            )
        choices.append({"id": "dismiss", "label": "Continue Expedition", "style": "secondary"})
        event = {
            "id": _event_id(generator),
            "event_type": "salvage",
            "title": "Scavenge: Ancient Salvage",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": (
                f"Recovered {display_label} (d100={salvage['roll']}, Condition: {cond_label})."
            ),
            "resolved": False,
            "salvage": salvage,
            "inventory_index": inv_idx,
            "relic_name": relic_name,
            "matched_item": matched_item,
            "choices": choices,
        }
    elif outcome == "domars":
        domars_found = generator.randint(10, 45)
        working_char = working_char.model_copy(update={"domars": working_char.domars + domars_found})
        flavor_line = narrate_scavenge(
            explorer_name,
            terrain,
            "domars",
            domars=domars_found,
            robot_name=robot_name,
            rng=generator,
        )
        event = {
            "id": _event_id(generator),
            "event_type": "salvage",
            "title": f"Scavenge: +{domars_found} Domars",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": f"Recovered {domars_found} domars (Total: {working_char.domars}).",
            "resolved": True,
            "domars_found": domars_found,
            "choices": [],
        }
    elif outcome == "supplies":
        supply_name, supply_notes = generator.choice(
            (
                ("Field Antidote", "Wasteland field antidote kit salvaged during expedition."),
                ("Trail Rations", "Preserved wasteland travel rations (1 day)."),
            )
        )
        updated_inv, inv_idx = _stack_inventory_item(
            working_char.inventory,
            supply_name,
            notes=supply_notes,
            quantity=1,
        )
        working_char = working_char.model_copy(update={"inventory": updated_inv})
        flavor_line = narrate_scavenge(
            explorer_name,
            terrain,
            "supplies",
            item_label=supply_name,
            robot_name=robot_name,
            rng=generator,
        )
        event = {
            "id": _event_id(generator),
            "event_type": "salvage",
            "title": f"Scavenge: {supply_name}",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": f"Added 1x {supply_name} to explorer inventory.",
            "resolved": True,
            "inventory_index": inv_idx,
            "choices": [],
        }
    elif outcome == "ambush":
        enc = _roll_fallback_creature_encounter(data, terrain, generator)
        enc = balance_expedition_encounter(data, working_char, terrain, enc, generator)
        creature = enc["creature"]
        gm_balance = enc.get("gm_balance") or {}
        count = int((enc.get("encounter_roll") or {}).get("count") or 1)
        total_hp = int((enc.get("encounter_roll") or {}).get("total_hp") or 0)
        flavor_line = narrate_scavenge(
            explorer_name,
            terrain,
            "ambush",
            robot_name=robot_name,
            rng=generator,
        )
        gm_note = (
            f" · GM Balanced for {gm_balance.get('tier_label', 'Solo')} ({total_hp} HP total)"
            if gm_balance
            else ""
        )
        event = {
            "id": _event_id(generator),
            "event_type": "encounter",
            "title": f"Scavenge Ambush: {creature['name']}",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": f"{flavor_line} {count}x {creature['name']} lunges from cover!",
            "mechanics_line": f"Ambush during salvage: {count}x {creature['name']}{gm_note}.",
            "resolved": False,
            "creature_slug": creature["slug"],
            "creature_name": creature["name"],
            "creature_image": creature.get("image") or creature.get("image_url"),
            "encounter_roll": enc.get("encounter_roll"),
            "gm_balance": gm_balance,
            "target_name": creature["name"],
            "choices": [
                {"id": "fight_arena", "label": "Fight in Combat Arena", "style": "danger"},
                {"id": "evade", "label": "Evade Ambush (DX Roll)", "style": "secondary"},
            ],
        }
    elif outcome == "hazard":
        base_flavor = narrate_scavenge(
            explorer_name,
            terrain,
            "hazard",
            robot_name=robot_name,
            rng=generator,
        )
        if terrain in ("radioactive_zones", "ruins"):
            intensity = generator.randint(5, 10)
            rad_res, working_char = apply_radiation_exposure(
                data,
                working_char,
                intensity=intensity,
                source="Scavenge Fallout Leak",
                rng=generator,
            )
            event = {
                "id": _event_id(generator),
                "event_type": "radiation",
                "title": f"Scavenge Hazard: Radiation (Intensity {intensity})",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": base_flavor,
                "mechanics_line": str(rad_res["summary"]),
                "resolved": False,
                "radiation_result": rad_res,
                "choices": [{"id": "dismiss", "label": "Step Back from Leak", "style": "secondary"}],
            }
        else:
            intensity = generator.randint(4, 9)
            poison_res, working_char = apply_poison_exposure(
                data,
                working_char,
                intensity=intensity,
                source="Ruptured Chemical Canister",
                rng=generator,
            )
            added_hazard = poison_res.get("hazard_added")
            hazard_choices: list[dict[str, str]] = []
            if isinstance(added_hazard, dict):
                hazard_choices.append(
                    {
                        "id": "use_antidote",
                        "label": f"Administer Antidote (Intensity {intensity})",
                        "style": "primary",
                    }
                )
                if _has_inventory_item(working_char, "Cur-In Dose"):
                    hazard_choices.append(
                        {
                            "id": "use_cur_in",
                            "label": "Inject Cur-In Dose (Full Cure)",
                            "style": "primary",
                        }
                    )
            hazard_choices.append(
                {"id": "dismiss", "label": "Continue Expedition", "style": "secondary"}
            )
            event = {
                "id": _event_id(generator),
                "event_type": "poison",
                "title": f"Scavenge Hazard: Toxic Leak (Intensity {intensity})",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": base_flavor,
                "mechanics_line": str(poison_res["summary"]),
                "resolved": False,
                "poison_result": poison_res,
                "hazard_id": added_hazard.get("id") if isinstance(added_hazard, dict) else None,
                "poison_intensity": intensity,
                "choices": hazard_choices,
            }
    else:
        flavor_line = narrate_scavenge(
            explorer_name,
            terrain,
            "nothing",
            robot_name=robot_name,
            rng=generator,
        )
        event = {
            "id": _event_id(generator),
            "event_type": "salvage",
            "title": "Scavenge: Picked Clean",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": f"Searched {hex_coord} ({terrain_lbl}) — nothing usable recovered.",
            "resolved": True,
            "choices": [],
        }

    expedition["pending_event"] = copy.deepcopy(event)
    updated_journal = append_journal_entry(
        working_char,
        day=day,
        watch=watch,
        hex_coord=hex_coord,
        terrain=terrain,
        event_type=str(event["event_type"]),
        title=str(event["title"]),
        flavor=str(event["flavor_line"]),
        mechanics=str(event["mechanics_line"]),
    )
    updated_character = working_char.model_copy(
        deep=True,
        update={
            "expedition_state": expedition,
            "campaign_journal": updated_journal,
        },
    )
    return (
        {
            "expedition": expedition,
            "event": event,
            "manifested_mutations": manifested_mutations,
        },
        updated_character,
    )


def camp_and_rest(
    data: GameData,
    character: CharacterSheet,
    *,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Make camp until Dawn of the next day, advancing survival timers and recovering HP."""
    if not isinstance(character.expedition_state, dict):
        raise ValueError("Character does not have an active expedition. Start one first.")
    if is_explorer_fallen(character):
        raise ValueError(
            "Explorer is fallen (0 HP or fatal affliction). "
            "Stabilize in the Medical Bay or End Expedition first."
        )

    generator = _resolve_rng(rng)
    expedition = copy.deepcopy(character.expedition_state)
    blocking = has_blocking_encounter(expedition)
    if blocking is not None:
        title = str(blocking.get("title") or "the active encounter")
        raise ValueError(
            f"Resolve {title} (Fight, Parley, or Evade) before making camp."
        )
    cur_q = int(expedition.get("current_q", 0))
    cur_r = int(expedition.get("current_r", 0))
    current_hex = _find_hex(expedition, cur_q, cur_r)
    if current_hex is None:
        raise ValueError(f"Current hex ({cur_q}, {cur_r}) not found in expedition state.")

    working_char = character.model_copy(deep=True)
    explorer_name = working_char.name or "Explorer"
    robot, robot_name, _has_sensor, has_med_patch = _get_companion_info(working_char)

    day = int(expedition.get("day", 1)) + 1
    watch = 1
    watch_label = WATCH_LABELS[watch]
    expedition["day"] = day
    expedition["watch"] = watch
    expedition["watch_label"] = watch_label

    tick_res, working_char = tick_survival_day(data, working_char, days=1, rng=generator)
    manifested_mutations = list(tick_res.get("manifested_mutations") or [])
    expired_poisons = list(tick_res.get("expired_poisons") or [])

    terrain = str(current_hex.get("terrain") or "clear")
    terrain_lbl = _terrain_label(terrain)
    hex_coord = format_hex_coord(cur_q, cur_r)
    safe_haven = current_hex.get("poi") == "settlement"

    if is_explorer_fallen(working_char):
        healed_hp = 0
        ambushed = False
        new_hp = working_char.current_hp
        flavor_line = (
            f"Before dawn breaks over {terrain_lbl}, the untreated toxin coursing through "
            f"{explorer_name}'s veins takes fatal hold. Camp rest cannot overcome the poison."
        )
        mechanics_line = (
            f"Untreated lethal poison expired overnight on Day {day} ({watch_label}); "
            f"{explorer_name} collapsed to {new_hp}/{working_char.max_hp} HP (0 HP camp healing applied)."
        )
        event: dict[str, Any] = {
            "id": _event_id(generator),
            "event_type": "poison",
            "title": "Fatal Toxin Expired Overnight",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": mechanics_line,
            "resolved": True,
            "expired_poisons": expired_poisons,
            "choices": [],
        }
    else:
        heal_dice = 2 if (safe_haven or has_med_patch) else 1
        heal_roll = roll_dice(heal_dice, 6, rng=generator)
        old_hp = working_char.current_hp
        new_hp = (
            min(working_char.max_hp, old_hp + heal_roll)
            if old_hp < working_char.max_hp
            else old_hp
        )
        healed_hp = max(0, new_hp - old_hp)
        working_char = working_char.model_copy(update={"current_hp": new_hp})

        ambush_chance = 0.0 if safe_haven else (0.10 if robot is not None else 0.25)
        ambushed = generator.random() < ambush_chance

        flavor_line = narrate_camp_rest(
            explorer_name,
            terrain,
            healed_hp,
            robot_name=robot_name,
            safe_haven=safe_haven,
            ambushed=ambushed,
            rng=generator,
        )

        if ambushed:
            enc = _roll_fallback_creature_encounter(data, terrain, generator)
            enc = balance_expedition_encounter(data, working_char, terrain, enc, generator)
            creature = enc["creature"]
            gm_balance = enc.get("gm_balance") or {}
            count = int((enc.get("encounter_roll") or {}).get("count") or 1)
            total_hp = int((enc.get("encounter_roll") or {}).get("total_hp") or 0)
            gm_note = (
                f" · GM Balanced for {gm_balance.get('tier_label', 'Solo')} ({total_hp} HP total)"
                if gm_balance
                else ""
            )
            mechanics_line = (
                f"Night ambush on Day {day} ({watch_label})! {count}x {creature['name']} attacks camp "
                f"(Recovered {healed_hp} HP before alarm; now {new_hp}/{working_char.max_hp} HP){gm_note}."
            )
            event = {
                "id": _event_id(generator),
                "event_type": "ambush",
                "title": f"Night Ambush: {creature['name']}",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": f"{flavor_line} {count}x {creature['name']} bursts into camp!",
                "mechanics_line": mechanics_line,
                "resolved": False,
                "creature_slug": creature["slug"],
                "creature_name": creature["name"],
                "creature_image": creature.get("image") or creature.get("image_url"),
                "encounter_roll": enc.get("encounter_roll"),
                "gm_balance": gm_balance,
                "target_name": creature["name"],
                "choices": [
                    {"id": "fight_arena", "label": "Fight in Combat Arena", "style": "danger"},
                    {"id": "evade", "label": "Evade into Darkness (DX Roll)", "style": "secondary"},
                ],
            }
        else:
            heal_source = (
                "Safe Haven (2d6)"
                if safe_haven
                else (
                    f"{robot_name} Medical Patch (2d6)"
                    if has_med_patch and robot_name
                    else "Wild Camp (1d6)"
                )
            )
            mechanics_line = (
                f"Rested until Day {day} Dawn ({heal_source}: rolled {heal_roll}, "
                f"restored {healed_hp} HP -> {new_hp}/{working_char.max_hp} HP)."
            )
            event = {
                "id": _event_id(generator),
                "event_type": "camp",
                "title": "Safe Haven Rest" if safe_haven else f"Camp Rest ({terrain_lbl})",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": mechanics_line,
                "resolved": True,
                "choices": [],
            }

    if manifested_mutations:
        mut_names = ", ".join(str(m.get("name", "")) for m in manifested_mutations)
        event["mechanics_line"] = f"{event['mechanics_line']} Manifested: {mut_names}!"

    expedition["pending_event"] = copy.deepcopy(event)
    updated_journal = append_journal_entry(
        working_char,
        day=day,
        watch=watch,
        hex_coord=hex_coord,
        terrain=terrain,
        event_type=str(event["event_type"]),
        title=str(event["title"]),
        flavor=str(event["flavor_line"]),
        mechanics=str(event["mechanics_line"]),
    )
    if manifested_mutations:
        for mut in manifested_mutations:
            mut_flavor = narrate_mutation_manifest(
                explorer_name,
                str(mut.get("name") or "Unknown Mutation"),
                str(mut.get("category") or "physical"),
                is_defect=bool(mut.get("is_defect", False)),
                rng=generator,
            )
            updated_journal = append_journal_entry(
                working_char.model_copy(update={"campaign_journal": updated_journal}),
                day=day,
                watch=watch,
                hex_coord=hex_coord,
                terrain=terrain,
                event_type="mutation",
                title=f"Mutation Manifested: {mut.get('name', 'Mutation')}",
                flavor=mut_flavor,
                mechanics=f"New {mut.get('category', 'physical')} mutation permanently manifested.",
            )

    updated_character = working_char.model_copy(
        deep=True,
        update={
            "expedition_state": expedition,
            "campaign_journal": updated_journal,
        },
    )
    return (
        {
            "expedition": expedition,
            "event": event,
            "healed_hp": healed_hp,
            "manifested_mutations": manifested_mutations,
            "ambushed": ambushed,
        },
        updated_character,
    )


def resolve_expedition_choice(
    data: GameData,
    character: CharacterSheet,
    choice_id: str,
    *,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Resolve an interactive expedition event choice cleanly without ever soft-locking."""
    if not isinstance(character.expedition_state, dict):
        raise ValueError("Character does not have an active expedition. Start one first.")

    cleaned_choice = (choice_id or "").strip().lower()
    if cleaned_choice not in _VALID_CHOICE_IDS:
        raise ValueError(
            f"Unsupported choice_id {choice_id!r}. "
            f"Valid choices: {', '.join(sorted(_VALID_CHOICE_IDS))}."
        )

    generator = _resolve_rng(rng)
    expedition = copy.deepcopy(character.expedition_state)
    cur_q = int(expedition.get("current_q", 0))
    cur_r = int(expedition.get("current_r", 0))
    current_hex = _find_hex(expedition, cur_q, cur_r)
    if current_hex is None:
        raise ValueError(f"Current hex ({cur_q}, {cur_r}) not found in expedition state.")

    working_char = character.model_copy(deep=True)
    explorer_name = working_char.name or "Explorer"
    _robot, robot_name, _has_sensor, _has_med_patch = _get_companion_info(working_char)

    day = int(expedition.get("day", 1))
    watch = int(expedition.get("watch", 1))
    watch_label = WATCH_LABELS.get(watch, "Morning")
    terrain = str(current_hex.get("terrain") or "clear")
    terrain_lbl = _terrain_label(terrain)
    hex_coord = format_hex_coord(cur_q, cur_r)
    sector_name = str(expedition.get("sector_name") or "the Gamma Sector")
    pending = copy.deepcopy(expedition.get("pending_event") or {})
    if cleaned_choice != "dismiss" and bool(pending.get("resolved")):
        raise ValueError("This expedition event has already been resolved.")
    if cleaned_choice != "dismiss" and "choices" in pending:
        raw_choices = pending.get("choices")
        if isinstance(raw_choices, list):
            if len(raw_choices) == 0:
                raise ValueError("This expedition event has already been resolved.")
            allowed_choice_ids = {
                str(c.get("id") or "").strip().lower()
                for c in raw_choices
                if isinstance(c, dict) and c.get("id")
            }
            if cleaned_choice not in allowed_choice_ids:
                raise ValueError(
                    f"Choice '{cleaned_choice}' is not available for this expedition event."
                )

    target_name = str(
        pending.get("target_name")
        or pending.get("creature_name")
        or (pending.get("alliance") or {}).get("name")
        or "the wasteland encounter"
    )

    xp_awarded = 0
    domars_delta = 0
    outcome = cleaned_choice
    resolved_event: dict[str, Any]

    if cleaned_choice == "breach_vault":
        if current_hex.get("cleared") or expedition.get("objective_completed"):
            raise ValueError("This Ancient Vault has already been breached.")
        xp_res, working_char = award_experience(
            working_char,
            500,
            reason=f"Breached Ancient Vault in {sector_name}",
        )
        xp_awarded = int(xp_res["xp_awarded"])

        salvage = roll_salvage(rng=generator, data=data)
        if not salvage.get("matched_item"):
            random_art = roll_random_artifact(data, rng=generator)
            salvage = {
                "roll": None,
                "description": str(random_art["item"]["name"]),
                "matched_item": random_art["item"],
                "condition": random_art["condition"],
                "mystery_image_url": random_art["mystery_image_url"],
            }

        updated_inv, inv_idx, relic_name = _store_salvage_in_inventory(
            working_char.inventory,
            salvage,
            source_label="Ancient Vault Relic",
        )
        working_char = working_char.model_copy(update={"inventory": updated_inv})
        current_hex["cleared"] = True
        current_hex["scavenged"] = True
        expedition["objective_completed"] = True

        flavor_line = narrate_vault_objective(
            explorer_name,
            sector_name,
            robot_name=robot_name,
            rng=generator,
        )
        cond_label = str(salvage["condition"]["condition"])
        mechanics_line = (
            f"Ancient Vault breached! Awarded +{xp_awarded} XP and recovered {relic_name} "
            f"(Condition: {cond_label})."
        )
        outcome = "vault_breached"
        resolved_event = {
            "id": _event_id(generator),
            "event_type": "vault_objective",
            "title": "Ancient Vault Breached!",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": mechanics_line,
            "resolved": True,
            "salvage": salvage,
            "inventory_index": inv_idx,
            "relic_name": relic_name,
            "matched_item": salvage.get("matched_item"),
            "choices": [
                {
                    "id": "examine_lab",
                    "label": "Examine Vault Relic in Artifact Lab",
                    "style": "primary",
                },
                {
                    "id": "dismiss",
                    "label": "Continue Exploring Sector",
                    "style": "secondary",
                },
            ],
        }
    elif cleaned_choice == "use_rejuv_bay":
        if current_hex.get("cleared") and bool(pending.get("resolved")):
            raise ValueError("This Ancient Medical Bunker has already been resolved.")
        med_res, working_char = apply_advanced_medical_device(
            data,
            working_char,
            "rejuv_chamber",
            rng=generator,
        )
        current_hex["cleared"] = True
        flavor_line = narrate_advanced_medical(
            explorer_name,
            "rejuv_chamber",
            healed_hp=int(med_res.get("hp_restored") or 0),
            cured_count=len(med_res.get("hazards_cleared") or []),
            rng=generator,
        )
        outcome = "rejuv_complete"
        resolved_event = {
            "id": _event_id(generator),
            "event_type": "medical_bunker",
            "title": "Rejuv-Chamber Cycle Complete",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": str(med_res["summary"]),
            "resolved": True,
            "choices": [],
        }
    elif cleaned_choice == "scavenge_bunker":
        if current_hex.get("cleared") and bool(pending.get("resolved")):
            raise ValueError("This Ancient Medical Bunker has already been resolved.")
        supply_name, supply_notes = generator.choice(
            (
                ("Cur-In Dose", "Pre-Cataclysm universal poison cure scavenged from medical bunker."),
                ("Anti-Radiation Serum", "Pre-Cataclysm radiation chelator scavenged from medical bunker."),
            )
        )
        domars_delta = generator.randint(10, 25)
        updated_inv, inv_idx = _stack_inventory_item(
            working_char.inventory,
            supply_name,
            notes=supply_notes,
            quantity=1,
        )
        working_char = working_char.model_copy(
            update={
                "inventory": updated_inv,
                "domars": working_char.domars + domars_delta,
            }
        )
        current_hex["cleared"] = True
        current_hex["scavenged"] = True
        flavor_line = narrate_scavenge(
            explorer_name,
            terrain,
            "supplies",
            item_label=supply_name,
            robot_name=robot_name,
            rng=generator,
        )
        outcome = "bunker_scavenged"
        resolved_event = {
            "id": _event_id(generator),
            "event_type": "medical_bunker",
            "title": f"Medical Bunker Salvage: {supply_name}",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": f"Recovered 1x {supply_name} and {domars_delta} domars of clinic gear.",
            "resolved": True,
            "inventory_index": inv_idx,
            "choices": [],
        }
    elif cleaned_choice == "accept_aid":
        if current_hex.get("cleared") and bool(pending.get("resolved")):
            raise ValueError("This alliance encounter has already been resolved.")
        heal_roll = roll_dice(2, 6, rng=generator)
        old_hp = working_char.current_hp
        new_hp = min(working_char.max_hp, old_hp + heal_roll) if old_hp < working_char.max_hp else old_hp
        healed_hp = max(0, new_hp - old_hp)
        alliance_info = pending.get("alliance") if isinstance(pending.get("alliance"), dict) else {}
        alliance_name = str(alliance_info.get("name") or target_name)
        is_healers = "healer" in alliance_name.lower()

        hazards = copy.deepcopy(working_char.active_hazards)
        cleared_poison = 0
        if is_healers:
            kept: list[dict[str, Any]] = []
            for h in hazards:
                if h.get("kind") in POISON_HAZARD_KINDS:
                    cleared_poison += 1
                else:
                    kept.append(h)
            hazards = kept

        working_char = working_char.model_copy(
            update={"current_hp": new_hp, "active_hazards": hazards}
        )
        current_hex["cleared"] = True
        poison_note = (
            f" and purged {cleared_poison} poison affliction(s)"
            if cleared_poison > 0
            else ""
        )
        flavor_line = (
            f"Medics and envoys of {alliance_name} tend {explorer_name}'s wounds beside the camp fire, "
            f"sharing clean water and trail salves."
        )
        mechanics_line = (
            f"Alliance aid rolled 2d6={heal_roll}, restoring {healed_hp} HP "
            f"({new_hp}/{working_char.max_hp} HP){poison_note}."
        )
        outcome = "aid_accepted"
        resolved_event = {
            "id": _event_id(generator),
            "event_type": "alliance",
            "title": f"Aid Received from {alliance_name}",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": mechanics_line,
            "resolved": True,
            "choices": [],
        }
    elif cleaned_choice == "trade_domars":
        if current_hex.get("cleared") and bool(pending.get("resolved")):
            raise ValueError("This trade encounter has already been resolved.")
        has_parley_bonus = bool(pending.get("parley_bonus"))
        domars_delta = (
            generator.randint(30, 70) if has_parley_bonus else generator.randint(15, 40)
        )
        working_char = working_char.model_copy(update={"domars": working_char.domars + domars_delta})
        current_hex["cleared"] = True
        rate_note = "at a favorable post-parley rate" if has_parley_bonus else ""
        flavor_line = (
            f"{explorer_name} swaps route bearings and salvaged fittings with {target_name}"
            f"{' ' + rate_note if rate_note else ''}, pocketing {domars_delta} stamped domars."
        )
        rate_tag = " (Favorable Parley Rate)" if has_parley_bonus else ""
        mechanics_line = (
            f"Wasteland trade completed{rate_tag}: +{domars_delta} domars "
            f"(Total: {working_char.domars})."
        )
        outcome = "traded"
        resolved_event = {
            "id": _event_id(generator),
            "event_type": "alliance",
            "title": f"Salvage Trade (+{domars_delta} Domars){rate_tag}",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": mechanics_line,
            "resolved": True,
            "choices": [],
        }
    elif cleaned_choice == "slip_away":
        flavor_line = narrate_parley_or_evade(
            explorer_name,
            "evade",
            target_name,
            True,
            rng=generator,
        )
        outcome = "slipped_away"
        resolved_event = {
            "id": _event_id(generator),
            "event_type": "alliance",
            "title": f"Slipped Past {target_name}",
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": flavor_line,
            "mechanics_line": f"{explorer_name} quietly disengaged without incident.",
            "resolved": True,
            "choices": [],
        }
    elif cleaned_choice in ("parley", "parley_alliance"):
        reaction = roll_reaction(
            data,
            charisma=_clamp_attr(working_char.attributes.charisma),
            pc_type=working_char.character_type.value,
            npc_type="Humanoid",
            rng=generator,
        )
        succeeded = int(reaction.get("clamped_roll", 7)) >= 7
        flavor_line = narrate_parley_or_evade(
            explorer_name,
            "parley",
            target_name,
            succeeded,
            rng=generator,
        )
        if succeeded:
            xp_res, working_char = award_experience(
                working_char,
                50,
                reason=f"Peaceful parley with {target_name}",
            )
            xp_awarded = int(xp_res["xp_awarded"])
            outcome = "parley_success"
            is_alliance_parley = (
                cleaned_choice == "parley_alliance"
                or str(pending.get("event_type") or "").strip().lower() == "alliance"
            )
            if is_alliance_parley:
                alliance_info = (
                    pending.get("alliance") if isinstance(pending.get("alliance"), dict) else {}
                )
                alliance_name = str(alliance_info.get("name") or target_name)
                is_healers = "healer" in alliance_name.lower()
                aid_label = (
                    "Accept Healers Aid (2d6 HP & Cure Poison)"
                    if is_healers
                    else "Accept Alliance Aid (2d6 HP)"
                )
                resolved_event = {
                    **pending,
                    "id": _event_id(generator),
                    "event_type": "alliance",
                    "title": f"Parley Succeeded: {alliance_name}",
                    "terrain": terrain,
                    "terrain_label": terrain_lbl,
                    "hex_coord": hex_coord,
                    "day": day,
                    "watch": watch,
                    "watch_label": watch_label,
                    "flavor_line": (
                        f"{flavor_line} Impressed by your diplomacy, {alliance_name} opens "
                        "favorable barter terms and offers camp aid."
                    ),
                    "mechanics_line": (
                        f"CH Reaction 2d6={reaction['raw_roll']} ({reaction['total_modifier']:+d}) -> "
                        f"{reaction['reaction']}. Earned +{xp_awarded} XP and unlocked Favorable Trade (+30-70 Domars) & Aid!"
                    ),
                    "parley_bonus": True,
                    "resolved": False,
                    "choices": [
                        {
                            "id": "trade_domars",
                            "label": "Trade Salvage · Favorable Rate (+30-70 Domars)",
                            "style": "primary",
                        },
                        {"id": "accept_aid", "label": aid_label, "style": "secondary"},
                        {"id": "slip_away", "label": "Part Ways Peacefully", "style": "secondary"},
                    ],
                }
            else:
                if current_hex.get("poi") == "alliance_outpost":
                    current_hex["cleared"] = True
                resolved_event = {
                    "id": _event_id(generator),
                    "event_type": str(pending.get("event_type") or "encounter"),
                    "title": f"Parley Succeeded: {target_name}",
                    "terrain": terrain,
                    "terrain_label": terrain_lbl,
                    "hex_coord": hex_coord,
                    "day": day,
                    "watch": watch,
                    "watch_label": watch_label,
                    "flavor_line": flavor_line,
                    "mechanics_line": (
                        f"CH Reaction 2d6={reaction['raw_roll']} ({reaction['total_modifier']:+d}) -> "
                        f"{reaction['reaction']}. Peaceful resolution (+{xp_awarded} XP)."
                    ),
                    "resolved": True,
                    "choices": [],
                }
        else:
            outcome = "parley_failed"
            fail_choices: list[dict[str, str]] = []
            if pending.get("creature_slug"):
                fail_choices.append(
                    {"id": "fight_arena", "label": "Fight in Combat Arena", "style": "danger"}
                )
            fail_choices.append(
                {"id": "evade", "label": "Attempt Escape (DX Roll)", "style": "secondary"}
            )
            resolved_event = {
                **pending,
                "id": _event_id(generator),
                "title": f"Parley Failed: {target_name}",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": (
                    f"CH Reaction 2d6={reaction['raw_roll']} ({reaction['total_modifier']:+d}) -> "
                    f"{reaction['reaction']}. {target_name} presses the threat — fight or attempt escape!"
                ),
                "resolved": False,
                "choices": fail_choices,
            }
    elif cleaned_choice == "evade":
        dx_mod = int(working_char.modifiers.dx_to_hit_mod)
        raw_roll = roll_dice(2, 6, rng=generator)
        total = raw_roll + dx_mod
        succeeded = total >= 7
        flavor_line = narrate_parley_or_evade(
            explorer_name,
            "evade",
            target_name,
            succeeded,
            rng=generator,
        )
        if succeeded:
            xp_res, working_char = award_experience(
                working_char,
                25,
                reason=f"Evaded {target_name}",
            )
            xp_awarded = int(xp_res["xp_awarded"])
            outcome = "evade_success"
            resolved_event = {
                "id": _event_id(generator),
                "event_type": str(pending.get("event_type") or "encounter"),
                "title": f"Evaded {target_name}",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": (
                    f"DX Evasion 2d6={raw_roll} ({dx_mod:+d}) = {total} >= 7. Escaped cleanly (+{xp_awarded} XP)."
                ),
                "resolved": True,
                "choices": [],
            }
        else:
            outcome = "evade_failed"
            if pending.get("creature_slug"):
                resolved_event = {
                    **pending,
                    "id": _event_id(generator),
                    "title": f"Escape Blocked: {target_name}",
                    "terrain": terrain,
                    "terrain_label": terrain_lbl,
                    "hex_coord": hex_coord,
                    "day": day,
                    "watch": watch,
                    "watch_label": watch_label,
                    "flavor_line": flavor_line,
                    "mechanics_line": (
                        f"DX Evasion 2d6={raw_roll} ({dx_mod:+d}) = {total} < 7. "
                        f"{target_name} cuts off your retreat — you must Fight in Combat Arena!"
                    ),
                    "resolved": False,
                    "choices": [
                        {"id": "fight_arena", "label": "Fight in Combat Arena", "style": "danger"}
                    ],
                }
            else:
                # Non-creature encounter (robot/tribesmen) without Combat Arena statblock:
                # explorer scrambles away under parting fire (1d6 damage) so failure has stakes.
                graze_dmg = roll_dice(1, 6, rng=generator)
                new_hp = max(0, working_char.current_hp - graze_dmg)
                working_char = working_char.model_copy(update={"current_hp": new_hp})
                resolved_event = {
                    **pending,
                    "id": _event_id(generator),
                    "title": f"Rough Escape: {target_name}",
                    "terrain": terrain,
                    "terrain_label": terrain_lbl,
                    "hex_coord": hex_coord,
                    "day": day,
                    "watch": watch,
                    "watch_label": watch_label,
                    "flavor_line": (
                        f"{flavor_line} Taking a glancing hit while scrambling for cover, "
                        f"{explorer_name} finally breaks free."
                    ),
                    "mechanics_line": (
                        f"DX Evasion 2d6={raw_roll} ({dx_mod:+d}) = {total} < 7. "
                        f"Took {graze_dmg} HP parting damage while breaking away (HP {new_hp}/{working_char.max_hp})."
                    ),
                    "resolved": True,
                    "choices": [],
                }
    elif cleaned_choice == "stage_override":
        clearance = (
            pending.get("clearance")
            if isinstance(pending.get("clearance"), dict)
            else evaluate_robot_clearance(working_char, 2)
        )
        if clearance.get("can_stand_down") or clearance.get("status") == "authorized":
            succeeded = True
            roll_detail = f"Stage {clearance.get('explorer_stage_id')} I.D. command authority accepted"
        else:
            ch_mod = int(working_char.modifiers.ch_reaction_mod)
            psh_bonus = 2 if clearance.get("is_psh") else 0
            raw_roll = roll_dice(2, 6, rng=generator)
            total = raw_roll + ch_mod + psh_bonus
            succeeded = total >= 8
            roll_detail = f"Override roll 2d6={raw_roll} ({ch_mod + psh_bonus:+d}) = {total} vs 8"

        flavor_line = narrate_parley_or_evade(
            explorer_name,
            "stage_override",
            target_name,
            succeeded,
            rng=generator,
        )
        if succeeded:
            xp_res, working_char = award_experience(
                working_char,
                100,
                reason=f"Stage override on {target_name}",
            )
            xp_awarded = int(xp_res["xp_awarded"])
            outcome = "stage_override_success"
            resolved_event = {
                "id": _event_id(generator),
                "event_type": "robot",
                "title": f"Stage Override Accepted: {target_name}",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": f"{roll_detail}. Unit stands down (+{xp_awarded} XP).",
                "resolved": True,
                "choices": [],
            }
        else:
            outcome = "stage_override_failed"
            resolved_event = {
                **pending,
                "id": _event_id(generator),
                "title": f"Stage Override Rejected: {target_name}",
                "terrain": terrain,
                "terrain_label": terrain_lbl,
                "hex_coord": hex_coord,
                "day": day,
                "watch": watch,
                "watch_label": watch_label,
                "flavor_line": flavor_line,
                "mechanics_line": f"{roll_detail}. Security unit remains on alert — evade sensors!",
                "resolved": False,
                "choices": [
                    {"id": "evade", "label": "Evade Sensors (DX Roll)", "style": "secondary"},
                ],
            }
    else:
        # "dismiss"
        if has_blocking_encounter(expedition) is not None:
            raise ValueError(
                "Cannot dismiss an active encounter — resolve it via Fight, Parley, or Attempt Escape."
            )
        outcome = "dismissed"
        resolved_event = {
            **pending,
            "id": pending.get("id") or _event_id(generator),
            "title": str(pending.get("title") or f"Holding Position ({terrain_lbl})"),
            "terrain": terrain,
            "terrain_label": terrain_lbl,
            "hex_coord": hex_coord,
            "day": day,
            "watch": watch,
            "watch_label": watch_label,
            "flavor_line": str(
                pending.get("flavor_line")
                or f"{explorer_name} steadies pack and prepares for the next leg across {terrain_lbl}."
            ),
            "mechanics_line": str(pending.get("mechanics_line") or "Ready for next expedition move."),
            "resolved": True,
            "choices": [],
        }

    expedition["pending_event"] = copy.deepcopy(resolved_event)
    updated_journal = working_char.campaign_journal
    if cleaned_choice != "dismiss":
        updated_journal = append_journal_entry(
            working_char,
            day=day,
            watch=watch,
            hex_coord=hex_coord,
            terrain=terrain,
            event_type=str(resolved_event.get("event_type") or "expedition"),
            title=str(resolved_event.get("title") or "Expedition Action"),
            flavor=str(resolved_event.get("flavor_line") or ""),
            mechanics=str(resolved_event.get("mechanics_line") or ""),
        )

    updated_character = working_char.model_copy(
        deep=True,
        update={
            "expedition_state": expedition,
            "campaign_journal": updated_journal,
        },
    )
    return (
        {
            "expedition": expedition,
            "event": resolved_event,
            "outcome": outcome,
            "xp_awarded": xp_awarded,
            "domars_delta": domars_delta,
            "experience_status": get_experience_status(updated_character),
        },
        updated_character,
    )


def end_expedition(
    character: CharacterSheet,
    *,
    reason: str | None = None,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Exit the active sector map while preserving all character development, gear, and journal."""
    if not isinstance(character.expedition_state, dict):
        raise ValueError("Character does not have an active expedition to end.")

    generator = _resolve_rng(rng)
    expedition = character.expedition_state
    sector_name = str(expedition.get("sector_name") or "the Gamma Sector")
    day = max(1, int(expedition.get("day", 1)))
    watch = max(1, min(6, int(expedition.get("watch", 1))))
    steps_taken = max(0, int(expedition.get("steps_taken", 0)))
    objective_completed = bool(expedition.get("objective_completed", False))
    cur_q = int(expedition.get("current_q", 0))
    cur_r = int(expedition.get("current_r", 0))
    cur_hex = _find_hex(expedition, cur_q, cur_r)
    terrain = str((cur_hex or {}).get("terrain") or "clear")
    hex_coord = format_hex_coord(cur_q, cur_r)

    explorer_name = character.name or "Explorer"
    _robot, robot_name, _has_sensor, _has_med_patch = _get_companion_info(character)
    flavor_line = narrate_expedition_end(
        explorer_name,
        sector_name,
        objective_completed=objective_completed,
        days_elapsed=day,
        robot_name=robot_name,
        rng=generator,
    )
    status_label = "Vault objective breached" if objective_completed else "Returned safely to Haven Outpost"
    reason_suffix = f" ({reason.strip()})" if (reason or "").strip() else ""
    summary = (
        f"Expedition ended in {sector_name} after {day} day(s) and {steps_taken} step(s): "
        f"{status_label}{reason_suffix}. All XP, inventory, mutations, companion robot, and journal entries preserved."
    )
    title = (
        f"Expedition Completed: {sector_name}"
        if objective_completed
        else f"Returned from {sector_name}"
    )

    updated_journal = append_journal_entry(
        character,
        day=day,
        watch=watch,
        hex_coord=hex_coord,
        terrain=terrain,
        event_type="expedition_end",
        title=title,
        flavor=flavor_line,
        mechanics=summary,
    )
    updated_character = character.model_copy(
        deep=True,
        update={
            "expedition_state": None,
            "campaign_journal": updated_journal,
        },
    )
    return (
        {
            "ended": True,
            "sector_name": sector_name,
            "days_elapsed": day,
            "steps_taken": steps_taken,
            "objective_completed": objective_completed,
            "flavor_line": flavor_line,
            "summary": summary,
            "experience_status": get_experience_status(updated_character),
        },
        updated_character,
    )


def record_expedition_combat_return(
    character: CharacterSheet,
    *,
    outcome: str,
    creature_name: str = "wasteland foe",
    xp_awarded: int = 0,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Resolve an expedition-wrapped Combat Arena outcome and sync map state cleanly."""
    normalized = (outcome or "").strip().lower()
    if normalized not in ("victory", "fled", "defeat"):
        raise ValueError(f"Unsupported combat return outcome {outcome!r}; expected victory, fled, or defeat.")

    if not isinstance(character.expedition_state, dict):
        return (
            {
                "outcome": normalized,
                "expedition_ended": False,
                "expedition": None,
                "flavor_line": "",
                "summary": "No active expedition to update.",
                "experience_status": get_experience_status(character),
            },
            character.model_copy(deep=True),
        )

    generator = _resolve_rng(rng)
    expedition = copy.deepcopy(character.expedition_state)
    sector_name = str(expedition.get("sector_name") or "the Gamma Sector")
    day = max(1, int(expedition.get("day", 1)))
    watch = max(1, min(6, int(expedition.get("watch", 1))))
    watch_label = WATCH_LABELS.get(watch, "Morning")
    cur_q = int(expedition.get("current_q", 0))
    cur_r = int(expedition.get("current_r", 0))
    cur_hex = _find_hex(expedition, cur_q, cur_r)
    terrain = str((cur_hex or {}).get("terrain") or "clear")
    terrain_lbl = _terrain_label(terrain)
    hex_coord = format_hex_coord(cur_q, cur_r)
    explorer_name = character.name or "Explorer"
    foe = (creature_name or "").strip() or "wasteland foe"

    if normalized == "defeat":
        flavor_line = (
            f"{explorer_name} fell in combat against {foe} in {sector_name} and was dragged back "
            "to Haven Outpost for emergency stabilization."
        )
        summary = (
            f"Defeated by {foe} in {sector_name}. Expedition ended; all saved gear, XP, and wounds preserved."
        )
        updated_journal = append_journal_entry(
            character,
            day=day,
            watch=watch,
            hex_coord=hex_coord,
            terrain=terrain,
            event_type="expedition_end",
            title=f"Fallen in Combat: {foe}",
            flavor=flavor_line,
            mechanics=summary,
        )
        updated_character = character.model_copy(
            deep=True,
            update={
                "expedition_state": None,
                "campaign_journal": updated_journal,
            },
        )
        return (
            {
                "outcome": "defeat",
                "expedition_ended": True,
                "expedition": None,
                "flavor_line": flavor_line,
                "summary": summary,
                "experience_status": get_experience_status(updated_character),
            },
            updated_character,
        )

    if normalized == "victory":
        xp_part = f" (+{int(xp_awarded)} XP)" if int(xp_awarded or 0) > 0 else ""
        title = f"Combat Victory: {foe}"
        flavor_line = (
            f"Dust settles over {terrain_lbl} as {explorer_name} stands victorious over {foe}, "
            "securing the trail ahead."
        )
        summary = f"Defeated {foe} in the Combat Arena{xp_part}. Sector trail cleared."
    else:
        title = f"Fled from {foe}"
        flavor_line = narrate_parley_or_evade(explorer_name, "evade", foe, True, rng=generator)
        summary = (
            f"Disengaged from {foe} and retreated back onto the {sector_name} chart "
            f"(HP {character.current_hp}/{character.max_hp} saved)."
        )

    resolved_event = {
        "id": _event_id(generator),
        "event_type": "combat_return",
        "title": title,
        "terrain": terrain,
        "terrain_label": terrain_lbl,
        "hex_coord": hex_coord,
        "day": day,
        "watch": watch,
        "watch_label": watch_label,
        "flavor_line": flavor_line,
        "mechanics_line": summary,
        "resolved": True,
        "choices": [],
    }
    expedition["pending_event"] = resolved_event

    updated_journal = append_journal_entry(
        character,
        day=day,
        watch=watch,
        hex_coord=hex_coord,
        terrain=terrain,
        event_type="combat_return",
        title=title,
        flavor=flavor_line,
        mechanics=summary,
    )
    updated_character = character.model_copy(
        deep=True,
        update={
            "expedition_state": expedition,
            "campaign_journal": updated_journal,
        },
    )
    return (
        {
            "outcome": normalized,
            "expedition_ended": False,
            "expedition": expedition,
            "event": resolved_event,
            "flavor_line": flavor_line,
            "summary": summary,
            "experience_status": get_experience_status(updated_character),
        },
        updated_character,
    )
