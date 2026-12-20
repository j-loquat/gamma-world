"""Phase 14 Backend Integrity tests: Artifact Claim Safety, Single-Roll Hazards,
Poison Window Expiry, Expedition Death/Duplicate Guards, and Companion Robot Persistence.
"""

from __future__ import annotations

import random
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.engine.artifacts import (
    _is_unidentified_relic_name,
    parse_condition_from_notes,
    resolve_identified_relic_on_character,
)
from app.engine.characters import (
    Attributes,
    CharacterSheet,
    CharacterType,
    DerivedModifiers,
    InventoryItem,
    compute_derived_modifiers,
)
from app.engine.data_store import GameData, load_game_data
from app.engine.expedition import (
    camp_and_rest,
    is_explorer_fallen,
    resolve_expedition_choice,
    scavenge_current_hex,
    start_expedition,
    travel_to_hex,
)
from app.engine.survival import (
    apply_poison_exposure,
    apply_radiation_exposure,
    tick_survival_day,
)
from app.engine.workshop import build_custom_robot
from app.engine.workshop_store import WorkshopStore, assign_robot_to_character
from app.server.app import create_app
from app.server.config import APP_ROOT, REPO_ROOT, Settings


@pytest.fixture(scope="module")
def game_data() -> GameData:
    return load_game_data(REPO_ROOT / "data")


