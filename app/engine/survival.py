"""1978 Gamma World 1st Edition survival hazards, antidotes, mutation events & medical engine.

Pure Python module (no FastAPI imports). All public functions are pure and
non-mutating: they return ``(result_dict, updated_character)`` without altering
the caller's ``CharacterSheet`` instance.
"""

from __future__ import annotations

import copy
import random
import uuid
from collections.abc import Callable
from typing import Any

from app.engine.characters import (
    TIME_FIELD_MANIPULATION,
    CharacterSheet,
    InventoryItem,
    MutationCategory,
    MutationEntry,
    compute_initial_ac,
    is_time_field_manipulation_eligible,
)
from app.engine.combat_catalog import compute_character_combat_modifiers
from app.engine.data_store import GameData
from app.engine.dice import roll_dice, roll_individual
from app.engine.matrices import resolve_poison, resolve_radiation

MAX_MUTATION_REROLLS = 10
POISON_HAZARD_KINDS: tuple[str, ...] = ("poisoned", "paralytic_poison")
REJUV_CLEARED_HAZARD_KINDS: frozenset[str] = frozenset(
    {
        "poisoned",
        "paralytic_poison",
        "radiation_sickness",
        "pending_mutation",
        "stasis",
    }
)
VALID_MEDICAL_DEVICE_MODES: tuple[str, ...] = (
    "rejuv_chamber",
    "stasis_chamber",
    "life_ray",
    "manifest_mutations",
)
HAVEN_MEDICAL_BAY_MODES: frozenset[str] = frozenset(
    {"rejuv_chamber", "stasis_chamber", "life_ray"}
)


def get_character_hazard_traits(character: CharacterSheet) -> dict[str, bool]:
    """Extract canonical 1978 poison and radiation immunity/vulnerability traits from a character."""
    combat_mods = compute_character_combat_modifiers(character)
    non_defect_names = {
        m.name.strip().lower()
        for m in (*character.physical_mutations, *character.mental_mutations)
        if not m.is_defect
    }
    has_poison_immunity = any(
        tok in name
        for name in non_defect_names
        for tok in ("poison immunity", "immunity to poison", "immune to poison")
    )
    has_radiation_immunity = any(
        tok in name
        for name in non_defect_names
        for tok in ("radiation immunity", "immunity to radiation", "immune to radiation")
    )
    return {
        "has_no_poison_resistance": bool(combat_mods.get("has_no_poison_resistance", False)),
        "has_poison_immunity": has_poison_immunity,
        "has_radiation_immunity": has_radiation_immunity,
    }


def is_explorer_in_stasis(character: CharacterSheet) -> bool:
    """Return True if the explorer is currently suspended in an Ancient Stasis Chamber."""
    return any(
        isinstance(h, dict) and str(h.get("kind") or "").strip().lower() == "stasis"
        for h in character.active_hazards
    )


def is_at_medical_facility(character: CharacterSheet) -> bool:
    """Return True iff the explorer is home at Haven Outpost (0,0) or on an Ancient Medical Bunker POI."""
    exp = character.expedition_state
    if not isinstance(exp, dict):
        return True
    cur_q = int(exp.get("current_q", 0))
    cur_r = int(exp.get("current_r", 0))
    if cur_q == 0 and cur_r == 0:
        return True
    for hex_tile in exp.get("hexes", []):
        if (
            isinstance(hex_tile, dict)
            and int(hex_tile.get("q", 999)) == cur_q
            and int(hex_tile.get("r", 999)) == cur_r
        ):
            poi = str(hex_tile.get("poi") or "").strip().lower()
            return poi in ("settlement", "medical_bunker")
    return False


def is_cur_in_item_name(name: str) -> bool:
    norm = str(name or "").strip().lower()
    return norm in ("cur-in dose", "cur-in", "cur in dose") or norm.startswith("cur-in")


def is_antidote_item_name(name: str) -> bool:
    norm = str(name or "").strip().lower()
    if not norm or is_cur_in_item_name(norm):
        return False
    return (
        norm in ("field antidote", "antidote")
        or norm.startswith("field antidote")
        or norm.startswith("antidote")
        or norm.endswith(" antidote")
    )


def _resolve_rng(rng: random.Random | None) -> random.Random:
    return rng if rng is not None else random.Random()


def _validate_intensity(value: int, *, name: str = "intensity") -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{name} must be an integer, got {value!r}")
    if value < 3 or value > 18:
        raise ValueError(f"{name} must be between 3 and 18, got {value}")
    return value


def _clamp_cn(constitution: int) -> int:
    return max(3, min(18, int(constitution)))


def _optional_flavor(
    event_key: str,
    context: dict[str, Any],
    default: str,
    rng: random.Random | None = None,
) -> str:
    """Use optional expedition_flavor narration when available; fall back to clean prose."""
    try:
        from app.engine import expedition_flavor  # type: ignore[attr-defined]

        narrator = getattr(expedition_flavor, "narrate_survival_event", None)
        if callable(narrator):
            rendered = narrator(event_key, rng=rng, **context)
            if isinstance(rendered, str) and rendered.strip():
                return rendered.strip()
    except Exception:
        pass
    return default


def _consume_inventory_item(
    inventory: list[InventoryItem],
    item_name: str,
    *,
    required: bool = True,
    prefix_match: bool = False,
) -> tuple[list[InventoryItem], str | None]:
    """Return a copied inventory with one unit of ``item_name`` consumed if available."""
    copied = [item.model_copy() for item in inventory]
    target = item_name.strip().lower()

    match_index: int | None = None
    for idx, entry in enumerate(copied):
        if entry.quantity <= 0:
            continue
        norm = entry.name.strip().lower()
        if norm == target or (prefix_match and norm.startswith(target)):
            match_index = idx
            break

    if match_index is None:
        if required:
            raise ValueError(f"Required item '{item_name}' is not in character inventory.")
        return copied, None

    slot = copied[match_index]
    consumed_name = slot.name
    if slot.quantity > 1:
        copied[match_index] = slot.model_copy(update={"quantity": slot.quantity - 1})
    else:
        copied.pop(match_index)
    return copied, consumed_name


