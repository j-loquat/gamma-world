"""Phase 16 tests: Tabletop Referee Screen, Campaign Prep Engine, CampaignStore & API."""

from __future__ import annotations

import random
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.engine.campaign_store import (
    CampaignStore,
    SessionPrepPacket,
    safe_resolve_under,
    validate_packet_slug,
)
from app.engine.character_store import CharacterStore
from app.engine.characters import (
    AttributeRollMethod,
    CharacterSheet,
    CharacterType,
    GenerateCharacterRequest,
    InventoryItem,
    MutationSelectionMethod,
    generate_character,
)
from app.engine.data_store import GameData, load_game_data
from app.engine.referee_prep import (
    build_offline_artifact_read_aloud,
    export_prep_packet_markdown,
    generate_encounter_card,
    generate_tabletop_npc,
    generate_treasure_hoard,
    generate_wasteland_location,
    get_full_reference_matrices,
    resolve_group_hazard,
    roll_quick_mutations,
)
from app.server.app import create_app

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data"


class FixedRng(random.Random):
    """Deterministic RNG returning pre-scripted randint values."""

    def __init__(self, values: list[int]) -> None:
        super().__init__(0)
        self._values = list(values)
        self._idx = 0

    def randint(self, a: int, b: int) -> int:
        if self._idx < len(self._values):
            val = self._values[self._idx]
            self._idx += 1
            return max(a, min(b, val))
        return super().randint(a, b)


@pytest.fixture(scope="module")
def game_data() -> GameData:
    return load_game_data(DATA_DIR)


@pytest.fixture()
def isolated_client(tmp_path: Path) -> Iterator[TestClient]:
    """Provide an isolated FastAPI TestClient with temp CampaignStore & CharacterStore."""
    app = create_app()
    with TestClient(app) as client:
        app.state.campaign_store = CampaignStore(tmp_path / "campaigns")
        app.state.character_store = CharacterStore(
            characters_dir=tmp_path / "characters",
            legacy_characters_dir=None,
            game_data=app.state.game_data,
            images_dir=REPO_ROOT / "assets" / "images",
        )
        yield client


def _create_saved_pc(
    store: CharacterStore,
    data: GameData,
    name: str,
    *,
    xp: int = 0,
    constitution: int | None = None,
    with_serum: bool = False,
    seed: int = 1,
) -> CharacterSheet:
    generated = generate_character(
        GenerateCharacterRequest(
            name=name,
            character_type=CharacterType.PSH,
            attribute_method=AttributeRollMethod.STANDARD_3D6,
            mutation_method=MutationSelectionMethod.RANDOM_ROLL,
            seed=seed,
        ),
        data,
    )
    assert generated.character is not None
    sheet = generated.character
    updates: dict[str, object] = {"xp": xp}
    if constitution is not None:
        updates["attributes"] = sheet.attributes.model_copy(update={"constitution": constitution})
    if with_serum:
        updates["inventory"] = [
            *sheet.inventory,
            InventoryItem(name="Anti-Radiation Serum", quantity=1, notes="1 dose"),
        ]
    return store.save_character(sheet.model_copy(update=updates))


# ==================== 1. Pure Engine Tests (referee_prep.py) ====================


def test_get_full_reference_matrices_complete_grids(game_data: GameData) -> None:
    mats = get_full_reference_matrices(game_data)

    assert len(mats["weapon_classes"]) == 16
    assert len(mats["armor_classes"]) == 10
    assert len(mats["weapons_damage_table"]) == 18
    assert "weapons" in mats["fatigue_factors"]
    assert "armor" in mats["fatigue_factors"]

    # Matrix I: 16 weapon classes x 10 ACs, preserving 1978 WC 16 vs AC 4 = 18 quirk
    m1 = mats["physical_attack_matrix_1"]
    assert m1["col_headers"] == list(range(1, 11))
    assert len(m1["rows"]) == 16
    assert all(len(row["values"]) == 10 for row in m1["rows"])
    assert m1["by_weapon_class"]["16"]["4"] == 18

    # Matrix II: 7 HD brackets x 10 ACs
    m2 = mats["physical_attack_matrix_2"]
    assert len(m2["rows"]) == 7
    assert m2["brackets"] == ["1", "2-3", "4-5", "6-8", "9-10", "11-14", "15+"]
    assert all(len(row["values"]) == 10 for row in m2["rows"])

    # Mental Attack Matrix: MS 3..18 x MS 3..18
    mental = mats["mental_attack_matrix"]
    assert mental["scores"] == list(range(3, 19))
    assert len(mental["rows"]) == 16
    assert mental["by_attacker_ms"]["18"]["3"] == "A"
    assert mental["by_attacker_ms"]["3"]["18"] == "NE"

    # Poison & Radiation Matrices: Intensity 3..18 x CN 3..18
    poison = mats["poison_matrix"]
    assert len(poison["rows"]) == 16
    assert poison["by_intensity"]["10"]["11"] == "D"
    assert poison["by_intensity"]["3"]["18"] == "*"

    radiation = mats["radiation_matrix"]
    assert len(radiation["rows"]) == 16
    assert radiation["by_intensity"]["8"]["9"] == "M"
    assert radiation["by_intensity"]["18"]["18"] == "D"
    assert radiation["by_intensity"]["3"]["18"] == 0

    # Cross-type Charisma & 1978 Quick Reference
    charisma = mats["cross_type_charisma"]
    assert set(charisma["cross_type_modifiers"].keys()) == {"PSH", "Humanoid", "Mutated Animal"}
    assert len(charisma["charisma_table"]) == 16
    assert len(charisma["reaction_table_2d6"]) == 5

    qr = mats["quick_reference"]
    assert qr["movement"]["melee_turn_seconds"] == 10
    assert qr["watches_and_time"]["watches_per_day"] == 4
    assert len(qr["encumbrance"]["bands"]) == 4
    assert len(qr["morale"]["triggers"]) >= 3
    assert "stages" in qr["security_id_stages"]
    assert len(qr["artifact_condition_table"]) == 6


