"""Phase 4 engine: Mutant Creature & Sentient Plant Generator and Robotic Unit Workshop."""

from __future__ import annotations

import random
import re
from typing import Any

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
