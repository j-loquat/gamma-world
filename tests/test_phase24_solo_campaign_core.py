"""Phase 24 tests: Solo Campaign core lifecycle, campaign-scoped factions, and Zora compliance."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.engine.character_store import CharacterStore
from app.engine.characters import (
    Attributes,
    CharacterSheet,
    CharacterType,
    EquippedArmor,
    EquippedWeapon,
    InventoryItem,
    MutationCategory,
    MutationEntry,
    compute_derived_modifiers,
)
from app.engine.combat_catalog import compute_character_combat_modifiers
from app.engine.data_store import load_game_data
from app.engine.solo_campaign import (
    HAVEN_FACILITY_IDS,
    INITIAL_FACTION_CLOCK_SPECS,
    CampaignConflictError,
    has_active_campaign,
)
from app.engine.world_lore import adjust_faction_reputation, evaluate_alliance_standing
from app.server.app import create_app
from app.server.config import APP_ROOT, REPO_ROOT, Settings


@pytest.fixture()
def game_data():
    return load_game_data(REPO_ROOT / "data")


@pytest.fixture()
def isolated_client(tmp_path: Path):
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
    app = create_app(settings)
    with TestClient(app) as client:
        yield client, settings


def _make_explorer(game_data, **overrides) -> CharacterSheet:
    attrs = Attributes(
        mental_strength=13,
        intelligence=13,
        dexterity=14,
        charisma=15,
        constitution=14,
        physical_strength=12,
    )
    mods = compute_derived_modifiers(attrs, CharacterType.HUMANOID, game_data.attributes)
    base = {
        "name": "Kira Wanderer",
        "character_type": CharacterType.HUMANOID,
        "origin": "Duralloy Relay",
        "attributes": attrs,
        "modifiers": mods,
        "max_hp": 44,
        "current_hp": 44,
        "armor_class": 3,
        "xp": 3500,
        "xp_milestones_claimed": [3000],
        "xp_to_hit_bonus": 1,
        "xp_non_energy_dmg_per_die": 1,
        "xp_bonus_history": [{"milestone": 3000, "roll": 5, "effect": "+1 to hit"}],
        "domars": 215,
        "gold": 4,
        "stage_id": 2,
        "physical_mutations": [
            MutationEntry(name="Taller", category=MutationCategory.PHYSICAL, is_defect=False),
        ],
        "mental_mutations": [
            MutationEntry(name="Repulsion Field", category=MutationCategory.MENTAL, is_defect=False),
        ],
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
            InventoryItem(name="Medi-Kit", quantity=1, notes="Restores 3d6 HP"),
            InventoryItem(name="Trail Rations", quantity=4, notes="Field rations"),
        ],
        "companions": [
            {"id": "drone-1", "name": "Scout-7", "status": "active", "current_hp": 12, "max_hp": 12},
        ],
        "explorer_titles": ["Wasteland Pioneer"],
        "backstory": "Walked out of the rusted relay bunker at dawn.",
        "notes": "Keep laser cells dry.",
        "portrait_url": "/assets/portraits/kira.png",
    }
    base.update(overrides)
    return CharacterSheet(**base)


def test_campaign_free_state_and_faction_isolation(isolated_client, game_data):
    client, _ = isolated_client
    sheet = _make_explorer(game_data)

    # Pure engine guard: adjusting faction reputation without a campaign raises CampaignConflictError
    with pytest.raises(CampaignConflictError):
        adjust_faction_reputation(sheet, "the-archivists", 10)

    # Save explorer via API
    save_resp = client.post("/api/characters", json={"character": sheet.model_dump(mode="json")})
    assert save_resp.status_code == 201
    saved = save_resp.json()
    char_id = saved["id"]
    assert saved["solo_campaign"] is None
    assert saved["faction_reputation"] == {}

    # GET /api/campaign/{id} reports inactive + can_start only
    status_resp = client.get(f"/api/campaign/{char_id}")
    assert status_resp.status_code == 200
    status = status_resp.json()
    assert status["active"] is False
    assert status["can_start"] is True
    assert status["can_end"] is False
    assert status["campaign"] is None

    # World codex reports zero active campaign and "No Campaign" on all 13 alliances
    codex_resp = client.get("/api/world/codex", params={"char_id": char_id})
    assert codex_resp.status_code == 200
    codex = codex_resp.json()
    assert codex["has_active_campaign"] is False
    assert codex["campaign"] is None
    alliances = codex["alliances"]
    assert len(alliances) == 13
    for alliance in alliances:
        assert alliance["in_campaign"] is False
        assert alliance["reputation"] is None
        assert alliance["standing"] == "No Campaign"
        # Canonical 1978 species/trait reaction_mod is still computed without reputation bonus
        expected = evaluate_alliance_standing(alliance, CharacterSheet.model_validate(saved))
        assert alliance["reaction_mod"] == expected["reaction_mod"]
        assert alliance["reaction_mod"] == int(expected["reaction_mod"])

    # PUT /api/characters/{id} cannot persist faction_reputation while solo_campaign is None
    put_resp = client.put(
        f"/api/characters/{char_id}",
        json={"faction_reputation": {"the-archivists": 55, "healers": 20}},
    )
    assert put_resp.status_code == 200
    assert put_resp.json()["solo_campaign"] is None
    assert put_resp.json()["faction_reputation"] == {}

    # Ending an inactive campaign returns HTTP 409
    end_resp = client.post(f"/api/campaign/{char_id}/end", json={})
    assert end_resp.status_code == 409

    # Unknown or invalid character IDs return 404
    assert client.get("/api/campaign/nonexistent-char-999").status_code == 404
    assert client.get("/api/campaign/BAD_ID!").status_code == 404


def test_start_campaign_initializes_spine_clocks_haven_and_factions(isolated_client, game_data):
    client, _ = isolated_client
    sheet = _make_explorer(game_data)
    char_id = client.post("/api/characters", json={"character": sheet.model_dump(mode="json")}).json()["id"]

    start_resp = client.post(
        f"/api/campaign/{char_id}/start",
        json={"title": "Signal Across Sector 7", "seed": 2471},
    )
    assert start_resp.status_code == 200
    body = start_resp.json()
    assert body["started"] is True
    assert body["active"] is True
    assert body["can_start"] is False
    assert body["can_end"] is True
    assert body["haven"]["has_active_campaign"] is True

    campaign = body["campaign"]
    assert campaign["title"] == "Signal Across Sector 7"
    assert campaign["campaign_revision"] == 1
    assert campaign["campaign_day"] == 1
    assert campaign["spine"]["act"] == 1
    assert campaign["spine"]["act_title"] == "Act I: Static on the Duralloy Line"

    clocks = campaign["factions"]["clocks"]
    assert len(clocks) == 6
    expected_clock_ids = {spec["id"] for spec in INITIAL_FACTION_CLOCK_SPECS}
    assert set(clocks.keys()) == expected_clock_ids
    for clock in clocks.values():
        assert clock["segments"] == 0
        assert clock["max_segments"] == 6

    upgrades = campaign["haven_upgrades"]
    assert set(upgrades.keys()) == set(HAVEN_FACILITY_IDS)
    assert all(rank == 0 for rank in upgrades.values())
    assert campaign["frontier_memory"] == {"sectors": {}, "world_events": []}

    # Double-start returns HTTP 409
    dup_resp = client.post(f"/api/campaign/{char_id}/start", json={"title": "Duplicate"})
    assert dup_resp.status_code == 409

    # World codex now tracks active campaign and Neutral standing
    codex = client.get("/api/world/codex", params={"char_id": char_id}).json()
    assert codex["has_active_campaign"] is True
    assert codex["campaign"]["title"] == "Signal Across Sector 7"
    for alliance in codex["alliances"]:
        assert alliance["in_campaign"] is True
        assert alliance["reputation"] == 0
        assert alliance["standing"] == "Neutral"


def test_active_campaign_play_stale_revision_and_end_campaign_preservation(isolated_client, game_data):
    client, settings = isolated_client
    store = CharacterStore(
        characters_dir=settings.characters_dir,
        legacy_characters_dir=None,
        game_data=game_data,
        images_dir=settings.images_dir,
    )
    sheet = _make_explorer(
        game_data,
        current_hp=0,  # Fallen state must stabilize to >= 1 when campaign ends
        haven_state={
            "last_debrief": {"outcome": "victory"},
            "orla_lore_token": "1:2",
            "released_companions": ["destroyed-bot-01"],
            "claimed_combat_ids": ["cmb-already-settled-99"],
        },
        active_hazards=[
            {"kind": "stasis", "label": "Field Stasis Pod"},
            {"kind": "radiation", "label": "Low-Grade Rad Burn"},
        ],
    )
    saved = store.save_character(sheet)
    char_id = saved.id or ""

    # Claim Starter Kit before or during campaign
    kit_resp = client.post(f"/api/characters/{char_id}/starter-kit")
    assert kit_resp.status_code == 200
    assert kit_resp.json()["character"]["explorer_flags"]["starter_kit_claimed"] is True

    # Start campaign
    start_resp = client.post(f"/api/campaign/{char_id}/start", json={"title": "Dust & Duralloy", "seed": 99})
    assert start_resp.status_code == 200
    started_char = CharacterSheet.model_validate(start_resp.json()["character"])
    assert has_active_campaign(started_char) is True

    # Adjust faction rep, unlock lore, record completed sector & stats
    rep_score, rep_standing, started_char = adjust_faction_reputation(
        started_char, "the-archivists", 30
    )
    assert rep_score == 30
    assert rep_standing != "Neutral"
    started_char = started_char.model_copy(
        update={
            "discovered_lore": ["slate-01", "slate-02"],
            "completed_sectors": [{"sector_id": "sector-1", "outcome": "victory"}],
            "campaign_stats": {
                "expeditions_completed": 2,
                "vaults_breached": 1,
                "combats_won": 3,
                "relics_identified": 2,
                "domars_earned": 150,
                "curiosities_sold": 1,
            },
        }
    )
    pre_end_saved = store.save_character(started_char)
    current_rev = int(pre_end_saved.solo_campaign["campaign_revision"])
    assert current_rev >= 2

    # Start an active wasteland expedition
    exp_resp = client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "sector_id": "sector-7-shattered-spire", "seed": 7},
    )
    assert exp_resp.status_code == 200
    assert exp_resp.json()["character"]["expedition_state"] is not None

    # Stale expected_revision must return HTTP 409
    stale_resp = client.post(
        f"/api/campaign/{char_id}/end",
        json={"expected_revision": current_rev - 1, "reason": "stale-test"},
    )
    assert stale_resp.status_code == 409

    # Valid End Campaign
    fresh_char = store.get_character(char_id)
    assert fresh_char is not None
    expected_rev = int(fresh_char.solo_campaign["campaign_revision"])
    end_resp = client.post(
        f"/api/campaign/{char_id}/end",
        json={"expected_revision": expected_rev, "reason": "completed-arc"},
    )
    assert end_resp.status_code == 200
    end_body = end_resp.json()
    assert end_body["ended"] is True
    assert end_body["active"] is False
    assert end_body["can_start"] is True
    assert end_body["can_end"] is False
    assert end_body["previous_campaign_title"] == "Dust & Duralloy"

    after = end_body["character"]
    # Campaign-scoped state wiped
    assert after["solo_campaign"] is None
    assert after["expedition_state"] is None
    assert after["faction_reputation"] == {}
    assert after["completed_sectors"] == []
    assert after["campaign_journal"] == []
    assert after["discovered_lore"] == []
    assert all(v == 0 for v in after["campaign_stats"].values())
    assert "last_debrief" not in after["haven_state"]
    assert "orla_lore_token" not in after["haven_state"]
    assert all(h.get("kind") != "stasis" for h in after["active_hazards"])

    # Permanent idempotency guards & flags preserved
    assert after["haven_state"]["released_companions"] == ["destroyed-bot-01"]
    assert after["haven_state"]["claimed_combat_ids"] == ["cmb-already-settled-99"]
    assert after["explorer_flags"]["starter_kit_claimed"] is True

    # Starter Kit cannot be re-claimed after End Campaign
    reclaim_resp = client.post(f"/api/characters/{char_id}/starter-kit")
    assert reclaim_resp.status_code == 400

    # Permanent explorer identity, stats, wealth, gear, pack, companion, titles preserved
    assert after["attributes"] == fresh_char.attributes.model_dump()
    assert after["max_hp"] == 44
    assert after["current_hp"] >= 1
    assert after["armor_class"] == fresh_char.armor_class
    assert after["xp"] == 3500
    assert after["xp_milestones_claimed"] == [3000]
    assert after["xp_to_hit_bonus"] == 1
    assert after["xp_non_energy_dmg_per_die"] == 1
    assert after["domars"] == fresh_char.domars
    assert after["gold"] == 4
    assert after["stage_id"] == 2
    assert [m["name"] for m in after["physical_mutations"]] == ["Taller"]
    assert [m["name"] for m in after["mental_mutations"]] == ["Repulsion Field"]
    assert len(after["equipped_weapons"]) == len(fresh_char.equipped_weapons)
    assert after["equipped_armor"]["name"] == "Plastic Armor (Unpowered)"
    assert len(after["inventory"]) == len(fresh_char.inventory)
    assert after["companions"][0]["name"] == "Scout-7"
    assert after["backstory"] == "Walked out of the rusted relay bunker at dawn."
    assert after["notes"] == "Keep laser cells dry."
    assert after["portrait_url"] == "/assets/portraits/kira.png"
    assert after["explorer_titles"] == fresh_char.explorer_titles
    assert "Wasteland Pioneer" in after["explorer_titles"]
    assert any(h.get("kind") == "radiation" for h in after["active_hazards"])


def test_real_roster_is_compliant_and_legacy_characters_removed(game_data):
    chars_dir = REPO_ROOT / "characters"
    char_files = sorted(chars_dir.glob("*.json"))
    names = {p.name for p in char_files}
    assert "zora-1796995861-2d1d52.json" in names
    legacy_deleted = {
        "big-b-1746116888-b518e2.json",
        "felix-1746714338-13e412.json",
        "radiated-roger-1746714420-1b8da3.json",
        "sneaky-steve-1746714551-2f3987.json",
        "wiggles-1753368215-3d82d9.json",
    }
    assert names.isdisjoint(legacy_deleted)

    zora_path = chars_dir / "zora-1796995861-2d1d52.json"
    raw = json.loads(zora_path.read_text(encoding="utf-8"))
    store = CharacterStore(
        characters_dir=chars_dir,
        legacy_characters_dir=None,
        game_data=game_data,
        images_dir=REPO_ROOT / "assets" / "images",
    )
    # Every character currently saved in characters/ must load and validate cleanly.
    for path in char_files:
        loaded = store.get_character(path.stem)
        assert loaded is not None, f"Failed to load saved character {path.name}"
        assert loaded.inventory_revision >= 1
        assert all(bool(item.item_uid) for item in loaded.inventory)

    zora = store.get_character("zora-1796995861-2d1d52")
    assert zora is not None
    assert zora.name == "Zora"
    assert zora.character_type == CharacterType.HUMANOID
    assert zora.attributes.model_dump() == {
        "mental_strength": 13,
        "intelligence": 13,
        "dexterity": 14,
        "charisma": 15,
        "constitution": 15,
        "physical_strength": 12,
    }
    assert zora.max_hp == 59 and zora.current_hp == 59
    assert zora.armor_class == 2
    assert zora.equipped_armor is not None and zora.equipped_armor.name == "Plastic Armor (Unpowered)"
    assert zora.equipped_armor.base_ac == 3
    assert zora.equipped_shield is True
    assert zora.xp == 12102
    assert zora.xp_milestones_claimed == [3000, 6000, 12000]
    assert zora.domars == 737
    assert [(m.name, m.is_defect) for m in zora.physical_mutations] == [("Double Physical Pain", True)]
    assert [(m.name, m.is_defect) for m in zora.mental_mutations] == [("Repulsion Field", False)]
    assert len(zora.equipped_weapons) == 4
    assert zora.equipped_weapons[0].name == "Laser Pistol"
    assert zora.equipped_weapons[0].shots_remaining == 9
    assert zora.equipped_weapons[0].max_shots == 10
    assert len(zora.inventory) == 9
    assert zora.companions[0]["name"] == "Bio-Drone 11"
    assert zora.companions[0]["status"] == "active"

    # Strict campaign-free compliance on disk
    assert raw["solo_campaign"] is None
    assert raw["faction_reputation"] == {}
    assert raw["completed_sectors"] == []
    assert raw["campaign_journal"] == []
    assert raw["discovered_lore"] == []
    assert raw["haven_state"] == {}
    assert raw["expedition_state"] is None
    assert all(v == 0 for v in raw["campaign_stats"].values())
    assert raw["explorer_flags"]["starter_kit_claimed"] is True
    assert raw["inventory_revision"] >= 1
    assert all(bool(item.get("item_uid")) for item in raw["inventory"])
    assert all(bool(wpn.get("item_uid")) for wpn in raw["equipped_weapons"])
    assert bool(raw["equipped_armor"].get("item_uid"))
    assert (chars_dir / "portraits" / "zora-1796995861-2d1d52.png").is_file()

    # Modifiers sanity check
    mods = compute_character_combat_modifiers(zora)
    assert mods["incoming_damage_mult"] == 2.0
    assert [p["name"] for p in mods["active_mental_powers"]] == ["Repulsion Field"]
    assert has_active_campaign(zora) is False
