"""Comprehensive tests for Phase 9A: Portable Bundles, Chronicle Zine & Offline AI Helpers."""

from __future__ import annotations

import base64
import copy
import io
import random
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.engine.bundles import (
    BUNDLE_SCHEMA_VERSION,
    COLONY_BUNDLE_FORMAT,
    EXPLORER_BUNDLE_FORMAT,
    build_chronicle_zine_payload,
    export_colony_bundle,
    export_explorer_bundle,
    import_colony_bundle,
    import_explorer_bundle,
)
from app.engine.character_store import PNG_SIGNATURE
from app.engine.characters import (
    Attributes,
    CharacterSheet,
    CharacterType,
    DerivedModifiers,
    MutationCategory,
    MutationEntry,
)
from app.engine.data_store import load_game_data
from app.engine.inventory_state import MAX_CURRENCY_VALUE
from app.engine.shared_haven import MAX_LOCKER_SLOTS, SharedHavenStore
from app.engine.solo_campaign import build_initial_solo_campaign
from app.engine.vehicles import VEHICLE_CATALOG, _build_rig_record
from app.engine.workshop import roll_companion_robot
from app.server import ai_bridge
from app.server.app import create_app
from app.server.config import APP_ROOT, REPO_ROOT, Settings


def _make_png_bytes(color: tuple[int, int, int] = (46, 125, 50), size: tuple[int, int] = (24, 24)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color=color).save(buf, format="PNG")
    return buf.getvalue()


