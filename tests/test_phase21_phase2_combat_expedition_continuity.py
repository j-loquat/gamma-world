"""Phase 21 tests: Phase 2 Combat, Expedition, Survival & Companion Continuity Invariants.

Verifies every Phase 2 backend invariant using strictly isolated ``tmp_path`` stores:
1. /api/expedition/combat-return enforces expedition_id, encounter_id, combat_id,
   combat-eligible pending_event, and HTTP 409 duplicate/stale rejection.
2. Atomic /api/combat/aftermath sync_expedition_outcome resolves encounter in one save
   and isolates stale expedition conflicts without corrupting the active expedition.
3. Fallen explorers after watch-rollover death are blocked from Vault breach, scavenging,
   and campfire actions (and watch-rollover death during scavenge grants no loot).
4. Stasis blocks start/travel/scavenge/camp/campfire/non-dismiss choices, always allows
   exiting stasis (no soft-lock), and clears field-bunker stasis when ending away from Haven.
5. Destroyed robots (custom Workshop, official archetypes, released companions) can never
   be resurrected, and custom Workshop robots enforce single-owner exclusivity.
6. Zero-step expeditions never inflate completed_sectors/expeditions_completed or bypass
   Shaman Orla's lore cooldown.
"""

from __future__ import annotations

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
from app.engine.expedition import hex_distance
from app.server.app import create_app
from app.server.config import APP_ROOT, REPO_ROOT, Settings


