"""Tests for v2.0 continuity fixes, 1E rules fidelity, and MCP character finalization."""

from __future__ import annotations

import random
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.engine.characters import (
    Attributes,
    CharacterSheet,
    CharacterType,
    EquippedWeapon,
    FinalizeCharacterRequest,
    GenerateCharacterRequest,
    MutationCategory,
    MutationEntry,
    MutationSelectionMethod,
    compute_derived_modifiers,
    finalize_character,
    generate_character,
)
from app.engine.combat import (
    parse_creature_combat_profile,
    resolve_monster_turn,
    resolve_player_mental_attack,
    resolve_player_weapon_attack,
    start_combat,
)
from app.engine.creatures import get_creature
from app.engine.data_store import load_game_data
from app.engine.equipment import get_outfitter_catalog, heal_character
from app.server.app import create_app
from app.server.config import Settings
from app.server.mcp_server import create_mcp_server

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def game_data():
    return load_game_data(REPO_ROOT / "data")


@pytest.fixture()
def client(tmp_path: Path):
    settings = Settings(
        data_dir=REPO_ROOT / "data",
        web_dir=REPO_ROOT / "web",
        images_dir=REPO_ROOT / "assets" / "images",
        characters_dir=tmp_path / "characters",
        legacy_characters_dir=tmp_path / "legacy_empty",
    )
    app = create_app(settings=settings)
    with TestClient(app) as tc:
        yield tc


def _make_sheet(
    game_data,
    *,
    name: str = "Test Explorer",
    ms: int = 16,
    dx: int = 12,
    cn: int = 10,
    ps: int = 12,
    hp: int = 40,
    ac: int = 10,
    physical_mutations: list[MutationEntry] | None = None,
    mental_mutations: list[MutationEntry] | None = None,
) -> CharacterSheet:
    attrs = Attributes(
        mental_strength=ms,
        intelligence=12,
        dexterity=dx,
        charisma=10,
        constitution=cn,
        physical_strength=ps,
    )
    mods = compute_derived_modifiers(attrs, CharacterType.HUMANOID, game_data.attributes)
    return CharacterSheet(
        name=name,
        character_type=CharacterType.HUMANOID,
        attributes=attrs,
        modifiers=mods,
        max_hp=hp,
        current_hp=hp,
        armor_class=ac,
        physical_mutations=physical_mutations or [],
        mental_mutations=mental_mutations or [],
    )


