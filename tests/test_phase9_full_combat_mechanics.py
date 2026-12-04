"""Comprehensive tests for Phase 9 Full 1978 Gamma World Combat Mechanics.

Covers:
- Force Field Generation 1/encounter lock, 5d6 barrier, absorption & overflow
- Active physical powers (Heat Generation, Electrical Generation, Chameleon Powers,
  Density Control, Gas Generation - Musk, Sonic Attack Ability AoE)
- Advanced mental powers (Absorption, Total Healing, Life Leech + temp HP buffer,
  Death Field + incapacitated turn loop, Cryokinesis escalating streak, Will Force,
  Mental Control over Physical State, Anti-reflection backfire, Light Wave Manipulation,
  Molecular Disruption, Illusion Generation)
- Passive modifiers & defects (Taller, Heightened Strength, Intuition, Regeneration,
  Hemophilia, Double Physical Pain + Pain Reducer override, Physical Reflection,
  Mental Reflection, No Resistance to Poison, Initiative bonus)
- Monster stunned_turns skip & tear_gas_turns penalty/decrement
- Artifact weapon riders (Stun Ray, Slug Thrower, Needler, Fusion Rifle)
- Combat inventory (Mutation Bomb AoE, Tear Gas Grenade AoE, Accelera Dose, Cur-In Dose,
  Pain Reducer, Mind Booster, Anti-Radiation Serum, Energy Cloak, Portent, and exclusion
  of non-combat items: Saxophone, Soap, Battery, Hover Car)
- Powered Battle Armor built-in Hydraulic Punch injection
- FastAPI REST routes & MCP server app_combat_action integration
"""

from __future__ import annotations

import random
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.engine.characters import (
    Attributes,
    CharacterSheet,
    CharacterType,
    EquippedArmor,
    EquippedWeapon,
    InventoryItem,
    MutationCategory,
    MutationEntry,
    compute_derived_modifiers,
)
from app.engine.combat import (
    get_usable_combat_inventory,
    resolve_incapacitated_turn,
    resolve_inventory_item_use,
    resolve_monster_turn,
    resolve_player_mental_attack,
    resolve_player_physical_power,
    resolve_player_weapon_attack,
    start_combat,
)
from app.engine.data_store import load_game_data
from app.server.app import create_app
from app.server.config import APP_ROOT, REPO_ROOT, Settings
from app.server.mcp_server import create_mcp_server


@pytest.fixture(scope="module")
def game_data():
    return load_game_data(REPO_ROOT / "data")


@pytest.fixture()
def isolated_settings(tmp_path: Path) -> Settings:
    return Settings(
        app_root=APP_ROOT,
        repo_root=REPO_ROOT,
        data_dir=REPO_ROOT / "data",
        web_dir=REPO_ROOT / "web",
        characters_dir=tmp_path / "characters",
        legacy_characters_dir=tmp_path / "legacy_empty",
        images_dir=REPO_ROOT / "assets" / "images",
    )


@pytest.fixture()
def client(isolated_settings: Settings):
    app = create_app(isolated_settings)
    with TestClient(app) as tc:
        yield tc


