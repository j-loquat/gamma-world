"""Phase 17 tests: Living Haven Always-Home Loop, Explorer Identity, Economy/Artifact Fidelity,
8-Sector Frontier, Mechanical Weather, 16 Vignettes, Robot Combat Handoff, and Debrief Flow.
"""

from __future__ import annotations

import json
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
    DerivedModifiers,
    EquippedArmor,
    EquippedWeapon,
    InventoryItem,
    MutationCategory,
    MutationEntry,
    compute_derived_modifiers,
    default_campaign_stats,
)
from app.engine.data_store import load_game_data
from app.engine.equipment import CANONICAL_SUPPLY_NOTES, get_outfitter_catalog
from app.engine.expedition import (
    SECTOR_NAMES,
    generate_expedition_map,
    resolve_expedition_choice,
    start_expedition,
    travel_to_hex,
)
from app.engine.expedition_flavor import narrate_survival_event
from app.engine.survival import _optional_flavor, apply_poison_exposure
from app.engine.workshop import roll_companion_robot
from app.engine.world_lore import (
    HAVEN_SUPPLIES,
    SECTOR_ATLAS,
    WASTELAND_VIGNETTES,
    WEATHER_CONDITIONS,
    parse_salvage_domar_pouch,
)
from app.server.app import create_app
from app.server.config import APP_ROOT, REPO_ROOT, Settings


@pytest.fixture(scope="module")
def game_data():
    return load_game_data(REPO_ROOT / "data")


