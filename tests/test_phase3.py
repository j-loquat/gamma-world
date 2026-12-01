"""Phase 3 tests: Artifact Examination Lab, Salvage, Catalog, and API routes."""

from __future__ import annotations

import random
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.engine.artifacts import (
    build_mystery_artifact_prompt,
    compute_intelligence_modifier,
    get_charts_metadata,
    get_currency_exchange,
    list_artifact_categories,
    list_artifacts,
    list_common_items,
    roll_artifact_condition,
    roll_random_artifact,
    roll_salvage,
    start_examination,
    step_examination,
)
from app.engine.data_store import GameData, load_game_data
from app.server.routers.artifacts import router as artifacts_router

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


class _FixedSequenceRng(random.Random):
    """Deterministic RNG stub that yields a fixed sequence of randint values."""

    def __init__(self, values: list[int]) -> None:
        super().__init__(0)
        self._values = list(values)
        self._idx = 0

    def randint(self, a: int, b: int) -> int:
        if self._idx >= len(self._values):
            raise RuntimeError("FixedSequenceRng exhausted")
        val = self._values[self._idx]
        self._idx += 1
        assert a <= val <= b, f"Fixed value {val} outside [{a}, {b}]"
        return val


@pytest.fixture(scope="module")
def game_data() -> GameData:
    return load_game_data(DATA_DIR)


@pytest.fixture(scope="module")
def client(game_data: GameData) -> TestClient:
    app = FastAPI()
    app.state.game_data = game_data
    app.include_router(artifacts_router)
    return TestClient(app)


# ---------------- Catalog & Data Completeness ----------------


def test_all_80_artifacts_loaded_and_filterable(game_data: GameData) -> None:
    all_items = list_artifacts(game_data)
    assert len(all_items) == 80

    # Every item has required fields and valid chart A/B/C
    for item in all_items:
        assert item["id"]
        assert item["name"]
        assert item["chart"] in {"A", "B", "C"}

    categories = list_artifact_categories(game_data)
    assert sum(c["count"] for c in categories) == 80

    pistols = list_artifacts(game_data, category="pistols")
    assert len(pistols) == 6
    assert all(p["category"] == "pistols" for p in pistols)

    lasers = list_artifacts(game_data, query="laser")
    assert any(i["id"] == "laser-pistol" for i in lasers)
    assert any(i["id"] == "laser-rifle" for i in lasers)


def test_common_items_and_domars_exchange(game_data: GameData) -> None:
    common = list_common_items(game_data)
    assert len(common) == 19
    exchange = get_currency_exchange(game_data)
    assert exchange["domars_per_gold"] == 5
    for row in common:
        assert row["domars"] == row["gold"] * 5


# ---------------- 2d6 Condition & 1d100 Salvage ----------------


@pytest.mark.parametrize(
    ("dice_pair", "expected_condition", "expected_chance"),
    [
        ([1, 1], "Obviously Broken", 0),
        ([2, 3], "Obviously Broken", 0),
        ([3, 3], "Poor", 20),
        ([3, 4], "Poor", 20),
        ([4, 4], "Fair", 40),
        ([4, 5], "Fair", 40),
        ([5, 5], "Good", 60),
        ([5, 6], "Excellent", 80),
        ([6, 6], "Perfect", 100),
    ],
)
def test_condition_table_all_tiers(
    game_data: GameData,
    dice_pair: list[int],
    expected_condition: str,
    expected_chance: int,
) -> None:
    rng = _FixedSequenceRng(dice_pair)
    result = roll_artifact_condition(rng=rng, data=game_data)
    assert result["roll"] == sum(dice_pair)
    assert result["dice"] == dice_pair
    assert result["condition"] == expected_condition
    assert result["chance_of_functioning"] == expected_chance


def test_all_100_salvage_entries(game_data: GameData) -> None:
    assert len(game_data.artifacts["salvage_table"]) == 100
    for roll_num in range(1, 101):
        rng = _FixedSequenceRng([roll_num, 4, 4])
        result = roll_salvage(rng=rng, data=game_data)
        assert result["roll"] == roll_num
        assert result["description"]
        assert result["condition"]["condition"] == "Fair"

    # Roll 90 contains a real Mark V Blaster
    res_90 = roll_salvage(rng=_FixedSequenceRng([90, 3, 4]), data=game_data)
    assert res_90["matched_item"] is not None
    assert res_90["matched_item"]["id"] == "mark-v-blaster"

    # Roll 96 is a time capsule that merely "looks like a neutron bomb"
    res_96 = roll_salvage(rng=_FixedSequenceRng([96, 6, 6]), data=game_data)
    assert res_96["matched_item"] is None


