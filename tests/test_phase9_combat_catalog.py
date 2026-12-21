"""Phase 9 tests: 1978 Gamma World 1E combat catalog coverage, modifiers, and character 1E rules."""

from __future__ import annotations

import json
import random

import pytest

from app.engine.characters import (
    AttributeRollMethod,
    Attributes,
    CharacterSheet,
    CharacterType,
    FinalizeCharacterRequest,
    GenerateCharacterRequest,
    MutationCategory,
    MutationEntry,
    MutationSelectionMethod,
    _process_method1_slot,
    _select_random_mutation,
    compute_derived_modifiers,
    compute_initial_ac,
    finalize_character,
    generate_character,
    is_time_field_manipulation_eligible,
)
from app.engine.combat_catalog import (
    ARTIFACT_COMBAT_RULES,
    COMMON_GEAR_COMBAT_RULES,
    MENTAL_MUTATION_COMBAT_RULES,
    PHYSICAL_MUTATION_COMBAT_RULES,
    compute_character_combat_modifiers,
    get_artifact_combat_rule,
    get_common_gear_combat_rule,
    get_mental_mutation_rule,
    get_physical_mutation_rule,
)
from app.engine.data_store import load_game_data
from app.server.config import REPO_ROOT

VALID_PHYSICAL_KINDS = {"active_attack", "active_buff", "passive", "defect", "non_combat"}
VALID_MENTAL_KINDS = {
    "active_attack",
    "active_defense",
    "active_heal",
    "active_buff",
    "passive",
    "defect",
    "non_combat",
}
VALID_ARTIFACT_ROLES = {
    "weapon",
    "throwable_aoe",
    "throwable_single",
    "armor",
    "medical_heal",
    "medical_buff",
    "medical_cure",
    "defensive_device",
    "non_combat",
}


@pytest.fixture(scope="module")
def game_data():
    return load_game_data(REPO_ROOT / "data")


def _make_character(
    game_data,
    *,
    name: str = "Test Mutant",
    ms: int = 12,
    intelligence: int = 12,
    dx: int = 12,
    ch: int = 10,
    cn: int = 12,
    ps: int = 12,
    physical: list[str] | None = None,
    mental: list[str] | None = None,
) -> CharacterSheet:
    attrs = Attributes(
        mental_strength=ms,
        intelligence=intelligence,
        dexterity=dx,
        charisma=ch,
        constitution=cn,
        physical_strength=ps,
    )
    mods = compute_derived_modifiers(attrs, CharacterType.HUMANOID, game_data.attributes)
    phys_entries = [
        MutationEntry(name=m, category=MutationCategory.PHYSICAL) for m in (physical or [])
    ]
    ment_entries = [
        MutationEntry(name=m, category=MutationCategory.MENTAL) for m in (mental or [])
    ]
    return CharacterSheet(
        name=name,
        character_type=CharacterType.HUMANOID,
        attributes=attrs,
        modifiers=mods,
        max_hp=40,
        current_hp=40,
        armor_class=compute_initial_ac(phys_entries),
        physical_mutations=phys_entries,
        mental_mutations=ment_entries,
    )


# ---------------------------------------------------------------------------
# 1. 100% Coverage of 49 Physical Mutations
# ---------------------------------------------------------------------------


def test_all_49_physical_mutations_covered(game_data):
    numbered = [m for m in game_data.physical_mutations if m.get("number") is not None]
    assert len(numbered) == 49
    assert len(PHYSICAL_MUTATION_COMBAT_RULES) == 49

    for raw in numbered:
        name = str(raw["name"])
        key = name.strip().lower()
        assert key in PHYSICAL_MUTATION_COMBAT_RULES, f"Missing physical mutation: {name}"
        rule = get_physical_mutation_rule(name)
        assert rule["name"] == name
        assert rule["kind"] in VALID_PHYSICAL_KINDS
        assert rule["combat_usable"] is (rule["kind"] in ("active_attack", "active_buff"))
        assert isinstance(rule["summary"], str) and len(rule["summary"]) > 5
        if raw.get("isDefect"):
            assert rule["kind"] == "defect"
            assert rule["combat_usable"] is False


