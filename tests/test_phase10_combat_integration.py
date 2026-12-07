"""Phase 10 tests: Combat Engine, Combat Router, and MCP integration with Workshop & Artifact Conditions."""

from __future__ import annotations

import random
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.engine.characters import (
    Attributes,
    CharacterSheet,
    CharacterType,
    InventoryItem,
    compute_derived_modifiers,
)
from app.engine.combat import (
    get_usable_combat_inventory,
    resolve_inventory_item_use,
    start_combat,
)
from app.engine.data_store import GameData, load_game_data
from app.engine.dice import roll_dice
from app.engine.workshop import build_custom_robot, generate_mutant_creature
from app.engine.workshop_store import WorkshopStore
from app.server.app import create_app
from app.server.config import APP_ROOT, REPO_ROOT, Settings
from app.server.mcp_server import create_mcp_server

DATA_DIR = REPO_ROOT / "data"


@pytest.fixture(scope="module")
def game_data() -> GameData:
    return load_game_data(DATA_DIR)


@pytest.fixture()
def isolated_settings(tmp_path: Path) -> Settings:
    return Settings(
        app_root=APP_ROOT,
        repo_root=REPO_ROOT,
        data_dir=DATA_DIR,
        web_dir=REPO_ROOT / "web",
        characters_dir=tmp_path / "characters",
        workshop_dir=tmp_path / "workshop_creatures",
        legacy_characters_dir=None,
        images_dir=REPO_ROOT / "assets" / "images",
    )


@pytest.fixture()
def client(isolated_settings: Settings) -> Iterator[TestClient]:
    app = create_app(isolated_settings)
    with TestClient(app) as test_client:
        yield test_client


def _make_character(
    game_data: GameData,
    *,
    name: str = "Kael",
    char_type: CharacterType = CharacterType.HUMANOID,
    dx: int = 10,
    ps: int = 12,
    cn: int = 12,
    ms: int = 12,
    stage_id: int | None = None,
    inventory: list[InventoryItem] | None = None,
) -> CharacterSheet:
    attrs = Attributes(
        mental_strength=ms,
        intelligence=12,
        dexterity=dx,
        charisma=11,
        constitution=cn,
        physical_strength=ps,
    )
    mods = compute_derived_modifiers(attrs, char_type, game_data.attributes)
    return CharacterSheet(
        name=name,
        character_type=char_type,
        attributes=attrs,
        modifiers=mods,
        max_hp=40,
        current_hp=40,
        armor_class=6,
        stage_id=stage_id,
        inventory=inventory or [],
    )


def _find_d100_seed(*, min_roll: int, max_roll: int) -> int:
    for seed in range(500):
        val = roll_dice(1, 100, rng=random.Random(seed))
        if min_roll <= val <= max_roll:
            return seed
    raise AssertionError(f"Could not find seed rolling in [{min_roll}, {max_roll}]")


# ---------------- 1. 5-Stage Robot I.D. Clearance in start_combat ----------------