@pytest.fixture()
def isolated_client(tmp_path: Path) -> TestClient:
    settings = Settings(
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
    app = create_app(settings)
    with TestClient(app) as client:
        yield client


def _make_explorer(
    *,
    name: str = "Tala Vanguard",
    cn: int = 10,
    dx: int = 14,
    ch: int = 13,
    stage_id: int = 5,
    max_hp: int = 40,
    current_hp: int = 40,
    domars: int = 200,
    xp: int = 0,
    inventory: list[InventoryItem] | None = None,
) -> CharacterSheet:
    return CharacterSheet(
        name=name,
        character_type=CharacterType.PSH,
        stage_id=stage_id,
        attributes=Attributes(
            mental_strength=12,
            intelligence=14,
            dexterity=dx,
            charisma=ch,
            constitution=cn,
            physical_strength=14,
        ),
        modifiers=DerivedModifiers(
            psh_robot_recognition=True,
        ),
        max_hp=max_hp,
        current_hp=current_hp,
        armor_class=7,
        xp=xp,
        domars=domars,
        inventory=inventory or [],
    )


def _save_explorer(client: TestClient, sheet: CharacterSheet) -> dict[str, Any]:
    resp = client.post(
        "/api/characters",
        json={"character": sheet.model_dump(mode="json")},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _combat_event(enc_id: str, slug: str = "badder", name: str = "Badder") -> dict[str, Any]:
    return {
        "id": enc_id,
        "event_type": "encounter",
        "title": f"Encounter: {name}",
        "creature_slug": slug,
        "creature_name": name,
        "resolved": False,
        "choices": [
            {"id": "fight_arena", "label": "Fight in Combat Arena", "style": "danger"},
        ],
    }


def _find_adjacent_hex(exp: dict[str, Any], target_q: int, target_r: int) -> dict[str, Any]:
    return next(
        h
        for h in exp["hexes"]
        if hex_distance(int(h["q"]), int(h["r"]), target_q, target_r) == 1
    )


def _build_and_save_custom_robot(client: TestClient, name: str = "Aegis Test Unit") -> dict[str, Any]:
    catalog = client.get("/api/workshop/robots").json()
    checklist = catalog["design_checklist"]
    build_resp = client.post(
        "/api/workshop/robots/build",
        json={
            "name": name,
            "power_source": checklist["power_sources"]["primary"][0]["name"],
            "sensors": [checklist["sensors"][0]["name"]],
            "control_mode": checklist["control"][0]["name"],
            "construction": [checklist["construction"][0]["name"]],
            "movement_kph": 20,
            "weapons": [],
            "security_stage": 1,
            "seed": 42,
        },
    )
    assert build_resp.status_code == 200, build_resp.text
    save_resp = client.post(
        "/api/workshop/saved",
        json={"kind": "robot", "data": build_resp.json(), "name": name},
    )
    assert save_resp.status_code == 200, save_resp.text
    return save_resp.json()


# ---------------------------------------------------------------------------
# 1. Combat-return 409 Guards (Duplicate, Non-Combat, Stale Exp/Encounter)
# ---------------------------------------------------------------------------


def test_expedition_combat_return_rejects_duplicate_unrelated_and_stale_expedition_409(
    isolated_client: TestClient,
) -> None:
    hero = _save_explorer(isolated_client, _make_explorer(name="Strict Return"))
    char_id = hero["id"]

    # Start Expedition 1 and attach enc-1
    start1 = isolated_client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": "Rustbelt Deadlands", "seed": 111},
    )
    assert start1.status_code == 200, start1.text
    exp1 = start1.json()["expedition"]
    exp1_id = exp1["expedition_id"]
    assert exp1_id

    exp1["pending_event"] = _combat_event("enc-1", "badder", "Badder")
    assert (
        isolated_client.put(f"/api/characters/{char_id}", json={"expedition_state": exp1}).status_code
        == 200
    )

    # First victory return succeeds (200) and adds exactly 1 journal entry
    journal_before = len(isolated_client.get(f"/api/characters/{char_id}").json()["campaign_journal"])
    win1 = isolated_client.post(
        "/api/expedition/combat-return",
        json={
            "char_id": char_id,
            "outcome": "victory",
            "creature_name": "Badder",
            "xp_awarded": 100,
            "expedition_id": exp1_id,
            "encounter_id": "enc-1",
            "combat_id": "cbt-1",
            "seed": 1,
        },
    )
    assert win1.status_code == 200, win1.text
    journal_after_win1 = len(win1.json()["character"]["campaign_journal"])
    assert journal_after_win1 == journal_before + 1

    # Duplicate victory return with SAME IDs -> HTTP 409, zero extra journal entries
    dup_same = isolated_client.post(
        "/api/expedition/combat-return",
        json={
            "char_id": char_id,
            "outcome": "victory",
            "creature_name": "Badder",
            "xp_awarded": 100,
            "expedition_id": exp1_id,
            "encounter_id": "enc-1",
            "combat_id": "cbt-1",
            "seed": 2,
        },
    )
    assert dup_same.status_code == 409

    # Duplicate victory return OMITTING encounter_id and combat_id -> STILL HTTP 409
    dup_omitted = isolated_client.post(
        "/api/expedition/combat-return",
        json={
            "char_id": char_id,
            "outcome": "victory",
            "creature_name": "Badder",
            "xp_awarded": 100,
            "seed": 3,
        },
    )
    assert dup_omitted.status_code == 409
    assert (
        len(isolated_client.get(f"/api/characters/{char_id}").json()["campaign_journal"])
        == journal_after_win1
    )

    # Non-combat pending_event (vault_objective) rejects combat-return with HTTP 409
    exp1_vault = isolated_client.get(f"/api/expedition/{char_id}").json()["expedition"]
    exp1_vault["pending_event"] = {
        "id": "evt-vault-unrelated",
        "event_type": "vault_objective",
        "title": "Ancient Vault Spire",
        "resolved": False,
        "choices": [
            {"id": "breach_vault", "label": "Breach Ancient Vault", "style": "primary"},
        ],
    }
    assert (
        isolated_client.put(
            f"/api/characters/{char_id}",
            json={"expedition_state": exp1_vault},
        ).status_code
        == 200
    )
    vault_conflict = isolated_client.post(
        "/api/expedition/combat-return",
        json={
            "char_id": char_id,
            "outcome": "victory",
            "creature_name": "Badder",
            "xp_awarded": 500,
            "expedition_id": exp1_id,
            "encounter_id": "evt-vault-unrelated",
            "combat_id": "cbt-vault-bad",
        },
    )
    assert vault_conflict.status_code == 409
    after_vault_conflict = isolated_client.get(f"/api/characters/{char_id}").json()
    assert after_vault_conflict["expedition_state"]["objective_completed"] is False
    assert after_vault_conflict["expedition_state"]["pending_event"]["event_type"] == "vault_objective"
    assert after_vault_conflict["xp"] == 0

    # End Expedition 1 and launch Expedition 2 (distinct expedition_id)
    assert isolated_client.post("/api/expedition/end", json={"char_id": char_id, "seed": 4}).status_code == 200
    start2 = isolated_client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": "Bramble Verge", "seed": 222},
    )
    assert start2.status_code == 200, start2.text
    exp2 = start2.json()["expedition"]
    exp2_id = exp2["expedition_id"]
    assert exp2_id != exp1_id

    exp2["pending_event"] = _combat_event("enc-2", "hopper", "Hopper")
    assert (
        isolated_client.put(f"/api/characters/{char_id}", json={"expedition_state": exp2}).status_code
        == 200
    )

    # Stale defeat return referencing Expedition 1 -> HTTP 409, Expedition 2 stays active!
    stale_exp_defeat = isolated_client.post(
        "/api/expedition/combat-return",
        json={
            "char_id": char_id,
            "outcome": "defeat",
            "creature_name": "Badder",
            "expedition_id": exp1_id,
            "encounter_id": "enc-2",
            "combat_id": "cbt-stale-exp1",
        },
    )
    assert stale_exp_defeat.status_code == 409
    exp2_check = isolated_client.get(f"/api/expedition/{char_id}").json()
    assert exp2_check["has_expedition"] is True
    assert exp2_check["expedition"]["expedition_id"] == exp2_id

    # Stale encounter return referencing enc-1 on Expedition 2 -> HTTP 409, enc-2 stays pending!
    stale_enc = isolated_client.post(
        "/api/expedition/combat-return",
        json={
            "char_id": char_id,
            "outcome": "victory",
            "creature_name": "Hopper",
            "expedition_id": exp2_id,
            "encounter_id": "enc-1",
            "combat_id": "cbt-stale-enc1",
        },
    )
    assert stale_enc.status_code == 409
    enc2_after = isolated_client.get(f"/api/expedition/{char_id}").json()["expedition"]["pending_event"]
    assert enc2_after["id"] == "enc-2"
    assert enc2_after["resolved"] is False


