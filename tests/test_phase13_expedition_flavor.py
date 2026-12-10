"""Phase 13 tests: Prebuilt 1978 Gamma World expedition & survival flavor narration."""

from __future__ import annotations

import random
import re

import pytest

from app.engine import expedition_flavor as ef

_PLACEHOLDER_RE = re.compile(r"[{}]")


def _assert_clean_prose(text: str) -> None:
    assert isinstance(text, str)
    stripped = text.strip()
    assert len(stripped) >= 25, f"Narration too short: {text!r}"
    assert not _PLACEHOLDER_RE.search(stripped), f"Unformatted placeholder in: {text!r}"
    assert stripped[0].isupper(), f"Expected sentence-case start: {text!r}"


def test_template_banks_have_rich_distinct_variants() -> None:
    """Every phrase library category provides at least 4 distinct variants."""
    single_banks = [
        ef.EXPEDITION_START_TEMPLATES,
        ef.EXPEDITION_START_ROBOT_CAMEOS,
        ef.TRAVEL_ROBOT_CAMEOS,
        ef.SCAVENGE_ROBOT_CAMEOS,
        ef.SECRET_SIGN_TEMPLATES,
        ef.CAMP_SAFE_HAVEN_TEMPLATES,
        ef.CAMP_WILD_TEMPLATES,
        ef.CAMP_AMBUSH_TEMPLATES,
        ef.CAMP_HEAL_SUFFIXES,
        ef.CAMP_ROBOT_WATCH_CAMEOS,
        ef.CAMP_ROBOT_AMBUSH_CAMEOS,
        ef.RADIATION_SERUM_TEMPLATES,
        ef.ANTIDOTE_CUR_IN_TEMPLATES,
        ef.ANTIDOTE_MATCHED_SUCCESS_TEMPLATES,
        ef.ANTIDOTE_MISMATCHED_SUCCESS_TEMPLATES,
        ef.ANTIDOTE_FAILED_TEMPLATES,
        ef.REJUV_CHAMBER_TEMPLATES,
        ef.STASIS_ENTER_TEMPLATES,
        ef.STASIS_EXIT_TEMPLATES,
        ef.LIFE_RAY_REVIVE_TEMPLATES,
        ef.LIFE_RAY_HEAL_TEMPLATES,
        ef.VAULT_OBJECTIVE_TEMPLATES,
        ef.VAULT_ROBOT_CAMEOS,
    ]
    for bank in single_banks:
        assert len(bank) >= 4
        assert len(set(bank)) == len(bank)

    mapped_banks = [
        ef.WATCH_ATMOSPHERE_TEMPLATES,
        ef.TERRAIN_TRAVEL_TEMPLATES,
        ef.POI_ARRIVAL_TEMPLATES,
        ef.SCAVENGE_TEMPLATES,
        ef.ALLIANCE_ENCOUNTER_TEMPLATES,
        ef.PARLEY_OR_EVADE_TEMPLATES,
        ef.RADIATION_TEMPLATES,
        ef.MUTATION_MANIFEST_TEMPLATES,
        ef.POISON_TEMPLATES,
    ]
    for mapping in mapped_banks:
        for key, bank in mapping.items():
            assert len(bank) >= 4, f"Category {key!r} has fewer than 4 templates"
            assert len(set(bank)) == len(bank), f"Duplicate template in {key!r}"


def test_narrate_expedition_start_determinism_and_robot() -> None:
    text_a = ef.narrate_expedition_start("Vex", "Merikka Basin", rng=random.Random(101))
    text_b = ef.narrate_expedition_start("Vex", "Merikka Basin", rng=random.Random(101))
    assert text_a == text_b
    _assert_clean_prose(text_a)
    assert "Vex" in text_a
    assert "Merikka Basin" in text_a

    with_robot = ef.narrate_expedition_start(
        "Vex",
        "Merikka Basin",
        robot_name="Unit-7B",
        rng=random.Random(101),
    )
    _assert_clean_prose(with_robot)
    assert "Unit-7B" in with_robot

    variants = {
        ef.narrate_expedition_start("Vex", "Merikka Basin", rng=random.Random(seed))
        for seed in range(40)
    }
    assert len(variants) >= 4


