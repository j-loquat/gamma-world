"""Phase 22 tests: Phase 3 Characters, Referee Hazards & Packet Concurrency Integrity.

Verifies every Phase 3 backend invariant using strictly isolated ``tmp_path`` stores:
1. Manual mutation finalization enforces 1978 Time Field Manipulation prerequisites
   (Intelligence 18+ AND non-defect Heightened Intelligence), and Method 2 generation
   filters Time Field Manipulation out of selectable_mental whenever IN < 18.
2. Referee Group Hazard resolver rejects mismatched (char_id, name) pairs with HTTP 400
   without touching disk (for both apply_to_sheets=True and False), returns authoritative
   sheet_name on match/omitted name, resolves >10 targets (12) in one call, and enforces
   the 50-target schema cap (51 -> HTTP 422).
3. Campaign prep packet optimistic concurrency tracks packet_revision (1 -> 2 -> 3),
   rejects stale expected_revision with HTTP 409 Conflict without overwriting newer data,
   and loads legacy packets lacking packet_revision as revision 0 -> saves to revision 1.
4. Character partial PUT preserves sibling origin, backstory, and notes across tabs.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.engine.campaign_store import CampaignStore
from app.engine.characters import (
    HEIGHTENED_INTELLIGENCE,
    TIME_FIELD_MANIPULATION,
    AttributeRollMethod,
    Attributes,
    CharacterSheet,
    CharacterType,
    DerivedModifiers,
    GenerateCharacterRequest,
    IntermediateCharacter,
    MutationCategory,
    MutationSelectionMethod,
    MutationSlot,
    generate_character,
)
from app.server.app import create_app
from app.server.config import APP_ROOT, REPO_ROOT, Settings


@pytest.fixture()
def isolated_client(tmp_path: Path) -> TestClient:
    """Create a FastAPI TestClient backed exclusively by isolated tmp_path stores."""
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
    name: str,
    cn: int = 12,
    intelligence: int = 14,
    origin: str = "",
    backstory: str = "",
    notes: str = "",
    max_hp: int = 40,
    current_hp: int = 40,
) -> CharacterSheet:
    return CharacterSheet(
        name=name,
        character_type=CharacterType.HUMANOID,
        origin=origin,
        backstory=backstory,
        notes=notes,
        attributes=Attributes(
            mental_strength=12,
            intelligence=intelligence,
            dexterity=12,
            charisma=12,
            constitution=cn,
            physical_strength=12,
        ),
        modifiers=DerivedModifiers(),
        max_hp=max_hp,
        current_hp=current_hp,
        armor_class=8,
    )


def _save_explorer(client: TestClient, sheet: CharacterSheet) -> dict[str, Any]:
    resp = client.post(
        "/api/characters",
        json={"character": sheet.model_dump(mode="json")},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _make_mental_choice_intermediate(intelligence: int) -> dict[str, Any]:
    attrs = Attributes(
        mental_strength=14,
        intelligence=intelligence,
        dexterity=12,
        charisma=12,
        constitution=12,
        physical_strength=12,
    )
    inter = IntermediateCharacter(
        name="Chrono Test",
        character_type=CharacterType.HUMANOID,
        attributes=attrs,
        modifiers=DerivedModifiers(),
        max_hp=36,
        domars=120,
        mutation_slots=[
            MutationSlot(
                slot_id="mental-0",
                category=MutationCategory.MENTAL,
                slot_index=1,
                is_choice_required=True,
                is_defect_slot=False,
            ),
            MutationSlot(
                slot_id="mental-1",
                category=MutationCategory.MENTAL,
                slot_index=2,
                is_choice_required=True,
                is_defect_slot=False,
            ),
        ],
    )
    return inter.model_dump(mode="json")


def test_manual_mutation_finalization_enforces_time_field_manipulation_prerequisites(
    isolated_client: TestClient,
) -> None:
    """Enforce IN 18+ and Heightened Intelligence on finalize and filter on generate."""
    # IN 11 and IN 17 must both reject Time Field Manipulation even with Absorption.
    for low_in in (11, 17):
        resp = isolated_client.post(
            "/api/characters/finalize",
            json={
                "intermediate": _make_mental_choice_intermediate(low_in),
                "selections": {
                    "mental-0": "Absorption",
                    "mental-1": TIME_FIELD_MANIPULATION,
                },
            },
        )
        assert resp.status_code == 400, f"Expected 400 for IN {low_in}, got {resp.text}"
        detail = resp.json()["detail"]
        assert "18" in detail
        assert HEIGHTENED_INTELLIGENCE in detail

    # IN 18 without Heightened Intelligence must also fail with HTTP 400.
    missing_hi = isolated_client.post(
        "/api/characters/finalize",
        json={
            "intermediate": _make_mental_choice_intermediate(18),
            "selections": {
                "mental-0": "Telepathy",
                "mental-1": TIME_FIELD_MANIPULATION,
            },
        },
    )
    assert missing_hi.status_code == 400, missing_hi.text
    missing_detail = missing_hi.json()["detail"]
    assert "18" in missing_detail
    assert HEIGHTENED_INTELLIGENCE in missing_detail

    # IN 18 WITH Heightened Intelligence succeeds and preserves both mental mutations.
    valid_resp = isolated_client.post(
        "/api/characters/finalize",
        json={
            "intermediate": _make_mental_choice_intermediate(18),
            "selections": {
                "mental-0": HEIGHTENED_INTELLIGENCE,
                "mental-1": TIME_FIELD_MANIPULATION,
            },
        },
    )
    assert valid_resp.status_code == 200, valid_resp.text
    final_sheet = valid_resp.json()
    mental_names = {m["name"] for m in final_sheet["mental_mutations"]}
    assert mental_names == {HEIGHTENED_INTELLIGENCE, TIME_FIELD_MANIPULATION}

    # Verify generate_character(method_2) filters TFM when IN < 18 and includes it when IN >= 18.
    data = isolated_client.app.state.game_data
    low_in_seed: int | None = None
    high_in_seed: int | None = None
    for seed in range(1, 500):
        res = generate_character(
            GenerateCharacterRequest(
                name="Seed Scout",
                character_type=CharacterType.HUMANOID,
                attribute_method=AttributeRollMethod.HEROIC_4D6,
                mutation_method=MutationSelectionMethod.PLAYER_CHOICE_DEFECT_ASSIGN,
                choose_defects=False,
            ),
            data,
            rng=random.Random(seed),
        )
        if res.status != "pending_choices" or res.intermediate is None:
            continue
        rolled_in = res.intermediate.attributes.intelligence
        if rolled_in < 18 and low_in_seed is None:
            low_in_seed = seed
        if rolled_in >= 18 and high_in_seed is None:
            high_in_seed = seed
        if low_in_seed is not None and high_in_seed is not None:
            break

    assert low_in_seed is not None, "Expected to find a seed with IN < 18"
    assert high_in_seed is not None, "Expected to find a seed with IN >= 18"

    low_gen = isolated_client.post(
        "/api/characters/generate",
        json={
            "name": "Low IN",
            "character_type": CharacterType.HUMANOID.value,
            "attribute_method": AttributeRollMethod.HEROIC_4D6.value,
            "mutation_method": MutationSelectionMethod.PLAYER_CHOICE_DEFECT_ASSIGN.value,
            "choose_defects": False,
            "seed": low_in_seed,
        },
    )
    assert low_gen.status_code == 200, low_gen.text
    low_payload = low_gen.json()
    assert low_payload["intermediate"]["attributes"]["intelligence"] < 18
    assert TIME_FIELD_MANIPULATION not in {
        m["name"] for m in low_payload["selectable_mental"]
    }

    high_gen = isolated_client.post(
        "/api/characters/generate",
        json={
            "name": "High IN",
            "character_type": CharacterType.HUMANOID.value,
            "attribute_method": AttributeRollMethod.HEROIC_4D6.value,
            "mutation_method": MutationSelectionMethod.PLAYER_CHOICE_DEFECT_ASSIGN.value,
            "choose_defects": False,
            "seed": high_in_seed,
        },
    )
    assert high_gen.status_code == 200, high_gen.text
    high_payload = high_gen.json()
    assert high_payload["intermediate"]["attributes"]["intelligence"] >= 18
    assert TIME_FIELD_MANIPULATION in {
        m["name"] for m in high_payload["selectable_mental"]
    }


def test_referee_group_hazard_rejects_mismatched_saved_name_and_supports_more_than_ten_targets(
    isolated_client: TestClient,
) -> None:
    """Reject mismatched (char_id, name), preserve disk state, and allow 11-50 targets."""
    alpha = _save_explorer(isolated_client, _make_explorer(name="Alpha", cn=10, max_hp=40, current_hp=40))
    beta = _save_explorer(isolated_client, _make_explorer(name="Beta", cn=12, max_hp=40, current_hp=40))
    alpha_id = alpha["id"]
    beta_id = beta["id"]

    # Mismatch with apply_to_sheets=True -> HTTP 400 and neither sheet modified.
    mismatch_apply = isolated_client.post(
        "/api/referee/group-hazard",
        json={
            "hazard_type": "radiation",
            "intensity": 14,
            "apply_to_sheets": True,
            "seed": 42,
            "targets": [{"char_id": alpha_id, "name": "Beta"}],
        },
    )
    assert mismatch_apply.status_code == 400, mismatch_apply.text
    assert "Beta" in mismatch_apply.json()["detail"]
    assert "Alpha" in mismatch_apply.json()["detail"]

    alpha_after_fail = isolated_client.get(f"/api/characters/{alpha_id}").json()
    beta_after_fail = isolated_client.get(f"/api/characters/{beta_id}").json()
    assert alpha_after_fail["current_hp"] == 40
    assert alpha_after_fail["active_hazards"] == []
    assert alpha_after_fail["updated_at"] == alpha["updated_at"]
    assert beta_after_fail["current_hp"] == 40
    assert beta_after_fail["active_hazards"] == []
    assert beta_after_fail["updated_at"] == beta["updated_at"]

    # Same mismatch with apply_to_sheets=False -> HTTP 400.
    mismatch_dry = isolated_client.post(
        "/api/referee/group-hazard",
        json={
            "hazard_type": "poison",
            "intensity": 12,
            "apply_to_sheets": False,
            "seed": 42,
            "targets": [{"char_id": alpha_id, "name": "Beta"}],
        },
    )
    assert mismatch_dry.status_code == 400, mismatch_dry.text

    # Matching name with apply_to_sheets=True -> HTTP 200, updates Alpha, leaves Beta untouched.
    matched = isolated_client.post(
        "/api/referee/group-hazard",
        json={
            "hazard_type": "radiation",
            "intensity": 14,
            "apply_to_sheets": True,
            "seed": 7,
            "targets": [{"char_id": alpha_id, "name": "Alpha"}],
        },
    )
    assert matched.status_code == 200, matched.text
    matched_data = matched.json()
    entry = matched_data["results"][0]
    assert entry["name"] == "Alpha"
    assert entry["sheet_name"] == "Alpha"
    assert entry["applied_to_sheet"] is True
    assert matched_data["sheets_updated"][0]["sheet_name"] == "Alpha"
    beta_untouched = isolated_client.get(f"/api/characters/{beta_id}").json()
    assert beta_untouched["current_hp"] == 40
    assert beta_untouched["active_hazards"] == []

    # Omitted name (None) resolves authoritative sheet_name cleanly.
    omitted_name = isolated_client.post(
        "/api/referee/group-hazard",
        json={
            "hazard_type": "poison",
            "intensity": 8,
            "apply_to_sheets": False,
            "seed": 9,
            "targets": [{"char_id": beta_id, "name": None}],
        },
    )
    assert omitted_name.status_code == 200, omitted_name.text
    assert omitted_name.json()["results"][0]["name"] == "Beta"
    assert omitted_name.json()["results"][0]["sheet_name"] == "Beta"

    # Resolve 12 saved explorers in ONE request (exceeds legacy 10-target limit).
    scouts = [
        _save_explorer(isolated_client, _make_explorer(name=f"Scout {i}", cn=10 + (i % 5)))
        for i in range(1, 13)
    ]
    twelve_resp = isolated_client.post(
        "/api/referee/group-hazard",
        json={
            "hazard_type": "radiation",
            "intensity": 10,
            "apply_to_sheets": False,
            "seed": 123,
            "targets": [{"char_id": s["id"], "name": s["name"]} for s in scouts],
        },
    )
    assert twelve_resp.status_code == 200, twelve_resp.text
    twelve_data = twelve_resp.json()
    assert twelve_data["target_count"] == 12
    assert len(twelve_data["results"]) == 12
    assert [r["index"] for r in twelve_data["results"]] == list(range(1, 13))
    assert [r["sheet_name"] for r in twelve_data["results"]] == [s["name"] for s in scouts]

    # Submitting 51 targets exceeds max_length=50 -> HTTP 422.
    too_many = isolated_client.post(
        "/api/referee/group-hazard",
        json={
            "hazard_type": "radiation",
            "intensity": 10,
            "targets": [{"name": f"Target {i}", "constitution": 10} for i in range(51)],
        },
    )
    assert too_many.status_code == 422, too_many.text


def test_campaign_prep_packet_optimistic_concurrency_prevents_silent_overwrite(
    isolated_client: TestClient,
) -> None:
    """Protect packet PUTs with packet_revision/expected_revision and support legacy packets."""
    create_resp = isolated_client.post(
        "/api/referee/packets",
        json={
            "title": "Session 12: Reactor Vault",
            "campaign_name": "Gamma World 2471",
            "session_number": 12,
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    created = create_resp.json()
    slug = created["slug"]
    assert created["packet_revision"] == 1

    loc_a = {"name": "Location A", "kind": "ancient_building"}
    loc_b = {"name": "Location B", "kind": "spaceport"}

    # Tab A pins Location A using revision 1 -> revision 2.
    tab_a_resp = isolated_client.put(
        f"/api/referee/packets/{slug}",
        json={"locations": [loc_a], "expected_revision": 1},
    )
    assert tab_a_resp.status_code == 200, tab_a_resp.text
    tab_a_pkt = tab_a_resp.json()
    assert tab_a_pkt["packet_revision"] == 2
    assert [loc["name"] for loc in tab_a_pkt["locations"]] == ["Location A"]

    # Tab B submits stale expected_revision=1 -> HTTP 409 Conflict; Location A preserved.
    stale_resp = isolated_client.put(
        f"/api/referee/packets/{slug}",
        json={"locations": [loc_b], "expected_revision": 1},
    )
    assert stale_resp.status_code == 409, stale_resp.text

    check_after_conflict = isolated_client.get(f"/api/referee/packets/{slug}")
    assert check_after_conflict.status_code == 200, check_after_conflict.text
    current_pkt = check_after_conflict.json()
    assert current_pkt["packet_revision"] == 2
    assert [loc["name"] for loc in current_pkt["locations"]] == ["Location A"]

    # Tab B refreshes, merges Location B with expected_revision=2 -> revision 3.
    merged_resp = isolated_client.put(
        f"/api/referee/packets/{slug}",
        json={
            "locations": [*current_pkt["locations"], loc_b],
            "expected_revision": current_pkt["packet_revision"],
        },
    )
    assert merged_resp.status_code == 200, merged_resp.text
    merged_pkt = merged_resp.json()
    assert merged_pkt["packet_revision"] == 3
    assert [loc["name"] for loc in merged_pkt["locations"]] == ["Location A", "Location B"]

    # Summary endpoint exposes packet_revision too.
    summaries = isolated_client.get("/api/referee/packets").json()
    summary = next(s for s in summaries if s["slug"] == slug)
    assert summary["packet_revision"] == 3

    # Legacy JSON packet lacking packet_revision loads as 0 and upgrades cleanly to 1.
    store: CampaignStore = isolated_client.app.state.campaign_store
    legacy_slug = "legacy-packet-001"
    store.campaigns_dir.mkdir(parents=True, exist_ok=True)
    legacy_path = store.campaigns_dir / f"{legacy_slug}.json"
    legacy_path.write_text(
        json.dumps(
            {
                "slug": legacy_slug,
                "title": "Legacy Packet",
                "campaign_name": "Old Campaign",
                "session_number": 1,
                "locations": [],
            }
        ),
        encoding="utf-8",
    )

    loaded_legacy = isolated_client.get(f"/api/referee/packets/{legacy_slug}")
    assert loaded_legacy.status_code == 200, loaded_legacy.text
    assert loaded_legacy.json()["packet_revision"] == 0

    upgraded_legacy = isolated_client.put(
        f"/api/referee/packets/{legacy_slug}",
        json={"sector_notes": "Upgraded note", "expected_revision": 0},
    )
    assert upgraded_legacy.status_code == 200, upgraded_legacy.text
    upgraded_data = upgraded_legacy.json()
    assert upgraded_data["packet_revision"] == 1
    assert upgraded_data["sector_notes"] == "Upgraded note"


def test_character_partial_put_preserves_sibling_origin_backstory_and_notes(
    isolated_client: TestClient,
) -> None:
    """Partial PUT updates must leave sibling origin, backstory, and notes untouched."""
    saved = _save_explorer(
        isolated_client,
        _make_explorer(
            name="Lyra Chronicler",
            origin="Origin A",
            backstory="Backstory A",
            notes="Notes A",
        ),
    )
    char_id = saved["id"]

    # Tab B updates only backstory.
    tab_b = isolated_client.put(
        f"/api/characters/{char_id}",
        json={"backstory": "Backstory B"},
    )
    assert tab_b.status_code == 200, tab_b.text
    assert tab_b.json()["origin"] == "Origin A"
    assert tab_b.json()["backstory"] == "Backstory B"
    assert tab_b.json()["notes"] == "Notes A"

    # Tab A updates only notes.
    tab_a = isolated_client.put(
        f"/api/characters/{char_id}",
        json={"notes": "Notes B"},
    )
    assert tab_a.status_code == 200, tab_a.text
    final_sheet = isolated_client.get(f"/api/characters/{char_id}").json()
    assert final_sheet["origin"] == "Origin A"
    assert final_sheet["backstory"] == "Backstory B"
    assert final_sheet["notes"] == "Notes B"
