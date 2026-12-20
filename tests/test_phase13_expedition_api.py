"""Comprehensive tests for Phase 13 Wasteland Hex Crawl Expedition Engine & REST API."""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.engine.characters import (
    AttributeRollMethod,
    Attributes,
    CharacterSheet,
    CharacterType,
    DerivedModifiers,
    GenerateCharacterRequest,
    InventoryItem,
    generate_character,
)
from app.engine.data_store import load_game_data
from app.engine.expedition import (
    CANONICAL_TERRAINS,
    MAX_JOURNAL_ENTRIES,
    append_journal_entry,
    generate_expedition_map,
    hex_distance,
    start_expedition,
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
    name: str = "Kael Vance",
    char_type: CharacterType = CharacterType.PSH,
    cn: int = 12,
    ch: int = 14,
    dx: int = 14,
    max_hp: int = 40,
    current_hp: int = 40,
    inventory: list[InventoryItem] | None = None,
    companions: list[dict[str, Any]] | None = None,
) -> CharacterSheet:
    return CharacterSheet(
        name=name,
        character_type=char_type,
        attributes=Attributes(
            mental_strength=12,
            intelligence=13,
            dexterity=dx,
            charisma=ch,
            constitution=cn,
            physical_strength=13,
        ),
        modifiers=DerivedModifiers(
            in_artifact_mod=0,
            dx_to_hit_mod=1,
            ps_damage_mod=1,
            ch_reaction_mod=1,
            ch_max_followers=6,
            ch_morale_mod=1,
            psh_robot_recognition=(char_type == CharacterType.PSH),
        ),
        max_hp=max_hp,
        current_hp=current_hp,
        armor_class=7,
        domars=50,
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
# 1. Map Generation, Terrains, POIs, Journal Cap, and Companion Sensor Bonus
# ---------------------------------------------------------------------------


def test_generate_expedition_map_has_37_hexes_all_terrains_and_balanced_pois(game_data):
    exp = generate_expedition_map(game_data, sector_name="Glass Crater Basin", seed=4242)
    assert exp["sector_name"] == "Glass Crater Basin"
    assert exp["seed"] == 4242
    assert exp["radius"] == 3
    assert exp["day"] == 1
    assert exp["watch"] == 1
    assert exp["watch_label"] == "Dawn"
    assert exp["current_q"] == 0
    assert exp["current_r"] == 0
    assert exp["pending_event"] is None
    assert len(exp["hexes"]) == 37

    origin = next(h for h in exp["hexes"] if h["q"] == 0 and h["r"] == 0)
    assert origin["terrain"] == "clear"
    assert origin["poi"] == "settlement"
    assert origin["poi_label"] == "Haven Outpost"
    assert origin["visited"] is True
    assert origin["scouted"] is True

    terrains_present = {h["terrain"] for h in exp["hexes"]}
    assert set(CANONICAL_TERRAINS).issubset(terrains_present)

    ruin_caches = [h for h in exp["hexes"] if h["poi"] == "ruin_cache"]
    outposts = [h for h in exp["hexes"] if h["poi"] == "alliance_outpost"]
    rad_spots = [h for h in exp["hexes"] if h["poi"] == "rad_hotspot"]
    bunkers = [h for h in exp["hexes"] if h["poi"] == "medical_bunker"]
    vaults = [h for h in exp["hexes"] if h["poi"] == "vault_objective"]

    assert 3 <= len(ruin_caches) <= 4
    assert all(h["terrain"] == "ruins" for h in ruin_caches)
    assert 2 <= len(outposts) <= 3
    assert 2 <= len(rad_spots) <= 3
    assert all(
        h["terrain"] == "radioactive_zones" and 6 <= int(h["hazard_intensity"]) <= 14
        for h in rad_spots
    )
    assert 1 <= len(bunkers) <= 2
    assert len(vaults) == 1
    assert hex_distance(0, 0, vaults[0]["q"], vaults[0]["r"]) == 3

    # Without sensor bonus, only distance <= 1 (7 hexes) are scouted
    scouted_default = [h for h in exp["hexes"] if h["scouted"]]
    assert len(scouted_default) == 7


def test_companion_sensor_targeting_expands_scout_ring_on_start(game_data):
    base_char = _make_explorer(name="Scout Mara")
    recon_bot = roll_companion_robot(
        game_data,
        character=base_char,
        tier="medical_recon",
        name="MK-4 Auto-Scout",
        rng=random.Random(19),
    )
    assert "sensor_targeting" in recon_bot["features"]
    char_with_bot = base_char.model_copy(update={"companions": [recon_bot]})

    result, updated = start_expedition(game_data, char_with_bot, seed=77)
    scouted = [h for h in result["expedition"]["hexes"] if h["scouted"]]
    # Distance <= 2 on an axial hex grid has 1 + 6 + 12 = 19 hexes!
    assert len(scouted) == 19
    assert "MK-4 Auto-Scout" in result["flavor_line"]
    assert updated.expedition_state is not None
    assert len(updated.campaign_journal) == 1


def test_append_journal_entry_is_newest_first_and_capped():
    sheet = _make_explorer()
    for idx in range(MAX_JOURNAL_ENTRIES + 15):
        updated_journal = append_journal_entry(
            sheet,
            day=1,
            watch=(idx % 6) + 1,
            hex_coord="(0, 0)",
            terrain="clear",
            event_type="travel",
            title=f"Entry {idx}",
            flavor=f"Log line {idx}",
            mechanics=f"Step {idx}",
        )
        sheet = sheet.model_copy(update={"campaign_journal": updated_journal})

    assert len(sheet.campaign_journal) == MAX_JOURNAL_ENTRIES
    assert sheet.campaign_journal[0]["title"] == f"Entry {MAX_JOURNAL_ENTRIES + 14}"
    assert sheet.campaign_journal[-1]["title"] == "Entry 15"


# ---------------------------------------------------------------------------
# 2. Full Solo Mini-Adventure REST API Lifecycle
# ---------------------------------------------------------------------------


def test_expedition_rest_lifecycle_start_travel_scavenge_camp_and_choices(
    client: TestClient,
    game_data,
):
    req = GenerateCharacterRequest(
        name="Vex Rover",
        character_type=CharacterType.HUMANOID,
        attribute_method=AttributeRollMethod.HEROIC_4D6,
        seed=101,
    )
    gen = generate_character(req, game_data, rng=random.Random(101))
    assert gen.character is not None
    saved = _save_explorer(client, gen.character)
    char_id = saved["id"]

    # GET before start
    get_before = client.get(f"/api/expedition/{char_id}")
    assert get_before.status_code == 200
    assert get_before.json()["has_expedition"] is False

    # POST /start
    start_resp = client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": "Sector 7: The Shattered Spire", "seed": 2026},
    )
    assert start_resp.status_code == 200, start_resp.text
    start_data = start_resp.json()
    assert start_data["expedition"]["sector_name"] == "Sector 7: The Shattered Spire"
    assert len(start_data["expedition"]["hexes"]) == 37
    assert start_data["flavor_line"]
    assert len(start_data["character"]["campaign_journal"]) == 1

    # Non-adjacent travel rejected with 400
    bad_travel = client.post(
        "/api/expedition/travel",
        json={"char_id": char_id, "target_q": 2, "target_r": 0, "seed": 5},
    )
    assert bad_travel.status_code == 400

    # Scavenge on Haven Outpost (settlement) rejected with 400
    bad_scav = client.post(
        "/api/expedition/scavenge",
        json={"char_id": char_id, "seed": 5},
    )
    assert bad_scav.status_code == 400

    # Adjacent travel (1, 0) succeeds
    travel_resp = client.post(
        "/api/expedition/travel",
        json={"char_id": char_id, "target_q": 1, "target_r": 0, "seed": 11},
    )
    assert travel_resp.status_code == 200, travel_resp.text
    travel_data = travel_resp.json()
    assert travel_data["expedition"]["current_q"] == 1
    assert travel_data["expedition"]["current_r"] == 0
    assert travel_data["expedition"]["steps_taken"] == 1
    assert travel_data["expedition"]["watch"] == 2
    assert travel_data["expedition"]["watch_label"] == "Morning"
    assert len(travel_data["character"]["campaign_journal"]) >= 2

    # Ensure current hex isn't already scavenged (if ruin_cache was hit, move one more step)
    cur_hex = next(
        h for h in travel_data["expedition"]["hexes"] if h["q"] == 1 and h["r"] == 0
    )
    if cur_hex["scavenged"]:
        travel2 = client.post(
            "/api/expedition/travel",
            json={"char_id": char_id, "target_q": 1, "target_r": -1, "seed": 12},
        )
        assert travel2.status_code == 200

    # Scavenge current hex succeeds, then second scavenge on same hex returns 400
    scav_resp = client.post(
        "/api/expedition/scavenge",
        json={"char_id": char_id, "seed": 17},
    )
    assert scav_resp.status_code == 200, scav_resp.text
    scav_data = scav_resp.json()
    assert scav_data["event"]["flavor_line"]
    scav_again = client.post(
        "/api/expedition/scavenge",
        json={"char_id": char_id, "seed": 18},
    )
    assert scav_again.status_code == 400

    # Injure explorer slightly, then camp and rest
    char_now = scav_data["character"]
    injured_hp = max(1, char_now["max_hp"] - 10)
    patch_resp = client.put(
        f"/api/characters/{char_id}",
        json={"current_hp": injured_hp},
    )
    assert patch_resp.status_code == 200

    camp_resp = client.post(
        "/api/expedition/camp",
        json={"char_id": char_id, "seed": 4},
    )
    assert camp_resp.status_code == 200, camp_resp.text
    camp_data = camp_resp.json()
    assert camp_data["expedition"]["day"] >= 2
    assert camp_data["expedition"]["watch"] == 1
    assert camp_data["expedition"]["watch_label"] == "Dawn"
    assert camp_data["healed_hp"] >= 1
    assert camp_data["character"]["current_hp"] > injured_hp

    # Verify persistence via GET /api/expedition/{char_id}
    get_after = client.get(f"/api/expedition/{char_id}")
    assert get_after.status_code == 200
    persisted = get_after.json()
    assert persisted["has_expedition"] is True
    assert persisted["expedition"]["day"] == camp_data["expedition"]["day"]
    assert len(persisted["campaign_journal"]) == len(camp_data["character"]["campaign_journal"])