def test_key_physical_mutation_mechanics():
    assert get_physical_mutation_rule("Heat Generation")["damage_dice"] == "4d6"
    assert get_physical_mutation_rule("Heat Generation")["flavor_kind"] == "heat"
    assert get_physical_mutation_rule("Electrical Generation")["damage_dice"] == "3d6"
    assert get_physical_mutation_rule("Electrical Generation")["attack_type"] == "melee"
    assert get_physical_mutation_rule("Sonic Attack Ability")["damage_dice"] == "3d6"
    assert get_physical_mutation_rule("Sonic Attack Ability")["attack_type"] == "area"
    assert get_physical_mutation_rule("Quills/Spines")["damage_dice"] == "1d6"
    assert get_physical_mutation_rule("Radiated Eyes")["radiation_intensity"] == 12
    assert get_physical_mutation_rule("Radiated Eyes")["radiation_random"] is True
    assert get_physical_mutation_rule("Light Generation")["stuns_target_turns"] >= 1
    assert get_physical_mutation_rule("Gas Generation - Musk")["tear_gas_turns"] >= 1
    assert get_physical_mutation_rule("Chameleon Powers")["evasion_penalty_to_enemies"] == 2
    assert get_physical_mutation_rule("Density Control")["ac_bonus"] == -2
    assert get_physical_mutation_rule("Heightened Dexterity")["ac_bonus"] == -1
    assert get_physical_mutation_rule("Shorter")["ac_bonus"] == -1
    assert get_physical_mutation_rule("Heightened Precision")["to_hit_mod"] == 2
    assert get_physical_mutation_rule("Taller")["to_hit_mod"] == -1
    assert get_physical_mutation_rule("Taller")["melee_damage_flat"] == 2
    assert get_physical_mutation_rule("Vision Defect")["ranged_to_hit_mod"] == -2
    assert get_physical_mutation_rule("Heightened Strength")["melee_damage_bonus_dice"] == "3d6"
    assert get_physical_mutation_rule("Double Physical Pain")["incoming_damage_mult"] == 2.0
    assert get_physical_mutation_rule("Total Carapace")["incoming_damage_mult"] == 0.5
    assert get_physical_mutation_rule("Regeneration")["regen_per_turn"] == 1
    assert get_physical_mutation_rule("Hemophilia")["bleed_on_hit"] is True
    assert get_physical_mutation_rule("No Resistance to Poison")["no_poison_resistance"] is True
    assert get_physical_mutation_rule("Physical Reflection")["reflects_energy"] is True
    assert get_physical_mutation_rule("Increased Speed")["initiative_bonus"] == 4


# ---------------------------------------------------------------------------
# 2. 100% Coverage of 49 Mental Mutations
# ---------------------------------------------------------------------------


def test_all_49_mental_mutations_covered(game_data):
    numbered = [m for m in game_data.mental_mutations if m.get("number") is not None]
    assert len(numbered) == 49
    assert len(MENTAL_MUTATION_COMBAT_RULES) == 49

    for raw in numbered:
        name = str(raw["name"])
        key = name.strip().lower()
        assert key in MENTAL_MUTATION_COMBAT_RULES, f"Missing mental mutation: {name}"
        rule = get_mental_mutation_rule(name)
        assert rule["name"] == name
        assert rule["kind"] in VALID_MENTAL_KINDS
        assert rule["combat_usable"] is (
            rule["kind"] in ("active_attack", "active_defense", "active_heal", "active_buff")
        )
        assert isinstance(rule["summary"], str) and len(rule["summary"]) > 5
        if raw.get("isDefect"):
            assert rule["kind"] == "defect"
            assert rule["combat_usable"] is False