@pytest.fixture()
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(
        app_root=APP_ROOT,
        repo_root=REPO_ROOT,
        data_dir=REPO_ROOT / "data",
        web_dir=REPO_ROOT / "web",
        characters_dir=tmp_path / "characters",
        workshop_dir=tmp_path / "workshop_creatures",
        legacy_characters_dir=None,
        images_dir=REPO_ROOT / "assets" / "images",
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


def _make_explorer(
    *,
    char_id: str | None = "aria-scout",
    name: str = "Aria Scout",
    cn: int = 10,
    max_hp: int = 40,
    current_hp: int = 40,
    domars: int = 120,
    xp: int = 0,
    inventory: list[InventoryItem] | None = None,
    active_hazards: list[dict[str, Any]] | None = None,
) -> CharacterSheet:
    attrs = Attributes(
        mental_strength=12,
        intelligence=15,
        dexterity=14,
        charisma=13,
        constitution=cn,
        physical_strength=12,
    )
    mods = compute_derived_modifiers(attrs, CharacterType.HUMANOID)
    return CharacterSheet(
        id=char_id,
        name=name,
        character_type=CharacterType.HUMANOID,
        attributes=attrs,
        modifiers=DerivedModifiers.model_validate(mods.model_dump()),
        max_hp=max_hp,
        current_hp=current_hp,
        armor_class=8,
        domars=domars,
        xp=xp,
        inventory=inventory if inventory is not None else [],
        active_hazards=active_hazards if active_hazards is not None else [],
    )


def _save_explorer(client: TestClient, sheet: CharacterSheet) -> dict[str, Any]:
    resp = client.post(
        "/api/characters",
        json={"character": sheet.model_dump(mode="json")},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# 1. Artifact Claim Inventory Safety, Duplicate Claim Prevention & Condition Preservation
# ---------------------------------------------------------------------------


def test_is_unidentified_relic_name_helper() -> None:
    assert _is_unidentified_relic_name("Unidentified Ancient Relic (Chart B, Vault)") is True
    assert _is_unidentified_relic_name("unidentified ancient relic (chart a, d100=42)") is True
    assert _is_unidentified_relic_name("Unidentified Vault Relic") is True
    assert _is_unidentified_relic_name("Medi-Kit") is False
    assert _is_unidentified_relic_name("Laser Pistol") is False
    assert _is_unidentified_relic_name("") is False


def test_artifact_claim_inventory_safety_prevents_deleting_unrelated_item_and_duplicate_xp(
    game_data: GameData,
    client: TestClient,
) -> None:
    vault_relic = "Unidentified Ancient Relic (Chart B, Vault)"
    # Explorer A owns Medi-Kit at index 0 and Vault relic at index 1 (shifted index!)
    explorer_a = _make_explorer(
        char_id=None,
        name="Vex Salvager",
        inventory=[
            InventoryItem(name="Medi-Kit", quantity=1, notes="Field trauma kit"),
            InventoryItem(
                name=vault_relic,
                quantity=1,
                notes="Condition: Fair (40% works)",
                relic_examined=True,
            ),
        ],
    )
    saved_a = _save_explorer(client, explorer_a)
    char_a_id = saved_a["id"]

    # Explorer B only has a Medi-Kit at index 0 (no unidentified relics)
    explorer_b = _make_explorer(
        char_id=None,
        name="Bram Medic",
        inventory=[
            InventoryItem(name="Medi-Kit", quantity=1, notes="Field trauma kit"),
        ],
    )
    saved_b = _save_explorer(client, explorer_b)
    char_b_id = saved_b["id"]

    # 1. Cross-explorer claim targeting index 0 with expected_relic_name -> HTTP 400!
    cross_resp = client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": char_b_id,
            "item_id_or_name": "fusion-rifle",
            "condition": "Fair",
            "action": "stash",
            "inventory_index": 0,
            "expected_relic_name": vault_relic,
        },
    )
    assert cross_resp.status_code == 400
    assert "no longer in this explorer's inventory" in cross_resp.json()["detail"].lower()
    reloaded_b = client.get(f"/api/characters/{char_b_id}").json()
    assert [i["name"] for i in reloaded_b["inventory"]] == ["Medi-Kit"]
    assert reloaded_b["xp"] == 0

    # 2. Index 0 pointing directly at Medi-Kit without expected_relic_name -> ALSO HTTP 400!
    untargeted_bad = client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": char_b_id,
            "item_id_or_name": "laser-pistol",
            "condition": "Good",
            "action": "stash",
            "inventory_index": 0,
        },
    )
    assert untargeted_bad.status_code == 400
    reloaded_b2 = client.get(f"/api/characters/{char_b_id}").json()
    assert [i["name"] for i in reloaded_b2["inventory"]] == ["Medi-Kit"]
    assert reloaded_b2["xp"] == 0

    # 3. Shifted inventory_index=0 on Explorer A with expected_relic_name locates slot 1 safely!
    claim_ok = client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": char_a_id,
            "item_id_or_name": "laser-pistol",
            "condition": "Fair (40% works)",
            "action": "stash",
            "inventory_index": 0,
            "expected_relic_name": vault_relic,
        },
    )
    assert claim_ok.status_code == 200, claim_ok.text
    claim_data = claim_ok.json()
    assert claim_data["replaced_relic"] == vault_relic
    assert claim_data["xp_awarded"] > 0
    inv_names = [i["name"] for i in claim_data["character"]["inventory"]]
    assert "Medi-Kit" in inv_names
    assert "Laser Pistol" in inv_names
    assert vault_relic not in inv_names
    xp_after_first = claim_data["character"]["xp"]

    # 4. Duplicate Vault claim of the already-claimed relic -> HTTP 400, zero duplicate XP!
    dup_resp = client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": char_a_id,
            "item_id_or_name": "laser-pistol",
            "condition": "Fair (40% works)",
            "action": "stash",
            "inventory_index": 0,
            "expected_relic_name": vault_relic,
        },
    )
    assert dup_resp.status_code == 400
    reloaded_a = client.get(f"/api/characters/{char_a_id}").json()
    assert reloaded_a["xp"] == xp_after_first
    assert [i["name"] for i in reloaded_a["inventory"]] == ["Medi-Kit", "Laser Pistol"]


