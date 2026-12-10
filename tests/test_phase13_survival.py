"""Comprehensive Phase 13 tests for Option 4 Survival Hazards, Antidotes & Medical Engine."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from app.engine.character_store import CharacterStore, CharacterUpdateRequest
from app.engine.characters import (
    TIME_FIELD_MANIPULATION,
    Attributes,
    CharacterSheet,
    CharacterType,
    DerivedModifiers,
    InventoryItem,
    MutationCategory,
    MutationEntry,
)
from app.engine.data_store import GameData, load_game_data
from app.engine.survival import (
    apply_advanced_medical_device,
    apply_antidote_treatment,
    apply_poison_exposure,
    apply_radiation_exposure,
    tick_survival_day,
)
from app.server.config import REPO_ROOT


@pytest.fixture()
def game_data() -> GameData:
    return load_game_data(REPO_ROOT / "data")


def _make_character(
    *,
    name: str = "Kaelen",
    cn: int = 10,
    intelligence: int = 10,
    max_hp: int = 40,
    current_hp: int = 40,
    armor_class: int = 10,
    physical_mutations: list[MutationEntry] | None = None,
    mental_mutations: list[MutationEntry] | None = None,
    inventory: list[InventoryItem] | None = None,
    active_hazards: list[dict] | None = None,
) -> CharacterSheet:
    return CharacterSheet(
        id="kaelen-test",
        name=name,
        character_type=CharacterType.HUMANOID,
        attributes=Attributes(
            mental_strength=11,
            intelligence=intelligence,
            dexterity=11,
            charisma=10,
            constitution=cn,
            physical_strength=12,
        ),
        modifiers=DerivedModifiers(),
        max_hp=max_hp,
        current_hp=current_hp,
        armor_class=armor_class,
        physical_mutations=physical_mutations or [],
        mental_mutations=mental_mutations or [],
        inventory=inventory or [],
        active_hazards=active_hazards or [],
    )


class _ScriptedRng(random.Random):
    """Deterministic RNG returning scripted randint outputs in order."""

    def __init__(self, ints: list[int]) -> None:
        super().__init__(0)
        self._ints = list(ints)

    def randint(self, a: int, b: int) -> int:
        if self._ints:
            val = self._ints.pop(0)
            return max(a, min(b, val))
        return super().randint(a, b)


# ---------------------------------------------------------------------------
# 1. Backward Compatibility of CharacterSheet & CharacterStore
# ---------------------------------------------------------------------------


def test_character_sheet_backward_compatibility_and_update_preservation(
    game_data: GameData,
    tmp_path: Path,
) -> None:
    store = CharacterStore(
        characters_dir=tmp_path / "chars",
        legacy_characters_dir=None,
        game_data=game_data,
    )

    # Write a legacy-v2 JSON file WITHOUT active_hazards, campaign_journal, expedition_state
    sheet = _make_character()
    raw = sheet.model_dump(mode="json")
    raw.pop("active_hazards", None)
    raw.pop("campaign_journal", None)
    raw.pop("expedition_state", None)
    (tmp_path / "chars" / "kaelen-test.json").write_text(
        json.dumps(raw, indent=2),
        encoding="utf-8",
    )

    loaded = store.get_character("kaelen-test")
    assert loaded is not None
    assert loaded.active_hazards == []
    assert loaded.campaign_journal == []
    assert loaded.expedition_state is None

    # Populate all three new fields via update_character
    patched = store.update_character(
        "kaelen-test",
        CharacterUpdateRequest(
            active_hazards=[{"id": "haz-1", "kind": "poisoned", "intensity": 10}],
            campaign_journal=[{"day": 1, "entry": "Entered the ruins."}],
            expedition_state={"zone": "Irradiated Crater", "day": 2},
        ),
    )
    assert patched is not None
    assert len(patched.active_hazards) == 1
    assert len(patched.campaign_journal) == 1
    assert patched.expedition_state == {"zone": "Irradiated Crater", "day": 2}

    # Omitting those fields in a subsequent PATCH must NOT clobber them
    patched_again = store.update_character(
        "kaelen-test",
        CharacterUpdateRequest(notes="Updated field notes"),
    )
    assert patched_again is not None
    assert patched_again.notes == "Updated field notes"
    assert patched_again.active_hazards == [{"id": "haz-1", "kind": "poisoned", "intensity": 10}]
    assert patched_again.campaign_journal == [{"day": 1, "entry": "Entered the ruins."}]
    assert patched_again.expedition_state == {"zone": "Irradiated Crater", "day": 2}

    # Explicit None on list fields must also NOT clobber them
    patched_nulls = store.update_character(
        "kaelen-test",
        CharacterUpdateRequest(active_hazards=None, campaign_journal=None),
    )
    assert patched_nulls is not None
    assert len(patched_nulls.active_hazards) == 1
    assert len(patched_nulls.campaign_journal) == 1


# ---------------------------------------------------------------------------
# 2. Radiation Exposure
# ---------------------------------------------------------------------------


def test_radiation_no_effect_and_damage(game_data: GameData) -> None:
    char_tough = _make_character(cn=14, current_hp=40, max_hp=40)
    res_no_eff, updated_no_eff = apply_radiation_exposure(
        game_data,
        char_tough,
        intensity=3,
        rng=random.Random(1),
    )
    assert res_no_eff["outcome"] == "no_effect"
    assert res_no_eff["damage_taken"] == 0
    assert res_no_eff["new_hp"] == 40
    assert res_no_eff["blocked_by_serum"] is False
    assert updated_no_eff.current_hp == 40

    # Intensity 6 vs CN 10 => 7d6 damage
    char_mid = _make_character(cn=10, current_hp=50, max_hp=50)
    res_dmg, updated_dmg = apply_radiation_exposure(
        game_data,
        char_mid,
        intensity=6,
        source="Reactor Leak",
        rng=random.Random(42),
    )
    assert res_dmg["outcome"] == "damage"
    assert res_dmg["matrix_result"]["damage_dice"] == "7d6"
    assert res_dmg["damage_taken"] == res_dmg["matrix_result"]["damage_total"]
    assert res_dmg["damage_taken"] > 0
    assert updated_dmg.current_hp == 50 - res_dmg["damage_taken"]
    # Input character must remain unmutated
    assert char_mid.current_hp == 50


def test_radiation_mutation_pending_7_days_and_immediate_manifest(game_data: GameData) -> None:
    # Intensity 10 vs CN 11 => "M" on canonical 1978 Radiation Matrix
    char = _make_character(cn=11, current_hp=40, max_hp=40)
    res_pending, updated_pending = apply_radiation_exposure(
        game_data,
        char,
        intensity=10,
        source="Glowing Crater",
        immediate_manifest=False,
        rng=random.Random(7),
    )
    assert res_pending["outcome"] == "mutation"
    assert res_pending["mutation_manifested"] is None
    assert res_pending["mutation_pending"] is not None
    assert res_pending["mutation_pending"]["kind"] == "pending_mutation"
    assert res_pending["mutation_pending"]["days_remaining"] == 7
    assert res_pending["mutation_pending"]["source"] == "Glowing Crater"
    assert res_pending["mutation_pending"]["id"].startswith("mut-")
    assert len(updated_pending.active_hazards) == 1
    assert len(updated_pending.physical_mutations) == 0
    assert len(updated_pending.mental_mutations) == 0
    assert char.active_hazards == []  # pure non-mutating

    # Immediate manifestation adds mutation directly to sheet
    res_imm, updated_imm = apply_radiation_exposure(
        game_data,
        char,
        intensity=10,
        immediate_manifest=True,
        rng=random.Random(7),
    )
    assert res_imm["outcome"] == "mutation"
    assert res_imm["mutation_pending"] is None
    assert res_imm["mutation_manifested"] is not None
    assert updated_imm.active_hazards == []
    total_muts = len(updated_imm.physical_mutations) + len(updated_imm.mental_mutations)
    assert total_muts == 1


def test_radiation_anti_radiation_serum_blocks_and_consumes(game_data: GameData) -> None:
    char_with_serum = _make_character(
        cn=3,
        current_hp=30,
        max_hp=30,
        inventory=[InventoryItem(name="Anti-Radiation Serum", quantity=2)],
    )
    res, updated = apply_radiation_exposure(
        game_data,
        char_with_serum,
        intensity=18,
        use_anti_radiation_serum=True,
        rng=random.Random(1),
    )
    assert res["outcome"] == "immune"
    assert res["blocked_by_serum"] is True
    assert res["damage_taken"] == 0
    assert updated.current_hp == 30
    assert updated.inventory[0].quantity == 1
    assert char_with_serum.inventory[0].quantity == 2  # unmutated

    # Missing serum raises ValueError
    char_no_serum = _make_character(cn=3, inventory=[])
    with pytest.raises(ValueError, match="Anti-Radiation Serum"):
        apply_radiation_exposure(
            game_data,
            char_no_serum,
            intensity=18,
            use_anti_radiation_serum=True,
        )


def test_radiation_death_row_20_percent_defect_survival_and_80_percent_lethal(
    game_data: GameData,
) -> None:
    # Intensity 15 vs CN 10 => "D"
    char = _make_character(cn=10, current_hp=35, max_hp=35)

    # Scripted d100 = 15 (<= 20) => 20% survival with mutational defect
    res_survive, updated_survive = apply_radiation_exposure(
        game_data,
        char,
        intensity=15,
        source="Fusion Meltdown",
        rng=_ScriptedRng([15]),
    )
    assert res_survive["is_death"] is False
    assert res_survive["outcome"] == "mutational_defect"
    assert res_survive["rolled_mutation"] is not None
    assert res_survive["rolled_mutation"]["is_defect"] is True
    assert res_survive["mutation_pending"] is not None
    assert updated_survive.current_hp == 35

    # Scripted d100 = 85 (> 20) => 80% lethal death
    res_fatal, updated_fatal = apply_radiation_exposure(
        game_data,
        char,
        intensity=15,
        source="Fusion Meltdown",
        rng=_ScriptedRng([85]),
    )
    assert res_fatal["is_death"] is True
    assert res_fatal["outcome"] == "death"
    assert res_fatal["radiation_fatal"] is True
    assert updated_fatal.current_hp == 0
    assert "radiation_fatal" in updated_fatal.notes


def test_radiation_respects_time_field_manipulation_eligibility_and_ac_update(
    game_data: GameData,
) -> None:
    # Ineligible character (IN 10, no Heightened Intelligence) must never receive Time Field Manipulation
    char = _make_character(cn=11, intelligence=10)
    for seed in range(50):
        res, _ = apply_radiation_exposure(
            game_data,
            char,
            intensity=10,
            immediate_manifest=True,
            rng=random.Random(seed),
        )
        assert res["rolled_mutation"] is not None
        assert res["rolled_mutation"]["name"] != TIME_FIELD_MANIPULATION

    # Manifesting Total Carapace updates unarmored AC from 10 to 4
    pending_carapace = {
        "id": "mut-carapace1",
        "kind": "pending_mutation",
        "mutation": {
            "category": "physical",
            "number": 45,
            "name": "Total Carapace",
            "is_defect": False,
            "description": "Full armored shell (AC 4).",
        },
        "days_remaining": 1,
        "source": "Radiation",
    }
    char_shell = _make_character(armor_class=10, active_hazards=[pending_carapace])
    res_man, updated_shell = apply_advanced_medical_device(
        game_data,
        char_shell,
        "manifest_mutations",
    )
    assert len(res_man["manifested_mutations"]) == 1
    assert updated_shell.armor_class == 4
    assert updated_shell.active_hazards == []


# ---------------------------------------------------------------------------
# 3. Poison Exposure & Antidote Treatment
# ---------------------------------------------------------------------------


def test_poison_damage_and_lethal_2_round_antidote_window(game_data: GameData) -> None:
    # Intensity 8 vs CN 10 => 2d6 damage
    char = _make_character(cn=10, current_hp=35, max_hp=35)
    res_dmg, updated_dmg = apply_poison_exposure(
        game_data,
        char,
        intensity=8,
        source="Serf Dart",
        rng=random.Random(10),
    )
    assert res_dmg["outcome"] == "damage"
    assert res_dmg["damage_taken"] > 0
    assert updated_dmg.current_hp == 35 - res_dmg["damage_taken"]
    assert res_dmg["hazard_added"] is None
    assert updated_dmg.active_hazards == []

    # Intensity 14 vs CN 10 => "D" => 2-round Antidote Window (HP NOT insta-deleted)
    res_lethal, updated_lethal = apply_poison_exposure(
        game_data,
        char,
        intensity=14,
        source="Arduin Viper",
        rng=random.Random(10),
    )
    assert res_lethal["outcome"] == "death_window"
    assert res_lethal["antidote_window_rounds"] == 2
    assert res_lethal["damage_taken"] == 0
    assert updated_lethal.current_hp == 35
    assert res_lethal["hazard_added"] is not None
    assert res_lethal["hazard_added"]["kind"] == "poisoned"
    assert res_lethal["hazard_added"]["lethal_pending"] is True
    assert res_lethal["hazard_added"]["rounds_remaining"] == 2
    assert len(updated_lethal.active_hazards) == 1

    # Paralytic poison records paralytic_poison with 3 rounds
    res_para, updated_para = apply_poison_exposure(
        game_data,
        char,
        intensity=14,
        source="Stun Spider",
        paralytic=True,
        rng=random.Random(10),
    )
    assert res_para["outcome"] == "paralytic"
    assert res_para["hazard_added"]["kind"] == "paralytic_poison"
    assert res_para["hazard_added"]["rounds_remaining"] == 3
    assert updated_para.current_hp == 35


def test_poison_no_resistance_defect_escalates_damage_to_death_window(game_data: GameData) -> None:
    defect = MutationEntry(
        number=29,
        name="No Resistance to Poison",
        category=MutationCategory.PHYSICAL,
        is_defect=True,
    )
    char = _make_character(cn=10, current_hp=35, max_hp=35, physical_mutations=[defect])
    # Intensity 8 vs CN 10 is normally 2d6 damage, but defect escalates it to lethal window
    res, updated = apply_poison_exposure(game_data, char, intensity=8, rng=random.Random(1))
    assert res["outcome"] == "death_window"
    assert res["escalated_no_poison_resistance"] is True
    assert res["antidote_window_rounds"] == 2
    assert updated.current_hp == 35
    assert updated.active_hazards[0]["lethal_pending"] is True


def test_antidote_matched_intensity_converts_d_to_2d6(game_data: GameData) -> None:
    char = _make_character(cn=10, current_hp=35, max_hp=35)
    _, poisoned = apply_poison_exposure(game_data, char, intensity=14, rng=random.Random(1))

    res, cured = apply_antidote_treatment(
        game_data,
        poisoned,
        antidote_intensity=14,
        rng=_ScriptedRng([4, 5]),  # 2d6 = 9
    )
    assert res["succeeded"] is True
    assert res["matched_intensity"] is True
    assert res["chance_percent"] == 100
    assert res["converted_damage"] == 9
    assert res["new_hp"] == 26
    assert cured.current_hp == 26
    assert cured.active_hazards == []


def test_antidote_mismatched_intensity_formula_success_and_failure(game_data: GameData) -> None:
    char = _make_character(cn=10, current_hp=35, max_hp=35)
    _, poisoned = apply_poison_exposure(game_data, char, intensity=14, rng=random.Random(1))

    # Antidote intensity 12 vs poison 14 => diff = 2 => chance = 50 - 20 = 30%
    res_ok, cured_ok = apply_antidote_treatment(
        game_data,
        poisoned,
        antidote_intensity=12,
        rng=_ScriptedRng([25, 3, 4]),  # roll 25 <= 30 succeeds, 2d6 = 7
    )
    assert res_ok["matched_intensity"] is False
    assert res_ok["chance_percent"] == 30
    assert res_ok["roll"] == 25
    assert res_ok["succeeded"] is True
    assert res_ok["converted_damage"] == 7
    assert cured_ok.current_hp == 28
    assert cured_ok.active_hazards == []

    # Same mismatch, roll 80 > 30 => fails, lethal poison takes hold (HP -> 0)
    res_fail, dead_char = apply_antidote_treatment(
        game_data,
        poisoned,
        antidote_intensity=12,
        rng=_ScriptedRng([80]),
    )
    assert res_fail["matched_intensity"] is False
    assert res_fail["chance_percent"] == 30
    assert res_fail["roll"] == 80
    assert res_fail["succeeded"] is False
    assert dead_char.current_hp == 0
    assert dead_char.active_hazards == []


def test_antidote_cur_in_dose_full_cure_zero_damage(game_data: GameData) -> None:
    char = _make_character(
        cn=10,
        current_hp=35,
        max_hp=35,
        inventory=[InventoryItem(name="Cur-In Dose", quantity=1)],
    )
    _, poisoned = apply_poison_exposure(game_data, char, intensity=16, rng=random.Random(1))

    res, cured = apply_antidote_treatment(
        game_data,
        poisoned,
        use_cur_in_dose=True,
    )
    assert res["succeeded"] is True
    assert res["used_cur_in"] is True
    assert res["converted_damage"] == 0
    assert cured.current_hp == 35
    assert cured.active_hazards == []
    assert cured.inventory == []  # consumed quantity 1 -> removed

    # Using Cur-In Dose without one in inventory raises ValueError
    _, poisoned_again = apply_poison_exposure(game_data, cured, intensity=16, rng=random.Random(1))
    with pytest.raises(ValueError, match="Cur-In Dose"):
        apply_antidote_treatment(game_data, poisoned_again, use_cur_in_dose=True)


# ---------------------------------------------------------------------------
# 4. High-Tech Medical Devices & Survival Day Ticks
# ---------------------------------------------------------------------------


def test_rejuv_chamber_full_heal_and_hazard_purge(game_data: GameData) -> None:
    char = _make_character(
        current_hp=8,
        max_hp=45,
        active_hazards=[
            {"id": "haz-p1", "kind": "poisoned", "intensity": 12, "lethal_pending": True},
            {"id": "haz-r1", "kind": "radiation_sickness", "intensity": 15, "fatal": True},
            {
                "id": "mut-1",
                "kind": "pending_mutation",
                "mutation": {"category": "physical", "number": 49, "name": "Wings"},
                "days_remaining": 4,
            },
            {"id": "stasis-chamber", "kind": "stasis", "note": "In stasis"},
        ],
    )
    res, healed = apply_advanced_medical_device(game_data, char, "rejuv_chamber")
    assert res["new_hp"] == 45
    assert res["hp_restored"] == 37
    assert len(res["hazards_cleared"]) == 4
    assert healed.current_hp == 45
    assert healed.active_hazards == []


def test_stasis_chamber_pause_exit_and_tick_survival_day(game_data: GameData) -> None:
    # Start with a 7-day pending mutation
    char = _make_character(cn=11, current_hp=40, max_hp=40)
    res_rad, mutated = apply_radiation_exposure(
        game_data,
        char,
        intensity=10,
        immediate_manifest=False,
        rng=random.Random(12),
    )
    expected_name = res_rad["rolled_mutation"]["name"]
    assert mutated.active_hazards[0]["days_remaining"] == 7

    # Enter Stasis Chamber
    res_enter, in_stasis = apply_advanced_medical_device(game_data, mutated, "stasis_chamber")
    assert res_enter["entering_stasis"] is True
    assert any(h["kind"] == "stasis" for h in in_stasis.active_hazards)

    # Tick 10 days while in Stasis: mutation must stay paused at 7 days
    res_paused, still_stasis = tick_survival_day(game_data, in_stasis, days=10)
    assert res_paused["paused_by_stasis"] is True
    assert res_paused["manifested_mutations"] == []
    pending_in_stasis = [h for h in still_stasis.active_hazards if h["kind"] == "pending_mutation"]
    assert pending_in_stasis[0]["days_remaining"] == 7

    # Exit Stasis Chamber
    res_exit, out_of_stasis = apply_advanced_medical_device(
        game_data,
        still_stasis,
        "stasis_chamber",
    )
    assert res_exit["entering_stasis"] is False
    assert not any(h["kind"] == "stasis" for h in out_of_stasis.active_hazards)

    # Tick 4 days -> 3 days remaining, not yet manifested
    res_day4, after_4 = tick_survival_day(game_data, out_of_stasis, days=4)
    assert res_day4["paused_by_stasis"] is False
    assert res_day4["manifested_mutations"] == []
    assert res_day4["remaining_pending"][0]["days_remaining"] == 3

    # Tick 3 more days (total 7) -> manifests automatically!
    res_day7, after_7 = tick_survival_day(game_data, after_4, days=3)
    assert res_day7["paused_by_stasis"] is False
    assert len(res_day7["manifested_mutations"]) == 1
    assert res_day7["manifested_mutations"][0]["name"] == expected_name
    assert res_day7["remaining_pending"] == []
    assert after_7.active_hazards == []
    owned_names = {m.name for m in after_7.physical_mutations} | {
        m.name for m in after_7.mental_mutations
    }
    assert expected_name in owned_names


def test_life_ray_revival_and_alive_full_heal(game_data: GameData) -> None:
    dead_char = _make_character(
        current_hp=0,
        max_hp=42,
        inventory=[InventoryItem(name="Life Ray", quantity=1)],
        active_hazards=[
            {"id": "haz-p", "kind": "poisoned", "intensity": 14, "lethal_pending": True},
        ],
    )
    res_revive, revived = apply_advanced_medical_device(
        game_data,
        dead_char,
        "life_ray",
        consume_from_inventory=True,
    )
    assert res_revive["revived"] is True
    assert res_revive["new_hp"] == 21  # max_hp // 2
    assert revived.current_hp == 21
    assert revived.active_hazards == []
    assert revived.inventory == []

    # Living character gets restored to max_hp
    wounded = _make_character(current_hp=12, max_hp=42)
    res_heal, healed = apply_advanced_medical_device(game_data, wounded, "life_ray")
    assert res_heal["revived"] is False
    assert res_heal["new_hp"] == 42
    assert healed.current_hp == 42
