"""Faithful 1978 Gamma World 1st Edition character generation and rules engine."""

from __future__ import annotations

import random
import re
from collections import Counter
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.engine.data_store import GameData
from app.engine.dice import roll_dice, roll_individual

MAX_REROLL_ATTEMPTS = 25
TIME_FIELD_MANIPULATION = "Time Field Manipulation"
HEIGHTENED_INTELLIGENCE = "Heightened Intelligence"

_PERCENT_RANGE_RE = re.compile(r"^\s*(\d+)\s*(?:[-–]\s*(\d+))?\s*%?\s*$")

# Fallback 1E Charisma Table (matches data/attributes.json)
_DEFAULT_CHARISMA_TABLE: dict[int, tuple[int, int, int]] = {
    # score: (max_followers, morale_mod, reaction_mod)
    3: (1, -3, -3),
    4: (1, -3, -2),
    5: (2, -2, -2),
    6: (2, -2, -1),
    7: (3, -1, -1),
    8: (3, -1, 0),
    9: (4, 0, 0),
    10: (4, 0, 0),
    11: (4, 0, 0),
    12: (5, 0, 0),
    13: (5, 0, 1),
    14: (6, 1, 1),
    15: (7, 1, 2),
    16: (8, 2, 2),
    17: (10, 2, 3),
    18: (15, 3, 3),
}


class CharacterType(str, Enum):
    PSH = "Pure Strain Human"
    HUMANOID = "Humanoid"
    MUTATED_ANIMAL = "Mutated Animal"
    SENTIENT_PLANT = "Sentient Plant"


class AttributeRollMethod(str, Enum):
    STANDARD_3D6 = "3d6"
    HEROIC_4D6 = "4d6_drop_lowest"


class MutationSelectionMethod(str, Enum):
    RANDOM_ROLL = "method_1"
    PLAYER_CHOICE_DEFECT_ASSIGN = "method_2"


class MutationCategory(str, Enum):
    PHYSICAL = "physical"
    MENTAL = "mental"
    PLANT = "plant"


class Attributes(BaseModel):
    mental_strength: int = Field(..., ge=1, le=30)
    intelligence: int = Field(..., ge=1, le=30)
    dexterity: int = Field(..., ge=1, le=30)
    charisma: int = Field(..., ge=1, le=30)
    constitution: int = Field(..., ge=1, le=30)
    physical_strength: int = Field(..., ge=1, le=30)


class DerivedModifiers(BaseModel):
    in_artifact_mod: int = 0
    dx_to_hit_mod: int = 0
    ps_damage_mod: int = 0
    ch_reaction_mod: int = 0
    ch_max_followers: int = 4
    ch_morale_mod: int = 0
    psh_robot_recognition: bool = False


class MutationEntry(BaseModel):
    number: int | None = None
    name: str
    category: MutationCategory
    is_defect: bool = False
    description: str = ""
    human_percentage: str = ""
    animal_percentage: str = ""


class MutationSlot(BaseModel):
    slot_id: str
    category: MutationCategory
    slot_index: int
    is_choice_required: bool
    is_defect_slot: bool = False
    roll: int | None = None
    assigned_mutation: MutationEntry | None = None