def test_artifact_claim_equip_preserves_condition_in_weapon_and_armor_notes(
    game_data: GameData,
) -> None:
    char = _make_explorer(
        inventory=[
            InventoryItem(
                name="Unidentified Ancient Relic (Chart A, d100=12)",
                quantity=1,
                notes="Condition: Fair (40% works)",
                relic_examined=True,
            ),
            InventoryItem(
                name="Unidentified Ancient Relic (Chart B, d100=64)",
                quantity=1,
                notes="Condition: Poor (20% works)",
                relic_examined=True,
            ),
        ]
    )

    res_w, char = resolve_identified_relic_on_character(
        char,
        game_data,
        item_id_or_name="laser-pistol",
        condition="Fair (40% works)",
        action="equip",
        inventory_index=0,
        expected_relic_name="Unidentified Ancient Relic (Chart A, d100=12)",
    )
    assert res_w["resolved_action"] == "equip"
    equipped_w = next(w for w in char.equipped_weapons if w.id == "laser-pistol")
    assert "Condition: Fair (40% works)" in equipped_w.notes
    assert parse_condition_from_notes(equipped_w.notes) == ("Fair", 40)

    res_a, char = resolve_identified_relic_on_character(
        char,
        game_data,
        item_id_or_name="powered-plate-armor",
        condition="Poor (20% works)",
        action="equip",
        inventory_index=0,
        expected_relic_name="Unidentified Ancient Relic (Chart B, d100=64)",
    )
    assert res_a["resolved_action"] == "equip"
    assert char.equipped_armor is not None
    assert "Condition: Poor (20% works)" in char.equipped_armor.notes
    assert parse_condition_from_notes(char.equipped_armor.notes) == ("Poor", 20)


# ---------------------------------------------------------------------------
# 2. Referee Single-Roll Hazard Application
# ---------------------------------------------------------------------------


def test_single_roll_poison_and_radiation_apply_exact_prebuilt_outcome(
    game_data: GameData,
    client: TestClient,
) -> None:
    explorer = _make_explorer(char_id=None, name="Sera Matrix", cn=10, max_hp=40, current_hp=40)
    saved = _save_explorer(client, explorer)
    char_id = saved["id"]

    # Poison: prebuilt 2-damage outcome must apply EXACTLY 2 HP damage across any seed
    prebuilt_poison = {
        "matrix": "poison_matrix",
        "intensity": 8,
        "constitution": 10,
        "result_code": "2",
        "outcome": "damage",
        "is_death": False,
        "damage_dice": "2d6",
        "damage_rolls": [1, 1],
        "damage_total": 2,
    }
    poison_resp = client.post(
        "/api/expedition/survival/poison",
        json={
            "char_id": char_id,
            "intensity": 8,
            "source": "Referee Poison Matrix",
            "prebuilt_matrix_result": prebuilt_poison,
            "seed": 999,
        },
    )
    assert poison_resp.status_code == 200, poison_resp.text
    p_data = poison_resp.json()
    assert p_data["outcome"] == "damage"
    assert p_data["damage_taken"] == 2
    assert p_data["new_hp"] == 38
    assert p_data["character"]["current_hp"] == 38

    # Also test unit-level shorthand `damage` key
    unit_p, unit_char = apply_poison_exposure(
        game_data,
        _make_explorer(current_hp=30),
        intensity=8,
        prebuilt_matrix_result={"outcome": "damage", "damage": 2},
        rng=random.Random(123),
    )
    assert unit_p["damage_taken"] == 2
    assert unit_char.current_hp == 28

    # Radiation: prebuilt "D" row 20% defect-survival must NOT re-roll into 80% lethal death!
    defect_mut = {
        "category": "physical",
        "number": 3,
        "name": "Atrophied Part",
        "is_defect": True,
        "description": "One limb is withered.",
    }
    prebuilt_rad_defect = {
        "matrix": "radiation_matrix",
        "intensity": 16,
        "constitution": 10,
        "result_code": "D",
        "outcome": "death",
        "is_death": False,
        "mutation_triggered": True,
        "rolled_mutation": defect_mut,
        "death_check": {
            "roll": 14,
            "defect_threshold": 20,
            "result": "mutational_defect",
        },
        "damage_total": None,
    }
    rad_resp = client.post(
        "/api/expedition/survival/radiation",
        json={
            "char_id": char_id,
            "intensity": 16,
            "source": "Referee Radiation Matrix",
            "immediate_manifest": False,
            "prebuilt_matrix_result": prebuilt_rad_defect,
            "seed": 42,  # would otherwise roll death on fresh RNG
        },
    )
    assert rad_resp.status_code == 200, rad_resp.text
    r_data = rad_resp.json()
    assert r_data["outcome"] == "mutational_defect"
    assert r_data["is_death"] is False
    assert r_data["radiation_fatal"] is False
    assert r_data["rolled_mutation"]["name"] == "Atrophied Part"
    assert r_data["character"]["current_hp"] == 38

    # Also test unit-level shorthand `is_defect` + `death_survival_roll`
    unit_r, unit_r_char = apply_radiation_exposure(
        game_data,
        _make_explorer(current_hp=35),
        intensity=16,
        prebuilt_matrix_result={
            "outcome": "death",
            "is_death": False,
            "is_defect": True,
            "death_survival_roll": 9,
            "rolled_mutation": defect_mut,
        },
        rng=random.Random(77),
    )
    assert unit_r["outcome"] == "mutational_defect"
    assert unit_r["is_death"] is False
    assert unit_r_char.current_hp == 35


