"""Phase 11 tests: Official 1978 Gamma World 1st Edition Experience System (pp. 41-42)."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.engine.artifacts import (
    get_trading_post_catalog,
    list_artifacts,
    resolve_identified_relic_on_character,
    trade_item_on_character,
)
from app.engine.character_store import CharacterStore
from app.engine.characters import (
    Attributes,
    CharacterSheet,
    CharacterType,
    EquippedWeapon,
    InventoryItem,
    compute_derived_modifiers,
)
from app.engine.combat import resolve_player_weapon_attack
from app.engine.combat_catalog import compute_character_combat_modifiers
from app.engine.data_store import GameData, load_game_data
from app.engine.experience import (
    ARTIFACT_IDENTIFICATION_XP,
    BASE_XP_MILESTONES,
    ROBOT_IDENTIFICATION_XP,
    award_experience,
    get_artifact_identification_xp,
    get_experience_status,
    get_milestones_earned,
    get_next_milestone,
    roll_experience_bonus,
)
from app.server.config import Settings
from app.server.mcp_server import create_mcp_server
from app.server.routers.artifacts import router as artifacts_router
from app.server.routers.characters import router as characters_router
from app.server.routers.combat import router as combat_router

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"


class _FixedRollRng(random.Random):
    """Deterministic RNG stub that always returns a preset sequence of integers."""

    def __init__(self, values: list[int]) -> None:
        super().__init__(0)
        self._values = list(values)
        self._idx = 0

    def randint(self, a: int, b: int) -> int:
        val = self._values[min(self._idx, len(self._values) - 1)]
        self._idx += 1
        return max(a, min(b, val))


@pytest.fixture(scope="module")
def game_data() -> GameData:
    return load_game_data(DATA_DIR)


def _make_character(
    game_data: GameData,
    *,
    char_id: str = "vex-wanderer",
    name: str = "Vex the Wanderer",
    char_type: CharacterType = CharacterType.HUMANOID,
    ms: int = 12,
    iq: int = 15,
    dx: int = 15,
    ch: int = 13,
    cn: int = 12,
    ps: int = 15,
    xp: int = 0,
    domars: int = 500,
    xp_milestones_claimed: list[int] | None = None,
    xp_to_hit_bonus: int = 0,
    xp_non_energy_dmg_per_die: int = 0,
    inventory: list[InventoryItem] | None = None,
) -> CharacterSheet:
    attrs = Attributes(
        mental_strength=ms,
        intelligence=iq,
        dexterity=dx,
        charisma=ch,
        constitution=cn,
        physical_strength=ps,
    )
    mods = compute_derived_modifiers(attrs, char_type, game_data.attributes)
    return CharacterSheet(
        id=char_id,
        name=name,
        character_type=char_type,
        attributes=attrs,
        modifiers=mods,
        max_hp=42,
        current_hp=42,
        armor_class=10,
        xp=xp,
        xp_milestones_claimed=list(xp_milestones_claimed or []),
        xp_to_hit_bonus=xp_to_hit_bonus,
        xp_non_energy_dmg_per_die=xp_non_energy_dmg_per_die,
        domars=domars,
        inventory=list(inventory or []),
    )


@pytest.fixture()
def xp_api_client(
    game_data: GameData,
    tmp_path: Path,
) -> tuple[TestClient, CharacterStore]:
    store = CharacterStore(
        characters_dir=tmp_path / "characters",
        legacy_characters_dir=None,
        game_data=game_data,
    )
    app = FastAPI()
    app.state.game_data = game_data
    app.state.character_store = store
    app.include_router(characters_router)
    app.include_router(artifacts_router)
    app.include_router(combat_router)
    return TestClient(app), store


# ---------------- 1. Canonical 1978 Page 42 Artifact & Robot XP ----------------


def test_all_80_catalog_artifacts_have_canonical_xp_entries(game_data: GameData) -> None:
    raw_items = (game_data.artifacts or {}).get("items", [])
    assert len(raw_items) == 80
    assert len(ARTIFACT_IDENTIFICATION_XP) == 80

    catalog_ids = {item["id"] for item in raw_items}
    assert catalog_ids == set(ARTIFACT_IDENTIFICATION_XP.keys())

    # Spot-check canonical 1978 p.42 values across every category
    assert get_artifact_identification_xp("slug-thrower") == 200
    assert get_artifact_identification_xp("laser-pistol") == 1000
    assert get_artifact_identification_xp("black-ray-gun") == 2000
    assert get_artifact_identification_xp("fusion-rifle") == 4000
    assert get_artifact_identification_xp("vibro-dagger") == 150
    assert get_artifact_identification_xp("torc-grenade") == 750
    assert get_artifact_identification_xp("fission-bomb") == 1700
    assert get_artifact_identification_xp("trek-bomb") == 1800
    assert get_artifact_identification_xp("powered-assault-armor") == 2800
    assert get_artifact_identification_xp("bubble-car") == 2500
    assert get_artifact_identification_xp("chemical-energy-cell") == 50
    assert get_artifact_identification_xp("medi-kit") == 800
    assert get_artifact_identification_xp("life-ray") == 4000

    # Aliases / display names resolve properly
    assert get_artifact_identification_xp("Ultra-Violet & Infra-Red Goggles") == 150
    assert get_artifact_identification_xp("Plastic Armor (Unpowered)") == 500
    assert get_artifact_identification_xp("Rejuv-Chamber") == 2500

    # Robotic units (16 positive + 2 zero-XP stationary complexes)
    assert len(ROBOT_IDENTIFICATION_XP) == 16
    assert get_artifact_identification_xp("warbot") == 5000
    assert get_artifact_identification_xp("death-machine") == 10000
    assert get_artifact_identification_xp("permanent-cybernetic-installation") == 0
    assert get_artifact_identification_xp("think-tank") == 0

    # Category fallback for custom unknown items
    assert get_artifact_identification_xp("custom-plasma-pistol", category="pistols") == 500
    assert get_artifact_identification_xp("completely-unknown-junk") == 0

    # Enriched catalog helpers include identification_xp on all 80 artifacts
    listed = list_artifacts(game_data)
    assert len(listed) == 80
    assert all(
        item["identification_xp"] == ARTIFACT_IDENTIFICATION_XP[item["id"]]
        for item in listed
    )

    market = get_trading_post_catalog(game_data)
    assert len(market["artifacts"]) == 80
    assert all(
        item["identification_xp"] == ARTIFACT_IDENTIFICATION_XP[item["id"]]
        for item in market["artifacts"]
    )


# ---------------- 2. Milestone Progression Math ----------------


@pytest.mark.parametrize(
    ("xp", "expected_earned", "expected_next"),
    [
        (0, [], 3000),
        (2999, [], 3000),
        (3000, [3000], 6000),
        (5999, [3000], 6000),
        (6000, [3000, 6000], 12000),
        (12000, [3000, 6000, 12000], 25000),
        (25000, [3000, 6000, 12000, 25000], 50000),
        (1_000_000, list(BASE_XP_MILESTONES), 2_000_000),
        (1_999_999, list(BASE_XP_MILESTONES), 2_000_000),
        (2_000_000, [*BASE_XP_MILESTONES, 2_000_000], 3_000_000),
        (3_500_000, [*BASE_XP_MILESTONES, 2_000_000, 3_000_000], 4_000_000),
    ],
)
def test_milestone_earned_and_next_math(
    xp: int,
    expected_earned: list[int],
    expected_next: int,
) -> None:
    assert get_milestones_earned(xp) == expected_earned
    assert get_next_milestone(xp) == expected_next


def test_experience_status_progress_and_pending_milestones(game_data: GameData) -> None:
    char = _make_character(game_data, xp=9000, xp_milestones_claimed=[3000])
    status = get_experience_status(char)
    assert status["xp"] == 9000
    assert status["earned_milestones"] == [3000, 6000]
    assert status["claimed_milestones"] == [3000]
    assert status["pending_milestones"] == [6000]
    assert status["pending_count"] == 1
    assert status["prev_milestone"] == 6000
    assert status["next_milestone"] == 12000
    assert status["xp_to_next"] == 3000
    assert status["progress_pct"] == 50.0


# ---------------- 3. 1d10 Experience Bonus Matrix ----------------


@pytest.mark.parametrize(
    ("d10_roll", "attr_name", "expected_mod_field", "expected_mod_val"),
    [
        (1, "mental_strength", None, None),
        (2, "constitution", None, None),
        (3, "dexterity", "dx_to_hit_mod", 1),
        (4, "charisma", "ch_max_followers", 6),
        (5, "physical_strength", "ps_damage_mod", 1),
        (6, "intelligence", "in_artifact_mod", -1),
    ],
)
def test_bonus_matrix_rolls_1_through_6_update_attributes_and_modifiers(
    game_data: GameData,
    d10_roll: int,
    attr_name: str,
    expected_mod_field: str | None,
    expected_mod_val: int | None,
) -> None:
    char = _make_character(game_data, xp=3000, ms=12, cn=12, dx=15, ch=13, ps=15, iq=15)
    old_val = getattr(char.attributes, attr_name)

    bonus, updated = roll_experience_bonus(char, data=game_data, rng=_FixedRollRng([d10_roll]))
    assert bonus["milestone"] == 3000
    assert bonus["roll"] == d10_roll
    assert bonus["applied"] is True
    assert bonus["attribute"] == attr_name
    assert bonus["old_value"] == old_val
    assert bonus["new_value"] == old_val + 1

    assert getattr(updated.attributes, attr_name) == old_val + 1
    assert updated.xp_milestones_claimed == [3000]
    assert len(updated.xp_bonus_history) == 1
    assert updated.xp_bonus_history[0]["roll"] == d10_roll

    if expected_mod_field is not None:
        assert getattr(updated.modifiers, expected_mod_field) == expected_mod_val


def test_bonus_matrix_18_cap_no_bonus_and_no_reroll(game_data: GameData) -> None:
    char = _make_character(game_data, xp=3000, ms=18)
    bonus, updated = roll_experience_bonus(char, data=game_data, rng=_FixedRollRng([1]))

    assert bonus["milestone"] == 3000
    assert bonus["roll"] == 1
    assert bonus["attribute"] == "mental_strength"
    assert bonus["applied"] is False
    assert bonus["old_value"] == 18
    assert bonus["new_value"] == 18
    assert "cap 18" in bonus["summary"].lower()

    assert updated.attributes.mental_strength == 18
    assert updated.xp_milestones_claimed == [3000]
    assert get_experience_status(updated)["pending_count"] == 0


def test_bonus_matrix_rolls_7_to_10_and_no_pending_error(game_data: GameData) -> None:
    char = _make_character(game_data, xp=50_000)

    b7, char = roll_experience_bonus(char, data=game_data, rng=_FixedRollRng([7]))
    assert b7["milestone"] == 3000
    assert b7["applied"] is True
    assert b7["attribute"] is None
    assert char.xp_to_hit_bonus == 1

    b8, char = roll_experience_bonus(char, data=game_data, rng=_FixedRollRng([8]))
    assert b8["milestone"] == 6000
    assert char.xp_to_hit_bonus == 2

    b9, char = roll_experience_bonus(char, data=game_data, rng=_FixedRollRng([9]))
    assert b9["milestone"] == 12000
    assert char.xp_non_energy_dmg_per_die == 1

    b10, char = roll_experience_bonus(char, data=game_data, rng=_FixedRollRng([10]))
    assert b10["milestone"] == 25000
    assert char.xp_non_energy_dmg_per_die == 2

    # Claim the 50,000 milestone as well
    _, char = roll_experience_bonus(char, data=game_data, rng=_FixedRollRng([7]))
    assert char.xp_milestones_claimed == [3000, 6000, 12000, 25000, 50000]

    with pytest.raises(ValueError, match="No pending experience milestones"):
        roll_experience_bonus(char, data=game_data, rng=_FixedRollRng([7]))


# ---------------- 4. Combat Integration (To-Hit & Non-Energy Damage) ----------------


def test_combat_xp_bonuses_apply_to_hit_all_and_damage_non_energy_only(
    game_data: GameData,
) -> None:
    veteran = _make_character(
        game_data,
        dx=10,
        ps=10,
        xp=12000,
        xp_to_hit_bonus=2,
        xp_non_energy_dmg_per_die=3,
    )
    baseline = _make_character(
        game_data,
        dx=10,
        ps=10,
        xp=0,
        xp_to_hit_bonus=0,
        xp_non_energy_dmg_per_die=0,
    )

    mods = compute_character_combat_modifiers(veteran)
    assert mods["xp_to_hit_bonus"] == 2
    assert mods["xp_non_energy_dmg_per_die"] == 3
    badge_labels = [b["label"] for b in mods["passive_badges"]]
    assert "XP Veteran (+2 Hit)" in badge_labels
    assert "XP Veteran (+3/Die Non-Energy)" in badge_labels

    # Non-energy weapon (2d6 Two-Handed Sword): gets +2 to-hit AND +3/die (+6 dmg)
    sword = EquippedWeapon(
        id="two-handed-sword",
        name="Two-Handed Sword",
        weapon_class=5,
        damage_dice="2d6",
        is_ranged=False,
        is_powered=False,
    )
    base_sword_res = resolve_player_weapon_attack(
        game_data,
        character=baseline,
        weapon=sword,
        target_ac=10,
        target_hp=50,
        rng=_FixedRollRng([15, 4, 5]),
    )
    vet_sword_res = resolve_player_weapon_attack(
        game_data,
        character=veteran,
        weapon=sword,
        target_ac=10,
        target_hp=50,
        rng=_FixedRollRng([15, 4, 5]),
    )
    assert base_sword_res["hit"] is True
    assert vet_sword_res["hit"] is True
    assert vet_sword_res["modified_roll"] == base_sword_res["modified_roll"] + 2
    assert vet_sword_res["damage"] == base_sword_res["damage"] + 6  # 2 dice * +3/die
    assert any("XP Veteran To-Hit (+2)" in m for m in vet_sword_res["applied_modifiers"])
    assert any("XP Veteran Non-Energy (+3/die = +6)" in m for m in vet_sword_res["applied_modifiers"])

    # Powered energy weapon (5d6 Laser Pistol): gets +2 to-hit, NO non-energy damage bonus!
    laser = EquippedWeapon(
        id="laser-pistol",
        name="Laser Pistol",
        weapon_class=13,
        damage_dice="5d6",
        is_ranged=True,
        is_powered=True,
        shots_remaining=10,
        max_shots=10,
    )
    base_laser_res = resolve_player_weapon_attack(
        game_data,
        character=baseline,
        weapon=laser,
        target_ac=10,
        target_hp=60,
        rng=_FixedRollRng([15, 3, 3, 3, 3, 3]),
    )
    vet_laser_res = resolve_player_weapon_attack(
        game_data,
        character=veteran,
        weapon=laser,
        target_ac=10,
        target_hp=60,
        rng=_FixedRollRng([15, 3, 3, 3, 3, 3]),
    )
    assert base_laser_res["hit"] is True
    assert vet_laser_res["hit"] is True
    assert vet_laser_res["modified_roll"] == base_laser_res["modified_roll"] + 2
    assert vet_laser_res["damage"] == base_laser_res["damage"]
    assert any("XP Veteran To-Hit (+2)" in m for m in vet_laser_res["applied_modifiers"])
    assert not any("Non-Energy" in m for m in vet_laser_res["applied_modifiers"])


# ---------------- 5. Artifact Identification XP vs Trading Post ----------------


def test_claim_identified_relic_awards_xp_and_unlocks_milestone_but_buying_gives_zero(
    game_data: GameData,
) -> None:
    char = _make_character(
        game_data,
        xp=0,
        domars=1000,
        inventory=[
            InventoryItem(name="Unidentified Ancient Relic (Chart A)", quantity=1, notes="Good"),
        ],
    )

    # Identifying a Fusion Rifle awards 4,000 XP -> unlocks the 3,000 XP milestone!
    claim_res, char_after_claim = resolve_identified_relic_on_character(
        char,
        game_data,
        item_id_or_name="fusion-rifle",
        condition="Good",
        action="stash",
    )
    assert claim_res["xp_awarded"] == 4000
    assert claim_res["new_xp"] == 4000
    assert char_after_claim.xp == 4000
    assert claim_res["experience_status"]["pending_milestones"] == [3000]
    assert claim_res["experience_status"]["pending_count"] == 1

    # Opt-out award_xp=False awards 0 XP
    no_xp_res, char_no_xp = resolve_identified_relic_on_character(
        char,
        game_data,
        item_id_or_name="laser-pistol",
        condition="Good",
        action="stash",
        award_xp=False,
    )
    assert no_xp_res["xp_awarded"] == 0
    assert no_xp_res["new_xp"] == 0
    assert char_no_xp.xp == 0

    # Buying an artifact at Trading Post awards 0 XP (1978 p.42 rule)
    _, char_after_buy = trade_item_on_character(
        char_after_claim,
        game_data,
        action="buy_artifact",
        item_name="laser-pistol",
        quantity=1,
    )
    assert char_after_buy.xp == 4000


# ---------------- 6. REST API, MCP, and Backward Compatibility ----------------


def test_experience_rest_api_endpoints_and_aftermath(
    game_data: GameData,
    xp_api_client: tuple[TestClient, CharacterStore],
) -> None:
    client, store = xp_api_client
    saved = store.save_character(
        _make_character(
            game_data,
            char_id="nova-scout",
            name="Nova Scout",
            xp=2500,
            dx=15,
            inventory=[
                InventoryItem(name="Unidentified Ancient Relic (Chart A)", quantity=1, notes="Good"),
            ],
        )
    )
    assert saved.id == "nova-scout"

    # GET /api/characters/{id}/experience
    exp_resp = client.get("/api/characters/nova-scout/experience")
    assert exp_resp.status_code == 200
    exp_body = exp_resp.json()
    assert exp_body["xp"] == 2500
    assert exp_body["next_milestone"] == 3000
    assert exp_body["xp_to_next"] == 500
    assert exp_body["pending_count"] == 0

    # Rolling bonus before reaching milestone -> 400
    early_roll = client.post("/api/characters/nova-scout/experience/roll-bonus", json={})
    assert early_roll.status_code == 400

    # POST /api/characters/{id}/experience/award crosses 3,000 milestone
    award_resp = client.post(
        "/api/characters/nova-scout/experience/award",
        json={"amount": 600, "reason": "Survived mutant ambush"},
    )
    assert award_resp.status_code == 200
    award_body = award_resp.json()
    assert award_body["xp_awarded"] == 600
    assert award_body["new_xp"] == 3100
    assert award_body["reason"] == "Survived mutant ambush"
    assert award_body["experience_status"]["pending_milestones"] == [3000]
    assert award_body["character"]["xp"] == 3100

    # Invalid award amount -> 422
    bad_award = client.post(
        "/api/characters/nova-scout/experience/award",
        json={"amount": 0, "reason": "invalid"},
    )
    assert bad_award.status_code == 422

    # POST /api/characters/{id}/experience/roll-bonus (seeded)
    roll_resp = client.post(
        "/api/characters/nova-scout/experience/roll-bonus",
        json={"seed": 42},
    )
    assert roll_resp.status_code == 200
    roll_body = roll_resp.json()
    assert roll_body["bonus"]["milestone"] == 3000
    assert 1 <= roll_body["bonus"]["roll"] <= 10
    assert roll_body["experience_status"]["pending_count"] == 0
    assert roll_body["experience_status"]["claimed_milestones"] == [3000]
    assert len(roll_body["character"]["xp_bonus_history"]) == 1

    # POST /api/artifacts/claim-identified returns xp_awarded, new_xp, experience_status
    claim_resp = client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": "nova-scout",
            "item_id_or_name": "mark-vii-blaster-rifle",
            "condition": "Good",
            "action": "stash",
        },
    )
    assert claim_resp.status_code == 200
    claim_body = claim_resp.json()
    assert claim_body["xp_awarded"] == 3000
    assert claim_body["new_xp"] == 6100
    assert claim_body["experience_status"]["pending_milestones"] == [6000]

    # GET /api/artifacts and GET /api/artifacts/market include identification_xp
    art_resp = client.get("/api/artifacts", params={"category": "rifles"})
    assert art_resp.status_code == 200
    rifles = {item["id"]: item["identification_xp"] for item in art_resp.json()["items"]}
    assert rifles["fusion-rifle"] == 4000
    assert rifles["mark-vii-blaster-rifle"] == 3000

    market_resp = client.get("/api/artifacts/market")
    assert market_resp.status_code == 200
    market_by_id = {item["id"]: item["identification_xp"] for item in market_resp.json()["artifacts"]}
    assert market_by_id["laser-pistol"] == 1000

    # POST /api/combat/aftermath returns experience_status when saved to a character
    aft_resp = client.post(
        "/api/combat/aftermath",
        json={
            "char_id": "nova-scout",
            "defeated_max_hps": [5900],
            "remaining_hp": 35,
            "roll_salvage": False,
            "save_to_character": True,
        },
    )
    assert aft_resp.status_code == 200
    aft_body = aft_resp.json()
    assert aft_body["saved"] is True
    assert aft_body["xp_awarded"] == 5900
    assert aft_body["character"]["xp"] == 12000
    assert aft_body["experience_status"]["pending_milestones"] == [6000, 12000]
    assert aft_body["experience_status"]["pending_count"] == 2


def test_mcp_aftermath_and_experience_tool_and_legacy_json_compat(
    game_data: GameData,
    tmp_path: Path,
) -> None:
    # Verify legacy saved character JSON without Phase 11 fields loads cleanly
    chars_dir = tmp_path / "mcp_chars"
    chars_dir.mkdir(parents=True, exist_ok=True)
    legacy_payload: dict[str, Any] = _make_character(
        game_data,
        char_id="legacy-hero",
        name="Legacy Hero",
        xp=2950,
    ).model_dump(mode="json")
    for field in (
        "xp_milestones_claimed",
        "xp_to_hit_bonus",
        "xp_non_energy_dmg_per_die",
        "xp_bonus_history",
    ):
        legacy_payload.pop(field, None)
    (chars_dir / "legacy-hero.json").write_text(json.dumps(legacy_payload), encoding="utf-8")

    settings = Settings(
        data_dir=DATA_DIR,
        web_dir=REPO_ROOT / "web",
        images_dir=REPO_ROOT / "assets" / "images",
        characters_dir=chars_dir,
        legacy_characters_dir=None,
        workshop_dir=tmp_path / "workshop",
    )
    mcp = create_mcp_server(settings=settings)
    tools = {t.name: t.fn for t in mcp._tool_manager.list_tools()}

    # Combat aftermath crosses 3,000 XP and includes experience_status
    aft = tools["app_combat_action"](
        action="aftermath",
        payload={
            "char_id": "legacy-hero",
            "defeated_max_hps": [50],
            "roll_salvage": False,
            "save_to_character": True,
        },
    )
    assert aft["saved"] is True
    assert aft["experience_status"]["xp"] == 3000
    assert aft["experience_status"]["pending_milestones"] == [3000]

    # manage_character_experience tool supports status, roll_bonus, award
    status = tools["manage_character_experience"](char_id="legacy-hero", action="status")
    assert status["pending_count"] == 1

    rolled = tools["manage_character_experience"](
        char_id="legacy-hero",
        action="roll_bonus",
        seed=7,
    )
    assert rolled["bonus"]["milestone"] == 3000
    assert rolled["experience_status"]["pending_count"] == 0

    awarded = tools["manage_character_experience"](
        char_id="legacy-hero",
        action="award",
        amount=3000,
        reason="Ruins expedition",
    )
    assert awarded["new_xp"] == 6000
    assert awarded["experience_status"]["pending_milestones"] == [6000]

    # award_experience rejects non-positive amounts
    with pytest.raises(ValueError, match="positive integer"):
        award_experience(_make_character(game_data), amount=0)
