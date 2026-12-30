"""1978 Gamma World Wasteland Motor Pool & Road-Warrior Convoy Engine.

Pure Python rules module (zero FastAPI imports). All public functions are
non-mutating, deterministic when given an explicit ``random.Random`` instance,
and return updated ``CharacterSheet`` copies.
"""

from __future__ import annotations

import copy
import random
import re
import uuid
from typing import Any

from app.engine.characters import CharacterSheet, InventoryItem
from app.engine.dice import roll_individual
from app.engine.inventory_state import (
    is_explorer_at_haven,
    resolve_inventory_target,
)
from app.engine.logistics import (
    consume_trail_ration,
    count_trail_rations,
    is_energy_cell_item,
)
from app.engine.solo_campaign import get_haven_upgrade_ranks
from app.engine.survival import tick_survival_day
from app.engine.workshop import get_active_companion_robot

# ---------------------------------------------------------------------------
# 1. Canonical 1978 Vehicle Catalog & Frontier Outpost Transports
# ---------------------------------------------------------------------------

VEHICLE_CATALOG: dict[str, dict[str, Any]] = {
    "civilian-internal-combustion": {
        "catalog_id": "civilian-internal-combustion",
        "name": "Civilian Internal Combustion",
        "category": "ancient",
        "chart": "B",
        "fuel_kind": "alcohol",
        "max_fuel": 6,
        "sprint_mode": "highway",
        "hull_max": 10,
        "shield_max": 0,
        "cargo_bonus": 1,
        "recon_bonus": 0,
        "rad_sealed": False,
        "weather_sealed": False,
        "water_skim": False,
        "solar_recharge": 0,
        "icon_url": "/assets/images/items/civilian-internal-combustion.webp",
        "tagline": "Restored pre-Cataclysm passenger car converted to burn distilled alcohol.",
    },
    "military-alcohol-combustion": {
        "catalog_id": "military-alcohol-combustion",
        "name": "Military Alcohol Combustion",
        "category": "ancient",
        "chart": "B",
        "fuel_kind": "alcohol",
        "max_fuel": 8,
        "sprint_mode": "all_terrain",
        "hull_max": 16,
        "shield_max": 12,
        "cargo_bonus": 2,
        "recon_bonus": 0,
        "rad_sealed": False,
        "weather_sealed": True,
        "water_skim": False,
        "solar_recharge": 0,
        "icon_url": "/assets/images/items/military-alcohol-combustion.webp",
        "tagline": "Armored troop rover built for rough terrain and biting fallout weather.",
    },
    "turbine-car": {
        "catalog_id": "turbine-car",
        "name": "Turbine Car",
        "category": "ancient",
        "chart": "B",
        "fuel_kind": "solar_alcohol",
        "max_fuel": 7,
        "sprint_mode": "highway",
        "hull_max": 12,
        "shield_max": 0,
        "cargo_bonus": 1,
        "recon_bonus": 0,
        "rad_sealed": False,
        "weather_sealed": True,
        "water_skim": False,
        "solar_recharge": 1,
        "icon_url": "/assets/images/items/turbine-car.webp",
        "tagline": "Sleek hybrid highway cruiser that sips alcohol and recharges in clear daylight.",
    },
    "hover-car": {
        "catalog_id": "hover-car",
        "name": "Hover Car",
        "category": "ancient",
        "chart": "B",
        "fuel_kind": "energy_cell",
        "max_fuel": 10,
        "sprint_mode": "all_terrain",
        "hull_max": 14,
        "shield_max": 10,
        "cargo_bonus": 2,
        "recon_bonus": 0,
        "rad_sealed": False,
        "weather_sealed": True,
        "water_skim": True,
        "solar_recharge": 0,
        "icon_url": "/assets/images/items/hover-car.webp",
        "tagline": "Air-cushion skimmer that glides effortlessly across rough scrub and open water.",
    },
    "flit-car": {
        "catalog_id": "flit-car",
        "name": "Flit Car",
        "category": "ancient",
        "chart": "B",
        "fuel_kind": "energy_cell",
        "max_fuel": 10,
        "sprint_mode": "flight",
        "hull_max": 14,
        "shield_max": 12,
        "cargo_bonus": 1,
        "recon_bonus": 1,
        "rad_sealed": False,
        "weather_sealed": True,
        "water_skim": True,
        "solar_recharge": 0,
        "icon_url": "/assets/images/items/flit-car.webp",
        "tagline": "Agile anti-grav commuter craft granting airborne recon and 2-hex flight sprints.",
    },
    "environmental-car": {
        "catalog_id": "environmental-car",
        "name": "Environmental Car",
        "category": "ancient",
        "chart": "C",
        "fuel_kind": "reactor",
        "max_fuel": 14,
        "sprint_mode": "flight",
        "hull_max": 20,
        "shield_max": 18,
        "cargo_bonus": 2,
        "recon_bonus": 1,
        "rad_sealed": True,
        "weather_sealed": True,
        "water_skim": True,
        "solar_recharge": 0,
        "icon_url": "/assets/images/items/environmental-car.webp",
        "tagline": "Hermetically sealed nuclear Deathland explorer impervious to fallout hotspots.",
    },
    "bubble-car": {
        "catalog_id": "bubble-car",
        "name": "Bubble Car",
        "category": "ancient",
        "chart": "C",
        "fuel_kind": "solar_atomic",
        "max_fuel": 12,
        "sprint_mode": "flight",
        "hull_max": 20,
        "shield_max": 25,
        "cargo_bonus": 3,
        "recon_bonus": 1,
        "rad_sealed": True,
        "weather_sealed": True,
        "water_skim": True,
        "solar_recharge": 2,
        "icon_url": "/assets/images/items/bubble-car.webp",
        "tagline": "Pinnacle solar-atomic sphere with heavy deflector shields and full radiation sealing.",
    },
    "other-vehicle": {
        "catalog_id": "other-vehicle",
        "name": "Other Vehicle",
        "category": "ancient",
        "chart": "B",
        "fuel_kind": "alcohol",
        "max_fuel": 8,
        "sprint_mode": "highway",
        "hull_max": 12,
        "shield_max": 10,
        "cargo_bonus": 2,
        "recon_bonus": 0,
        "rad_sealed": False,
        "weather_sealed": False,
        "water_skim": False,
        "solar_recharge": 0,
        "icon_url": "/assets/images/items/other-vehicle.webp",
        "tagline": "Unusual salvage transport adapted by frontier mechanics for open road hauls.",
    },
    "anti-grav-sled": {
        "catalog_id": "anti-grav-sled",
        "name": "Anti-Grav Sled",
        "category": "ancient",
        "chart": "A",
        "fuel_kind": "energy_cell",
        "max_fuel": 10,
        "sprint_mode": "cargo_only",
        "hull_max": 12,
        "shield_max": 0,
        "cargo_bonus": 4,
        "recon_bonus": 0,
        "rad_sealed": False,
        "weather_sealed": False,
        "water_skim": True,
        "solar_recharge": 0,
        "icon_url": "/assets/images/items/anti-grav-sled.webp",
        "tagline": "Heavy cargo repulsor platform that multiplies salvage and Vault loot hauls.",
    },
}

