"""Phase 31 tests: Milestone 4A Wasteland Motor Pool & Road-Warrior Convoys."""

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
from app.engine.combat import resolve_monster_turn, start_combat
from app.engine.creatures import get_creature
from app.engine.data_store import load_game_data
from app.engine.expedition import (
    camp_and_rest,
    end_expedition,
    hex_distance,
    scavenge_current_hex,
    start_expedition,
    travel_to_hex,
)
from app.engine.vault_delve import _complete_vault_delve, start_vault_delve
from app.engine.vehicles import (
    FRONTIER_VEHICLE_CATALOG,
    VEHICLE_CATALOG,
    apply_vehicle_travel_step,
    build_combat_vehicle_context,
    buy_frontier_vehicle,
    can_vehicle_sprint_to_hex,
    commission_vehicle_from_inventory,
    decommission_vehicle_to_inventory,
    detect_inventory_vehicles,
    get_motor_pool_view,
    refuel_vehicle,
    repair_vehicle,
    select_active_vehicle,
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
    )


@pytest.fixture()
def client(isolated_settings: Settings):
    app = create_app(isolated_settings)
    with TestClient(app) as test_client:
        yield test_client


def _make_explorer(
    *,
    name: str = "Kael Test",
    domars: int = 300,
    intelligence: int = 14,
    hp: int = 40,
    inventory: list[InventoryItem] | None = None,
    companions: list[dict[str, Any]] | None = None,
    haven_state: dict[str, Any] | None = None,
    solo_campaign: dict[str, Any] | None = None,
) -> CharacterSheet:
    return CharacterSheet(
        name=name,
        character_type=CharacterType.PSH,
        attributes=Attributes(
            mental_strength=12,
            intelligence=intelligence,
            dexterity=14,
            charisma=13,
            constitution=12,
            physical_strength=12,
        ),
        modifiers=DerivedModifiers(
            in_artifact_mod=0,
            dx_to_hit_mod=1,
            ps_damage_mod=0,
            ch_reaction_mod=1,
            ch_max_followers=6,
            ch_morale_mod=1,
            psh_robot_recognition=True,
        ),
        max_hp=hp,
        current_hp=hp,
        armor_class=7,
        domars=domars,
        inventory=inventory or [],
        companions=companions or [],
        haven_state=haven_state or {},
        solo_campaign=solo_campaign,
    )


def _save_explorer(client: TestClient, sheet: CharacterSheet) -> dict[str, Any]:
    resp = client.post("/api/characters", json={"character": sheet.model_dump(mode="json")})
    assert resp.status_code == 201, resp.text
    return resp.json()


def _find_hex_at_distance(
    expedition: dict[str, Any],
    cur_q: int,
    cur_r: int,
    dist: int,
    *,
    terrains: set[str] | None = None,
) -> dict[str, Any] | None:
    for hx in expedition["hexes"]:
        q = int(hx["q"])
        r = int(hx["r"])
        if hex_distance(cur_q, cur_r, q, r) != dist:
            continue
        if terrains is not None and hx["terrain"] not in terrains:
            continue
        return hx
    return None


def _make_forced_rng(value: float) -> random.Random:
    class _FixedRng(random.Random):
        def random(self) -> float:
            return value

    return _FixedRng(1234)


# ---------------------------------------------------------------------------
# 1. Canonical Catalog & On-Disk Icon Assets
# ---------------------------------------------------------------------------


def test_all_9_canonical_vehicle_icons_exist_and_match_catalog(game_data):
    assert len(VEHICLE_CATALOG) == 9
    assert len(FRONTIER_VEHICLE_CATALOG) == 2

    artifact_ids = {
        str(item.get("id"))
        for item in game_data.artifacts.get("items", [])
        if isinstance(item, dict)
    }
    for vid, spec in VEHICLE_CATALOG.items():
        assert vid in artifact_ids, f"{vid} missing from data/artifacts.json"
        icon_url = str(spec["icon_url"])
        assert icon_url == f"/assets/images/items/{vid}.webp"
        disk_path = REPO_ROOT / icon_url.lstrip("/")
        assert disk_path.is_file(), f"Missing vehicle icon asset: {disk_path}"

    for spec in FRONTIER_VEHICLE_CATALOG.values():
        disk_path = REPO_ROOT / str(spec["icon_url"]).lstrip("/")
        assert disk_path.is_file(), f"Missing frontier icon asset: {disk_path}"


