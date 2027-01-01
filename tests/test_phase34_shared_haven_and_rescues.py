"""Comprehensive tests for Phase 7A: Broken Spindle Shared Haven Locker & Rescue Runs."""

from __future__ import annotations

import copy
import random
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.engine.characters import (
    Attributes,
    CharacterSheet,
    CharacterType,
    DerivedModifiers,
    InventoryItem,
)
from app.engine.data_store import load_game_data
from app.engine.expedition import travel_to_hex
from app.engine.inventory_state import MAX_CURRENCY_VALUE
from app.engine.shared_haven import (
    MAX_LOCKER_SLOTS,
    SAVIOR_TITLE,
    SharedHavenStore,
    default_shared_haven_state,
    deposit_item_to_locker,
    withdraw_item_from_locker,
)
from app.engine.workshop import roll_companion_robot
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
        legacy_characters_dir=tmp_path / "legacy_empty",
        images_dir=REPO_ROOT / "assets" / "images",
        workshop_dir=tmp_path / "workshop",
        campaigns_dir=tmp_path / "campaigns",
    )


@pytest.fixture()
def client(isolated_settings: Settings):
    app = create_app(isolated_settings)
    with TestClient(app) as test_client:
        yield test_client


def _make_explorer(
    *,
    name: str,
    char_type: CharacterType = CharacterType.PSH,
    dx: int = 10,
    intel: int = 10,
    max_hp: int = 40,
    current_hp: int = 40,
    domars: int = 200,
    xp: int = 0,
    inventory: list[InventoryItem] | None = None,
    companions: list[dict[str, Any]] | None = None,
) -> CharacterSheet:
    dx_mod = (dx - 10) // 2
    in_mod = (intel - 10) // 2
    return CharacterSheet(
        name=name,
        character_type=char_type,
        attributes=Attributes(
            mental_strength=12,
            intelligence=intel,
            dexterity=dx,
            charisma=12,
            constitution=12,
            physical_strength=12,
        ),
        modifiers=DerivedModifiers(
            in_artifact_mod=in_mod,
            dx_to_hit_mod=dx_mod,
            ps_damage_mod=1,
            ch_reaction_mod=0,
            ch_max_followers=5,
            ch_morale_mod=0,
            psh_robot_recognition=(char_type == CharacterType.PSH),
        ),
        max_hp=max_hp,
        current_hp=current_hp,
        armor_class=7,
        domars=domars,
        xp=xp,
        inventory=inventory or [],
        companions=companions or [],
    )