def test_key_mental_mutation_mechanics():
    blast = get_mental_mutation_rule("Mental Blast")
    assert blast["damage_dice"] == "3d6"
    assert blast["cooldown_turns"] == 1
    assert blast["combat_usable"] is True

    for elem in ("Cryokinesis", "Pyrokinesis"):
        r = get_mental_mutation_rule(elem)
        assert r["damage_dice"] == "1d6"
        assert r["escalating_max_dice"] == 10

    for tk in ("Telekinesis", "Telekinetic Arm"):
        assert get_mental_mutation_rule(tk)["damage_dice"] == "2d6"

    leech = get_mental_mutation_rule("Life Leech")
    assert leech["flat_damage"] == 6
    assert leech["leeches_hp"] is True
    assert leech["hits_all_enemies"] is True

    death = get_mental_mutation_rule("Death Field Generation")
    assert death["hits_all_enemies"] is True
    assert death["drains_to_one_hp"] is True
    assert death["incapacitates_caster_dice"] == "1d20"
    assert death["uses_per_encounter"] == 1

    ff = get_mental_mutation_rule("Force Field Generation")
    assert ff["barrier_dice"] == "5d6"
    assert ff["uses_per_encounter"] == 1

    assert get_mental_mutation_rule("Absorption")["absorption_self_hp"] is True
    assert get_mental_mutation_rule("Absorption")["uses_per_encounter"] == 1
    assert get_mental_mutation_rule("Total Healing")["heals_full"] is True
    assert get_mental_mutation_rule("Total Healing")["uses_per_encounter"] == 1

    assert get_mental_mutation_rule("Mental Control")["stuns_target_turns"] == 2
    assert get_mental_mutation_rule("Illusion Generation")["stuns_target_turns"] == 2
    assert get_mental_mutation_rule("Repulsion Field")["stuns_target_turns"] == 2
    assert get_mental_mutation_rule("Density Control (others)")["stuns_target_turns"] == 2
    assert get_mental_mutation_rule("De-evolution")["stuns_target_turns"] == 1

    light = get_mental_mutation_rule("Light Wave Manipulation")
    assert light["negates_lasers"] is True
    assert light["evasion_penalty_to_enemies"] == 2
    assert get_mental_mutation_rule("Illusion Generation")["evasion_penalty_to_enemies"] == 2
    assert get_mental_mutation_rule("Repulsion Field")["evasion_penalty_to_enemies"] == 2
    assert get_mental_mutation_rule("Teleportation")["evasion_penalty_to_enemies"] == 2

    mcps = get_mental_mutation_rule("Mental Control over Physical State")
    assert mcps["doubles_ps_dx"] is True
    assert mcps["uses_per_encounter"] == 1

    wf = get_mental_mutation_rule("Will Force")
    assert wf["doubles_next_attack"] is True
    assert wf["uses_per_encounter"] == 1

    md = get_mental_mutation_rule("Molecular Disruption")
    assert md["molecular_disruption"] is True
    assert md["uses_per_encounter"] == 1

    assert get_mental_mutation_rule("Mental Defense Shield")["ms_bonus"] == 4
    assert get_mental_mutation_rule("Heightened Intelligence")["ms_bonus"] == 4
    assert get_mental_mutation_rule("Mental Defenselessness")["ms_override"] == 3
    assert get_mental_mutation_rule("Intuition")["to_hit_mod"] == 1
    assert get_mental_mutation_rule("Intuition")["damage_per_die_bonus"] == 3
    assert get_mental_mutation_rule("Multiple Damage")["incoming_damage_mult"] == 2.0
    assert get_mental_mutation_rule("Anti-reflection")["backfire_chance"] == 0.25
    assert get_mental_mutation_rule("Reflection")["reflects_mental"] is True
    assert get_mental_mutation_rule("Thought Imitation")["reflects_mental"] is True


# ---------------------------------------------------------------------------
# 3. 100% Coverage of All 80 Artifacts + Common Combat Gear
# ---------------------------------------------------------------------------


def test_all_80_artifacts_covered(game_data):
    items = game_data.artifacts["items"]
    assert len(items) == 80
    assert len(ARTIFACT_COMBAT_RULES) == 80

    for item in items:
        item_id = str(item["id"])
        name = str(item["name"])
        assert item_id in ARTIFACT_COMBAT_RULES, f"Missing artifact rule: {item_id} ({name})"

        by_id = get_artifact_combat_rule(item_id)
        by_name = get_artifact_combat_rule(name)
        assert by_id is not None
        assert by_name is not None
        assert by_id["id"] == item_id
        assert by_id["name"] == name
        assert by_name["id"] == item_id
        assert by_id["combat_role"] in VALID_ARTIFACT_ROLES
        assert by_id["combat_usable"] is (by_id["combat_role"] != "non_combat")
        assert isinstance(by_id["summary"], str) and len(by_id["summary"]) > 5

        if by_id["combat_role"] in ("throwable_aoe", "throwable_single", "weapon"):
            assert by_id["weapon_class"] is not None
            assert 1 <= int(by_id["weapon_class"]) <= 16


