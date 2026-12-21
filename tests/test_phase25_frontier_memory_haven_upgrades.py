"""Phase 25 tests: Haven Outpost upgrades, regional Faction Clocks, and Persistent Frontier Memory."""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.engine.artifacts import (
    estimate_artifact_domar_value,
    get_artifact_by_name_or_id,
    trade_item_on_character,
)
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
from app.engine.data_store import load_game_data
from app.engine.expedition import (
    _compute_wilderness_radiation_intensity,
    end_expedition,
    get_haven_outpost_state,
    perform_haven_action,
    resolve_expedition_choice,
    start_expedition,
)
from app.engine.solo_campaign import (
    _SECTOR_ID_TO_NAME,
    HAVEN_FACILITY_IDS,
    SECTOR_BOON_SPECS,
    advance_faction_clocks_after_expedition,
    get_faction_clocks_view,
    get_frontier_memory_view,
    get_haven_upgrade_ranks,
    perform_faction_clock_action,
    record_expedition_in_frontier_memory,
    start_solo_campaign,
    upgrade_haven_facility,
)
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
        "name": "Mara Vance",
        "character_type": CharacterType.HUMANOID,
        "origin": "Beacon Ridge",
        "attributes": attrs,
        "modifiers": mods,
        "max_hp": 48,
        "current_hp": 48,
        "armor_class": 3,
        "xp": 3500,
        "domars": 5000,
        "gold": 2,
        "stage_id": 2,
        "equipped_weapons": [
            EquippedWeapon(id="spear", name="Spear", weapon_class=3, damage_dice="1d6"),
        ],
        "equipped_armor": EquippedArmor(
            id="plastic-armor",
            name="Plastic Armor (Unpowered)",
            base_ac=3,
            is_powered=False,
        ),
        "equipped_shield": False,
        "inventory": [
            InventoryItem(name="Martian Snovi", quantity=3, notes="Appraised curiosity item"),
            InventoryItem(name="Trail Rations", quantity=2, notes="Field rations"),
        ],
        "companions": [
            {
                "id": "bot-alpha",
                "slug": "bot-alpha",
                "name": "Coglet-9",
                "status": "active",
                "current_hp": 10,
                "max_hp": 20,
                "energy_screen_hp": 2,
                "energy_screen_max_hp": 10,
            }
        ],
        "explorer_titles": ["Wasteland Scout"],
    }
    base.update(overrides)
    return CharacterSheet(**base)


def _count_discovered_pois(expedition: dict[str, Any]) -> int:
    return sum(
        1
        for hx in expedition.get("hexes", [])
        if (hx.get("scouted") or hx.get("rumored"))
        and hx.get("poi")
        and hx.get("poi") != "settlement"
    )


def _place_on_vault_and_breach(
    game_data,
    sheet: CharacterSheet,
    sector_id: str,
    *,
    seed: int = 11,
) -> tuple[dict[str, Any], CharacterSheet, int]:
    """Start an expedition, breach its Vault objective, and return to Haven cleanly."""
    start_res, working = start_expedition(
        game_data, sheet, sector_name=_SECTOR_ID_TO_NAME[sector_id], seed=seed
    )
    exp = start_res["expedition"]
    vault_hex = next(hx for hx in exp["hexes"] if hx.get("poi") == "vault_objective")
    vault_hex["discovered"] = True
    vault_hex["visited"] = True
    exp["current_q"] = vault_hex["q"]
    exp["current_r"] = vault_hex["r"]
    exp["steps_taken"] = max(1, int(exp.get("steps_taken") or 0))
    exp["pending_event"] = {
        "id": f"evt-vault-{sector_id}-{seed}",
        "event_type": "vault_objective",
        "title": "Ancient Vault Located",
        "terrain": vault_hex.get("terrain", "ruins"),
        "hex_coord": f"({vault_hex['q']}, {vault_hex['r']})",
        "resolved": False,
        "choices": [
            {"id": "breach_vault", "label": "Breach Vault", "style": "primary"},
            {"id": "dismiss", "label": "Hold Back", "style": "secondary"},
        ],
    }
    working = working.model_copy(update={"expedition_state": exp})
    breach_res, working = resolve_expedition_choice(
        game_data, working, "breach_vault", rng=random.Random(seed + 101)
    )
    xp_awarded = int(breach_res["xp_awarded"])
    end_res, working = end_expedition(working, rng=random.Random(seed + 202), data=game_data)
    return end_res, working, xp_awarded


def _set_clock_segments(
    sheet: CharacterSheet,
    clock_id: str,
    segments: int,
) -> CharacterSheet:
    """Helper to position a regional Faction Clock deterministically inside a test campaign."""
    working = sheet.model_copy(deep=True)
    assert isinstance(working.solo_campaign, dict)
    clock = working.solo_campaign["factions"]["clocks"][clock_id]
    clock["segments"] = segments
    clock["status"] = "dormant" if segments <= 0 else ("completed" if segments >= 6 else "active")
    return working