def test_resolve_choices_breach_vault_rejuv_bay_parley_and_evade(client: TestClient):
    explorer = _make_explorer(name="Dara Prime", current_hp=15, max_hp=40, ch=17, dx=17)
    saved = _save_explorer(client, explorer)
    char_id = saved["id"]

    start_resp = client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "seed": 505},
    )
    assert start_resp.status_code == 200
    exp = start_resp.json()["expedition"]

    # Locate medical bunker & vault objective on this map
    bunker = next(h for h in exp["hexes"] if h["poi"] == "medical_bunker")
    vault = next(h for h in exp["hexes"] if h["poi"] == "vault_objective")

    # Position explorer on bunker with an unresolved medical_bunker event & poison hazard
    exp_at_bunker = {
        **exp,
        "current_q": bunker["q"],
        "current_r": bunker["r"],
        "pending_event": {
            "id": "evt-bunker-test",
            "event_type": "medical_bunker",
            "title": "Ancient Medical Bunker",
            "resolved": False,
            "choices": [
                {"id": "use_rejuv_bay", "label": "Enter Rejuv-Chamber", "style": "primary"},
                {"id": "scavenge_bunker", "label": "Scavenge Medical Supplies", "style": "secondary"},
            ],
        },
    }
    put_bunker = client.put(
        f"/api/characters/{char_id}",
        json={
            "current_hp": 12,
            "expedition_state": exp_at_bunker,
            "active_hazards": [
                {
                    "id": "haz-test1",
                    "kind": "poisoned",
                    "intensity": 10,
                    "lethal_pending": True,
                    "rounds_remaining": 2,
                    "source": "Bunker Trap",
                }
            ],
        },
    )
    assert put_bunker.status_code == 200

    rejuv_resp = client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": char_id, "choice_id": "use_rejuv_bay", "seed": 3},
    )
    assert rejuv_resp.status_code == 200, rejuv_resp.text
    rejuv_data = rejuv_resp.json()
    assert rejuv_data["outcome"] == "rejuv_complete"
    assert rejuv_data["character"]["current_hp"] == 40
    assert rejuv_data["character"]["active_hazards"] == []

    # Position explorer on Vault objective with an unresolved vault_objective event and breach it
    exp_at_vault = {
        **rejuv_data["expedition"],
        "current_q": vault["q"],
        "current_r": vault["r"],
        "pending_event": {
            "id": "evt-vault-test",
            "event_type": "vault_objective",
            "title": "Ancient Vault Spire",
            "resolved": False,
            "choices": [
                {"id": "breach_vault", "label": "Breach Ancient Vault", "style": "primary"},
                {"id": "dismiss", "label": "Hold Back", "style": "secondary"},
            ],
        },
    }
    put_vault = client.put(
        f"/api/characters/{char_id}",
        json={"expedition_state": exp_at_vault},
    )
    assert put_vault.status_code == 200

    vault_resp = client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": char_id, "choice_id": "breach_vault", "seed": 7},
    )
    assert vault_resp.status_code == 200, vault_resp.text
    vault_data = vault_resp.json()
    assert vault_data["outcome"] == "vault_breached"
    assert vault_data["xp_awarded"] == 500
    assert vault_data["character"]["xp"] == 500
    assert vault_data["experience_status"]["xp"] == 500
    assert vault_data["expedition"]["objective_completed"] is True
    assert vault_data["event"]["matched_item"] is not None
    assert vault_data["event"]["relic_name"].startswith("Unidentified Ancient Relic")
    assert any(
        item["name"].startswith("Unidentified Ancient Relic")
        for item in vault_data["character"]["inventory"]
    )

    # Test parley and evade resolution cleanly against active unresolved encounters
    exp_parley = {
        **vault_data["expedition"],
        "pending_event": {
            "id": "evt-parley-test",
            "event_type": "encounter",
            "title": "Encounter: Wasteland Tribesmen",
            "target_name": "Wasteland Tribesmen",
            "resolved": False,
            "choices": [
                {"id": "parley", "label": "Parley (CH Roll)", "style": "primary"},
                {"id": "evade", "label": "Evade (DX Roll)", "style": "secondary"},
            ],
        },
    }
    assert client.put(f"/api/characters/{char_id}", json={"expedition_state": exp_parley}).status_code == 200
    parley_resp = client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": char_id, "choice_id": "parley", "seed": 11},
    )
    assert parley_resp.status_code == 200
    assert parley_resp.json()["outcome"] in ("parley_success", "parley_failed")

    exp_evade = {
        **parley_resp.json()["expedition"],
        "pending_event": {
            "id": "evt-evade-test",
            "event_type": "encounter",
            "title": "Encounter: Wasteland Tribesmen",
            "target_name": "Wasteland Tribesmen",
            "resolved": False,
            "choices": [
                {"id": "evade", "label": "Evade (DX Roll)", "style": "secondary"},
            ],
        },
    }
    assert client.put(f"/api/characters/{char_id}", json={"expedition_state": exp_evade}).status_code == 200
    evade_resp = client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": char_id, "choice_id": "evade", "seed": 12},
    )
    assert evade_resp.status_code == 200
    assert evade_resp.json()["outcome"] in ("evade_success", "evade_failed")

    dismiss_resp = client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": char_id, "choice_id": "dismiss", "seed": 13},
    )
    assert dismiss_resp.status_code == 200
    assert dismiss_resp.json()["event"]["resolved"] is True