def test_key_artifact_combat_mechanics_and_lookup():
    assert get_artifact_combat_rule("slug-thrower")["is_stunning_damage"] is True
    assert get_artifact_combat_rule("needler")["poison_intensity"] == 17
    assert get_artifact_combat_rule("needler")["stun_turns"] == 2
    for stun_id in ("stun-ray", "stun-rifle", "stun-whip", "stun-grenade", "concussion-bomb"):
        assert get_artifact_combat_rule(stun_id)["stun_turns"] == 3

    assert get_artifact_combat_rule("tear-gas-grenade")["tear_gas_turns"] == 3
    assert get_artifact_combat_rule("poisonous-gas-grenade")["poison_random"] is True
    assert get_artifact_combat_rule("fusion-rifle")["radiation_intensity"] == 18
    assert get_artifact_combat_rule("fusion-rifle")["radiation_beams"] == 2

    for kill_id in (
        "black-ray-gun",
        "photon-grenade",
        "torc-grenade",
        "neutron-bomb",
        "neutron-missile",
        "trek-bomb",
    ):
        assert get_artifact_combat_rule(kill_id)["instant_kill"] is True

    assert get_artifact_combat_rule("mutation-bomb")["mutation_bomb"] is True
    assert get_artifact_combat_rule("mutation-bomb")["radiation_intensity"] == 12
    assert get_artifact_combat_rule("mutation-bomb")["weapon_class"] == 8
    assert get_artifact_combat_rule("negation-bomb")["negation_effect"] is True
    assert get_artifact_combat_rule("negation-missile")["negation_effect"] is True

    assert get_artifact_combat_rule("small-damage-pack")["damage_dice"] == "6d6"
    assert get_artifact_combat_rule("concentrated-damage-pack")["damage_dice"] == "10d6"
    assert get_artifact_combat_rule("fusion-bomb")["damage_dice"] == "75 HP"
    assert get_artifact_combat_rule("matter-bomb")["damage_dice"] == "75 HP"
    assert get_artifact_combat_rule("fission-bomb")["damage_dice"] == "200 HP"
    assert get_artifact_combat_rule("fission-bomb")["radiation_intensity"] == 15
    assert get_artifact_combat_rule("neutron-bomb")["damage_dice"] == "100 HP"

    assert get_artifact_combat_rule("medi-kit")["heal_dice"] == "3d6"
    assert get_artifact_combat_rule("accelera-dose")["heal_dice"] == "1d10"
    assert get_artifact_combat_rule("stim-dose")["ps_bonus"] == 3
    assert get_artifact_combat_rule("stim-dose")["dx_bonus"] == 1
    assert get_artifact_combat_rule("mind-booster")["ms_bonus"] == 4
    assert get_artifact_combat_rule("pain-reducer")["damage_reduction"] == 2
    assert get_artifact_combat_rule("cur-in-dose")["cures_conditions"] == [
        "paralyzed",
        "poisoned",
        "bleeding",
    ]
    anti_rad = get_artifact_combat_rule("anti-radiation-serum")
    assert anti_rad["cures_conditions"] == ["irradiated"]
    assert anti_rad["radiation_immune"] is True

    assert get_artifact_combat_rule("portent")["barrier_dice"] == "5d6"
    assert get_artifact_combat_rule("energy-cloak")["energy_damage_reduction"] == 0.5

    battle = get_artifact_combat_rule("powered-battle-armor")
    assert battle["built_in_weapon"]["damage_dice"] == "8d6"
    attack = get_artifact_combat_rule("powered-attack-armor")
    assert attack["built_in_weapon"]["damage_dice"] == "9d6"
    assault = get_artifact_combat_rule("powered-assault-armor")
    assert assault["built_in_weapon"]["damage_dice"] == "9d6"

    # Alias and unknown lookups
    assert get_artifact_combat_rule("frag grenade")["id"] == "fragmentation-grenade"
    assert get_artifact_combat_rule("medi_kit")["id"] == "medi-kit"
    assert get_artifact_combat_rule("Plastic Armor")["id"] == "plastic-armor"
    assert get_artifact_combat_rule("totally-unknown-relic") is None

    # Common gear catalog
    assert len(COMMON_GEAR_COMBAT_RULES) >= 20
    assert get_common_gear_combat_rule("long-sword")["damage_dice"] == "1d8"
    assert get_common_gear_combat_rule("oil-flask")["combat_role"] == "throwable_single"