def _make_png_data_uri(color: tuple[int, int, int] = (46, 125, 50)) -> str:
    encoded = base64.b64encode(_make_png_bytes(color=color)).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _make_plant_explorer(
    game_data: Any,
    *,
    name: str = "Bramblethorn",
    with_campaign: bool = True,
    with_epilogue: bool = False,
) -> CharacterSheet:
    rng = random.Random(1978)
    robot = roll_companion_robot(game_data, rng=rng)
    robot["name"] = "Sprout-7"
    rig = _build_rig_record(VEHICLE_CATALOG["bubble-car"], condition="Good")
    rig["fuel"] = 9
    rig["shield_hp"] = 19

    solo_campaign: dict[str, Any] | None = None
    faction_rep: dict[str, int] = {}
    completed_sectors: list[dict[str, Any]] = []
    discovered_lore: list[str] = []
    titles = ["Botanical Trailblazer"]
    stats = {
        "expeditions_completed": 4,
        "vaults_breached": 3,
        "combats_won": 7,
        "relics_identified": 2,
        "domars_earned": 640,
        "curiosities_sold": 3,
        "sieges_won": 2,
    }
    journal: list[dict[str, Any]] = []

    if with_campaign:
        solo_campaign = build_initial_solo_campaign(
            title="The Green Tide Test Run",
            preset_id="apocalypse-signal-2471",
            seed_code="OAK-1978",
            rng=random.Random(42),
            now_ts=1700000000,
        )
        solo_campaign["campaign_day"] = 12
        solo_campaign["sieges_won"] = 2
        solo_campaign["haven_upgrades"]["med_bay"] = 2
        solo_campaign["haven_upgrades"]["solar_bench"] = 1
        solo_campaign["haven_prosperity"] = {
            "tier": 2,
            "label": "Regional Beacon",
            "total_ranks": 3,
            "completed_sectors": 2,
        }
        solo_campaign["factions"]["reputation"] = {
            "brotherhood-of-thought": 28,
            "the-iron-society": -35,
            "seekers": 12,
        }
        faction_rep = dict(solo_campaign["factions"]["reputation"])
        solo_campaign["frontier_memory"]["sectors"] = {
            "sector-7-shattered-spire": {
                "sector_id": "sector-7-shattered-spire",
                "sector_name": "Sector 7: The Shattered Spire",
                "vault_cleared": True,
                "boon_unlocked": True,
                "sector_boon": {
                    "id": "orbital-relay-telemetry",
                    "name": "Orbital Relay Telemetry",
                    "summary": "+1 bonus revealed POI on future deployments.",
                },
                "remembered_landmarks": ["Cracked Dish Plaza", "Mossy Overpass"],
            },
            "bramble-verge": {
                "sector_id": "bramble-verge",
                "sector_name": "Bramble Verge",
                "vault_cleared": False,
                "boon_unlocked": False,
                "remembered_landmarks": ["Spore Archway"],
            },
        }
        solo_campaign["nemeses"][0]["grudge_level"] = 2
        solo_campaign["nemeses"][0]["bounty_domars"] = 300
        solo_campaign["nemeses"][0]["scars"] = ["Plasma-Charred Pauldron"]
        solo_campaign["nemeses"][1]["status"] = "defeated"
        solo_campaign["nemeses"][1]["defeated_day"] = 9
        completed_sectors = [
            {"sector_id": "sector-7-shattered-spire", "sector_name": "Sector 7: The Shattered Spire"},
            {"sector_id": "bramble-verge", "sector_name": "Bramble Verge"},
        ]
        discovered_lore = ["slate-golden-age", "slate-apocalypse-2322", "slate-life-in-2471"]
        if with_epilogue:
            titles.append("Warden of the 2322 Seal")
            solo_campaign["spine"]["act"] = 4
            solo_campaign["spine"]["act_title"] = "Act IV: Starport Omega — The Apocalypse Core"
            solo_campaign["spine"]["finale_completed"] = True
            solo_campaign["spine"]["finale_choice"] = "seal_core"
            solo_campaign["spine"]["epilogue"] = {
                "choice": "seal_core",
                "title": "Seal the Apocalypse Core Forever",
                "headline": "The Apocalypse Core Sleeps Forever",
                "narrative": "You bolted the 2322 cradle shut beneath Starport Omega.",
                "victor_title": "Warden of the 2322 Seal",
                "image_url": "/assets/images/scenes/epilogue-seal-core.webp",
                "completed_day": 12,
            }

        # Build 30 journal entries (newest-first, mixing filler & high-priority event types)
        for idx in range(30):
            day = 30 - idx
            if idx == 1:
                ev_type = "haven_siege"
                title = "Held the Palisade"
            elif idx == 4:
                ev_type = "vault_objective"
                title = "Breached Relay Vault"
            elif idx == 8:
                ev_type = "nemesis"
                title = "Drove Back Vexra"
            elif idx == 14:
                ev_type = "rescue"
                title = "Pulled Scout Free"
            elif idx == 20:
                ev_type = "lore"
                title = "Decoded Data-Slate"
            elif idx == 29:
                ev_type = "campaign_start"
                title = "Entered the Green Tide"
            else:
                ev_type = "camp"
                title = f"Quiet Camp {day}"
            journal.append(
                {
                    "id": f"jrnl-{idx}",
                    "day": day,
                    "watch": 1 + (idx % 6),
                    "watch_label": "Morning",
                    "hex_coord": "0102",
                    "terrain": "ruins",
                    "event_type": ev_type,
                    "title": title,
                    "flavor": f"Field log for {title}.",
                    "mechanics": f"Log #{idx}",
                }
            )
    else:
        stats = {
            "expeditions_completed": 1,
            "vaults_breached": 0,
            "combats_won": 2,
            "relics_identified": 0,
            "domars_earned": 45,
            "curiosities_sold": 0,
        }

    return CharacterSheet(
        name=name,
        character_type=CharacterType.SENTIENT_PLANT,
        base_animal_species="Ironwood Creeper",
        origin="Bramble Verge",
        attributes=Attributes(
            mental_strength=14,
            intelligence=15,
            dexterity=12,
            charisma=11,
            constitution=16,
            physical_strength=13,
        ),
        modifiers=DerivedModifiers(
            in_artifact_mod=0,
            dx_to_hit_mod=0,
            ps_damage_mod=0,
            ch_reaction_mod=0,
            ch_max_followers=4,
            ch_morale_mod=0,
            psh_robot_recognition=False,
        ),
        max_hp=42,
        current_hp=38,
        armor_class=6,
        xp=1450,
        domars=275,
        physical_mutations=[
            MutationEntry(
                name="Thorns",
                category=MutationCategory.PLANT,
                is_defect=False,
                description="Razor thorns deter melee attackers.",
            ),
            MutationEntry(
                name="Light Dependency",
                category=MutationCategory.PLANT,
                is_defect=True,
                description="Needs sunlight daily.",
            ),
        ],
        mental_mutations=[
            MutationEntry(
                name="Empathy",
                category=MutationCategory.MENTAL,
                is_defect=False,
                description="Senses emotional intent.",
            )
        ],
        companions=[robot],
        explorer_titles=titles,
        completed_sectors=completed_sectors,
        discovered_lore=discovered_lore,
        faction_reputation=faction_rep,
        campaign_stats=stats,
        campaign_journal=journal,
        haven_state={
            "motor_pool": {
                "active_vehicle_id": rig["vehicle_uid"],
                "vehicles": [rig],
            }
        },
        solo_campaign=solo_campaign,
        backstory="Awakened amid ruined botanical domes in 2471 AD.",
        notes="Keep away from defoliants.",
    )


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
        campaigns_dir=tmp_path / "campaigns",
    )


