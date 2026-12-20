"""Phase 18 tests: Game-state integrity, continuity, and Referee Group Hazard single source of truth.

Covers all 11 backend integrity & continuity fixes with isolated temporary stores:
1. Artifact practice exploit lockdown, immutable relic identity locking, inspect-relic, & step reveal.
2. Direct artifact armor / shield equipment stows previously worn armor / shield safely into pack.
3. Combat inventory healing computes strictly from live `current_combat_hp` (5/36 + 9 -> 14/36).
4. Quick Stim Dose on POST /api/combat/heal requires & consumes pack `Stim Dose`.
5. Combat aftermath idempotency via `combat_id` (409 Conflict on duplicate claim).
6. Duplicate expedition start prevention (409 Conflict unless `force_replace=True`).
7. Unified expedition finalization on combat defeat (settles contracts, completed_sectors, stats, debrief).
8. Remote Haven medical bay blocking away from Haven (0, 0) / Medical Bunker.
9. Field Antidote & Cur-In Dose ownership check and strict consumption on both endpoints.
10. Companion robot release & reassign state consistency (saved Workshop robots AND official archetypes).
11. Referee Group Hazard single source of truth (paralytic poison non-fatal, character traits & sheet sync).
"""

from __future__ import annotations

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
    EquippedArmor,
    InventoryItem,
    MutationCategory,
    MutationEntry,
)
from app.engine.data_store import GameData, load_game_data
from app.engine.equipment import CANONICAL_SUPPLY_NOTES, equip_item_on_character
from app.engine.expedition import resolve_expedition_choice, start_expedition
from app.engine.survival import apply_poison_exposure
from app.server.app import create_app
from app.server.config import REPO_ROOT, Settings


@pytest.fixture(scope="module")
def game_data() -> GameData:
    return load_game_data(REPO_ROOT / "data")


@pytest.fixture()
def isolated_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        data_dir=REPO_ROOT / "data",
        characters_dir=tmp_path / "characters",
        workshop_dir=tmp_path / "workshop",
        campaigns_dir=tmp_path / "campaigns",
        web_dir=REPO_ROOT / "web",
        images_dir=REPO_ROOT / "assets" / "images",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        yield client


def _make_explorer(
    *,
    name: str = "Kira Vance",
    intelligence: int = 16,
    cn: int = 10,
    dx: int = 14,
    ps: int = 13,
    ch: int = 12,
    max_hp: int = 36,
    current_hp: int = 36,
    domars: int = 200,
    xp: int = 0,
    physical_mutations: list[MutationEntry] | None = None,
    mental_mutations: list[MutationEntry] | None = None,
    inventory: list[InventoryItem] | None = None,
    equipped_armor: EquippedArmor | None = None,
    equipped_shield: bool = False,
    active_hazards: list[dict[str, Any]] | None = None,
) -> CharacterSheet:
    return CharacterSheet(
        id=None,
        name=name,
        character_type=CharacterType.HUMANOID,
        attributes=Attributes(
            mental_strength=12,
            intelligence=intelligence,
            dexterity=dx,
            charisma=ch,
            constitution=cn,
            physical_strength=ps,
        ),
        modifiers=DerivedModifiers(),
        max_hp=max_hp,
        current_hp=current_hp,
        armor_class=equipped_armor.base_ac if equipped_armor else 10,
        xp=xp,
        domars=domars,
        physical_mutations=physical_mutations or [],
        mental_mutations=mental_mutations or [],
        inventory=inventory or [],
        equipped_armor=equipped_armor,
        equipped_shield=equipped_shield,
        active_hazards=active_hazards or [],
    )


