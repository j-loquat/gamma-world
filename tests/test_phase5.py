"""Tests for Phase 5: Referee Encounter & Matrix Workbench."""

from __future__ import annotations

import random
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.engine.data_store import GameData, load_game_data
from app.engine.encounters import (
    list_alliances,
    list_terrains,
    roll_alliance_encounter,
    roll_reaction,
    roll_terrain_encounter,
)
from app.engine.matrices import (
    resolve_mental_attack,
    resolve_physical_attack_m1,
    resolve_physical_attack_m2,
    resolve_poison,
    resolve_radiation,
)
from app.server.routers.referee import router as referee_router

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


class FixedRng(random.Random):
    """Deterministic RNG that returns pre-scripted randint values."""

    def __init__(self, values: list[int]) -> None:
        super().__init__(0)
        self._values = list(values)
        self._idx = 0

    def randint(self, a: int, b: int) -> int:
        if self._idx < len(self._values):
            val = self._values[self._idx]
            self._idx += 1
            return max(a, min(b, val))
        return super().randint(a, b)


@pytest.fixture(scope="module")
def game_data() -> GameData:
    return load_game_data(DATA_DIR)


@pytest.fixture(scope="module")
def client(game_data: GameData) -> TestClient:
    app = FastAPI()
    app.state.game_data = game_data
    app.include_router(referee_router)
    with TestClient(app) as test_client:
        yield test_client


# ---------------- Engine: Combat & Hazard Matrices ----------------


def test_matrix1_1978_quirk_wc16_vs_ac4(game_data: GameData) -> None:
    res_miss = resolve_physical_attack_m1(
        game_data,
        weapon_class=16,
        target_ac=4,
        dx_score=10,
        rng=FixedRng([17]),
    )
    assert res_miss["needed_roll"] == 18
    assert res_miss["raw_roll"] == 17
    assert res_miss["modified_roll"] == 17
    assert res_miss["hit"] is False
    assert "1978" in res_miss["note"]

    res_hit = resolve_physical_attack_m1(
        game_data,
        weapon_class=16,
        target_ac=4,
        dx_score=17,  # +2 DX modifier -> 16 + 2 = 18
        rng=FixedRng([16]),
    )
    assert res_hit["dx_modifier"] == 2
    assert res_hit["modified_roll"] == 18
    assert res_hit["hit"] is True


def test_matrix1_dx_penalty_and_fatigue(game_data: GameData) -> None:
    low_dx = resolve_physical_attack_m1(
        game_data,
        weapon_class=3,
        target_ac=10,
        dx_score=4,  # -2 DX modifier
        rng=FixedRng([10]),
    )
    assert low_dx["dx_modifier"] == -2
    assert low_dx["needed_roll"] == 9
    assert low_dx["modified_roll"] == 8
    assert low_dx["hit"] is False

    fatigued_out = resolve_physical_attack_m1(
        game_data,
        weapon_class=2,
        target_ac=8,
        fatigue_penalty=2,
        rng=FixedRng([20]),
    )
    assert fatigued_out["can_attack"] is False
    assert fatigued_out["hit"] is False
    assert fatigued_out["needed_roll"] is None


def test_matrix2_creature_brackets(game_data: GameData) -> None:
    res_int = resolve_physical_attack_m2(
        game_data,
        attacker_hd=7,
        target_ac=5,
        rng=FixedRng([13]),
    )
    assert res_int["hd_bracket"] == "6-8"
    assert res_int["needed_roll"] == 13
    assert res_int["hit"] is True

    res_str = resolve_physical_attack_m2(
        game_data,
        attacker_hd="15+",
        target_ac=10,
        rng=FixedRng([3]),
    )
    assert res_str["hd_bracket"] == "15+"
    assert res_str["needed_roll"] == 4
    assert res_str["hit"] is False


def test_mental_attack_matrix_auto_hit_ne_and_numeric(game_data: GameData) -> None:
    auto = resolve_mental_attack(game_data, attacker_ms=15, defender_ms=5)
    assert auto["needed_roll"] == "A"
    assert auto["auto_hit"] is True
    assert auto["hit"] is True
    assert auto["raw_roll"] is None

    impossible = resolve_mental_attack(game_data, attacker_ms=3, defender_ms=16)
    assert impossible["needed_roll"] == "NE"
    assert impossible["no_effect"] is True
    assert impossible["hit"] is False

    numeric = resolve_mental_attack(
        game_data,
        attacker_ms=10,
        defender_ms=10,
        rng=FixedRng([10]),
    )
    assert numeric["needed_roll"] == 10
    assert numeric["raw_roll"] == 10
    assert numeric["hit"] is True