# ---------------------------------------------------------------------------
# 3. Poison 2-Round Antidote Window Countdown on Time Passing
# ---------------------------------------------------------------------------


def test_tick_survival_day_expires_lethal_poison_and_clears_paralytic_unless_in_stasis(
    game_data: GameData,
) -> None:
    poisoned_char = _make_explorer(
        current_hp=34,
        max_hp=40,
        active_hazards=[
            {
                "id": "haz-lethal1",
                "kind": "poisoned",
                "intensity": 14,
                "lethal_pending": True,
                "rounds_remaining": 2,
                "source": "Viper Fang",
            },
            {
                "id": "haz-para1",
                "kind": "paralytic_poison",
                "intensity": 11,
                "rounds_remaining": 3,
                "source": "Stun Spider",
            },
        ],
    )

    # Stasis pauses both hazards safely
    stasis_char = poisoned_char.model_copy(
        update={
            "active_hazards": [
                *poisoned_char.active_hazards,
                {"id": "stasis-chamber", "kind": "stasis", "note": "Paused"},
            ]
        }
    )
    stasis_res, after_stasis = tick_survival_day(game_data, stasis_char, days=3)
    assert stasis_res["paused_by_stasis"] is True
    assert stasis_res["expired_poisons"] == []
    assert stasis_res["cleared_hazards"] == []
    assert after_stasis.current_hp == 34

    # Out of stasis: advancing 1 day expires lethal_pending poison (-> 0 HP, fatal=True) and clears paralytic
    tick_res, after_day = tick_survival_day(game_data, poisoned_char, days=1)
    assert tick_res["paused_by_stasis"] is False
    assert after_day.current_hp == 0
    assert len(tick_res["expired_poisons"]) == 1
    expired = tick_res["expired_poisons"][0]
    assert expired["lethal_pending"] is False
    assert expired["rounds_remaining"] == 0
    assert expired["lethal_expired"] is True
    assert expired["fatal"] is True
    assert "[poison_fatal]" in after_day.notes

    assert len(tick_res["cleared_hazards"]) == 1
    assert tick_res["cleared_hazards"][0]["kind"] == "paralytic_poison"
    assert not any(h.get("kind") == "paralytic_poison" for h in after_day.active_hazards)
    assert is_explorer_fallen(after_day) is True


# ---------------------------------------------------------------------------
# 4. Expedition Fallen / 0 HP Blocking & Duplicate Choice / Reward Prevention
# ---------------------------------------------------------------------------