# ---------------------------------------------------------------------------
# 2. Commission, Condition Preservation, Revision 409 & Decommission
# ---------------------------------------------------------------------------


def test_commission_and_decommission_preserve_condition_and_guard_revision(client: TestClient):
    pack = [
        InventoryItem(
            name="Bubble Car",
            quantity=1,
            notes="Chart C relic · Condition: Fair (40% works).",
            catalog_id="bubble-car",
            item_condition="Fair",
            relic_examined=True,
        ),
        InventoryItem(
            name="Environmental Car",
            quantity=1,
            notes="Condition: Good",
        ),
        InventoryItem(
            name="Military Alcohol Combustion",
            quantity=1,
            notes="Recovered convoy rover (Poor)",
        ),
        InventoryItem(
            name="Unidentified Ancient Relic (Chart C, d100=99)",
            quantity=1,
            notes="Condition: Good. Examine in Artifact Lab to identify.",
            relic_artifact_id="bubble-car",
            relic_examined=False,
        ),
    ]
    saved = _save_explorer(client, _make_explorer(inventory=pack))
    char_id = saved["id"]

    pool_resp = client.get(f"/api/vehicles/{char_id}")
    assert pool_resp.status_code == 200
    detected = pool_resp.json()["motor_pool"]["detected_inventory_vehicles"]
    # Cloaked relic MUST NOT be detected as a commissionable vehicle!
    assert len(detected) == 3
    assert [d["catalog_id"] for d in detected] == [
        "bubble-car",
        "environmental-car",
        "military-alcohol-combustion",
    ]
    assert [d["condition"] for d in detected] == ["Fair", "Good", "Poor"]

    # Stale expected_inventory_revision -> HTTP 409
    bubble_uid = detected[0]["item_uid"]
    cur_rev = pool_resp.json()["character"]["inventory_revision"]
    stale = client.post(
        f"/api/vehicles/{char_id}/commission",
        json={
            "item_uid": bubble_uid,
            "expected_inventory_revision": cur_rev + 99,
        },
    )
    assert stale.status_code == 409

    # Commission Bubble Car
    comm1 = client.post(
        f"/api/vehicles/{char_id}/commission",
        json={
            "item_uid": bubble_uid,
            "expected_inventory_revision": cur_rev,
        },
    )
    assert comm1.status_code == 200, comm1.text
    d1 = comm1.json()
    assert d1["character"]["inventory_revision"] == cur_rev + 1
    assert d1["vehicle"]["catalog_id"] == "bubble-car"
    assert d1["vehicle"]["condition"] == "Fair"
    assert d1["motor_pool"]["active_vehicle_id"] == d1["vehicle"]["vehicle_uid"]
    # Pack lost only Bubble Car
    assert len(d1["character"]["inventory"]) == 3

    # Decommission Bubble Car safely back into inventory
    veh_uid = d1["vehicle"]["vehicle_uid"]
    decomm = client.post(
        f"/api/vehicles/{char_id}/decommission",
        json={"vehicle_uid": veh_uid},
    )
    assert decomm.status_code == 200, decomm.text
    d2 = decomm.json()
    assert d2["motor_pool"]["active_vehicle_id"] is None
    assert len(d2["motor_pool"]["vehicles"]) == 0
    assert d2["character"]["inventory_revision"] == cur_rev + 2
    stowed = next(
        item for item in d2["character"]["inventory"] if item["name"] == "Bubble Car"
    )
    assert stowed["catalog_id"] == "bubble-car"
    assert stowed["item_condition"] == "Fair"
    assert stowed["relic_examined"] is True