@pytest.fixture()
def client(isolated_settings: Settings):
    app = create_app(isolated_settings)
    with TestClient(app) as test_client:
        yield test_client


def test_explorer_bundle_roundtrip_with_portrait_and_campaign(
    client: TestClient,
    game_data: Any,
    isolated_settings: Settings,
) -> None:
    sheet = _make_plant_explorer(game_data, with_campaign=True, with_epilogue=True)
    create_resp = client.post(
        "/api/characters",
        json={
            "character": sheet.model_dump(mode="json"),
            "portrait_base64": _make_png_data_uri(color=(20, 90, 50)),
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    created = create_resp.json()
    source_id = created["id"]

    export_resp = client.get(f"/api/bundles/explorer/{source_id}")
    assert export_resp.status_code == 200, export_resp.text
    bundle = export_resp.json()
    assert bundle["format"] == EXPLORER_BUNDLE_FORMAT
    assert bundle["schema_version"] == BUNDLE_SCHEMA_VERSION
    assert bundle["summary"]["source_id"] == source_id
    assert bundle["summary"]["has_portrait"] is True
    assert bundle["summary"]["has_active_campaign"] is True
    assert bundle["summary"]["vehicle_count"] == 1
    assert bundle["summary"]["title_count"] == 2
    assert bundle["portrait_data_uri"].startswith("data:image/png;base64,")

    # Import via API with optional rename
    import_resp = client.post(
        "/api/bundles/explorer/import",
        json={"bundle": bundle, "new_name": "Bramblethorn Clone"},
    )
    assert import_resp.status_code == 201, import_resp.text
    imp_data = import_resp.json()
    assert imp_data["imported"] is True
    imported = imp_data["character"]
    new_id = imported["id"]

    assert new_id != source_id
    assert imported["name"] == "Bramblethorn Clone"
    assert imported["character_type"] == CharacterType.SENTIENT_PLANT.value
    assert imported["base_animal_species"] == "Ironwood Creeper"
    assert imported["xp"] == 1450
    assert imported["domars"] == 275
    assert [m["name"] for m in imported["physical_mutations"]] == ["Thorns", "Light Dependency"]
    assert imported["physical_mutations"][1]["is_defect"] is True
    assert imported["companions"][0]["name"] == "Sprout-7"
    assert imported["haven_state"]["motor_pool"]["vehicles"][0]["catalog_id"] == "bubble-car"
    assert imported["solo_campaign"]["seed_code"] == "OAK-1978"
    assert imported["faction_reputation"]["brotherhood-of-thought"] == 28
    assert imported["portrait_url"] == f"/assets/portraits/{new_id}.png"

    # Restored portrait exists on disk AND serves HTTP 200 with valid PNG signature
    portrait_file = isolated_settings.characters_dir / "portraits" / f"{new_id}.png"
    assert portrait_file.is_file()
    portrait_http = client.get(imported["portrait_url"])
    assert portrait_http.status_code == 200
    assert portrait_http.content.startswith(PNG_SIGNATURE)

    # Original explorer remains intact on disk
    orig_resp = client.get(f"/api/characters/{source_id}")
    assert orig_resp.status_code == 200
    assert orig_resp.json()["name"] == "Bramblethorn"


def test_explorer_bundle_security_and_validation(
    client: TestClient,
    game_data: Any,
    isolated_settings: Settings,
) -> None:
    char_dir = isolated_settings.characters_dir
    portraits_dir = char_dir / "portraits"
    before_chars = set(char_dir.glob("*.json"))
    before_portraits = set(portraits_dir.glob("*.png"))

    sheet = _make_plant_explorer(game_data, with_campaign=False)
    valid_bundle = {
        "format": EXPLORER_BUNDLE_FORMAT,
        "schema_version": BUNDLE_SCHEMA_VERSION,
        "character": sheet.model_dump(mode="json"),
        "portrait_data_uri": None,
    }

    # 1. Wrong format
    bad_fmt = copy.deepcopy(valid_bundle)
    bad_fmt["format"] = "wrong-format"
    assert client.post("/api/bundles/explorer/import", json={"bundle": bad_fmt}).status_code == 400

    # 2. Unsupported schema version
    bad_ver = copy.deepcopy(valid_bundle)
    bad_ver["schema_version"] = 99
    assert client.post("/api/bundles/explorer/import", json={"bundle": bad_ver}).status_code == 400

    # 3. Invalid Pydantic attribute score
    bad_attrs = copy.deepcopy(valid_bundle)
    bad_attrs["character"]["attributes"]["physical_strength"] = 999
    assert client.post("/api/bundles/explorer/import", json={"bundle": bad_attrs}).status_code == 400

    # 4. Corrupt base64 portrait
    bad_b64 = copy.deepcopy(valid_bundle)
    bad_b64["portrait_data_uri"] = "data:image/png;base64,!!!NOT_BASE64!!!"
    assert client.post("/api/bundles/explorer/import", json={"bundle": bad_b64}).status_code == 400

    # 5. Valid base64 but not an image
    not_img = copy.deepcopy(valid_bundle)
    not_img["portrait_data_uri"] = "data:image/png;base64," + base64.b64encode(b"plain text").decode("ascii")
    assert client.post("/api/bundles/explorer/import", json={"bundle": not_img}).status_code == 400

    # 6. Oversized (> 8 MB) portrait
    huge_payload = base64.b64encode(b"\x00" * (8 * 1024 * 1024 + 16)).decode("ascii")
    oversized = copy.deepcopy(valid_bundle)
    oversized["portrait_data_uri"] = f"data:image/png;base64,{huge_payload}"
    assert client.post("/api/bundles/explorer/import", json={"bundle": oversized}).status_code == 400

    # Zero partial files written
    assert set(char_dir.glob("*.json")) == before_chars
    assert set(portraits_dir.glob("*.png")) == before_portraits

    # 7. Path traversal ID in imported character is ignored and replaced with a fresh safe ID
    traversal_bundle = copy.deepcopy(valid_bundle)
    traversal_bundle["character"]["id"] = "../../evil"
    traversal_bundle["character"]["portrait_url"] = "/assets/portraits/other.png"
    safe_imp = client.post("/api/bundles/explorer/import", json={"bundle": traversal_bundle})
    assert safe_imp.status_code == 201, safe_imp.text
    safe_char = safe_imp.json()["character"]
    assert ".." not in safe_char["id"]
    assert safe_char["portrait_url"] is None
    assert (char_dir / f"{safe_char['id']}.json").is_file()

    # 8. Invalid/missing char_id on export & chronicle returns 404
    assert client.get("/api/bundles/explorer/nonexistent-explorer").status_code == 404
    assert client.get("/api/bundles/chronicle/nonexistent-explorer").status_code == 404


def test_colony_bundle_export_merge_replace_and_validation(
    client: TestClient,
    isolated_settings: Settings,
) -> None:
    shared_path = isolated_settings.characters_dir / "_colony" / "shared_haven.json"
    store = SharedHavenStore(shared_path)
    store.save(
        {
            "schema_version": 1,
            "locker_revision": 3,
            "domars": 150,
            "items": [
                {
                    "locker_item_uid": "lck-existing1",
                    "name": "Trail Rations",
                    "quantity": 4,
                    "notes": "Old stock.",
                }
            ],
            "distress_beacons": [
                {
                    "beacon_id": "sos-alpha",
                    "fallen_char_id": "fallen-1",
                    "fallen_char_name": "Patch",
                    "sector_name": "Bramble Verge",
                    "status": "active",
                }
            ],
            "recent_transfers": [],
        }
    )

    exp_resp = client.get("/api/bundles/colony")
    assert exp_resp.status_code == 200, exp_resp.text
    exported = exp_resp.json()
    assert exported["format"] == COLONY_BUNDLE_FORMAT
    assert exported["schema_version"] == BUNDLE_SCHEMA_VERSION
    assert exported["shared_haven"]["domars"] == 150

    incoming_bundle = {
        "format": COLONY_BUNDLE_FORMAT,
        "schema_version": BUNDLE_SCHEMA_VERSION,
        "shared_haven": {
            "locker_revision": 10,
            "domars": 225,
            "items": [
                {
                    "locker_item_uid": "lck-existing1",  # collides intentionally -> must be regenerated
                    "name": "Solar Energy Cell",
                    "quantity": 2,
                    "notes": "Reusable.",
                }
            ],
        },
    }

    # Merge mode preserves existing items & active beacons, adds Domars, assigns fresh UID
    merge_resp = client.post(
        "/api/bundles/colony/import",
        json={"bundle": incoming_bundle, "merge_mode": "merge"},
    )
    assert merge_resp.status_code == 200, merge_resp.text
    merged = merge_resp.json()["shared_haven"]
    assert merged["domars"] == 375
    assert merged["locker_revision"] == 4
    assert len(merged["items"]) == 2
    uids = {it["locker_item_uid"] for it in merged["items"]}
    assert len(uids) == 2
    assert len(merged["active_beacons"]) == 1
    assert merged["active_beacons"][0]["beacon_id"] == "sos-alpha"

    # Replace mode swaps items & Domars, clamps currency bounds, bumps locker_revision above previous
    replace_bundle = {
        "format": COLONY_BUNDLE_FORMAT,
        "schema_version": BUNDLE_SCHEMA_VERSION,
        "shared_haven": {
            "locker_revision": 1,
            "domars": MAX_CURRENCY_VALUE + 5000,
            "items": [
                {"name": "Cur-In Dose", "quantity": 1},
            ],
        },
    }
    rep_resp = client.post(
        "/api/bundles/colony/import",
        json={"bundle": replace_bundle, "merge_mode": "replace"},
    )
    assert rep_resp.status_code == 200, rep_resp.text
    replaced = rep_resp.json()["shared_haven"]
    assert replaced["domars"] == MAX_CURRENCY_VALUE
    assert replaced["locker_revision"] > merged["locker_revision"]
    assert len(replaced["items"]) == 1
    assert replaced["items"][0]["name"] == "Cur-In Dose"
    assert len(replaced["active_beacons"]) == 1

    # Slot cap enforcement in merge mode
    many_items = [{"name": f"Salvage Part {i}", "quantity": 1} for i in range(MAX_LOCKER_SLOTS + 5)]
    cap_state = import_colony_bundle(
        store,
        {
            "format": COLONY_BUNDLE_FORMAT,
            "schema_version": BUNDLE_SCHEMA_VERSION,
            "shared_haven": {"domars": 5, "items": many_items},
        },
        merge_mode="merge",
    )
    assert len(cap_state["items"]) == MAX_LOCKER_SLOTS

    # Invalid colony bundles rejected with HTTP 400
    assert (
        client.post(
            "/api/bundles/colony/import",
            json={"bundle": {"format": "bad-format", "shared_haven": {}}},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/bundles/colony/import",
            json={
                "bundle": {
                    "format": COLONY_BUNDLE_FORMAT,
                    "shared_haven": {"domars": -50, "items": []},
                }
            },
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/bundles/colony/import",
            json={
                "bundle": {
                    "format": COLONY_BUNDLE_FORMAT,
                    "shared_haven": {"domars": 10, "items": "not-a-list"},
                }
            },
        ).status_code
        == 400
    )
    assert export_colony_bundle(store)["format"] == COLONY_BUNDLE_FORMAT


def test_chronicle_zine_active_and_campaign_free(
    client: TestClient,
    game_data: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr(ai_bridge, "load_dotenv", lambda *args, **kwargs: False)

    # 1. Active + completed campaign explorer
    hero = _make_plant_explorer(game_data, with_campaign=True, with_epilogue=True)
    create_hero = client.post("/api/characters", json={"character": hero.model_dump(mode="json")})
    assert create_hero.status_code == 201
    hero_id = create_hero.json()["id"]

    resp = client.get(f"/api/bundles/chronicle/{hero_id}")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["byok_configured"] is False
    assert "Bramblethorn" in body["recap_prompt"]
    assert "The Green Tide Test Run" in body["recap_prompt"]

    chron = body["chronicle"]
    assert chron["explorer"]["name"] == "Bramblethorn"
    assert chron["explorer"]["victor_titles"] == ["Warden of the 2322 Seal"]
    assert chron["campaign"]["has_active_campaign"] is True
    assert chron["campaign"]["preset_code"] == "GW-01"
    assert chron["campaign"]["seed_code"] == "OAK-1978"
    assert chron["campaign"]["epilogue"]["headline"] == "The Apocalypse Core Sleeps Forever"
    assert chron["stats"]["sieges_won"] == 2
    assert chron["stats"]["completed_sectors_count"] == 2
    assert chron["stats"]["unlocked_lore_count"] == 3
    assert chron["stats"]["total_lore_count"] > 3

    # Factions sorted by abs standing descending, each carrying emblem_url
    factions = chron["factions"]
    assert len(factions) == 3
    assert [abs(f["reputation"]) for f in factions] == [35, 28, 12]
    assert all(f["emblem_url"] for f in factions)

    # Sectors include cleared vault boon and remembered landmarks
    assert chron["sectors"][0]["sector_id"] == "sector-7-shattered-spire"
    assert chron["sectors"][0]["vault_cleared"] is True
    assert chron["sectors"][0]["boon_name"] == "Orbital Relay Telemetry"
    assert "Cracked Dish Plaza" in chron["sectors"][0]["remembered_landmarks"]

    # Nemeses populated with scars, bounty, status, portraits
    assert len(chron["nemeses"]) >= 2
    assert chron["nemeses"][0]["scars"] == ["Plasma-Charred Pauldron"]
    assert chron["nemeses"][1]["status"] == "defeated"

    # Companion robot and Motor Pool
    assert chron["companion_robot"]["name"] == "Sprout-7"
    assert chron["motor_pool"]["active_vehicle"]["name"] == "Bubble Car"
    assert len(chron["motor_pool"]["vehicles"]) == 1

    # Journal highlights capped at 25, prioritizes key event types, chronological order
    highlights = chron["journal_highlights"]
    assert len(highlights) == 25
    highlight_events = {h["event_type"] for h in highlights}
    assert {"campaign_start", "haven_siege", "vault_objective", "nemesis", "rescue", "lore"}.issubset(
        highlight_events
    )
    days = [int(h["day"]) for h in highlights]
    assert days == sorted(days)

    # Offline recap (3 paragraphs) & Markdown export
    assert len(chron["offline_recap"].split("\n\n")) == 3
    assert "Bubble Car" in chron["offline_recap"]
    assert "Sprout-7" in chron["offline_recap"]
    assert "## Expedition & Campaign Stats" in chron["markdown_export"]
    assert "## Epilogue: The Apocalypse Core Sleeps Forever" in chron["markdown_export"]

    # 2. Campaign-free explorer
    drifter = _make_plant_explorer(game_data, name="LoneMoss", with_campaign=False)
    create_drifter = client.post("/api/characters", json={"character": drifter.model_dump(mode="json")})
    assert create_drifter.status_code == 201
    drifter_id = create_drifter.json()["id"]

    d_resp = client.get(f"/api/bundles/chronicle/{drifter_id}")
    assert d_resp.status_code == 200
    d_chron = d_resp.json()["chronicle"]
    assert d_chron["campaign"]["has_active_campaign"] is False
    assert d_chron["factions"] == []
    assert d_chron["sectors"] == []
    assert d_chron["nemeses"] == []
    assert d_chron["campaign"]["epilogue"] is None
    assert "LoneMoss" in d_chron["offline_recap"]
    assert "# LoneMoss" in d_chron["markdown_export"]
    assert "LoneMoss" in d_resp.json()["recap_prompt"]

    # Direct engine call returns identical shape
    direct = build_chronicle_zine_payload(game_data, drifter)
    assert direct["explorer"]["name"] == "LoneMoss"


def test_offline_ai_safety_endpoints(
    client: TestClient,
    game_data: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr(ai_bridge, "load_dotenv", lambda *args, **kwargs: False)

    status_resp = client.get("/api/bundles/ai-status")
    assert status_resp.status_code == 200
    assert status_resp.json() == {"byok_configured": False}

    hero = _make_plant_explorer(game_data, with_campaign=True)
    create_resp = client.post("/api/characters", json={"character": hero.model_dump(mode="json")})
    assert create_resp.status_code == 201
    hero_id = create_resp.json()["id"]

    ai_resp = client.post(f"/api/bundles/chronicle/{hero_id}/ai-recap")
    assert ai_resp.status_code == 503
    ai_body = ai_resp.json()
    assert ai_body["mode"] == "copy_prompt"
    assert isinstance(ai_body["prompt"], str)
    assert "Bramblethorn" in ai_body["prompt"]
    assert ai_bridge.is_byok_configured("dummy-key") is True
    assert ai_bridge.is_byok_configured("") is False


def test_direct_explorer_bundle_helpers_no_portrait(
    isolated_settings: Settings,
    game_data: Any,
) -> None:
    from app.engine.character_store import CharacterStore

    store = CharacterStore(
        characters_dir=isolated_settings.characters_dir,
        legacy_characters_dir=isolated_settings.legacy_characters_dir,
        game_data=game_data,
        images_dir=isolated_settings.images_dir,
    )
    saved = store.save_character(_make_plant_explorer(game_data, name="NoPortrait", with_campaign=False))
    bundle = export_explorer_bundle(store, saved.id or "")
    assert bundle["portrait_data_uri"] is None
    assert bundle["summary"]["has_portrait"] is False

    clone = import_explorer_bundle(store, bundle)
    assert clone.id != saved.id
    assert clone.name == "NoPortrait"
    assert clone.portrait_url is None