def test_generate_encounter_card_determinism_and_structure(game_data: GameData) -> None:
    card_a = generate_encounter_card(
        game_data,
        terrain="forest",
        party_size=4,
        include_salvage=True,
        rng=random.Random(101),
    )
    card_b = generate_encounter_card(
        game_data,
        terrain="forest",
        party_size=4,
        include_salvage=True,
        rng=random.Random(101),
    )
    assert card_a == card_b
    assert card_a["terrain"] == "forest"
    assert card_a["starting_distance"]["dice"] == "2d6 x 10m"
    assert 20 <= card_a["starting_distance"]["meters"] <= 120
    assert 1 <= card_a["surprise"]["party_roll"] <= 6
    assert 1 <= card_a["surprise"]["encounter_roll"] <= 6
    assert card_a["reaction"]["demeanor"]

    # Open terrain uses 4d6 x 10m; roll=1 is guaranteed creature on every terrain
    open_card = generate_encounter_card(
        game_data,
        terrain="clear",
        party_size=5,
        include_salvage=True,
        rng=FixedRng([1, 3]),
    )
    assert open_card["encounter_type"] == "creature"
    assert open_card["starting_distance"]["dice"] == "4d6 x 10m"
    assert len(open_card["combatants"]) == open_card["combat_summary"]["count"]
    for unit in open_card["combatants"]:
        assert unit["max_hp"] == sum(unit["rolls"])
        assert unit["current_hp"] == unit["max_hp"]
    assert open_card["combat_summary"]["image_url"].startswith("/assets/images/creatures/")
    assert open_card["salvage"] is not None
    assert open_card["salvage"]["domars"] >= 5

    # Salvage toggle off
    no_salvage = generate_encounter_card(
        game_data,
        terrain="clear",
        party_size=4,
        include_salvage=False,
        rng=FixedRng([1]),
    )
    assert no_salvage["salvage"] is None

    # Special encounter types: robot (clear 11), android (clear 17), tribesmen (clear 18),
    # alliance (clear 20), none (ruins 15)
    robot_card = generate_encounter_card(game_data, "clear", rng=FixedRng([11]))
    assert robot_card["encounter_type"] == "robot"
    assert len(robot_card["combatants"]) == 1
    assert robot_card["combat_summary"]["mental_strength"] == "Immune (Robotic)"

    android_card = generate_encounter_card(game_data, "clear", rng=FixedRng([17]))
    assert android_card["encounter_type"] == "android"
    assert "Androids" in android_card["reaction"]["referee_note"]

    tribes_card = generate_encounter_card(game_data, "clear", rng=FixedRng([18, 30]))
    assert tribes_card["encounter_type"] == "tribesmen"
    assert len(tribes_card["combatants"]) >= 1

    alliance_card = generate_encounter_card(game_data, "clear", rng=FixedRng([20]))
    assert alliance_card["encounter_type"] == "alliance"
    assert len(alliance_card["combatants"]) >= 2

    none_card = generate_encounter_card(game_data, "ruins", include_salvage=True, rng=FixedRng([15]))
    assert none_card["encounter_type"] == "none"
    assert none_card["combatants"] == []
    assert none_card["combat_summary"] is None
    assert none_card["salvage"] is None

    with pytest.raises(ValueError, match="Unknown terrain"):
        generate_encounter_card(game_data, terrain="lunar_crater")
    with pytest.raises(ValueError, match="party_size"):
        generate_encounter_card(game_data, terrain="ruins", party_size=0)