# ---------------------------------------------------------------------------
# 2. Atomic /api/combat/aftermath Expedition Sync & Conflict Isolation
# ---------------------------------------------------------------------------


def test_atomic_combat_aftermath_expedition_sync_and_conflict_isolation(
    isolated_client: TestClient,
) -> None:
    hero = _save_explorer(isolated_client, _make_explorer(name="Atomic Fighter", xp=0))
    char_id = hero["id"]

    start1 = isolated_client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": "Sector 7: The Shattered Spire", "seed": 301},
    )
    assert start1.status_code == 200
    exp1 = start1.json()["expedition"]
    exp1_id = exp1["expedition_id"]
    exp1["pending_event"] = _combat_event("enc-atom-1", "badder", "Badder")
    assert (
        isolated_client.put(f"/api/characters/{char_id}", json={"expedition_state": exp1}).status_code
        == 200
    )

    atom = isolated_client.post(
        "/api/combat/aftermath",
        json={
            "char_id": char_id,
            "combat_id": "cbt-atom-1",
            "expedition_id": exp1_id,
            "encounter_id": "enc-atom-1",
            "sync_expedition_outcome": "victory",
            "creature_name": "Badder",
            "defeated_max_hps": [25],
            "remaining_hp": 32,
            "roll_salvage": True,
            "save_to_character": True,
            "seed": 17,
        },
    )
    assert atom.status_code == 200, atom.text
    abody = atom.json()
    assert abody["expedition_return_synced"] is True
    assert abody["xp_awarded"] > 0
    assert abody["character"]["xp"] == abody["xp_awarded"]
    saved_exp1 = abody["character"]["expedition_state"]
    assert saved_exp1["pending_event"]["resolved"] is True
    assert "cbt-atom-1" in saved_exp1["resolved_combat_ids"]
    assert "enc-atom-1" in saved_exp1["resolved_encounter_ids"]

    # Follow-up /combat-return for the same encounter must be rejected with HTTP 409
    followup = isolated_client.post(
        "/api/expedition/combat-return",
        json={
            "char_id": char_id,
            "outcome": "victory",
            "creature_name": "Badder",
            "expedition_id": exp1_id,
            "encounter_id": "enc-atom-1",
            "combat_id": "cbt-atom-1",
        },
    )
    assert followup.status_code == 409

    # Fresh Expedition 2: stale expedition_id in aftermath still grants XP, never touches enc-2
    assert isolated_client.post("/api/expedition/end", json={"char_id": char_id, "seed": 20}).status_code == 200
    start2 = isolated_client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": "Cinder Ridge Sector", "seed": 302},
    )
    assert start2.status_code == 200
    exp2 = start2.json()["expedition"]
    exp2["pending_event"] = _combat_event("enc-2", "hopper", "Hopper")
    assert (
        isolated_client.put(f"/api/characters/{char_id}", json={"expedition_state": exp2}).status_code
        == 200
    )
    xp_before_stale = isolated_client.get(f"/api/characters/{char_id}").json()["xp"]

    stale_atom = isolated_client.post(
        "/api/combat/aftermath",
        json={
            "char_id": char_id,
            "combat_id": "cbt-stale-2",
            "expedition_id": "exp-stale",
            "encounter_id": "enc-2",
            "sync_expedition_outcome": "victory",
            "creature_name": "Old Foe",
            "defeated_max_hps": [20],
            "remaining_hp": 30,
            "roll_salvage": False,
            "save_to_character": True,
            "seed": 19,
        },
    )
    assert stale_atom.status_code == 200, stale_atom.text
    sbody = stale_atom.json()
    assert sbody["expedition_return_synced"] is False
    assert isinstance(sbody.get("expedition_return_conflict"), str)
    assert len(sbody["expedition_return_conflict"]) > 0
    assert sbody["character"]["xp"] == xp_before_stale + sbody["xp_awarded"]
    enc2_after = sbody["character"]["expedition_state"]["pending_event"]
    assert enc2_after["id"] == "enc-2"
    assert enc2_after["resolved"] is False


