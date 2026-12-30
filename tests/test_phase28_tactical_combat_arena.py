"""Phase 28 automated tests: Tactical Combat Arena engine, endpoints, and legacy parity."""

from __future__ import annotations

import copy
import random
from pathlib import Path

from fastapi.testclient import TestClient

from app.engine.characters import (
    Attributes,
    CharacterSheet,
    CharacterType,
    DerivedModifiers,
    EquippedWeapon,
    MutationCategory,
    MutationEntry,
)
from app.engine.combat import (
    parse_creature_combat_profile,
    resolve_monster_turn,
    resolve_player_mental_attack,
    resolve_player_weapon_attack,
)
from app.engine.combat_tactics import (
    MANEUVER_SPECS,
    RANGE_BANDS,
    TERRAIN_PROP_CATALOG,
    build_tactical_arena_context,
    compute_monster_range_modifiers,
    compute_weapon_range_modifiers,
)
from app.engine.creatures import get_creature
from app.engine.data_store import load_game_data


def _make_explorer(
    *,
    dx: int = 12,
    ps: int = 12,
    ms: int = 12,
    cn: int = 12,
    ac: int = 6,
    hp: int = 30,
    mental_mutations: list[MutationEntry] | None = None,
) -> CharacterSheet:
    return CharacterSheet(
        name="Tactical Scout",
        character_type=CharacterType.HUMANOID,
        attributes=Attributes(
            mental_strength=ms,
            intelligence=12,
            dexterity=dx,
            charisma=10,
            constitution=cn,
            physical_strength=ps,
        ),
        modifiers=DerivedModifiers(dx_to_hit_mod=0, ps_damage_mod=0),
        max_hp=hp,
        current_hp=hp,
        armor_class=ac,
        mental_mutations=mental_mutations or [],
    )


def _melee_sword() -> EquippedWeapon:
    return EquippedWeapon(
        id="long-sword",
        name="Long Sword",
        weapon_class=6,
        damage_dice="1d8",
        is_ranged=False,
        is_powered=False,
    )


def _ranged_rifle() -> EquippedWeapon:
    return EquippedWeapon(
        id="mark-vii-blaster-rifle",
        name="Mark VII Blaster Rifle",
        weapon_class=10,
        damage_dice="3d6",
        range_m=60,
        is_ranged=True,
        is_powered=True,
        shots_remaining=10,
        max_shots=10,
    )


def _ranged_pistol() -> EquippedWeapon:
    return EquippedWeapon(
        id="slug-pistol",
        name="Slug Pistol",
        weapon_class=7,
        damage_dice="1d8",
        range_m=20,
        is_ranged=True,
        is_powered=False,
        shots_remaining=6,
        max_shots=6,
    )


# ---------------------------------------------------------------------------
# 1. Tactical Arena Context & Terrain Prop Catalog
# ---------------------------------------------------------------------------


def test_build_tactical_arena_context_all_biomes_and_vault_roles() -> None:
    expected_biomes = {
        "vault",
        "ruins",
        "radioactive_zones",
        "forest",
        "water_areas",
        "desert",
        "mountains",
        "clear",
    }
    assert set(TERRAIN_PROP_CATALOG.keys()) == expected_biomes

    seen_kinds: set[str] = set()
    seen_ids: set[str] = set()
    for biome in expected_biomes:
        ctx = build_tactical_arena_context(
            terrain=biome,
            weather_id="dust_storm",
            scene_image="/assets/images/scenes/example.webp",
            rng=random.Random(42),
        )
        assert ctx["terrain_key"] == biome
        assert ctx["range_band"] in RANGE_BANDS
        assert [b["id"] for b in ctx["range_bands"]] == list(RANGE_BANDS)
        assert {m["id"] for m in ctx["maneuvers"]} == set(MANEUVER_SPECS.keys())
        props = ctx["terrain_props"]
        assert len(props) == 2
        assert props[0]["id"] != props[1]["id"]
        for prop in props:
            assert prop["used"] is False
            assert prop["id"] not in seen_ids
            seen_ids.add(prop["id"])
            seen_kinds.add(prop["kind"])

    assert seen_kinds == {"damage_aoe", "damage_single", "cover", "blind"}

    # Mutating returned props must not mutate the catalog
    mutated = build_tactical_arena_context(terrain="vault", is_vault_delve=True, vault_room_role="entry")
    mutated["terrain_props"][0]["used"] = True
    fresh = build_tactical_arena_context(terrain="vault", is_vault_delve=True, vault_room_role="entry")
    assert fresh["terrain_props"][0]["used"] is False

    # Opening band rules by Vault room role and biome
    assert build_tactical_arena_context(is_vault_delve=True, vault_room_role="entry")["range_band"] == "melee"
    assert build_tactical_arena_context(is_vault_delve=True, vault_room_role="core")["range_band"] == "melee"
    assert build_tactical_arena_context(is_vault_delve=True, vault_room_role="corridor")["range_band"] == "mid"
    assert build_tactical_arena_context(is_vault_delve=True, vault_room_role="auxiliary")["range_band"] == "mid"
    assert build_tactical_arena_context(terrain="ruins")["range_band"] == "mid"
    assert build_tactical_arena_context(terrain="forest")["range_band"] == "mid"

    open_bands = {
        build_tactical_arena_context(terrain="clear", rng=random.Random(seed))["range_band"]
        for seed in range(25)
    }
    assert open_bands == {"mid", "long"}


