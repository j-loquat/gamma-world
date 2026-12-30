"""Gamma World 1e Artifact & Equipment rules, salvage, and flowchart engine."""

from __future__ import annotations

import hashlib
import json
import random
import re
from pathlib import Path
from typing import Any

from app.engine.characters import CharacterSheet, InventoryItem, default_campaign_stats
from app.engine.data_store import GameData
from app.engine.dice import parse_and_roll, roll_dice, roll_individual
from app.engine.equipment import equip_item_on_character, get_outfitter_catalog
from app.engine.experience import get_artifact_identification_xp, get_experience_status
from app.engine.inventory_state import (
    InventoryConflictError,
    generate_item_uid,
    is_explorer_at_haven,
    resolve_inventory_target,
    validate_domar_addition,
)
from app.engine.solo_campaign import get_active_campaign_modifiers
from app.engine.world_lore import refresh_explorer_titles

_DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"

MYSTERY_ITEM_IMAGE_URL = "/assets/images/items/mystery-relic.webp"
ROBOT_ITEM_IMAGE_URL = "/assets/images/ui/web/workshop-hero.webp"


def _with_item_image(item: dict[str, Any]) -> dict[str, Any]:
    """Return a shallow copy of an artifact dict enriched with WebP icon URL and 1978 p.42 XP."""
    enriched = dict(item)
    if not enriched.get("image_url"):
        if enriched.get("category") == "robotic_units":
            enriched["image_url"] = ROBOT_ITEM_IMAGE_URL
        elif enriched.get("id"):
            enriched["image_url"] = f"/assets/images/items/{enriched['id']}.webp"
    if "identification_xp" not in enriched:
        enriched["identification_xp"] = get_artifact_identification_xp(
            str(enriched.get("id") or enriched.get("name") or ""),
            enriched.get("category"),
        )
    return enriched

# Known direct catalog matches on the 1d100 salvage table (excluding lookalikes
# such as roll 96, which is a time capsule that merely resembles a neutron bomb).
_SALVAGE_ITEM_LINKS: dict[int, str] = {
    90: "mark-v-blaster",
}

_CATEGORY_LABELS: dict[str, str] = {
    "pistols": "Pistols",
    "rifles": "Rifles",
    "energy_weapons": "Other Energy Weapons",
    "grenades": "Grenades",
    "bombs_and_missiles": "Bombs & Missiles",
    "armor": "Armor",
    "vehicles": "Vehicles",
    "misc_energy_devices": "Miscellaneous Energy Devices",
    "robotic_units": "Robotic Units",
    "medical_equipment": "Medical Equipment",
}

_CHART_COMPLEXITY_NOTES: dict[str, str] = {
    "A": "a handful of simple studs, levers, or grip-triggers",
    "B": "a dense cluster of dials, recessed indicators, ports, and multi-stage switches",
    "C": "an intimidating array of glass view-plates, silent arrays of runes, and deeply nested controls",
}

_CATEGORY_PHYSICAL_CUES: dict[str, str] = {
    "pistols": "a compact, single-handed metallic grip-and-barrel relic with a recessed trigger guard and smooth housing",
    "rifles": "a long two-handed tube-and-stock relic with angled sights, cooling ribs, and a shoulder brace",
    "energy_weapons": "a balanced close-quarters haft or hilt fitted with insulated grips and metallic emitter edges",
    "grenades": "a palm-sized canister or ribbed ovoid fitted with a ring-pin, collar switch, or recessed thumb-stud",
    "bombs_and_missiles": "a heavy, utilitarian metal casing, sphere, or finned cylinder marked with faded warning bands",
    "armor": "rigid articulated shells, sealed seams, and padded straps sized for a human-shaped frame",
    "vehicles": "a massive enclosed hull or chassis with seating wells, steering yokes, and sealed cowlings",
    "misc_energy_devices": "a smooth pre-Collapse tool casing with clasps, lenses, ports, or braided leads",
    "robotic_units": "a jointed metallic chassis with sensor domes, manipulator limbs, and riveted access hatches",
    "medical_equipment": "a clean, pale-finished canister, glass ampoule, injector tube, or clinical cradle marked with faded symbols",
}

_CONDITION_WEAR_CUES: dict[str, str] = {
    "Obviously Broken": "cracked along its seams, scorched or dented, with loose inner pieces rattling when tilted",
    "Poor": "heavily pitted with rust and grime, with stiff switches and clouded glass surfaces",
    "Fair": "weathered and scratched from centuries in the ruins, yet its seams remain mostly intact",
    "Good": "surprisingly well-preserved beneath a thin coat of dust, with crisp markings and solid fittings",
    "Excellent": "nearly spotless, its alloy sheen bright and its toggles moving with crisp resistance",
    "Perfect": "uncannily pristine, as if sealed away moments before the Shadow Years, emitting a faint stillness",
}

_CHART_C_ROBOTS: frozenset[str] = frozenset(
    {
        "permanent-cybernetic-installation",
        "think-tank",
    }
)

_CANONICAL_CONDITIONS: tuple[tuple[str, int, float], ...] = (
    ("Obviously Broken", 0, 0.15),
    ("Poor", 20, 0.40),
    ("Fair", 40, 0.70),
    ("Good", 60, 1.0),
    ("Excellent", 80, 1.35),
    ("Perfect", 100, 1.75),
)

_CONDITION_CHANCE_MAP: dict[str, int] = {
    label: chance for label, chance, _ in _CANONICAL_CONDITIONS
}
_CONDITION_MULTIPLIER_MAP: dict[str, float] = {
    label: mult for label, _, mult in _CANONICAL_CONDITIONS
}
_CONDITION_LOWER_MAP: dict[str, str] = {
    label.lower(): label for label, _, _ in _CANONICAL_CONDITIONS
}
_REPAIR_NEXT_CONDITION: dict[str, str] = {
    "Obviously Broken": "Poor",
    "Poor": "Fair",
    "Fair": "Good",
    "Good": "Excellent",
}

_CATEGORY_BASE_DOMARS: dict[str, int] = {
    "grenades": 35,
    "medical_equipment": 55,
    "misc_energy_devices": 75,
    "energy_weapons": 110,
    "pistols": 120,
    "armor": 150,
    "rifles": 180,
    "bombs_and_missiles": 200,
    "robotic_units": 400,
    "vehicles": 600,
}
_DEFAULT_BASE_DOMARS = 60

_CHART_VALUE_MULTIPLIERS: dict[str, float] = {
    "A": 1.0,
    "B": 1.35,
    "C": 1.8,
}

_EQUIPPABLE_WEAPON_CATEGORIES: frozenset[str] = frozenset(
    {"pistols", "rifles", "energy_weapons"}
)
_EQUIPPABLE_ARMOR_CATEGORIES: frozenset[str] = frozenset({"armor"})
_KNOWN_SUPPLY_NAMES_LOWER: frozenset[str] = frozenset(
    {
        "medi-kit",
        "medikit",
        "medical kit",
        "trail rations",
        "field antidote",
        "antidote",
        "cur-in dose",
        "anti-radiation serum",
        "stim dose",
    }
)

_CONDITION_LABEL_RE = re.compile(
    r"\b(obviously\s+broken|poor|fair|good|excellent|perfect)\b",
    re.IGNORECASE,
)
_PERCENT_WORKS_RE = re.compile(
    r"(?:\(\s*(\d{1,3})\s*%\s*(?:works)?\s*\)|\b(\d{1,3})\s*%\s*works\b)",
    re.IGNORECASE,
)
_CHART_LABEL_RE = re.compile(r"\bchart\s*([ABC])\b", re.IGNORECASE)
_CHART_COMPLEXITY_LABELS: dict[str, str] = {
    "A": "Simple (Chart A)",
    "B": "Intermediate (Chart B)",
    "C": "Complex (Chart C)",
}


def _load_default_artifacts() -> dict[str, Any]:
    raw = (_DEFAULT_DATA_DIR / "artifacts.json").read_text(encoding="utf-8")
    return json.loads(raw)


def _load_default_charts() -> dict[str, Any]:
    raw = (_DEFAULT_DATA_DIR / "artifact_charts.json").read_text(encoding="utf-8")
    return json.loads(raw)


def _extract_artifacts_dict(data: GameData | dict[str, Any] | None) -> dict[str, Any]:
    if data is None:
        return _load_default_artifacts()
    if isinstance(data, GameData):
        if data.artifacts is None:
            return _load_default_artifacts()
        return data.artifacts
    return data


def _extract_charts_dict(data: GameData | dict[str, Any] | None) -> dict[str, Any]:
    if data is None:
        return _load_default_charts()
    if isinstance(data, GameData):
        if data.artifact_charts is None:
            return _load_default_charts()
        return data.artifact_charts
    return data


def _resolve_rng(rng: random.Random | None) -> random.Random:
    return rng if rng is not None else random.Random()