def test_haven_facilities_prosperity_tiers_and_mechanics(isolated_env, game_data):
    client, store, _ = isolated_env
    sheet = _make_explorer(game_data, domars=4000)
    saved = store.save_character(sheet)
    char_id = saved.id or ""

    # Inactive campaign returns HTTP 409
    assert (
        client.post(f"/api/campaign/{char_id}/haven-upgrade", json={"facility_id": "med_bay"}).status_code
        == 409
    )

    # Start campaign
    start_resp = client.post(f"/api/campaign/{char_id}/start", json={"title": "Bastion Build", "seed": 17})
    assert start_resp.status_code == 200
    started = CharacterSheet.model_validate(start_resp.json()["character"])
    assert started.solo_campaign["haven_prosperity"]["label"] == "Frontier Camp"
    assert started.solo_campaign["haven_prosperity"]["total_ranks"] == 0

    # Stale expected_revision -> HTTP 409
    assert (
        client.post(
            f"/api/campaign/{char_id}/haven-upgrade",
            json={"facility_id": "med_bay", "expected_revision": 99},
        ).status_code
        == 409
    )

    # Invalid facility_id -> HTTP 400
    assert (
        client.post(
            f"/api/campaign/{char_id}/haven-upgrade",
            json={"facility_id": "nonexistent_bay"},
        ).status_code
        == 400
    )

    # Pure engine non-mutation check
    before_domars = started.domars
    up_res, upgraded_copy = upgrade_haven_facility(started, "med_bay")
    assert up_res["new_rank"] == 1
    assert started.domars == before_domars
    assert get_haven_upgrade_ranks(started)["med_bay"] == 0
    assert get_haven_upgrade_ranks(upgraded_copy)["med_bay"] == 1

    # Away from Haven -> HTTP 400
    exp_start, deployed = start_expedition(
        game_data, started, sector_name=_SECTOR_ID_TO_NAME["sector-7-shattered-spire"], seed=3
    )
    deployed_exp = exp_start["expedition"]
    deployed_exp["current_q"] = 1
    deployed_exp["current_r"] = 0
    deployed = deployed.model_copy(update={"expedition_state": deployed_exp})
    store.save_character(deployed)
    assert (
        client.post(f"/api/campaign/{char_id}/haven-upgrade", json={"facility_id": "med_bay"}).status_code
        == 400
    )

    # Insufficient Domars -> HTTP 400
    poor = started.model_copy(update={"domars": 10})
    store.save_character(poor)
    assert (
        client.post(f"/api/campaign/{char_id}/haven-upgrade", json={"facility_id": "med_bay"}).status_code
        == 400
    )

    # Restore wealthy home explorer and capture baseline Rank 0 metrics
    store.save_character(started)
    r0_haven = get_haven_outpost_state(game_data, started)
    r0_supplies = {s["id"]: s for s in r0_haven["supplies"]}
    assert r0_supplies["field-antidote"]["cost_domars"] == 18
    assert r0_supplies["medi-kit"]["cost_domars"] == 35
    assert r0_haven["medical_status"]["rejuv_cost_domars"] == 50
    assert r0_haven["rumor_cost_domars"] == 15
    r0_comp_base = r0_haven["companion_repair"]["cost_domars"]
    assert r0_comp_base == 28  # missing 10 HP * 2 + missing 8 Screen
    r0_curiosity_offer = r0_haven["curiosities"][0]["offer_domars"]
    assert r0_curiosity_offer == 50

    # Baseline artifact repair cost (pick a real catalog artifact in Fair condition)
    sample_art = get_artifact_by_name_or_id(game_data, "Needler")
    assert sample_art is not None
    base_repair_cost = int(estimate_artifact_domar_value(sample_art, condition="Fair")["repair_domars"])
    assert base_repair_cost > 0

    # Baseline Sector 7 deployment for Watchtower comparison
    r0_exp_res, _ = start_expedition(
        game_data, started, sector_name=_SECTOR_ID_TO_NAME["sector-7-shattered-spire"], seed=42
    )
    r0_exp = r0_exp_res["expedition"]
    r0_discovered_count = sum(1 for hx in r0_exp["hexes"] if hx.get("scouted"))
    r0_discovered_pois = _count_discovered_pois(r0_exp)

    # Upgrade med_bay through R1 -> R2 -> R3 and verify prosperity tiers & effects
    current = started
    for target_rank in (1, 2, 3):
        resp = client.post(
            f"/api/campaign/{char_id}/haven-upgrade",
            json={
                "facility_id": "med_bay",
                "expected_revision": int(current.solo_campaign["campaign_revision"]),
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["new_rank"] == target_rank
        current = CharacterSheet.model_validate(body["character"])
        haven_now = body["haven"]
        sup_map = {s["id"]: s for s in haven_now["supplies"]}
        if target_rank == 1:
            assert current.solo_campaign["haven_prosperity"]["label"] == "Frontier Camp"
            assert sup_map["field-antidote"]["cost_domars"] == round(18 * 0.80)
            assert sup_map["medi-kit"]["cost_domars"] == round(35 * 0.80)
            assert haven_now["medical_status"]["rejuv_cost_domars"] == 40
            assert haven_now["medical_status"]["base_rejuv_cost_domars"] == 50
        elif target_rank == 2:
            assert current.solo_campaign["haven_prosperity"]["label"] == "Fortified Outpost"
            assert sup_map["field-antidote"]["cost_domars"] == round(18 * 0.70)
            assert sup_map["medi-kit"]["cost_domars"] == round(35 * 0.70)
            assert haven_now["medical_status"]["rejuv_cost_domars"] == 35
        else:
            assert sup_map["field-antidote"]["cost_domars"] == round(18 * 0.50)
            assert sup_map["medi-kit"]["cost_domars"] == round(35 * 0.65)
            assert haven_now["medical_status"]["rejuv_cost_domars"] == 25

    # Upgrading past max rank 3 returns HTTP 400
    assert (
        client.post(f"/api/campaign/{char_id}/haven-upgrade", json={"facility_id": "med_bay"}).status_code
        == 400
    )

    # Med-Bay R2+ evacuation stabilization on 0-HP return
    e_res, fallen_in_field = start_expedition(
        game_data, current, sector_name=_SECTOR_ID_TO_NAME["bramble-verge"], seed=5
    )
    f_exp = e_res["expedition"]
    f_exp["steps_taken"] = 1
    fallen_in_field = fallen_in_field.model_copy(
        update={
            "current_hp": 0,
            "active_hazards": [{"kind": "radiation", "fatal": True, "note": "radiation_fatal"}],
            "expedition_state": f_exp,
        }
    )
    evac_res, stabilized_char = end_expedition(
        fallen_in_field, rng=random.Random(55), data=game_data
    )
    assert stabilized_char.current_hp == max(1, current.max_hp // 4)
    assert evac_res["debrief"]["is_fallen"] is False
    assert any("stabilization" in msg.lower() for msg in evac_res["debrief"]["frontier_update"]["boon_rewards"])

    # Med-Bay R3 wilderness radiation intensity reduction (-1)
    base_rad_int, _ = _compute_wilderness_radiation_intensity(8, started, r0_exp)
    r3_rad_int, note = _compute_wilderness_radiation_intensity(8, current, r0_exp)
    assert r3_rad_int == base_rad_int - 1
    assert "Med-Bay Rank 3" in note

    # Upgrade solar_bench R1 -> R2 -> R3 -> curiosity (+10/+20/+30%) and artifact repair (-10/-25/-40%)
    for target_rank, cur_mult, rep_mult in ((1, 1.10, 0.90), (2, 1.20, 0.75), (3, 1.30, 0.60)):
        resp = client.post(
            f"/api/campaign/{char_id}/haven-upgrade",
            json={"facility_id": "solar_bench"},
        )
        assert resp.status_code == 200
        current = CharacterSheet.model_validate(resp.json()["character"])
        assert resp.json()["haven"]["curiosities"][0]["offer_domars"] == round(50 * cur_mult)
        assert resp.json()["haven"]["curiosities"][0]["base_offer_domars"] == 50

        art_test = current.model_copy(
            deep=True,
            update={
                "domars": 2000,
                "inventory": [
                    InventoryItem(
                        name=str(sample_art["name"]),
                        quantity=1,
                        notes="Condition: Fair (50% works)",
                        item_condition="Condition: Fair (50% works)",
                        catalog_id=str(sample_art["id"]),
                    )
                ],
            },
        )
        trade_res, _ = trade_item_on_character(
            art_test, game_data, action="repair_inventory", inventory_index=0
        )
        assert -int(trade_res["domars_delta"]) == max(1, round(base_repair_cost * rep_mult))

    # Total ranks = 6 -> Regional Beacon (Tier 2)
    assert current.solo_campaign["haven_prosperity"]["tier"] == 2
    assert current.solo_campaign["haven_prosperity"]["label"] == "Regional Beacon"

    # Upgrade robot_bay R1 -> R2 -> R3 -> companion repair (-25/-35/-50%) & R2+ free Energy Screen recharge
    for target_rank, comp_mult in ((1, 0.75), (2, 0.65), (3, 0.50)):
        resp = client.post(
            f"/api/campaign/{char_id}/haven-upgrade",
            json={"facility_id": "robot_bay"},
        )
        assert resp.status_code == 200
        current = CharacterSheet.model_validate(resp.json()["character"])
        assert resp.json()["haven"]["companion_repair"]["cost_domars"] == max(1, round(r0_comp_base * comp_mult))
        assert resp.json()["haven"]["companion_repair"]["base_cost_domars"] == r0_comp_base
        if target_rank == 2:
            rest_res, rested_char = perform_haven_action(game_data, current, "rest_heal")
            assert rest_res["companion_screen_recharged"] is True
            assert rested_char.companions[0]["energy_screen_hp"] == 10

    # Total ranks = 9 -> Bastion of 2471 (Tier 3)
    assert current.solo_campaign["haven_prosperity"]["tier"] == 3
    assert current.solo_campaign["haven_prosperity"]["label"] == "Bastion of 2471"

    # Upgrade watchtower R1 -> R2 -> R3 -> rumors (8/8/0), contract Domars (+15/+25/+35%), POI & vision radius
    for target_rank, expected_rumor, bonus_mult in ((1, 8, 1.15), (2, 8, 1.25), (3, 0, 1.35)):
        resp = client.post(
            f"/api/campaign/{char_id}/haven-upgrade",
            json={"facility_id": "watchtower"},
        )
        assert resp.status_code == 200
        current = CharacterSheet.model_validate(resp.json()["character"])
        haven_w = resp.json()["haven"]
        assert haven_w["rumor_cost_domars"] == expected_rumor
        assert haven_w["base_rumor_cost_domars"] == 15

        wt_exp_res, wt_exp_char = start_expedition(
            game_data, current, sector_name=_SECTOR_ID_TO_NAME["sector-7-shattered-spire"], seed=42
        )
        wt_haven = get_haven_outpost_state(game_data, wt_exp_char)
        first_contract = wt_haven["contracts"][0]
        assert first_contract["effective_reward_domars"] == max(
            1, round(int(first_contract["base_reward_domars"]) * bonus_mult)
        )
        if target_rank == 2:
            assert _count_discovered_pois(wt_exp_res["expedition"]) >= r0_discovered_pois + 1
        if target_rank == 3:
            assert sum(1 for hx in wt_exp_res["expedition"]["hexes"] if hx.get("scouted")) > r0_discovered_count
            domars_before_rumor = wt_exp_char.domars
            rumor_res, after_rumor = perform_haven_action(
                game_data, wt_exp_char, "hear_rumor", rng=random.Random(12)
            )
            assert rumor_res["domars_delta"] == 0
            assert after_rumor.domars == domars_before_rumor

    # Upgrade archive_hearth to R2 -> Chart B/C bonus -1 at Haven, 0 on Chart A, 0 away from Haven
    for _ in range(2):
        resp = client.post(
            f"/api/campaign/{char_id}/haven-upgrade",
            json={"facility_id": "archive_hearth"},
        )
        assert resp.status_code == 200
        current = CharacterSheet.model_validate(resp.json()["character"])

    for chart_id, expected_bonus in (("A", 0), ("B", -1), ("C", -1)):
        step_resp = client.post(
            "/api/artifacts/examine/step",
            json={
                "chart_id": chart_id,
                "current_node": "S",
                "in_score": 15,
                "char_id": char_id,
                "seed": 7,
            },
        )
        assert step_resp.status_code == 200
        assert step_resp.json()["archive_hearth_bonus"] == expected_bonus

    # Away from Haven -> archive_hearth_bonus must be 0 even on Chart B/C
    away_res, away_char = start_expedition(
        game_data, current, sector_name=_SECTOR_ID_TO_NAME["sector-7-shattered-spire"], seed=9
    )
    away_exp = away_res["expedition"]
    away_exp["current_q"] = 1
    away_exp["current_r"] = 0
    store.save_character(away_char.model_copy(update={"expedition_state": away_exp}))
    away_step = client.post(
        "/api/artifacts/examine/step",
        json={
            "chart_id": "B",
            "current_node": "S",
            "in_score": 15,
            "char_id": char_id,
            "seed": 7,
        },
    )
    assert away_step.status_code == 200
    assert away_step.json()["archive_hearth_bonus"] == 0


def test_faction_clocks_counter_ops_and_world_modifiers(isolated_env, game_data):
    client, store, _ = isolated_env
    sheet = _make_explorer(game_data, domars=2500)
    saved = store.save_character(sheet)
    char_id = saved.id or ""

    # Inactive campaign: world codex returns empty clocks; clock-action returns 409
    codex_inactive = client.get("/api/world/codex", params={"char_id": char_id}).json()
    assert codex_inactive["faction_clocks"] == []
    assert (
        client.post(
            f"/api/campaign/{char_id}/clock-action",
            json={"clock_id": "brotherhood-relay-accord", "action": "support"},
        ).status_code
        == 409
    )

    # Start campaign -> codex shows 6 clocks at 0/6
    start_resp = client.post(f"/api/campaign/{char_id}/start", json={"title": "Clockwork Frontier", "seed": 21})
    assert start_resp.status_code == 200
    current = CharacterSheet.model_validate(start_resp.json()["character"])
    codex_active = client.get("/api/world/codex", params={"char_id": char_id}).json()
    assert len(codex_active["faction_clocks"]) == 6

    # Archive Hearth Rank 0 -> clock op fails HTTP 400
    assert (
        client.post(
            f"/api/campaign/{char_id}/clock-action",
            json={"clock_id": "brotherhood-relay-accord", "action": "support"},
        ).status_code
        == 400
    )

    # Upgrade Archive Hearth to R1
    up1 = client.post(f"/api/campaign/{char_id}/haven-upgrade", json={"facility_id": "archive_hearth"})
    assert up1.status_code == 200
    current = CharacterSheet.model_validate(up1.json()["character"])

    # Stale expected_revision -> HTTP 409
    assert (
        client.post(
            f"/api/campaign/{char_id}/clock-action",
            json={"clock_id": "brotherhood-relay-accord", "action": "support", "expected_revision": 99},
        ).status_code
        == 409
    )

    # Disrupting 0/6 -> HTTP 400
    assert (
        client.post(
            f"/api/campaign/{char_id}/clock-action",
            json={"clock_id": "brotherhood-relay-accord", "action": "disrupt"},
        ).status_code
        == 400
    )

    # Away from Haven -> HTTP 400
    away_res, away_char = start_expedition(
        game_data, current, sector_name=_SECTOR_ID_TO_NAME["sector-7-shattered-spire"], seed=4
    )
    away_exp = away_res["expedition"]
    away_exp["current_q"] = 1
    away_exp["current_r"] = 0
    store.save_character(away_char.model_copy(update={"expedition_state": away_exp}))
    assert (
        client.post(
            f"/api/campaign/{char_id}/clock-action",
            json={"clock_id": "brotherhood-relay-accord", "action": "support"},
        ).status_code
        == 400
    )

    # Insufficient Domars -> HTTP 400
    store.save_character(current.model_copy(update={"domars": 5}))
    assert (
        client.post(
            f"/api/campaign/{char_id}/clock-action",
            json={"clock_id": "brotherhood-relay-accord", "action": "support"},
        ).status_code
        == 400
    )

    # Restore home explorer -> R1 Support (+1 seg, +8 rep, 45D) & Disrupt (-1 seg, -5 rep, 55D)
    store.save_character(current)
    sup_resp = client.post(
        f"/api/campaign/{char_id}/clock-action",
        json={"clock_id": "brotherhood-relay-accord", "action": "support"},
    )
    assert sup_resp.status_code == 200
    sup_body = sup_resp.json()
    assert sup_body["new_segments"] == 1
    assert sup_body["reputation_delta"] == 8
    assert sup_body["cost_domars"] == 45
    assert sup_body["character"]["faction_reputation"]["brotherhood-of-thought"] == 8

    dis_resp = client.post(
        f"/api/campaign/{char_id}/clock-action",
        json={"clock_id": "brotherhood-relay-accord", "action": "disrupt"},
    )
    assert dis_resp.status_code == 200
    dis_body = dis_resp.json()
    assert dis_body["new_segments"] == 0
    assert dis_body["reputation_delta"] == -5
    assert dis_body["cost_domars"] == 55
    assert dis_body["character"]["faction_reputation"]["brotherhood-of-thought"] == 3
    current = CharacterSheet.model_validate(dis_body["character"])

    # Upgrade Archive Hearth to R3 -> +-2 segments per op (30D disrupt / 25D support)
    for _ in range(2):
        up = client.post(f"/api/campaign/{char_id}/haven-upgrade", json={"facility_id": "archive_hearth"})
        assert up.status_code == 200
        current = CharacterSheet.model_validate(up.json()["character"])

    r3_sup = client.post(
        f"/api/campaign/{char_id}/clock-action",
        json={"clock_id": "brotherhood-relay-accord", "action": "support"},
    )
    assert r3_sup.status_code == 200
    assert r3_sup.json()["new_segments"] == 2
    assert r3_sup.json()["cost_domars"] == 25
    r3_dis = client.post(
        f"/api/campaign/{char_id}/clock-action",
        json={"clock_id": "brotherhood-relay-accord", "action": "disrupt"},
    )
    assert r3_dis.status_code == 200
    assert r3_dis.json()["new_segments"] == 0
    assert r3_dis.json()["cost_domars"] == 30
    current = CharacterSheet.model_validate(r3_dis.json()["character"])

    # Supporting a 6/6 completed clock -> HTTP 400
    completed_bh = _set_clock_segments(current, "brotherhood-relay-accord", 6)
    store.save_character(completed_bh)
    assert (
        client.post(
            f"/api/campaign/{char_id}/clock-action",
            json={"clock_id": "brotherhood-relay-accord", "action": "support"},
        ).status_code
        == 400
    )

    # Verify all 4 numeric completed-clock world modifiers
    all_four = completed_bh
    all_four = _set_clock_segments(all_four, "iron-society-blockade", 6)
    all_four = _set_clock_segments(all_four, "archivist-relic-monopoly", 6)
    all_four = _set_clock_segments(all_four, "restorationist-archive-dig", 6)

    mod_haven = get_haven_outpost_state(game_data, all_four)
    mod_supplies = {s["id"]: s for s in mod_haven["supplies"]}
    assert mod_supplies["medi-kit"]["cost_domars"] == round(35 * 1.20)
    assert mod_supplies["field-antidote"]["cost_domars"] == round(18 * 1.20)
    assert mod_haven["curiosities"][0]["offer_domars"] == round(50 * 0.85)

    _, contract_char = start_expedition(
        game_data, all_four, sector_name=_SECTOR_ID_TO_NAME["sector-7-shattered-spire"], seed=12
    )
    c_haven = get_haven_outpost_state(game_data, contract_char)
    c0 = c_haven["contracts"][0]
    assert c0["effective_reward_domars"] == max(1, round(int(c0["base_reward_domars"]) * 1.10))

    needler = get_artifact_by_name_or_id(game_data, "Needler")
    assert needler is not None
    base_buy = int(estimate_artifact_domar_value(needler, condition="Good")["buy_domars"])
    buy_res, _ = trade_item_on_character(
        all_four.model_copy(update={"domars": base_buy * 3}),
        game_data,
        action="buy_artifact",
        item_name="Needler",
    )
    assert -int(buy_res["domars_delta"]) == max(1, round(base_buy * 1.15))

    # Deterministic post-expedition ticking (1-2 clocks) + manned Vault setback (-1 instead of advance)
    fresh_base = _make_explorer(game_data)
    _, fresh_camp = start_solo_campaign(fresh_base, title="Tick Test", rng=random.Random(1))
    changes, ticked = advance_faction_clocks_after_expedition(
        fresh_camp,
        sector_id="rustbelt-deadlands",
        objective_completed=False,
    )
    assert 1 <= len(changes) <= 2
    assert all(ch["action"] == "advance" and ch["delta"] == 1 for ch in changes)

    manned_base = _set_clock_segments(fresh_camp, "iron-society-blockade", 3)
    manned_base = _set_clock_segments(manned_base, "voice-machine-awakening", 2)
    manned_changes, after_manned = advance_faction_clocks_after_expedition(
        manned_base,
        sector_id="rustbelt-deadlands",
        objective_completed=True,
        vault_faction_id="the-iron-society",
    )
    iron_change = next(ch for ch in manned_changes if ch["clock_id"] == "iron-society-blockade")
    assert iron_change["action"] == "setback"
    assert iron_change["delta"] == -1
    assert iron_change["new_segments"] == 2
    clocks_after = {c["id"]: c for c in get_faction_clocks_view(after_manned)}
    assert clocks_after["iron-society-blockade"]["segments"] == 2

    # Ensure world_events list is capped at 25
    cur_ev = after_manned
    for i in range(30):
        _, cur_ev = perform_faction_clock_action(
            _set_clock_segments(
                cur_ev.model_copy(
                    deep=True,
                    update={
                        "domars": 5000,
                        "solo_campaign": {
                            **cur_ev.solo_campaign,
                            "haven_upgrades": {**cur_ev.solo_campaign["haven_upgrades"], "archive_hearth": 1},
                        },
                    },
                ),
                "brotherhood-relay-accord",
                i % 2,
            ),
            "brotherhood-relay-accord",
            "support" if (i % 2 == 0) else "disrupt",
        )
    assert len(get_frontier_memory_view(cur_ev)["world_events"]) <= 25


def test_frontier_memory_returning_deployments_and_all_8_sector_boons(isolated_env, game_data):
    client, store, _ = isolated_env
    base = store.save_character(_make_explorer(game_data, domars=1000))
    _, started = start_solo_campaign(base, title="Atlas Memory", rng=random.Random(99))

    # Baseline Sector 7 deployment & Deadzone radiation
    base_s7_res, _ = start_expedition(
        game_data, started, sector_name=_SECTOR_ID_TO_NAME["sector-7-shattered-spire"], seed=77
    )
    base_s7_pois = _count_discovered_pois(base_s7_res["expedition"])
    base_dead_res, _ = start_expedition(
        game_data, started, sector_name=_SECTOR_ID_TO_NAME["starport-omega-deadzone"], seed=13
    )
    base_dead_rad, _ = _compute_wilderness_radiation_intensity(8, started, base_dead_res["expedition"])
    base_comp_cost = get_haven_outpost_state(game_data, started)["companion_repair"]["cost_domars"]

    # 1. Clear Sector 7 Vault -> populates frontier_memory, debrief.frontier_update, and world codex
    s7_end, after_s7, s7_vault_xp = _place_on_vault_and_breach(
        game_data, started, "sector-7-shattered-spire", seed=77
    )
    assert s7_vault_xp == 500  # Baseline before Starport Omega boon
    s7_update = s7_end["debrief"]["frontier_update"]
    assert s7_update["boon_unlocked_now"] is True
    s7_mem = after_s7.solo_campaign["frontier_memory"]["sectors"]["sector-7-shattered-spire"]
    assert s7_mem["times_deployed"] == 1
    assert s7_mem["vault_cleared"] is True
    assert s7_mem["boon_unlocked"] is True
    assert s7_mem["sector_boon"]["id"] == "orbital-relay-telemetry"
    assert isinstance(s7_mem["remembered_landmarks"], list) and len(s7_mem["remembered_landmarks"]) >= 1

    store.save_character(after_s7)
    codex = client.get("/api/world/codex", params={"char_id": after_s7.id}).json()
    s7_codex = next(sec for sec in codex["sectors"] if sec["id"] == "sector-7-shattered-spire")
    assert s7_codex["memory"]["vault_cleared"] is True
    assert s7_codex["memory"]["sector_boon"]["name"] == "Orbital Relay Telemetry"

    # 2. Re-deploying to remembered Sector 7 attaches frontier_memory_snapshot & reveals extra POIs
    redeploy_res, _ = start_expedition(
        game_data, after_s7, sector_name=_SECTOR_ID_TO_NAME["sector-7-shattered-spire"], seed=77
    )
    re_exp = redeploy_res["expedition"]
    assert re_exp["frontier_memory_snapshot"] is not None
    assert re_exp["frontier_memory_snapshot"]["times_deployed"] == 1
    assert _count_discovered_pois(re_exp) >= base_s7_pois + 2  # +1 Orbital Relay +1 returning deploy

    # 3. Verify concrete boons across ALL remaining 7 sectors using clean single-boon sheets
    def _unlock_single_sector(sector_id: str) -> CharacterSheet:
        exp_res, ch = start_expedition(
            game_data, started, sector_name=_SECTOR_ID_TO_NAME[sector_id], seed=19
        )
        _, unlocked = record_expedition_in_frontier_memory(
            ch, exp_res["expedition"], objective_completed=True, outcome="vault_breached"
        )
        return unlocked.model_copy(update={"expedition_state": None})

    # Mech-Land Fringe 44 -> +1 Trail Rations on return
    ml_char = _unlock_single_sector("mech-land-fringe-44")
    rations_before = next(i.quantity for i in ml_char.inventory if i.name == "Trail Rations")
    ml_start, ml_dep = start_expedition(
        game_data, ml_char, sector_name=_SECTOR_ID_TO_NAME["bramble-verge"], seed=20
    )
    ml_exp = ml_start["expedition"]
    ml_exp["steps_taken"] = 1
    ml_end, ml_after = end_expedition(
        ml_dep.model_copy(update={"expedition_state": ml_exp}),
        rng=random.Random(21),
        data=game_data,
    )
    rations_after = next(i.quantity for i in ml_after.inventory if i.name == "Trail Rations")
    assert rations_after == rations_before + 1
    assert any("Trail Rations" in msg for msg in ml_end["debrief"]["frontier_update"]["boon_rewards"])

    # Old Metro Floodplain -> +15 salvage Domars on return
    om_char = _unlock_single_sector("old-metro-floodplain")
    domars_before = om_char.domars
    om_start, om_dep = start_expedition(
        game_data, om_char, sector_name=_SECTOR_ID_TO_NAME["bramble-verge"], seed=22
    )
    om_exp = om_start["expedition"]
    om_exp["steps_taken"] = 1
    om_end, om_after = end_expedition(
        om_dep.model_copy(update={"expedition_state": om_exp}),
        rng=random.Random(23),
        data=game_data,
    )
    assert om_after.domars == domars_before + 15
    assert any("15" in msg for msg in om_end["debrief"]["frontier_update"]["boon_rewards"])

    # Bramble Verge -> discounts Field Antidote & Medi-Kit by -15%
    bv_char = _unlock_single_sector("bramble-verge")
    bv_sup = {s["id"]: s for s in get_haven_outpost_state(game_data, bv_char)["supplies"]}
    assert bv_sup["field-antidote"]["cost_domars"] == round(18 * 0.85)
    assert bv_sup["medi-kit"]["cost_domars"] == round(35 * 0.85)

    # Rustbelt Deadlands -> discounts companion repair by -15%
    rb_char = _unlock_single_sector("rustbelt-deadlands")
    rb_comp_cost = get_haven_outpost_state(game_data, rb_char)["companion_repair"]["cost_domars"]
    assert rb_comp_cost == max(1, round(base_comp_cost * 0.85))

    # Cinder Ridge Sector -> discounts Rejuv by -10D (50 -> 40)
    cr_char = _unlock_single_sector("cinder-ridge-sector")
    assert get_haven_outpost_state(game_data, cr_char)["medical_status"]["rejuv_cost_domars"] == 40

    # Glass Crater Basin -> reduces Deadzone radiation intensity by -1
    gc_char = _unlock_single_sector("glass-crater-basin")
    gc_dead_rad, gc_note = _compute_wilderness_radiation_intensity(8, gc_char, base_dead_res["expedition"])
    assert gc_dead_rad == base_dead_rad - 1
    assert "Trinitite Isotope Charts" in gc_note

    # Starport Omega Deadzone -> grants +10% Vault XP (500 -> 550)
    so_char = _unlock_single_sector("starport-omega-deadzone")
    _, _, boosted_vault_xp = _place_on_vault_and_breach(
        game_data, so_char, "bramble-verge", seed=31
    )
    assert boosted_vault_xp == round(500 * 1.10)

    # Ensure all 8 canonical sectors exist in SECTOR_BOON_SPECS
    assert len(SECTOR_BOON_SPECS) == 8


def test_end_campaign_wipes_upgrades_clocks_and_frontier_memory(isolated_env, game_data):
    client, store, _ = isolated_env
    sheet = _make_explorer(game_data, domars=1500, xp=4200)
    saved = store.save_character(sheet)
    char_id = saved.id or ""

    start_resp = client.post(f"/api/campaign/{char_id}/start", json={"title": "Wipe Check", "seed": 50})
    assert start_resp.status_code == 200

    # Upgrade Archive Hearth + Watchtower, run a clock op, clear Sector 7 Vault
    assert client.post(f"/api/campaign/{char_id}/haven-upgrade", json={"facility_id": "archive_hearth"}).status_code == 200
    assert client.post(f"/api/campaign/{char_id}/haven-upgrade", json={"facility_id": "watchtower"}).status_code == 200
    assert (
        client.post(
            f"/api/campaign/{char_id}/clock-action",
            json={"clock_id": "brotherhood-relay-accord", "action": "support"},
        ).status_code
        == 200
    )
    loaded = store.get_character(char_id)
    assert loaded is not None
    _, after_s7, s7_xp = _place_on_vault_and_breach(
        game_data, loaded, "sector-7-shattered-spire", seed=88
    )
    store.save_character(after_s7)
    pre_end_domars = after_s7.domars
    pre_end_xp = after_s7.xp
    assert pre_end_xp >= 4200 + s7_xp
    pre_end_inv_count = len(after_s7.inventory)

    # End Campaign
    end_resp = client.post(
        f"/api/campaign/{char_id}/end",
        json={"expected_revision": int(after_s7.solo_campaign["campaign_revision"])},
    )
    assert end_resp.status_code == 200
    after_end = CharacterSheet.model_validate(end_resp.json()["character"])

    # Upgrades, clocks, and frontier memory completely wiped
    assert after_end.solo_campaign is None
    assert get_haven_upgrade_ranks(after_end) == {fid: 0 for fid in HAVEN_FACILITY_IDS}
    assert get_faction_clocks_view(after_end) == []
    assert get_frontier_memory_view(after_end) == {"sectors": {}, "active_boons": [], "world_events": []}
    assert after_end.faction_reputation == {}

    # World codex is cleanly campaign-free
    codex = client.get("/api/world/codex", params={"char_id": char_id}).json()
    assert codex["has_active_campaign"] is False
    assert codex["faction_clocks"] == []
    assert codex["world_events"] == []
    assert codex["frontier_memory"] == {"sectors": {}, "active_boons": [], "world_events": []}
    assert all(sec["memory"] is None for sec in codex["sectors"])

    # Explorer permanent state preserved
    assert after_end.domars == pre_end_domars
    assert after_end.xp == pre_end_xp
    assert after_end.max_hp == 48
    assert len(after_end.inventory) == pre_end_inv_count
    assert after_end.companions[0]["name"] == "Coglet-9"
    assert after_end.attributes.intelligence == 15
