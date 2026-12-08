"""Phase 10 tests: Playable Workshop Creatures, Robots, Stage I.D. Clearance, and Companions."""

from __future__ import annotations

import random
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.engine.character_store import CharacterStore, CharacterUpdateRequest
from app.engine.characters import (
    Attributes,
    CharacterSheet,
    CharacterType,
    compute_derived_modifiers,
)
from app.engine.combat import parse_creature_combat_profile
from app.engine.data_store import GameData, load_game_data
from app.engine.workshop import (
    DEFAULT_MUTANT_IMAGE_URL,
    DEFAULT_ROBOT_IMAGE_URL,
    build_combat_creature_from_mutant,
    build_combat_creature_from_robot,
    build_custom_robot,
    evaluate_robot_clearance,
    generate_mutant_creature,
)
from app.engine.workshop_store import (
    WorkshopStore,
    assign_robot_to_character,
    validate_workshop_slug,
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
    char_type: CharacterType = CharacterType.HUMANOID,
    stage_id: int | None = None,
    name: str = "Kael of the Ruins",
) -> CharacterSheet:
    attrs = Attributes(
        mental_strength=14,
        intelligence=13,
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
        max_hp=42,
        current_hp=42,
        armor_class=6,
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


# ---------------- 1978 5-Stage Robot I.D. Clearance ----------------


def test_evaluate_robot_clearance_none() -> None:
    char = _make_character(char_type=CharacterType.PSH, stage_id=3)
    res = evaluate_robot_clearance(char, None)
    assert res["applicable"] is False
    assert res["status"] == "none"
    assert res["robot_stage"] is None
    assert res["can_stand_down"] is False
    assert res["initiative_bonus"] == 0


def test_evaluate_robot_clearance_authorized_stage_id() -> None:
    mutant_officer = _make_character(char_type=CharacterType.HUMANOID, stage_id=4)
    res_equal = evaluate_robot_clearance(mutant_officer, 4)
    assert res_equal["applicable"] is True
    assert res_equal["status"] == "authorized"
    assert res_equal["robot_stage"] == 4
    assert res_equal["explorer_stage_id"] == 4
    assert res_equal["can_stand_down"] is True
    assert res_equal["initiative_bonus"] == 2
    assert "Stage 4 I.D. verified" in res_equal["summary"]

    res_higher = evaluate_robot_clearance(mutant_officer, 2)
    assert res_higher["status"] == "authorized"
    assert res_higher["can_stand_down"] is True
    assert res_higher["initiative_bonus"] == 2


def test_evaluate_robot_clearance_cautious_psh() -> None:
    psh = _make_character(char_type=CharacterType.PSH, stage_id=2)
    res = evaluate_robot_clearance(psh, 4)
    assert res["applicable"] is True
    assert res["status"] == "cautious"
    assert res["is_psh"] is True
    assert res["can_stand_down"] is False
    assert res["initiative_bonus"] == 1
    assert "Pure Strain Human biometric recognized" in res["summary"]


def test_evaluate_robot_clearance_hostile_mutant_and_none_char() -> None:
    mutant = _make_character(char_type=CharacterType.MUTATED_ANIMAL, stage_id=1)
    res = evaluate_robot_clearance(mutant, 3)
    assert res["applicable"] is True
    assert res["status"] == "hostile"
    assert res["is_psh"] is False
    assert res["can_stand_down"] is False
    assert res["initiative_bonus"] == 0
    assert "security protocol" in res["summary"].lower()

    res_no_char = evaluate_robot_clearance(None, 2)
    assert res_no_char["applicable"] is True
    assert res_no_char["status"] == "hostile"
    assert res_no_char["explorer_stage_id"] is None


# ---------------- Combat Profile Builders ----------------


def test_build_combat_creature_from_mutant_scales_and_maps_mutations() -> None:
    mutant_payload = {
        "name": "Apex Ash Wolf",
        "base_type": "animal",
        "base_species": "Gray Wolf",
        "generations": 7,
        "sentient": True,
        "stats": {
            "hit_dice": 8,
            "hit_points": 32,
            "armor_class": 4,
            "mental_strength": 15,
            "intelligence": 12,
            "movement": "15m/turn",
        },
        "physical_mutations": [
            {"name": "Heat Generation", "description": "Intense heat beam."},
            {"name": "Electrical Generation", "description": "High voltage arcs."},
            {"name": "Sonic Attack Ability", "description": "Sonic blast."},
        ],
        "plant_mutations": [],
        "mental_mutations": [
            {"name": "Mental Blast", "description": "Psychic shockwave."},
            {"name": "Life Leech", "description": "Drains vitality."},
        ],
    }

    creature = build_combat_creature_from_mutant(mutant_payload, slug="custom-apex-wolf-1a2b3c")
    assert creature["slug"] == "custom-apex-wolf-1a2b3c"
    assert creature["name"] == "Apex Ash Wolf"
    assert creature["base_species"] == "Gray Wolf"
    assert creature["image_url"] == DEFAULT_MUTANT_IMAGE_URL
    assert creature["is_custom"] is True
    assert creature["workshop_kind"] == "mutant_creature"
    assert creature["source_data"]["name"] == "Apex Ash Wolf"

    cp = creature["combat_profile"]
    assert cp["hit_dice"] == 8
    assert cp["armor_class"] == 4
    assert cp["mental_strength"] == 15
    assert cp["morale"] == 9
    assert cp["attack_mode"] == "choose"

    attacks_by_name = {atk["name"]: atk for atk in cp["attacks"]}
    assert attacks_by_name["Bite / Claw Strike"]["damage_dice"] == "3d6"
    assert attacks_by_name["Heat Generation"]["damage_dice"] == "4d6"
    assert attacks_by_name["Electrical Generation"]["damage_dice"] == "3d6"
    assert attacks_by_name["Sonic Attack"]["damage_dice"] == "3d6"
    assert attacks_by_name["Mental Blast"]["attack_type"] == "mental"
    assert attacks_by_name["Mental Blast"]["mental_attack_ms"] == 15
    assert attacks_by_name["Life Leech"]["mental_attack_ms"] == 15

    # Verify full compatibility with Combat Arena's parse_creature_combat_profile
    parsed = parse_creature_combat_profile(creature)
    assert parsed["hit_dice"] == 8
    assert parsed["armor_class"] == 4
    assert len(parsed["attacks"]) == len(cp["attacks"])


def test_build_combat_creature_from_plant_mutations_and_hd_scaling() -> None:
    low_hd_plant = {
        "name": "Venom Briar",
        "base_type": "plant",
        "base_species": "Bramble Bush",
        "generations": 2,
        "sentient": False,
        "stats": {
            "hit_dice": 3,
            "hit_points": 12,
            "armor_class": 6,
            "mental_strength": 8,
            "movement": "Immobile (rooted)",
        },
        "physical_mutations": [],
        "plant_mutations": [
            {"name": "Poison Throwing Thorns", "description": "Venomous barbs."},
            {"name": "Dissolving Juices", "description": "Corrosive sap."},
        ],
        "mental_mutations": [],
    }

    creature = build_combat_creature_from_mutant(low_hd_plant, slug="custom-venom-briar-0001")
    cp = creature["combat_profile"]
    assert "mental" in cp["immunities"]
    attacks_by_name = {atk["name"]: atk for atk in cp["attacks"]}
    assert attacks_by_name["Tendril Strike"]["damage_dice"] == "1d6"
    assert attacks_by_name["Poison Throwing Thorns"]["poison_intensity"] is not None
    assert attacks_by_name["Dissolving Juices"]["flavor_kind"] == "acid"

    parsed = parse_creature_combat_profile(creature)
    assert parsed["poison_intensity"] is not None


def test_build_combat_creature_from_custom_and_archetype_robots(game_data: GameData) -> None:
    custom_robot = build_custom_robot(
        game_data,
        name="Aegis-9 Warden",
        power_source="B",
        sensors=["A", "B"],
        control_mode="E",
        construction=["A", "B", "C", "E"],
        movement_kph=50,
        weapons=["Laser Battery", "Mark VII Blaster", "Stun Rod", "Micro-Missile Pod"],
        security_stage=5,
        rng=random.Random(77),
    )

    built = build_combat_creature_from_robot(custom_robot, slug="custom-aegis-9-abc123")
    assert built["slug"] == "custom-aegis-9-abc123"
    assert built["base_species"] == "Robotic Unit"
    assert built["image_url"] == DEFAULT_ROBOT_IMAGE_URL
    assert built["is_custom"] is True
    assert built["workshop_kind"] == "robot"
    assert built["security_stage"] == 5
    assert built["energy_screen_hp"] == 100

    cp = built["combat_profile"]
    assert cp["immunities"] == ["mental", "poison"]
    assert cp["morale"] == 12
    by_name = {a["name"]: a for a in cp["attacks"]}
    assert by_name["Laser Battery"]["damage_dice"] == "4d6"
    assert by_name["Laser Battery"]["flavor_kind"] == "laser"
    assert by_name["Mark VII Blaster"]["damage_dice"] == "5d6"
    assert by_name["Stun Rod"]["damage_dice"] == "2d6"
    assert by_name["Micro-Missile Pod"]["damage_dice"] == "5d6"

    parsed = parse_creature_combat_profile(built)
    assert "mental" in parsed["immunities"]
    assert "poison" in parsed["immunities"]

    # Unarmed robot defaults to 2d6 Manipulator Slam
    unarmed = build_custom_robot(
        game_data,
        name="Hauler-1",
        power_source="D",
        sensors=["A"],
        control_mode="A",
        construction=["A", "B"],
        movement_kph=20,
        weapons=[],
        security_stage=1,
        rng=random.Random(5),
    )
    unarmed_combat = build_combat_creature_from_robot(unarmed, slug="custom-hauler-1")
    assert unarmed_combat["combat_profile"]["attacks"][0]["name"] == "Manipulator Slam"
    assert unarmed_combat["combat_profile"]["attacks"][0]["damage_dice"] == "2d6"

    # Official robot archetype from data/robots.json
    warbot = next(a for a in game_data.robots["archetypes"] if a["id"] == "warbot")
    warbot_combat = build_combat_creature_from_robot(warbot, slug="custom-warbot-01")
    assert warbot_combat["stats"]["hit_dice"] == "500 Hit Points"
    assert warbot_combat["energy_screen_hp"] == 200
    assert warbot_combat["security_stage"] == 5
    assert parse_creature_combat_profile(warbot_combat)["armor_class"] == 1


# ---------------- WorkshopStore Persistence & Security ----------------


def test_workshop_store_crud_ordering_and_path_traversal(
    tmp_path: Path,
    game_data: GameData,
) -> None:
    store = WorkshopStore(tmp_path / "workshop_creatures")
    assert store.list_creatures() == []

    mutant = generate_mutant_creature(
        game_data,
        base_type="animal",
        generations=4,
        base_species="Black Bear",
        rng=random.Random(11),
    )
    saved_mutant = store.save_mutant_creature(mutant, custom_name="Crater Kodiak")
    assert saved_mutant["slug"].startswith("custom-crater-kodiak-")
    assert saved_mutant["name"] == "Crater Kodiak"
    assert saved_mutant["workshop_kind"] == "mutant_creature"

    time.sleep(0.01)
    robot = build_custom_robot(
        game_data,
        name="Sentinel Mk IV",
        power_source="B",
        sensors=["A", "B"],
        control_mode="D",
        construction=["A", "B", "E"],
        movement_kph=40,
        weapons=["Laser Cannon"],
        security_stage=4,
        rng=random.Random(19),
    )
    saved_robot = store.save_robot(robot)
    assert saved_robot["slug"].startswith("custom-sentinel-mk-iv-")
    assert saved_robot["workshop_kind"] == "robot"

    all_items = store.list_creatures()
    assert len(all_items) == 2
    assert all_items[0]["slug"] == saved_robot["slug"]
    assert all_items[1]["slug"] == saved_mutant["slug"]

    assert [x["slug"] for x in store.list_creatures(kind="mutant_creature")] == [
        saved_mutant["slug"]
    ]
    assert [x["slug"] for x in store.list_creatures(kind="robot")] == [saved_robot["slug"]]

    loaded = store.get_creature(saved_robot["slug"])
    assert loaded is not None
    assert loaded["security_stage"] == 4
    assert store.get_creature("nonexistent-valid-slug") is None

    assert store.delete_creature(saved_mutant["slug"]) is True
    assert store.delete_creature(saved_mutant["slug"]) is False
    assert store.get_creature(saved_mutant["slug"]) is None

    for bad_slug in ("../.env", "..\\secrets", "foo/bar", "UPPERCASE", "a" * 97, ""):
        with pytest.raises(ValueError):
            validate_workshop_slug(bad_slug)
        with pytest.raises(ValueError):
            store.get_creature(bad_slug)
        with pytest.raises(ValueError):
            store.delete_creature(bad_slug)


# ---------------- CharacterSheet Companions & Backward Compatibility ----------------


def test_character_sheet_companions_backward_compat_and_update(
    tmp_path: Path,
    game_data: GameData,
) -> None:
    # Existing saved JSON without companions field still validates cleanly
    legacy_payload = _make_character(char_type=CharacterType.PSH, stage_id=3).model_dump(
        mode="json"
    )
    legacy_payload.pop("companions", None)
    loaded_sheet = CharacterSheet.model_validate(legacy_payload)
    assert loaded_sheet.companions == []

    char_store = CharacterStore(
        characters_dir=tmp_path / "chars",
        legacy_characters_dir=None,
        game_data=game_data,
    )
    saved_char = char_store.save_character(loaded_sheet)
    assert saved_char.id is not None

    robot = build_custom_robot(
        game_data,
        name="Escort-3",
        power_source="A",
        sensors=["A"],
        control_mode="C",
        construction=["A", "B", "E"],
        movement_kph=30,
        weapons=["Laser Carbine"],
        security_stage=3,
        rng=random.Random(3),
    )
    robot_combat = build_combat_creature_from_robot(robot, slug="custom-escort-3-aa11bb")
    companion, with_comp = assign_robot_to_character(saved_char, robot_combat)
    assert companion["slug"] == "custom-escort-3-aa11bb"
    assert companion["clearance"]["status"] == "authorized"
    assert len(with_comp.companions) == 1

    # Updating via CharacterUpdateRequest preserves/updates companions properly
    updated = char_store.update_character(
        saved_char.id,
        CharacterUpdateRequest(companions=with_comp.companions),
    )
    assert updated is not None
    assert len(updated.companions) == 1
    assert updated.companions[0]["name"] == "Escort-3"

    # Passing companions=None does not clobber existing companions
    untouched = char_store.update_character(
        saved_char.id,
        CharacterUpdateRequest(notes="Patrol log updated"),
    )
    assert untouched is not None
    assert len(untouched.companions) == 1


# ---------------- REST API Integration Tests ----------------


def test_api_workshop_saved_and_assign_robot_lifecycle(
    isolated_client: TestClient,
    game_data: GameData,
) -> None:
    # Generate and save a mutant creature
    mutant_resp = isolated_client.post(
        "/api/workshop/mutant-creature",
        json={"base_type": "plant", "generations": 4, "base_species": "Pitcher Plant", "seed": 42},
    )
    assert mutant_resp.status_code == 200
    mutant_data = mutant_resp.json()

    save_mutant_resp = isolated_client.post(
        "/api/workshop/saved",
        json={"kind": "mutant_creature", "data": mutant_data, "name": "Swamp Maw"},
    )
    assert save_mutant_resp.status_code == 200
    saved_mutant = save_mutant_resp.json()
    mutant_slug = saved_mutant["slug"]
    assert saved_mutant["name"] == "Swamp Maw"
    assert saved_mutant["workshop_kind"] == "mutant_creature"
    assert "combat_profile" in saved_mutant

    # Build and save a custom robot
    robot_resp = isolated_client.post(
        "/api/workshop/robots/build",
        json={
            "name": "Warden-7",
            "power_source": "B",
            "sensors": ["A", "B"],
            "control_mode": "D",
            "construction": ["A", "B", "C", "E"],
            "movement_kph": 48,
            "weapons": ["Laser Battery", "Stun Baton"],
            "security_stage": 4,
            "seed": 88,
        },
    )
    assert robot_resp.status_code == 200
    robot_data = robot_resp.json()

    save_robot_resp = isolated_client.post(
        "/api/workshop/saved",
        json={"kind": "robot", "data": robot_data},
    )
    assert save_robot_resp.status_code == 200
    saved_robot = save_robot_resp.json()
    robot_slug = saved_robot["slug"]
    assert saved_robot["workshop_kind"] == "robot"
    assert saved_robot["security_stage"] == 4
    assert saved_robot["energy_screen_hp"] == 100

    # List & filter saved workshop creations
    list_all = isolated_client.get("/api/workshop/saved")
    assert list_all.status_code == 200
    assert list_all.json()["count"] == 2

    list_robots = isolated_client.get("/api/workshop/saved", params={"kind": "robot"})
    assert list_robots.status_code == 200
    assert list_robots.json()["count"] == 1
    assert list_robots.json()["items"][0]["slug"] == robot_slug

    # Fetch single creation & verify traversal/missing returns 404
    get_one = isolated_client.get(f"/api/workshop/saved/{robot_slug}")
    assert get_one.status_code == 200
    assert get_one.json()["name"] == "Warden-7"
    assert isolated_client.get("/api/workshop/saved/does-not-exist").status_code == 404
    assert isolated_client.get("/api/workshop/saved/..%2F.env").status_code == 404

    # Official Bestiary endpoint stays strictly at 48 creatures
    creatures_resp = isolated_client.get("/api/creatures")
    assert creatures_resp.status_code == 200
    assert len(creatures_resp.json()) == 48

    # Create a saved explorer (PSH with Stage 2 I.D. -> cautious toward Stage 4 Warden-7)
    char = _make_character(char_type=CharacterType.PSH, stage_id=2, name="Vera Vance")
    char_save_resp = isolated_client.post(
        "/api/characters",
        json={"character": char.model_dump(mode="json")},
    )
    assert char_save_resp.status_code == 201
    char_id = char_save_resp.json()["id"]

    # Reject assigning a mutant creature as a companion robot
    bad_assign = isolated_client.post(
        "/api/workshop/assign-robot",
        json={"char_id": char_id, "robot_slug": mutant_slug},
    )
    assert bad_assign.status_code == 400

    # Assign saved robot by slug
    assign_resp = isolated_client.post(
        "/api/workshop/assign-robot",
        json={"char_id": char_id, "robot_slug": robot_slug},
    )
    assert assign_resp.status_code == 200
    assign_body = assign_resp.json()
    assert assign_body["companion"]["slug"] == robot_slug
    assert assign_body["companion"]["clearance"]["status"] == "cautious"
    assert len(assign_body["character"]["companions"]) == 1

    # Re-assigning the same slug updates in place without duplicating
    reassign_resp = isolated_client.post(
        "/api/workshop/assign-robot",
        json={"char_id": char_id, "robot_slug": robot_slug},
    )
    assert reassign_resp.status_code == 200
    assert len(reassign_resp.json()["character"]["companions"]) == 1

    # Assigning a 2nd DIFFERENT active robot while 1st is active is blocked (1-active-companion rule)
    archetype = next(a for a in game_data.robots["archetypes"] if a["id"] == "light-cargo-lifter")
    blocked_second = isolated_client.post(
        "/api/workshop/assign-robot",
        json={"char_id": char_id, "robot_data": archetype},
    )
    assert blocked_second.status_code == 400
    assert "active companion robot" in blocked_second.json()["detail"].lower()

    # Release the 1st companion robot via DELETE
    del_comp = isolated_client.delete(f"/api/workshop/assign-robot/{char_id}/{robot_slug}")
    assert del_comp.status_code == 200
    assert len(del_comp.json()["companions"]) == 0

    # Removing again returns 404
    del_comp_again = isolated_client.delete(f"/api/workshop/assign-robot/{char_id}/{robot_slug}")
    assert del_comp_again.status_code == 404

    # Now assigning the ad-hoc robot via robot_data succeeds (Stage 1 -> authorized for Stage 2 Vera)
    assign_raw_resp = isolated_client.post(
        "/api/workshop/assign-robot",
        json={"char_id": char_id, "robot_data": archetype},
    )
    assert assign_raw_resp.status_code == 200
    raw_body = assign_raw_resp.json()
    assert raw_body["companion"]["clearance"]["status"] == "authorized"
    assert len(raw_body["character"]["companions"]) == 1

    # Confirm persisted on character GET
    char_get = isolated_client.get(f"/api/characters/{char_id}")
    assert char_get.status_code == 200
    assert len(char_get.json()["companions"]) == 1

    # Delete saved workshop creation
    del_saved = isolated_client.delete(f"/api/workshop/saved/{mutant_slug}")
    assert del_saved.status_code == 200
    assert del_saved.json() == {"deleted": True, "slug": mutant_slug}
    assert isolated_client.delete(f"/api/workshop/saved/{mutant_slug}").status_code == 404
