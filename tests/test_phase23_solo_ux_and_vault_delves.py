"""Phase 23 tests: Solo UX & Tombs of the Ancients Multi-Room Vault Delves.

Verifies every Phase 23 Vault Delve invariant using strictly isolated ``tmp_path``
stores (never touching real ``characters/``, ``workshop_creatures/``, or ``campaigns/``):
1. All 8 Frontier Sector installation archetypes produce distinct titles and all 3
   canonical 1978 operational states (``depowered``, ``active``, ``manned`` with a real
   Cryptic Alliance ``faction_name``) can be deterministically rolled.
2. Full 4-room Core Vault completion (R1 -> R2 -> R3 -> R4 Core) surfaces
   character-aware choices (mutation, companion robot, Stage I.D.), clears the hex,
   sets ``objective_completed=True`` and ``vaults_breached==1``, awards a guaranteed
   Chart B or C cloaked Ancient Relic with immutable binding and bumped
   ``inventory_revision``, and rejects re-entry on a cleared Vault (HTTP 400).
3. Early withdrawal after R1 saves ``delve_progress``, resumes cleanly at R2 with
   zero double XP, and safe extraction after R3 completes the Vault objective with
   at least one cloaked Ancient Relic guaranteed in inventory.
4. Guardian combat integration: ``fight_guardian`` sets ``pending_guardian_combat``
   and matching combat-eligible ``pending_event``; ``fled`` escalates alert to
   ``lockdown`` and keeps the delve active; ``victory`` clears the room and completes
   the Vault on R4 Core; ``defeat`` finalizes the expedition with ``fallen_evac``.
5. Active Vault delves lock ``/travel``, ``/scavenge``, ``/camp``, and
   ``/campfire-moment`` (HTTP 400); fallen and stasis explorers are blocked from
   starting or acting inside a Vault delve (HTTP 400); legacy ``breach_vault``
   remains functional when a legacy ``breach_vault`` event is active.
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
    MutationCategory,
    MutationEntry,
)
from app.engine.data_store import load_game_data
from app.engine.vault_delve import (
    OPERATIONAL_STATES,
    SECTOR_INSTALLATION_ARCHETYPES,
    preview_vault_installation,
)
from app.engine.world_lore import SECTOR_ATLAS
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


def _make_vault_explorer(
    *,
    name: str = "Kira Vaultseeker",
    stage_id: int = 3,
    max_hp: int = 60,
    current_hp: int = 60,
    intelligence: int = 16,
    charisma: int = 14,
    domars: int = 150,
    with_repulsion_field: bool = True,
) -> CharacterSheet:
    mental_mutations = (
        [
            MutationEntry(
                name="Repulsion Field",
                category=MutationCategory.MENTAL,
                is_defect=False,
            )
        ]
        if with_repulsion_field
        else []
    )
    return CharacterSheet(
        name=name,
        character_type=CharacterType.PSH,
        stage_id=stage_id,
        attributes=Attributes(
            mental_strength=13,
            intelligence=intelligence,
            dexterity=15,
            charisma=charisma,
            constitution=14,
            physical_strength=14,
        ),
        modifiers=DerivedModifiers(
            psh_robot_recognition=True,
        ),
        max_hp=max_hp,
        current_hp=current_hp,
        armor_class=6,
        xp=0,
        domars=domars,
        mental_mutations=mental_mutations,
    )


def _save_explorer(client: TestClient, sheet: CharacterSheet) -> dict[str, Any]:
    resp = client.post(
        "/api/characters",
        json={"character": sheet.model_dump(mode="json")},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _find_vault_hex(expedition: dict[str, Any]) -> dict[str, Any]:
    for tile in expedition["hexes"]:
        if tile.get("poi") == "vault_objective":
            return tile
    raise AssertionError("No vault_objective hex found on generated sector map")


def _start_expedition_on_vault(
    client: TestClient,
    char_id: str,
    *,
    sector_name: str = "Sector 7: The Shattered Spire",
    target_state: str = "active",
    max_stage: int = 3,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Start a deterministic expedition matching target operational state and place explorer on the Vault hex."""
    data = load_game_data(REPO_ROOT / "data")
    chosen_exp: dict[str, Any] | None = None
    chosen_hex: dict[str, Any] | None = None

    for seed in range(1, 120):
        resp = client.post(
            "/api/expedition/start",
            json={
                "char_id": char_id,
                "sector_name": sector_name,
                "force_replace": seed > 1,
                "seed": seed,
            },
        )
        assert resp.status_code == 200, resp.text
        exp = resp.json()["expedition"]
        vhex = _find_vault_hex(exp)
        preview = preview_vault_installation(
            sector_id=exp["sector_id"],
            sector_name=exp["sector_name"],
            seed=seed,
            q=int(vhex["q"]),
            r=int(vhex["r"]),
            data=data,
        )
        if preview["operational_state"] == target_state and int(preview["security_stage"]) <= max_stage:
            chosen_exp = exp
            chosen_hex = vhex
            break

    assert chosen_exp is not None and chosen_hex is not None, (
        f"Failed to find {target_state} vault seed with stage <= {max_stage}"
    )

    chosen_hex["discovered"] = True
    chosen_hex["visited"] = True
    chosen_exp["current_q"] = int(chosen_hex["q"])
    chosen_exp["current_r"] = int(chosen_hex["r"])
    chosen_exp["pending_event"] = {
        "id": "evt-vault-arrival",
        "event_type": "vault_objective",
        "title": "Ancient Vault Located",
        "terrain": chosen_hex.get("terrain", "ruins"),
        "hex_coord": f"({chosen_hex['q']}, {chosen_hex['r']})",
        "resolved": False,
        "choices": [
            {
                "id": "enter_vault_delve",
                "label": "Enter Tomb of the Ancients (4-Room Delve)",
                "style": "primary",
            },
            {"id": "dismiss", "label": "Hold Back", "style": "secondary"},
        ],
    }
    put_resp = client.put(
        f"/api/characters/{char_id}",
        json={"expedition_state": chosen_exp},
    )
    assert put_resp.status_code == 200, put_resp.text
    return put_resp.json()["expedition_state"], chosen_hex