def _save_explorer(client: TestClient, sheet: CharacterSheet) -> dict[str, Any]:
    resp = client.post(
        "/api/characters",
        json={"character": sheet.model_dump(mode="json")},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# 1. Artifact Practice Exploit & Immutable Relic Identity
# ---------------------------------------------------------------------------


def test_artifact_empty_pack_claim_rejected_and_locked_relic_identity_persists(
    isolated_client: TestClient,
    game_data: GameData,
) -> None:
    # A. Empty-pack claim WITHOUT inventory_index is rejected with HTTP 400
    empty_explorer = _save_explorer(
        isolated_client,
        _make_explorer(name="Practice Exploiter", inventory=[]),
    )
    empty_id = empty_explorer["id"]

    reject_no_index = isolated_client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": empty_id,
            "item_id_or_name": "fusion-rifle",
            "condition": "Good",
            "action": "stash",
        },
    )
    assert reject_no_index.status_code == 400
    assert "inventory_index" in reject_no_index.json()["detail"].lower()

    # Non-relic pack item cannot be claimed either (even with expected_relic_name)
    med_explorer = _save_explorer(
        isolated_client,
        _make_explorer(
            name="Pack Cheater",
            inventory=[InventoryItem(name="Medi-Kit", quantity=1, notes="Trauma kit")],
        ),
    )
    reject_non_relic = isolated_client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": med_explorer["id"],
            "item_id_or_name": "laser-pistol",
            "condition": "Good",
            "action": "stash",
            "inventory_index": 0,
            "expected_relic_name": "Medi-Kit",
        },
    )
    assert reject_non_relic.status_code == 400

    # Referee override still succeeds cleanly when explicitly passed
    ref_ok = isolated_client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": empty_id,
            "item_id_or_name": "laser-pistol",
            "condition": "Good",
            "action": "stash",
            "referee_override": True,
        },
    )
    assert ref_ok.status_code == 200, ref_ok.text

    # B. Legacy unidentified relic gets deterministically locked on first inspect-relic
    #    and NEVER mutates identity across reopens, NEVER leaks secret name early!
    scholar = _save_explorer(
        isolated_client,
        _make_explorer(
            name="Relic Scholar",
            intelligence=18,
            mental_mutations=[
                MutationEntry(
                    name="Molecular Understanding",
                    category=MutationCategory.MENTAL,
                    is_defect=False,
                )
            ],
            inventory=[
                InventoryItem(
                    name="Unidentified Ancient Relic (Chart A, d100=42)",
                    quantity=1,
                    notes="Ruin cache salvage · Condition: Good (60% works). Examine in Artifact Lab to identify.",
                )
            ],
        ),
    )
    scholar_id = scholar["id"]

    inspect1 = isolated_client.post(
        "/api/artifacts/inspect-relic",
        json={"char_id": scholar_id, "inventory_index": 0},
    )
    assert inspect1.status_code == 200, inspect1.text
    info1 = inspect1.json()
    assert info1["inventory_index"] == 0
    assert info1["chart"] == "A"
    assert info1["condition"] == "Good"
    assert info1["locked"] is True
    assert info1["has_molecular_understanding"] is True
    assert info1["intelligence"] == 18
    assert info1["mystery_prompt"]
    assert "artifact_id" not in info1
    assert "revealed_artifact" not in info1

    # Persisted character sheet now has locked relic_artifact_id, relic_condition, relic_chart
    persisted = isolated_client.get(f"/api/characters/{scholar_id}").json()
    locked_id = persisted["inventory"][0]["relic_artifact_id"]
    assert locked_id != ""
    assert persisted["inventory"][0]["relic_condition"] == "Good"
    assert persisted["inventory"][0]["relic_chart"] == "A"

    # Non-spoiler guarantee: inspect response must not leak the secret catalog artifact's name
    catalog_by_id = {it["id"]: it for it in game_data.artifacts["items"]}
    secret_name = catalog_by_id[locked_id]["name"]
    assert secret_name.lower() not in info1["mystery_prompt"].lower()
    assert secret_name.lower() not in info1["relic_label"].lower()

    # Reopening inspect-relic returns identical locked data and never mutates relic_artifact_id
    inspect2 = isolated_client.post(
        "/api/artifacts/inspect-relic",
        json={"char_id": scholar_id, "inventory_index": 0},
    )
    assert inspect2.status_code == 200
    assert inspect2.json() == info1
    persisted2 = isolated_client.get(f"/api/characters/{scholar_id}").json()
    assert persisted2["inventory"][0]["relic_artifact_id"] == locked_id

    # Invalid slot index on inspect-relic -> 400
    bad_inspect = isolated_client.post(
        "/api/artifacts/inspect-relic",
        json={"char_id": scholar_id, "inventory_index": 5},
    )
    assert bad_inspect.status_code == 400

    # C. Non-terminal examine/step on a Chart B relic NEVER reveals revealed_artifact prematurely
    b_explorer = _save_explorer(
        isolated_client,
        _make_explorer(
            name="Chart B Tester",
            intelligence=10,
            inventory=[
                InventoryItem(
                    name="Unidentified Ancient Relic (Chart B, d100=77)",
                    quantity=1,
                    notes="Condition: Fair (40% works). Examine in Artifact Lab to identify.",
                    relic_artifact_id="powered-battle-armor",
                    relic_condition="Fair",
                    relic_chart="B",
                )
            ],
        ),
    )
    saw_non_terminal = False
    for seed in range(1, 30):
        step_mid = isolated_client.post(
            "/api/artifacts/examine/step",
            json={
                "char_id": b_explorer["id"],
                "inventory_index": 0,
                "chart_id": "A",  # attempt to downgrade chart -> server enforces locked Chart B!
                "current_node": "A",
                "in_score": 10,
                "seed": seed,
            },
        )
        assert step_mid.status_code == 200
        mid_body = step_mid.json()
        assert mid_body["chart_id"] == "B"
        if not mid_body["terminal"]:
            assert mid_body["revealed_artifact"] is None
            saw_non_terminal = True
            break
    assert saw_non_terminal

    # Terminal F reveals the exact locked artifact + identification_xp
    step_final = isolated_client.post(
        "/api/artifacts/examine/step",
        json={
            "char_id": scholar_id,
            "inventory_index": 0,
            "chart_id": "C",  # intentionally wrong chart -> server enforces locked Chart A!
            "current_node": "A",
            "in_score": 18,
            "seed": 7,
        },
    )
    assert step_final.status_code == 200, step_final.text
    step_body = step_final.json()
    assert step_body["chart_id"] == "A"
    assert step_body["terminal"] is True
    assert step_body["outcome"] == "figured_out"
    assert step_body["revealed_artifact"] is not None
    assert step_body["revealed_artifact"]["id"] == locked_id
    assert step_body["revealed_artifact"]["condition"] == "Good"
    assert step_body["revealed_artifact"]["identification_xp"] > 0

    # D. Attempting to swap the claimed loot to a different artifact ID -> HTTP 400!
    wrong_id = "fusion-rifle" if locked_id != "fusion-rifle" else "laser-pistol"
    swap_resp = isolated_client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": scholar_id,
            "item_id_or_name": wrong_id,
            "condition": "Perfect",
            "action": "stash",
            "inventory_index": 0,
        },
    )
    assert swap_resp.status_code == 400
    assert "does not match" in swap_resp.json()["detail"].lower()

    # Claiming the true locked artifact succeeds and enforces locked condition ("Good")
    legit_claim = isolated_client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": scholar_id,
            "item_id_or_name": locked_id,
            "condition": "Perfect",  # attempt to tamper condition -> server enforces locked "Good"
            "action": "stash",
            "inventory_index": 0,
        },
    )
    assert legit_claim.status_code == 200, legit_claim.text
    assert legit_claim.json()["condition"] == "Good"
    assert legit_claim.json()["item"]["id"] == locked_id