@pytest.fixture()
def client(tmp_path: Path):
    settings = Settings(
        app_root=APP_ROOT,
        repo_root=REPO_ROOT,
        data_dir=REPO_ROOT / "data",
        web_dir=REPO_ROOT / "web",
        characters_dir=tmp_path / "characters",
        workshop_dir=tmp_path / "workshop",
        legacy_characters_dir=None,
        images_dir=REPO_ROOT / "assets" / "images",
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


def _make_hero(
    *,
    name: str = "Kira Ashwalker",
    char_type: CharacterType = CharacterType.MUTATED_ANIMAL,
    species: str | None = "Wolf",
    domars: int = 120,
    xp: int = 0,
    max_hp: int = 40,
    current_hp: int = 40,
    attributes: Attributes | None = None,
    physical_mutations: list[MutationEntry] | None = None,
    mental_mutations: list[MutationEntry] | None = None,
    equipped_weapons: list[EquippedWeapon] | None = None,
    equipped_armor: EquippedArmor | None = None,
    has_shield: bool = False,
    inventory: list[InventoryItem] | None = None,
    companions: list[dict[str, Any]] | None = None,
    active_hazards: list[dict[str, Any]] | None = None,
    origin: str = "",
    backstory: str = "",
    completed_sectors: list[dict[str, Any]] | None = None,
) -> CharacterSheet:
    attrs = attributes or Attributes(
        mental_strength=13,
        intelligence=14,
        dexterity=14,
        charisma=13,
        constitution=14,
        physical_strength=14,
    )
    mods = compute_derived_modifiers(attrs, char_type)
    return CharacterSheet(
        name=name,
        character_type=char_type,
        base_animal_species=species,
        attributes=attrs,
        modifiers=DerivedModifiers.model_validate(mods.model_dump()),
        max_hp=max_hp,
        current_hp=current_hp,
        armor_class=10,
        domars=domars,
        xp=xp,
        origin=origin,
        backstory=backstory,
        physical_mutations=physical_mutations or [],
        mental_mutations=mental_mutations or [],
        equipped_weapons=equipped_weapons or [],
        equipped_armor=equipped_armor,
        has_shield=has_shield,
        inventory=inventory or [],
        companions=companions or [],
        active_hazards=active_hazards or [],
        completed_sectors=completed_sectors or [],
    )


def _save_hero(
    client: TestClient,
    sheet: CharacterSheet,
    *,
    include_starter_kit: bool = False,
) -> dict[str, Any]:
    resp = client.post(
        "/api/characters",
        json={
            "character": sheet.model_dump(mode="json"),
            "include_starter_kit": include_starter_kit,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# 1. Explorer Identity & Onboarding
# ---------------------------------------------------------------------------


def test_legacy_character_json_loads_with_safe_defaults(tmp_path: Path, game_data) -> None:
    chars_dir = tmp_path / "characters"
    chars_dir.mkdir(parents=True)
    legacy_payload = _make_hero(name="Old School Rex").model_dump(mode="json")
    legacy_payload["id"] = "legacy-rex"
    for new_key in ("origin", "completed_sectors", "campaign_stats", "haven_state"):
        legacy_payload.pop(new_key, None)

    (chars_dir / "legacy-rex.json").write_text(json.dumps(legacy_payload), encoding="utf-8")

    store = CharacterStore(chars_dir, None, game_data)
    loaded = store.get_character("legacy-rex")
    assert loaded is not None
    assert loaded.origin == ""
    assert loaded.completed_sectors == []
    assert loaded.campaign_stats == default_campaign_stats()
    assert loaded.haven_state == {}

    summaries = store.list_characters()
    assert len(summaries) == 1
    assert summaries[0].id == "legacy-rex"
    assert summaries[0].expeditions_completed == 0


def test_enriched_character_summary_fields(client: TestClient, game_data) -> None:
    bot = roll_companion_robot(game_data, tier="medical_recon", name="Medi-Scout 9", rng=random.Random(4))
    hero = _make_hero(
        name="Vela Trailblazer",
        domars=245,
        xp=3200,
        origin="Archivist Caravan Scout",
        backstory="Raised beneath the solar arches of Old Metro, tracking lost 2322 vaults across the wastes.",
        inventory=[
            InventoryItem(
                name="Unidentified Ancient Relic (Chart A, d100=42)",
                quantity=1,
                notes="Ruin cache salvage · Condition: Good (60% works). Examine in Artifact Lab to identify.",
            ),
        ],
        companions=[bot],
        active_hazards=[
            {"id": "haz-1", "kind": "poison_window", "intensity": 6, "source": "Venom"},
        ],
        completed_sectors=[
            {"sector_id": "bramble-verge", "sector_name": "Bramble Verge", "objective_completed": True},
        ],
    )
    saved = _save_hero(client, hero)
    char_id = saved["id"]

    start_resp = client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": "Mech-Land Fringe 44", "seed": 55},
    )
    assert start_resp.status_code == 200, start_resp.text

    list_resp = client.get("/api/characters")
    assert list_resp.status_code == 200
    items = list_resp.json()
    assert len(items) == 1
    summary = items[0]
    assert summary["origin"] == "Archivist Caravan Scout"
    assert summary["domars"] == 245
    assert summary["has_expedition"] is True
    assert summary["active_sector"] == "Mech-Land Fringe 44"
    assert summary["companion_name"] == "Medi-Scout 9"
    assert summary["companion_tier"] == "medical_recon"
    assert summary["pending_milestones"] >= 1
    assert summary["unidentified_relic_count"] == 1
    assert summary["active_hazard_count"] == 1
    assert summary["expeditions_completed"] == 1
    assert "Old Metro" in summary["backstory_preview"]
    assert isinstance(summary["explorer_titles"], list)


def test_offline_generate_bio_inline_and_apply_to_character(client: TestClient) -> None:
    payload = {
        "name": "Bramble Jack",
        "character_type": "Mutated Animal",
        "base_animal_species": "Badger",
        "physical_mutations": ["Carapace"],
        "mental_mutations": ["Telepathy"],
        "seed": 1978,
    }
    r1 = client.post("/api/characters/generate-bio", json=payload)
    r2 = client.post("/api/characters/generate-bio", json=payload)
    assert r1.status_code == 200, r1.text
    assert r2.status_code == 200
    b1, b2 = r1.json(), r2.json()
    assert b1 == b2
    assert b1["origin"]
    assert b1["backstory"]
    assert b1["quirk"]
    assert "character" not in b1

    hero = _make_hero(name="Bramble Jack", species="Badger")
    saved = _save_hero(client, hero)
    char_id = saved["id"]

    apply_resp = client.post(
        "/api/characters/generate-bio",
        json={"char_id": char_id, "apply_to_character": True, "seed": 77},
    )
    assert apply_resp.status_code == 200, apply_resp.text
    applied = apply_resp.json()
    assert applied["character"]["origin"] == applied["origin"]
    assert applied["character"]["backstory"] == applied["backstory"]

    reloaded = client.get(f"/api/characters/{char_id}").json()
    assert reloaded["origin"] == applied["origin"]
    assert reloaded["backstory"] == applied["backstory"]


def test_starter_kit_endpoint_and_save_character_flag(client: TestClient) -> None:
    # 1. Explicit endpoint claim + duplicate 400 rejection
    hero = _make_hero(name="Rookie Wren", domars=15)
    saved = _save_hero(client, hero, include_starter_kit=False)
    char_id = saved["id"]

    kit_resp = client.post(f"/api/characters/{char_id}/starter-kit")
    assert kit_resp.status_code == 200, kit_resp.text
    kdata = kit_resp.json()
    assert kdata["claimed"] is True
    assert len(kdata["granted_items"]) >= 4
    ch = kdata["character"]
    assert ch["domars"] >= 60
    assert len(ch["equipped_weapons"]) >= 2
    assert ch["equipped_armor"] is not None
    assert ch["armor_class"] < 10
    assert ch["haven_state"]["starter_kit_claimed"] is True
    inv_names = {i["name"] for i in ch["inventory"]}
    assert "Medi-Kit" in inv_names
    assert "Field Antidote" in inv_names
    assert len(ch["campaign_journal"]) >= 1

    dup_resp = client.post(f"/api/characters/{char_id}/starter-kit")
    assert dup_resp.status_code == 400

    # 2. Automatic claim on POST /api/characters with include_starter_kit=True
    hero2 = _make_hero(name="Rookie Penn", domars=0)
    saved2 = _save_hero(client, hero2, include_starter_kit=True)
    assert saved2["domars"] >= 60
    assert len(saved2["equipped_weapons"]) >= 1
    assert saved2["equipped_armor"] is not None
    assert saved2["haven_state"]["starter_kit_claimed"] is True


# ---------------------------------------------------------------------------
# 2. Economy, Equip Inventory & Artifact Fidelity
# ---------------------------------------------------------------------------


def test_equip_inventory_weapon_armor_and_shield(client: TestClient) -> None:
    hero = _make_hero(
        name="Armorer Dax",
        equipped_armor=EquippedArmor(
            id="furs-or-skins",
            name="Furs or Skins",
            base_ac=8,
        ),
        inventory=[
            InventoryItem(name="Laser Pistol", quantity=1, notes="Chart A · Good (60% works)"),
            InventoryItem(name="Sheath / Piece Metal Armor", quantity=1, notes="Salvaged steel plate"),
            InventoryItem(name="Shield", quantity=1, notes="Reinforced duralloy buckler"),
        ],
    )
    saved = _save_hero(client, hero)
    char_id = saved["id"]

    # Equip weapon from inventory index 0
    eq_w = client.post(
        "/api/combat/equip-inventory",
        json={"char_id": char_id, "inventory_index": 0},
    )
    assert eq_w.status_code == 200, eq_w.text
    wdata = eq_w.json()
    assert wdata["equipped_kind"] == "weapon"
    assert any(w["name"] == "Laser Pistol" for w in wdata["character"]["equipped_weapons"])

    # Equip armor (now index 0: Sheath / Piece Metal Armor) -> swaps Furs or Skins cleanly into inventory & updates AC
    eq_a = client.post(
        "/api/combat/equip-inventory",
        json={"char_id": char_id, "inventory_index": 0},
    )
    assert eq_a.status_code == 200, eq_a.text
    adata = eq_a.json()
    assert adata["equipped_kind"] == "armor"
    assert adata["stowed_previous"] == "Furs or Skins"
    assert adata["character"]["equipped_armor"]["name"] == "Sheath / Piece Metal Armor"
    assert adata["new_ac"] == adata["character"]["armor_class"] == 4
    assert any(i["name"] == "Furs or Skins" for i in adata["character"]["inventory"])
    ac_before_shield = adata["new_ac"]

    # Equip shield (now index 0: Shield) -> improves AC by 1
    eq_s = client.post(
        "/api/combat/equip-inventory",
        json={"char_id": char_id, "inventory_index": 0},
    )
    assert eq_s.status_code == 200, eq_s.text
    sdata = eq_s.json()
    assert sdata["equipped_kind"] == "shield"
    assert sdata["character"]["equipped_shield"] is True
    assert sdata["new_ac"] == ac_before_shield - 1


def test_canonical_supply_pricing_and_stacking(client: TestClient, game_data) -> None:
    catalog = get_outfitter_catalog(game_data)
    outfitter_medikit = next(s for s in catalog["medical_items"] if s["id"] == "medi_kit")
    haven_medikit = next(s for s in HAVEN_SUPPLIES if s["id"] == "medi-kit")
    assert outfitter_medikit["domars_cost"] == 35
    assert haven_medikit["cost_domars"] == 35

    hero = _make_hero(
        name="Quartermaster Sol",
        domars=200,
        inventory=[
            InventoryItem(name="Medi-Kit", quantity=1, notes="Legacy non-canonical note."),
            InventoryItem(name="Field Antidote", quantity=1, notes="Old expedition note."),
        ],
    )
    saved = _save_hero(client, hero)
    char_id = saved["id"]

    b1 = client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "buy_supply", "item_id": "medi-kit"},
    )
    assert b1.status_code == 200, b1.text
    b2 = client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "buy_supply", "item_id": "field-antidote"},
    )
    assert b2.status_code == 200, b2.text
    inv = b2.json()["character"]["inventory"]
    medi_slots = [i for i in inv if i["name"] == "Medi-Kit"]
    anti_slots = [i for i in inv if i["name"] == "Field Antidote"]
    assert len(medi_slots) == 1
    assert medi_slots[0]["quantity"] == 2
    assert medi_slots[0]["notes"] == CANONICAL_SUPPLY_NOTES["medi-kit"]
    assert len(anti_slots) == 1
    assert anti_slots[0]["quantity"] == 2
    assert anti_slots[0]["notes"] == CANONICAL_SUPPLY_NOTES["field antidote"]