FRONTIER_VEHICLE_CATALOG: dict[str, dict[str, Any]] = {
    "frontier-pack-wagon": {
        "catalog_id": "frontier-pack-wagon",
        "name": "Armored Scrap Wagon",
        "category": "frontier",
        "chart": None,
        "cost_domars": 85,
        "fuel_kind": "forage",
        "max_fuel": 8,
        "sprint_mode": "highway",
        "hull_max": 10,
        "shield_max": 6,
        "cargo_bonus": 2,
        "recon_bonus": 0,
        "rad_sealed": False,
        "weather_sealed": False,
        "water_skim": False,
        "solar_recharge": 0,
        "icon_url": "/assets/images/items/other-vehicle.webp",
        "tagline": "Riveted scrap-plate wagon drawn on frontier forage and trail rations.",
    },
    "frontier-alcohol-buggy": {
        "catalog_id": "frontier-alcohol-buggy",
        "name": "Broken Spindle Alcohol Buggy",
        "category": "frontier",
        "chart": None,
        "cost_domars": 145,
        "fuel_kind": "alcohol",
        "max_fuel": 7,
        "sprint_mode": "all_terrain",
        "hull_max": 12,
        "shield_max": 8,
        "cargo_bonus": 2,
        "recon_bonus": 0,
        "rad_sealed": False,
        "weather_sealed": False,
        "water_skim": False,
        "solar_recharge": 0,
        "icon_url": "/assets/images/items/civilian-internal-combustion.webp",
        "tagline": "Welded off-road buggy tuned by Haven tinkers to burn wasteland alcohol.",
    },
}

ALL_VEHICLE_SPECS: dict[str, dict[str, Any]] = {
    **VEHICLE_CATALOG,
    **FRONTIER_VEHICLE_CATALOG,
}

_CONDITION_ORDER: tuple[str, ...] = (
    "Obviously Broken",
    "Poor",
    "Fair",
    "Good",
    "Excellent",
    "Perfect",
)
_CONDITION_MAP: dict[str, str] = {c.lower(): c for c in _CONDITION_ORDER}
_CONDITION_NOTE_RE = re.compile(
    r"\b(obviously\s+broken|poor|fair|good|excellent|perfect)\b",
    re.IGNORECASE,
)

_HIGHWAY_TERRAINS: frozenset[str] = frozenset({"clear", "desert", "ruins"})
_ROUGH_TERRAINS: frozenset[str] = frozenset({"mountains", "water_areas", "radioactive_zones"})
_CLEAR_SOLAR_WEATHERS: frozenset[str] = frozenset({"clear_sky", "clear", "calm"})

_WATCH_LABELS: dict[int, str] = {
    1: "Dawn",
    2: "Morning",
    3: "Midday",
    4: "Afternoon",
    5: "Dusk",
    6: "Night",
}

_ALCOHOL_FUEL_NAMES: tuple[str, ...] = (
    "alcohol fuel canister",
    "alcohol fuel",
    "alcohol canister",
    "refined alcohol",
    "fuel canister",
)

_TUNE_COSTS: dict[str, tuple[str, int]] = {
    "Obviously Broken": ("Poor", 25),
    "Poor": ("Fair", 30),
    "Fair": ("Good", 40),
}


def _hex_distance(q1: int, r1: int, q2: int, r2: int) -> int:
    return (abs(q1 - q2) + abs(q1 + r1 - q2 - r2) + abs(r1 - r2)) // 2