def test_expedition_and_combat_aftermath_bind_relic_identity_on_creation(
    isolated_client: TestClient,
    game_data: GameData,
) -> None:
    # Expedition Vault breach binds relic_artifact_id, relic_condition, relic_chart onto InventoryItem
    hero = _make_explorer(name="Vault Diver")
    _, started = start_expedition(game_data, hero, seed=505)
    exp = dict(started.expedition_state or {})
    vault = next(h for h in exp["hexes"] if h["poi"] == "vault_objective")
    exp["current_q"] = vault["q"]
    exp["current_r"] = vault["r"]
    exp["pending_event"] = {
        "id": "evt-vault-bind",
        "event_type": "vault_objective",
        "title": "Ancient Vault",
        "resolved": False,
        "choices": [{"id": "breach_vault", "label": "Breach Vault", "style": "primary"}],
    }
    at_vault = started.model_copy(update={"expedition_state": exp})
    _, after_vault = resolve_expedition_choice(
        game_data, at_vault, "breach_vault", rng=random.Random(11)
    )
    vault_relics = [
        it for it in after_vault.inventory if it.name.startswith("Unidentified Ancient Relic")
    ]
    assert len(vault_relics) == 1
    assert vault_relics[0].relic_artifact_id != ""
    assert vault_relics[0].relic_condition != ""
    assert vault_relics[0].relic_chart in ("A", "B", "C")

    # Combat aftermath cloaked relic also binds relic_artifact_id, relic_condition, relic_chart
    fighter = _save_explorer(isolated_client, _make_explorer(name="Salvage Hunter"))
    found_bound_relic = False
    for seed in range(1, 80):
        resp = isolated_client.post(
            "/api/combat/aftermath",
            json={
                "char_id": fighter["id"],
                "defeated_max_hps": [25],
                "roll_salvage": True,
                "save_to_character": True,
                "seed": seed,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        if body.get("relic_name"):
            inv_idx = body["inventory_index"]
            relic_slot = body["character"]["inventory"][inv_idx]
            assert relic_slot["relic_artifact_id"] != ""
            assert relic_slot["relic_condition"] != ""
            assert relic_slot["relic_chart"] in ("A", "B", "C")
            found_bound_relic = True
            break
    assert found_bound_relic


# ---------------------------------------------------------------------------
# 2. Direct Artifact Equipment Preserves Existing Armor & Shield
# ---------------------------------------------------------------------------


def test_equip_artifact_armor_and_outfitter_equip_stow_existing_armor_and_shield(
    isolated_client: TestClient,
    game_data: GameData,
) -> None:
    old_armor = EquippedArmor(
        id="cured-hide-armor",
        name="Cured Hide / Plant Fiber Armor",
        base_ac=6,
        is_powered=False,
        notes="Worn wasteland hide",
    )
    hero = _save_explorer(
        isolated_client,
        _make_explorer(
            name="Armored Scout",
            equipped_armor=old_armor,
            equipped_shield=True,
            inventory=[
                InventoryItem(
                    name="Unidentified Ancient Relic (Chart B, Vault)",
                    quantity=1,
                    notes="Condition: Good (60% works). Examine in Artifact Lab to identify.",
                    relic_artifact_id="powered-plate-armor",
                    relic_condition="Good",
                    relic_chart="B",
                    relic_examined=True,
                ),
                InventoryItem(name="Shield", quantity=1, notes="Backup buckler"),
            ],
        ),
    )
    char_id = hero["id"]

    # Claiming identified Powered Plate Armor with action='equip' MUST stow Cured Hide Armor in pack!
    claim = isolated_client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": char_id,
            "item_id_or_name": "powered-plate-armor",
            "condition": "Good",
            "action": "equip",
            "inventory_index": 0,
        },
    )
    assert claim.status_code == 200, claim.text
    ch = claim.json()["character"]
    assert ch["equipped_armor"]["id"] == "powered-plate-armor"
    stowed_names = [it["name"] for it in ch["inventory"]]
    assert "Cured Hide / Plant Fiber Armor" in stowed_names

    # Direct equip_item_on_character replacing armor ALSO stows Powered Plate Armor safely
    sheet = CharacterSheet.model_validate(ch)
    swapped = equip_item_on_character(sheet, game_data, "sheath-metal-armor", "equip_armor")
    assert swapped.equipped_armor is not None
    assert swapped.equipped_armor.id == "sheath-metal-armor"
    assert any(it.name == "Powered Plate Armor" for it in swapped.inventory)

    # Replacing an already-equipped shield via equip-inventory stows previous Shield in pack
    shield_idx = next(i for i, it in enumerate(ch["inventory"]) if it["name"] == "Shield")
    eq_shield = isolated_client.post(
        "/api/combat/equip-inventory",
        json={"char_id": char_id, "inventory_index": shield_idx},
    )
    assert eq_shield.status_code == 200, eq_shield.text
    assert eq_shield.json()["stowed_previous"] == "Shield"
    assert eq_shield.json()["character"]["equipped_shield"] is True
    assert any(it["name"] == "Shield" for it in eq_shield.json()["character"]["inventory"])


# ---------------------------------------------------------------------------
# 3. Combat Healing Uses Live Combat HP (5/36 + 9 -> 14/36, NEVER 36/36)
# ---------------------------------------------------------------------------