def test_start_combat_preserves_rolled_encounter_handoff(game_data, client: TestClient):
    individuals = [
        {"index": 1, "hp": 17, "rolls": [5, 6, 6]},
        {"index": 2, "hp": 11, "rolls": [4, 4, 3]},
        {"index": 3, "hp": 9, "rolls": [3, 3, 3]},
    ]
    snap = start_combat(
        game_data,
        "badder",
        encounter_individuals=individuals,
        rng=random.Random(1),
    )
    assert snap["encounter"]["preserved_handoff"] is True
    assert snap["total_initial_count"] == 3
    assert [m["max_hp"] for m in snap["monsters"]] == [17, 11, 9]

    resp = client.post(
        "/api/combat/start",
        json={
            "creature_slug": "badder",
            "encounter_individuals": individuals,
            "seed": 1,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["encounter"]["preserved_handoff"] is True
    assert [m["max_hp"] for m in body["monsters"]] == [17, 11, 9]


def test_mental_powers_1e_fidelity(game_data):
    psion = _make_sheet(game_data, ms=18)

    # Mental Blast deals 3d6 and enforces every-other-melee-turn cooldown
    mb1 = resolve_player_mental_attack(
        game_data,
        psion,
        "Mental Blast",
        target_ms=3,
        target_hp=40,
        melee_round=1,
        last_mental_blast_round=None,
        rng=random.Random(5),
    )
    assert mb1["hit"] is True
    assert mb1["is_damaging"] is True
    assert len(mb1["damage_rolls"]) == 3
    assert 3 <= mb1["damage"] <= 18
    assert mb1["cooldown_turns"] == 1

    mb_cd = resolve_player_mental_attack(
        game_data,
        psion,
        "Mental Blast",
        target_ms=3,
        target_hp=40,
        melee_round=2,
        last_mental_blast_round=1,
        rng=random.Random(5),
    )
    assert mb_cd["can_attack"] is False
    assert mb_cd["on_cooldown"] is True
    assert mb_cd["damage"] == 0

    mb_ready = resolve_player_mental_attack(
        game_data,
        psion,
        "Mental Blast",
        target_ms=3,
        target_hp=40,
        melee_round=3,
        last_mental_blast_round=1,
        rng=random.Random(5),
    )
    assert mb_ready["can_attack"] is True
    assert mb_ready["hit"] is True
    assert len(mb_ready["damage_rolls"]) == 3

    # Force Field Generation is purely defensive and never damages the target
    ff = resolve_player_mental_attack(
        game_data, psion, "Force Field Generation", target_ms=3, target_hp=40, rng=random.Random(2)
    )
    assert ff["is_damaging"] is False
    assert ff["damage"] == 0
    assert ff["new_target_hp"] == 40
    assert 5 <= ff["force_field_hp"] <= 30

    # Death Field Generation drains target to 1 HP and rolls 1d20 incapacitation
    df = resolve_player_mental_attack(
        game_data, psion, "Death Field Generation", target_ms=3, target_hp=37, rng=random.Random(2)
    )
    assert df["hit"] is True
    assert df["damage"] == 36
    assert df["new_target_hp"] == 1
    assert 1 <= df["caster_incapacitated_turns"] <= 20

    # Life Leech drains 6 HP
    ll = resolve_player_mental_attack(
        game_data, psion, "Life Leech", target_ms=3, target_hp=30, rng=random.Random(2)
    )
    assert ll["hit"] is True
    assert ll["damage"] == 6
    assert ll["leeched_hp"] == 6

    # Defects cannot be used as attacks
    defect = resolve_player_mental_attack(
        game_data, psion, "Multiple Damage", target_ms=3, target_hp=30, rng=random.Random(2)
    )
    assert defect["can_attack"] is False
    assert defect["damage"] == 0


def test_creature_thinker_ms_and_paralytic_venom(game_data):
    thinker = get_creature(game_data, "android-thinker")
    assert thinker is not None
    p_thinker = parse_creature_combat_profile(thinker)
    assert p_thinker["mental_strength"] == 18

    soul_besh = get_creature(game_data, "soul-besh")
    zarn = get_creature(game_data, "zarn")
    assert soul_besh is not None and zarn is not None
    p_sb = parse_creature_combat_profile(soul_besh)
    p_zarn = parse_creature_combat_profile(zarn)
    assert p_sb["poison_intensity"] == 18
    assert p_sb["poison_paralytic"] is True
    assert p_zarn["poison_intensity"] == 16
    assert p_zarn["poison_paralytic"] is True

    # Even with low CN (3) against Intensity 18 paralytic venom, Soul Besh paralyzes instead of instant death
    saw_paralysis = False
    for seed in range(40):
        turn = resolve_monster_turn(
            game_data,
            creature=soul_besh,
            living_monsters=[{"index": 1, "label": "Soul Besh", "alive": True}],
            total_initial_count=1,
            character_ac=10,
            character_cn=3,
            character_hp=50,
            rng=random.Random(seed),
        )
        assert turn["hazard_death"] is False
        if turn["character_paralyzed"]:
            saw_paralysis = True
            assert turn["character_defeated"] is False
            break
    assert saw_paralysis, "Expected Soul Besh paralytic venom to paralyze without lethal hazard_death"


def test_total_carapace_initial_ac_and_half_damage(game_data):
    # Method 2 finalization with Total Carapace immediately sets initial AC to 4
    gen = generate_character(
        GenerateCharacterRequest(
            name="Shellback",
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
    phys_pool = [m.name for m in gen.selectable_physical if m.name != "Total Carapace"]
    ment_pool = [m.name for m in gen.selectable_mental]
    p_idx = 0
    m_idx = 0
    assigned_carapace = False
    for slot in gen.intermediate.mutation_slots:
        if not slot.is_choice_required:
            continue
        if slot.category == MutationCategory.PHYSICAL:
            if not assigned_carapace:
                selections[slot.slot_id] = "Total Carapace"
                assigned_carapace = True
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
    assert sheet.armor_class == 4

    # In combat, Total Carapace halves physical monster hit damage
    badder = get_creature(game_data, "badder")
    assert badder is not None
    found_hit = False
    for seed in range(50):
        base_turn = resolve_monster_turn(
            game_data,
            creature=badder,
            living_monsters=[{"index": 1, "label": "Badder #1", "alive": True}],
            total_initial_count=1,
            character_ac=4,
            character_cn=10,
            character_hp=50,
            has_total_carapace_defense=False,
            rng=random.Random(seed),
        )
        carapace_turn = resolve_monster_turn(
            game_data,
            creature=badder,
            living_monsters=[{"index": 1, "label": "Badder #1", "alive": True}],
            total_initial_count=1,
            character_ac=4,
            character_cn=10,
            character_hp=50,
            has_total_carapace_defense=True,
            rng=random.Random(seed),
        )
        if base_turn["attacks"][0]["hit"]:
            found_hit = True
            raw_dmg = base_turn["attacks"][0]["damage"]
            halved_dmg = carapace_turn["attacks"][0]["damage"]
            assert halved_dmg == max(1, raw_dmg // 2)
            assert carapace_turn["attacks"][0]["carapace_halved"] is True
            assert "Total Carapace" in carapace_turn["attacks"][0]["log_line"]
            break
    assert found_hit


def test_equipment_needler_clips_black_ray_and_stim_dose(game_data):
    catalog = get_outfitter_catalog(game_data)
    weapons_by_id = {w["id"]: w for w in catalog["artifact_weapons"]}

    # Needler: 3 clips of 10 darts = 30 shots
    assert weapons_by_id["needler"]["max_shots"] == 30
    assert weapons_by_id["needler"]["shots_remaining"] == 30

    # Slug Thrower: 5 clips (15-50 per clip) -> 75 minimum shots
    assert weapons_by_id["slug-thrower"]["max_shots"] == 75

    # Black Ray Gun instant death defeats target on hit
    shooter = _make_sheet(game_data, dx=18)
    black_ray = EquippedWeapon(
        id="black-ray-gun",
        name="Black Ray Gun",
        weapon_class=15,
        damage_dice="Instant death to unshielded living targets",
        is_ranged=True,
        is_powered=True,
        shots_remaining=4,
        max_shots=4,
    )
    saw_kill = False
    for seed in range(30):
        res = resolve_player_weapon_attack(
            game_data,
            shooter,
            black_ray,
            target_ac=10,
            target_hp=75,
            rng=random.Random(seed),
        )
        if res["hit"]:
            saw_kill = True
            assert res["instant_kill"] is True
            assert res["new_target_hp"] == 0
            assert res["target_defeated"] is True
            break
    assert saw_kill

    # Stim Dose boosts PS (+3) and DX (+1) during combat without restoring HP
    fighter = _make_sheet(game_data, dx=15, ps=15, hp=40)
    stim_info = heal_character(fighter, "stim_dose")
    assert stim_info["healed"] == 0
    assert stim_info["ps_bonus"] == 3
    assert stim_info["dx_bonus"] == 1

    sword = EquippedWeapon(
        id="long-sword",
        name="Long Sword",
        weapon_class=3,
        damage_dice="1d8",
        is_ranged=False,
        is_powered=False,
        fatigue_key="Sword, Long or Short",
    )
    normal_atk = resolve_player_weapon_attack(
        game_data, fighter, sword, target_ac=10, target_hp=50, rng=random.Random(4)
    )
    boosted_atk = resolve_player_weapon_attack(
        game_data,
        fighter,
        sword,
        target_ac=10,
        target_hp=50,
        ps_bonus=3,
        dx_bonus=1,
        rng=random.Random(4),
    )
    assert normal_atk["ps_damage_mod"] == 0
    assert boosted_atk["ps_damage_mod"] == 3  # PS 15 + 3 = 18 -> +3 melee damage
    assert boosted_atk["dx_modifier"] == normal_atk["dx_modifier"] + 1  # DX 15 (0) -> 16 (+1)


def test_ac_bounds_and_mcp_finalize_tool(tmp_path: Path, client: TestClient, game_data):
    # Character PUT rejects invalid AC outside 1..10
    sheet = _make_sheet(game_data, name="Bounds Check")
    created = client.post("/api/characters", json={"character": sheet.model_dump(mode="json")})
    assert created.status_code == 201
    char_id = created.json()["id"]

    bad_ac = client.put(f"/api/characters/{char_id}", json={"armor_class": 0})
    assert bad_ac.status_code == 422

    # Monster turn gracefully clamps extreme manual AC without 422
    turn = client.post(
        "/api/combat/monster-turn",
        json={
            "creature_slug": "badder",
            "living_monsters": [{"index": 1, "label": "Badder #1", "alive": True}],
            "total_initial_count": 1,
            "character_ac": 12,
            "character_cn": 10,
            "character_hp": 30,
            "seed": 1,
        },
    )
    assert turn.status_code == 200
    assert turn.json()["attacks"][0]["target_ac"] == 10

    # MCP server exposes app_finalize_character
    settings = Settings(
        data_dir=REPO_ROOT / "data",
        web_dir=REPO_ROOT / "web",
        images_dir=REPO_ROOT / "assets" / "images",
        characters_dir=tmp_path / "mcp_chars",
        legacy_characters_dir=tmp_path / "mcp_legacy",
    )
    mcp = create_mcp_server(settings=settings)
    tool_names = {t.name for t in mcp._tool_manager.list_tools()}
    assert "app_finalize_character" in tool_names