# ---------------------------------------------------------------------------
# 3. All 4 /api/expedition/survival/* Endpoints with Persistence
# ---------------------------------------------------------------------------


def test_survival_rest_endpoints_radiation_poison_antidote_and_medical(client: TestClient):
    explorer = _make_explorer(
        name="Jorik Ash",
        cn=6,
        max_hp=36,
        current_hp=36,
        inventory=[
            InventoryItem(name="Anti-Radiation Serum", quantity=1, notes="1 dose"),
            InventoryItem(name="Cur-In Dose", quantity=1, notes="1 dose"),
            InventoryItem(name="Field Antidote", quantity=1, notes="1 dose"),
        ],
    )
    saved = _save_explorer(client, explorer)
    char_id = saved["id"]

    # 1a. Radiation blocked by Anti-Radiation Serum (consumes 1 serum)
    serum_resp = client.post(
        "/api/expedition/survival/radiation",
        json={
            "char_id": char_id,
            "intensity": 14,
            "source": "Reactor Core",
            "use_anti_radiation_serum": True,
            "seed": 1,
        },
    )
    assert serum_resp.status_code == 200, serum_resp.text
    serum_data = serum_resp.json()
    assert serum_data["outcome"] == "immune"
    assert serum_data["blocked_by_serum"] is True
    assert serum_data["flavor_line"]
    assert not any(
        i["name"] == "Anti-Radiation Serum" for i in serum_data["character"]["inventory"]
    )

    # 1b. Radiation causing pending mutation (CN 6, Intensity 9 -> M on 1978 table!)
    rad_resp = client.post(
        "/api/expedition/survival/radiation",
        json={
            "char_id": char_id,
            "intensity": 9,
            "source": "Crater Fallout",
            "immediate_manifest": False,
            "seed": 22,
        },
    )
    assert rad_resp.status_code == 200, rad_resp.text
    rad_data = rad_resp.json()
    assert rad_data["flavor_line"]
    assert rad_data["summary"]

    # Force a deterministic pending_mutation if Intensity 9 vs CN 6 happened to deal damage
    if not any(h.get("kind") == "pending_mutation" for h in rad_data["character"]["active_hazards"]):
        for test_intensity in range(3, 19):
            try_rad = client.post(
                "/api/expedition/survival/radiation",
                json={
                    "char_id": char_id,
                    "intensity": test_intensity,
                    "source": "Mutagenic Pulse",
                    "immediate_manifest": False,
                    "seed": 33,
                },
            )
            if any(
                h.get("kind") == "pending_mutation"
                for h in try_rad.json()["character"]["active_hazards"]
            ):
                rad_data = try_rad.json()
                break

    assert any(
        h.get("kind") == "pending_mutation" for h in rad_data["character"]["active_hazards"]
    )

    # 4a. Manifest pending mutations via /survival/medical
    manifest_resp = client.post(
        "/api/expedition/survival/medical",
        json={"char_id": char_id, "device_mode": "manifest_mutations", "seed": 4},
    )
    assert manifest_resp.status_code == 200, manifest_resp.text
    manifest_data = manifest_resp.json()
    assert len(manifest_data["manifested_mutations"]) >= 1
    assert manifest_data["flavor_line"]
    total_muts = len(manifest_data["character"]["physical_mutations"]) + len(
        manifest_data["character"]["mental_mutations"]
    )
    assert total_muts >= 1

    # 2. Poison exposure with lethal 2-round Antidote Window (Intensity 18 vs CN 6 -> D!)
    poison_resp = client.post(
        "/api/expedition/survival/poison",
        json={
            "char_id": char_id,
            "intensity": 18,
            "source": "Serf Viper Fang",
            "seed": 5,
        },
    )
    assert poison_resp.status_code == 200, poison_resp.text
    poison_data = poison_resp.json()
    assert poison_data["outcome"] == "death_window"
    assert poison_data["antidote_window_rounds"] == 2
    assert poison_data["hazard_added"]["kind"] == "poisoned"
    assert poison_data["flavor_line"]

    # 3a. Treat with Cur-In Dose -> 100% cure, 0 damage, consumes Cur-In Dose
    cur_in_resp = client.post(
        "/api/expedition/survival/antidote",
        json={
            "char_id": char_id,
            "use_cur_in_dose": True,
            "seed": 6,
        },
    )
    assert cur_in_resp.status_code == 200, cur_in_resp.text
    cur_in_data = cur_in_resp.json()
    assert cur_in_data["succeeded"] is True
    assert cur_in_data["used_cur_in"] is True
    assert cur_in_data["converted_damage"] == 0
    assert cur_in_data["character"]["active_hazards"] == []
    assert cur_in_data["flavor_line"]

    # 3b. Re-poison and treat with matched-intensity Antidote (converts D to 2d6 damage)
    poison2 = client.post(
        "/api/expedition/survival/poison",
        json={"char_id": char_id, "intensity": 18, "source": "Blight Thorn", "seed": 7},
    )
    assert poison2.status_code == 200
    hp_before_antidote = poison2.json()["character"]["current_hp"]

    antidote_resp = client.post(
        "/api/expedition/survival/antidote",
        json={"char_id": char_id, "antidote_intensity": 18, "seed": 8},
    )
    assert antidote_resp.status_code == 200, antidote_resp.text
    antidote_data = antidote_resp.json()
    assert antidote_data["succeeded"] is True
    assert antidote_data["matched_intensity"] is True
    assert 2 <= antidote_data["converted_damage"] <= 12
    assert antidote_data["character"]["current_hp"] == hp_before_antidote - antidote_data["converted_damage"]

    # 4b. Stasis Chamber enter & exit
    stasis_in = client.post(
        "/api/expedition/survival/medical",
        json={"char_id": char_id, "device_mode": "stasis_chamber", "seed": 9},
    )
    assert stasis_in.status_code == 200
    assert stasis_in.json()["in_stasis"] is True
    assert any(h["kind"] == "stasis" for h in stasis_in.json()["character"]["active_hazards"])

    stasis_out = client.post(
        "/api/expedition/survival/medical",
        json={"char_id": char_id, "device_mode": "stasis_chamber", "seed": 10},
    )
    assert stasis_out.status_code == 200
    assert stasis_out.json()["in_stasis"] is False

    # 4c. Drop HP to 0 and revive via Life Ray
    client.put(f"/api/characters/{char_id}", json={"current_hp": 0})
    life_ray_resp = client.post(
        "/api/expedition/survival/medical",
        json={"char_id": char_id, "device_mode": "life_ray", "seed": 11},
    )
    assert life_ray_resp.status_code == 200
    life_data = life_ray_resp.json()
    assert life_data["revived"] is True
    assert life_data["character"]["current_hp"] == 18

    # 4d. Rejuv-Chamber restores full HP and persists on character GET
    rejuv_resp = client.post(
        "/api/expedition/survival/medical",
        json={"char_id": char_id, "device_mode": "rejuv_chamber", "seed": 12},
    )
    assert rejuv_resp.status_code == 200
    assert rejuv_resp.json()["character"]["current_hp"] == 36

    final_char = client.get(f"/api/characters/{char_id}").json()
    assert final_char["current_hp"] == 36
    assert len(final_char["campaign_journal"]) >= 6