def test_returned_rules_are_isolated_copies():
    rule = get_physical_mutation_rule("Taller")
    rule["melee_damage_flat"] = 999
    assert get_physical_mutation_rule("Taller")["melee_damage_flat"] == 2

    art = get_artifact_combat_rule("cur-in-dose")
    assert art is not None
    art["cures_conditions"].append("mutated")
    assert "mutated" not in get_artifact_combat_rule("cur-in-dose")["cures_conditions"]


# ---------------------------------------------------------------------------
# 4. compute_character_combat_modifiers (Radiated Roger & Edge Cases)
# ---------------------------------------------------------------------------


def test_compute_modifiers_radiated_roger_and_legacy_roster(game_data):
    roger = _make_character(
        game_data,
        name="Radiated Roger",
        ms=7,
        intelligence=14,
        dx=15,
        ch=11,
        cn=13,
        ps=18,
        physical=["Taller"],
        mental=["Force Field Generation"],
    )
    mods = compute_character_combat_modifiers(roger)

    assert mods["effective_ms"] == 7
    assert mods["to_hit_mod"] == -1
    assert mods["melee_damage_flat"] == 2
    assert mods["ac_bonus"] == 0
    assert mods["incoming_damage_mult"] == 1.0
    assert mods["has_total_carapace"] is False
    assert mods["active_physical_powers"] == []
    assert len(mods["active_mental_powers"]) == 1
    assert mods["active_mental_powers"][0]["name"] == "Force Field Generation"
    assert mods["active_mental_powers"][0]["rule"]["barrier_dice"] == "5d6"
    assert any("Taller" in b["label"] for b in mods["passive_badges"])
    assert mods["non_combat_mutations"] == []

    # Verify all remaining saved characters compute cleanly without error
    saved_files = sorted((REPO_ROOT / "characters").glob("*.json"))
    assert len(saved_files) >= 1, "Expected at least one saved character in characters/"
    for char_file in saved_files:
        sheet = CharacterSheet.model_validate(json.loads(char_file.read_text(encoding="utf-8")))
        result = compute_character_combat_modifiers(sheet)
        assert 3 <= result["effective_ms"] <= 18
        for power in result["active_mental_powers"]:
            assert power["rule"]["combat_usable"] is True
        for power in result["active_physical_powers"]:
            assert power["rule"]["combat_usable"] is True