def compute_intelligence_modifier(
    in_score: int,
    has_genius_capability: bool = False,
    has_molecular_understanding: bool = False,
    chart_id: str | None = None,
    archive_hearth_bonus: int = 0,
    crt_probe_modifier: int = 0,
) -> dict[str, Any]:
    """Compute 1E artifact examination diagram roll modifiers.

    Gamma World 1e rules:
    - Intelligence > 15: -1 per point above 15 (favorable, lowers 1d10 roll).
    - Intelligence < 7: +1 per point below 7 (penalty, raises 1d10 roll).
    - Scientific Genius Capability mutation: additional -1 on diagram rolls.
    - Molecular Understanding mutation: instantly identifies Chart A artifacts,
      and grants -2 on Charts B and C.
    - Archive Hearth Rank 2+ (Haven Bench): optional -1 roll bonus on Charts B and C.
    - Retro-CRT diagnostic probe: bounded -1 (locked) to +1 (static interference).
    """
    if in_score < 1 or in_score > 30:
        raise ValueError(f"Intelligence score must be between 1 and 30, got {in_score}")

    if in_score > 15:
        in_mod = -(in_score - 15)
    elif in_score < 7:
        in_mod = 7 - in_score
    else:
        in_mod = 0

    norm_chart = (chart_id or "").strip().upper()
    genius_mod = -1 if has_genius_capability else 0
    auto_identify = bool(has_molecular_understanding and norm_chart == "A")
    molecular_mod = -2 if (has_molecular_understanding and norm_chart != "A") else 0
    hearth_mod = int(archive_hearth_bonus) if norm_chart in ("B", "C") else 0
    crt_mod = max(-1, min(1, int(crt_probe_modifier)))
    return {
        "in_modifier": in_mod,
        "genius_modifier": genius_mod,
        "molecular_modifier": molecular_mod,
        "archive_hearth_bonus": hearth_mod,
        "crt_probe_modifier": crt_mod,
        "auto_identify": auto_identify,
        "total_modifier": in_mod + genius_mod + molecular_mod + hearth_mod + crt_mod,
    }