class InventoryItem(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    quantity: int = Field(default=1, ge=0, le=99999)
    notes: str = Field(default="", max_length=500)
    relic_artifact_id: str = Field(default="", max_length=120)
    relic_condition: str = Field(default="", max_length=80)
    relic_chart: str = Field(default="", max_length=8)
    item_uid: str = Field(default="", max_length=64)
    catalog_id: str = Field(default="", max_length=120)
    shots_remaining: int | None = Field(default=None, ge=0, le=99999)
    max_shots: int | None = Field(default=None, ge=0, le=99999)
    item_condition: str = Field(default="", max_length=80)
    relic_examined: bool = False


class EquippedWeapon(BaseModel):
    id: str = Field(..., min_length=1, max_length=120)
    name: str = Field(..., min_length=1, max_length=160)
    weapon_class: int = Field(..., ge=1, le=16)
    damage_dice: str = Field(..., min_length=1, max_length=120)
    damage_large: str | None = Field(default=None, max_length=120)
    range_m: int | None = Field(default=None, ge=0, le=100_000)
    is_ranged: bool = False
    is_powered: bool = False
    shots_remaining: int | None = Field(default=None, ge=0, le=99999)
    max_shots: int | None = Field(default=None, ge=0, le=99999)
    fatigue_key: str | None = Field(default=None, max_length=80)
    notes: str = Field(default="", max_length=500)
    image_url: str | None = None
    item_uid: str = Field(default="", max_length=64)
    condition_label: str = Field(default="", max_length=80)


class EquippedArmor(BaseModel):
    id: str = Field(..., min_length=1, max_length=120)
    name: str = Field(..., min_length=1, max_length=160)
    base_ac: int = Field(..., ge=1, le=10)
    is_powered: bool = False
    notes: str = Field(default="", max_length=500)
    image_url: str | None = None
    item_uid: str = Field(default="", max_length=64)
    condition_label: str = Field(default="", max_length=80)


def default_campaign_stats() -> dict[str, int]:
    """Return baseline persistent campaign telemetry counters for an explorer."""
    return {
        "expeditions_completed": 0,
        "vaults_breached": 0,
        "combats_won": 0,
        "relics_identified": 0,
        "domars_earned": 0,
        "curiosities_sold": 0,
    }


class CharacterSheet(BaseModel):
    id: str | None = None
    name: str = Field(default="", max_length=120)
    character_type: CharacterType
    base_animal_species: str | None = Field(default=None, max_length=120)
    origin: str = Field(default="", max_length=160)
    attributes: Attributes
    modifiers: DerivedModifiers
    max_hp: int = Field(..., ge=1, le=9999)
    current_hp: int = Field(..., ge=-999, le=9999)
    armor_class: int = Field(default=10, ge=1, le=10)
    xp: int = Field(default=0, ge=0, le=10_000_000)
    xp_milestones_claimed: list[int] = Field(default_factory=list)
    xp_to_hit_bonus: int = Field(default=0, ge=0, le=50)
    xp_non_energy_dmg_per_die: int = Field(default=0, ge=0, le=50)
    xp_bonus_history: list[dict[str, Any]] = Field(default_factory=list)
    domars: int = Field(default=0, ge=0, le=10_000_000)
    gold: int = Field(default=0, ge=0, le=10_000_000)
    stage_id: int | None = Field(default=None, ge=0, le=100)
    physical_mutations: list[MutationEntry] = Field(default_factory=list)
    mental_mutations: list[MutationEntry] = Field(default_factory=list)
    inventory: list[InventoryItem] = Field(default_factory=list)
    inventory_revision: int = Field(default=0, ge=0)
    equipped_weapons: list[EquippedWeapon] = Field(default_factory=list)
    equipped_armor: EquippedArmor | None = None
    equipped_shield: bool = False
    companions: list[dict[str, Any]] = Field(default_factory=list)
    active_hazards: list[dict[str, Any]] = Field(default_factory=list)
    campaign_journal: list[dict[str, Any]] = Field(default_factory=list)
    expedition_state: dict[str, Any] | None = None
    faction_reputation: dict[str, int] = Field(default_factory=dict)
    discovered_lore: list[str] = Field(default_factory=list)
    explorer_titles: list[str] = Field(default_factory=list)
    completed_sectors: list[dict[str, Any]] = Field(default_factory=list)
    campaign_stats: dict[str, int] = Field(default_factory=default_campaign_stats)
    haven_state: dict[str, Any] = Field(default_factory=dict)
    solo_campaign: dict[str, Any] | None = None
    explorer_flags: dict[str, Any] = Field(default_factory=dict)
    notes: str = Field(default="", max_length=10000)
    backstory: str = Field(default="", max_length=20000)
    portrait_url: str | None = None
    generation_log: list[str] = Field(default_factory=list)
    created_at: int | None = None
    updated_at: int | None = None


class CharacterSummary(BaseModel):
    id: str
    name: str
    character_type: CharacterType
    base_animal_species: str | None = None
    origin: str = ""
    max_hp: int
    current_hp: int
    armor_class: int
    xp: int
    domars: int = 0
    portrait_url: str | None = None
    mutation_count: int = 0
    has_expedition: bool = False
    active_sector: str = ""
    has_active_campaign: bool = False
    campaign_title: str = ""
    campaign_act: int = 0
    companion_name: str = ""
    companion_tier: str = ""
    explorer_titles: list[str] = Field(default_factory=list)
    pending_milestones: int = 0
    unidentified_relic_count: int = 0
    active_hazard_count: int = 0
    expeditions_completed: int = 0
    backstory_preview: str = ""
    created_at: int | None = None
    updated_at: int | None = None


class IntermediateCharacter(BaseModel):
    name: str = ""
    character_type: CharacterType
    base_animal_species: str | None = None
    attributes: Attributes
    modifiers: DerivedModifiers
    max_hp: int
    domars: int
    mutation_slots: list[MutationSlot] = Field(default_factory=list)
    assigned_mutation_names: list[str] = Field(default_factory=list)
    generation_log: list[str] = Field(default_factory=list)


class GenerateCharacterRequest(BaseModel):
    name: str = Field(default="", max_length=120)
    character_type: CharacterType = CharacterType.HUMANOID
    base_animal_species: str | None = Field(default=None, max_length=120)
    attribute_method: AttributeRollMethod = AttributeRollMethod.HEROIC_4D6
    mutation_method: MutationSelectionMethod = MutationSelectionMethod.RANDOM_ROLL
    choose_defects: bool = False
    seed: int | None = None


class GenerateCharacterResponse(BaseModel):
    status: Literal["complete", "pending_choices"]
    character: CharacterSheet | None = None
    intermediate: IntermediateCharacter | None = None
    selectable_physical: list[MutationEntry] = Field(default_factory=list)
    selectable_mental: list[MutationEntry] = Field(default_factory=list)
    selectable_physical_defects: list[MutationEntry] = Field(default_factory=list)
    selectable_mental_defects: list[MutationEntry] = Field(default_factory=list)
    selectable_plant: list[MutationEntry] = Field(default_factory=list)
    selectable_plant_defects: list[MutationEntry] = Field(default_factory=list)


class FinalizeCharacterRequest(BaseModel):
    intermediate: IntermediateCharacter
    selections: dict[str, str] = Field(default_factory=dict)


def _resolve_rng(rng: random.Random | None) -> random.Random:
    return rng if rng is not None else random.Random()


def compute_carapace_ac(
    physical_mutations: list[MutationEntry] | list[dict[str, Any]],
) -> int | None:
    """Return natural AC from Total Carapace (4) or Partial Carapace (6), if present."""
    carapace_ac: int | None = None
    for mutation in physical_mutations:
        name = (
            mutation.name
            if isinstance(mutation, MutationEntry)
            else str(mutation.get("name", ""))
        ).strip().lower()
        if "total carapace" in name:
            carapace_ac = 4 if carapace_ac is None else min(carapace_ac, 4)
        elif "partial carapace" in name:
            carapace_ac = 6 if carapace_ac is None else min(carapace_ac, 6)
    return carapace_ac


def compute_initial_ac(
    physical_mutations: list[MutationEntry] | list[dict[str, Any]],
    character_type: CharacterType | str | None = None,
) -> int:
    """Compute initial unarmored AC considering Carapace, Heightened Dexterity, and Sentient Plant bark AC 8."""
    type_value = (
        character_type.value
        if isinstance(character_type, CharacterType)
        else str(character_type or "")
    ).strip().lower()
    base_ac = 8 if type_value in ("sentient plant", "sentient_plant", "plant") else 10
    natural_ac = compute_carapace_ac(physical_mutations)
    for mutation in physical_mutations:
        name = (
            mutation.name
            if isinstance(mutation, MutationEntry)
            else str(mutation.get("name", ""))
        ).strip().lower()
        if name == "heightened dexterity":
            natural_ac = 4 if natural_ac is None else min(natural_ac, 4)
        elif name == "texture change":
            natural_ac = 6 if natural_ac is None else min(natural_ac, 6)
    return min(base_ac, natural_ac) if natural_ac is not None else base_ac


def is_time_field_manipulation_eligible(
    intelligence: int,
    mental_mutations: set[str] | list[str] | list[MutationEntry],
) -> bool:
    """Return True iff the mutant meets 1E prerequisites for Time Field Manipulation.

    1978 Gamma World 1st Edition requires IN 18 AND the Heightened Intelligence mutation.
    """
    if intelligence < 18:
        return False
    names = {
        (m.name if isinstance(m, MutationEntry) else str(m)).strip().lower()
        for m in mental_mutations
    }
    return HEIGHTENED_INTELLIGENCE.lower() in names


def has_total_carapace(
    physical_mutations: list[MutationEntry] | list[dict[str, Any]],
) -> bool:
    """Return True if the character possesses the Total Carapace physical mutation."""
    for mutation in physical_mutations:
        name = (
            mutation.name
            if isinstance(mutation, MutationEntry)
            else str(mutation.get("name", ""))
        ).strip().lower()
        if "total carapace" in name:
            return True
    return False


def parse_percentage_range(range_str: str) -> tuple[int, int]:
    """Parse a d100 percentage range such as '01-02%', '77%', or '100%'."""
    if not range_str:
        return (0, 0)
    match = _PERCENT_RANGE_RE.match(str(range_str))
    if not match:
        return (0, 0)
    low = int(match.group(1))
    high = int(match.group(2)) if match.group(2) is not None else low
    return (low, high)


def normalize_raw_mutation(raw: dict[str, Any], category: MutationCategory) -> MutationEntry:
    """Convert a raw JSON mutation dictionary (camelCase or snake_case) into MutationEntry."""
    return MutationEntry(
        number=raw.get("number"),
        name=str(raw.get("name", "Unknown")),
        category=category,
        is_defect=bool(raw.get("is_defect", raw.get("isDefect", False))),
        description=str(raw.get("description", "")),
        human_percentage=str(raw.get("human_percentage", raw.get("humanPercentage", ""))),
        animal_percentage=str(raw.get("animal_percentage", raw.get("animalPercentage", ""))),
    )


def _parse_signed_mod(value: Any) -> int:
    if isinstance(value, int):
        return value
    text = str(value).strip().lower()
    if not text or text == "normal":
        return 0
    return int(text.replace("+", ""))


def _load_charisma_table(attributes_data: dict[str, Any] | None) -> dict[int, tuple[int, int, int]]:
    if not attributes_data:
        return _DEFAULT_CHARISMA_TABLE

    for attr in attributes_data.get("attributes", []):
        if attr.get("abbreviation") != "CH":
            continue
        for table in attr.get("tables", []):
            if str(table.get("title", "")).strip().upper() == "CHARISMA TABLE":
                parsed: dict[int, tuple[int, int, int]] = {}
                for row in table.get("rows", []):
                    score = int(row["Charisma Score"])
                    max_followers = int(row["Maximum No. of Followers"])
                    morale_mod = _parse_signed_mod(row["Morale Adjustment"])
                    reaction_mod = _parse_signed_mod(row["Reaction Adjustment"])
                    parsed[score] = (max_followers, morale_mod, reaction_mod)
                if parsed:
                    return parsed
    return _DEFAULT_CHARISMA_TABLE


def compute_derived_modifiers(
    attributes: Attributes,
    character_type: CharacterType,
    attributes_data: dict[str, Any] | None = None,
) -> DerivedModifiers:
    """Compute official 1978 Gamma World 1E derived attribute modifiers."""
    # Intelligence: IN > 15 gives -1/pt on artifact diagram rolls; IN < 7 gives +1/pt.
    if attributes.intelligence > 15:
        in_artifact_mod = -(attributes.intelligence - 15)
    elif attributes.intelligence < 7:
        in_artifact_mod = 7 - attributes.intelligence
    else:
        in_artifact_mod = 0

    # Dexterity: DX > 15 gives +1/pt to hit; DX < 6 gives -1/pt.
    if attributes.dexterity > 15:
        dx_to_hit_mod = attributes.dexterity - 15
    elif attributes.dexterity < 6:
        dx_to_hit_mod = -(6 - attributes.dexterity)
    else:
        dx_to_hit_mod = 0

    # Physical Strength: PS > 15 gives +1/pt damage; PS < 6 gives -1/pt.
    if attributes.physical_strength > 15:
        ps_damage_mod = attributes.physical_strength - 15
    elif attributes.physical_strength < 6:
        ps_damage_mod = -(6 - attributes.physical_strength)
    else:
        ps_damage_mod = 0

    # Charisma Table (clamped to 3..18 table bounds)
    ch_table = _load_charisma_table(attributes_data)
    ch_key = max(3, min(18, attributes.charisma))
    ch_max_followers, ch_morale_mod, ch_reaction_mod = ch_table[ch_key]

    return DerivedModifiers(
        in_artifact_mod=in_artifact_mod,
        dx_to_hit_mod=dx_to_hit_mod,
        ps_damage_mod=ps_damage_mod,
        ch_reaction_mod=ch_reaction_mod,
        ch_max_followers=ch_max_followers,
        ch_morale_mod=ch_morale_mod,
        psh_robot_recognition=(character_type == CharacterType.PSH),
    )


def _roll_single_stat(method: AttributeRollMethod, rng: random.Random) -> int:
    if method == AttributeRollMethod.STANDARD_3D6:
        return roll_dice(3, 6, rng=rng)
    rolls = roll_individual(4, 6, rng=rng)
    rolls.sort()
    return sum(rolls[1:])


def roll_attributes(method: AttributeRollMethod, rng: random.Random | None = None) -> Attributes:
    """Roll the six core Gamma World 1E attributes."""
    generator = _resolve_rng(rng)
    return Attributes(
        mental_strength=_roll_single_stat(method, generator),
        intelligence=_roll_single_stat(method, generator),
        dexterity=_roll_single_stat(method, generator),
        charisma=_roll_single_stat(method, generator),
        constitution=_roll_single_stat(method, generator),
        physical_strength=_roll_single_stat(method, generator),
    )


def roll_hit_points(constitution: int, rng: random.Random | None = None) -> tuple[int, list[int]]:
    """Roll starting Hit Points as CN * d6 (each die rolled via injectable RNG)."""
    generator = _resolve_rng(rng)
    dice_count = max(1, constitution)
    rolls = roll_individual(dice_count, 6, rng=generator)
    return sum(rolls), rolls


def roll_starting_domars(rng: random.Random | None = None) -> int:
    """Roll starting wealth: 3d6 * 10 domars."""
    generator = _resolve_rng(rng)
    return roll_dice(3, 6, rng=generator) * 10


def get_mutation_by_roll(
    roll: int,
    mutations_pool: tuple[dict[str, Any], ...] | list[dict[str, Any]],
    character_type: CharacterType,
) -> dict[str, Any] | None:
    """Look up a mutation entry from a d100 roll using Human, Animal, or Plant percentage weights."""
    key = (
        "humanPercentage"
        if character_type in (CharacterType.PSH, CharacterType.HUMANOID)
        else "animalPercentage"
    )
    for item in mutations_pool:
        range_text = str(item.get("percentage", "")) if (
            character_type == CharacterType.SENTIENT_PLANT and "percentage" in item
        ) else str(item.get(key, ""))
        if not range_text and "percentage" in item:
            range_text = str(item.get("percentage", ""))
        low, high = parse_percentage_range(range_text)
        if low <= roll <= high:
            return item
    return None


def get_selectable_mutations(
    mutations_pool: tuple[dict[str, Any], ...] | list[dict[str, Any]],
    category: MutationCategory,
    *,
    defects_only: bool = False,
) -> list[MutationEntry]:
    """Return all real mutations (or defects) from a pool sorted by number."""
    entries: list[MutationEntry] = []
    for raw in mutations_pool:
        if raw.get("number") is None:
            continue
        is_defect = bool(raw.get("isDefect", raw.get("is_defect", False)))
        if defects_only and not is_defect:
            continue
        if not defects_only and is_defect:
            continue
        entries.append(normalize_raw_mutation(raw, category))
    entries.sort(key=lambda m: (m.number or 0, m.name))
    return entries


def _select_random_mutation(
    mutations_pool: tuple[dict[str, Any], ...],
    category: MutationCategory,
    *,
    allow_defect: bool,
    defects_only: bool = False,
    exclude_names: set[str],
    rng: random.Random,
    intelligence: int = 10,
) -> MutationEntry | None:
    can_pick_time_field = (
        category != MutationCategory.MENTAL
        or is_time_field_manipulation_eligible(intelligence, exclude_names)
    )
    candidates = [
        raw
        for raw in mutations_pool
        if raw.get("number") is not None
        and raw.get("name") not in exclude_names
        and (can_pick_time_field or raw.get("name") != TIME_FIELD_MANIPULATION)
        and (
            bool(raw.get("isDefect", False))
            if defects_only
            else (allow_defect or not bool(raw.get("isDefect", False)))
        )
    ]
    if not candidates:
        return None
    chosen = rng.choice(candidates)
    return normalize_raw_mutation(chosen, category)


def _process_method1_slot(
    slot_index: int,
    category: MutationCategory,
    pool: tuple[dict[str, Any], ...],
    character_type: CharacterType,
    acquired_names: set[str],
    log_list: list[str],
    rng: random.Random,
    *,
    intelligence: int = 10,
) -> MutationSlot:
    slot_id = f"{category.value}-{slot_index - 1}"
    roll = 0
    raw: dict[str, Any] | None = None
    label = ""

    for _attempt in range(MAX_REROLL_ATTEMPTS):
        roll = roll_dice(1, 100, rng=rng)
        raw = get_mutation_by_roll(roll, pool, character_type)
        label = f"{category.value.title()} Slot {slot_index} (d100={roll}%): "
        if (
            category == MutationCategory.MENTAL
            and raw is not None
            and raw.get("name") == TIME_FIELD_MANIPULATION
            and not is_time_field_manipulation_eligible(intelligence, acquired_names)
        ):
            log_list.append(
                label
                + "Time Field Manipulation requires IN 18 and Heightened Intelligence -> Rerolling."
            )
            continue
        break
    else:
        fallback = _select_random_mutation(
            pool,
            category,
            allow_defect=True,
            exclude_names=acquired_names,
            rng=rng,
            intelligence=intelligence,
        )
        if fallback is not None:
            acquired_names.add(fallback.name)
            defect_note = " (Defect)" if fallback.is_defect else ""
            log_list.append(label + f"Reroll fallback -> {fallback.name}{defect_note}.")
            return MutationSlot(
                slot_id=slot_id,
                category=category,
                slot_index=slot_index,
                is_choice_required=False,
                is_defect_slot=fallback.is_defect,
                roll=roll,
                assigned_mutation=fallback,
            )
        raw = None

    if raw is None:
        log_list.append(label + "No table match -> Player Choice.")
        return MutationSlot(
            slot_id=slot_id,
            category=category,
            slot_index=slot_index,
            is_choice_required=True,
            roll=roll,
        )

    is_special = raw.get("number") is None
    if is_special:
        is_plant_extra = category == MutationCategory.PLANT and 98 <= roll <= 99
        is_good_reroll = (
            (category == MutationCategory.PHYSICAL and 91 <= roll <= 94)
            or (category == MutationCategory.MENTAL and 96 <= roll <= 99)
            or is_plant_extra
        )
        is_pick_any = (
            (category == MutationCategory.PHYSICAL and 95 <= roll <= 100)
            or (category == MutationCategory.MENTAL and roll == 100)
            or (category == MutationCategory.PLANT and roll == 100)
        )

        if is_pick_any:
            log_list.append(label + f"{raw.get('name')} -> Player Choice (Pick Any).")
            return MutationSlot(
                slot_id=slot_id,
                category=category,
                slot_index=slot_index,
                is_choice_required=True,
                roll=roll,
            )

        if is_good_reroll:
            for _ in range(MAX_REROLL_ATTEMPTS):
                picked = _select_random_mutation(
                    pool,
                    category,
                    allow_defect=is_plant_extra,
                    exclude_names=acquired_names,
                    rng=rng,
                    intelligence=intelligence,
                )
                if picked is not None and picked.name not in acquired_names:
                    acquired_names.add(picked.name)
                    prefix = "Roll Extra Mutation" if is_plant_extra else "Roll Good"
                    defect_note = " (Defect)" if picked.is_defect else ""
                    log_list.append(label + f"{prefix} -> {picked.name}{defect_note}.")
                    return MutationSlot(
                        slot_id=slot_id,
                        category=category,
                        slot_index=slot_index,
                        is_choice_required=False,
                        is_defect_slot=picked.is_defect,
                        roll=roll,
                        assigned_mutation=picked,
                    )
            log_list.append(label + "Roll reroll failed to find unique -> Player Choice.")
            return MutationSlot(
                slot_id=slot_id,
                category=category,
                slot_index=slot_index,
                is_choice_required=True,
                roll=roll,
            )

    entry = normalize_raw_mutation(raw, category)
    if entry.name in acquired_names:
        log_list.append(label + f"Duplicate '{entry.name}' -> Player Choice.")
        return MutationSlot(
            slot_id=slot_id,
            category=category,
            slot_index=slot_index,
            is_choice_required=True,
            roll=roll,
        )

    acquired_names.add(entry.name)
    defect_note = " (Defect)" if entry.is_defect else ""
    log_list.append(label + f"{entry.name}{defect_note}.")
    return MutationSlot(
        slot_id=slot_id,
        category=category,
        slot_index=slot_index,
        is_choice_required=False,
        is_defect_slot=entry.is_defect,
        roll=roll,
        assigned_mutation=entry,
    )


def _determine_method1_slots(
    character_type: CharacterType,
    num_physical: int,
    num_mental: int,
    game_data: GameData,
    log_list: list[str],
    rng: random.Random,
    *,
    intelligence: int = 10,
) -> tuple[list[MutationSlot], list[str]]:
    log_list.append("Mutation Method 1: Random d100 tables.")
    slots: list[MutationSlot] = []
    acquired_phys: set[str] = set()
    acquired_ment: set[str] = set()
    assigned_names: list[str] = []

    body_category = (
        MutationCategory.PLANT
        if character_type == CharacterType.SENTIENT_PLANT
        else MutationCategory.PHYSICAL
    )
    body_pool = (
        game_data.plant_mutations
        if character_type == CharacterType.SENTIENT_PLANT
        else game_data.physical_mutations
    )
    for i in range(num_physical):
        slot = _process_method1_slot(
            i + 1,
            body_category,
            body_pool,
            character_type,
            acquired_phys,
            log_list,
            rng,
            intelligence=intelligence,
        )
        slots.append(slot)
        if slot.assigned_mutation:
            assigned_names.append(slot.assigned_mutation.name)

    for i in range(num_mental):
        slot = _process_method1_slot(
            i + 1,
            MutationCategory.MENTAL,
            game_data.mental_mutations,
            character_type,
            acquired_ment,
            log_list,
            rng,
            intelligence=intelligence,
        )
        slots.append(slot)
        if slot.assigned_mutation:
            assigned_names.append(slot.assigned_mutation.name)

    return slots, assigned_names


def _determine_method2_slots(
    num_physical: int,
    num_mental: int,
    choose_defects: bool,
    game_data: GameData,
    log_list: list[str],
    rng: random.Random,
    *,
    character_type: CharacterType = CharacterType.HUMANOID,
) -> tuple[list[MutationSlot], list[str]]:
    log_list.append("Mutation Method 2: Player Choice + Referee Defect Formula.")
    body_label = "Vegetable" if character_type == CharacterType.SENTIENT_PLANT else "Physical"
    num_phys_defects = 0
    num_ment_defects = 0

    if num_physical >= 3 and num_mental >= 3:
        num_phys_defects = 1
        num_ment_defects = 1
        log_list.append(
            f"Referee Defect Formula: 1 {body_label} Defect and 1 Mental Defect (both >= 3)."
        )
    elif num_physical >= 3:
        num_phys_defects = 1
        log_list.append(f"Referee Defect Formula: 1 {body_label} Defect ({body_label.lower()} >= 3).")
    elif num_mental >= 3:
        num_ment_defects = 1
        log_list.append("Referee Defect Formula: 1 Mental Defect (mental >= 3).")
    elif num_physical == 2 and num_mental == 2:
        if rng.choice([True, False]):
            num_phys_defects = 1
            log_list.append(f"Referee Defect Formula: 1 {body_label} Defect (2/2 tie-break).")
        else:
            num_ment_defects = 1
            log_list.append("Referee Defect Formula: 1 Mental Defect (2/2 tie-break).")
    else:
        log_list.append("Referee Defect Formula: 0 defects required.")

    slots: list[MutationSlot] = []
    assigned_names: list[str] = []

    def build_category_slots(
        count: int,
        defect_count: int,
        category: MutationCategory,
        pool: tuple[dict[str, Any], ...],
    ) -> None:
        acquired: set[str] = set()
        for idx in range(1, count + 1):
            slot_id = f"{category.value}-{idx - 1}"
            if idx <= defect_count:
                if choose_defects:
                    log_list.append(
                        f"{category.value.title()} Slot {idx}: Requires Referee/Player Defect Choice."
                    )
                    slots.append(
                        MutationSlot(
                            slot_id=slot_id,
                            category=category,
                            slot_index=idx,
                            is_choice_required=True,
                            is_defect_slot=True,
                        )
                    )
                else:
                    defect = _select_random_mutation(
                        pool,
                        category,
                        allow_defect=True,
                        defects_only=True,
                        exclude_names=acquired,
                        rng=rng,
                    )
                    if defect is not None:
                        acquired.add(defect.name)
                        assigned_names.append(defect.name)
                        log_list.append(
                            f"{category.value.title()} Slot {idx}: Assigned Defect '{defect.name}'."
                        )
                        slots.append(
                            MutationSlot(
                                slot_id=slot_id,
                                category=category,
                                slot_index=idx,
                                is_choice_required=False,
                                is_defect_slot=True,
                                assigned_mutation=defect,
                            )
                        )
                    else:
                        log_list.append(
                            f"{category.value.title()} Slot {idx}: Defect Choice required."
                        )
                        slots.append(
                            MutationSlot(
                                slot_id=slot_id,
                                category=category,
                                slot_index=idx,
                                is_choice_required=True,
                                is_defect_slot=True,
                            )
                        )
            else:
                log_list.append(
                    f"{category.value.title()} Slot {idx}: Requires Player Choice (Beneficial)."
                )
                slots.append(
                    MutationSlot(
                        slot_id=slot_id,
                        category=category,
                        slot_index=idx,
                        is_choice_required=True,
                        is_defect_slot=False,
                    )
                )

    body_category = (
        MutationCategory.PLANT
        if character_type == CharacterType.SENTIENT_PLANT
        else MutationCategory.PHYSICAL
    )
    body_pool = (
        game_data.plant_mutations
        if character_type == CharacterType.SENTIENT_PLANT
        else game_data.physical_mutations
    )
    build_category_slots(
        num_physical,
        num_phys_defects,
        body_category,
        body_pool,
    )
    build_category_slots(
        num_mental,
        num_ment_defects,
        MutationCategory.MENTAL,
        game_data.mental_mutations,
    )
    return slots, assigned_names


def generate_character(
    request: GenerateCharacterRequest,
    game_data: GameData,
    rng: random.Random | None = None,
) -> GenerateCharacterResponse:
    """Generate a 1978 Gamma World 1E character (or return pending mutation slots)."""
    generator = _resolve_rng(rng if rng is not None else (random.Random(request.seed) if request.seed is not None else None))
    char_type = request.character_type
    base_species = (
        request.base_animal_species.strip()
        if char_type in (CharacterType.MUTATED_ANIMAL, CharacterType.SENTIENT_PLANT)
        and request.base_animal_species
        else None
    )

    log_list: list[str] = [f"Starting character generation for {char_type.value}."]
    if base_species:
        if char_type == CharacterType.SENTIENT_PLANT:
            log_list.append(
                f"Base plant species: {base_species} (mobile sentient flora adventurer)."
            )
        else:
            log_list.append(
                f"Base animal species: {base_species} (referee adjudicates speech and manipulation)."
            )

    attrs = roll_attributes(request.attribute_method, rng=generator)
    log_list.append(
        f"Rolled attributes ({request.attribute_method.value}): "
        f"MS={attrs.mental_strength}, IN={attrs.intelligence}, DX={attrs.dexterity}, "
        f"CH={attrs.charisma}, CN={attrs.constitution}, PS={attrs.physical_strength}."
    )

    if char_type == CharacterType.PSH:
        original_ch = attrs.charisma
        boosted_ch = min(original_ch + 3, 18)
        attrs = attrs.model_copy(update={"charisma": boosted_ch})
        log_list.append(
            f"Applied Pure Strain Human bonus: CH {original_ch} -> {boosted_ch} (max 18), "
            "plus robot/security recognition."
        )

    modifiers = compute_derived_modifiers(attrs, char_type, game_data.attributes)
    max_hp, hp_rolls = roll_hit_points(attrs.constitution, rng=generator)
    log_list.append(
        f"Rolled Hit Points: {max_hp} ({attrs.constitution}d6: {hp_rolls})."
    )
    domars = roll_starting_domars(rng=generator)
    log_list.append(f"Rolled starting wealth: {domars} domars (3d6 x 10).")

    low_count = sum(1 for val in attrs.model_dump().values() if val <= 8)
    if low_count >= 4:
        log_list.append(
            "NOTE: Character has 4+ attributes at 8 or below (Hopeless Character check advised)."
        )

    if char_type == CharacterType.PSH:
        log_list.append("Pure Strain Humans do not roll mutations.")
        sheet = CharacterSheet(
            name=request.name.strip(),
            character_type=char_type,
            base_animal_species=None,
            attributes=attrs,
            modifiers=modifiers,
            max_hp=max_hp,
            current_hp=max_hp,
            domars=domars,
            physical_mutations=[],
            mental_mutations=[],
            generation_log=log_list,
        )
        return GenerateCharacterResponse(status="complete", character=sheet)

    num_physical = roll_dice(1, 4, rng=generator)
    num_mental = roll_dice(1, 4, rng=generator)
    if char_type == CharacterType.SENTIENT_PLANT:
        log_list.append(
            f"Rolled mutation counts: {num_physical} Vegetable/Plant, {num_mental} Mental."
        )
    else:
        log_list.append(f"Rolled mutation counts: {num_physical} Physical, {num_mental} Mental.")

    if request.mutation_method == MutationSelectionMethod.RANDOM_ROLL:
        slots, assigned_names = _determine_method1_slots(
            char_type,
            num_physical,
            num_mental,
            game_data,
            log_list,
            generator,
            intelligence=attrs.intelligence,
        )
    else:
        slots, assigned_names = _determine_method2_slots(
            num_physical,
            num_mental,
            request.choose_defects,
            game_data,
            log_list,
            generator,
            character_type=char_type,
        )

    needs_choice = any(slot.is_choice_required for slot in slots)
    if not needs_choice:
        phys = [
            slot.assigned_mutation
            for slot in slots
            if slot.category in (MutationCategory.PHYSICAL, MutationCategory.PLANT)
            and slot.assigned_mutation is not None
        ]
        ment = [
            slot.assigned_mutation
            for slot in slots
            if slot.category == MutationCategory.MENTAL and slot.assigned_mutation is not None
        ]
        log_list.append("All mutation slots resolved automatically.")
        initial_ac = compute_initial_ac(phys, character_type=char_type)
        if initial_ac < 10:
            if char_type == CharacterType.SENTIENT_PLANT and initial_ac == 8:
                log_list.append("Sentient Plant tough bark/stalk sets initial Armor Class to AC 8.")
            else:
                log_list.append(
                    f"Natural defense mutation sets initial Armor Class to AC {initial_ac}."
                )
        sheet = CharacterSheet(
            name=request.name.strip(),
            character_type=char_type,
            base_animal_species=base_species,
            attributes=attrs,
            modifiers=modifiers,
            max_hp=max_hp,
            current_hp=max_hp,
            armor_class=initial_ac,
            domars=domars,
            physical_mutations=phys,
            mental_mutations=ment,
            generation_log=log_list,
        )
        return GenerateCharacterResponse(status="complete", character=sheet)

    intermediate = IntermediateCharacter(
        name=request.name.strip(),
        character_type=char_type,
        base_animal_species=base_species,
        attributes=attrs,
        modifiers=modifiers,
        max_hp=max_hp,
        domars=domars,
        mutation_slots=slots,
        assigned_mutation_names=assigned_names,
        generation_log=log_list,
    )
    selectable_mental = get_selectable_mutations(
        game_data.mental_mutations, MutationCategory.MENTAL, defects_only=False
    )
    if attrs.intelligence < 18:
        selectable_mental = [
            m
            for m in selectable_mental
            if m.name.strip().lower() != TIME_FIELD_MANIPULATION.lower()
        ]
    selectable_plant = get_selectable_mutations(
        game_data.plant_mutations, MutationCategory.PLANT, defects_only=False
    )
    selectable_plant_defects = get_selectable_mutations(
        game_data.plant_mutations, MutationCategory.PLANT, defects_only=True
    )
    if char_type == CharacterType.SENTIENT_PLANT:
        selectable_phys = selectable_plant
        selectable_phys_defects = selectable_plant_defects
    else:
        selectable_phys = get_selectable_mutations(
            game_data.physical_mutations, MutationCategory.PHYSICAL, defects_only=False
        )
        selectable_phys_defects = get_selectable_mutations(
            game_data.physical_mutations, MutationCategory.PHYSICAL, defects_only=True
        )
    return GenerateCharacterResponse(
        status="pending_choices",
        intermediate=intermediate,
        selectable_physical=selectable_phys,
        selectable_mental=selectable_mental,
        selectable_physical_defects=selectable_phys_defects,
        selectable_mental_defects=get_selectable_mutations(
            game_data.mental_mutations, MutationCategory.MENTAL, defects_only=True
        ),
        selectable_plant=selectable_plant,
        selectable_plant_defects=selectable_plant_defects,
    )


def finalize_character(
    request: FinalizeCharacterRequest,
    game_data: GameData,
) -> CharacterSheet:
    """Validate and apply player/referee mutation choices (including defects) to finalize a character."""
    state = request.intermediate
    selections = request.selections
    log_list = list(state.generation_log)
    log_list.append("Finalizing mutation selections...")

    phys_lookup = {
        str(m["name"]): normalize_raw_mutation(m, MutationCategory.PHYSICAL)
        for m in game_data.physical_mutations
        if m.get("number") is not None
    }
    plant_lookup = {
        str(m["name"]): normalize_raw_mutation(m, MutationCategory.PLANT)
        for m in game_data.plant_mutations
        if m.get("number") is not None
    }
    ment_lookup = {
        str(m["name"]): normalize_raw_mutation(m, MutationCategory.MENTAL)
        for m in game_data.mental_mutations
        if m.get("number") is not None
    }

    # Check duplicates across user selections within the same category
    slots_by_id = {slot.slot_id: slot for slot in state.mutation_slots}
    category_picks: dict[MutationCategory, list[str]] = {
        MutationCategory.PHYSICAL: [],
        MutationCategory.MENTAL: [],
        MutationCategory.PLANT: [],
    }
    for slot_id, chosen_name in selections.items():
        slot = slots_by_id.get(slot_id)
        if slot is not None and chosen_name:
            category_picks[slot.category].append(chosen_name)

    for cat, names in category_picks.items():
        dups = [name for name, count in Counter(names).items() if count > 1]
        if dups:
            raise ValueError(
                f"Duplicate {cat.value} mutation selection(s): {', '.join(dups)}."
            )

    final_physical: list[MutationEntry] = []
    final_mental: list[MutationEntry] = []
    seen_by_cat: dict[MutationCategory, set[str]] = {
        MutationCategory.PHYSICAL: set(),
        MutationCategory.MENTAL: set(),
        MutationCategory.PLANT: set(),
    }

    # Record pre-assigned mutations first
    for slot in state.mutation_slots:
        if slot.assigned_mutation is not None:
            seen_by_cat[slot.category].add(slot.assigned_mutation.name)
            if slot.category in (MutationCategory.PHYSICAL, MutationCategory.PLANT):
                final_physical.append(slot.assigned_mutation)
            else:
                final_mental.append(slot.assigned_mutation)

    # Resolve all choice-required slots (both beneficial and defect slots)
    for slot in state.mutation_slots:
        if not slot.is_choice_required:
            continue

        chosen_name = (selections.get(slot.slot_id) or "").strip()
        if not chosen_name:
            raise ValueError(
                f"Missing selection for {slot.category.value} slot '{slot.slot_id}'."
            )

        if chosen_name in seen_by_cat[slot.category]:
            raise ValueError(
                f"Selection '{chosen_name}' for slot '{slot.slot_id}' duplicates an existing {slot.category.value} mutation."
            )

        if slot.category == MutationCategory.PLANT:
            lookup = plant_lookup
        elif slot.category == MutationCategory.PHYSICAL:
            lookup = phys_lookup
        else:
            lookup = ment_lookup
        entry = lookup.get(chosen_name)
        if entry is None:
            raise ValueError(
                f"Unknown {slot.category.value} mutation '{chosen_name}' for slot '{slot.slot_id}'."
            )

        if slot.is_defect_slot and not entry.is_defect:
            raise ValueError(
                f"Slot '{slot.slot_id}' requires a {slot.category.value} defect, but '{chosen_name}' is not a defect."
            )
        if not slot.is_defect_slot and entry.is_defect:
            raise ValueError(
                f"Slot '{slot.slot_id}' requires a non-defect {slot.category.value} mutation, but '{chosen_name}' is a defect."
            )

        seen_by_cat[slot.category].add(entry.name)
        if slot.category in (MutationCategory.PHYSICAL, MutationCategory.PLANT):
            final_physical.append(entry)
        else:
            final_mental.append(entry)

        kind = "Defect" if slot.is_defect_slot else "Mutation"
        log_list.append(
            f"{slot.category.value.title()} Slot {slot.slot_index}: Selected {kind} '{entry.name}'."
        )

    # Enforce 1978 Gamma World 1E mutation prerequisites across all final mutations.
    has_time_field = any(
        m.name.strip().lower() == TIME_FIELD_MANIPULATION.lower()
        for m in final_mental
    )
    if has_time_field:
        non_defect_mental = [m for m in final_mental if not m.is_defect]
        if not is_time_field_manipulation_eligible(
            state.attributes.intelligence, non_defect_mental
        ):
            raise ValueError(
                "Time Field Manipulation requires Intelligence 18+ and the Heightened Intelligence mutation."
            )

    modifiers = compute_derived_modifiers(
        state.attributes, state.character_type, game_data.attributes
    )
    initial_ac = compute_initial_ac(final_physical, character_type=state.character_type)
    if initial_ac < 10:
        if state.character_type == CharacterType.SENTIENT_PLANT and initial_ac == 8:
            log_list.append("Sentient Plant tough bark/stalk sets initial Armor Class to AC 8.")
        else:
            log_list.append(
                f"Natural defense mutation sets initial Armor Class to AC {initial_ac}."
            )
    return CharacterSheet(
        name=state.name,
        character_type=state.character_type,
        base_animal_species=state.base_animal_species,
        attributes=state.attributes,
        modifiers=modifiers,
        max_hp=state.max_hp,
        current_hp=state.max_hp,
        armor_class=initial_ac,
        domars=state.domars,
        physical_mutations=final_physical,
        mental_mutations=final_mental,
        generation_log=log_list,
    )


# ---------------------------------------------------------------------------
# Offline 1978 Gamma World Origin, Backstory & Quirk Generator
# ---------------------------------------------------------------------------

_OFFLINE_ORIGINS_BY_TYPE: dict[str, tuple[tuple[str, str], ...]] = {
    CharacterType.PSH.value: (
        (
            "Stockade Watch-Born",
            "raised behind timber palisades where elders still guard tattered pre-Collapse primers and boast of unbroken Pure Strain blood",
        ),
        (
            "River-City Freeholder",
            "schooled along the teeming barge wharves of a coastal river city trading canned Mech-Land rations for ruin scrap",
        ),
        (
            "Bunker-Line Descendant",
            "born to quiet archivists whose ancestors walked out of a Shadow Years shelter three generations after the sky burned",
        ),
        (
            "Duralloy Road Courier",
            "seasoned carrying sealed wax-stamped dispatches between suspicious villages along the unbroken air-cushion super-highways",
        ),
    ),
    CharacterType.HUMANOID.value: (
        (
            "Overpass Salvager",
            "raised among braided ropes and lamp-lit lean-tos slung beneath a towering pre-Collapse monorail arcade",
        ),
        (
            "Frontier Village Outrider",
            "tasked since youth with ringing the watch-bell and scouting glowing craters beyond the village crossbow walls",
        ),
        (
            "Nomad Clan Trail-Breaker",
            "hardened by seasons roaming with a semi-nomadic tribe that reads windborne pollen and rusted mileposts like scripture",
        ),
        (
            "Mech-Land Fence Runner",
            "schooled in dodging humming chrome harvesters to trade preserved Ancient provisions at frontier barter posts",
        ),
    ),
    CharacterType.MUTATED_ANIMAL.value: (
        (
            "Timberland Awakened Kin",
            "awakened to sharp speech and cunning inside bioluminescent groves where ancient highway concrete cracks beneath iron-bark roots",
        ),
        (
            "Caravan Pack-Scout",
            "welcomed around tinker cookfires after proving keener instincts and steadier nerves than any two-legged guard on the road",
        ),
        (
            "Ruin-Den Scavenger",
            "reared inside a collapsed geodesic plaza where gleaming pre-Cataclysm gadgets became childhood toys and hard survival lessons",
        ),
        (
            "Brotherhood Trail Ward",
            "mentored by wandering mixed trios who taught that bright minds in fur, feather, or scale belong to 2471 as much as any human",
        ),
    ),
    CharacterType.SENTIENT_PLANT.value: (
        (
            "Greenhouse Dome Awakened",
            "uprooted from a cracked orbital arboretum where solar grow-lamps still hum beside rusted irrigation valves and awakened roots",
        ),
        (
            "Iron-Bark Grove Warden",
            "nurtured inside an emerald mutant thicket that remembers the fire-lit skies of the Black Years through ancient sap rings",
        ),
        (
            "Mech-Land Hedgerow Escape",
            "sprouted past a humming perimeter fence where automated harvester bots pruned too carelessly and accidentally forged a roaming thinker",
        ),
        (
            "Sun-Lotus Caravan Envoy",
            "adopted by frontier traders who prized its keen daylight vigilance, fragrant calm, and unshakable patience along dusty trails",
        ),
    ),
}

_OFFLINE_PLANT_QUIRKS: tuple[str, ...] = (
    "Tilts upper fronds toward the brightest sky break whenever puzzling over an Ancient dial.",
    "Dips trailing roots politely into rainwater puddles before trusting a campsite.",
    "Weaves salvaged copper wire and alloy rivets into its outer bark like frontier charms.",
    "Rustles dry leaves rapidly like cricket song whenever sensing nearby machinery.",
    "Tucks glowing seed pods behind its collar to mark safe trails back toward Haven Outpost.",
    "Pauses mid-stride at dawn to drink pure dew before checking strapped gear and weapons.",
)

_OFFLINE_QUIRKS: tuple[str, ...] = (
    "Taps every piece of unfamiliar Ancient metal twice with a knuckle before trusting it.",
    "Keeps a notched brass coin from Haven Outpost tucked inside a bootlace for luck.",
    "Always sweeps dust away from any fallen pre-Collapse nameplate to read the faded letters.",
    "Hums a three-note chime copied from a cracked 2321 transit terminal when nervous.",
    "Counts exits and high-ground cover automatically before sitting beside any stranger's fire.",
    "Refuses to step past a stockade gate without checking canteen stopper and weapon wrap twice.",
    "Collects small intact glass marbles and alloy rivets to trade with village children.",
    "Watches birds and insects closely whenever entering ruins — if the wildlife goes quiet, steel comes out.",
)

_OFFLINE_CALLINGS: tuple[str, ...] = (
    "Now standing by the timber gates of Haven Outpost, {name} has sworn to chart the Death Lands, crack sealed Ancient Vaults, and bring home the tools that can end the Black Years.",
    "Drawn to Haven Outpost by caravan whispers of unbreached Vault Spires and restless Cryptic Alliances, {name} packs iron, grit, and curiosity for the wild sectors ahead.",
    "Refusing to live out quiet days behind a village palisade, {name} signed onto the Haven Outpost scout rolls to claim pre-Cataclysm relics and carve a name across 2471 AD.",
    "With rumors of glowing craters, stray warbots, and hidden Shadow Years archives echoing across the frontier, {name} steps out from Haven Outpost ready to meet whatever Gamma World throws next.",
)


def _extract_mutation_names(
    items: list[MutationEntry] | list[dict[str, Any]] | list[str] | None,
    *,
    defects_only: bool | None = None,
) -> list[str]:
    names: list[str] = []
    for raw in items or []:
        if isinstance(raw, MutationEntry):
            is_def = bool(raw.is_defect)
            label = raw.name.strip()
        elif isinstance(raw, dict):
            is_def = bool(raw.get("is_defect", raw.get("isDefect", False)))
            label = str(raw.get("name") or "").strip()
        else:
            is_def = False
            label = str(raw or "").strip()
        if not label:
            continue
        if defects_only is True and not is_def:
            continue
        if defects_only is False and is_def:
            continue
        if label not in names:
            names.append(label)
    return names


def _resolve_char_type_label(character_type: CharacterType | str) -> str:
    if isinstance(character_type, CharacterType):
        return character_type.value
    cleaned = str(character_type or "").strip().lower()
    if "pure" in cleaned or cleaned == "psh":
        return CharacterType.PSH.value
    if "plant" in cleaned:
        return CharacterType.SENTIENT_PLANT.value
    if "animal" in cleaned:
        return CharacterType.MUTATED_ANIMAL.value
    return CharacterType.HUMANOID.value


def _extract_attr_dict(attributes: Attributes | dict[str, Any] | None) -> dict[str, int]:
    if isinstance(attributes, Attributes):
        return attributes.model_dump()
    if isinstance(attributes, dict):
        return {
            "mental_strength": int(attributes.get("mental_strength", 10)),
            "intelligence": int(attributes.get("intelligence", 10)),
            "dexterity": int(attributes.get("dexterity", 10)),
            "charisma": int(attributes.get("charisma", 10)),
            "constitution": int(attributes.get("constitution", 10)),
            "physical_strength": int(attributes.get("physical_strength", 10)),
        }
    return {
        "mental_strength": 10,
        "intelligence": 10,
        "dexterity": 10,
        "charisma": 10,
        "constitution": 10,
        "physical_strength": 10,
    }


def generate_offline_backstory(
    *,
    name: str = "",
    character_type: CharacterType | str = CharacterType.HUMANOID,
    base_animal_species: str | None = None,
    physical_mutations: list[MutationEntry] | list[dict[str, Any]] | list[str] | None = None,
    mental_mutations: list[MutationEntry] | list[dict[str, Any]] | list[str] | None = None,
    defects: list[MutationEntry] | list[dict[str, Any]] | list[str] | None = None,
    attributes: Attributes | dict[str, Any] | None = None,
    rng: random.Random | None = None,
) -> dict[str, str]:
    """Deterministically generate a 1978 Gamma World origin, 2-3 paragraph backstory, and quirk offline."""
    gen = _resolve_rng(rng)
    explorer_name = (name or "").strip() or "This wanderer"
    type_label = _resolve_char_type_label(character_type)
    species = (base_animal_species or "").strip()

    origin_pool = _OFFLINE_ORIGINS_BY_TYPE.get(type_label, _OFFLINE_ORIGINS_BY_TYPE[CharacterType.HUMANOID.value])
    origin_title, origin_clause = gen.choice(origin_pool)
    quirk_pool = (
        _OFFLINE_PLANT_QUIRKS
        if type_label == CharacterType.SENTIENT_PLANT.value
        else _OFFLINE_QUIRKS
    )
    quirk = gen.choice(quirk_pool)

    phys_good = _extract_mutation_names(physical_mutations, defects_only=False)
    ment_good = _extract_mutation_names(mental_mutations, defects_only=False)
    defect_names = _extract_mutation_names(defects, defects_only=None)
    for extra_def in (
        *_extract_mutation_names(physical_mutations, defects_only=True),
        *_extract_mutation_names(mental_mutations, defects_only=True),
    ):
        if extra_def not in defect_names:
            defect_names.append(extra_def)

    attrs = _extract_attr_dict(attributes)
    attr_labels = {
        "physical_strength": ("raw physical might", "slight frame"),
        "dexterity": ("whip-fast reflexes", "measured, deliberate stride"),
        "constitution": ("iron wasteland endurance", "hard-tested constitution"),
        "intelligence": ("sharp knack for puzzling out Ancient machinery", "practical streetwise instincts"),
        "mental_strength": ("unshakable psionic discipline", "down-to-earth skepticism of mind-tricks"),
        "charisma": ("commanding campfire presence", "guarded, solitary bearing"),
    }
    best_attr = max(attrs.items(), key=lambda kv: kv[1])[0]
    best_phrase = attr_labels[best_attr][0]

    if type_label == CharacterType.MUTATED_ANIMAL.value and species:
        identity_desc = f"a sharp-eyed mutated {species}"
    elif type_label == CharacterType.SENTIENT_PLANT.value:
        plant_form = species or "Iron-Bark Briar"
        identity_desc = f"a mobile, awakened {plant_form} whose gnarled bark and living tendrils carry scavenged steel across the wasteland"
    elif type_label == CharacterType.PSH.value:
        identity_desc = "a Pure Strain Human whose unmutated biometric signature still makes old-world security doors blink green"
    else:
        identity_desc = "a resilient wasteland Humanoid forged by the lingering energies of the Black Years"

    p1 = (
        f"In the savage year of 2471 AD, {explorer_name} walks the frontier as {identity_desc}, "
        f"{origin_clause}. Known around cookfires for {best_phrase}, {explorer_name} learned early "
        "that sharp wits and intact steel decide who greets the next dawn."
    )

    trait_sentences: list[str] = []
    if phys_good and ment_good:
        trait_sentences.append(
            f"Survival in the ruins sharpened both body and mind: {phys_good[0]} turns tight scrapes into "
            f"tactical openings, while the psionic edge of {ment_good[0]} warns off raiders who mistake quiet travelers for easy prey."
        )
    elif phys_good:
        joined = " and ".join(phys_good[:2])
        trait_sentences.append(
            f"The weird legacy of Gamma World shows unmistakably in {joined}, a physical gift that has already "
            "pulled them clear of mutant predators and crumbling pre-Cataclysm traps."
        )
    elif ment_good:
        joined = " and ".join(ment_good[:2])
        trait_sentences.append(
            f"Beneath an unassuming traveler's cloak hums the uncanny mental power of {joined}, allowing "
            f"{explorer_name} to read hidden dangers and dominate sudden standoffs."
        )
    elif type_label == CharacterType.PSH.value:
        trait_sentences.append(
            "Lacking mutant gifts, they rely instead on disciplined aim, clear-headed diplomacy, and the rare "
            "Pure Strain authority that makes stray Ancient robots pause before opening fire."
        )

    if defect_names:
        trait_sentences.append(
            f"Every gift in the wasteland carries a price — living with {defect_names[0]} taught {explorer_name} "
            "to plan two moves ahead and never underestimate the Death Lands."
        )

    trait_sentences.append(f"Travelers remember one unmistakable habit: {quirk[0].lower()}{quirk[1:]}")
    p2 = " ".join(trait_sentences)
    p3 = gen.choice(_OFFLINE_CALLINGS).format(name=explorer_name)

    return {
        "origin": origin_title,
        "backstory": f"{p1}\n\n{p2}\n\n{p3}",
        "quirk": quirk,
    }