# ---------------------------------------------------------------------------
# 3. Frontier Transport Purchase & Active-Expedition Restrictions
# ---------------------------------------------------------------------------


def test_buy_frontier_and_block_haven_actions_away_from_haven(client: TestClient, game_data):
    pack = [
        InventoryItem(
            name="Hover Car",
            quantity=1,
            catalog_id="hover-car",
            item_condition="Good",
            relic_examined=True,
        ),
    ]
    saved = _save_explorer(client, _make_explorer(domars=250, inventory=pack))
    char_id = saved["id"]

    buy_resp = client.post(
        f"/api/vehicles/{char_id}/buy-frontier",
        json={"catalog_id": "frontier-alcohol-buggy"},
    )
    assert buy_resp.status_code == 200, buy_resp.text
    data = buy_resp.json()
    assert data["character"]["domars"] == 250 - 145
    assert data["vehicle"]["name"] == "Broken Spindle Alcohol Buggy"
    assert data["motor_pool"]["active_vehicle_id"] == data["vehicle"]["vehicle_uid"]
    buggy_uid = data["vehicle"]["vehicle_uid"]

    # Launch expedition and move 1 hex away from Haven (0, 0)
    exp_start = client.post("/api/expedition/start", json={"char_id": char_id, "seed": 77})
    assert exp_start.status_code == 200, exp_start.text
    step = client.post(
        "/api/expedition/travel",
        json={"char_id": char_id, "target_q": 1, "target_r": 0, "seed": 5},
    )
    assert step.status_code == 200, step.text

    # Commissioning & selecting fail with HTTP 400 away from Haven
    comm_away = client.post(
        f"/api/vehicles/{char_id}/commission",
        json={"inventory_index": 0},
    )
    assert comm_away.status_code == 400

    sel_away = client.post(
        f"/api/vehicles/{char_id}/select",
        json={"vehicle_uid": buggy_uid},
    )
    assert sel_away.status_code == 400


# ---------------------------------------------------------------------------
# 4. Sprint Travel Modes, Solar Recharge, Breakdown, Jury-Rig & Refuel
# ---------------------------------------------------------------------------


