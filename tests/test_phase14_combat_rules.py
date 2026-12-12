"""Phase 14 tests: 1978 Gamma World 1E combat & equipment rules fidelity fixes."""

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
    _parse_creature_dexterity,
    parse_creature_combat_profile,
    resolve_companion_robot_turn,
    resolve_inventory_item_use,
    resolve_monster_turn,
    resolve_player_mental_attack,
    resolve_player_physical_power,
    resolve_player_weapon_attack,
    start_combat,
)
from app.engine.combat_catalog import (
    compute_character_combat_modifiers,
    get_artifact_combat_rule,
    get_equipped_armor_energy_absorption,
)
from app.engine.creatures import get_creature
from app.engine.data_store import load_game_data
from app.engine.equipment import (
    compute_armor_class,
    equip_item_on_character,
    heal_character,
)
from app.engine.workshop import build_combat_creature_from_robot
from app.server.app import create_app
from app.server.config import APP_ROOT, REPO_ROOT, Settings


@pytest.fixture(scope="module")
def game_data():
    return load_game_data(REPO_ROOT / "data")


@pytest.fixture()
def client(tmp_path: Path):
    settings = Settings(
        app_root=APP_ROOT,
        repo_root=REPO_ROOT,
        data_dir=REPO_ROOT / "data",
        web_dir=REPO_ROOT / "web",
        characters_dir=tmp_path / "characters",
        legacy_characters_dir=tmp_path / "legacy_empty",
        images_dir=REPO_ROOT / "assets" / "images",
    )
    app = create_app(settings=settings)
    with TestClient(app) as tc:
        yield tc


def _make_character(
    game_data,
    *,
    name: str = "Kestrel",
    ms: int = 16,
    in_score: int = 12,
    dx: int = 16,
    ch: int = 10,
    cn: int = 12,
    ps: int = 16,
    max_hp: int = 50,
    current_hp: int = 30,
    armor_class: int = 10,
    domars: int = 500,
    inventory: list[InventoryItem] | None = None,
    physical_mutations: list[MutationEntry] | None = None,
    mental_mutations: list[MutationEntry] | None = None,
    equipped_armor: EquippedArmor | None = None,
    equipped_weapons: list[EquippedWeapon] | None = None,
    active_hazards: list[dict] | None = None,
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
        armor_class=armor_class,
        domars=domars,
        inventory=inventory or [],
        physical_mutations=physical_mutations or [],
        mental_mutations=mental_mutations or [],
        equipped_armor=equipped_armor,
        equipped_weapons=equipped_weapons or [],
        active_hazards=active_hazards or [],
    )


# --- 1. Medi-Kit Inventory Requirement & Fallen Rest Guard ---


def test_medi_kit_inventory_requirement_consumption_and_override(game_data):
    no_kit = _make_character(game_data, current_hp=20, max_hp=50, inventory=[])
    with pytest.raises(ValueError, match="Requires a Medi-Kit in inventory"):
        heal_character(no_kit, "medi_kit", rng=random.Random(7))

    # Referee override bypasses inventory requirement
    override_res = heal_character(
        no_kit, "medi_kit", rng=random.Random(7), referee_override=True
    )
    assert override_res["healed"] > 0
    assert override_res["medi_kit_consumed"] is False
    assert override_res["referee_override"] is True

    # Two Medi-Kits: first decrements quantity 2 -> 1, second removes slot
    with_kits = _make_character(
        game_data,
        current_hp=15,
        max_hp=50,
        inventory=[InventoryItem(name="Medi-Kit", quantity=2)],
    )
    r1 = heal_character(with_kits, "medi_kit", rng=random.Random(3))
    assert r1["medi_kit_consumed"] is True
    assert len(with_kits.inventory) == 1
    assert with_kits.inventory[0].quantity == 1

    r2 = heal_character(with_kits, "medi_kit", rng=random.Random(4))
    assert r2["medi_kit_consumed"] is True
    assert with_kits.inventory == []

    # Case-insensitive aliases: "medikit" and "Medical Kit"
    alias_char = _make_character(
        game_data,
        current_hp=20,
        max_hp=50,
        inventory=[InventoryItem(name="Field Medical Kit", quantity=1)],
    )
    r_alias = heal_character(alias_char, "medi_kit", rng=random.Random(5))
    assert r_alias["medi_kit_consumed"] is True
    assert alias_char.inventory == []


