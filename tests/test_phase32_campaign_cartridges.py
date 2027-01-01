"""Phase 32 tests: Vintage 1978 Campaign Cartridges & Fractured-Timeline New Game+.

All tests use isolated ``tmp_path`` directories and never touch real ``characters/``,
``campaigns/``, or ``workshop_creatures/`` directories.
"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.engine.campaign_presets import (
    ALL_VICTOR_TITLES,
    CAMPAIGN_PRESET_ORDER,
    CAMPAIGN_PRESETS,
    build_mutant_flora_encounter,
    count_victor_titles,
    parse_campaign_seed,
    roll_plant_mutations,
    validate_ng_plus_tier,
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
from app.engine.combat import resolve_combat_aftermath, start_combat
from app.engine.data_store import load_game_data
from app.engine.expedition import (
    _compute_wilderness_radiation_intensity,
    camp_and_rest,
    get_haven_outpost_state,
    perform_haven_action,
    start_expedition,
    travel_to_hex,
)
from app.engine.solo_campaign import (
    _SECTOR_ID_TO_NAME,
    end_solo_campaign,
    get_active_campaign,
    get_active_campaign_modifiers,
    get_campaign_spine_status,
    get_campaign_summary,
    get_faction_clocks_view,
    perform_campaign_spine_action,
    record_endless_vault_clear,
    start_solo_campaign,
)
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


def _make_explorer(game_data, **overrides: Any) -> CharacterSheet:
    attrs = Attributes(
        mental_strength=13,
        intelligence=15,
        dexterity=14,
        charisma=14,
        constitution=14,
        physical_strength=14,
    )
    mods = compute_derived_modifiers(attrs, CharacterType.PSH, game_data.attributes)
    base: dict[str, Any] = {
        "name": "Nova Cartridge",
        "character_type": CharacterType.PSH,
        "origin": "Haven Relay",
        "attributes": attrs,
        "modifiers": mods,
        "max_hp": 52,
        "current_hp": 52,
        "armor_class": 4,
        "xp": 500,
        "domars": 1500,
        "gold": 0,
        "stage_id": 5,
        "equipped_weapons": [
            EquippedWeapon(id="spear", name="Spear", weapon_class=3, damage_dice="1d6"),
        ],
        "equipped_armor": EquippedArmor(
            id="plastic-armor",
            name="Plastic Armor (Unpowered)",
            base_ac=3,
            is_powered=False,
        ),
        "inventory": [InventoryItem(name="Trail Rations", quantity=2, notes="Field rations")],
        "explorer_titles": ["Wasteland Pioneer"],
    }
    base.update(overrides)
    return CharacterSheet(**base)


def _asset_url_to_disk(url: str) -> Path:
    assert url.startswith("/assets/"), f"Unexpected asset URL: {url}"
    rel = url.removeprefix("/assets/")
    return REPO_ROOT / "assets" / rel


def _advance_to_finale_vault_and_clear(game_data, character: CharacterSheet, sector_id: str) -> CharacterSheet:
    """Fast-forward a story cartridge to Act IV finale cleared through Room 4."""
    camp = get_active_campaign(character)
    assert camp is not None
    camp["spine"]["act"] = 4
    camp["spine"]["omega_clearance"] = True
    camp["haven_upgrades"]["archive_hearth"] = 1
    working = character.model_copy(deep=True, update={"solo_campaign": camp})

    sector_name = _SECTOR_ID_TO_NAME[sector_id]
    _, working = start_expedition(game_data, working, sector_name=sector_name, seed=2471)
    exp = dict(working.expedition_state)
    vault_hex = next(h for h in exp["hexes"] if h.get("poi") == "vault_objective")
    exp["current_q"] = vault_hex["q"]
    exp["current_r"] = vault_hex["r"]
    exp["pending_event"] = None
    working = working.model_copy(deep=True, update={"expedition_state": exp})

    res_start, working = start_vault_delve(game_data, working, rng=random.Random(1978))
    delve = res_start["delve"]
    assert delve["is_finale_vault"] is True

    # Clear Rooms 1..4 deterministically using high-bonus / auto-pass options.
    for room_idx in range(4):
        cur_delve = working.expedition_state["active_delve"]
        choices = cur_delve["rooms"][room_idx]["choices"]
        choice_ids = [c["id"] for c in choices]
        if "omega_bypass" in choice_ids:
            picked = "omega_bypass"
        elif "tech_override" in choice_ids:
            picked = "tech_override"
        else:
            picked = choice_ids[0]
        # Stage 5 PSH Explorer auto-passes active rooms; depowered uses guaranteed high-roll seed search.
        if picked == "tech_override" and cur_delve["operational_state"] != "active":
            succeeded = False
            for s in range(1, 50):
                res_act, cand = perform_vault_delve_action(
                    game_data, working, picked, rng=random.Random(s)
                )
                if res_act["outcome"] == "room_cleared":
                    working = cand
                    succeeded = True
                    break
            assert succeeded, f"Failed to clear room {room_idx + 1}"
        else:
            res_act, working = perform_vault_delve_action(
                game_data, working, picked, rng=random.Random(42)
            )
            if res_act["outcome"] != "room_cleared":
                for s in range(1, 50):
                    res_retry, cand = perform_vault_delve_action(
                        game_data, working, picked, rng=random.Random(s)
                    )
                    if res_retry["outcome"] == "room_cleared":
                        working = cand
                        break
                else:
                    raise AssertionError(f"Failed to clear finale room {room_idx + 1}")
    assert working.solo_campaign["spine"]["finale_vault_cleared"] is True
    return working


def test_all_cartridges_assets_and_all_44_plant_mutations(game_data):
    assert len(CAMPAIGN_PRESETS) == 4
    assert list(CAMPAIGN_PRESETS.keys()) == list(CAMPAIGN_PRESET_ORDER)
    assert len(ALL_VICTOR_TITLES) == 9
    assert len(game_data.plant_mutations) == 44

    for pid in CAMPAIGN_PRESET_ORDER:
        preset = CAMPAIGN_PRESETS[pid]
        assert _asset_url_to_disk(preset["cover_image"]).is_file(), preset["cover_image"]
        vault = preset.get("finale_vault")
        if vault is not None:
            assert len(vault["rooms"]) == 4
            for room in vault["rooms"]:
                assert _asset_url_to_disk(room["scene_image"]).is_file(), room["scene_image"]
        for choice in preset["finale_choices"]:
            assert _asset_url_to_disk(choice["image_url"]).is_file(), choice["image_url"]
        if not preset["is_endless"]:
            assert len(preset["clock_specs"]) == 6
            assert len(preset["finale_choices"]) == 3

    # Verify every single one of the 44 entries in data/plant_mutations.json parses cleanly.
    for idx, raw_mut in enumerate(game_data.plant_mutations):
        flora = build_mutant_flora_encounter(
            game_data,
            terrain="forest",
            difficulty=1 + (idx % 4),
            rng=random.Random(100 + idx),
            forced_mutations=[dict(raw_mut)],
        )
        assert flora["is_mutant_flora"] is True
        assert flora["slug"].startswith("mutant-flora-")
        assert len(flora["plant_mutations"]) == 1
        assert flora["plant_mutations"][0]["name"] == raw_mut["name"]
        assert flora["plant_mutations"][0]["hint"]
        assert _asset_url_to_disk(flora["image_url"]).is_file(), flora["image_url"]
        # Confirm Combat Arena can start directly against the generated flora specimen.
        session = start_combat(
            game_data,
            creature_slug=flora["slug"],
            custom_creature=flora,
            rng=random.Random(7),
        )
        assert session["monsters"][0]["max_hp"] >= 8

    # Confirm roll_plant_mutations handles meta directives and returns concrete non-defects.
    rolled = roll_plant_mutations(game_data, count=3, rng=random.Random(1234))
    assert len(rolled) >= 3
    for m in rolled:
        assert not m.get("isDefect")
        assert "roll an extra" not in m["name"].lower()
        assert "pick any one" not in m["name"].lower()


def test_strict_ng_plus_gating_and_scaling(game_data):
    novice = _make_explorer(game_data, explorer_titles=["Wasteland Pioneer"])
    assert count_victor_titles(novice) == 0
    validate_ng_plus_tier(novice, "standard")
    with pytest.raises(ValueError, match="locked"):
        validate_ng_plus_tier(novice, "veteran")
    with pytest.raises(ValueError, match="locked"):
        validate_ng_plus_tier(novice, "deathlands")

    # 1 Victor Title unlocks veteran (1.25x enemy HP, 1.25x XP), still locks deathlands.
    vet_hero = _make_explorer(
        game_data,
        explorer_titles=["Warden of the 2322 Seal"],
    )
    assert count_victor_titles(vet_hero) == 1
    _, vet_camp = start_solo_campaign(vet_hero, preset_id="apocalypse-signal-2471", ng_plus_tier="veteran")
    vet_mods = get_active_campaign_modifiers(vet_camp)
    assert vet_mods["enemy_hp_mult"] == 1.25
    assert vet_mods["xp_mult"] == 1.25
    assert vet_mods["domars_mult"] == 1.25
    assert vet_mods["vault_dc_bonus"] == 1
    with pytest.raises(ValueError, match="locked"):
        start_solo_campaign(vet_hero, preset_id="apocalypse-signal-2471", ng_plus_tier="deathlands")

    # Verify combat HP scaling & XP scaling on Veteran vs Standard.
    std_combat = start_combat(game_data, "badder", character=novice, rng=random.Random(99))
    vet_combat = start_combat(game_data, "badder", character=vet_camp, rng=random.Random(99))
    std_hp = std_combat["monsters"][0]["max_hp"]
    vet_hp = vet_combat["monsters"][0]["max_hp"]
    assert vet_hp == max(1, round(std_hp * 1.25))
    assert any("Fractured-Timeline NG+ scaling active" in line for line in vet_combat["log"])

    std_after = resolve_combat_aftermath(game_data, [100], roll_salvage_loot=False, character=novice)
    vet_after = resolve_combat_aftermath(game_data, [100], roll_salvage_loot=False, character=vet_camp)
    assert std_after["xp_awarded"] == 100
    assert vet_after["xp_awarded"] == 125

    # 2 Victor Titles unlock deathlands (1.50x enemy HP, +1 rad intensity, 1.50x XP).
    dl_hero = _make_explorer(
        game_data,
        explorer_titles=["Warden of the 2322 Seal", "Breaker of the Machine Grid"],
    )
    assert count_victor_titles(dl_hero) == 2
    _, dl_camp = start_solo_campaign(dl_hero, preset_id="apocalypse-signal-2471", ng_plus_tier="deathlands")
    dl_mods = get_active_campaign_modifiers(dl_camp)
    assert dl_mods["enemy_hp_mult"] == 1.50
    assert dl_mods["xp_mult"] == 1.50
    assert dl_mods["rad_intensity_bonus"] == 1
    assert dl_mods["vault_dc_bonus"] == 2
    rad_std, _ = _compute_wilderness_radiation_intensity(8, novice, {"difficulty": "normal"})
    rad_dl, rad_note = _compute_wilderness_radiation_intensity(8, dl_camp, {"difficulty": "normal"})
    assert rad_dl == rad_std + 1
    assert "NG+ +1 Intensity" in rad_note
    dl_after = resolve_combat_aftermath(game_data, [100], roll_salvage_loot=False, character=dl_camp)
    assert dl_after["xp_awarded"] == 150


def test_seed_code_determinism_harsh_wastes_and_mutant_bloom(game_data):
    code_a, int_a = parse_campaign_seed("gw-2471-alpha")
    code_b, int_b = parse_campaign_seed("  GW-2471-ALPHA  ")
    assert code_a == code_b == "GW-2471-ALPHA"
    assert int_a == int_b
    assert int_a > 0

    explorer = _make_explorer(game_data, current_hp=20, domars=50)
    _, camp_a = start_solo_campaign(
        explorer,
        preset_id="endless-frontier",
        seed_code="GW-2471-ALPHA",
        rules_modifiers={"harsh_wastes": True, "mutant_bloom": True},
        rng=random.Random(1),
    )
    _, camp_b = start_solo_campaign(
        explorer,
        preset_id="endless-frontier",
        seed_code="gw-2471-alpha",
        rules_modifiers={"harsh_wastes": True, "mutant_bloom": True},
        rng=random.Random(1),
    )
    assert camp_a.solo_campaign["seed_code"] == "GW-2471-ALPHA"
    assert camp_a.solo_campaign["seed_int"] == camp_b.solo_campaign["seed_int"]
    assert list(camp_a.solo_campaign["factions"]["clocks"].keys()) == list(
        camp_b.solo_campaign["factions"]["clocks"].keys()
    )

    # Harsh Wastes charges 10 Domars for Haven rest and grants +25% XP.
    haven_state = get_haven_outpost_state(game_data, camp_a)
    assert haven_state["medical_status"]["rest_cost_domars"] == 10
    rest_res, after_rest = perform_haven_action(game_data, camp_a, "rest_heal", rng=random.Random(5))
    assert rest_res["domars_delta"] == -10
    assert after_rest.domars == 40
    assert "Harsh Wastes" in rest_res["summary"]

    harsh_after = resolve_combat_aftermath(game_data, [100], roll_salvage_loot=False, character=camp_a)
    assert harsh_after["xp_awarded"] == 125

    # Harsh Wastes penalizes wild camp HP recovery by -2 (min 1).
    _, exp_std = start_expedition(game_data, _make_explorer(game_data, current_hp=20), seed=55)
    _, exp_hw = start_expedition(game_data, camp_a, seed=55)
    # Move both to an adjacent non-haven hex.
    for target in exp_std.expedition_state["hexes"]:
        if (target["q"], target["r"]) == (1, 0):
            break
    s_exp = dict(exp_std.expedition_state)
    s_exp["current_q"], s_exp["current_r"], s_exp["pending_event"] = 1, 0, None
    h_exp = dict(exp_hw.expedition_state)
    h_exp["current_q"], h_exp["current_r"], h_exp["pending_event"] = 1, 0, None
    exp_std = exp_std.model_copy(update={"expedition_state": s_exp})
    exp_hw = exp_hw.model_copy(update={"expedition_state": h_exp})
    r_std, _ = camp_and_rest(game_data, exp_std, rng=random.Random(77))
    r_hw, _ = camp_and_rest(game_data, exp_hw, rng=random.Random(77))
    assert r_hw["healed_hp"] <= r_std["healed_hp"]
    assert "Harsh Wastes" in r_hw["event"]["mechanics_line"]

    # Mutant Bloom injects real mutant flora encounters inside ANY cartridge.
    saw_flora = False
    for s in range(1, 120):
        _, tmp_exp = start_expedition(game_data, camp_a, sector_name="Bramble Verge", seed=s)
        neighbors = [h for h in tmp_exp.expedition_state["hexes"] if abs(h["q"]) + abs(h["r"]) <= 1 and (h["q"], h["r"]) != (0, 0)]
        target = next((h for h in neighbors if not h.get("poi")), None)
        if target is None:
            continue
        t_res, _ = travel_to_hex(game_data, tmp_exp, target["q"], target["r"], rng=random.Random(s))
        if t_res["event"].get("is_mutant_flora"):
            saw_flora = True
            assert t_res["event"]["custom_creature"]["is_mutant_flora"] is True
            assert len(t_res["event"]["plant_mutations"]) >= 1
            break
    assert saw_flora, "Expected Mutant Bloom to spawn a mutant flora encounter"


def test_mech_lands_rebellion_cartridge_end_to_end(game_data):
    explorer = _make_explorer(game_data)
    _, camp = start_solo_campaign(explorer, preset_id="mech-lands-rebellion", rng=random.Random(2))
    assert camp.solo_campaign["title"] == "Rebellion of the Mech-Lands"
    assert camp.solo_campaign["spine"]["act_title"] == "Act I: Silent Harvesters"

    clocks = get_faction_clocks_view(camp)
    assert len(clocks) == 6
    clock_ids = {c["id"] for c in clocks}
    assert clock_ids == {
        "created-chassis-uprising",
        "voice-master-link",
        "iron-foundry-siege",
        "restorationist-override",
        "archivist-code-vault",
        "seeker-emp-crusade",
    }

    cleared = _advance_to_finale_vault_and_clear(game_data, camp, "mech-land-fringe-44")
    spine = get_campaign_spine_status(cleared)
    assert spine is not None
    assert spine["finale_vault_cleared"] is True
    assert spine["finale_vault_title"] == "Mech-Land Fringe 44: Master Agro-Brain Citadel"
    titles = {c["victor_title"] for c in spine["finale_choices"]}
    assert titles == {
        "Breaker of the Machine Grid",
        "Voice of the Iron Dawn",
        "Steward of the Mech-Lands",
    }

    # Resolve finale while at Haven.
    cleared = cleared.model_copy(update={"expedition_state": None})
    fin_res, finished = perform_campaign_spine_action(
        cleared, "resolve_finale", finale_choice="seal_core"
    )
    assert fin_res["ok"] is True
    assert "Breaker of the Machine Grid" in finished.explorer_titles
    assert count_victor_titles(finished) == 1


def test_green_tide_bramble_cartridge_and_plant_guardians(game_data):
    explorer = _make_explorer(game_data)
    _, camp = start_solo_campaign(explorer, preset_id="green-tide-bramble", rng=random.Random(3))
    assert camp.solo_campaign["title"] == "The Green Tide of Bramble Verge"
    assert camp.solo_campaign["rules_modifiers"]["mutant_bloom"] is True
    assert camp.solo_campaign["spine"]["act_title"] == "Act I: Spores on the Duralloy Wind"

    clocks = get_faction_clocks_view(camp)
    assert len(clocks) == 6
    assert {c["id"] for c in clocks} == {
        "zoopremisist-wild-bloom",
        "purist-defoliant-burn",
        "entropy-blight-release",
        "radioactivist-isotope-grove",
        "healer-antitoxin-network",
        "brotherhood-canopy-study",
    }

    # Verify Prime Seed Vault spawns real Mutant Flora guardians!
    c_dict = get_active_campaign(camp)
    c_dict["spine"]["act"] = 4
    c_dict["spine"]["omega_clearance"] = True
    ready = camp.model_copy(deep=True, update={"solo_campaign": c_dict})
    _, ready = start_expedition(game_data, ready, sector_name="Bramble Verge", seed=404)
    exp = dict(ready.expedition_state)
    vh = next(h for h in exp["hexes"] if h.get("poi") == "vault_objective")
    exp["current_q"], exp["current_r"], exp["pending_event"] = vh["q"], vh["r"], None
    ready = ready.model_copy(update={"expedition_state": exp})

    sv_res, in_vault = start_vault_delve(game_data, ready, rng=random.Random(50))
    assert sv_res["delve"]["title"] == "Bramble Verge: The Prime Seed Vault"
    assert sv_res["delve"]["uses_plant_guardians"] is True

    # Advance to R2 where fight_guardian is guaranteed available, then trigger guardian.
    for s in range(1, 30):
        r1, tmp = perform_vault_delve_action(game_data, in_vault, "tech_override", rng=random.Random(s))
        if r1["outcome"] == "room_cleared":
            in_vault = tmp
            break
    g_res, _ = perform_vault_delve_action(game_data, in_vault, "fight_guardian", rng=random.Random(77))
    assert g_res["combat_triggered"] is True
    assert g_res["combat_handoff"]["is_mutant_flora"] is True
    assert len(g_res["combat_handoff"]["custom_creature"]["plant_mutations"]) >= 2

    # Full finale clear awards Pruner of the Green Tide.
    cleared = _advance_to_finale_vault_and_clear(game_data, camp, "bramble-verge")
    cleared = cleared.model_copy(update={"expedition_state": None})
    _, finished = perform_campaign_spine_action(
        cleared, "resolve_finale", finale_choice="seal_core"
    )
    assert "Pruner of the Green Tide" in finished.explorer_titles


def test_endless_frontier_scaling_and_motor_pool_preservation(game_data):
    explorer = _make_explorer(
        game_data,
        haven_state={
            "released_companions": ["old-bot"],
            "claimed_combat_ids": ["cmb-1"],
            "motor_pool": {"vehicles": [{"id": "veh-1", "name": "Hover Car", "fuel": 8}]},
        },
    )
    _, camp = start_solo_campaign(
        explorer,
        preset_id="endless-frontier",
        seed_code="SANDBOX-99",
    )
    summary = get_campaign_summary(camp)
    assert summary is not None
    assert summary["is_endless"] is True
    assert summary["endless_tier"] == 1
    assert summary["endless_vaults_cleared"] == 0

    working = camp
    for idx in range(1, 7):
        res, working = record_endless_vault_clear(working, f"delve-{idx}", "sector-7-shattered-spire")
        assert res is not None
    assert working.solo_campaign["endless_vaults_cleared"] == 6
    assert working.solo_campaign["endless_tier"] == 3
    mods = get_active_campaign_modifiers(working)
    assert mods["vault_dc_bonus"] == 2
    assert mods["xp_mult"] == pytest.approx(1.30)
    assert mods["domars_mult"] == pytest.approx(1.30)

    # Idempotency: repeating an already-seen delve ID does not double-increment.
    dup, working = record_endless_vault_clear(working, "delve-6", "sector-7-shattered-spire")
    assert dup is None
    assert working.solo_campaign["endless_vaults_cleared"] == 6

    # Story-only finale actions are cleanly blocked in Endless Frontier.
    with pytest.raises(ValueError, match="Endless Frontier"):
        perform_campaign_spine_action(working, "decrypt_signal")

    # Ending/switching cartridges MUST preserve motor_pool!
    _, stripped = end_solo_campaign(working)
    assert stripped.haven_state["motor_pool"] == {
        "vehicles": [{"id": "veh-1", "name": "Hover Car", "fuel": 8}]
    }
    assert stripped.haven_state["released_companions"] == ["old-bot"]
    assert stripped.haven_state["claimed_combat_ids"] == ["cmb-1"]


def test_campaign_presets_and_start_rest_api(isolated_env, game_data):
    client, _, _ = isolated_env

    # /api/campaign/presets without char_id works and is never hijacked as a char_id.
    resp = client.get("/api/campaign/presets")
    assert resp.status_code == 200
    catalog = resp.json()
    assert len(catalog["presets"]) == 4
    assert len(catalog["ng_plus_tiers"]) == 3
    assert catalog["earned_victor_titles"] == 0
    tiers_by_id = {t["id"]: t for t in catalog["ng_plus_tiers"]}
    assert tiers_by_id["standard"]["unlocked"] is True
    assert tiers_by_id["veteran"]["unlocked"] is False
    assert tiers_by_id["deathlands"]["unlocked"] is False

    # Create novice explorer (0 Victor Titles).
    novice = _make_explorer(game_data, name="Novice Scout")
    novice_id = client.post("/api/characters", json={"character": novice.model_dump(mode="json")}).json()["id"]

    # Locked NG+ tiers return HTTP 400.
    bad_vet = client.post(
        f"/api/campaign/{novice_id}/start",
        json={"preset_id": "mech-lands-rebellion", "ng_plus_tier": "veteran"},
    )
    assert bad_vet.status_code == 400
    bad_dl = client.post(
        f"/api/campaign/{novice_id}/start",
        json={"preset_id": "mech-lands-rebellion", "ng_plus_tier": "deathlands"},
    )
    assert bad_dl.status_code == 400

    # Invalid preset returns HTTP 400.
    bad_preset = client.post(
        f"/api/campaign/{novice_id}/start",
        json={"preset_id": "does-not-exist"},
    )
    assert bad_preset.status_code == 400

    # Create veteran explorer with 2 Victor Titles.
    hero = _make_explorer(
        game_data,
        name="Victor Hero",
        explorer_titles=["Warden of the 2322 Seal", "Pruner of the Green Tide"],
    )
    hero_id = client.post("/api/characters", json={"character": hero.model_dump(mode="json")}).json()["id"]

    hero_presets = client.get("/api/campaign/presets", params={"char_id": hero_id}).json()
    assert hero_presets["earned_victor_titles"] == 2
    hero_tiers = {t["id"]: t for t in hero_presets["ng_plus_tiers"]}
    assert hero_tiers["veteran"]["unlocked"] is True
    assert hero_tiers["deathlands"]["unlocked"] is True

    start_resp = client.post(
        f"/api/campaign/{hero_id}/start",
        json={
            "preset_id": "mech-lands-rebellion",
            "ng_plus_tier": "deathlands",
            "seed_code": "GW-2471-ALPHA",
            "rules_modifiers": {"harsh_wastes": True, "mutant_bloom": True},
        },
    )
    assert start_resp.status_code == 200
    body = start_resp.json()
    assert body["campaign"]["preset_id"] == "mech-lands-rebellion"
    assert body["campaign"]["ng_plus_tier"] == "deathlands"
    assert body["campaign"]["seed_code"] == "GW-2471-ALPHA"
    assert body["campaign"]["rules_modifiers"] == {"harsh_wastes": True, "mutant_bloom": True}
    assert body["haven"]["medical_status"]["rest_cost_domars"] == 10
    assert len(body["haven"]["campaign_presets"]["presets"]) == 4

    haven_resp = client.get(f"/api/expedition/{hero_id}/haven")
    assert haven_resp.status_code == 200
    haven_json = haven_resp.json()
    assert haven_json["medical_status"]["rest_cost_domars"] == 10
    assert haven_json["campaign_presets"]["earned_victor_titles"] == 2
    assert haven_json["campaign"]["preset_id"] == "mech-lands-rebellion"

    # Verify Mutant Flora custom_creature handoff + NG+ combat scaling via REST API.
    flora = build_mutant_flora_encounter(game_data, terrain="forest", difficulty=2, rng=random.Random(11))
    combat_resp = client.post(
        "/api/combat/start",
        json={
            "creature_slug": flora["slug"],
            "char_id": hero_id,
            "custom_creature": flora,
            "seed": 19,
        },
    )
    assert combat_resp.status_code == 200
    combat_json = combat_resp.json()
    assert combat_json["is_custom"] is True
    assert any("Fractured-Timeline NG+ scaling active" in line for line in combat_json["log"])

    # Deathlands (1.50x) * Harsh Wastes (1.25x) = 1.875x XP.
    after_resp = client.post(
        "/api/combat/aftermath",
        json={
            "char_id": hero_id,
            "defeated_max_hps": [100],
            "roll_salvage": False,
            "save_to_character": False,
        },
    )
    assert after_resp.status_code == 200
    assert after_resp.json()["xp_awarded"] == 188