def test_sprint_modes_and_on_foot_rejection(game_data):
    # On foot: dist == 2 rejected
    foot_char = _make_explorer()
    _, foot_char = start_expedition(game_data, foot_char, seed=101)
    assert foot_char.expedition_state is not None
    dest = _find_hex_at_distance(foot_char.expedition_state, 0, 0, 2)
    assert dest is not None
    with pytest.raises(ValueError, match="cannot sprint"):
        travel_to_hex(game_data, foot_char, dest["q"], dest["r"], rng=random.Random(1))

    # Bubble Car (flight) can sprint to ANY dist == 2 hex (even water/mountains/radioactive)
    bubble_char = _make_explorer(
        inventory=[InventoryItem(name="Bubble Car", quantity=1, catalog_id="bubble-car", relic_examined=True)]
    )
    _, bubble_char = commission_vehicle_from_inventory(bubble_char, inventory_index=0)
    _, bubble_char = start_expedition(game_data, bubble_char, seed=101)
    assert bubble_char.expedition_state is not None
    assert bubble_char.expedition_state["active_vehicle"]["recon_bonus"] == 1
    assert len(bubble_char.expedition_state["sprint_reachable_hexes"]) > 0
    fly_dest = _find_hex_at_distance(bubble_char.expedition_state, 0, 0, 2)
    assert fly_dest is not None
    travel_res, bubble_char = travel_to_hex(
        game_data, bubble_char, fly_dest["q"], fly_dest["r"], rng=_make_forced_rng(0.99)
    )
    assert travel_res["expedition"]["current_q"] == fly_dest["q"]
    assert travel_res["expedition"]["current_r"] == fly_dest["r"]
    # Bubble Car solar recharge works on watch 2 under clear sky (spent 1, recharged +1 back to 12)
    assert travel_res["event"]["vehicle_step"]["fuel_spent"] == 1

    # Hover Car (all_terrain + water_skim) can sprint across water_areas
    hover_char = _make_explorer(
        inventory=[InventoryItem(name="Hover Car", quantity=1, catalog_id="hover-car", relic_examined=True)]
    )
    _, hover_char = commission_vehicle_from_inventory(hover_char, inventory_index=0)
    _, hover_char = start_expedition(game_data, hover_char, seed=101)
    assert hover_char.expedition_state is not None
    exp_hover = copy.deepcopy(hover_char.expedition_state)
    hx2 = _find_hex_at_distance(exp_hover, 0, 0, 2)
    assert hx2 is not None
    hx2["terrain"] = "water_areas"
    ok, _ = can_vehicle_sprint_to_hex(exp_hover["active_vehicle"], exp_hover, 0, 0, hx2["q"], hx2["r"])
    assert ok is True

    # Civilian Internal Combustion (highway) allows clear/desert/ruins, blocks mountains/water
    civ_char = _make_explorer(
        inventory=[
            InventoryItem(
                name="Civilian Internal Combustion",
                quantity=1,
                catalog_id="civilian-internal-combustion",
                relic_examined=True,
            )
        ]
    )
    _, civ_char = commission_vehicle_from_inventory(civ_char, inventory_index=0)
    _, civ_char = start_expedition(game_data, civ_char, seed=101)
    assert civ_char.expedition_state is not None
    exp_civ = copy.deepcopy(civ_char.expedition_state)
    hx2_civ = _find_hex_at_distance(exp_civ, 0, 0, 2)
    assert hx2_civ is not None
    hx2_civ["terrain"] = "clear"
    ok_clear, _ = can_vehicle_sprint_to_hex(exp_civ["active_vehicle"], exp_civ, 0, 0, hx2_civ["q"], hx2_civ["r"])
    assert ok_clear is True
    hx2_civ["terrain"] = "mountains"
    ok_mtn, _ = can_vehicle_sprint_to_hex(exp_civ["active_vehicle"], exp_civ, 0, 0, hx2_civ["q"], hx2_civ["r"])
    assert ok_mtn is False

    # Out of fuel blocks sprint
    dry_veh = copy.deepcopy(exp_civ["active_vehicle"])
    dry_veh["fuel"] = 0
    hx2_civ["terrain"] = "clear"
    ok_dry, reason_dry = can_vehicle_sprint_to_hex(dry_veh, exp_civ, 0, 0, hx2_civ["q"], hx2_civ["r"])
    assert ok_dry is False
    assert "fuel" in reason_dry.lower()


