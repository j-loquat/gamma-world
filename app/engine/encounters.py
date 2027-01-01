"""Wilderness encounter, reaction roll, and Cryptic Alliance resolvers."""

from __future__ import annotations

import random
from typing import Any

from app.engine.creatures import get_creature, roll_creature_encounter
from app.engine.data_store import GameData
from app.engine.dice import roll_dice, roll_individual
from app.engine.solo_campaign import ALLIANCE_EMBLEM_GLYPHS, resolve_alliance_emblem_url


def _enrich_alliance_dict(alliance: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of an alliance entry annotated with medallion emblem fields."""
    item = dict(alliance)
    aid = str(item.get("id") or "").strip().lower()
    item["emblem"] = item.get("emblem") or ALLIANCE_EMBLEM_GLYPHS.get(aid, "⚑")
    item["emblem_url"] = resolve_alliance_emblem_url(aid)
    return item

TERRAIN_LABELS: dict[str, str] = {
    "clear": "Clear",
    "mountains": "Mountains",
    "forest": "Forest",
    "desert": "Desert",
    "water_areas": "Water Areas",
    "ruins": "Ruins",
    "radioactive_zones": "Radioactive Zones",
}

_ANDROID_SLUGS: tuple[str, ...] = (
    "android-thinker",
    "android-worker",
    "android-warrior",
)

_CHARACTER_TYPE_ALIASES: dict[str, str] = {
    "psh": "PSH",
    "pure strain human": "PSH",
    "human": "PSH",
    "humanoid": "Humanoid",
    "mutated human": "Humanoid",
    "mutated animal": "Mutated Animal",
    "mutated_animal": "Mutated Animal",
    "animal": "Mutated Animal",
    "sentient plant": "Mutated Animal",
    "sentient_plant": "Mutated Animal",
    "plant": "Mutated Animal",
}


def _normalize_character_type(value: str, field_name: str) -> str:
    key = value.strip().lower()
    canonical = _CHARACTER_TYPE_ALIASES.get(key)
    if canonical is None:
        raise ValueError(
            f"{field_name} must be one of 'PSH', 'Humanoid', or 'Mutated Animal', got {value!r}"
        )
    return canonical


def list_terrains(data: GameData) -> list[dict[str, Any]]:
    """Return metadata for all 7 wilderness encounter terrains."""
    if not isinstance(data.encounters, dict):
        raise ValueError("Encounters dataset is not loaded")
    terrains = data.encounters["terrain_table"]["terrains"]
    return [
        {
            "id": terrain_id,
            "label": TERRAIN_LABELS.get(terrain_id, terrain_id.replace("_", " ").title()),
            "entry_count": len(entries),
        }
        for terrain_id, entries in terrains.items()
    ]


def list_alliances(data: GameData, query: str | None = None) -> list[dict[str, Any]]:
    """Return all 13 Cryptic Alliances, optionally filtered by a search query."""
    if not isinstance(data.alliances, dict):
        raise ValueError("Alliances dataset is not loaded")
    alliances = list(data.alliances.get("alliances", []))
    q = query.strip().lower() if query else ""
    if not q:
        return [_enrich_alliance_dict(a) for a in alliances]

    matched: list[dict[str, Any]] = []
    for alliance in alliances:
        haystack_parts = [
            str(alliance.get("name", "")),
            " ".join(str(alias) for alias in alliance.get("aliases", [])),
            str(alliance.get("summary", "")),
            str(alliance.get("goals", "")),
            str(alliance.get("membership", "")),
            str(alliance.get("headquarters_or_locations", "")),
            str(alliance.get("secret_sign", "")),
            str(alliance.get("attitude", "")),
        ]
        if q in " ".join(haystack_parts).lower():
            matched.append(_enrich_alliance_dict(alliance))
    return matched


def roll_alliance_encounter(
    data: GameData,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Check the 75%/day Cryptic Alliance encounter chance and pick an alliance."""
    if not isinstance(data.alliances, dict):
        raise ValueError("Alliances dataset is not loaded")

    generator = rng if rng is not None else random.Random()
    chance_info = data.alliances.get("encounter_chance", {})
    chance_percent = int(chance_info.get("chance_percent_per_day", 75))
    rule = str(chance_info.get("rule", ""))
    alliances = data.alliances.get("alliances", [])

    roll = roll_dice(1, 100, rng=generator)
    encountered = roll <= chance_percent
    picked = _enrich_alliance_dict(generator.choice(alliances)) if (encountered and alliances) else None

    return {
        "roll": roll,
        "chance_percent": chance_percent,
        "encountered": encountered,
        "alliance": picked,
        "rule": rule,
    }


def roll_terrain_encounter(
    data: GameData,
    terrain: str,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Roll 1d20 on the 7-terrain Gamma World 1e Encounters Table."""
    if not isinstance(data.encounters, dict):
        raise ValueError("Encounters dataset is not loaded")

    terrain_key = terrain.strip().lower()
    table = data.encounters["terrain_table"]
    terrains = table["terrains"]
    if terrain_key not in terrains:
        valid = ", ".join(terrains.keys())
        raise ValueError(f"Unknown terrain {terrain!r}. Valid terrains: {valid}")

    generator = rng if rng is not None else random.Random()
    roll = roll_dice(1, 20, rng=generator)
    entries = terrains[terrain_key]
    matched_entry: dict[str, Any] | None = None
    for entry in entries:
        if int(entry["min"]) <= roll <= int(entry["max"]):
            matched_entry = entry
            break

    if matched_entry is None:
        raise ValueError(f"No encounter entry matched roll {roll} on terrain {terrain_key!r}")

    notes_map = table.get("notes", {})
    enc_type = str(matched_entry["type"])
    name = str(matched_entry["name"])

    result: dict[str, Any] = {
        "terrain": terrain_key,
        "terrain_label": TERRAIN_LABELS.get(terrain_key, terrain_key.replace("_", " ").title()),
        "roll": roll,
        "encounter_type": enc_type,
        "name": name,
        "note": "",
        "creature": None,
        "encounter_roll": None,
        "alliance": None,
        "robot": None,
        "tribesmen": None,
    }

    if enc_type in {"creature", "android"}:
        slug = matched_entry.get("creature_slug")
        if enc_type == "android":
            available_androids = [s for s in _ANDROID_SLUGS if s in data.creatures_by_slug]
            if available_androids:
                slug = generator.choice(available_androids)
            result["note"] = str(notes_map.get("android", ""))

        creature = get_creature(data, str(slug)) if slug else None
        if creature is not None:
            creature_payload = dict(creature)
            creature_payload["image"] = creature["image_url"]
            result["name"] = creature["name"]
            result["creature"] = creature_payload
            result["encounter_roll"] = roll_creature_encounter(creature, rng=generator)
        return result

    if enc_type == "alliance":
        result["note"] = str(notes_map.get("cryptic_alliance", ""))
        alliances = data.alliances.get("alliances", []) if isinstance(data.alliances, dict) else []
        if alliances:
            picked = _enrich_alliance_dict(generator.choice(alliances))
            result["alliance"] = picked
            result["name"] = f"Cryptic Alliance: {picked['name']}"
        return result

    if enc_type == "robot":
        result["note"] = str(notes_map.get("robotic_unit", ""))
        if isinstance(data.robots, dict):
            archetypes = data.robots.get("archetypes", [])
            modes = data.robots.get("operational_modes", [])
            if archetypes:
                archetype = dict(generator.choice(archetypes))
                mode = dict(generator.choice(modes)) if modes else None
                result["robot"] = {
                    "archetype": archetype,
                    "operational_mode": mode,
                }
                result["name"] = f"Robotic Unit: {archetype['name']}"
        return result

    if enc_type == "tribesmen":
        band_size = roll_dice(1, 100, rng=generator)
        note = str(notes_map.get("tribesmen", ""))
        result["note"] = note
        result["tribesmen"] = {
            "count": band_size,
            "composition": "Pure Strain Humans or humanoids",
            "note": note,
        }
        result["name"] = f"Tribesmen ({band_size})"
        return result

    # "none"
    result["note"] = "The area is quiet; no encounter occurs."
    return result


def roll_reaction(
    data: GameData,
    charisma: int,
    pc_type: str = "PSH",
    npc_type: str = "PSH",
    offer_modifier: int = 0,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Roll 2d6 + Charisma Reaction modifier + Inter-Type modifier on the 1e Reaction Table."""
    if not isinstance(data.matrices, dict):
        raise ValueError("Matrices dataset is not loaded")
    if not isinstance(charisma, int) or isinstance(charisma, bool) or charisma < 3 or charisma > 18:
        raise ValueError(f"charisma must be an integer between 3 and 18, got {charisma!r}")
    if not isinstance(offer_modifier, int) or isinstance(offer_modifier, bool):
        raise ValueError(f"offer_modifier must be an integer, got {offer_modifier!r}")

    pc_canonical = _normalize_character_type(pc_type, "pc_type")
    npc_canonical = _normalize_character_type(npc_type, "npc_type")

    charisma_data = data.matrices["attribute_modifiers"]["charisma"]
    ch_row = charisma_data["table"][str(charisma)]
    cross_mods = charisma_data["cross_type_modifiers"][pc_canonical][npc_canonical]

    followers_mod, morale_mod, inter_type_reaction_mod = (
        int(cross_mods[0]),
        int(cross_mods[1]),
        int(cross_mods[2]),
    )
    charisma_reaction_mod = int(ch_row["reaction_adj"])
    total_modifier = charisma_reaction_mod + inter_type_reaction_mod + offer_modifier

    rolls = roll_individual(2, 6, rng=rng)
    raw_roll = sum(rolls)
    modified_roll = raw_roll + total_modifier
    clamped_roll = max(2, min(12, modified_roll))

    reaction_text = "Uncertain"
    no_further_attempt = False
    for row in charisma_data["reaction_table_2d6"]:
        if int(row["min"]) <= clamped_roll <= int(row["max"]):
            reaction_text = str(row["reaction"])
            no_further_attempt = bool(row.get("no_further_attempt", False))
            break

    return {
        "rolls": rolls,
        "raw_roll": raw_roll,
        "charisma": charisma,
        "pc_type": pc_canonical,
        "npc_type": npc_canonical,
        "charisma_modifier": charisma_reaction_mod,
        "inter_type_modifier": inter_type_reaction_mod,
        "offer_modifier": offer_modifier,
        "total_modifier": total_modifier,
        "modified_roll": modified_roll,
        "clamped_roll": clamped_roll,
        "reaction": reaction_text,
        "no_further_attempt": no_further_attempt,
        "max_followers": max(0, int(ch_row["max_followers"]) + followers_mod),
        "morale_modifier": int(ch_row["morale_adj"]) + morale_mod,
    }