def test_rest_day_fallen_and_fatal_hazard_guard(game_data):
    fallen = _make_character(game_data, current_hp=0, max_hp=40)
    with pytest.raises(ValueError, match="Fallen explorers at 0 HP or with fatal hazards"):
        heal_character(fallen, "rest_day", rng=random.Random(1))

    neg_hp = _make_character(game_data, current_hp=-5, max_hp=40)
    with pytest.raises(ValueError, match="Fallen explorers at 0 HP or with fatal hazards"):
        heal_character(neg_hp, "rest_day", rng=random.Random(1))

    for hazard in (
        {"kind": "radiation", "fatal": True},
        {"kind": "radiation", "note": "radiation_fatal"},
        {"kind": "poison", "lethal_expired": True},
    ):
        doomed = _make_character(
            game_data,
            current_hp=20,
            max_hp=40,
            active_hazards=[hazard],
        )
        with pytest.raises(ValueError, match="Fallen explorers at 0 HP or with fatal hazards"):
            heal_character(doomed, "rest_day", rng=random.Random(1))


def test_heal_api_medi_kit_consumption_override_and_fallen_guard(client: TestClient, game_data):
    sheet = _make_character(
        game_data,
        name="Triage",
        current_hp=15,
        max_hp=50,
        inventory=[InventoryItem(name="Medikit", quantity=1)],
    )
    saved = client.post("/api/characters", json={"character": sheet.model_dump(mode="json")})
    assert saved.status_code == 201
    char_id = saved.json()["id"]

    # First Medi-Kit heals and consumes the item from saved inventory
    resp1 = client.post("/api/combat/heal", json={"char_id": char_id, "mode": "medi_kit", "seed": 9})
    assert resp1.status_code == 200
    body1 = resp1.json()
    assert body1["medi_kit_consumed"] is True
    assert body1["character"]["inventory"] == []

    # Second Medi-Kit without override returns 400
    resp2 = client.post("/api/combat/heal", json={"char_id": char_id, "mode": "medi_kit", "seed": 9})
    assert resp2.status_code == 400
    assert "Requires a Medi-Kit in inventory" in resp2.json()["detail"]

    # Referee override succeeds without inventory item
    resp3 = client.post(
        "/api/combat/heal",
        json={"char_id": char_id, "mode": "medi_kit", "referee_override": True, "seed": 9},
    )
    assert resp3.status_code == 200
    assert resp3.json()["referee_override"] is True

    # Fallen explorer at 0 HP blocked from rest_day via API
    client.put(f"/api/characters/{char_id}", json={"current_hp": 0})
    resp_fallen = client.post("/api/combat/heal", json={"char_id": char_id, "mode": "rest_day", "seed": 1})
    assert resp_fallen.status_code == 400
    assert "Fallen explorers" in resp_fallen.json()["detail"]


# --- 2. Heightened Dexterity Natural AC Preserved ---


def test_heightened_dexterity_natural_ac_preserved_on_weapon_equip(game_data):
    hd_mut = [MutationEntry(name="Heightened Dexterity", category=MutationCategory.PHYSICAL)]
    assert compute_armor_class(None, False, hd_mut) == 4
    assert compute_armor_class(None, True, hd_mut) == 3

    sheet = _make_character(
        game_data,
        armor_class=4,
        physical_mutations=hd_mut,
    )
    # Equipping an unrelated weapon must NEVER degrade AC from 4 to 10
    armed = equip_item_on_character(sheet, game_data, "club", "equip_weapon")
    assert armed.armor_class == 4

    # Equipping Furs or Skins (AC 8) keeps better natural AC 4
    furred = equip_item_on_character(armed, game_data, "furs-or-skins", "equip_armor")
    assert furred.armor_class == 4

    # Toggling shield improves AC 4 -> AC 3
    shielded = equip_item_on_character(furred, game_data, None, "toggle_shield")
    assert shielded.armor_class == 3

    # Equipping Powered Attack Armor (AC 1) + shield clamps at AC 1
    powered = equip_item_on_character(shielded, game_data, "powered-attack-armor", "equip_armor")
    assert powered.armor_class == 1

    # Unequipping armor and shield returns cleanly to natural AC 4
    unarmored = equip_item_on_character(powered, game_data, None, "unequip_armor")
    assert unarmored.armor_class == 3
    bare = equip_item_on_character(unarmored, game_data, None, "toggle_shield")
    assert bare.armor_class == 4


# --- 3. Enemy Dexterity Parsed for Initiative ---