def _consume_matching_inventory_item(
    inventory: list[InventoryItem],
    matcher: Callable[[str], bool],
    *,
    required: bool = True,
    missing_label: str = "Antidote",
) -> tuple[list[InventoryItem], str | None]:
    """Consume 1 unit of the first inventory item matching ``matcher``."""
    copied = [item.model_copy() for item in inventory]
    match_index: int | None = None
    for idx, entry in enumerate(copied):
        if entry.quantity > 0 and matcher(entry.name):
            match_index = idx
            break

    if match_index is None:
        if required:
            raise ValueError(f"Required item '{missing_label}' is not in character inventory.")
        return copied, None

    slot = copied[match_index]
    consumed_name = slot.name
    if slot.quantity > 1:
        copied[match_index] = slot.model_copy(update={"quantity": slot.quantity - 1})
    else:
        copied.pop(match_index)
    return copied, consumed_name


def _owned_mutation_names_lower(character: CharacterSheet) -> set[str]:
    names: set[str] = set()
    for mut in character.physical_mutations:
        names.add(mut.name.strip().lower())
    for mut in character.mental_mutations:
        names.add(mut.name.strip().lower())
    for hazard in character.active_hazards:
        if hazard.get("kind") == "pending_mutation":
            pending = hazard.get("mutation")
            if isinstance(pending, dict) and pending.get("name"):
                names.add(str(pending["name"]).strip().lower())
    return names


def _normalize_rolled_mutation_dict(raw: dict[str, Any], category: str) -> dict[str, Any]:
    return {
        "category": category,
        "number": raw.get("number"),
        "name": str(raw.get("name", "")).strip(),
        "is_defect": bool(raw.get("is_defect", raw.get("isDefect", False))),
        "description": str(raw.get("description", "")),
    }


def _is_candidate_mutation_valid(
    candidate: dict[str, Any] | None,
    character: CharacterSheet,
    owned_lower: set[str],
    *,
    defects_only: bool,
) -> bool:
    if not isinstance(candidate, dict):
        return False
    if candidate.get("number") is None:
        return False
    name = str(candidate.get("name", "")).strip()
    if not name or name.lower() in owned_lower:
        return False
    is_defect = bool(candidate.get("is_defect", candidate.get("isDefect", False)))
    if defects_only and not is_defect:
        return False
    category = str(candidate.get("category", "physical")).strip().lower()
    if (
        category == MutationCategory.MENTAL.value
        and name.lower() == TIME_FIELD_MANIPULATION.lower()
        and not is_time_field_manipulation_eligible(
            character.attributes.intelligence,
            character.mental_mutations,
        )
    ):
        return False
    return True


def _ensure_valid_rolled_mutation(
    data: GameData,
    character: CharacterSheet,
    initial_mutation: dict[str, Any] | None,
    *,
    defects_only: bool,
    rng: random.Random,
) -> dict[str, Any] | None:
    """Validate or reroll a radiation-induced mutation against 1E prerequisites and ownership."""
    owned_lower = _owned_mutation_names_lower(character)

    if _is_candidate_mutation_valid(
        initial_mutation,
        character,
        owned_lower,
        defects_only=defects_only,
    ):
        assert initial_mutation is not None
        cat = str(initial_mutation.get("category", "physical")).strip().lower()
        return _normalize_rolled_mutation_dict(initial_mutation, cat)

    all_pools: list[tuple[str, list[dict[str, Any]]]] = []
    phys_raw = [
        _normalize_rolled_mutation_dict(m, MutationCategory.PHYSICAL.value)
        for m in data.physical_mutations
        if m.get("number") is not None and (not defects_only or bool(m.get("isDefect", False)))
    ]
    ment_raw = [
        _normalize_rolled_mutation_dict(m, MutationCategory.MENTAL.value)
        for m in data.mental_mutations
        if m.get("number") is not None and (not defects_only or bool(m.get("isDefect", False)))
    ]
    if phys_raw:
        all_pools.append((MutationCategory.PHYSICAL.value, phys_raw))
    if ment_raw:
        all_pools.append((MutationCategory.MENTAL.value, ment_raw))

    if not all_pools:
        return None

    for _ in range(MAX_MUTATION_REROLLS):
        _cat, pool = rng.choice(all_pools)
        picked = rng.choice(pool)
        if _is_candidate_mutation_valid(
            picked,
            character,
            owned_lower,
            defects_only=defects_only,
        ):
            return picked

    # Deterministic fallback across all valid remaining entries if random draws collided.
    valid_fallback = [
        item
        for _cat, pool in all_pools
        for item in pool
        if _is_candidate_mutation_valid(
            item,
            character,
            owned_lower,
            defects_only=defects_only,
        )
    ]
    if not valid_fallback:
        return None
    return rng.choice(valid_fallback)


def _manifest_mutation_onto_lists(
    mutation_dict: dict[str, Any],
    physical_mutations: list[MutationEntry],
    mental_mutations: list[MutationEntry],
    character: CharacterSheet,
    current_ac: int,
) -> tuple[MutationEntry | None, int]:
    """Append a rolled mutation dict to the character's mutation lists and update unarmored AC."""
    raw_name = str(mutation_dict.get("name", "")).strip()
    if not raw_name:
        return None, current_ac

    raw_cat = str(mutation_dict.get("category", MutationCategory.PHYSICAL.value)).strip().lower()
    category = (
        MutationCategory.MENTAL
        if raw_cat == MutationCategory.MENTAL.value
        else MutationCategory.PHYSICAL
    )

    existing_names = {m.name.strip().lower() for m in physical_mutations} | {
        m.name.strip().lower() for m in mental_mutations
    }
    if raw_name.lower() in existing_names:
        return None, current_ac

    entry = MutationEntry(
        number=mutation_dict.get("number"),
        name=raw_name,
        category=category,
        is_defect=bool(mutation_dict.get("is_defect", mutation_dict.get("isDefect", False))),
        description=str(mutation_dict.get("description", "")),
    )

    updated_ac = current_ac
    if category == MutationCategory.PHYSICAL:
        physical_mutations.append(entry)
        if character.equipped_armor is None:
            natural_ac = compute_initial_ac(physical_mutations)
            shield_adj = 1 if character.equipped_shield else 0
            effective_unarmored = max(1, natural_ac - shield_adj)
            updated_ac = min(updated_ac, effective_unarmored)
    else:
        mental_mutations.append(entry)

    return entry, updated_ac