def test_combat_use_inventory_medikit_heals_from_live_combat_hp(
    isolated_client: TestClient,
) -> None:
    # Saved character sheet still shows stale full 36/36 HP, while live combat HP is 5/36!
    fighter = _save_explorer(
        isolated_client,
        _make_explorer(
            name="Wounded Trooper",
            max_hp=36,
            current_hp=36,
            inventory=[
                InventoryItem(
                    name="Medi-Kit",
                    quantity=1,
                    notes=CANONICAL_SUPPLY_NOTES["medi-kit"],
                ),
            ],
        ),
    )
    char_id = fighter["id"]

    # Find a seed whose 3d6 roll is 9 to reproduce exact 5/36 + 9 = 14/36 scenario
    target_seed = next(
        s
        for s in range(1, 500)
        if sum(random.Random(s).randint(1, 6) for _ in range(3)) == 9
    )

    resp = isolated_client.post(
        "/api/combat/use-inventory",
        json={
            "char_id": char_id,
            "inventory_index": 0,
            "current_combat_hp": 5,
            "save_changes": True,
            "seed": target_seed,
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["healed_hp"] == 9
    assert body["new_combat_hp"] == 14
    assert body["current_hp"] == 14
    assert body["new_character_hp"] == 14
    assert body["character"]["current_hp"] == 14

    # Persisted sheet also reflects 14/36 HP and consumed Medi-Kit
    reloaded = isolated_client.get(f"/api/characters/{char_id}").json()
    assert reloaded["current_hp"] == 14
    assert reloaded["inventory"] == []


# ---------------------------------------------------------------------------
# 4. Quick Stim Dose Requires & Consumes Pack Item
# ---------------------------------------------------------------------------


def test_combat_heal_stim_dose_requires_and_consumes_inventory_item(
    isolated_client: TestClient,
) -> None:
    # Explorer with 0 Stim Doses -> HTTP 400
    empty_char = _save_explorer(
        isolated_client,
        _make_explorer(name="Dry Pack", inventory=[]),
    )
    empty_resp = isolated_client.post(
        "/api/combat/heal",
        json={"char_id": empty_char["id"], "mode": "stim_dose"},
    )
    assert empty_resp.status_code == 400
    assert "stim dose" in empty_resp.json()["detail"].lower()

    # Referee override works even with 0 Stim Doses
    override_resp = isolated_client.post(
        "/api/combat/heal",
        json={"char_id": empty_char["id"], "mode": "stim_dose", "referee_override": True},
    )
    assert override_resp.status_code == 200
    assert override_resp.json()["stim_dose_consumed"] is False
    assert override_resp.json()["ps_bonus"] == 3
    assert override_resp.json()["dx_bonus"] == 1

    # Explorer with 2 Stim Doses -> decrements to 1, then removes at 0, then 3rd call rejected 400!
    stocked = _save_explorer(
        isolated_client,
        _make_explorer(
            name="Stim Runner",
            inventory=[InventoryItem(name="Stim Dose", quantity=2, notes="Combat stimulant")],
        ),
    )
    sid = stocked["id"]

    use1 = isolated_client.post("/api/combat/heal", json={"char_id": sid, "mode": "stim_dose"})
    assert use1.status_code == 200
    assert use1.json()["stim_dose_consumed"] is True
    assert use1.json()["character"]["inventory"][0]["quantity"] == 1

    use2 = isolated_client.post("/api/combat/heal", json={"char_id": sid, "mode": "stim_dose"})
    assert use2.status_code == 200
    assert use2.json()["stim_dose_consumed"] is True
    assert use2.json()["character"]["inventory"] == []

    use3 = isolated_client.post("/api/combat/heal", json={"char_id": sid, "mode": "stim_dose"})
    assert use3.status_code == 400


# ---------------------------------------------------------------------------
# 5. Combat Aftermath Idempotency (combat_id -> 409 Conflict)
# ---------------------------------------------------------------------------


def test_combat_start_emits_combat_id_and_duplicate_aftermath_returns_409(
    isolated_client: TestClient,
) -> None:
    hero = _save_explorer(isolated_client, _make_explorer(name="Arena Victor", xp=100, domars=50))
    char_id = hero["id"]

    start = isolated_client.post(
        "/api/combat/start",
        json={"creature_slug": "hopper", "char_id": char_id, "seed": 19},
    )
    assert start.status_code == 200, start.text
    combat_id = start.json().get("combat_id")
    assert isinstance(combat_id, str) and len(combat_id) == 16

    first = isolated_client.post(
        "/api/combat/aftermath",
        json={
            "char_id": char_id,
            "combat_id": combat_id,
            "defeated_max_hps": [30],
            "remaining_hp": 22,
            "roll_salvage": True,
            "save_to_character": True,
            "seed": 42,
        },
    )
    assert first.status_code == 200, first.text
    after_first = first.json()["character"]
    assert after_first["xp"] > 100
    assert after_first["campaign_stats"]["combats_won"] == 1
    assert combat_id in after_first["haven_state"]["claimed_combat_ids"]
    inv_len_after_first = len(after_first["inventory"])
    domars_after_first = after_first["domars"]

    # Re-submitting the SAME combat_id MUST be rejected with 409 Conflict and zero mutations!
    dup = isolated_client.post(
        "/api/combat/aftermath",
        json={
            "char_id": char_id,
            "combat_id": combat_id,
            "defeated_max_hps": [30],
            "remaining_hp": 22,
            "roll_salvage": True,
            "save_to_character": True,
            "seed": 42,
        },
    )
    assert dup.status_code == 409
    assert "already been claimed" in dup.json()["detail"].lower()

    reloaded = isolated_client.get(f"/api/characters/{char_id}").json()
    assert reloaded["xp"] == after_first["xp"]
    assert reloaded["domars"] == domars_after_first
    assert reloaded["campaign_stats"]["combats_won"] == 1
    assert len(reloaded["inventory"]) == inv_len_after_first


# ---------------------------------------------------------------------------
# 6. Prevent Duplicate Expedition Starts (409 Conflict + force_replace)
# ---------------------------------------------------------------------------


def test_duplicate_expedition_start_returns_409_unless_force_replace(
    isolated_client: TestClient,
) -> None:
    hero = _save_explorer(isolated_client, _make_explorer(name="Sector Scout"))
    char_id = hero["id"]

    start1 = isolated_client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": "Rustbelt Deadlands", "seed": 101},
    )
    assert start1.status_code == 200

    # Second start while already active -> 409 Conflict!
    start_dup = isolated_client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": "Starport Omega Deadzone", "seed": 202},
    )
    assert start_dup.status_code == 409
    assert "force_replace" in start_dup.json()["detail"]

    # Original sector remains untouched
    state = isolated_client.get(f"/api/expedition/{char_id}").json()
    assert state["expedition"]["sector_name"] == "Rustbelt Deadlands"

    # Explicit force_replace=True replaces cleanly
    start_force = isolated_client.post(
        "/api/expedition/start",
        json={
            "char_id": char_id,
            "sector_name": "Starport Omega Deadzone",
            "force_replace": True,
            "seed": 202,
        },
    )
    assert start_force.status_code == 200
    assert start_force.json()["expedition"]["sector_name"] == "Starport Omega Deadzone"