def test_molecular_understanding_examination_and_claim_stats(client: TestClient) -> None:
    hero = _make_hero(
        name="Tinker Lyra",
        mental_mutations=[
            MutationEntry(
                name="Molecular Understanding",
                category=MutationCategory.MENTAL,
                is_defect=False,
                description="Automatically decipher Chart A; -2 on Charts B & C.",
            )
        ],
        inventory=[
            InventoryItem(
                name="Unidentified Ancient Relic (Chart A, d100=30)",
                quantity=1,
                notes="Ruin cache salvage · Condition: Good (60% works). Examine in Artifact Lab to identify.",
            )
        ],
    )
    saved = _save_hero(client, hero)
    char_id = saved["id"]

    # Chart A auto-identifies directly to terminal node F (detected from char_id)
    step_a = client.post(
        "/api/artifacts/examine/step",
        json={
            "char_id": char_id,
            "inventory_index": 0,
            "chart_id": "A",
            "current_node": "A",
            "in_score": 11,
            "seed": 12,
        },
    )
    assert step_a.status_code == 200, step_a.text
    da = step_a.json()
    assert da["has_molecular_understanding"] is True
    assert da["next_node"] == "F"
    assert da["terminal"] is True
    assert da["outcome"] == "figured_out"
    assert da["revealed_artifact"] is not None

    # Chart B and Chart C grant -2 molecular modifier
    for chart in ("B", "C"):
        step_bc = client.post(
            "/api/artifacts/examine/step",
            json={
                "chart_id": chart,
                "current_node": "A",
                "in_score": 11,
                "has_molecular_understanding": True,
                "seed": 12,
            },
        )
        assert step_bc.status_code == 200, step_bc.text
        dbc = step_bc.json()
        assert dbc["has_molecular_understanding"] is True
        assert dbc["molecular_modifier"] == -2

    # Claim identified relic -> increments campaign_stats.relics_identified and logs journal
    claim = client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": char_id,
            "item_id_or_name": da["revealed_artifact"]["id"],
            "condition": "Good",
            "action": "stash",
            "inventory_index": 0,
        },
    )
    assert claim.status_code == 200, claim.text
    ch = claim.json()["character"]
    assert ch["campaign_stats"]["relics_identified"] == 1
    assert ch["campaign_journal"][0]["event_type"] == "artifact"


