"""Comprehensive tests for Phase 8 Combat Overhaul: flavor narration, structured profiles,
Force Field absorption, target immunities, and usable combat inventory.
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
    EquippedWeapon,
    InventoryItem,
    compute_derived_modifiers,
)
from app.engine.combat import (
    get_usable_combat_inventory,
    parse_creature_combat_profile,
    resolve_monster_turn,
    resolve_player_mental_attack,
    resolve_player_weapon_attack,
    start_combat,
)
from app.engine.combat_flavor import (
    INVENTORY_USE_TEMPLATES,
    MONSTER_CARAPACE_DEFLECT_TEMPLATES,
    MONSTER_FLAVOR_KINDS,
    MONSTER_FORCE_FIELD_FULL_TEMPLATES,
    MONSTER_FORCE_FIELD_SHATTER_TEMPLATES,
    MONSTER_HIT_TEMPLATES,
    MONSTER_MISS_TEMPLATES,
    MORALE_BREAK_TEMPLATES,
    MORALE_HOLD_TEMPLATES,
    PLAYER_MENTAL_TEMPLATES,
    PLAYER_WEAPON_AMMO_EMPTY_TEMPLATES,
    PLAYER_WEAPON_FATIGUE_TEMPLATES,
    PLAYER_WEAPON_HEAVY_TEMPLATES,
    PLAYER_WEAPON_HIT_TEMPLATES,
    PLAYER_WEAPON_IMMUNE_TEMPLATES,
    PLAYER_WEAPON_INSTANT_DEATH_TEMPLATES,
    PLAYER_WEAPON_KILL_TEMPLATES,
    PLAYER_WEAPON_MISS_TEMPLATES,
    WEAPON_KINDS,
    classify_mental_power,
    classify_weapon_kind,
    narrate_inventory_use,
    narrate_monster_attack,
    narrate_monster_morale,
    narrate_player_mental_attack,
    narrate_player_weapon_attack,
)
from app.engine.creatures import get_creature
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


def _make_explorer(
    game_data,
    *,
    name: str = "Tarek",
    ms: int = 16,
    dx: int = 16,
    cn: int = 12,
    ps: int = 16,
    max_hp: int = 45,
    current_hp: int = 45,
    domars: int = 50,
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
    )


# --- 1. Combat Flavor Library ---


def test_combat_flavor_template_coverage_and_determinism():
    for kind in WEAPON_KINDS:
        assert len(PLAYER_WEAPON_HIT_TEMPLATES[kind]) >= 6
        assert len(set(PLAYER_WEAPON_HIT_TEMPLATES[kind])) == len(PLAYER_WEAPON_HIT_TEMPLATES[kind])
        assert len(PLAYER_WEAPON_MISS_TEMPLATES[kind]) >= 6
        assert len(set(PLAYER_WEAPON_MISS_TEMPLATES[kind])) == len(PLAYER_WEAPON_MISS_TEMPLATES[kind])

    for group in (
        PLAYER_WEAPON_HEAVY_TEMPLATES,
        PLAYER_WEAPON_KILL_TEMPLATES,
        PLAYER_WEAPON_INSTANT_DEATH_TEMPLATES,
        PLAYER_WEAPON_FATIGUE_TEMPLATES,
        PLAYER_WEAPON_AMMO_EMPTY_TEMPLATES,
        PLAYER_WEAPON_IMMUNE_TEMPLATES,
        MONSTER_CARAPACE_DEFLECT_TEMPLATES,
        MONSTER_FORCE_FIELD_FULL_TEMPLATES,
        MONSTER_FORCE_FIELD_SHATTER_TEMPLATES,
        MORALE_BREAK_TEMPLATES,
        MORALE_HOLD_TEMPLATES,
    ):
        assert len(group) >= 6
        assert len(set(group)) == len(group)

    for mental_cat in (
        "mental_blast",
        "death_field",
        "life_leech",
        "force_field",
        "cryokinesis",
        "pyrokinesis",
        "utility",
        "resist",
        "no_effect",
        "cooldown",
        "defect",
        "immune",
    ):
        assert len(PLAYER_MENTAL_TEMPLATES[mental_cat]) >= 6

    for kind in MONSTER_FLAVOR_KINDS:
        assert len(MONSTER_HIT_TEMPLATES[kind]) >= 6
        assert len(MONSTER_MISS_TEMPLATES[kind]) >= 6

    for inv_cat in ("throwable", "medi_kit", "stim_dose", "equip_weapon", "equip_armor"):
        assert len(INVENTORY_USE_TEMPLATES[inv_cat]) >= 6

    # Classifiers
    assert classify_weapon_kind("Laser Pistol", "laser-pistol") == "laser"
    assert classify_weapon_kind("Mark V Blaster", "mark-v-blaster") == "blaster"
    assert classify_weapon_kind("Black Ray Gun", "black-ray-gun") == "black_ray"
    assert classify_weapon_kind("Vibro Blade", "vibro-blade") == "vibro"
    assert classify_weapon_kind("Fragmentation Grenade") == "grenade"
    assert classify_weapon_kind("Needler") == "needler"
    assert classify_weapon_kind("Battle Axe") == "axe"
    assert classify_weapon_kind("Long Sword") == "blade"
    assert classify_mental_power("Force Field Generation") == "force_field"
    assert classify_mental_power("Mental Blast") == "mental_blast"
    assert classify_mental_power("Telepathy") == "utility"

    # Seeded determinism
    line_a = narrate_player_weapon_attack(
        attacker="Tarek",
        weapon_name="Laser Pistol",
        weapon_id="laser-pistol",
        target="Badder #1",
        hit=True,
        damage=15,
        rng=random.Random(123),
    )
    line_b = narrate_player_weapon_attack(
        attacker="Tarek",
        weapon_name="Laser Pistol",
        weapon_id="laser-pistol",
        target="Badder #1",
        hit=True,
        damage=15,
        rng=random.Random(123),
    )
    assert line_a == line_b
    assert "Tarek" in line_a

    # Variety across seeds
    variants = {
        narrate_monster_attack(
            monster="Yexil",
            attack_name="Eye Laser",
            flavor_kind="laser",
            hit=True,
            damage=18,
            rng=random.Random(s),
        )
        for s in range(30)
    }
    assert len(variants) >= 4

    assert "Yexil" in narrate_monster_morale(creature_name="Yexil", retreated=True, rng=random.Random(1))
    assert "Medi-Kit" in narrate_inventory_use(
        actor="Tarek", item_name="Medi-Kit", usable_type="medi_kit", healed=11, rng=random.Random(2)
    )
    assert "Mental Blast" in narrate_player_mental_attack(
        attacker="Tarek", mutation_name="Mental Blast", target="Sleeth", hit=True, damage=12, rng=random.Random(3)
    )


# --- 2. Structured combat_profile & Backwards Compatibility ---


def test_parse_structured_combat_profile_and_fallback(game_data):
    structured_creature = {
        "name": "Mutant Stalker",
        "slug": "mutant-stalker",
        "stats": {"armor_class": "4", "hit_dice": "6"},
        "description": "A fierce predator.",
        "special_abilities": [],
        "combat_profile": {
            "armor_class": 4,
            "hit_dice": 6,
            "mental_strength": 15,
            "attack_mode": "all",
            "attacks": [
                {
                    "name": "Claws",
                    "count": 2,
                    "damage_dice": "1d6",
                    "attack_type": "melee",
                    "flavor_kind": "claw",
                    "poison_intensity": None,
                    "poison_random": False,
                    "poison_paralytic": False,
                    "radiation_intensity": None,
                    "radiation_random": False,
                    "mental_attack_ms": None,
                    "special_note": None,
                },
                {
                    "name": "Venom Bite",
                    "count": 1,
                    "damage_dice": "2d6",
                    "attack_type": "melee",
                    "flavor_kind": "bite",
                    "poison_intensity": 16,
                    "poison_random": False,
                    "poison_paralytic": True,
                    "radiation_intensity": None,
                    "radiation_random": False,
                    "mental_attack_ms": None,
                    "special_note": "Paralyzes prey",
                },
            ],
            "immunities": ["laser", "POISON"],
            "resistances": ["Laser reflective hide", "Poison immunity"],
            "special_tactics": "Rakes with two claws then bites to paralyze.",
        },
    }

    parsed = parse_creature_combat_profile(structured_creature)
    assert parsed["armor_class"] == 4
    assert parsed["hit_dice"] == 6
    assert parsed["mental_strength"] == 15
    assert parsed["attack_mode"] == "all"
    assert len(parsed["attacks"]) == 2
    assert parsed["attacks"][0]["count"] == 2
    assert parsed["immunities"] == ["laser", "poison"]
    assert parsed["resistances"] == ["Laser reflective hide", "Poison immunity"]
    assert "paralyze" in parsed["special_tactics"].lower()
    # Backwards-compatible summary keys computed from attacks
    assert parsed["damage_dice"] == "1d6"
    assert parsed["poison_intensity"] == 16
    assert parsed["poison_paralytic"] is True
    assert any("Paralytic Poison" in h for h in parsed["hazards"])
    assert "2x Claws" in parsed["attacks_summary"]
    assert "Venom Bite" in parsed["attacks_summary"]

    # Fallback creature without combat_profile synthesizes same structured shape
    legacy_creature = {
        "name": "Legacy Beast",
        "slug": "legacy-beast",
        "stats": {"armor_class": "6", "hit_dice": "4"},
        "description": "Claws for 2d6 damage.",
        "special_abilities": [],
    }
    fallback = parse_creature_combat_profile(legacy_creature)
    assert fallback["attack_mode"] == "all"
    assert len(fallback["attacks"]) == 1
    assert fallback["attacks"][0]["damage_dice"] == "2d6"
    assert fallback["attacks"][0]["flavor_kind"] == "claw"
    assert fallback["immunities"] == []
    assert fallback["resistances"] == []
    assert fallback["special_tactics"] == ""


# --- 3. Multi-Attack, Choose Mode, and Monster Mental Attacks ---


def test_monster_turn_multi_attack_all_and_choose_and_mental(game_data):
    multi_beast = {
        "name": "Razorback",
        "slug": "razorback",
        "stats": {"armor_class": "5", "hit_dice": "5"},
        "combat_profile": {
            "armor_class": 5,
            "hit_dice": 5,
            "mental_strength": 10,
            "attack_mode": "all",
            "attacks": [
                {
                    "name": "Claws",
                    "count": 2,
                    "damage_dice": "1d6",
                    "attack_type": "melee",
                    "flavor_kind": "claw",
                },
                {
                    "name": "Bite",
                    "count": 1,
                    "damage_dice": "2d6",
                    "attack_type": "melee",
                    "flavor_kind": "bite",
                },
            ],
            "immunities": [],
            "resistances": [],
            "special_tactics": "2 claws and a bite each turn.",
        },
    }

    turn = resolve_monster_turn(
        game_data,
        creature=multi_beast,
        living_monsters=[
            {"index": 1, "label": "Razorback #1", "alive": True},
            {"index": 2, "label": "Razorback #2", "alive": True},
        ],
        total_initial_count=2,
        character_ac=8,
        character_cn=12,
        character_hp=50,
        rng=random.Random(7),
    )
    # 2 living monsters * (2 claws + 1 bite) = 6 attacks
    assert len(turn["attacks"]) == 6
    assert [a["attack_name"] for a in turn["attacks"][:3]] == ["Claws", "Claws", "Bite"]
    assert len(turn["log_entries"]) == 6
    for atk, entry in zip(turn["attacks"], turn["log_entries"], strict=True):
        assert atk["flavor_line"]
        assert atk["mechanics_line"]
        assert entry["flavor"] == atk["flavor_line"]
        assert entry["mechanics"] == atk["mechanics_line"]
        assert entry["tone"] in ("danger", "miss", "info")

    # Choose mode (Yexil-like: Bite OR Eye Laser)
    choice_beast = {
        "name": "Mock Yexil",
        "slug": "mock-yexil",
        "stats": {"armor_class": "5", "hit_dice": "8"},
        "combat_profile": {
            "armor_class": 5,
            "hit_dice": 8,
            "mental_strength": 10,
            "attack_mode": "choose",
            "attacks": [
                {
                    "name": "Bite",
                    "count": 1,
                    "damage_dice": "3d6",
                    "attack_type": "melee",
                    "flavor_kind": "bite",
                },
                {
                    "name": "Eye Laser",
                    "count": 1,
                    "damage_dice": "5d6",
                    "attack_type": "ranged",
                    "flavor_kind": "laser",
                },
            ],
            "immunities": ["cold"],
            "resistances": ["Cold immunity"],
            "special_tactics": "Alternates between bite and eye laser.",
        },
    }
    seen_choices: set[str] = set()
    for seed in range(25):
        res = resolve_monster_turn(
            game_data,
            creature=choice_beast,
            living_monsters=[{"index": 1, "label": "Mock Yexil", "alive": True}],
            total_initial_count=1,
            character_ac=8,
            character_cn=12,
            character_hp=60,
            rng=random.Random(seed),
        )
        assert len(res["attacks"]) == 1
        seen_choices.add(res["attacks"][0]["attack_name"])
    assert seen_choices == {"Bite", "Eye Laser"}

    # Monster mental attack (MS 18 vs character MS 3 -> Auto-Hit)
    psion_beast = {
        "name": "Mind Fiend",
        "slug": "mind-fiend",
        "stats": {"armor_class": "6", "hit_dice": "5"},
        "combat_profile": {
            "armor_class": 6,
            "hit_dice": 5,
            "mental_strength": 18,
            "attack_mode": "all",
            "attacks": [
                {
                    "name": "Psychic Lance",
                    "count": 1,
                    "damage_dice": "2d6",
                    "attack_type": "mental",
                    "flavor_kind": "psychic",
                    "mental_attack_ms": 18,
                }
            ],
            "immunities": [],
            "resistances": [],
            "special_tactics": "Attacks mentally.",
        },
    }
    mental_turn = resolve_monster_turn(
        game_data,
        creature=psion_beast,
        living_monsters=[{"index": 1, "label": "Mind Fiend", "alive": True}],
        total_initial_count=1,
        character_ac=2,
        character_cn=12,
        character_hp=40,
        character_ms=3,
        force_field_hp=25,  # Physical Force Field should NOT absorb psychic damage
        rng=random.Random(9),
    )
    assert mental_turn["attacks"][0]["attack_type"] == "mental"
    assert mental_turn["attacks"][0]["auto_hit"] is True
    assert mental_turn["attacks"][0]["hit"] is True
    assert 2 <= mental_turn["total_damage"] <= 12
    assert mental_turn["force_field_absorbed"] == 0
    assert mental_turn["remaining_force_field_hp"] == 25
    assert mental_turn["new_character_hp"] == 40 - mental_turn["total_damage"]


# --- 4. Force Field Barrier Absorption ---


def test_force_field_absorption_full_and_shatter(game_data):
    brute = {
        "name": "Iron Brute",
        "slug": "iron-brute",
        "stats": {"armor_class": "4", "hit_dice": "10"},
        "combat_profile": {
            "armor_class": 4,
            "hit_dice": 10,
            "mental_strength": 8,
            "attack_mode": "all",
            "attacks": [
                {
                    "name": "Crushing Slam",
                    "count": 1,
                    "damage_dice": "3d6",
                    "attack_type": "melee",
                    "flavor_kind": "slam",
                }
            ],
            "immunities": [],
            "resistances": [],
            "special_tactics": "Smashes foes.",
        },
    }

    # Find a seed that hits cleanly
    hit_seed = None
    raw_hit_dmg = 0
    for seed in range(50):
        probe = resolve_monster_turn(
            game_data,
            creature=brute,
            living_monsters=[{"index": 1, "label": "Iron Brute", "alive": True}],
            total_initial_count=1,
            character_ac=10,
            character_cn=12,
            character_hp=50,
            force_field_hp=0,
            rng=random.Random(seed),
        )
        if probe["attacks"][0]["hit"] and probe["attacks"][0]["raw_damage"] >= 6:
            hit_seed = seed
            raw_hit_dmg = probe["attacks"][0]["raw_damage"]
            break
    assert hit_seed is not None

    # Full absorption when Force Field HP >= raw_hit_dmg
    full_absorb = resolve_monster_turn(
        game_data,
        creature=brute,
        living_monsters=[{"index": 1, "label": "Iron Brute", "alive": True}],
        total_initial_count=1,
        character_ac=10,
        character_cn=12,
        character_hp=50,
        force_field_hp=raw_hit_dmg + 5,
        rng=random.Random(hit_seed),
    )
    assert full_absorb["force_field_absorbed"] == raw_hit_dmg
    assert full_absorb["remaining_force_field_hp"] == 5
    assert full_absorb["total_damage"] == 0
    assert full_absorb["new_character_hp"] == 50
    assert "Force Field" in full_absorb["attacks"][0]["mechanics_line"]
    assert full_absorb["log_entries"][0]["tone"] == "info"

    # Partial absorption / barrier shatter when Force Field HP < raw_hit_dmg
    partial = resolve_monster_turn(
        game_data,
        creature=brute,
        living_monsters=[{"index": 1, "label": "Iron Brute", "alive": True}],
        total_initial_count=1,
        character_ac=10,
        character_cn=12,
        character_hp=50,
        force_field_hp=4,
        rng=random.Random(hit_seed),
    )
    assert partial["force_field_absorbed"] == 4
    assert partial["remaining_force_field_hp"] == 0
    assert partial["total_damage"] == raw_hit_dmg - 4
    assert partial["new_character_hp"] == 50 - (raw_hit_dmg - 4)
    assert partial["log_entries"][0]["tone"] == "danger"


# --- 5. Target Immunities & Player Narration ---


def test_player_weapon_and_mental_immunities_and_narration(game_data):
    explorer = _make_explorer(game_data, ms=18, dx=16)
    laser = EquippedWeapon(
        id="laser-pistol",
        name="Laser Pistol",
        weapon_class=13,
        damage_dice="5d6",
        is_ranged=True,
        is_powered=True,
        shots_remaining=5,
        max_shots=10,
    )

    # Target immune to laser
    immune_res = resolve_player_weapon_attack(
        game_data,
        explorer,
        laser,
        target_ac=10,
        target_hp=40,
        target_immunities=["laser"],
        target_name="Mirror Stalker",
        rng=random.Random(4),
    )
    assert immune_res["immune"] is True
    assert immune_res["immune_tag"] == "laser"
    assert immune_res["hit"] is False
    assert immune_res["damage"] == 0
    assert immune_res["new_target_hp"] == 40
    assert immune_res["shots_remaining"] == 4
    assert "laser" in immune_res["flavor_line"].lower()
    assert "immune" in immune_res["mechanics_line"].lower()

    # Mental attack vs mental-immune target
    mental_immune = resolve_player_mental_attack(
        game_data,
        explorer,
        "Mental Blast",
        target_ms=3,
        target_hp=40,
        target_immunities=["mental"],
        target_name="Android Warrior",
        rng=random.Random(4),
    )
    assert mental_immune["immune"] is True
    assert mental_immune["immune_tag"] == "mental"
    assert mental_immune["hit"] is False
    assert mental_immune["no_effect"] is True
    assert mental_immune["damage"] == 0
    assert mental_immune["flavor_line"]
    assert "immune" in mental_immune["mechanics_line"].lower()

    # Force Field Generation (self-buff) ignores target mental immunity
    ff = resolve_player_mental_attack(
        game_data,
        explorer,
        "Force Field Generation",
        target_ms=3,
        target_hp=40,
        target_immunities=["mental"],
        rng=random.Random(4),
    )
    assert ff["immune"] is False
    assert ff["hit"] is True
    assert 5 <= ff["force_field_hp"] <= 30
    assert ff["flavor_line"]
    assert ff["mechanics_line"]


# --- 6. Usable Combat Inventory Classification & API Endpoint ---


def test_get_usable_combat_inventory_fuzzy_matching(game_data):
    explorer = _make_explorer(
        game_data,
        inventory=[
            InventoryItem(name="Fragmentation Grenade", quantity=2, notes="Salvaged"),
            InventoryItem(name="Medi-Kit", quantity=1, notes="Field kit"),
            InventoryItem(name="Stim Dose", quantity=2, notes="Auto-injector"),
            InventoryItem(name="Long Sword", quantity=1, notes="Backup blade"),
            InventoryItem(name="Sheath Armor", quantity=1, notes="Found in ruins"),
            InventoryItem(name="Rations (3 days)", quantity=3, notes="Food"),
            InventoryItem(name="Rest 1 Day", quantity=1, notes="Not an item"),
            InventoryItem(name="Laser Pistol", quantity=0, notes="Zero qty skipped"),
            InventoryItem(name="frag grenade", quantity=1, notes="Alias test"),
        ],
    )

    usable = get_usable_combat_inventory(explorer, game_data)
    by_idx = {u["inventory_index"]: u for u in usable}

    assert set(by_idx.keys()) == {0, 1, 2, 3, 4, 8}
    assert by_idx[0]["usable_type"] == "throwable"
    assert by_idx[0]["catalog_id"] == "fragmentation-grenade"
    assert by_idx[0]["weapon"] is not None
    assert by_idx[0]["weapon"]["max_shots"] == 1

    assert by_idx[1]["usable_type"] == "medi_kit"
    assert by_idx[1]["catalog_id"] == "medi_kit"
    assert by_idx[1]["weapon"] is None

    assert by_idx[2]["usable_type"] == "stim_dose"
    assert by_idx[2]["catalog_id"] == "stim_dose"

    assert by_idx[3]["usable_type"] == "equip_weapon"
    assert by_idx[3]["catalog_id"] == "long-sword"
    assert by_idx[3]["weapon"]["weapon_class"] == 3

    assert by_idx[4]["usable_type"] == "equip_armor"
    assert by_idx[4]["catalog_id"] == "sheath-armor"

    assert by_idx[8]["usable_type"] == "throwable"
    assert by_idx[8]["catalog_id"] == "fragmentation-grenade"

    # start_combat includes usable_inventory at top-level and inside character snapshot, plus log_entries
    snap = start_combat(game_data, "badder", character=explorer, rng=random.Random(10))
    assert len(snap["usable_inventory"]) == 6
    assert snap["character"]["usable_inventory"] == snap["usable_inventory"]
    assert len(snap["log_entries"]) == 2
    assert snap["log_entries"][0]["flavor"]
    assert snap["log_entries"][0]["mechanics"]


def test_api_use_inventory_end_to_end_and_mcp_compatibility(
    client: TestClient,
    isolated_settings: Settings,
    game_data,
):
    explorer = _make_explorer(
        game_data,
        name="Nyla",
        current_hp=20,
        max_hp=45,
        domars=10,
        inventory=[
            InventoryItem(name="Fragmentation Grenade", quantity=2, notes="Bandolier"),
            InventoryItem(name="Medi-Kit", quantity=1, notes="Trauma pouch"),
            InventoryItem(name="Stim Dose", quantity=1, notes="Injector"),
            InventoryItem(name="Laser Pistol", quantity=1, notes="Holstered in pack"),
            InventoryItem(name="Sheath Armor", quantity=1, notes="Strapped to pack"),
            InventoryItem(name="Rations", quantity=4, notes="Camp food"),
        ],
    )
    created = client.post("/api/characters", json={"character": explorer.model_dump(mode="json")})
    assert created.status_code == 201
    char_id = created.json()["id"]

    # Start combat verifies usable_inventory + log_entries
    start_resp = client.post(
        "/api/combat/start",
        json={"creature_slug": "badder", "char_id": char_id, "seed": 5},
    )
    assert start_resp.status_code == 200
    start_data = start_resp.json()
    assert len(start_data["usable_inventory"]) == 5
    assert len(start_data["log_entries"]) == 2

    # 1. Throw Fragmentation Grenade (index 0, qty 2 -> 1)
    throw_resp = client.post(
        "/api/combat/use-inventory",
        json={
            "char_id": char_id,
            "inventory_index": 0,
            "target_ac": 10,
            "target_hp": 30,
            "melee_round": 1,
            "save_changes": True,
            "seed": 7,
        },
    )
    assert throw_resp.status_code == 200
    throw_data = throw_resp.json()
    assert throw_data["usable_type"] == "throwable"
    assert throw_data["item_name"] == "Fragmentation Grenade"
    assert throw_data["flavor_line"]
    assert throw_data["mechanics_line"]
    assert throw_data["action_result"]["weapon_id"] == "fragmentation-grenade"
    # Quantity decremented from 2 to 1 and persisted
    assert throw_data["character"]["inventory"][0]["quantity"] == 1

    # 2. Use Medi-Kit from pack (index 1, qty 1 -> removed!)
    med_resp = client.post(
        "/api/combat/use-inventory",
        json={"char_id": char_id, "inventory_index": 1, "save_changes": True, "seed": 11},
    )
    assert med_resp.status_code == 200
    med_data = med_resp.json()
    assert med_data["usable_type"] == "medi_kit"
    assert med_data["action_result"]["healed"] >= 3
    assert med_data["character"]["current_hp"] == 20 + med_data["action_result"]["healed"]
    # Medi-Kit removed from inventory; Stim Dose is now index 1
    assert all(i["name"] != "Medi-Kit" for i in med_data["character"]["inventory"])

    # 3. Inject Stim Dose from pack (now index 1, qty 1 -> removed!)
    stim_resp = client.post(
        "/api/combat/use-inventory",
        json={"char_id": char_id, "inventory_index": 1, "save_changes": True, "seed": 12},
    )
    assert stim_resp.status_code == 200
    stim_data = stim_resp.json()
    assert stim_data["usable_type"] == "stim_dose"
    assert stim_data["action_result"]["ps_bonus"] == 3
    assert stim_data["action_result"]["dx_bonus"] == 1
    assert all(i["name"] != "Stim Dose" for i in stim_data["character"]["inventory"])

    # 4. Quick-Equip Laser Pistol (now index 1) without spending domars
    eq_w_resp = client.post(
        "/api/combat/use-inventory",
        json={"char_id": char_id, "inventory_index": 1, "save_changes": True, "seed": 13},
    )
    assert eq_w_resp.status_code == 200
    eq_w_data = eq_w_resp.json()
    assert eq_w_data["usable_type"] == "equip_weapon"
    assert eq_w_data["character"]["domars"] == 10
    assert any(w["id"] == "laser-pistol" for w in eq_w_data["character"]["equipped_weapons"])

    # 5. Quick-Equip Sheath Armor (now index 1) without spending domars -> updates AC
    eq_a_resp = client.post(
        "/api/combat/use-inventory",
        json={"char_id": char_id, "inventory_index": 1, "save_changes": True, "seed": 14},
    )
    assert eq_a_resp.status_code == 200
    eq_a_data = eq_a_resp.json()
    assert eq_a_data["usable_type"] == "equip_armor"
    assert eq_a_data["character"]["equipped_armor"]["id"] == "sheath-armor"
    assert eq_a_data["character"]["armor_class"] < 10

    # 6. Non-combat item (Rations, now index 1) returns 400
    bad_resp = client.post(
        "/api/combat/use-inventory",
        json={"char_id": char_id, "inventory_index": 1, "save_changes": True},
    )
    assert bad_resp.status_code == 400

    # 7. Monster turn API accepts force_field_hp and character_ms
    mon_resp = client.post(
        "/api/combat/monster-turn",
        json={
            "creature_slug": "badder",
            "living_monsters": [{"index": 1, "label": "Badder #1", "alive": True}],
            "total_initial_count": 1,
            "char_id": char_id,
            "character_ms": 14,
            "force_field_hp": 20,
            "seed": 3,
        },
    )
    assert mon_resp.status_code == 200
    mon_data = mon_resp.json()
    assert "remaining_force_field_hp" in mon_data
    assert "force_field_absorbed" in mon_data
    assert "log_entries" in mon_data

    # 8. Player attack API accepts target_immunities
    atk_resp = client.post(
        "/api/combat/player-attack",
        json={
            "char_id": char_id,
            "weapon_id": "laser-pistol",
            "target_ac": 8,
            "target_hp": 30,
            "target_immunities": ["laser"],
            "seed": 3,
        },
    )
    assert atk_resp.status_code == 200
    assert atk_resp.json()["immune"] is True
    assert atk_resp.json()["damage"] == 0

    # 9. MCP server app_combat_action supports new params & use_inventory
    mcp = create_mcp_server(settings=isolated_settings)
    combat_tool = next(t for t in mcp._tool_manager.list_tools() if t.name == "app_combat_action")
    mcp_mon = combat_tool.fn(
        action="monster_turn",
        payload={
            "creature_slug": "badder",
            "living_monsters": [{"index": 1, "label": "Badder #1", "alive": True}],
            "total_initial_count": 1,
            "char_id": char_id,
            "force_field_hp": 15,
            "character_ms": 14,
            "seed": 3,
        },
    )
    assert "remaining_force_field_hp" in mcp_mon
    assert "log_entries" in mcp_mon

    # Remaining grenade at index 0 via MCP use_inventory
    mcp_inv = combat_tool.fn(
        action="use_inventory",
        payload={
            "char_id": char_id,
            "inventory_index": 0,
            "target_ac": 10,
            "target_hp": 25,
            "save_changes": True,
            "seed": 8,
        },
    )
    assert mcp_inv["usable_type"] == "throwable"
    assert mcp_inv["usable_inventory"] == []

    # Verify creature lookup still works across all creatures
    ert = get_creature(game_data, "ert")
    assert ert is not None
    assert len(parse_creature_combat_profile(ert)["attacks"]) >= 1


def test_all_48_creatures_have_structured_combat_profiles_and_execute(game_data):
    assert len(game_data.creatures) == 48
    for creature in game_data.creatures:
        formatted = get_creature(game_data, creature["slug"])
        assert formatted is not None
        raw_cp = formatted.get("combat_profile")
        assert isinstance(raw_cp, dict), f"{creature['slug']} missing combat_profile in get_creature()"
        profile = parse_creature_combat_profile(formatted)
        assert 1 <= profile["armor_class"] <= 10
        assert profile["hit_dice"] >= 1
        assert 3 <= profile["mental_strength"] <= 18
        assert profile["attack_mode"] in ("all", "choose")
        assert len(profile["attacks"]) >= 1
        assert isinstance(profile["special_tactics"], str) and profile["special_tactics"]

        snap = start_combat(game_data, creature["slug"], rng=random.Random(17))
        assert snap["profile"]["special_tactics"] == profile["special_tactics"]
        assert snap["profile"]["attacks"] == profile["attacks"]
        assert snap["log_entries"]
        turn = resolve_monster_turn(
            game_data,
            creature=formatted,
            living_monsters=snap["monsters"][:1],
            total_initial_count=max(1, len(snap["monsters"])),
            character_ac=6,
            character_cn=10,
            character_hp=50,
            character_ms=12,
            force_field_hp=8,
            has_total_carapace_defense=True,
            character_name="Tarek",
            rng=random.Random(17),
        )
        assert turn["log_entries"]
        assert all(e.get("flavor") and e.get("mechanics") for e in turn["log_entries"])
        assert all("you ducks" not in e["flavor"].lower() for e in turn["log_entries"])


def test_paralysis_recovery_check_and_cloaked_aftermath_salvage(client: TestClient, game_data):
    # 1. Test /api/combat/paralysis-check until we observe both still-paralyzed and recovered
    saw_locked = False
    saw_recovered = False
    for seed in range(40):
        resp = client.post(
            "/api/combat/paralysis-check",
            json={
                "character_name": "Scout",
                "character_cn": 10,
                "turns_remaining": 4,
                "melee_round": 2,
                "seed": seed,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["flavor_line"]
        assert body["mechanics_line"]
        if body["recovered"]:
            saw_recovered = True
            assert body["turns_remaining"] == 0
        else:
            saw_locked = True
            assert body["turns_remaining"] == 3
            assert body["roll"] > 10
        if saw_locked and saw_recovered:
            break
    assert saw_locked and saw_recovered

    # Duration expiry always recovers even on high d20 roll
    exp_resp = client.post(
        "/api/combat/paralysis-check",
        json={
            "character_name": "Scout",
            "character_cn": 3,
            "turns_remaining": 1,
            "melee_round": 5,
            "seed": 1,
        },
    )
    assert exp_resp.status_code == 200
    assert exp_resp.json()["recovered"] is True
    assert exp_resp.json()["turns_remaining"] == 0

    # 2. Verify matched catalog salvage from /api/combat/aftermath is cloaked in log_line & saved inventory
    char_payload = _make_explorer(game_data, name="Salvage Tester").model_dump(mode="json")
    created = client.post("/api/characters", json={"character": char_payload})
    assert created.status_code == 201
    char_id = created.json()["id"]

    found_matched = False
    for seed in range(60):
        aft_resp = client.post(
            "/api/combat/aftermath",
            json={
                "defeated_max_hps": [20],
                "char_id": char_id,
                "remaining_hp": 30,
                "roll_salvage": True,
                "save_to_character": True,
                "seed": seed,
            },
        )
        assert aft_resp.status_code == 200
        aft = aft_resp.json()
        salv = aft.get("salvage") or {}
        matched = salv.get("matched_item")
        if matched:
            found_matched = True
            modern_name = matched["name"]
            assert modern_name not in aft["log_line"]
            assert "Unidentified Ancient Relic" in aft["log_line"]
            last_inv = aft["character"]["inventory"][-1]
            assert modern_name not in last_inv["name"]
            assert "Unidentified Ancient Relic" in last_inv["name"]
            break
    assert found_matched, "Expected to roll a matched catalog artifact within 60 seeds"