def test_roll_random_artifact_all_categories(game_data: GameData) -> None:
    rng = random.Random(42)
    res_any = roll_random_artifact(game_data, rng=rng)
    assert res_any["category_roll"] is not None
    assert res_any["item"]["name"]
    assert res_any["condition"]["condition"]

    # Every category in roll_tables (including robotic_units) resolves cleanly
    roll_tables = game_data.artifacts["roll_tables"]
    for cat in roll_tables:
        if cat == "artifact_category":
            continue
        res = roll_random_artifact(game_data, category=cat, rng=random.Random(7))
        assert res["category"] == cat
        assert res["item"]["name"]
        assert res["item"]["chart"] in {"A", "B", "C"}
        assert 2 <= res["condition"]["roll"] <= 12

    with pytest.raises(ValueError, match="Unknown artifact category"):
        roll_random_artifact(game_data, category="not_a_category")


# ---------------- Examination Flowchart Engine (Charts A, B, C) ----------------


def test_intelligence_and_genius_modifiers() -> None:
    assert compute_intelligence_modifier(18)["total_modifier"] == -3
    assert compute_intelligence_modifier(18, has_genius_capability=True)["total_modifier"] == -4
    assert compute_intelligence_modifier(15)["total_modifier"] == 0
    assert compute_intelligence_modifier(10)["total_modifier"] == 0
    assert compute_intelligence_modifier(7)["total_modifier"] == 0
    assert compute_intelligence_modifier(5)["total_modifier"] == 2
    assert compute_intelligence_modifier(5, has_genius_capability=True)["total_modifier"] == 1
    assert compute_intelligence_modifier(3)["total_modifier"] == 4


def test_in_18_vs_in_5_modifier_effect_and_clamping(game_data: GameData) -> None:
    # At Chart A Start (S): 1-7 -> Square A, 8-10 -> remain at S
    # Same raw 1d10 roll of 7:
    # - IN 18 (-3) -> adjusted 4 -> advances to Square A
    # - IN 5 (+2) -> adjusted 9 -> no_progress, stays at S
    high_in = step_examination(
        game_data,
        chart_id="A",
        current_node="S",
        in_score=18,
        rng=_FixedSequenceRng([7]),
    )
    low_in = step_examination(
        game_data,
        chart_id="A",
        current_node="S",
        in_score=5,
        rng=_FixedSequenceRng([7]),
    )
    assert high_in["raw_roll"] == 7
    assert high_in["modifier"] == -3
    assert high_in["adjusted_roll"] == 4
    assert high_in["next_node"] == "A"
    assert high_in["outcome"] == "advance"

    assert low_in["raw_roll"] == 7
    assert low_in["modifier"] == 2
    assert low_in["adjusted_roll"] == 9
    assert low_in["next_node"] == "S"
    assert low_in["outcome"] == "no_progress"

    # Clamping checks: raw 1 with IN 18 (-3) clamps to 1; raw 10 with IN 5 (+2) clamps to 10
    clamped_low = step_examination(
        game_data, chart_id="A", current_node="S", in_score=18, rng=_FixedSequenceRng([1])
    )
    assert clamped_low["adjusted_roll"] == 1
    clamped_high = step_examination(
        game_data, chart_id="A", current_node="S", in_score=5, rng=_FixedSequenceRng([10])
    )
    assert clamped_high["adjusted_roll"] == 10


def test_chart_a_deterministic_traversal_to_figured_out_and_mishap(game_data: GameData) -> None:
    # Path to Figured Out (F): S -(3)-> A -(2)-> sq_1 -(1)-> F
    session = start_examination(game_data, chart_id="A", in_score=12)
    assert session["current_node"] == "S"

    rng_win = _FixedSequenceRng([3, 2, 1])
    node = session["current_node"]
    for _ in range(3):
        step = step_examination(game_data, "A", node, in_score=12, rng=rng_win)
        node = step["next_node"]
    assert node == "F"
    assert step["terminal"] is True
    assert step["outcome"] == "figured_out"

    # Stepping from terminal node raises ValueError
    with pytest.raises(ValueError, match="terminal"):
        step_examination(game_data, "A", "F", in_score=12, rng=_FixedSequenceRng([1]))

    # Path to Mishap: S -(1)-> A -(1)-> sq_1 -(9)-> cir_bot_right -(10)-> dia_mishap -(9)-> mishap
    rng_mishap = _FixedSequenceRng([1, 1, 9, 10, 9])
    node = "S"
    for _ in range(5):
        step = step_examination(game_data, "A", node, in_score=12, rng=rng_mishap)
        node = step["next_node"]
    assert node == "mishap"
    assert step["terminal"] is True
    assert step["outcome"] == "mishap"
    assert step["mishap_short_out_chance_percent"] == 10