@pytest.mark.parametrize("terrain", ef.TERRAIN_TYPES)
def test_narrate_hex_travel_all_terrains(terrain: str) -> None:
    a = ef.narrate_hex_travel("Kael", terrain, "Dawn", rng=random.Random(7))
    b = ef.narrate_hex_travel("Kael", terrain, "Dawn", rng=random.Random(7))
    assert a == b
    _assert_clean_prose(a)
    assert "Kael" in a


@pytest.mark.parametrize("watch_label", ef.WATCH_LABELS)
def test_narrate_hex_travel_all_watches_and_pois(watch_label: str) -> None:
    for poi in ef.POI_KINDS:
        text = ef.narrate_hex_travel(
            "Kael",
            "ruins",
            watch_label,
            poi_kind=poi,
            robot_name="Scout-9",
            rng=random.Random(19),
        )
        _assert_clean_prose(text)
        assert "Kael" in text
        assert "Scout-9" in text


def test_narrate_hex_travel_fallbacks_and_distinct_terrains() -> None:
    samples_by_terrain = {
        terrain: ef.narrate_hex_travel("Kael", terrain, "Midday", rng=random.Random(3))
        for terrain in ef.TERRAIN_TYPES
    }
    assert len(set(samples_by_terrain.values())) == len(ef.TERRAIN_TYPES)

    fallback = ef.narrate_hex_travel("", "unknown_biome", "witching_hour", poi_kind="mystery", rng=random.Random(2))
    _assert_clean_prose(fallback)


@pytest.mark.parametrize("outcome", ef.SCAVENGE_OUTCOMES)
def test_narrate_scavenge_all_outcomes(outcome: str) -> None:
    text_a = ef.narrate_scavenge(
        "Tala",
        "ruins",
        outcome,
        item_label="Laser Pistol",
        domars=45,
        robot_name="Med-Bot 4",
        rng=random.Random(22),
    )
    text_b = ef.narrate_scavenge(
        "Tala",
        "ruins",
        outcome,
        item_label="Laser Pistol",
        domars=45,
        robot_name="Med-Bot 4",
        rng=random.Random(22),
    )
    assert text_a == text_b
    _assert_clean_prose(text_a)
    assert "Tala" in text_a
    assert "Med-Bot 4" in text_a
    if outcome in ("relic", "supplies"):
        assert "Laser Pistol" in text_a
    if outcome == "domars":
        assert "45" in text_a


@pytest.mark.parametrize("band", ef.ALLIANCE_ATTITUDE_BANDS)
def test_narrate_alliance_encounter_all_bands(band: str) -> None:
    plain = ef.narrate_alliance_encounter(
        "Sera",
        "Seekers",
        band,
        rng=random.Random(13),
    )
    _assert_clean_prose(plain)
    assert "Sera" in plain
    assert "Seekers" in plain

    with_sign = ef.narrate_alliance_encounter(
        "Sera",
        "Seekers",
        band,
        secret_sign="Three Tapped Fingers",
        rng=random.Random(13),
    )
    _assert_clean_prose(with_sign)
    assert "Three Tapped Fingers" in with_sign
    assert with_sign == ef.narrate_alliance_encounter(
        "Sera",
        "Seekers",
        band,
        secret_sign="Three Tapped Fingers",
        rng=random.Random(13),
    )


@pytest.mark.parametrize("action", ef.PARLEY_ACTIONS)
@pytest.mark.parametrize("succeeded", [True, False])
def test_narrate_parley_or_evade_all_modes(action: str, succeeded: bool) -> None:
    text_a = ef.narrate_parley_or_evade(
        "Orin",
        action,
        "Iron Society Patrol",
        succeeded=succeeded,
        rng=random.Random(31),
    )
    text_b = ef.narrate_parley_or_evade(
        "Orin",
        action,
        "Iron Society Patrol",
        succeeded=succeeded,
        rng=random.Random(31),
    )
    assert text_a == text_b
    _assert_clean_prose(text_a)
    assert "Orin" in text_a
    assert "Iron Society Patrol" in text_a