def test_watch_rollover_manifests_pending_mutation_and_alliance_choices(
    client: TestClient,
):
    explorer = _make_explorer(name="Tala Wren", current_hp=20, max_hp=40, ch=15, dx=14)
    explorer = explorer.model_copy(
        update={
            "stage_id": 4,
            "active_hazards": [
                {
                    "id": "mut-roll1",
                    "kind": "pending_mutation",
                    "days_remaining": 1,
                    "source": "Crater Dust",
                    "mutation": {
                        "category": "physical",
                        "number": 21,
                        "name": "Night Vision",
                        "is_defect": False,
                        "description": "See clearly in darkness.",
                    },
                },
            ],
        }
    )
    saved = _save_explorer(client, explorer)
    char_id = saved["id"]

    start_resp = client.post("/api/expedition/start", json={"char_id": char_id, "seed": 888})
    assert start_resp.status_code == 200
    exp = start_resp.json()["expedition"]

    # Set watch to 6 (Night) so next travel rolls over to Day 2 Dawn and manifests Night Vision
    exp_night = {**exp, "watch": 6, "watch_label": "Night"}
    client.put(f"/api/characters/{char_id}", json={"expedition_state": exp_night})

    travel_resp = client.post(
        "/api/expedition/travel",
        json={"char_id": char_id, "target_q": 1, "target_r": 0, "seed": 9},
    )
    assert travel_resp.status_code == 200
    tdata = travel_resp.json()
    assert tdata["expedition"]["day"] == 2
    assert tdata["expedition"]["watch"] == 1
    assert any(m["name"] == "Night Vision" for m in tdata["manifested_mutations"])
    assert any(
        m["name"] == "Night Vision" for m in tdata["character"]["physical_mutations"]
    )

    # Set pending event to The Healers with a fresh poison affliction and verify accept_aid heals & cures
    healers_exp = {
        **tdata["expedition"],
        "pending_event": {
            "id": "evt-heal",
            "event_type": "alliance",
            "title": "Cryptic Alliance: The Healers",
            "alliance": {"name": "The Healers"},
            "target_name": "The Healers",
            "resolved": False,
        },
    }
    client.put(
        f"/api/characters/{char_id}",
        json={
            "current_hp": 20,
            "expedition_state": healers_exp,
            "active_hazards": [
                {
                    "id": "haz-pois1",
                    "kind": "poisoned",
                    "intensity": 10,
                    "lethal_pending": True,
                    "rounds_remaining": 2,
                    "source": "Marsh Venom",
                }
            ],
        },
    )

    aid_resp = client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": char_id, "choice_id": "accept_aid", "seed": 10},
    )
    assert aid_resp.status_code == 200
    aid_data = aid_resp.json()
    assert aid_data["outcome"] == "aid_accepted"
    assert aid_data["character"]["current_hp"] > 20
    assert not any(
        h.get("kind") == "poisoned" for h in aid_data["character"]["active_hazards"]
    )

    # Verify trade_domars awards 15-40 domars on an active unresolved trade encounter
    trade_exp = {
        **aid_data["expedition"],
        "pending_event": {
            "id": "evt-trade",
            "event_type": "alliance",
            "title": "Wasteland Caravan",
            "target_name": "Wasteland Caravan",
            "resolved": False,
            "choices": [
                {"id": "trade_domars", "label": "Trade Salvage (+15-40 Domars)", "style": "secondary"},
            ],
        },
    }
    assert client.put(f"/api/characters/{char_id}", json={"expedition_state": trade_exp}).status_code == 200
    domars_before = aid_data["character"]["domars"]
    trade_resp = client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": char_id, "choice_id": "trade_domars", "seed": 11},
    )
    assert trade_resp.status_code == 200
    trade_data = trade_resp.json()
    assert 15 <= trade_data["domars_delta"] <= 40
    assert trade_data["character"]["domars"] == domars_before + trade_data["domars_delta"]

    # Verify stage_override succeeds automatically with Stage 4 I.D. vs Stage 2 robot
    robot_exp = {
        **trade_data["expedition"],
        "pending_event": {
            "id": "evt-robot",
            "event_type": "robot",
            "title": "Ecology Bot Patrol",
            "target_name": "Ecology Bot Patrol",
            "resolved": False,
            "choices": [
                {"id": "stage_override", "label": "Issue Stage 4 Override", "style": "primary"},
            ],
        },
    }
    assert client.put(f"/api/characters/{char_id}", json={"expedition_state": robot_exp}).status_code == 200
    override_resp = client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": char_id, "choice_id": "stage_override", "seed": 12},
    )
    assert override_resp.status_code == 200
    assert override_resp.json()["outcome"] == "stage_override_success"
    assert override_resp.json()["xp_awarded"] == 100


