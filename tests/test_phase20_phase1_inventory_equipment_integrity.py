"""Phase 20 tests: Phase 1 inventory identity, lossless stowing, ammo/condition continuity,
HTTP 409 stale-state protection, Haven location locks, currency caps, and relic examination gates.
"""

from __future__ import annotations

from collections.abc import Iterator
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
)
from app.engine.combat import get_usable_combat_inventory
from app.engine.data_store import GameData, load_game_data
from app.engine.equipment import equip_item_on_character
from app.engine.inventory_state import MAX_CURRENCY_VALUE
from app.server.app import create_app
from app.server.config import APP_ROOT, REPO_ROOT, Settings


@pytest.fixture(scope="module")
def game_data() -> GameData:
    return load_game_data(REPO_ROOT / "data")


@pytest.fixture()
def isolated_env(tmp_path: Path, game_data: GameData) -> Iterator[tuple[TestClient, CharacterStore]]:
    chars_dir = tmp_path / "characters"
    settings = Settings(
        app_root=APP_ROOT,
        repo_root=REPO_ROOT,
        data_dir=REPO_ROOT / "data",
        web_dir=REPO_ROOT / "web",
        characters_dir=chars_dir,
        workshop_dir=tmp_path / "workshop_creatures",
        campaigns_dir=tmp_path / "campaigns",
        legacy_characters_dir=None,
        images_dir=REPO_ROOT / "assets" / "images",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        yield client, app.state.character_store


def _make_explorer(
    *,
    name: str = "Tessa Ironwood",
    domars: int = 500,
    gold: int = 10,
    xp: int = 0,
    intelligence: int = 14,
    equipped_weapons: list[EquippedWeapon] | None = None,
    equipped_armor: EquippedArmor | None = None,
    equipped_shield: bool = False,
    inventory: list[InventoryItem] | None = None,
    mental_mutations: list[MutationEntry] | None = None,
) -> CharacterSheet:
    attrs = Attributes(
        mental_strength=12,
        intelligence=intelligence,
        dexterity=14,
        charisma=12,
        constitution=13,
        physical_strength=13,
    )
    mods = compute_derived_modifiers(attrs, CharacterType.HUMANOID)
    base_ac = equipped_armor.base_ac if equipped_armor is not None else 10
    ac = max(1, base_ac - (1 if equipped_shield else 0))
    return CharacterSheet(
        id=None,
        name=name,
        character_type=CharacterType.HUMANOID,
        attributes=attrs,
        modifiers=DerivedModifiers.model_validate(mods.model_dump()),
        max_hp=40,
        current_hp=40,
        armor_class=ac,
        domars=domars,
        gold=gold,
        xp=xp,
        equipped_weapons=list(equipped_weapons or []),
        equipped_armor=equipped_armor,
        equipped_shield=equipped_shield,
        inventory=list(inventory or []),
        mental_mutations=list(mental_mutations or []),
    )


def _save_explorer(client: TestClient, sheet: CharacterSheet) -> dict[str, Any]:
    resp = client.post(
        "/api/characters",
        json={"character": sheet.model_dump(mode="json")},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _make_slug_thrower_weapon(
    *,
    shots_remaining: int,
    max_shots: int = 75,
    condition_label: str = "Condition: Fair (40% works)",
    item_uid: str = "",
) -> EquippedWeapon:
    return EquippedWeapon(
        id="slug-thrower",
        name="Slug Thrower",
        weapon_class=10,
        damage_dice="2d6",
        range_m=30,
        is_ranged=True,
        is_powered=True,
        shots_remaining=shots_remaining,
        max_shots=max_shots,
        notes=f"{condition_label} · Riot pistol",
        condition_label=condition_label,
        item_uid=item_uid,
    )


def _deploy_away_from_haven(client: TestClient, char_id: str, *, seed: int = 101) -> dict[str, Any]:
    start_resp = client.post(
        "/api/expedition/start",
        json={"char_id": char_id, "seed": seed},
    )
    assert start_resp.status_code == 200, start_resp.text
    exp = start_resp.json()["expedition"]
    target_hex = next(
        h
        for h in exp["hexes"]
        if (h["q"], h["r"]) != (0, 0)
        and str(h.get("poi") or "").lower() != "settlement"
        and abs(h["q"]) <= 1
        and abs(h["r"]) <= 1
        and abs(h["q"] + h["r"]) <= 1
    )
    travel_resp = client.post(
        "/api/expedition/travel",
        json={
            "char_id": char_id,
            "target_q": target_hex["q"],
            "target_r": target_hex["r"],
            "seed": seed + 1,
        },
    )
    assert travel_resp.status_code == 200, travel_resp.text
    return travel_resp.json()


# ---------------------------------------------------------------------------
# 1. Lossless Unequip Stowing & AC Recalculation (Engine + REST API + Reload)
# ---------------------------------------------------------------------------


def test_unequip_weapon_armor_and_shield_stows_safely_and_persists_ac(
    isolated_env: tuple[TestClient, CharacterStore],
    game_data: GameData,
) -> None:
    client, _ = isolated_env
    armor = EquippedArmor(
        id="plastic-armor",
        name="Plastic Armor (Unpowered)",
        base_ac=3,
        is_powered=False,
        condition_label="Condition: Good (60% works)",
        notes="Condition: Good (60% works)",
    )
    weapon = EquippedWeapon(
        id="long-sword",
        name="Long Sword",
        weapon_class=3,
        damage_dice="1d8",
        is_ranged=False,
        is_powered=False,
        notes="Balanced blade",
    )

    # Engine check
    base_sheet = _make_explorer(
        equipped_weapons=[weapon],
        equipped_armor=armor,
        equipped_shield=True,
    )
    assert base_sheet.armor_class == 2
    after_w = equip_item_on_character(base_sheet, game_data, item_id="long-sword", action="unequip_weapon")
    assert after_w.equipped_weapons == []
    assert any(i.name == "Long Sword" for i in after_w.inventory)
    after_a = equip_item_on_character(after_w, game_data, item_id=None, action="unequip_armor")
    assert after_a.equipped_armor is None
    assert after_a.armor_class == 9  # 10 - 1 for shield
    assert any(i.name == "Plastic Armor (Unpowered)" for i in after_a.inventory)
    after_s = equip_item_on_character(after_a, game_data, item_id=None, action="unequip_shield")
    assert after_s.equipped_shield is False
    assert after_s.armor_class == 10
    assert any(i.name == "Shield" for i in after_s.inventory)

    # REST API + reload check
    saved = _save_explorer(client, base_sheet)
    char_id = saved["id"]
    wpn_uid = saved["equipped_weapons"][0]["item_uid"]
    arm_uid = saved["equipped_armor"]["item_uid"]

    r_wpn = client.post(
        "/api/combat/equip",
        json={
            "char_id": char_id,
            "action": "unequip_weapon",
            "item_id": "long-sword",
            "item_uid": wpn_uid,
            "expected_revision": saved["inventory_revision"],
        },
    )
    assert r_wpn.status_code == 200, r_wpn.text
    rev = r_wpn.json()["inventory_revision"]

    r_arm = client.post(
        "/api/combat/equip",
        json={
            "char_id": char_id,
            "action": "unequip_armor",
            "expected_revision": rev,
        },
    )
    assert r_arm.status_code == 200, r_arm.text
    assert r_arm.json()["armor_class"] == 9
    rev = r_arm.json()["inventory_revision"]

    r_shd = client.post(
        "/api/combat/equip",
        json={
            "char_id": char_id,
            "action": "unequip_shield",
            "expected_revision": rev,
        },
    )
    assert r_shd.status_code == 200, r_shd.text
    assert r_shd.json()["armor_class"] == 10

    reloaded = client.get(f"/api/characters/{char_id}")
    assert reloaded.status_code == 200
    body = reloaded.json()
    assert body["equipped_weapons"] == []
    assert body["equipped_armor"] is None
    assert body["equipped_shield"] is False
    assert body["armor_class"] == 10
    inv_by_name = {i["name"]: i for i in body["inventory"]}
    assert set(inv_by_name.keys()) == {"Long Sword", "Plastic Armor (Unpowered)", "Shield"}
    assert inv_by_name["Long Sword"]["item_uid"] == wpn_uid
    assert inv_by_name["Plastic Armor (Unpowered)"]["item_uid"] == arm_uid
    assert inv_by_name["Plastic Armor (Unpowered)"]["item_condition"] == "Condition: Good (60% works)"


# ---------------------------------------------------------------------------
# 2. Weapon Ammo & Condition Preservation Across Swaps
# ---------------------------------------------------------------------------


def test_slug_thrower_ammo_and_condition_preserved_across_unequip_and_swap(
    isolated_env: tuple[TestClient, CharacterStore],
) -> None:
    client, _ = isolated_env
    explorer = _save_explorer(
        client,
        _make_explorer(
            name="Riot Marksman",
            equipped_weapons=[
                _make_slug_thrower_weapon(
                    shots_remaining=12,
                    max_shots=75,
                    condition_label="Condition: Poor (20% works)",
                )
            ],
            inventory=[
                InventoryItem(
                    name="Slug Thrower",
                    quantity=1,
                    catalog_id="slug-thrower",
                    shots_remaining=75,
                    max_shots=75,
                    item_condition="Condition: Good (60% works)",
                    notes="Shots: 75/75 · Condition: Good (60% works)",
                )
            ],
        ),
    )
    char_id = explorer["id"]
    first_uid = explorer["equipped_weapons"][0]["item_uid"]
    spare_uid = explorer["inventory"][0]["item_uid"]

    # Unequip partially spent (12/75) Slug Thrower -> two separate pack slots, exact shots preserved
    un_resp = client.post(
        "/api/combat/equip",
        json={
            "char_id": char_id,
            "action": "unequip_weapon",
            "item_id": "slug-thrower",
            "item_uid": first_uid,
            "expected_revision": explorer["inventory_revision"],
        },
    )
    assert un_resp.status_code == 200, un_resp.text
    after_un = un_resp.json()
    assert len(after_un["inventory"]) == 2
    by_uid = {i["item_uid"]: i for i in after_un["inventory"]}
    assert by_uid[first_uid]["shots_remaining"] == 12
    assert by_uid[first_uid]["max_shots"] == 75
    assert "Shots: 12/75" in by_uid[first_uid]["notes"]
    assert by_uid[first_uid]["item_condition"] == "Condition: Poor (20% works)"
    assert by_uid[spare_uid]["shots_remaining"] == 75
    assert by_uid[spare_uid]["max_shots"] == 75

    # Re-equip depleted (0/75) test: set shots to 0 via PUT, unequip, swap with 75/75 spare, swap back
    empty_weapon = _make_slug_thrower_weapon(
        shots_remaining=0,
        max_shots=75,
        condition_label="Condition: Poor (20% works)",
        item_uid=first_uid,
    )
    put_resp = client.put(
        f"/api/characters/{char_id}",
        json={
            "equipped_weapons": [empty_weapon.model_dump(mode="json")],
            "inventory": [by_uid[spare_uid]],
        },
    )
    assert put_resp.status_code == 200, put_resp.text
    cur = put_resp.json()

    # Swap equipped 0/75 Slug Thrower with pack 75/75 spare via /api/combat/equip-inventory
    swap_resp = client.post(
        "/api/combat/equip-inventory",
        json={
            "char_id": char_id,
            "item_uid": spare_uid,
            "expected_revision": cur["inventory_revision"],
        },
    )
    assert swap_resp.status_code == 200, swap_resp.text
    swap_char = swap_resp.json()["character"]
    assert swap_char["equipped_weapons"][0]["item_uid"] == spare_uid
    assert swap_char["equipped_weapons"][0]["shots_remaining"] == 75
    assert swap_char["equipped_weapons"][0]["max_shots"] == 75
    assert len(swap_char["inventory"]) == 1
    stowed_empty = swap_char["inventory"][0]
    assert stowed_empty["item_uid"] == first_uid
    assert stowed_empty["shots_remaining"] == 0
    assert stowed_empty["max_shots"] == 75
    assert "Shots: 0/75" in stowed_empty["notes"]

    # Re-equipping the empty Slug Thrower restores 0/75 (never 75/75!) and stows 75/75 spare
    swap_back = client.post(
        "/api/combat/equip-inventory",
        json={
            "char_id": char_id,
            "item_uid": first_uid,
            "expected_revision": swap_char["inventory_revision"],
        },
    )
    assert swap_back.status_code == 200, swap_back.text
    back_char = swap_back.json()["character"]
    assert back_char["equipped_weapons"][0]["item_uid"] == first_uid
    assert back_char["equipped_weapons"][0]["shots_remaining"] == 0
    assert back_char["equipped_weapons"][0]["max_shots"] == 75
    assert len(back_char["inventory"]) == 1
    assert back_char["inventory"][0]["item_uid"] == spare_uid
    assert back_char["inventory"][0]["shots_remaining"] == 75

    # Buying/equipping another Slug Thrower via /api/combat/equip stows the empty one at 0/75
    re_equip_resp = client.post(
        "/api/combat/equip",
        json={
            "char_id": char_id,
            "action": "equip_weapon",
            "item_id": "slug-thrower",
            "expected_revision": back_char["inventory_revision"],
        },
    )
    assert re_equip_resp.status_code == 200, re_equip_resp.text
    final_char = re_equip_resp.json()
    assert len(final_char["inventory"]) == 2
    final_by_uid = {i["item_uid"]: i for i in final_char["inventory"]}
    assert final_by_uid[first_uid]["shots_remaining"] == 0
    assert final_by_uid[first_uid]["max_shots"] == 75
    assert "Shots: 0/75" in final_by_uid[first_uid]["notes"]
    assert final_by_uid[spare_uid]["shots_remaining"] == 75


# ---------------------------------------------------------------------------
# 3. Combat Quick-Equip (/api/combat/use-inventory) & Usable Inventory Listing
# ---------------------------------------------------------------------------


def test_combat_quick_equip_preserves_weapon_shots_armor_and_shield_and_no_collapse(
    isolated_env: tuple[TestClient, CharacterStore],
    game_data: GameData,
) -> None:
    client, _ = isolated_env
    explorer = _save_explorer(
        client,
        _make_explorer(
            name="Arena Quartermaster",
            equipped_weapons=[
                _make_slug_thrower_weapon(
                    shots_remaining=0,
                    max_shots=75,
                    condition_label="Condition: Poor (20% works)",
                )
            ],
            equipped_armor=EquippedArmor(
                id="cured-hide-armor",
                name="Cured Hide / Plant Fiber Armor",
                base_ac=6,
                condition_label="Condition: Fair (40% works)",
                notes="Condition: Fair (40% works)",
            ),
            equipped_shield=True,
            inventory=[
                InventoryItem(
                    name="Slug Thrower",
                    quantity=1,
                    catalog_id="slug-thrower",
                    shots_remaining=19,
                    max_shots=75,
                    item_condition="Condition: Good (60% works)",
                    notes="Shots: 19/75 · Condition: Good (60% works)",
                ),
                InventoryItem(
                    name="Slug Thrower",
                    quantity=1,
                    catalog_id="slug-thrower",
                    shots_remaining=75,
                    max_shots=75,
                    item_condition="Condition: Good (60% works)",
                    notes="Shots: 75/75 · Condition: Good (60% works)",
                ),
                InventoryItem(
                    name="Plastic Armor (Unpowered)",
                    quantity=1,
                    catalog_id="plastic-armor",
                    item_condition="Condition: Excellent (80% works)",
                    notes="Condition: Excellent (80% works)",
                ),
                InventoryItem(
                    name="Shield",
                    quantity=1,
                    catalog_id="shield",
                    notes="Spare duralloy buckler",
                ),
            ],
        ),
    )
    char_id = explorer["id"]
    empty_wpn_uid = explorer["equipped_weapons"][0]["item_uid"]
    old_arm_uid = explorer["equipped_armor"]["item_uid"]
    spare_19_uid = explorer["inventory"][0]["item_uid"]
    spare_75_uid = explorer["inventory"][1]["item_uid"]
    plastic_uid = explorer["inventory"][2]["item_uid"]
    shield_uid = explorer["inventory"][3]["item_uid"]

    # Direct engine check: get_usable_combat_inventory keeps both Slug Throwers separate with UIDs
    sheet = CharacterSheet.model_validate(explorer)
    usable = get_usable_combat_inventory(sheet, game_data)
    slug_entries = [u for u in usable if u["catalog_id"] == "slug-thrower"]
    assert len(slug_entries) == 2
    assert {u["item_uid"] for u in slug_entries} == {spare_19_uid, spare_75_uid}
    assert {u["shots_remaining"] for u in slug_entries} == {19, 75}
    assert all(u["max_shots"] == 75 for u in slug_entries)

    # 1. Quick-equip 19/75 Slug Thrower -> stows 0/75 Slug Thrower safely
    r_wpn = client.post(
        "/api/combat/use-inventory",
        json={
            "char_id": char_id,
            "item_uid": spare_19_uid,
            "expected_revision": explorer["inventory_revision"],
            "save_changes": True,
        },
    )
    assert r_wpn.status_code == 200, r_wpn.text
    ch1 = r_wpn.json()["character"]
    assert ch1["equipped_weapons"][0]["item_uid"] == spare_19_uid
    assert ch1["equipped_weapons"][0]["shots_remaining"] == 19
    assert ch1["equipped_weapons"][0]["condition_label"] == "Condition: Good (60% works)"
    inv1_by_uid = {i["item_uid"]: i for i in ch1["inventory"]}
    assert inv1_by_uid[empty_wpn_uid]["shots_remaining"] == 0
    assert inv1_by_uid[empty_wpn_uid]["max_shots"] == 75
    assert "Shots: 0/75" in inv1_by_uid[empty_wpn_uid]["notes"]
    assert inv1_by_uid[spare_75_uid]["shots_remaining"] == 75

    # 2. Quick-equip Plastic Armor -> preserves condition and stows Cured Hide Armor
    r_arm = client.post(
        "/api/combat/use-inventory",
        json={
            "char_id": char_id,
            "item_uid": plastic_uid,
            "expected_revision": ch1["inventory_revision"],
            "save_changes": True,
        },
    )
    assert r_arm.status_code == 200, r_arm.text
    ch2 = r_arm.json()["character"]
    assert ch2["equipped_armor"]["id"] == "plastic-armor"
    assert ch2["equipped_armor"]["condition_label"] == "Condition: Excellent (80% works)"
    inv2_by_uid = {i["item_uid"]: i for i in ch2["inventory"]}
    assert old_arm_uid in inv2_by_uid
    assert inv2_by_uid[old_arm_uid]["name"] == "Cured Hide / Plant Fiber Armor"
    assert inv2_by_uid[old_arm_uid]["item_condition"] == "Condition: Fair (40% works)"

    # 3. Quick-equip Shield while already shielded -> stows previous Shield instead of losing it
    r_shd = client.post(
        "/api/combat/use-inventory",
        json={
            "char_id": char_id,
            "item_uid": shield_uid,
            "expected_revision": ch2["inventory_revision"],
            "save_changes": True,
        },
    )
    assert r_shd.status_code == 200, r_shd.text
    ch3 = r_shd.json()["character"]
    assert ch3["equipped_shield"] is True
    assert sum(i["quantity"] for i in ch3["inventory"] if i["name"] == "Shield") == 1


# ---------------------------------------------------------------------------
# 4. HTTP 409 Conflict Protection Against Stale Double-Sells & Mutations
# ---------------------------------------------------------------------------


def test_stale_inventory_returns_409_across_trade_equip_combat_and_claim(
    isolated_env: tuple[TestClient, CharacterStore],
) -> None:
    client, _ = isolated_env
    explorer = _save_explorer(
        client,
        _make_explorer(
            name="Double-Tab Seller",
            domars=100,
            inventory=[
                InventoryItem(name="Rope", quantity=1, notes="Coil of hemp rope"),
                InventoryItem(
                    name="Fusion Rifle",
                    quantity=1,
                    catalog_id="fusion-rifle",
                    item_condition="Condition: Fair (40% works)",
                    notes="Chart C · Condition: Fair (40% works)",
                ),
                InventoryItem(
                    name="Unidentified Ancient Relic (Chart A, d100=11)",
                    quantity=1,
                    notes="Condition: Good (60% works)",
                    relic_artifact_id="laser-pistol",
                    relic_condition="Good",
                    relic_chart="A",
                    relic_examined=True,
                ),
            ],
            equipped_weapons=[
                _make_slug_thrower_weapon(shots_remaining=50, max_shots=75),
            ],
        ),
    )
    char_id = explorer["id"]
    init_rev = explorer["inventory_revision"]
    rope_uid = explorer["inventory"][0]["item_uid"]
    fusion_uid = explorer["inventory"][1]["item_uid"]
    relic_uid = explorer["inventory"][2]["item_uid"]
    equipped_uid = explorer["equipped_weapons"][0]["item_uid"]

    # Two identical sell_inventory requests targeting Rope's UID & initial revision
    sell_payload = {
        "char_id": char_id,
        "action": "sell_inventory",
        "item_uid": rope_uid,
        "inventory_index": 0,
        "expected_revision": init_rev,
        "quantity": 1,
    }
    first_sell = client.post("/api/artifacts/trade", json=sell_payload)
    assert first_sell.status_code == 200, first_sell.text
    assert first_sell.json()["domars_delta"] == 5
    assert first_sell.json()["new_domars"] == 105
    new_rev = first_sell.json()["character"]["inventory_revision"]
    assert new_rev > init_rev

    second_sell = client.post("/api/artifacts/trade", json=sell_payload)
    assert second_sell.status_code == 409, second_sell.text

    # Raw stale inventory_index=0 (without item_uid) with old expected_revision -> 409!
    raw_stale_sell = client.post(
        "/api/artifacts/trade",
        json={
            "char_id": char_id,
            "action": "sell_inventory",
            "inventory_index": 0,
            "expected_revision": init_rev,
            "quantity": 1,
        },
    )
    assert raw_stale_sell.status_code == 409, raw_stale_sell.text

    # Stale repair_inventory -> 409
    stale_repair = client.post(
        "/api/artifacts/trade",
        json={
            "char_id": char_id,
            "action": "repair_inventory",
            "item_uid": fusion_uid,
            "expected_revision": init_rev,
        },
    )
    assert stale_repair.status_code == 409, stale_repair.text

    # Stale /api/combat/equip-inventory -> 409
    stale_eq_inv = client.post(
        "/api/combat/equip-inventory",
        json={
            "char_id": char_id,
            "item_uid": fusion_uid,
            "expected_revision": init_rev,
        },
    )
    assert stale_eq_inv.status_code == 409, stale_eq_inv.text

    # Stale /api/combat/use-inventory -> 409
    stale_use_inv = client.post(
        "/api/combat/use-inventory",
        json={
            "char_id": char_id,
            "item_uid": fusion_uid,
            "expected_revision": init_rev,
            "save_changes": True,
        },
    )
    assert stale_use_inv.status_code == 409, stale_use_inv.text

    # Stale /api/combat/equip (both stale expected_revision and bogus item_uid) -> 409
    stale_unequip_rev = client.post(
        "/api/combat/equip",
        json={
            "char_id": char_id,
            "action": "unequip_weapon",
            "item_id": "slug-thrower",
            "item_uid": equipped_uid,
            "expected_revision": init_rev,
        },
    )
    assert stale_unequip_rev.status_code == 409, stale_unequip_rev.text

    stale_unequip_uid = client.post(
        "/api/combat/equip",
        json={
            "char_id": char_id,
            "action": "unequip_weapon",
            "item_id": "slug-thrower",
            "item_uid": "wpn-nonexistent-stale",
            "expected_revision": new_rev,
        },
    )
    assert stale_unequip_uid.status_code == 409, stale_unequip_uid.text

    # Stale /api/artifacts/claim-identified -> 409
    stale_claim = client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": char_id,
            "item_id_or_name": "laser-pistol",
            "condition": "Good",
            "action": "stash",
            "item_uid": relic_uid,
            "expected_revision": init_rev,
        },
    )
    assert stale_claim.status_code == 409, stale_claim.text

    # Verify Fusion Rifle and Domars stayed completely untouched
    reloaded = client.get(f"/api/characters/{char_id}").json()
    assert reloaded["domars"] == 105
    assert any(i["item_uid"] == fusion_uid and i["name"] == "Fusion Rifle" for i in reloaded["inventory"])
    assert any(i["item_uid"] == relic_uid for i in reloaded["inventory"])