# ---------------------------------------------------------------------------
# 2. Weapon & Monster Range Modifiers + Legacy None Parity
# ---------------------------------------------------------------------------


def test_compute_weapon_range_modifiers_melee_ranged_and_legacy_none() -> None:
    sword = _melee_sword()
    rifle = _ranged_rifle()
    pistol = _ranged_pistol()

    # Legacy None parity
    assert compute_weapon_range_modifiers(sword, None) == {
        "hit_mod": 0,
        "closed_to_band": None,
        "note": None,
    }
    assert compute_weapon_range_modifiers(rifle, None) == {
        "hit_mod": 0,
        "closed_to_band": None,
        "note": None,
    }

    # Melee weapon auto-lunge closing
    assert compute_weapon_range_modifiers(sword, "melee")["hit_mod"] == 0
    assert compute_weapon_range_modifiers(sword, "melee")["closed_to_band"] is None

    mid_lunge = compute_weapon_range_modifiers(sword, "mid")
    assert mid_lunge["hit_mod"] == -1
    assert mid_lunge["closed_to_band"] == "melee"

    long_lunge = compute_weapon_range_modifiers(sword, "long")
    assert long_lunge["hit_mod"] == -2
    assert long_lunge["closed_to_band"] == "mid"

    # Longarm ranged weapon (range_m=60)
    assert compute_weapon_range_modifiers(rifle, "melee")["hit_mod"] == -1
    assert compute_weapon_range_modifiers(rifle, "mid")["hit_mod"] == 1
    assert compute_weapon_range_modifiers(rifle, "long")["hit_mod"] == 0

    # Short-range pistol (range_m=20)
    assert compute_weapon_range_modifiers(pistol, "melee")["hit_mod"] == 0
    assert compute_weapon_range_modifiers(pistol, "mid")["hit_mod"] == 1
    assert compute_weapon_range_modifiers(pistol, "long")["hit_mod"] == -2


def test_compute_monster_range_modifiers_melee_ranged_and_legacy_none() -> None:
    data = load_game_data(Path("data"))
    badder = get_creature(data, "badder")
    centisteed = get_creature(data, "centisteed")
    fen = get_creature(data, "fen")
    thinker = get_creature(data, "android-thinker")
    assert badder and centisteed and fen and thinker

    # Legacy None parity
    assert compute_monster_range_modifiers(badder, None) == {
        "hit_mod": 0,
        "new_band": None,
        "note": None,
    }

    # Pure melee creatures close distance with hit penalties (incl. regression guard for centisteed & fen)
    for melee_creature in (badder, centisteed, fen):
        prof = parse_creature_combat_profile(melee_creature)
        assert compute_monster_range_modifiers(melee_creature, "melee", profile=prof)["hit_mod"] == 0
        mid_mod = compute_monster_range_modifiers(melee_creature, "mid", profile=prof)
        assert mid_mod["hit_mod"] == -1
        assert mid_mod["new_band"] == "melee"
        long_mod = compute_monster_range_modifiers(melee_creature, "long", profile=prof)
        assert long_mod["hit_mod"] == -2
        assert long_mod["new_band"] == "mid"

    # Ranged creature stays put with zero penalty
    thinker_prof = parse_creature_combat_profile(thinker)
    assert compute_monster_range_modifiers(thinker, "mid", profile=thinker_prof) == {
        "hit_mod": 0,
        "new_band": "mid",
        "note": None,
    }
    assert compute_monster_range_modifiers(thinker, "long", profile=thinker_prof) == {
        "hit_mod": 0,
        "new_band": "long",
        "note": None,
    }