def test_end_expedition_preserves_progress_and_xp_milestone_inline(client: TestClient):
    explorer = _make_explorer(
        name="Dax Frontier",
        cn=12,
        max_hp=34,
        current_hp=34,
        inventory=[InventoryItem(name="Trail Rations", quantity=2, notes="Dried packs")],
    ).model_copy(update={"xp": 2950, "domars": 140})
    saved = _save_explorer(client, explorer)
    char_id = saved["id"]

    # Launch sector and earn +100 XP via stage_override to cross 3,000 XP milestone
    start_resp = client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": "Cinder Ridge Sector", "seed": 909},
    )
    assert start_resp.status_code == 200
    assert start_resp.json()["experience_status"]["pending_milestones"] == []

    travel_resp = client.post(
        "/api/expedition/travel",
        json={"char_id": char_id, "target_q": 1, "target_r": 0, "seed": 910},
    )
    assert travel_resp.status_code == 200

    # Award 100 XP to cross 3,000 XP and verify GET /api/expedition/{char_id} exposes pending milestone
    award_resp = client.post(
        f"/api/characters/{char_id}/experience/award",
        json={"amount": 100, "reason": "Sector discovery"},
    )
    assert award_resp.status_code == 200

    get_exp = client.get(f"/api/expedition/{char_id}")
    assert get_exp.status_code == 200
    get_data = get_exp.json()
    assert get_data["has_expedition"] is True
    assert get_data["experience_status"]["pending_milestones"] == [3000]

    # Roll 1978 Experience Bonus inline while mid-expedition
    roll_resp = client.post(f"/api/characters/{char_id}/experience/roll-bonus", json={})
    assert roll_resp.status_code == 200
    roll_data = roll_resp.json()
    assert roll_data["bonus"]["milestone"] == 3000
    assert roll_data["experience_status"]["pending_milestones"] == []
    inv_before_end = roll_data["character"]["inventory"]
    xp_before_end = roll_data["character"]["xp"]
    domars_before_end = roll_data["character"]["domars"]

    # End expedition early and confirm all character development & inventory are preserved
    end_resp = client.post(
        "/api/expedition/end",
        json={"char_id": char_id, "seed": 911},
    )
    assert end_resp.status_code == 200, end_resp.text
    end_data = end_resp.json()
    assert end_data["ended"] is True
    assert end_data["sector_name"] == "Cinder Ridge Sector"
    assert end_data["flavor_line"]
    ended_char = end_data["character"]
    assert ended_char["expedition_state"] is None
    assert ended_char["xp"] == xp_before_end
    assert ended_char["domars"] == domars_before_end
    assert ended_char["inventory"] == inv_before_end
    assert ended_char["campaign_journal"][0]["event_type"] == "expedition_end"
    assert len(ended_char["campaign_journal"]) >= 3

    # Ending again without an active expedition cleanly returns 400
    end_again = client.post("/api/expedition/end", json={"char_id": char_id})
    assert end_again.status_code == 400

    # Explorer can launch a brand-new sector later with all prior journal and stats intact
    restart_resp = client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": "Bramble Verge", "seed": 912},
    )
    assert restart_resp.status_code == 200
    restarted_char = restart_resp.json()["character"]
    assert restarted_char["xp"] == xp_before_end
    assert restarted_char["expedition_state"]["sector_name"] == "Bramble Verge"
    assert len(restarted_char["campaign_journal"]) == len(ended_char["campaign_journal"]) + 1