def test_enemy_dexterity_parsed_and_applied_to_initiative(game_data):
    badder = get_creature(game_data, "badder")
    warrior = get_creature(game_data, "android-warrior")
    ert = get_creature(game_data, "ert")
    assert badder is not None and warrior is not None and ert is not None

    assert _parse_creature_dexterity(badder) == 18
    assert _parse_creature_dexterity(warrior) == 18
    assert _parse_creature_dexterity(ert) == 10

    # Explicit formats in custom creatures
    assert _parse_creature_dexterity({"description": "Has a Dexterity of 18."}) == 18
    assert _parse_creature_dexterity({"description": "Fast hunter (DX 17)."}) == 17
    assert _parse_creature_dexterity({"special_abilities": [{"name": "Speed", "description": "Dexterity 15"}]}) == 15
    assert _parse_creature_dexterity({"description": "Its dexterity is 16 in combat."}) == 16
    assert _parse_creature_dexterity({"combat_profile": {"dexterity": 17}}) == 17

    # DX 17 explorer vs DX 18 Badder -> Badder wins initiative with enemy_dx_bonus=+3
    fast_explorer = _make_character(game_data, dx=17)
    snap = start_combat(game_data, "badder", character=fast_explorer, rng=random.Random(10))
    init = snap["initiative"]
    assert init["enemy_dexterity"] == 18
    assert init["monster_dx"] == 18
    assert init["enemy_dx_bonus"] == 3
    assert init["first_actor"] == "monster"

    # Standard DX 10 enemy vs DX 12 explorer -> explorer acts first, enemy_dx_bonus=0
    avg_explorer = _make_character(game_data, dx=12)
    snap_ert = start_combat(game_data, "ert", character=avg_explorer, rng=random.Random(10))
    assert snap_ert["initiative"]["enemy_dexterity"] == 10
    assert snap_ert["initiative"]["enemy_dx_bonus"] == 0
    assert snap_ert["initiative"]["first_actor"] == "player"


# --- 4. Morale — Androids & Fearless Units Never Retreat ---


def test_androids_robots_and_fearless_units_never_retreat(game_data):
    warrior = get_creature(game_data, "android-warrior")
    blaash = get_creature(game_data, "blaash")
    parn = get_creature(game_data, "parn")
    assert warrior is not None and blaash is not None and parn is not None

    custom_robot = build_combat_creature_from_robot(
        {"name": "Warbot Alpha", "armor_class": 1, "hit_points": 120, "energy_screen_hp": 50},
        slug="warbot-alpha",
    )
    fearless_custom = {
        "slug": "berzerk-hound",
        "name": "Berzerk Hound",
        "stats": {"armor_class": "6", "hit_dice": "3"},
        "description": "A rabid hound that will never retreat and fights with no morale.",
        "special_abilities": [],
    }

    for creature in (warrior, blaash, parn, custom_robot, fearless_custom):
        for seed in range(25):
            turn = resolve_monster_turn(
                game_data,
                creature=creature,
                living_monsters=[{"index": 1, "label": f"{creature['name']} #1", "alive": True}],
                total_initial_count=4,  # <= 50% triggers morale check
                character_ac=6,
                character_cn=12,
                character_hp=100,
                rng=random.Random(seed),
            )
            assert turn["morale"]["retreated"] is False
            assert turn["morale"]["outcome"] == "fearless_holds"
            assert turn["morale"]["fearless"] is True
            assert len(turn["attacks"]) >= 1
            assert any("never retreats" in line.lower() for line in turn["log_lines"])


# --- 5. Powered Armor Per-Turn Energy Absorption ---