def test_poison_matrix_quirk_damage_and_no_effect(game_data: GameData) -> None:
    # 1978 rulebook quirk: Poison Intensity 10 vs CON 11 = D
    quirk = resolve_poison(game_data, intensity=10, constitution=11)
    assert quirk["result_code"] == "D"
    assert quirk["outcome"] == "death"
    assert quirk["is_death"] is True
    assert "1978" in quirk["note"]

    no_effect = resolve_poison(game_data, intensity=3, constitution=10)
    assert no_effect["result_code"] == "*"
    assert no_effect["outcome"] == "no_effect"
    assert no_effect["damage_total"] == 0

    damage = resolve_poison(
        game_data,
        intensity=10,
        constitution=12,  # 2d6
        rng=FixedRng([4, 5]),
    )
    assert damage["result_code"] == "2"
    assert damage["outcome"] == "damage"
    assert damage["damage_dice"] == "2d6"
    assert damage["damage_rolls"] == [4, 5]
    assert damage["damage_total"] == 9


def test_radiation_matrix_m_d_damage_and_zero(game_data: GameData) -> None:
    # Intensity 8 vs CON 9 -> "M"
    mut_res = resolve_radiation(
        game_data,
        intensity=8,
        constitution=9,
        roll_mutation_on_m=True,
        rng=random.Random(42),
    )
    assert mut_res["result_code"] == "M"
    assert mut_res["outcome"] == "mutation"
    assert mut_res["mutation_triggered"] is True
    assert mut_res["rolled_mutation"] is not None
    assert mut_res["rolled_mutation"]["category"] in {"physical", "mental"}
    assert mut_res["rolled_mutation"]["name"]

    # Intensity 12 vs CON 10 -> "D" (roll 50 > 20 => death)
    death_res = resolve_radiation(
        game_data,
        intensity=12,
        constitution=10,
        rng=FixedRng([50]),
    )
    assert death_res["result_code"] == "D"
    assert death_res["outcome"] == "death"
    assert death_res["is_death"] is True
    assert death_res["death_check"]["result"] == "death"

    # Intensity 3 vs CON 14 -> 0 (No Effect)
    zero_res = resolve_radiation(game_data, intensity=3, constitution=14)
    assert zero_res["result_code"] == "0"
    assert zero_res["outcome"] == "no_effect"

    # Intensity 3 vs CON 11 -> 3d6
    dmg_res = resolve_radiation(
        game_data,
        intensity=3,
        constitution=11,
        rng=FixedRng([2, 3, 6]),
    )
    assert dmg_res["result_code"] == "3"
    assert dmg_res["damage_dice"] == "3d6"
    assert dmg_res["damage_total"] == 11


# ---------------- Engine: Encounters, Reactions & Alliances ----------------


def test_all_seven_terrains_and_special_encounters(game_data: GameData) -> None:
    terrains = list_terrains(game_data)
    terrain_ids = [t["id"] for t in terrains]
    assert len(terrain_ids) == 7
    assert set(terrain_ids) == {
        "clear",
        "mountains",
        "forest",
        "desert",
        "water_areas",
        "ruins",
        "radioactive_zones",
    }

    for terrain_id in terrain_ids:
        # Roll 1 on every terrain is a creature
        res = roll_terrain_encounter(game_data, terrain_id, rng=FixedRng([1, 2, 3, 4]))
        assert res["terrain"] == terrain_id
        assert res["roll"] == 1
        assert res["encounter_type"] == "creature"
        assert res["creature"] is not None
        assert res["creature"]["image"].startswith("/assets/images/")
        assert res["creature"]["image"].endswith(".png")
        assert res["encounter_roll"]["count"] >= 1
        assert res["encounter_roll"]["total_hp"] >= 1

    # Clear roll 11 = Robotic Unit
    robot_res = roll_terrain_encounter(game_data, "clear", rng=FixedRng([11]))
    assert robot_res["encounter_type"] == "robot"
    assert robot_res["robot"] is not None
    assert robot_res["robot"]["archetype"]["name"]

    # Clear roll 17 = Android
    android_res = roll_terrain_encounter(game_data, "clear", rng=FixedRng([17]))
    assert android_res["encounter_type"] == "android"
    assert android_res["creature"] is not None
    assert android_res["creature"]["slug"].startswith("android-")
    assert android_res["encounter_roll"]["is_fixed_hp"] is True

    # Clear roll 18 = Tribesmen (band size 1-100)
    tribes_res = roll_terrain_encounter(game_data, "clear", rng=FixedRng([18, 42]))
    assert tribes_res["encounter_type"] == "tribesmen"
    assert tribes_res["tribesmen"]["count"] == 42

    # Clear roll 20 = Cryptic Alliance
    alliance_res = roll_terrain_encounter(game_data, "clear", rng=FixedRng([20]))
    assert alliance_res["encounter_type"] == "alliance"
    assert alliance_res["alliance"] is not None

    # Ruins roll 15 = No Encounter
    none_res = roll_terrain_encounter(game_data, "ruins", rng=FixedRng([15]))
    assert none_res["encounter_type"] == "none"