def test_resolve_group_hazard_radiation_and_poison(game_data: GameData) -> None:
    # Radiation Intensity 10:
    # - CN 8 -> D (FixedRng roll 50 > 20 => fatal death)
    # - CN 11 -> M (mutation triggered)
    # - CN 15 -> 6d6 damage
    # - CN 5 + anti_rad_serum=True -> neutralized (SERUM / immune)
    rad = resolve_group_hazard(
        game_data,
        hazard_type="radiation",
        intensity=10,
        targets=[
            {"name": "Fatal Target", "constitution": 8},
            {"name": "Mutating Target", "constitution": 11},
            {"name": "Damaged Target", "constitution": 15},
            {"name": "Serum Target", "constitution": 5, "anti_rad_serum": True},
        ],
        rng=FixedRng([50, 3, 4, 2, 5, 1, 6]),
    )
    assert rad["hazard_type"] == "radiation"
    assert rad["target_count"] == 4
    r0, r1, r2, r3 = rad["results"]

    assert r0["result_code"] == "D"
    assert r0["fatal"] is True
    assert r0["is_death"] is True

    assert r1["result_code"] == "M"
    assert r1["mutation_triggered"] is True
    assert r1["rolled_mutation"] is not None
    assert r1["fatal"] is False

    assert r2["result_code"] == "6"
    assert r2["outcome"] == "damage"
    assert r2["damage_dice"] == "6d6"
    assert r2["damage_total"] == sum(r2["damage_rolls"])
    assert r2["damage_total"] >= 6

    assert r3["anti_rad_serum"] is True
    assert r3["result_code"] == "SERUM"
    assert r3["outcome"] == "immune"
    assert r3["damage_total"] == 0
    assert r3["fatal"] is False

    summary = rad["summary"]
    assert summary["total_targets"] == 4
    assert summary["fatal_count"] == 1
    assert summary["mutation_count"] == 1
    assert summary["damaged_count"] == 1
    assert summary["unaffected_count"] == 1
    assert summary["total_damage"] == r2["damage_total"]
    assert "Radiation Intensity 10" in summary["headline"]

    # Poison Intensity 10: CN 11 (1978 quirk = D), CN 12 (2d6), CN 15 (*)
    poison = resolve_group_hazard(
        game_data,
        hazard_type="poison",
        intensity=10,
        targets=[
            {"name": "Quirk Victim", "constitution": 11},
            {"name": "Damaged Victim", "constitution": 12},
            {"name": "Resistant Victim", "constitution": 15},
        ],
        rng=FixedRng([4, 5]),
    )
    assert poison["results"][0]["result_code"] == "D"
    assert poison["results"][0]["fatal"] is True
    assert poison["results"][1]["result_code"] == "2"
    assert poison["results"][1]["damage_total"] == 9
    assert poison["results"][2]["result_code"] == "*"
    assert poison["results"][2]["outcome"] == "no_effect"
    assert poison["summary"]["fatal_count"] == 1
    assert poison["summary"]["damaged_count"] == 1
    assert poison["summary"]["unaffected_count"] == 1

    with pytest.raises(ValueError, match="hazard_type"):
        resolve_group_hazard(game_data, "acid", 10, [{"name": "A", "constitution": 10}])
    with pytest.raises(ValueError, match="intensity"):
        resolve_group_hazard(game_data, "poison", 2, [{"name": "A", "constitution": 10}])
    with pytest.raises(ValueError, match="targets"):
        resolve_group_hazard(game_data, "poison", 10, [])


@pytest.mark.parametrize("category", ["physical", "mental", "plant", "defect", "any"])
def test_roll_quick_mutations_all_categories_and_distinctness(
    game_data: GameData,
    category: str,
) -> None:
    rolled = roll_quick_mutations(game_data, category=category, count=5, rng=random.Random(99))
    assert len(rolled) == 5
    keys = [(m["category"], m["number"], m["name"]) for m in rolled]
    assert len(set(keys)) == 5
    for entry in rolled:
        assert entry["number"] is not None
        assert entry["name"]
        assert entry["description"]
        if category == "defect":
            assert entry["is_defect"] is True
        elif category != "any":
            assert entry["category"] == category

    # Deterministic repeat
    again = roll_quick_mutations(game_data, category=category, count=5, rng=random.Random(99))
    assert rolled == again


def test_roll_quick_mutations_validation(game_data: GameData) -> None:
    with pytest.raises(ValueError, match="count"):
        roll_quick_mutations(game_data, category="physical", count=0)
    with pytest.raises(ValueError, match="count"):
        roll_quick_mutations(game_data, category="physical", count=6)
    with pytest.raises(ValueError, match="Unknown mutation category"):
        roll_quick_mutations(game_data, category="cybernetic", count=1)