def test_start_combat_robot_clearance_authorized_cautious_hostile(
    game_data: GameData,
    tmp_path: Path,
) -> None:
    wstore = WorkshopStore(tmp_path / "workshop")
    raw_robot = build_custom_robot(
        game_data,
        name="Sentinel Mk-IV",
        power_source="B",
        sensors=["A", "B"],
        control_mode="D",
        construction=["A", "B", "E"],
        movement_kph=18.0,
        weapons=["Laser Battery"],
        security_stage=4,
        rng=random.Random(7),
    )
    saved_robot = wstore.save_robot(raw_robot)

    # 1. Authorized officer (Stage 4 I.D. >= Stage 4 robot) -> +2 initiative bonus, can_stand_down=True
    officer = _make_character(
        game_data,
        name="Commander Vex",
        char_type=CharacterType.HUMANOID,
        dx=9,  # 9 + 2 = 11 > monster DX 10 -> guaranteed player first
        stage_id=4,
    )
    auth_combat = start_combat(
        game_data,
        saved_robot["slug"],
        character=officer,
        rng=random.Random(10),
        custom_creature=saved_robot,
    )
    assert auth_combat["is_custom"] is True
    assert auth_combat["workshop_kind"] == "robot"
    assert auth_combat["security_stage"] == 4
    rc_auth = auth_combat["robot_clearance"]
    assert rc_auth is not None
    assert rc_auth["applicable"] is True
    assert rc_auth["status"] == "authorized"
    assert rc_auth["can_stand_down"] is True
    assert rc_auth["initiative_bonus"] == 2
    assert auth_combat["initiative"]["initiative_bonus"] == 2
    assert auth_combat["initiative"]["effective_player_dx"] == 11
    assert auth_combat["initiative"]["first_actor"] == "player"
    assert any("Stage 4" in entry["text"] and "AUTHORIZED" in entry["text"] for entry in auth_combat["log_entries"])

    # 2. Cautious PSH (Stage 1 I.D. < Stage 4 robot, but PSH biometric) -> +1 initiative bonus
    psh = _make_character(
        game_data,
        name="Sneaky Steve",
        char_type=CharacterType.PSH,
        dx=10,  # 10 + 1 = 11 > 10 -> player first
        stage_id=1,
    )
    cautious_combat = start_combat(
        game_data,
        saved_robot["slug"],
        character=psh,
        rng=random.Random(10),
        custom_creature=saved_robot,
    )
    rc_cautious = cautious_combat["robot_clearance"]
    assert rc_cautious is not None
    assert rc_cautious["applicable"] is True
    assert rc_cautious["status"] == "cautious"
    assert rc_cautious["can_stand_down"] is False
    assert rc_cautious["initiative_bonus"] == 1
    assert cautious_combat["initiative"]["initiative_bonus"] == 1
    assert cautious_combat["initiative"]["effective_player_dx"] == 11
    assert cautious_combat["initiative"]["first_actor"] == "player"
    assert any("CAUTIOUS" in entry["text"] for entry in cautious_combat["log_entries"])

    # 3. Hostile mutant (Mutated Animal, Stage 1 < Stage 4) -> +0 initiative bonus
    mutant = _make_character(
        game_data,
        name="Fang",
        char_type=CharacterType.MUTATED_ANIMAL,
        dx=9,  # 9 + 0 = 9 < 10 -> monster acts first
        stage_id=1,
    )
    hostile_combat = start_combat(
        game_data,
        saved_robot["slug"],
        character=mutant,
        rng=random.Random(10),
        custom_creature=saved_robot,
    )
    rc_hostile = hostile_combat["robot_clearance"]
    assert rc_hostile is not None
    assert rc_hostile["applicable"] is True
    assert rc_hostile["status"] == "hostile"
    assert rc_hostile["can_stand_down"] is False
    assert rc_hostile["initiative_bonus"] == 0
    assert hostile_combat["initiative"]["initiative_bonus"] == 0
    assert hostile_combat["initiative"]["first_actor"] == "monster"
    assert any("HOSTILE" in entry["text"] for entry in hostile_combat["log_entries"])

    # 4. Official organic Bestiary creature -> robot_clearance is None
    organic = start_combat(game_data, "badder", character=officer, rng=random.Random(10))
    assert organic["is_custom"] is False
    assert organic["workshop_kind"] is None
    assert organic["security_stage"] is None
    assert organic["robot_clearance"] is None


# ---------------- 2. Combat Pack Duplicate Stacking & Condition Parsing ----------------


def test_combat_pack_duplicate_stacking_and_decrement(game_data: GameData) -> None:
    steve = _make_character(
        game_data,
        name="Sneaky Steve",
        char_type=CharacterType.PSH,
        inventory=[
            InventoryItem(name="Tear Gas Grenade", quantity=1, notes="Chart A · Poor (20%)"),
            InventoryItem(name="Tear Gas Grenade", quantity=1, notes="Chart A · Poor (20%)"),
            InventoryItem(name="Tear Gas Grenade", quantity=1, notes="Chart A · Good (60%)"),
            InventoryItem(name="Medi-Kit", quantity=2, notes="Chart A · Excellent (80% works)"),
        ],
    )

    pack = get_usable_combat_inventory(steve, game_data)
    # Two Poor Tear Gas Grenades stack into ONE entry; Good Tear Gas stays separate; Medi-Kit stays separate
    assert len(pack) == 3

    poor_tg = next(item for item in pack if item["catalog_id"] == "tear-gas-grenade" and item["condition_label"] == "Poor")
    assert poor_tg["quantity"] == 2
    assert poor_tg["inventory_index"] == 0
    assert poor_tg["stacked_indices"] == [0, 1]
    assert poor_tg["condition_label"] == "Poor"
    assert poor_tg["condition_chance"] == 20

    good_tg = next(item for item in pack if item["catalog_id"] == "tear-gas-grenade" and item["condition_label"] == "Good")
    assert good_tg["quantity"] == 1
    assert good_tg["inventory_index"] == 2
    assert good_tg["stacked_indices"] == [2]
    assert good_tg["condition_chance"] == 60

    medi = next(item for item in pack if item["catalog_id"] == "medi_kit")
    assert medi["quantity"] == 2
    assert medi["condition_label"] == "Excellent"
    assert medi["condition_chance"] == 80

    # Throwing the stacked Poor Tear Gas Grenade decrements cleanly from quantity 2 -> 1
    result, updated_steve = resolve_inventory_item_use(
        game_data,
        steve,
        inventory_index=poor_tg["inventory_index"],
        living_monsters=[{"index": 1, "current_hp": 18, "alive": True}],
        check_malfunction=False,
        rng=random.Random(3),
    )
    assert result["malfunctioned"] is False
    assert result["target_tear_gas_turns"] > 0

    after_poor_tg = next(
        item
        for item in result["usable_inventory"]
        if item["catalog_id"] == "tear-gas-grenade" and item["condition_label"] == "Poor"
    )
    assert after_poor_tg["quantity"] == 1
    assert after_poor_tg["stacked_indices"] == [0]
    assert len(updated_steve.inventory) == 3