def test_narrate_camp_rest_variants() -> None:
    wild = ef.narrate_camp_rest(
        "Juno",
        "forest",
        healed_hp=8,
        robot_name="Sentry-X",
        rng=random.Random(9),
    )
    _assert_clean_prose(wild)
    assert "Juno" in wild
    assert "8 HP" in wild
    assert "Sentry-X" in wild

    haven = ef.narrate_camp_rest(
        "Juno",
        "clear",
        healed_hp=12,
        safe_haven=True,
        rng=random.Random(9),
    )
    _assert_clean_prose(haven)
    assert "12 HP" in haven

    ambushed = ef.narrate_camp_rest(
        "Juno",
        "desert",
        healed_hp=0,
        robot_name="Sentry-X",
        ambushed=True,
        rng=random.Random(9),
    )
    _assert_clean_prose(ambushed)
    assert "Juno" in ambushed
    assert "Sentry-X" in ambushed
    assert ambushed == ef.narrate_camp_rest(
        "Juno",
        "desert",
        healed_hp=0,
        robot_name="Sentry-X",
        ambushed=True,
        rng=random.Random(9),
    )


@pytest.mark.parametrize("outcome", ef.RADIATION_OUTCOMES)
def test_narrate_radiation_event_all_outcomes(outcome: str) -> None:
    text_a = ef.narrate_radiation_event(
        "Ryn",
        intensity=14,
        outcome=outcome,
        damage=18,
        mutation_name="Chameleon Powers",
        is_defect=(outcome == "defect"),
        rng=random.Random(42),
    )
    text_b = ef.narrate_radiation_event(
        "Ryn",
        intensity=14,
        outcome=outcome,
        damage=18,
        mutation_name="Chameleon Powers",
        is_defect=(outcome == "defect"),
        rng=random.Random(42),
    )
    assert text_a == text_b
    _assert_clean_prose(text_a)
    assert "Ryn" in text_a
    assert "14" in text_a
    if outcome == "damage":
        assert "18" in text_a
    if outcome in ("mutation", "defect"):
        assert "Chameleon Powers" in text_a

    serum = ef.narrate_radiation_event(
        "Ryn",
        intensity=16,
        outcome="immune",
        blocked_by_serum=True,
        rng=random.Random(42),
    )
    _assert_clean_prose(serum)
    assert "Anti-Radiation Serum" in serum
    assert "16" in serum

    defect_flag = ef.narrate_radiation_event(
        "Ryn",
        intensity=15,
        outcome="mutation",
        mutation_name="Atrophied Part",
        is_defect=True,
        rng=random.Random(42),
    )
    _assert_clean_prose(defect_flag)
    assert "Atrophied Part" in defect_flag


@pytest.mark.parametrize("category", ["physical", "mental", "plant"])
@pytest.mark.parametrize("is_defect", [False, True])
def test_narrate_mutation_manifest(category: str, is_defect: bool) -> None:
    text_a = ef.narrate_mutation_manifest(
        "Mako",
        "Telekinesis",
        category,
        is_defect=is_defect,
        rng=random.Random(55),
    )
    text_b = ef.narrate_mutation_manifest(
        "Mako",
        "Telekinesis",
        category,
        is_defect=is_defect,
        rng=random.Random(55),
    )
    assert text_a == text_b
    _assert_clean_prose(text_a)
    assert "Mako" in text_a
    assert "Telekinesis" in text_a


@pytest.mark.parametrize("outcome", ef.POISON_OUTCOMES)
def test_narrate_poison_event_all_outcomes(outcome: str) -> None:
    text_a = ef.narrate_poison_event(
        "Dax",
        intensity=11,
        outcome=outcome,
        damage=9,
        source="Yexil stinger venom",
        rng=random.Random(66),
    )
    text_b = ef.narrate_poison_event(
        "Dax",
        intensity=11,
        outcome=outcome,
        damage=9,
        source="Yexil stinger venom",
        rng=random.Random(66),
    )
    assert text_a == text_b
    _assert_clean_prose(text_a)
    assert "Dax" in text_a
    assert "11" in text_a
    assert "Yexil stinger venom" in text_a
    if outcome == "damage":
        assert "9" in text_a
    if outcome == "death_window":
        assert "two" in text_a.lower()