def test_parse_salvage_domar_pouch_standard_and_multiplier() -> None:
    d1 = parse_salvage_domar_pouch("Leather pouch containing (2d10) domars", rng=random.Random(10))
    d2 = parse_salvage_domar_pouch("Leather pouch containing (2d10) domars", rng=random.Random(10))
    assert d1 == d2
    assert d1 is not None and 2 <= d1 <= 20

    # Roll 64 style multiplier pouch: (5d10 x 10)
    m1 = parse_salvage_domar_pouch(
        "Small steel box of antique coins (5d10 x 10) worth 1 domar each",
        rng=random.Random(64),
    )
    m2 = parse_salvage_domar_pouch(
        "Small steel box of antique coins (5d10 x 10) worth 1 domar each",
        rng=random.Random(64),
    )
    assert m1 == m2
    assert m1 is not None and 50 <= m1 <= 500 and m1 % 10 == 0


# ---------------------------------------------------------------------------
# 3. Always-Home Haven Outpost & Homecoming Debrief
# ---------------------------------------------------------------------------


def test_haven_always_home_when_no_expedition_active(client: TestClient) -> None:
    hero = _make_hero(
        name="Haven Wanderer",
        current_hp=18,
        max_hp=40,
        inventory=[
            InventoryItem(
                name="Unidentified Ancient Relic (Chart B, d100=55)",
                quantity=1,
                notes="Ruin cache salvage · Condition: Fair (40% works). Examine in Artifact Lab to identify.",
            ),
            InventoryItem(
                name="Chrome toaster - good condition",
                quantity=2,
                notes="Ruin cache salvage (d100=12).",
            ),
        ],
    )
    saved = _save_hero(client, hero)
    char_id = saved["id"]

    resp = client.get(f"/api/expedition/{char_id}/haven")
    assert resp.status_code == 200, resp.text
    hv = resp.json()
    assert hv["at_haven"] is True
    assert hv["in_active_expedition"] is False
    assert hv["can_enter_haven"] is True
    assert hv["can_recruit_companion"] is True
    assert len(hv["npcs"]) == 4
    assert all(n["portrait_url"].startswith("/assets/images/npcs/") and n["portrait_url"].endswith(".png") for n in hv["npcs"])
    assert all(n["short_id"] in {"orla", "rustjaw", "tilda", "doc_vex"} for n in hv["npcs"])
    assert len(hv["unidentified_relics"]) == 1
    assert hv["total_curiosity_value"] > 0
    assert hv["medical_status"]["needs_healing"] is True
    assert hv["readiness"]["unidentified_relics"] == 1
    assert hv["readiness"]["starter_kit_available"] is True
    assert len(hv["frontier_bulletin"]) >= 2