# ---------------- 3. Artifact Malfunction Check (check_malfunction) ----------------


def test_inventory_item_malfunction_high_roll_low_roll_and_disabled(game_data: GameData) -> None:
    high_seed = _find_d100_seed(min_roll=21, max_roll=100)
    low_seed = _find_d100_seed(min_roll=1, max_roll=20)

    scavenger = _make_character(
        game_data,
        name="Ruin Runner",
        inventory=[
            InventoryItem(name="Tear Gas Grenade", quantity=2, notes="Chart A · Poor (20%)"),
            InventoryItem(name="Laser Pistol", quantity=1, notes="Chart A · Poor (20% works)"),
        ],
    )

    # 1. check_malfunction=True with high d100 (> 20%) on consumable -> malfunctions & decrements quantity
    mal_res, after_mal = resolve_inventory_item_use(
        game_data,
        scavenger,
        inventory_index=0,
        living_monsters=[{"index": 1, "current_hp": 20, "alive": True}],
        check_malfunction=True,
        rng=random.Random(high_seed),
    )
    assert mal_res["malfunctioned"] is True
    assert mal_res["malfunction_roll"] > 20
    assert mal_res["condition_chance"] == 20
    assert mal_res["condition_label"] == "Poor"
    assert mal_res["hit"] is False
    assert mal_res["damage"] == 0
    assert mal_res["affected_monsters"] == []
    assert "sputters and malfunctions" in mal_res["log"]
    assert mal_res["summary"]
    assert after_mal.inventory[0].quantity == 1
    assert mal_res["usable_inventory"][0]["quantity"] == 1

    # 2. check_malfunction=True with high d100 (> 20%) on equippable weapon -> fizzles WITHOUT destroying it
    equip_mal_res, after_equip_mal = resolve_inventory_item_use(
        game_data,
        scavenger,
        inventory_index=1,
        check_malfunction=True,
        rng=random.Random(high_seed),
    )
    assert equip_mal_res["malfunctioned"] is True
    assert equip_mal_res["hit"] is False
    assert equip_mal_res["damage"] == 0
    assert len(after_equip_mal.inventory) == 2
    assert after_equip_mal.inventory[1].name == "Laser Pistol"
    assert after_equip_mal.inventory[1].quantity == 1
    assert after_equip_mal.equipped_weapons == []

    # 3. check_malfunction=True with low d100 (<= 20%) on consumable -> succeeds normally
    ok_res, after_ok = resolve_inventory_item_use(
        game_data,
        scavenger,
        inventory_index=0,
        living_monsters=[{"index": 1, "current_hp": 20, "alive": True}],
        check_malfunction=True,
        rng=random.Random(low_seed),
    )
    assert ok_res["malfunctioned"] is False
    assert ok_res["malfunction_roll"] <= 20
    assert ok_res["target_tear_gas_turns"] > 0
    assert len(ok_res["affected_monsters"]) == 1
    assert after_ok.inventory[0].quantity == 1

    # 4. check_malfunction=False skips malfunction check even with high_seed
    skip_res, _ = resolve_inventory_item_use(
        game_data,
        scavenger,
        inventory_index=0,
        living_monsters=[{"index": 1, "current_hp": 20, "alive": True}],
        check_malfunction=False,
        rng=random.Random(high_seed),
    )
    assert skip_res["malfunctioned"] is False
    assert skip_res["malfunction_roll"] is None
    assert skip_res["target_tear_gas_turns"] > 0


# ---------------- 4. REST API Integration (Workshop Creatures, Robots, Malfunction) ----------------