def test_narrate_antidote_treatment_all_paths() -> None:
    cur_in = ef.narrate_antidote_treatment(
        "Dax",
        succeeded=True,
        used_cur_in=True,
        rng=random.Random(77),
    )
    _assert_clean_prose(cur_in)
    assert "Cur-In" in cur_in

    matched = ef.narrate_antidote_treatment(
        "Dax",
        succeeded=True,
        converted_damage=7,
        matched=True,
        rng=random.Random(77),
    )
    _assert_clean_prose(matched)
    assert "7" in matched

    mismatched = ef.narrate_antidote_treatment(
        "Dax",
        succeeded=True,
        converted_damage=10,
        matched=False,
        rng=random.Random(77),
    )
    _assert_clean_prose(mismatched)
    assert "10" in mismatched

    failed = ef.narrate_antidote_treatment(
        "Dax",
        succeeded=False,
        matched=False,
        rng=random.Random(77),
    )
    _assert_clean_prose(failed)
    assert failed == ef.narrate_antidote_treatment(
        "Dax",
        succeeded=False,
        matched=False,
        rng=random.Random(77),
    )


def test_narrate_advanced_medical_all_modes() -> None:
    rejuv = ef.narrate_advanced_medical(
        "Lira",
        "rejuv_chamber",
        healed_hp=24,
        cured_count=2,
        rng=random.Random(88),
    )
    _assert_clean_prose(rejuv)
    assert "Lira" in rejuv
    assert "24 HP restored" in rejuv
    assert "2 afflictions purged" in rejuv

    stasis_in = ef.narrate_advanced_medical(
        "Lira",
        "stasis_chamber",
        entering_stasis=True,
        rng=random.Random(88),
    )
    stasis_out = ef.narrate_advanced_medical(
        "Lira",
        "stasis_chamber",
        entering_stasis=False,
        rng=random.Random(88),
    )
    _assert_clean_prose(stasis_in)
    _assert_clean_prose(stasis_out)
    assert stasis_in != stasis_out

    life_revive = ef.narrate_advanced_medical(
        "Lira",
        "life_ray",
        healed_hp=15,
        cured_count=1,
        revived=True,
        rng=random.Random(88),
    )
    life_heal = ef.narrate_advanced_medical(
        "Lira",
        "life_ray",
        healed_hp=15,
        revived=False,
        rng=random.Random(88),
    )
    _assert_clean_prose(life_revive)
    _assert_clean_prose(life_heal)
    assert life_revive != life_heal
    assert "1 affliction purged" in life_revive


def test_narrate_vault_objective_determinism_and_robot() -> None:
    plain_a = ef.narrate_vault_objective("Vex", "Red Mesa Sector", rng=random.Random(99))
    plain_b = ef.narrate_vault_objective("Vex", "Red Mesa Sector", rng=random.Random(99))
    assert plain_a == plain_b
    _assert_clean_prose(plain_a)
    assert "Vex" in plain_a
    assert "Red Mesa Sector" in plain_a

    with_robot = ef.narrate_vault_objective(
        "Vex",
        "Red Mesa Sector",
        robot_name="Archivist-3",
        rng=random.Random(99),
    )
    _assert_clean_prose(with_robot)
    assert "Archivist-3" in with_robot

    variants = {
        ef.narrate_vault_objective("Vex", "Red Mesa Sector", rng=random.Random(seed))
        for seed in range(40)
    }
    assert len(variants) >= 4