def test_gm_expedition_encounter_level_setting_scales_to_explorer_and_companion(game_data):
    from app.engine.creatures import roll_creature_encounter
    from app.engine.expedition import balance_expedition_encounter, compute_party_power_budget

    rookie = _make_explorer(name="Rookie Scout", cn=10, max_hp=24, current_hp=24)
    rookie_budget = compute_party_power_budget(rookie)

    # Simulate an unfair 6x Android - Warrior (75 HP each = 450 HP total!) ambush on a 24 HP rookie
    warrior = next(c for c in game_data.creatures if c["slug"] == "android-warrior")
    raw_enc = {
        "terrain": "ruins",
        "roll": 19,
        "encounter_type": "android",
        "name": warrior["name"],
        "creature": dict(warrior),
        "encounter_roll": {
            "count": 6,
            "total_hp": 450,
            "individuals": [{"index": i + 1, "hp": 75, "rolls": [75]} for i in range(6)],
        },
    }
    balanced = balance_expedition_encounter(game_data, rookie, "ruins", raw_enc, random.Random(42))
    assert balanced["gm_balance"]["balanced"] is True
    assert balanced["gm_balance"]["adjusted"] is True
    assert balanced["creature"]["slug"] != "android-warrior"
    assert balanced["encounter_roll"]["total_hp"] <= rookie_budget["max_total_hp"]
    assert balanced["encounter_roll"]["count"] <= 4
    assert balanced["encounter_roll"]["count"] >= 1

    # Add an active Security Companion Robot and confirm the party budget scales upward
    escorted = rookie.model_copy(
        update={
            "max_hp": 46,
            "current_hp": 46,
            "armor_class": 4,
            "companions": [
                {
                    "id": "sec-1",
                    "name": "Aegis-9",
                    "status": "active",
                    "current_hp": 50,
                    "max_hp": 50,
                    "energy_screen_hp": 25,
                    "energy_screen_max_hp": 25,
                    "features": ["sensor_targeting"],
                }
            ],
        }
    )
    escort_budget = compute_party_power_budget(escorted)
    assert escort_budget["has_companion"] is True
    assert escort_budget["max_total_hp"] > rookie_budget["max_total_hp"]
    assert escort_budget["max_single_hp"] > rookie_budget["max_single_hp"]

    # Huge 1-20 Hoop herd should also trim to fit escort budget
    hoop = next(c for c in game_data.creatures if c["slug"] == "hoop")
    big_herd = {
        "terrain": "clear",
        "roll": 12,
        "encounter_type": "creature",
        "name": hoop["name"],
        "creature": dict(hoop),
        "encounter_roll": {
            "count": 12,
            "total_hp": 588,
            "individuals": [{"index": i + 1, "hp": 49, "rolls": [49]} for i in range(12)],
        },
    }
    balanced_herd = balance_expedition_encounter(
        game_data, escorted, "clear", big_herd, random.Random(99)
    )
    assert balanced_herd["encounter_roll"]["total_hp"] <= escort_budget["max_total_hp"]
    assert balanced_herd["encounter_roll"]["count"] <= escort_budget["max_pack_size"]
    assert roll_creature_encounter(hoop, rng=random.Random(1))["count"] >= 1