# ---------------------------------------------------------------------------
# 3. Fallen Explorer Guards After Watch-Rollover Death
# ---------------------------------------------------------------------------


def test_fallen_explorer_blocked_from_vault_scavenge_and_campfire_after_watch_rollover(
    isolated_client: TestClient,
) -> None:
    hero = _save_explorer(isolated_client, _make_explorer(name="Doomed Scout", cn=6, max_hp=40, current_hp=40, xp=0))
    char_id = hero["id"]

    start = isolated_client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": "Glass Crater Basin", "seed": 404},
    )
    assert start.status_code == 200
    exp = start.json()["expedition"]
    vault = next(h for h in exp["hexes"] if h["poi"] == "vault_objective")
    adj = _find_adjacent_hex(exp, int(vault["q"]), int(vault["r"]))

    # Inflict real lethal poison (Intensity 18 vs CN 6 -> D, 2-round lethal_pending window)
    poison_resp = isolated_client.post(
        "/api/expedition/survival/poison",
        json={"char_id": char_id, "intensity": 18, "source": "Serf Viper Fang", "seed": 5},
    )
    assert poison_resp.status_code == 200
    assert poison_resp.json()["outcome"] == "death_window"
    lethal_hazards = poison_resp.json()["character"]["active_hazards"]

    # Place explorer adjacent to vault_objective at watch=6 so next travel triggers Day 2 rollover death
    exp_ready = {
        **exp,
        "current_q": adj["q"],
        "current_r": adj["r"],
        "watch": 6,
        "watch_label": "Night",
        "pending_event": None,
    }
    assert (
        isolated_client.put(
            f"/api/characters/{char_id}",
            json={"expedition_state": exp_ready, "active_hazards": lethal_hazards},
        ).status_code
        == 200
    )

    travel_die = isolated_client.post(
        "/api/expedition/travel",
        json={"char_id": char_id, "target_q": vault["q"], "target_r": vault["r"], "seed": 7},
    )
    assert travel_die.status_code == 200, travel_die.text
    tbody = travel_die.json()
    assert tbody["expedition"]["day"] == 2
    assert tbody["character"]["current_hp"] == 0
    assert tbody["event"]["resolved"] is True
    assert tbody["event"]["event_type"] == "poison"
    assert not any(c.get("id") == "breach_vault" for c in tbody["event"].get("choices", []))

    # Fallen explorer cannot scavenge or trigger campfire moments
    assert isolated_client.post("/api/expedition/scavenge", json={"char_id": char_id}).status_code == 400
    assert (
        isolated_client.post(
            "/api/expedition/campfire-moment",
            json={"char_id": char_id, "mode": "reflect"},
        ).status_code
        == 400
    )

    # Even if a breach_vault choice is injected while fallen, resolve-choice returns HTTP 400
    exp_fallen_vault = {
        **tbody["expedition"],
        "pending_event": {
            "id": "evt-fallen-vault",
            "event_type": "vault_objective",
            "title": "Ancient Vault Spire",
            "resolved": False,
            "choices": [
                {"id": "breach_vault", "label": "Breach Ancient Vault", "style": "primary"},
            ],
        },
    }
    assert (
        isolated_client.put(
            f"/api/characters/{char_id}",
            json={"expedition_state": exp_fallen_vault},
        ).status_code
        == 200
    )
    breach_blocked = isolated_client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": char_id, "choice_id": "breach_vault", "seed": 9},
    )
    assert breach_blocked.status_code == 400
    after_blocked = isolated_client.get(f"/api/characters/{char_id}").json()
    assert after_blocked["xp"] == 0
    assert not any(
        it["name"].startswith("Unidentified Ancient Relic") for it in after_blocked["inventory"]
    )

    # Watch-rollover death DURING scavenge awards zero loot and leaves hex unscavenged
    scav_hero = _save_explorer(
        isolated_client,
        _make_explorer(name="Scav Victim", cn=6, max_hp=40, current_hp=40, domars=50, xp=0),
    )
    sid = scav_hero["id"]
    s_start = isolated_client.post(
        "/api/expedition/start",
        json={"char_id": sid, "sector_name": "Bramble Verge", "seed": 505},
    )
    assert s_start.status_code == 200
    s_exp = s_start.json()["expedition"]
    wild_hex = next(
        h
        for h in s_exp["hexes"]
        if str(h.get("poi") or "") != "settlement" and not h.get("scavenged")
    )
    s_poison = isolated_client.post(
        "/api/expedition/survival/poison",
        json={"char_id": sid, "intensity": 18, "source": "Marsh Adder", "seed": 11},
    )
    assert s_poison.json()["outcome"] == "death_window"
    s_ready = {
        **s_exp,
        "current_q": wild_hex["q"],
        "current_r": wild_hex["r"],
        "watch": 6,
        "watch_label": "Night",
        "pending_event": None,
    }
    assert (
        isolated_client.put(
            f"/api/characters/{sid}",
            json={
                "expedition_state": s_ready,
                "active_hazards": s_poison.json()["character"]["active_hazards"],
            },
        ).status_code
        == 200
    )
    scav_die = isolated_client.post(
        "/api/expedition/scavenge",
        json={"char_id": sid, "seed": 12},
    )
    assert scav_die.status_code == 200, scav_die.text
    sbody = scav_die.json()
    assert sbody["character"]["current_hp"] == 0
    assert sbody["character"]["domars"] == 50
    assert sbody["character"]["inventory"] == []
    assert sbody["event"]["resolved"] is True
    hex_after = next(
        h
        for h in sbody["expedition"]["hexes"]
        if h["q"] == wild_hex["q"] and h["r"] == wild_hex["r"]
    )
    assert hex_after["scavenged"] is False