def test_powered_armor_per_turn_energy_absorption(game_data):
    assert get_artifact_combat_rule("powered-battle-armor")["energy_absorption_per_turn"] == 30
    assert get_artifact_combat_rule("powered-attack-armor")["energy_absorption_per_turn"] == 40
    assert get_artifact_combat_rule("powered-assault-armor")["energy_absorption_per_turn"] == 50

    battle_armor = EquippedArmor(
        id="powered-battle-armor",
        name="Powered Battle Armor",
        base_ac=2,
        is_powered=True,
    )
    assert get_equipped_armor_energy_absorption(battle_armor) == 30

    char = _make_character(game_data, equipped_armor=battle_armor)
    mods = compute_character_combat_modifiers(char)
    assert mods["energy_absorption_per_turn"] == 30

    # Custom enemy firing two 5d6 Laser beams per turn (energy attack)
    laser_bot = {
        "slug": "test-laser-turret",
        "name": "Laser Turret",
        "stats": {"armor_class": "4", "hit_dice": "15"},
        "combat_profile": {
            "armor_class": 4,
            "hit_dice": 15,
            "mental_strength": 18,
            "morale": 12,
            "attack_mode": "all",
            "attacks": [
                {
                    "name": "Twin Laser Cannon",
                    "count": 2,
                    "damage_dice": "5d6",
                    "attack_type": "ranged",
                    "flavor_kind": "laser",
                }
            ],
            "immunities": [],
            "resistances": [],
        },
    }

    # Find a seed where BOTH laser beams hit and exceed 30 total damage so we test cap & Force Field order
    verified_energy = False
    for seed in range(100):
        turn = resolve_monster_turn(
            game_data,
            creature=laser_bot,
            living_monsters=[{"index": 1, "label": "Laser Turret #1", "alive": True}],
            total_initial_count=1,
            character_ac=10,
            character_cn=12,
            character_hp=100,
            force_field_hp=20,
            equipped_armor=battle_armor,
            rng=random.Random(seed),
        )
        hits = [a for a in turn["attacks"] if a["hit"]]
        total_raw = sum(a["raw_damage"] for a in hits)
        if len(hits) == 2 and total_raw > 30:
            verified_energy = True
            # Powered Armor absorbs first up to 30 HP/turn BEFORE Force Field / HP
            assert turn["energy_absorption_per_turn"] == 30
            assert turn["armor_energy_absorbed"] == 30
            assert turn["remaining_energy_absorption"] == 0
            overflow = total_raw - 30
            expected_ff = min(20, overflow)
            expected_hp_dmg = overflow - expected_ff
            assert turn["force_field_absorbed"] == expected_ff
            assert turn["total_damage"] == expected_hp_dmg
            assert any("Powered Armor" in a["mechanics_line"] for a in hits)
            break
    assert verified_energy

    # Physical melee attack (e.g. Brutorz kick/bite) is NOT absorbed by energy absorption
    brutorz = get_creature(game_data, "brutorz")
    assert brutorz is not None
    for seed in range(40):
        turn_phys = resolve_monster_turn(
            game_data,
            creature=brutorz,
            living_monsters=[{"index": 1, "label": "Brutorz #1", "alive": True}],
            total_initial_count=1,
            character_ac=10,
            character_cn=12,
            character_hp=100,
            equipped_armor=battle_armor,
            rng=random.Random(seed),
        )
        if any(a["hit"] for a in turn_phys["attacks"]):
            assert turn_phys["armor_energy_absorbed"] == 0
            assert turn_phys["remaining_energy_absorption"] == 30
            assert turn_phys["total_damage"] > 0
            break


# --- 6. Custom Enemy Robot Energy Screens ---