def test_generate_wasteland_location_all_eight_kinds_and_borg_roll(game_data: GameData) -> None:
    all_kinds = (
        "village",
        "tribe",
        "band",
        "river_city",
        "mech_land",
        "ancient_building",
        "fortification",
        "spaceport",
    )
    for kind in all_kinds:
        loc = generate_wasteland_location(
            game_data,
            kind=kind,
            terrain="ruins",
            rng=random.Random(17),
        )
        assert loc["kind"] == kind
        assert loc["name"]
        assert loc["terrain"] == "ruins"
        assert 1 <= loc["security_stage_id"] <= 5
        assert loc["controlling_alliance"]["name"]
        assert loc["controlling_alliance"]["attitude"]
        assert loc["leader"]["name"]
        assert loc["player_read_aloud"]
        assert len(loc["adventure_hooks"]) == 3
        assert loc["feature_cache"]["domars"] > 0

        if kind == "village":
            assert 50 <= loc["population"] <= 500
        elif kind == "band":
            assert 1 <= loc["population"] < 100
            assert loc["warrior_count"] >= 6
        elif kind == "river_city":
            assert 5000 <= loc["population"] <= 50000
        elif kind == "spaceport":
            assert loc["ambient_radiation_intensity"] >= 7

    # Fortification covers Depowered / Active / Manned and 25% 1-4 Defense/Attack Borg guard roll
    fort_states: set[str] = set()
    borg_present_counts: list[int] = []
    borg_absent_seen = False
    for seed in range(1, 80):
        fort = generate_wasteland_location(
            game_data,
            kind="fortification",
            terrain="ruins",
            rng=random.Random(seed),
        )
        fort_states.add(fort["operational_state"])
        borg = fort["borg_guard_check"]
        assert borg["applicable"] is True
        assert borg["chance_percent"] == 25
        if borg["present"]:
            assert 1 <= borg["count"] <= 4
            borg_present_counts.append(borg["count"])
        else:
            assert borg["count"] == 0
            borg_absent_seen = True

    assert fort_states == {"Depowered", "Active", "Manned"}
    assert len(borg_present_counts) >= 5
    assert borg_absent_seen is True

    # Random kind works cleanly
    rand_loc = generate_wasteland_location(game_data, kind="random", terrain="clear", rng=random.Random(5))
    assert rand_loc["kind"] in all_kinds

    with pytest.raises(ValueError, match="Unknown location kind"):
        generate_wasteland_location(game_data, kind="orbital_ring")
    with pytest.raises(ValueError, match="Unknown terrain"):
        generate_wasteland_location(game_data, kind="village", terrain="glacier")


def test_generate_treasure_hoard_all_tiers_and_zero_spoiler_guarantee(game_data: GameData) -> None:
    for tier in ("scavenger_pack", "ruin_locker", "military_armory", "vault_hoard"):
        for seed in range(1, 12):
            hoard = generate_treasure_hoard(game_data, tier=tier, rng=random.Random(seed))
            assert hoard["tier"] == tier
            assert hoard["domars"] > 0
            assert hoard["gold"] > 0
            assert hoard["gold_domar_equivalent"] == hoard["gold"] * 5
            assert hoard["total_currency_domars"] == hoard["domars"] + hoard["gold"] * 5
            assert len(hoard["salvage_curiosities"]) >= 1
            assert 0 <= len(hoard["artifacts"]) <= 3
            assert hoard["artifact_count"] == len(hoard["artifacts"])
            assert hoard["total_identification_xp"] == sum(
                a["identification_xp"] for a in hoard["artifacts"]
            )
            for art in hoard["artifacts"]:
                assert art["secret_name"]
                assert art["chart"] in {"A", "B", "C"}
                assert art["condition"]["condition"]
                assert art["player_read_aloud"]
                assert art["secret_name"].lower() not in art["player_read_aloud"].lower()

    # Sweep all 80 catalog artifacts to prove zero spoiler leaks in offline read-alouds
    assert isinstance(game_data.artifacts, dict)
    for item in game_data.artifacts["items"]:
        read_aloud = build_offline_artifact_read_aloud(
            item,
            {"condition": "Good"},
            rng=random.Random(13),
        )
        assert item["name"].lower() not in read_aloud.lower()

    with pytest.raises(ValueError, match="Unknown treasure hoard tier"):
        generate_treasure_hoard(game_data, tier="dragon_lair")