def _append_note(existing: str, line: str) -> str:
    combined = f"{existing}\n{line}" if existing.strip() else line
    return combined[:10000]


def _normalize_prebuilt_radiation_result(
    raw: dict[str, Any],
    intensity: int,
    cn: int,
) -> dict[str, Any] | None:
    """Validate and normalize an already-rolled Radiation Matrix result from the Referee UI."""
    if not isinstance(raw, dict):
        return None
    raw_outcome = str(raw.get("outcome") or "").strip().lower()
    if raw_outcome not in {"no_effect", "damage", "mutation", "mutational_defect", "death"}:
        return None

    res = copy.deepcopy(raw)
    res["matrix"] = str(res.get("matrix") or "radiation_matrix")
    res["intensity"] = int(res["intensity"]) if res.get("intensity") is not None else intensity
    res["constitution"] = (
        int(res["constitution"]) if res.get("constitution") is not None else cn
    )

    if res.get("damage_total") is None and res.get("damage") is not None:
        res["damage_total"] = int(res["damage"])
    elif res.get("damage_total") is not None:
        res["damage_total"] = int(res["damage_total"])

    if raw_outcome == "mutational_defect" or bool(res.get("is_defect")):
        res["outcome"] = "death" if res.get("result_code") == "D" else "mutational_defect"
        res["result_code"] = str(res.get("result_code") or "D")
        res["mutation_triggered"] = True
        res["is_death"] = False
        if res.get("death_check") is None and res.get("death_survival_roll") is not None:
            res["death_check"] = {
                "roll": int(res["death_survival_roll"]),
                "defect_threshold": 20,
                "result": "mutational_defect",
            }
    elif raw_outcome == "mutation":
        res["outcome"] = "mutation"
        res["result_code"] = str(res.get("result_code") or "M")
        res["mutation_triggered"] = True
        res["is_death"] = False
    elif raw_outcome == "death":
        death_check = res.get("death_check") if isinstance(res.get("death_check"), dict) else None
        if death_check is None and res.get("death_survival_roll") is not None:
            surv_roll = int(res["death_survival_roll"])
            survived = surv_roll <= 20
            death_check = {
                "roll": surv_roll,
                "defect_threshold": 20,
                "result": "mutational_defect" if survived else "death",
            }
            res["death_check"] = death_check
        survived_with_defect = (
            bool(res.get("mutation_triggered"))
            or bool(res.get("is_defect"))
            or (
                isinstance(death_check, dict)
                and str(death_check.get("result") or "").strip().lower() == "mutational_defect"
            )
        )
        res["outcome"] = "death"
        res["result_code"] = str(res.get("result_code") or "D")
        if survived_with_defect:
            res["mutation_triggered"] = True
            res["is_death"] = False
        else:
            res["mutation_triggered"] = False
            res["is_death"] = bool(res.get("is_death", True))
    elif raw_outcome == "damage":
        res["outcome"] = "damage"
        res["is_death"] = False
        res["mutation_triggered"] = False
        res["damage_total"] = max(0, int(res.get("damage_total") or 0))
    else:
        res["outcome"] = "no_effect"
        res["is_death"] = False
        res["mutation_triggered"] = False
        res["damage_total"] = 0

    return res


def _normalize_prebuilt_poison_result(
    raw: dict[str, Any],
    intensity: int,
    cn: int,
) -> dict[str, Any] | None:
    """Validate and normalize an already-rolled Poison Matrix result from the Referee UI."""
    if not isinstance(raw, dict):
        return None
    raw_outcome = str(raw.get("outcome") or "").strip().lower()
    if raw_outcome not in {"no_effect", "damage", "death"}:
        return None

    res = copy.deepcopy(raw)
    res["matrix"] = str(res.get("matrix") or "poison_matrix")
    res["intensity"] = int(res["intensity"]) if res.get("intensity") is not None else intensity
    res["constitution"] = (
        int(res["constitution"]) if res.get("constitution") is not None else cn
    )
    res["outcome"] = raw_outcome

    if raw_outcome == "damage":
        raw_dmg = res.get("damage_total") if res.get("damage_total") is not None else res.get("damage")
        res["damage_total"] = max(0, int(raw_dmg or 0))
        res["is_death"] = False
    elif raw_outcome == "death":
        res["is_death"] = True
    else:
        res["damage_total"] = 0
        res["is_death"] = False

    return res