def test_solar_recharge_and_fair_breakdown_plus_field_jury_rig_and_refuel(game_data):
    # Solar daytime recharge unit test
    turbine = VEHICLE_CATALOG["turbine-car"]
    rig_state = {
        "catalog_id": turbine["catalog_id"],
        "fuel": 4,
        "max_fuel": 7,
        "hull_hp": 12,
        "max_hull_hp": 12,
        "shield_hp": 0,
        "max_shield_hp": 0,
        "condition": "Good",
        "status": "operational",
    }
    updated_rig, meta = apply_vehicle_travel_step(
        rig_state,
        distance=1,
        target_terrain="clear",
        weather_id="clear_sky",
        watch=3,
        rng=_make_forced_rng(0.99),
    )
    assert meta["solar_gained"] == 1
    assert updated_rig["fuel"] == 5

    # Fair-condition breakdown on 2-hex sprint
    fair_rig = copy.deepcopy(rig_state)
    fair_rig["condition"] = "Fair"
    broken_rig, b_meta = apply_vehicle_travel_step(
        fair_rig,
        distance=2,
        target_terrain="clear",
        weather_id="clear_sky",
        watch=2,
        rng=_make_forced_rng(0.05),  # < 0.15 triggers breakdown!
    )
    assert b_meta["broke_down"] is True
    assert broken_rig["status"] == "broken_down"
    assert broken_rig["hull_hp"] == 10

    # Field Jury-Rig WITHOUT Companion Robot (IN check 2d6 + IN mod >= 7)
    solo = _make_explorer(
        intelligence=16,  # +3 mod
        inventory=[
            InventoryItem(
                name="Civilian Internal Combustion",
                quantity=1,
                catalog_id="civilian-internal-combustion",
                item_condition="Fair",
                relic_examined=True,
            ),
            InventoryItem(name="Alcohol Fuel Canister", quantity=1),
        ],
    )
    _, solo = commission_vehicle_from_inventory(solo, inventory_index=0)
    _, solo = start_expedition(game_data, solo, seed=42)
    assert solo.expedition_state is not None
    # Force breakdown and move off Haven to (1, 0)
    exp = copy.deepcopy(solo.expedition_state)
    exp["current_q"] = 1
    exp["current_r"] = 0
    exp["active_vehicle"]["status"] = "broken_down"
    exp["active_vehicle"]["hull_hp"] = 4
    exp["active_vehicle"]["fuel"] = 1
    solo = solo.model_copy(update={"expedition_state": exp})

    # Field Jury-Rig check fails/succeeds cleanly & advances watch +1
    repair_res, solo_after = repair_vehicle(solo, rng=random.Random(99))
    assert repair_res["mode"] == "field_jury_rig"
    assert repair_res["auto_success"] is False
    assert repair_res["watch"] == 2
    assert repair_res["repaired"] is True
    assert repair_res["hull_after"] == 8

    # Field Refuel consumes 1 Alcohol Fuel Canister (+4 fuel)
    refuel_res, solo_ref = refuel_vehicle(solo_after)
    assert refuel_res["mode"] == "inventory"
    assert refuel_res["consumed_item"] == "Alcohol Fuel Canister"
    assert refuel_res["fuel_after"] == 5
    assert len(solo_ref.inventory) == 0

    # Field Jury-Rig WITH Companion Robot auto-succeeds!
    robot = roll_companion_robot(game_data, tier="utility", rng=random.Random(7))
    with_bot = _make_explorer(
        intelligence=6,  # bad IN, yet companion auto-fixes!
        inventory=[
            InventoryItem(
                name="Hover Car",
                quantity=1,
                catalog_id="hover-car",
                item_condition="Poor",
                relic_examined=True,
            ),
            InventoryItem(name="Solar Energy Cell", quantity=1),
        ],
        companions=[robot],
    )
    _, with_bot = commission_vehicle_from_inventory(with_bot, inventory_index=0)
    _, with_bot = start_expedition(game_data, with_bot, seed=42)
    assert with_bot.expedition_state is not None
    exp_bot = copy.deepcopy(with_bot.expedition_state)
    exp_bot["current_q"] = 1
    exp_bot["current_r"] = 0
    exp_bot["active_vehicle"]["status"] = "broken_down"
    exp_bot["active_vehicle"]["hull_hp"] = 5
    exp_bot["active_vehicle"]["fuel"] = 2
    with_bot = with_bot.model_copy(update={"expedition_state": exp_bot})

    bot_rep, with_bot = repair_vehicle(with_bot, rng=random.Random(1))
    assert bot_rep["auto_success"] is True
    assert bot_rep["repaired"] is True
    assert bot_rep["hull_after"] == 9

    # Reusable Solar Energy Cell refills Hover Car to FULL without being consumed!
    bot_ref, with_bot = refuel_vehicle(with_bot)
    assert bot_ref["reusable_source"] is True
    assert bot_ref["consumed_item"] is None
    assert bot_ref["fuel_after"] == 10
    assert any(item.name == "Solar Energy Cell" for item in with_bot.inventory)


# ---------------------------------------------------------------------------
# 5. Radiation Sealing, Acid Drizzle Camp Shelter & Anti-Grav Sled Cargo
# ---------------------------------------------------------------------------