def test_haven_actions_rest_heal_curiosities_companion_and_orla_cooldown(client: TestClient) -> None:
    hero = _make_hero(
        name="Mara Salvager",
        current_hp=0,
        max_hp=38,
        domars=150,
        active_hazards=[
            {"id": "haz-fatal", "kind": "poison_window", "intensity": 10, "fatal": True, "source": "Viper"},
        ],
        inventory=[
            InventoryItem(name="Radiation intensity indicator - working", quantity=1, notes="Ruin cache salvage (d100=41)."),
            InventoryItem(name="Martian Snovi - sealed tin", quantity=2, notes="Ruin cache salvage (d100=38)."),
            InventoryItem(name="Chrome toaster - good condition", quantity=1, notes="Ruin cache salvage (d100=12)."),
            InventoryItem(name="Silver harmonica - good condition", quantity=1, notes="Ruin cache salvage (d100=88)."),
        ],
    )
    saved = _save_hero(client, hero)
    char_id = saved["id"]

    # 1. rest_heal stabilizes 0 HP fallen explorer and restores full HP when home
    rh = client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "rest_heal", "seed": 1},
    )
    assert rh.status_code == 200, rh.text
    rh_data = rh.json()
    assert rh_data["stabilized"] is True
    assert rh_data["character"]["current_hp"] == 38
    assert rh_data["haven"]["medical_status"]["is_fallen"] is False

    # 2. recruit_companion assigns robot; second recruitment returns 400
    rc = client.post(
        "/api/expedition/haven-action",
        json={
            "char_id": char_id,
            "action": "recruit_companion",
            "tier": "security",
            "companion_name": "Aegis-4",
            "seed": 2,
        },
    )
    assert rc.status_code == 200, rc.text
    assert rc.json()["companion"]["name"] == "Aegis-4"
    assert rc.json()["haven"]["can_recruit_companion"] is False
    rc_dup = client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "recruit_companion", "tier": "utility"},
    )
    assert rc_dup.status_code == 400

    # 3. Shaman Orla lore cooldown (accepts short_id "orla" & full "shaman-orla")
    t1 = client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "talk_npc", "npc_id": "orla", "seed": 3},
    )
    assert t1.status_code == 200, t1.text
    assert t1.json()["unlocked_lore"] is not None
    t2 = client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "talk_npc", "npc_id": "shaman-orla", "seed": 4},
    )
    assert t2.status_code == 200, t2.text
    assert t2.json()["unlocked_lore"] is None

    # 4. use_curiosity: Pocket Radiation Indicator + Martian Snovi (1978 once-per-explorer rule)
    cur_list = client.get(f"/api/expedition/{char_id}/haven").json()["curiosities"]
    rad_item = next(c for c in cur_list if "radiation" in c["name"].lower())
    assert rad_item["usable_curiosity"] is True
    uc_rad = client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "use_curiosity", "inventory_index": rad_item["inventory_index"], "seed": 5},
    )
    assert uc_rad.status_code == 200, uc_rad.text
    assert uc_rad.json()["character"]["haven_state"]["has_rad_detector"] is True

    cur_after_rad = uc_rad.json()["haven"]["curiosities"]
    snovi_item = next(c for c in cur_after_rad if "martian snovi" in c["name"].lower())
    uc_snovi = client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "use_curiosity", "inventory_index": snovi_item["inventory_index"], "seed": 6},
    )
    assert uc_snovi.status_code == 200, uc_snovi.text
    assert uc_snovi.json()["character"]["haven_state"]["snovi_consumed"] is True

    # Second can of Martian Snovi cannot be eaten per 1978 rule -> 400
    snovi_item_2 = next(c for c in uc_snovi.json()["haven"]["curiosities"] if "martian snovi" in c["name"].lower())
    uc_snovi_dup = client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "use_curiosity", "inventory_index": snovi_item_2["inventory_index"]},
    )
    assert uc_snovi_dup.status_code == 400

    # 5. sell_all_curiosities sweeps remaining curiosities (extra Snovi + toaster + harmonica)
    sa = client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "sell_all_curiosities", "seed": 7},
    )
    assert sa.status_code == 200, sa.text
    sa_data = sa.json()
    assert sa_data["total_domars"] > 0
    assert len(sa_data["items_sold"]) == 3
    assert sa_data["haven"]["curiosities"] == []
    assert "slate-curiosity-value" in sa_data["character"]["discovered_lore"]
    assert sa_data["character"]["campaign_stats"]["curiosities_sold"] == 3