def apply_radiation_exposure(
    data: GameData,
    character: CharacterSheet,
    intensity: int,
    *,
    source: str = "Wasteland Radiation",
    immediate_manifest: bool = False,
    use_anti_radiation_serum: bool = False,
    prebuilt_matrix_result: dict[str, Any] | None = None,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Resolve 1978 Gamma World radiation exposure against a character sheet."""
    _validate_intensity(intensity)
    explorer_name = character.name or "Explorer"

    if use_anti_radiation_serum:
        updated_inventory, consumed_name = _consume_inventory_item(
            character.inventory,
            "Anti-Radiation Serum",
            required=True,
        )
        updated_character = character.model_copy(
            deep=True,
            update={"inventory": updated_inventory},
        )
        default_summary = (
            f"{explorer_name} injects {consumed_name}, neutralizing Intensity {intensity} "
            f"radiation from {source} with zero ill effects."
        )
        summary = _optional_flavor(
            "radiation_immune",
            {"character_name": explorer_name, "intensity": intensity, "source": source},
            default_summary,
        )
        return (
            {
                "matrix_result": None,
                "outcome": "immune",
                "intensity": intensity,
                "source": source,
                "damage_taken": 0,
                "new_hp": updated_character.current_hp,
                "mutation_pending": None,
                "mutation_manifested": None,
                "rolled_mutation": None,
                "blocked_by_serum": True,
                "is_death": False,
                "radiation_fatal": False,
                "summary": summary,
            },
            updated_character,
        )

    traits = get_character_hazard_traits(character)
    if traits["has_radiation_immunity"]:
        updated_character = character.model_copy(deep=True)
        default_summary = (
            f"{explorer_name}'s Radiation Immunity neutralizes Intensity {intensity} "
            f"radiation from {source} with zero ill effects."
        )
        summary = _optional_flavor(
            "radiation_immune",
            {"character_name": explorer_name, "intensity": intensity, "source": source},
            default_summary,
        )
        return (
            {
                "matrix_result": None,
                "outcome": "immune",
                "intensity": intensity,
                "source": source,
                "damage_taken": 0,
                "new_hp": updated_character.current_hp,
                "mutation_pending": None,
                "mutation_manifested": None,
                "rolled_mutation": None,
                "blocked_by_serum": False,
                "immune_by_trait": True,
                "is_death": False,
                "radiation_fatal": False,
                "summary": summary,
            },
            updated_character,
        )

    generator = _resolve_rng(rng)
    cn = _clamp_cn(character.attributes.constitution)
    normalized_prebuilt = (
        _normalize_prebuilt_radiation_result(prebuilt_matrix_result, intensity, cn)
        if prebuilt_matrix_result is not None
        else None
    )
    if normalized_prebuilt is not None:
        matrix_result = normalized_prebuilt
    else:
        matrix_result = resolve_radiation(
            data,
            intensity,
            cn,
            roll_mutation_on_m=True,
            rng=generator,
        )

    new_hp = character.current_hp
    damage_taken = 0
    mutation_pending: dict[str, Any] | None = None
    mutation_manifested: dict[str, Any] | None = None
    rolled_mutation: dict[str, Any] | None = None
    radiation_fatal = False

    phys_mutations = [m.model_copy() for m in character.physical_mutations]
    ment_mutations = [m.model_copy() for m in character.mental_mutations]
    hazards = copy.deepcopy(character.active_hazards)
    armor_class = character.armor_class
    notes = character.notes

    raw_outcome = str(matrix_result["outcome"])
    is_death = bool(matrix_result.get("is_death", False))
    mutation_triggered = bool(matrix_result.get("mutation_triggered", False))

    if raw_outcome == "damage":
        damage_taken = int(matrix_result.get("damage_total") or 0)
        new_hp = max(-999, character.current_hp - damage_taken)
        outcome = "damage"
        default_summary = (
            f"{explorer_name} absorbs Intensity {intensity} radiation from {source} "
            f"for {damage_taken} HP damage ({new_hp}/{character.max_hp} HP)."
        )
    elif mutation_triggered:
        defects_only = (
            matrix_result.get("result_code") == "D"
            or bool(matrix_result.get("is_defect"))
            or raw_outcome == "mutational_defect"
        )
        rolled_mutation = _ensure_valid_rolled_mutation(
            data,
            character,
            matrix_result.get("rolled_mutation"),
            defects_only=defects_only,
            rng=generator,
        )
        matrix_result = {**matrix_result, "rolled_mutation": rolled_mutation}
        outcome = "mutational_defect" if defects_only else "mutation"

        if rolled_mutation is not None:
            if immediate_manifest:
                entry, armor_class = _manifest_mutation_onto_lists(
                    rolled_mutation,
                    phys_mutations,
                    ment_mutations,
                    character,
                    armor_class,
                )
                if entry is not None:
                    mutation_manifested = entry.model_dump(mode="json")
                default_summary = (
                    f"{explorer_name} suffers Intensity {intensity} radiation from {source} "
                    f"and immediately manifests {rolled_mutation['name']}!"
                )
            else:
                pending_entry = {
                    "id": f"mut-{uuid.uuid4().hex[:8]}",
                    "kind": "pending_mutation",
                    "mutation": copy.deepcopy(rolled_mutation),
                    "days_remaining": 7,
                    "source": source,
                }
                hazards.append(pending_entry)
                mutation_pending = copy.deepcopy(pending_entry)
                default_summary = (
                    f"{explorer_name} absorbs Intensity {intensity} mutagenic radiation from "
                    f"{source}: {rolled_mutation['name']} will manifest in 7 days."
                )
        else:
            default_summary = (
                f"{explorer_name} absorbs Intensity {intensity} mutagenic radiation from {source}, "
                f"but no further unique mutations can manifest."
            )
    elif is_death:
        outcome = "death"
        radiation_fatal = True
        new_hp = min(0, character.current_hp)
        fatal_note = (
            f"[radiation_fatal] Lethal Intensity {intensity} radiation exposure from {source}."
        )
        notes = _append_note(notes, fatal_note)
        hazards.append(
            {
                "id": f"haz-{uuid.uuid4().hex[:8]}",
                "kind": "radiation_sickness",
                "intensity": intensity,
                "fatal": True,
                "source": source,
                "note": "radiation_fatal",
            }
        )
        default_summary = (
            f"{explorer_name} succumbs to lethal Intensity {intensity} radiation from {source} "
            f"(radiation_fatal; HP reduced to {new_hp})."
        )
    else:
        outcome = "no_effect"
        default_summary = (
            f"{explorer_name}'s constitution shrugs off Intensity {intensity} radiation "
            f"from {source} with no ill effect."
        )

    updated_character = character.model_copy(
        deep=True,
        update={
            "current_hp": new_hp,
            "armor_class": armor_class,
            "physical_mutations": phys_mutations,
            "mental_mutations": ment_mutations,
            "active_hazards": hazards,
            "notes": notes,
        },
    )

    summary = _optional_flavor(
        f"radiation_{outcome}",
        {
            "character_name": explorer_name,
            "intensity": intensity,
            "source": source,
            "damage_taken": damage_taken,
            "rolled_mutation": rolled_mutation,
        },
        default_summary,
    )

    return (
        {
            "matrix_result": matrix_result,
            "outcome": outcome,
            "intensity": intensity,
            "source": source,
            "damage_taken": damage_taken,
            "new_hp": new_hp,
            "mutation_pending": mutation_pending,
            "mutation_manifested": mutation_manifested,
            "rolled_mutation": rolled_mutation,
            "blocked_by_serum": False,
            "is_death": is_death,
            "radiation_fatal": radiation_fatal,
            "summary": summary,
        },
        updated_character,
    )


def apply_poison_exposure(
    data: GameData,
    character: CharacterSheet,
    intensity: int,
    *,
    source: str = "Wasteland Venom",
    paralytic: bool = False,
    prebuilt_matrix_result: dict[str, Any] | None = None,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Resolve 1978 Gamma World poison exposure including the 2-round Antidote Window."""
    _validate_intensity(intensity)
    generator = _resolve_rng(rng)
    explorer_name = character.name or "Explorer"
    cn = _clamp_cn(character.attributes.constitution)

    traits = get_character_hazard_traits(character)
    no_poison_resistance = bool(traits["has_no_poison_resistance"])

    if traits["has_poison_immunity"] and not no_poison_resistance:
        updated_character = character.model_copy(deep=True)
        default_summary = (
            f"{explorer_name}'s Poison Immunity neutralizes Intensity {intensity} "
            f"poison from {source} with zero ill effects."
        )
        return (
            {
                "matrix_result": None,
                "outcome": "immune",
                "intensity": intensity,
                "source": source,
                "damage_taken": 0,
                "new_hp": updated_character.current_hp,
                "hazard_added": None,
                "antidote_window_rounds": 0,
                "escalated_no_poison_resistance": False,
                "immune_by_trait": True,
                "summary": default_summary,
            },
            updated_character,
        )

    normalized_prebuilt = (
        _normalize_prebuilt_poison_result(prebuilt_matrix_result, intensity, cn)
        if prebuilt_matrix_result is not None
        else None
    )
    if normalized_prebuilt is not None:
        matrix_result = normalized_prebuilt
    else:
        matrix_result = resolve_poison(data, intensity, cn, rng=generator)
    raw_outcome = str(matrix_result["outcome"])

    new_hp = character.current_hp
    damage_taken = 0
    hazard_added: dict[str, Any] | None = None
    antidote_window_rounds = 0
    escalated = False
    hazards = copy.deepcopy(character.active_hazards)

    if raw_outcome == "death" or no_poison_resistance:
        escalated = raw_outcome != "death" and no_poison_resistance
        if paralytic:
            hazard_added = {
                "id": f"haz-{uuid.uuid4().hex[:8]}",
                "kind": "paralytic_poison",
                "intensity": intensity,
                "rounds_remaining": 3,
                "source": source,
            }
            hazards.append(copy.deepcopy(hazard_added))
            outcome = "paralytic"
            antidote_window_rounds = 3
            default_summary = (
                f"{explorer_name} is struck by Intensity {intensity} paralytic toxin from "
                f"{source} (paralyzed for 3 rounds)."
            )
        else:
            hazard_added = {
                "id": f"haz-{uuid.uuid4().hex[:8]}",
                "kind": "poisoned",
                "intensity": intensity,
                "lethal_pending": True,
                "rounds_remaining": 2,
                "source": source,
            }
            hazards.append(copy.deepcopy(hazard_added))
            outcome = "death_window"
            antidote_window_rounds = 2
            escalation_note = " (No Resistance to Poison defect escalated exposure!)" if escalated else ""
            default_summary = (
                f"{explorer_name} is stricken by lethal Intensity {intensity} poison from "
                f"{source}! 2 melee rounds remain to administer an antidote{escalation_note}."
            )
    elif raw_outcome == "damage":
        damage_taken = int(matrix_result.get("damage_total") or 0)
        new_hp = max(-999, character.current_hp - damage_taken)
        outcome = "damage"
        default_summary = (
            f"{explorer_name} suffers {damage_taken} HP damage from Intensity {intensity} "
            f"poison ({source}; {new_hp}/{character.max_hp} HP)."
        )
    else:
        outcome = "no_effect"
        default_summary = (
            f"{explorer_name} resists Intensity {intensity} poison from {source} with no ill effect."
        )

    updated_character = character.model_copy(
        deep=True,
        update={
            "current_hp": new_hp,
            "active_hazards": hazards,
        },
    )

    summary = _optional_flavor(
        f"poison_{outcome}",
        {
            "character_name": explorer_name,
            "intensity": intensity,
            "source": source,
            "damage_taken": damage_taken,
            "antidote_window_rounds": antidote_window_rounds,
        },
        default_summary,
    )

    return (
        {
            "matrix_result": matrix_result,
            "outcome": outcome,
            "intensity": intensity,
            "source": source,
            "damage_taken": damage_taken,
            "new_hp": new_hp,
            "hazard_added": hazard_added,
            "antidote_window_rounds": antidote_window_rounds,
            "escalated_no_poison_resistance": escalated,
            "summary": summary,
        },
        updated_character,
    )


def apply_antidote_treatment(
    data: GameData,
    character: CharacterSheet,
    *,
    antidote_intensity: int | None = None,
    use_cur_in_dose: bool = False,
    hazard_id: str | None = None,
    require_inventory: bool = False,
    referee_override: bool = False,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Treat an active poison hazard using Cur-In Dose or a 1978 intensity-matched Antidote."""
    generator = _resolve_rng(rng)
    explorer_name = character.name or "Explorer"
    hazards = copy.deepcopy(character.active_hazards)

    target_index: int | None = None
    for idx, hazard in enumerate(hazards):
        if hazard.get("kind") not in POISON_HAZARD_KINDS:
            continue
        if hazard_id is not None and hazard.get("id") != hazard_id:
            continue
        target_index = idx
        break

    if target_index is None:
        if hazard_id is not None:
            raise ValueError(f"No active poison hazard found with id '{hazard_id}'.")
        raise ValueError("Character has no active poison hazard to treat.")

    target_hazard = hazards.pop(target_index)
    poison_intensity = int(target_hazard.get("intensity", 10))
    lethal_pending = bool(target_hazard.get("lethal_pending", False))
    antidote_rule = str(
        (data.matrices or {}).get("poison_matrix", {}).get("antidote_rule", "")
    )

    if use_cur_in_dose:
        if referee_override:
            updated_inventory = [item.model_copy() for item in character.inventory]
            consumed_name: str | None = None
        else:
            updated_inventory, consumed_name = _consume_matching_inventory_item(
                character.inventory,
                is_cur_in_item_name,
                required=True,
                missing_label="Cur-In Dose",
            )
        updated_character = character.model_copy(
            deep=True,
            update={
                "inventory": updated_inventory,
                "active_hazards": hazards,
            },
        )
        default_summary = (
            f"{explorer_name} takes {consumed_name or 'Cur-In Dose'}, completely neutralizing the "
            f"Intensity {poison_intensity} poison with 0 damage."
        )
        summary = _optional_flavor(
            "antidote_cur_in",
            {"character_name": explorer_name, "poison_intensity": poison_intensity},
            default_summary,
        )
        return (
            {
                "succeeded": True,
                "matched_intensity": True,
                "chance_percent": 100,
                "roll": None,
                "converted_damage": 0,
                "damage_rolls": [],
                "poison_intensity": poison_intensity,
                "antidote_intensity": None,
                "new_hp": updated_character.current_hp,
                "used_cur_in": True,
                "consumed_inventory_item": consumed_name,
                "referee_override": bool(referee_override),
                "hazard_cleared": target_hazard,
                "antidote_rule": antidote_rule,
                "summary": summary,
            },
            updated_character,
        )

    resolved_intensity = (
        poison_intensity
        if antidote_intensity is None
        else _validate_intensity(antidote_intensity, name="antidote_intensity")
    )

    if referee_override:
        updated_inventory = [item.model_copy() for item in character.inventory]
        consumed_name = None
    else:
        updated_inventory, consumed_name = _consume_matching_inventory_item(
            character.inventory,
            is_antidote_item_name,
            required=require_inventory,
            missing_label="Field Antidote",
        )

    matched_intensity = resolved_intensity == poison_intensity
    roll: int | None = None
    damage_rolls: list[int] = []
    converted_damage = 0
    new_hp = character.current_hp

    if matched_intensity:
        chance_percent = 100
        succeeded = True
        damage_rolls = roll_individual(2, 6, rng=generator)
        converted_damage = sum(damage_rolls)
        new_hp = max(-999, character.current_hp - converted_damage)
        default_summary = (
            f"Matched Intensity {resolved_intensity} antidote saves {explorer_name}! "
            f"Lethal toxin converts to 2d6 ({converted_damage}) HP damage ({new_hp}/{character.max_hp} HP)."
        )
    else:
        diff = abs(resolved_intensity - poison_intensity)
        chance_percent = max(5, min(95, 50 - diff * 10))
        roll = roll_dice(1, 100, rng=generator)
        succeeded = roll <= chance_percent
        if succeeded:
            damage_rolls = roll_individual(2, 6, rng=generator)
            converted_damage = sum(damage_rolls)
            new_hp = max(-999, character.current_hp - converted_damage)
            default_summary = (
                f"Mismatched Intensity {resolved_intensity} antidote succeeds against Intensity "
                f"{poison_intensity} poison (rolled {roll}% <= {chance_percent}%), converting "
                f"toxin to 2d6 ({converted_damage}) HP damage ({new_hp}/{character.max_hp} HP)."
            )
        elif lethal_pending:
            new_hp = min(0, character.current_hp)
            default_summary = (
                f"Mismatched Intensity {resolved_intensity} antidote fails against Intensity "
                f"{poison_intensity} lethal poison (rolled {roll}% > {chance_percent}%): "
                f"toxin takes fatal hold ({new_hp}/{character.max_hp} HP)."
            )
        else:
            damage_rolls = roll_individual(2, 6, rng=generator)
            converted_damage = sum(damage_rolls)
            new_hp = max(-999, character.current_hp - converted_damage)
            default_summary = (
                f"Mismatched Intensity {resolved_intensity} antidote fails (rolled {roll}% > "
                f"{chance_percent}%): {explorer_name} suffers 2d6 ({converted_damage}) HP toxin damage."
            )

    updated_character = character.model_copy(
        deep=True,
        update={
            "current_hp": new_hp,
            "inventory": updated_inventory,
            "active_hazards": hazards,
        },
    )

    summary = _optional_flavor(
        "antidote_success" if succeeded else "antidote_failure",
        {
            "character_name": explorer_name,
            "poison_intensity": poison_intensity,
            "antidote_intensity": resolved_intensity,
            "chance_percent": chance_percent,
            "roll": roll,
            "converted_damage": converted_damage,
        },
        default_summary,
    )

    return (
        {
            "succeeded": succeeded,
            "matched_intensity": matched_intensity,
            "chance_percent": chance_percent,
            "roll": roll,
            "converted_damage": converted_damage,
            "damage_rolls": damage_rolls,
            "poison_intensity": poison_intensity,
            "antidote_intensity": resolved_intensity,
            "new_hp": new_hp,
            "used_cur_in": False,
            "consumed_inventory_item": consumed_name,
            "hazard_cleared": target_hazard,
            "antidote_rule": antidote_rule,
            "summary": summary,
        },
        updated_character,
    )


def apply_advanced_medical_device(
    data: GameData,
    character: CharacterSheet,
    device_mode: str,
    *,
    consume_from_inventory: bool = False,
    referee_override: bool = False,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Operate an Ancient high-tech medical device or force pending mutations to manifest."""
    _ = (data, rng)  # Retained for consistent engine signature & future extensions
    mode = str(device_mode or "").strip().lower()
    if mode not in VALID_MEDICAL_DEVICE_MODES:
        raise ValueError(
            f"Unsupported device_mode {device_mode!r}. "
            f"Expected one of: {', '.join(VALID_MEDICAL_DEVICE_MODES)}."
        )

    exiting_stasis = mode == "stasis_chamber" and is_explorer_in_stasis(character)
    if (
        mode in HAVEN_MEDICAL_BAY_MODES
        and not exiting_stasis
        and not referee_override
        and not is_at_medical_facility(character)
    ):
        raise ValueError(
            "Ancient medical bays are only available at Haven Outpost or an Ancient Medical Bunker."
        )

    explorer_name = character.name or "Explorer"
    hazards = copy.deepcopy(character.active_hazards)
    inventory = [item.model_copy() for item in character.inventory]
    consumed_name: str | None = None

    if mode == "rejuv_chamber":
        if consume_from_inventory:
            inventory, consumed_name = _consume_inventory_item(
                inventory,
                "Rejuv-Chamber",
                required=True,
            )
        cleared: list[dict[str, Any]] = []
        remaining: list[dict[str, Any]] = []
        for hazard in hazards:
            if hazard.get("kind") in REJUV_CLEARED_HAZARD_KINDS:
                cleared.append(hazard)
            else:
                remaining.append(hazard)
        new_hp = character.max_hp
        hp_restored = max(0, new_hp - character.current_hp)
        updated_character = character.model_copy(
            deep=True,
            update={
                "current_hp": new_hp,
                "inventory": inventory,
                "active_hazards": remaining,
            },
        )
        default_summary = (
            f"The Rejuv-Chamber restores {explorer_name} to full health ({new_hp}/{character.max_hp} HP) "
            f"and purges {len(cleared)} active hazard(s)."
        )
        summary = _optional_flavor(
            "rejuv_chamber",
            {"character_name": explorer_name, "hp_restored": hp_restored, "cleared_count": len(cleared)},
            default_summary,
        )
        return (
            {
                "device_mode": mode,
                "previous_hp": character.current_hp,
                "new_hp": new_hp,
                "hp_restored": hp_restored,
                "hazards_cleared": cleared,
                "remaining_hazards": remaining,
                "consumed_inventory_item": consumed_name,
                "summary": summary,
            },
            updated_character,
        )

    if mode == "stasis_chamber":
        if consume_from_inventory:
            inventory, consumed_name = _consume_inventory_item(
                inventory,
                "Stasis Chamber",
                required=True,
            )
        already_in_stasis = is_explorer_in_stasis(character)
        if already_in_stasis:
            hazards = [
                h
                for h in hazards
                if not (
                    isinstance(h, dict)
                    and str(h.get("kind") or "").strip().lower() == "stasis"
                )
            ]
            entering_stasis = False
            default_summary = (
                f"{explorer_name} emerges from the Ancient Stasis Chamber; biological timers resume."
            )
        else:
            hazards.append(
                {
                    "id": "stasis-chamber",
                    "kind": "stasis",
                    "note": "Suspended in Ancient Stasis Chamber; hazards paused.",
                }
            )
            entering_stasis = True
            default_summary = (
                f"{explorer_name} enters the Ancient Stasis Chamber; all active hazards are paused."
            )

        updated_character = character.model_copy(
            deep=True,
            update={
                "inventory": inventory,
                "active_hazards": hazards,
            },
        )
        summary = _optional_flavor(
            "stasis_enter" if entering_stasis else "stasis_exit",
            {"character_name": explorer_name, "entering_stasis": entering_stasis},
            default_summary,
        )
        return (
            {
                "device_mode": mode,
                "entering_stasis": entering_stasis,
                "in_stasis": entering_stasis,
                "new_hp": updated_character.current_hp,
                "active_hazards": hazards,
                "consumed_inventory_item": consumed_name,
                "summary": summary,
            },
            updated_character,
        )

    if mode == "life_ray":
        if consume_from_inventory:
            inventory, consumed_name = _consume_inventory_item(
                inventory,
                "Life Ray",
                required=True,
            )
        was_dead = character.current_hp <= 0
        new_hp = max(1, character.max_hp // 2) if was_dead else character.max_hp
        hp_restored = max(0, new_hp - character.current_hp)

        cleared = []
        remaining = []
        for hazard in hazards:
            is_lethal_poison = hazard.get("kind") == "poisoned" or bool(
                hazard.get("lethal_pending", False)
            )
            is_fatal_rad = hazard.get("kind") == "radiation_sickness" and bool(
                hazard.get("fatal", False)
            )
            if is_lethal_poison or is_fatal_rad:
                cleared.append(hazard)
            else:
                remaining.append(hazard)

        updated_character = character.model_copy(
            deep=True,
            update={
                "current_hp": new_hp,
                "inventory": inventory,
                "active_hazards": remaining,
            },
        )
        if was_dead:
            default_summary = (
                f"The Ancient Life Ray revives {explorer_name} from the brink of death to "
                f"{new_hp}/{character.max_hp} HP!"
            )
        else:
            default_summary = (
                f"The Ancient Life Ray bathes {explorer_name} in restorative energy, restoring "
                f"full health ({new_hp}/{character.max_hp} HP)."
            )
        summary = _optional_flavor(
            "life_ray_revive" if was_dead else "life_ray_heal",
            {"character_name": explorer_name, "new_hp": new_hp, "revived": was_dead},
            default_summary,
        )
        return (
            {
                "device_mode": mode,
                "revived": was_dead,
                "previous_hp": character.current_hp,
                "new_hp": new_hp,
                "hp_restored": hp_restored,
                "hazards_cleared": cleared,
                "remaining_hazards": remaining,
                "consumed_inventory_item": consumed_name,
                "summary": summary,
            },
            updated_character,
        )

    # mode == "manifest_mutations"
    phys_mutations = [m.model_copy() for m in character.physical_mutations]
    ment_mutations = [m.model_copy() for m in character.mental_mutations]
    armor_class = character.armor_class
    manifested: list[dict[str, Any]] = []
    remaining = []

    for hazard in hazards:
        if hazard.get("kind") == "pending_mutation":
            mut_payload = hazard.get("mutation")
            if isinstance(mut_payload, dict):
                entry, armor_class = _manifest_mutation_onto_lists(
                    mut_payload,
                    phys_mutations,
                    ment_mutations,
                    character,
                    armor_class,
                )
                if entry is not None:
                    manifested.append(entry.model_dump(mode="json"))
        else:
            remaining.append(hazard)

    updated_character = character.model_copy(
        deep=True,
        update={
            "armor_class": armor_class,
            "physical_mutations": phys_mutations,
            "mental_mutations": ment_mutations,
            "active_hazards": remaining,
        },
    )
    if manifested:
        names_list = ", ".join(m["name"] for m in manifested)
        default_summary = f"{explorer_name} manifests pending mutation(s): {names_list}."
    else:
        default_summary = f"{explorer_name} had no pending mutations ready to manifest."

    summary = _optional_flavor(
        "manifest_mutations",
        {"character_name": explorer_name, "manifested_mutations": manifested},
        default_summary,
    )
    return (
        {
            "device_mode": mode,
            "manifested_mutations": manifested,
            "new_hp": updated_character.current_hp,
            "new_armor_class": armor_class,
            "remaining_hazards": remaining,
            "summary": summary,
        },
        updated_character,
    )


def tick_survival_day(
    data: GameData,
    character: CharacterSheet,
    days: int = 1,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any], CharacterSheet]:
    """Advance wasteland survival timers by ``days``; pauses if explorer is in Stasis."""
    _ = (data, rng)
    if not isinstance(days, int) or isinstance(days, bool) or days < 1:
        raise ValueError(f"days must be a positive integer, got {days!r}")

    explorer_name = character.name or "Explorer"
    hazards = copy.deepcopy(character.active_hazards)
    in_stasis = any(h.get("kind") == "stasis" for h in hazards)

    if in_stasis:
        remaining_pending = [h for h in hazards if h.get("kind") == "pending_mutation"]
        default_summary = (
            f"{days} day(s) pass while {explorer_name} rests in Stasis; all biological "
            f"hazards and mutation timers remain frozen."
        )
        summary = _optional_flavor(
            "survival_day_stasis",
            {"character_name": explorer_name, "days": days},
            default_summary,
        )
        return (
            {
                "days_elapsed": days,
                "paused_by_stasis": True,
                "manifested_mutations": [],
                "remaining_pending": remaining_pending,
                "expired_poisons": [],
                "cleared_hazards": [],
                "new_hp": character.current_hp,
                "new_armor_class": character.armor_class,
                "summary": summary,
            },
            character.model_copy(deep=True),
        )

    phys_mutations = [m.model_copy() for m in character.physical_mutations]
    ment_mutations = [m.model_copy() for m in character.mental_mutations]
    armor_class = character.armor_class
    new_hp = character.current_hp
    notes = character.notes
    manifested: list[dict[str, Any]] = []
    remaining_pending: list[dict[str, Any]] = []
    expired_poisons: list[dict[str, Any]] = []
    cleared_hazards: list[dict[str, Any]] = []
    new_hazards: list[dict[str, Any]] = []

    for hazard in hazards:
        kind = hazard.get("kind")
        if kind == "pending_mutation":
            days_left = int(hazard.get("days_remaining", 7)) - days
            if days_left <= 0:
                mut_payload = hazard.get("mutation")
                if isinstance(mut_payload, dict):
                    entry, armor_class = _manifest_mutation_onto_lists(
                        mut_payload,
                        phys_mutations,
                        ment_mutations,
                        character,
                        armor_class,
                    )
                    if entry is not None:
                        manifested.append(entry.model_dump(mode="json"))
            else:
                updated_hazard = {**hazard, "days_remaining": days_left}
                new_hazards.append(updated_hazard)
                remaining_pending.append(copy.deepcopy(updated_hazard))
        elif kind == "poisoned" and bool(hazard.get("lethal_pending", False)):
            new_hp = min(0, new_hp)
            expired_hazard = {
                **hazard,
                "lethal_pending": False,
                "rounds_remaining": 0,
                "lethal_expired": True,
                "fatal": True,
            }
            new_hazards.append(expired_hazard)
            expired_poisons.append(copy.deepcopy(expired_hazard))
            poison_intensity = hazard.get("intensity", "?")
            poison_source = str(hazard.get("source") or "lethal toxin")
            notes = _append_note(
                notes,
                f"[poison_fatal] Untreated Intensity {poison_intensity} poison from "
                f"{poison_source} expired after the 2-round antidote window (HP reduced to {new_hp}).",
            )
        elif kind == "paralytic_poison" and int(hazard.get("rounds_remaining") or 0) > 0:
            cleared_hazards.append(copy.deepcopy(hazard))
        else:
            new_hazards.append(hazard)

    updated_character = character.model_copy(
        deep=True,
        update={
            "current_hp": new_hp,
            "armor_class": armor_class,
            "physical_mutations": phys_mutations,
            "mental_mutations": ment_mutations,
            "active_hazards": new_hazards,
            "notes": notes,
        },
    )

    summary_parts: list[str] = []
    if expired_poisons:
        summary_parts.append(
            f"Untreated lethal poison expired during {days} day(s) of travel/rest "
            f"({explorer_name} reduced to {new_hp}/{character.max_hp} HP)!"
        )
    if cleared_hazards:
        summary_parts.append(
            f"{len(cleared_hazards)} temporary paralytic toxin effect(s) wore off."
        )
    if manifested:
        names_list = ", ".join(m["name"] for m in manifested)
        summary_parts.append(
            f"After {days} day(s) in the wasteland, {explorer_name} manifests: {names_list}!"
        )
    if not summary_parts:
        summary_parts.append(
            f"{days} day(s) elapse for {explorer_name}; {len(remaining_pending)} pending "
            f"mutation(s) continue incubating."
        )
    default_summary = " ".join(summary_parts)

    summary = _optional_flavor(
        "survival_day_tick",
        {
            "character_name": explorer_name,
            "days": days,
            "manifested_mutations": manifested,
            "remaining_pending": remaining_pending,
        },
        default_summary,
    )

    return (
        {
            "days_elapsed": days,
            "paused_by_stasis": False,
            "manifested_mutations": manifested,
            "remaining_pending": remaining_pending,
            "expired_poisons": expired_poisons,
            "cleared_hazards": cleared_hazards,
            "new_hp": new_hp,
            "new_armor_class": armor_class,
            "summary": summary,
        },
        updated_character,
    )
