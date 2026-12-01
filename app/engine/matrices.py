"""Gamma World 1st Edition combat and hazard matrix resolvers."""

from __future__ import annotations

import random
from typing import Any

from app.engine.data_store import GameData
from app.engine.dice import roll_dice, roll_individual

_MATRIX2_BRACKETS: tuple[str, ...] = (
    "1",
    "2-3",
    "4-5",
    "6-8",
    "9-10",
    "11-14",
    "15+",
)


def _require_matrices(data: GameData) -> dict[str, Any]:
    if not isinstance(data.matrices, dict):
        raise ValueError("Matrices dataset is not loaded")
    return data.matrices


def _validate_range(name: str, value: int, low: int, high: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{name} must be an integer, got {value!r}")
    if value < low or value > high:
        raise ValueError(f"{name} must be between {low} and {high}, got {value}")
    return value


def _dx_to_hit_modifier(dx_score: int) -> int:
    """Compute Gamma World 1e Dexterity physical to-hit modifier.

    +1 per point over 15; -1 per point under 6; 0 for 6-15.
    """
    if dx_score > 15:
        return dx_score - 15
    if dx_score < 6:
        return dx_score - 6
    return 0


def _weapon_class_description(matrices: dict[str, Any], weapon_class: int) -> str:
    for item in matrices.get("weapon_classes", []):
        if item.get("class") == weapon_class:
            return str(item.get("description", ""))
    return ""


def _armor_class_description(matrices: dict[str, Any], target_ac: int) -> str:
    for item in matrices.get("armor_classes", []):
        if item.get("class") == target_ac:
            return str(item.get("description", ""))
    return ""


def _resolve_hd_bracket(attacker_hd: int | str) -> str:
    if isinstance(attacker_hd, str):
        stripped = attacker_hd.strip()
        if stripped in _MATRIX2_BRACKETS:
            return stripped
        try:
            hd_int = int(stripped)
        except ValueError as exc:
            raise ValueError(
                f"attacker_hd must be a positive integer or one of {_MATRIX2_BRACKETS}, got {attacker_hd!r}"
            ) from exc
    elif isinstance(attacker_hd, int) and not isinstance(attacker_hd, bool):
        hd_int = attacker_hd
    else:
        raise ValueError(f"attacker_hd must be an int or bracket string, got {attacker_hd!r}")

    if hd_int < 1:
        raise ValueError(f"attacker_hd must be at least 1, got {hd_int}")
    if hd_int == 1:
        return "1"
    if hd_int <= 3:
        return "2-3"
    if hd_int <= 5:
        return "4-5"
    if hd_int <= 8:
        return "6-8"
    if hd_int <= 10:
        return "9-10"
    if hd_int <= 14:
        return "11-14"
    return "15+"


def resolve_physical_attack_m1(
    data: GameData,
    weapon_class: int,
    target_ac: int,
    dx_score: int = 10,
    fatigue_penalty: int = 0,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve an armed attack on Physical Attack Matrix I (WC 1-16 vs AC 1-10)."""
    matrices = _require_matrices(data)
    _validate_range("weapon_class", weapon_class, 1, 16)
    _validate_range("target_ac", target_ac, 1, 10)
    _validate_range("dx_score", dx_score, 1, 30)

    if not isinstance(fatigue_penalty, int) or isinstance(fatigue_penalty, bool):
        raise ValueError(f"fatigue_penalty must be an integer, got {fatigue_penalty!r}")
    penalty = abs(fatigue_penalty)
    effective_wc = weapon_class - penalty
    dx_mod = _dx_to_hit_modifier(dx_score)
    wc_desc = _weapon_class_description(matrices, weapon_class)
    ac_desc = _armor_class_description(matrices, target_ac)

    if effective_wc <= 0:
        return {
            "matrix": "physical_attack_matrix_1",
            "weapon_class": weapon_class,
            "effective_weapon_class": effective_wc,
            "fatigue_penalty": penalty,
            "weapon_class_note": wc_desc,
            "target_ac": target_ac,
            "armor_class_note": ac_desc,
            "dx_score": dx_score,
            "dx_modifier": dx_mod,
            "can_attack": False,
            "needed_roll": None,
            "raw_roll": None,
            "modified_roll": None,
            "hit": False,
            "note": (
                "Weapon Class reduced to 0 or below by fatigue; "
                "combatant cannot attack until resting."
            ),
        }

    matrix1 = matrices["physical_attack_matrix_1"]
    needed_roll = int(matrix1["by_weapon_class"][str(effective_wc)][str(target_ac)])
    raw_roll = roll_dice(1, 20, rng=rng)
    modified_roll = raw_roll + dx_mod
    hit = modified_roll >= needed_roll

    effective_wc_desc = _weapon_class_description(matrices, effective_wc)
    notes: list[str] = []
    if penalty > 0:
        notes.append(f"Fatigue -{penalty} reduces WC {weapon_class} to WC {effective_wc}.")
    if effective_wc == 16 and target_ac == 4:
        notes.append("1978 rulebook quirk: WC 16 vs AC 4 prints 18.")

    return {
        "matrix": "physical_attack_matrix_1",
        "weapon_class": weapon_class,
        "effective_weapon_class": effective_wc,
        "fatigue_penalty": penalty,
        "weapon_class_note": effective_wc_desc or wc_desc,
        "target_ac": target_ac,
        "armor_class_note": ac_desc,
        "dx_score": dx_score,
        "dx_modifier": dx_mod,
        "can_attack": True,
        "needed_roll": needed_roll,
        "raw_roll": raw_roll,
        "modified_roll": modified_roll,
        "hit": hit,
        "note": " ".join(notes) if notes else effective_wc_desc,
    }


def resolve_physical_attack_m2(
    data: GameData,
    attacker_hd: int | str,
    target_ac: int,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve an unarmed creature attack on Physical Attack Matrix II (HD vs AC 1-10)."""
    matrices = _require_matrices(data)
    bracket = _resolve_hd_bracket(attacker_hd)
    _validate_range("target_ac", target_ac, 1, 10)

    matrix2 = matrices["physical_attack_matrix_2"]
    needed_roll = int(matrix2["by_hit_dice"][bracket][str(target_ac)])
    raw_roll = roll_dice(1, 20, rng=rng)
    hit = raw_roll >= needed_roll

    return {
        "matrix": "physical_attack_matrix_2",
        "attacker_hd": attacker_hd,
        "hd_bracket": bracket,
        "target_ac": target_ac,
        "armor_class_note": _armor_class_description(matrices, target_ac),
        "needed_roll": needed_roll,
        "raw_roll": raw_roll,
        "modified_roll": raw_roll,
        "hit": hit,
        "note": str(matrix2.get("notes", "")),
    }


def resolve_mental_attack(
    data: GameData,
    attacker_ms: int,
    defender_ms: int,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve a psionic attack on the Mental Attack Matrix (MS 3-18 vs MS 3-18)."""
    matrices = _require_matrices(data)
    _validate_range("attacker_ms", attacker_ms, 3, 18)
    _validate_range("defender_ms", defender_ms, 3, 18)

    mental = matrices["mental_attack_matrix"]
    cell = mental["by_attacker_ms"][str(attacker_ms)][str(defender_ms)]
    legend = mental.get("legend", {})

    if cell == "A":
        return {
            "matrix": "mental_attack_matrix",
            "attacker_ms": attacker_ms,
            "defender_ms": defender_ms,
            "needed_roll": "A",
            "raw_roll": None,
            "auto_hit": True,
            "no_effect": False,
            "hit": True,
            "note": str(legend.get("A", "Attack is automatically successful; no roll needed")),
            "advancement_rule": str(mental.get("advancement_rule", "")),
        }

    if cell == "NE":
        return {
            "matrix": "mental_attack_matrix",
            "attacker_ms": attacker_ms,
            "defender_ms": defender_ms,
            "needed_roll": "NE",
            "raw_roll": None,
            "auto_hit": False,
            "no_effect": True,
            "hit": False,
            "note": str(legend.get("NE", "No effect; attack is impossible")),
            "advancement_rule": str(mental.get("advancement_rule", "")),
        }

    needed_roll = int(cell)
    raw_roll = roll_dice(1, 20, rng=rng)
    hit = raw_roll >= needed_roll
    return {
        "matrix": "mental_attack_matrix",
        "attacker_ms": attacker_ms,
        "defender_ms": defender_ms,
        "needed_roll": needed_roll,
        "raw_roll": raw_roll,
        "auto_hit": False,
        "no_effect": False,
        "hit": hit,
        "note": f"Need {needed_roll}+ on 1d20; rolled {raw_roll}.",
        "advancement_rule": str(mental.get("advancement_rule", "")),
    }


def resolve_poison(
    data: GameData,
    intensity: int,
    constitution: int,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve poison exposure on the Poison Matrix (Intensity 3-18 vs CN 3-18)."""
    matrices = _require_matrices(data)
    _validate_range("intensity", intensity, 3, 18)
    _validate_range("constitution", constitution, 3, 18)

    poison = matrices["poison_matrix"]
    cell = poison["by_intensity"][str(intensity)][str(constitution)]
    antidote_rule = str(poison.get("antidote_rule", ""))
    quirk_note = (
        "1978 rulebook quirk: Poison Intensity 10 vs Constitution 11 prints D."
        if intensity == 10 and constitution == 11
        else ""
    )

    if cell == "*":
        return {
            "matrix": "poison_matrix",
            "intensity": intensity,
            "constitution": constitution,
            "result_code": "*",
            "outcome": "no_effect",
            "label": "No Effect",
            "is_death": False,
            "damage_dice": None,
            "damage_rolls": [],
            "damage_total": 0,
            "antidote_rule": antidote_rule,
            "note": quirk_note or "Victim resists the poison with no ill effects.",
        }

    if cell == "D":
        return {
            "matrix": "poison_matrix",
            "intensity": intensity,
            "constitution": constitution,
            "result_code": "D",
            "outcome": "death",
            "label": "Death (or Paralysis if paralytic)",
            "is_death": True,
            "damage_dice": None,
            "damage_rolls": [],
            "damage_total": None,
            "antidote_rule": antidote_rule,
            "note": quirk_note or "Victim dies (or is paralyzed if paralytic), regardless of HP.",
        }

    dice_count = int(cell)
    rolls = roll_individual(dice_count, 6, rng=rng)
    total = sum(rolls)
    return {
        "matrix": "poison_matrix",
        "intensity": intensity,
        "constitution": constitution,
        "result_code": str(dice_count),
        "outcome": "damage",
        "label": f"{dice_count}d6 Damage ({total} HP)",
        "is_death": False,
        "damage_dice": f"{dice_count}d6",
        "damage_rolls": rolls,
        "damage_total": total,
        "antidote_rule": antidote_rule,
        "note": f"Sustains {dice_count}d6 poison damage [{', '.join(str(r) for r in rolls)}] = {total} HP.",
    }


def _roll_random_mutation(
    data: GameData,
    rng: random.Random,
    *,
    defects_only: bool = False,
) -> dict[str, Any] | None:
    pools: list[tuple[str, list[dict[str, Any]]]] = []
    phys = [
        m for m in data.physical_mutations if (not defects_only or bool(m.get("isDefect")))
    ]
    mental = [
        m for m in data.mental_mutations if (not defects_only or bool(m.get("isDefect")))
    ]
    if phys:
        pools.append(("physical", phys))
    if mental:
        pools.append(("mental", mental))
    if not pools:
        return None

    category, pool = rng.choice(pools)
    picked = rng.choice(pool)
    return {
        "category": category,
        "number": picked.get("number"),
        "name": str(picked.get("name", "")),
        "is_defect": bool(picked.get("isDefect", False)),
        "description": str(picked.get("description", "")),
    }


def resolve_radiation(
    data: GameData,
    intensity: int,
    constitution: int,
    roll_mutation_on_m: bool = True,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Resolve radiation exposure on the Radiation Matrix (Intensity 3-18 vs CN 3-18)."""
    matrices = _require_matrices(data)
    _validate_range("intensity", intensity, 3, 18)
    _validate_range("constitution", constitution, 3, 18)

    generator = rng if rng is not None else random.Random()
    radiation = matrices["radiation_matrix"]
    cell = radiation["by_intensity"][str(intensity)][str(constitution)]
    matrix_note = str(radiation.get("notes", ""))

    if cell == 0 or cell == "0":
        return {
            "matrix": "radiation_matrix",
            "intensity": intensity,
            "constitution": constitution,
            "result_code": "0",
            "outcome": "no_effect",
            "label": "No Effect",
            "is_death": False,
            "mutation_triggered": False,
            "rolled_mutation": None,
            "death_check": None,
            "damage_dice": None,
            "damage_rolls": [],
            "damage_total": 0,
            "note": matrix_note or "No effect from exposure.",
        }

    if cell == "M":
        rolled_mutation = (
            _roll_random_mutation(data, generator) if roll_mutation_on_m else None
        )
        return {
            "matrix": "radiation_matrix",
            "intensity": intensity,
            "constitution": constitution,
            "result_code": "M",
            "outcome": "mutation",
            "label": "New Random Mutation (manifests in 1 week)",
            "is_death": False,
            "mutation_triggered": True,
            "rolled_mutation": rolled_mutation,
            "death_check": None,
            "damage_dice": None,
            "damage_rolls": [],
            "damage_total": 0,
            "note": "Victim receives a new random mutation (manifests in 1 week).",
        }

    if cell == "D":
        survival_roll = roll_dice(1, 100, rng=generator)
        survived_with_defect = survival_roll <= 20
        defect_mutation = (
            _roll_random_mutation(data, generator, defects_only=True)
            if (survived_with_defect and roll_mutation_on_m)
            else None
        )
        return {
            "matrix": "radiation_matrix",
            "intensity": intensity,
            "constitution": constitution,
            "result_code": "D",
            "outcome": "death",
            "label": (
                "Mutational Defect (20% survival)"
                if survived_with_defect
                else "Death (80% lethal)"
            ),
            "is_death": not survived_with_defect,
            "mutation_triggered": survived_with_defect,
            "rolled_mutation": defect_mutation,
            "death_check": {
                "roll": survival_roll,
                "defect_threshold": 20,
                "result": "mutational_defect" if survived_with_defect else "death",
            },
            "damage_dice": None,
            "damage_rolls": [],
            "damage_total": None,
            "note": "20% chance of mutational defect, 80% chance of death.",
        }

    dice_count = int(cell)
    rolls = roll_individual(dice_count, 6, rng=generator)
    total = sum(rolls)
    return {
        "matrix": "radiation_matrix",
        "intensity": intensity,
        "constitution": constitution,
        "result_code": str(dice_count),
        "outcome": "damage",
        "label": f"{dice_count}d6 Radiation Damage ({total} HP)",
        "is_death": False,
        "mutation_triggered": False,
        "rolled_mutation": None,
        "death_check": None,
        "damage_dice": f"{dice_count}d6",
        "damage_rolls": rolls,
        "damage_total": total,
        "note": f"Sustains {dice_count}d6 radiation damage [{', '.join(str(r) for r in rolls)}] = {total} HP.",
    }