# ---------------------------------------------------------------------------
# 5. Trading Post & Paid Outfitter Haven Location Lock
# ---------------------------------------------------------------------------


def test_trading_post_and_paid_outfitter_locked_away_from_haven(
    isolated_env: tuple[TestClient, CharacterStore],
) -> None:
    client, _ = isolated_env
    explorer = _save_explorer(
        client,
        _make_explorer(
            name="Distant Scout",
            domars=500,
            gold=10,
            inventory=[
                InventoryItem(
                    name="Laser Pistol",
                    quantity=1,
                    catalog_id="laser-pistol",
                    item_condition="Condition: Fair (40% works)",
                    notes="Chart A · Condition: Fair (40% works)",
                ),
                InventoryItem(
                    name="Unidentified Ancient Relic (Chart A, d100=25)",
                    quantity=1,
                    notes="Condition: Good (60% works)",
                    relic_artifact_id="slug-thrower",
                    relic_condition="Good",
                    relic_chart="A",
                    relic_examined=True,
                ),
            ],
        ),
    )
    char_id = explorer["id"]
    pistol_uid = explorer["inventory"][0]["item_uid"]
    relic_uid = explorer["inventory"][1]["item_uid"]

    _deploy_away_from_haven(client, char_id, seed=202)

    # All 5 /api/artifacts/trade actions rejected with HTTP 400
    for trade_body in (
        {"char_id": char_id, "action": "buy_common", "item_name": "Shield", "quantity": 1},
        {"char_id": char_id, "action": "buy_artifact", "item_name": "laser-pistol", "quantity": 1},
        {"char_id": char_id, "action": "sell_inventory", "item_uid": pistol_uid, "quantity": 1},
        {"char_id": char_id, "action": "repair_inventory", "item_uid": pistol_uid},
        {"char_id": char_id, "action": "convert_gold", "quantity": 1},
    ):
        resp = client.post("/api/artifacts/trade", json=trade_body)
        assert resp.status_code == 400, f"{trade_body['action']} should fail away from Haven: {resp.text}"

    # Paid outfitter buy rejected with HTTP 400
    paid_buy = client.post(
        "/api/combat/equip",
        json={
            "char_id": char_id,
            "action": "equip_weapon",
            "item_id": "dagger",
            "spend_domars": True,
        },
    )
    assert paid_buy.status_code == 400, paid_buy.text

    # Claiming identified relic with action="sell" rejected with HTTP 400
    sell_claim = client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": char_id,
            "item_id_or_name": "slug-thrower",
            "condition": "Good",
            "action": "sell",
            "item_uid": relic_uid,
        },
    )
    assert sell_claim.status_code == 400, sell_claim.text

    # Field equipping owned gear & unequipping still succeed away from Haven
    eq_owned = client.post(
        "/api/combat/equip-inventory",
        json={"char_id": char_id, "item_uid": pistol_uid},
    )
    assert eq_owned.status_code == 200, eq_owned.text
    wpn_uid = eq_owned.json()["character"]["equipped_weapons"][0]["item_uid"]
    uneq_free = client.post(
        "/api/combat/equip",
        json={
            "char_id": char_id,
            "action": "unequip_weapon",
            "item_id": "laser-pistol",
            "item_uid": wpn_uid,
            "spend_domars": False,
        },
    )
    assert uneq_free.status_code == 200, uneq_free.text

    # Claiming examined relic via stash succeeds in the field
    stash_claim = client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": char_id,
            "item_id_or_name": "slug-thrower",
            "condition": "Good",
            "action": "stash",
            "item_uid": relic_uid,
        },
    )
    assert stash_claim.status_code == 200, stash_claim.text

    # referee_override=True bypasses the location lock cleanly
    override_gold = client.post(
        "/api/artifacts/trade",
        json={"char_id": char_id, "action": "convert_gold", "quantity": 1, "referee_override": True},
    )
    assert override_gold.status_code == 200, override_gold.text

    # Returning to Haven (0, 0) re-enables normal trading (clear any random encounter on the hex first)
    cur_state = client.get(f"/api/expedition/{char_id}").json()["expedition"]
    if cur_state.get("pending_event") and not cur_state["pending_event"].get("resolved"):
        cur_state["pending_event"] = None
        clear_resp = client.put(
            f"/api/characters/{char_id}",
            json={"expedition_state": cur_state},
        )
        assert clear_resp.status_code == 200, clear_resp.text
    return_resp = client.post(
        "/api/expedition/travel",
        json={"char_id": char_id, "target_q": 0, "target_r": 0, "seed": 209},
    )
    assert return_resp.status_code == 200, return_resp.text
    home_gold = client.post(
        "/api/artifacts/trade",
        json={"char_id": char_id, "action": "convert_gold", "quantity": 1},
    )
    assert home_gold.status_code == 200, home_gold.text


