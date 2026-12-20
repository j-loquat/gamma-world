"""Phase 10 tests: Artifact Lab & Wasteland Trading Post Economy engine and API."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.engine.artifacts import (
    estimate_artifact_domar_value,
    get_artifact_by_name_or_id,
    get_trading_post_catalog,
    parse_condition_from_notes,
    resolve_identified_relic_on_character,
    trade_item_on_character,
)
from app.engine.character_store import CharacterStore
from app.engine.characters import (
    Attributes,
    CharacterSheet,
    CharacterType,
    DerivedModifiers,
    InventoryItem,
)
from app.engine.data_store import GameData, load_game_data
from app.server.routers.artifacts import router as artifacts_router

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


@pytest.fixture(scope="module")
def game_data() -> GameData:
    return load_game_data(DATA_DIR)


def _make_character(
    *,
    char_id: str = "krix-scavenger",
    name: str = "Krix the Scavenger",
    domars: int = 500,
    gold: int = 10,
    inventory: list[InventoryItem] | None = None,
) -> CharacterSheet:
    return CharacterSheet(
        id=char_id,
        name=name,
        character_type=CharacterType.HUMANOID,
        attributes=Attributes(
            mental_strength=12,
            intelligence=16,
            dexterity=14,
            charisma=11,
            constitution=13,
            physical_strength=13,
        ),
        modifiers=DerivedModifiers(in_artifact_mod=-1),
        max_hp=42,
        current_hp=42,
        armor_class=10,
        domars=domars,
        gold=gold,
        inventory=inventory if inventory is not None else [],
    )


@pytest.fixture()
def economy_client(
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
    app.include_router(artifacts_router)
    return TestClient(app), store


# ---------------- Condition Parsing & Valuation ----------------


@pytest.mark.parametrize(
    ("notes", "expected"),
    [
        ("Chart A · Obviously Broken (0% works)", ("Obviously Broken", 0)),
        ("Chart B · Poor (20% works) · 10 shots", ("Poor", 20)),
        ("Condition: Fair (40% works)", ("Fair", 40)),
        ("Chart A · Good (60%)", ("Good", 60)),
        ("Chart C · Excellent", ("Excellent", 80)),
        ("Perfect", ("Perfect", 100)),
        ("Obviously Broken relic with loose coils", ("Obviously Broken", 0)),
        ("Unknown tube (80% works)", ("Excellent", 80)),
        ("Found intact 40% works", ("Fair", 40)),
        ("3 days dried trail rations", (None, None)),
        ("", (None, None)),
    ],
)
def test_parse_condition_from_notes(
    notes: str,
    expected: tuple[str | None, int | None],
) -> None:
    assert parse_condition_from_notes(notes) == expected


def test_estimate_artifact_domar_value_across_categories_and_conditions(
    game_data: GameData,
) -> None:
    # Pistol, Chart A -> base 120 * 1.0 = 120
    laser_pistol = get_artifact_by_name_or_id(game_data, "laser-pistol")
    assert laser_pistol is not None

    good_val = estimate_artifact_domar_value(laser_pistol, condition="Good")
    assert good_val == {
        "item_id": "laser-pistol",
        "name": "Laser Pistol",
        "condition": "Good",
        "condition_chance": 60,
        "base_domars": 120,
        "sell_domars": 78,
        "buy_domars": 138,
        "repair_domars": 30,
    }

    broken_val = estimate_artifact_domar_value(laser_pistol, condition="Obviously Broken")
    poor_val = estimate_artifact_domar_value(laser_pistol, condition="Poor")
    fair_val = estimate_artifact_domar_value(laser_pistol, condition="Fair")
    excellent_val = estimate_artifact_domar_value(laser_pistol, condition="Excellent")
    perfect_val = estimate_artifact_domar_value(laser_pistol, condition="Perfect")

    assert broken_val["condition_chance"] == 0
    assert broken_val["sell_domars"] < poor_val["sell_domars"] < fair_val["sell_domars"]
    assert fair_val["sell_domars"] < good_val["sell_domars"] < excellent_val["sell_domars"]
    assert excellent_val["sell_domars"] < perfect_val["sell_domars"]
    assert perfect_val["condition_chance"] == 100

    # Grenade, Chart A, Obviously Broken -> tests floor clamps (sell>=5, buy>=10, repair>=10)
    grenade = get_artifact_by_name_or_id(game_data, "fragmentation-grenade")
    assert grenade is not None
    broken_grenade = estimate_artifact_domar_value(grenade, condition="Obviously Broken")
    assert broken_grenade["base_domars"] == 35
    assert broken_grenade["sell_domars"] == 5
    assert broken_grenade["buy_domars"] == 10
    assert broken_grenade["repair_domars"] == 10

    # Chart C & high-tier categories scale properly
    robot_item = {"id": "android-unit", "name": "Android Unit", "category": "robotic_units", "chart": "C"}
    robot_val = estimate_artifact_domar_value(robot_item, condition="Good")
    assert robot_val["base_domars"] == round(400 * 1.8)
    assert robot_val["sell_domars"] == round(720 * 0.65)
    assert robot_val["buy_domars"] == round(720 * 1.15)
    assert robot_val["repair_domars"] == round(720 * 0.25)

    vehicle_item = {"id": "hover-car", "name": "Hover Car", "category": "vehicles", "chart": "B"}
    vehicle_val = estimate_artifact_domar_value(vehicle_item, condition="Fair")
    assert vehicle_val["base_domars"] == round(600 * 1.35)

    generic_salvage = {"id": "mystery-box", "name": "Mystery Box", "category": "unknown", "chart": "A"}
    generic_val = estimate_artifact_domar_value(generic_salvage, condition="Good")
    assert generic_val["base_domars"] == 60


def test_get_trading_post_catalog(game_data: GameData) -> None:
    catalog = get_trading_post_catalog(game_data)
    assert len(catalog["common_items"]) == 19
    assert len(catalog["artifacts"]) == 80
    assert catalog["currency_exchange"]["domars_per_gold"] == 5

    sample = catalog["artifacts"][0]
    assert sample["condition"] == "Good"
    assert sample["sell_domars"] >= 5
    assert sample["buy_domars"] >= 10
    assert sample["image_url"].startswith("/assets/images/items/")


# ---------------- Claim Identified Relic (Unit + API) ----------------


def test_resolve_identified_relic_stash_replaces_unidentified_and_stacks(
    game_data: GameData,
) -> None:
    char = _make_character(
        inventory=[
            InventoryItem(
                name="Unidentified Ancient Relic (Chart A)",
                quantity=2,
                notes="Condition: Good (60% works)",
                relic_examined=True,
            ),
        ]
    )

    res1, char1 = resolve_identified_relic_on_character(
        char,
        game_data,
        item_id_or_name="laser-pistol",
        condition="Good",
        action="stash",
    )
    assert res1["action"] == "stash"
    assert res1["resolved_action"] == "stash"
    assert res1["replaced_relic"] == "Unidentified Ancient Relic (Chart A)"
    assert res1["fallback_stashed"] is False
    assert res1["domars_earned"] == 0
    assert len(char1.inventory) == 2
    assert char1.inventory[0].quantity == 1
    assert char1.inventory[1].name == "Laser Pistol"
    assert char1.inventory[1].quantity == 1
    assert "Chart A · Good (60% works)" in char1.inventory[1].notes

    # Second claim consumes the remaining unidentified relic and stacks onto Laser Pistol
    res2, char2 = resolve_identified_relic_on_character(
        char1,
        game_data,
        item_id_or_name="Laser Pistol",
        condition="Good",
        action="stash",
    )
    assert res2["replaced_relic"] == "Unidentified Ancient Relic (Chart A)"
    assert len(char2.inventory) == 1
    assert char2.inventory[0].name == "Laser Pistol"
    assert char2.inventory[0].quantity == 2


def test_resolve_identified_relic_equip_weapon_armor_and_grenade_fallback(
    game_data: GameData,
) -> None:
    char = _make_character(
        domars=250,
        inventory=[
            InventoryItem(
                name="Unidentified Ancient Relic (Chart A)",
                quantity=1,
                notes="Fair",
                relic_examined=True,
            ),
            InventoryItem(
                name="Strange Sealed Shell",
                quantity=1,
                notes="Good",
                relic_examined=True,
            ),
            InventoryItem(
                name="Ribbed Palm Canister",
                quantity=1,
                notes="Fair",
                relic_examined=True,
            ),
        ],
    )

    # Equip weapon (does not spend domars)
    res_w, char = resolve_identified_relic_on_character(
        char,
        game_data,
        item_id_or_name="laser-pistol",
        condition="Fair",
        action="equip",
    )
    assert res_w["resolved_action"] == "equip"
    assert res_w["fallback_stashed"] is False
    assert res_w["replaced_relic"] == "Unidentified Ancient Relic (Chart A)"
    assert char.domars == 250
    assert any(w.id == "laser-pistol" for w in char.equipped_weapons)

    # Equip armor by relic_name (updates AC without spending domars)
    res_a, char = resolve_identified_relic_on_character(
        char,
        game_data,
        item_id_or_name="powered-plate-armor",
        condition="Good",
        action="equip",
        relic_name="Strange Sealed Shell",
    )
    assert res_a["resolved_action"] == "equip"
    assert res_a["fallback_stashed"] is False
    assert res_a["replaced_relic"] == "Strange Sealed Shell"
    assert char.equipped_armor is not None
    assert char.equipped_armor.id == "powered-plate-armor"
    assert char.armor_class == 3

    # Equip grenade -> cannot be equipped, falls back to stash
    res_g, char = resolve_identified_relic_on_character(
        char,
        game_data,
        item_id_or_name="fragmentation-grenade",
        condition="Fair",
        action="equip",
        inventory_index=0,
    )
    assert res_g["action"] == "equip"
    assert res_g["resolved_action"] == "stash"
    assert res_g["fallback_stashed"] is True
    assert res_g["replaced_relic"] == "Ribbed Palm Canister"
    assert "stashed" in res_g["message"].lower()
    assert not any(w.id == "fragmentation-grenade" for w in char.equipped_weapons)
    assert any(i.name == "Fragmentation Grenade" for i in char.inventory)


def test_resolve_identified_relic_sell_and_unknown_error(game_data: GameData) -> None:
    char = _make_character(
        domars=100,
        inventory=[
            InventoryItem(
                name="Unidentified Ancient Relic (Chart B)",
                quantity=1,
                relic_examined=True,
            )
        ],
    )
    rifle = get_artifact_by_name_or_id(game_data, "fusion-rifle")
    assert rifle is not None
    expected_sell = estimate_artifact_domar_value(rifle, condition="Excellent")["sell_domars"]

    res, updated = resolve_identified_relic_on_character(
        char,
        game_data,
        item_id_or_name="fusion-rifle",
        condition="Excellent",
        action="sell",
    )
    assert res["resolved_action"] == "sell"
    assert res["domars_earned"] == expected_sell
    assert res["new_domars"] == 100 + expected_sell
    assert updated.domars == 100 + expected_sell
    assert updated.inventory == []

    with pytest.raises(ValueError, match="Unknown artifact"):
        resolve_identified_relic_on_character(char, game_data, "nonexistent-gizmo")


# ---------------- Trading Post Transactions (Unit) ----------------


def test_trade_buy_sell_repair_and_convert_gold(game_data: GameData) -> None:
    char = _make_character(domars=1000, gold=12)

    # Buy common item x2 (Shield = 50 domars each)
    res, char = trade_item_on_character(
        char, game_data, action="buy_common", item_name="shield", quantity=2
    )
    assert res["domars_delta"] == -100
    assert char.domars == 900
    assert char.inventory[0].name == "Shield"
    assert char.inventory[0].quantity == 2

    # Buy artifact (Laser Pistol at Good condition = 138 domars)
    res, char = trade_item_on_character(
        char, game_data, action="buy_artifact", item_name="laser-pistol", quantity=1
    )
    assert res["domars_delta"] == -138
    assert char.domars == 762
    assert char.inventory[1].name == "Laser Pistol"
    assert char.inventory[1].notes == "Chart A · Good (60% works)"

    # Add junk salvage item
    char = char.model_copy(
        update={
            "inventory": [
                *char.inventory,
                InventoryItem(name="Rusty Hubcap", quantity=3, notes="Scrap"),
            ]
        }
    )

    # Sell 1 Shield (common item -> 50% of 50 = 25)
    res, char = trade_item_on_character(
        char, game_data, action="sell_inventory", inventory_index=0, quantity=1
    )
    assert res["domars_delta"] == 25
    assert char.inventory[0].quantity == 1

    # Sell Laser Pistol (Good -> 78 domars)
    res, char = trade_item_on_character(
        char, game_data, action="sell_inventory", inventory_index=1, quantity=1
    )
    assert res["domars_delta"] == 78

    # Sell 2 Rusty Hubcaps (junk floor 5 * 2 = 10)
    res, char = trade_item_on_character(
        char, game_data, action="sell_inventory", inventory_index=1, quantity=2
    )
    assert res["domars_delta"] == 10
    assert char.inventory[1].quantity == 1

    # Convert 4 gold -> 4 * 5 = 20 domars (canonical 1978 rate from data/artifacts.json)
    domars_before = char.domars
    res, char = trade_item_on_character(char, game_data, action="convert_gold", quantity=4)
    assert res["domars_delta"] == 20
    assert res["new_gold"] == 8
    assert char.gold == 8
    assert char.domars == domars_before + 20


def test_trade_repair_chain_and_stack_split(game_data: GameData) -> None:
    char = _make_character(
        domars=500,
        inventory=[
            InventoryItem(
                name="Laser Pistol",
                quantity=1,
                notes="Chart A · Obviously Broken (0% works) · 10 shots",
            ),
            InventoryItem(
                name="Stun Ray",
                quantity=2,
                notes="Chart A · Poor (20% works)",
            ),
            InventoryItem(name="Shield", quantity=1, notes="Common gear"),
        ],
    )

    # Upgrade Laser Pistol: Obviously Broken -> Poor -> Fair -> Good -> Excellent
    expected_steps = [
        ("Poor", 20),
        ("Fair", 40),
        ("Good", 60),
        ("Excellent", 80),
    ]
    for expected_cond, expected_pct in expected_steps:
        res, char = trade_item_on_character(
            char, game_data, action="repair_inventory", inventory_index=0
        )
        assert res["new_condition"] == expected_cond
        assert res["domars_delta"] == -30
        assert parse_condition_from_notes(char.inventory[0].notes) == (
            expected_cond,
            expected_pct,
        )
        assert "10 shots" in char.inventory[0].notes

    # Cannot repair Excellent further
    with pytest.raises(ValueError, match="cannot be repaired further"):
        trade_item_on_character(char, game_data, action="repair_inventory", inventory_index=0)

    # Repairing a stack of 2 splits 1 repaired item into its own entry
    res_split, char = trade_item_on_character(
        char, game_data, action="repair_inventory", inventory_index=1
    )
    assert res_split["new_condition"] == "Fair"
    assert char.inventory[1].name == "Stun Ray"
    assert char.inventory[1].quantity == 1
    assert parse_condition_from_notes(char.inventory[1].notes) == ("Poor", 20)
    repaired_slots = [
        i for i in char.inventory if i.name == "Stun Ray" and "Fair (40% works)" in i.notes
    ]
    assert len(repaired_slots) == 1
    assert repaired_slots[0].quantity == 1

    # Cannot repair non-artifact common gear
    with pytest.raises(ValueError, match="not a repairable"):
        trade_item_on_character(char, game_data, action="repair_inventory", inventory_index=2)


# ---------------- FastAPI Economy Endpoints ----------------


def test_api_market_claim_and_trade_lifecycle(
    economy_client: tuple[TestClient, CharacterStore],
) -> None:
    client, store = economy_client
    saved = store.save_character(
        _make_character(
            char_id="zara-mutant",
            name="Zara",
            domars=300,
            gold=5,
            inventory=[
                InventoryItem(
                    name="Unidentified Ancient Relic (Chart A)",
                    quantity=1,
                    notes="Condition: Poor (20% works)",
                    relic_examined=True,
                ),
            ],
        )
    )
    assert saved.id == "zara-mutant"

    # GET /api/artifacts/market
    market_resp = client.get("/api/artifacts/market")
    assert market_resp.status_code == 200
    market = market_resp.json()
    assert len(market["common_items"]) == 19
    assert len(market["artifacts"]) == 80
    assert market["currency_exchange"]["domars_per_gold"] == 5

    # POST /api/artifacts/claim-identified (stash)
    claim_stash = client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": "zara-mutant",
            "item_id_or_name": "laser-pistol",
            "condition": "Poor",
            "action": "stash",
            "inventory_index": 0,
        },
    )
    assert claim_stash.status_code == 200
    stash_body = claim_stash.json()
    assert stash_body["resolved_action"] == "stash"
    assert stash_body["replaced_relic"] == "Unidentified Ancient Relic (Chart A)"
    assert stash_body["character"]["inventory"][0]["name"] == "Laser Pistol"

    # POST /api/artifacts/trade (repair Poor -> Fair)
    repair_resp = client.post(
        "/api/artifacts/trade",
        json={
            "char_id": "zara-mutant",
            "action": "repair_inventory",
            "inventory_index": 0,
        },
    )
    assert repair_resp.status_code == 200
    repair_body = repair_resp.json()
    assert repair_body["new_condition"] == "Fair"
    assert repair_body["domars_delta"] == -30
    assert repair_body["new_domars"] == 270

    # POST /api/artifacts/claim-identified (equip grenade -> fallback stash via referee_override)
    claim_grenade = client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": "zara-mutant",
            "item_id_or_name": "stun-grenade",
            "condition": "Fair",
            "action": "equip",
            "referee_override": True,
        },
    )
    assert claim_grenade.status_code == 200
    grenade_body = claim_grenade.json()
    assert grenade_body["resolved_action"] == "stash"
    assert grenade_body["fallback_stashed"] is True

    # POST /api/artifacts/claim-identified (sell via referee_override)
    claim_sell = client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": "zara-mutant",
            "item_id_or_name": "vibro-blade",
            "condition": "Good",
            "action": "sell",
            "referee_override": True,
        },
    )
    assert claim_sell.status_code == 200
    assert claim_sell.json()["domars_earned"] > 0

    # POST /api/artifacts/trade (convert_gold)
    gold_resp = client.post(
        "/api/artifacts/trade",
        json={
            "char_id": "zara-mutant",
            "action": "convert_gold",
            "quantity": 3,
        },
    )
    assert gold_resp.status_code == 200
    assert gold_resp.json()["domars_delta"] == 15
    assert gold_resp.json()["new_gold"] == 2

    # Verify persistence on disk via store
    reloaded = store.get_character("zara-mutant")
    assert reloaded is not None
    assert reloaded.gold == 2
    assert reloaded.domars == gold_resp.json()["new_domars"]


def test_api_economy_error_handling(
    economy_client: tuple[TestClient, CharacterStore],
) -> None:
    client, store = economy_client
    store.save_character(
        _make_character(
            char_id="broke-wanderer",
            name="Broke Wanderer",
            domars=10,
            gold=1,
            inventory=[
                InventoryItem(
                    name="Laser Pistol",
                    quantity=1,
                    notes="Chart A · Poor (20% works)",
                ),
            ],
        )
    )

    # Insufficient Domars for buy_common
    r1 = client.post(
        "/api/artifacts/trade",
        json={"char_id": "broke-wanderer", "action": "buy_common", "item_name": "Armor"},
    )
    assert r1.status_code == 400
    assert "Insufficient Domars" in r1.json()["detail"]

    # Insufficient Domars for buy_artifact
    r2 = client.post(
        "/api/artifacts/trade",
        json={"char_id": "broke-wanderer", "action": "buy_artifact", "item_name": "laser-pistol"},
    )
    assert r2.status_code == 400
    assert "Insufficient Domars" in r2.json()["detail"]

    # Insufficient Domars for repair_inventory
    r3 = client.post(
        "/api/artifacts/trade",
        json={"char_id": "broke-wanderer", "action": "repair_inventory", "inventory_index": 0},
    )
    assert r3.status_code == 400
    assert "Insufficient Domars" in r3.json()["detail"]

    # Insufficient Gold for convert_gold
    r4 = client.post(
        "/api/artifacts/trade",
        json={"char_id": "broke-wanderer", "action": "convert_gold", "quantity": 5},
    )
    assert r4.status_code == 400
    assert "Insufficient Gold" in r4.json()["detail"]

    # Invalid / missing character ID -> 404
    r5 = client.post(
        "/api/artifacts/trade",
        json={"char_id": "../escape", "action": "convert_gold", "quantity": 1},
    )
    assert r5.status_code == 404

    r6 = client.post(
        "/api/artifacts/claim-identified",
        json={"char_id": "does-not-exist", "item_id_or_name": "laser-pistol"},
    )
    assert r6.status_code == 404