def test_generate_tabletop_npc_all_archetypes_and_alliance(game_data: GameData) -> None:
    psh = generate_tabletop_npc(
        game_data,
        archetype="psh",
        alliance_slug="knights-of-genetic-purity",
        rng=random.Random(21),
    )
    assert psh["archetype"] == "psh"
    assert psh["character_type"] == "Pure Strain Human"
    assert psh["mutations"] == []
    assert len(psh["psh_traits"]) >= 1
    assert psh["alliance"]["id"] == "knights-of-genetic-purity"
    assert psh["alliance"]["secret_sign"]
    assert 1 <= psh["armor_class"] <= 10
    assert psh["max_hp"] >= psh["attributes"]["constitution"]

    humanoid = generate_tabletop_npc(
        game_data,
        archetype="humanoid",
        alliance_slug="seekers",
        rng=random.Random(22),
    )
    assert humanoid["character_type"] == "Humanoid"
    assert 1 <= len(humanoid["mutations"]) <= 3
    assert humanoid["alliance"]["id"] == "seekers"

    animal = generate_tabletop_npc(
        game_data,
        archetype="mutated_animal",
        rng=random.Random(23),
    )
    assert animal["character_type"] == "Mutated Animal"
    assert animal["species"].startswith("Mutated ")
    assert 1 <= len(animal["mutations"]) <= 3
    assert animal["weapon"]["name"]
    assert animal["armor"]["name"]
    assert animal["motivation"]
    assert animal["rumor_hook"]

    random_npc = generate_tabletop_npc(game_data, archetype="random", rng=random.Random(24))
    assert random_npc["archetype"] in {"psh", "humanoid", "mutated_animal"}

    with pytest.raises(ValueError, match="Unknown NPC archetype"):
        generate_tabletop_npc(game_data, archetype="cyborg")
    with pytest.raises(ValueError, match="Unknown Cryptic Alliance"):
        generate_tabletop_npc(game_data, archetype="psh", alliance_slug="illuminati")


def test_export_prep_packet_markdown_separation_and_checkboxes(game_data: GameData) -> None:
    loc = generate_wasteland_location(game_data, kind="fortification", terrain="ruins", rng=random.Random(3))
    enc = generate_encounter_card(game_data, terrain="clear", party_size=4, include_salvage=True, rng=FixedRng([1, 2]))
    npc = generate_tabletop_npc(game_data, archetype="humanoid", rng=random.Random(7))
    hoard = generate_treasure_hoard(game_data, tier="vault_hoard", rng=random.Random(42))

    md = export_prep_packet_markdown(
        {
            "title": "Silo 9 Incursion",
            "campaign_name": "Red Sky 2471",
            "session_number": 5,
            "sector_notes": "Radiation storm moving east.",
            "locations": [loc],
            "encounters": [enc],
            "npcs": [npc],
            "hoards": [hoard],
            "handouts": [{"title": "Decoded Beacon", "body": "Clearance Stage IV mandatory."}],
            "referee_notes": "Secret tunnel beneath coolant pipe.",
        }
    )

    assert "# REFEREE EYES ONLY" in md
    assert "# PLAYER READ-ALOUD HANDOUTS" in md
    ref_section, player_section = md.split("# PLAYER READ-ALOUD HANDOUTS", 1)

    # Checkboxes for every individual combatant appear in Referee Eyes Only
    for combatant in enc["combatants"]:
        assert f"- [ ] **{combatant['label']}**" in ref_section

    # Referee notes stay out of Player Handouts
    assert "Secret tunnel beneath coolant pipe." in ref_section
    assert "Secret tunnel beneath coolant pipe." not in player_section

    # Location read-aloud and custom handout appear in Player section
    assert loc["player_read_aloud"] in player_section
    assert "Clearance Stage IV mandatory." in player_section

    # Every hoard artifact secret name is ONLY in Referee section, NEVER in Player section
    assert len(hoard["artifacts"]) >= 2
    for art in hoard["artifacts"]:
        assert art["secret_name"] in ref_section
        assert art["secret_name"] not in player_section
        assert art["player_read_aloud"] in player_section


# ==================== 2. CampaignStore Persistence & Security Tests ====================


def test_campaign_store_crud_lifecycle_and_atomic_write(tmp_path: Path) -> None:
    campaigns_dir = tmp_path / "campaigns"
    store = CampaignStore(campaigns_dir)

    # Lazy mkdir: directory should not exist until first save
    assert not campaigns_dir.exists()
    assert store.list_packets() == []

    created = store.save_packet(
        SessionPrepPacket(
            title="Vault of the Ancients",
            campaign_name="Frontier 2471",
            session_number=1,
            sector_notes="Hex 02.01 ruins.",
            locations=[{"name": "Silo 4"}],
            encounters=[{"name": "Ark Pack"}],
        )
    )
    assert campaigns_dir.is_dir()
    assert created.slug.startswith("vault-of-the-ancients-")
    assert created.created_at is not None
    assert created.updated_at is not None
    # No leftover atomic temp files
    assert list(campaigns_dir.glob("*.tmp")) == []

    summaries = store.list_packets()
    assert len(summaries) == 1
    assert summaries[0].slug == created.slug
    assert summaries[0].location_count == 1
    assert summaries[0].encounter_count == 1

    fetched = store.get_packet(created.slug)
    assert fetched is not None
    assert fetched.title == "Vault of the Ancients"
    assert fetched.sector_notes == "Hex 02.01 ruins."

    updated = store.save_packet(
        fetched.model_copy(
            update={"session_number": 2, "referee_notes": "Added trap door.", "created_at": None}
        )
    )
    assert updated.slug == created.slug
    assert updated.session_number == 2
    assert updated.created_at == created.created_at

    assert store.delete_packet(created.slug) is True
    assert store.delete_packet(created.slug) is False
    assert store.get_packet(created.slug) is None
    assert store.list_packets() == []