# ---------------------------------------------------------------------------
# 3. POST /api/combat/start
# ---------------------------------------------------------------------------


def test_api_start_combat_includes_tactical_arena_and_preserves_legacy_rolls(client: TestClient) -> None:
    legacy_resp = client.post(
        "/api/combat/start",
        json={"creature_slug": "badder", "seed": 1234},
    )
    assert legacy_resp.status_code == 200
    legacy = legacy_resp.json()
    assert "tactical_arena" in legacy
    assert legacy["tactical_arena"]["terrain_key"] == "clear"
    assert len(legacy["tactical_arena"]["terrain_props"]) == 2

    tactical_resp = client.post(
        "/api/combat/start",
        json={
            "creature_slug": "badder",
            "seed": 1234,
            "terrain": "ruins",
            "weather_id": "acid_drizzle",
            "scene_image": "/assets/images/scenes/ruins.webp",
            "is_vault_delve": True,
            "vault_room_role": "core",
        },
    )
    assert tactical_resp.status_code == 200
    tactical = tactical_resp.json()
    assert tactical["monsters"] == legacy["monsters"]
    assert tactical["initiative"] == legacy["initiative"]
    arena = tactical["tactical_arena"]
    assert arena["terrain_key"] == "vault"
    assert arena["range_band"] == "melee"
    assert arena["weather_id"] == "acid_drizzle"
    assert arena["scene_image"] == "/assets/images/scenes/ruins.webp"
    assert arena["is_vault_delve"] is True
    assert arena["vault_room_role"] == "core"


# ---------------------------------------------------------------------------
# 4. POST /api/combat/maneuver
# ---------------------------------------------------------------------------


