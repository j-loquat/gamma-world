"""Phase 1 tests: data integrity, dice engine, Bestiary API, assets, and security."""

from __future__ import annotations

import random

import pytest
from fastapi.testclient import TestClient

from app.engine.dice import parse_and_roll, roll_dice


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["creature_count"] == 48
    for dataset in (
        "creatures",
        "attributes",
        "physical_mutations",
        "mental_mutations",
        "plant_mutations",
        "backstory",
    ):
        assert dataset in body["loaded_datasets"]


def test_all_48_creatures_present(client: TestClient) -> None:
    response = client.get("/api/creatures")
    assert response.status_code == 200
    creatures = response.json()
    assert len(creatures) == 48
    slugs = {c["slug"] for c in creatures}
    assert len(slugs) == 48
    assert "ark" in slugs
    assert "android-thinker" in slugs
    assert "android-worker" in slugs
    assert "android-warrior" in slugs


@pytest.mark.parametrize(
    ("slug", "expected_hd", "expected_hp"),
    [
        ("android-thinker", "50 Hit Points", 50),
        ("android-worker", "40 Hit Points", 40),
        ("android-warrior", "75 Hit Points", 75),
    ],
)
def test_android_fixed_hit_points(
    client: TestClient,
    slug: str,
    expected_hd: str,
    expected_hp: int,
) -> None:
    detail = client.get(f"/api/creatures/{slug}")
    assert detail.status_code == 200
    assert detail.json()["stats"]["hit_dice"] == expected_hd

    roll = client.post(f"/api/creatures/{slug}/roll-encounter", json={"seed": 42})
    assert roll.status_code == 200
    data = roll.json()
    assert data["is_fixed_hp"] is True
    assert 1 <= data["count"] <= 6
    assert all(ind["hp"] == expected_hp for ind in data["individuals"])
    assert data["total_hp"] == data["count"] * expected_hp


def test_deterministic_creature_encounter_rolling(client: TestClient) -> None:
    first = client.post("/api/creatures/ark/roll-encounter", json={"seed": 1337})
    second = client.post("/api/creatures/ark/roll-encounter", json={"seed": 1337})
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == second.json()

    data = first.json()
    assert data["is_fixed_hp"] is False
    assert 1 <= data["count"] <= 4
    for ind in data["individuals"]:
        # Ark has 8 Hit Dice -> 8d6 (8..48)
        assert len(ind["rolls"]) == 8
        assert 8 <= ind["hp"] <= 48
        assert ind["hp"] == sum(ind["rolls"])


def test_wild_herd_encounter_rolling(client: TestClient) -> None:
    normal = client.post("/api/creatures/brutorz/roll-encounter", json={"seed": 7, "wild": False})
    wild = client.post("/api/creatures/brutorz/roll-encounter", json={"seed": 7, "wild": True})
    assert normal.status_code == 200
    assert wild.status_code == 200
    assert normal.json()["count"] == 1
    assert normal.json()["has_wild_variant"] is True
    assert wild.json()["wild"] is True
    assert 2 <= wild.json()["count"] <= 12


def test_creatures_search_filter_and_404(client: TestClient) -> None:
    by_query = client.get("/api/creatures", params={"q": "telekinesis"})
    assert by_query.status_code == 200
    names = {c["name"] for c in by_query.json()}
    assert "Ark" in names

    by_species = client.get("/api/creatures", params={"species": "Android"})
    assert by_species.status_code == 200
    assert len(by_species.json()) == 3

    missing = client.get("/api/creatures/nonexistent-mutant")
    assert missing.status_code == 404

    bad_slug = client.get("/api/creatures/..%2F.env")
    assert bad_slug.status_code == 404


def test_dice_engine_and_endpoint(client: TestClient) -> None:
    rng_a = random.Random(99)
    rng_b = random.Random(99)
    assert roll_dice(3, 6, rng=rng_a) == roll_dice(3, 6, rng=rng_b)

    assert parse_and_roll("10", rng=random.Random(1)).total == 10
    assert parse_and_roll("50 Hit Points", rng=random.Random(1)).total == 50
    assert parse_and_roll("1 (2-12 in wild herds)", rng=random.Random(1)).total == 1
    assert 1 <= parse_and_roll("1-6", rng=random.Random(1)).total <= 6
    assert 3 <= parse_and_roll("3-18", rng=random.Random(1)).total <= 18
    assert 2 <= parse_and_roll("2d6", rng=random.Random(1)).total <= 12

    resp1 = client.post("/api/dice/roll", json={"expression": "3d6+2", "seed": 2026})
    resp2 = client.post("/api/dice/roll", json={"expression": "3d6+2", "seed": 2026})
    assert resp1.status_code == 200
    assert resp1.json() == resp2.json()
    assert 5 <= resp1.json()["total"] <= 20

    bad = client.post("/api/dice/roll", json={"expression": "not-dice"})
    assert bad.status_code == 400


def test_static_assets_and_web_shell(client: TestClient) -> None:
    index = client.get("/")
    assert index.status_code == 200
    assert "Gamma World" in index.text

    css = client.get("/web/styles/theme.css")
    assert css.status_code == 200
    assert "--gold: #d7b478" in css.text

    ark_img = client.get("/assets/images/creatures/ark.png")
    assert ark_img.status_code == 200
    assert ark_img.headers["content-type"].startswith("image/")


@pytest.mark.parametrize(
    "forbidden_path",
    [
        "/.env",
        "/main.py",
        "/web/../server/app.py",
        "/assets/images/../.env",
        "/web/%2e%2e/server/app.py",
        "/assets/images/%2e%2e/.env",
    ],
)
def test_security_blocks_repo_and_traversal_access(
    client: TestClient,
    forbidden_path: str,
) -> None:
    response = client.get(forbidden_path)
    assert response.status_code == 404
