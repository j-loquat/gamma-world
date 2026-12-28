"""Phase 27 tests: 4-Act 2471 Campaign Spine, NPC Story Chains, Act III Convergence,
Starport Omega Apocalypse Core Finale Vault Delve, and 3-Way Epilogues.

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
    InventoryItem,
    compute_derived_modifiers,
)
from app.engine.data_store import load_game_data
from app.engine.expedition import start_expedition
from app.engine.solo_campaign import (
    _SECTOR_ID_TO_NAME,
    EPILOGUE_SCENE_IMAGES,
    get_active_campaign,
    get_campaign_spine_status,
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


def _make_companion(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "relay-bot-4",
        "slug": "relay-bot-4",
        "name": "Relay-Bot 4",
        "status": "active",
        "hit_dice": 4,
        "current_hp": 22,
        "max_hp": 22,
        "armor_class": 5,
        "energy_screen_hp": 10,
        "energy_screen_max_hp": 10,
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
        physical_strength=14,
    )
    mods = compute_derived_modifiers(attrs, CharacterType.PSH, game_data.attributes)
    base: dict[str, Any] = {
        "name": "Vesper Signal",
        "character_type": CharacterType.PSH,
        "origin": "Haven Relay",
        "attributes": attrs,
        "modifiers": mods,
        "max_hp": 52,
        "current_hp": 52,
        "armor_class": 4,
        "xp": 500,
        "domars": 1800,
        "gold": 0,
        "stage_id": 5,
        "inventory": [InventoryItem(name="Trail Rations", quantity=2, notes="Field rations")],
        "companions": [_make_companion()],
        "explorer_titles": ["Wasteland Pioneer"],
    }
    base.update(overrides)
    return CharacterSheet(**base)


def _item_qty(sheet: CharacterSheet, name: str) -> int:
    needle = name.strip().lower()
    return sum(int(item.quantity) for item in sheet.inventory if item.name.strip().lower() == needle)


def _clear_sector_vault_and_return(
    client: TestClient,
    store: CharacterStore,
    char_id: str,
    sector_id: str,
    *,
    seed: int = 11,
) -> dict[str, Any]:
    """Deploy to ``sector_id``, breach its Vault via resolve-choice, and return to Haven."""
    sector_name = _SECTOR_ID_TO_NAME[sector_id]
    start_resp = client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": sector_name, "seed": seed},
    )
    assert start_resp.status_code == 200, start_resp.text
    exp = start_resp.json()["expedition"]
    vault_hex = next(hx for hx in exp["hexes"] if hx.get("poi") == "vault_objective")
    vault_hex["discovered"] = True
    vault_hex["visited"] = True
    exp["current_q"] = vault_hex["q"]
    exp["current_r"] = vault_hex["r"]
    exp["steps_taken"] = 3
    exp["pending_event"] = {
        "id": f"evt-vault-{sector_id}-{seed}",
        "event_type": "vault_objective",
        "title": "Ancient Vault Located",
        "terrain": vault_hex.get("terrain") or "ruins",
        "hex_coord": f"({vault_hex['q']}, {vault_hex['r']})",
        "resolved": False,
        "choices": [
            {"id": "breach_vault", "label": "Breach Vault", "style": "primary"},
            {"id": "dismiss", "label": "Hold Back", "style": "secondary"},
        ],
    }
    current = store.get_character(char_id)
    assert current is not None
    store.save_character(current.model_copy(update={"expedition_state": exp}))

    breach_resp = client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": char_id, "choice_id": "breach_vault", "seed": seed + 7},
    )
    assert breach_resp.status_code == 200, breach_resp.text
    breach_body = breach_resp.json()

    end_resp = client.post("/api/expedition/end", json={"char_id": char_id})
    assert end_resp.status_code == 200, end_resp.text
    return {"breach": breach_body, "end": end_resp.json()}


def _place_on_vault_hex(
    store: CharacterStore,
    char_id: str,
    game_data,
    sector_id: str,
    *,
    seed: int = 21,
) -> CharacterSheet:
    """Start an expedition in ``sector_id`` and place the explorer on the Vault hex."""
    sheet = store.get_character(char_id)
    assert sheet is not None
    exp_res, deployed = start_expedition(
        game_data, sheet, sector_name=_SECTOR_ID_TO_NAME[sector_id], seed=seed
    )
    exp = exp_res["expedition"]
    vault_hex = next(hx for hx in exp["hexes"] if hx.get("poi") == "vault_objective")
    vault_hex["discovered"] = True
    vault_hex["visited"] = True
    exp["current_q"] = vault_hex["q"]
    exp["current_r"] = vault_hex["r"]
    exp["steps_taken"] = 1
    exp["pending_event"] = None
    return store.save_character(deployed.model_copy(update={"expedition_state": exp}))


def test_act1_to_act2_auto_promotion_and_npc_story_chains(isolated_env, game_data):
    client, store, _ = isolated_env
    saved = store.save_character(
        _make_explorer(
            game_data,
            domars=2500,
            xp=500,
            discovered_lore=[
                "slate-golden-age",
                "slate-apocalypse-2322",
                "slate-life-in-2471",
            ],
        )
    )
    char_id = saved.id or ""

    # Before campaign start, spine_status is null and spine-action returns 409
    pre_status = client.get(f"/api/campaign/{char_id}")
    assert pre_status.status_code == 200
    assert pre_status.json()["spine_status"] is None
    assert (
        client.post(f"/api/campaign/{char_id}/spine-action", json={"action": "decrypt_signal"}).status_code
        == 409
    )

    start_resp = client.post(
        f"/api/campaign/{char_id}/start",
        json={"title": "Signal Spine Test", "seed": 10},
    )
    assert start_resp.status_code == 200

    # Starter-only slates with 0 fragments must NOT satisfy Orla Stage 1 -> HTTP 400
    assert (
        client.post(
            f"/api/campaign/{char_id}/spine-action",
            json={"action": "claim_npc_quest", "quest_id": "quest-orla"},
        ).status_code
        == 400
    )

    # Clear Vault #1 in Sector 7 -> Fragment #1 recovered, still Act I (no Haven upgrade yet)
    run1 = _clear_sector_vault_and_return(client, store, char_id, "sector-7-shattered-spire", seed=12)
    frag1 = run1["breach"]["signal_fragment_recovered"]
    assert frag1 is not None
    assert frag1["code"] == "SIG-2322-1"
    assert frag1["sector_id"] == "sector-7-shattered-spire"
    assert frag1["decrypted"] is False

    mid_status = client.get(f"/api/campaign/{char_id}").json()
    assert mid_status["spine_status"]["act"] == 1
    assert mid_status["spine_status"]["fragments_count"] == 1

    # Build 1 Haven upgrade (archive_hearth) -> auto-promotes Act I -> Act II with +250 Story XP!
    xp_before_upgrade = mid_status["character"]["xp"]
    up_hearth = client.post(
        f"/api/campaign/{char_id}/haven-upgrade",
        json={"facility_id": "archive_hearth"},
    )
    assert up_hearth.status_code == 200, up_hearth.text
    up_body = up_hearth.json()
    assert up_body["act_advanced"] is True
    assert up_body["new_act"] == 2
    assert up_body["spine_update"]["xp_awarded"] == 250
    assert up_body["spine_status"]["act"] == 2
    assert up_body["character"]["xp"] == xp_before_upgrade + 250

    # Unmet Tilda Stage 2 (only 1 sector deployed & Watchtower 0) after claiming Stage 1 -> HTTP 400
    t1 = client.post(
        f"/api/campaign/{char_id}/spine-action",
        json={"action": "claim_npc_quest", "quest_id": "quest-tilda"},
    )
    assert t1.status_code == 200, t1.text
    assert t1.json()["domars_awarded"] == 60
    assert t1.json()["xp_awarded"] == 100
    assert (
        client.post(
            f"/api/campaign/{char_id}/spine-action",
            json={"action": "claim_npc_quest", "quest_id": "quest-tilda"},
        ).status_code
        == 400
    )

    # Clear Vault #2 & Vault #3 in distinct sectors (Bramble Verge & Rustbelt Deadlands)
    _clear_sector_vault_and_return(client, store, char_id, "bramble-verge", seed=22)
    _clear_sector_vault_and_return(client, store, char_id, "rustbelt-deadlands", seed=32)

    # Claim quest-tilda Stage 2 (verifies +15 Companion Bond XP) and Stage 3 (Trail Rations)
    bond_before = store.get_character(char_id).companions[0].get("bond_xp", 0)
    t2 = client.post(
        f"/api/campaign/{char_id}/spine-action",
        json={"action": "claim_npc_quest", "quest_id": "quest-tilda"},
    )
    assert t2.status_code == 200, t2.text
    assert t2.json()["domars_awarded"] == 100
    assert t2.json()["xp_awarded"] == 150
    assert t2.json()["character"]["companions"][0]["bond_xp"] == bond_before + 15

    t3 = client.post(
        f"/api/campaign/{char_id}/spine-action",
        json={"action": "claim_npc_quest", "quest_id": "quest-tilda"},
    )
    assert t3.status_code == 200, t3.text
    assert t3.json()["domars_awarded"] == 180
    assert t3.json()["xp_awarded"] == 250
    assert _item_qty(CharacterSheet.model_validate(t3.json()["character"]), "Trail Rations") >= 3
    # Already 3/3 -> HTTP 400
    assert (
        client.post(
            f"/api/campaign/{char_id}/spine-action",
            json={"action": "claim_npc_quest", "quest_id": "quest-tilda"},
        ).status_code
        == 400
    )

    # Claim quest-orla Stage 1 & Stage 2 (unlocks 1 locked Data-Slate!)
    slates_before = len(store.get_character(char_id).discovered_lore)
    o1 = client.post(
        f"/api/campaign/{char_id}/spine-action",
        json={"action": "claim_npc_quest", "quest_id": "quest-orla"},
    )
    assert o1.status_code == 200, o1.text
    assert o1.json()["domars_awarded"] == 50
    assert o1.json()["xp_awarded"] == 120

    o2 = client.post(
        f"/api/campaign/{char_id}/spine-action",
        json={"action": "claim_npc_quest", "quest_id": "quest-orla"},
    )
    assert o2.status_code == 200, o2.text
    assert o2.json()["domars_awarded"] == 90
    assert o2.json()["xp_awarded"] >= 180
    assert len(o2.json()["character"]["discovered_lore"]) == slates_before + 1

    # Stage 3 of Orla requires Act III -> HTTP 400 right now
    assert (
        client.post(
            f"/api/campaign/{char_id}/spine-action",
            json={"action": "claim_npc_quest", "quest_id": "quest-orla"},
        ).status_code
        == 400
    )

    # Decrypt Signal to unlock Act III, then claim Orla Stage 3 (3/3) and verify repeat fails
    dec = client.post(
        f"/api/campaign/{char_id}/spine-action",
        json={"action": "decrypt_signal"},
    )
    assert dec.status_code == 200, dec.text
    assert dec.json()["spine_status"]["act"] == 3
    o3 = client.post(
        f"/api/campaign/{char_id}/spine-action",
        json={"action": "claim_npc_quest", "quest_id": "quest-orla"},
    )
    assert o3.status_code == 200, o3.text
    assert o3.json()["domars_awarded"] == 150
    assert o3.json()["xp_awarded"] == 300
    assert (
        client.post(
            f"/api/campaign/{char_id}/spine-action",
            json={"action": "claim_npc_quest", "quest_id": "quest-orla"},
        ).status_code
        == 400
    )

    # Upgrade med_bay R1, solar_bench R1 -> R2, and watchtower R1 (total ranks = 5, Prosperity Tier 2)
    for fid in ("med_bay", "solar_bench", "solar_bench", "watchtower"):
        r = client.post(f"/api/campaign/{char_id}/haven-upgrade", json={"facility_id": fid})
        assert r.status_code == 200, r.text

    # Claim quest-vex Stages 1, 2, 3 -> Field Antidote, Medi-Kit, Cur-In Dose
    v1 = client.post(
        f"/api/campaign/{char_id}/spine-action",
        json={"action": "claim_npc_quest", "quest_id": "quest-vex"},
    )
    assert v1.status_code == 200, v1.text
    assert _item_qty(CharacterSheet.model_validate(v1.json()["character"]), "Field Antidote") >= 1

    v2 = client.post(
        f"/api/campaign/{char_id}/spine-action",
        json={"action": "claim_npc_quest", "quest_id": "quest-vex"},
    )
    assert v2.status_code == 200, v2.text
    assert _item_qty(CharacterSheet.model_validate(v2.json()["character"]), "Medi-Kit") >= 1

    v3 = client.post(
        f"/api/campaign/{char_id}/spine-action",
        json={"action": "claim_npc_quest", "quest_id": "quest-vex"},
    )
    assert v3.status_code == 200, v3.text
    assert _item_qty(CharacterSheet.model_validate(v3.json()["character"]), "Cur-In Dose") >= 1
    assert (
        client.post(
            f"/api/campaign/{char_id}/spine-action",
            json={"action": "claim_npc_quest", "quest_id": "quest-vex"},
        ).status_code
        == 400
    )

    # Seed relics_identified=1 for Rustjaw Stage 1, then claim Stages 1, 2, 3 -> Chemical & Solar Energy Cell
    cur = store.get_character(char_id)
    assert cur is not None
    stats = dict(cur.campaign_stats or {})
    stats["relics_identified"] = 1
    store.save_character(cur.model_copy(update={"campaign_stats": stats}))

    r1 = client.post(
        f"/api/campaign/{char_id}/spine-action",
        json={"action": "claim_npc_quest", "quest_id": "quest-rustjaw"},
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["domars_awarded"] == 70
    assert r1.json()["xp_awarded"] == 100

    r2 = client.post(
        f"/api/campaign/{char_id}/spine-action",
        json={"action": "claim_npc_quest", "quest_id": "quest-rustjaw"},
    )
    assert r2.status_code == 200, r2.text
    assert _item_qty(CharacterSheet.model_validate(r2.json()["character"]), "Chemical Energy Cell") >= 1

    r3 = client.post(
        f"/api/campaign/{char_id}/spine-action",
        json={"action": "claim_npc_quest", "quest_id": "quest-rustjaw"},
    )
    assert r3.status_code == 200, r3.text
    assert _item_qty(CharacterSheet.model_validate(r3.json()["character"]), "Solar Energy Cell") >= 1
    assert (
        client.post(
            f"/api/campaign/{char_id}/spine-action",
            json={"action": "claim_npc_quest", "quest_id": "quest-rustjaw"},
        ).status_code
        == 400
    )


def _setup_act3_explorer(
    client: TestClient,
    store: CharacterStore,
    game_data,
    *,
    name: str,
    intelligence: int = 15,
    domars: int = 1500,
    build_hearth: bool = True,
) -> str:
    attrs = Attributes(
        mental_strength=13,
        intelligence=intelligence,
        dexterity=14,
        charisma=14,
        constitution=14,
        physical_strength=14,
    )
    saved = store.save_character(_make_explorer(game_data, name=name, attributes=attrs, domars=domars))
    char_id = saved.id or ""
    assert client.post(f"/api/campaign/{char_id}/start", json={"title": f"{name} Run", "seed": 5}).status_code == 200
    for idx, sid in enumerate(("sector-7-shattered-spire", "bramble-verge", "rustbelt-deadlands")):
        _clear_sector_vault_and_return(client, store, char_id, sid, seed=100 + idx * 10)
    up_fac = "archive_hearth" if build_hearth else "watchtower"
    up_resp = client.post(f"/api/campaign/{char_id}/haven-upgrade", json={"facility_id": up_fac})
    assert up_resp.status_code == 200
    assert up_resp.json()["spine_status"]["act"] == 2
    dec = client.post(f"/api/campaign/{char_id}/spine-action", json={"action": "decrypt_signal"})
    assert dec.status_code == 200, dec.text
    assert dec.json()["spine_status"]["act"] == 3
    return char_id


def test_signal_triangulation_and_all_three_convergence_paths(isolated_env, game_data):
    client, store, _ = isolated_env

    # Low IN (10) & no archive_hearth -> decrypt fails even with 3 fragments; < 3 fragments fails too
    low_in_attrs = Attributes(
        mental_strength=12,
        intelligence=10,
        dexterity=12,
        charisma=12,
        constitution=12,
        physical_strength=12,
    )
    low_in = store.save_character(_make_explorer(game_data, name="Low IN", attributes=low_in_attrs, domars=1000))
    lid = low_in.id or ""
    assert client.post(f"/api/campaign/{lid}/start", json={"title": "Decrypt Guards", "seed": 2}).status_code == 200
    _clear_sector_vault_and_return(client, store, lid, "sector-7-shattered-spire", seed=15)
    assert client.post(f"/api/campaign/{lid}/haven-upgrade", json={"facility_id": "watchtower"}).status_code == 200

    # < 3 fragments -> HTTP 400
    assert (
        client.post(f"/api/campaign/{lid}/spine-action", json={"action": "decrypt_signal"}).status_code
        == 400
    )

    # Repeating Sector 7 does NOT duplicate Fragment #1
    _clear_sector_vault_and_return(client, store, lid, "sector-7-shattered-spire", seed=16)
    assert client.get(f"/api/campaign/{lid}").json()["spine_status"]["fragments_count"] == 1

    # Gather 2nd and 3rd distinct sector fragments; IN 10 + archive_hearth 0 -> HTTP 400
    _clear_sector_vault_and_return(client, store, lid, "bramble-verge", seed=25)
    _clear_sector_vault_and_return(client, store, lid, "old-metro-floodplain", seed=35)
    assert (
        client.post(f"/api/campaign/{lid}/spine-action", json={"action": "decrypt_signal"}).status_code
        == 400
    )

    # Stale expected_revision -> HTTP 409
    assert (
        client.post(
            f"/api/campaign/{lid}/spine-action",
            json={"action": "decrypt_signal", "expected_revision": 999},
        ).status_code
        == 409
    )

    # Upgrade archive_hearth to R1 -> decrypt now succeeds (+400 XP, +100 Domars, Act III)!
    assert client.post(f"/api/campaign/{lid}/haven-upgrade", json={"facility_id": "archive_hearth"}).status_code == 200
    before_dec = store.get_character(lid)
    assert before_dec is not None
    dec_ok = client.post(f"/api/campaign/{lid}/spine-action", json={"action": "decrypt_signal"})
    assert dec_ok.status_code == 200, dec_ok.text
    dec_body = dec_ok.json()
    assert dec_body["act_advanced"] is True
    assert dec_body["new_act"] == 3
    assert dec_body["xp_awarded"] == 400
    assert dec_body["domars_awarded"] == 100
    assert dec_body["character"]["xp"] == before_dec.xp + 400
    assert dec_body["character"]["domars"] == before_dec.domars + 100

    # Path 1: patron_alliance (rep < 15 fails 400; rep >= 15 succeeds +10 rep, +500 XP, omega_clearance=True)
    p1_id = _setup_act3_explorer(client, store, game_data, name="Patron Path")
    assert (
        client.post(
            f"/api/campaign/{p1_id}/spine-action",
            json={"action": "forge_convergence", "path": "patron_alliance"},
        ).status_code
        == 400
    )
    p1_char = store.get_character(p1_id)
    assert p1_char is not None
    p1_camp = get_active_campaign(p1_char)
    assert p1_camp is not None
    p1_camp["factions"]["reputation"]["brotherhood-of-thought"] = 18
    store.save_character(
        p1_char.model_copy(
            update={
                "solo_campaign": p1_camp,
                "faction_reputation": {"brotherhood-of-thought": 18},
            }
        )
    )
    p1_ok = client.post(
        f"/api/campaign/{p1_id}/spine-action",
        json={
            "action": "forge_convergence",
            "path": "patron_alliance",
            "alliance_id": "brotherhood-of-thought",
        },
    )
    assert p1_ok.status_code == 200, p1_ok.text
    assert p1_ok.json()["xp_awarded"] == 500
    assert p1_ok.json()["spine_status"]["act"] == 4
    assert p1_ok.json()["spine_status"]["omega_clearance"] is True
    assert p1_ok.json()["character"]["faction_reputation"]["brotherhood-of-thought"] == 28

    # Path 2: haven_coalition (Tier < 2 fails 400; Tier >= 2 succeeds, +500 XP, omega_clearance=True)
    p2_id = _setup_act3_explorer(client, store, game_data, name="Coalition Path")
    assert (
        client.post(
            f"/api/campaign/{p2_id}/spine-action",
            json={"action": "forge_convergence", "path": "haven_coalition"},
        ).status_code
        == 400
    )
    for fid in ("med_bay", "watchtower", "solar_bench", "robot_bay"):
        assert client.post(f"/api/campaign/{p2_id}/haven-upgrade", json={"facility_id": fid}).status_code == 200
    p2_ok = client.post(
        f"/api/campaign/{p2_id}/spine-action",
        json={"action": "forge_convergence", "path": "haven_coalition"},
    )
    assert p2_ok.status_code == 200, p2_ok.text
    assert p2_ok.json()["xp_awarded"] == 500
    assert p2_ok.json()["spine_status"]["act"] == 4
    assert p2_ok.json()["spine_status"]["omega_clearance"] is True

    # Path 3a: clock_sabotage paid (150 Domars when no clock disrupted)
    p3a_id = _setup_act3_explorer(client, store, game_data, name="Sabotage Paid", domars=1500)
    domars_before = store.get_character(p3a_id).domars
    p3a_ok = client.post(
        f"/api/campaign/{p3a_id}/spine-action",
        json={"action": "forge_convergence", "path": "clock_sabotage"},
    )
    assert p3a_ok.status_code == 200, p3a_ok.text
    assert p3a_ok.json()["xp_awarded"] == 500
    assert p3a_ok.json()["spine_status"]["act"] == 4
    assert p3a_ok.json()["spine_status"]["omega_clearance"] is True
    assert p3a_ok.json()["character"]["domars"] == domars_before - 150

    # Path 3b: clock_sabotage FREE (0 Domars after disrupting a Faction Clock!)
    p3b_id = _setup_act3_explorer(client, store, game_data, name="Sabotage Free", domars=1500)
    p3b_char = store.get_character(p3b_id)
    assert p3b_char is not None
    p3b_camp = get_active_campaign(p3b_char)
    assert p3b_camp is not None
    p3b_camp["factions"]["clocks"]["iron-society-blockade"]["segments"] = 2
    p3b_camp["factions"]["clocks"]["iron-society-blockade"]["status"] = "active"
    store.save_character(p3b_char.model_copy(update={"solo_campaign": p3b_camp}))
    disrupt = client.post(
        f"/api/campaign/{p3b_id}/clock-action",
        json={"clock_id": "iron-society-blockade", "action": "disrupt"},
    )
    assert disrupt.status_code == 200, disrupt.text
    domars_after_disrupt = disrupt.json()["character"]["domars"]
    p3b_ok = client.post(
        f"/api/campaign/{p3b_id}/spine-action",
        json={"action": "forge_convergence", "path": "clock_sabotage"},
    )
    assert p3b_ok.status_code == 200, p3b_ok.text
    assert p3b_ok.json()["xp_awarded"] == 500
    assert p3b_ok.json()["spine_status"]["act"] == 4
    assert p3b_ok.json()["spine_status"]["omega_clearance"] is True
    assert p3b_ok.json()["character"]["domars"] == domars_after_disrupt


def test_starport_omega_apocalypse_core_finale_vault_delve(isolated_env, game_data):
    client, store, _ = isolated_env

    # 1. Act I without omega_clearance must NOT trigger apocalypse_core_finale
    act1_char = store.save_character(_make_explorer(game_data, name="Early Omega Scout"))
    a1_id = act1_char.id or ""
    assert client.post(f"/api/campaign/{a1_id}/start", json={"title": "Act I Guard", "seed": 4}).status_code == 200
    placed_a1 = _place_on_vault_hex(store, a1_id, game_data, "starport-omega-deadzone", seed=41)
    early_res, _ = start_vault_delve(game_data, placed_a1, rng=random.Random(42))
    assert early_res["delve"].get("is_finale_vault", False) is False
    assert early_res["delve"].get("archetype_id") != "apocalypse_core_finale"

    # 2. Act IV WITH omega_clearance triggers bespoke Starport Omega: The Apocalypse Core!
    f_id = _setup_act3_explorer(client, store, game_data, name="Omega Breaker", domars=1500)
    forge = client.post(
        f"/api/campaign/{f_id}/spine-action",
        json={"action": "forge_convergence", "path": "clock_sabotage"},
    )
    assert forge.status_code == 200, forge.text
    assert forge.json()["spine_status"]["omega_clearance"] is True

    # World Codex flags starport-omega-deadzone with is_finale_sector=True
    codex = client.get(f"/api/world/codex?char_id={f_id}")
    assert codex.status_code == 200
    omega_sec = next(s for s in codex.json()["sectors"] if s["id"] == "starport-omega-deadzone")
    assert omega_sec["is_finale_sector"] is True

    placed_f = _place_on_vault_hex(store, f_id, game_data, "starport-omega-deadzone", seed=77)
    delve_start, cur = start_vault_delve(game_data, placed_f, rng=random.Random(78))
    delve = delve_start["delve"]
    assert delve["is_finale_vault"] is True
    assert delve["archetype_id"] == "apocalypse_core_finale"
    assert delve["title"] == "Starport Omega: The Apocalypse Core"

    # R1 offers omega_bypass
    r1_ids = [c["id"] for c in delve["rooms"][0]["choices"]]
    assert "omega_bypass" in r1_ids
    r1_res, cur = perform_vault_delve_action(game_data, cur, "omega_bypass", rng=random.Random(1))
    assert r1_res["outcome"] == "room_cleared"

    # R2 offers omega_lore_decode; stage_id=5 tech_override auto-passes R2..R4 deterministically
    r2_ids = [c["id"] for c in r1_res["delve"]["rooms"][1]["choices"]]
    assert "omega_lore_decode" in r2_ids
    r2_res, cur = perform_vault_delve_action(game_data, cur, "tech_override", rng=random.Random(2))
    assert r2_res["outcome"] == "room_cleared"

    r3_res, cur = perform_vault_delve_action(game_data, cur, "tech_override", rng=random.Random(3))
    assert r3_res["outcome"] == "room_cleared"

    r4_res, cur = perform_vault_delve_action(game_data, cur, "tech_override", rng=random.Random(4))
    assert r4_res["completed"] is True
    assert r4_res["xp_awarded"] >= 1000
    assert r4_res["delve_summary"]["finale_unlocked_now"] is True
    assert r4_res["delve_summary"]["is_finale_vault"] is True

    # Guaranteed Chart C cloaked relic awarded in Room 4
    chart_c_relics = [
        item
        for item in cur.inventory
        if item.relic_chart == "C" and item.relic_examined is False and item.relic_artifact_id
    ]
    assert len(chart_c_relics) >= 1

    spine_after = get_campaign_spine_status(cur)
    assert spine_after is not None
    assert spine_after["finale_vault_cleared"] is True
    assert spine_after["finale_completed"] is False


def _prepare_finale_ready_explorer(
    client: TestClient,
    store: CharacterStore,
    game_data,
    *,
    name: str,
) -> str:
    char_id = _setup_act3_explorer(client, store, game_data, name=name, domars=1500)
    assert (
        client.post(
            f"/api/campaign/{char_id}/spine-action",
            json={"action": "forge_convergence", "path": "clock_sabotage"},
        ).status_code
        == 200
    )
    placed = _place_on_vault_hex(store, char_id, game_data, "starport-omega-deadzone", seed=90)
    _, cur = start_vault_delve(game_data, placed, rng=random.Random(91))
    for choice_id in ("omega_bypass", "tech_override", "tech_override", "tech_override"):
        _, cur = perform_vault_delve_action(game_data, cur, choice_id, rng=random.Random(92))
    store.save_character(cur)
    return char_id


def test_all_three_finale_epilogues_and_end_campaign_title_survival(isolated_env, game_data):
    client, store, _ = isolated_env

    # 1. seal_core -> "Warden of the 2322 Seal", rolls back hostile/ambitious clocks by -2
    s_id = _prepare_finale_ready_explorer(client, store, game_data, name="Seal Victor")
    pre_choices = client.get(f"/api/campaign/{s_id}").json()["spine_status"]["finale_choices"]
    assert len(pre_choices) == 3
    for fc in pre_choices:
        assert fc["image_url"] == EPILOGUE_SCENE_IMAGES[fc["choice"]]

    s_char = store.get_character(s_id)
    assert s_char is not None
    s_camp = get_active_campaign(s_char)
    assert s_camp is not None
    s_camp["factions"]["clocks"]["iron-society-blockade"]["segments"] = 4
    s_camp["factions"]["clocks"]["iron-society-blockade"]["status"] = "active"
    s_camp["factions"]["clocks"]["restorationist-archive-dig"]["segments"] = 3
    s_camp["factions"]["clocks"]["restorationist-archive-dig"]["status"] = "active"
    s_camp["factions"]["clocks"]["brotherhood-relay-accord"]["segments"] = 3
    s_camp["factions"]["clocks"]["brotherhood-relay-accord"]["status"] = "active"
    store.save_character(s_char.model_copy(update={"solo_campaign": s_camp}))

    seal_resp = client.post(
        f"/api/campaign/{s_id}/spine-action",
        json={"action": "resolve_finale", "finale_choice": "seal_core"},
    )
    assert seal_resp.status_code == 200, seal_resp.text
    seal_body = seal_resp.json()
    assert seal_body["xp_awarded"] == 1000
    assert seal_body["spine_status"]["epilogue"]["victor_title"] == "Warden of the 2322 Seal"
    assert seal_body["spine_status"]["epilogue"]["image_url"] == "/assets/images/scenes/epilogue-seal-core.webp"
    assert "Warden of the 2322 Seal" in seal_body["character"]["explorer_titles"]
    clocks_after = seal_body["campaign"]["factions"]["clocks"]
    assert clocks_after["iron-society-blockade"]["segments"] == 2
    assert clocks_after["restorationist-archive-dig"]["segments"] == 1
    assert clocks_after["brotherhood-relay-accord"]["segments"] == 3  # cooperative clock untouched

    # 2. patron_handover -> "Herald of the New Order", +35 alliance rep
    p_id = _prepare_finale_ready_explorer(client, store, game_data, name="Patron Victor")
    p_char = store.get_character(p_id)
    assert p_char is not None
    p_camp = get_active_campaign(p_char)
    assert p_camp is not None
    p_camp["factions"]["patron_alliance_id"] = "the-archivists"
    p_camp["factions"]["reputation"]["the-archivists"] = 20
    store.save_character(
        p_char.model_copy(
            update={"solo_campaign": p_camp, "faction_reputation": {"the-archivists": 20}}
        )
    )
    pat_resp = client.post(
        f"/api/campaign/{p_id}/spine-action",
        json={"action": "resolve_finale", "finale_choice": "patron_handover"},
    )
    assert pat_resp.status_code == 200, pat_resp.text
    pat_body = pat_resp.json()
    assert pat_body["xp_awarded"] == 1000
    assert pat_body["spine_status"]["epilogue"]["victor_title"] == "Herald of the New Order"
    assert pat_body["spine_status"]["epilogue"]["image_url"] == "/assets/images/scenes/epilogue-patron-handover.webp"
    assert "Herald of the New Order" in pat_body["character"]["explorer_titles"]
    assert pat_body["character"]["faction_reputation"]["the-archivists"] == 55

    # 3. haven_broadcast -> "Architect of the Dawn", upgrades 2 lowest Haven facilities
    h_id = _prepare_finale_ready_explorer(client, store, game_data, name="Haven Victor")
    ranks_before = sum(get_active_campaign(store.get_character(h_id))["haven_upgrades"].values())
    hav_resp = client.post(
        f"/api/campaign/{h_id}/spine-action",
        json={"action": "resolve_finale", "finale_choice": "haven_broadcast"},
    )
    assert hav_resp.status_code == 200, hav_resp.text
    hav_body = hav_resp.json()
    assert hav_body["xp_awarded"] == 1000
    assert hav_body["spine_status"]["epilogue"]["victor_title"] == "Architect of the Dawn"
    assert hav_body["spine_status"]["epilogue"]["image_url"] == "/assets/images/scenes/epilogue-haven-broadcast.webp"
    assert "Architect of the Dawn" in hav_body["character"]["explorer_titles"]
    ranks_after = sum(hav_body["campaign"]["haven_upgrades"].values())
    assert ranks_after == ranks_before + 2

    # Legacy saved spine["epilogue"] missing image_url backfills automatically
    legacy_sheet = store.get_character(h_id)
    assert legacy_sheet is not None
    legacy_camp = dict(legacy_sheet.solo_campaign or {})
    legacy_spine = dict(legacy_camp.get("spine") or {})
    legacy_epilogue = dict(legacy_spine.get("epilogue") or {})
    legacy_epilogue.pop("image_url", None)
    legacy_spine["epilogue"] = legacy_epilogue
    legacy_camp["spine"] = legacy_spine
    legacy_sheet = legacy_sheet.model_copy(update={"solo_campaign": legacy_camp})
    assert get_active_campaign(legacy_sheet)["spine"]["epilogue"]["image_url"] == (
        "/assets/images/scenes/epilogue-haven-broadcast.webp"
    )
    assert get_campaign_spine_status(legacy_sheet)["epilogue"]["image_url"] == (
        "/assets/images/scenes/epilogue-haven-broadcast.webp"
    )

    # Repeat resolve_finale returns HTTP 400
    assert (
        client.post(
            f"/api/campaign/{h_id}/spine-action",
            json={"action": "resolve_finale", "finale_choice": "seal_core"},
        ).status_code
        == 400
    )

    # End Campaign wipes solo_campaign, epilogue, omega_clearance, signal_fragments, factions,
    # and Haven upgrades while keeping permanent Victor Title in explorer_titles!
    end_resp = client.post(f"/api/campaign/{h_id}/end", json={"reason": "Victory complete"})
    assert end_resp.status_code == 200, end_resp.text
    after_end = end_resp.json()["character"]
    assert after_end["solo_campaign"] is None
    assert after_end["faction_reputation"] == {}
    assert "Architect of the Dawn" in after_end["explorer_titles"]

    post_status = client.get(f"/api/campaign/{h_id}").json()
    assert post_status["active"] is False
    assert post_status["spine_status"] is None
    assert post_status["faction_clocks"] == []
    assert all(f["rank"] == 0 for f in post_status["facility_catalog"])
