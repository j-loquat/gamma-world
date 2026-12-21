"""Phase 4 engine: Mutant Creature & Sentient Plant Generator and Robotic Unit Workshop."""

from __future__ import annotations

import copy
import random
import re
from typing import Any

from slugify import slugify

from app.engine.characters import CharacterSheet
from app.engine.data_store import GameData
from app.engine.dice import roll_dice, roll_individual

MAX_REROLL_ATTEMPTS = 25

_PERCENT_RANGE_RE = re.compile(r"^\s*(\d+)\s*(?:[-–]\s*(\d+))?\s*%?\s*$")

WORKSHOP_PORTRAIT_STYLE = (
    "Vintage 1978 Gamma World 1st Edition sci-fi field-guide illustration in the style of "
    "the repo's evil-robot.png and bestiary art: crisp hand-inked line weight, muted post-apocalyptic "
    "forest greens, weathered ochre, rusted metal, and warm parchment highlights, painterly gouache "
    "shading, dramatic overcast wilderness or overgrown Ancient ruins landscape behind the subject, "
    "no text, no watermarks, no frame border."
)

DEFAULT_SPECIES: dict[str, tuple[str, ...]] = {
    "animal": (
        "Gray Wolf",
        "Black Bear",
        "Giant Badger",
        "Red-Tailed Hawk",
        "Monitor Lizard",
        "Wild Boar",
        "Stag",
        "Mountain Panther",
        "Stag Beetle",
        "Praying Mantis",
    ),
    "plant": (
        "Ancient Oak",
        "Bramble Bush",
        "Pitcher Plant",
        "Giant Fern",
        "Strangler Vine",
        "Venus Flytrap",
        "Ironwood Shrub",
        "Swamp Reed",
        "Saguaro Cactus",
        "Luminous Moss Colony",
    ),
    "humanoid": (
        "Wasteland Nomad",
        "Ruin Scavenger",
        "Tribal Hunter",
        "Cavern Dweller",
        "Fenland Clan",
        "Crater Stalker",
    ),
}

_PLANT_MOVEMENT_MUTATIONS = {
    "Mobility",
    "Divisional Body Segments",
    "Wings/Gas Bag",
    "Seed Mobility",
}

_PLANT_SENTIENCE_TRIGGERS = {
    "New Plant Parts",
    "Seed Mobility",
}

_ROBOT_STAGE_COLOR_HINTS: dict[int, str] = {
    1: "Brown or Yellow (Common citizens)",
    2: "Blue / Red and White (Civil service, military, emergency)",
    3: "Gray or Green / White (Scientific, technical, medical)",
    4: "Red (Law enforcement)",
    5: "Red and Blue (Military command and civil authorities)",
}


def _resolve_rng(rng: random.Random | None) -> random.Random:
    return rng if rng is not None else random.Random()


def _parse_percent_range(raw: str | None) -> tuple[int, int] | None:
    """Parse a 1978 d100 percentage string such as '01%', '02-05%', or '99-00%'."""
    if not raw or not isinstance(raw, str):
        return None
    match = _PERCENT_RANGE_RE.match(raw)
    if not match:
        return None
    low = int(match.group(1))
    high_str = match.group(2)
    if high_str is None:
        if low == 0:
            return (100, 100)
        return (low, low)
    high = int(high_str)
    if high == 0:
        high = 100
    if low == 0:
        low = 100
    return (low, high)


def _lookup_d100(
    entries: tuple[dict[str, Any], ...],
    roll: int,
    pct_key: str,
) -> dict[str, Any] | None:
    for entry in entries:
        bounds = _parse_percent_range(entry.get(pct_key))
        if bounds and bounds[0] <= roll <= bounds[1]:
            return entry
    return None


def _normalize_plant_mutation(raw: dict[str, Any]) -> dict[str, Any]:
    table_data = raw.get("tableData")
    return {
        "number": raw.get("number"),
        "percentage": str(raw.get("percentage", "")),
        "name": str(raw.get("name", "")),
        "is_defect": bool(raw.get("isDefect", False)),
        "description": str(raw.get("description", "")),
        "has_table": bool(raw.get("hasTable", False)),
        "table_data": list(table_data) if isinstance(table_data, list) else [],
    }


def _normalize_standard_mutation(
    raw: dict[str, Any],
    category: str,
    roll: int | None = None,
) -> dict[str, Any]:
    return {
        "number": raw.get("number"),
        "name": str(raw.get("name", "")),
        "category": category,
        "is_defect": bool(raw.get("isDefect", False)),
        "description": str(raw.get("description", "")),
        "human_percentage": str(raw.get("humanPercentage", "")),
        "animal_percentage": str(raw.get("animalPercentage", "")),
        "roll": roll,
    }


def _resolve_plant_table_data(
    mutation: dict[str, Any],
    rng: random.Random,
    generation_log: list[str],
) -> dict[str, Any]:
    """Attach resolved table details when a plant mutation has embedded tableData."""
    result = dict(mutation)
    table_data = result.get("table_data") or []
    if not result.get("has_table") or not table_data:
        return result

    # Table with dieRoll entries (e.g. Berries 1-8)
    if all(isinstance(row, dict) and "dieRoll" in row for row in table_data):
        die_sides = len(table_data)
        sub_roll = roll_dice(1, die_sides, rng=rng)
        chosen = next(
            (row for row in table_data if int(row["dieRoll"]) == sub_roll),
            table_data[sub_roll - 1],
        )
        result["resolved_table_roll"] = sub_roll
        result["resolved_table_entry"] = dict(chosen)
        color = chosen.get("color", "")
        effect = chosen.get("effect", "")
        summary = f"d{die_sides} -> {sub_roll}: {color} ({effect})".strip()
        result["resolved_table_summary"] = summary
        generation_log.append(f"  Table [{result['name']}]: {summary}")
        return result

    # Reference table without dieRoll (e.g. Boring Tendrils penetration rates)
    penetrations = [
        str(row.get("penetration", ""))
        for row in table_data
        if isinstance(row, dict) and row.get("penetration")
    ]
    if penetrations:
        summary = "; ".join(penetrations)
        result["resolved_table_entry"] = {"penetrations": penetrations}
        result["resolved_table_summary"] = summary
        generation_log.append(f"  Table [{result['name']}]: {summary}")
    return result


def list_plant_mutations(
    data: GameData,
    query: str | None = None,
) -> list[dict[str, Any]]:
    """Return searchable list of all 44 plant/vegetable mutations from plant_mutations.json."""
    normalized = [_normalize_plant_mutation(entry) for entry in data.plant_mutations]
    if not query or not query.strip():
        return normalized

    needle = query.strip().lower()
    matches: list[dict[str, Any]] = []
    for item in normalized:
        haystacks = [
            item["name"].lower(),
            item["description"].lower(),
            item["percentage"].lower(),
            "defect" if item["is_defect"] else "",
        ]
        for row in item["table_data"]:
            if isinstance(row, dict):
                haystacks.extend(str(v).lower() for v in row.values())
        if any(needle in h for h in haystacks):
            matches.append(item)
    return matches


def _build_creature_portrait_prompt(
    name: str,
    base_type: str,
    base_species: str,
    generations: int,
    sentient: bool,
    plant_mutations: list[dict[str, Any]],
    physical_mutations: list[dict[str, Any]],
    mental_mutations: list[dict[str, Any]],
) -> str:
    type_label = {
        "plant": "sentient mutant plant" if sentient else "mutated carnivorous/wilderness plant",
        "animal": "mutated animal",
        "humanoid": "mutated humanoid",
    }[base_type]

    visible_traits: list[str] = []
    for mut in plant_mutations:
        extra = ""
        if mut.get("resolved_table_summary"):
            extra = f" [{mut['resolved_table_summary']}]"
        tag = " (defect)" if mut.get("is_defect") else ""
        visible_traits.append(f"{mut['name']}{tag}{extra}")
    for mut in physical_mutations:
        tag = " (defect)" if mut.get("is_defect") else ""
        visible_traits.append(f"{mut['name']}{tag}")

    mental_traits = [
        f"{mut['name']}{' (defect)' if mut.get('is_defect') else ''}"
        for mut in mental_mutations
    ]

    visible_text = ", ".join(visible_traits) if visible_traits else "subtle post-cataclysm adaptation"
    mental_text = ", ".join(mental_traits) if mental_traits else "none"

    return (
        f"Generate a single square 1:1 bestiary field-guide illustration of {name}, a "
        f"{generations}-generation {type_label} evolved from a {base_species} in 1978 Gamma World.\n\n"
        f"Art Direction:\n{WORKSHOP_PORTRAIT_STYLE}\n\n"
        "Visual Details:\n"
        f"- Base Organism: {base_species} ({base_type})\n"
        f"- Visible Mutations to depict clearly: {visible_text}\n"
        f"- Mental Mutations (subtle aura or posture cues if appropriate): {mental_text}\n"
        "- Setting: Overgrown 25th-century wilderness or crumbling Ancient ruins of Gamma World 2471."
    )


def _roll_unique_plant_mutation(
    data: GameData,
    seen_names: set[str],
    rng: random.Random,
    allow_special: bool = True,
) -> tuple[dict[str, Any], int, str]:
    """Roll d100 on plant_mutations.json, returning (raw_entry, roll, note)."""
    numbered = [m for m in data.plant_mutations if m.get("number") is not None]
    for _ in range(MAX_REROLL_ATTEMPTS):
        roll = roll_dice(1, 100, rng=rng)
        entry = _lookup_d100(data.plant_mutations, roll, "percentage")
        if entry is None:
            continue
        if entry.get("number") is None:
            if not allow_special:
                continue
            return entry, roll, "special"
        if entry["name"] not in seen_names:
            return entry, roll, "standard"
    # Fallback to any unseen numbered entry
    remaining = [m for m in numbered if m["name"] not in seen_names]
    chosen = rng.choice(remaining) if remaining else rng.choice(numbered)
    return chosen, 100, "fallback"


def _roll_unique_standard_mutation(
    entries: tuple[dict[str, Any], ...],
    pct_key: str,
    seen_names: set[str],
    rng: random.Random,
) -> tuple[dict[str, Any], int]:
    for _ in range(MAX_REROLL_ATTEMPTS):
        roll = roll_dice(1, 100, rng=rng)
        entry = _lookup_d100(entries, roll, pct_key)
        if entry is not None and entry["name"] not in seen_names:
            return entry, roll
    remaining = [m for m in entries if m["name"] not in seen_names]
    chosen = rng.choice(remaining) if remaining else rng.choice(entries)
    return chosen, roll_dice(1, 100, rng=rng)