def test_custom_enemy_robot_energy_screen_initialization_and_absorption(game_data):
    robot = build_combat_creature_from_robot(
        {
            "name": "Aegis Warbot",
            "armor_class": 1,
            "hit_points": 200,
            "energy_screen_hp": 100,
            "weapons": ["Laser Battery"],
        },
        slug="aegis-warbot",
    )
    snap = start_combat(
        game_data,
        "aegis-warbot",
        character=_make_character(game_data),
        custom_creature=robot,
        rng=random.Random(42),
    )
    assert snap["monsters"][0]["energy_screen_hp"] == 100
    assert snap["monsters"][0]["energy_screen_max_hp"] == 100

    # Also detect "energy screen" text in armor/features when numeric field omitted
    text_screen_bot = {
        "slug": "screen-drone",
        "name": "Screen Drone",
        "armor": "Alloyed plating with 60 HP Energy Screen",
        "stats": {"armor_class": "2", "hit_dice": "10", "number_appearing": "1"},
        "description": "Security drone.",
        "special_abilities": [],
    }
    snap_txt = start_combat(
        game_data, "screen-drone", custom_creature=text_screen_bot, rng=random.Random(1)
    )
    assert snap_txt["monsters"][0]["energy_screen_hp"] == 60
    assert snap_txt["monsters"][0]["energy_screen_max_hp"] == 60

    # 1. Player weapon attack absorbed by Energy Screen before chassis HP
    shooter = _make_character(game_data, dx=18)
    blaster = EquippedWeapon(
        id="mark-v-blaster",
        name="Mark V Blaster",
        weapon_class=14,
        damage_dice="7d6",
        is_ranged=True,
        is_powered=True,
        shots_remaining=5,
        max_shots=5,
    )
    saw_partial = False
    for seed in range(50):
        res = resolve_player_weapon_attack(
            game_data,
            shooter,
            blaster,
            target_ac=10,
            target_hp=100,
            target_energy_screen_hp=15,
            rng=random.Random(seed),
        )
        if res["hit"] and res["damage"] > 15:
            saw_partial = True
            assert res["screen_absorbed"] == 15
            assert res["target_new_energy_screen_hp"] == 0
            assert res["new_target_hp"] == 100 - (res["damage"] - 15)
            break
    assert saw_partial

    # 2. Physical mutation AoE (Sonic Attack Ability) absorbs through per-monster energy_screen_hp
    sonic_char = _make_character(
        game_data,
        physical_mutations=[MutationEntry(name="Sonic Attack Ability", category=MutationCategory.PHYSICAL)],
    )
    phys_res = resolve_player_physical_power(
        game_data,
        sonic_char,
        "Sonic Attack Ability",
        target_ac=8,
        target_hp=100,
        living_monsters=[
            {"index": 1, "current_hp": 100, "energy_screen_hp": 30, "alive": True},
        ],
        rng=random.Random(7),
    )
    assert phys_res["hit"] is True
    assert phys_res["screen_absorbed"] == phys_res["damage"]
    assert phys_res["affected_monsters"][0]["new_hp"] == 100
    assert phys_res["affected_monsters"][0]["new_energy_screen_hp"] == 30 - phys_res["damage"]

    # 3. Mental attack (non-immune shielded target) absorbs through Energy Screen
    psion = _make_character(game_data, ms=18)
    ment_res = resolve_player_mental_attack(
        game_data,
        psion,
        "Mental Blast",
        target_ms=3,
        target_hp=80,
        target_energy_screen_hp=25,
        rng=random.Random(5),
    )
    assert ment_res["hit"] is True
    assert ment_res["screen_absorbed"] == ment_res["damage"]
    assert ment_res["target_new_energy_screen_hp"] == 25 - ment_res["damage"]
    assert ment_res["new_target_hp"] == 80

    # 4. Inventory throwable grenade absorbs through Energy Screen on living_monsters
    grenadier = _make_character(
        game_data,
        inventory=[InventoryItem(name="Fragmentation Grenade", quantity=1)],
    )
    inv_res, _ = resolve_inventory_item_use(
        game_data,
        grenadier,
        inventory_index=0,
        target_ac=8,
        target_hp=100,
        living_monsters=[
            {"index": 1, "current_hp": 100, "energy_screen_hp": 50, "alive": True},
        ],
        rng=random.Random(3),
    )
    assert inv_res["screen_absorbed"] > 0
    assert inv_res["affected_monsters"][0]["new_hp"] == 100
    assert inv_res["affected_monsters"][0]["new_energy_screen_hp"] == 50 - inv_res["screen_absorbed"]

    # 5. Companion robot attack absorbs through enemy Energy Screen
    companion = {
        "name": "Servo-9",
        "tier": "security",
        "status": "active",
        "armor_class": 2,
        "hit_dice": 12,
        "max_hp": 60,
        "current_hp": 60,
        "energy_screen_hp": 0,
        "energy_screen_max_hp": 0,
        "quarter_hp_threshold": 15,
        "features": ["sensor_targeting"],
        "attacks": [
            {
                "name": "Laser Carbine",
                "damage_dice": "3d6",
                "attack_type": "ranged",
                "flavor_kind": "laser",
                "stun_turns": 0,
            }
        ],
    }
    saw_comp_hit = False
    for seed in range(30):
        comp_res = resolve_companion_robot_turn(
            game_data,
            companion_robot=companion,
            living_monsters=[
                {"index": 1, "label": "Aegis Warbot", "hp": 200, "ac": 10, "energy_screen_hp": 40, "alive": True}
            ],
            rng=random.Random(seed),
        )
        if comp_res["hit"]:
            saw_comp_hit = True
            assert comp_res["screen_absorbed"] == comp_res["damage"]
            assert comp_res["target_new_energy_screen_hp"] == 40 - comp_res["damage"]
            assert comp_res["target_new_hp"] == 200
            break
    assert saw_comp_hit


# --- 7. Damaged Equipped Artifact Malfunction Check & Creature Special Attacks Audit ---