# ---------------------------------------------------------------------------
# 7. Unified Expedition Finalization on Combat Defeat
# ---------------------------------------------------------------------------


def test_combat_defeat_finalization_settles_contracts_and_records_history_and_debrief(
    isolated_client: TestClient,
) -> None:
    hero = _save_explorer(
        isolated_client,
        _make_explorer(name="Fallen Ranger", domars=100, xp=50, current_hp=0),
    )
    char_id = hero["id"]

    start = isolated_client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": "Starport Omega Deadzone", "seed": 404},
    )
    assert start.status_code == 200
    exp = start.json()["expedition"]
    exp["day"] = 3
    exp["steps_taken"] = 5
    for h in exp["hexes"][:12]:
        h["visited"] = True
    exp["contracts"][0]["accepted"] = True
    exp["contracts"][0]["completed"] = True
    exp["contracts"][0]["claimed"] = False
    exp["pending_event"] = {
        "id": "enc-hoop-defeat",
        "event_type": "encounter",
        "title": "Encounter: Hoop",
        "creature_slug": "hoop",
        "creature_name": "Hoop",
        "resolved": False,
        "choices": [
            {"id": "fight_arena", "label": "Fight in Combat Arena", "style": "danger"},
        ],
    }

    assert (
        isolated_client.put(
            f"/api/characters/{char_id}",
            json={"expedition_state": exp},
        ).status_code
        == 200
    )

    defeat = isolated_client.post(
        "/api/expedition/combat-return",
        json={
            "char_id": char_id,
            "outcome": "defeat",
            "creature_name": "Hoop",
            "expedition_id": exp["expedition_id"],
            "encounter_id": "enc-hoop-defeat",
            "seed": 9,
        },
    )
    assert defeat.status_code == 200, defeat.text
    dbody = defeat.json()
    assert dbody["expedition_ended"] is True
    assert len(dbody["contracts_settled"]) >= 1

    debrief = dbody["debrief"]
    assert debrief["outcome"] == "fallen_evac"
    assert debrief["days_elapsed"] == 3
    assert debrief["steps_taken"] == 5
    assert debrief["hexes_charted"] >= 12
    assert debrief["contracts_domars"] > 0
    assert debrief["contracts_xp"] > 0

    ch = dbody["character"]
    assert ch["expedition_state"] is None
    assert ch["domars"] == 100 + debrief["contracts_domars"]
    assert ch["xp"] == 50 + debrief["contracts_xp"]
    assert ch["campaign_stats"]["expeditions_completed"] == 1
    assert ch["campaign_stats"]["domars_earned"] >= debrief["contracts_domars"]
    assert len(ch["completed_sectors"]) == 1
    assert ch["completed_sectors"][0]["outcome"] == "fallen_evac"
    assert ch["completed_sectors"][0]["days_elapsed"] == 3
    assert ch["completed_sectors"][0]["steps_taken"] == 5
    assert ch["completed_sectors"][0]["hexes_charted"] >= 12
    assert ch["haven_state"]["last_debrief"]["outcome"] == "fallen_evac"
    assert "Fallen in Combat: Hoop" in ch["campaign_journal"][0]["title"]


# ---------------------------------------------------------------------------
# 8. Block Remote Haven Medical Devices While Away
# ---------------------------------------------------------------------------


def test_remote_haven_medical_devices_blocked_away_from_haven_and_bunker(
    isolated_client: TestClient,
) -> None:
    hero = _save_explorer(
        isolated_client,
        _make_explorer(
            name="Field Explorer",
            current_hp=10,
            max_hp=36,
            active_hazards=[
                {
                    "id": "mut-remote1",
                    "kind": "pending_mutation",
                    "days_remaining": 3,
                    "source": "Crater",
                    "mutation": {
                        "category": "physical",
                        "number": 21,
                        "name": "Night Vision",
                        "is_defect": False,
                        "description": "See in dim light.",
                    },
                }
            ],
        ),
    )
    char_id = hero["id"]

    start = isolated_client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "seed": 606},
    )
    assert start.status_code == 200
    exp = start.json()["expedition"]

    # Pick a wilderness hex that is NOT Haven (0,0) and NOT a medical_bunker
    wild_hex = next(
        h
        for h in exp["hexes"]
        if (h["q"], h["r"]) != (0, 0) and h.get("poi") not in ("settlement", "medical_bunker")
    )
    bunker_hex = next(h for h in exp["hexes"] if h.get("poi") == "medical_bunker")

    exp_away = {**exp, "current_q": wild_hex["q"], "current_r": wild_hex["r"]}
    assert (
        isolated_client.put(
            f"/api/characters/{char_id}",
            json={"expedition_state": exp_away},
        ).status_code
        == 200
    )

    # All 3 Haven bay protocols MUST be rejected with HTTP 400 while out in the wild!
    for mode in ("rejuv_chamber", "stasis_chamber", "life_ray"):
        blocked = isolated_client.post(
            "/api/expedition/survival/medical",
            json={"char_id": char_id, "device_mode": mode},
        )
        assert blocked.status_code == 400, f"{mode} should be blocked away from Haven/bunker"
        assert "haven outpost" in blocked.json()["detail"].lower()

    # manifest_mutations remains allowed anywhere in the wasteland
    manifest = isolated_client.post(
        "/api/expedition/survival/medical",
        json={"char_id": char_id, "device_mode": "manifest_mutations"},
    )
    assert manifest.status_code == 200
    assert len(manifest.json()["manifested_mutations"]) == 1

    # referee_override=True bypasses remote block
    ref_stasis = isolated_client.post(
        "/api/expedition/survival/medical",
        json={"char_id": char_id, "device_mode": "stasis_chamber", "referee_override": True},
    )
    assert ref_stasis.status_code == 200

    # Standing on an Ancient Medical Bunker POI permits Rejuv-Chamber cleanly!
    exp_bunker = {**exp, "current_q": bunker_hex["q"], "current_r": bunker_hex["r"]}
    assert (
        isolated_client.put(
            f"/api/characters/{char_id}",
            json={"expedition_state": exp_bunker},
        ).status_code
        == 200
    )
    bunker_rejuv = isolated_client.post(
        "/api/expedition/survival/medical",
        json={"char_id": char_id, "device_mode": "rejuv_chamber"},
    )
    assert bunker_rejuv.status_code == 200
    assert bunker_rejuv.json()["character"]["current_hp"] == 36