def roll_artifact_condition(
    rng: random.Random | GameData | dict[str, Any] | None = None,
    data: GameData | dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Roll 2d6 on the 1E Artifact Condition Table."""
    # Support both roll_artifact_condition(rng) and roll_artifact_condition(data, rng=...)
    if isinstance(rng, (GameData, dict)):
        actual_data: GameData | dict[str, Any] | None = rng
        actual_rng: random.Random | None = data if isinstance(data, random.Random) else None
    else:
        actual_data = data
        actual_rng = rng

    artifacts_data = _extract_artifacts_dict(actual_data)
    condition_table: list[dict[str, Any]] = artifacts_data["condition_table"]

    dice = roll_individual(2, 6, rng=_resolve_rng(actual_rng))
    total = sum(dice)

    for row in condition_table:
        if row["min"] <= total <= row["max"]:
            return {
                "roll": total,
                "dice": dice,
                "condition": row["condition"],
                "chance_of_functioning": row["chance_of_functioning"],
            }

    raise ValueError(f"Condition roll {total} did not match any table row")


def _find_matching_catalog_item(
    salvage_entry: dict[str, Any],
    items: list[dict[str, Any]],
) -> dict[str, Any] | None:
    roll_num = int(salvage_entry["roll"])
    if roll_num in _SALVAGE_ITEM_LINKS:
        target_id = _SALVAGE_ITEM_LINKS[roll_num]
        for item in items:
            if item["id"] == target_id:
                return dict(item)

    desc_lower = str(salvage_entry.get("description", "")).lower()
    if "looks like" in desc_lower:
        return None

    for item in items:
        item_name = str(item["name"]).lower()
        if item_name and item_name in desc_lower:
            return dict(item)
    return None


def roll_salvage(
    rng: random.Random | GameData | dict[str, Any] | None = None,
    data: GameData | dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Roll 1d100 on the 1E Salvage Table and resolve any matching catalog item."""
    if isinstance(rng, (GameData, dict)):
        actual_data: GameData | dict[str, Any] | None = rng
        actual_rng: random.Random | None = data if isinstance(data, random.Random) else None
    else:
        actual_data = data
        actual_rng = rng

    generator = _resolve_rng(actual_rng)
    artifacts_data = _extract_artifacts_dict(actual_data)
    salvage_table: list[dict[str, Any]] = artifacts_data["salvage_table"]
    items: list[dict[str, Any]] = artifacts_data["items"]

    roll_val = roll_dice(1, 100, rng=generator)
    entry = next((row for row in salvage_table if int(row["roll"]) == roll_val), None)
    if entry is None:
        raise ValueError(f"Salvage roll {roll_val} not found in salvage_table")

    matched_item = _find_matching_catalog_item(entry, items)
    if matched_item is not None:
        matched_item = _with_item_image(matched_item)
    condition = roll_artifact_condition(rng=generator, data=artifacts_data)

    return {
        "roll": roll_val,
        "description": entry["description"],
        "matched_item": matched_item,
        "condition": condition,
        "mystery_image_url": MYSTERY_ITEM_IMAGE_URL,
    }


def _resolve_robotic_unit(
    entry: dict[str, Any],
    data: GameData | dict[str, Any] | None,
) -> dict[str, Any]:
    robot_id = str(entry.get("robot_id") or entry["name"].lower().replace(" ", "-"))
    chart = "C" if robot_id in _CHART_C_ROBOTS else "B"

    if isinstance(data, GameData) and isinstance(data.robots, dict):
        robot_list = data.robots.get("robots") or data.robots.get("units") or []
        for robot in robot_list:
            if robot.get("id") == robot_id or robot.get("name") == entry["name"]:
                return {
                    "id": robot_id,
                    "name": robot.get("name", entry["name"]),
                    "category": "robotic_units",
                    "chart": robot.get("chart", chart),
                    "weapon_class": None,
                    "armor_class": robot.get("armor_class"),
                    "power_source": robot.get("power_source", "Broadcast / Atomic"),
                    "shots_or_duration": None,
                    "range": None,
                    "damage": robot.get("attacks"),
                    "weight_or_notes": robot.get("role") or "Robotic unit",
                    "description": robot.get(
                        "description",
                        f"Ancient robotic unit ({entry['name']}).",
                    ),
                }

    return {
        "id": robot_id,
        "name": entry["name"],
        "category": "robotic_units",
        "chart": chart,
        "weapon_class": None,
        "armor_class": None,
        "power_source": "Broadcast / Atomic",
        "shots_or_duration": None,
        "range": None,
        "damage": None,
        "weight_or_notes": "Robotic unit",
        "description": f"Ancient robotic unit ({entry['name']}).",
    }


def roll_random_artifact(
    data: GameData | dict[str, Any] | None,
    category: str | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Roll a random artifact from ``roll_tables`` and return full item + 2d6 condition."""
    generator = _resolve_rng(rng)
    artifacts_data = _extract_artifacts_dict(data)
    roll_tables: dict[str, Any] = artifacts_data["roll_tables"]
    items_by_id: dict[str, dict[str, Any]] = {
        item["id"]: item for item in artifacts_data["items"]
    }

    category_roll: int | None = None
    if category:
        chosen_category = category.strip().lower()
        if chosen_category == "artifact_category" or chosen_category not in roll_tables:
            valid = sorted(k for k in roll_tables if k != "artifact_category")
            raise ValueError(
                f"Unknown artifact category '{category}'. Valid categories: {', '.join(valid)}"
            )
        cat_label = _CATEGORY_LABELS.get(chosen_category, chosen_category)
    else:
        cat_table = roll_tables["artifact_category"]
        cat_dice = parse_and_roll(cat_table["die"], rng=generator)
        category_roll = cat_dice.total
        cat_entry = next(
            (
                row
                for row in cat_table["entries"]
                if row["min"] <= category_roll <= row["max"]
            ),
            None,
        )
        if cat_entry is None:
            raise ValueError(f"Category roll {category_roll} did not match any category")
        chosen_category = cat_entry["category"]
        cat_label = cat_entry.get("label") or _CATEGORY_LABELS.get(chosen_category, chosen_category)

    sub_table = roll_tables[chosen_category]
    item_roll = parse_and_roll(sub_table["die"], rng=generator)
    sub_entry = next(
        (row for row in sub_table["entries"] if int(row["roll"]) == item_roll.total),
        None,
    )
    if sub_entry is None:
        raise ValueError(
            f"Subtable roll {item_roll.total} not found in category '{chosen_category}'"
        )

    if "item_id" in sub_entry and sub_entry["item_id"] in items_by_id:
        item_dict = _with_item_image(items_by_id[sub_entry["item_id"]])
    elif "robot_id" in sub_entry:
        item_dict = _with_item_image(_resolve_robotic_unit(sub_entry, data))
    else:
        raise ValueError(f"Catalog item for entry '{sub_entry['name']}' not found")

    condition = roll_artifact_condition(rng=generator, data=artifacts_data)

    return {
        "category": chosen_category,
        "category_label": cat_label,
        "category_roll": category_roll,
        "item_die": sub_table["die"],
        "item_roll": item_roll.total,
        "item": item_dict,
        "condition": condition,
        "mystery_image_url": MYSTERY_ITEM_IMAGE_URL,
    }


def list_artifacts(
    data: GameData | dict[str, Any] | None,
    category: str | None = None,
    query: str | None = None,
) -> list[dict[str, Any]]:
    """List catalog artifacts filtered optionally by category and search query."""
    artifacts_data = _extract_artifacts_dict(data)
    items: list[dict[str, Any]] = artifacts_data["items"]

    cat_filter = category.strip().lower() if category else None
    q_filter = query.strip().lower() if query else None

    results: list[dict[str, Any]] = []
    for item in items:
        if cat_filter and str(item.get("category", "")).lower() != cat_filter:
            continue
        if q_filter:
            haystack = " ".join(
                str(item.get(field) or "")
                for field in (
                    "id",
                    "name",
                    "category",
                    "chart",
                    "power_source",
                    "damage",
                    "range",
                    "weight_or_notes",
                    "description",
                )
            ).lower()
            if q_filter not in haystack:
                continue
        results.append(_with_item_image(item))
    return results


def list_artifact_categories(data: GameData | dict[str, Any] | None) -> list[dict[str, Any]]:
    """Return ordered artifact categories with display labels and catalog item counts."""
    artifacts_data = _extract_artifacts_dict(data)
    counts: dict[str, int] = {}
    order: list[str] = []
    for item in artifacts_data["items"]:
        cat = str(item["category"])
        if cat not in counts:
            counts[cat] = 0
            order.append(cat)
        counts[cat] += 1

    return [
        {
            "id": cat,
            "label": _CATEGORY_LABELS.get(cat, cat.replace("_", " ").title()),
            "count": counts[cat],
        }
        for cat in order
    ]


def list_common_items(data: GameData | dict[str, Any] | None) -> list[dict[str, Any]]:
    """Return the 1E Common Items Trade Values list (Domars & Gold)."""
    artifacts_data = _extract_artifacts_dict(data)
    return [dict(row) for row in artifacts_data["common_items"]]


def get_currency_exchange(data: GameData | dict[str, Any] | None) -> dict[str, Any]:
    """Return currency exchange metadata (5 domars = 1 gold)."""
    artifacts_data = _extract_artifacts_dict(data)
    return dict(artifacts_data["currency_exchange"])


def get_artifact_by_name_or_id(
    data: GameData | dict[str, Any] | None,
    identifier: str,
) -> dict[str, Any] | None:
    """Resolve an artifact from the catalog by exact id or case-insensitive name."""
    target = identifier.strip().lower()
    if not target:
        return None
    artifacts_data = _extract_artifacts_dict(data)
    for item in artifacts_data["items"]:
        if str(item["id"]).lower() == target or str(item["name"]).lower() == target:
            return _with_item_image(item)
    return None


def get_charts_metadata(data: GameData | dict[str, Any] | None) -> dict[str, Any]:
    """Return Charts A, B, and C definitions plus 1E examination rules."""
    charts_data = _extract_charts_dict(data)
    return {
        "source": charts_data.get("source", ""),
        "rules": dict(charts_data.get("rules", {})),
        "charts": charts_data["charts"],
        "mystery_image_url": MYSTERY_ITEM_IMAGE_URL,
    }


def start_examination(
    data: GameData | dict[str, Any] | None,
    chart_id: str,
    in_score: int = 10,
    has_genius_capability: bool = False,
    has_molecular_understanding: bool = False,
) -> dict[str, Any]:
    """Initialize an interactive artifact examination session on Chart A, B, or C."""
    charts_data = _extract_charts_dict(data)
    normalized_chart = chart_id.strip().upper()
    charts = charts_data["charts"]
    if normalized_chart not in charts:
        raise ValueError(f"Unknown examination chart '{chart_id}'. Expected A, B, or C.")

    chart = charts[normalized_chart]
    start_id = chart["start_node"]
    start_node = chart["nodes"][start_id]
    mods = compute_intelligence_modifier(
        in_score,
        has_genius_capability=has_genius_capability,
        has_molecular_understanding=has_molecular_understanding,
        chart_id=normalized_chart,
    )

    return {
        "chart_id": normalized_chart,
        "chart_title": chart["title"],
        "current_node": start_id,
        "node_label": start_node["label"],
        "node_shape": start_node["shape"],
        "node_prompt": start_node["prompt"],
        "in_score": in_score,
        "has_genius_capability": has_genius_capability,
        "has_molecular_understanding": has_molecular_understanding,
        "in_modifier": mods["in_modifier"],
        "genius_modifier": mods["genius_modifier"],
        "molecular_modifier": mods["molecular_modifier"],
        "auto_identify": mods["auto_identify"],
        "modifier": mods["total_modifier"],
        "terminal": bool(start_node.get("terminal", False)),
        "outcome": None,
        "trail": [start_id],
        "mystery_image_url": MYSTERY_ITEM_IMAGE_URL,
        "log": [
            f"Began examination on {chart['title']} at {start_node['label']} "
            f"(IN {in_score}, modifier {mods['total_modifier']:+d})."
        ],
    }


def step_examination(
    data: GameData | dict[str, Any] | None,
    chart_id: str,
    current_node: str,
    in_score: int,
    has_genius_capability: bool = False,
    has_molecular_understanding: bool = False,
    rng: random.Random | None = None,
    *,
    archive_hearth_bonus: int = 0,
    crt_probe_modifier: int = 0,
) -> dict[str, Any]:
    """Execute one 1d10 step on Examination Chart A, B, or C."""
    charts_data = _extract_charts_dict(data)
    normalized_chart = chart_id.strip().upper()
    charts = charts_data["charts"]
    if normalized_chart not in charts:
        raise ValueError(f"Unknown examination chart '{chart_id}'. Expected A, B, or C.")

    chart = charts[normalized_chart]
    nodes = chart["nodes"]
    if current_node not in nodes:
        raise ValueError(f"Unknown node '{current_node}' on Chart {normalized_chart}")

    node = nodes[current_node]
    if node.get("terminal", False):
        raise ValueError(
            f"Node '{current_node}' ({node['label']}) on Chart {normalized_chart} is terminal"
        )

    mods = compute_intelligence_modifier(
        in_score,
        has_genius_capability=has_genius_capability,
        has_molecular_understanding=has_molecular_understanding,
        chart_id=normalized_chart,
        archive_hearth_bonus=archive_hearth_bonus,
        crt_probe_modifier=crt_probe_modifier,
    )

    if mods["auto_identify"] and "F" in nodes:
        final_node = nodes["F"]
        return {
            "chart_id": normalized_chart,
            "from_node": current_node,
            "from_label": node["label"],
            "raw_roll": 1,
            "in_score": in_score,
            "has_genius_capability": has_genius_capability,
            "has_molecular_understanding": has_molecular_understanding,
            "in_modifier": mods["in_modifier"],
            "genius_modifier": mods["genius_modifier"],
            "molecular_modifier": mods["molecular_modifier"],
            "archive_hearth_bonus": mods["archive_hearth_bonus"],
            "crt_probe_modifier": mods["crt_probe_modifier"],
            "modifier": mods["total_modifier"],
            "adjusted_roll": 1,
            "outcome": "figured_out",
            "effect": "Molecular Understanding instantly deciphers this Chart A artifact!",
            "next_node": "F",
            "next_label": final_node["label"],
            "next_shape": final_node["shape"],
            "next_prompt": final_node["prompt"],
            "terminal": True,
            "mishap_short_out_chance_percent": None,
            "log_entry": (
                f"[Chart {normalized_chart} · Molecular Understanding] "
                "Instantly deduced internal workings — artifact figured out!"
            ),
        }

    apply_mod = bool(node.get("apply_in_modifier", True))
    total_mod = mods["total_modifier"] if apply_mod else 0

    raw_roll = roll_dice(1, 10, rng=_resolve_rng(rng))
    outcomes: list[dict[str, Any]] = node["outcomes"]
    min_bound = min(int(o["min"]) for o in outcomes)
    max_bound = max(int(o["max"]) for o in outcomes)
    adjusted_roll = max(min_bound, min(max_bound, raw_roll + total_mod))

    matched = next(
        (o for o in outcomes if int(o["min"]) <= adjusted_roll <= int(o["max"])),
        None,
    )
    if matched is None:
        raise ValueError(
            f"Adjusted roll {adjusted_roll} did not match any outcome at "
            f"Chart {normalized_chart} node '{current_node}'"
        )

    next_node_id = str(matched["next_node"])
    next_node = nodes[next_node_id]
    terminal = bool(next_node.get("terminal", False))
    outcome = str(matched.get("result") or next_node.get("result") or "advance")

    mod_parts: list[str] = []
    if mods["in_modifier"] != 0:
        mod_parts.append(f"IN {mods['in_modifier']:+d}")
    if mods["genius_modifier"] != 0:
        mod_parts.append(f"Genius {mods['genius_modifier']:+d}")
    if mods["molecular_modifier"] != 0:
        mod_parts.append(f"Molecular {mods['molecular_modifier']:+d}")
    if mods["archive_hearth_bonus"] != 0:
        mod_parts.append(f"Archive Hearth {mods['archive_hearth_bonus']:+d}")
    if mods["crt_probe_modifier"] != 0:
        mod_parts.append(f"CRT Probe {mods['crt_probe_modifier']:+d}")
    mod_summary = ", ".join(mod_parts) if mod_parts else "mod +0"

    log_entry = (
        f"[Chart {normalized_chart} · {node['label']}] Rolled 1d10={raw_roll} "
        f"({mod_summary}) -> {adjusted_roll}: {matched['effect']}"
    )

    short_out_chance: int | None = None
    if outcome == "mishap":
        short_out_chance = int(
            charts_data.get("rules", {}).get("inoperative_short_out_chance_percent", 10)
        )

    return {
        "chart_id": normalized_chart,
        "from_node": current_node,
        "from_label": node["label"],
        "raw_roll": raw_roll,
        "in_score": in_score,
        "has_genius_capability": has_genius_capability,
        "has_molecular_understanding": has_molecular_understanding,
        "in_modifier": mods["in_modifier"],
        "genius_modifier": mods["genius_modifier"],
        "molecular_modifier": mods["molecular_modifier"],
        "archive_hearth_bonus": mods["archive_hearth_bonus"],
        "crt_probe_modifier": mods["crt_probe_modifier"],
        "modifier": total_mod,
        "adjusted_roll": adjusted_roll,
        "outcome": outcome,
        "effect": matched["effect"],
        "next_node": next_node_id,
        "next_label": next_node["label"],
        "next_shape": next_node["shape"],
        "next_prompt": next_node["prompt"],
        "terminal": terminal,
        "mishap_short_out_chance_percent": short_out_chance,
        "log_entry": log_entry,
    }


def _extract_condition_label(condition: dict[str, Any] | str | None) -> str:
    if condition is None:
        return "Fair"
    if isinstance(condition, dict):
        return str(condition.get("condition") or "Fair")
    cleaned = condition.strip()
    return cleaned if cleaned else "Fair"


def build_mystery_artifact_prompt(
    item: dict[str, Any],
    condition: dict[str, Any] | str | None = None,
) -> str:
    """Build a 2471 tribal-perspective prompt describing an Ancient relic without spoilers.

    The returned prompt intentionally omits the artifact's modern name and
    technical function so Referees can paste it into an AI assistant or read
    from it without spoiling what the gadget actually is.
    """
    category = str(item.get("category") or "misc_energy_devices").lower()
    chart = str(item.get("chart") or "A").upper()
    condition_label = _extract_condition_label(condition)

    physical_cue = _CATEGORY_PHYSICAL_CUES.get(
        category,
        "an unfamiliar pre-Collapse metallic artifact with smooth seams and enigmatic fittings",
    )
    complexity_cue = _CHART_COMPLEXITY_NOTES.get(
        chart,
        _CHART_COMPLEXITY_NOTES["A"],
    )
    wear_cue = _CONDITION_WEAR_CUES.get(
        condition_label,
        f"showing signs of '{condition_label}' preservation after centuries in the ruins",
    )

    extra_clues: list[str] = []
    if item.get("power_source") and str(item["power_source"]).lower() not in ("none", "n/a"):
        extra_clues.append("a recessed hatch or slot that looks meant to hold an Ancient power brick or cylinder")
    if item.get("armor_class") is not None:
        extra_clues.append("layered rigid plates and clasps that look meant to be worn over the body")
    if item.get("weapon_class") is not None:
        extra_clues.append("an obvious forward-facing emitter, muzzle, or striking end")

    clue_lines = [
        f"- Silhouette & form: {physical_cue}.",
        f"- Controls & markings: {complexity_cue}.",
        f"- Physical state ({condition_label}): {wear_cue}.",
    ]
    for clue in extra_clues:
        clue_lines.append(f"- Notable detail: {clue}.")

    clues_block = "\n".join(clue_lines)

    return (
        "You are a Gamma World 1st Edition Referee narrating a discovery in the year 2471.\n"
        "A band of wasteland tribal scavengers has just pulled an Ancient relic from the ruins.\n\n"
        "Describe this object in 1 short, vivid read-aloud paragraph strictly through the eyes "
        "of someone who has never seen pre-Collapse technology:\n"
        f"{clues_block}\n\n"
        "Rules for your description:\n"
        "1. Focus purely on weight, texture, smell, colors, shapes, strange symbols, and faint sounds.\n"
        "2. Do NOT use modern 20th-to-24th-century technical names or reveal what the object does.\n"
        "3. End with a subtle tactile detail that invites a curious explorer to poke a stud, "
        "twist a dial, or test a latch."
    )


def _condition_label_from_percentage(pct: int) -> str:
    if pct <= 0:
        return "Obviously Broken"
    if pct <= 20:
        return "Poor"
    if pct <= 40:
        return "Fair"
    if pct <= 60:
        return "Good"
    if pct <= 80:
        return "Excellent"
    return "Perfect"


def parse_condition_from_notes(notes: str) -> tuple[str | None, int | None]:
    """Parse canonical 1978 condition label and functioning percentage from InventoryItem.notes."""
    if not notes or not isinstance(notes, str):
        return (None, None)

    label: str | None = None
    label_match = _CONDITION_LABEL_RE.search(notes)
    if label_match:
        normalized_key = " ".join(label_match.group(1).lower().split())
        label = _CONDITION_LOWER_MAP.get(normalized_key)

    pct: int | None = None
    pct_match = _PERCENT_WORKS_RE.search(notes)
    if pct_match:
        raw_num = pct_match.group(1) or pct_match.group(2)
        if raw_num is not None:
            parsed_pct = int(raw_num)
            if 0 <= parsed_pct <= 100:
                pct = parsed_pct

    if label is not None and pct is not None:
        return (label, pct)
    if label is not None:
        return (label, _CONDITION_CHANCE_MAP[label])
    if pct is not None:
        return (_condition_label_from_percentage(pct), pct)
    return (None, None)


def _normalize_condition(condition: dict[str, Any] | str | None) -> tuple[str, int]:
    if isinstance(condition, dict):
        raw_label = condition.get("condition")
        raw_chance = condition.get("chance_of_functioning")
        norm_label, default_pct = _normalize_condition(
            str(raw_label) if raw_label is not None else "Fair"
        )
        if isinstance(raw_chance, int) and 0 <= raw_chance <= 100:
            return (norm_label, raw_chance)
        return (norm_label, default_pct)

    if isinstance(condition, str):
        cleaned = " ".join(condition.strip().lower().split())
        if cleaned in _CONDITION_LOWER_MAP:
            canonical = _CONDITION_LOWER_MAP[cleaned]
            return (canonical, _CONDITION_CHANCE_MAP[canonical])
        if cleaned == "broken":
            return ("Obviously Broken", 0)
        parsed_label, parsed_pct = parse_condition_from_notes(condition)
        if parsed_label is not None:
            return (
                parsed_label,
                parsed_pct if parsed_pct is not None else _CONDITION_CHANCE_MAP[parsed_label],
            )

    return ("Fair", _CONDITION_CHANCE_MAP["Fair"])


def estimate_artifact_domar_value(
    item: dict[str, Any],
    condition: str = "Fair",
) -> dict[str, Any]:
    """Estimate 1978 Gamma World Domar trade, purchase, and repair values for an artifact."""
    norm_cond, pct = _normalize_condition(condition)
    category = str(item.get("category") or "").strip().lower()
    chart = str(item.get("chart") or "A").strip().upper()

    cat_base = _CATEGORY_BASE_DOMARS.get(category, _DEFAULT_BASE_DOMARS)
    chart_mult = _CHART_VALUE_MULTIPLIERS.get(chart, 1.0)
    cond_mult = _CONDITION_MULTIPLIER_MAP.get(norm_cond, 0.70)

    base = round(cat_base * chart_mult)
    val = base * cond_mult

    return {
        "item_id": item.get("id"),
        "name": item.get("name"),
        "condition": norm_cond,
        "condition_chance": pct,
        "base_domars": base,
        "sell_domars": max(5, round(val * 0.65)),
        "buy_domars": max(10, round(val * 1.15)),
        "repair_domars": max(10, round(base * 0.25)),
    }


def get_trading_post_catalog(
    data: GameData | dict[str, Any] | None,
) -> dict[str, Any]:
    """Return the Wasteland Trading Post catalog with common gear, priced artifacts, and exchange rates."""
    enriched_artifacts: list[dict[str, Any]] = []
    for item in list_artifacts(data):
        pricing = estimate_artifact_domar_value(item, condition="Good")
        enriched = dict(item)
        enriched["condition"] = "Good"
        enriched["condition_chance"] = pricing["condition_chance"]
        enriched["base_domars"] = pricing["base_domars"]
        enriched["sell_domars"] = pricing["sell_domars"]
        enriched["buy_domars"] = pricing["buy_domars"]
        enriched["repair_domars"] = pricing["repair_domars"]
        enriched_artifacts.append(enriched)

    return {
        "common_items": list_common_items(data),
        "artifacts": enriched_artifacts,
        "currency_exchange": get_currency_exchange(data),
    }


def _build_identified_artifact_notes(
    item: dict[str, Any],
    condition: str,
    condition_chance: int,
    *,
    include_shots: bool = True,
) -> str:
    chart = str(item.get("chart") or "A").strip().upper()
    note = f"Chart {chart} · {condition} ({condition_chance}% works)"
    if include_shots:
        shots = item.get("shots_or_duration")
        if shots:
            note = f"{note} · {shots}"
    return note[:500]


def _decrement_inventory_slot(inventory: list[InventoryItem], index: int) -> str:
    slot = inventory[index]
    removed_name = slot.name
    if slot.quantity > 1:
        inventory[index] = slot.model_copy(update={"quantity": slot.quantity - 1})
    else:
        inventory.pop(index)
    return removed_name


def _lookup_artifact_max_shots(data: GameData, artifact: dict[str, Any]) -> int | None:
    """Look up canonical max_shots for an artifact weapon in the outfitter catalog."""
    artifact_id = str(artifact.get("id") or "").strip().lower()
    if not artifact_id:
        return None
    catalog = get_outfitter_catalog(data)
    for weapon in catalog.get("artifact_weapons", []):
        if str(weapon.get("id") or "").strip().lower() == artifact_id:
            raw_max = weapon.get("max_shots")
            if raw_max is None:
                return None
            return max(0, int(raw_max))
    return None


def _stack_inventory_item(
    inventory: list[InventoryItem],
    name: str,
    notes: str = "",
    quantity: int = 1,
    catalog_id: str = "",
    shots_remaining: int | None = None,
    max_shots: int | None = None,
    item_condition: str = "",
    allow_stack: bool = True,
) -> None:
    norm_name = name.strip().lower()
    norm_notes = notes.strip()
    norm_catalog_id = catalog_id.strip()
    norm_condition = item_condition.strip()
    if allow_stack:
        for idx, entry in enumerate(inventory):
            if entry.relic_artifact_id.strip():
                continue
            if (
                entry.name.strip().lower() == norm_name
                and entry.notes.strip() == norm_notes
                and entry.catalog_id.strip() == norm_catalog_id
                and entry.shots_remaining == shots_remaining
                and entry.max_shots == max_shots
                and entry.item_condition.strip() == norm_condition
            ):
                inventory[idx] = entry.model_copy(update={"quantity": entry.quantity + quantity})
                return
    inventory.append(
        InventoryItem(
            name=name,
            quantity=quantity,
            notes=notes[:500],
            item_uid=generate_item_uid("inv"),
            catalog_id=norm_catalog_id[:120],
            shots_remaining=shots_remaining,
            max_shots=max_shots,
            item_condition=norm_condition[:80],
        )
    )


def _find_common_item(
    data: GameData | dict[str, Any] | None,
    item_name: str,
) -> dict[str, Any] | None:
    target = item_name.strip().lower()
    if not target:
        return None
    for row in list_common_items(data):
        if str(row.get("item", "")).strip().lower() == target:
            return row
    return None


def _upgrade_condition_in_notes(
    notes: str,
    item: dict[str, Any],
    new_cond: str,
    new_pct: int,
) -> str:
    raw = (notes or "").strip()
    if not raw:
        return _build_identified_artifact_notes(item, new_cond, new_pct, include_shots=True)

    has_label = _CONDITION_LABEL_RE.search(raw) is not None
    has_pct = _PERCENT_WORKS_RE.search(raw) is not None

    updated = raw
    if has_label and has_pct:
        updated = _CONDITION_LABEL_RE.sub(new_cond, updated, count=1)
        updated = _PERCENT_WORKS_RE.sub(f"({new_pct}% works)", updated, count=1)
    elif has_label:
        updated = _CONDITION_LABEL_RE.sub(f"{new_cond} ({new_pct}% works)", updated, count=1)
    elif has_pct:
        updated = _PERCENT_WORKS_RE.sub(f"{new_cond} ({new_pct}% works)", updated, count=1)
    else:
        updated = f"{updated} · {new_cond} ({new_pct}% works)"

    return updated[:500]


def _is_unidentified_relic_name(name: str) -> bool:
    """Return True if an inventory item name represents an unidentified/cloaked Ancient relic."""
    lower = (name or "").strip().lower()
    if not lower:
        return False
    return lower.startswith("unidentified ancient relic") or (
        "unidentified" in lower and "relic" in lower
    )


def _is_legacy_mystery_relic_slot(
    entry: InventoryItem,
    data: GameData | dict[str, Any] | None,
) -> bool:
    """Allow legacy mystery-description slots (e.g. 'Ribbed Palm Canister' with bare condition notes)."""
    name = (entry.name or "").strip()
    if not name:
        return False
    if name.lower() in _KNOWN_SUPPLY_NAMES_LOWER:
        return False
    if get_artifact_by_name_or_id(data, name) is not None:
        return False
    if _find_common_item(data, name) is not None:
        return False
    return (entry.notes or "").strip().lower() in _CONDITION_LOWER_MAP


def is_cloaked_relic_item(
    entry: InventoryItem,
    data: GameData | dict[str, Any] | None = None,
) -> bool:
    """Return True iff an inventory slot represents an owned cloaked Unidentified Ancient Relic."""
    if entry.quantity <= 0:
        return False
    if (entry.relic_artifact_id or "").strip():
        return True
    if _is_unidentified_relic_name(entry.name):
        return True
    if "examine in artifact lab" in (entry.notes or "").lower():
        return True
    if data is not None and _is_legacy_mystery_relic_slot(entry, data):
        return True
    return False


def _extract_chart_from_relic_text(name: str, notes: str) -> str | None:
    for text in (name, notes):
        match = _CHART_LABEL_RE.search(text or "")
        if match:
            return match.group(1).upper()
    return None


def _resolve_artifact_including_robots(
    data: GameData | dict[str, Any] | None,
    identifier: str,
) -> dict[str, Any] | None:
    found = get_artifact_by_name_or_id(data, identifier)
    if found is not None:
        return found
    target = (identifier or "").strip().lower()
    if not target:
        return None
    artifacts_data = _extract_artifacts_dict(data)
    robot_entries = (
        artifacts_data.get("roll_tables", {})
        .get("robotic_units", {})
        .get("entries", [])
    )
    for entry in robot_entries:
        if (
            str(entry.get("robot_id", "")).strip().lower() == target
            or str(entry.get("name", "")).strip().lower() == target
        ):
            return _with_item_image(_resolve_robotic_unit(entry, data))
    return None


def resolve_or_lock_relic_identity(
    character: CharacterSheet,
    data: GameData,
    inventory_index: int | None = None,
    *,
    item_uid: str | None = None,
    expected_revision: int | None = None,
) -> tuple[dict[str, Any], dict[str, Any], CharacterSheet, bool]:
    """Validate an owned cloaked relic, deterministically lock its true identity if legacy, and return non-spoiler info.

    Returns ``(public_non_spoiler_info, revealed_artifact_payload, updated_character, persisted_change)``.
    """
    resolved_idx = resolve_inventory_target(
        character,
        inventory_index=inventory_index,
        item_uid=item_uid,
        expected_revision=expected_revision,
    )
    slot = character.inventory[resolved_idx]
    if not is_cloaked_relic_item(slot, data):
        raise ValueError(
            f"Inventory item '{slot.name}' at index {resolved_idx} is not an Unidentified Ancient Relic."
        )

    artifacts_data = _extract_artifacts_dict(data)
    items: list[dict[str, Any]] = list(artifacts_data.get("items", []))
    if not items:
        raise ValueError("Artifact catalog is empty.")

    seed_material = (
        f"{character.id or character.name}|{resolved_idx}|{slot.name.strip()}|{slot.notes.strip()}"
    ).encode("utf-8")
    det_seed = int.from_bytes(hashlib.sha256(seed_material).digest()[:8], "big")
    det_rng = random.Random(det_seed)

    artifact: dict[str, Any] | None = None
    locked_id = (slot.relic_artifact_id or "").strip()
    if locked_id:
        artifact = _resolve_artifact_including_robots(data, locked_id)

    if artifact is None:
        # Check if legacy notes embed an explicit catalog artifact name
        notes_lower = (slot.notes or "").strip().lower()
        if notes_lower:
            for candidate in sorted(items, key=lambda x: len(str(x.get("name") or "")), reverse=True):
                cand_name = str(candidate.get("name") or "").strip().lower()
                if cand_name and re.search(rf"(?<!\w){re.escape(cand_name)}(?!\w)", notes_lower):
                    artifact = _with_item_image(candidate)
                    break

    if artifact is None:
        preferred_chart = (
            (slot.relic_chart or "").strip().upper()
            or _extract_chart_from_relic_text(slot.name, slot.notes)
        )
        chart_pool = (
            [
                item
                for item in items
                if str(item.get("chart") or "A").strip().upper() == preferred_chart
            ]
            if preferred_chart in ("A", "B", "C")
            else []
        )
        pool = sorted(chart_pool or items, key=lambda x: str(x.get("id") or ""))
        artifact = _with_item_image(det_rng.choice(pool))

    true_chart = str(
        artifact.get("chart")
        or slot.relic_chart
        or _extract_chart_from_relic_text(slot.name, slot.notes)
        or "A"
    ).strip().upper()
    if true_chart not in ("A", "B", "C"):
        true_chart = "A"

    if (slot.relic_condition or "").strip():
        norm_cond, pct = _normalize_condition(slot.relic_condition)
    else:
        parsed_cond, parsed_pct = parse_condition_from_notes(slot.notes)
        if parsed_cond is not None:
            norm_cond = parsed_cond
            pct = parsed_pct if parsed_pct is not None else _CONDITION_CHANCE_MAP[parsed_cond]
        else:
            rolled_cond = roll_artifact_condition(rng=det_rng, data=data)
            norm_cond = str(rolled_cond["condition"])
            pct = int(rolled_cond["chance_of_functioning"])

    artifact_id = str(artifact["id"]).strip()
    changed = (
        slot.relic_artifact_id != artifact_id
        or slot.relic_condition != norm_cond
        or slot.relic_chart != true_chart
    )
    updated_character = character
    if changed:
        new_inventory = [entry.model_copy() for entry in character.inventory]
        new_inventory[resolved_idx] = slot.model_copy(
            update={
                "relic_artifact_id": artifact_id[:120],
                "relic_condition": norm_cond[:80],
                "relic_chart": true_chart[:8],
            }
        )
        updated_character = character.model_copy(update={"inventory": new_inventory})

    mut_names = {
        m.name.strip().lower()
        for m in (*updated_character.physical_mutations, *updated_character.mental_mutations)
        if not m.is_defect
    }
    has_genius = any("genius capability" in n for n in mut_names)
    has_molecular = any("molecular understanding" in n for n in mut_names)

    mystery_prompt = build_mystery_artifact_prompt(artifact, condition=norm_cond)
    complexity = _CHART_COMPLEXITY_LABELS.get(true_chart, f"Chart {true_chart}")

    public_info: dict[str, Any] = {
        "inventory_index": resolved_idx,
        "item_uid": slot.item_uid,
        "inventory_revision": int(updated_character.inventory_revision),
        "relic_examined": bool(slot.relic_examined),
        "relic_label": slot.name,
        "chart": true_chart,
        "condition": norm_cond,
        "condition_chance": pct,
        "complexity": complexity,
        "mystery_prompt": mystery_prompt,
        "intelligence": int(updated_character.attributes.intelligence),
        "has_genius_capability": has_genius,
        "has_molecular_understanding": has_molecular,
        "locked": True,
    }
    revealed_payload: dict[str, Any] = {
        **artifact,
        "condition": norm_cond,
        "condition_chance": pct,
        "identification_xp": int(
            artifact.get("identification_xp")
            if artifact.get("identification_xp") is not None
            else get_artifact_identification_xp(artifact_id, artifact.get("category"))
        ),
    }
    return public_info, revealed_payload, updated_character, changed


def mark_relic_examined(
    character: CharacterSheet,
    data: GameData,
    inventory_index: int | None = None,
    *,
    item_uid: str | None = None,
    expected_revision: int | None = None,
) -> tuple[CharacterSheet, int, str]:
    """Validate and lock an owned relic, then mark it examined after reaching terminal F."""
    public_info, _revealed, updated_character, _changed = resolve_or_lock_relic_identity(
        character,
        data,
        inventory_index=inventory_index,
        item_uid=item_uid,
        expected_revision=expected_revision,
    )
    resolved_idx = int(public_info["inventory_index"])
    slot = updated_character.inventory[resolved_idx]
    if not slot.relic_examined:
        new_inventory = [entry.model_copy() for entry in updated_character.inventory]
        new_inventory[resolved_idx] = slot.model_copy(update={"relic_examined": True})
        updated_character = updated_character.model_copy(update={"inventory": new_inventory})
    return updated_character, resolved_idx, slot.item_uid


def _with_condition_note(existing_notes: str, condition: str, pct: int) -> str:
    """Preserve 'Condition: <cond> (<pct>% works)' cleanly inside equipped weapon/armor notes."""
    cond_tag = f"Condition: {condition} ({pct}% works)"
    cleaned = (existing_notes or "").strip()
    if not cleaned:
        return cond_tag[:500]
    if cond_tag.lower() in cleaned.lower():
        return cleaned[:500]
    return f"{cond_tag} · {cleaned}"[:500]


def resolve_identified_relic_on_character(
    character: CharacterSheet,
    data: GameData,
    item_id_or_name: str,
    condition: str = "Fair",
    action: str = "stash",
    inventory_index: int | None = None,
    relic_name: str | None = None,
    expected_relic_name: str | None = None,
    award_xp: bool = True,
    referee_override: bool = False,
    require_inventory_index: bool = False,
    *,
    item_uid: str | None = None,
    expected_revision: int | None = None,
    require_examined: bool = True,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Resolve an identified artifact on a character sheet via stash, equip, or sell."""
    item = _resolve_artifact_including_robots(data, item_id_or_name)
    if item is None:
        raise ValueError(f"Unknown artifact: {item_id_or_name!r}")

    norm_action = action.strip().lower()
    if norm_action not in ("stash", "equip", "sell"):
        raise ValueError(
            f"Unsupported claim action {action!r}. Expected 'stash', 'equip', or 'sell'."
        )

    if (
        expected_revision is not None
        and int(character.inventory_revision) != int(expected_revision)
    ):
        raise InventoryConflictError(
            "Inventory changed since this view loaded (stale inventory revision). "
            "Refresh and try again."
        )

    cleaned_uid = (item_uid or "").strip()
    if (
        require_inventory_index
        and not referee_override
        and inventory_index is None
        and not cleaned_uid
    ):
        raise ValueError(
            "An owned Unidentified Ancient Relic (item_uid or inventory_index) is required "
            "to claim identified loot."
        )

    norm_cond, pct = _normalize_condition(condition)
    inventory = [entry.model_copy() for entry in character.inventory]

    missing_relic_msg = (
        "That unidentified relic is no longer in this explorer's inventory "
        "(it may already have been claimed or belong to another explorer)."
    )
    effective_expected = (expected_relic_name or "").strip() or (relic_name or "").strip()
    replaced_relic: str | None = None
    target_idx: int | None = None

    if cleaned_uid:
        target_idx = resolve_inventory_target(
            character,
            item_uid=cleaned_uid,
            expected_revision=expected_revision,
        )
        if (
            effective_expected
            and inventory[target_idx].name.strip().lower() != effective_expected.lower()
        ):
            raise InventoryConflictError(
                "Inventory slot contents changed since this view loaded. Refresh and try again."
            )
    elif inventory_index is not None or effective_expected:
        if effective_expected:
            expected_lower = effective_expected.lower()
            if (
                inventory_index is not None
                and 0 <= inventory_index < len(inventory)
                and inventory[inventory_index].name.strip().lower() == expected_lower
            ):
                target_idx = inventory_index
            else:
                for idx, entry in enumerate(inventory):
                    if entry.name.strip().lower() == expected_lower:
                        target_idx = idx
                        break
            if target_idx is None:
                raise ValueError(missing_relic_msg)
        else:
            assert inventory_index is not None
            if not (0 <= inventory_index < len(inventory)):
                raise ValueError(missing_relic_msg)
            slot_entry = inventory[inventory_index]
            if is_cloaked_relic_item(slot_entry, data):
                target_idx = inventory_index
            else:
                raise ValueError(missing_relic_msg)
    elif not referee_override:
        for idx, entry in enumerate(inventory):
            if _is_unidentified_relic_name(entry.name) or (entry.relic_artifact_id or "").strip():
                target_idx = idx
                break

    if target_idx is not None:
        target_slot = inventory[target_idx]
        if not referee_override:
            if not is_cloaked_relic_item(target_slot, data):
                raise ValueError(missing_relic_msg)
            if require_examined and not bool(target_slot.relic_examined):
                raise ValueError(
                    "This unidentified relic has not been successfully examined yet. "
                    "Complete its examination chart before claiming."
                )
            locked_id = (target_slot.relic_artifact_id or "").strip().lower()
            if locked_id and str(item["id"]).strip().lower() != locked_id:
                raise ValueError(
                    f"Claimed artifact '{item['name']}' does not match this relic's locked identity."
                )
            locked_cond = (target_slot.relic_condition or "").strip()
            if locked_cond:
                norm_cond, pct = _normalize_condition(locked_cond)

    if norm_action == "sell" and not referee_override and not is_explorer_at_haven(character):
        raise ValueError(
            "Explorer is deployed away from Haven Outpost. "
            "Return to Haven (0, 0) to sell artifacts."
        )

    if target_idx is not None:
        replaced_relic = _decrement_inventory_slot(inventory, target_idx)

    resolved_action = norm_action
    domars_earned = 0
    fallback_stashed = False
    stowed_previous_armor: str | None = None
    cond_tag = f"Condition: {norm_cond} ({pct}% works)"
    updated_character = character.model_copy(update={"inventory": inventory})

    if norm_action == "stash":
        notes = _build_identified_artifact_notes(item, norm_cond, pct, include_shots=True)
        art_max_shots = _lookup_artifact_max_shots(data, item)
        _stack_inventory_item(
            inventory,
            str(item["name"]),
            notes=notes,
            quantity=1,
            catalog_id=str(item["id"]),
            shots_remaining=art_max_shots,
            max_shots=art_max_shots,
            item_condition=cond_tag,
        )
        updated_character = character.model_copy(update={"inventory": inventory})
        message = (
            f"Identified and stashed {item['name']} ({norm_cond}, {pct}% works) "
            f"into {character.name or 'explorer'}'s inventory."
        )
    elif norm_action == "equip":
        category = str(item.get("category") or "").strip().lower()
        equip_mode: str | None = None
        if category in _EQUIPPABLE_WEAPON_CATEGORIES and item.get("weapon_class") is not None:
            equip_mode = "equip_weapon"
        elif category in _EQUIPPABLE_ARMOR_CATEGORIES and item.get("armor_class") is not None:
            equip_mode = "equip_armor"

        equipped_ok = False
        if equip_mode is not None:
            previous_armor_name = (
                updated_character.equipped_armor.name
                if (equip_mode == "equip_armor" and updated_character.equipped_armor is not None)
                else None
            )
            try:
                updated_character = equip_item_on_character(
                    updated_character,
                    data,
                    item_id=str(item["id"]),
                    action=equip_mode,
                    spend_domars=False,
                )
                equipped_ok = True
                if previous_armor_name is not None:
                    stowed_previous_armor = previous_armor_name
            except ValueError:
                equipped_ok = False

        if equipped_ok:
            item_id_str = str(item["id"])
            if equip_mode == "equip_weapon":
                patched_weapons = [
                    (
                        w.model_copy(
                            update={
                                "notes": _with_condition_note(w.notes, norm_cond, pct),
                                "condition_label": cond_tag,
                            }
                        )
                        if w.id == item_id_str
                        else w
                    )
                    for w in updated_character.equipped_weapons
                ]
                updated_character = updated_character.model_copy(
                    update={"equipped_weapons": patched_weapons}
                )
            elif equip_mode == "equip_armor" and updated_character.equipped_armor is not None:
                patched_armor = updated_character.equipped_armor.model_copy(
                    update={
                        "notes": _with_condition_note(
                            updated_character.equipped_armor.notes, norm_cond, pct
                        ),
                        "condition_label": cond_tag,
                    }
                )
                updated_character = updated_character.model_copy(
                    update={"equipped_armor": patched_armor}
                )
            stow_suffix = (
                f" Previously worn {stowed_previous_armor} was stowed safely in pack."
                if stowed_previous_armor
                else ""
            )
            message = (
                f"Identified and equipped {item['name']} ({norm_cond}, {pct}% works) "
                f"onto {character.name or 'explorer'}.{stow_suffix}"
            )
        else:
            notes = _build_identified_artifact_notes(item, norm_cond, pct, include_shots=True)
            art_max_shots = _lookup_artifact_max_shots(data, item)
            _stack_inventory_item(
                inventory,
                str(item["name"]),
                notes=notes,
                quantity=1,
                catalog_id=str(item["id"]),
                shots_remaining=art_max_shots,
                max_shots=art_max_shots,
                item_condition=cond_tag,
            )
            updated_character = character.model_copy(update={"inventory": inventory})
            resolved_action = "stash"
            fallback_stashed = True
            cat_label = _CATEGORY_LABELS.get(
                category, category.replace("_", " ").title() or "artifact"
            )
            message = (
                f"{item['name']} ({cat_label}) cannot be equipped directly; "
                f"stashed into inventory instead ({norm_cond}, {pct}% works)."
            )
    else:
        valuation = estimate_artifact_domar_value(item, condition=norm_cond)
        domars_earned = int(valuation["sell_domars"])
        new_domars = validate_domar_addition(
            character.domars, domars_earned, context="Artifact sale"
        )
        updated_character = character.model_copy(
            update={
                "inventory": inventory,
                "domars": new_domars,
            }
        )
        message = (
            f"Sold identified {item['name']} ({norm_cond}, {pct}% works) "
            f"for {domars_earned} domars."
        )

    xp_awarded = (
        get_artifact_identification_xp(str(item["id"]), item.get("category"))
        if award_xp
        else 0
    )
    if xp_awarded > 0:
        updated_character = updated_character.model_copy(
            update={"xp": min(10_000_000, updated_character.xp + xp_awarded)}
        )

    # Update persistent campaign stats, campaign journal, and explorer titles
    stats = {**default_campaign_stats(), **(updated_character.campaign_stats or {})}
    stats["relics_identified"] = int(stats.get("relics_identified", 0)) + 1
    if domars_earned > 0:
        stats["domars_earned"] = int(stats.get("domars_earned", 0)) + domars_earned

    exp_state = (
        updated_character.expedition_state
        if isinstance(updated_character.expedition_state, dict)
        else None
    )
    j_day = int(exp_state.get("day", 1)) if exp_state else 1
    j_watch = int(exp_state.get("watch", 1)) if exp_state else 1
    j_watch_labels = {1: "Dawn", 2: "Morning", 3: "Midday", 4: "Afternoon", 5: "Dusk", 6: "Night"}
    j_hex = (
        f"({int(exp_state.get('current_q', 0))}, {int(exp_state.get('current_r', 0))})"
        if exp_state
        else "(0, 0)"
    )
    import uuid as _uuid

    xp_part = f" (+{xp_awarded} XP)" if xp_awarded > 0 else ""
    journal_entry = {
        "id": f"jrnl-{_uuid.uuid4().hex[:8]}",
        "day": j_day,
        "watch": j_watch,
        "watch_label": j_watch_labels.get(j_watch, "Dawn"),
        "hex_coord": j_hex,
        "terrain": "clear",
        "event_type": "artifact",
        "title": f"Identified Relic: {item['name']}",
        "flavor": (
            f"At the Artifact Bench, {updated_character.name or 'Explorer'} deciphers the pre-Cataclysm "
            f"workings of {item['name']} ({norm_cond}, {pct}% works)."
        ),
        "mechanics": f"{message}{xp_part}",
    }
    updated_journal = [journal_entry, *list(updated_character.campaign_journal or [])][:120]
    updated_character = refresh_explorer_titles(
        updated_character.model_copy(
            deep=True,
            update={
                "inventory_revision": character.inventory_revision + 1,
                "campaign_stats": stats,
                "campaign_journal": updated_journal,
            },
        )
    )

    experience_status = get_experience_status(updated_character)

    result: dict[str, Any] = {
        "action": norm_action,
        "resolved_action": resolved_action,
        "item": item,
        "condition": norm_cond,
        "condition_chance": pct,
        "domars_earned": domars_earned,
        "new_domars": updated_character.domars,
        "xp_awarded": xp_awarded,
        "new_xp": updated_character.xp,
        "experience_status": experience_status,
        "replaced_relic": replaced_relic,
        "fallback_stashed": fallback_stashed,
        "message": message,
    }
    return result, updated_character


def trade_item_on_character(
    character: CharacterSheet,
    data: GameData,
    action: str,
    item_name: str | None = None,
    inventory_index: int | None = None,
    quantity: int = 1,
    *,
    item_uid: str | None = None,
    expected_revision: int | None = None,
    referee_override: bool = False,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Execute a Wasteland Trading Post transaction on a character sheet."""
    norm_action = action.strip().lower()
    if norm_action not in (
        "buy_common",
        "buy_artifact",
        "sell_inventory",
        "repair_inventory",
        "convert_gold",
    ):
        raise ValueError(
            f"Unsupported trade action {action!r}. Expected one of: "
            "buy_common, buy_artifact, sell_inventory, repair_inventory, convert_gold."
        )

    if quantity < 1:
        raise ValueError(f"Quantity must be at least 1, got {quantity}.")

    if not referee_override and not is_explorer_at_haven(character):
        raise ValueError(
            "Explorer is deployed away from Haven Outpost. "
            "Return to Haven (0, 0) to trade, repair, or exchange gold."
        )

    if (
        expected_revision is not None
        and int(character.inventory_revision) != int(expected_revision)
    ):
        raise InventoryConflictError(
            "Inventory changed since this view loaded (stale inventory revision). "
            "Refresh and try again."
        )

    inventory = [entry.model_copy() for entry in character.inventory]
    domars_delta = 0
    new_condition: str | None = None
    resolved_item_name: str | None = None

    if norm_action == "buy_common":
        if not item_name or not item_name.strip():
            raise ValueError("item_name is required for buy_common.")
        common = _find_common_item(data, item_name)
        if common is None:
            raise ValueError(f"Unknown common item: {item_name!r}")

        unit_cost = int(common["domars"])
        total_cost = unit_cost * quantity
        if character.domars < total_cost:
            raise ValueError(
                f"Insufficient Domars: {quantity}x {common['item']} costs {total_cost} domars, "
                f"character only has {character.domars}."
            )

        domars_delta = -total_cost
        resolved_item_name = str(common["item"])
        _stack_inventory_item(
            inventory,
            resolved_item_name,
            notes=f"Trading post gear ({unit_cost} domars)",
            quantity=quantity,
        )
        updated_character = character.model_copy(
            update={
                "domars": character.domars - total_cost,
                "inventory": inventory,
                "inventory_revision": character.inventory_revision + 1,
            }
        )
        message = f"Bought {quantity}x {resolved_item_name} for {total_cost} domars."

    elif norm_action == "buy_artifact":
        if not item_name or not item_name.strip():
            raise ValueError("item_name is required for buy_artifact.")
        artifact = get_artifact_by_name_or_id(data, item_name)
        if artifact is None:
            raise ValueError(f"Unknown artifact: {item_name!r}")

        pricing = estimate_artifact_domar_value(artifact, condition="Good")
        base_unit_cost = int(pricing["buy_domars"])
        camp_mods = get_active_campaign_modifiers(character)
        buy_mult = float(camp_mods["artifact_buy_mult"])
        unit_cost = base_unit_cost if abs(buy_mult - 1.0) < 1e-9 else max(1, round(base_unit_cost * buy_mult))
        total_cost = unit_cost * quantity
        if character.domars < total_cost:
            raise ValueError(
                f"Insufficient Domars: {quantity}x {artifact['name']} costs {total_cost} domars, "
                f"character only has {character.domars}."
            )

        domars_delta = -total_cost
        resolved_item_name = str(artifact["name"])
        art_max_shots = _lookup_artifact_max_shots(data, artifact)
        notes = _build_identified_artifact_notes(artifact, "Good", 60, include_shots=False)
        _stack_inventory_item(
            inventory,
            resolved_item_name,
            notes=notes,
            quantity=quantity,
            catalog_id=str(artifact["id"]),
            shots_remaining=art_max_shots,
            max_shots=art_max_shots,
            item_condition="Condition: Good (60% works)",
        )
        updated_character = character.model_copy(
            update={
                "domars": character.domars - total_cost,
                "inventory": inventory,
                "inventory_revision": character.inventory_revision + 1,
            }
        )
        surcharge_note = " (Restorationist Archive Dig +15% surcharge)" if camp_mods["has_restorationist_dig"] else ""
        message = (
            f"Bought {quantity}x {resolved_item_name} (Good, 60% works) for {total_cost} domars{surcharge_note}."
        )

    elif norm_action == "sell_inventory":
        target_idx = resolve_inventory_target(
            character,
            inventory_index=inventory_index,
            item_uid=item_uid,
            expected_revision=expected_revision,
        )
        slot = inventory[target_idx]
        if slot.quantity <= 0:
            raise ValueError(f"Inventory slot '{slot.name}' has no items to sell.")

        sell_qty = max(1, min(quantity, slot.quantity))
        resolved_item_name = slot.name

        artifact = get_artifact_by_name_or_id(data, slot.name)
        if artifact is not None:
            parsed_cond, _ = parse_condition_from_notes(slot.item_condition or slot.notes)
            if parsed_cond is None:
                parsed_cond, _ = parse_condition_from_notes(slot.notes)
            cond = parsed_cond or "Fair"
            unit_price = int(estimate_artifact_domar_value(artifact, condition=cond)["sell_domars"])
        else:
            common = _find_common_item(data, slot.name)
            if common is not None:
                unit_price = max(1, round(int(common["domars"]) * 0.5))
            else:
                unit_price = 5

        earned = unit_price * sell_qty
        new_domars = validate_domar_addition(
            character.domars, earned, context="Selling inventory item"
        )
        if slot.quantity > sell_qty:
            inventory[target_idx] = slot.model_copy(
                update={"quantity": slot.quantity - sell_qty}
            )
        else:
            inventory.pop(target_idx)

        domars_delta = earned
        updated_character = character.model_copy(
            update={
                "domars": new_domars,
                "inventory": inventory,
                "inventory_revision": character.inventory_revision + 1,
            }
        )
        message = f"Sold {sell_qty}x {resolved_item_name} for {earned} domars."

    elif norm_action == "repair_inventory":
        target_idx = resolve_inventory_target(
            character,
            inventory_index=inventory_index,
            item_uid=item_uid,
            expected_revision=expected_revision,
        )
        slot = inventory[target_idx]
        if slot.quantity <= 0:
            raise ValueError(f"Inventory slot '{slot.name}' has no items to repair.")

        artifact = get_artifact_by_name_or_id(data, slot.name)
        if artifact is None:
            raise ValueError(f"'{slot.name}' is not a repairable ancient artifact.")

        parsed_cond, _ = parse_condition_from_notes(slot.item_condition or slot.notes)
        if parsed_cond is None:
            parsed_cond, _ = parse_condition_from_notes(slot.notes)
        current_cond = parsed_cond or "Fair"
        if current_cond in ("Excellent", "Perfect"):
            raise ValueError(
                f"'{slot.name}' is already in {current_cond} condition and cannot be repaired further."
            )

        next_cond = _REPAIR_NEXT_CONDITION.get(current_cond)
        if next_cond is None:
            raise ValueError(f"'{slot.name}' in condition '{current_cond}' cannot be repaired.")

        next_pct = _CONDITION_CHANCE_MAP[next_cond]
        base_repair_cost = int(
            estimate_artifact_domar_value(artifact, condition=current_cond)["repair_domars"]
        )
        camp_mods = get_active_campaign_modifiers(character)
        repair_mult = float(camp_mods["artifact_repair_mult"])
        repair_cost = (
            base_repair_cost
            if abs(repair_mult - 1.0) < 1e-9
            else max(1, round(base_repair_cost * repair_mult))
        )
        if character.domars < repair_cost:
            raise ValueError(
                f"Insufficient Domars: repairing {slot.name} costs {repair_cost} domars, "
                f"character only has {character.domars}."
            )

        updated_notes = _upgrade_condition_in_notes(slot.notes, artifact, next_cond, next_pct)
        new_cond_tag = f"Condition: {next_cond} ({next_pct}% works)"
        if slot.quantity > 1:
            inventory[target_idx] = slot.model_copy(update={"quantity": slot.quantity - 1})
            _stack_inventory_item(
                inventory,
                slot.name,
                notes=updated_notes,
                quantity=1,
                catalog_id=slot.catalog_id,
                shots_remaining=slot.shots_remaining,
                max_shots=slot.max_shots,
                item_condition=new_cond_tag,
            )
        else:
            merged_idx: int | None = None
            norm_name = slot.name.strip().lower()
            norm_notes = updated_notes.strip()
            norm_catalog_id = slot.catalog_id.strip()
            for idx, entry in enumerate(inventory):
                if idx == target_idx or entry.relic_artifact_id.strip():
                    continue
                if (
                    entry.name.strip().lower() == norm_name
                    and entry.notes.strip() == norm_notes
                    and entry.catalog_id.strip() == norm_catalog_id
                    and entry.shots_remaining == slot.shots_remaining
                    and entry.max_shots == slot.max_shots
                    and entry.item_condition.strip() == new_cond_tag
                ):
                    merged_idx = idx
                    break
            if merged_idx is not None:
                target_entry = inventory[merged_idx]
                inventory[merged_idx] = target_entry.model_copy(
                    update={"quantity": target_entry.quantity + 1}
                )
                inventory.pop(target_idx)
            else:
                inventory[target_idx] = slot.model_copy(
                    update={
                        "notes": updated_notes,
                        "item_condition": new_cond_tag,
                        "catalog_id": slot.catalog_id,
                        "shots_remaining": slot.shots_remaining,
                        "max_shots": slot.max_shots,
                    }
                )

        domars_delta = -repair_cost
        resolved_item_name = slot.name
        new_condition = next_cond
        updated_character = character.model_copy(
            update={
                "domars": character.domars - repair_cost,
                "inventory": inventory,
                "inventory_revision": character.inventory_revision + 1,
            }
        )
        discount_note = (
            f" (Solar Bench Rank {camp_mods['solar_bench_rank']} discount)"
            if repair_cost < base_repair_cost
            else ""
        )
        message = (
            f"Repaired {slot.name} from {current_cond} to {next_cond} ({next_pct}% works) "
            f"for {repair_cost} domars{discount_note}."
        )

    else:
        if character.gold < quantity:
            raise ValueError(
                f"Insufficient Gold: cannot convert {quantity} gold, "
                f"character only has {character.gold}."
            )
        exchange = get_currency_exchange(data)
        rate = int(exchange.get("domars_per_gold", 5))
        domars_gained = quantity * rate
        new_domars = validate_domar_addition(
            character.domars, domars_gained, context="Gold conversion"
        )
        domars_delta = domars_gained
        resolved_item_name = "Gold"
        updated_character = character.model_copy(
            update={
                "domars": new_domars,
                "gold": character.gold - quantity,
            }
        )
        message = (
            f"Converted {quantity} gold into {domars_gained} domars "
            f"(rate: {rate} domars per gold)."
        )

    result: dict[str, Any] = {
        "action": norm_action,
        "message": message,
        "domars_delta": domars_delta,
        "new_domars": updated_character.domars,
        "new_gold": updated_character.gold,
        "item_name": resolved_item_name,
        "new_condition": new_condition,
    }
    return result, updated_character