def test_expedition_blocks_fallen_explorer_and_prevents_camp_resurrection(
    game_data: GameData,
    client: TestClient,
) -> None:
    explorer = _make_explorer(char_id=None, name="Kael Fallen", max_hp=36, current_hp=36)
    saved = _save_explorer(client, explorer)
    char_id = saved["id"]

    start_resp = client.post("/api/expedition/start", json={"char_id": char_id, "seed": 404})
    assert start_resp.status_code == 200

    # Drop explorer to 0 HP -> travel, scavenge, camp MUST all fail (400), while /end succeeds (200)
    assert client.put(f"/api/characters/{char_id}", json={"current_hp": 0}).status_code == 200

    t_resp = client.post(
        "/api/expedition/travel",
        json={"char_id": char_id, "target_q": 1, "target_r": 0, "seed": 1},
    )
    assert t_resp.status_code == 400
    assert "fallen" in t_resp.json()["detail"].lower()

    s_resp = client.post("/api/expedition/scavenge", json={"char_id": char_id, "seed": 2})
    assert s_resp.status_code == 400
    assert "fallen" in s_resp.json()["detail"].lower()

    c_resp = client.post("/api/expedition/camp", json={"char_id": char_id, "seed": 3})
    assert c_resp.status_code == 400
    assert "fallen" in c_resp.json()["detail"].lower()

    # Fatal radiation hazard with positive HP still counts as fallen!
    fatal_rad_char = _make_explorer(
        current_hp=12,
        active_hazards=[{"id": "haz-r", "kind": "radiation_sickness", "fatal": True, "note": "radiation_fatal"}],
    )
    _, fatal_rad_char = start_expedition(game_data, fatal_rad_char, seed=10)
    assert is_explorer_fallen(fatal_rad_char) is True
    with pytest.raises(ValueError, match="fallen"):
        travel_to_hex(game_data, fatal_rad_char, 1, 0, rng=random.Random(1))
    with pytest.raises(ValueError, match="fallen"):
        scavenge_current_hex(game_data, fatal_rad_char, rng=random.Random(1))
    with pytest.raises(ValueError, match="fallen"):
        camp_and_rest(game_data, fatal_rad_char, rng=random.Random(1))

    # End Expedition must ALWAYS remain allowed for a fallen explorer
    end_resp = client.post("/api/expedition/end", json={"char_id": char_id, "seed": 4})
    assert end_resp.status_code == 200
    assert end_resp.json()["ended"] is True

    # Camping with an untreated lethal_pending poison: poison expires overnight -> 0 HP, NO camp healing!
    poisoned = _make_explorer(
        current_hp=25,
        max_hp=40,
        active_hazards=[
            {
                "id": "haz-p-camp",
                "kind": "poisoned",
                "intensity": 15,
                "lethal_pending": True,
                "rounds_remaining": 2,
                "source": "Night Viper",
            }
        ],
    )
    _, poisoned = start_expedition(game_data, poisoned, seed=55)
    camp_res, after_camp = camp_and_rest(game_data, poisoned, rng=random.Random(9))
    assert camp_res["healed_hp"] == 0
    assert after_camp.current_hp == 0
    assert is_explorer_fallen(after_camp) is True