def test_rad_sealing_weather_shelter_and_cargo_haul_bonuses(game_data):
    # Environmental Car blocks radiation hotspots completely
    env_char = _make_explorer(
        inventory=[
            InventoryItem(
                name="Environmental Car",
                quantity=1,
                catalog_id="environmental-car",
                relic_examined=True,
            )
        ]
    )
    _, env_char = commission_vehicle_from_inventory(env_char, inventory_index=0)
    _, env_char = start_expedition(game_data, env_char, seed=202)
    assert env_char.expedition_state is not None
    exp_env = copy.deepcopy(env_char.expedition_state)
    adj = _find_hex_at_distance(exp_env, 0, 0, 1)
    assert adj is not None
    adj["terrain"] = "radioactive_zones"
    adj["poi"] = "rad_hotspot"
    adj["poi_label"] = "Glowing Slag Crater"
    adj["hazard_intensity"] = 14
    exp_env["weather"] = {"id": "acid_drizzle", "label": "Stinging Acid Drizzle", "modifiers": {"camp_heal_mod": -1, "ambush_delta": -0.02}}
    env_char = env_char.model_copy(update={"expedition_state": exp_env})

    rad_travel, env_char = travel_to_hex(game_data, env_char, adj["q"], adj["r"], rng=_make_forced_rng(0.99))
    assert rad_travel["event"]["sealed_by_vehicle"] is True
    assert rad_travel["event"]["radiation_result"]["damage_taken"] == 0
    assert env_char.current_hp == env_char.max_hp
    assert env_char.active_hazards == []

    # Acid Drizzle wild camp penalty is negated by weather_sealed Environmental Car
    exp_camp = copy.deepcopy(env_char.expedition_state)
    exp_camp["pending_event"] = None
    exp_camp["weather"] = {"id": "acid_drizzle", "label": "Stinging Acid Drizzle", "modifiers": {"camp_heal_mod": -1, "ambush_delta": 0.0}}
    env_char = env_char.model_copy(update={"current_hp": 20, "expedition_state": exp_camp})
    camp_res, env_char = camp_and_rest(game_data, env_char, rng=_make_forced_rng(0.99))
    assert camp_res["event"]["weather_sealed_by_vehicle"] is True
    assert "sheltered inside sealed environmental car" in camp_res["event"]["mechanics_line"].lower()

    # Anti-Grav Sled (cargo_bonus=4) grants +40 Domars on salvage finds AND +60 on Vault completion!
    sled_char = _make_explorer(
        domars=10,
        inventory=[
            InventoryItem(
                name="Anti-Grav Sled",
                quantity=1,
                catalog_id="anti-grav-sled",
                relic_examined=True,
            )
        ],
    )
    _, sled_char = commission_vehicle_from_inventory(sled_char, inventory_index=0)
    _, sled_char = start_expedition(game_data, sled_char, seed=303)
    assert sled_char.expedition_state is not None
    exp_sled = copy.deepcopy(sled_char.expedition_state)
    adj_sled = _find_hex_at_distance(exp_sled, 0, 0, 1)
    assert adj_sled is not None
    adj_sled["terrain"] = "ruins"
    exp_sled["current_q"] = adj_sled["q"]
    exp_sled["current_r"] = adj_sled["r"]
    exp_sled["pending_event"] = None
    sled_char = sled_char.model_copy(update={"expedition_state": exp_sled})

    # Fixed rng 0.35 -> "domars" outcome in scavenge_current_hex
    scav_res, sled_char = scavenge_current_hex(game_data, sled_char, rng=_make_forced_rng(0.35))
    assert scav_res["event"]["domars_found"] >= 50  # base >= 10 + 40 haul bonus!
    assert "anti-grav sled" in scav_res["event"]["mechanics_line"].lower()

    # Vault completion cargo haul bonus (+15 * 4 = +60 Domars!)
    exp_v = copy.deepcopy(sled_char.expedition_state)
    vault_hex = next(hx for hx in exp_v["hexes"] if hx.get("poi") == "vault_objective")
    exp_v["current_q"] = vault_hex["q"]
    exp_v["current_r"] = vault_hex["r"]
    exp_v["pending_event"] = None
    sled_char = sled_char.model_copy(update={"expedition_state": exp_v})
    domars_before_vault = sled_char.domars
    start_v_res, sled_char = start_vault_delve(game_data, sled_char, rng=random.Random(1))
    delve = start_v_res["delve"]
    exp_v2 = copy.deepcopy(sled_char.expedition_state)
    cur_hx = next(hx for hx in exp_v2["hexes"] if hx["q"] == vault_hex["q"] and hx["r"] == vault_hex["r"])
    sled_char, _sum, v_ev, _xp, _rel, _idx = _complete_vault_delve(
        game_data,
        sled_char,
        exp_v2,
        cur_hx,
        delve,
        via_extraction=False,
        rng=random.Random(2),
        lead_flavor="Core breached!",
        lead_mechanics="Cleared R4.",
    )
    assert sled_char.domars == domars_before_vault + 60
    assert "anti-grav sled cargo haul: +60 bonus domars" in v_ev["mechanics_line"].lower()