def test_rest_combat_with_saved_workshop_mutant_robot_and_malfunction(
    client: TestClient,
    isolated_settings: Settings,
    game_data: GameData,
) -> None:
    high_seed = _find_d100_seed(min_roll=21, max_roll=100)

    # Save a custom Workshop mutant creature & a custom Workshop robot via REST API
    mutant_data = generate_mutant_creature(
        game_data,
        base_type="plant",
        generations=4,
        base_species="Venus Flytrap",
        rng=random.Random(12),
    )
    save_mut = client.post(
        "/api/workshop/saved",
        json={"kind": "mutant_creature", "data": mutant_data, "name": "Razor Maw"},
    )
    assert save_mut.status_code == 200
    mutant_slug = save_mut.json()["slug"]

    robot_data = build_custom_robot(
        game_data,
        name="Bulwark-7",
        power_source="A",
        sensors=["A"],
        control_mode="C",
        construction=["A", "B"],
        movement_kph=14.0,
        weapons=["Blaster Battery"],
        security_stage=3,
        rng=random.Random(15),
    )
    save_bot = client.post(
        "/api/workshop/saved",
        json={"kind": "robot", "data": robot_data},
    )
    assert save_bot.status_code == 200
    robot_slug = save_bot.json()["slug"]

    # Create a character with Stage 3 I.D. and stacked Poor Tear Gas Grenades
    hero = _make_character(
        game_data,
        name="Dara",
        char_type=CharacterType.HUMANOID,
        dx=10,
        stage_id=3,
        inventory=[
            InventoryItem(name="Tear Gas Grenade", quantity=1, notes="Chart A · Poor (20%)"),
            InventoryItem(name="Tear Gas Grenade", quantity=1, notes="Chart A · Poor (20%)"),
        ],
    )
    created = client.post("/api/characters", json={"character": hero.model_dump(mode="json")})
    assert created.status_code == 201
    char_id = created.json()["id"]

    # Start combat & run monster turn against saved custom Mutant Creature
    mut_start = client.post(
        "/api/combat/start",
        json={"creature_slug": mutant_slug, "char_id": char_id, "seed": 4},
    )
    assert mut_start.status_code == 200
    mut_state = mut_start.json()
    assert mut_state["is_custom"] is True
    assert mut_state["workshop_kind"] == "mutant_creature"
    assert mut_state["robot_clearance"] is None
    assert len(mut_state["usable_inventory"]) == 1
    assert mut_state["usable_inventory"][0]["quantity"] == 2

    mut_turn = client.post(
        "/api/combat/monster-turn",
        json={
            "creature_slug": mutant_slug,
            "living_monsters": mut_state["monsters"],
            "total_initial_count": mut_state["total_initial_count"],
            "char_id": char_id,
            "seed": 5,
        },
    )
    assert mut_turn.status_code == 200
    assert "attacks" in mut_turn.json()

    # Start combat & run monster turn against saved custom Robot (Stage 3 I.D. authorized -> +2 init)
    bot_start = client.post(
        "/api/combat/start",
        json={"creature_slug": robot_slug, "char_id": char_id, "seed": 6},
    )
    assert bot_start.status_code == 200
    bot_state = bot_start.json()
    assert bot_state["is_custom"] is True
    assert bot_state["workshop_kind"] == "robot"
    assert bot_state["security_stage"] == 3
    assert bot_state["robot_clearance"]["status"] == "authorized"
    assert bot_state["initiative"]["initiative_bonus"] == 2

    bot_turn = client.post(
        "/api/combat/monster-turn",
        json={
            "creature_slug": robot_slug,
            "living_monsters": bot_state["monsters"],
            "total_initial_count": bot_state["total_initial_count"],
            "char_id": char_id,
            "seed": 8,
        },
    )
    assert bot_turn.status_code == 200
    assert "attacks" in bot_turn.json()

    # Invalid/missing slug returns 404 cleanly (including path-traversal attempt)
    bad_start = client.post("/api/combat/start", json={"creature_slug": "../etc/passwd"})
    assert bad_start.status_code == 404
    missing_turn = client.post(
        "/api/combat/monster-turn",
        json={
            "creature_slug": "nonexistent-custom-slug",
            "living_monsters": [{"index": 1, "current_hp": 10, "alive": True}],
            "total_initial_count": 1,
            "char_id": char_id,
        },
    )
    assert missing_turn.status_code == 404

    # REST /api/combat/use-inventory forwards check_malfunction=True
    use_mal = client.post(
        "/api/combat/use-inventory",
        json={
            "char_id": char_id,
            "inventory_index": 0,
            "living_monsters": bot_state["monsters"],
            "check_malfunction": True,
            "save_changes": True,
            "seed": high_seed,
        },
    )
    assert use_mal.status_code == 200
    mal_body = use_mal.json()
    assert mal_body["malfunctioned"] is True
    assert mal_body["usable_inventory"][0]["quantity"] == 1