def test_every_template_formats_cleanly_without_placeholders() -> None:
    """Exercise every template variant across all 12 narrators to rule out formatting bugs."""
    for seed in range(60):
        rng = random.Random(seed)
        _assert_clean_prose(ef.narrate_expedition_start("Vex", "Sector Alpha", "Bot-1", rng=rng))
        for terrain in ef.TERRAIN_TYPES:
            watch = ef.WATCH_LABELS[seed % len(ef.WATCH_LABELS)]
            poi = ef.POI_KINDS[seed % len(ef.POI_KINDS)]
            _assert_clean_prose(
                ef.narrate_hex_travel("Vex", terrain, watch, poi_kind=poi, robot_name="Bot-1", rng=rng)
            )
            _assert_clean_prose(
                ef.narrate_camp_rest(
                    "Vex",
                    terrain,
                    healed_hp=seed % 10,
                    robot_name="Bot-1" if seed % 2 == 0 else None,
                    safe_haven=(seed % 3 == 0),
                    ambushed=(seed % 3 == 1),
                    rng=rng,
                )
            )
        for outcome in ef.SCAVENGE_OUTCOMES:
            _assert_clean_prose(
                ef.narrate_scavenge(
                    "Vex",
                    ef.TERRAIN_TYPES[seed % len(ef.TERRAIN_TYPES)],
                    outcome,
                    item_label="Vibro-Dagger",
                    domars=25,
                    robot_name="Bot-1",
                    rng=rng,
                )
            )
        for band in ef.ALLIANCE_ATTITUDE_BANDS:
            _assert_clean_prose(
                ef.narrate_alliance_encounter("Vex", "Knights of Genetic Purity", band, "Clenched Fist", rng=rng)
            )
        for action in ef.PARLEY_ACTIONS:
            for ok in (True, False):
                _assert_clean_prose(ef.narrate_parley_or_evade("Vex", action, "Badder Band", ok, rng=rng))
        for rad_outcome in ef.RADIATION_OUTCOMES:
            _assert_clean_prose(
                ef.narrate_radiation_event(
                    "Vex",
                    intensity=12,
                    outcome=rad_outcome,
                    damage=14,
                    mutation_name="Carapace",
                    is_defect=(rad_outcome == "defect"),
                    blocked_by_serum=(seed % 5 == 0 and rad_outcome == "immune"),
                    rng=rng,
                )
            )
        for cat in ("physical", "mental"):
            for defect in (False, True):
                _assert_clean_prose(
                    ef.narrate_mutation_manifest("Vex", "Force Field Generation", cat, is_defect=defect, rng=rng)
                )
        for poison_outcome in ef.POISON_OUTCOMES:
            _assert_clean_prose(
                ef.narrate_poison_event("Vex", 9, poison_outcome, damage=11, source="Hopper toxin", rng=rng)
            )
        _assert_clean_prose(ef.narrate_antidote_treatment("Vex", True, 6, matched=True, used_cur_in=False, rng=rng))
        _assert_clean_prose(ef.narrate_antidote_treatment("Vex", True, 6, matched=False, used_cur_in=False, rng=rng))
        _assert_clean_prose(ef.narrate_antidote_treatment("Vex", False, 0, matched=False, used_cur_in=False, rng=rng))
        _assert_clean_prose(ef.narrate_antidote_treatment("Vex", True, 0, matched=True, used_cur_in=True, rng=rng))
        _assert_clean_prose(ef.narrate_advanced_medical("Vex", "rejuv_chamber", 20, 2, rng=rng))
        _assert_clean_prose(ef.narrate_advanced_medical("Vex", "stasis_chamber", entering_stasis=True, rng=rng))
        _assert_clean_prose(ef.narrate_advanced_medical("Vex", "stasis_chamber", entering_stasis=False, rng=rng))
        _assert_clean_prose(ef.narrate_advanced_medical("Vex", "life_ray", 10, 1, revived=True, rng=rng))
        _assert_clean_prose(ef.narrate_advanced_medical("Vex", "life_ray", 10, 0, revived=False, rng=rng))
        _assert_clean_prose(ef.narrate_vault_objective("Vex", "Sector Alpha", "Bot-1", rng=rng))