def test_damaged_equipped_weapon_malfunction_check_and_api(client: TestClient, game_data):
    char = _make_character(game_data, dx=18)
    broken_laser = EquippedWeapon(
        id="laser-pistol",
        name="Laser Pistol",
        weapon_class=13,
        damage_dice="5d6",
        is_ranged=True,
        is_powered=True,
        shots_remaining=10,
        max_shots=10,
        notes="Salvaged relic · Condition: Obviously Broken (0% works).",
    )
    # With check_malfunction=True and 0% condition -> guaranteed malfunction, no ammo spent
    mal_res = resolve_player_weapon_attack(
        game_data,
        char,
        broken_laser,
        target_ac=10,
        target_hp=40,
        check_malfunction=True,
        rng=random.Random(1),
    )
    assert mal_res["malfunctioned"] is True
    assert mal_res["condition_label"] == "Obviously Broken"
    assert mal_res["condition_chance"] == 0
    assert mal_res["hit"] is False
    assert mal_res["damage"] == 0
    assert mal_res["shots_remaining"] == 10

    # Poor condition (20% works): across seeds, produces both malfunction and functioning attacks
    poor_laser = broken_laser.model_copy(
        update={"notes": "Salvaged relic · Condition: Poor (20% works)."}
    )
    saw_mal = False
    saw_ok = False
    for seed in range(50):
        r = resolve_player_weapon_attack(
            game_data,
            char,
            poor_laser,
            target_ac=10,
            target_hp=40,
            check_malfunction=True,
            rng=random.Random(seed),
        )
        if r["malfunctioned"]:
            saw_mal = True
        else:
            saw_ok = True
        if saw_mal and saw_ok:
            break
    assert saw_mal and saw_ok

    # Wire check_malfunction + target_energy_screen_hp via /api/combat/player-attack
    api_resp = client.post(
        "/api/combat/player-attack",
        json={
            "character": char.model_dump(mode="json"),
            "weapon": broken_laser.model_dump(mode="json"),
            "target_ac": 10,
            "target_hp": 40,
            "target_energy_screen_hp": 25,
            "check_malfunction": True,
            "seed": 1,
        },
    )
    assert api_resp.status_code == 200
    api_data = api_resp.json()
    assert api_data["malfunctioned"] is True
    assert api_data["target_new_energy_screen_hp"] == 25


def test_parse_creature_combat_profile_special_attacks_audit():
    # Creature without pre-built combat_profile: special attacks must map to structured types & riders
    custom_beast = {
        "slug": "rad-stalker",
        "name": "Rad Stalker",
        "stats": {"armor_class": "5", "hit_dice": "6"},
        "description": "A mutant predator with Mental Strength 15 and Dexterity of 16.",
        "special_abilities": [
            {
                "name": "Radiated Eyes",
                "description": "Fires an intensity 14 radiation beam from its eyes up to 10m.",
            },
            {
                "name": "Venomous Spores",
                "description": "Releases a cloud of poisonous spores (intensity 12 paralytic poison).",
            },
            {
                "name": "Mental Blast",
                "description": "Unleashes a 3d6 psychic mental blast every other turn.",
            },
            {
                "name": "Electrical Generation",
                "description": "Discharges a 3d6 electrical shock arc at foes.",
            },
        ],
    }
    profile = parse_creature_combat_profile(custom_beast)
    assert profile["dexterity"] == 16
    assert profile["mental_strength"] == 15
    by_name = {a["name"]: a for a in profile["attacks"]}

    assert by_name["Radiated Eyes"]["attack_type"] == "ranged"
    assert by_name["Radiated Eyes"]["flavor_kind"] == "radiation"
    assert by_name["Radiated Eyes"]["radiation_intensity"] == 14

    assert by_name["Venomous Spores"]["attack_type"] == "ranged"
    assert by_name["Venomous Spores"]["flavor_kind"] == "spore"
    assert by_name["Venomous Spores"]["poison_intensity"] == 12
    assert by_name["Venomous Spores"]["poison_paralytic"] is True

    assert by_name["Mental Blast"]["attack_type"] == "mental"
    assert by_name["Mental Blast"]["flavor_kind"] == "psychic"
    assert by_name["Mental Blast"]["mental_attack_ms"] == 15
    assert by_name["Mental Blast"]["damage_dice"] == "3d6"

    assert by_name["Electrical Generation"]["flavor_kind"] == "energy"
    assert by_name["Electrical Generation"]["damage_dice"] == "3d6"