# ---------------------------------------------------------------------------
# 6. Currency Cap Enforcement & Unreadable-Save Prevention
# ---------------------------------------------------------------------------


def test_currency_cap_blocks_overflow_and_keeps_character_readable(
    isolated_env: tuple[TestClient, CharacterStore],
) -> None:
    client, store = isolated_env
    explorer = _save_explorer(
        client,
        _make_explorer(
            name="Gilded Scavenger",
            domars=MAX_CURRENCY_VALUE,
            gold=10,
            inventory=[
                InventoryItem(name="Rope", quantity=1, notes="Coil of rope"),
                InventoryItem(
                    name="Unidentified Ancient Relic (Chart A, d100=40)",
                    quantity=1,
                    notes="Condition: Good (60% works)",
                    relic_artifact_id="laser-pistol",
                    relic_condition="Good",
                    relic_chart="A",
                    relic_examined=True,
                ),
            ],
        ),
    )
    char_id = explorer["id"]
    rope_uid = explorer["inventory"][0]["item_uid"]
    relic_uid = explorer["inventory"][1]["item_uid"]

    r_gold = client.post(
        "/api/artifacts/trade",
        json={"char_id": char_id, "action": "convert_gold", "quantity": 1},
    )
    assert r_gold.status_code == 400, r_gold.text

    r_sell = client.post(
        "/api/artifacts/trade",
        json={"char_id": char_id, "action": "sell_inventory", "item_uid": rope_uid, "quantity": 1},
    )
    assert r_sell.status_code == 400, r_sell.text

    r_claim_sell = client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": char_id,
            "item_id_or_name": "laser-pistol",
            "condition": "Good",
            "action": "sell",
            "item_uid": relic_uid,
        },
    )
    assert r_claim_sell.status_code == 400, r_claim_sell.text

    # Character remains readable and listed
    detail = client.get(f"/api/characters/{char_id}")
    assert detail.status_code == 200
    assert detail.json()["domars"] == MAX_CURRENCY_VALUE
    assert detail.json()["gold"] == 10
    roster = client.get("/api/characters")
    assert roster.status_code == 200
    assert any(c["id"] == char_id for c in roster.json())

    # Direct CharacterStore.save_character rejects overflow and preserves on-disk JSON
    loaded = store.get_character(char_id)
    assert loaded is not None
    corrupted = loaded.model_copy(update={"domars": MAX_CURRENCY_VALUE + 5})
    with pytest.raises(ValueError, match="validation failed"):
        store.save_character(corrupted)

    after_failed_save = client.get(f"/api/characters/{char_id}")
    assert after_failed_save.status_code == 200
    assert after_failed_save.json()["domars"] == MAX_CURRENCY_VALUE