def test_expedition_resolve_choice_blocks_duplicate_vault_bunker_and_alliance_rewards(
    game_data: GameData,
) -> None:
    char = _make_explorer(current_hp=15, max_hp=40, domars=50)
    start_res, char = start_expedition(game_data, char, seed=505)
    exp = start_res["expedition"]
    vault = next(h for h in exp["hexes"] if h["poi"] == "vault_objective")
    bunker = next(h for h in exp["hexes"] if h["poi"] == "medical_bunker")

    # 1. Vault breach succeeds once, then second breach_vault raises ValueError (no duplicate XP/relic)
    exp_vault = {
        **exp,
        "current_q": vault["q"],
        "current_r": vault["r"],
        "pending_event": {
            "id": "evt-v1",
            "event_type": "vault_objective",
            "title": "Ancient Vault",
            "resolved": False,
            "choices": [
                {"id": "breach_vault", "label": "Breach Ancient Vault", "style": "primary"},
                {"id": "dismiss", "label": "Hold Back", "style": "secondary"},
            ],
        },
    }
    char = char.model_copy(update={"expedition_state": exp_vault})
    res1, char = resolve_expedition_choice(game_data, char, "breach_vault", rng=random.Random(1))
    assert res1["xp_awarded"] == 500
    assert char.xp == 500
    inv_count_after_first = len(char.inventory)

    # Re-sending breach_vault on resolved event -> blocked!
    with pytest.raises(ValueError, match="already been resolved"):
        resolve_expedition_choice(game_data, char, "breach_vault", rng=random.Random(2))
    assert char.xp == 500
    assert len(char.inventory) == inv_count_after_first

    # Even if pending_event were somehow unresolved again, cleared/objective_completed blocks breach_vault!
    forged_vault = {
        **char.expedition_state,
        "pending_event": {
            "id": "evt-v2",
            "event_type": "vault_objective",
            "title": "Ancient Vault",
            "resolved": False,
            "choices": [
                {"id": "breach_vault", "label": "Breach Ancient Vault", "style": "primary"},
            ],
        },
    }
    char_forged = char.model_copy(update={"expedition_state": forged_vault})
    with pytest.raises(ValueError, match="already been breached"):
        resolve_expedition_choice(game_data, char_forged, "breach_vault", rng=random.Random(3))

    # 2. Invalid choice ID not in pending choices -> rejected
    exp_bunker = {
        **char.expedition_state,
        "current_q": bunker["q"],
        "current_r": bunker["r"],
        "pending_event": {
            "id": "evt-b1",
            "event_type": "medical_bunker",
            "title": "Medical Bunker",
            "resolved": False,
            "choices": [
                {"id": "use_rejuv_bay", "label": "Rejuv", "style": "primary"},
                {"id": "scavenge_bunker", "label": "Scavenge", "style": "secondary"},
            ],
        },
    }
    char = char.model_copy(update={"expedition_state": exp_bunker})
    with pytest.raises(ValueError, match="not available"):
        resolve_expedition_choice(game_data, char, "trade_domars", rng=random.Random(4))

    # 3. Scavenge bunker succeeds once, then second call is rejected (no duplicate items/Domars)
    bunk_res, char = resolve_expedition_choice(game_data, char, "scavenge_bunker", rng=random.Random(5))
    assert bunk_res["outcome"] == "bunker_scavenged"
    domars_after_bunker = char.domars
    with pytest.raises(ValueError, match="already been resolved"):
        resolve_expedition_choice(game_data, char, "scavenge_bunker", rng=random.Random(6))
    assert char.domars == domars_after_bunker


# ---------------------------------------------------------------------------
# 5. Companion Robot Free Repair & Kill Erasure Fix
# ---------------------------------------------------------------------------