def test_compute_modifiers_passives_defects_and_combinations(game_data):
    # Intuition + Heightened Strength + Mental Defenselessness
    char1 = _make_character(
        game_data,
        ms=16,
        physical=["Heightened Strength", "Heightened Dexterity", "Shorter", "Density Control"],
        mental=["Intuition", "Mental Defenselessness", "Directional Sense"],
    )
    m1 = compute_character_combat_modifiers(char1)
    assert m1["effective_ms"] == 3
    assert m1["has_intuition"] is True
    assert m1["to_hit_mod"] == 1
    assert m1["damage_per_die_bonus"] == 3
    assert m1["melee_damage_bonus_dice"] == ["3d6"]
    assert m1["melee_damage_flat"] == -1  # Shorter
    # Density Control is active_buff so only passive Heightened DX (-1) + Shorter (-1) apply
    assert m1["ac_bonus"] == -2
    assert [p["name"] for p in m1["active_physical_powers"]] == ["Density Control"]
    assert m1["active_mental_powers"] == []
    assert "Directional Sense" in m1["non_combat_mutations"]

    # Hemophilia + Multiple Damage + Anti-reflection + No Resistance to Poison + Vision Defect
    char2 = _make_character(
        game_data,
        ms=14,
        physical=["Hemophilia", "No Resistance to Poison", "Vision Defect", "Regeneration"],
        mental=["Multiple Damage", "Anti-reflection", "Mental Blast"],
    )
    m2 = compute_character_combat_modifiers(char2)
    assert m2["has_hemophilia"] is True
    assert m2["has_no_poison_resistance"] is True
    assert m2["has_anti_reflection"] is True
    assert m2["incoming_damage_mult"] == 2.0
    assert m2["regen_per_turn"] == 1
    assert m2["ranged_to_hit_mod"] == -2
    assert m2["to_hit_mod"] == -2
    assert [p["name"] for p in m2["active_mental_powers"]] == ["Mental Blast"]

    # MS bonus clamping + Reflections + Total Carapace vs Double Physical Pain
    char3 = _make_character(
        game_data,
        ms=16,
        physical=["Total Carapace", "Double Physical Pain", "Physical Reflection", "Increased Speed"],
        mental=["Heightened Intelligence", "Mental Defense Shield", "Thought Imitation"],
    )
    m3 = compute_character_combat_modifiers(char3)
    assert m3["effective_ms"] == 18  # 16 + 4 + 4 clamped to 18
    assert m3["has_total_carapace"] is True
    assert m3["has_physical_reflection"] is True
    assert m3["has_mental_reflection"] is True
    assert m3["incoming_damage_mult"] == 1.0  # 0.5 * 2.0
    assert m3["initiative_bonus"] == 4


# ---------------------------------------------------------------------------
# 5. characters.py 1E Rules: Time Field Manipulation & Heightened Dexterity AC
# ---------------------------------------------------------------------------


class _ScriptedRng(random.Random):
    """Deterministic RNG returning scripted randint rolls before falling back."""

    def __init__(self, scripted_rolls: list[int], seed: int = 99) -> None:
        super().__init__(seed)
        self._scripted = list(scripted_rolls)

    def randint(self, a: int, b: int) -> int:
        if self._scripted:
            val = self._scripted.pop(0)
            if a <= val <= b:
                return val
        return super().randint(a, b)


def test_time_field_manipulation_prerequisite_helper():
    assert is_time_field_manipulation_eligible(17, {"Heightened Intelligence"}) is False
    assert is_time_field_manipulation_eligible(18, set()) is False
    assert is_time_field_manipulation_eligible(18, {"Mental Blast"}) is False
    assert is_time_field_manipulation_eligible(18, {"Heightened Intelligence"}) is True