def generate_mutant_creature(
    data: GameData,
    base_type: str = "animal",
    generations: int | None = None,
    base_species: str | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Generate a 1978 Gamma World 1E mutant creature or sentient plant.

    Uses encounters.json['mutant_generations'], plant_mutations.json,
    physical_mutations.json, and mental_mutations.json.
    """
    normalized_type = (base_type or "").strip().lower()
    if normalized_type not in ("animal", "plant", "humanoid"):
        raise ValueError(
            f"Unsupported base_type {base_type!r}; expected 'animal', 'plant', or 'humanoid'."
        )

    generator = _resolve_rng(rng)
    generation_log: list[str] = []

    if generations is not None:
        if not isinstance(generations, int) or generations < 1 or generations > 10:
            raise ValueError("generations must be an integer between 1 and 10.")
        gen_count = generations
        generation_log.append(f"Generations selected: {gen_count}")
    else:
        gen_count = roll_dice(1, 10, rng=generator)
        generation_log.append(f"Generations rolled (1d10, PDF p.17): {gen_count}")

    species = (base_species or "").strip()
    if not species:
        species = generator.choice(DEFAULT_SPECIES[normalized_type])
    generation_log.append(f"Base stock: {species} ({normalized_type})")

    plant_mutations: list[dict[str, Any]] = []
    physical_mutations: list[dict[str, Any]] = []
    mental_mutations: list[dict[str, Any]] = []
    seen_plant: set[str] = set()
    seen_physical: set[str] = set()
    seen_mental: set[str] = set()
    heightened_in_count = 0
    early_defects = 0
    sentient = normalized_type == "humanoid"

    if normalized_type == "plant":
        gen_index = 1
        while gen_index <= gen_count:
            raw, roll, kind = _roll_unique_plant_mutation(
                data, seen_plant, generator, allow_special=True
            )
            if kind == "special" and roll in (98, 99):
                generation_log.append(
                    f"Gen {gen_index}: d100={roll} -> Roll an Extra Mutation (rolling 2 plant mutations)"
                )
                for extra_idx in range(2):
                    extra_raw, extra_roll, _ = _roll_unique_plant_mutation(
                        data, seen_plant, generator, allow_special=False
                    )
                    norm = _normalize_plant_mutation(extra_raw)
                    norm["roll"] = extra_roll
                    seen_plant.add(norm["name"])
                    generation_log.append(
                        f"  Extra #{extra_idx + 1}: d100={extra_roll} -> {norm['name']}"
                        f"{' (Defect)' if norm['is_defect'] else ''}"
                    )
                    norm = _resolve_plant_table_data(norm, generator, generation_log)
                    plant_mutations.append(norm)
                    if gen_index <= 3 and norm["is_defect"]:
                        early_defects += 1
            elif kind == "special" and roll == 100:
                candidates = [
                    m
                    for m in data.plant_mutations
                    if m.get("number") is not None
                    and not m.get("isDefect")
                    and m["name"] not in seen_plant
                ]
                chosen = generator.choice(candidates) if candidates else data.plant_mutations[0]
                norm = _normalize_plant_mutation(chosen)
                norm["roll"] = 100
                seen_plant.add(norm["name"])
                generation_log.append(
                    f"Gen {gen_index}: d100=100 -> Pick any one Mutation -> {norm['name']}"
                )
                norm = _resolve_plant_table_data(norm, generator, generation_log)
                plant_mutations.append(norm)
            else:
                norm = _normalize_plant_mutation(raw)
                norm["roll"] = roll
                seen_plant.add(norm["name"])
                generation_log.append(
                    f"Gen {gen_index}: d100={roll} -> {norm['name']}"
                    f"{' (Defect)' if norm['is_defect'] else ''}"
                )
                norm = _resolve_plant_table_data(norm, generator, generation_log)
                plant_mutations.append(norm)
                if gen_index <= 3 and norm["is_defect"]:
                    early_defects += 1
            gen_index += 1

        # Sentience & optional mental mutations for evolved plants
        has_sentience_trigger = any(m["name"] in _PLANT_SENTIENCE_TRIGGERS for m in plant_mutations)
        sentience_threshold = 20 + gen_count * 5
        sentience_roll = roll_dice(1, 100, rng=generator)
        if has_sentience_trigger or sentience_roll <= sentience_threshold:
            sentient = True
            mental_count = roll_dice(1, 2, rng=generator)
            generation_log.append(
                f"Plant sentience achieved (roll={sentience_roll} <= {sentience_threshold}% "
                f"or neural trigger={has_sentience_trigger}); rolling {mental_count} mental mutation(s)."
            )
            for m_idx in range(mental_count):
                raw_m, roll_m = _roll_unique_standard_mutation(
                    data.mental_mutations, "animalPercentage", seen_mental, generator
                )
                seen_mental.add(raw_m["name"])
                ment = _normalize_standard_mutation(raw_m, "mental", roll=roll_m)
                mental_mutations.append(ment)
                generation_log.append(
                    f"  Mental #{m_idx + 1}: d100={roll_m} -> {ment['name']}"
                    f"{' (Defect)' if ment['is_defect'] else ''}"
                )
        else:
            generation_log.append(
                f"Plant sentience check: d100={sentience_roll} > {sentience_threshold}% (non-sentient flora)"
            )

        # Stats for plant
        base_hd = max(2, gen_count + roll_dice(1, 4, rng=generator))
        if any(m["name"] == "Size Increase" for m in plant_mutations):
            size_mult = roll_dice(1, 20, rng=generator)
            base_hd += min(12, max(2, size_mult // 2))
            generation_log.append(f"Size Increase factor: {size_mult}x (HD boosted to {base_hd})")
        elif any(m["name"] == "Size Decrease" for m in plant_mutations):
            base_hd = max(1, base_hd // 2)
            generation_log.append(f"Size Decrease applied (HD reduced to {base_hd})")

        hp_rolls = roll_individual(base_hd, 6, rng=generator)
        hit_points = sum(hp_rolls)

        armor_class = 7
        if any(m["name"] == "Texture Change" for m in plant_mutations):
            armor_class = 4
        elif any(m["name"] in ("Thorns/Spines", "Barbed Leaves") for m in plant_mutations):
            armor_class = 6

        mental_strength = roll_dice(3, 6, rng=generator) if sentient else roll_dice(1, 6, rng=generator) + 6
        intelligence = roll_dice(3, 6, rng=generator) if sentient else 0

        if any(m["name"] == "Wings/Gas Bag" for m in plant_mutations):
            movement = "9m/turn (wind-borne flight)"
        elif any(m["name"] in _PLANT_MOVEMENT_MUTATIONS for m in plant_mutations):
            movement = "6m/turn (motile roots/vines)"
        else:
            movement = "Immobile (rooted)"

    else:
        # Animal or Humanoid using encounters.json["mutant_generations"]["animal_generation_table"]
        pct_key = "animalPercentage" if normalized_type == "animal" else "humanPercentage"
        gen_table = (
            (data.encounters or {})
            .get("mutant_generations", {})
            .get("animal_generation_table", [])
        )
        if not gen_table:
            gen_table = [
                {"min": 1, "max": 50, "result": "physical_mutation"},
                {"min": 51, "max": 80, "result": "mental_mutation"},
                {"min": 81, "max": 85, "result": "physical_and_mental"},
                {"min": 86, "max": 100, "result": "heightened_intelligence"},
            ]

        for gen_index in range(1, gen_count + 1):
            table_roll = roll_dice(1, 100, rng=generator)
            outcome = "physical_mutation"
            for row in gen_table:
                if int(row["min"]) <= table_roll <= int(row["max"]):
                    outcome = str(row["result"])
                    break

            if outcome == "physical_mutation":
                raw_p, roll_p = _roll_unique_standard_mutation(
                    data.physical_mutations, pct_key, seen_physical, generator
                )
                seen_physical.add(raw_p["name"])
                phys = _normalize_standard_mutation(raw_p, "physical", roll=roll_p)
                physical_mutations.append(phys)
                if gen_index <= 3 and phys["is_defect"]:
                    early_defects += 1
                generation_log.append(
                    f"Gen {gen_index}: d100={table_roll} (Physical) -> d100={roll_p} {phys['name']}"
                    f"{' (Defect)' if phys['is_defect'] else ''}"
                )
            elif outcome == "mental_mutation":
                raw_m, roll_m = _roll_unique_standard_mutation(
                    data.mental_mutations, pct_key, seen_mental, generator
                )
                seen_mental.add(raw_m["name"])
                ment = _normalize_standard_mutation(raw_m, "mental", roll=roll_m)
                mental_mutations.append(ment)
                if gen_index <= 3 and ment["is_defect"]:
                    early_defects += 1
                generation_log.append(
                    f"Gen {gen_index}: d100={table_roll} (Mental) -> d100={roll_m} {ment['name']}"
                    f"{' (Defect)' if ment['is_defect'] else ''}"
                )
            elif outcome == "physical_and_mental":
                raw_p, roll_p = _roll_unique_standard_mutation(
                    data.physical_mutations, pct_key, seen_physical, generator
                )
                seen_physical.add(raw_p["name"])
                phys = _normalize_standard_mutation(raw_p, "physical", roll=roll_p)
                physical_mutations.append(phys)

                raw_m, roll_m = _roll_unique_standard_mutation(
                    data.mental_mutations, pct_key, seen_mental, generator
                )
                seen_mental.add(raw_m["name"])
                ment = _normalize_standard_mutation(raw_m, "mental", roll=roll_m)
                mental_mutations.append(ment)

                if gen_index <= 3 and phys["is_defect"] and ment["is_defect"]:
                    early_defects += 1
                generation_log.append(
                    f"Gen {gen_index}: d100={table_roll} (Physical + Mental) -> "
                    f"Phys d100={roll_p} {phys['name']}; Ment d100={roll_m} {ment['name']}"
                )
            else:
                heightened_in_count += 1
                sentient = True
                generation_log.append(
                    f"Gen {gen_index}: d100={table_roll} -> Heightened Intelligence (#{heightened_in_count})"
                )

        # Stats for animal / humanoid
        if normalized_type == "animal":
            base_hd = max(1, roll_dice(1, 6, rng=generator) + gen_count // 2)
            base_ac = 6
            base_in = roll_dice(1, 6, rng=generator) + heightened_in_count * 4
            movement = "15m/turn"
        else:
            base_hd = max(1, roll_dice(1, 4, rng=generator) + gen_count // 3)
            base_ac = 7
            base_in = roll_dice(3, 6, rng=generator) + heightened_in_count * 2
            movement = "12m/turn"

        intelligence = min(18, base_in)
        if intelligence >= 9:
            sentient = True
        mental_strength = roll_dice(3, 6, rng=generator)

        hp_rolls = roll_individual(base_hd, 6, rng=generator)
        hit_points = sum(hp_rolls)
        if any(m["name"] == "Heightened Constitution" for m in physical_mutations):
            bonus_hp = base_hd * 2
            hit_points += bonus_hp
            generation_log.append(f"Heightened Constitution bonus: +{bonus_hp} HP")

        armor_class = 4 if any(m["name"] == "Heightened Dexterity" for m in physical_mutations) else base_ac
        if any(m["name"] == "Wings" for m in physical_mutations):
            movement = f"{movement} / 18m/turn flying"

    all_mutations = plant_mutations + physical_mutations + mental_mutations
    defect_count = sum(1 for m in all_mutations if m.get("is_defect"))
    viability_note = (
        "1978 PDF p.17 Warning: Multiple defects in the first 2-3 generations; "
        "referee may declare this specimen non-viable and roll a new creature."
        if early_defects >= 2
        else "Viable evolutionary line."
    )

    prefix = "Sentient" if (normalized_type == "plant" and sentient) else "Mutant"
    creature_name = f"{prefix} {species}"

    portrait_prompt = _build_creature_portrait_prompt(
        name=creature_name,
        base_type=normalized_type,
        base_species=species,
        generations=gen_count,
        sentient=sentient,
        plant_mutations=plant_mutations,
        physical_mutations=physical_mutations,
        mental_mutations=mental_mutations,
    )

    return {
        "name": creature_name,
        "base_type": normalized_type,
        "base_species": species,
        "generations": gen_count,
        "sentient": sentient,
        "stats": {
            "hit_dice": base_hd,
            "hit_points": hit_points,
            "hp_rolls": hp_rolls,
            "armor_class": armor_class,
            "mental_strength": mental_strength,
            "intelligence": intelligence,
            "movement": movement,
        },
        "plant_mutations": plant_mutations,
        "physical_mutations": physical_mutations,
        "mental_mutations": mental_mutations,
        "heightened_intelligence_count": heightened_in_count,
        "defect_count": defect_count,
        "viability_note": viability_note,
        "generation_log": generation_log,
        "portrait_prompt": portrait_prompt,
    }


def list_robot_archetypes(data: GameData) -> dict[str, Any]:
    """Return all 18 1E robotic archetypes, 5-Stage I.D. hierarchy, 7 color keys, and Design Checklist."""
    if not isinstance(data.robots, dict):
        raise ValueError("robots.json dataset is not loaded.")

    return {
        "source": data.robots.get("source", ""),
        "archetypes": list(data.robots.get("archetypes", [])),
        "operational_modes": list(data.robots.get("operational_modes", [])),
        "security_id_stages": dict(data.robots.get("security_id_stages", {})),
        "design_checklist": dict(data.robots.get("design_checklist", {})),
    }


def _match_checklist_option(
    value: str,
    options: list[dict[str, Any]],
    field_label: str,
) -> dict[str, Any]:
    needle = (value or "").strip().lower()
    if not needle:
        raise ValueError(f"{field_label} cannot be empty.")
    for opt in options:
        code = str(opt.get("code", "")).strip().lower()
        name = str(opt.get("name", "")).strip().lower()
        if needle == code or needle == name:
            return dict(opt)
    valid = ", ".join(f"{o.get('code')}: {o.get('name')}" for o in options)
    raise ValueError(f"Invalid {field_label} {value!r}. Valid options: {valid}")


def build_custom_robot(
    data: GameData,
    name: str,
    power_source: str,
    sensors: list[str],
    control_mode: str,
    construction: list[str],
    movement_kph: float,
    weapons: list[str] | None = None,
    security_stage: int = 1,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Build a custom 1978 Gamma World robotic unit using the official Design Checklist."""
    if not isinstance(data.robots, dict):
        raise ValueError("robots.json dataset is not loaded.")

    unit_name = (name or "").strip()
    if not unit_name:
        raise ValueError("Robot name cannot be empty.")

    if movement_kph < 0 or movement_kph > 500:
        raise ValueError("movement_kph must be between 0 and 500.")

    if not isinstance(security_stage, int) or security_stage < 1 or security_stage > 5:
        raise ValueError("security_stage must be an integer between 1 and 5.")

    checklist = data.robots.get("design_checklist", {})
    power_cfg = checklist.get("power_sources", {})
    all_power_options = list(power_cfg.get("primary", [])) + list(power_cfg.get("auxiliary", []))
    resolved_power = _match_checklist_option(power_source, all_power_options, "power_source")

    if not sensors:
        raise ValueError("At least one sensor must be selected.")
    sensor_options = list(checklist.get("sensors", []))
    resolved_sensors: list[dict[str, Any]] = []
    seen_sensor_codes: set[str] = set()
    for s in sensors:
        opt = _match_checklist_option(s, sensor_options, "sensor")
        if opt["code"] not in seen_sensor_codes:
            seen_sensor_codes.add(opt["code"])
            resolved_sensors.append(opt)

    control_options = list(checklist.get("control", []))
    resolved_control = _match_checklist_option(control_mode, control_options, "control_mode")

    if not construction:
        raise ValueError("At least one construction option must be selected.")
    construction_options = list(checklist.get("construction", []))
    resolved_construction: list[dict[str, Any]] = []
    seen_construction_codes: set[str] = set()
    for c in construction:
        opt = _match_checklist_option(c, construction_options, "construction")
        if opt["code"] not in seen_construction_codes:
            seen_construction_codes.add(opt["code"])
            resolved_construction.append(opt)

    cleaned_weapons = [w.strip() for w in (weapons or []) if isinstance(w, str) and w.strip()]
    is_military_or_security = (
        "E" in seen_construction_codes or bool(cleaned_weapons) or security_stage >= 4
    )
    is_nuclear = resolved_power["code"] == "B"

    generator = _resolve_rng(rng)
    movement_m_per_turn = round(float(movement_kph) * 2.8, 1)

    # 1978 damage_and_armor_rules: AC 3 standard; AC 2 or 1 for duralloy military/security units.
    if is_military_or_security and is_nuclear:
        armor_class = 1
    elif is_military_or_security:
        armor_class = 2
    else:
        armor_class = 3

    base_hd = roll_dice(2, 6, rng=generator) + (6 if is_military_or_security else 2)
    if is_nuclear:
        base_hd += 4
    hp_rolls = roll_individual(base_hd, 6, rng=generator)
    hit_points = sum(hp_rolls)
    quarter_hp_threshold = max(1, hit_points // 4)
    energy_screen_hp = 100 if (is_military_or_security and is_nuclear) else 0

    stages = data.robots.get("security_id_stages", {}).get("stages", [])
    stage_info = next(
        (dict(st) for st in stages if int(st.get("stage", 0)) == security_stage),
        {"stage": security_stage, "roman": str(security_stage), "name": f"Stage {security_stage}", "authority": ""},
    )
    stage_info["color_key_hint"] = _ROBOT_STAGE_COLOR_HINTS.get(security_stage, "")

    sensor_names = ", ".join(s["name"] for s in resolved_sensors)
    construction_names = ", ".join(c["name"] for c in resolved_construction)
    weapons_text = ", ".join(cleaned_weapons) if cleaned_weapons else "Unarmed utility/service configuration"

    portrait_prompt = (
        f"Generate a single square 1:1 technical field-guide illustration of {unit_name}, a custom "
        f"1978 Gamma World robotic unit ({'military/security duralloy' if is_military_or_security else 'utility/civilian'} chassis).\n\n"
        f"Art Direction:\n{WORKSHOP_PORTRAIT_STYLE}\n\n"
        "Visual Details:\n"
        f"- Power Source: {resolved_power['name']}\n"
        f"- Sensors Array: {sensor_names}\n"
        f"- Construction & Locomotion: {construction_names}\n"
        f"- Armament: {weapons_text}\n"
        f"- Security Marking: Stage {stage_info.get('roman', security_stage)} I.D. "
        f"({stage_info.get('color_key_hint', '')})\n"
        "- Weathering: Scuffed 25th-century Ancient metal plating, faint dust and moss from the Black Years."
    )

    return {
        "name": unit_name,
        "classification": "Military / Security" if is_military_or_security else "Civilian / Utility",
        "power_source": resolved_power,
        "sensors": resolved_sensors,
        "control_mode": resolved_control,
        "construction": resolved_construction,
        "weapons": cleaned_weapons,
        "security_clearance": stage_info,
        "movement": {
            "kph": float(movement_kph),
            "meters_per_turn": movement_m_per_turn,
            "formula": "KPH * 2.8",
        },
        "stats": {
            "hit_dice": base_hd,
            "hit_points": hit_points,
            "hp_rolls": hp_rolls,
            "armor_class": armor_class,
            "energy_screen_hp": energy_screen_hp,
            "quarter_hp_threshold": quarter_hp_threshold,
            "degradation_rule": (
                f"Every {quarter_hp_threshold} HP lost (1/4 of max HP) disables one-fourth of unit abilities."
            ),
        },
        "portrait_prompt": portrait_prompt,
    }


DEFAULT_MUTANT_IMAGE_URL = "/assets/images/ui/web/bestiary-hero.webp"
DEFAULT_ROBOT_IMAGE_URL = "/assets/images/ui/web/workshop-hero.webp"

COMPANION_TIER_IMAGE_URLS: dict[str, str] = {
    "utility": "/assets/images/robots/companion-utility.webp",
    "medical_recon": "/assets/images/robots/companion-medical-recon.webp",
    "security": "/assets/images/robots/companion-security.webp",
}


def get_companion_tier_image_url(tier: str | None) -> str:
    """Return the dedicated 1978 portrait WebP URL for a companion robot tier."""
    key = str(tier or "").strip().lower()
    return COMPANION_TIER_IMAGE_URLS.get(key, COMPANION_TIER_IMAGE_URLS["utility"])

_STAGE_ROMAN_MAP: dict[int, str] = {
    1: "I",
    2: "II",
    3: "III",
    4: "IV",
    5: "V",
}

_STAGE_TEXT_PATTERNS: tuple[tuple[re.Pattern[str], int], ...] = (
    (re.compile(r"\bstage\s*(?:v|5)\b", re.IGNORECASE), 5),
    (re.compile(r"\bstage\s*(?:iv|4)\b", re.IGNORECASE), 4),
    (re.compile(r"\bstage\s*(?:iii|3)\b", re.IGNORECASE), 3),
    (re.compile(r"\bstage\s*(?:ii|2)\b", re.IGNORECASE), 2),
    (re.compile(r"\bstage\s*(?:i|1)\b", re.IGNORECASE), 1),
)


def _clamp_int(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def _make_structured_attack(
    *,
    name: str,
    damage_dice: str,
    attack_type: str = "melee",
    flavor_kind: str = "generic",
    count: int = 1,
    poison_intensity: int | None = None,
    poison_random: bool = False,
    poison_paralytic: bool = False,
    radiation_intensity: int | None = None,
    radiation_random: bool = False,
    mental_attack_ms: int | None = None,
    special_note: str | None = None,
) -> dict[str, Any]:
    return {
        "name": name,
        "count": max(1, int(count)),
        "damage_dice": damage_dice,
        "attack_type": attack_type,
        "flavor_kind": flavor_kind,
        "poison_intensity": _clamp_int(poison_intensity, 3, 18) if poison_intensity is not None else None,
        "poison_random": poison_random,
        "poison_paralytic": poison_paralytic,
        "radiation_intensity": (
            _clamp_int(radiation_intensity, 3, 18) if radiation_intensity is not None else None
        ),
        "radiation_random": radiation_random,
        "mental_attack_ms": _clamp_int(mental_attack_ms, 3, 18) if mental_attack_ms is not None else None,
        "special_note": special_note,
    }


def evaluate_robot_clearance(
    character: CharacterSheet | None,
    robot_security_stage: int | None,
) -> dict[str, Any]:
    """Evaluate 1978 Gamma World 5-Stage Robot I.D. clearance for an explorer."""
    explorer_stage_id: int | None = (
        int(character.stage_id)
        if character is not None and character.stage_id is not None
        else None
    )
    is_psh = bool(character.modifiers.psh_robot_recognition) if character is not None else False

    if robot_security_stage is None:
        return {
            "applicable": False,
            "status": "none",
            "robot_stage": None,
            "explorer_stage_id": explorer_stage_id,
            "is_psh": is_psh,
            "can_stand_down": False,
            "initiative_bonus": 0,
            "summary": "No robotic Stage I.D. security clearance applies.",
        }

    stage_int = _clamp_int(int(robot_security_stage), 1, 5)
    if explorer_stage_id is not None and explorer_stage_id >= stage_int:
        return {
            "applicable": True,
            "status": "authorized",
            "robot_stage": stage_int,
            "explorer_stage_id": explorer_stage_id,
            "is_psh": is_psh,
            "can_stand_down": True,
            "initiative_bonus": 2,
            "summary": (
                f"Stage {explorer_stage_id} I.D. verified — unit recognizes command authority "
                "and awaits stand-down order."
            ),
        }

    if is_psh:
        return {
            "applicable": True,
            "status": "cautious",
            "robot_stage": stage_int,
            "explorer_stage_id": explorer_stage_id,
            "is_psh": True,
            "can_stand_down": False,
            "initiative_bonus": 1,
            "summary": (
                "Pure Strain Human biometric recognized — robot pauses to challenge before firing "
                "(+1 initiative)."
            ),
        }

    return {
        "applicable": True,
        "status": "hostile",
        "robot_stage": stage_int,
        "explorer_stage_id": explorer_stage_id,
        "is_psh": False,
        "can_stand_down": False,
        "initiative_bonus": 0,
        "summary": "Unauthorized mutant / insufficient Stage I.D. — robot engages security protocol!",
    }


def _extract_mutant_attacks(
    base_type: str,
    hit_dice: int,
    mental_strength: int,
    physical_mutations: list[dict[str, Any]],
    plant_mutations: list[dict[str, Any]],
    mental_mutations: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """Build structured Combat Arena attacks, immunities, and resistances from mutant traits."""
    if hit_dice <= 3:
        base_dmg = "1d6"
    elif hit_dice <= 6:
        base_dmg = "2d6"
    else:
        base_dmg = "3d6"

    if base_type == "plant":
        base_name, base_flavor = "Tendril Strike", "tentacle"
    elif base_type == "animal":
        base_name, base_flavor = "Bite / Claw Strike", "claw"
    else:
        base_name, base_flavor = "Melee Strike", "slam"

    attacks: list[dict[str, Any]] = [
        _make_structured_attack(
            name=base_name,
            damage_dice=base_dmg,
            attack_type="melee",
            flavor_kind=base_flavor,
            special_note=f"Primary physical strike scaled to {hit_dice} Hit Dice.",
        )
    ]
    immunities: list[str] = []
    resistances: list[str] = []
    seen_attack_names: set[str] = {base_name.lower()}

    def _add_attack(atk: dict[str, Any]) -> None:
        key = atk["name"].lower()
        if key not in seen_attack_names:
            seen_attack_names.add(key)
            attacks.append(atk)

    for mut in physical_mutations:
        name = str(mut.get("name") or "").strip()
        lower = name.lower()
        if "heat generation" in lower:
            _add_attack(
                _make_structured_attack(
                    name="Heat Generation",
                    damage_dice="4d6",
                    attack_type="ranged",
                    flavor_kind="energy",
                    special_note="Projects searing thermal energy from mutant biology.",
                )
            )
        elif "electrical generation" in lower:
            _add_attack(
                _make_structured_attack(
                    name="Electrical Generation",
                    damage_dice="3d6",
                    attack_type="ranged",
                    flavor_kind="energy",
                    special_note="Discharges high-voltage bio-electric arcs.",
                )
            )
        elif "sonic" in lower:
            _add_attack(
                _make_structured_attack(
                    name="Sonic Attack",
                    damage_dice="3d6",
                    attack_type="ranged",
                    flavor_kind="energy",
                    special_note="Emits concussive sonic blast.",
                )
            )
        elif "radiated eyes" in lower or "radiation" in lower:
            _add_attack(
                _make_structured_attack(
                    name=name or "Radiated Eyes",
                    damage_dice="2d6",
                    attack_type="ranged",
                    flavor_kind="radiation",
                    radiation_intensity=10,
                    special_note="Emits focused Intensity 10 radiation beam.",
                )
            )
        elif "quills" in lower or "spines" in lower:
            _add_attack(
                _make_structured_attack(
                    name=name or "Quills/Spines",
                    damage_dice="2d6",
                    attack_type="ranged",
                    flavor_kind="sting",
                    special_note="Launches razor-sharp quills.",
                )
            )
        elif "gas generation" in lower:
            _add_attack(
                _make_structured_attack(
                    name="Noxious Gas Cloud",
                    damage_dice="1d6",
                    attack_type="ranged",
                    flavor_kind="spore",
                    poison_intensity=8,
                    special_note="Releases toxic biological gas cloud.",
                )
            )
        elif "total carapace" in lower:
            resistances.append("Total Carapace (AC 4)")
        elif "physical reflection" in lower:
            resistances.append("Physical Reflection")
        elif "regeneration" in lower:
            resistances.append("Regeneration")

    for mut in plant_mutations:
        name = str(mut.get("name") or "").strip()
        lower = name.lower()
        if "heat generation" in lower:
            _add_attack(
                _make_structured_attack(
                    name="Heat Generation",
                    damage_dice="4d6",
                    attack_type="ranged",
                    flavor_kind="energy",
                    special_note="Radiates intense thermal blast.",
                )
            )
        elif "electrical generation" in lower:
            _add_attack(
                _make_structured_attack(
                    name="Electrical Generation",
                    damage_dice="3d6",
                    attack_type="ranged",
                    flavor_kind="energy",
                    special_note="Discharges bio-electric shock.",
                )
            )
        elif "sonic" in lower:
            _add_attack(
                _make_structured_attack(
                    name="Sonic Attack",
                    damage_dice="3d6",
                    attack_type="ranged",
                    flavor_kind="energy",
                    special_note="Emits shattering acoustic waves.",
                )
            )
        elif "contact poison" in lower or "poison vines" in lower:
            _add_attack(
                _make_structured_attack(
                    name=name or "Poison Vines",
                    damage_dice="2d6",
                    attack_type="melee",
                    flavor_kind="tentacle" if "vine" in lower else "acid",
                    poison_intensity=12,
                    special_note="Coated in lethal Intensity 12 botanical toxin.",
                )
            )
        elif "poison" in lower and ("thorn" in lower or "spine" in lower):
            _add_attack(
                _make_structured_attack(
                    name=name or "Poison Throwing Thorns",
                    damage_dice="2d6",
                    attack_type="ranged",
                    flavor_kind="sting",
                    poison_intensity=11,
                    special_note="Fires barbed venomous thorns (Intensity 11 poison).",
                )
            )
        elif "dissolving" in lower or "acid" in lower:
            _add_attack(
                _make_structured_attack(
                    name=name or "Dissolving Juices",
                    damage_dice="3d6",
                    attack_type="melee",
                    flavor_kind="acid",
                    special_note="Secretes corrosive digestive acid.",
                )
            )
        elif "thorn" in lower or "spine" in lower or "barbed" in lower or "razor" in lower or "saw-edged" in lower:
            is_ranged = "throwing" in lower
            _add_attack(
                _make_structured_attack(
                    name=name or "Barbed Thorns",
                    damage_dice="2d6",
                    attack_type="ranged" if is_ranged else "melee",
                    flavor_kind="sting",
                    poison_intensity=9 if "barbed" in lower else None,
                    special_note="Lacerating floral spines and barbs.",
                )
            )
        elif "carnivorous jaws" in lower:
            _add_attack(
                _make_structured_attack(
                    name="Carnivorous Jaws",
                    damage_dice="3d6",
                    attack_type="melee",
                    flavor_kind="bite",
                    special_note="Snapping botanical maw.",
                )
            )
        elif "boring tendrils" in lower or "squeeze" in lower or "tangle" in lower:
            _add_attack(
                _make_structured_attack(
                    name=name or "Boring Tendrils",
                    damage_dice="2d6",
                    attack_type="melee",
                    flavor_kind="tentacle",
                    special_note="Crushing or armor-boring tendrils.",
                )
            )
        elif "explosive" in lower or "radiated plant" in lower:
            _add_attack(
                _make_structured_attack(
                    name=name or "Radiated Seed Burst",
                    damage_dice="3d6" if "explosive" in lower else "1d6",
                    attack_type="ranged" if "explosive" in lower else "melee",
                    flavor_kind="radiation",
                    radiation_intensity=10,
                    special_note="Releases Intensity 10 radioactive blast.",
                )
            )
        elif "spore cloud" in lower or "shooting seeds" in lower:
            _add_attack(
                _make_structured_attack(
                    name="Spore Cloud",
                    damage_dice="1d6",
                    attack_type="ranged",
                    flavor_kind="spore",
                    poison_intensity=9,
                    special_note="Disperses choking toxic spores.",
                )
            )
        elif lower == "berries":
            resolved = mut.get("resolved_table_entry") or {}
            effect = str(resolved.get("effect") or "").lower()
            if any(tok in effect for tok in ("poison", "death", "kill", "paraly", "damage")):
                _add_attack(
                    _make_structured_attack(
                        name="Toxic Berries",
                        damage_dice="1d6",
                        attack_type="melee",
                        flavor_kind="spore",
                        poison_intensity=11,
                        poison_paralytic="paraly" in effect,
                        special_note=str(mut.get("resolved_table_summary") or "Toxic botanical fruit."),
                    )
                )
        elif "physical reflection" in lower:
            resistances.append("Physical Reflection")

    for mut in mental_mutations:
        name = str(mut.get("name") or "").strip()
        lower = name.lower()
        if "mental blast" in lower:
            _add_attack(
                _make_structured_attack(
                    name="Mental Blast",
                    damage_dice="3d6",
                    attack_type="mental",
                    flavor_kind="psychic",
                    mental_attack_ms=mental_strength,
                    special_note="Focused psychic shockwave resolved on the Mental Attack Matrix.",
                )
            )
        elif "life leech" in lower:
            _add_attack(
                _make_structured_attack(
                    name="Life Leech",
                    damage_dice="2d6",
                    attack_type="mental",
                    flavor_kind="psychic",
                    mental_attack_ms=mental_strength,
                    special_note="Drains target life energy via psychic assault.",
                )
            )
        elif "death field" in lower:
            _add_attack(
                _make_structured_attack(
                    name="Death Field Generation",
                    damage_dice="4d6",
                    attack_type="mental",
                    flavor_kind="psychic",
                    mental_attack_ms=mental_strength,
                    special_note="Lethal necrotic mental field.",
                )
            )
        elif "will force" in lower or "mental control" in lower or "illusion generation" in lower:
            _add_attack(
                _make_structured_attack(
                    name=name,
                    damage_dice="2d6",
                    attack_type="mental",
                    flavor_kind="psychic",
                    mental_attack_ms=mental_strength,
                    special_note="Psychic attack resolved against defender Mental Strength.",
                )
            )
        elif "pyrokinesis" in lower or "cryokinesis" in lower or "molecular disruption" in lower:
            _add_attack(
                _make_structured_attack(
                    name=name,
                    damage_dice="3d6",
                    attack_type="ranged",
                    flavor_kind="energy",
                    mental_attack_ms=mental_strength,
                    special_note="Psionic energy assault.",
                )
            )
        elif "complete mental block" in lower:
            if "mental" not in immunities:
                immunities.append("mental")
            resistances.append("Complete Mental Block")
        elif "mental defense shield" in lower:
            resistances.append("Mental Defense Shield")
        elif "force field" in lower:
            resistances.append("Force Field Generation")
        elif lower == "reflection":
            resistances.append("Mental Reflection")

    return attacks, immunities, resistances


def build_combat_creature_from_mutant(
    mutant_data: dict[str, Any],
    slug: str,
) -> dict[str, Any]:
    """Convert a generated mutant creature dict into a Combat-Arena-compatible creature dict."""
    raw_stats = mutant_data.get("stats") if isinstance(mutant_data.get("stats"), dict) else {}
    base_type = str(mutant_data.get("base_type") or "animal").strip().lower()
    base_species = str(mutant_data.get("base_species") or base_type.title()).strip()
    name = str(mutant_data.get("name") or f"Mutant {base_species}").strip()
    generations = int(mutant_data.get("generations") or 1)
    sentient = bool(mutant_data.get("sentient", base_type == "humanoid"))

    hit_dice = max(1, int(raw_stats.get("hit_dice") or 3))
    armor_class = _clamp_int(int(raw_stats.get("armor_class") or 6), 1, 10)
    mental_strength = _clamp_int(int(raw_stats.get("mental_strength") or 10), 3, 18)
    movement = str(raw_stats.get("movement") or "12m/turn").strip()
    number_appearing = str(raw_stats.get("number_appearing") or "1").strip()

    plant_mutations = [dict(m) for m in (mutant_data.get("plant_mutations") or []) if isinstance(m, dict)]
    physical_mutations = [
        dict(m) for m in (mutant_data.get("physical_mutations") or []) if isinstance(m, dict)
    ]
    mental_mutations = [
        dict(m) for m in (mutant_data.get("mental_mutations") or []) if isinstance(m, dict)
    ]

    attacks, immunities, resistances = _extract_mutant_attacks(
        base_type=base_type,
        hit_dice=hit_dice,
        mental_strength=mental_strength,
        physical_mutations=physical_mutations,
        plant_mutations=plant_mutations,
        mental_mutations=mental_mutations,
    )
    if base_type == "plant" and not sentient and "mental" not in immunities:
        immunities.append("mental")

    all_muts = plant_mutations + physical_mutations + mental_mutations
    special_abilities: list[dict[str, str]] = [
        {
            "name": str(m.get("name") or "Mutation"),
            "description": str(m.get("description") or "").strip(),
        }
        for m in all_muts
    ]

    mut_names = ", ".join(m["name"] for m in special_abilities[:6]) or "wasteland adaptations"
    description = str(mutant_data.get("description") or "").strip() or (
        f"A {generations}-generation {'sentient ' if sentient else ''}mutant {base_species} "
        f"({base_type}) exhibiting {mut_names}."
    )
    image_url = str(mutant_data.get("image_url") or DEFAULT_MUTANT_IMAGE_URL).strip()
    morale = 10 if base_type == "plant" else 9
    attack_mode = "choose" if len(attacks) > 1 else "all"

    combat_profile: dict[str, Any] = {
        "armor_class": armor_class,
        "hit_dice": hit_dice,
        "mental_strength": mental_strength,
        "morale": morale,
        "attack_mode": attack_mode,
        "attacks": attacks,
        "immunities": immunities,
        "resistances": resistances,
        "special_tactics": (
            f"Custom {generations}-generation {base_type} combatant with {len(attacks)} attack option(s)."
        ),
    }

    return {
        "slug": slug,
        "name": name,
        "base_species": base_species,
        "image_url": image_url,
        "stats": {
            "armor_class": str(armor_class),
            "movement": movement,
            "hit_dice": str(hit_dice),
            "number_appearing": number_appearing,
        },
        "special_abilities": special_abilities,
        "description": description,
        "combat_profile": combat_profile,
        "is_custom": True,
        "workshop_kind": "mutant_creature",
        "source_data": copy.deepcopy(mutant_data),
    }


def _infer_robot_security_stage(robot_data: dict[str, Any]) -> int:
    if isinstance(robot_data.get("security_stage"), int):
        return _clamp_int(int(robot_data["security_stage"]), 1, 5)
    clearance = robot_data.get("security_clearance")
    if isinstance(clearance, dict) and clearance.get("stage") is not None:
        return _clamp_int(int(clearance["stage"]), 1, 5)

    control_text = ""
    if isinstance(robot_data.get("control"), str):
        control_text = robot_data["control"]
    elif isinstance(robot_data.get("control_mode"), dict):
        control_text = str(robot_data["control_mode"].get("name") or "")

    for pattern, stage_num in _STAGE_TEXT_PATTERNS:
        if pattern.search(control_text):
            return stage_num

    category = str(robot_data.get("category") or robot_data.get("classification") or "").lower()
    if "military" in category or "installation" in category or "cybernetic" in control_text.lower():
        return 5
    if "security" in category:
        return 4
    return 1


def _extract_weapons_from_robot_data(robot_data: dict[str, Any]) -> list[str]:
    raw_weapons = robot_data.get("weapons")
    if isinstance(raw_weapons, list):
        cleaned = [str(w).strip() for w in raw_weapons if isinstance(w, str) and w.strip()]
        if cleaned:
            return cleaned

    desc = str(robot_data.get("description") or "").lower()
    if not desc:
        return []

    inferred: list[str] = []
    checks: tuple[tuple[str, str], ...] = (
        ("blaster", "Blaster Battery"),
        ("black ray", "Black Ray Cannon"),
        ("laser", "Laser Battery"),
        ("missile", "Micro-Missile Launcher"),
        ("grenade", "Grenade Launcher"),
        ("paralysis", "Paralysis Rod"),
        ("stun", "Stun Emitter"),
        ("slug projector", "Slug Projector"),
        ("flame gun", "Flame Gun"),
        ("vibrosaw", "Vibrosaw"),
    )
    for keyword, label in checks:
        if keyword in desc and label not in inferred:
            inferred.append(label)
    return inferred


def _map_robot_weapon_to_attack(weapon_name: str) -> dict[str, Any]:
    lower = weapon_name.strip().lower()
    if "blaster" in lower or "black ray" in lower or "fusion" in lower:
        return _make_structured_attack(
            name=weapon_name,
            damage_dice="5d6",
            attack_type="ranged",
            flavor_kind="laser",
            special_note="High-energy Ancient robotic blaster armament.",
        )
    if "laser" in lower:
        return _make_structured_attack(
            name=weapon_name,
            damage_dice="4d6",
            attack_type="ranged",
            flavor_kind="laser",
            special_note="Focused coherent laser fire.",
        )
    if "stun" in lower or "paralysis" in lower:
        return _make_structured_attack(
            name=weapon_name,
            damage_dice="2d6",
            attack_type="ranged",
            flavor_kind="energy",
            special_note="Stun / paralysis field discharge.",
        )
    if "missile" in lower or "grenade" in lower or "bomb" in lower or "rocket" in lower:
        return _make_structured_attack(
            name=weapon_name,
            damage_dice="5d6",
            attack_type="ranged",
            flavor_kind="weapon",
            special_note="Explosive ordnance payload.",
        )
    if any(tok in lower for tok in ("slug", "rifle", "pistol", "cannon", "gun")):
        return _make_structured_attack(
            name=weapon_name,
            damage_dice="3d6",
            attack_type="ranged",
            flavor_kind="weapon",
            special_note="Automated ballistic weapon system.",
        )
    return _make_structured_attack(
        name=weapon_name,
        damage_dice="2d6",
        attack_type="melee",
        flavor_kind="slam",
        special_note="Mechanical close-quarters strike.",
    )


def build_combat_creature_from_robot(
    robot_data: dict[str, Any],
    slug: str,
) -> dict[str, Any]:
    """Convert a custom robot or official robot archetype dict into a Combat-Arena creature dict."""
    raw_stats = robot_data.get("stats") if isinstance(robot_data.get("stats"), dict) else {}
    name = str(robot_data.get("name") or "Robotic Unit").strip()

    raw_ac = raw_stats.get("armor_class", robot_data.get("armor_class"))
    armor_class = _clamp_int(int(raw_ac) if raw_ac is not None else 3, 1, 10)

    raw_hp = raw_stats.get("hit_points", robot_data.get("hit_points"))
    raw_hd = raw_stats.get("hit_dice", robot_data.get("hit_dice"))
    if raw_hp is not None:
        hit_points = max(1, int(raw_hp))
    elif raw_hd is not None:
        hit_points = max(1, int(raw_hd) * 5)
    else:
        hit_points = 100

    if raw_hd is not None:
        hit_dice = max(1, int(raw_hd))
    else:
        hit_dice = max(1, hit_points // 5)

    raw_screen = raw_stats.get("energy_screen_hp", robot_data.get("energy_screen_hp"))
    energy_screen_hp = max(0, int(raw_screen)) if raw_screen is not None else 0
    security_stage = _infer_robot_security_stage(robot_data)

    raw_movement = robot_data.get("movement")
    if isinstance(raw_movement, dict):
        m_turn = raw_movement.get("meters_per_turn")
        kph = raw_movement.get("kph")
        movement = f"{m_turn}m/turn ({kph} KPH)" if m_turn is not None else f"{kph} KPH"
    elif isinstance(raw_movement, str) and raw_movement.strip():
        movement = raw_movement.strip()
    else:
        movement = "12m/turn"

    weapons = _extract_weapons_from_robot_data(robot_data)
    attacks = [_map_robot_weapon_to_attack(w) for w in weapons]
    if not attacks:
        attacks = [
            _make_structured_attack(
                name="Manipulator Slam",
                damage_dice="2d6",
                attack_type="melee",
                flavor_kind="slam",
                special_note="Heavy mechanical manipulator impact.",
            )
        ]

    stage_roman = _STAGE_ROMAN_MAP.get(security_stage, str(security_stage))
    resistances = ["Immune to Mental Attacks & Poison"]
    if energy_screen_hp > 0:
        resistances.append(f"Energy Screen ({energy_screen_hp} HP)")

    special_abilities: list[dict[str, str]] = [
        {
            "name": "Robotic Chassis Immunities",
            "description": "Inorganic circuitry grants complete immunity to mental attacks and poison.",
        },
        {
            "name": f"Stage {stage_roman} Security Protocol",
            "description": (
                f"Requires Stage {security_stage} I.D. for command authority; "
                "Pure Strain Humans receive a brief biometric challenge pause."
            ),
        },
    ]
    if energy_screen_hp > 0:
        special_abilities.append(
            {
                "name": "Energy Screen",
                "description": f"Absorbs up to {energy_screen_hp} HP of incoming damage before hull breach.",
            }
        )
    quarter_hp = raw_stats.get("quarter_hp_threshold") or max(1, hit_points // 4)
    special_abilities.append(
        {
            "name": "Quarter-HP Degradation",
            "description": f"Every {quarter_hp} HP lost disables one-fourth of unit systems.",
        }
    )

    classification = str(
        robot_data.get("classification") or robot_data.get("category") or "Robotic Unit"
    ).strip()
    description = str(robot_data.get("description") or "").strip() or (
        f"{classification} chassis operating under Stage {stage_roman} I.D. security protocol "
        f"with {hit_points} HP (AC {armor_class})"
        + (f" and a {energy_screen_hp} HP energy screen." if energy_screen_hp > 0 else ".")
    )
    image_url = str(robot_data.get("image_url") or DEFAULT_ROBOT_IMAGE_URL).strip()

    combat_profile: dict[str, Any] = {
        "armor_class": armor_class,
        "hit_dice": hit_dice,
        "mental_strength": 18,
        "morale": 12,
        "attack_mode": "choose" if len(attacks) > 1 else "all",
        "attacks": attacks,
        "immunities": ["mental", "poison"],
        "resistances": resistances,
        "special_tactics": (
            f"Fearless automated unit (Stage {stage_roman} security protocol); immune to mental "
            "attacks and poison."
        ),
    }

    return {
        "slug": slug,
        "name": name,
        "base_species": "Robotic Unit",
        "image_url": image_url,
        "stats": {
            "armor_class": str(armor_class),
            "movement": movement,
            "hit_dice": f"{hit_points} Hit Points",
            "number_appearing": "1",
        },
        "special_abilities": special_abilities,
        "description": description,
        "combat_profile": combat_profile,
        "is_custom": True,
        "workshop_kind": "robot",
        "security_stage": security_stage,
        "energy_screen_hp": energy_screen_hp,
        "source_data": copy.deepcopy(robot_data),
    }


# ---------------------------------------------------------------------------
# Phase 12: Single Companion Robot Ally System
# ---------------------------------------------------------------------------

COMPANION_TIERS: tuple[str, ...] = ("utility", "medical_recon", "security")

COMPANION_FEATURE_LABELS: dict[str, str] = {
    "sensor_targeting": "Sensor Targeting (+1 To-Hit)",
    "medical_patch": "Medical Patch (1d6 Heal 1/Enc)",
    "energy_screen": "Energy Screen",
    "frontline_guard": "Frontline Guard (50% Aggro)",
    "mental_poison_immune": "Mental & Poison Immune",
}

_COMPANION_CALLSIGNS: dict[str, tuple[str, ...]] = {
    "utility": (
        "Bramble-Bot 12",
        "Servo-4 Utility",
        "Spark-9 Lifter",
        "Wrench-7 Mk II",
        "Grove-Tender 3",
        "Mule-6 Auto-Rig",
    ),
    "medical_recon": (
        "Unit 7-Med",
        "MK-4 Auto-Scout",
        "Caduceus-3",
        "Vigil-8 Recon",
        "Bio-Drone 11",
        "Pulse-5 Surveyor",
    ),
    "security": (
        "Servo-Guard IX",
        "Aegis-4 Escort",
        "Bastion-7 Patrol",
        "Sentinel-12",
        "Ward-6 Tactical",
        "Ironclad-3",
    ),
}

_COMPANION_CHASSIS_TEMPLATES: dict[str, tuple[dict[str, Any], ...]] = {
    "utility": (
        {
            "chassis_type": "Engineering Bot (Light Duty)",
            "classification": "Field Utility",
            "armor_class": 3,
            "hd_range": (5, 6),
            "hp_dice_range": (5, 8),
            "energy_screen_range": (0, 0),
            "security_stage": 2,
            "power_source": "Broadcast power, 18-hour hydrogen cell",
            "sensors": ["Standard (visual & audio)", "Infrared", "Ultraviolet", "Microscopic"],
            "movement": "Anti-grav pods 24m/turn (96 KPH)",
            "attacks": (
                {
                    "name": "Vibrosaw",
                    "damage_dice": "2d6",
                    "attack_type": "melee",
                    "flavor_kind": "vibro",
                    "stun_turns": 0,
                },
                {
                    "name": "Flame Nozzle",
                    "damage_dice": "2d6",
                    "attack_type": "ranged",
                    "flavor_kind": "energy",
                    "stun_turns": 0,
                },
            ),
            "features": ("mental_poison_immune",),
        },
        {
            "chassis_type": "Ecology Bot (Agricultural)",
            "classification": "Field Utility",
            "armor_class": 3,
            "hd_range": (5, 6),
            "hp_dice_range": (6, 8),
            "energy_screen_range": (0, 0),
            "security_stage": 2,
            "power_source": "Broadcast power, solar cell, 72-hour chemical battery",
            "sensors": ["Standard (visual & audio)", "Infrared", "Ultraviolet", "Microscopic"],
            "movement": "Anti-grav pods 18m/turn (50 KPH)",
            "attacks": (
                {
                    "name": "Flame Nozzle",
                    "damage_dice": "2d6",
                    "attack_type": "ranged",
                    "flavor_kind": "energy",
                    "stun_turns": 0,
                },
                {
                    "name": "Electric Paralysis Tendril",
                    "damage_dice": "1d6",
                    "attack_type": "melee",
                    "flavor_kind": "stun",
                    "stun_turns": 2,
                },
            ),
            "features": ("mental_poison_immune",),
        },
        {
            "chassis_type": "General Household Robotoid",
            "classification": "Field Utility",
            "armor_class": 3,
            "hd_range": (4, 5),
            "hp_dice_range": (5, 7),
            "energy_screen_range": (0, 0),
            "security_stage": 1,
            "power_source": "Broadcast power, 4-hour chemical battery",
            "sensors": ["Standard (visual & audio)", "Infrared"],
            "movement": "Walking 12m/turn",
            "attacks": (
                {
                    "name": "Manipulator Claw",
                    "damage_dice": "1d8",
                    "attack_type": "melee",
                    "flavor_kind": "blunt",
                    "stun_turns": 0,
                },
                {
                    "name": "Flame Nozzle",
                    "damage_dice": "2d6",
                    "attack_type": "ranged",
                    "flavor_kind": "energy",
                    "stun_turns": 0,
                },
            ),
            "features": ("mental_poison_immune",),
        },
        {
            "chassis_type": "Light Cargo Scout",
            "classification": "Field Utility",
            "armor_class": 3,
            "hd_range": (5, 6),
            "hp_dice_range": (6, 8),
            "energy_screen_range": (0, 0),
            "security_stage": 1,
            "power_source": "Broadcast power, 12-hour chemical battery",
            "sensors": ["Standard (visual & audio)", "Infrared"],
            "movement": "Treads 12m/turn / Anti-grav pods 24m/turn",
            "attacks": (
                {
                    "name": "Manipulator Claw",
                    "damage_dice": "1d8",
                    "attack_type": "melee",
                    "flavor_kind": "blunt",
                    "stun_turns": 0,
                },
                {
                    "name": "Vibrosaw",
                    "damage_dice": "2d6",
                    "attack_type": "melee",
                    "flavor_kind": "vibro",
                    "stun_turns": 0,
                },
            ),
            "features": ("mental_poison_immune",),
        },
    ),
    "medical_recon": (
        {
            "chassis_type": "Medical Robotoid",
            "classification": "Medical & Recon",
            "armor_class": 3,
            "hd_range": (5, 6),
            "hp_dice_range": (6, 8),
            "energy_screen_range": (0, 0),
            "security_stage": 3,
            "power_source": "Broadcast power, 24-hour hydrogen cell",
            "sensors": ["Standard (visual & audio)", "Microscopic", "Infrared"],
            "movement": "Walking / Anti-grav soles 24m/turn",
            "attacks": (
                {
                    "name": "Stun Baton",
                    "damage_dice": "1d6",
                    "attack_type": "melee",
                    "flavor_kind": "stun",
                    "stun_turns": 2,
                },
                {
                    "name": "Laser Cutter",
                    "damage_dice": "2d6",
                    "attack_type": "ranged",
                    "flavor_kind": "laser",
                    "stun_turns": 0,
                },
            ),
            "features": ("medical_patch", "sensor_targeting", "mental_poison_immune"),
        },
        {
            "chassis_type": "Ecology Bot (Wilderness)",
            "classification": "Medical & Recon",
            "armor_class": 3,
            "hd_range": (5, 6),
            "hp_dice_range": (6, 8),
            "energy_screen_range": (0, 0),
            "security_stage": 2,
            "power_source": "Broadcast power, solar cell",
            "sensors": [
                "Standard (visual & audio)",
                "Infrared",
                "Ultraviolet",
                "Telescopic",
                "Extra-sensitive Audio",
            ],
            "movement": "Anti-grav pods 24m/turn (96 KPH)",
            "attacks": (
                {
                    "name": "Laser Cutter",
                    "damage_dice": "2d6",
                    "attack_type": "ranged",
                    "flavor_kind": "laser",
                    "stun_turns": 0,
                },
                {
                    "name": "Stun Baton",
                    "damage_dice": "1d6",
                    "attack_type": "melee",
                    "flavor_kind": "stun",
                    "stun_turns": 2,
                },
            ),
            "features": ("medical_patch", "sensor_targeting", "mental_poison_immune"),
        },
        {
            "chassis_type": "Recon Automaton",
            "classification": "Medical & Recon",
            "armor_class": 3,
            "hd_range": (4, 6),
            "hp_dice_range": (5, 7),
            "energy_screen_range": (0, 0),
            "security_stage": 2,
            "power_source": "Solar energy cell, 24-hour hydrogen cell",
            "sensors": ["Standard (visual & audio)", "Infrared", "Telescopic", "Extra-sensitive Audio"],
            "movement": "Anti-grav pods 24m/turn",
            "attacks": (
                {
                    "name": "Laser Cutter",
                    "damage_dice": "2d6",
                    "attack_type": "ranged",
                    "flavor_kind": "laser",
                    "stun_turns": 0,
                },
                {
                    "name": "Manipulator Arm",
                    "damage_dice": "1d8",
                    "attack_type": "melee",
                    "flavor_kind": "blunt",
                    "stun_turns": 0,
                },
                {
                    "name": "Stun Baton",
                    "damage_dice": "1d6",
                    "attack_type": "melee",
                    "flavor_kind": "stun",
                    "stun_turns": 2,
                },
            ),
            "features": ("medical_patch", "sensor_targeting", "mental_poison_immune"),
        },
    ),
    "security": (
        {
            "chassis_type": "Security Robotoid",
            "classification": "Security Escort",
            "armor_class": 2,
            "hd_range": (6, 8),
            "hp_dice_range": (7, 10),
            "energy_screen_range": (10, 25),
            "security_stage": 4,
            "power_source": "Broadcast power, 24-hour hydrogen cell",
            "sensors": ["Standard (visual & audio)", "Infrared", "Ultraviolet"],
            "movement": "Walking / Anti-grav pods 24m/turn",
            "attacks": (
                {
                    "name": "Laser Emitter",
                    "damage_dice": "3d6",
                    "attack_type": "ranged",
                    "flavor_kind": "laser",
                    "stun_turns": 0,
                },
                {
                    "name": "Stun Ray Pod",
                    "damage_dice": "2d6",
                    "attack_type": "ranged",
                    "flavor_kind": "stun",
                    "stun_turns": 2,
                },
            ),
            "features": (
                "frontline_guard",
                "sensor_targeting",
                "energy_screen",
                "mental_poison_immune",
            ),
        },
        {
            "chassis_type": "Tactical Patrol Drone",
            "classification": "Security Escort",
            "armor_class": 2,
            "hd_range": (6, 7),
            "hp_dice_range": (7, 9),
            "energy_screen_range": (10, 22),
            "security_stage": 3,
            "power_source": "Hydrogen energy cell (replaceable)",
            "sensors": ["Standard (visual & audio)", "Infrared", "Telescopic"],
            "movement": "Anti-grav pods 24m/turn",
            "attacks": (
                {
                    "name": "Blaster Carbine",
                    "damage_dice": "3d6",
                    "attack_type": "ranged",
                    "flavor_kind": "blaster",
                    "stun_turns": 0,
                },
                {
                    "name": "Stun Ray Pod",
                    "damage_dice": "2d6",
                    "attack_type": "ranged",
                    "flavor_kind": "stun",
                    "stun_turns": 2,
                },
            ),
            "features": (
                "frontline_guard",
                "sensor_targeting",
                "energy_screen",
                "mental_poison_immune",
            ),
        },
        {
            "chassis_type": "Escort Automaton",
            "classification": "Security Escort",
            "armor_class": 2,
            "hd_range": (7, 8),
            "hp_dice_range": (8, 10),
            "energy_screen_range": (14, 25),
            "security_stage": 4,
            "power_source": "Compact nuclear cell",
            "sensors": [
                "Standard (visual & audio)",
                "Infrared",
                "Ultraviolet",
                "Extra-sensitive Audio",
            ],
            "movement": "Treads / Anti-grav pods 18m/turn",
            "attacks": (
                {
                    "name": "Laser Emitter",
                    "damage_dice": "3d6",
                    "attack_type": "ranged",
                    "flavor_kind": "laser",
                    "stun_turns": 0,
                },
                {
                    "name": "Blaster Carbine",
                    "damage_dice": "3d6",
                    "attack_type": "ranged",
                    "flavor_kind": "blaster",
                    "stun_turns": 0,
                },
            ),
            "features": (
                "frontline_guard",
                "sensor_targeting",
                "energy_screen",
                "mental_poison_immune",
            ),
        },
    ),
}


def _make_companion_slug(name: str, rng: random.Random) -> str:
    base_slug = slugify(name or "companion")[:64].strip("-") or "companion"
    short_hex = f"{rng.getrandbits(24):06x}"
    candidate = f"companion-{base_slug}-{short_hex}"
    if len(candidate) > 96:
        trim_len = 96 - len("companion-") - len(short_hex) - 1
        trimmed_base = base_slug[:trim_len].rstrip("-") or "companion"
        candidate = f"companion-{trimmed_base}-{short_hex}"
    return candidate


def _feature_labels_for(features: list[str]) -> list[str]:
    return [
        COMPANION_FEATURE_LABELS.get(feat, feat.replace("_", " ").title())
        for feat in features
    ]


def _weapon_name_to_companion_attack(weapon_name: str) -> dict[str, Any]:
    lower = weapon_name.strip().lower()
    if "stun" in lower or "paralysis" in lower:
        return {
            "name": weapon_name,
            "damage_dice": "2d6" if ("ray" in lower or "pod" in lower) else "1d6",
            "attack_type": "ranged" if ("ray" in lower or "pod" in lower or "emitter" in lower) else "melee",
            "flavor_kind": "stun",
            "stun_turns": 2,
        }
    if "blaster" in lower or "black ray" in lower or "fusion" in lower:
        return {
            "name": weapon_name,
            "damage_dice": "3d6",
            "attack_type": "ranged",
            "flavor_kind": "blaster",
            "stun_turns": 0,
        }
    if "laser" in lower:
        return {
            "name": weapon_name,
            "damage_dice": "3d6" if ("battery" in lower or "cannon" in lower or "emitter" in lower) else "2d6",
            "attack_type": "ranged",
            "flavor_kind": "laser",
            "stun_turns": 0,
        }
    if "vibro" in lower:
        return {
            "name": weapon_name,
            "damage_dice": "2d6",
            "attack_type": "melee",
            "flavor_kind": "vibro",
            "stun_turns": 0,
        }
    if any(tok in lower for tok in ("flame", "torch", "incinerator", "plasma")):
        return {
            "name": weapon_name,
            "damage_dice": "2d6",
            "attack_type": "ranged",
            "flavor_kind": "energy",
            "stun_turns": 0,
        }
    if any(tok in lower for tok in ("slug", "rifle", "pistol", "carbine", "cannon", "gun", "missile", "grenade")):
        return {
            "name": weapon_name,
            "damage_dice": "2d6",
            "attack_type": "ranged",
            "flavor_kind": "slug",
            "stun_turns": 0,
        }
    return {
        "name": weapon_name,
        "damage_dice": "1d8",
        "attack_type": "melee",
        "flavor_kind": "blunt",
        "stun_turns": 0,
    }


def _normalize_companion_attack(raw: dict[str, Any]) -> dict[str, Any]:
    name = str(raw.get("name") or "Manipulator Strike").strip() or "Manipulator Strike"
    damage_dice = str(raw.get("damage_dice") or "1d8").strip() or "1d8"
    attack_type = str(raw.get("attack_type") or "melee").strip().lower()
    flavor_kind = str(raw.get("flavor_kind") or "generic").strip().lower()
    stun_turns = max(0, int(raw.get("stun_turns") or 0))
    if stun_turns == 0 and ("stun" in name.lower() or "paralysis" in name.lower()):
        stun_turns = 2
    return {
        "name": name,
        "damage_dice": damage_dice,
        "attack_type": attack_type,
        "flavor_kind": flavor_kind,
        "stun_turns": stun_turns,
    }


def normalize_companion_robot(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize a companion robot entry (including legacy Phase 10 records) without mutating input."""
    data = copy.deepcopy(raw)
    slug = str(data.get("slug") or data.get("id") or "companion-unit").strip()
    name = str(data.get("name") or "Companion Robot").strip() or "Companion Robot"
    classification = str(data.get("classification") or "Robotic Unit").strip() or "Robotic Unit"
    chassis_type = str(data.get("chassis_type") or classification).strip() or classification

    max_hp = max(1, int(data.get("max_hp") or data.get("hit_points") or 30))
    if data.get("current_hp") is not None:
        current_hp = int(data["current_hp"])
    elif data.get("hit_points") is not None:
        current_hp = int(data["hit_points"])
    else:
        current_hp = max_hp
    current_hp = max(0, min(max_hp, current_hp))

    raw_status = str(data.get("status") or "active").strip().lower()
    status = "destroyed" if (raw_status == "destroyed" or current_hp <= 0) else "active"
    if status == "destroyed":
        current_hp = 0

    raw_screen_cur = max(0, int(data.get("energy_screen_hp") or 0))
    if data.get("energy_screen_max_hp") is not None:
        energy_screen_max_hp = max(0, int(data["energy_screen_max_hp"]))
    else:
        energy_screen_max_hp = raw_screen_cur
    energy_screen_hp = 0 if status == "destroyed" else min(energy_screen_max_hp, raw_screen_cur)

    armor_class = _clamp_int(
        int(data["armor_class"]) if data.get("armor_class") is not None else 3,
        1,
        10,
    )
    hit_dice = max(1, int(data.get("hit_dice") or max(1, max_hp // 5)))
    quarter_hp_threshold = max(1, int(data.get("quarter_hp_threshold") or max(1, max_hp // 4)))
    lost_hp = max(0, max_hp - current_hp)
    degradation_tier = min(3, lost_hp // quarter_hp_threshold)
    security_stage = _clamp_int(int(data.get("security_stage") or 1), 1, 5)

    raw_attacks = data.get("attacks")
    attacks: list[dict[str, Any]] = []
    if isinstance(raw_attacks, list) and raw_attacks:
        attacks = [_normalize_companion_attack(a) for a in raw_attacks if isinstance(a, dict)]

    raw_weapons = data.get("weapons")
    if isinstance(raw_weapons, list) and raw_weapons:
        weapons = [str(w).strip() for w in raw_weapons if str(w).strip()]
    else:
        weapons = [atk["name"] for atk in attacks]

    if not attacks:
        if weapons:
            attacks = [_weapon_name_to_companion_attack(w) for w in weapons]
        else:
            attacks = [
                {
                    "name": "Manipulator Claw",
                    "damage_dice": "1d8",
                    "attack_type": "melee",
                    "flavor_kind": "blunt",
                    "stun_turns": 0,
                }
            ]
            weapons = ["Manipulator Claw"]

    lower_class = f"{classification} {chassis_type} {name}".lower()
    raw_tier = str(data.get("tier") or "").strip().lower()
    if raw_tier in COMPANION_TIERS:
        tier = raw_tier
    elif any(tok in lower_class for tok in ("security", "military", "patrol", "escort", "warden", "sentinel")):
        tier = "security"
    elif any(tok in lower_class for tok in ("medical", "recon", "scout", "wilderness")):
        tier = "medical_recon"
    else:
        tier = "utility"

    raw_features = data.get("features")
    if isinstance(raw_features, list) and raw_features:
        features = [str(f).strip().lower() for f in raw_features if str(f).strip()]
    else:
        features = []
        if tier == "security":
            features.extend(["frontline_guard", "sensor_targeting"])
        elif tier == "medical_recon":
            features.extend(["medical_patch", "sensor_targeting"])
        if energy_screen_max_hp > 0:
            features.append("energy_screen")
    if "mental_poison_immune" not in features:
        features.append("mental_poison_immune")
    if energy_screen_max_hp > 0 and "energy_screen" not in features:
        features.append("energy_screen")

    # Preserve order while deduplicating
    dedup_features: list[str] = []
    for feat in features:
        if feat not in dedup_features:
            dedup_features.append(feat)

    raw_sensors = data.get("sensors")
    if isinstance(raw_sensors, list) and raw_sensors:
        sensors = [str(s).strip() for s in raw_sensors if str(s).strip()]
    elif isinstance(raw_sensors, str) and raw_sensors.strip():
        sensors = [part.strip() for part in raw_sensors.split(",") if part.strip()]
    else:
        sensors = ["Standard (visual & audio)", "Infrared"]

    power_source = str(data.get("power_source") or "Broadcast power, chemical battery").strip()
    movement = str(data.get("movement") or "12m/turn").strip()
    kills = max(0, int(data.get("kills") or 0))
    raw_image_url = str(data.get("image_url") or "").strip()
    if not raw_image_url or raw_image_url == DEFAULT_ROBOT_IMAGE_URL:
        image_url = get_companion_tier_image_url(tier)
    else:
        image_url = raw_image_url
    clearance = copy.deepcopy(data["clearance"]) if isinstance(data.get("clearance"), dict) else {}

    bond_xp = max(0, int(data.get("bond_xp") or 0))
    if bond_xp >= 300:
        bond_rank, bond_title = 5, "Iron Soulmate"
    elif bond_xp >= 180:
        bond_rank, bond_title = 4, "Wasteland Veteran"
    elif bond_xp >= 100:
        bond_rank, bond_title = 3, "Trusted Escort"
    elif bond_xp >= 40:
        bond_rank, bond_title = 2, "Field Partner"
    else:
        bond_rank, bond_title = 1, "Linked Unit"
    bond_rank5_hp_applied = bool(data.get("bond_rank5_hp_applied", False))
    expeditions_together = max(0, int(data.get("expeditions_together") or 0))
    vault_rooms_together = max(0, int(data.get("vault_rooms_together") or 0))
    raw_modules = data.get("installed_modules")
    installed_modules: list[str] = []
    if isinstance(raw_modules, list):
        for entry in raw_modules:
            clean_mod = str(entry or "").strip().lower()
            if clean_mod and clean_mod not in installed_modules:
                installed_modules.append(clean_mod)

    normalized: dict[str, Any] = {
        "id": slug,
        "slug": slug,
        "name": name,
        "tier": tier,
        "chassis_type": chassis_type,
        "classification": classification,
        "armor_class": armor_class,
        "hit_dice": hit_dice,
        "current_hp": current_hp,
        "max_hp": max_hp,
        "hit_points": current_hp,
        "energy_screen_hp": energy_screen_hp,
        "energy_screen_max_hp": energy_screen_max_hp,
        "quarter_hp_threshold": quarter_hp_threshold,
        "degradation_tier": degradation_tier,
        "security_stage": security_stage,
        "power_source": power_source,
        "sensors": sensors,
        "movement": movement,
        "weapons": weapons,
        "attacks": attacks,
        "features": dedup_features,
        "feature_labels": _feature_labels_for(dedup_features),
        "status": status,
        "kills": kills,
        "image_url": image_url,
        "clearance": clearance,
        "bond_xp": bond_xp,
        "bond_rank": bond_rank,
        "bond_title": bond_title,
        "bond_rank5_hp_applied": bond_rank5_hp_applied,
        "expeditions_together": expeditions_together,
        "vault_rooms_together": vault_rooms_together,
        "installed_modules": installed_modules,
    }
    if data.get("destroyed_at") is not None:
        normalized["destroyed_at"] = int(data["destroyed_at"])
    return normalized


def merge_companion_runtime_state(
    robot_entry: dict[str, Any],
    saved_state: dict[str, Any],
) -> dict[str, Any]:
    """Overlay latest persisted companion battle state (HP, Energy Screen, kills, bond, modules, status)."""
    merged = copy.deepcopy(robot_entry)
    norm_saved = normalize_companion_robot(saved_state)
    max_hp = int(norm_saved["max_hp"])
    current_hp = int(norm_saved["current_hp"])
    screen_max = int(norm_saved["energy_screen_max_hp"])
    screen_hp = int(norm_saved["energy_screen_hp"])
    merged["max_hp"] = max_hp
    merged["current_hp"] = current_hp
    merged["hit_points"] = current_hp
    merged["energy_screen_max_hp"] = screen_max
    merged["energy_screen_hp"] = screen_hp
    merged["kills"] = int(norm_saved["kills"])
    merged["status"] = str(norm_saved["status"])
    merged["degradation_tier"] = int(norm_saved["degradation_tier"])

    # Preserve permanent bond progression and installed chassis modules cleanly.
    merged_bond_xp = max(int(merged.get("bond_xp") or 0), int(norm_saved.get("bond_xp") or 0))
    if merged_bond_xp >= 300:
        merged_bond_rank, merged_bond_title = 5, "Iron Soulmate"
    elif merged_bond_xp >= 180:
        merged_bond_rank, merged_bond_title = 4, "Wasteland Veteran"
    elif merged_bond_xp >= 100:
        merged_bond_rank, merged_bond_title = 3, "Trusted Escort"
    elif merged_bond_xp >= 40:
        merged_bond_rank, merged_bond_title = 2, "Field Partner"
    else:
        merged_bond_rank, merged_bond_title = 1, "Linked Unit"
    merged["bond_xp"] = merged_bond_xp
    merged["bond_rank"] = merged_bond_rank
    merged["bond_title"] = merged_bond_title
    merged["bond_rank5_hp_applied"] = bool(merged.get("bond_rank5_hp_applied")) or bool(
        norm_saved.get("bond_rank5_hp_applied")
    )
    merged["expeditions_together"] = max(
        int(merged.get("expeditions_together") or 0),
        int(norm_saved.get("expeditions_together") or 0),
    )
    merged["vault_rooms_together"] = max(
        int(merged.get("vault_rooms_together") or 0),
        int(norm_saved.get("vault_rooms_together") or 0),
    )
    combined_modules: list[str] = []
    for src in (merged.get("installed_modules") or [], norm_saved.get("installed_modules") or []):
        if isinstance(src, list):
            for mod in src:
                clean_mod = str(mod or "").strip().lower()
                if clean_mod and clean_mod not in combined_modules:
                    combined_modules.append(clean_mod)
    merged["installed_modules"] = combined_modules
    if combined_modules:
        merged["armor_class"] = min(
            int(merged.get("armor_class") if merged.get("armor_class") is not None else norm_saved["armor_class"]),
            int(norm_saved["armor_class"]),
        )
        merged_features: list[str] = []
        for src in (merged.get("features") or [], norm_saved.get("features") or []):
            if isinstance(src, list):
                for feat in src:
                    clean_feat = str(feat or "").strip().lower()
                    if clean_feat and clean_feat not in merged_features:
                        merged_features.append(clean_feat)
        merged["features"] = merged_features
        merged["feature_labels"] = _feature_labels_for(merged_features)
        merged_sensors: list[str] = []
        for src in (merged.get("sensors") or [], norm_saved.get("sensors") or []):
            if isinstance(src, list):
                for sen in src:
                    clean_sen = str(sen or "").strip()
                    if clean_sen and clean_sen not in merged_sensors:
                        merged_sensors.append(clean_sen)
        merged["sensors"] = merged_sensors

    if norm_saved.get("destroyed_at") is not None:
        merged["destroyed_at"] = int(norm_saved["destroyed_at"])
    else:
        merged.pop("destroyed_at", None)
    return merged


def roll_companion_robot(
    data: GameData,
    character: CharacterSheet | None = None,
    tier: str = "random",
    name: str | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Roll a balanced 1978 Gamma World field companion robot for an explorer."""
    del data  # Reserved for future dataset-driven expansions; keeps uniform engine signature.
    normalized_tier = (tier or "random").strip().lower()
    if normalized_tier not in ("random", *COMPANION_TIERS):
        raise ValueError(
            f"Unsupported companion tier {tier!r}; expected 'random', 'utility', "
            "'medical_recon', or 'security'."
        )

    generator = _resolve_rng(rng)
    resolved_tier = (
        generator.choice(COMPANION_TIERS) if normalized_tier == "random" else normalized_tier
    )
    template = generator.choice(_COMPANION_CHASSIS_TEMPLATES[resolved_tier])

    custom_name = (name or "").strip()
    unit_name = custom_name if custom_name else generator.choice(_COMPANION_CALLSIGNS[resolved_tier])

    hd_low, hd_high = template["hd_range"]
    hit_dice = generator.randint(hd_low, hd_high)

    dice_low, dice_high = template["hp_dice_range"]
    hp_dice_count = generator.randint(dice_low, dice_high)
    hp_rolls = roll_individual(hp_dice_count, 6, rng=generator)
    max_hp = max(12, sum(hp_rolls))

    screen_low, screen_high = template["energy_screen_range"]
    energy_screen_max_hp = (
        generator.randint(screen_low, screen_high) if screen_high > 0 else 0
    )

    security_stage = int(template["security_stage"])
    attacks = [dict(atk) for atk in template["attacks"]]
    weapons = [atk["name"] for atk in attacks]
    features = list(template["features"])
    slug = _make_companion_slug(unit_name, generator)
    clearance = evaluate_robot_clearance(character, security_stage)

    return {
        "id": slug,
        "slug": slug,
        "name": unit_name,
        "tier": resolved_tier,
        "chassis_type": template["chassis_type"],
        "classification": template["classification"],
        "armor_class": int(template["armor_class"]),
        "hit_dice": hit_dice,
        "current_hp": max_hp,
        "max_hp": max_hp,
        "hit_points": max_hp,
        "energy_screen_hp": energy_screen_max_hp,
        "energy_screen_max_hp": energy_screen_max_hp,
        "quarter_hp_threshold": max(1, max_hp // 4),
        "security_stage": security_stage,
        "power_source": template["power_source"],
        "sensors": list(template["sensors"]),
        "movement": template["movement"],
        "weapons": weapons,
        "attacks": attacks,
        "features": features,
        "feature_labels": _feature_labels_for(features),
        "status": "active",
        "kills": 0,
        "image_url": get_companion_tier_image_url(resolved_tier),
        "clearance": clearance,
    }


def get_active_companion_robot(
    character: CharacterSheet | None,
) -> dict[str, Any] | None:
    """Return the explorer's active companion robot (normalized, non-mutating), or None."""
    if character is None or not character.companions:
        return None
    for entry in character.companions:
        if not isinstance(entry, dict):
            continue
        norm = normalize_companion_robot(entry)
        if norm["status"] == "active" and norm["current_hp"] > 0:
            return norm
    return None


def get_latest_companion_robot(
    character: CharacterSheet | None,
) -> dict[str, Any] | None:
    """Return the active companion robot if present, else the most recent destroyed wreck."""
    active = get_active_companion_robot(character)
    if active is not None:
        return active
    if character is None or not character.companions:
        return None
    destroyed_entries = [
        normalize_companion_robot(entry)
        for entry in character.companions
        if isinstance(entry, dict)
    ]
    if not destroyed_entries:
        return None
    destroyed_entries.sort(key=lambda item: int(item.get("destroyed_at") or 0))
    return destroyed_entries[-1]
