"""Phase 15 tests: Living World 2471 AD, Lore Codex, Faction Standing, Signature Choices,
Weird Wasteland Vignettes, Haven Outpost Hub, Campfire Moments, and Scene Assets.
"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.engine.characters import (
    Attributes,
    CharacterSheet,
    CharacterType,
    DerivedModifiers,
    EquippedWeapon,
    InventoryItem,
    MutationCategory,
    MutationEntry,
    compute_derived_modifiers,
)
from app.engine.data_store import load_game_data
from app.engine.expedition import generate_expedition_map
from app.engine.solo_campaign import (
    ALLIANCE_EMBLEM_URLS,
    EPILOGUE_SCENE_IMAGES,
    INITIAL_FACTION_CLOCK_SPECS,
    get_faction_clocks_view,
    get_haven_facility_catalog,
    resolve_alliance_emblem_url,
    start_solo_campaign,
    upgrade_haven_facility,
)
from app.engine.vault_delve import _ROOM_BLUEPRINTS, APOCALYPSE_CORE_FINALE_ARCHETYPE
from app.engine.workshop import roll_companion_robot
from app.engine.world_lore import (
    CAMPFIRE_SCENE_IMAGE,
    HAVEN_TIER_SCENE_IMAGES,
    HOMECOMING_EVAC_SCENE_IMAGE,
    HOMECOMING_VICTORY_SCENE_IMAGE,
    LORE_CODEX,
    SCENE_IMAGE_BY_POI,
    SCENE_IMAGE_BY_TERRAIN,
    SECTOR_ATLAS,
    WASTELAND_VIGNETTES,
    WORLD_ATLAS_HERO_IMAGE,
    appraise_curiosity_item,
    evaluate_alliance_standing,
    get_signature_field_choices,
    parse_salvage_domar_pouch,
    resolve_haven_scene_image,
    resolve_scene_image,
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
    name: str = "Zora Vanguard",
    char_type: CharacterType = CharacterType.HUMANOID,
    species: str | None = None,
    domars: int = 160,
    physical_mutations: list[MutationEntry] | None = None,
    mental_mutations: list[MutationEntry] | None = None,
    equipped_weapons: list[EquippedWeapon] | None = None,
    inventory: list[InventoryItem] | None = None,
    companions: list[dict[str, Any]] | None = None,
) -> CharacterSheet:
    attrs = Attributes(
        mental_strength=14,
        intelligence=15,
        dexterity=14,
        charisma=15,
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
        max_hp=44,
        current_hp=38,
        armor_class=5,
        domars=domars,
        physical_mutations=physical_mutations or [],
        mental_mutations=mental_mutations or [],
        equipped_weapons=equipped_weapons or [],
        inventory=inventory or [],
        companions=companions or [],
        backstory="Raised beside the shattered monorail towers of Sector 7.",
    )


def _save_hero(client: TestClient, sheet: CharacterSheet) -> dict[str, Any]:
    resp = client.post("/api/characters", json={"character": sheet.model_dump(mode="json")})
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_all_13_custom_scene_artworks_exist_and_serve(client: TestClient) -> None:
    scene_urls = {
        *SCENE_IMAGE_BY_TERRAIN.values(),
        *SCENE_IMAGE_BY_POI.values(),
        WORLD_ATLAS_HERO_IMAGE,
    }
    assert len(scene_urls) == 13
    for url in sorted(scene_urls):
        resp = client.get(url)
        assert resp.status_code == 200, f"Missing scene art: {url}"
        assert resp.headers["content-type"].startswith("image/")
        assert len(resp.content) > 10_000


def test_all_42_scene_artworks_are_1120x630_webp_and_serve(client: TestClient) -> None:
    scenes_dir = REPO_ROOT / "assets" / "images" / "scenes"
    webp_files = sorted(scenes_dir.glob("*.webp"))
    assert len(webp_files) == 42
    for path in webp_files:
        with Image.open(path) as img:
            assert img.format == "WEBP", f"{path.name} is {img.format}, expected WEBP"
            assert img.size == (1120, 630), f"{path.name} is {img.size}, expected (1120, 630)"
            assert img.mode == "RGB", f"{path.name} mode is {img.mode}, expected RGB"
        url = f"/assets/images/scenes/{path.name}"
        resp = client.get(url)
        assert resp.status_code == 200, f"Failed to serve {url}"
        assert resp.headers["content-type"].startswith("image/")


def test_pack4a_campfire_homecoming_and_vignette_scenes(client: TestClient) -> None:
    # 1. Campfire, Homecoming Victory, and Homecoming Evac constants serve HTTP 200
    assert CAMPFIRE_SCENE_IMAGE == "/assets/images/scenes/scene-wasteland-campfire.webp"
    assert HOMECOMING_VICTORY_SCENE_IMAGE == "/assets/images/scenes/scene-homecoming-victory.webp"
    assert HOMECOMING_EVAC_SCENE_IMAGE == "/assets/images/scenes/scene-homecoming-evac.webp"
    for url in (
        CAMPFIRE_SCENE_IMAGE,
        HOMECOMING_VICTORY_SCENE_IMAGE,
        HOMECOMING_EVAC_SCENE_IMAGE,
    ):
        resp = client.get(url)
        assert resp.status_code == 200, f"Missing Pack 4A scene art: {url}"

    # 1b. Standalone Cog portrait (512x512 RGB WebP) exists and serves HTTP 200
    cog_path = REPO_ROOT / "assets" / "images" / "npcs" / "cog.webp"
    assert cog_path.is_file(), "Missing Cog portrait assets/images/npcs/cog.webp"
    with Image.open(cog_path) as cog_img:
        assert cog_img.format == "WEBP"
        assert cog_img.size == (512, 512)
        assert cog_img.mode == "RGB"
    cog_resp = client.get("/assets/images/npcs/cog.webp")
    assert cog_resp.status_code == 200
    assert cog_resp.headers["content-type"].startswith("image/")

    # 2. resolve_scene_image camp fallback vs Haven settlement override
    assert resolve_scene_image("clear", event_type="camp") == CAMPFIRE_SCENE_IMAGE
    assert (
        resolve_scene_image("clear", poi="settlement", event_type="camp")
        == "/assets/images/scenes/poi-settlement.webp"
    )

    # 3. Cross-wired WASTELAND_VIGNETTES entries map to Pack 2 & Pack 4B sector scenes and serve HTTP 200
    expected_vignette_scenes = {
        "think_tank_kiosk": "/assets/images/scenes/sector-7-shattered-spire.webp",
        "ancient_arcade": "/assets/images/scenes/sector-7-shattered-spire.webp",
        "duralloy_convoy": "/assets/images/scenes/sector-rustbelt-deadlands.webp",
        "shuttle_wreck": "/assets/images/scenes/sector-starport-omega.webp",
        "singing_crystals": "/assets/images/scenes/sector-glass-crater-basin.webp",
        "radioactivist_procession": "/assets/images/scenes/sector-glass-crater-basin.webp",
        "ironbark_signal_tree": "/assets/images/scenes/sector-bramble-verge.webp",
        "spore_shrine": "/assets/images/scenes/sector-bramble-verge.webp",
        "submerged_subway_car": "/assets/images/scenes/sector-old-metro-floodplain.webp",
        "ancient_weather_tower": "/assets/images/scenes/sector-cinder-ridge.webp",
    }
    by_id = {v["id"]: v for v in WASTELAND_VIGNETTES}
    for vig_id, expected_url in expected_vignette_scenes.items():
        assert by_id[vig_id]["scene_image"] == expected_url
        assert resolve_scene_image("clear", vignette_id=vig_id) == expected_url
        resp = client.get(expected_url)
        assert resp.status_code == 200, f"Vignette {vig_id} scene missing: {expected_url}"

    # 4. Safe Haven camp uses Haven tier banner; wilderness camp uses campfire plate
    hero = _make_hero(name="Ember Scout")
    saved = _save_hero(client, hero)
    char_id = saved["id"]
    start = client.post("/api/expedition/start", json={"char_id": char_id, "seed": 414})
    assert start.status_code == 200
    haven_camp = client.post("/api/expedition/camp", json={"char_id": char_id, "seed": 11})
    assert haven_camp.status_code == 200, haven_camp.text
    assert haven_camp.json()["event"]["scene_image"] == "/assets/images/scenes/poi-settlement.webp"


def test_haven_tier_banners_facility_images_sectors_and_vault_scenes(client: TestClient) -> None:
    # 1. Prosperity tier banner helper clamps 0..3 and maps 4 distinct banners
    assert resolve_haven_scene_image(None) == HAVEN_TIER_SCENE_IMAGES[0]
    assert resolve_haven_scene_image(-2) == "/assets/images/scenes/poi-settlement.webp"
    assert resolve_haven_scene_image(0) == "/assets/images/scenes/poi-settlement.webp"
    assert resolve_haven_scene_image(1) == "/assets/images/scenes/haven-tier-1-outpost.webp"
    assert resolve_haven_scene_image(2) == "/assets/images/scenes/haven-tier-2-beacon.webp"
    assert resolve_haven_scene_image(3) == "/assets/images/scenes/haven-tier-3-bastion.webp"
    assert resolve_haven_scene_image(99) == "/assets/images/scenes/haven-tier-3-bastion.webp"
    assert len(set(HAVEN_TIER_SCENE_IMAGES.values())) == 4

    # 2. Outside a campaign, Haven serves Tier 0 settlement banner; upgrading evolves it
    hero = _make_hero(name="Vega Builder", domars=3000)
    saved = _save_hero(client, hero)
    char_id = saved["id"]

    haven_no_cmp = client.get(f"/api/expedition/{char_id}/haven")
    assert haven_no_cmp.status_code == 200
    assert haven_no_cmp.json()["scene_image"] == "/assets/images/scenes/poi-settlement.webp"

    # All 5 facility catalog entries include 5 distinct bespoke facility-*.webp URLs serving HTTP 200
    catalog = get_haven_facility_catalog(hero)
    assert len(catalog) == 5
    fac_urls = [entry["image_url"] for entry in catalog]
    assert len(set(fac_urls)) == 5
    for entry in catalog:
        img_url = entry["image_url"]
        assert img_url.startswith("/assets/images/scenes/facility-")
        assert img_url.endswith(".webp")
        resp = client.get(img_url)
        assert resp.status_code == 200, f"Facility {entry['id']} image missing: {img_url}"
    archive_entry = next(entry for entry in catalog if entry["id"] == "archive_hearth")
    assert archive_entry["image_url"] == "/assets/images/scenes/facility-archive-hearth.webp"

    sheet = CharacterSheet.model_validate(saved)
    _, started = start_solo_campaign(sheet, title="Banner Evolution Test")
    expected_by_tier = {
        0: "/assets/images/scenes/poi-settlement.webp",
        1: "/assets/images/scenes/haven-tier-1-outpost.webp",
        2: "/assets/images/scenes/haven-tier-2-beacon.webp",
        3: "/assets/images/scenes/haven-tier-3-bastion.webp",
    }
    upgrade_sequence = (
        ("watchtower", 0),
        ("solar_bench", 1),
        ("med_bay", 1),
        ("robot_bay", 1),
        ("archive_hearth", 2),
        ("watchtower", 2),
        ("solar_bench", 2),
        ("med_bay", 2),
        ("robot_bay", 3),
    )
    seen_tiers: set[int] = {0}
    cur = started
    for fac_id, expected_tier in upgrade_sequence:
        _, cur = upgrade_haven_facility(cur, fac_id)
        tier = int(cur.solo_campaign["haven_prosperity"]["tier"])
        assert tier == expected_tier
        seen_tiers.add(tier)
        put_resp = client.put(f"/api/characters/{char_id}", json=cur.model_dump(mode="json"))
        assert put_resp.status_code == 200, put_resp.text
        haven_resp = client.get(f"/api/expedition/{char_id}/haven")
        assert haven_resp.status_code == 200
        assert haven_resp.json()["scene_image"] == expected_by_tier[expected_tier]
    assert seen_tiers == {0, 1, 2, 3}

    # 3. All 8 SECTOR_ATLAS entries use unique non-generic bespoke scenes serving HTTP 200
    assert len(SECTOR_ATLAS) == 8
    sector_urls = [entry["scene_image"] for entry in SECTOR_ATLAS]
    assert len(set(sector_urls)) == 8
    for entry in SECTOR_ATLAS:
        sec_url = entry["scene_image"]
        assert not sec_url.startswith("/assets/images/scenes/terrain-"), (
            f"Sector {entry['id']} must not use generic terrain art: {sec_url}"
        )
        resp = client.get(sec_url)
        assert resp.status_code == 200, f"Sector {entry['id']} art missing: {sec_url}"
    by_id = {entry["id"]: entry for entry in SECTOR_ATLAS}
    assert by_id["sector-7-shattered-spire"]["scene_image"] == "/assets/images/scenes/sector-7-shattered-spire.webp"
    assert by_id["rustbelt-deadlands"]["scene_image"] == "/assets/images/scenes/sector-rustbelt-deadlands.webp"
    assert by_id["starport-omega-deadzone"]["scene_image"] == "/assets/images/scenes/sector-starport-omega.webp"
    assert by_id["glass-crater-basin"]["scene_image"] == "/assets/images/scenes/sector-glass-crater-basin.webp"
    assert by_id["bramble-verge"]["scene_image"] == "/assets/images/scenes/sector-bramble-verge.webp"
    assert by_id["old-metro-floodplain"]["scene_image"] == "/assets/images/scenes/sector-old-metro-floodplain.webp"
    assert by_id["cinder-ridge-sector"]["scene_image"] == "/assets/images/scenes/sector-cinder-ridge.webp"

    # 4. Vault Delve depowered, active, manned, and Finale rooms use subterranean/bespoke art
    # and every 4-room archetype has 4 unique chamber scenes (R3 uses vault-command-annex.webp)
    all_vault_rooms: list[tuple[str, dict[str, str]]] = []
    for state_name, rooms in _ROOM_BLUEPRINTS.items():
        assert len(rooms) == 4
        assert len({room["scene_image"] for room in rooms}) == 4, (
            f"Vault archetype {state_name} must have 4 unique room scene_image URLs"
        )
        r3_room = next(room for room in rooms if room["code"] == "R3")
        assert r3_room["scene_image"] == "/assets/images/scenes/vault-command-annex.webp"
        for room in rooms:
            all_vault_rooms.append((state_name, room))
    finale_rooms = list(APOCALYPSE_CORE_FINALE_ARCHETYPE["rooms"])
    for room in finale_rooms:
        all_vault_rooms.append(("finale", room))

    assert len(all_vault_rooms) == 16
    for state_name, room in all_vault_rooms:
        img_url = room["scene_image"]
        assert img_url != "/assets/images/scenes/terrain-ruins.webp", (
            f"Vault room {state_name}/{room['code']} must not reuse outdoor terrain-ruins.webp"
        )
        resp = client.get(img_url)
        assert resp.status_code == 200, f"Vault room {state_name}/{room['code']} art missing: {img_url}"

    # All 4 Starport Omega Finale rooms use 4 distinct bespoke finale-r1..r4-*.webp URLs
    expected_finale_urls = {
        "R1": "/assets/images/scenes/finale-r1-blast-apron.webp",
        "R2": "/assets/images/scenes/finale-r2-telemetry-hall.webp",
        "R3": "/assets/images/scenes/finale-r3-sentinel-gantry.webp",
        "R4": "/assets/images/scenes/finale-r4-apocalypse-core.webp",
    }
    assert len(finale_rooms) == 4
    assert len({room["scene_image"] for room in finale_rooms}) == 4
    for room in finale_rooms:
        assert room["scene_image"] == expected_finale_urls[room["code"]]

    # 5. All 3 Campaign Epilogue key-art plates use distinct bespoke epilogue-*.webp URLs serving HTTP 200
    expected_epilogue_urls = {
        "seal_core": "/assets/images/scenes/epilogue-seal-core.webp",
        "patron_handover": "/assets/images/scenes/epilogue-patron-handover.webp",
        "haven_broadcast": "/assets/images/scenes/epilogue-haven-broadcast.webp",
    }
    assert EPILOGUE_SCENE_IMAGES == expected_epilogue_urls
    assert len(set(EPILOGUE_SCENE_IMAGES.values())) == 3
    for choice_key, img_url in EPILOGUE_SCENE_IMAGES.items():
        resp = client.get(img_url)
        assert resp.status_code == 200, f"Epilogue {choice_key} art missing: {img_url}"


def test_map_living_landmarks_weather_highway_and_contracts(game_data) -> None:
    exp = generate_expedition_map(game_data, sector_name="Sector 7: The Shattered Spire", seed=9090)
    assert len(exp["hexes"]) == 37
    assert exp["weather"]["id"]
    assert exp["weather"]["label"]
    assert len(exp["duralloy_highway"]) >= 2
    assert len(exp["contracts"]) == 3
    for hex_entry in exp["hexes"]:
        assert hex_entry["landmark_name"]
        assert hex_entry["landmark_hook"]
        assert hex_entry["scene_image"].startswith("/assets/images/scenes/")


def test_salvage_domar_pouch_parser_and_curiosity_appraiser() -> None:
    rolled = parse_salvage_domar_pouch(
        "Leather pouch - containing 10-60 domars (10d6)",
        rng=random.Random(7),
    )
    assert rolled is not None
    assert 10 <= rolled <= 60
    assert parse_salvage_domar_pouch("Microwave oven - fair condition", rng=random.Random(7)) is None

    appraised = appraise_curiosity_item("Microwave oven - fair condition", "Ruin cache salvage (d100=24)")
    assert appraised is not None
    assert appraised["offer_domars"] >= 20
    assert "Rustjaw" in appraised["appraisal_quote"]
    assert appraise_curiosity_item("Unidentified Ancient Relic (Chart A, d100=90)", "Ruin cache") is None
    assert appraise_curiosity_item("Medi-Kit", "Field trauma kit") is None


def test_faction_standing_evaluates_1978_lore_accurately(game_data) -> None:
    alliances = {a["id"]: a for a in game_data.alliances["alliances"]}

    psh = _make_hero(name="Sneaky Steve", char_type=CharacterType.PSH)
    humanoid = _make_hero(name="Zora", char_type=CharacterType.HUMANOID)
    cat = _make_hero(name="Felix", char_type=CharacterType.MUTATED_ANIMAL, species="Cat")

    # Knights of Genetic Purity love PSH, hate Humanoids, hilariously overlook Mutated Animals
    assert evaluate_alliance_standing(alliances["knights-of-genetic-purity"], psh)["reaction_mod"] > 0
    assert evaluate_alliance_standing(alliances["knights-of-genetic-purity"], humanoid)["reaction_mod"] < 0
    assert evaluate_alliance_standing(alliances["knights-of-genetic-purity"], cat)["reaction_mod"] == 0

    # Iron Society despises PSH, welcomes mutants
    assert evaluate_alliance_standing(alliances["the-iron-society"], psh)["reaction_mod"] < 0
    assert evaluate_alliance_standing(alliances["the-iron-society"], humanoid)["reaction_mod"] > 0

    # Powered tech enrages Seekers; Companion Robot awes Followers of the Voice
    bot = roll_companion_robot(game_data, character=humanoid, tier="security", name="Sentinel-12", rng=random.Random(5))
    tech_hero = _make_hero(
        name="Tech Zora",
        equipped_weapons=[
            EquippedWeapon(
                id="laser-pistol",
                name="Laser Pistol",
                weapon_class=13,
                damage_dice="5d6",
                is_ranged=True,
                is_powered=True,
                shots_remaining=10,
                max_shots=10,
            )
        ],
        companions=[bot],
    )
    assert evaluate_alliance_standing(alliances["seekers"], tech_hero)["reaction_mod"] <= -5
    assert evaluate_alliance_standing(alliances["the-followers-of-the-voice"], tech_hero)["reaction_mod"] >= 3


def test_signature_mutation_choices_inject_and_resolve(client: TestClient) -> None:
    hero = _make_hero(
        name="Zora Prime",
        mental_mutations=[
            MutationEntry(
                number=38,
                name="Repulsion Field",
                category=MutationCategory.MENTAL,
                is_defect=False,
                description="Force barrier up to 15m.",
            )
        ],
    )
    sigs = get_signature_field_choices(hero, "vault_objective")
    assert len(sigs) == 1
    assert sigs[0]["id"] == "sig_force_barrier"
    assert "Repulsion Field" in sigs[0]["label"]

    saved = _save_hero(client, hero)
    char_id = saved["id"]
    start = client.post("/api/expedition/start", json={"char_id": char_id, "seed": 808})
    assert start.status_code == 200
    exp = start.json()["expedition"]
    vault = next(h for h in exp["hexes"] if h["poi"] == "vault_objective")

    # Place explorer on Vault with signature choice ready
    exp_vault = {
        **exp,
        "current_q": vault["q"],
        "current_r": vault["r"],
        "pending_event": {
            "id": "evt-sig-vault",
            "event_type": "vault_objective",
            "title": "Ancient Vault Spire",
            "resolved": False,
            "choices": [
                sigs[0],
                {"id": "breach_vault", "label": "Breach Ancient Vault", "style": "primary"},
            ],
        },
    }
    assert client.put(f"/api/characters/{char_id}", json={"expedition_state": exp_vault}).status_code == 200

    res = client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": char_id, "choice_id": "sig_force_barrier", "seed": 21},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["outcome"] == "vault_breached"
    assert body["xp_awarded"] >= 550
    assert body["domars_delta"] > 0
    assert body["expedition"]["objective_completed"] is True
    assert "slate-vault-echoes" in body["character"]["discovered_lore"]
    assert "Vault Breacher" in body["character"]["explorer_titles"]


def test_weird_vignette_resolution_and_world_codex_api(client: TestClient) -> None:
    hero = _make_hero(name="Dara Lorehunter")
    saved = _save_hero(client, hero)
    char_id = saved["id"]

    codex_before = client.get(f"/api/world/codex?char_id={char_id}")
    assert codex_before.status_code == 200
    codex_data = codex_before.json()
    assert codex_data["year"] == 2471
    assert len(codex_data["eras"]) == 5
    assert len(codex_data["alliances"]) == 13
    assert codex_data["total_lore_count"] == len(LORE_CODEX) == 24
    assert codex_data["unlocked_count"] == 3

    start = client.post("/api/expedition/start", json={"char_id": char_id, "seed": 313})
    assert start.status_code == 200
    exp = start.json()["expedition"]

    # Inject a Mech-Land vignette and resolve primary choice
    exp_vig = {
        **exp,
        "pending_event": {
            "id": "evt-mech-test",
            "event_type": "vignette",
            "vignette_id": "mech_land_farm",
            "title": "Automated Mech-Land Farm #19",
            "lore_id": "slate-mech-land-directive",
            "resolved": False,
            "choices": [
                {"id": "vig_primary", "label": "Reprogram Dispenser Terminal", "style": "primary"},
                {"id": "vig_safe", "label": "Wave Peacefully", "style": "secondary"},
            ],
        },
    }
    assert client.put(f"/api/characters/{char_id}", json={"expedition_state": exp_vig}).status_code == 200

    vig_resp = client.post(
        "/api/expedition/resolve-choice",
        json={"char_id": char_id, "choice_id": "vig_primary", "seed": 42},
    )
    assert vig_resp.status_code == 200, vig_resp.text
    vig_data = vig_resp.json()
    assert vig_data["outcome"] in ("vignette_success", "vignette_twist")
    assert "slate-mech-land-directive" in vig_data["character"]["discovered_lore"]

    codex_after = client.get(f"/api/world/codex?char_id={char_id}").json()
    assert codex_after["unlocked_count"] == 4


def test_haven_outpost_hub_full_loop_and_campfire_compass(client: TestClient, game_data) -> None:
    bot = roll_companion_robot(game_data, tier="security", name="Sentinel-12", rng=random.Random(9))
    bot["current_hp"] = max(1, int(bot["max_hp"]) - 6)
    hero = _make_hero(
        name="Mara Trader",
        domars=200,
        inventory=[
            InventoryItem(name="Microwave oven - fair condition", quantity=1, notes="Ruin cache salvage (d100=24)."),
        ],
        companions=[bot],
    )
    saved = _save_hero(client, hero)
    char_id = saved["id"]

    start = client.post("/api/expedition/start", json={"char_id": char_id, "seed": 707})
    assert start.status_code == 200

    haven_get = client.get(f"/api/expedition/{char_id}/haven")
    assert haven_get.status_code == 200
    hdata = haven_get.json()
    assert hdata["at_haven"] is True
    assert len(hdata["npcs"]) == 4
    assert len(hdata["curiosities"]) == 1
    assert hdata["companion_repair"]["needs_repair"] is True

    # 1. Talk to Shaman Orla -> unlocks a Lore Slate!
    talk = client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "talk_npc", "npc_id": "shaman-orla", "seed": 1},
    )
    assert talk.status_code == 200, talk.text
    assert talk.json()["unlocked_lore"] is not None

    # 2. Buy a Sector Rumor -> reveals an unvisited POI hex with rumor beacon!
    rumor = client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "hear_rumor", "seed": 2},
    )
    assert rumor.status_code == 200, rumor.text
    assert rumor.json()["domars_delta"] == -15
    revealed = rumor.json()["revealed_hex"]
    assert revealed is not None
    assert revealed["scouted"] is True
    assert revealed["rumored"] is True

    # 3. Sell Microwave Oven to Old Rustjaw -> Domars + curiosity lore slate!
    sell = client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "sell_curiosity", "inventory_index": 0, "seed": 3},
    )
    assert sell.status_code == 200, sell.text
    assert sell.json()["domars_delta"] >= 20
    assert "slate-curiosity-value" in sell.json()["character"]["discovered_lore"]

    # 4. Buy Medi-Kit from Doc Vex & repair damaged Companion Robot
    buy = client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "buy_supply", "item_id": "medi-kit", "seed": 4},
    )
    assert buy.status_code == 200, buy.text
    assert any(i["name"] == "Medi-Kit" for i in buy.json()["character"]["inventory"])

    rep = client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "repair_companion", "seed": 5},
    )
    assert rep.status_code == 200, rep.text
    assert rep.json()["haven"]["companion_repair"]["needs_repair"] is False

    # 5. Star-chart compass & campfire reflection
    compass = client.post(
        "/api/expedition/campfire-moment",
        json={"char_id": char_id, "mode": "star_chart", "seed": 6},
    )
    assert compass.status_code == 200, compass.text
    assert compass.json()["compass"]["distance"] == 3
    assert compass.json()["scene_image"] == "/assets/images/scenes/scene-wasteland-campfire.webp"

    reflect = client.post(
        "/api/expedition/campfire-moment",
        json={"char_id": char_id, "mode": "reflect", "seed": 7},
    )
    assert reflect.status_code == 200, reflect.text
    assert reflect.json()["reflection"]
    assert reflect.json()["scene_image"] == "/assets/images/scenes/scene-wasteland-campfire.webp"
    assert reflect.json()["companion_banter"]["speaker"] == "Sentinel-12"

    # 6. Leave Haven Outpost -> Haven services must return 400 until returning to (0, 0)
    move = client.post(
        "/api/expedition/travel",
        json={"char_id": char_id, "target_q": 1, "target_r": 0, "seed": 8},
    )
    assert move.status_code == 200
    away_resp = client.post(
        "/api/expedition/haven-action",
        json={"char_id": char_id, "action": "buy_supply", "item_id": "trail-rations"},
    )
    assert away_resp.status_code == 400


def test_cryptic_alliance_medallions_are_256x256_webp_and_wired(client: TestClient) -> None:
    # 1. All 12 WebP medallions in assets/images/alliances/ are 256x256 RGB WebP and serve HTTP 200
    alliances_dir = REPO_ROOT / "assets" / "images" / "alliances"
    webp_files = sorted(alliances_dir.glob("*.webp"))
    assert len(webp_files) == 12
    assert len(ALLIANCE_EMBLEM_URLS) == 12
    assert resolve_alliance_emblem_url("the-created") is None

    for path in webp_files:
        with Image.open(path) as img:
            assert img.format == "WEBP", f"{path.name} is {img.format}, expected WEBP"
            assert img.size == (256, 256), f"{path.name} is {img.size}, expected (256, 256)"
            assert img.mode == "RGB", f"{path.name} mode is {img.mode}, expected RGB"
        url = f"/assets/images/alliances/{path.name}"
        assert url in ALLIANCE_EMBLEM_URLS.values()
        resp = client.get(url)
        assert resp.status_code == 200, f"Failed to serve {url}"
        assert resp.headers["content-type"].startswith("image/")

    # 2. All 6 Regional Faction Clocks carry valid HTTP 200 emblem_url and emblem glyphs
    assert len(INITIAL_FACTION_CLOCK_SPECS) == 6
    hero = _make_hero(name="Medallion Scout")
    _, campaign_hero = start_solo_campaign(hero)
    clocks = get_faction_clocks_view(campaign_hero)
    assert len(clocks) == 6
    for clk in clocks:
        assert clk["emblem"]
        assert clk["emblem_url"] == ALLIANCE_EMBLEM_URLS[clk["alliance_id"]]
        resp = client.get(clk["emblem_url"])
        assert resp.status_code == 200, f"Missing clock medallion: {clk['emblem_url']}"

    # 3. GET /api/world/codex returns HTTP 200 emblem_url on 12 alliances and None on the-created
    codex_resp = client.get("/api/world/codex")
    assert codex_resp.status_code == 200, codex_resp.text
    codex_alliances = codex_resp.json()["alliances"]
    assert len(codex_alliances) == 13
    for entry in codex_alliances:
        if entry["id"] == "the-created":
            assert entry["emblem_url"] is None
            assert entry["emblem"] == "⬡"
        else:
            assert entry["emblem_url"] == ALLIANCE_EMBLEM_URLS[entry["id"]]
            assert client.get(entry["emblem_url"]).status_code == 200

    # 4. GET /api/referee/reference returns valid emblem_url on 12 alliances and None on the-created
    ref_resp = client.get("/api/referee/reference")
    assert ref_resp.status_code == 200, ref_resp.text
    ref_alliances = ref_resp.json()["alliances"]
    assert len(ref_alliances) == 13
    for entry in ref_alliances:
        if entry["id"] == "the-created":
            assert entry["emblem_url"] is None
            assert entry["emblem"] == "⬡"
        else:
            assert entry["emblem_url"] == ALLIANCE_EMBLEM_URLS[entry["id"]]
            assert client.get(entry["emblem_url"]).status_code == 200