def test_time_field_manipulation_rerolled_during_random_generation(game_data):
    # Roll 88% on mental table hits Time Field Manipulation; with IN=14 it MUST reroll
    log: list[str] = []
    acquired: set[str] = set()
    rng = _ScriptedRng([88, 56])  # 88 = Time Field Manipulation, 56 = Mental Blast
    slot = _process_method1_slot(
        1,
        MutationCategory.MENTAL,
        game_data.mental_mutations,
        CharacterType.HUMANOID,
        acquired,
        log,
        rng,
        intelligence=14,
    )
    assert slot.assigned_mutation is not None
    assert slot.assigned_mutation.name == "Mental Blast"
    assert any("Time Field Manipulation" in line and "Rerolling" in line for line in log)

    # With IN=18 but WITHOUT Heightened Intelligence, still ineligible
    log2: list[str] = []
    acquired2: set[str] = set()
    slot2 = _process_method1_slot(
        1,
        MutationCategory.MENTAL,
        game_data.mental_mutations,
        CharacterType.HUMANOID,
        acquired2,
        log2,
        _ScriptedRng([88, 56]),
        intelligence=18,
    )
    assert slot2.assigned_mutation is not None
    assert slot2.assigned_mutation.name == "Mental Blast"

    # With IN=18 AND Heightened Intelligence already acquired, Time Field Manipulation IS allowed
    log3: list[str] = []
    acquired3: set[str] = {"Heightened Intelligence"}
    slot3 = _process_method1_slot(
        2,
        MutationCategory.MENTAL,
        game_data.mental_mutations,
        CharacterType.HUMANOID,
        acquired3,
        log3,
        _ScriptedRng([88]),
        intelligence=18,
    )
    assert slot3.assigned_mutation is not None
    assert slot3.assigned_mutation.name == "Time Field Manipulation"

    # _select_random_mutation (used by Roll Good 96-99%) excludes Time Field Manipulation when ineligible
    all_other_good = {
        str(m["name"])
        for m in game_data.mental_mutations
        if m.get("number") is not None
        and not m.get("isDefect")
        and m.get("name") != "Time Field Manipulation"
    }
    ineligible_pick = _select_random_mutation(
        game_data.mental_mutations,
        MutationCategory.MENTAL,
        allow_defect=False,
        exclude_names=all_other_good,
        rng=random.Random(1),
        intelligence=15,
    )
    assert ineligible_pick is None

    # Sweep 200 random Method 1 generations to guarantee invariant globally
    for seed in range(200):
        res = generate_character(
            GenerateCharacterRequest(
                name=f"Scout-{seed}",
                character_type=CharacterType.HUMANOID,
                attribute_method=AttributeRollMethod.HEROIC_4D6,
                mutation_method=MutationSelectionMethod.RANDOM_ROLL,
                seed=seed,
            ),
            game_data,
        )
        if res.character is not None:
            ment_names = {m.name for m in res.character.mental_mutations}
            if "Time Field Manipulation" in ment_names:
                assert res.character.attributes.intelligence >= 18
                assert "Heightened Intelligence" in ment_names
        elif res.intermediate is not None:
            ment_names = {
                s.assigned_mutation.name
                for s in res.intermediate.mutation_slots
                if s.category == MutationCategory.MENTAL and s.assigned_mutation is not None
            }
            if "Time Field Manipulation" in ment_names:
                assert res.intermediate.attributes.intelligence >= 18
                assert "Heightened Intelligence" in ment_names


def test_initial_ac_considers_heightened_dexterity_and_carapace(game_data):
    assert compute_initial_ac([]) == 10
    assert (
        compute_initial_ac(
            [MutationEntry(name="Partial Carapace", category=MutationCategory.PHYSICAL)]
        )
        == 6
    )
    assert (
        compute_initial_ac(
            [MutationEntry(name="Total Carapace", category=MutationCategory.PHYSICAL)]
        )
        == 4
    )
    assert (
        compute_initial_ac(
            [MutationEntry(name="Heightened Dexterity", category=MutationCategory.PHYSICAL)]
        )
        == 4
    )

    # Finalize a Method 2 character selecting Heightened Dexterity -> AC 4
    gen = generate_character(
        GenerateCharacterRequest(
            name="Quickstep",
            character_type=CharacterType.HUMANOID,
            mutation_method=MutationSelectionMethod.PLAYER_CHOICE_DEFECT_ASSIGN,
            seed=11,
        ),
        game_data,
        rng=random.Random(11),
    )
    assert gen.status == "pending_choices"
    assert gen.intermediate is not None

    selections: dict[str, str] = {}
    phys_pool = [m.name for m in gen.selectable_physical if m.name != "Heightened Dexterity"]
    ment_pool = [m.name for m in gen.selectable_mental]
    p_idx = 0
    m_idx = 0
    assigned_hd = False
    for slot in gen.intermediate.mutation_slots:
        if not slot.is_choice_required:
            continue
        if slot.category == MutationCategory.PHYSICAL:
            if not assigned_hd:
                selections[slot.slot_id] = "Heightened Dexterity"
                assigned_hd = True
            else:
                selections[slot.slot_id] = phys_pool[p_idx]
                p_idx += 1
        else:
            selections[slot.slot_id] = ment_pool[m_idx]
            m_idx += 1

    sheet = finalize_character(
        FinalizeCharacterRequest(intermediate=gen.intermediate, selections=selections),
        game_data,
    )
    assert assigned_hd is True
    assert sheet.armor_class == 4