# ---------------------------------------------------------------------------
# 4. Stasis Blocks Field Actions, Always Allows Exit & Clears on Bunker Evac
# ---------------------------------------------------------------------------


def test_stasis_blocks_travel_and_field_actions_but_always_allows_exit_and_clears_on_bunker_evac(
    isolated_client: TestClient,
) -> None:
    hero = _save_explorer(isolated_client, _make_explorer(name="Stasis Drifter"))
    char_id = hero["id"]

    # Enter stasis at Haven -> launching expedition is blocked (HTTP 400)
    enter_haven = isolated_client.post(
        "/api/expedition/survival/medical",
        json={"char_id": char_id, "device_mode": "stasis_chamber"},
    )
    assert enter_haven.status_code == 200
    assert enter_haven.json()["in_stasis"] is True
    assert (
        isolated_client.post("/api/expedition/start", json={"char_id": char_id, "seed": 606}).status_code
        == 400
    )

    # Exit stasis at Haven -> launching expedition succeeds (200)
    exit_haven = isolated_client.post(
        "/api/expedition/survival/medical",
        json={"char_id": char_id, "device_mode": "stasis_chamber"},
    )
    assert exit_haven.status_code == 200
    assert exit_haven.json()["in_stasis"] is False

    start = isolated_client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": "Sector 7: The Shattered Spire", "seed": 606},
    )
    assert start.status_code == 200
    exp = start.json()["expedition"]
    bunker = next(h for h in exp["hexes"] if h["poi"] == "medical_bunker")
    non_med = next(
        h
        for h in exp["hexes"]
        if str(h.get("poi") or "") not in ("settlement", "medical_bunker")
    )
    adj_to_bunker = _find_adjacent_hex(exp, int(bunker["q"]), int(bunker["r"]))

    # Move onto medical_bunker with an active medical_bunker event & enter stasis
    exp_bunker = {
        **exp,
        "current_q": bunker["q"],
        "current_r": bunker["r"],
        "pending_event": {
            "id": "evt-bunker-stasis",
            "event_type": "medical_bunker",
            "title": "Ancient Medical Bunker",
            "resolved": False,
            "choices": [
                {"id": "use_rejuv_bay", "label": "Enter Rejuv-Chamber", "style": "primary"},
                {"id": "dismiss", "label": "Hold Back", "style": "secondary"},
            ],
        },
    }
    assert (
        isolated_client.put(f"/api/characters/{char_id}", json={"expedition_state": exp_bunker}).status_code
        == 200
    )
    enter_bunker = isolated_client.post(
        "/api/expedition/survival/medical",
        json={"char_id": char_id, "device_mode": "stasis_chamber"},
    )
    assert enter_bunker.status_code == 200
    assert enter_bunker.json()["in_stasis"] is True

    # All field actions + non-dismiss resolve-choice are blocked while suspended in stasis
    assert (
        isolated_client.post(
            "/api/expedition/travel",
            json={"char_id": char_id, "target_q": adj_to_bunker["q"], "target_r": adj_to_bunker["r"]},
        ).status_code
        == 400
    )
    assert isolated_client.post("/api/expedition/scavenge", json={"char_id": char_id}).status_code == 400
    assert isolated_client.post("/api/expedition/camp", json={"char_id": char_id}).status_code == 400
    assert (
        isolated_client.post(
            "/api/expedition/campfire-moment",
            json={"char_id": char_id, "mode": "reflect"},
        ).status_code
        == 400
    )
    assert (
        isolated_client.post(
            "/api/expedition/resolve-choice",
            json={"char_id": char_id, "choice_id": "use_rejuv_bay"},
        ).status_code
        == 400
    )

    # Legacy explorer on non-medical hex while already in stasis can STILL exit (no soft-lock!)
    exp_non_med = {**exp_bunker, "current_q": non_med["q"], "current_r": non_med["r"]}
    assert (
        isolated_client.put(f"/api/characters/{char_id}", json={"expedition_state": exp_non_med}).status_code
        == 200
    )
    exit_non_med = isolated_client.post(
        "/api/expedition/survival/medical",
        json={"char_id": char_id, "device_mode": "stasis_chamber"},
    )
    assert exit_non_med.status_code == 200
    assert exit_non_med.json()["in_stasis"] is False

    # Entering stasis on a non-medical hex is still blocked (HTTP 400)
    enter_non_med = isolated_client.post(
        "/api/expedition/survival/medical",
        json={"char_id": char_id, "device_mode": "stasis_chamber"},
    )
    assert enter_non_med.status_code == 400

    # Re-enter stasis at medical_bunker, then end expedition -> stasis clears on evac to Haven
    assert (
        isolated_client.put(f"/api/characters/{char_id}", json={"expedition_state": exp_bunker}).status_code
        == 200
    )
    reenter = isolated_client.post(
        "/api/expedition/survival/medical",
        json={"char_id": char_id, "device_mode": "stasis_chamber"},
    )
    assert reenter.status_code == 200
    assert reenter.json()["in_stasis"] is True

    ended = isolated_client.post("/api/expedition/end", json={"char_id": char_id, "seed": 21})
    assert ended.status_code == 200, ended.text
    assert ended.json()["character"]["expedition_state"] is None
    assert not any(
        h.get("kind") == "stasis" for h in ended.json()["character"]["active_hazards"]
    )