def _make_char(
    game_data,
    *,
    name: str = "Kael",
    ms: int = 16,
    dx: int = 16,
    cn: int = 12,
    ps: int = 15,
    max_hp: int = 40,
    current_hp: int = 40,
    armor_class: int = 8,
    physical_mutations: list[str] | None = None,
    mental_mutations: list[str] | None = None,
    equipped_weapons: list[EquippedWeapon] | None = None,
    equipped_armor: EquippedArmor | None = None,
    inventory: list[InventoryItem] | None = None,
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
    phys = [
        MutationEntry(name=m, category=MutationCategory.PHYSICAL)
        for m in (physical_mutations or [])
    ]
    ment = [
        MutationEntry(name=m, category=MutationCategory.MENTAL)
        for m in (mental_mutations or [])
    ]
    return CharacterSheet(
        name=name,
        character_type=CharacterType.HUMANOID,
        attributes=attrs,
        modifiers=mods,
        max_hp=max_hp,
        current_hp=current_hp,
        armor_class=armor_class,
        physical_mutations=phys,
        mental_mutations=ment,
        equipped_weapons=equipped_weapons or [],
        equipped_armor=equipped_armor,
        inventory=inventory or [],
    )


def _mock_creature(
    *,
    slug: str = "test-beast",
    name: str = "Test Beast",
    hd: int = 10,
    ac: int = 8,
    ms: int = 10,
    attacks: list[dict] | None = None,
) -> dict:
    return {
        "name": name,
        "slug": slug,
        "stats": {"armor_class": str(ac), "hit_dice": str(hd)},
        "combat_profile": {
            "armor_class": ac,
            "hit_dice": hd,
            "mental_strength": ms,
            "attack_mode": "all",
            "attacks": attacks
            or [
                {
                    "name": "Claws",
                    "count": 1,
                    "damage_dice": "2d6",
                    "attack_type": "melee",
                    "flavor_kind": "claw",
                }
            ],
            "immunities": [],
            "resistances": [],
            "special_tactics": "Test beast attacks.",
        },
    }


# --- 1. Force Field Generation 1/encounter lock & Barrier Absorption ---


def test_force_field_once_per_encounter_and_barrier_overflow(game_data):
    psion = _make_char(
        game_data,
        ms=16,
        mental_mutations=["Force Field Generation"],
    )

    first = resolve_player_mental_attack(
        game_data,
        psion,
        "Force Field Generation",
        target_ms=10,
        target_hp=30,
        used_powers=[],
        rng=random.Random(10),
    )
    assert first["hit"] is True
    assert 5 <= first["force_field_hp_gained"] <= 30
    assert first["force_field_hp"] == first["force_field_hp_gained"]
    assert first["power_marked_used"] is True
    assert first["blocked_reason"] is None

    # Second use in same encounter is blocked
    second = resolve_player_mental_attack(
        game_data,
        psion,
        "Force Field Generation",
        target_ms=10,
        target_hp=30,
        used_powers=["Force Field Generation"],
        rng=random.Random(10),
    )
    assert second["hit"] is False
    assert second["blocked_reason"] is not None
    assert second["force_field_hp_gained"] == 0

    # Strict absorption order: Force Field -> Absorption -> Leeched HP -> Explorer HP
    brute = _mock_creature(
        attacks=[
            {
                "name": "Heavy Smash",
                "count": 1,
                "damage_dice": "20 HP",
                "attack_type": "melee",
                "flavor_kind": "slam",
            }
        ]
    )
    hit_turn = None
    for seed in range(40):
        res = resolve_monster_turn(
            game_data,
            creature=brute,
            living_monsters=[{"index": 1, "label": "Test Beast", "current_hp": 30, "alive": True}],
            total_initial_count=1,
            character_ac=10,
            character_cn=12,
            character_hp=40,
            force_field_hp=6,
            absorption_hp=5,
            leeched_hp=4,
            rng=random.Random(seed),
        )
        if res["attacks"][0]["hit"]:
            hit_turn = res
            break
    assert hit_turn is not None
    assert hit_turn["force_field_absorbed"] == 6
    assert hit_turn["remaining_force_field_hp"] == 0
    assert hit_turn["absorption_absorbed"] == 5
    assert hit_turn["remaining_absorption_hp"] == 0
    assert hit_turn["leeched_absorbed"] == 4
    assert hit_turn["remaining_leeched_hp"] == 0
    # 20 - (6 + 5 + 4) = 5 overflow damage to explorer HP
    assert hit_turn["total_damage"] == 5
    assert hit_turn["new_character_hp"] == 35
    assert len(hit_turn["condition_events"]) >= 2


# --- 2. Active Physical Powers ---


def test_active_physical_powers_attacks_buffs_and_rejections(game_data):
    mutant = _make_char(
        game_data,
        dx=18,
        physical_mutations=[
            "Heat Generation",
            "Electrical Generation",
            "Chameleon Powers",
            "Density Control",
            "Gas Generation - Musk",
            "Sonic Attack Ability",
            "Quills/Spines",
            "Heightened Balance",
            "Hemophilia",
        ],
    )

    # Heat Generation (4d6) hits across seeds
    heat_hit = None
    for seed in range(30):
        res = resolve_player_physical_power(
            game_data,
            mutant,
            "Heat Generation",
            target_ac=10,
            target_hp=40,
            rng=random.Random(seed),
        )
        if res["hit"]:
            heat_hit = res
            break
    assert heat_hit is not None
    assert 4 <= heat_hit["damage"] <= 24
    assert heat_hit["target_new_hp"] == 40 - heat_hit["damage"]
    assert heat_hit["flavor_line"]

    # Electrical Generation (3d6)
    elec_hit = None
    for seed in range(30):
        res = resolve_player_physical_power(
            game_data,
            mutant,
            "Electrical Generation",
            target_ac=10,
            target_hp=40,
            rng=random.Random(seed),
        )
        if res["hit"]:
            elec_hit = res
            break
    assert elec_hit is not None
    assert 3 <= elec_hit["damage"] <= 18

    # Chameleon Powers (active_buff -> evasion)
    cham = resolve_player_physical_power(
        game_data, mutant, "Chameleon Powers", rng=random.Random(1)
    )
    assert cham["hit"] is True
    assert cham["kind"] == "active_buff"
    assert cham["evasion_turns_gained"] == 3
    assert cham["evasion_penalty"] == 2
    assert cham["ac_buff_bonus"] == 0

    # Density Control (active_buff -> AC buff)
    dens = resolve_player_physical_power(
        game_data, mutant, "Density Control", rng=random.Random(1)
    )
    assert dens["hit"] is True
    assert dens["ac_buff_bonus"] == 2
    assert dens["ac_buff_turns"] == 3

    # Gas Generation - Musk (auto-hit stun + tear gas)
    musk = resolve_player_physical_power(
        game_data, mutant, "Gas Generation - Musk", target_hp=25, rng=random.Random(1)
    )
    assert musk["hit"] is True
    assert musk["target_stunned_turns"] == 1
    assert musk["target_tear_gas_turns"] == 2

    # Sonic Attack Ability AoE hits all living monsters
    sonic = resolve_player_physical_power(
        game_data,
        mutant,
        "Sonic Attack Ability",
        living_monsters=[
            {"index": 1, "current_hp": 20, "alive": True},
            {"index": 2, "current_hp": 20, "alive": True},
        ],
        rng=random.Random(4),
    )
    assert sonic["hit"] is True
    assert len(sonic["affected_monsters"]) == 2
    assert all(m["damage"] >= 3 for m in sonic["affected_monsters"])

    # Reject non_combat and defect physical mutations
    non_c = resolve_player_physical_power(game_data, mutant, "Heightened Balance")
    assert non_c["hit"] is False
    assert non_c["blocked_reason"] is not None

    defect = resolve_player_physical_power(game_data, mutant, "Hemophilia")
    assert defect["hit"] is False
    assert defect["blocked_reason"] is not None

    # Uses per encounter lock on Quills/Spines (3/encounter)
    quills_blocked = resolve_player_physical_power(
        game_data,
        mutant,
        "Quills/Spines",
        used_powers=["Quills/Spines", "Quills/Spines", "Quills/Spines"],
    )
    assert quills_blocked["hit"] is False
    assert quills_blocked["blocked_reason"] is not None


# --- 3. Advanced Mental Powers ---


def test_advanced_mental_powers_full_mechanics(game_data):
    psion = _make_char(
        game_data,
        ms=18,
        dx=15,
        ps=15,
        current_hp=22,
        max_hp=45,
        mental_mutations=[
            "Absorption",
            "Total Healing",
            "Life Leech",
            "Death Field Generation",
            "Cryokinesis",
            "Will Force",
            "Mental Control over Physical State",
            "Light Wave Manipulation",
            "Molecular Disruption",
            "Illusion Generation",
        ],
    )

    # Absorption -> buffer equal to current_hp
    abs_res = resolve_player_mental_attack(
        game_data, psion, "Absorption", target_ms=10, target_hp=30, character_hp=22, rng=random.Random(1)
    )
    assert abs_res["hit"] is True
    assert abs_res["absorption_hp_gained"] == 22
    assert abs_res["power_marked_used"] is True

    # Total Healing -> restores full max_hp
    heal_res = resolve_player_mental_attack(
        game_data,
        psion,
        "Total Healing",
        target_ms=10,
        target_hp=30,
        character_hp=18,
        character_max_hp=45,
        rng=random.Random(2),
    )
    assert heal_res["hit"] is True
    assert heal_res["new_character_hp"] == 45
    assert heal_res["healed_hp"] == 27
    assert heal_res["power_marked_used"] is True

    # Life Leech drains 6 HP from every living monster and grants sum as leeched_hp_gained
    leech_res = resolve_player_mental_attack(
        game_data,
        psion,
        "Life Leech",
        target_ms=3,
        target_hp=20,
        living_monsters=[
            {"index": 1, "current_hp": 15, "alive": True},
            {"index": 2, "current_hp": 10, "alive": True},
        ],
        rng=random.Random(3),
    )
    assert leech_res["hit"] is True
    assert len(leech_res["affected_monsters"]) == 2
    assert leech_res["leeched_hp_gained"] == 12
    assert leech_res["affected_monsters"][0]["new_hp"] == 9
    assert leech_res["affected_monsters"][1]["new_hp"] == 4

    # Death Field Generation drains all living monsters to 1 HP + rolls 1d20 incapacitation
    df_res = resolve_player_mental_attack(
        game_data,
        psion,
        "Death Field Generation",
        target_ms=3,
        target_hp=30,
        living_monsters=[
            {"index": 1, "current_hp": 30, "alive": True},
            {"index": 2, "current_hp": 18, "alive": True},
        ],
        rng=random.Random(5),
    )
    assert df_res["hit"] is True
    assert df_res["power_marked_used"] is True
    assert 1 <= df_res["caster_incapacitated_turns"] <= 20
    assert [m["new_hp"] for m in df_res["affected_monsters"]] == [1, 1]

    # Incapacitated turn loop decrements to recovery
    t1 = resolve_incapacitated_turn(character_name="Kael", turns_remaining=2, melee_round=2, rng=random.Random(1))
    assert t1["turns_remaining"] == 1
    assert t1["recovered"] is False
    t2 = resolve_incapacitated_turn(character_name="Kael", turns_remaining=1, melee_round=3, rng=random.Random(2))
    assert t2["turns_remaining"] == 0
    assert t2["recovered"] is True

    # Cryokinesis escalating streak (1d6 -> 2d6 -> 3d6)
    c1 = resolve_player_mental_attack(
        game_data, psion, "Cryokinesis", target_ms=3, target_hp=50, concentration_streak=1, rng=random.Random(7)
    )
    assert c1["hit"] is True
    assert len(c1["damage_rolls"]) == 1
    assert c1["next_concentration_streak"] == 2

    c3 = resolve_player_mental_attack(
        game_data, psion, "Cryokinesis", target_ms=3, target_hp=50, concentration_streak=3, rng=random.Random(7)
    )
    assert c3["hit"] is True
    assert len(c3["damage_rolls"]) == 3
    assert c3["next_concentration_streak"] == 4

    # Will Force doubles weapon attack damage and consumes flag
    wf = resolve_player_mental_attack(
        game_data, psion, "Will Force", target_ms=10, target_hp=30, rng=random.Random(1)
    )
    assert wf["will_force_activated"] is True
    assert wf["power_marked_used"] is True

    sword = EquippedWeapon(
        id="long-sword", name="Long Sword", weapon_class=3, damage_dice="1d8", is_ranged=False, is_powered=False
    )
    hit_seed = None
    for seed in range(30):
        probe = resolve_player_weapon_attack(
            game_data, psion, sword, target_ac=10, target_hp=50, rng=random.Random(seed)
        )
        if probe["hit"]:
            hit_seed = seed
            base_dmg = probe["damage"]
            break
    assert hit_seed is not None
    doubled = resolve_player_weapon_attack(
        game_data,
        psion,
        sword,
        target_ac=10,
        target_hp=50,
        will_force_active=True,
        rng=random.Random(hit_seed),
    )
    assert doubled["hit"] is True
    assert doubled["consumed_will_force"] is True
    assert doubled["damage"] == base_dmg * 2

    # Mental Control over Physical State doubles PS & DX for to-hit and damage mod
    mcps = resolve_player_mental_attack(
        game_data,
        psion,
        "Mental Control over Physical State",
        target_ms=10,
        target_hp=30,
        rng=random.Random(1),
    )
    assert mcps["mental_physical_double_activated"] is True
    boosted_strike = resolve_player_weapon_attack(
        game_data,
        psion,
        sword,
        target_ac=10,
        target_hp=60,
        mental_physical_double=True,
        rng=random.Random(hit_seed),
    )
    # PS 15 * 2 = 30 -> ps_damage_mod = 15 (vs 0 normally)
    assert boosted_strike["ps_damage_mod"] == 15
    assert boosted_strike["dx_modifier"] == 15

    # Light Wave Manipulation negates laser attacks on monster turn
    lw = resolve_player_mental_attack(
        game_data, psion, "Light Wave Manipulation", target_ms=10, target_hp=30, rng=random.Random(1)
    )
    assert lw["light_wave_activated"] is True
    assert lw["evasion_turns_gained"] == 3
    assert lw["evasion_penalty"] == 2

    laser_beast = _mock_creature(
        attacks=[
            {
                "name": "Eye Laser",
                "count": 1,
                "damage_dice": "5d6",
                "attack_type": "ranged",
                "flavor_kind": "laser",
            }
        ]
    )
    saw_negated = False
    for seed in range(30):
        mt = resolve_monster_turn(
            game_data,
            creature=laser_beast,
            living_monsters=[{"index": 1, "label": "Laser Beast", "current_hp": 30, "alive": True}],
            total_initial_count=1,
            character_ac=10,
            character_cn=12,
            character_hp=40,
            light_wave_active=True,
            rng=random.Random(seed),
        )
        if mt["attacks"][0]["hit"]:
            saw_negated = True
            assert mt["attacks"][0]["negated_by_light_wave"] is True
            assert mt["total_damage"] == 0
            assert mt["new_character_hp"] == 40
            break
    assert saw_negated

    # Molecular Disruption drops caster HP to 1 and uses min(90, ms * 5)%
    md = resolve_player_mental_attack(
        game_data, psion, "Molecular Disruption", target_ms=3, target_hp=50, rng=random.Random(1)
    )
    assert md["hit"] is True
    assert md["caster_hp_dropped_to"] == 1
    assert md["disruption_target_pct"] == 90
    assert md["power_marked_used"] is True


def test_anti_reflection_backfire(game_data):
    cursed = _make_char(
        game_data,
        ms=18,
        mental_mutations=["Mental Blast", "Anti-reflection"],
    )
    saw_backfire = False
    for seed in range(50):
        res = resolve_player_mental_attack(
            game_data, cursed, "Mental Blast", target_ms=3, target_hp=30, rng=random.Random(seed)
        )
        if res["backfired"]:
            saw_backfire = True
            assert res["hit"] is False
            assert res["self_damage"] >= 3
            assert res["damage"] == 0
            assert res["target_new_hp"] == 30
            break
    assert saw_backfire, "Expected Anti-reflection 25% backfire within 50 seeds"


# --- 4. Passive Modifiers & Defects ---


def test_passive_weapon_modifiers_taller_heightened_strength_and_intuition(game_data):
    base_char = _make_char(game_data, dx=16, ps=15)
    taller_strong = _make_char(
        game_data,
        dx=16,
        ps=15,
        physical_mutations=["Taller", "Heightened Strength"],
    )
    intuitive = _make_char(
        game_data,
        dx=16,
        ps=15,
        mental_mutations=["Intuition"],
    )

    club = EquippedWeapon(
        id="club", name="Club", weapon_class=1, damage_dice="1d6", is_ranged=False, is_powered=False
    )
    vibro = EquippedWeapon(
        id="vibro-blade", name="Vibro Blade", weapon_class=5, damage_dice="25 HP", is_ranged=False, is_powered=True
    )

    # Find a seed that hits for both
    hit_seed = None
    for seed in range(40):
        r1 = resolve_player_weapon_attack(
            game_data, base_char, club, target_ac=10, target_hp=60, rng=random.Random(seed)
        )
        r2 = resolve_player_weapon_attack(
            game_data, taller_strong, club, target_ac=10, target_hp=60, rng=random.Random(seed)
        )
        if r1["hit"] and r2["hit"]:
            hit_seed = seed
            break
    assert hit_seed is not None

    base_res = resolve_player_weapon_attack(
        game_data, base_char, club, target_ac=10, target_hp=60, rng=random.Random(hit_seed)
    )
    strong_res = resolve_player_weapon_attack(
        game_data, taller_strong, club, target_ac=10, target_hp=60, rng=random.Random(hit_seed)
    )
    # Taller adds +2 flat melee, Heightened Strength adds +3d6 non-powered melee
    assert len(strong_res["damage_rolls"]) == 4  # 1d6 club + 3d6 Heightened Strength
    assert strong_res["damage"] >= base_res["damage"] + 5  # min 3 + 2
    assert strong_res["modified_roll"] == base_res["modified_roll"] - 1  # Taller -1 to-hit

    # Powered melee weapon does NOT get Heightened Strength's non-powered 3d6 bonus dice
    vibro_hit = None
    for seed in range(30):
        vr = resolve_player_weapon_attack(
            game_data, taller_strong, vibro, target_ac=10, target_hp=60, rng=random.Random(seed)
        )
        if vr["hit"]:
            vibro_hit = vr
            break
    assert vibro_hit is not None
    assert len(vibro_hit["damage_rolls"]) == 1  # fixed 25 HP, no 3d6 added

    # Intuition adds +1 to-hit and +3 per die when intuition_active=True
    int_on = resolve_player_weapon_attack(
        game_data, intuitive, club, target_ac=10, target_hp=60, intuition_active=True, rng=random.Random(hit_seed)
    )
    int_off = resolve_player_weapon_attack(
        game_data, intuitive, club, target_ac=10, target_hp=60, intuition_active=False, rng=random.Random(hit_seed)
    )
    assert int_on["modified_roll"] == int_off["modified_roll"] + 1
    assert int_on["damage"] == int_off["damage"] + 3


def test_passive_defensive_and_defect_ticks_on_monster_turn(game_data):
    slasher = _mock_creature(
        attacks=[
            {
                "name": "Claws",
                "count": 1,
                "damage_dice": "6 HP",
                "attack_type": "melee",
                "flavor_kind": "claw",
            }
        ]
    )

    hit_seed = None
    for seed in range(40):
        probe = resolve_monster_turn(
            game_data,
            creature=slasher,
            living_monsters=[{"index": 1, "label": "Slasher", "current_hp": 30, "alive": True}],
            total_initial_count=1,
            character_ac=10,
            character_cn=12,
            character_hp=30,
            rng=random.Random(seed),
        )
        if probe["attacks"][0]["hit"]:
            hit_seed = seed
            break
    assert hit_seed is not None

    # Double Physical Pain (2x -> 12 dmg) vs Pain Reducer override (cancels 2x, -2 -> 4 dmg)
    pain_turn = resolve_monster_turn(
        game_data,
        creature=slasher,
        living_monsters=[{"index": 1, "label": "Slasher", "current_hp": 30, "alive": True}],
        total_initial_count=1,
        character_ac=10,
        character_cn=12,
        character_hp=30,
        incoming_damage_mult=2.0,
        rng=random.Random(hit_seed),
    )
    assert pain_turn["total_damage"] == 12
    assert pain_turn["new_character_hp"] == 18

    reduced_turn = resolve_monster_turn(
        game_data,
        creature=slasher,
        living_monsters=[{"index": 1, "label": "Slasher", "current_hp": 30, "alive": True}],
        total_initial_count=1,
        character_ac=10,
        character_cn=12,
        character_hp=30,
        incoming_damage_mult=2.0,
        pain_reducer_active=True,
        rng=random.Random(hit_seed),
    )
    assert reduced_turn["total_damage"] == 4
    assert reduced_turn["new_character_hp"] == 26

    # Hemophilia sets bleeding and ticks -1 HP at end of round; Regeneration heals +1 HP
    hemo_turn = resolve_monster_turn(
        game_data,
        creature=slasher,
        living_monsters=[{"index": 1, "label": "Slasher", "current_hp": 30, "alive": True}],
        total_initial_count=1,
        character_ac=10,
        character_cn=12,
        character_hp=30,
        character_max_hp=40,
        has_hemophilia=True,
        rng=random.Random(hit_seed),
    )
    assert hemo_turn["character_bleeding"] is True
    # 30 - 6 hit - 1 bleed tick = 23
    assert hemo_turn["new_character_hp"] == 23
    assert any("bleed" in ev.lower() or "blood" in ev.lower() or "hemophilia" in ev.lower() for ev in hemo_turn["condition_events"])

    regen_turn = resolve_monster_turn(
        game_data,
        creature=slasher,
        living_monsters=[{"index": 1, "label": "Slasher", "current_hp": 30, "alive": True}],
        total_initial_count=1,
        character_ac=10,
        character_cn=12,
        character_hp=30,
        character_max_hp=40,
        regen_per_turn=1,
        rng=random.Random(hit_seed),
    )
    # 30 - 6 hit + 1 regen = 25
    assert regen_turn["new_character_hp"] == 25
    assert any("regen" in ev.lower() or "heal" in ev.lower() or "knit" in ev.lower() or "mends" in ev.lower() for ev in regen_turn["condition_events"])

    # Physical Reflection reflects laser/energy damage onto monster
    laser_mob = _mock_creature(
        attacks=[
            {
                "name": "Eye Laser",
                "count": 1,
                "damage_dice": "10 HP",
                "attack_type": "ranged",
                "flavor_kind": "laser",
            }
        ]
    )
    phys_refl_turn = resolve_monster_turn(
        game_data,
        creature=laser_mob,
        living_monsters=[{"index": 1, "label": "Laser Mob", "current_hp": 25, "alive": True}],
        total_initial_count=1,
        character_ac=10,
        character_cn=12,
        character_hp=30,
        has_physical_reflection=True,
        rng=random.Random(hit_seed),
    )
    assert phys_refl_turn["total_damage"] == 0
    assert phys_refl_turn["new_character_hp"] == 30
    assert phys_refl_turn["monsters_status"][0]["reflected_damage"] == 10
    assert phys_refl_turn["monsters_status"][0]["hp"] == 15

    # Mental Reflection reflects psychic attack back onto monster
    psion_mob = _mock_creature(
        ms=18,
        attacks=[
            {
                "name": "Mind Spike",
                "count": 1,
                "damage_dice": "8 HP",
                "attack_type": "mental",
                "flavor_kind": "psychic",
                "mental_attack_ms": 18,
            }
        ],
    )
    ment_refl_turn = resolve_monster_turn(
        game_data,
        creature=psion_mob,
        living_monsters=[{"index": 1, "label": "Psion Mob", "current_hp": 20, "alive": True}],
        total_initial_count=1,
        character_ac=4,
        character_cn=12,
        character_hp=30,
        character_ms=3,
        has_mental_reflection=True,
        rng=random.Random(1),
    )
    assert ment_refl_turn["total_damage"] == 0
    assert ment_refl_turn["new_character_hp"] == 30
    assert ment_refl_turn["monsters_status"][0]["reflected_damage"] == 8
    assert ment_refl_turn["monsters_status"][0]["hp"] == 12

    # No Resistance to Poison: any failed poison check drops explorer HP to 0
    venom_mob = _mock_creature(
        attacks=[
            {
                "name": "Venom Bite",
                "count": 1,
                "damage_dice": "1d4",
                "attack_type": "melee",
                "flavor_kind": "bite",
                "poison_intensity": 12,
                "poison_paralytic": False,
            }
        ]
    )
    lethal_poison = resolve_monster_turn(
        game_data,
        creature=venom_mob,
        living_monsters=[{"index": 1, "label": "Venom Mob", "current_hp": 20, "alive": True}],
        total_initial_count=1,
        character_ac=10,
        character_cn=12,
        character_hp=40,
        has_no_poison_resistance=True,
        rng=random.Random(hit_seed),
    )
    assert lethal_poison["hazard_death"] is True
    assert lethal_poison["new_character_hp"] == 0
    assert lethal_poison["character_defeated"] is True


# --- 5. Monster Stunned Skip, Tear Gas Decrement & Artifact Weapon Riders ---


def test_monster_stunned_skip_and_tear_gas_decrement(game_data):
    beast = _mock_creature()
    turn = resolve_monster_turn(
        game_data,
        creature=beast,
        living_monsters=[
            {"index": 1, "label": "Beast #1", "current_hp": 20, "alive": True, "stunned_turns": 2, "tear_gas_turns": 0},
            {"index": 2, "label": "Beast #2", "current_hp": 20, "alive": True, "stunned_turns": 0, "tear_gas_turns": 2},
        ],
        total_initial_count=2,
        character_ac=6,
        character_cn=12,
        character_hp=40,
        rng=random.Random(7),
    )
    # Beast #1 skipped its turn; only Beast #2 attacked
    assert len(turn["attacks"]) == 1
    assert turn["attacks"][0]["monster_index"] == 2
    status_by_idx = {s["index"]: s for s in turn["monsters_status"]}
    assert status_by_idx[1]["stunned_turns"] == 1
    assert status_by_idx[2]["tear_gas_turns"] == 1
    assert len(turn["condition_events"]) >= 2


def test_artifact_weapon_riders_stun_needler_and_fusion(game_data):
    shooter = _make_char(game_data, dx=18)

    stun_ray = EquippedWeapon(
        id="stun-ray",
        name="Stun Ray",
        weapon_class=12,
        damage_dice="Stun",
        is_ranged=True,
        is_powered=True,
        shots_remaining=10,
        max_shots=10,
    )
    slug = EquippedWeapon(
        id="slug-thrower",
        name="Slug Thrower",
        weapon_class=10,
        damage_dice="1d6",
        is_ranged=True,
        is_powered=False,
        shots_remaining=15,
        max_shots=75,
    )
    needler = EquippedWeapon(
        id="needler",
        name="Needler",
        weapon_class=11,
        damage_dice="Special",
        is_ranged=True,
        is_powered=False,
        shots_remaining=10,
        max_shots=30,
    )
    fusion = EquippedWeapon(
        id="fusion-rifle",
        name="Fusion Rifle",
        weapon_class=16,
        damage_dice="Radiation",
        is_ranged=True,
        is_powered=True,
        shots_remaining=6,
        max_shots=6,
    )

    # Stun Ray returns target_stunned_turns == 3 on hit
    for seed in range(25):
        r = resolve_player_weapon_attack(game_data, shooter, stun_ray, target_ac=10, target_hp=30, rng=random.Random(seed))
        if r["hit"]:
            assert r["target_stunned_turns"] == 3
            break
    else:
        pytest.fail("Stun Ray never hit")

    # Slug Thrower returns is_stunning_damage == True
    for seed in range(25):
        r = resolve_player_weapon_attack(game_data, shooter, slug, target_ac=10, target_hp=30, rng=random.Random(seed))
        if r["hit"]:
            assert r["is_stunning_damage"] is True
            break
    else:
        pytest.fail("Slug Thrower never hit")

    # Needler resolves intensity 17 poison vs CN 10 (lethal or damage) + stun_turns 2
    for seed in range(25):
        r = resolve_player_weapon_attack(
            game_data, shooter, needler, target_ac=10, target_hp=30, target_cn=10, rng=random.Random(seed)
        )
        if r["hit"]:
            assert r["target_stunned_turns"] == 2
            assert r["instant_kill"] or r["damage"] > 0
            break
    else:
        pytest.fail("Needler never hit")

    # Fusion Rifle fires 2 beams of intensity 18 radiation
    for seed in range(25):
        r = resolve_player_weapon_attack(
            game_data, shooter, fusion, target_ac=10, target_hp=80, target_cn=10, rng=random.Random(seed)
        )
        if r["hit"]:
            assert r["instant_kill"] or r["damage"] > 0
            assert any("Radiation" in m for m in r["applied_modifiers"])
            break
    else:
        pytest.fail("Fusion Rifle never hit")


# --- 6. Combat Inventory Expansion & Non-Combat Exclusion ---


def test_expanded_combat_inventory_items_and_non_combat_exclusion(game_data):
    explorer = _make_char(
        game_data,
        current_hp=15,
        max_hp=45,
        inventory=[
            InventoryItem(name="Mutation Bomb", quantity=1),
            InventoryItem(name="Tear Gas Grenade", quantity=1),
            InventoryItem(name="Accelera Dose", quantity=1),
            InventoryItem(name="Cur-In Dose", quantity=1),
            InventoryItem(name="Pain Reducer", quantity=1),
            InventoryItem(name="Mind Booster", quantity=1),
            InventoryItem(name="Anti-Radiation Serum", quantity=1),
            InventoryItem(name="Energy Cloak", quantity=1),
            InventoryItem(name="Portent", quantity=1),
            InventoryItem(name="Saxophone", quantity=1),
            InventoryItem(name="Soap", quantity=2),
            InventoryItem(name="Battery", quantity=3),
            InventoryItem(name="Chemical Energy Cell", quantity=2),
            InventoryItem(name="Hover Car", quantity=1),
        ],
    )

    usable = get_usable_combat_inventory(explorer, game_data)
    usable_names = [u["inventory_name"] for u in usable]
    assert usable_names == [
        "Mutation Bomb",
        "Tear Gas Grenade",
        "Accelera Dose",
        "Cur-In Dose",
        "Pain Reducer",
        "Mind Booster",
        "Anti-Radiation Serum",
        "Energy Cloak",
        "Portent",
    ]
    # Non-combat items are strictly excluded
    for excluded in ("Saxophone", "Soap", "Battery", "Chemical Energy Cell", "Hover Car"):
        assert excluded not in usable_names

    monsters = [
        {"index": i, "current_hp": 25, "alive": True}
        for i in range(1, 6)
    ]

    # 1. Mutation Bomb hits up to 4 targets for 2d6 + 2 turns stun
    mb_res, explorer = resolve_inventory_item_use(
        game_data, explorer, 0, living_monsters=monsters, rng=random.Random(1)
    )
    assert len(mb_res["affected_monsters"]) == 4
    assert mb_res["target_stunned_turns"] == 2
    assert all(m["stunned_turns"] == 2 and 2 <= m["damage"] <= 12 for m in mb_res["affected_monsters"])

    # 2. Tear Gas Grenade hits up to 3 targets for 3 turns tear gas (now index 0)
    tg_res, explorer = resolve_inventory_item_use(
        game_data, explorer, 0, living_monsters=monsters, rng=random.Random(2)
    )
    assert len(tg_res["affected_monsters"]) == 3
    assert tg_res["target_tear_gas_turns"] == 3
    assert all(m["tear_gas_turns"] == 3 for m in tg_res["affected_monsters"])

    # 3. Accelera Dose heals 1d10 HP (now index 0)
    acc_res, explorer = resolve_inventory_item_use(
        game_data, explorer, 0, rng=random.Random(3)
    )
    assert 1 <= acc_res["healed_hp"] <= 10
    assert explorer.current_hp == 15 + acc_res["healed_hp"]

    # 4. Cur-In Dose cures paralyzed, poisoned, bleeding (now index 0)
    cur_res, explorer = resolve_inventory_item_use(
        game_data, explorer, 0, active_conditions=["paralyzed", "bleeding"], rng=random.Random(4)
    )
    assert set(cur_res["cured_conditions"]) >= {"paralyzed", "poisoned", "bleeding"}

    # 5. Pain Reducer applies pain_reducer buff (now index 0)
    pr_res, explorer = resolve_inventory_item_use(game_data, explorer, 0, rng=random.Random(5))
    assert pr_res["buff_applied"]["pain_reducer"] is True
    assert pr_res["buff_applied"]["damage_reduction"] == 2

    # 6. Mind Booster applies ms_bonus buff (now index 0)
    mind_res, explorer = resolve_inventory_item_use(game_data, explorer, 0, rng=random.Random(6))
    assert mind_res["buff_applied"]["ms_bonus"] >= 3

    # 7. Anti-Radiation Serum cures irradiated + grants anti_radiation buff (now index 0)
    ar_res, explorer = resolve_inventory_item_use(game_data, explorer, 0, rng=random.Random(7))
    assert "irradiated" in ar_res["cured_conditions"]
    assert ar_res["buff_applied"]["anti_radiation"] is True

    # 8. Energy Cloak activates energy_cloak buff (now index 0)
    ec_res, explorer = resolve_inventory_item_use(game_data, explorer, 0, rng=random.Random(8))
    assert ec_res["buff_applied"]["energy_cloak"] is True

    # 9. Portent projects 5d6 Force Field (now index 0)
    port_res, explorer = resolve_inventory_item_use(game_data, explorer, 0, rng=random.Random(9))
    assert 5 <= port_res["force_field_hp_gained"] <= 30

    # All remaining items are non-combat -> usable_inventory is empty
    assert port_res["usable_inventory"] == []

    # Verify Anti-Radiation Serum & Energy Cloak effects in resolve_monster_turn
    rad_mob = _mock_creature(
        attacks=[
            {
                "name": "Gamma Pulse",
                "count": 1,
                "damage_dice": "10 HP",
                "attack_type": "ranged",
                "flavor_kind": "radiation",
                "radiation_intensity": 16,
            }
        ]
    )
    for seed in range(30):
        mt = resolve_monster_turn(
            game_data,
            creature=rad_mob,
            living_monsters=[{"index": 1, "label": "Rad Mob", "current_hp": 30, "alive": True}],
            total_initial_count=1,
            character_ac=10,
            character_cn=10,
            character_hp=40,
            anti_radiation_active=True,
            energy_cloak_active=True,
            rng=random.Random(seed),
        )
        if mt["attacks"][0]["hit"]:
            # Energy cloak halves 10 HP energy -> 5 HP; Anti-Radiation Serum blocks intensity 16 radiation
            assert mt["total_damage"] == 5
            assert mt["hazard_death"] is False
            assert mt["attacks"][0]["radiation"]["outcome"] == "blocked"
            break
    else:
        pytest.fail("Rad Mob never hit")


# --- 7. Powered Battle Armor Built-In Weapon & Initiative Bonus ---


def test_start_combat_powered_battle_armor_and_initiative_bonus(game_data):
    armored = _make_char(
        game_data,
        dx=8,  # Below monster DX 10 without initiative bonus
        physical_mutations=["Increased Speed"],  # +4 initiative -> effective 12 > 10
        equipped_armor=EquippedArmor(
            id="powered-battle-armor",
            name="Powered Battle Armor",
            base_ac=2,
            is_powered=True,
        ),
    )

    snap = start_combat(game_data, "badder", character=armored, rng=random.Random(5))
    assert snap["combat_modifiers"] is not None
    assert snap["character"]["combat_modifiers"] == snap["combat_modifiers"]
    assert snap["initiative"]["initiative_bonus"] == 4
    assert snap["initiative"]["first_actor"] == "player"
    # Every monster initialized with stunned_turns: 0 and tear_gas_turns: 0
    assert all(m["stunned_turns"] == 0 and m["tear_gas_turns"] == 0 for m in snap["monsters"])
    # Hydraulic Punch injected into equipped_weapons snapshot
    weapon_ids = [w["id"] for w in snap["character"]["equipped_weapons"]]
    assert "battle-armor-hydraulic-punch" in weapon_ids


# --- 8. FastAPI Routes & MCP Server Integration ---


def test_phase9_rest_api_and_mcp_endpoints(
    client: TestClient,
    isolated_settings: Settings,
    game_data,
):
    hero = _make_char(
        game_data,
        name="Zara",
        ms=18,
        dx=16,
        ps=15,
        cn=12,
        current_hp=25,
        max_hp=40,
        physical_mutations=["Heat Generation", "Regeneration"],
        mental_mutations=["Force Field Generation", "Cryokinesis"],
        equipped_armor=EquippedArmor(
            id="powered-battle-armor",
            name="Powered Battle Armor",
            base_ac=2,
            is_powered=True,
        ),
        inventory=[InventoryItem(name="Accelera Dose", quantity=1)],
    )
    created = client.post("/api/characters", json={"character": hero.model_dump(mode="json")})
    assert created.status_code == 201
    char_id = created.json()["id"]

    # 1. /api/combat/start includes combat_modifiers & injected built-in weapon
    st = client.post("/api/combat/start", json={"creature_slug": "badder", "char_id": char_id, "seed": 2})
    assert st.status_code == 200
    st_body = st.json()
    assert st_body["combat_modifiers"]["regen_per_turn"] == 1
    assert any(w["id"] == "battle-armor-hydraulic-punch" for w in st_body["character"]["equipped_weapons"])

    # 2. /api/combat/player-attack resolves built-in weapon by weapon_id
    pa = client.post(
        "/api/combat/player-attack",
        json={
            "char_id": char_id,
            "weapon_id": "battle-armor-hydraulic-punch",
            "target_ac": 10,
            "target_hp": 40,
            "will_force_active": True,
            "seed": 3,
        },
    )
    assert pa.status_code == 200
    assert pa.json()["weapon_id"] == "battle-armor-hydraulic-punch"
    assert "applied_modifiers" in pa.json()

    # 3. /api/combat/player-physical
    pp = client.post(
        "/api/combat/player-physical",
        json={
            "char_id": char_id,
            "mutation_name": "Heat Generation",
            "target_ac": 10,
            "target_hp": 40,
            "seed": 5,
        },
    )
    assert pp.status_code == 200
    assert pp.json()["canonical_name"] == "Heat Generation"

    # 4. /api/combat/incapacitated-turn
    inc = client.post(
        "/api/combat/incapacitated-turn",
        json={"char_id": char_id, "turns_remaining": 1, "melee_round": 2, "seed": 1},
    )
    assert inc.status_code == 200
    assert inc.json()["recovered"] is True
    assert inc.json()["turns_remaining"] == 0

    # 5. /api/combat/monster-turn auto-populates Regeneration from stored char_id
    mt = client.post(
        "/api/combat/monster-turn",
        json={
            "creature_slug": "badder",
            "living_monsters": [{"index": 1, "label": "Badder #1", "current_hp": 15, "alive": True, "stunned_turns": 1}],
            "total_initial_count": 1,
            "char_id": char_id,
            "character_hp": 25,
            "seed": 4,
        },
    )
    assert mt.status_code == 200
    mt_body = mt.json()
    assert mt_body["attacks"] == []  # Stunned Badder skipped
    assert mt_body["new_character_hp"] == 26  # Regenerated +1 HP
    assert mt_body["monsters_status"][0]["stunned_turns"] == 0

    # 6. MCP app_combat_action supports player_physical and incapacitated_turn
    mcp = create_mcp_server(settings=isolated_settings)
    combat_tool = next(t for t in mcp._tool_manager.list_tools() if t.name == "app_combat_action")

    mcp_phys = combat_tool.fn(
        action="player_physical",
        payload={"char_id": char_id, "mutation_name": "Heat Generation", "target_ac": 10, "target_hp": 30, "seed": 5},
    )
    assert mcp_phys["canonical_name"] == "Heat Generation"

    mcp_incap = combat_tool.fn(
        action="incapacitated_turn",
        payload={"char_id": char_id, "turns_remaining": 2, "melee_round": 1, "seed": 1},
    )
    assert mcp_incap["turns_remaining"] == 1
    assert mcp_incap["recovered"] is False
