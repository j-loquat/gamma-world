"""Tests for 1978 weapon fatigue recovery (Catch Breath / Rest Turn), Mental Control immunity, and unarmed fallback."""

from __future__ import annotations

import random
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.engine.characters import (
    Attributes,
    CharacterSheet,
    CharacterType,
    EquippedWeapon,
    compute_derived_modifiers,
)
from app.engine.combat import (
    compute_weapon_fatigue_penalty,
    resolve_player_rest_turn,
    resolve_player_weapon_attack,
)
from app.engine.data_store import GameData, load_game_data
from app.server.app import create_app
from app.server.config import Settings
from app.server.mcp_server import create_mcp_server

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data"


@pytest.fixture(scope="module")
def game_data() -> GameData:
    return load_game_data(DATA_DIR)


def _two_handed_sword() -> EquippedWeapon:
    return EquippedWeapon(
        id="two-handed-sword",
        name="Two-Handed Sword",
        weapon_class=3,
        damage_dice="1d10",
        damage_large="3d6",
        is_ranged=False,
        is_powered=False,
        fatigue_key="Sword, Two-handed",
    )


def _make_explorer(ps: int = 13) -> CharacterSheet:
    attrs = Attributes(
        mental_strength=14,
        intelligence=11,
        dexterity=15,
        charisma=12,
        constitution=12,
        physical_strength=ps,
    )
    return CharacterSheet(
        name="Sneaky Steve",
        character_type=CharacterType.PSH,
        attributes=attrs,
        modifiers=compute_derived_modifiers(attrs, CharacterType.PSH),
        max_hp=26,
        current_hp=26,
        armor_class=4,
        equipped_weapons=[_two_handed_sword()],
    )


def test_catch_breath_recovers_exhausted_weapon_to_wc_1(game_data: GameData) -> None:
    sword = _two_handed_sword()
    explorer = _make_explorer(ps=13)

    # Two-Handed Sword starts fatiguing at round 11 (-1), round 12 (-2), round 13 (-3 -> WC 0 exhausted)
    assert compute_weapon_fatigue_penalty(game_data, sword, 13, 13) == 3
    exhausted = resolve_player_weapon_attack(
        game_data,
        character=explorer,
        weapon=sword,
        target_ac=6,
        target_hp=20,
        melee_round=13,
        fatigue_round=13,
        rng=random.Random(11),
    )
    assert exhausted["can_attack"] is False
    assert exhausted["effective_weapon_class"] == 0

    # Resting 1 melee turn (1978 p.21) reduces fatigue by 1 -> fatigue_round 13 -> 12 -> WC 1
    rest = resolve_player_rest_turn(
        game_data,
        character_name=explorer.name,
        melee_round=13,
        fatigue_round=13,
        weapon=sword,
        physical_strength=13,
        rng=random.Random(11),
    )
    assert rest["rested"] is True
    assert rest["new_fatigue_round"] == 12
    assert rest["fatigue_before"] == 3
    assert rest["fatigue_after"] == 2
    assert rest["effective_weapon_class_after"] == 1
    assert rest["ac_guard_bonus"] == 1
    assert "Two-Handed Sword" in rest["mechanics_line"]

    # On round 14 with fatigue_round=12, explorer can strike again!
    recovered = resolve_player_weapon_attack(
        game_data,
        character=explorer,
        weapon=sword,
        target_ac=6,
        target_hp=20,
        melee_round=14,
        fatigue_round=rest["new_fatigue_round"],
        rng=random.Random(11),
    )
    assert recovered["can_attack"] is True
    assert recovered["effective_weapon_class"] == 1


def test_mental_control_over_physical_state_waives_weapon_fatigue(game_data: GameData) -> None:
    sword = _two_handed_sword()
    explorer = _make_explorer(ps=13)

    assert compute_weapon_fatigue_penalty(game_data, sword, 15, 13, ignore_fatigue=True) == 0
    attack = resolve_player_weapon_attack(
        game_data,
        character=explorer,
        weapon=sword,
        target_ac=6,
        target_hp=20,
        melee_round=15,
        fatigue_round=15,
        mental_physical_double=True,
        rng=random.Random(7),
    )
    assert attack["can_attack"] is True
    assert attack["fatigue_penalty"] == 0
    assert attack["effective_weapon_class"] == 3
    assert any("No Fatigue" in mod for mod in attack["applied_modifiers"])


def test_rest_turn_rest_api_and_mcp(tmp_path: Path) -> None:
    settings = Settings(
        app_root=REPO_ROOT / "app",
        repo_root=REPO_ROOT,
        data_dir=DATA_DIR,
        web_dir=REPO_ROOT / "web",
        characters_dir=tmp_path / "characters",
        legacy_characters_dir=None,
        images_dir=REPO_ROOT / "assets" / "images",
        workshop_dir=tmp_path / "workshop",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        sword = _two_handed_sword().model_dump(mode="json")
        resp = client.post(
            "/api/combat/rest-turn",
            json={
                "character_name": "Sneaky Steve",
                "weapon": sword,
                "melee_round": 13,
                "fatigue_round": 13,
                "physical_strength": 13,
                "seed": 42,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["rested"] is True
        assert body["new_fatigue_round"] == 12
        assert body["fatigue_before"] == 3
        assert body["fatigue_after"] == 2
        assert body["effective_weapon_class_after"] == 1
        assert body["ac_guard_bonus"] == 1

        # Also test Hold & Guard when not fatigued (round 1)
        hold = client.post(
            "/api/combat/rest-turn",
            json={
                "character_name": "Sneaky Steve",
                "weapon": sword,
                "melee_round": 1,
                "fatigue_round": 1,
                "physical_strength": 13,
                "seed": 42,
            },
        )
        assert hold.status_code == 200
        hold_body = hold.json()
        assert hold_body["new_fatigue_round"] == 1
        assert hold_body["fatigue_before"] == 0
        assert hold_body["ac_guard_bonus"] == 1

    # Verify MCP app_combat_action("rest_turn")
    mcp = create_mcp_server(settings)
    tools = {t.name: t for t in mcp._tool_manager.list_tools()}
    action_fn = tools["app_combat_action"].fn
    mcp_res = action_fn(
        action="rest_turn",
        payload={
            "character_name": "Sneaky Steve",
            "weapon": _two_handed_sword().model_dump(mode="json"),
            "melee_round": 13,
            "fatigue_round": 13,
            "physical_strength": 13,
            "seed": 42,
        },
    )
    assert mcp_res["rested"] is True
    assert mcp_res["new_fatigue_round"] == 12
    assert mcp_res["effective_weapon_class_after"] == 1