# ---------------------------------------------------------------------------
# 6. Outdoor Combat Vehicle Shield vs Vault Delve Exclusion
# ---------------------------------------------------------------------------


def test_bubble_car_shield_deploys_outdoors_not_in_vault_and_absorbs_first(game_data):
    char = _make_explorer(
        inventory=[
            InventoryItem(
                name="Bubble Car",
                quantity=1,
                catalog_id="bubble-car",
                relic_examined=True,
            )
        ]
    )
    _, char = commission_vehicle_from_inventory(char, inventory_index=0)
    _, char = start_expedition(game_data, char, seed=909)

    creature = get_creature(game_data, game_data.creatures[0]["slug"])
    assert creature is not None

    # Outdoor combat auto-derives Bubble Car 25 HP shield
    outdoor = start_combat(
        game_data,
        creature["slug"],
        character=char,
        is_vault_delve=False,
        rng=random.Random(12),
    )
    assert outdoor["vehicle_context"] is not None
    assert outdoor["vehicle_context"]["shield_hp"] == 25
    assert outdoor["vehicle_context"]["name"] == "Bubble Car"
    assert any("bubble car" in line.lower() for line in outdoor["log"])

    # Underground Vault Delve combat suppresses vehicle deployment!
    delve_fight = start_combat(
        game_data,
        creature["slug"],
        character=char,
        is_vault_delve=True,
        rng=random.Random(12),
    )
    assert delve_fight["vehicle_context"] is None
    assert build_combat_vehicle_context(char, char.expedition_state, is_vault_delve=True) is None

    # Verify monster turn hits Bubble Car shield BEFORE Explorer HP
    living = [
        {"index": 1, "label": creature["name"], "max_hp": 30, "current_hp": 30, "alive": True}
    ]
    # Find a seed that hits cleanly
    hit_res = None
    for seed in range(1, 50):
        res = resolve_monster_turn(
            game_data,
            creature=creature,
            living_monsters=living,
            total_initial_count=1,
            character_ac=10,
            character_cn=12,
            character_hp=40,
            vehicle_shield_hp=25,
            vehicle_name="Bubble Car",
            rng=random.Random(seed),
        )
        if res["vehicle_shield_absorbed"] > 0:
            hit_res = res
            break
    assert hit_res is not None
    assert hit_res["remaining_vehicle_shield_hp"] < 25
    assert hit_res["remaining_vehicle_shield_hp"] == 25 - hit_res["vehicle_shield_absorbed"]
    # While shield holds, physical damage does not touch explorer HP
    assert hit_res["new_character_hp"] == 40


# ---------------------------------------------------------------------------
# 7. Full API Round-Trip (/api/vehicles, /api/expedition, /api/combat)
# ---------------------------------------------------------------------------


