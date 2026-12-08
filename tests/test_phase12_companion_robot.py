"""Phase 12 tests: Single Companion Robot Ally system across engine, REST API, and MCP."""

from __future__ import annotations

import random
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.engine.characters import (
    Attributes,
    CharacterSheet,
    CharacterType,
    compute_derived_modifiers,
)
from app.engine.combat import (
    resolve_companion_robot_turn,
    resolve_monster_turn,
    start_combat,
)
from app.engine.combat_flavor import (
    narrate_companion_attack,
    narrate_companion_damaged,
    narrate_companion_immunity,
    narrate_companion_medical_patch,
    narrate_companion_start,
)
from app.engine.data_store import GameData, load_game_data
from app.engine.workshop import (
    get_active_companion_robot,
    get_latest_companion_robot,
    normalize_companion_robot,
    roll_companion_robot,
)
from app.engine.workshop_store import (
    assign_robot_to_character,
    repair_companion_on_character,
    sync_companion_combat_state,
)
from app.server.app import create_app
from app.server.config import Settings

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data"


@pytest.fixture(scope="module")
def game_data() -> GameData:
    return load_game_data(DATA_DIR)


def _make_character(
    *,
    name: str = "Talia of Sector 9",
    char_type: CharacterType = CharacterType.HUMANOID,
    stage_id: int | None = 3,
    domars: int = 120,
    max_hp: int = 36,
    current_hp: int | None = None,
) -> CharacterSheet:
    attrs = Attributes(
        mental_strength=13,
        intelligence=14,
        dexterity=15,
        charisma=12,
        constitution=14,
        physical_strength=13,
    )
    modifiers = compute_derived_modifiers(attrs, char_type)
    return CharacterSheet(
        name=name,
        character_type=char_type,
        attributes=attrs,
        modifiers=modifiers,
        max_hp=max_hp,
        current_hp=max_hp if current_hp is None else current_hp,
        armor_class=6,
        domars=domars,
        stage_id=stage_id,
    )


