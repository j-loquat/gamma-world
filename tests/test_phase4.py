"""Phase 4 unit and API tests: Mutant Creature & Plant Lab + Robotic Unit Workshop."""

from __future__ import annotations

import random
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.engine.data_store import GameData, load_game_data
from app.engine.workshop import (
    _resolve_plant_table_data,
    build_custom_robot,
    generate_mutant_creature,
    list_plant_mutations,
    list_robot_archetypes,
)
from app.server.routers.workshop import router as workshop_router

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


@pytest.fixture(scope="module")
def game_data() -> GameData:
    return load_game_data(DATA_DIR)


@pytest.fixture(scope="module")
def client(game_data: GameData) -> TestClient:
    app = FastAPI()
    app.state.game_data = game_data
    app.include_router(workshop_router)
    return TestClient(app)


# ---------------- Plant Mutations Reference ----------------


def test_list_plant_mutations_returns_all_44(game_data: GameData) -> None:
    mutations = list_plant_mutations(game_data)
    assert len(mutations) == 44
    names = {m["name"] for m in mutations}
    assert "Adaptation" in names
    assert "Berries" in names
    assert "Boring Tendrils" in names
    assert "Roll an Extra Mutation" in names
    assert "Pick any one Mutation" in names


def test_list_plant_mutations_query_filtering(game_data: GameData) -> None:
    berries = list_plant_mutations(game_data, query="Turquoise")
    assert len(berries) == 1
    assert berries[0]["name"] == "Berries"
    assert berries[0]["has_table"] is True
    assert len(berries[0]["table_data"]) == 8

    defects = list_plant_mutations(game_data, query="defect")
    assert len(defects) >= 4
    assert all(m["is_defect"] for m in defects)


# ---------------- Mutant Creature & Sentient Plant Engine ----------------


def test_generate_plant_creature_deterministic(game_data: GameData) -> None:
    c1 = generate_mutant_creature(
        game_data,
        base_type="plant",
        generations=5,
        base_species="Pitcher Plant",
        rng=random.Random(42),
    )
    c2 = generate_mutant_creature(
        game_data,
        base_type="plant",
        generations=5,
        base_species="Pitcher Plant",
        rng=random.Random(42),
    )
    assert c1 == c2
    assert c1["base_type"] == "plant"
    assert c1["base_species"] == "Pitcher Plant"
    assert c1["generations"] == 5
    assert len(c1["plant_mutations"]) >= 5
    assert c1["physical_mutations"] == []
    assert c1["stats"]["hit_dice"] >= 1
    assert c1["stats"]["hit_points"] == sum(c1["stats"]["hp_rolls"])
    assert len(c1["generation_log"]) >= 5
    assert "1978 Gamma World" in c1["portrait_prompt"]
    assert "Pitcher Plant" in c1["portrait_prompt"]


def test_plant_embedded_table_data_resolution(game_data: GameData) -> None:
    all_plants = list_plant_mutations(game_data)
    berries_raw = next(m for m in all_plants if m["name"] == "Berries")
    tendrils_raw = next(m for m in all_plants if m["name"] == "Boring Tendrils")

    log_berries: list[str] = []
    resolved_berries = _resolve_plant_table_data(berries_raw, random.Random(7), log_berries)
    assert 1 <= resolved_berries["resolved_table_roll"] <= 8
    assert "color" in resolved_berries["resolved_table_entry"]
    assert "effect" in resolved_berries["resolved_table_entry"]
    assert resolved_berries["resolved_table_summary"]
    assert len(log_berries) == 1

    log_tendrils: list[str] = []
    resolved_tendrils = _resolve_plant_table_data(tendrils_raw, random.Random(7), log_tendrils)
    assert len(resolved_tendrils["resolved_table_entry"]["penetrations"]) == 5
    assert "duralloy" in resolved_tendrils["resolved_table_summary"]
    assert len(log_tendrils) == 1


def test_generate_animal_creature_deterministic(game_data: GameData) -> None:
    c1 = generate_mutant_creature(
        game_data,
        base_type="animal",
        generations=6,
        base_species="Gray Wolf",
        rng=random.Random(101),
    )
    c2 = generate_mutant_creature(
        game_data,
        base_type="animal",
        generations=6,
        base_species="Gray Wolf",
        rng=random.Random(101),
    )
    assert c1 == c2
    assert c1["base_type"] == "animal"
    assert c1["base_species"] == "Gray Wolf"
    assert c1["generations"] == 6
    assert c1["plant_mutations"] == []
    total_outcomes = (
        len(c1["physical_mutations"])
        + len(c1["mental_mutations"])
        + c1["heightened_intelligence_count"]
    )
    assert total_outcomes >= 6
    assert c1["stats"]["hit_points"] > 0
    assert c1["stats"]["armor_class"] in (4, 6)
    assert "Gray Wolf" in c1["portrait_prompt"]


def test_generate_humanoid_random_generations(game_data: GameData) -> None:
    creature = generate_mutant_creature(
        game_data,
        base_type="humanoid",
        generations=None,
        rng=random.Random(2026),
    )
    assert creature["base_type"] == "humanoid"
    assert 1 <= creature["generations"] <= 10
    assert creature["sentient"] is True
    assert any("1d10" in line for line in creature["generation_log"])


def test_generate_mutant_creature_validation(game_data: GameData) -> None:
    with pytest.raises(ValueError, match="Unsupported base_type"):
        generate_mutant_creature(game_data, base_type="fungi")

    with pytest.raises(ValueError, match="between 1 and 10"):
        generate_mutant_creature(game_data, base_type="animal", generations=11)