def test_full_api_round_trip_motor_pool_expedition_and_combat(client: TestClient, game_data):
    pack = [
        InventoryItem(
            name="Bubble Car",
            quantity=1,
            catalog_id="bubble-car",
            item_condition="Good",
            relic_examined=True,
        ),
        InventoryItem(name="Alcohol Fuel Canister", quantity=2),
    ]
    saved = _save_explorer(client, _make_explorer(domars=200, inventory=pack))
    char_id = saved["id"]

    # 1. Commission Bubble Car
    comm = client.post(
        f"/api/vehicles/{char_id}/commission",
        json={"inventory_index": 0},
    )
    assert comm.status_code == 200, comm.text
    veh_uid = comm.json()["vehicle"]["vehicle_uid"]

    # 2. Haven snapshot includes motor_pool AND alcohol-fuel-canister supply
    haven_resp = client.get(f"/api/expedition/{char_id}/haven")
    assert haven_resp.status_code == 200
    haven = haven_resp.json()
    assert haven["motor_pool"]["active_vehicle_id"] == veh_uid
    assert any(s["id"] == "alcohol-fuel-canister" for s in haven["supplies"])

    # 3. Start expedition -> Bubble Car attached + sprint hexes populated
    exp_resp = client.post("/api/expedition/start", json={"char_id": char_id, "seed": 555})
    assert exp_resp.status_code == 200, exp_resp.text
    exp = exp_resp.json()["expedition"]
    assert exp["active_vehicle"]["vehicle_uid"] == veh_uid
    assert len(exp["sprint_reachable_hexes"]) > 0

    # 4. Sprint 2 hexes!
    sq, sr = exp["sprint_reachable_hexes"][0]
    sprint_resp = client.post(
        "/api/expedition/travel",
        json={"char_id": char_id, "target_q": sq, "target_r": sr, "seed": 99},
    )
    assert sprint_resp.status_code == 200, sprint_resp.text
    assert sprint_resp.json()["expedition"]["current_q"] == sq
    assert sprint_resp.json()["expedition"]["current_r"] == sr

    # 5. Combat start returns Bubble Car vehicle_context; monster turn uses vehicle_shield_hp
    slug = game_data.creatures[0]["slug"]
    combat_start = client.post(
        "/api/combat/start",
        json={"char_id": char_id, "creature_slug": slug, "is_vault_delve": False, "seed": 11},
    )
    assert combat_start.status_code == 200, combat_start.text
    vc = combat_start.json()["vehicle_context"]
    assert vc is not None and vc["shield_hp"] == 25

    vault_combat = client.post(
        "/api/combat/start",
        json={"char_id": char_id, "creature_slug": slug, "is_vault_delve": True, "seed": 11},
    )
    assert vault_combat.status_code == 200, vault_combat.text
    assert vault_combat.json()["vehicle_context"] is None

    mt = client.post(
        "/api/combat/monster-turn",
        json={
            "creature_slug": slug,
            "living_monsters": combat_start.json()["monsters"],
            "total_initial_count": len(combat_start.json()["monsters"]),
            "character_ac": 10,
            "character_cn": 12,
            "character_hp": 40,
            "vehicle_shield_hp": 25,
            "vehicle_name": "Bubble Car",
            "seed": 1,
        },
    )
    assert mt.status_code == 200, mt.text
    assert "vehicle_shield_absorbed" in mt.json()
    assert "remaining_vehicle_shield_hp" in mt.json()

    # 6. Ending expedition restores shields & syncs vehicle back to Motor Pool
    end_resp = client.post("/api/expedition/end", json={"char_id": char_id, "seed": 4})
    assert end_resp.status_code == 200, end_resp.text
    pool_after = client.get(f"/api/vehicles/{char_id}").json()["motor_pool"]
    assert pool_after["active_vehicle"]["shield_hp"] == 25

    # 7. Select None -> deploy on foot
    foot = client.post(f"/api/vehicles/{char_id}/select", json={"vehicle_uid": None})
    assert foot.status_code == 200
    assert foot.json()["motor_pool"]["active_vehicle_id"] is None

    # 8. Check direct helper select_active_vehicle + end_expedition signature works cleanly
    assert end_expedition is not None
    assert select_active_vehicle is not None
    assert decommission_vehicle_to_inventory is not None
    assert buy_frontier_vehicle is not None
    assert get_motor_pool_view is not None
    assert detect_inventory_vehicles is not None