# ---------------------------------------------------------------------------
# 5. Permanent Companion Destruction & Custom Robot Single-Owner Exclusivity
# ---------------------------------------------------------------------------


def test_destroyed_robots_cannot_be_resurrected_and_custom_robots_are_single_owner(
    isolated_client: TestClient,
) -> None:
    char_a = _save_explorer(isolated_client, _make_explorer(name="Owner Alpha"))
    char_b = _save_explorer(isolated_client, _make_explorer(name="Owner Beta"))
    char_c = _save_explorer(isolated_client, _make_explorer(name="Owner Gamma"))
    id_a, id_b, id_c = char_a["id"], char_b["id"], char_c["id"]

    custom_robot = _build_and_save_custom_robot(isolated_client, name="Iron Warden")
    slug = custom_robot["slug"]

    # Assign custom robot to Explorer A -> succeeds (200)
    assign_a = isolated_client.post(
        "/api/workshop/assign-robot",
        json={"char_id": id_a, "robot_slug": slug},
    )
    assert assign_a.status_code == 200, assign_a.text
    comp_a = assign_a.json()["companion"]

    # Explorer B attempting to claim the SAME custom robot -> HTTP 400 (single-owner exclusivity)
    assign_b_conflict = isolated_client.post(
        "/api/workshop/assign-robot",
        json={"char_id": id_b, "robot_slug": slug},
    )
    assert assign_b_conflict.status_code == 400

    # Destroy Explorer A's custom robot via /api/combat/sync-companion
    destroy_resp = isolated_client.post(
        "/api/combat/sync-companion",
        json={
            "char_id": id_a,
            "companion_robot_state": {**comp_a, "status": "destroyed", "current_hp": 0},
        },
    )
    assert destroy_resp.status_code == 200, destroy_resp.text
    assert destroy_resp.json()["character"]["companions"][0]["status"] == "destroyed"
    assert destroy_resp.json()["character"]["companions"][0]["current_hp"] == 0

    # (a) Stale /api/combat/sync-companion trying to revive -> remains permanently destroyed!
    stale_sync = isolated_client.post(
        "/api/combat/sync-companion",
        json={
            "char_id": id_a,
            "companion_robot_state": {**comp_a, "status": "active", "current_hp": 40},
        },
    )
    assert stale_sync.status_code == 200
    assert stale_sync.json()["character"]["companions"][0]["status"] == "destroyed"
    assert stale_sync.json()["character"]["companions"][0]["current_hp"] == 0

    # (b) Stale /api/combat/aftermath trying to revive -> remains permanently destroyed!
    stale_aftermath = isolated_client.post(
        "/api/combat/aftermath",
        json={
            "char_id": id_a,
            "combat_id": "cbt-revive-attempt",
            "defeated_max_hps": [10],
            "companion_robot_state": {**comp_a, "status": "active", "current_hp": 40},
            "roll_salvage": False,
            "save_to_character": True,
            "seed": 3,
        },
    )
    assert stale_aftermath.status_code == 200
    assert stale_aftermath.json()["character"]["companions"][0]["status"] == "destroyed"
    assert stale_aftermath.json()["character"]["companions"][0]["current_hp"] == 0

    # (c) Reassign destroyed robot by robot_slug -> HTTP 400
    assert (
        isolated_client.post(
            "/api/workshop/assign-robot",
            json={"char_id": id_a, "robot_slug": slug},
        ).status_code
        == 400
    )

    # (d) Reassign destroyed robot by forged robot_data -> HTTP 400
    assert (
        isolated_client.post(
            "/api/workshop/assign-robot",
            json={
                "char_id": id_a,
                "robot_data": {**comp_a, "status": "active", "current_hp": 50, "max_hp": 50},
            },
        ).status_code
        == 400
    )

    # (e) Explorer B attempting to claim destroyed custom robot -> HTTP 400
    assert (
        isolated_client.post(
            "/api/workshop/assign-robot",
            json={"char_id": id_b, "robot_slug": slug},
        ).status_code
        == 400
    )

    # Workshop record itself remains permanently destroyed
    saved_ws = isolated_client.get(f"/api/workshop/saved/{slug}").json()
    assert saved_ws["status"] == "destroyed"
    assert saved_ws["current_hp"] == 0

    # Official archetype robot: assign, destroy, verify cannot reassign (even after release)
    assign_c = isolated_client.post(
        "/api/workshop/assign-robot",
        json={"char_id": id_c, "robot_slug": "light-cargo-lifter"},
    )
    assert assign_c.status_code == 200, assign_c.text
    comp_c = assign_c.json()["companion"]

    destroy_c = isolated_client.post(
        "/api/combat/sync-companion",
        json={
            "char_id": id_c,
            "companion_robot_state": {**comp_c, "status": "destroyed", "current_hp": 0},
        },
    )
    assert destroy_c.status_code == 200
    assert destroy_c.json()["character"]["companions"][0]["status"] == "destroyed"

    assert (
        isolated_client.post(
            "/api/workshop/assign-robot",
            json={"char_id": id_c, "robot_slug": "light-cargo-lifter"},
        ).status_code
        == 400
    )
    del_c = isolated_client.delete(f"/api/workshop/assign-robot/{id_c}/light-cargo-lifter")
    assert del_c.status_code == 200
    assert (
        isolated_client.post(
            "/api/workshop/assign-robot",
            json={"char_id": id_c, "robot_slug": "light-cargo-lifter"},
        ).status_code
        == 400
    )

    # Assigning a DIFFERENT intact official archetype still succeeds cleanly
    assign_other = isolated_client.post(
        "/api/workshop/assign-robot",
        json={"char_id": id_c, "robot_slug": "heavy-cargo-lifter"},
    )
    assert assign_other.status_code == 200, assign_other.text
    assert assign_other.json()["companion"]["status"] == "active"