# ---------------- 5. MCP Server Integration ----------------


def test_mcp_combat_with_workshop_creatures_and_malfunction(
    isolated_settings: Settings,
    game_data: GameData,
) -> None:
    high_seed = _find_d100_seed(min_roll=21, max_roll=100)

    # Seed isolated workshop & character stores directly
    wstore = WorkshopStore(isolated_settings.workshop_dir)
    raw_robot = build_custom_robot(
        game_data,
        name="MCP Enforcer",
        power_source="B",
        sensors=["A"],
        control_mode="B",
        construction=["A", "B"],
        movement_kph=16.0,
        weapons=["Laser Battery"],
        security_stage=2,
        rng=random.Random(21),
    )
    saved_robot = wstore.save_robot(raw_robot)

    raw_mutant = generate_mutant_creature(
        game_data,
        base_type="animal",
        generations=3,
        base_species="Gray Wolf",
        rng=random.Random(22),
    )
    saved_mutant = wstore.save_mutant_creature(raw_mutant, custom_name="MCP Stalker")

    mcp = create_mcp_server(settings=isolated_settings)
    tools = {t.name: t.fn for t in mcp._tool_manager.list_tools()}

    # Save a PSH character via MCP tool
    hero = _make_character(
        game_data,
        name="MCP Explorer",
        char_type=CharacterType.PSH,
        dx=10,
        stage_id=None,
        inventory=[
            InventoryItem(name="Tear Gas Grenade", quantity=1, notes="Chart A · Poor (20%)"),
            InventoryItem(name="Tear Gas Grenade", quantity=1, notes="Chart A · Poor (20%)"),
        ],
    )
    saved_char_res = tools["save_character"](character=hero.model_dump(mode="json"))
    char_id = saved_char_res["character"]["id"]

    # 1. start_combat_encounter resolves saved custom robot + PSH cautious clearance
    mcp_bot_start = tools["start_combat_encounter"](
        creature_slug=saved_robot["slug"],
        char_id=char_id,
        seed=9,
    )
    assert mcp_bot_start["is_custom"] is True
    assert mcp_bot_start["workshop_kind"] == "robot"
    assert mcp_bot_start["robot_clearance"]["status"] == "cautious"
    assert mcp_bot_start["initiative"]["initiative_bonus"] == 1
    assert mcp_bot_start["usable_inventory"][0]["quantity"] == 2

    # 2. start_combat_encounter resolves saved custom mutant creature
    mcp_mut_start = tools["start_combat_encounter"](
        creature_slug=saved_mutant["slug"],
        char_id=char_id,
        seed=9,
    )
    assert mcp_mut_start["is_custom"] is True
    assert mcp_mut_start["workshop_kind"] == "mutant_creature"
    assert mcp_mut_start["robot_clearance"] is None

    # 3. app_combat_action(monster_turn) resolves both custom Workshop creatures
    mcp_bot_turn = tools["app_combat_action"](
        action="monster_turn",
        payload={
            "creature_slug": saved_robot["slug"],
            "living_monsters": mcp_bot_start["monsters"],
            "total_initial_count": mcp_bot_start["total_initial_count"],
            "char_id": char_id,
            "seed": 11,
        },
    )
    assert "attacks" in mcp_bot_turn

    mcp_mut_turn = tools["app_combat_action"](
        action="monster_turn",
        payload={
            "creature_slug": saved_mutant["slug"],
            "living_monsters": mcp_mut_start["monsters"],
            "total_initial_count": mcp_mut_start["total_initial_count"],
            "char_id": char_id,
            "seed": 11,
        },
    )
    assert "attacks" in mcp_mut_turn

    # 4. app_combat_action(use_inventory) forwards check_malfunction=True
    mcp_mal = tools["app_combat_action"](
        action="use_inventory",
        payload={
            "char_id": char_id,
            "inventory_index": 0,
            "living_monsters": mcp_bot_start["monsters"],
            "check_malfunction": True,
            "save_changes": True,
            "seed": high_seed,
        },
    )
    assert mcp_mal["malfunctioned"] is True
    assert mcp_mal["hit"] is False
    assert mcp_mal["usable_inventory"][0]["quantity"] == 1