def _intelligence_jury_rig_modifier(intel: int) -> int:
    """Compute a positive-is-better IN modifier for field vehicle Jury-Rig repairs."""
    return max(-3, min(4, (int(intel) - 10) // 2))


def _normalize_condition(raw: str | None) -> str:
    cleaned = str(raw or "").strip().lower()
    return _CONDITION_MAP.get(cleaned, "Good")


def _extract_condition(item: InventoryItem) -> str:
    if item.item_condition.strip():
        return _normalize_condition(item.item_condition)
    match = _CONDITION_NOTE_RE.search(item.notes or "")
    if match:
        return _normalize_condition(match.group(1))
    return "Good"


def _is_unidentified_relic(item: InventoryItem) -> bool:
    low_name = item.name.strip().lower()
    low_notes = item.notes.strip().lower()
    if low_name.startswith("unidentified ancient relic"):
        return True
    if "examine in artifact lab" in low_notes:
        return True
    if item.relic_artifact_id.strip() and not item.relic_examined:
        return True
    return False


def _match_canonical_vehicle_id(item: InventoryItem) -> str | None:
    """Return canonical catalog_id if ``item`` is an identified vehicle from ``VEHICLE_CATALOG``."""
    if item.quantity <= 0 or _is_unidentified_relic(item):
        return None
    cat_id = item.catalog_id.strip().lower()
    if cat_id in VEHICLE_CATALOG:
        return cat_id

    low_name = item.name.strip().lower()
    for vid, spec in VEHICLE_CATALOG.items():
        if low_name == vid or low_name == spec["name"].lower():
            return vid
    # Allow suffixed variants such as "Bubble Car (Good)" while avoiding partial word collisions.
    for vid, spec in VEHICLE_CATALOG.items():
        vname = spec["name"].lower()
        if low_name.startswith(vname + " ") or low_name.startswith(vname + " (") or low_name.startswith(vname + ":"):
            return vid
    return None


def _build_rig_record(
    spec: dict[str, Any],
    *,
    condition: str = "Good",
    vehicle_uid: str | None = None,
    notes: str = "",
) -> dict[str, Any]:
    max_fuel = int(spec["max_fuel"])
    hull_max = int(spec["hull_max"])
    shield_max = int(spec["shield_max"])
    return {
        "vehicle_uid": vehicle_uid or f"veh-{uuid.uuid4().hex[:10]}",
        "catalog_id": str(spec["catalog_id"]),
        "name": str(spec["name"]),
        "category": str(spec["category"]),
        "chart": spec.get("chart"),
        "icon_url": str(spec["icon_url"]),
        "tagline": str(spec.get("tagline") or ""),
        "fuel_kind": str(spec["fuel_kind"]),
        "fuel": max_fuel,
        "max_fuel": max_fuel,
        "sprint_mode": str(spec["sprint_mode"]),
        "hull_hp": hull_max,
        "max_hull_hp": hull_max,
        "shield_hp": shield_max,
        "max_shield_hp": shield_max,
        "cargo_bonus": int(spec["cargo_bonus"]),
        "recon_bonus": int(spec["recon_bonus"]),
        "rad_sealed": bool(spec["rad_sealed"]),
        "weather_sealed": bool(spec["weather_sealed"]),
        "water_skim": bool(spec["water_skim"]),
        "solar_recharge": int(spec.get("solar_recharge", 0)),
        "condition": _normalize_condition(condition),
        "status": "operational",
        "notes": notes[:300],
    }


def _normalize_rig(raw: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    cat_id = str(raw.get("catalog_id") or "").strip().lower()
    spec = ALL_VEHICLE_SPECS.get(cat_id)
    if spec is None:
        return None
    max_fuel = max(1, int(raw.get("max_fuel", spec["max_fuel"])))
    hull_max = max(1, int(raw.get("max_hull_hp", spec["hull_max"])))
    shield_max = max(0, int(raw.get("max_shield_hp", spec["shield_max"])))
    hull_hp = max(0, min(hull_max, int(raw.get("hull_hp", hull_max))))
    raw_status = str(raw.get("status") or "operational").strip().lower()
    status = "broken_down" if (raw_status == "broken_down" or hull_hp <= 0) else "operational"
    uid = str(raw.get("vehicle_uid") or "").strip() or f"veh-{uuid.uuid4().hex[:10]}"
    return {
        "vehicle_uid": uid,
        "catalog_id": cat_id,
        "name": str(raw.get("name") or spec["name"]),
        "category": str(raw.get("category") or spec["category"]),
        "chart": spec.get("chart"),
        "icon_url": str(spec["icon_url"]),
        "tagline": str(spec.get("tagline") or ""),
        "fuel_kind": str(spec["fuel_kind"]),
        "fuel": max(0, min(max_fuel, int(raw.get("fuel", max_fuel)))),
        "max_fuel": max_fuel,
        "sprint_mode": str(spec["sprint_mode"]),
        "hull_hp": hull_hp,
        "max_hull_hp": hull_max,
        "shield_hp": max(0, min(shield_max, int(raw.get("shield_hp", shield_max)))),
        "max_shield_hp": shield_max,
        "cargo_bonus": int(spec["cargo_bonus"]),
        "recon_bonus": int(spec["recon_bonus"]),
        "rad_sealed": bool(spec["rad_sealed"]),
        "weather_sealed": bool(spec["weather_sealed"]),
        "water_skim": bool(spec["water_skim"]),
        "solar_recharge": int(spec.get("solar_recharge", 0)),
        "condition": _normalize_condition(raw.get("condition")),
        "status": status,
        "notes": str(raw.get("notes") or "")[:300],
    }


# ---------------------------------------------------------------------------
# 2. Motor Pool State, Pack Detection & Fuel Helpers
# ---------------------------------------------------------------------------


def get_motor_pool_state(character: CharacterSheet) -> dict[str, Any]:
    """Return a deep-copied normalized motor pool dict without mutating ``character``."""
    haven_state = character.haven_state if isinstance(character.haven_state, dict) else {}
    raw_pool = haven_state.get("motor_pool")
    vehicles: list[dict[str, Any]] = []
    raw_active: str | None = None
    if isinstance(raw_pool, dict):
        raw_active = str(raw_pool.get("active_vehicle_id") or "").strip() or None
        raw_list = raw_pool.get("vehicles")
        if isinstance(raw_list, list):
            for entry in raw_list:
                norm = _normalize_rig(entry)
                if norm is not None:
                    vehicles.append(norm)
    valid_ids = {v["vehicle_uid"] for v in vehicles}
    active_id = raw_active if raw_active in valid_ids else None
    return {
        "vehicles": vehicles,
        "active_vehicle_id": active_id,
    }


def get_active_vehicle(
    character: CharacterSheet,
    expedition: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Return the active expedition vehicle (if synced) or commissioned active Motor Pool rig."""
    if isinstance(expedition, dict) and isinstance(expedition.get("active_vehicle"), dict):
        return _normalize_rig(expedition["active_vehicle"])
    pool = get_motor_pool_state(character)
    active_id = pool.get("active_vehicle_id")
    if not active_id:
        return None
    for rig in pool["vehicles"]:
        if rig["vehicle_uid"] == active_id:
            return copy.deepcopy(rig)
    return None


def detect_inventory_vehicles(character: CharacterSheet) -> list[dict[str, Any]]:
    """Scan ``character.inventory`` for identified canonical 1978 vehicles."""
    detected: list[dict[str, Any]] = []
    for idx, item in enumerate(character.inventory):
        vid = _match_canonical_vehicle_id(item)
        if vid is None:
            continue
        spec = VEHICLE_CATALOG[vid]
        detected.append(
            {
                "inventory_index": idx,
                "item_uid": item.item_uid,
                "name": item.name,
                "quantity": int(item.quantity),
                "catalog_id": vid,
                "condition": _extract_condition(item),
                "icon_url": str(spec["icon_url"]),
                "spec": copy.deepcopy(spec),
            }
        )
    return detected


def is_alcohol_fuel_item(name: str) -> bool:
    """Return True if an inventory item name represents combustion alcohol fuel."""
    low = str(name or "").strip().lower()
    if not low or "combustion" in low or "buggy" in low:
        return False
    return any(tok in low for tok in _ALCOHOL_FUEL_NAMES)


def count_fuel_stock(character: CharacterSheet) -> dict[str, Any]:
    """Summarize fuel supplies currently carried by ``character``."""
    alcohol = 0
    consumable_cells = 0
    reusable_cells = 0
    for item in character.inventory:
        if item.quantity <= 0:
            continue
        qty = int(item.quantity)
        if is_alcohol_fuel_item(item.name):
            alcohol += qty
            continue
        is_cell, reusable = is_energy_cell_item(item.name)
        if is_cell:
            if reusable:
                reusable_cells += qty
            else:
                consumable_cells += qty
    return {
        "alcohol_canisters": alcohol,
        "consumable_cells": consumable_cells,
        "reusable_cells": reusable_cells,
        "trail_rations": count_trail_rations(character),
    }


def compute_vehicle_refuel_cost(
    character: CharacterSheet | None,
    vehicle: dict[str, Any],
) -> int:
    """Compute Haven Domar cost to refuel ``vehicle`` to full, factoring in ``solar_bench`` rank."""
    missing = max(0, int(vehicle.get("max_fuel", 0)) - int(vehicle.get("fuel", 0)))
    if missing <= 0:
        return 0
    fuel_kind = str(vehicle.get("fuel_kind") or "alcohol").strip().lower()
    if fuel_kind in ("solar_atomic", "forage"):
        return 0
    ranks = get_haven_upgrade_ranks(character)
    solar_rank = int(ranks.get("solar_bench", 0))
    if fuel_kind == "energy_cell":
        return {0: 20, 1: 12, 2: 6, 3: 0}.get(solar_rank, 0)
    if fuel_kind == "reactor":
        return {0: 24, 1: 18, 2: 12, 3: 6}.get(solar_rank, 6)
    return {0: 14, 1: 11, 2: 8, 3: 5}.get(solar_rank, 5)


def compute_vehicle_repair_cost(
    character: CharacterSheet | None,
    vehicle: dict[str, Any],
    *,
    tune_condition: bool = False,
) -> int:
    """Compute Haven Domar repair/tune-up cost, discounted by ``robot_bay`` rank."""
    ranks = get_haven_upgrade_ranks(character)
    robot_rank = int(ranks.get("robot_bay", 0))
    mult = {0: 1.0, 1: 0.85, 2: 0.70, 3: 0.50}.get(robot_rank, 0.50)

    missing_hull = max(0, int(vehicle.get("max_hull_hp", 0)) - int(vehicle.get("hull_hp", 0)))
    missing_shield = max(0, int(vehicle.get("max_shield_hp", 0)) - int(vehicle.get("shield_hp", 0)))
    broken_fee = 12 if str(vehicle.get("status") or "") == "broken_down" else 0
    base_cost = missing_hull * 2 + missing_shield + broken_fee
    if tune_condition:
        cond = _normalize_condition(vehicle.get("condition"))
        tune = _TUNE_COSTS.get(cond)
        if tune is not None:
            base_cost += tune[1]
    return int(round(base_cost * mult)) if base_cost > 0 else 0


def sync_vehicle_into_character(
    character: CharacterSheet,
    vehicle: dict[str, Any],
    *,
    expedition: dict[str, Any] | None = None,
) -> CharacterSheet:
    """Write updated rig stats back into ``haven_state['motor_pool']`` and any active expedition."""
    norm = _normalize_rig(vehicle)
    if norm is None:
        return character.model_copy(deep=True)
    working = character.model_copy(deep=True)
    haven_state = copy.deepcopy(working.haven_state) if isinstance(working.haven_state, dict) else {}
    pool = get_motor_pool_state(working)
    updated_list: list[dict[str, Any]] = []
    replaced = False
    for rig in pool["vehicles"]:
        if rig["vehicle_uid"] == norm["vehicle_uid"]:
            updated_list.append(copy.deepcopy(norm))
            replaced = True
        else:
            updated_list.append(rig)
    if not replaced:
        updated_list.append(copy.deepcopy(norm))
    pool["vehicles"] = updated_list
    haven_state["motor_pool"] = pool

    updates: dict[str, Any] = {"haven_state": haven_state}
    exp_copy = (
        copy.deepcopy(expedition)
        if isinstance(expedition, dict)
        else (
            copy.deepcopy(working.expedition_state)
            if isinstance(working.expedition_state, dict)
            else None
        )
    )
    if isinstance(exp_copy, dict):
        active_exp_veh = exp_copy.get("active_vehicle")
        if (
            isinstance(active_exp_veh, dict)
            and str(active_exp_veh.get("vehicle_uid") or "") == norm["vehicle_uid"]
        ):
            exp_copy["active_vehicle"] = copy.deepcopy(norm)
            exp_copy["sprint_reachable_hexes"] = compute_reachable_sprint_hexes(norm, exp_copy)
        updates["expedition_state"] = exp_copy
    return working.model_copy(deep=True, update=updates)


def _find_rig_in_pool(
    pool: dict[str, Any],
    vehicle_uid: str | None = None,
) -> dict[str, Any]:
    target_uid = (vehicle_uid or "").strip() or (pool.get("active_vehicle_id") or "")
    if not target_uid:
        raise ValueError("No active vehicle selected in Motor Pool.")
    for rig in pool["vehicles"]:
        if rig["vehicle_uid"] == target_uid:
            return rig
    raise ValueError(f"Vehicle '{target_uid}' not found in Motor Pool.")


def _consume_matching_fuel_item(
    character: CharacterSheet,
    fuel_kind: str,
) -> tuple[str, bool, int, CharacterSheet]:
    """Consume (or tap reusable) inventory fuel item.

    Returns ``(item_name, reusable, fuel_restored_or_neg1_for_full, updated_char)``.
    """
    working = character.model_copy(deep=True)
    new_inv = [entry.model_copy() for entry in working.inventory]

    if fuel_kind == "forage":
        consumed, updated = consume_trail_ration(working)
        if not consumed:
            raise ValueError("No Trail Rations carried to replenish forage transport.")
        return "Trail Rations", False, 4, updated

    if fuel_kind == "energy_cell":
        # Prefer reusable Solar/Atomic cells first so players never waste single-use cells.
        reusable_idx: int | None = None
        consumable_idx: int | None = None
        for idx, item in enumerate(new_inv):
            if item.quantity <= 0:
                continue
            is_cell, reusable = is_energy_cell_item(item.name)
            if not is_cell:
                continue
            if reusable and reusable_idx is None:
                reusable_idx = idx
            elif not reusable and consumable_idx is None:
                consumable_idx = idx
        if reusable_idx is not None:
            return new_inv[reusable_idx].name, True, -1, working
        if consumable_idx is not None:
            entry = new_inv[consumable_idx]
            if entry.quantity > 1:
                new_inv[consumable_idx] = entry.model_copy(update={"quantity": entry.quantity - 1})
            else:
                new_inv.pop(consumable_idx)
            updated = working.model_copy(
                update={
                    "inventory": new_inv,
                    "inventory_revision": int(working.inventory_revision) + 1,
                }
            )
            return entry.name, False, 4, updated
        raise ValueError(
            "No 1978 Energy Cell carried. Buy a Chemical Energy Cell at Haven or recharge at the Solar Bench."
        )

    if fuel_kind in ("alcohol", "solar_alcohol"):
        for idx, item in enumerate(new_inv):
            if item.quantity > 0 and is_alcohol_fuel_item(item.name):
                if item.quantity > 1:
                    new_inv[idx] = item.model_copy(update={"quantity": item.quantity - 1})
                else:
                    new_inv.pop(idx)
                updated = working.model_copy(
                    update={
                        "inventory": new_inv,
                        "inventory_revision": int(working.inventory_revision) + 1,
                    }
                )
                return item.name, False, 4, updated
        raise ValueError(
            "No Alcohol Fuel Canister carried. Buy one at Haven Outpost (14 Domars)."
        )

    if fuel_kind == "solar_atomic":
        return "Internal Solar-Atomic Core", True, -1, working

    raise ValueError(
        f"'{fuel_kind}' rigs cannot be field-refueled with canisters; return to Haven Outpost."
    )


# ---------------------------------------------------------------------------
# 3. Public Motor Pool Operations
# ---------------------------------------------------------------------------


def get_motor_pool_view(character: CharacterSheet) -> dict[str, Any]:
    """Return full Motor Pool snapshot including active rig, pack detections, and Haven costs."""
    pool = get_motor_pool_state(character)
    at_haven = is_explorer_at_haven(character)
    exp = character.expedition_state if isinstance(character.expedition_state, dict) else None
    exp_active_veh = (
        _normalize_rig(exp["active_vehicle"])
        if isinstance(exp, dict) and isinstance(exp.get("active_vehicle"), dict)
        else None
    )

    commissioned: list[dict[str, Any]] = []
    active_vehicle: dict[str, Any] | None = None
    for rig in pool["vehicles"]:
        entry = copy.deepcopy(rig)
        if exp_active_veh is not None and exp_active_veh["vehicle_uid"] == entry["vehicle_uid"]:
            entry = copy.deepcopy(exp_active_veh)
        entry["refuel_cost_domars"] = compute_vehicle_refuel_cost(character, entry)
        entry["repair_cost_domars"] = compute_vehicle_repair_cost(character, entry, tune_condition=False)
        entry["tune_cost_domars"] = compute_vehicle_repair_cost(character, entry, tune_condition=True)
        entry["can_tune_condition"] = entry["condition"] in _TUNE_COSTS
        entry["next_condition"] = _TUNE_COSTS[entry["condition"]][0] if entry["condition"] in _TUNE_COSTS else None
        entry["is_active"] = entry["vehicle_uid"] == pool["active_vehicle_id"]
        if entry["is_active"]:
            active_vehicle = copy.deepcopy(entry)
        commissioned.append(entry)

    frontier_list: list[dict[str, Any]] = []
    for spec in FRONTIER_VEHICLE_CATALOG.values():
        frontier_list.append(
            {
                **copy.deepcopy(spec),
                "effective_cost_domars": int(spec["cost_domars"]),
                "can_afford": int(character.domars) >= int(spec["cost_domars"]),
            }
        )

    return {
        "at_haven": at_haven,
        "in_active_expedition": exp is not None,
        "active_vehicle_id": pool["active_vehicle_id"],
        "active_vehicle": active_vehicle,
        "expedition_active_vehicle": exp_active_veh,
        "vehicles": commissioned,
        "detected_inventory_vehicles": detect_inventory_vehicles(character),
        "frontier_catalog": frontier_list,
        "fuel_stock": count_fuel_stock(character),
        "explorer_domars": int(character.domars),
    }


def commission_vehicle_from_inventory(
    character: CharacterSheet,
    *,
    item_uid: str | None = None,
    inventory_index: int | None = None,
    expected_inventory_revision: int | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Move an identified vehicle from pack inventory into the Haven Motor Pool."""
    if not is_explorer_at_haven(character):
        raise ValueError("Return to Haven Outpost (0, 0) to commission vehicles into the Motor Pool.")

    target_idx = resolve_inventory_target(
        character,
        inventory_index=inventory_index,
        item_uid=item_uid,
        expected_revision=expected_inventory_revision,
    )
    item = character.inventory[target_idx]
    cat_id = _match_canonical_vehicle_id(item)
    if cat_id is None:
        if _is_unidentified_relic(item):
            raise ValueError(
                "Unidentified Ancient Relics must be examined in Artifact Lab before commissioning."
            )
        raise ValueError(f"'{item.name}' is not a recognized canonical Gamma World vehicle.")

    spec = VEHICLE_CATALOG[cat_id]
    condition = _extract_condition(item)
    rig = _build_rig_record(spec, condition=condition, notes=item.notes)

    working = character.model_copy(deep=True)
    new_inv = [entry.model_copy() for entry in working.inventory]
    if new_inv[target_idx].quantity > 1:
        new_inv[target_idx] = new_inv[target_idx].model_copy(
            update={"quantity": new_inv[target_idx].quantity - 1}
        )
    else:
        new_inv.pop(target_idx)

    haven_state = copy.deepcopy(working.haven_state) if isinstance(working.haven_state, dict) else {}
    pool = get_motor_pool_state(working)
    pool["vehicles"].append(copy.deepcopy(rig))
    if not pool["active_vehicle_id"]:
        pool["active_vehicle_id"] = rig["vehicle_uid"]
    haven_state["motor_pool"] = pool

    updated = working.model_copy(
        deep=True,
        update={
            "inventory": new_inv,
            "haven_state": haven_state,
            "inventory_revision": int(working.inventory_revision) + 1,
        },
    )
    summary = (
        f"Commissioned {rig['name']} (Condition: {rig['condition']}) into Haven Motor Pool."
        + (" Set as active rig." if pool["active_vehicle_id"] == rig["vehicle_uid"] else "")
    )
    return (
        {
            "commissioned": True,
            "vehicle": rig,
            "motor_pool": get_motor_pool_view(updated),
            "summary": summary,
        },
        updated,
    )


def decommission_vehicle_to_inventory(
    character: CharacterSheet,
    vehicle_uid: str,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Remove a vehicle from the Motor Pool and safely stow it back in ``character.inventory``."""
    if not is_explorer_at_haven(character):
        raise ValueError("Return to Haven Outpost (0, 0) to stow vehicles back into inventory.")

    working = character.model_copy(deep=True)
    pool = get_motor_pool_state(working)
    target = _find_rig_in_pool(pool, vehicle_uid)
    remaining = [r for r in pool["vehicles"] if r["vehicle_uid"] != target["vehicle_uid"]]
    new_active = None if pool["active_vehicle_id"] == target["vehicle_uid"] else pool["active_vehicle_id"]

    haven_state = copy.deepcopy(working.haven_state) if isinstance(working.haven_state, dict) else {}
    haven_state["motor_pool"] = {
        "vehicles": remaining,
        "active_vehicle_id": new_active,
    }

    stowed_item = InventoryItem(
        name=str(target["name"])[:160],
        quantity=1,
        notes=f"Condition: {target['condition']} · Stowed from Haven Motor Pool.",
        catalog_id=str(target["catalog_id"]) if target["category"] == "ancient" else "",
        item_condition=str(target["condition"]),
        relic_examined=(target["category"] == "ancient"),
    )
    new_inv = [entry.model_copy() for entry in working.inventory]
    new_inv.append(stowed_item)

    updates: dict[str, Any] = {
        "inventory": new_inv,
        "haven_state": haven_state,
        "inventory_revision": int(working.inventory_revision) + 1,
    }
    if isinstance(working.expedition_state, dict):
        exp_copy = copy.deepcopy(working.expedition_state)
        active_exp_veh = exp_copy.get("active_vehicle")
        if (
            isinstance(active_exp_veh, dict)
            and str(active_exp_veh.get("vehicle_uid") or "") == target["vehicle_uid"]
        ):
            exp_copy["active_vehicle"] = None
            exp_copy["sprint_reachable_hexes"] = []
        updates["expedition_state"] = exp_copy

    updated = working.model_copy(deep=True, update=updates)
    summary = f"Decommissioned {target['name']} (Condition: {target['condition']}) back into inventory."
    return (
        {
            "decommissioned": True,
            "vehicle": target,
            "motor_pool": get_motor_pool_view(updated),
            "summary": summary,
        },
        updated,
    )


def buy_frontier_vehicle(
    character: CharacterSheet,
    catalog_id: str,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Purchase an early-game Frontier Outpost transport at Haven for Domars."""
    if not is_explorer_at_haven(character):
        raise ValueError("Return to Haven Outpost (0, 0) to purchase Frontier transports.")

    clean_id = str(catalog_id or "").strip().lower()
    spec = FRONTIER_VEHICLE_CATALOG.get(clean_id)
    if spec is None:
        valid = ", ".join(FRONTIER_VEHICLE_CATALOG.keys())
        raise ValueError(f"Unknown Frontier vehicle {catalog_id!r}. Valid IDs: {valid}.")

    cost = int(spec["cost_domars"])
    if int(character.domars) < cost:
        raise ValueError(
            f"Need {cost} Domars to purchase {spec['name']} (you have {character.domars})."
        )

    rig = _build_rig_record(spec, condition="Good", notes="Purchased at Haven Motor Pool.")
    working = character.model_copy(deep=True)
    haven_state = copy.deepcopy(working.haven_state) if isinstance(working.haven_state, dict) else {}
    pool = get_motor_pool_state(working)
    pool["vehicles"].append(copy.deepcopy(rig))
    if not pool["active_vehicle_id"]:
        pool["active_vehicle_id"] = rig["vehicle_uid"]
    haven_state["motor_pool"] = pool

    updated = working.model_copy(
        deep=True,
        update={
            "domars": int(working.domars) - cost,
            "haven_state": haven_state,
        },
    )
    summary = (
        f"Purchased {rig['name']} for {cost} Domars."
        + (" Set as active rig." if pool["active_vehicle_id"] == rig["vehicle_uid"] else "")
    )
    return (
        {
            "purchased": True,
            "cost_domars": cost,
            "vehicle": rig,
            "motor_pool": get_motor_pool_view(updated),
            "summary": summary,
        },
        updated,
    )


def select_active_vehicle(
    character: CharacterSheet,
    vehicle_uid: str | None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Select the active deployment rig at Haven, or ``None`` to deploy on foot."""
    if not is_explorer_at_haven(character):
        raise ValueError("Return to Haven Outpost (0, 0) to swap your active vehicle.")

    working = character.model_copy(deep=True)
    pool = get_motor_pool_state(working)
    clean_uid = (vehicle_uid or "").strip() or None
    chosen: dict[str, Any] | None = None
    if clean_uid is not None:
        chosen = _find_rig_in_pool(pool, clean_uid)

    pool["active_vehicle_id"] = chosen["vehicle_uid"] if chosen is not None else None
    haven_state = copy.deepcopy(working.haven_state) if isinstance(working.haven_state, dict) else {}
    haven_state["motor_pool"] = pool

    updates: dict[str, Any] = {"haven_state": haven_state}
    if isinstance(working.expedition_state, dict):
        exp_copy = copy.deepcopy(working.expedition_state)
        exp_copy["active_vehicle"] = copy.deepcopy(chosen)
        exp_copy["sprint_reachable_hexes"] = (
            compute_reachable_sprint_hexes(chosen, exp_copy) if chosen is not None else []
        )
        updates["expedition_state"] = exp_copy

    updated = working.model_copy(deep=True, update=updates)
    summary = (
        f"Selected {chosen['name']} as active Motor Pool rig."
        if chosen is not None
        else "Active vehicle cleared — deploying on foot."
    )
    return (
        {
            "selected": True,
            "active_vehicle_id": pool["active_vehicle_id"],
            "active_vehicle": chosen,
            "motor_pool": get_motor_pool_view(updated),
            "summary": summary,
        },
        updated,
    )


def refuel_vehicle(
    character: CharacterSheet,
    vehicle_uid: str | None = None,
    *,
    use_inventory_item: bool = False,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Refuel a rig at Haven for Domars or in the field / pack using fuel canisters or cells."""
    working = character.model_copy(deep=True)
    pool = get_motor_pool_state(working)
    rig = copy.deepcopy(_find_rig_in_pool(pool, vehicle_uid))
    exp = copy.deepcopy(working.expedition_state) if isinstance(working.expedition_state, dict) else None
    if (
        isinstance(exp, dict)
        and isinstance(exp.get("active_vehicle"), dict)
        and str(exp["active_vehicle"].get("vehicle_uid") or "") == rig["vehicle_uid"]
    ):
        rig = _normalize_rig(exp["active_vehicle"]) or rig

    fuel_before = int(rig["fuel"])
    max_fuel = int(rig["max_fuel"])
    if fuel_before >= max_fuel:
        raise ValueError(f"{rig['name']} is already at full fuel ({fuel_before}/{max_fuel}).")

    at_haven = is_explorer_at_haven(working)
    cost_domars = 0
    consumed_item: str | None = None
    reusable_source = False

    if at_haven and not use_inventory_item:
        cost_domars = compute_vehicle_refuel_cost(working, rig)
        if int(working.domars) < cost_domars:
            raise ValueError(
                f"Need {cost_domars} Domars to refuel {rig['name']} at Haven (you have {working.domars})."
            )
        working = working.model_copy(update={"domars": int(working.domars) - cost_domars})
        rig["fuel"] = max_fuel
        source_mode = "haven"
        summary = (
            f"Refueled {rig['name']} ({fuel_before}/{max_fuel} -> {max_fuel}/{max_fuel}) "
            + ("for free at Haven." if cost_domars == 0 else f"at Haven for {cost_domars} Domars.")
        )
    else:
        item_name, reusable, restore_amt, working = _consume_matching_fuel_item(
            working, str(rig["fuel_kind"])
        )
        reusable_source = reusable
        consumed_item = None if reusable else item_name
        rig["fuel"] = max_fuel if restore_amt < 0 else min(max_fuel, fuel_before + restore_amt)
        source_mode = "inventory"
        if reusable:
            summary = (
                f"Recharged {rig['name']} ({fuel_before}/{max_fuel} -> {rig['fuel']}/{max_fuel}) "
                f"using reusable {item_name} (not consumed)."
            )
        else:
            summary = (
                f"Refueled {rig['name']} ({fuel_before}/{max_fuel} -> {rig['fuel']}/{max_fuel}) "
                f"consuming 1x {item_name}."
            )

    updated = sync_vehicle_into_character(working, rig, expedition=exp)
    return (
        {
            "refueled": True,
            "mode": source_mode,
            "vehicle_uid": rig["vehicle_uid"],
            "fuel_before": fuel_before,
            "fuel_after": int(rig["fuel"]),
            "max_fuel": max_fuel,
            "cost_domars": cost_domars,
            "consumed_item": consumed_item,
            "reusable_source": reusable_source,
            "vehicle": rig,
            "motor_pool": get_motor_pool_view(updated),
            "expedition": updated.expedition_state,
            "summary": summary,
        },
        updated,
    )


def repair_vehicle(
    character: CharacterSheet,
    vehicle_uid: str | None = None,
    *,
    tune_condition: bool = False,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Repair a vehicle at Haven for Domars or perform a field Jury-Rig repair (+1 watch)."""
    generator = rng if rng is not None else random.Random()
    working = character.model_copy(deep=True)
    pool = get_motor_pool_state(working)
    rig = copy.deepcopy(_find_rig_in_pool(pool, vehicle_uid))
    exp = copy.deepcopy(working.expedition_state) if isinstance(working.expedition_state, dict) else None
    if (
        isinstance(exp, dict)
        and isinstance(exp.get("active_vehicle"), dict)
        and str(exp["active_vehicle"].get("vehicle_uid") or "") == rig["vehicle_uid"]
    ):
        rig = _normalize_rig(exp["active_vehicle"]) or rig

    at_haven = is_explorer_at_haven(working)
    hull_before = int(rig["hull_hp"])
    cond_before = str(rig["condition"])
    status_before = str(rig["status"])

    if at_haven:
        needs_hull_or_shield = (
            hull_before < int(rig["max_hull_hp"])
            or int(rig["shield_hp"]) < int(rig["max_shield_hp"])
            or status_before == "broken_down"
        )
        can_tune = tune_condition and cond_before in _TUNE_COSTS
        if not needs_hull_or_shield and not can_tune:
            raise ValueError(f"{rig['name']} is already in top shape at Haven.")
        cost_domars = compute_vehicle_repair_cost(working, rig, tune_condition=tune_condition)
        if int(working.domars) < cost_domars:
            raise ValueError(
                f"Need {cost_domars} Domars to service {rig['name']} at Haven (you have {working.domars})."
            )
        working = working.model_copy(update={"domars": int(working.domars) - cost_domars})
        rig["hull_hp"] = int(rig["max_hull_hp"])
        rig["shield_hp"] = int(rig["max_shield_hp"])
        rig["status"] = "operational"
        if can_tune:
            rig["condition"] = _TUNE_COSTS[cond_before][0]
        updated = sync_vehicle_into_character(working, rig, expedition=exp)
        tune_note = (
            f" Condition tuned {cond_before} -> {rig['condition']}."
            if can_tune
            else ""
        )
        summary = (
            f"Serviced {rig['name']} at Haven for {cost_domars} Domars "
            f"(Hull {rig['hull_hp']}/{rig['max_hull_hp']}, Shields {rig['shield_hp']}/{rig['max_shield_hp']})."
            f"{tune_note}"
        )
        return (
            {
                "repaired": True,
                "mode": "haven",
                "cost_domars": cost_domars,
                "hull_before": hull_before,
                "hull_after": int(rig["hull_hp"]),
                "condition_before": cond_before,
                "condition_after": str(rig["condition"]),
                "vehicle": rig,
                "motor_pool": get_motor_pool_view(updated),
                "expedition": updated.expedition_state,
                "summary": summary,
            },
            updated,
        )

    # Field Jury-Rig Repair
    if exp is None:
        raise ValueError("Cannot perform field Jury-Rig repair without an active expedition.")
    if (
        not isinstance(exp.get("active_vehicle"), dict)
        or str(exp["active_vehicle"].get("vehicle_uid") or "") != rig["vehicle_uid"]
    ):
        raise ValueError("Only your currently deployed expedition vehicle can be field-repaired.")
    if status_before != "broken_down" and hull_before >= int(rig["max_hull_hp"]):
        raise ValueError(f"{rig['name']} is operational and at full hull HP.")

    day = int(exp.get("day", 1))
    watch = int(exp.get("watch", 1)) + 1
    if watch > 6:
        watch = 1
        day += 1
        _tick_res, working = tick_survival_day(None, working, days=1, rng=generator)
    exp["day"] = day
    exp["watch"] = watch
    exp["watch_label"] = _WATCH_LABELS.get(watch, "Morning")

    comp = get_active_companion_robot(working)
    comp_name = str(comp.get("name") or "").strip() if comp is not None else None
    if comp is not None:
        auto_success = True
        repaired = True
        rolls: list[int] = []
        raw_roll = 0
        in_mod = 0
        total = 0
    else:
        auto_success = False
        rolls = roll_individual(2, 6, rng=generator)
        raw_roll = sum(rolls)
        in_mod = _intelligence_jury_rig_modifier(int(working.attributes.intelligence))
        total = raw_roll + in_mod
        repaired = total >= 7

    if repaired:
        rig["status"] = "operational"
        rig["hull_hp"] = min(int(rig["max_hull_hp"]), hull_before + 4)
        if auto_success and comp_name:
            summary = (
                f"{comp_name} automatically jury-rigged {rig['name']} back online "
                f"(Hull {hull_before} -> {rig['hull_hp']}/{rig['max_hull_hp']}, +1 watch)."
            )
        else:
            summary = (
                f"Field Jury-Rig succeeded (2d6={raw_roll} {in_mod:+d} IN = {total} vs 7+): "
                f"{rig['name']} is back online (Hull {hull_before} -> {rig['hull_hp']}/{rig['max_hull_hp']}, +1 watch)."
            )
    else:
        summary = (
            f"Field Jury-Rig failed (2d6={raw_roll} {in_mod:+d} IN = {total} vs 7+): "
            f"{rig['name']} remains stalled (+1 watch)."
        )

    updated = sync_vehicle_into_character(working, rig, expedition=exp)
    return (
        {
            "repaired": repaired,
            "mode": "field_jury_rig",
            "auto_success": auto_success,
            "companion_name": comp_name,
            "rolls": rolls,
            "raw_roll": raw_roll,
            "in_modifier": in_mod,
            "total": total,
            "target": 7,
            "day": day,
            "watch": watch,
            "hull_before": hull_before,
            "hull_after": int(rig["hull_hp"]),
            "vehicle": rig,
            "motor_pool": get_motor_pool_view(updated),
            "expedition": updated.expedition_state,
            "summary": summary,
        },
        updated,
    )


# ---------------------------------------------------------------------------
# 4. Travel Sprint, Solar Recharge, Breakdown & Combat Shield Helpers
# ---------------------------------------------------------------------------


def can_vehicle_sprint_to_hex(
    vehicle: dict[str, Any] | None,
    expedition: dict[str, Any],
    cur_q: int,
    cur_r: int,
    target_q: int,
    target_r: int,
) -> tuple[bool, str]:
    """Validate whether ``vehicle`` can sprint 2 hexes to ``(target_q, target_r)``."""
    if not isinstance(vehicle, dict):
        return False, "No active vehicle deployed for 2-hex sprint."
    norm = _normalize_rig(vehicle)
    if norm is None:
        return False, "Invalid vehicle record."
    if norm["status"] == "broken_down" or norm["hull_hp"] <= 0:
        return False, f"{norm['name']} is broken down — perform a field Jury-Rig Repair first."
    if norm["fuel"] < 1:
        return False, f"{norm['name']} is out of fuel (requires 1 fuel to sprint)."
    dist = _hex_distance(cur_q, cur_r, target_q, target_r)
    if dist != 2:
        return False, f"Vehicle sprint only targets distance 2 hexes (got distance {dist})."

    target_hex = None
    for entry in expedition.get("hexes", []):
        if int(entry.get("q", 999)) == target_q and int(entry.get("r", 999)) == target_r:
            target_hex = entry
            break
    if target_hex is None:
        return False, f"Target hex ({target_q}, {target_r}) does not exist on this sector map."

    terrain = str(target_hex.get("terrain") or "clear").strip().lower()
    mode = norm["sprint_mode"]
    if mode == "cargo_only":
        return False, f"{norm['name']} is a cargo-only hauler and cannot sprint 2 hexes."
    if mode == "flight":
        return True, f"{norm['name']} airborne sprint cleared."
    if mode == "all_terrain":
        if terrain == "water_areas" and not norm["water_skim"]:
            return False, f"{norm['name']} cannot sprint across open water."
        return True, f"{norm['name']} all-terrain sprint cleared."
    if mode == "highway":
        if terrain not in _HIGHWAY_TERRAINS:
            return (
                False,
                f"{norm['name']} highway sprint requires clear, desert, or ruin hexes (not {terrain}).",
            )
        return True, f"{norm['name']} highway sprint cleared."
    return False, f"Unsupported sprint mode '{mode}'."


def compute_reachable_sprint_hexes(
    vehicle: dict[str, Any] | None,
    expedition: dict[str, Any] | None,
) -> list[list[int]]:
    """Return sorted ``[q, r]`` coordinates for all valid 2-hex sprint destinations."""
    if not isinstance(vehicle, dict) or not isinstance(expedition, dict):
        return []
    cur_q = int(expedition.get("current_q", 0))
    cur_r = int(expedition.get("current_r", 0))
    reachable: list[list[int]] = []
    for entry in expedition.get("hexes", []):
        tq = int(entry.get("q", 999))
        tr = int(entry.get("r", 999))
        ok, _reason = can_vehicle_sprint_to_hex(vehicle, expedition, cur_q, cur_r, tq, tr)
        if ok:
            reachable.append([tq, tr])
    reachable.sort(key=lambda pair: (pair[0], pair[1]))
    return reachable


def apply_vehicle_travel_step(
    vehicle: dict[str, Any],
    *,
    distance: int,
    target_terrain: str,
    weather_id: str | None,
    watch: int,
    rng: random.Random,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Apply fuel burn, daytime solar recharge, and Fair/Poor sprint breakdown risk."""
    rig = _normalize_rig(vehicle)
    if rig is None:
        return copy.deepcopy(vehicle), {
            "fuel_spent": 0,
            "solar_gained": 0,
            "broke_down": False,
            "breakdown_chance": 0.0,
        }

    fuel_spent = 0
    solar_gained = 0
    broke_down = False
    breakdown_chance = 0.0
    breakdown_roll: float | None = None
    terrain = str(target_terrain or "clear").strip().lower()
    weather_key = str(weather_id or "clear_sky").strip().lower()

    if rig["status"] != "broken_down" and distance >= 1:
        is_rough = terrain in _ROUGH_TERRAINS
        free_1hex = rig["fuel_kind"] in ("forage", "solar_atomic") and distance == 1
        if distance == 2 or (is_rough and not free_1hex):
            if rig["fuel"] > 0:
                rig["fuel"] -= 1
                fuel_spent = 1

        if (
            int(rig["solar_recharge"]) > 0
            and int(watch) in (2, 3, 4)
            and weather_key in _CLEAR_SOLAR_WEATHERS
        ):
            before = rig["fuel"]
            rig["fuel"] = min(int(rig["max_fuel"]), rig["fuel"] + int(rig["solar_recharge"]))
            solar_gained = rig["fuel"] - before

        if distance == 2:
            cond = rig["condition"]
            if cond == "Fair":
                breakdown_chance = 0.15
            elif cond in ("Poor", "Obviously Broken"):
                breakdown_chance = 0.30
            if breakdown_chance > 0.0:
                breakdown_roll = rng.random()
                if breakdown_roll < breakdown_chance:
                    rig["status"] = "broken_down"
                    rig["hull_hp"] = max(1, int(rig["hull_hp"]) - 2)
                    broke_down = True

    return rig, {
        "fuel_spent": fuel_spent,
        "solar_gained": solar_gained,
        "broke_down": broke_down,
        "breakdown_chance": breakdown_chance,
        "breakdown_roll": breakdown_roll,
    }


def build_combat_vehicle_context(
    character: CharacterSheet | None,
    expedition: dict[str, Any] | None = None,
    *,
    is_vault_delve: bool = False,
) -> dict[str, Any] | None:
    """Return combat shield/hull context for outdoor fights with an operational shielded rig."""
    if is_vault_delve or character is None:
        return None
    exp = expedition if isinstance(expedition, dict) else (
        character.expedition_state if isinstance(character.expedition_state, dict) else None
    )
    rig = get_active_vehicle(character, expedition=exp)
    if rig is None or rig["status"] != "operational":
        return None
    if int(rig["shield_hp"]) <= 0:
        return None
    return {
        "vehicle_uid": rig["vehicle_uid"],
        "catalog_id": rig["catalog_id"],
        "name": rig["name"],
        "icon_url": rig["icon_url"],
        "shield_hp": int(rig["shield_hp"]),
        "max_shield_hp": int(rig["max_shield_hp"]),
        "hull_hp": int(rig["hull_hp"]),
        "max_hull_hp": int(rig["max_hull_hp"]),
        "rad_sealed": bool(rig["rad_sealed"]),
    }