def test_all_thirteen_alliances_and_daily_check(game_data: GameData) -> None:
    all_alliances = list_alliances(game_data)
    assert len(all_alliances) == 13

    filtered = list_alliances(game_data, query="Red Death")
    assert len(filtered) == 1
    assert filtered[0]["name"] == "Friends of Entropy"

    hit_check = roll_alliance_encounter(game_data, rng=FixedRng([50]))
    assert hit_check["chance_percent"] == 75
    assert hit_check["encountered"] is True
    assert hit_check["alliance"] is not None

    miss_check = roll_alliance_encounter(game_data, rng=FixedRng([90]))
    assert miss_check["encountered"] is False
    assert miss_check["alliance"] is None


def test_reaction_rolls_with_inter_type_modifiers(game_data: GameData) -> None:
    # CH 16 => +2 reaction; Mutated Animal PC vs PSH NPC => -2 inter-type reaction; net 0
    res = roll_reaction(
        game_data,
        charisma=16,
        pc_type="Mutated Animal",
        npc_type="PSH",
        rng=FixedRng([4, 4]),  # raw 8
    )
    assert res["raw_roll"] == 8
    assert res["charisma_modifier"] == 2
    assert res["inter_type_modifier"] == -2
    assert res["total_modifier"] == 0
    assert res["modified_roll"] == 8
    assert res["reaction"] == "Uncertain"

    # CH 3 => -3 reaction; PSH vs Humanoid => -1 inter-type; raw 4 => modified 0 (clamped 2)
    hostile = roll_reaction(
        game_data,
        charisma=3,
        pc_type="PSH",
        npc_type="Humanoid",
        rng=FixedRng([2, 2]),
    )
    assert hostile["clamped_roll"] == 2
    assert hostile["no_further_attempt"] is True
    assert "Extremely hostile" in hostile["reaction"]


# ---------------- API Endpoints ----------------


def test_api_referee_reference(client: TestClient) -> None:
    resp = client.get("/api/referee/reference")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["terrains"]) == 7
    assert len(body["alliances"]) == 13
    assert len(body["weapon_classes"]) == 16
    assert len(body["armor_classes"]) == 10
    assert "fatigue_factors" in body
    assert "matrices" in body


def test_api_encounter_reaction_and_alliance_endpoints(client: TestClient) -> None:
    enc = client.post("/api/referee/encounter", json={"terrain": "forest", "seed": 7})
    assert enc.status_code == 200
    assert enc.json()["terrain"] == "forest"

    bad_enc = client.post("/api/referee/encounter", json={"terrain": "volcano"})
    assert bad_enc.status_code == 400

    react = client.post(
        "/api/referee/reaction",
        json={"charisma": 15, "pc_type": "PSH", "npc_type": "Humanoid", "seed": 11},
    )
    assert react.status_code == 200
    assert react.json()["charisma_modifier"] == 2
    assert react.json()["inter_type_modifier"] == -1

    ac = client.post("/api/referee/alliance-check", json={"seed": 3})
    assert ac.status_code == 200
    assert ac.json()["chance_percent"] == 75


def test_api_combat_and_hazard_endpoints(client: TestClient) -> None:
    m1 = client.post(
        "/api/referee/combat/physical",
        json={"mode": "matrix1", "weapon_class": 16, "target_ac": 4, "dx_score": 16, "seed": 5},
    )
    assert m1.status_code == 200
    assert m1.json()["needed_roll"] == 18
    assert m1.json()["dx_modifier"] == 1

    m2 = client.post(
        "/api/referee/combat/physical",
        json={"mode": "matrix2", "attacker_hd": "9-10", "target_ac": 6, "seed": 5},
    )
    assert m2.status_code == 200
    assert m2.json()["needed_roll"] == 10

    mental = client.post(
        "/api/referee/combat/mental",
        json={"attacker_ms": 14, "defender_ms": 4, "seed": 1},
    )
    assert mental.status_code == 200
    assert mental.json()["needed_roll"] == "A"
    assert mental.json()["auto_hit"] is True

    poison = client.post(
        "/api/referee/hazard/poison",
        json={"intensity": 10, "constitution": 11, "seed": 1},
    )
    assert poison.status_code == 200
    assert poison.json()["result_code"] == "D"

    rad = client.post(
        "/api/referee/hazard/radiation",
        json={"intensity": 8, "constitution": 9, "roll_mutation_on_m": True, "seed": 9},
    )
    assert rad.status_code == 200
    rad_body = rad.json()
    assert rad_body["result_code"] == "M"
    assert rad_body["mutation_triggered"] is True
    assert rad_body["rolled_mutation"] is not None
