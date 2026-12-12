"""Comprehensive tests for Gamma World v2 Phase 6: Equipment Outfitter & Combat Arena."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.engine.character_store import CharacterStore, CharacterUpdateRequest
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
    compute_weapon_fatigue_penalty,
    parse_creature_combat_profile,
    resolve_combat_aftermath,
    resolve_monster_turn,
    resolve_player_mental_attack,
    resolve_player_weapon_attack,
    start_combat,
)
from app.engine.creatures import get_creature
from app.engine.data_store import load_game_data
from app.engine.equipment import (
    compute_armor_class,
    equip_item_on_character,
    get_outfitter_catalog,
    heal_character,
)
from app.server.app import create_app
from app.server.config import APP_ROOT, REPO_ROOT, Settings


@pytest.fixture()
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
        legacy_characters_dir=REPO_ROOT / "characters",
        images_dir=REPO_ROOT / "assets" / "images",
    )


@pytest.fixture()
def client(isolated_settings: Settings):
    app = create_app(isolated_settings)
    with TestClient(app) as test_client:
        yield test_client


def _make_character(
    game_data,
    *,
    name: str = "Kaelen",
    ms: int = 14,
    in_score: int = 12,
    dx: int = 16,
    ch: int = 11,
    cn: int = 12,
    ps: int = 17,
    max_hp: int = 42,
    current_hp: int = 42,
    domars: int = 400,
    inventory: list[InventoryItem] | None = None,
    physical_mutations: list[MutationEntry] | None = None,
    mental_mutations: list[MutationEntry] | None = None,
) -> CharacterSheet:
    attrs = Attributes(
        mental_strength=ms,
        intelligence=in_score,
        dexterity=dx,
        charisma=ch,
        constitution=cn,
        physical_strength=ps,
    )
    mods = compute_derived_modifiers(attrs, CharacterType.HUMANOID, game_data.attributes)
    return CharacterSheet(
        name=name,
        character_type=CharacterType.HUMANOID,
        attributes=attrs,
        modifiers=mods,
        max_hp=max_hp,
        current_hp=current_hp,
        armor_class=10,
        domars=domars,
        inventory=inventory or [],
        physical_mutations=physical_mutations or [],
        mental_mutations=mental_mutations or [],
    )


# --- 1. Backwards Compatibility & CharacterStore Updates ---


def test_backwards_compatible_character_load_and_update(tmp_path: Path, game_data):
    chars_dir = tmp_path / "chars"
    chars_dir.mkdir(parents=True)
    # Write a pre-Phase-6 character JSON without equipped_* fields
    old_payload = {
        "id": "old-mutant-1",
        "name": "Old Mutant",
        "character_type": "Humanoid",
        "attributes": {
            "mental_strength": 10,
            "intelligence": 11,
            "dexterity": 12,
            "charisma": 10,
            "constitution": 12,
            "physical_strength": 13,
        },
        "modifiers": {},
        "max_hp": 36,
        "current_hp": 36,
        "armor_class": 10,
    }
    (chars_dir / "old-mutant-1.json").write_text(json.dumps(old_payload), encoding="utf-8")

    store = CharacterStore(chars_dir, tmp_path / "no_legacy", game_data)
    loaded = store.get_character("old-mutant-1")
    assert loaded is not None
    assert loaded.equipped_weapons == []
    assert loaded.equipped_armor is None
    assert loaded.equipped_shield is False

    weapon = EquippedWeapon(
        id="long-sword",
        name="Long Sword",
        weapon_class=3,
        damage_dice="1d8",
        fatigue_key="Sword, Long or Short",
    )
    armor = EquippedArmor(id="furs-or-skins", name="Furs or Skins", base_ac=8)
    updated = store.update_character(
        "old-mutant-1",
        CharacterUpdateRequest(
            equipped_weapons=[weapon],
            equipped_armor=armor,
            equipped_shield=True,
            armor_class=7,
        ),
    )
    assert updated is not None
    assert len(updated.equipped_weapons) == 1
    assert updated.equipped_armor is not None and updated.equipped_armor.id == "furs-or-skins"
    assert updated.equipped_shield is True

    # Unequip armor by passing equipped_armor=None explicitly
    unequipped = store.update_character(
        "old-mutant-1",
        CharacterUpdateRequest(equipped_armor=None),
    )
    assert unequipped is not None
    assert unequipped.equipped_armor is None


# --- 2. Outfitter Catalog, AC Calculation, Equip/Buy, Healing ---


def test_outfitter_catalog_structure(game_data):
    catalog = get_outfitter_catalog(game_data)
    assert len(catalog["primitive_weapons"]) == 16
    assert len(catalog["primitive_armors"]) == 3
    assert catalog["shield"]["ac_bonus"] == -1
    assert catalog["shield"]["domars_cost"] == 50
    assert len(catalog["artifact_weapons"]) >= 20
    assert len(catalog["artifact_armors"]) >= 8
    assert len(catalog["medical_items"]) == 3

    prim_by_id = {w["id"]: w for w in catalog["primitive_weapons"]}
    assert prim_by_id["long-sword"]["weapon_class"] == 3
    assert prim_by_id["long-sword"]["damage_dice"] == "1d8"
    assert prim_by_id["long-sword"]["domars_cost"] == 50
    assert prim_by_id["two-handed-sword"]["domars_cost"] == 75
    assert prim_by_id["bow"]["weapon_class"] == 9
    assert prim_by_id["bow"]["max_shots"] == 15
    assert prim_by_id["crossbow"]["domars_cost"] == 100
    assert prim_by_id["crossbow"]["max_shots"] == 15

    art_by_id = {w["id"]: w for w in catalog["artifact_weapons"]}
    assert art_by_id["laser-pistol"]["weapon_class"] == 13
    assert art_by_id["laser-pistol"]["is_powered"] is True
    assert art_by_id["laser-pistol"]["max_shots"] == 10
    assert art_by_id["fragmentation-grenade"]["is_powered"] is False

    art_armor_by_id = {a["id"]: a for a in catalog["artifact_armors"]}
    assert art_armor_by_id["powered-attack-armor"]["base_ac"] == 1
    assert art_armor_by_id["powered-attack-armor"]["is_powered"] is True
    assert art_armor_by_id["sheath-armor"]["is_powered"] is False


def test_compute_armor_class_carapace_and_shield():
    partial = [MutationEntry(name="Partial Carapace", category=MutationCategory.PHYSICAL)]
    total = [MutationEntry(name="Total Carapace", category=MutationCategory.PHYSICAL)]
    furs = EquippedArmor(id="furs-or-skins", name="Furs or Skins", base_ac=8)
    powered = EquippedArmor(id="powered-attack-armor", name="Powered Attack Armor", base_ac=1, is_powered=True)

    assert compute_armor_class(None, False, []) == 10
    assert compute_armor_class(None, True, []) == 9
    assert compute_armor_class(furs, False, []) == 8
    assert compute_armor_class(furs, True, []) == 7
    # Partial Carapace (AC 6) beats Furs (AC 8)
    assert compute_armor_class(furs, False, partial) == 6
    assert compute_armor_class(furs, True, partial) == 5
    # Total Carapace (AC 4) + shield -> AC 3
    assert compute_armor_class(furs, True, total) == 3
    # Powered Attack Armor (AC 1) + shield -> clamped at min AC 1
    assert compute_armor_class(powered, True, total) == 1


def test_equip_buy_domars_and_unequip(game_data):
    sheet = _make_character(game_data, domars=200)

    # Buy Bow (75 domars)
    sheet = equip_item_on_character(sheet, game_data, "bow", "equip_weapon", spend_domars=True)
    assert sheet.domars == 125
    assert len(sheet.equipped_weapons) == 1
    assert sheet.equipped_weapons[0].shots_remaining == 15

    # Buy Furs or Skins (50 domars) -> AC 8
    sheet = equip_item_on_character(sheet, game_data, "furs-or-skins", "equip_armor", spend_domars=True)
    assert sheet.domars == 75
    assert sheet.armor_class == 8

    # Buy Shield (50 domars) -> AC 7
    sheet = equip_item_on_character(sheet, game_data, None, "toggle_shield", spend_domars=True)
    assert sheet.domars == 25
    assert sheet.equipped_shield is True
    assert sheet.armor_class == 7

    # Insufficient Domars for Sheath Metal Armor (300 domars)
    with pytest.raises(ValueError, match="Insufficient Domars"):
        equip_item_on_character(sheet, game_data, "sheath-metal-armor", "equip_armor", spend_domars=True)

    # Unequip armor & toggle shield off -> back to AC 10
    sheet = equip_item_on_character(sheet, game_data, None, "unequip_armor")
    assert sheet.armor_class == 9
    sheet = equip_item_on_character(sheet, game_data, None, "toggle_shield")
    assert sheet.armor_class == 10

    # Unequip bow
    sheet = equip_item_on_character(sheet, game_data, "bow", "unequip_weapon")
    assert sheet.equipped_weapons == []


def test_heal_character_modes_and_cap(game_data):
    sheet = _make_character(game_data, max_hp=40, current_hp=25)

    r1 = heal_character(sheet, "rest_day", rng=random.Random(7))
    assert len(r1["rolls"]) == 1
    assert 1 <= r1["healed"] <= 6
    assert r1["current_hp"] == 25 + r1["healed"]

    r2 = heal_character(sheet, "stim_dose", rng=random.Random(7))
    assert r2["rolls"] == []
    assert r2["healed"] == 0
    assert r2["current_hp"] == 25
    assert r2["ps_bonus"] == 3
    assert r2["dx_bonus"] == 1

    med_sheet = sheet.model_copy(
        update={
            "current_hp": 38,
            "inventory": [InventoryItem(name="Medi-Kit", quantity=1)],
        }
    )
    r3 = heal_character(med_sheet, "medi_kit", rng=random.Random(7))
    assert len(r3["rolls"]) == 3
    assert r3["current_hp"] == 40
    assert r3["healed"] == 2
    assert r3["medi_kit_consumed"] is True
    assert med_sheet.inventory == []

    with pytest.raises(ValueError, match="Unknown healing mode"):
        heal_character(sheet, "magic_potion")


# --- 3. Combat Engine Unit Tests ---


def test_parse_creature_combat_profiles(game_data):
    ert = get_creature(game_data, "ert")
    assert ert is not None
    p_ert = parse_creature_combat_profile(ert)
    assert p_ert["armor_class"] == 9
    assert p_ert["hit_dice"] == 3
    assert p_ert["poison_intensity"] == 12

    badder = get_creature(game_data, "badder")
    assert badder is not None
    p_badder = parse_creature_combat_profile(badder)
    assert p_badder["mental_strength"] == 16
    assert p_badder["poison_intensity"] is None

    blaash = get_creature(game_data, "blaash")
    assert blaash is not None
    p_blaash = parse_creature_combat_profile(blaash)
    assert p_blaash["radiation_intensity"] == 18

    sleeth = get_creature(game_data, "sleeth")
    assert sleeth is not None
    p_sleeth = parse_creature_combat_profile(sleeth)
    assert p_sleeth["mental_strength"] == 17
    assert p_sleeth["poison_intensity"] is None


def test_start_combat_and_initiative(game_data):
    fast_char = _make_character(game_data, dx=17)
    snap = start_combat(game_data, "ark", character=fast_char, rng=random.Random(42))
    assert snap["creature"]["slug"] == "ark"
    assert snap["total_initial_count"] == len(snap["monsters"])
    assert snap["total_initial_count"] >= 1
    assert snap["initiative"]["first_actor"] == "player"
    assert snap["monsters"][0]["alive"] is True
    assert snap["monsters"][0]["ac"] == 4

    # Badders have canonical 1E Dexterity 18 and out-react a DX 17 explorer
    badder_snap = start_combat(game_data, "badder", character=fast_char, rng=random.Random(42))
    assert badder_snap["total_initial_count"] >= 3
    assert badder_snap["initiative"]["enemy_dexterity"] == 18
    assert badder_snap["initiative"]["first_actor"] == "monster"

    slow_char = _make_character(game_data, dx=6)
    snap2 = start_combat(game_data, "brutorz", character=slow_char, wild=True, rng=random.Random(42))
    assert snap2["initiative"]["first_actor"] == "monster"
    assert snap2["encounter"]["wild"] is True


def test_player_weapon_attack_fatigue_and_ammo(game_data):
    # PS 17 gives 2 points of fatigue relief (17 - 15) and +2 melee damage
    char = _make_character(game_data, dx=16, ps=17)
    sword = EquippedWeapon(
        id="two-handed-sword",
        name="Two-Handed Sword",
        weapon_class=3,
        damage_dice="1d10",
        is_ranged=False,
        is_powered=False,
        fatigue_key="Sword, Two-handed",
    )
    # Round 11 has -1 fatigue for Two-handed Sword; PS 17 relief (-2) reduces fatigue to 0
    assert compute_weapon_fatigue_penalty(game_data, sword, melee_round=11, physical_strength=17) == 0
    # Round 14 has -4 fatigue; PS 17 relief (-2) leaves fatigue 2
    assert compute_weapon_fatigue_penalty(game_data, sword, melee_round=14, physical_strength=17) == 2

    # Powered weapon incurs 0 fatigue even at round 19
    laser = EquippedWeapon(
        id="laser-pistol",
        name="Laser Pistol",
        weapon_class=13,
        damage_dice="5d6",
        is_ranged=True,
        is_powered=True,
        shots_remaining=1,
        max_shots=10,
    )
    assert compute_weapon_fatigue_penalty(game_data, laser, melee_round=19, physical_strength=8) == 0

    res1 = resolve_player_weapon_attack(
        game_data, char, laser, target_ac=8, target_hp=50, melee_round=19, rng=random.Random(3)
    )
    assert res1["fatigue_penalty"] == 0
    assert res1["shots_remaining"] == 0
    assert res1["ps_damage_mod"] == 0  # ranged weapon does not add PS damage

    # Now out of ammo
    empty_laser = laser.model_copy(update={"shots_remaining": 0})
    res_empty = resolve_player_weapon_attack(
        game_data, char, empty_laser, target_ac=8, target_hp=50, rng=random.Random(3)
    )
    assert res_empty["can_attack"] is False
    assert res_empty["out_of_ammo"] is True
    assert res_empty["damage"] == 0


def test_player_mental_attack_damaging_and_utility(game_data):
    # MS 18 vs MS 3 is Auto-Hit ("A")
    psion = _make_character(game_data, ms=18)
    dmg_res = resolve_player_mental_attack(
        game_data, psion, "Mental Blast", target_ms=3, target_hp=30, rng=random.Random(10)
    )
    assert dmg_res["auto_hit"] is True
    assert dmg_res["hit"] is True
    assert dmg_res["is_damaging"] is True
    assert len(dmg_res["damage_rolls"]) == 3
    assert 3 <= dmg_res["damage"] <= 18
    assert dmg_res["new_target_hp"] == 30 - dmg_res["damage"]

    util_res = resolve_player_mental_attack(
        game_data, psion, "Telepathy", target_ms=3, target_hp=30, rng=random.Random(10)
    )
    assert util_res["hit"] is True
    assert util_res["is_damaging"] is False
    assert util_res["damage"] == 0
    assert util_res["new_target_hp"] == 30
    assert "utility" in util_res["effect_note"].lower()

    # MS 3 vs MS 18 is No Effect ("NE")
    weak = _make_character(game_data, ms=3)
    ne_res = resolve_player_mental_attack(
        game_data, weak, "Mental Blast", target_ms=18, target_hp=30, rng=random.Random(10)
    )
    assert ne_res["no_effect"] is True
    assert ne_res["hit"] is False
    assert ne_res["damage"] == 0


def test_monster_turn_matrix2_hazards_and_morale(game_data):
    ert = get_creature(game_data, "ert")
    assert ert is not None
    # 2 of 2 alive -> no morale check; find a seed where at least one Ert hits and triggers poison
    hit_with_poison = False
    for seed in range(50):
        turn = resolve_monster_turn(
            game_data,
            creature=ert,
            living_monsters=[
                {"index": 1, "label": "Ert #1", "alive": True},
                {"index": 2, "label": "Ert #2", "alive": True},
            ],
            total_initial_count=2,
            character_ac=10,
            character_cn=10,
            character_hp=40,
            rng=random.Random(seed),
        )
        assert turn["morale"]["checked"] is False
        if any(a["hit"] and a["poison"] is not None for a in turn["attacks"]):
            hit_with_poison = True
            break
    assert hit_with_poison, "Expected Ert hit to trigger Poison Matrix check"

    # 1 of 4 alive -> morale check triggers (<= 50%)
    saw_hold = False
    saw_retreat = False
    for seed in range(50):
        turn = resolve_monster_turn(
            game_data,
            creature=ert,
            living_monsters=[{"index": 1, "label": "Ert #1", "alive": True}],
            total_initial_count=4,
            character_ac=6,
            character_cn=12,
            character_hp=40,
            rng=random.Random(seed),
        )
        assert turn["morale"]["checked"] is True
        if turn["morale"]["retreated"]:
            saw_retreat = True
            assert turn["attacks"] == []
            assert turn["total_damage"] == 0
        else:
            saw_hold = True
            assert len(turn["attacks"]) == 1
        if saw_hold and saw_retreat:
            break
    assert saw_hold and saw_retreat


def test_combat_aftermath_xp_and_salvage(game_data):
    res = resolve_combat_aftermath(
        game_data,
        defeated_max_hps=[18, 22, 15],
        roll_salvage_loot=True,
        rng=random.Random(99),
    )
    assert res["xp_awarded"] == 55
    assert res["defeated_count"] == 3
    assert res["salvage"] is not None
    assert 1 <= res["salvage"]["roll"] <= 100

    res_no_loot = resolve_combat_aftermath(
        game_data,
        defeated_max_hps=[10],
        roll_salvage_loot=False,
    )
    assert res_no_loot["xp_awarded"] == 10
    assert res_no_loot["salvage"] is None


# --- 4. Full End-to-End FastAPI Route Coverage ---


def test_combat_api_routes_end_to_end(client: TestClient, game_data):
    # 1. GET /api/combat/outfitter
    resp = client.get("/api/combat/outfitter")
    assert resp.status_code == 200
    catalog = resp.json()
    assert len(catalog["primitive_weapons"]) == 16
    assert len(catalog["medical_items"]) == 3

    # Create and save a character via /api/characters
    sheet = _make_character(
        game_data,
        name="Vex",
        dx=16,
        ps=16,
        cn=12,
        ms=15,
        max_hp=40,
        current_hp=20,
        domars=300,
        inventory=[InventoryItem(name="Medi-Kit", quantity=1)],
    )
    save_resp = client.post("/api/characters", json={"character": sheet.model_dump(mode="json")})
    assert save_resp.status_code == 201
    char_id = save_resp.json()["id"]

    # 2. POST /api/combat/equip (buy bow, armor, shield)
    eq_w = client.post(
        "/api/combat/equip",
        json={"char_id": char_id, "action": "equip_weapon", "item_id": "bow", "spend_domars": True},
    )
    assert eq_w.status_code == 200
    assert eq_w.json()["domars"] == 225
    assert eq_w.json()["equipped_weapons"][0]["shots_remaining"] == 15

    eq_a = client.post(
        "/api/combat/equip",
        json={"char_id": char_id, "action": "equip_armor", "item_id": "cured-hide-armor", "spend_domars": True},
    )
    assert eq_a.status_code == 200
    assert eq_a.json()["domars"] == 75
    assert eq_a.json()["armor_class"] == 6

    eq_s = client.post(
        "/api/combat/equip",
        json={"char_id": char_id, "action": "toggle_shield", "spend_domars": True},
    )
    assert eq_s.status_code == 200
    assert eq_s.json()["domars"] == 25
    assert eq_s.json()["armor_class"] == 5

    # Insufficient Domars returns 400
    eq_fail = client.post(
        "/api/combat/equip",
        json={"char_id": char_id, "action": "equip_weapon", "item_id": "crossbow", "spend_domars": True},
    )
    assert eq_fail.status_code == 400

    # 3. POST /api/combat/heal
    heal_resp = client.post(
        "/api/combat/heal",
        json={"char_id": char_id, "mode": "medi_kit", "seed": 11},
    )
    assert heal_resp.status_code == 200
    heal_data = heal_resp.json()
    assert heal_data["healed"] > 0
    assert heal_data["current_hp"] == heal_data["character"]["current_hp"]

    # 4. POST /api/combat/start
    start_resp = client.post(
        "/api/combat/start",
        json={"creature_slug": "ark", "char_id": char_id, "seed": 42},
    )
    assert start_resp.status_code == 200
    combat_state = start_resp.json()
    assert combat_state["creature"]["slug"] == "ark"
    assert combat_state["character"]["id"] == char_id
    assert combat_state["initiative"]["first_actor"] == "player"

    # 5. POST /api/combat/player-attack (persists ammo decrement on bow)
    atk_resp = client.post(
        "/api/combat/player-attack",
        json={
            "char_id": char_id,
            "weapon_id": "bow",
            "target_ac": combat_state["monsters"][0]["ac"],
            "target_hp": combat_state["monsters"][0]["max_hp"],
            "melee_round": 1,
            "seed": 5,
        },
    )
    assert atk_resp.status_code == 200
    assert atk_resp.json()["shots_remaining"] == 14

    # Verify ammo persisted on character sheet
    fetched = client.get(f"/api/characters/{char_id}").json()
    assert fetched["equipped_weapons"][0]["shots_remaining"] == 14

    # 6. POST /api/combat/player-mental
    ment_resp = client.post(
        "/api/combat/player-mental",
        json={
            "char_id": char_id,
            "mutation_name": "Mental Blast",
            "target_ms": 10,
            "target_hp": 25,
            "seed": 7,
        },
    )
    assert ment_resp.status_code == 200
    assert ment_resp.json()["is_damaging"] is True

    # 7. POST /api/combat/monster-turn
    mon_resp = client.post(
        "/api/combat/monster-turn",
        json={
            "creature_slug": "ark",
            "living_monsters": combat_state["monsters"][:2],
            "total_initial_count": combat_state["total_initial_count"],
            "char_id": char_id,
            "seed": 13,
        },
    )
    assert mon_resp.status_code == 200
    assert "morale" in mon_resp.json()
    assert "log_lines" in mon_resp.json()

    # 8. POST /api/combat/aftermath (persists XP, remaining HP, salvage item)
    defeated_hps = [m["max_hp"] for m in combat_state["monsters"]]
    aft_resp = client.post(
        "/api/combat/aftermath",
        json={
            "defeated_max_hps": defeated_hps,
            "char_id": char_id,
            "remaining_hp": 18,
            "roll_salvage": True,
            "save_to_character": True,
            "seed": 21,
        },
    )
    assert aft_resp.status_code == 200
    aft = aft_resp.json()
    assert aft["saved"] is True
    assert aft["xp_awarded"] == sum(defeated_hps)
    assert aft["character"]["xp"] == sum(defeated_hps)
    assert aft["character"]["current_hp"] == 18
    assert len(aft["character"]["inventory"]) == 1