def test_end_expedition_debrief_auto_settles_contracts_and_dismiss(client: TestClient) -> None:
    hero = _make_hero(name="Vanguard Orin", domars=100, xp=50)
    saved = _save_hero(client, hero)
    char_id = saved["id"]

    st = client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_name": "Starport Omega Deadzone", "seed": 404},
    )
    assert st.status_code == 200, st.text
    exp = st.json()["expedition"]
    assert len(exp["contracts"]) >= 1

    # Mark first contract completed & unclaimed (and record visited hexes so sync_sector_contract_progress keeps it completed)
    exp["steps_taken"] = 4
    for h in exp["hexes"][:12]:
        h["visited"] = True
    exp["objective_completed"] = True
    contract = exp["contracts"][0]
    contract["accepted"] = True
    contract["completed"] = True
    contract["claimed"] = False

    upd = client.put(f"/api/characters/{char_id}", json={"expedition_state": exp})
    assert upd.status_code == 200, upd.text

    end_resp = client.post("/api/expedition/end", json={"char_id": char_id, "seed": 9})
    assert end_resp.status_code == 200, end_resp.text
    edata = end_resp.json()
    assert edata["ended"] is True
    assert len(edata["contracts_settled"]) >= 1
    debrief = edata["debrief"]
    assert debrief["sector_id"] == "starport-omega-deadzone"
    assert debrief["outcome"] == "vault_breached"
    assert debrief["acknowledged"] is False
    assert debrief["contracts_domars"] > 0
    assert debrief["contracts_xp"] > 0
    assert edata["haven"]["at_haven"] is True
    assert edata["haven"]["last_debrief"]["acknowledged"] is False

    ch = edata["character"]
    assert ch["domars"] == 100 + debrief["contracts_domars"]
    assert ch["xp"] == 50 + debrief["contracts_xp"]
    assert ch["campaign_stats"]["expeditions_completed"] == 1
    assert len(ch["completed_sectors"]) == 1
    assert ch["campaign_journal"][0]["event_type"] == "expedition_end"

    # Dismiss debrief
    dismiss = client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "dismiss_debrief"},
    )
    assert dismiss.status_code == 200, dismiss.text
    assert dismiss.json()["haven"]["last_debrief"]["acknowledged"] is True


# ---------------------------------------------------------------------------
# 4. Living Wasteland, 8 Sectors, Weather, Vignettes & Bug Fixes
# ---------------------------------------------------------------------------


def test_all_8_sectors_generate_biome_weighted_maps_and_codex(client: TestClient, game_data) -> None:
    assert len(SECTOR_ATLAS) == 8
    assert len(SECTOR_NAMES) == 8
    assert "Mech-Land Fringe 44" in SECTOR_NAMES
    assert "Starport Omega Deadzone" in SECTOR_NAMES

    codex = client.get("/api/world/codex").json()
    assert len(codex["sectors"]) == 8
    assert len(codex["weather_conditions"]) == 6
    assert all("modifiers" in w for w in codex["weather_conditions"])

    for idx, sector in enumerate(SECTOR_ATLAS):
        m = generate_expedition_map(game_data, sector_name=sector["name"], seed=100 + idx)
        assert len(m["hexes"]) == 37
        assert m["sector_id"] == sector["id"]
        assert m["difficulty"] == sector["difficulty"]
        rad_spots = [h for h in m["hexes"] if h.get("poi") == "rad_hotspot"]
        assert len(rad_spots) >= 2
        assert all(6 <= int(h["hazard_intensity"]) <= 14 for h in rad_spots)