def _resolve_pending_guardian_victory(
    client: TestClient,
    char_id: str,
    action_body: dict[str, Any],
    combat_id: str,
) -> dict[str, Any]:
    exp = action_body["expedition"]
    guardian = action_body["delve"]["pending_guardian_combat"]
    ret_resp = client.post(
        "/api/expedition/combat-return",
        json={
            "char_id": char_id,
            "outcome": "victory",
            "creature_name": guardian["creature_name"],
            "xp_awarded": 50,
            "expedition_id": exp["expedition_id"],
            "encounter_id": guardian["encounter_id"],
            "combat_id": combat_id,
            "seed": 501,
        },
    )
    assert ret_resp.status_code == 200, ret_resp.text
    return ret_resp.json()


def _advance_room_silently(
    client: TestClient,
    char_id: str,
    preferred_choice: str = "tech_override",
    seed: int = 100,
) -> dict[str, Any]:
    """Perform a room action, clearing any triggered guardian combat via combat-return victory."""
    body: dict[str, Any] | None = None
    for attempt in range(6):
        resp = client.post(
            "/api/expedition/vault-delve/action",
            json={"char_id": char_id, "choice_id": preferred_choice, "seed": seed + attempt},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        if body.get("completed"):
            return body
        if body.get("combat_triggered") or body["delve"].get("pending_guardian_combat"):
            return _resolve_pending_guardian_victory(
                client,
                char_id,
                body,
                combat_id=f"cmp-auto-{seed}-{attempt}",
            )
        if body.get("outcome") == "room_cleared":
            return body
    assert body is not None
    return body


def test_vault_delve_eight_sector_archetypes_and_three_operational_states() -> None:
    """All 8 Frontier Sectors have unique archetypes and all 3 1978 states roll deterministically."""
    data = load_game_data(REPO_ROOT / "data")
    assert len(SECTOR_ATLAS) == 8

    titles: set[str] = set()
    for sector in SECTOR_ATLAS:
        sector_id = str(sector["id"])
        assert sector_id in SECTOR_INSTALLATION_ARCHETYPES
        preview_a = preview_vault_installation(
            sector_id=sector_id,
            sector_name=str(sector["name"]),
            seed=42,
            q=2,
            r=-1,
            data=data,
        )
        preview_b = preview_vault_installation(
            sector_id=sector_id,
            sector_name=str(sector["name"]),
            seed=42,
            q=2,
            r=-1,
            data=data,
        )
        assert preview_a == preview_b
        assert preview_a["title"] == SECTOR_INSTALLATION_ARCHETYPES[sector_id]
        assert preview_a["title"]
        titles.add(preview_a["title"])

    assert len(titles) == 8, f"Expected 8 distinct installation titles, got {titles}"

    valid_alliance_names = {
        str(a.get("name") or "").strip()
        for a in (data.alliances.get("alliances") or [])
        if isinstance(a, dict)
    }
    assert valid_alliance_names

    seen_states: set[str] = set()
    saw_valid_manned_faction = False
    for seed in range(1, 200):
        preview = preview_vault_installation(
            sector_id="sector-7-shattered-spire",
            sector_name="Sector 7: The Shattered Spire",
            seed=seed,
            q=1,
            r=-2,
            data=data,
        )
        state = preview["operational_state"]
        assert state in OPERATIONAL_STATES
        seen_states.add(state)
        if state == "manned":
            assert preview["faction_id"]
            assert preview["faction_name"] in valid_alliance_names
            saw_valid_manned_faction = True
        if seen_states == set(OPERATIONAL_STATES.keys()) and saw_valid_manned_faction:
            break

    assert seen_states == {"depowered", "active", "manned"}
    assert saw_valid_manned_faction is True


def test_vault_delve_full_four_room_core_completion_and_chart_bc_relic(
    isolated_client: TestClient,
) -> None:
    """Complete all 4 rooms through R4 Core, verify character-aware choices and Chart B/C relic."""
    saved = _save_explorer(isolated_client, _make_vault_explorer(stage_id=3))
    char_id = saved["id"]

    comp_resp = isolated_client.post(
        "/api/workshop/roll-companion",
        json={"char_id": char_id, "tier": "medical_recon", "seed": 77},
    )
    assert comp_resp.status_code == 200, comp_resp.text
    companion_name = comp_resp.json()["companion"]["name"]
    initial_inv_rev = int(comp_resp.json()["character"]["inventory_revision"])

    _start_expedition_on_vault(isolated_client, char_id, target_state="active", max_stage=3)

    start_resp = isolated_client.post(
        "/api/expedition/vault-delve/start",
        json={"char_id": char_id, "seed": 200},
    )
    assert start_resp.status_code == 200, start_resp.text
    delve = start_resp.json()["delve"]
    assert delve["operational_state"] == "active"
    assert delve["current_room_index"] == 0
    assert delve["total_rooms"] == 4

    r1_choices = delve["rooms"][0]["choices"]
    r1_by_id = {c["id"]: c for c in r1_choices}
    assert "mut_bypass" in r1_by_id
    assert "Repulsion Field" in r1_by_id["mut_bypass"]["label"]
    assert "companion_assist" in r1_by_id
    assert companion_name in r1_by_id["companion_assist"]["label"]
    assert "tech_override" in r1_by_id
    assert "Stage III I.D. Override" in r1_by_id["tech_override"]["label"]

    final_res: dict[str, Any] = {}
    for room_step in range(4):
        final_res = _advance_room_silently(
            isolated_client,
            char_id,
            preferred_choice="tech_override",
            seed=300 + room_step * 10,
        )
        if room_step < 3:
            assert final_res["delve"]["current_room_index"] == room_step + 1
            assert final_res["completed"] is False

    assert final_res["completed"] is True
    assert final_res["expedition"]["objective_completed"] is True
    assert final_res["expedition"]["active_delve"] is None

    final_char = final_res["character"]
    assert final_char["campaign_stats"]["vaults_breached"] == 1
    assert int(final_char["inventory_revision"]) > initial_inv_rev

    vault_hex = _find_vault_hex(final_res["expedition"])
    assert vault_hex["cleared"] is True

    inv = final_char["inventory"]
    item_uids = [item["item_uid"] for item in inv]
    assert all(item_uids)
    assert len(item_uids) == len(set(item_uids)), "All inventory item_uid values must be unique"

    core_relics = [
        item
        for item in inv
        if item.get("relic_artifact_id") and item.get("relic_chart") in ("B", "C")
    ]
    assert len(core_relics) >= 1, f"Expected Chart B or C Core relic in inventory, got {inv}"
    for relic in core_relics:
        assert relic["relic_condition"]
        assert relic["relic_examined"] is False

    reenter_resp = isolated_client.post(
        "/api/expedition/vault-delve/start",
        json={"char_id": char_id, "seed": 999},
    )
    assert reenter_resp.status_code == 400


def test_vault_delve_early_withdraw_resume_no_double_xp_and_r3_safe_extract(
    isolated_client: TestClient,
) -> None:
    """Early withdrawal saves R1 progress with zero double XP on resume; R3 extract completes Vault."""
    saved = _save_explorer(isolated_client, _make_vault_explorer(name="Nora Delver", stage_id=4))
    char_id = saved["id"]

    _start_expedition_on_vault(isolated_client, char_id, target_state="active", max_stage=4)

    enter_resp = isolated_client.post(
        "/api/expedition/vault-delve/start",
        json={"char_id": char_id, "seed": 11},
    )
    assert enter_resp.status_code == 200, enter_resp.text

    r1_res = _advance_room_silently(isolated_client, char_id, preferred_choice="tech_override", seed=20)
    assert r1_res["delve"]["current_room_index"] == 1
    assert r1_res["delve"]["rooms"][0]["status"] == "cleared"
    xp_after_r1 = int(r1_res["character"]["xp"])
    assert xp_after_r1 > 0

    withdraw_resp = isolated_client.post(
        "/api/expedition/vault-delve/extract",
        json={"char_id": char_id, "seed": 25},
    )
    assert withdraw_resp.status_code == 200, withdraw_resp.text
    wbody = withdraw_resp.json()
    assert wbody["objective_completed"] is False
    assert wbody["expedition"]["active_delve"] is None
    saved_hex = _find_vault_hex(wbody["expedition"])
    assert isinstance(saved_hex.get("delve_progress"), dict)
    assert saved_hex["delve_progress"]["current_room_index"] == 1

    resume_resp = isolated_client.post(
        "/api/expedition/vault-delve/start",
        json={"char_id": char_id, "seed": 26},
    )
    assert resume_resp.status_code == 200, resume_resp.text
    rbody = resume_resp.json()
    assert rbody["delve"]["current_room_index"] == 1
    assert rbody["delve"]["rooms"][0]["status"] == "cleared"
    assert int(rbody["character"]["xp"]) == xp_after_r1

    r2_res = _advance_room_silently(isolated_client, char_id, preferred_choice="tech_override", seed=40)
    assert r2_res["delve"]["current_room_index"] == 2
    r3_res = _advance_room_silently(isolated_client, char_id, preferred_choice="tech_override", seed=50)
    assert r3_res["delve"]["current_room_index"] == 3
    assert r3_res["delve"]["can_extract_complete"] is True

    safe_extract_resp = isolated_client.post(
        "/api/expedition/vault-delve/extract",
        json={"char_id": char_id, "seed": 60},
    )
    assert safe_extract_resp.status_code == 200, safe_extract_resp.text
    ebody = safe_extract_resp.json()
    assert ebody["objective_completed"] is True
    assert ebody["expedition"]["objective_completed"] is True
    assert ebody["expedition"]["active_delve"] is None
    assert _find_vault_hex(ebody["expedition"])["cleared"] is True
    assert ebody["character"]["campaign_stats"]["vaults_breached"] == 1

    cloaked_relics = [
        item
        for item in ebody["character"]["inventory"]
        if item.get("relic_artifact_id") and item.get("relic_examined") is False
    ]
    assert len(cloaked_relics) >= 1


def test_vault_delve_guardian_combat_flee_victory_and_defeat_integration(
    isolated_client: TestClient,
) -> None:
    """Guardian combat return handles fled (lockdown), victory (including R4 Core), and defeat (fallen_evac)."""
    # Explorer 1: flee -> victory in R2 -> clear R3 -> victory in R4 Core
    e1 = _save_explorer(isolated_client, _make_vault_explorer(name="Vex Breaker", stage_id=5))
    c1 = e1["id"]
    exp1, _ = _start_expedition_on_vault(isolated_client, c1, target_state="active", max_stage=4)
    exp_id_1 = exp1["expedition_id"]

    start1 = isolated_client.post("/api/expedition/vault-delve/start", json={"char_id": c1, "seed": 70})
    assert start1.status_code == 200, start1.text
    _advance_room_silently(isolated_client, c1, preferred_choice="tech_override", seed=71)

    fight_r2 = isolated_client.post(
        "/api/expedition/vault-delve/action",
        json={"char_id": c1, "choice_id": "fight_guardian", "seed": 72},
    )
    assert fight_r2.status_code == 200, fight_r2.text
    f_body = fight_r2.json()
    assert f_body["combat_triggered"] is True
    guardian_1 = f_body["delve"]["pending_guardian_combat"]
    assert isinstance(guardian_1, dict)
    pending_ev_1 = f_body["expedition"]["pending_event"]
    assert pending_ev_1["event_type"] == "encounter"
    assert pending_ev_1["resolved"] is False
    assert pending_ev_1["id"] == guardian_1["encounter_id"]

    flee_resp = isolated_client.post(
        "/api/expedition/combat-return",
        json={
            "char_id": c1,
            "outcome": "fled",
            "creature_name": guardian_1["creature_name"],
            "expedition_id": exp_id_1,
            "encounter_id": guardian_1["encounter_id"],
            "combat_id": "cmp-vault-flee-1",
            "seed": 73,
        },
    )
    assert flee_resp.status_code == 200, flee_resp.text
    flee_body = flee_resp.json()
    assert flee_body["delve"]["pending_guardian_combat"] is None
    assert flee_body["delve"]["alert_level"] == "lockdown"
    assert flee_body["delve"]["status"] == "in_progress"
    assert flee_body["delve"]["current_room_index"] == 1

    # Re-engage guardian in R2 and win
    fight_r2_again = isolated_client.post(
        "/api/expedition/vault-delve/action",
        json={"char_id": c1, "choice_id": "fight_guardian", "seed": 74},
    )
    assert fight_r2_again.status_code == 200, fight_r2_again.text
    win_r2 = _resolve_pending_guardian_victory(
        isolated_client, c1, fight_r2_again.json(), combat_id="cmp-vault-win-r2"
    )
    assert win_r2["delve"]["pending_guardian_combat"] is None
    assert win_r2["delve"]["rooms"][1]["status"] == "cleared"
    assert win_r2["delve"]["current_room_index"] == 2

    # Clear R3 and defeat R4 Core guardian
    r3_done = _advance_room_silently(isolated_client, c1, preferred_choice="tech_override", seed=75)
    assert r3_done["delve"]["current_room_index"] == 3

    fight_r4 = isolated_client.post(
        "/api/expedition/vault-delve/action",
        json={"char_id": c1, "choice_id": "fight_guardian", "seed": 76},
    )
    assert fight_r4.status_code == 200, fight_r4.text
    win_r4 = _resolve_pending_guardian_victory(
        isolated_client, c1, fight_r4.json(), combat_id="cmp-vault-win-r4"
    )
    assert win_r4["completed"] is True
    assert win_r4["expedition"]["objective_completed"] is True
    assert win_r4["expedition"]["active_delve"] is None
    assert _find_vault_hex(win_r4["expedition"])["cleared"] is True
    assert any(
        item.get("relic_artifact_id")
        and item.get("relic_chart") in ("B", "C")
        and item.get("relic_examined") is False
        for item in win_r4["character"]["inventory"]
    )

    # Explorer 2: defeat inside Vault guardian battle triggers fallen_evac finalization
    e2 = _save_explorer(isolated_client, _make_vault_explorer(name="Dax Fallen", stage_id=5))
    c2 = e2["id"]
    exp2, _ = _start_expedition_on_vault(isolated_client, c2, target_state="active", max_stage=4)
    start2 = isolated_client.post("/api/expedition/vault-delve/start", json={"char_id": c2, "seed": 80})
    assert start2.status_code == 200, start2.text
    _advance_room_silently(isolated_client, c2, preferred_choice="tech_override", seed=81)

    fight_e2 = isolated_client.post(
        "/api/expedition/vault-delve/action",
        json={"char_id": c2, "choice_id": "fight_guardian", "seed": 82},
    )
    assert fight_e2.status_code == 200, fight_e2.text
    guardian_2 = fight_e2.json()["delve"]["pending_guardian_combat"]

    defeat_resp = isolated_client.post(
        "/api/expedition/combat-return",
        json={
            "char_id": c2,
            "outcome": "defeat",
            "creature_name": guardian_2["creature_name"],
            "expedition_id": exp2["expedition_id"],
            "encounter_id": guardian_2["encounter_id"],
            "combat_id": "cmp-vault-defeat-1",
            "seed": 83,
        },
    )
    assert defeat_resp.status_code == 200, defeat_resp.text
    dbody = defeat_resp.json()
    assert dbody["expedition_ended"] is True
    assert dbody["character"]["expedition_state"] is None
    assert dbody["character"]["haven_state"]["last_debrief"]["outcome"] == "fallen_evac"


def test_vault_delve_locks_hex_actions_and_blocks_fallen_or_stasis_explorers(
    isolated_client: TestClient,
) -> None:
    """Active delves lock hex actions; fallen/stasis explorers get HTTP 400; legacy breach_vault works."""
    saved = _save_explorer(isolated_client, _make_vault_explorer(name="Mina Guarded", stage_id=4))
    char_id = saved["id"]
    exp, vault_hex = _start_expedition_on_vault(isolated_client, char_id, target_state="active", max_stage=4)

    # Active delve locks travel, scavenge, camp, and campfire-moment
    start_resp = isolated_client.post(
        "/api/expedition/vault-delve/start",
        json={"char_id": char_id, "seed": 90},
    )
    assert start_resp.status_code == 200, start_resp.text
    assert (
        isolated_client.post(
            "/api/expedition/travel",
            json={
                "char_id": char_id,
                "target_q": int(vault_hex["q"]) - 1,
                "target_r": int(vault_hex["r"]),
                "seed": 91,
            },
        ).status_code
        == 400
    )
    assert (
        isolated_client.post("/api/expedition/scavenge", json={"char_id": char_id, "seed": 92}).status_code
        == 400
    )
    assert (
        isolated_client.post("/api/expedition/camp", json={"char_id": char_id, "seed": 93}).status_code
        == 400
    )
    assert (
        isolated_client.post(
            "/api/expedition/campfire-moment",
            json={"char_id": char_id, "mode": "reflect", "seed": 94},
        ).status_code
        == 400
    )

    # Fallen explorer inside active delve gets HTTP 400 on delve action and start
    put_fallen = isolated_client.put(f"/api/characters/{char_id}", json={"current_hp": 0})
    assert put_fallen.status_code == 200, put_fallen.text
    assert (
        isolated_client.post(
            "/api/expedition/vault-delve/action",
            json={"char_id": char_id, "choice_id": "tech_override", "seed": 95},
        ).status_code
        == 400
    )

    fallen_other = _save_explorer(
        isolated_client,
        _make_vault_explorer(name="Zero HP Scout", max_hp=30, current_hp=30),
    )
    _start_expedition_on_vault(isolated_client, fallen_other["id"], target_state="active", max_stage=4)
    assert isolated_client.put(f"/api/characters/{fallen_other['id']}", json={"current_hp": 0}).status_code == 200
    assert (
        isolated_client.post(
            "/api/expedition/vault-delve/start",
            json={"char_id": fallen_other["id"], "seed": 96},
        ).status_code
        == 400
    )

    # Stasis explorer gets HTTP 400 on both start and action
    stasis_in = isolated_client.post(
        "/api/expedition/survival/medical",
        json={"char_id": char_id, "device_mode": "stasis_chamber", "referee_override": True},
    )
    assert stasis_in.status_code == 200, stasis_in.text
    assert isolated_client.put(f"/api/characters/{char_id}", json={"current_hp": 40}).status_code == 200
    assert (
        isolated_client.post(
            "/api/expedition/vault-delve/action",
            json={"char_id": char_id, "choice_id": "tech_override", "seed": 97},
        ).status_code
        == 400
    )

    stasis_other = _save_explorer(isolated_client, _make_vault_explorer(name="Frozen Delver"))
    _start_expedition_on_vault(isolated_client, stasis_other["id"], target_state="active", max_stage=4)
    assert (
        isolated_client.post(
            "/api/expedition/survival/medical",
            json={
                "char_id": stasis_other["id"],
                "device_mode": "stasis_chamber",
                "referee_override": True,
            },
        ).status_code
        == 200
    )
    assert (
        isolated_client.post(
            "/api/expedition/vault-delve/start",
            json={"char_id": stasis_other["id"], "seed": 98},
        ).status_code
        == 400
    )

    # Legacy resolve-choice with breach_vault still works on a legacy breach_vault event
    legacy_char = _save_explorer(isolated_client, _make_vault_explorer(name="Legacy Runner"))
    legacy_exp, legacy_hex = _start_expedition_on_vault(
        isolated_client, legacy_char["id"], target_state="depowered", max_stage=4
    )
    legacy_exp["pending_event"] = {
        "id": "evt-legacy-vault",
        "event_type": "vault_objective",
        "title": "Legacy Vault",
        "terrain": legacy_hex.get("terrain", "ruins"),
        "hex_coord": f"({legacy_hex['q']}, {legacy_hex['r']})",
        "resolved": False,
        "choices": [
            {"id": "breach_vault", "label": "Breach Ancient Vault", "style": "primary"},
            {"id": "dismiss", "label": "Hold Back", "style": "secondary"},
        ],
    }
    assert (
        isolated_client.put(
            f"/api/characters/{legacy_char['id']}",
            json={"expedition_state": legacy_exp},
        ).status_code
        == 200
    )
    legacy_resp = isolated_client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": legacy_char["id"], "choice_id": "breach_vault", "seed": 99},
    )
    assert legacy_resp.status_code == 200, legacy_resp.text
    legacy_body = legacy_resp.json()
    assert legacy_body["event"]["event_type"] == "vault_objective"
    assert legacy_body["outcome"] in ("vault_breached", "breach_failed", "guardian_combat")
    assert exp["sector_id"] == "sector-7-shattered-spire"