# ---------------------------------------------------------------------------
# 6. Zero-Step Expeditions Do Not Bypass Shaman Orla's Lore Cooldown
# ---------------------------------------------------------------------------


def test_zero_step_expeditions_do_not_bypass_orla_cooldown_or_inflate_completed_count(
    isolated_client: TestClient,
) -> None:
    hero = _save_explorer(isolated_client, _make_explorer(name="Lore Seeker"))
    char_id = hero["id"]

    # First talk to Shaman Orla unlocks lore entry #1
    orla1 = isolated_client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "talk_npc", "npc_id": "orla", "seed": 1},
    )
    assert orla1.status_code == 200, orla1.text
    assert orla1.json()["unlocked_lore"] is not None

    # Start and immediately end expedition (0 steps taken)
    start0 = isolated_client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": "Bramble Verge", "seed": 707},
    )
    assert start0.status_code == 200
    end0 = isolated_client.post("/api/expedition/end", json={"char_id": char_id, "seed": 2})
    assert end0.status_code == 200
    ch0 = end0.json()["character"]
    assert ch0["campaign_stats"]["expeditions_completed"] == 0
    assert ch0["completed_sectors"] == []
    assert end0.json()["debrief"]["had_field_progress"] is False

    # Talking to Orla again after a zero-step exit unlocks ZERO new lore
    orla_zero = isolated_client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "talk_npc", "npc_id": "orla", "seed": 3},
    )
    assert orla_zero.status_code == 200
    assert orla_zero.json()["unlocked_lore"] is None

    # Start expedition, take 1 real step into (1, 0), clear any blocking event, then end
    start1 = isolated_client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": "Sector 7: The Shattered Spire", "seed": 708},
    )
    assert start1.status_code == 200
    move1 = isolated_client.post(
        "/api/expedition/travel",
        json={"char_id": char_id, "target_q": 1, "target_r": 0, "seed": 4},
    )
    assert move1.status_code == 200, move1.text
    assert move1.json()["expedition"]["steps_taken"] == 1

    end1 = isolated_client.post("/api/expedition/end", json={"char_id": char_id, "seed": 5})
    assert end1.status_code == 200
    ch1 = end1.json()["character"]
    assert ch1["campaign_stats"]["expeditions_completed"] == 1
    assert len(ch1["completed_sectors"]) == 1
    assert end1.json()["debrief"]["had_field_progress"] is True

    # Talking to Orla now unlocks lore entry #2
    orla2 = isolated_client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "talk_npc", "npc_id": "orla", "seed": 6},
    )
    assert orla2.status_code == 200
    assert orla2.json()["unlocked_lore"] is not None
    assert orla2.json()["unlocked_lore"]["id"] != orla1.json()["unlocked_lore"]["id"]