def test_companion_robot_persists_damage_kills_and_destruction_across_release_and_reassign(
    game_data: GameData,
    client: TestClient,
    tmp_path: Path,
) -> None:
    # 1. Build and save a custom robot in the Workshop via API
    build_resp = client.post(
        "/api/workshop/robots/build",
        json={
            "name": "Bastion-9",
            "power_source": "B",
            "sensors": ["A", "B"],
            "control_mode": "D",
            "construction": ["A", "B", "C", "E"],
            "movement_kph": 40,
            "weapons": ["Laser Battery"],
            "security_stage": 4,
            "seed": 77,
        },
    )
    assert build_resp.status_code == 200
    save_robot_resp = client.post(
        "/api/workshop/saved",
        json={"kind": "robot", "data": build_resp.json()},
    )
    assert save_robot_resp.status_code == 200
    saved_robot = save_robot_resp.json()
    robot_slug = saved_robot["slug"]

    # 2. Save explorer and assign the Workshop robot
    explorer = _make_explorer(char_id=None, name="Marek Tech", domars=200)
    saved_char = _save_explorer(client, explorer)
    char_id = saved_char["id"]

    assign_resp = client.post(
        "/api/workshop/assign-robot",
        json={"char_id": char_id, "robot_slug": robot_slug},
    )
    assert assign_resp.status_code == 200
    comp = assign_resp.json()["companion"]
    full_hp = comp["max_hp"]
    full_screen = comp["energy_screen_max_hp"]
    assert full_hp >= 10
    assert full_screen == 100

    # 3. Simulate heavy combat damage (3 HP left, 0 screen, 4 kills) via sync-companion
    damaged_state = {
        **comp,
        "current_hp": 3,
        "energy_screen_hp": 0,
        "kills": 4,
        "status": "active",
    }
    sync_resp = client.post(
        "/api/combat/sync-companion",
        json={"char_id": char_id, "companion_robot_state": damaged_state},
    )
    assert sync_resp.status_code == 200

    # Re-assigning the same slug while still assigned must NOT grant a free repair!
    inplace_resp = client.post(
        "/api/workshop/assign-robot",
        json={"char_id": char_id, "robot_slug": robot_slug},
    )
    assert inplace_resp.status_code == 200
    assert inplace_resp.json()["companion"]["current_hp"] == 3
    assert inplace_resp.json()["companion"]["kills"] == 4

    # 4. Release the companion via DELETE -> Workshop JSON must persist damaged battle state!
    del_resp = client.delete(f"/api/workshop/assign-robot/{char_id}/{robot_slug}")
    assert del_resp.status_code == 200
    assert del_resp.json()["companions"] == []

    workshop_record = client.get(f"/api/workshop/saved/{robot_slug}").json()
    assert workshop_record["current_hp"] == 3
    assert workshop_record["max_hp"] == full_hp
    assert workshop_record["energy_screen_hp"] == 0
    assert workshop_record["energy_screen_max_hp"] == full_screen
    assert workshop_record["kills"] == 4
    assert workshop_record["status"] == "active"
    assert workshop_record["degradation_tier"] == 3

    # 5. Re-assigning the released Workshop robot preserves 3 HP, 0 screen, and 4 kills!
    reassign_resp = client.post(
        "/api/workshop/assign-robot",
        json={"char_id": char_id, "robot_slug": robot_slug},
    )
    assert reassign_resp.status_code == 200
    reassigned_comp = reassign_resp.json()["companion"]
    assert reassigned_comp["current_hp"] == 3
    assert reassigned_comp["max_hp"] == full_hp
    assert reassigned_comp["energy_screen_hp"] == 0
    assert reassigned_comp["energy_screen_max_hp"] == full_screen
    assert reassigned_comp["kills"] == 4
    assert reassigned_comp["status"] == "active"

    # 6. Destroy the robot in combat, release it, and confirm redeployment is REJECTED (HTTP 400)!
    destroyed_state = {
        **reassigned_comp,
        "current_hp": 0,
        "energy_screen_hp": 0,
        "kills": 6,
        "status": "destroyed",
    }
    assert (
        client.post(
            "/api/combat/sync-companion",
            json={"char_id": char_id, "companion_robot_state": destroyed_state},
        ).status_code
        == 200
    )
    assert client.delete(f"/api/workshop/assign-robot/{char_id}/{robot_slug}").status_code == 200

    wreck_record = client.get(f"/api/workshop/saved/{robot_slug}").json()
    assert wreck_record["status"] == "destroyed"
    assert wreck_record["current_hp"] == 0
    assert wreck_record["kills"] == 6

    redeploy_wreck = client.post(
        "/api/workshop/assign-robot",
        json={"char_id": char_id, "robot_slug": robot_slug},
    )
    assert redeploy_wreck.status_code == 400
    assert "destroyed" in redeploy_wreck.json()["detail"].lower()

    # Unit check directly against WorkshopStore + assign_robot_to_character
    store = WorkshopStore(tmp_path / "unit_ws")
    raw_bot = build_custom_robot(
        game_data,
        name="Unit-Test-Bot",
        power_source="A",
        sensors=["A"],
        control_mode="B",
        construction=["A", "B"],
        movement_kph=20,
        weapons=["Stun Baton"],
        security_stage=2,
        rng=random.Random(1),
    )
    saved_unit = store.save_robot(raw_bot)
    store.update_robot_companion_state(
        saved_unit["slug"],
        {**saved_unit, "current_hp": 0, "max_hp": 30, "status": "destroyed", "kills": 2},
    )
    loaded_unit = store.get_creature(saved_unit["slug"])
    assert loaded_unit is not None
    with pytest.raises(ValueError, match="destroyed"):
        assign_robot_to_character(_make_explorer(), loaded_unit)
