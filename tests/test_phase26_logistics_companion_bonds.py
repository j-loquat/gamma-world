"""Phase 26 tests: Trail Rations, 1978 Energy Cells/Ammo reloading, Companion Bonds, and Chassis Modules.

All tests use 100% isolated ``tmp_path`` stores and never touch real ``characters/``,
``campaigns/``, or ``workshop_creatures/`` directories.
"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.engine.character_store import CharacterStore
from app.engine.characters import (
    Attributes,
    CharacterSheet,
    CharacterType,
    EquippedArmor,
    EquippedWeapon,
    InventoryItem,
    compute_derived_modifiers,
)
from app.engine.combat import (
    get_usable_combat_inventory,
    resolve_companion_robot_turn,
)
from app.engine.data_store import load_game_data
from app.engine.expedition import (
    camp_and_rest,
    end_expedition,
    scavenge_current_hex,
    start_expedition,
)
from app.engine.logistics import (
    award_companion_bond_xp,
    compute_companion_bond_info,
    count_trail_rations,
)
from app.engine.solo_campaign import _SECTOR_ID_TO_NAME
from app.engine.vault_delve import perform_vault_delve_action, start_vault_delve
from app.server.app import create_app
from app.server.config import APP_ROOT, REPO_ROOT, Settings


@pytest.fixture()
def game_data():
    return load_game_data(REPO_ROOT / "data")


@pytest.fixture()
def isolated_env(tmp_path: Path, game_data):
    settings = Settings(
        app_root=APP_ROOT,
        repo_root=REPO_ROOT,
        data_dir=REPO_ROOT / "data",
        web_dir=REPO_ROOT / "web",
        characters_dir=tmp_path / "characters",
        legacy_characters_dir=None,
        workshop_dir=tmp_path / "workshop",
        campaigns_dir=tmp_path / "campaigns",
        images_dir=REPO_ROOT / "assets" / "images",
    )
    store = CharacterStore(
        characters_dir=settings.characters_dir,
        legacy_characters_dir=None,
        game_data=game_data,
        images_dir=settings.images_dir,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        yield client, store, settings


def _make_companion(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "coglet-9",
        "slug": "coglet-9",
        "name": "Coglet-9",
        "status": "active",
        "hit_dice": 4,
        "current_hp": 20,
        "max_hp": 20,
        "armor_class": 5,
        "energy_screen_hp": 4,
        "energy_screen_max_hp": 12,
        "features": [],
        "sensors": ["Optical"],
        "attacks": [
            {
                "name": "Blaster Mount",
                "damage_dice": "1d8",
                "attack_type": "ranged",
                "flavor_kind": "energy",
                "stun_turns": 0,
            }
        ],
    }
    base.update(overrides)
    return base


def _make_explorer(game_data, **overrides: Any) -> CharacterSheet:
    attrs = Attributes(
        mental_strength=13,
        intelligence=15,
        dexterity=14,
        charisma=14,
        constitution=14,
        physical_strength=13,
    )
    mods = compute_derived_modifiers(attrs, CharacterType.HUMANOID, game_data.attributes)
    base: dict[str, Any] = {
        "name": "Vera Logistics",
        "character_type": CharacterType.HUMANOID,
        "origin": "Relay 12",
        "attributes": attrs,
        "modifiers": mods,
        "max_hp": 48,
        "current_hp": 20,
        "armor_class": 3,
        "xp": 1000,
        "domars": 2000,
        "gold": 0,
        "stage_id": 2,
        "equipped_weapons": [
            EquippedWeapon(
                id="laser-pistol",
                name="Laser Pistol",
                weapon_class=9,
                damage_dice="3d6",
                is_ranged=True,
                is_powered=True,
                shots_remaining=4,
                max_shots=10,
            ),
            EquippedWeapon(
                id="slug-thrower",
                name="Slug Thrower",
                weapon_class=6,
                damage_dice="2d6",
                is_ranged=True,
                is_powered=False,
                shots_remaining=10,
                max_shots=75,
            ),
        ],
        "equipped_armor": EquippedArmor(
            id="plastic-armor",
            name="Plastic Armor (Unpowered)",
            base_ac=3,
            is_powered=False,
        ),
        "equipped_shield": False,
        "inventory": [
            InventoryItem(name="Trail Rations", quantity=2, notes="Field rations"),
        ],
        "companions": [_make_companion()],
        "explorer_titles": ["Wasteland Scout"],
    }
    base.update(overrides)
    return CharacterSheet(**base)


def _find_non_origin_hex(expedition: dict[str, Any]) -> dict[str, Any]:
    return next(
        hx
        for hx in expedition["hexes"]
        if hx.get("poi") != "settlement" and (int(hx["q"]), int(hx["r"])) != (0, 0)
    )


def _item_qty(sheet: CharacterSheet, name_fragment: str) -> int:
    needle = name_fragment.lower()
    return sum(int(i.quantity) for i in sheet.inventory if needle in i.name.lower())


def _weapon_by_id(sheet: CharacterSheet, weapon_id: str) -> EquippedWeapon:
    return next(w for w in sheet.equipped_weapons if w.id == weapon_id)


def test_trail_rations_and_camp_provisioning(isolated_env, game_data):
    client, store, _ = isolated_env
    sheet = _make_explorer(
        game_data,
        current_hp=18,
        max_hp=50,
        inventory=[InventoryItem(name="Trail Rations", quantity=2, notes="Field rations")],
    )
    saved = store.save_character(sheet)
    char_id = saved.id or ""

    # Launch expedition and position on a non-settlement hex
    start_res, deployed = start_expedition(
        game_data, saved, sector_name=_SECTOR_ID_TO_NAME["sector-7-shattered-spire"], seed=13
    )
    exp = start_res["expedition"]
    exp["weather"] = {"id": "clear", "label": "Clear Skies", "modifiers": {}}
    field_hex = _find_non_origin_hex(exp)
    exp["current_q"] = field_hex["q"]
    exp["current_r"] = field_hex["r"]
    exp["pending_event"] = None
    deployed = deployed.model_copy(update={"expedition_state": exp, "current_hp": 18})

    # 1. Field camp WITH Trail Rations consumes 1 ration and grants well-fed recovery (+2)
    fed_res, after_fed = camp_and_rest(game_data, deployed, rng=random.Random(7))
    assert fed_res["event"]["ration_consumed"] is True
    assert fed_res["event"]["ration_status"] == "fed"
    assert fed_res["event"]["rations_remaining"] == 1
    assert count_trail_rations(after_fed) == 1
    fed_healed = int(after_fed.current_hp) - 18
    assert fed_healed >= 3  # min 1d6 (1) + well-fed (+2)

    # 2. Compare same RNG seed WITHOUT Trail Rations -> lean recovery succeeds without soft-lock
    no_ration_char = deployed.model_copy(update={"inventory": []})
    lean_res, after_lean = camp_and_rest(game_data, no_ration_char, rng=random.Random(7))
    assert lean_res["event"]["ration_consumed"] is False
    assert lean_res["event"]["ration_status"] == "lean"
    assert lean_res["event"]["rations_remaining"] == 0
    assert count_trail_rations(after_lean) == 0
    lean_healed = int(after_lean.current_hp) - 18
    assert lean_healed >= 1
    assert fed_healed > lean_healed

    # Also verify HTTP endpoint /api/expedition/camp returns ration fields cleanly
    store.save_character(after_fed)
    http_camp = client.post("/api/expedition/camp", json={"char_id": char_id, "seed": 21})
    assert http_camp.status_code == 200
    http_body = http_camp.json()
    assert http_body["event"]["ration_consumed"] is True
    assert http_body["event"]["ration_status"] == "fed"
    assert http_body["event"]["rations_remaining"] == 0
    assert count_trail_rations(CharacterSheet.model_validate(http_body["character"])) == 0

    # 3. Safe Haven (0, 0) camp never consumes Trail Rations
    haven_exp = dict(exp)
    haven_exp["current_q"] = 0
    haven_exp["current_r"] = 0
    haven_exp["pending_event"] = None
    haven_char = deployed.model_copy(
        update={
            "expedition_state": haven_exp,
            "current_hp": 18,
            "inventory": [InventoryItem(name="Trail Rations", quantity=2, notes="Field rations")],
        }
    )
    haven_res, after_haven = camp_and_rest(game_data, haven_char, rng=random.Random(9))
    assert haven_res["event"]["ration_consumed"] is False
    assert haven_res["event"]["ration_status"] == "haven_hearth"
    assert haven_res["event"]["rations_remaining"] == 2
    assert count_trail_rations(after_haven) == 2


def test_energy_cells_ammo_clips_solar_bench_and_combat_reload(isolated_env, game_data):
    client, store, _ = isolated_env
    sheet = _make_explorer(
        game_data,
        domars=3000,
        inventory=[
            InventoryItem(name="Chemical Energy Cell", quantity=1, notes="Single-use power cell"),
            InventoryItem(name="Solar Energy Cell", quantity=1, notes="Reusable solar cell"),
            InventoryItem(name="Atomic Energy Cell", quantity=1, notes="Reusable atomic cell"),
            InventoryItem(name="Ammo Clip", quantity=2, notes="Projectile ammo clip"),
            InventoryItem(name="Trail Rations", quantity=1, notes="Field rations"),
        ],
    )
    saved = store.save_character(sheet)
    char_id = saved.id or ""

    # Works OUTSIDE a campaign
    status_resp = client.get(f"/api/logistics/{char_id}")
    assert status_resp.status_code == 200
    status = status_resp.json()
    assert status["has_active_campaign"] is False
    assert status["rations_count"] == 1
    assert len(status["energy_cells"]) == 3
    assert len(status["ammo_clips"]) == 1
    assert len(status["reloadable_weapons"]) == 2
    assert status["companion_screen"]["available"] is True
    assert status["companion_screen"]["needs_recharge"] is True

    laser_uid = _weapon_by_id(saved, "laser-pistol").item_uid
    slug_uid = _weapon_by_id(saved, "slug-thrower").item_uid
    chem_uid = next(i["item_uid"] for i in status["energy_cells"] if "Chemical" in i["name"])
    solar_uid = next(i["item_uid"] for i in status["energy_cells"] if "Solar" in i["name"])
    atomic_uid = next(i["item_uid"] for i in status["energy_cells"] if "Atomic" in i["name"])
    clip_uid = status["ammo_clips"][0]["item_uid"]

    # Stale expected_revision -> HTTP 409
    assert (
        client.post(
            f"/api/logistics/{char_id}/reload",
            json={
                "target_kind": "weapon",
                "weapon_uid": laser_uid,
                "source": "cell",
                "cell_uid": chem_uid,
                "expected_revision": 999,
            },
        ).status_code
        == 409
    )

    # Wrong source checks -> HTTP 400
    assert (
        client.post(
            f"/api/logistics/{char_id}/reload",
            json={"target_kind": "weapon", "weapon_uid": laser_uid, "source": "ammo"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/logistics/{char_id}/reload",
            json={"target_kind": "weapon", "weapon_uid": slug_uid, "source": "cell"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/logistics/{char_id}/reload",
            json={"target_kind": "companion_screen", "source": "ammo"},
        ).status_code
        == 400
    )

    # 1. Chemical Energy Cell reloads Laser Pistol and IS consumed
    r_chem = client.post(
        f"/api/logistics/{char_id}/reload",
        json={
            "target_kind": "weapon",
            "weapon_uid": laser_uid,
            "source": "cell",
            "cell_uid": chem_uid,
            "expected_revision": status["inventory_revision"],
        },
    )
    assert r_chem.status_code == 200
    chem_body = r_chem.json()
    assert chem_body["reloaded"] is True
    assert chem_body["reusable_cell"] is False
    assert chem_body["consumed_item"] == "Chemical Energy Cell"
    assert chem_body["shots_after"] == 10
    cur = CharacterSheet.model_validate(chem_body["character"])
    assert _weapon_by_id(cur, "laser-pistol").shots_remaining == 10
    assert _item_qty(cur, "Chemical Energy Cell") == 0

    # Already full weapon -> HTTP 400
    assert (
        client.post(
            f"/api/logistics/{char_id}/reload",
            json={
                "target_kind": "weapon",
                "weapon_uid": laser_uid,
                "source": "cell",
                "cell_uid": solar_uid,
            },
        ).status_code
        == 400
    )

    # Helper to deplete laser pistol for subsequent tests
    def _deplete_weapon(s: CharacterSheet, weapon_id: str, shots: int) -> CharacterSheet:
        ws = [
            w.model_copy(update={"shots_remaining": shots}) if w.id == weapon_id else w
            for w in s.equipped_weapons
        ]
        return store.save_character(s.model_copy(update={"equipped_weapons": ws}))

    # 2. Solar Energy Cell reloads Laser Pistol and is NOT consumed
    cur = _deplete_weapon(cur, "laser-pistol", 3)
    r_solar = client.post(
        f"/api/logistics/{char_id}/reload",
        json={
            "target_kind": "weapon",
            "weapon_uid": laser_uid,
            "source": "cell",
            "cell_uid": solar_uid,
        },
    )
    assert r_solar.status_code == 200
    assert r_solar.json()["reusable_cell"] is True
    assert r_solar.json()["consumed_item"] is None
    cur = CharacterSheet.model_validate(r_solar.json()["character"])
    assert _weapon_by_id(cur, "laser-pistol").shots_remaining == 10
    assert _item_qty(cur, "Solar Energy Cell") == 1

    # 3. Atomic Energy Cell reloads Laser Pistol and is NOT consumed
    cur = _deplete_weapon(cur, "laser-pistol", 1)
    r_atomic = client.post(
        f"/api/logistics/{char_id}/reload",
        json={
            "target_kind": "weapon",
            "weapon_uid": laser_uid,
            "source": "cell",
            "cell_uid": atomic_uid,
        },
    )
    assert r_atomic.status_code == 200
    assert r_atomic.json()["reusable_cell"] is True
    assert r_atomic.json()["consumed_item"] is None
    cur = CharacterSheet.model_validate(r_atomic.json()["character"])
    assert _weapon_by_id(cur, "laser-pistol").shots_remaining == 10
    assert _item_qty(cur, "Atomic Energy Cell") == 1

    # 4. Ammo Clip reloads Slug Thrower and IS consumed (2 -> 1)
    r_clip = client.post(
        f"/api/logistics/{char_id}/reload",
        json={
            "target_kind": "weapon",
            "weapon_uid": slug_uid,
            "source": "ammo",
            "cell_uid": clip_uid,
        },
    )
    assert r_clip.status_code == 200
    assert r_clip.json()["consumed_item"] == "Ammo Clip"
    assert r_clip.json()["shots_after"] == 75
    cur = CharacterSheet.model_validate(r_clip.json()["character"])
    assert _weapon_by_id(cur, "slug-thrower").shots_remaining == 75
    assert _item_qty(cur, "Ammo Clip") == 1

    # 5. Companion Energy Screen recharge via reusable Solar Energy Cell (NOT consumed)
    r_scr_cell = client.post(
        f"/api/logistics/{char_id}/reload",
        json={
            "target_kind": "companion_screen",
            "source": "cell",
            "cell_uid": solar_uid,
        },
    )
    assert r_scr_cell.status_code == 200
    assert r_scr_cell.json()["reusable_cell"] is True
    assert r_scr_cell.json()["shots_after"] == 12
    cur = CharacterSheet.model_validate(r_scr_cell.json()["character"])
    assert cur.companions[0]["energy_screen_hp"] == 12
    assert _item_qty(cur, "Solar Energy Cell") == 1

    # 6. Away from Haven on haven_bench -> HTTP 400
    exp_res, dep = start_expedition(
        game_data, cur, sector_name=_SECTOR_ID_TO_NAME["bramble-verge"], seed=4
    )
    dep_exp = exp_res["expedition"]
    f_hex = _find_non_origin_hex(dep_exp)
    dep_exp["current_q"] = f_hex["q"]
    dep_exp["current_r"] = f_hex["r"]
    dep = dep.model_copy(update={"expedition_state": dep_exp})
    _deplete_weapon(dep, "laser-pistol", 2)
    assert (
        client.post(
            f"/api/logistics/{char_id}/reload",
            json={"target_kind": "weapon", "weapon_uid": laser_uid, "source": "haven_bench"},
        ).status_code
        == 400
    )

    # 7. Return home + start campaign -> verify Solar Bench cost tiers (20->12->6->0, 12->5, screen free at R3/RB2)
    home = store.save_character(cur.model_copy(update={"expedition_state": None}))
    camp_start = client.post(f"/api/campaign/{char_id}/start", json={"title": "Bench Pricing", "seed": 3})
    assert camp_start.status_code == 200
    cur = CharacterSheet.model_validate(camp_start.json()["character"])
    assert home.id == char_id

    for expected_rank, expected_pow_cost in ((0, 20), (1, 12), (2, 6), (3, 0)):
        if expected_rank > 0:
            up = client.post(f"/api/campaign/{char_id}/haven-upgrade", json={"facility_id": "solar_bench"})
            assert up.status_code == 200
            cur = CharacterSheet.model_validate(up.json()["character"])
        cur = _deplete_weapon(cur, "laser-pistol", 2)
        domars_before = cur.domars
        rb = client.post(
            f"/api/logistics/{char_id}/reload",
            json={"target_kind": "weapon", "weapon_uid": laser_uid, "source": "haven_bench"},
        )
        assert rb.status_code == 200
        assert rb.json()["cost_domars"] == expected_pow_cost
        cur = CharacterSheet.model_validate(rb.json()["character"])
        assert cur.domars == domars_before - expected_pow_cost
        if expected_rank == 0:
            cur = _deplete_weapon(cur, "slug-thrower", 20)
            slug_r0 = client.post(
                f"/api/logistics/{char_id}/reload",
                json={"target_kind": "weapon", "weapon_uid": slug_uid, "source": "haven_bench"},
            )
            assert slug_r0.status_code == 200
            assert slug_r0.json()["cost_domars"] == 12
            cur = CharacterSheet.model_validate(slug_r0.json()["character"])
        elif expected_rank == 3:
            cur = _deplete_weapon(cur, "slug-thrower", 20)
            slug_r3 = client.post(
                f"/api/logistics/{char_id}/reload",
                json={"target_kind": "weapon", "weapon_uid": slug_uid, "source": "haven_bench"},
            )
            assert slug_r3.status_code == 200
            assert slug_r3.json()["cost_domars"] == 5
            cur = CharacterSheet.model_validate(slug_r3.json()["character"])

            # Screen recharge FREE at solar_bench R3
            drained_comp = dict(cur.companions[0])
            drained_comp["energy_screen_hp"] = 2
            cur = store.save_character(cur.model_copy(update={"companions": [drained_comp]}))
            scr_free = client.post(
                f"/api/logistics/{char_id}/reload",
                json={"target_kind": "companion_screen", "source": "haven_bench"},
            )
            assert scr_free.status_code == 200
            assert scr_free.json()["cost_domars"] == 0
            cur = CharacterSheet.model_validate(scr_free.json()["character"])
            assert cur.companions[0]["energy_screen_hp"] == 12

    # Separate explorer: Companion Energy Screen FREE at robot_bay R2 (solar_bench R0)
    rb_char = store.save_character(_make_explorer(game_data, name="Bay Free Check", domars=2000))
    rb_id = rb_char.id or ""
    assert client.post(f"/api/campaign/{rb_id}/start", json={"title": "RB Check", "seed": 8}).status_code == 200
    assert (
        client.get(f"/api/logistics/{rb_id}").json()["companion_screen"]["haven_cost"] == 15
    )
    assert client.post(f"/api/campaign/{rb_id}/haven-upgrade", json={"facility_id": "robot_bay"}).status_code == 200
    assert client.post(f"/api/campaign/{rb_id}/haven-upgrade", json={"facility_id": "robot_bay"}).status_code == 200
    rb_scr = client.post(
        f"/api/logistics/{rb_id}/reload",
        json={"target_kind": "companion_screen", "source": "haven_bench"},
    )
    assert rb_scr.status_code == 200
    assert rb_scr.json()["cost_domars"] == 0

    # 8. Combat /api/combat/use-inventory quick-reload (Solar reusable, Chemical & Ammo Clip consumed)
    c_char = store.save_character(
        _make_explorer(
            game_data,
            name="Combat Reloader",
            inventory=[
                InventoryItem(name="Solar Energy Cell", quantity=1, notes="Reusable solar cell"),
                InventoryItem(name="Chemical Energy Cell", quantity=1, notes="Single-use cell"),
                InventoryItem(name="Ammo Clip", quantity=1, notes="Slug clip"),
            ],
        )
    )
    c_id = c_char.id or ""
    solar_idx = next(i for i, it in enumerate(c_char.inventory) if "Solar" in it.name)
    r_c_solar = client.post(
        "/api/combat/use-inventory",
        json={"char_id": c_id, "inventory_index": solar_idx, "save_changes": True},
    )
    assert r_c_solar.status_code == 200
    cs_body = r_c_solar.json()
    assert cs_body["reloaded"] is True
    assert cs_body["reusable_cell"] is True
    assert cs_body["consumed_item"] is None
    assert cs_body["shots_after"] == 10
    c_char = CharacterSheet.model_validate(cs_body["character"])
    assert _item_qty(c_char, "Solar Energy Cell") == 1
    assert _weapon_by_id(c_char, "laser-pistol").shots_remaining == 10

    # When powered weapon is full, energy cells are hidden from usable combat inventory
    usable_now = get_usable_combat_inventory(c_char, game_data)
    assert not any("Energy Cell" in u["inventory_name"] for u in usable_now)

    # Deplete Laser Pistol again and consume Chemical Energy Cell
    c_char = _deplete_weapon(c_char, "laser-pistol", 0)
    chem_idx = next(i for i, it in enumerate(c_char.inventory) if "Chemical" in it.name)
    r_c_chem = client.post(
        "/api/combat/use-inventory",
        json={"char_id": c_id, "inventory_index": chem_idx, "save_changes": True},
    )
    assert r_c_chem.status_code == 200
    assert r_c_chem.json()["reloaded"] is True
    assert r_c_chem.json()["reusable_cell"] is False
    assert r_c_chem.json()["consumed_item"] == "Chemical Energy Cell"
    c_char = CharacterSheet.model_validate(r_c_chem.json()["character"])
    assert _item_qty(c_char, "Chemical Energy Cell") == 0

    # Reload Slug Thrower via Ammo Clip in combat
    clip_idx = next(i for i, it in enumerate(c_char.inventory) if "Ammo Clip" in it.name)
    r_c_clip = client.post(
        "/api/combat/use-inventory",
        json={"char_id": c_id, "inventory_index": clip_idx, "save_changes": True},
    )
    assert r_c_clip.status_code == 200
    assert r_c_clip.json()["reloaded"] is True
    assert r_c_clip.json()["consumed_item"] == "Ammo Clip"
    assert r_c_clip.json()["shots_after"] == 75
    c_char = CharacterSheet.model_validate(r_c_clip.json()["character"])
    assert _item_qty(c_char, "Ammo Clip") == 0


def test_companion_bond_ranks_and_combat_salvage_perks(isolated_env, game_data):
    client, store, _ = isolated_env
    saved = store.save_character(_make_explorer(game_data, current_hp=15, max_hp=48))
    char_id = saved.id or ""

    # 1. Combat aftermath awards +15 Bond XP
    aft = client.post(
        "/api/combat/aftermath",
        json={
            "char_id": char_id,
            "combat_id": "cmb-bond-1",
            "defeated_max_hps": [20],
            "roll_salvage": False,
            "save_to_character": True,
            "seed": 11,
        },
    )
    assert aft.status_code == 200
    aft_body = aft.json()
    assert aft_body["companion_bond_update"]["xp_awarded"] == 15
    assert aft_body["companion_bond_update"]["new_xp"] == 15
    cur = CharacterSheet.model_validate(aft_body["character"])
    assert cur.companions[0]["bond_xp"] == 15

    # 2. Vault delve room clear awards +10 Bond XP & increments vault_rooms_together
    exp_res, dep = start_expedition(
        game_data, cur, sector_name=_SECTOR_ID_TO_NAME["sector-7-shattered-spire"], seed=23
    )
    dep_exp = exp_res["expedition"]
    vault_hex = next(hx for hx in dep_exp["hexes"] if hx.get("poi") == "vault_objective")
    vault_hex["discovered"] = True
    vault_hex["visited"] = True
    dep_exp["current_q"] = vault_hex["q"]
    dep_exp["current_r"] = vault_hex["r"]
    dep_exp["pending_event"] = None
    dep_exp["steps_taken"] = 1
    dep = dep.model_copy(update={"expedition_state": dep_exp})
    delve_start, delving = start_vault_delve(game_data, dep, rng=random.Random(24))
    room0_choices = delve_start["delve"]["rooms"][0]["choices"]
    safe_choice = next(
        (
            str(ch["id"])
            for ch in room0_choices
            if str(ch["id"]) not in ("fight_guardian", "withdraw")
        ),
        str(room0_choices[0]["id"]),
    )
    cleared_room = False
    for attempt_seed in range(1, 50):
        act_res, after_act = perform_vault_delve_action(
            game_data, delving, safe_choice, rng=random.Random(attempt_seed)
        )
        if int(after_act.companions[0].get("bond_xp") or 0) == 25:
            assert after_act.companions[0]["vault_rooms_together"] == 1
            assert any("Bond +10 XP" in str(x) for x in (act_res.get("room_result") or {}).get("extras", [])) or (
                "Bond +10 XP" in str(act_res.get("event", {}).get("mechanics_line", ""))
            )
            cur = after_act
            cleared_room = True
            break
    assert cleared_room, "Vault delve room 0 must clear cleanly and grant +10 Bond XP"

    # 3. Expedition return awards +25 Bond XP (25 -> 50 XP, crosses Rank 2 threshold at 40 XP)
    end_res, after_ret = end_expedition(cur, rng=random.Random(30), data=game_data)
    debrief_bond = end_res["debrief"]["companion_bond_update"]
    assert debrief_bond["xp_awarded"] == 25
    assert debrief_bond["new_xp"] == 50
    assert debrief_bond["old_rank"] == 1
    assert debrief_bond["new_rank"] == 2
    assert debrief_bond["rank_up"] is True
    assert after_ret.companions[0]["expeditions_together"] == 1

    # 4. Crossing Rank 5 (300 XP) grants one-time +10 Max HP, never doubled on further XP
    r5_upd, at_r5 = award_companion_bond_xp(after_ret, 250, reason="Epic bond")
    assert r5_upd is not None
    assert r5_upd["new_xp"] == 300
    assert r5_upd["new_rank"] == 5
    assert r5_upd["bond_title"] == "Iron Soulmate"
    assert at_r5.companions[0]["bond_rank5_hp_applied"] is True
    assert at_r5.companions[0]["max_hp"] == 30  # base 20 + 10
    assert at_r5.companions[0]["current_hp"] == 30

    _, beyond_r5 = award_companion_bond_xp(at_r5, 80, reason="Extra mission")
    assert beyond_r5.companions[0]["bond_xp"] == 380
    assert beyond_r5.companions[0]["max_hp"] == 30  # NEVER doubled!

    # 5. Combat turn applies Bond Rank 3/5 To-Hit & damage bonuses + targeting-bus (+2/+2) + auto-triage (2d6)
    monsters = [{"index": 1, "name": "Badder", "hp": 40, "current_hp": 40, "ac": 10, "alive": True}]
    r3_comp = _make_companion(bond_xp=100, bond_rank=3, max_hp=20, current_hp=20)
    r3_turn = resolve_companion_robot_turn(
        game_data,
        r3_comp,
        monsters,
        explorer_name="Vera",
        explorer_hp=40,
        explorer_max_hp=48,
        rng=random.Random(1),
    )
    assert "+1 Bond" in r3_turn["mechanics_line"]

    # Find a seed that hits AC 10 so we can assert both To-Hit & Damage bonuses directly
    r5_tb_comp = _make_companion(
        bond_xp=300,
        bond_rank=5,
        installed_modules=["targeting-bus"],
        max_hp=30,
        current_hp=30,
    )
    base_comp = _make_companion(bond_xp=0, bond_rank=1, max_hp=20, current_hp=20)
    verified_hit_bonus = False
    for s in range(1, 30):
        base_turn = resolve_companion_robot_turn(
            game_data,
            base_comp,
            monsters,
            explorer_name="Vera",
            explorer_hp=40,
            explorer_max_hp=48,
            rng=random.Random(s),
        )
        buff_turn = resolve_companion_robot_turn(
            game_data,
            r5_tb_comp,
            monsters,
            explorer_name="Vera",
            explorer_hp=40,
            explorer_max_hp=48,
            rng=random.Random(s),
        )
        if base_turn["hit"] and buff_turn["hit"]:
            assert "+2 Bond" in buff_turn["mechanics_line"]
            assert "+2 Targeting Bus" in buff_turn["mechanics_line"]
            assert buff_turn["damage"] == base_turn["damage"] + 4
            verified_hit_bonus = True
            break
    assert verified_hit_bonus, "Expected matching hit seed for Bond R5 + Targeting Bus verification"

    # auto-triage unlocks 2d6 Medical Patch when explorer is below 50% HP
    triage_comp = _make_companion(installed_modules=["auto-triage"])
    triage_turn = resolve_companion_robot_turn(
        game_data,
        triage_comp,
        monsters,
        explorer_name="Vera",
        explorer_hp=10,
        explorer_max_hp=48,
        medical_patch_used=False,
        rng=random.Random(5),
    )
    assert triage_turn["action_kind"] == "medical_patch"
    assert "[Auto-Triage]" in triage_turn["mechanics_line"]
    assert "2d6=" in triage_turn["mechanics_line"]
    assert triage_turn["explorer_healed"] >= 2

    # 6. Verify Bond Rank 4 (+15%) + salvage-winch (+20%) boost scavenge Domar pouch payouts
    base_scav_char = _make_explorer(
        game_data,
        companions=[_make_companion(bond_xp=0, installed_modules=[])],
    )
    winch_bond_char = _make_explorer(
        game_data,
        companions=[_make_companion(bond_xp=180, installed_modules=["salvage-winch"])],
    )
    assert compute_companion_bond_info(winch_bond_char.companions[0])["salvage_domars_mult"] == 1.15
    s_res, s_base = start_expedition(
        game_data, base_scav_char, sector_name=_SECTOR_ID_TO_NAME["sector-7-shattered-spire"], seed=7
    )
    s_exp = s_res["expedition"]
    scav_hex = _find_non_origin_hex(s_exp)
    s_exp["current_q"] = scav_hex["q"]
    s_exp["current_r"] = scav_hex["r"]
    s_exp["pending_event"] = None
    s_base = s_base.model_copy(update={"expedition_state": s_exp})
    s_winch = winch_bond_char.model_copy(update={"expedition_state": s_exp})
    found_domar_scav = False
    for s in range(1, 40):
        b_out, _ = scavenge_current_hex(game_data, s_base, rng=random.Random(s))
        w_out, _ = scavenge_current_hex(game_data, s_winch, rng=random.Random(s))
        if b_out["event"].get("domars_found"):
            base_d = int(b_out["event"]["domars_found"])
            winch_d = int(w_out["event"]["domars_found"])
            assert winch_d == round(base_d * 1.35)
            found_domar_scav = True
            break
    assert found_domar_scav, "Expected deterministic seed yielding scavenged Domars"


def test_chassis_modules_validation_effects_and_end_campaign_survival(isolated_env, game_data):
    client, store, _ = isolated_env
    sheet = _make_explorer(
        game_data,
        domars=3000,
        inventory=[
            InventoryItem(name="Trail Rations", quantity=3, notes="Field rations"),
            InventoryItem(name="Solar Energy Cell", quantity=1, notes="Reusable solar cell"),
            InventoryItem(name="Chemical Energy Cell", quantity=1, notes="Single-use cell"),
            InventoryItem(name="Ammo Clip", quantity=2, notes="Slug clip"),
        ],
    )
    saved = store.save_character(sheet)
    char_id = saved.id or ""

    # 1. Outside campaign -> HTTP 409
    assert (
        client.post(
            f"/api/logistics/{char_id}/companion/install-module",
            json={"module_id": "duralloy-plates"},
        ).status_code
        == 409
    )

    # Start campaign
    start_resp = client.post(f"/api/campaign/{char_id}/start", json={"title": "Iron Bond", "seed": 55})
    assert start_resp.status_code == 200
    cur = CharacterSheet.model_validate(start_resp.json()["character"])

    # 2. robot_bay Rank 0 -> HTTP 400
    assert (
        client.post(
            f"/api/logistics/{char_id}/companion/install-module",
            json={"module_id": "duralloy-plates"},
        ).status_code
        == 400
    )

    # Upgrade robot_bay to R1
    up1 = client.post(f"/api/campaign/{char_id}/haven-upgrade", json={"facility_id": "robot_bay"})
    assert up1.status_code == 200
    cur = CharacterSheet.model_validate(up1.json()["character"])

    # 3. Stale campaign revision -> HTTP 409
    assert (
        client.post(
            f"/api/logistics/{char_id}/companion/install-module",
            json={"module_id": "duralloy-plates", "expected_revision": 999},
        ).status_code
        == 409
    )

    # 4. Away from Haven -> HTTP 400
    exp_res, away_char = start_expedition(
        game_data, cur, sector_name=_SECTOR_ID_TO_NAME["sector-7-shattered-spire"], seed=10
    )
    away_exp = exp_res["expedition"]
    f_hex = _find_non_origin_hex(away_exp)
    away_exp["current_q"] = f_hex["q"]
    away_exp["current_r"] = f_hex["r"]
    store.save_character(away_char.model_copy(update={"expedition_state": away_exp}))
    assert (
        client.post(
            f"/api/logistics/{char_id}/companion/install-module",
            json={"module_id": "duralloy-plates"},
        ).status_code
        == 400
    )

    # Baseline starting scout count before sensor-mast (radius 1 -> 7 hexes)
    baseline_exp, _ = start_expedition(
        game_data, cur, sector_name=_SECTOR_ID_TO_NAME["sector-7-shattered-spire"], seed=10
    )
    baseline_scouted = sum(1 for hx in baseline_exp["expedition"]["hexes"] if hx.get("scouted"))
    assert baseline_scouted == 7

    # Return home and install duralloy-plates (+8 Max HP, -1 AC)
    store.save_character(cur)
    inst1 = client.post(
        f"/api/logistics/{char_id}/companion/install-module",
        json={
            "module_id": "duralloy-plates",
            "expected_revision": int(cur.solo_campaign["campaign_revision"]),
        },
    )
    assert inst1.status_code == 200
    cur = CharacterSheet.model_validate(inst1.json()["character"])
    assert cur.companions[0]["max_hp"] == 28  # 20 + 8
    assert cur.companions[0]["current_hp"] == 28
    assert cur.companions[0]["armor_class"] == 4  # 5 - 1

    # 5. Duplicate module -> HTTP 400
    assert (
        client.post(
            f"/api/logistics/{char_id}/companion/install-module",
            json={"module_id": "duralloy-plates"},
        ).status_code
        == 400
    )

    # Upgrade robot_bay to R3 and watchtower to R3
    for fac in ("robot_bay", "robot_bay", "watchtower", "watchtower", "watchtower"):
        r = client.post(f"/api/campaign/{char_id}/haven-upgrade", json={"facility_id": fac})
        assert r.status_code == 200
        cur = CharacterSheet.model_validate(r.json()["character"])

    # Install sensor-mast (+1 recon radius, capped at 3)
    inst2 = client.post(
        f"/api/logistics/{char_id}/companion/install-module",
        json={"module_id": "sensor-mast"},
    )
    assert inst2.status_code == 200
    cur = CharacterSheet.model_validate(inst2.json()["character"])
    assert "sensor_targeting" in cur.companions[0]["features"]
    assert "Long-Range Radar" in cur.companions[0]["sensors"]
    mast_exp, _ = start_expedition(
        game_data, cur, sector_name=_SECTOR_ID_TO_NAME["sector-7-shattered-spire"], seed=10
    )
    mast_scouted = sum(1 for hx in mast_exp["expedition"]["hexes"] if hx.get("scouted"))
    assert mast_scouted > baseline_scouted
    assert mast_scouted == 37  # All hexes in radius-3 map; never exceeds cap of 3

    # Install screen-capacitor (+15 Energy Screen Max HP & feature)
    inst3 = client.post(
        f"/api/logistics/{char_id}/companion/install-module",
        json={"module_id": "screen-capacitor"},
    )
    assert inst3.status_code == 200
    cur = CharacterSheet.model_validate(inst3.json()["character"])
    assert cur.companions[0]["energy_screen_max_hp"] == 27  # 12 + 15
    assert cur.companions[0]["energy_screen_hp"] == 19  # 4 + 15
    assert "energy_screen" in cur.companions[0]["features"]

    # 6. 4th module exceeds max 3 slots -> HTTP 400
    assert (
        client.post(
            f"/api/logistics/{char_id}/companion/install-module",
            json={"module_id": "salvage-winch"},
        ).status_code
        == 400
    )

    # Also verify salvage-winch (+20% pouch Domars) directly on a fresh explorer
    winch_base = _make_explorer(game_data, name="Winch Base", companions=[_make_companion()])
    winch_on = _make_explorer(
        game_data,
        name="Winch On",
        companions=[_make_companion(installed_modules=["salvage-winch"])],
    )
    w_res, wb_dep = start_expedition(
        game_data, winch_base, sector_name=_SECTOR_ID_TO_NAME["sector-7-shattered-spire"], seed=7
    )
    w_exp = w_res["expedition"]
    wh = _find_non_origin_hex(w_exp)
    w_exp["current_q"] = wh["q"]
    w_exp["current_r"] = wh["r"]
    w_exp["pending_event"] = None
    wb_dep = wb_dep.model_copy(update={"expedition_state": w_exp})
    wo_dep = winch_on.model_copy(update={"expedition_state": w_exp})
    checked_winch = False
    for s in range(1, 40):
        b_s, _ = scavenge_current_hex(game_data, wb_dep, rng=random.Random(s))
        o_s, _ = scavenge_current_hex(game_data, wo_dep, rng=random.Random(s))
        if b_s["event"].get("domars_found"):
            assert int(o_s["event"]["domars_found"]) == round(int(b_s["event"]["domars_found"]) * 1.20)
            checked_winch = True
            break
    assert checked_winch

    # Reload Laser Pistol with Solar Energy Cell & push Bond to Rank 5 (300 XP)
    solar_uid = next(
        i["item_uid"]
        for i in client.get(f"/api/logistics/{char_id}").json()["energy_cells"]
        if "Solar" in i["name"]
    )
    rel_resp = client.post(
        f"/api/logistics/{char_id}/reload",
        json={
            "target_kind": "weapon",
            "weapon_uid": _weapon_by_id(cur, "laser-pistol").item_uid,
            "source": "cell",
            "cell_uid": solar_uid,
        },
    )
    assert rel_resp.status_code == 200
    cur = CharacterSheet.model_validate(rel_resp.json()["character"])

    _, cur = award_companion_bond_xp(cur, 310, reason="Legend of 2471")
    cur = store.save_character(cur)
    assert cur.companions[0]["max_hp"] == 38  # 20 base + 8 duralloy + 10 rank 5

    # 7. END CAMPAIGN -> verify EVERYTHING character-scoped survives 100% intact!
    end_resp = client.post(f"/api/campaign/{char_id}/end", json={})
    assert end_resp.status_code == 200
    after_end = CharacterSheet.model_validate(end_resp.json()["character"])
    assert after_end.solo_campaign is None

    comp_after = after_end.companions[0]
    assert comp_after["bond_xp"] == 310
    assert comp_after["bond_rank"] == 5
    assert comp_after["bond_title"] == "Iron Soulmate"
    assert comp_after["bond_rank5_hp_applied"] is True
    assert comp_after["max_hp"] == 38
    assert comp_after["armor_class"] == 4
    assert comp_after["energy_screen_max_hp"] == 27
    assert comp_after["installed_modules"] == [
        "duralloy-plates",
        "sensor-mast",
        "screen-capacitor",
    ]
    assert count_trail_rations(after_end) == 3
    assert _item_qty(after_end, "Solar Energy Cell") == 1
    assert _item_qty(after_end, "Chemical Energy Cell") == 1
    assert _item_qty(after_end, "Ammo Clip") == 2
    assert _weapon_by_id(after_end, "laser-pistol").shots_remaining == 10

    # Module install is locked again outside a campaign, but GET /api/logistics still reports bond & modules
    assert (
        client.post(
            f"/api/logistics/{char_id}/companion/install-module",
            json={"module_id": "auto-triage"},
        ).status_code
        == 409
    )
    post_log = client.get(f"/api/logistics/{char_id}").json()
    assert post_log["has_active_campaign"] is False
    assert post_log["companion_bond"]["bond_rank"] == 5
    assert post_log["companion_bond"]["installed_modules"] == [
        "duralloy-plates",
        "sensor-mast",
        "screen-capacitor",
    ]