# ---------------- Robotic Unit Catalog & Builder ----------------


def test_list_robot_archetypes_complete(game_data: GameData) -> None:
    catalog = list_robot_archetypes(game_data)
    assert len(catalog["archetypes"]) == 18
    assert len(catalog["operational_modes"]) == 3
    assert len(catalog["security_id_stages"]["stages"]) == 5
    assert len(catalog["security_id_stages"]["common_color_keying"]) == 7

    archetype_names = {a["name"] for a in catalog["archetypes"]}
    assert "Death Machine" in archetype_names
    assert "Warbot" in archetype_names
    assert "Think Tank" in archetype_names
    assert "Light Cargo Lifter" in archetype_names

    checklist = catalog["design_checklist"]
    assert len(checklist["power_sources"]["primary"]) == 2
    assert len(checklist["power_sources"]["auxiliary"]) == 3
    assert len(checklist["sensors"]) == 7
    assert len(checklist["control"]) == 8
    assert len(checklist["construction"]) == 5


def test_build_custom_robot_movement_and_stats(game_data: GameData) -> None:
    robot = build_custom_robot(
        game_data,
        name="Aegis-9 Warden",
        power_source="B",
        sensors=["A", "B", "D"],
        control_mode="E",
        construction=["A", "B", "C", "E"],
        movement_kph=50,
        weapons=["Laser Battery", "Paralysis Rod"],
        security_stage=5,
        rng=random.Random(77),
    )
    assert robot["name"] == "Aegis-9 Warden"
    assert robot["classification"] == "Military / Security"
    assert robot["movement"]["kph"] == 50.0
    assert robot["movement"]["meters_per_turn"] == 140.0
    assert robot["stats"]["armor_class"] == 1
    assert robot["stats"]["energy_screen_hp"] == 100
    assert robot["stats"]["hit_points"] == sum(robot["stats"]["hp_rolls"])
    assert robot["stats"]["quarter_hp_threshold"] == max(1, robot["stats"]["hit_points"] // 4)
    assert robot["security_clearance"]["roman"] == "V"
    assert "Aegis-9 Warden" in robot["portrait_prompt"]
    assert "Laser Battery" in robot["portrait_prompt"]


def test_build_custom_robot_civilian_and_validation(game_data: GameData) -> None:
    civilian = build_custom_robot(
        game_data,
        name="Harvester-2",
        power_source="Solar energy cell",
        sensors=["Standard (visual and audio)"],
        control_mode="A",
        construction=["A", "B", "D"],
        movement_kph=100,
        weapons=[],
        security_stage=1,
        rng=random.Random(12),
    )
    assert civilian["classification"] == "Civilian / Utility"
    assert civilian["movement"]["meters_per_turn"] == 280.0
    assert civilian["stats"]["armor_class"] == 3
    assert civilian["stats"]["energy_screen_hp"] == 0

    with pytest.raises(ValueError, match="Invalid power_source"):
        build_custom_robot(
            game_data,
            name="BadBot",
            power_source="Z",
            sensors=["A"],
            control_mode="A",
            construction=["A"],
            movement_kph=20,
        )


# ---------------- FastAPI Router Endpoints ----------------


def test_api_mutant_creature_endpoint(client: TestClient) -> None:
    resp = client.post(
        "/api/workshop/mutant-creature",
        json={"base_type": "plant", "generations": 4, "base_species": "Ancient Oak", "seed": 99},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["base_type"] == "plant"
    assert body["base_species"] == "Ancient Oak"
    assert body["generations"] == 4
    assert len(body["plant_mutations"]) >= 4
    assert body["portrait_prompt"]


def test_api_plant_mutations_endpoint(client: TestClient) -> None:
    resp_all = client.get("/api/workshop/plant-mutations")
    assert resp_all.status_code == 200
    data_all = resp_all.json()
    assert data_all["count"] == 44
    assert data_all["total"] == 44

    resp_filtered = client.get("/api/workshop/plant-mutations", params={"q": "Boring Tendrils"})
    assert resp_filtered.status_code == 200
    data_filtered = resp_filtered.json()
    assert data_filtered["count"] == 1
    assert data_filtered["mutations"][0]["name"] == "Boring Tendrils"


def test_api_robots_catalog_endpoint(client: TestClient) -> None:
    resp = client.get("/api/workshop/robots")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["archetypes"]) == 18
    assert len(data["operational_modes"]) == 3
    assert len(data["security_id_stages"]["stages"]) == 5
    assert len(data["security_id_stages"]["common_color_keying"]) == 7
    assert "design_checklist" in data


def test_api_build_robot_endpoint(client: TestClient) -> None:
    resp = client.post(
        "/api/workshop/robots/build",
        json={
            "name": "Scout-7",
            "power_source": "A",
            "sensors": ["A", "B"],
            "control_mode": "G",
            "construction": ["A", "B", "C"],
            "movement_kph": 48,
            "weapons": [],
            "security_stage": 2,
            "seed": 55,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "Scout-7"
    assert body["movement"]["meters_per_turn"] == 134.4
    assert body["stats"]["armor_class"] == 3

    bad_resp = client.post(
        "/api/workshop/robots/build",
        json={
            "name": "InvalidBot",
            "power_source": "INVALID",
            "sensors": ["A"],
            "control_mode": "A",
            "construction": ["A"],
            "movement_kph": 10,
        },
    )
    assert bad_resp.status_code == 400