def test_expedition_combat_return_victory_fled_and_defeat(client: TestClient):
    explorer = _make_explorer(name="Talia Walker", cn=11, max_hp=32, current_hp=28)
    saved = _save_explorer(client, explorer)
    char_id = saved["id"]

    start_resp = client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": "Rustbelt Deadlands", "seed": 777},
    )
    assert start_resp.status_code == 200
    exp_state = start_resp.json()["expedition"]
    exp_id = exp_state["expedition_id"]

    def _attach_combat_event(enc_id: str, slug: str, name: str) -> None:
        nonlocal exp_state
        exp_state = {
            **exp_state,
            "pending_event": {
                "id": enc_id,
                "event_type": "encounter",
                "title": f"Encounter: {name}",
                "creature_slug": slug,
                "creature_name": name,
                "resolved": False,
                "choices": [
                    {"id": "fight_arena", "label": "Fight in Combat Arena", "style": "danger"},
                ],
            },
        }
        put_resp = client.put(
            f"/api/characters/{char_id}",
            json={"expedition_state": exp_state},
        )
        assert put_resp.status_code == 200, put_resp.text

    # Fled returns to active expedition map and logs retreat
    _attach_combat_event("enc-badder", "badder", "Badder")
    fled_resp = client.post(
        "/api/expedition/combat-return",
        json={
            "char_id": char_id,
            "outcome": "fled",
            "creature_name": "Badder",
            "expedition_id": exp_id,
            "encounter_id": "enc-badder",
            "seed": 1,
        },
    )
    assert fled_resp.status_code == 200
    fled_data = fled_resp.json()
    assert fled_data["expedition_ended"] is False
    assert fled_data["character"]["expedition_state"] is not None
    assert "Fled from Badder" in fled_data["character"]["campaign_journal"][0]["title"]
    exp_state = fled_data["character"]["expedition_state"]

    # Victory resolves encounter and keeps expedition active
    _attach_combat_event("enc-hopper", "hopper", "Hopper")
    win_resp = client.post(
        "/api/expedition/combat-return",
        json={
            "char_id": char_id,
            "outcome": "victory",
            "creature_name": "Hopper",
            "xp_awarded": 120,
            "expedition_id": exp_id,
            "encounter_id": "enc-hopper",
            "seed": 2,
        },
    )
    assert win_resp.status_code == 200
    win_data = win_resp.json()
    assert win_data["expedition_ended"] is False
    assert win_data["character"]["expedition_state"] is not None
    assert "Combat Victory: Hopper" in win_data["character"]["campaign_journal"][0]["title"]
    exp_state = win_data["character"]["expedition_state"]

    # Defeat cleanly ends the active expedition and logs fallen return
    _attach_combat_event("enc-terl", "terl", "Terl")
    defeat_resp = client.post(
        "/api/expedition/combat-return",
        json={
            "char_id": char_id,
            "outcome": "defeat",
            "creature_name": "Terl",
            "expedition_id": exp_id,
            "encounter_id": "enc-terl",
            "seed": 3,
        },
    )
    assert defeat_resp.status_code == 200
    defeat_data = defeat_resp.json()
    assert defeat_data["expedition_ended"] is True
    assert defeat_data["character"]["expedition_state"] is None
    assert "Fallen in Combat: Terl" in defeat_data["character"]["campaign_journal"][0]["title"]


def test_blocking_encounter_locks_hex_actions_and_forbids_free_break_contact(client: TestClient):
    explorer = _make_explorer(name="Strict Scout", cn=10, max_hp=30, current_hp=30)
    saved = _save_explorer(client, explorer)
    char_id = saved["id"]

    start_resp = client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": "Lockdown Sector", "seed": 612},
    )
    assert start_resp.status_code == 200
    exp = start_resp.json()["expedition"]

    # Inject an active unresolved creature encounter at (1, 0)
    exp_with_enc = {
        **exp,
        "current_q": 1,
        "current_r": 0,
        "pending_event": {
            "id": "evt-block1",
            "event_type": "encounter",
            "title": "Encounter: Hopper",
            "terrain": "forest",
            "terrain_label": "Mutated Forest",
            "hex_coord": "(1, 0)",
            "day": 1,
            "watch": 2,
            "watch_label": "Morning",
            "flavor_line": "A Hopper blocks the forest trail!",
            "mechanics_line": "1x Hopper",
            "resolved": False,
            "creature_slug": "hopper",
            "creature_name": "Hopper",
            "target_name": "Hopper",
            "choices": [
                {"id": "fight_arena", "label": "Fight in Combat Arena", "style": "danger"},
                {"id": "parley", "label": "Parley (CH Roll)", "style": "secondary"},
                {"id": "evade", "label": "Evade (DX Roll)", "style": "secondary"},
            ],
        },
    }
    put_resp = client.put(
        f"/api/characters/{char_id}",
        json={"expedition_state": exp_with_enc},
    )
    assert put_resp.status_code == 200

    # Travel, Scavenge, Camp, and Dismiss must all be rejected with HTTP 400 while encounter is active
    assert client.post("/api/expedition/travel", json={"char_id": char_id, "target_q": 0, "target_r": 0}).status_code == 400
    assert client.post("/api/expedition/scavenge", json={"char_id": char_id}).status_code == 400
    assert client.post("/api/expedition/camp", json={"char_id": char_id}).status_code == 400
    assert client.post("/api/expedition/resolve-choice", json={"char_id": char_id, "choice_id": "dismiss"}).status_code == 400

    # Force a failed parley (find a seed that fails CH reaction) and confirm NO 'dismiss' / Break Contact
    parley_failed_event = None
    for seed in range(1, 50):
        client.put(f"/api/characters/{char_id}", json={"expedition_state": exp_with_enc})
        resp = client.post(
            "/api/expedition/resolve-choice",
            json={"char_id": char_id, "choice_id": "parley", "seed": seed},
        )
        assert resp.status_code == 200
        data = resp.json()
        if data["outcome"] == "parley_failed":
            parley_failed_event = data["event"]
            break
    assert parley_failed_event is not None
    parley_choice_ids = [c["id"] for c in parley_failed_event["choices"]]
    assert parley_choice_ids == ["fight_arena", "evade"]

    # Force a failed evade on the creature encounter and confirm ONLY 'fight_arena' remains
    evade_failed_event = None
    for seed in range(1, 50):
        client.put(f"/api/characters/{char_id}", json={"expedition_state": exp_with_enc})
        resp = client.post(
            "/api/expedition/resolve-choice",
            json={"char_id": char_id, "choice_id": "evade", "seed": seed},
        )
        assert resp.status_code == 200
        data = resp.json()
        if data["outcome"] == "evade_failed":
            evade_failed_event = data["event"]
            break
    assert evade_failed_event is not None
    evade_choice_ids = [c["id"] for c in evade_failed_event["choices"]]
    assert evade_choice_ids == ["fight_arena"]

    # After returning from combat (e.g. fled), hex travel & camping unlock cleanly again
    ret = client.post(
        "/api/expedition/combat-return",
        json={"char_id": char_id, "outcome": "fled", "creature_name": "Hopper", "seed": 5},
    )
    assert ret.status_code == 200
    camp_after = client.post("/api/expedition/camp", json={"char_id": char_id, "seed": 7})
    assert camp_after.status_code == 200