# ---------------------------------------------------------------------------
# 7. Server-Side Relic Examination Gate Before Claiming
# ---------------------------------------------------------------------------


def test_claim_identified_requires_server_verified_terminal_examination(
    isolated_env: tuple[TestClient, CharacterStore],
) -> None:
    client, _ = isolated_env
    explorer = _save_explorer(
        client,
        _make_explorer(
            name="Impatient Tinker",
            intelligence=10,
            xp=0,
            inventory=[
                InventoryItem(
                    name="Unidentified Ancient Relic (Chart B, d100=70)",
                    quantity=1,
                    notes="Condition: Fair (40% works)",
                    relic_artifact_id="powered-battle-armor",
                    relic_condition="Fair",
                    relic_chart="B",
                    relic_examined=False,
                ),
                InventoryItem(
                    name="Unidentified Ancient Relic (Chart A, d100=22)",
                    quantity=1,
                    notes="Condition: Good (60% works)",
                    relic_artifact_id="laser-pistol",
                    relic_condition="Good",
                    relic_chart="A",
                    relic_examined=False,
                ),
            ],
            mental_mutations=[
                MutationEntry(
                    name="Molecular Understanding",
                    category=MutationCategory.MENTAL,
                    is_defect=False,
                )
            ],
        ),
    )
    char_id = explorer["id"]
    b_uid = explorer["inventory"][0]["item_uid"]
    a_uid = explorer["inventory"][1]["item_uid"]

    # 1. Direct claim before examination -> HTTP 400, 0 XP, relic intact
    early_claim = client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": char_id,
            "item_id_or_name": "powered-battle-armor",
            "condition": "Fair",
            "action": "stash",
            "item_uid": b_uid,
        },
    )
    assert early_claim.status_code == 400, early_claim.text
    check1 = client.get(f"/api/characters/{char_id}").json()
    assert check1["xp"] == 0
    assert any(i["item_uid"] == b_uid for i in check1["inventory"])

    # 2. inspect-relic alone does NOT unlock claim-identified
    inspect_resp = client.post(
        "/api/artifacts/inspect-relic",
        json={"char_id": char_id, "item_uid": b_uid},
    )
    assert inspect_resp.status_code == 200, inspect_resp.text
    after_inspect_claim = client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": char_id,
            "item_id_or_name": "powered-battle-armor",
            "condition": "Fair",
            "action": "stash",
            "item_uid": b_uid,
        },
    )
    assert after_inspect_claim.status_code == 400, after_inspect_claim.text

    # 3. Non-terminal examine/step still blocks claim-identified
    non_terminal_seen = False
    for seed in range(1, 30):
        step_resp = client.post(
            "/api/artifacts/examine/step",
            json={
                "char_id": char_id,
                "item_uid": b_uid,
                "chart_id": "B",
                "current_node": "A",
                "in_score": 10,
                "seed": seed,
            },
        )
        assert step_resp.status_code == 200, step_resp.text
        if not step_resp.json()["terminal"]:
            non_terminal_seen = True
            break
    assert non_terminal_seen
    mid_claim = client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": char_id,
            "item_id_or_name": "powered-battle-armor",
            "condition": "Fair",
            "action": "stash",
            "item_uid": b_uid,
        },
    )
    assert mid_claim.status_code == 400, mid_claim.text

    # 4. Completing Chart A to terminal F marks relic_examined=True on disk, unlocking claim & XP
    term_step = client.post(
        "/api/artifacts/examine/step",
        json={
            "char_id": char_id,
            "item_uid": a_uid,
            "chart_id": "A",
            "current_node": "A",
            "in_score": 10,
            "seed": 5,
        },
    )
    assert term_step.status_code == 200, term_step.text
    assert term_step.json()["terminal"] is True
    assert term_step.json()["outcome"] == "figured_out"

    disk_sheet = client.get(f"/api/characters/{char_id}").json()
    slot_a = next(i for i in disk_sheet["inventory"] if i["item_uid"] == a_uid)
    assert slot_a["relic_examined"] is True

    legit_claim = client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": char_id,
            "item_id_or_name": "laser-pistol",
            "condition": "Good",
            "action": "stash",
            "item_uid": a_uid,
        },
    )
    assert legit_claim.status_code == 200, legit_claim.text
    assert legit_claim.json()["xp_awarded"] == 1000
    assert legit_claim.json()["character"]["xp"] == 1000

    # 5. referee_override=True bypasses examination gate cleanly
    override_claim = client.post(
        "/api/artifacts/claim-identified",
        json={
            "char_id": char_id,
            "item_id_or_name": "powered-battle-armor",
            "condition": "Fair",
            "action": "stash",
            "item_uid": b_uid,
            "referee_override": True,
        },
    )
    assert override_claim.status_code == 200, override_claim.text