def test_weather_modifiers_applied_to_evade_and_stage_override(game_data) -> None:
    hero = _make_hero(name="Storm Runner", char_type=CharacterType.HUMANOID)
    _, started = start_expedition(game_data, hero, seed=303)

    # 1. Dust Squall (+1 Evade)
    dust = next(w for w in WEATHER_CONDITIONS if w["id"] == "dust_squall")
    exp_evade = dict(started.expedition_state or {})
    exp_evade["weather"] = dict(dust)
    exp_evade["pending_event"] = {
        "id": "evt-evade-test",
        "event_type": "encounter",
        "title": "Encounter: Badder",
        "target_name": "Badder",
        "creature_slug": "badder",
        "resolved": False,
        "choices": [
            {"id": "evade", "label": "Evade (DX Roll)", "style": "secondary"},
        ],
    }
    char_evade = started.model_copy(deep=True, update={"expedition_state": exp_evade})
    ev_res, _ = resolve_expedition_choice(game_data, char_evade, "evade", rng=random.Random(1))
    assert dust["label"] in ev_res["event"]["mechanics_line"]
    assert "+1" in ev_res["event"]["mechanics_line"]

    # 2. Ion Static Storm (+1 Stage Override)
    ion = next(w for w in WEATHER_CONDITIONS if w["id"] == "ion_static")
    exp_ion = dict(started.expedition_state or {})
    exp_ion["weather"] = dict(ion)
    exp_ion["pending_event"] = {
        "id": "evt-robot-test",
        "event_type": "robot",
        "title": "Security Robotoid",
        "target_name": "Security Robotoid",
        "creature_slug": "security-robotoid",
        "clearance": {
            "can_stand_down": False,
            "status": "hostile",
            "is_psh": False,
            "explorer_stage_id": 0,
        },
        "resolved": False,
        "choices": [
            {"id": "stage_override", "label": "Attempt Stage Override", "style": "primary"},
            {"id": "evade", "label": "Evade Sensors", "style": "secondary"},
        ],
    }
    char_ion = started.model_copy(deep=True, update={"expedition_state": exp_ion})
    ov_res, _ = resolve_expedition_choice(game_data, char_ion, "stage_override", rng=random.Random(2))
    assert ion["label"] in ov_res["event"]["mechanics_line"]
    assert "+1" in ov_res["event"]["mechanics_line"]


def test_16_vignettes_have_bespoke_success_and_twist_prose(game_data) -> None:
    assert len(WASTELAND_VIGNETTES) == 16
    seen_success: set[str] = set()
    seen_twist: set[str] = set()
    for vig in WASTELAND_VIGNETTES:
        sp = str(vig.get("success_prose") or "").strip()
        tp = str(vig.get("twist_prose") or "").strip()
        assert sp and "{explorer}" in sp
        assert tp and "{explorer}" in tp
        seen_success.add(sp)
        seen_twist.add(tp)
    assert len(seen_success) == 16
    assert len(seen_twist) == 16

    # Verify resolve_expedition_choice formats bespoke vignette prose
    hero = _make_hero(name="Sable Scout")
    _, started = start_expedition(game_data, hero, seed=88)
    vig = WASTELAND_VIGNETTES[-1]
    exp = dict(started.expedition_state or {})
    exp["pending_event"] = {
        "id": "evt-vig-custom",
        "event_type": "vignette",
        "vignette_id": vig["id"],
        "title": vig["title"],
        "lore_id": vig.get("lore_id"),
        "resolved": False,
        "choices": [dict(c) for c in vig["choices"]],
    }
    char_vig = started.model_copy(deep=True, update={"expedition_state": exp})
    res, _ = resolve_expedition_choice(game_data, char_vig, "vig_safe", rng=random.Random(5))
    assert res["outcome"] == "vignette_success"
    assert res["event"]["flavor_line"] == vig["success_prose"].format(explorer="Sable Scout")


def test_resolve_choice_natively_handles_use_antidote_and_use_cur_in(client: TestClient, game_data) -> None:
    hero = _make_hero(
        name="Medic Talia",
        attributes=Attributes(
            mental_strength=13,
            intelligence=14,
            dexterity=14,
            charisma=13,
            constitution=9,
            physical_strength=14,
        ),
        inventory=[
            InventoryItem(name="Field Antidote", quantity=1, notes=CANONICAL_SUPPLY_NOTES["field antidote"]),
            InventoryItem(name="Cur-In Dose", quantity=1, notes=CANONICAL_SUPPLY_NOTES["cur-in dose"]),
        ],
    )
    saved = _save_hero(client, hero)
    char_id = saved["id"]

    st = client.post("/api/expedition/start", json={"char_id": char_id, "seed": 212})
    assert st.status_code == 200
    exp = st.json()["expedition"]

    # Inject active poison hazard + pending poison event offering both use_antidote & use_cur_in
    loaded = CharacterSheet.model_validate(st.json()["character"])
    # Intensity 14 vs CN 9 hits lethal D (2-round antidote window) on the 1978 Poison Matrix
    poison_res, poisoned_char = apply_poison_exposure(
        game_data, loaded, intensity=14, source="Test Venom", rng=random.Random(7)
    )
    assert isinstance(poison_res.get("hazard_added"), dict)
    haz_id = poison_res["hazard_added"]["id"]

    exp["pending_event"] = {
        "id": "evt-poison-choice",
        "event_type": "poison",
        "title": "Toxic Hazard (Intensity 14)",
        "hazard_id": haz_id,
        "poison_intensity": 14,
        "resolved": False,
        "choices": [
            {"id": "use_antidote", "label": "Administer Antidote", "style": "primary"},
            {"id": "use_cur_in", "label": "Inject Cur-In Dose", "style": "primary"},
            {"id": "dismiss", "label": "Continue", "style": "secondary"},
        ],
    }
    client.put(
        f"/api/characters/{char_id}",
        json={
            "active_hazards": poisoned_char.active_hazards,
            "current_hp": max(10, poisoned_char.current_hp),
            "expedition_state": exp,
        },
    )

    cur_resp = client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": char_id, "choice_id": "use_cur_in", "seed": 3},
    )
    assert cur_resp.status_code == 200, cur_resp.text
    assert cur_resp.json()["outcome"] == "cur_in_applied"
    assert cur_resp.json()["event"]["resolved"] is True
    assert cur_resp.json()["character"]["active_hazards"] == []

    # Now re-poison and test use_antidote
    exp["pending_event"]["resolved"] = False
    client.put(
        f"/api/characters/{char_id}",
        json={
            "active_hazards": poisoned_char.active_hazards,
            "expedition_state": exp,
        },
    )
    anti_resp = client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": char_id, "choice_id": "use_antidote", "seed": 4},
    )
    assert anti_resp.status_code == 200, anti_resp.text
    assert anti_resp.json()["outcome"] == "antidote_applied"
    assert anti_resp.json()["event"]["resolved"] is True