@pytest.mark.parametrize(
    "bad_slug",
    [
        "",
        "../evil",
        "..\\evil",
        "UPPERCASE",
        "has spaces",
        "-leading-dash",
        "foo/bar",
        "foo.json",
        "a" * 65,
    ],
)
def test_campaign_store_rejects_bad_slugs_and_path_traversal(
    tmp_path: Path,
    bad_slug: str,
) -> None:
    store = CampaignStore(tmp_path / "campaigns")
    with pytest.raises(ValueError):
        validate_packet_slug(bad_slug)
    with pytest.raises(ValueError):
        store.get_packet(bad_slug)
    with pytest.raises(ValueError):
        store.delete_packet(bad_slug)
    if bad_slug:
        with pytest.raises(ValueError):
            store.save_packet({"slug": bad_slug, "title": "Bad Slug Test"})

    with pytest.raises(ValueError):
        safe_resolve_under(tmp_path / "campaigns", "../escape.json")


# ==================== 3. FastAPI Endpoint Tests (/api/referee/*) ====================


def test_api_matrices_and_encounter_card(isolated_client: TestClient) -> None:
    mat_resp = isolated_client.get("/api/referee/matrices")
    assert mat_resp.status_code == 200
    body = mat_resp.json()
    assert len(body["physical_attack_matrix_1"]["rows"]) == 16
    assert len(body["physical_attack_matrix_2"]["rows"]) == 7
    assert len(body["mental_attack_matrix"]["rows"]) == 16
    assert len(body["poison_matrix"]["rows"]) == 16
    assert len(body["radiation_matrix"]["rows"]) == 16
    assert "quick_reference" in body

    card1 = isolated_client.post(
        "/api/referee/encounter-card",
        json={"terrain": "ruins", "party_size": 4, "include_salvage": True, "seed": 19},
    )
    card2 = isolated_client.post(
        "/api/referee/encounter-card",
        json={"terrain": "ruins", "party_size": 4, "include_salvage": True, "seed": 19},
    )
    assert card1.status_code == 200
    assert card1.json() == card2.json()

    bad_card = isolated_client.post("/api/referee/encounter-card", json={"terrain": "volcano"})
    assert bad_card.status_code == 400