def _save_explorer(client: TestClient, sheet: CharacterSheet) -> dict[str, Any]:
    resp = client.post(
        "/api/characters",
        json={"character": sheet.model_dump(mode="json")},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# 1. Shared Haven Store, Non-Mutation, and Locker Item Transfer Fidelity
# ---------------------------------------------------------------------------


def test_shared_haven_store_lazy_load_and_ignored_by_character_store(
    client: TestClient,
    isolated_settings: Settings,
):
    colony_path = isolated_settings.characters_dir / "_colony" / "shared_haven.json"
    assert not colony_path.exists()

    # Read-only GET must not write shared_haven.json to disk.
    resp = client.get("/api/shared-haven")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["locker_revision"] == 0
    assert data["domars"] == 0
    assert data["items"] == []
    assert data["slot_count"] == 0
    assert data["max_slots"] == MAX_LOCKER_SLOTS
    assert not colony_path.exists()

    kael = _save_explorer(
        client,
        _make_explorer(name="Kael Vance", domars=150),
    )
    dep = client.post(
        f"/api/shared-haven/{kael['id']}/domars",
        json={"direction": "deposit", "amount": 25},
    )
    assert dep.status_code == 200, dep.text
    assert colony_path.is_file()

    # CharacterStore.list_characters() and GET /api/characters must ignore _colony/shared_haven.json
    listing = client.get("/api/characters")
    assert listing.status_code == 200, listing.text
    ids = [c["id"] for c in listing.json()]
    assert ids == [kael["id"]]


def test_locker_item_transfer_preserves_fidelity_stacking_and_concurrency(client: TestClient):
    kael_sheet = _make_explorer(
        name="Kael Vance",
        inventory=[
            InventoryItem(
                name="Hover Car",
                quantity=1,
                notes="Identified vehicle — operational antigrav chassis.",
                catalog_id="hover-car",
                item_condition="Good",
            ),
            InventoryItem(
                name="Slug Thrower",
                quantity=1,
                notes="Shots: 12/75 · Condition: Fair",
                catalog_id="slug-thrower",
                shots_remaining=12,
                max_shots=75,
                item_condition="Fair",
            ),
            InventoryItem(
                name="Unidentified Ancient Relic",
                quantity=1,
                notes="Examine in Artifact Lab.",
                relic_artifact_id="laser-pistol",
                relic_condition="Excellent",
                relic_chart="B",
                relic_examined=False,
            ),
            InventoryItem(
                name="Trail Rations",
                quantity=2,
                notes="Preserved wasteland travel rations (1 day).",
            ),
        ],
    )
    kael = _save_explorer(client, kael_sheet)
    rusk = _save_explorer(client, _make_explorer(name="Rusk Thorne"))

    kael_id = kael["id"]
    rusk_id = rusk["id"]
    inv_by_name = {it["name"]: it for it in kael["inventory"]}
    inv_rev = kael["inventory_revision"]

    # Deposit Hover Car
    r1 = client.post(
        f"/api/shared-haven/{kael_id}/deposit-item",
        json={
            "item_uid": inv_by_name["Hover Car"]["item_uid"],
            "quantity": 1,
            "expected_inventory_revision": inv_rev,
            "expected_locker_revision": 0,
        },
    )
    assert r1.status_code == 200, r1.text
    inv_rev = r1.json()["character"]["inventory_revision"]
    locker_rev = r1.json()["shared_haven"]["locker_revision"]
    assert locker_rev == 1

    # Stale expected_locker_revision -> HTTP 409
    stale_locker = client.post(
        f"/api/shared-haven/{kael_id}/deposit-item",
        json={
            "item_uid": inv_by_name["Slug Thrower"]["item_uid"],
            "quantity": 1,
            "expected_locker_revision": 0,
        },
    )
    assert stale_locker.status_code == 409, stale_locker.text

    # Stale expected_inventory_revision -> HTTP 409
    stale_inv = client.post(
        f"/api/shared-haven/{kael_id}/deposit-item",
        json={
            "item_uid": inv_by_name["Slug Thrower"]["item_uid"],
            "quantity": 1,
            "expected_inventory_revision": inv_rev - 1,
            "expected_locker_revision": locker_rev,
        },
    )
    assert stale_inv.status_code == 409, stale_inv.text

    # Deposit depleted Slug Thrower (12/75)
    r2 = client.post(
        f"/api/shared-haven/{kael_id}/deposit-item",
        json={
            "item_uid": inv_by_name["Slug Thrower"]["item_uid"],
            "quantity": 1,
            "expected_inventory_revision": inv_rev,
            "expected_locker_revision": locker_rev,
        },
    )
    assert r2.status_code == 200, r2.text
    inv_rev = r2.json()["character"]["inventory_revision"]
    locker_rev = r2.json()["shared_haven"]["locker_revision"]

    # Deposit cloaked locked relic
    r3 = client.post(
        f"/api/shared-haven/{kael_id}/deposit-item",
        json={
            "item_uid": inv_by_name["Unidentified Ancient Relic"]["item_uid"],
            "quantity": 1,
            "expected_inventory_revision": inv_rev,
            "expected_locker_revision": locker_rev,
        },
    )
    assert r3.status_code == 200, r3.text
    inv_rev = r3.json()["character"]["inventory_revision"]
    locker_rev = r3.json()["shared_haven"]["locker_revision"]

    # Deposit Trail Rations in two chunks -> must stack in a single locker slot
    r4 = client.post(
        f"/api/shared-haven/{kael_id}/deposit-item",
        json={
            "item_uid": inv_by_name["Trail Rations"]["item_uid"],
            "quantity": 1,
            "expected_inventory_revision": inv_rev,
            "expected_locker_revision": locker_rev,
        },
    )
    assert r4.status_code == 200, r4.text
    inv_rev = r4.json()["character"]["inventory_revision"]
    locker_rev = r4.json()["shared_haven"]["locker_revision"]

    r5 = client.post(
        f"/api/shared-haven/{kael_id}/deposit-item",
        json={
            "item_uid": inv_by_name["Trail Rations"]["item_uid"],
            "quantity": 1,
            "expected_inventory_revision": inv_rev,
            "expected_locker_revision": locker_rev,
        },
    )
    assert r5.status_code == 200, r5.text
    locker_state = r5.json()["shared_haven"]
    assert locker_state["slot_count"] == 4
    locker_by_name = {it["name"]: it for it in locker_state["items"]}
    assert locker_by_name["Trail Rations"]["quantity"] == 2
    assert locker_by_name["Slug Thrower"]["shots_remaining"] == 12
    assert locker_by_name["Slug Thrower"]["max_shots"] == 75
    assert locker_by_name["Slug Thrower"]["item_condition"] == "Fair"
    assert locker_by_name["Unidentified Ancient Relic"]["relic_artifact_id"] == "laser-pistol"
    assert locker_by_name["Unidentified Ancient Relic"]["relic_condition"] == "Excellent"
    assert locker_by_name["Unidentified Ancient Relic"]["relic_chart"] == "B"
    assert locker_by_name["Unidentified Ancient Relic"]["relic_examined"] is False
    assert locker_by_name["Hover Car"]["deposited_by_id"] == kael_id
    assert locker_by_name["Hover Car"]["deposited_by_name"] == "Kael Vance"

    # Rusk withdraws Hover Car, Slug Thrower, and cloaked relic
    for target_name in ("Hover Car", "Slug Thrower", "Unidentified Ancient Relic"):
        lck_item = locker_by_name[target_name]
        w = client.post(
            f"/api/shared-haven/{rusk_id}/withdraw-item",
            json={
                "locker_item_uid": lck_item["locker_item_uid"],
                "quantity": 1,
                "expected_locker_revision": locker_state["locker_revision"],
            },
        )
        assert w.status_code == 200, w.text
        locker_state = w.json()["shared_haven"]

    rusk_after = client.get(f"/api/characters/{rusk_id}").json()
    rusk_by_name = {it["name"]: it for it in rusk_after["inventory"]}
    assert rusk_by_name["Hover Car"]["catalog_id"] == "hover-car"
    assert rusk_by_name["Hover Car"]["item_condition"] == "Good"
    assert rusk_by_name["Slug Thrower"]["shots_remaining"] == 12
    assert rusk_by_name["Slug Thrower"]["max_shots"] == 75
    assert rusk_by_name["Slug Thrower"]["item_condition"] == "Fair"
    assert rusk_by_name["Slug Thrower"]["item_uid"] != inv_by_name["Slug Thrower"]["item_uid"]
    assert rusk_by_name["Unidentified Ancient Relic"]["relic_artifact_id"] == "laser-pistol"
    assert rusk_by_name["Unidentified Ancient Relic"]["relic_condition"] == "Excellent"
    assert rusk_by_name["Unidentified Ancient Relic"]["relic_chart"] == "B"
    assert rusk_by_name["Unidentified Ancient Relic"]["relic_examined"] is False
    assert (
        rusk_by_name["Unidentified Ancient Relic"]["item_uid"]
        != inv_by_name["Unidentified Ancient Relic"]["item_uid"]
    )

    # Away-from-Haven guard: deploy Kael to (1, 0) -> deposit/withdraw/domars return HTTP 400
    exp_start = client.post(
        "/api/expedition/start",
        json={"char_id": kael_id, "sector_name": "Sector 7", "seed": 777},
    )
    assert exp_start.status_code == 200, exp_start.text
    exp_move = client.post(
        "/api/expedition/travel",
        json={"char_id": kael_id, "target_q": 1, "target_r": 0, "seed": 778},
    )
    assert exp_move.status_code == 200, exp_move.text

    away_withdraw = client.post(
        f"/api/shared-haven/{kael_id}/withdraw-item",
        json={
            "locker_item_uid": locker_by_name["Trail Rations"]["locker_item_uid"],
            "quantity": 1,
        },
    )
    assert away_withdraw.status_code == 400, away_withdraw.text

    away_domars = client.post(
        f"/api/shared-haven/{kael_id}/domars",
        json={"direction": "deposit", "amount": 5},
    )
    assert away_domars.status_code == 400, away_domars.text


def test_locker_max_slots_and_pure_non_mutation():
    base_state = default_shared_haven_state()
    base_state["items"] = [
        {
            "locker_item_uid": f"lck-{i:04d}",
            "name": f"Unique Relic {i}",
            "quantity": 1,
            "notes": "",
            "catalog_id": "",
            "shots_remaining": None,
            "max_shots": None,
            "item_condition": "",
            "relic_artifact_id": f"art-{i}",
            "relic_condition": "Good",
            "relic_chart": "A",
            "relic_examined": False,
        }
        for i in range(MAX_LOCKER_SLOTS)
    ]
    state_snapshot = copy.deepcopy(base_state)
    char = _make_explorer(
        name="Pack Mule",
        inventory=[InventoryItem(name="Trail Rations", quantity=1, notes="Day 1")],
    )
    char.id = "pack-mule"
    char_snapshot = copy.deepcopy(char.model_dump(mode="json"))

    with pytest.raises(ValueError, match="full"):
        deposit_item_to_locker(base_state, char, inventory_index=0, quantity=1)
    assert base_state == state_snapshot
    assert char.model_dump(mode="json") == char_snapshot

    # Withdraw must also leave caller inputs unmutated
    _, new_state, new_char = withdraw_item_from_locker(
        base_state,
        char,
        locker_item_uid="lck-0000",
        quantity=1,
    )
    assert base_state == state_snapshot
    assert char.model_dump(mode="json") == char_snapshot
    assert len(new_state["items"]) == MAX_LOCKER_SLOTS - 1
    assert len(new_char.inventory) == 2


# ---------------------------------------------------------------------------
# 2. Colony Treasury Domars & Overflow / Insufficient-Funds Guards
# ---------------------------------------------------------------------------


def test_colony_treasury_domars_guards_and_overflow(client: TestClient):
    rich = _save_explorer(client, _make_explorer(name="Baron Vex", domars=MAX_CURRENCY_VALUE))
    poor = _save_explorer(client, _make_explorer(name="Scrapper Joe", domars=10))

    # Deposit 500 from Baron Vex
    r1 = client.post(
        f"/api/shared-haven/{rich['id']}/domars",
        json={"direction": "deposit", "amount": 500, "expected_locker_revision": 0},
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["locker_domars"] == 500
    assert r1.json()["explorer_domars"] == MAX_CURRENCY_VALUE - 500
    rev = r1.json()["locker_revision"]

    # Scrapper Joe tries to deposit more than purse -> HTTP 400
    r_bad_dep = client.post(
        f"/api/shared-haven/{poor['id']}/domars",
        json={"direction": "deposit", "amount": 50, "expected_locker_revision": rev},
    )
    assert r_bad_dep.status_code == 400, r_bad_dep.text

    # Scrapper Joe tries to withdraw more than treasury -> HTTP 400
    r_bad_wd = client.post(
        f"/api/shared-haven/{poor['id']}/domars",
        json={"direction": "withdraw", "amount": 900, "expected_locker_revision": rev},
    )
    assert r_bad_wd.status_code == 400, r_bad_wd.text

    # Put 500 more into treasury, then Baron Vex deposits up to cap? Test treasury overflow:
    r_fill = client.post(
        f"/api/shared-haven/{rich['id']}/domars",
        json={"direction": "deposit", "amount": 1000, "expected_locker_revision": rev},
    )
    assert r_fill.status_code == 200, r_fill.text
    rev = r_fill.json()["locker_revision"]

    # Set Baron Vex back to MAX_CURRENCY_VALUE, try withdrawing 10 -> purse overflow HTTP 400
    upd = client.put(
        f"/api/characters/{rich['id']}",
        json={"domars": MAX_CURRENCY_VALUE},
    )
    assert upd.status_code == 200, upd.text
    r_overflow = client.post(
        f"/api/shared-haven/{rich['id']}/domars",
        json={"direction": "withdraw", "amount": 10, "expected_locker_revision": rev},
    )
    assert r_overflow.status_code == 400, r_overflow.text

    # Stale revision -> HTTP 409
    r_stale = client.post(
        f"/api/shared-haven/{poor['id']}/domars",
        json={"direction": "withdraw", "amount": 10, "expected_locker_revision": 0},
    )
    assert r_stale.status_code == 409, r_stale.text


# ---------------------------------------------------------------------------
# 3. Per-Character Campaign Isolation
# ---------------------------------------------------------------------------


def test_shared_haven_never_leaks_campaign_state(client: TestClient):
    kael = _save_explorer(
        client,
        _make_explorer(
            name="Kael Alpha",
            domars=120,
            inventory=[InventoryItem(name="Trail Rations", quantity=2, notes="Dry pack")],
        ),
    )
    rusk = _save_explorer(client, _make_explorer(name="Rusk Beta", domars=120))

    c1 = client.post(
        f"/api/campaign/{kael['id']}/start",
        json={"title": "Kael Signal Run", "preset_id": "apocalypse-signal-2471"},
    )
    assert c1.status_code == 200, c1.text
    c2 = client.post(
        f"/api/campaign/{rusk['id']}/start",
        json={"title": "Rusk Bramble March", "preset_id": "green-tide-bramble"},
    )
    assert c2.status_code == 200, c2.text

    kael_before = client.get(f"/api/characters/{kael['id']}").json()
    rusk_before = client.get(f"/api/characters/{rusk['id']}").json()

    dep = client.post(
        f"/api/shared-haven/{kael['id']}/deposit-item",
        json={"inventory_index": 0, "quantity": 1},
    )
    assert dep.status_code == 200, dep.text
    lck_uid = dep.json()["shared_haven"]["items"][0]["locker_item_uid"]

    wd = client.post(
        f"/api/shared-haven/{rusk['id']}/withdraw-item",
        json={"locker_item_uid": lck_uid, "quantity": 1},
    )
    assert wd.status_code == 200, wd.text

    kael_after = client.get(f"/api/characters/{kael['id']}").json()
    rusk_after = client.get(f"/api/characters/{rusk['id']}").json()

    assert kael_after["solo_campaign"] == kael_before["solo_campaign"]
    assert kael_after["faction_reputation"] == kael_before["faction_reputation"]
    assert rusk_after["solo_campaign"] == rusk_before["solo_campaign"]
    assert rusk_after["faction_reputation"] == rusk_before["faction_reputation"]
    assert kael_after["solo_campaign"]["title"] == "Kael Signal Run"
    assert rusk_after["solo_campaign"]["title"] == "Rusk Bramble March"


# ---------------------------------------------------------------------------
# 4. Fallen Explorer Rescue Expeditions (Triage Path & Combat Arena Path)
# ---------------------------------------------------------------------------


def test_rescue_expedition_via_triage_medikit_and_self_rescue_guard(client: TestClient):
    kael_pack = [
        InventoryItem(name="Laser Pistol", quantity=1, notes="Shots: 5/8", shots_remaining=5, max_shots=8),
        InventoryItem(name="Ancient Compass", quantity=1, notes="Keepsake"),
    ]
    kael = _save_explorer(
        client,
        _make_explorer(name="Kael Fallen", max_hp=40, current_hp=40, domars=90, xp=150, inventory=kael_pack),
    )
    rusk = _save_explorer(
        client,
        _make_explorer(
            name="Rusk Savior",
            max_hp=40,
            current_hp=40,
            domars=100,
            xp=200,
            inventory=[InventoryItem(name="Medi-Kit", quantity=1, notes="Restores 3d6 HP.")],
        ),
    )

    # Kael starts expedition and moves to (1, 0), then drops to 0 HP
    start_k = client.post(
        "/api/expedition/start",
        json={"char_id": kael["id"], "sector_name": "Glass Crater Basin", "seed": 5150},
    )
    assert start_k.status_code == 200, start_k.text
    move_k = client.post(
        "/api/expedition/travel",
        json={"char_id": kael["id"], "target_q": 1, "target_r": 0, "seed": 11},
    )
    assert move_k.status_code == 200, move_k.text
    down_k = client.put(f"/api/characters/{kael['id']}", json={"current_hp": 0})
    assert down_k.status_code == 200, down_k.text

    # Emit SOS beacon + verify idempotency
    drop1 = client.post(f"/api/shared-haven/{kael['id']}/drop-beacon")
    assert drop1.status_code == 200, drop1.text
    beacon = drop1.json()["beacon"]
    assert drop1.json()["already_active"] is False
    assert beacon["sector_name"] == "Glass Crater Basin"
    assert beacon["seed"] == 5150
    assert (beacon["target_q"], beacon["target_r"]) == (1, 0)
    rev_after_drop = drop1.json()["locker_revision"]

    drop2 = client.post(f"/api/shared-haven/{kael['id']}/drop-beacon")
    assert drop2.status_code == 200, drop2.text
    assert drop2.json()["already_active"] is True
    assert drop2.json()["beacon"]["beacon_id"] == beacon["beacon_id"]
    assert drop2.json()["locker_revision"] == rev_after_drop

    # Self-rescue must return HTTP 400
    self_rescue = client.post(
        f"/api/shared-haven/{kael['id']}/launch-rescue",
        json={"beacon_id": beacon["beacon_id"]},
    )
    assert self_rescue.status_code == 400, self_rescue.text

    # Haven snapshot exposes rescue_eligible_beacons for Rusk
    haven_rusk = client.get(f"/api/expedition/{rusk['id']}/haven")
    assert haven_rusk.status_code == 200, haven_rusk.text
    elig = haven_rusk.json()["shared_haven"]["rescue_eligible_beacons"]
    assert len(elig) == 1
    assert elig[0]["beacon_id"] == beacon["beacon_id"]

    # Rusk launches Rescue Expedition into exact sector & seed
    launch = client.post(
        f"/api/shared-haven/{rusk['id']}/launch-rescue",
        json={"beacon_id": beacon["beacon_id"], "seed": 999},
    )
    assert launch.status_code == 200, launch.text
    exp = launch.json()["expedition"]
    assert exp["sector_name"] == "Glass Crater Basin"
    assert exp["seed"] == 5150
    target_hex = next(h for h in exp["hexes"] if h["q"] == 1 and h["r"] == 0)
    assert target_hex["poi"] == "distress_beacon"
    assert target_hex["scouted"] is True
    assert target_hex["rumored"] is True
    assert exp["rescue_mission"]["beacon_id"] == beacon["beacon_id"]

    # Travel to SOS hex (1, 0)
    arr = client.post(
        "/api/expedition/travel",
        json={"char_id": rusk["id"], "target_q": 1, "target_r": 0, "seed": 22},
    )
    assert arr.status_code == 200, arr.text
    ev = arr.json()["event"]
    assert ev["event_type"] == "rescue_beacon"
    assert ev["is_rescue_encounter"] is True
    assert ev["scene_image"] == "/assets/images/scenes/scene-homecoming-evac.webp"
    choice_ids = [c["id"] for c in ev["choices"]]
    assert "fight_arena" in choice_ids
    assert "rescue_triage" in choice_ids
    assert "evade" in choice_ids

    # Resolve via Medi-Kit triage auto-pass!
    res = client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": rusk["id"], "choice_id": "rescue_triage", "seed": 33},
    )
    assert res.status_code == 200, res.text
    assert res.json()["outcome"] == "rescue_triage_success"
    assert res.json()["rescue_outcome"]["status"] == "rescued"
    assert res.json()["shared_haven"]["active_beacons"] == []

    # Verify Kael restored safely to Haven with 100% gear intact
    kael_after = client.get(f"/api/characters/{kael['id']}").json()
    assert kael_after["expedition_state"] is None
    assert kael_after["current_hp"] == 20  # 50% of 40
    assert kael_after["domars"] == 90
    assert kael_after["xp"] == 150
    kael_inv_names = sorted(it["name"] for it in kael_after["inventory"])
    assert kael_inv_names == ["Ancient Compass", "Laser Pistol"]
    assert kael_after["haven_state"]["last_debrief"]["outcome"] == "rescued"
    assert (
        kael_after["haven_state"]["last_debrief"]["scene_image"]
        == "/assets/images/scenes/scene-homecoming-victory.webp"
    )
    assert "Rusk Savior" in kael_after["haven_state"]["last_debrief"]["narrative"]
    assert any(e["event_type"] == "rescue" for e in kael_after["campaign_journal"])

    # Verify Rusk rewarded +300 XP, +120 Domars, permanent title
    rusk_after = client.get(f"/api/characters/{rusk['id']}").json()
    assert rusk_after["xp"] == 500
    assert rusk_after["domars"] == 220
    assert SAVIOR_TITLE in rusk_after["explorer_titles"]
    assert rusk_after["expedition_state"]["rescue_mission"]["completed"] is True


def test_rescue_triage_failure_and_medical_robot_autopass(game_data):
    fallen = _make_explorer(name="Downed Scout", max_hp=30, current_hp=0)
    fallen.id = "fallen-scout"
    rescuer_plain = _make_explorer(name="No Med Rescuer", dx=6, intel=6, max_hp=30, current_hp=30)
    rescuer_plain.id = "rescuer-plain"

    from app.engine.expedition import resolve_expedition_choice, start_rescue_expedition
    from app.engine.shared_haven import drop_distress_beacon, mark_beacon_rescue_started

    _, fallen_exp = start_rescue_expedition(
        game_data,
        _make_explorer(name="Seed Helper"),
        {
            "beacon_id": "sos-temp",
            "fallen_char_id": "temp",
            "fallen_char_name": "Temp",
            "sector_name": "Sector 7",
            "seed": 444,
            "target_q": 1,
            "target_r": 0,
        },
        rng=random.Random(1),
    )
    # Use a real beacon via drop_distress_beacon
    fallen_in_field = fallen.model_copy(
        deep=True,
        update={"expedition_state": {**fallen_exp.expedition_state, "current_q": 1, "current_r": 0}},
    )
    fallen_in_field.expedition_state.pop("rescue_mission", None)
    _, state_with_b, fallen_in_field = drop_distress_beacon(
        default_shared_haven_state(), fallen_in_field
    )
    beacon_id = fallen_in_field.expedition_state["distress_beacon_id"]
    beacon, _ = mark_beacon_rescue_started(state_with_b, beacon_id, rescuer_plain)

    _, r_char = start_rescue_expedition(game_data, rescuer_plain, beacon, rng=random.Random(2))
    _, r_char = travel_to_hex(game_data, r_char, 1, 0, rng=random.Random(3))

    # Find a seed that produces a low 2d6 roll (< 10 so with -2 mod total < 8)
    fail_seed = next(
        s for s in range(100) if sum(random.Random(s).randint(1, 6) for _ in range(2)) <= 5
    )
    fail_res, r_after_fail = resolve_expedition_choice(
        game_data, r_char, "rescue_triage", rng=random.Random(fail_seed)
    )
    assert fail_res["outcome"] == "rescue_triage_failed"
    assert fail_res["event"]["resolved"] is False
    assert r_after_fail.current_hp < 30
    assert "rescue_completed_beacon_id" not in fail_res

    # Medical/Recon companion robot guarantees auto-pass even with bad stats & bad seed
    med_bot = roll_companion_robot(
        game_data,
        character=r_after_fail,
        tier="medical_recon",
        name="MedBot-7",
        rng=random.Random(12),
    )
    r_with_bot = r_after_fail.model_copy(deep=True, update={"companions": [med_bot]})
    pass_res, _ = resolve_expedition_choice(
        game_data, r_with_bot, "rescue_triage", rng=random.Random(fail_seed)
    )
    assert pass_res["outcome"] == "rescue_triage_success"
    assert pass_res["rescue_completed_beacon_id"] == beacon_id


def test_rescue_expedition_via_combat_return_victory_and_campaign_scaling(client: TestClient):
    nova = _save_explorer(
        client,
        _make_explorer(
            name="Nova Vance",
            max_hp=36,
            current_hp=36,
            domars=75,
            inventory=[InventoryItem(name="Vibro-Dagger", quantity=1, notes="Sharp blade")],
        ),
    )
    savior = _save_explorer(
        client,
        _make_explorer(name="Taro Ironhide", max_hp=44, current_hp=44, domars=50, xp=100),
    )

    # Start Harsh Wastes campaign for Taro (xp_mult = 1.25 -> 300 * 1.25 = 375 XP)
    camp = client.post(
        f"/api/campaign/{savior['id']}/start",
        json={
            "title": "Harsh Rescue Run",
            "preset_id": "apocalypse-signal-2471",
            "rules_modifiers": {"harsh_wastes": True},
        },
    )
    assert camp.status_code == 200, camp.text

    # Nova travels to (1, -1), falls with stasis hazard & 0 HP, emits SOS
    st = client.post(
        "/api/expedition/start",
        json={"char_id": nova["id"], "sector_name": "Cinder Ridge Sector", "seed": 8888},
    )
    assert st.status_code == 200, st.text
    mv = client.post(
        "/api/expedition/travel",
        json={"char_id": nova["id"], "target_q": 1, "target_r": -1, "seed": 17},
    )
    assert mv.status_code == 200, mv.text
    client.put(
        f"/api/characters/{nova['id']}",
        json={
            "current_hp": 0,
            "active_hazards": [{"id": "hz-stasis", "kind": "stasis", "name": "Stasis Lock"}],
        },
    )
    nova_pre_rescue_inv = client.get(f"/api/characters/{nova['id']}").json()["inventory"]
    assert any(it["name"] == "Vibro-Dagger" for it in nova_pre_rescue_inv)
    drop = client.post(f"/api/shared-haven/{nova['id']}/drop-beacon")
    assert drop.status_code == 200, drop.text
    beacon_id = drop.json()["beacon"]["beacon_id"]

    # Taro launches rescue and reaches (1, -1)
    launch = client.post(
        f"/api/shared-haven/{savior['id']}/launch-rescue",
        json={"beacon_id": beacon_id, "seed": 100},
    )
    assert launch.status_code == 200, launch.text
    arr = client.post(
        "/api/expedition/travel",
        json={"char_id": savior["id"], "target_q": 1, "target_r": -1, "seed": 101},
    )
    assert arr.status_code == 200, arr.text
    exp = arr.json()["expedition"]
    ev = arr.json()["event"]
    assert ev["event_type"] == "rescue_beacon"

    # Simulate Combat Arena victory return
    ret = client.post(
        "/api/expedition/combat-return",
        json={
            "char_id": savior["id"],
            "outcome": "victory",
            "creature_name": ev["creature_name"],
            "xp_awarded": 50,
            "expedition_id": exp["expedition_id"],
            "encounter_id": ev["id"],
            "combat_id": "cbt-rescue-001",
            "seed": 102,
        },
    )
    assert ret.status_code == 200, ret.text
    assert ret.json()["rescue_outcome"]["status"] == "rescued"
    assert ret.json()["rescue_outcome"]["xp_awarded"] == 375
    assert ret.json()["rescue_outcome"]["domars_awarded"] == 120
    assert ret.json()["shared_haven"]["active_beacons"] == []

    # Nova back at Haven cleanly without stasis or expedition_state, gear intact
    nova_after = client.get(f"/api/characters/{nova['id']}").json()
    assert nova_after["expedition_state"] is None
    assert nova_after["current_hp"] == 18  # 50% of 36
    assert nova_after["active_hazards"] == []
    assert nova_after["inventory"] == nova_pre_rescue_inv
    assert nova_after["haven_state"]["last_debrief"]["outcome"] == "rescued"

    # Taro earned scaled +375 XP, +120 Domars, and Savior title
    taro_after = client.get(f"/api/characters/{savior['id']}").json()
    assert taro_after["xp"] == 475
    assert taro_after["domars"] == 170
    assert SAVIOR_TITLE in taro_after["explorer_titles"]


# ---------------------------------------------------------------------------
# 5. Self-Evacuation Cancels Active Distress Beacon Cleanly
# ---------------------------------------------------------------------------


def test_self_evacuation_and_manual_cancel_clear_beacon(
    client: TestClient,
    isolated_settings: Settings,
):
    scout = _save_explorer(client, _make_explorer(name="Solo Evac", max_hp=30, current_hp=30))
    client.post(
        "/api/expedition/start",
        json={"char_id": scout["id"], "sector_name": "Sector 7", "seed": 2024},
    )
    client.post(
        "/api/expedition/travel",
        json={"char_id": scout["id"], "target_q": 1, "target_r": 0, "seed": 2025},
    )
    client.put(f"/api/characters/{scout['id']}", json={"current_hp": 0})
    drop = client.post(f"/api/shared-haven/{scout['id']}/drop-beacon")
    assert drop.status_code == 200, drop.text
    beacon_id = drop.json()["beacon"]["beacon_id"]
    assert len(client.get("/api/shared-haven").json()["active_beacons"]) == 1

    # Self-evacuate via /api/expedition/end -> beacon cancelled automatically!
    evac = client.post(
        "/api/expedition/end",
        json={"char_id": scout["id"], "reason": "Self-evacuation to clinic"},
    )
    assert evac.status_code == 200, evac.text
    assert evac.json()["beacon_cancelled"] is True
    assert client.get("/api/shared-haven").json()["active_beacons"] == []

    # Check raw persisted beacon status is "cancelled"
    store = SharedHavenStore(isolated_settings.characters_dir / "_colony" / "shared_haven.json")
    raw = store.load()
    match = next(b for b in raw["distress_beacons"] if b["beacon_id"] == beacon_id)
    assert match["status"] == "cancelled"

    # Also verify manual POST /api/shared-haven/{char_id}/cancel-beacon
    client.post(
        "/api/expedition/start",
        json={"char_id": scout["id"], "sector_name": "Sector 7", "seed": 2026},
    )
    client.put(f"/api/characters/{scout['id']}", json={"current_hp": 0})
    drop2 = client.post(f"/api/shared-haven/{scout['id']}/drop-beacon")
    assert drop2.status_code == 200, drop2.text
    cancel = client.post(f"/api/shared-haven/{scout['id']}/cancel-beacon")
    assert cancel.status_code == 200, cancel.text
    assert cancel.json()["cancelled"] is True
    assert cancel.json()["shared_haven"]["active_beacons"] == []
    assert "distress_beacon_id" not in (cancel.json()["character"]["expedition_state"] or {})