def test_chart_b_and_chart_c_deterministic_traversal(game_data: GameData) -> None:
    # Chart B: S -(1)-> A -(1)-> B -(1)-> sq_mid1 -(1)-> sq_mid2 -(1)-> F
    rng_b = _FixedSequenceRng([1, 1, 1, 1, 1])
    node = start_examination(game_data, "B", in_score=16)["current_node"]
    for _ in range(5):
        step = step_examination(game_data, "B", node, in_score=16, rng=rng_b)
        node = step["next_node"]
    assert node == "F"
    assert step["terminal"] is True
    assert step["outcome"] == "figured_out"

    # Chart C: S -(1)-> A -(1)-> B -(1)-> C -(1)-> sq_m1 -(1)-> sq_m2 -(1)-> F
    rng_c = _FixedSequenceRng([1, 1, 1, 1, 1, 1])
    node = start_examination(game_data, "C", in_score=18, has_genius_capability=True)["current_node"]
    for _ in range(6):
        step = step_examination(
            game_data, "C", node, in_score=18, has_genius_capability=True, rng=rng_c
        )
        node = step["next_node"]
    assert node == "F"
    assert step["terminal"] is True
    assert step["outcome"] == "figured_out"


def test_mystery_prompt_hides_modern_name(game_data: GameData) -> None:
    pistol = next(i for i in list_artifacts(game_data) if i["id"] == "laser-pistol")
    prompt = build_mystery_artifact_prompt(pistol, condition="Poor")
    assert "2471" in prompt
    assert "Poor" in prompt
    assert "laser pistol" not in prompt.lower()
    assert "do not use modern" in prompt.lower()


# ---------------- FastAPI Router Endpoints ----------------


def test_api_get_artifacts_and_charts(client: TestClient) -> None:
    resp = client.get("/api/artifacts")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["total"] == 80
    assert len(payload["items"]) == 80
    assert len(payload["categories"]) == 9
    assert len(payload["common_items"]) == 19
    assert payload["currency_exchange"]["domars_per_gold"] == 5

    filtered = client.get("/api/artifacts", params={"category": "rifles", "q": "fusion"})
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["id"] == "fusion-rifle"

    charts_resp = client.get("/api/artifacts/charts")
    assert charts_resp.status_code == 200
    charts_data = charts_resp.json()
    assert set(charts_data["charts"].keys()) == {"A", "B", "C"}
    assert charts_data["rules"]["rolls_per_hour"] == 5


def test_api_roll_salvage_and_random_artifact(client: TestClient) -> None:
    salvage_1 = client.post("/api/artifacts/roll-salvage", json={"seed": 123})
    salvage_2 = client.post("/api/artifacts/roll-salvage", json={"seed": 123})
    assert salvage_1.status_code == 200
    assert salvage_1.json() == salvage_2.json()
    assert 1 <= salvage_1.json()["roll"] <= 100
    assert 2 <= salvage_1.json()["condition"]["roll"] <= 12

    rand_1 = client.post("/api/artifacts/roll-random", json={"category": "armor", "seed": 99})
    rand_2 = client.post("/api/artifacts/roll-random", json={"category": "armor", "seed": 99})
    assert rand_1.status_code == 200
    assert rand_1.json() == rand_2.json()
    assert rand_1.json()["category"] == "armor"
    assert rand_1.json()["item"]["category"] == "armor"

    bad_cat = client.post("/api/artifacts/roll-random", json={"category": "invalid"})
    assert bad_cat.status_code == 400


def test_api_examine_step_and_mystery_prompt(client: TestClient) -> None:
    step_resp = client.post(
        "/api/artifacts/examine/step",
        json={
            "chart_id": "A",
            "current_node": "S",
            "in_score": 18,
            "has_genius_capability": True,
            "seed": 42,
        },
    )
    assert step_resp.status_code == 200
    body = step_resp.json()
    assert body["chart_id"] == "A"
    assert body["in_modifier"] == -3
    assert body["genius_modifier"] == -1
    assert body["modifier"] == -4
    assert 1 <= body["raw_roll"] <= 10
    assert 1 <= body["adjusted_roll"] <= 10
    assert body["log_entry"]

    bad_node = client.post(
        "/api/artifacts/examine/step",
        json={"chart_id": "A", "current_node": "F", "in_score": 12},
    )
    assert bad_node.status_code == 400

    prompt_resp = client.post(
        "/api/artifacts/mystery-prompt",
        json={"item_name": "Mark V Blaster", "condition": "Excellent"},
    )
    assert prompt_resp.status_code == 200
    prompt_body = prompt_resp.json()
    assert prompt_body["chart"] == "A"
    assert prompt_body["condition"] == "Excellent"
    assert "mark v blaster" not in prompt_body["prompt"].lower()

    not_found = client.post(
        "/api/artifacts/mystery-prompt",
        json={"item_name": "Nonexistent Gizmo"},
    )
    assert not_found.status_code == 404


def test_charts_metadata_helper(game_data: GameData) -> None:
    meta = get_charts_metadata(game_data)
    assert set(meta["charts"].keys()) == {"A", "B", "C"}
    assert "S" in meta["charts"]["A"]["nodes"]
    assert "F" in meta["charts"]["B"]["nodes"]
    assert "mishap" in meta["charts"]["C"]["nodes"]