# ---------------------------------------------------------------------------
# 9. Field Antidote & Cur-In Dose Ownership & Consumption
# ---------------------------------------------------------------------------


def test_field_antidote_and_cur_in_strictly_consumed_on_survival_and_resolve_choice(
    isolated_client: TestClient,
    game_data: GameData,
) -> None:
    hero = _save_explorer(
        isolated_client,
        _make_explorer(
            name="Toxin Medic",
            cn=9,
            max_hp=40,
            current_hp=40,
            inventory=[
                InventoryItem(
                    name="Field Antidote",
                    quantity=2,
                    notes=CANONICAL_SUPPLY_NOTES["field antidote"],
                ),
                InventoryItem(
                    name="Cur-In Dose",
                    quantity=1,
                    notes=CANONICAL_SUPPLY_NOTES["cur-in dose"],
                ),
            ],
        ),
    )
    char_id = hero["id"]

    # A. /survival/antidote consumes 1 Field Antidote (2 -> 1)
    assert (
        isolated_client.post(
            "/api/expedition/survival/poison",
            json={"char_id": char_id, "intensity": 14, "source": "Viper", "seed": 1},
        ).status_code
        == 200
    )
    anti1 = isolated_client.post(
        "/api/expedition/survival/antidote",
        json={"char_id": char_id, "antidote_intensity": 14, "seed": 2},
    )
    assert anti1.status_code == 200, anti1.text
    assert anti1.json()["consumed_inventory_item"] == "Field Antidote"
    fa_after1 = [i for i in anti1.json()["character"]["inventory"] if i["name"] == "Field Antidote"]
    assert len(fa_after1) == 1 and fa_after1[0]["quantity"] == 1

    # B. /expedition/resolve-choice (use_antidote) consumes the last Field Antidote (1 -> removed!)
    st = isolated_client.post("/api/expedition/start", json={"char_id": char_id, "seed": 313})
    assert st.status_code == 200
    exp = st.json()["expedition"]
    loaded = CharacterSheet.model_validate(st.json()["character"])
    p_res, poisoned = apply_poison_exposure(
        game_data, loaded, intensity=14, source="Spore", rng=random.Random(3)
    )
    haz_id = p_res["hazard_added"]["id"]
    exp["pending_event"] = {
        "id": "evt-p1",
        "event_type": "poison",
        "title": "Poison",
        "hazard_id": haz_id,
        "poison_intensity": 14,
        "resolved": False,
        "choices": [
            {"id": "use_antidote", "label": "Administer Antidote", "style": "primary"},
            {"id": "use_cur_in", "label": "Inject Cur-In Dose", "style": "primary"},
        ],
    }
    assert (
        isolated_client.put(
            f"/api/characters/{char_id}",
            json={"active_hazards": poisoned.active_hazards, "expedition_state": exp},
        ).status_code
        == 200
    )

    rc_anti = isolated_client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": char_id, "choice_id": "use_antidote", "seed": 4},
    )
    assert rc_anti.status_code == 200, rc_anti.text
    inv_names = [i["name"] for i in rc_anti.json()["character"]["inventory"]]
    assert "Field Antidote" not in inv_names

    # C. With 0 Field Antidotes remaining, BOTH /survival/antidote AND resolve-choice reject 400!
    exp["pending_event"]["resolved"] = False
    assert (
        isolated_client.put(
            f"/api/characters/{char_id}",
            json={"active_hazards": poisoned.active_hazards, "expedition_state": exp},
        ).status_code
        == 200
    )
    no_anti_choice = isolated_client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": char_id, "choice_id": "use_antidote", "seed": 5},
    )
    assert no_anti_choice.status_code == 400

    no_anti_api = isolated_client.post(
        "/api/expedition/survival/antidote",
        json={"char_id": char_id, "antidote_intensity": 14, "seed": 5},
    )
    assert no_anti_api.status_code == 400

    # D. Cur-In Dose succeeds via resolve-choice and is consumed (1 -> removed), then 2nd rejected 400
    rc_cur = isolated_client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": char_id, "choice_id": "use_cur_in", "seed": 6},
    )
    assert rc_cur.status_code == 200, rc_cur.text
    assert rc_cur.json()["character"]["inventory"] == []

    # Re-poison -> referee_override=True works on /survival/antidote even with empty pack
    assert (
        isolated_client.post(
            "/api/expedition/survival/poison",
            json={"char_id": char_id, "intensity": 14, "source": "Ref Venom", "seed": 7},
        ).status_code
        == 200
    )
    ref_anti = isolated_client.post(
        "/api/expedition/survival/antidote",
        json={"char_id": char_id, "antidote_intensity": 14, "referee_override": True, "seed": 8},
    )
    assert ref_anti.status_code == 200


# ---------------------------------------------------------------------------
# 10. Robot Release & Reassign State Consistency
# ---------------------------------------------------------------------------