def test_api_group_hazard_and_apply_to_sheets_persistence(isolated_client: TestClient) -> None:
    store: CharacterStore = isolated_client.app.state.character_store
    data: GameData = isolated_client.app.state.game_data

    # Radiation Intensity 10 vs CN 14 -> 7d6 damage (non-fatal if HP high, or damage taken > 0)
    pc_damaged = _create_saved_pc(store, data, "Vara", constitution=14, seed=10)
    pc_serum = _create_saved_pc(store, data, "Dax", constitution=8, with_serum=True, seed=11)
    start_hp_damaged = pc_damaged.current_hp
    start_hp_serum = pc_serum.current_hp

    # Tabletop-only call (apply_to_sheets=False)
    dry_resp = isolated_client.post(
        "/api/referee/group-hazard",
        json={
            "hazard_type": "poison",
            "intensity": 10,
            "targets": [{"name": "Paper PC", "constitution": 12}],
            "apply_to_sheets": False,
            "seed": 7,
        },
    )
    assert dry_resp.status_code == 200
    assert dry_resp.json()["applied_to_sheets"] is False
    assert dry_resp.json()["sheets_updated"] == []

    # Live sheet persistence call (apply_to_sheets=True, auto-filling CN/name from char_id)
    rad_resp = isolated_client.post(
        "/api/referee/group-hazard",
        json={
            "hazard_type": "radiation",
            "intensity": 10,
            "targets": [
                {"char_id": pc_damaged.id},
                {"char_id": pc_serum.id, "anti_rad_serum": True},
                {"name": "Hireling", "constitution": 15},
            ],
            "source": "Crater Spill",
            "apply_to_sheets": True,
            "seed": 33,
        },
    )
    assert rad_resp.status_code == 200
    rad_body = rad_resp.json()
    assert rad_body["applied_to_sheets"] is True
    assert len(rad_body["sheets_updated"]) == 2
    assert rad_body["results"][0]["name"] == "Vara"
    assert rad_body["results"][0]["applied_to_sheet"] is True
    assert rad_body["results"][1]["result_code"] == "SERUM"

    reloaded_damaged = store.get_character(pc_damaged.id)
    reloaded_serum = store.get_character(pc_serum.id)
    assert reloaded_damaged is not None
    assert reloaded_serum is not None
    expected_dmg = rad_body["results"][0]["damage_total"]
    assert expected_dmg > 0
    assert reloaded_damaged.current_hp == start_hp_damaged - expected_dmg
    assert reloaded_serum.current_hp == start_hp_serum
    # Anti-Radiation Serum was consumed from Dax's digital inventory
    assert not any(i.name == "Anti-Radiation Serum" for i in reloaded_serum.inventory)

    # Poison persistence with 2-round Antidote Window on lethal D (Intensity 10 vs CN 10)
    pc_poison = _create_saved_pc(store, data, "Orin", constitution=10, seed=12)
    poi_resp = isolated_client.post(
        "/api/referee/group-hazard",
        json={
            "hazard_type": "poison",
            "intensity": 10,
            "targets": [{"char_id": pc_poison.id}],
            "source": "Hoop Viper",
            "apply_to_sheets": True,
            "seed": 5,
        },
    )
    assert poi_resp.status_code == 200
    reloaded_poison = store.get_character(pc_poison.id)
    assert reloaded_poison is not None
    assert any(h.get("kind") == "poisoned" for h in reloaded_poison.active_hazards)

    # Missing constitution and no valid char_id -> 400
    bad_resp = isolated_client.post(
        "/api/referee/group-hazard",
        json={"hazard_type": "poison", "intensity": 8, "targets": [{"name": "No CN"}]},
    )
    assert bad_resp.status_code == 400


def test_api_quick_mutation_and_batch_xp_milestone_unlock(isolated_client: TestClient) -> None:
    mut_resp = isolated_client.post(
        "/api/referee/quick-mutation",
        json={"category": "defect", "count": 3, "seed": 42},
    )
    assert mut_resp.status_code == 200
    mut_body = mut_resp.json()
    assert mut_body["count"] == 3
    assert all(m["is_defect"] is True for m in mut_body["mutations"])

    bad_mut = isolated_client.post(
        "/api/referee/quick-mutation",
        json={"category": "invalid_cat", "count": 1},
    )
    assert bad_mut.status_code == 400

    store: CharacterStore = isolated_client.app.state.character_store
    data: GameData = isolated_client.app.state.game_data
    pc1 = _create_saved_pc(store, data, "Kael", xp=2600, seed=1)
    pc2 = _create_saved_pc(store, data, "Lira", xp=500, seed=2)

    xp_resp = isolated_client.post(
        "/api/referee/batch-xp",
        json={
            "char_ids": [pc1.id, pc2.id, pc1.id, "missing-explorer"],
            "amount": 600,
            "reason": "Cleared Military Bunker",
        },
    )
    assert xp_resp.status_code == 200
    xp_body = xp_resp.json()
    assert xp_body["awarded_count"] == 2
    assert xp_body["missing_char_ids"] == ["missing-explorer"]
    assert xp_body["results"][0]["new_xp"] == 3200
    assert xp_body["results"][0]["newly_unlocked_milestones"] == [3000]
    assert xp_body["results"][1]["new_xp"] == 1100
    assert xp_body["results"][1]["newly_unlocked_milestones"] == []

    # Verify persistence on disk
    assert store.get_character(pc1.id).xp == 3200  # type: ignore[union-attr]
    assert store.get_character(pc2.id).xp == 1100  # type: ignore[union-attr]

    # All missing IDs -> 404
    not_found_xp = isolated_client.post(
        "/api/referee/batch-xp",
        json={"char_ids": ["nobody-here"], "amount": 100},
    )
    assert not_found_xp.status_code == 404


