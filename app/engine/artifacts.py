"""Gamma World 1e Artifact & Equipment rules, salvage, and flowchart engine."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from app.engine.data_store import GameData
from app.engine.dice import parse_and_roll, roll_dice, roll_individual

_DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
_CACHED_ARTIFACTS: dict[str, Any] | None = None
_CACHED_CHARTS: dict[str, Any] | None = None

MYSTERY_ITEM_IMAGE_URL = "/assets/images/items/mystery-relic.webp"
ROBOT_ITEM_IMAGE_URL = "/assets/images/ui/web/workshop-hero.webp"


def _with_item_image(item: dict[str, Any]) -> dict[str, Any]:
    """Return a shallow copy of an artifact dict enriched with its WebP icon URL."""
    enriched = dict(item)
    if not enriched.get("image_url"):
        if enriched.get("category") == "robotic_units":
            enriched["image_url"] = ROBOT_ITEM_IMAGE_URL
        elif enriched.get("id"):
            enriched["image_url"] = f"/assets/images/items/{enriched['id']}.webp"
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


def _load_default_artifacts() -> dict[str, Any]:
    global _CACHED_ARTIFACTS
    if _CACHED_ARTIFACTS is None:
        raw = (_DEFAULT_DATA_DIR / "artifacts.json").read_text(encoding="utf-8")
        _CACHED_ARTIFACTS = json.loads(raw)
    return _CACHED_ARTIFACTS


def _load_default_charts() -> dict[str, Any]:
    global _CACHED_CHARTS
    if _CACHED_CHARTS is None:
        raw = (_DEFAULT_DATA_DIR / "artifact_charts.json").read_text(encoding="utf-8")
        _CACHED_CHARTS = json.loads(raw)
    return _CACHED_CHARTS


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
) -> dict[str, int]:
    """Compute 1E artifact examination diagram roll modifiers.

    Gamma World 1e rules:
    - Intelligence > 15: -1 per point above 15 (favorable, lowers 1d10 roll).
    - Intelligence < 7: +1 per point below 7 (penalty, raises 1d10 roll).
    - Scientific Genius Capability mutation: additional -1 on diagram rolls.
    """
    if in_score < 1 or in_score > 30:
        raise ValueError(f"Intelligence score must be between 1 and 30, got {in_score}")

    if in_score > 15:
        in_mod = -(in_score - 15)
    elif in_score < 7:
        in_mod = 7 - in_score
    else:
        in_mod = 0

    genius_mod = -1 if has_genius_capability else 0
    return {
        "in_modifier": in_mod,
        "genius_modifier": genius_mod,
        "total_modifier": in_mod + genius_mod,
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
    mods = compute_intelligence_modifier(in_score, has_genius_capability=has_genius_capability)

    return {
        "chart_id": normalized_chart,
        "chart_title": chart["title"],
        "current_node": start_id,
        "node_label": start_node["label"],
        "node_shape": start_node["shape"],
        "node_prompt": start_node["prompt"],
        "in_score": in_score,
        "has_genius_capability": has_genius_capability,
        "in_modifier": mods["in_modifier"],
        "genius_modifier": mods["genius_modifier"],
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
    rng: random.Random | None = None,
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

    mods = compute_intelligence_modifier(in_score, has_genius_capability=has_genius_capability)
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
        "in_modifier": mods["in_modifier"],
        "genius_modifier": mods["genius_modifier"],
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