def test_robot_release_and_reassign_preserves_exact_hp_screen_kills_and_repairs(
    isolated_client: TestClient,
) -> None:
    # A. Official Archetype robot (not in workshop_store): damage + kills -> release -> reassign
    #    MUST preserve exact HP, Energy Screen, kills, and destroyed lockout!
    hero = _save_explorer(isolated_client, _make_explorer(name="Drone Handler", domars=500))
    char_id = hero["id"]

    assign_arch = isolated_client.post(
        "/api/workshop/assign-robot",
        json={"char_id": char_id, "robot_slug": "light-cargo-lifter"},
    )
    assert assign_arch.status_code == 200, assign_arch.text
    arch_comp = assign_arch.json()["companion"]
    arch_max_hp = arch_comp["max_hp"]
    assert arch_max_hp >= 10

    # Sync battle damage (9 HP, 5 kills)
    assert (
        isolated_client.post(
            "/api/combat/sync-companion",
            json={
                "char_id": char_id,
                "companion_robot_state": {
                    **arch_comp,
                    "current_hp": 9,
                    "kills": 5,
                    "status": "active",
                },
            },
        ).status_code
        == 200
    )

    # Release -> Reassign -> MUST still be 9 HP and 5 kills (NOT reset to full HP / 0 kills!)
    assert (
        isolated_client.delete(
            f"/api/workshop/assign-robot/{char_id}/light-cargo-lifter"
        ).status_code
        == 200
    )
    reassign_arch = isolated_client.post(
        "/api/workshop/assign-robot",
        json={"char_id": char_id, "robot_slug": "light-cargo-lifter"},
    )
    assert reassign_arch.status_code == 200, reassign_arch.text
    re_comp = reassign_arch.json()["companion"]
    assert re_comp["current_hp"] == 9
    assert re_comp["kills"] == 5

    # Destroy archetype -> release -> reassign MUST reject with 400!
    assert (
        isolated_client.post(
            "/api/combat/sync-companion",
            json={
                "char_id": char_id,
                "companion_robot_state": {
                    **re_comp,
                    "current_hp": 0,
                    "kills": 6,
                    "status": "destroyed",
                },
            },
        ).status_code
        == 200
    )
    assert (
        isolated_client.delete(
            f"/api/workshop/assign-robot/{char_id}/light-cargo-lifter"
        ).status_code
        == 200
    )
    redeploy_dead_arch = isolated_client.post(
        "/api/workshop/assign-robot",
        json={"char_id": char_id, "robot_slug": "light-cargo-lifter"},
    )
    assert redeploy_dead_arch.status_code == 400

    # B. Saved Workshop robot: damage -> release -> reassign -> repair at Haven -> more kills ->
    #    in-place reassign AND release/reassign MUST NEVER revert to stale pre-repair HP or old kills!
    built = isolated_client.post(
        "/api/workshop/robots/build",
        json={
            "name": "Aegis-18",
            "power_source": "B",
            "sensors": ["A", "B"],
            "control_mode": "D",
            "construction": ["A", "B", "C", "E"],
            "movement_kph": 30,
            "weapons": ["Laser Battery"],
            "security_stage": 4,
            "seed": 18,
        },
    )
    assert built.status_code == 200
    saved_bot = isolated_client.post(
        "/api/workshop/saved",
        json={"kind": "robot", "data": built.json()},
    ).json()
    bot_slug = saved_bot["slug"]

    asg1 = isolated_client.post(
        "/api/workshop/assign-robot",
        json={"char_id": char_id, "robot_slug": bot_slug},
    )
    assert asg1.status_code == 200
    bot_comp = asg1.json()["companion"]
    bot_max_hp = bot_comp["max_hp"]
    bot_max_screen = bot_comp["energy_screen_max_hp"]

    # Round 1 combat: drop to 7 HP, 10 Screen, 3 kills -> release -> reassign
    assert (
        isolated_client.post(
            "/api/combat/sync-companion",
            json={
                "char_id": char_id,
                "companion_robot_state": {
                    **bot_comp,
                    "current_hp": 7,
                    "energy_screen_hp": 10,
                    "kills": 3,
                    "status": "active",
                },
            },
        ).status_code
        == 200
    )
    assert (
        isolated_client.delete(f"/api/workshop/assign-robot/{char_id}/{bot_slug}").status_code
        == 200
    )
    asg2 = isolated_client.post(
        "/api/workshop/assign-robot",
        json={"char_id": char_id, "robot_slug": bot_slug},
    )
    assert asg2.status_code == 200
    assert asg2.json()["companion"]["current_hp"] == 7
    assert asg2.json()["companion"]["energy_screen_hp"] == 10
    assert asg2.json()["companion"]["kills"] == 3

    # Repair in Haven -> full HP & Screen, still 3 kills -> in-place reassign MUST keep repaired state!
    haven_rep = isolated_client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "repair_companion", "seed": 1},
    )
    assert haven_rep.status_code == 200, haven_rep.text

    inplace = isolated_client.post(
        "/api/workshop/assign-robot",
        json={"char_id": char_id, "robot_slug": bot_slug},
    )
    assert inplace.status_code == 200
    assert inplace.json()["companion"]["current_hp"] == bot_max_hp
    assert inplace.json()["companion"]["energy_screen_hp"] == bot_max_screen
    assert inplace.json()["companion"]["kills"] == 3

    # Earn 2 more kills (5 total) and take slight damage via aftermath -> release -> reassign
    aft = isolated_client.post(
        "/api/combat/aftermath",
        json={
            "char_id": char_id,
            "defeated_max_hps": [20],
            "remaining_hp": 30,
            "companion_robot_state": {
                **inplace.json()["companion"],
                "current_hp": bot_max_hp - 4,
                "energy_screen_hp": bot_max_screen - 15,
                "kills": 5,
                "status": "active",
            },
            "roll_salvage": False,
            "save_to_character": True,
        },
    )
    assert aft.status_code == 200
    assert (
        isolated_client.delete(f"/api/workshop/assign-robot/{char_id}/{bot_slug}").status_code
        == 200
    )
    asg3 = isolated_client.post(
        "/api/workshop/assign-robot",
        json={"char_id": char_id, "robot_slug": bot_slug},
    )
    assert asg3.status_code == 200
    final_comp = asg3.json()["companion"]
    assert final_comp["current_hp"] == bot_max_hp - 4
    assert final_comp["energy_screen_hp"] == bot_max_screen - 15
    assert final_comp["kills"] == 5