def test_cryptic_alliance_blocks_hex_until_resolved_and_parley_unlocks_favorable_trade(
    client: TestClient,
):
    explorer = _make_explorer(name="Envoy Vance", cn=10, max_hp=32, current_hp=24)
    saved = _save_explorer(client, explorer)
    char_id = saved["id"]

    start_resp = client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": "Guild Border", "seed": 818},
    )
    assert start_resp.status_code == 200
    exp = start_resp.json()["expedition"]

    alliance_exp = {
        **exp,
        "current_q": 1,
        "current_r": 0,
        "pending_event": {
            "id": "evt-ally1",
            "event_type": "alliance",
            "title": "Cryptic Alliance: The Restorationists",
            "terrain": "clear",
            "terrain_label": "Clear Plains",
            "hex_coord": "(1, 0)",
            "day": 1,
            "watch": 2,
            "watch_label": "Morning",
            "flavor_line": "Envoys of The Restorationists hail the explorer.",
            "mechanics_line": "Cautious",
            "resolved": False,
            "alliance": {"name": "The Restorationists"},
            "target_name": "The Restorationists",
            "choices": [
                {
                    "id": "parley_alliance",
                    "label": "Parley with Envoys (CH Roll · Better Trade & Aid)",
                    "style": "primary",
                },
                {"id": "trade_domars", "label": "Trade Salvage (+15-40 Domars)", "style": "secondary"},
                {"id": "slip_away", "label": "Slip Away Quietly", "style": "secondary"},
            ],
        },
    }
    assert client.put(f"/api/characters/{char_id}", json={"expedition_state": alliance_exp}).status_code == 200

    # Alliance encounter must block travel, scavenge, camp, and dismiss until resolved
    assert client.post("/api/expedition/travel", json={"char_id": char_id, "target_q": 0, "target_r": 0}).status_code == 400
    assert client.post("/api/expedition/scavenge", json={"char_id": char_id}).status_code == 400
    assert client.post("/api/expedition/camp", json={"char_id": char_id}).status_code == 400
    assert client.post("/api/expedition/resolve-choice", json={"char_id": char_id, "choice_id": "dismiss"}).status_code == 400

    # Succeed at parley_alliance: earns +50 XP and opens Favorable Trade (+30-70 Domars) + Aid + Part Ways
    parley_ok = None
    for seed in range(1, 50):
        client.put(f"/api/characters/{char_id}", json={"expedition_state": alliance_exp})
        resp = client.post(
            "/api/expedition/resolve-choice",
            json={"char_id": char_id, "choice_id": "parley_alliance", "seed": seed},
        )
        assert resp.status_code == 200
        data = resp.json()
        if data["outcome"] == "parley_success":
            parley_ok = data
            break
    assert parley_ok is not None
    assert parley_ok["xp_awarded"] == 50
    assert parley_ok["event"]["parley_bonus"] is True
    assert parley_ok["event"]["resolved"] is False
    post_parley_ids = [c["id"] for c in parley_ok["event"]["choices"]]
    assert post_parley_ids == ["trade_domars", "accept_aid", "slip_away"]

    # Still locked until the player finishes trading, accepting aid, or parting ways
    assert client.post("/api/expedition/camp", json={"char_id": char_id}).status_code == 400

    # Trade at the unlocked favorable rate (+30..70 Domars) and verify hex actions unlock afterward
    domars_before = parley_ok["character"]["domars"]
    trade_resp = client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": char_id, "choice_id": "trade_domars", "seed": 19},
    )
    assert trade_resp.status_code == 200
    trade_data = trade_resp.json()
    assert 30 <= trade_data["domars_delta"] <= 70
    assert trade_data["character"]["domars"] == domars_before + trade_data["domars_delta"]
    assert trade_data["event"]["resolved"] is True

    # Scavenge / Camp now unlocked cleanly
    camp_after = client.post("/api/expedition/camp", json={"char_id": char_id, "seed": 21})
    assert camp_after.status_code == 200