def test_api_combat_maneuver_all_four_and_dx_fallback(client: TestClient) -> None:
    # Advance / Charge
    adv = client.post(
        "/api/combat/maneuver",
        json={"maneuver": "advance_charge", "range_band": "long", "terrain_label": "Ruins"},
    )
    assert adv.status_code == 200
    adv_data = adv.json()
    assert adv_data["new_range_band"] == "mid"
    assert adv_data["success"] is True
    assert adv_data["hit_bonus"] == 1
    assert adv_data["damage_bonus"] == 2
    assert adv_data["ac_penalty"] == 1
    assert adv_data["floating_chips"]

    # Take Cover
    cov = client.post(
        "/api/combat/maneuver",
        json={"maneuver": "take_cover", "range_band": "mid", "terrain_label": "Forest"},
    )
    assert cov.status_code == 200
    cov_data = cov.json()
    assert cov_data["new_range_band"] == "mid"
    assert cov_data["ac_bonus"] == 2
    assert cov_data["cover_turns"] == 2

    # Aim Steady
    aim = client.post(
        "/api/combat/maneuver",
        json={"maneuver": "aim_steady", "range_band": "long"},
    )
    assert aim.status_code == 200
    aim_data = aim.json()
    assert aim_data["new_range_band"] == "long"
    assert aim_data["hit_bonus"] == 2

    # Fall Back from mid -> auto-success to long
    fb_mid = client.post(
        "/api/combat/maneuver",
        json={"maneuver": "fall_back", "range_band": "mid", "character_dx": 4, "seed": 1},
    )
    assert fb_mid.status_code == 200
    assert fb_mid.json()["success"] is True
    assert fb_mid.json()["new_range_band"] == "long"
    assert fb_mid.json()["ac_bonus"] == 1

    # Fall Back from melee with living companion -> auto-success to mid
    fb_comp = client.post(
        "/api/combat/maneuver",
        json={
            "maneuver": "fall_back",
            "range_band": "melee",
            "character_dx": 3,
            "has_living_companion": True,
            "seed": 1,
        },
    )
    assert fb_comp.status_code == 200
    assert fb_comp.json()["success"] is True
    assert fb_comp.json()["new_range_band"] == "mid"
    assert fb_comp.json()["ac_bonus"] == 1

    # Fall Back from melee without companion -> find deterministic pass and fail seeds
    passed = None
    failed = None
    for seed in range(100):
        resp = client.post(
            "/api/combat/maneuver",
            json={
                "maneuver": "fall_back",
                "range_band": "melee",
                "character_dx": 10,
                "has_living_companion": False,
                "seed": seed,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        if body["success"] and passed is None:
            passed = body
        if not body["success"] and failed is None:
            failed = body
        if passed and failed:
            break
    assert passed is not None and passed["new_range_band"] == "mid" and passed["ac_bonus"] == 1
    assert failed is not None and failed["new_range_band"] == "melee" and failed["ac_bonus"] == 0

    # Invalid maneuver -> 400
    bad = client.post(
        "/api/combat/maneuver",
        json={"maneuver": "barrel_roll", "range_band": "mid"},
    )
    assert bad.status_code == 400


# ---------------------------------------------------------------------------
# 5. POST /api/combat/terrain-prop
# ---------------------------------------------------------------------------


def test_api_terrain_props_all_four_kinds_and_invalid(client: TestClient) -> None:
    monsters = [
        {"index": 1, "label": "Security Bot #1", "current_hp": 12, "max_hp": 12, "alive": True, "energy_screen_hp": 5},
        {"index": 2, "label": "Security Bot #2", "current_hp": 12, "max_hp": 12, "alive": True, "energy_screen_hp": 0},
        {"index": 3, "label": "Security Bot #3", "current_hp": 12, "max_hp": 12, "alive": True, "energy_screen_hp": 0},
    ]
    original_copy = copy.deepcopy(monsters)

    # 1. damage_aoe respects energy_screen_hp and hits at most 2 foes
    aoe_resp = client.post(
        "/api/combat/terrain-prop",
        json={
            "prop_id": "vault_plasma_conduit",
            "is_vault_delve": True,
            "range_band": "mid",
            "living_monsters": monsters,
            "target_index": 1,
            "seed": 77,
        },
    )
    assert aoe_resp.status_code == 200
    aoe = aoe_resp.json()
    assert aoe["kind"] == "damage_aoe"
    assert len(aoe["affected_monsters"]) == 2
    assert aoe["screen_absorbed"] == 5
    first_mon = aoe["living_monsters"][0]
    assert first_mon["energy_screen_hp"] == 0
    assert first_mon["current_hp"] == 12 - (aoe["affected_monsters"][0]["raw_damage"] - 5)
    assert aoe["living_monsters"][2]["current_hp"] == 12
    assert monsters == original_copy

    # 2. damage_single pushes band outward
    single_resp = client.post(
        "/api/combat/terrain-prop",
        json={
            "prop_id": "ruins_unstable_girder",
            "terrain": "ruins",
            "range_band": "melee",
            "living_monsters": monsters,
            "target_index": 2,
            "seed": 19,
        },
    )
    assert single_resp.status_code == 200
    single = single_resp.json()
    assert single["kind"] == "damage_single"
    assert len(single["affected_monsters"]) == 1
    assert single["affected_monsters"][0]["index"] == 2
    assert single["new_range_band"] == "mid"

    # 3. cover
    cover_resp = client.post(
        "/api/combat/terrain-prop",
        json={"prop_id": "mountains_granite_outcrop", "terrain": "mountains", "range_band": "long"},
    )
    assert cover_resp.status_code == 200
    cover = cover_resp.json()
    assert cover["kind"] == "cover"
    assert cover["ac_bonus"] == 2
    assert cover["cover_turns"] == 2

    # 4. blind
    blind_resp = client.post(
        "/api/combat/terrain-prop",
        json={"prop_id": "ruins_rubble_dust", "terrain": "ruins", "range_band": "mid"},
    )
    assert blind_resp.status_code == 200
    blind = blind_resp.json()
    assert blind["kind"] == "blind"
    assert blind["enemy_hit_penalty"] == 2
    assert blind["enemy_blind_turns"] == 2

    # Invalid prop -> HTTP 400
    bad_resp = client.post(
        "/api/combat/terrain-prop",
        json={"prop_id": "no_such_prop"},
    )
    assert bad_resp.status_code == 400


# ---------------------------------------------------------------------------
# 6. Tactical Modifiers Flowing Through Attack, Mental & Monster Endpoints
# ---------------------------------------------------------------------------


def test_player_weapon_attack_tactical_modifiers_and_parity(client: TestClient) -> None:
    data = load_game_data(Path("data"))
    hero = _make_explorer(dx=12, ps=12)
    sword = _melee_sword()
    rifle = _ranged_rifle()
    pistol = _ranged_pistol()

    # Exact parity when range_band=None and bonuses=0
    base = resolve_player_weapon_attack(
        data,
        character=hero,
        weapon=sword,
        target_ac=5,
        target_hp=20,
        rng=random.Random(55),
    )
    api_legacy = client.post(
        "/api/combat/player-attack",
        json={
            "character": hero.model_dump(mode="json"),
            "weapon": sword.model_dump(mode="json"),
            "target_ac": 5,
            "target_hp": 20,
            "save_ammo": False,
            "seed": 55,
        },
    )
    assert api_legacy.status_code == 200
    leg_body = api_legacy.json()
    assert leg_body["range_band"] is None
    assert leg_body["raw_roll"] == base["raw_roll"]
    assert leg_body["damage"] == base["damage"]
    assert leg_body["tactical_bonus_applied"] == {
        "hit_bonus": 0,
        "range_hit_mod": 0,
        "damage_bonus": 0,
    }

    # Find a seed where sword hits at AC 8 so we can verify exact +2 tactical damage bonus
    hit_seed = None
    for seed in range(50):
        probe = resolve_player_weapon_attack(
            data, character=hero, weapon=sword, target_ac=8, target_hp=30, rng=random.Random(seed)
        )
        if probe["hit"]:
            hit_seed = seed
            base_hit = probe
            break
    assert hit_seed is not None

    charge_resp = client.post(
        "/api/combat/player-attack",
        json={
            "character": hero.model_dump(mode="json"),
            "weapon": sword.model_dump(mode="json"),
            "target_ac": 8,
            "target_hp": 30,
            "range_band": "mid",
            "tactical_hit_bonus": 1,
            "tactical_damage_bonus": 2,
            "save_ammo": False,
            "seed": hit_seed,
        },
    )
    assert charge_resp.status_code == 200
    charge = charge_resp.json()
    assert charge["range_band"] == "melee"
    assert charge["damage"] == base_hit["damage"] + 2
    assert charge["tactical_bonus_applied"] == {
        "hit_bonus": 1,
        "range_hit_mod": -1,
        "damage_bonus": 2,
    }

    # Ranged sweet spot (+1 at mid) and short-range pistol penalty (-2 at long)
    rifle_mid = client.post(
        "/api/combat/player-attack",
        json={
            "character": hero.model_dump(mode="json"),
            "weapon": rifle.model_dump(mode="json"),
            "target_ac": 5,
            "target_hp": 30,
            "range_band": "mid",
            "save_ammo": False,
            "seed": 11,
        },
    )
    assert rifle_mid.status_code == 200
    assert rifle_mid.json()["tactical_bonus_applied"]["range_hit_mod"] == 1

    pistol_long = client.post(
        "/api/combat/player-attack",
        json={
            "character": hero.model_dump(mode="json"),
            "weapon": pistol.model_dump(mode="json"),
            "target_ac": 5,
            "target_hp": 30,
            "range_band": "long",
            "save_ammo": False,
            "seed": 11,
        },
    )
    assert pistol_long.status_code == 200
    assert pistol_long.json()["tactical_bonus_applied"]["range_hit_mod"] == -2


def test_player_mental_attack_tactical_hit_bonus(client: TestClient) -> None:
    data = load_game_data(Path("data"))
    esper = _make_explorer(
        ms=10,
        mental_mutations=[
            MutationEntry(name="Mental Blast", category=MutationCategory.MENTAL, description="3d6 blast")
        ],
    )

    flipped_seed = None
    for seed in range(200):
        base = resolve_player_mental_attack(
            data,
            character=esper,
            mutation_name="Mental Blast",
            target_ms=10,
            target_hp=30,
            rng=random.Random(seed),
        )
        if not base["auto_hit"] and not base["no_effect"] and not base["hit"]:
            if base["raw_roll"] is not None and base["needed_roll"] is not None:
                if base["raw_roll"] < base["needed_roll"] <= base["raw_roll"] + 2:
                    flipped_seed = seed
                    break
    assert flipped_seed is not None

    aimed_resp = client.post(
        "/api/combat/player-mental",
        json={
            "character": esper.model_dump(mode="json"),
            "mutation_name": "Mental Blast",
            "target_ms": 10,
            "target_hp": 30,
            "tactical_hit_bonus": 2,
            "seed": flipped_seed,
        },
    )
    assert aimed_resp.status_code == 200
    aimed = aimed_resp.json()
    assert aimed["hit"] is True
    assert aimed["tactical_hit_bonus"] == 2
    assert aimed["damage"] > 0


def test_monster_turn_tactical_ac_blind_range_and_stun(client: TestClient) -> None:
    data = load_game_data(Path("data"))
    badder = get_creature(data, "badder")
    assert badder is not None
    monsters = [{"index": 1, "label": "Badder", "current_hp": 20, "max_hp": 20, "alive": True}]

    # Legacy None parity
    legacy = resolve_monster_turn(
        data,
        creature=badder,
        living_monsters=monsters,
        total_initial_count=1,
        character_ac=6,
        character_cn=10,
        character_hp=30,
        rng=random.Random(21),
    )
    assert legacy["range_band"] is None
    assert legacy["monster_range_note"] is None

    # Positive tactical_ac_delta improves descending AC (6 -> 4); negative weakens AC (6 -> 7)
    cover_resp = client.post(
        "/api/combat/monster-turn",
        json={
            "creature_slug": "badder",
            "living_monsters": monsters,
            "total_initial_count": 1,
            "character_ac": 6,
            "character_cn": 10,
            "character_hp": 30,
            "tactical_ac_delta": 2,
            "enemy_hit_penalty": 2,
            "range_band": "long",
            "seed": 21,
        },
    )
    assert cover_resp.status_code == 200
    cover_body = cover_resp.json()
    assert cover_body["range_band"] == "mid"
    assert cover_body["monster_range_note"] is not None
    assert cover_body["attacks"][0]["target_ac"] == 4

    charge_resp = client.post(
        "/api/combat/monster-turn",
        json={
            "creature_slug": "badder",
            "living_monsters": monsters,
            "total_initial_count": 1,
            "character_ac": 6,
            "character_cn": 10,
            "character_hp": 30,
            "tactical_ac_delta": -1,
            "range_band": "mid",
            "seed": 21,
        },
    )
    assert charge_resp.status_code == 200
    charge_body = charge_resp.json()
    assert charge_body["range_band"] == "melee"
    assert charge_body["attacks"][0]["target_ac"] == 7

    # Stunned melee monster does not close distance
    stunned_monsters = [
        {"index": 1, "label": "Badder", "current_hp": 20, "max_hp": 20, "alive": True, "stunned_turns": 2}
    ]
    stunned_resp = client.post(
        "/api/combat/monster-turn",
        json={
            "creature_slug": "badder",
            "living_monsters": stunned_monsters,
            "total_initial_count": 1,
            "character_ac": 6,
            "character_cn": 10,
            "character_hp": 30,
            "range_band": "long",
            "seed": 21,
        },
    )
    assert stunned_resp.status_code == 200
    stunned_body = stunned_resp.json()
    assert stunned_body["range_band"] == "long"
    assert stunned_body["monster_range_note"] is None

    # Confirm enemy_hit_penalty + range penalty can turn a melee hit into a miss
    flip_seed = None
    for seed in range(150):
        base = resolve_monster_turn(
            data,
            creature=badder,
            living_monsters=monsters,
            total_initial_count=1,
            character_ac=8,
            character_cn=10,
            character_hp=30,
            range_band="melee",
            rng=random.Random(seed),
        )
        penalized = resolve_monster_turn(
            data,
            creature=badder,
            living_monsters=monsters,
            total_initial_count=1,
            character_ac=8,
            character_cn=10,
            character_hp=30,
            range_band="long",
            enemy_hit_penalty=2,
            rng=random.Random(seed),
        )
        if base["total_damage"] > 0 and penalized["total_damage"] == 0:
            flip_seed = seed
            break
    assert flip_seed is not None