# ---------------------------------------------------------------------------
# 11. Group Hazard Resolver Single Source of Truth
# ---------------------------------------------------------------------------


def test_group_hazard_paralytic_poison_and_no_resistance_defect_match_saved_sheets(
    isolated_client: TestClient,
) -> None:
    # A. Paralytic poison hitting lethal D (Intensity 14 vs CN 10):
    #    MUST report outcome="paralyzed", fatal=False, is_death=False, fatal_count=0!
    pc_normal = _save_explorer(
        isolated_client,
        _make_explorer(name="Tarn Scout", cn=10, max_hp=36, current_hp=36),
    )

    para_resp = isolated_client.post(
        "/api/referee/group-hazard",
        json={
            "hazard_type": "poison",
            "intensity": 14,
            "paralytic": True,
            "source": "Stun Spider Venom",
            "targets": [
                {"char_id": pc_normal["id"], "name": "Tarn Scout", "constitution": 10},
            ],
            "apply_to_sheets": True,
            "seed": 11,
        },
    )
    assert para_resp.status_code == 200, para_resp.text
    pbody = para_resp.json()
    pr0 = pbody["results"][0]
    assert pr0["outcome"] == "paralyzed"
    assert pr0["fatal"] is False
    assert pr0["is_death"] is False
    assert pbody["summary"]["fatal_count"] == 0
    assert pbody["summary"]["paralyzed_count"] == 1
    assert pbody["sheets_updated"][0]["outcome"] == "paralyzed"

    reloaded_normal = isolated_client.get(f"/api/characters/{pc_normal['id']}").json()
    assert reloaded_normal["current_hp"] == 36
    assert any(h.get("kind") == "paralytic_poison" for h in reloaded_normal["active_hazards"])

    # B. Character with `No Resistance to Poison` defect + high CN 15 vs Intensity 8
    #    (which is normally no_effect '*' on the 1978 table!):
    #    Displayed results[] AND summary MUST escalate to lethal death window matching the saved sheet!
    pc_defect = _save_explorer(
        isolated_client,
        _make_explorer(
            name="Fragile Mutant",
            cn=15,
            max_hp=42,
            current_hp=42,
            physical_mutations=[
                MutationEntry(
                    number=29,
                    name="No Resistance to Poison",
                    category=MutationCategory.PHYSICAL,
                    is_defect=True,
                )
            ],
        ),
    )

    # Dry run (apply_to_sheets=False) STILL honors saved character's defect even when CN is passed!
    dry_def = isolated_client.post(
        "/api/referee/group-hazard",
        json={
            "hazard_type": "poison",
            "intensity": 8,
            "paralytic": False,
            "targets": [
                {"char_id": pc_defect["id"], "name": "Fragile Mutant", "constitution": 15},
            ],
            "apply_to_sheets": False,
            "seed": 22,
        },
    )
    assert dry_def.status_code == 200, dry_def.text
    dry_r0 = dry_def.json()["results"][0]
    assert dry_r0["outcome"] == "death"
    assert dry_r0["fatal"] is True
    assert dry_r0["escalated_no_poison_resistance"] is True
    assert dry_def.json()["summary"]["fatal_count"] == 1
    assert dry_def.json()["summary"]["unaffected_count"] == 0

    # Live application (apply_to_sheets=True): results[], summary, AND saved sheet match 100%!
    live_def = isolated_client.post(
        "/api/referee/group-hazard",
        json={
            "hazard_type": "poison",
            "intensity": 8,
            "paralytic": False,
            "source": "Dart Trap",
            "targets": [
                {"char_id": pc_defect["id"], "name": "Fragile Mutant", "constitution": 15},
            ],
            "apply_to_sheets": True,
            "seed": 22,
        },
    )
    assert live_def.status_code == 200, live_def.text
    lbody = live_def.json()
    lr0 = lbody["results"][0]
    assert lr0["outcome"] == "death"
    assert lr0["fatal"] is True
    assert lr0["is_death"] is True
    assert lr0["escalated_no_poison_resistance"] is True
    assert lbody["summary"]["fatal_count"] == 1
    assert lbody["summary"]["unaffected_count"] == 0

    reloaded_defect = isolated_client.get(f"/api/characters/{pc_defect['id']}").json()
    assert any(
        h.get("kind") == "poisoned" and h.get("lethal_pending") is True
        for h in reloaded_defect["active_hazards"]
    )

    # C. Radiation Immunity & Poison Immunity traits honored consistently
    pc_immune = _save_explorer(
        isolated_client,
        _make_explorer(
            name="Leadblood",
            cn=6,
            max_hp=30,
            current_hp=30,
            physical_mutations=[
                MutationEntry(
                    name="Radiation Immunity",
                    category=MutationCategory.PHYSICAL,
                    is_defect=False,
                ),
                MutationEntry(
                    name="Poison Immunity",
                    category=MutationCategory.PHYSICAL,
                    is_defect=False,
                ),
            ],
        ),
    )
    rad_imm = isolated_client.post(
        "/api/referee/group-hazard",
        json={
            "hazard_type": "radiation",
            "intensity": 18,
            "targets": [{"char_id": pc_immune["id"]}],
            "apply_to_sheets": True,
            "seed": 33,
        },
    )
    assert rad_imm.status_code == 200
    assert rad_imm.json()["results"][0]["outcome"] == "immune"
    assert rad_imm.json()["results"][0]["fatal"] is False
    assert rad_imm.json()["summary"]["fatal_count"] == 0
    assert rad_imm.json()["summary"]["unaffected_count"] == 1
    assert isolated_client.get(f"/api/characters/{pc_immune['id']}").json()["current_hp"] == 30