def test_api_prep_generators_location_hoard_npc(isolated_client: TestClient) -> None:
    loc_resp = isolated_client.post(
        "/api/referee/prep/location",
        json={"kind": "fortification", "terrain": "ruins", "seed": 8},
    )
    assert loc_resp.status_code == 200
    assert loc_resp.json()["kind"] == "fortification"
    assert loc_resp.json()["borg_guard_check"]["applicable"] is True

    assert (
        isolated_client.post("/api/referee/prep/location", json={"kind": "moon_base"}).status_code
        == 400
    )

    hoard_resp = isolated_client.post(
        "/api/referee/prep/hoard",
        json={"tier": "vault_hoard", "seed": 8},
    )
    assert hoard_resp.status_code == 200
    hoard_body = hoard_resp.json()
    assert hoard_body["tier"] == "vault_hoard"
    assert hoard_body["artifact_count"] >= 2

    assert (
        isolated_client.post("/api/referee/prep/hoard", json={"tier": "impossible"}).status_code
        == 400
    )

    npc_resp = isolated_client.post(
        "/api/referee/prep/npc",
        json={"archetype": "humanoid", "alliance_slug": "brotherhood-of-thought", "seed": 8},
    )
    assert npc_resp.status_code == 200
    npc_body = npc_resp.json()
    assert npc_body["character_type"] == "Humanoid"
    assert npc_body["alliance"]["id"] == "brotherhood-of-thought"

    assert (
        isolated_client.post("/api/referee/prep/npc", json={"archetype": "android_king"}).status_code
        == 400
    )


def test_api_packets_full_crud_export_and_security(isolated_client: TestClient) -> None:
    # campaigns/ must never be mounted as static files
    assert isolated_client.get("/campaigns/any.json").status_code == 404

    assert isolated_client.get("/api/referee/packets").json() == []

    loc = isolated_client.post(
        "/api/referee/prep/location", json={"kind": "spaceport", "terrain": "radioactive_zones", "seed": 11}
    ).json()
    enc = isolated_client.post(
        "/api/referee/encounter-card", json={"terrain": "clear", "party_size": 4, "seed": 1}
    ).json()
    npc = isolated_client.post(
        "/api/referee/prep/npc", json={"archetype": "mutated_animal", "seed": 11}
    ).json()
    hoard = isolated_client.post(
        "/api/referee/prep/hoard", json={"tier": "vault_hoard", "seed": 11}
    ).json()

    create_resp = isolated_client.post(
        "/api/referee/packets",
        json={
            "title": "Orbital Apron Expedition",
            "campaign_name": "Ashes of 2471",
            "session_number": 3,
            "sector_notes": "Heavy radiation across the tarmac.",
            "locations": [loc],
            "encounters": [enc],
            "npcs": [npc],
            "hoards": [hoard],
            "referee_notes": "Two borgs activate if alarm trips.",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    slug = created["slug"]

    # Bad slug on POST -> 400
    bad_create = isolated_client.post(
        "/api/referee/packets",
        json={"slug": "../evil", "title": "Bad"},
    )
    assert bad_create.status_code == 400

    # List & Get
    listed = isolated_client.get("/api/referee/packets").json()
    assert len(listed) == 1
    assert listed[0]["slug"] == slug
    assert listed[0]["location_count"] == 1
    assert listed[0]["hoard_count"] == 1

    fetched = isolated_client.get(f"/api/referee/packets/{slug}")
    assert fetched.status_code == 200
    assert fetched.json()["title"] == "Orbital Apron Expedition"

    # Partial PUT preserves title & created_at
    put_resp = isolated_client.put(
        f"/api/referee/packets/{slug}",
        json={"session_number": 4, "sector_notes": "Updated notes."},
    )
    assert put_resp.status_code == 200
    updated = put_resp.json()
    assert updated["title"] == "Orbital Apron Expedition"
    assert updated["session_number"] == 4
    assert updated["sector_notes"] == "Updated notes."
    assert updated["created_at"] == created["created_at"]

    # Export Markdown
    exp_resp = isolated_client.get(f"/api/referee/packets/{slug}/export")
    assert exp_resp.status_code == 200
    exp_body = exp_resp.json()
    assert exp_body["slug"] == slug
    assert exp_body["title"] == "Orbital Apron Expedition"
    md = exp_body["markdown"]
    assert "# REFEREE EYES ONLY" in md
    assert "# PLAYER READ-ALOUD HANDOUTS" in md
    ref_part, player_part = md.split("# PLAYER READ-ALOUD HANDOUTS", 1)
    for art in hoard["artifacts"]:
        assert art["secret_name"] in ref_part
        assert art["secret_name"] not in player_part

    # Security: path traversal & invalid slugs -> 404
    for bad_path in (
        "/api/referee/packets/..%2F.env",
        "/api/referee/packets/UPPERCASE",
        "/api/referee/packets/nonexistent-packet",
        "/api/referee/packets/nonexistent-packet/export",
    ):
        assert isolated_client.get(bad_path).status_code == 404
    assert isolated_client.put("/api/referee/packets/nonexistent-packet", json={"title": "X"}).status_code == 404

    # Delete
    del_resp = isolated_client.delete(f"/api/referee/packets/{slug}")
    assert del_resp.status_code == 200
    assert del_resp.json() == {"deleted": True, "slug": slug}
    assert isolated_client.get(f"/api/referee/packets/{slug}").status_code == 404
    assert isolated_client.delete(f"/api/referee/packets/{slug}").status_code == 404