@pytest.fixture()
def isolated_client(tmp_path: Path) -> Iterator[TestClient]:
    """Isolated FastAPI TestClient backed entirely by tmp_path storage."""
    settings = Settings(
        app_root=REPO_ROOT / "app",
        repo_root=REPO_ROOT,
        data_dir=DATA_DIR,
        web_dir=REPO_ROOT / "web",
        characters_dir=tmp_path / "characters",
        workshop_dir=tmp_path / "workshop_creatures",
        legacy_characters_dir=None,
        images_dir=REPO_ROOT / "assets" / "images",
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


# ---------------- 1. Companion Robot Rolling & Normalization ----------------


@pytest.mark.parametrize("tier", ["utility", "medical_recon", "security", "random"])
def test_roll_companion_robot_all_tiers_and_schema(
    game_data: GameData,
    tier: str,
) -> None:
    char = _make_character(stage_id=3)
    robot = roll_companion_robot(
        game_data,
        character=char,
        tier=tier,
        name=None if tier == "random" else f"Unit-{tier}",
        rng=random.Random(101),
    )

    required_keys = {
        "id",
        "slug",
        "name",
        "tier",
        "chassis_type",
        "classification",
        "armor_class",
        "hit_dice",
        "current_hp",
        "max_hp",
        "hit_points",
        "energy_screen_hp",
        "energy_screen_max_hp",
        "quarter_hp_threshold",
        "security_stage",
        "power_source",
        "sensors",
        "movement",
        "weapons",
        "attacks",
        "features",
        "feature_labels",
        "status",
        "kills",
        "image_url",
        "clearance",
    }
    assert required_keys.issubset(robot.keys())
    assert robot["status"] == "active"
    assert robot["kills"] == 0
    assert robot["current_hp"] == robot["max_hp"] == robot["hit_points"]
    assert 12 <= robot["max_hp"] <= 60  # balanced field companion, never a 200+ HP Warbot
    assert robot["quarter_hp_threshold"] == max(1, robot["max_hp"] // 4)
    assert "mental_poison_immune" in robot["features"]
    assert len(robot["attacks"]) >= 1
    assert len(robot["weapons"]) == len(robot["attacks"])

    if tier == "utility":
        assert robot["tier"] == "utility"
        assert robot["armor_class"] == 3
        assert robot["energy_screen_max_hp"] == 0
        assert robot["image_url"] == "/assets/images/robots/companion-utility.webp"
    elif tier == "medical_recon":
        assert robot["tier"] == "medical_recon"
        assert robot["armor_class"] == 3
        assert "medical_patch" in robot["features"]
        assert "sensor_targeting" in robot["features"]
        assert robot["image_url"] == "/assets/images/robots/companion-medical-recon.webp"
    elif tier == "security":
        assert robot["tier"] == "security"
        assert robot["armor_class"] == 2
        assert 10 <= robot["energy_screen_max_hp"] <= 25
        assert robot["energy_screen_hp"] == robot["energy_screen_max_hp"]
        assert "frontline_guard" in robot["features"]
        assert "sensor_targeting" in robot["features"]
        assert "energy_screen" in robot["features"]
        assert robot["image_url"] == "/assets/images/robots/companion-security.webp"
    else:
        assert robot["tier"] in ("utility", "medical_recon", "security")
        assert robot["image_url"].startswith("/assets/images/robots/companion-")
        assert len(robot["name"]) > 0

    asset_rel = robot["image_url"].removeprefix("/assets/images/")
    assert (REPO_ROOT / "assets" / "images" / asset_rel).is_file()


def test_roll_companion_robot_invalid_tier_raises(game_data: GameData) -> None:
    with pytest.raises(ValueError, match="Unsupported companion tier"):
        roll_companion_robot(game_data, tier="warbot_titan")


def test_legacy_phase10_companion_normalization_non_mutating() -> None:
    legacy_entry: dict[str, Any] = {
        "id": "custom-escort-3-aa11bb",
        "slug": "custom-escort-3-aa11bb",
        "name": "Escort-3",
        "classification": "Security",
        "armor_class": 2,
        "hit_points": 32,
        "max_hp": 32,
        "energy_screen_hp": 15,
        "security_stage": 3,
        "weapons": ["Laser Carbine"],
        "movement": "18m/turn",
    }
    char = _make_character().model_copy(update={"companions": [legacy_entry]})

    active = get_active_companion_robot(char)
    assert active is not None
    assert active["current_hp"] == 32
    assert active["energy_screen_max_hp"] == 15
    assert active["quarter_hp_threshold"] == 8
    assert active["status"] == "active"
    assert len(active["attacks"]) == 1
    assert "mental_poison_immune" in active["features"]
    # Input entry must NOT have been mutated!
    assert "current_hp" not in legacy_entry
    assert "attacks" not in legacy_entry


# ---------------- 2. Single Active Companion Limit & Wreck Replacement ----------------


def test_single_active_companion_limit_and_destroyed_replacement(
    game_data: GameData,
) -> None:
    char = _make_character()
    bot1 = roll_companion_robot(game_data, character=char, tier="utility", name="Bolt-1", rng=random.Random(1))
    bot2 = roll_companion_robot(game_data, character=char, tier="security", name="Guard-2", rng=random.Random(2))

    _, char_with_1 = assign_robot_to_character(char, bot1)
    assert len(char_with_1.companions) == 1

    # Second distinct active companion is blocked
    with pytest.raises(ValueError, match="active companion robot"):
        assign_robot_to_character(char_with_1, bot2)

    # Updating the SAME slug in place is allowed
    _, updated_same = assign_robot_to_character(char_with_1, bot1)
    assert len(updated_same.companions) == 1

    # Once bot1 is destroyed in combat, bot2 cleanly replaces the wreck!
    destroyed_state = {**bot1, "current_hp": 0, "status": "destroyed", "kills": 2}
    char_wreck = sync_companion_combat_state(char_with_1, destroyed_state)
    assert get_active_companion_robot(char_wreck) is None
    latest = get_latest_companion_robot(char_wreck)
    assert latest is not None
    assert latest["status"] == "destroyed"
    assert latest["kills"] == 2

    rec2, char_with_2 = assign_robot_to_character(char_wreck, bot2)
    assert rec2["name"] == "Guard-2"
    assert len(char_with_2.companions) == 1
    assert get_active_companion_robot(char_with_2)["slug"] == bot2["slug"]


# ---------------- 3. Companion Auto-Turn: Attack, Stun, Kills, Sensor +1, Degradation ----------------


def test_companion_turn_attack_kills_stun_and_degradation(game_data: GameData) -> None:
    security_bot = roll_companion_robot(
        game_data,
        tier="security",
        name="Aegis-4",
        rng=random.Random(7),
    )
    security_bot["attacks"] = [
        {
            "name": "Stun Ray Pod",
            "damage_dice": "2d6",
            "attack_type": "ranged",
            "flavor_kind": "stun",
            "stun_turns": 2,
        }
    ]
    # Find a seed that hits AC 10 and rolls >= 4 damage to kill a 3 HP monster
    hit_res = None
    for seed in range(1, 50):
        res = resolve_companion_robot_turn(
            game_data,
            companion_robot=security_bot,
            living_monsters=[
                {"index": 1, "name": "Badder #1", "hp": 3, "max_hp": 12, "ac": 10, "stunned_turns": 0}
            ],
            target_index=1,
            explorer_name="Talia",
            explorer_hp=30,
            explorer_max_hp=36,
            rng=random.Random(seed),
        )
        if res["hit"]:
            hit_res = res
            break

    assert hit_res is not None
    assert hit_res["acted"] is True
    assert hit_res["action_kind"] == "attack"
    assert hit_res["sensor_targeting_bonus"] == 1
    assert hit_res["degradation_tier"] == 0
    assert hit_res["target_defeated"] is True
    assert hit_res["target_new_hp"] == 0
    assert hit_res["target_stunned_turns"] == 2
    assert hit_res["companion_robot"]["kills"] == 1
    assert hit_res["flavor_line"]
    assert hit_res["mechanics_line"]

    # Verify 1/4-HP degradation reduces to-hit roll
    damaged_bot = dict(security_bot)
    damaged_bot["max_hp"] = 40
    damaged_bot["quarter_hp_threshold"] = 10
    damaged_bot["current_hp"] = 15  # 25 HP lost -> tier 2 (-2 to-hit)
    deg_res = resolve_companion_robot_turn(
        game_data,
        companion_robot=damaged_bot,
        living_monsters=[{"index": 1, "name": "Badder", "hp": 25, "max_hp": 25, "ac": 6}],
        rng=random.Random(12),
    )
    assert deg_res["degradation_tier"] == 2
    assert deg_res["modified_roll"] == deg_res["raw_roll"] + 1 - 2
    assert "-2 Degradation" in deg_res["mechanics_line"]


def test_medical_robotoid_auto_patches_below_half_hp_once_per_encounter(
    game_data: GameData,
) -> None:
    med_bot = roll_companion_robot(
        game_data,
        tier="medical_recon",
        name="Unit 7-Med",
        rng=random.Random(19),
    )
    monsters = [{"index": 1, "name": "Hoop", "hp": 18, "max_hp": 18, "ac": 6}]

    # Explorer at 10/36 (< 50% HP) -> Medical Patch triggers!
    patch_res = resolve_companion_robot_turn(
        game_data,
        companion_robot=med_bot,
        living_monsters=monsters,
        explorer_name="Talia",
        explorer_hp=10,
        explorer_max_hp=36,
        medical_patch_used=False,
        rng=random.Random(5),
    )
    assert patch_res["acted"] is True
    assert patch_res["action_kind"] == "medical_patch"
    assert 1 <= patch_res["explorer_healed"] <= 6
    assert patch_res["new_explorer_hp"] == 10 + patch_res["explorer_healed"]
    assert patch_res["medical_patch_used"] is True
    assert "Medical Patch" in patch_res["mechanics_line"]

    # Second turn with medical_patch_used=True -> attacks monster instead of healing again!
    atk_res = resolve_companion_robot_turn(
        game_data,
        companion_robot=med_bot,
        living_monsters=monsters,
        explorer_name="Talia",
        explorer_hp=12,
        explorer_max_hp=36,
        medical_patch_used=True,
        rng=random.Random(5),
    )
    assert atk_res["acted"] is True
    assert atk_res["action_kind"] == "attack"
    assert atk_res["explorer_healed"] == 0


def test_destroyed_companion_does_not_act(game_data: GameData) -> None:
    bot = roll_companion_robot(game_data, tier="utility", rng=random.Random(3))
    bot["current_hp"] = 0
    bot["status"] = "destroyed"
    res = resolve_companion_robot_turn(
        game_data,
        companion_robot=bot,
        living_monsters=[{"index": 1, "name": "Hoop", "hp": 15, "ac": 7}],
        rng=random.Random(3),
    )
    assert res["acted"] is False
    assert res["action_kind"] == "none"


# ---------------- 4. Monster Turn vs Companion: Screen, Immunities, Permanent Destruction ----------------


def test_monster_turn_energy_screen_absorption_and_permanent_destruction(
    game_data: GameData,
) -> None:
    # Synthetic heavy-hitting creature (HD 15, 3d6 slam) targeting a fragile shielded robot
    brute = {
        "slug": "test-brute",
        "name": "Iron Crusher",
        "stats": {"armor_class": "4", "hit_dice": "15", "movement": "12m/turn"},
        "combat_profile": {
            "armor_class": 4,
            "hit_dice": 15,
            "mental_strength": 10,
            "morale": 12,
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
        },
    }
    bot = roll_companion_robot(game_data, tier="security", name="Shield-Bot", rng=random.Random(4))
    bot["armor_class"] = 10  # Easy to hit for deterministic testing
    bot["max_hp"] = 20
    bot["current_hp"] = 20
    bot["hit_points"] = 20
    bot["energy_screen_max_hp"] = 12
    bot["energy_screen_hp"] = 12

    # 1) Verify Energy Screen absorbs damage first
    screen_hit_res = None
    for seed in range(1, 80):
        res = resolve_monster_turn(
            game_data,
            creature=brute,
            living_monsters=[{"index": 1, "label": "Iron Crusher", "current_hp": 60, "alive": True}],
            total_initial_count=1,
            character_ac=6,
            character_cn=14,
            character_hp=30,
            companion_robot=bot,
            rng=random.Random(seed),
        )
        comp_atks = [a for a in res["attacks"] if a.get("target") == "companion" and a["hit"]]
        if comp_atks and comp_atks[0]["screen_absorbed"] > 0:
            screen_hit_res = res
            break

    assert screen_hit_res is not None
    atk = next(a for a in screen_hit_res["attacks"] if a.get("target") == "companion")
    updated_bot = screen_hit_res["companion_robot"]
    assert atk["screen_absorbed"] > 0
    assert updated_bot["energy_screen_hp"] == 12 - atk["screen_absorbed"]
    assert updated_bot["current_hp"] == 20 - atk["damage"]
    assert atk["screen_absorbed"] + atk["damage"] == atk["raw_damage"]

    # 2) Verify permanent destruction at 0 HP
    near_dead_bot = normalize_companion_robot({**bot, "current_hp": 3, "energy_screen_hp": 0})
    destroy_res = None
    for seed in range(1, 80):
        res = resolve_monster_turn(
            game_data,
            creature=brute,
            living_monsters=[{"index": 1, "label": "Iron Crusher", "current_hp": 60, "alive": True}],
            total_initial_count=1,
            character_ac=6,
            character_cn=14,
            character_hp=30,
            companion_robot=near_dead_bot,
            rng=random.Random(seed),
        )
        if res["companion_destroyed"]:
            destroy_res = res
            break

    assert destroy_res is not None
    assert destroy_res["companion_robot"]["status"] == "destroyed"
    assert destroy_res["companion_robot"]["current_hp"] == 0
    assert destroy_res["companion_robot"]["hit_points"] == 0
    assert destroy_res["companion_robot"]["energy_screen_hp"] == 0


def test_monster_turn_companion_mental_and_poison_immunity(game_data: GameData) -> None:
    psychic_venom = {
        "slug": "test-esper-viper",
        "name": "Esper Viper",
        "stats": {"armor_class": "5", "hit_dice": "14", "movement": "12m/turn"},
        "combat_profile": {
            "armor_class": 5,
            "hit_dice": 14,
            "mental_strength": 18,
            "morale": 12,
            "attack_mode": "all",
            "attacks": [
                {
                    "name": "Psychic Lance",
                    "count": 1,
                    "damage_dice": "3d6",
                    "attack_type": "mental",
                    "flavor_kind": "psychic",
                    "mental_attack_ms": 18,
                },
                {
                    "name": "Venom Fang",
                    "count": 1,
                    "damage_dice": "1d4",
                    "attack_type": "melee",
                    "flavor_kind": "bite",
                    "poison_intensity": 16,
                    "poison_paralytic": True,
                },
            ],
            "immunities": [],
            "resistances": [],
        },
    }
    bot = roll_companion_robot(game_data, tier="utility", name="Tin-Scout", rng=random.Random(11))
    bot["armor_class"] = 10
    bot["max_hp"] = 30
    bot["current_hp"] = 30

    matched_res = None
    for seed in range(1, 80):
        res = resolve_monster_turn(
            game_data,
            creature=psychic_venom,
            living_monsters=[{"index": 1, "label": "Esper Viper", "current_hp": 40, "alive": True}],
            total_initial_count=1,
            character_ac=6,
            character_cn=14,
            character_hp=30,
            companion_robot=bot,
            rng=random.Random(seed),
        )
        comp_atks = [a for a in res["attacks"] if a.get("target") == "companion"]
        if len(comp_atks) == 2 and comp_atks[1]["hit"]:
            matched_res = res
            break

    assert matched_res is not None
    mental_atk, poison_atk = [a for a in matched_res["attacks"] if a.get("target") == "companion"]
    assert mental_atk["companion_immune"] == "mental"
    assert mental_atk["damage"] == 0
    assert mental_atk["hit"] is False
    assert poison_atk["companion_immune"] == "poison"
    assert poison_atk["poison"]["outcome"] == "immune"
    assert matched_res["character_paralyzed"] is False


# ---------------- 5. Field Repair, Narration & Start Combat ----------------


def test_repair_companion_on_character_rules(game_data: GameData) -> None:
    char = _make_character(domars=100)
    bot = roll_companion_robot(game_data, character=char, tier="security", rng=random.Random(9))
    _, char = assign_robot_to_character(char, bot)

    # Full HP & Screen -> rejected
    with pytest.raises(ValueError, match="full Chassis HP"):
        repair_companion_on_character(char, game_data)

    # Damaged active companion -> repaired cleanly for max(5, missing_hp * 2 + missing_screen) Domars
    damaged_state = {
        **bot,
        "current_hp": bot["max_hp"] - 6,
        "energy_screen_hp": max(0, bot["energy_screen_max_hp"] - 5),
    }
    char_damaged = sync_companion_combat_state(char, damaged_state)
    expected_cost = max(5, 6 * 2 + min(5, bot["energy_screen_max_hp"]))
    res, char_repaired = repair_companion_on_character(char_damaged, game_data)
    assert res["repaired_hp"] == 6
    assert res["cost_domars"] == expected_cost
    assert res["new_domars"] == 100 - expected_cost
    assert char_repaired.companions[0]["current_hp"] == bot["max_hp"]
    assert char_repaired.companions[0]["energy_screen_hp"] == bot["energy_screen_max_hp"]

    # Insufficient Domars -> rejected
    poor_char = char_damaged.model_copy(update={"domars": 2})
    with pytest.raises(ValueError, match="Insufficient Domars"):
        repair_companion_on_character(poor_char, game_data)

    # Destroyed wreck -> cannot be field-repaired!
    wreck_char = sync_companion_combat_state(char, {**bot, "current_hp": 0, "status": "destroyed"})
    with pytest.raises(ValueError, match="Destroyed companion robot cannot be field-repaired"):
        repair_companion_on_character(wreck_char, game_data)


def test_start_combat_includes_active_companion_and_narration(game_data: GameData) -> None:
    char = _make_character()
    bot = roll_companion_robot(game_data, character=char, tier="medical_recon", name="Unit 7-Med", rng=random.Random(8))
    _, char_with_bot = assign_robot_to_character(char, bot)

    started = start_combat(game_data, creature_slug="badder", character=char_with_bot, rng=random.Random(42))
    assert started["companion_robot"] is not None
    assert started["companion_robot"]["name"] == "Unit 7-Med"
    assert any("Unit 7-Med" in line for line in started["log"])
    assert any("Unit 7-Med" in entry["mechanics"] for entry in started["log_entries"])

    # Direct flavor checks
    rng = random.Random(1)
    assert "Unit 7-Med" in narrate_companion_start("Unit 7-Med", "Talia", rng)
    assert "Badder" in narrate_companion_attack("Unit 7-Med", "Laser Cutter", "Badder", True, 9, False, 0, "laser", rng)
    assert "Talia" in narrate_companion_medical_patch("Unit 7-Med", "Talia", 5, rng)
    assert "Unit 7-Med" in narrate_companion_damaged("Unit 7-Med", "Badder", "Bite", 6, 4, 0, 14, 1, False, rng)
    assert "Unit 7-Med" in narrate_companion_immunity("Unit 7-Med", "Esper", "mental", rng)


# ---------------- 6. Full REST API End-to-End Lifecycle ----------------


def test_api_companion_robot_full_lifecycle(isolated_client: TestClient) -> None:
    # 1. Create saved explorer with 100 Domars
    char = _make_character(name="Renn Vance", domars=100, stage_id=3)
    create_resp = isolated_client.post(
        "/api/characters",
        json={"character": char.model_dump(mode="json")},
    )
    assert create_resp.status_code == 201
    char_id = create_resp.json()["id"]

    # 2. Roll a security companion robot via POST /api/workshop/roll-companion
    roll_resp = isolated_client.post(
        "/api/workshop/roll-companion",
        json={"char_id": char_id, "tier": "security", "name": "Servo-Guard IX", "seed": 21},
    )
    assert roll_resp.status_code == 200
    comp = roll_resp.json()["companion"]
    assert comp["name"] == "Servo-Guard IX"
    assert comp["tier"] == "security"
    assert comp["status"] == "active"
    assert len(roll_resp.json()["character"]["companions"]) == 1

    # 3. Rolling a second companion while active returns HTTP 400
    blocked = isolated_client.post(
        "/api/workshop/roll-companion",
        json={"char_id": char_id, "tier": "utility", "seed": 22},
    )
    assert blocked.status_code == 400

    # 4. Start combat returns companion_robot
    start_resp = isolated_client.post(
        "/api/combat/start",
        json={"creature_slug": "badder", "char_id": char_id, "seed": 55},
    )
    assert start_resp.status_code == 200
    start_body = start_resp.json()
    assert start_body["companion_robot"]["slug"] == comp["slug"]

    # 5. Companion turn via POST /api/combat/companion-turn
    comp_turn_resp = isolated_client.post(
        "/api/combat/companion-turn",
        json={
            "companion_robot": start_body["companion_robot"],
            "living_monsters": [
                {"index": 1, "name": "Badder #1", "hp": 12, "max_hp": 12, "ac": 7, "stunned_turns": 0}
            ],
            "target_index": 1,
            "explorer_name": "Renn Vance",
            "explorer_hp": 36,
            "explorer_max_hp": 36,
            "medical_patch_used": False,
            "seed": 14,
        },
    )
    assert comp_turn_resp.status_code == 200
    assert comp_turn_resp.json()["acted"] is True

    # 6. Persist surviving damaged state via POST /api/combat/aftermath
    damaged_state = {
        **comp,
        "current_hp": max(1, comp["max_hp"] - 5),
        "energy_screen_hp": 0,
        "kills": 1,
    }
    aftermath_resp = isolated_client.post(
        "/api/combat/aftermath",
        json={
            "defeated_max_hps": [12],
            "char_id": char_id,
            "remaining_hp": 32,
            "companion_robot_state": damaged_state,
            "roll_salvage": False,
            "save_to_character": True,
            "seed": 10,
        },
    )
    assert aftermath_resp.status_code == 200
    persisted_comp = aftermath_resp.json()["character"]["companions"][0]
    assert persisted_comp["current_hp"] == damaged_state["current_hp"]
    assert persisted_comp["energy_screen_hp"] == 0
    assert persisted_comp["kills"] == 1

    # 7. Field-repair surviving damaged companion via POST /api/workshop/repair-companion
    repair_resp = isolated_client.post(
        "/api/workshop/repair-companion",
        json={"char_id": char_id},
    )
    assert repair_resp.status_code == 200
    repair_body = repair_resp.json()
    assert repair_body["repaired_hp"] == 5
    assert repair_body["repaired_screen"] == comp["energy_screen_max_hp"]
    assert repair_body["companion"]["current_hp"] == comp["max_hp"]
    assert repair_body["companion"]["energy_screen_hp"] == comp["energy_screen_max_hp"]
    assert repair_body["character"]["domars"] < 100

    # 8. Persist permanent destruction on Flee/Defeat via POST /api/combat/sync-companion
    destroyed_state = {**comp, "current_hp": 0, "energy_screen_hp": 0, "status": "destroyed", "kills": 3}
    sync_resp = isolated_client.post(
        "/api/combat/sync-companion",
        json={"char_id": char_id, "companion_robot_state": destroyed_state},
    )
    assert sync_resp.status_code == 200
    synced_comp = sync_resp.json()["character"]["companions"][0]
    assert synced_comp["status"] == "destroyed"
    assert synced_comp["current_hp"] == 0
    assert synced_comp["kills"] == 3

    # 9. Repairing a destroyed wreck returns HTTP 400
    bad_repair = isolated_client.post(
        "/api/workshop/repair-companion",
        json={"char_id": char_id},
    )
    assert bad_repair.status_code == 400
    assert "destroyed" in bad_repair.json()["detail"].lower()

    # 10. Rolling a brand-new companion robot immediately succeeds after destruction!
    roll_new = isolated_client.post(
        "/api/workshop/roll-companion",
        json={"char_id": char_id, "tier": "medical_recon", "name": "Caduceus-3", "seed": 99},
    )
    assert roll_new.status_code == 200
    new_comp = roll_new.json()["companion"]
    assert new_comp["name"] == "Caduceus-3"
    assert new_comp["status"] == "active"
    assert len(roll_new.json()["character"]["companions"]) == 1


def test_mcp_combat_action_companion_turn_monster_turn_and_aftermath(
    tmp_path: Path,
    game_data: GameData,
) -> None:
    from app.engine.character_store import CharacterStore
    from app.server.mcp_server import create_mcp_server

    settings = Settings(
        app_root=REPO_ROOT / "app",
        repo_root=REPO_ROOT,
        data_dir=DATA_DIR,
        web_dir=REPO_ROOT / "web",
        characters_dir=tmp_path / "characters",
        workshop_dir=tmp_path / "workshop_creatures",
        legacy_characters_dir=None,
        images_dir=REPO_ROOT / "assets" / "images",
    )
    char_store = CharacterStore(
        characters_dir=settings.characters_dir,
        legacy_characters_dir=None,
        game_data=game_data,
    )
    char = _make_character(name="MCP Explorer", domars=80)
    bot = roll_companion_robot(game_data, character=char, tier="security", name="MCP-Guard", rng=random.Random(3))
    _, char_with_bot = assign_robot_to_character(char, bot)
    saved = char_store.save_character(char_with_bot)
    assert saved.id is not None

    mcp = create_mcp_server(settings)
    combat_tool = mcp._tool_manager.get_tool("app_combat_action")
    assert combat_tool is not None

    # 1. companion_turn action
    comp_res = combat_tool.fn(
        action="companion_turn",
        payload={
            "companion_robot": bot,
            "living_monsters": [{"index": 1, "name": "Badder", "hp": 12, "ac": 7}],
            "target_index": 1,
            "explorer_name": "MCP Explorer",
            "explorer_hp": 36,
            "explorer_max_hp": 36,
            "seed": 7,
        },
    )
    assert comp_res["acted"] is True
    assert comp_res["action_kind"] == "attack"

    # 2. monster_turn forwarding companion_robot
    mt_res = combat_tool.fn(
        action="monster_turn",
        payload={
            "creature_slug": "badder",
            "living_monsters": [{"index": 1, "label": "Badder", "current_hp": 12, "alive": True}],
            "total_initial_count": 1,
            "char_id": saved.id,
            "companion_robot": bot,
            "seed": 9,
        },
    )
    assert mt_res["companion_robot"] is not None
    assert "companion_destroyed" in mt_res

    # 3. aftermath persisting companion_robot_state
    aft_res = combat_tool.fn(
        action="aftermath",
        payload={
            "defeated_max_hps": [12],
            "char_id": saved.id,
            "remaining_hp": 30,
            "companion_robot_state": {**bot, "current_hp": 10, "kills": 2},
            "roll_salvage": False,
            "save_to_character": True,
            "seed": 5,
        },
    )
    assert aft_res["saved"] is True
    reloaded = char_store.get_character(saved.id)
    assert reloaded is not None
    assert reloaded.companions[0]["current_hp"] == 10
    assert reloaded.companions[0]["kills"] == 2