def test_wild_robot_encounter_fight_arena_and_official_robot_combat_start(
    client: TestClient,
    game_data,
) -> None:
    hero = _make_hero(name="Chrome Hunter")
    saved = _save_hero(client, hero, include_starter_kit=True)
    char_id = saved["id"]

    # 1. Official robot archetype slugs work directly in POST /api/combat/start
    for slug in ("light-cargo-lifter", "security-robotoid"):
        cmb = client.post(
            "/api/combat/start",
            json={"char_id": char_id, "creature_slug": slug, "seed": 17},
        )
        assert cmb.status_code == 200, cmb.text
        cdata = cmb.json()
        assert cdata["creature"]["slug"] == slug
        assert len(cdata["monsters"]) == 1

    # 2. Verify a wild expedition Robot encounter exposes creature_slug + fight_arena choice
    found_robot_event: dict[str, Any] | None = None
    for seed in range(1, 180):
        _, started = start_expedition(game_data, hero, seed=seed)
        # Travel onto an adjacent non-POI ruins hex if present, or (1, 0)
        neighbors = [
            h
            for h in started.expedition_state["hexes"]
            if (h["q"], h["r"]) in {(1, 0), (1, -1), (0, -1), (-1, 0), (-1, 1), (0, 1)}
            and h.get("poi") is None
        ]
        if not neighbors:
            continue
        target = neighbors[0]
        res, _ = travel_to_hex(game_data, started, int(target["q"]), int(target["r"]), rng=random.Random(seed))
        if res["event"].get("event_type") == "robot":
            found_robot_event = res["event"]
            break

    assert found_robot_event is not None, "Expected at least one wild Robot encounter across seeded travels"
    assert found_robot_event.get("creature_slug")
    assert found_robot_event.get("encounter_roll", {}).get("count") == 1
    choice_ids = {c["id"] for c in found_robot_event.get("choices", [])}
    assert "fight_arena" in choice_ids


def test_narrate_survival_event_and_survival_flavor_hook() -> None:
    for key, kwargs in (
        ("radiation_damage", {"explorer_name": "Kira", "intensity": 8, "damage_taken": 9}),
        ("poison_damage", {"explorer_name": "Kira", "intensity": 7, "damage_taken": 6}),
        ("antidote_cur_in", {"explorer_name": "Kira"}),
        ("antidote_success", {"explorer_name": "Kira", "poison_intensity": 10, "antidote_intensity": 10, "converted_damage": 3}),
        ("rejuv_chamber", {"explorer_name": "Kira", "hp_restored": 14, "cleared_count": 1}),
        (
            "manifest_mutations",
            {
                "explorer_name": "Kira",
                "manifested_mutations": [{"name": "Wings", "category": "physical", "is_defect": False}],
            },
        ),
    ):
        line = narrate_survival_event(key, rng=random.Random(42), **kwargs)
        assert isinstance(line, str) and len(line) > 10

    hook_line = _optional_flavor(
        "radiation_damage",
        {"explorer_name": "Kira", "intensity": 8, "damage_taken": 9},
        "FALLBACK_SENTINEL",
        rng=random.Random(42),
    )
    assert isinstance(hook_line, str) and len(hook_line) > 10
    assert hook_line != "FALLBACK_SENTINEL"
