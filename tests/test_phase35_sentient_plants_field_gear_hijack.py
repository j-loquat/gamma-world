"""Phase 35 tests: Sentient Plants, Field Gear & Utility Mutations, and Rogue Robot Hijacking."""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.engine.characters import (
    AttributeRollMethod,
    Attributes,
    CharacterSheet,
    CharacterType,
    EquippedWeapon,
    FinalizeCharacterRequest,
    GenerateCharacterRequest,
    InventoryItem,
    MutationCategory,
    MutationEntry,
    MutationSelectionMethod,
    compute_derived_modifiers,
    compute_initial_ac,
    finalize_character,
    generate_character,
    generate_offline_backstory,
)
from app.engine.combat import resolve_player_physical_power, start_combat
from app.engine.data_store import load_game_data
from app.engine.encounters import roll_reaction
from app.engine.equipment import compute_armor_class
from app.engine.expedition import camp_and_rest, resolve_expedition_choice, start_expedition
from app.engine.field_gear import (
    attempt_robot_hijack,
    get_available_field_abilities,
    resolve_robot_operational_mode,
)
from app.server.ai_bridge import build_backstory_prompt, build_portrait_prompt
from app.server.app import create_app
from app.server.config import APP_ROOT, REPO_ROOT, Settings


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
    )


@pytest.fixture()
def client(isolated_settings: Settings):
    app = create_app(isolated_settings)
    with TestClient(app) as test_client:
        yield test_client


def _make_plant_explorer(
    game_data: Any,
    *,
    name: str = "Briar-Heart",
    species: str = "Iron-Bark Briar",
    plant_mutations: list[str] | None = None,
    mental_mutations: list[str] | None = None,
    inventory: list[InventoryItem] | None = None,
    equipped_weapons: list[EquippedWeapon] | None = None,
    current_hp: int = 24,
    max_hp: int = 40,
    in_score: int = 16,
    ch_score: int = 12,
    dx_score: int = 13,
) -> CharacterSheet:
    attrs = Attributes(
        mental_strength=13,
        intelligence=in_score,
        dexterity=dx_score,
        charisma=ch_score,
        constitution=12,
        physical_strength=13,
    )
    phys = [
        MutationEntry(
            name=m,
            category=MutationCategory.PLANT,
            is_defect=False,
            description=f"1978 vegetable mutation: {m}",
        )
        for m in (plant_mutations or [])
    ]
    ment = [
        MutationEntry(
            name=m,
            category=MutationCategory.MENTAL,
            is_defect=False,
            description=f"1978 mental mutation: {m}",
        )
        for m in (mental_mutations or [])
    ]
    return CharacterSheet(
        name=name,
        character_type=CharacterType.SENTIENT_PLANT,
        base_animal_species=species,
        attributes=attrs,
        modifiers=compute_derived_modifiers(attrs, CharacterType.SENTIENT_PLANT, game_data.attributes),
        max_hp=max_hp,
        current_hp=current_hp,
        armor_class=compute_initial_ac(phys, character_type=CharacterType.SENTIENT_PLANT),
        domars=120,
        physical_mutations=phys,
        mental_mutations=ment,
        inventory=inventory or [],
        equipped_weapons=equipped_weapons or [],
    )


def _save_char_via_api(client: TestClient, sheet: CharacterSheet) -> dict[str, Any]:
    resp = client.post("/api/characters", json={"character": sheet.model_dump(mode="json")})
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# 1. Sentient Plant Playable Explorer Type
# ---------------------------------------------------------------------------


def test_sentient_plant_method1_and_natural_ac(game_data):
    req = GenerateCharacterRequest(
        name="Sun-Lotus",
        character_type=CharacterType.SENTIENT_PLANT,
        base_animal_species="Sun-Lotus Vine",
        attribute_method=AttributeRollMethod.HEROIC_4D6,
        mutation_method=MutationSelectionMethod.RANDOM_ROLL,
        seed=1978,
    )
    res = generate_character(req, game_data, rng=random.Random(1978))
    if res.status == "complete":
        sheet = res.character
    else:
        assert res.intermediate is not None
        assert res.intermediate.character_type == CharacterType.SENTIENT_PLANT
        assert len(res.selectable_plant) + len(res.selectable_plant_defects) == 42
        picks: dict[str, str] = {}
        used_plant: set[str] = {
            s.assigned_mutation.name
            for s in res.intermediate.mutation_slots
            if s.assigned_mutation and s.category == MutationCategory.PLANT
        }
        used_ment: set[str] = {
            s.assigned_mutation.name
            for s in res.intermediate.mutation_slots
            if s.assigned_mutation and s.category == MutationCategory.MENTAL
        }
        for slot in res.intermediate.mutation_slots:
            if not slot.is_choice_required:
                continue
            if slot.category == MutationCategory.PLANT:
                pool = res.selectable_plant_defects if slot.is_defect_slot else res.selectable_plant
                chosen = next(m.name for m in pool if m.name not in used_plant)
                used_plant.add(chosen)
            else:
                pool = res.selectable_mental_defects if slot.is_defect_slot else res.selectable_mental
                chosen = next(m.name for m in pool if m.name not in used_ment)
                used_ment.add(chosen)
            picks[slot.slot_id] = chosen
        sheet = finalize_character(
            FinalizeCharacterRequest(intermediate=res.intermediate, selections=picks),
            game_data,
        )

    assert sheet is not None
    assert sheet.character_type == CharacterType.SENTIENT_PLANT
    assert sheet.base_animal_species == "Sun-Lotus Vine"
    assert sheet.armor_class <= 8
    assert 1 <= len(sheet.physical_mutations) <= 4
    assert 1 <= len(sheet.mental_mutations) <= 4
    assert all(m.category == MutationCategory.PLANT for m in sheet.physical_mutations)
    assert compute_initial_ac([], character_type=CharacterType.SENTIENT_PLANT) == 8
    assert compute_armor_class(None, False, [], character_type=CharacterType.SENTIENT_PLANT) == 8
    assert compute_armor_class(None, True, [], character_type=CharacterType.SENTIENT_PLANT) == 7
    total_carapace = [MutationEntry(name="Total Carapace", category=MutationCategory.PHYSICAL)]
    assert compute_initial_ac(total_carapace, character_type=CharacterType.SENTIENT_PLANT) == 4


def test_sentient_plant_method2_and_endpoints(client: TestClient, game_data):
    list_resp = client.get("/api/characters/plant-mutations")
    assert list_resp.status_code == 200
    payload = list_resp.json()
    assert len(payload["all_plant_mutations"]) == 42
    assert len(payload["plant_mutations"]) == 38
    assert len(payload["plant_defects"]) == 4

    all_resp = client.get("/api/characters/mutations")
    assert all_resp.status_code == 200
    assert len(all_resp.json()["plant_mutations"]) == 38

    req = GenerateCharacterRequest(
        name="Thorn-Stalk",
        character_type=CharacterType.SENTIENT_PLANT,
        base_animal_species="Strangler Fig",
        attribute_method=AttributeRollMethod.STANDARD_3D6,
        mutation_method=MutationSelectionMethod.PLAYER_CHOICE_DEFECT_ASSIGN,
        choose_defects=True,
        seed=42,
    )
    gen = generate_character(req, game_data, rng=random.Random(42))
    assert gen.status == "pending_choices"
    assert gen.intermediate is not None
    assert len(gen.selectable_plant) == 38
    assert len(gen.selectable_physical) == 38

    picks: dict[str, str] = {}
    plant_good = [m.name for m in gen.selectable_plant]
    plant_bad = [m.name for m in gen.selectable_plant_defects]
    ment_good = [m.name for m in gen.selectable_mental]
    ment_bad = [m.name for m in gen.selectable_mental_defects]
    pg_i = pb_i = mg_i = mb_i = 0
    for slot in gen.intermediate.mutation_slots:
        if not slot.is_choice_required:
            continue
        if slot.category == MutationCategory.PLANT:
            if slot.is_defect_slot:
                picks[slot.slot_id] = plant_bad[pb_i]
                pb_i += 1
            else:
                picks[slot.slot_id] = plant_good[pg_i]
                pg_i += 1
        else:
            if slot.is_defect_slot:
                picks[slot.slot_id] = ment_bad[mb_i]
                mb_i += 1
            else:
                picks[slot.slot_id] = ment_good[mg_i]
                mg_i += 1

    sheet = finalize_character(
        FinalizeCharacterRequest(intermediate=gen.intermediate, selections=picks),
        game_data,
    )
    assert sheet.character_type == CharacterType.SENTIENT_PLANT
    assert all(m.category == MutationCategory.PLANT for m in sheet.physical_mutations)


def test_sentient_plant_reaction_backstory_and_ai_prompts(game_data):
    rxn = roll_reaction(game_data, charisma=12, pc_type="Sentient Plant", npc_type="Humanoid", rng=random.Random(5))
    assert rxn["pc_type"] == "Mutated Animal"

    bio = generate_offline_backstory(
        name="Willow-Vane",
        character_type="plant",
        base_animal_species="Spore-Willow",
        physical_mutations=[
            MutationEntry(name="Carnivorous Jaws", category=MutationCategory.PLANT)
        ],
        mental_mutations=[
            MutationEntry(name="Weather Manipulation", category=MutationCategory.MENTAL)
        ],
        rng=random.Random(7),
    )
    assert bio["origin"]
    assert "Spore-Willow" in bio["backstory"]
    assert "Carnivorous Jaws" in bio["backstory"]

    plant = _make_plant_explorer(
        game_data,
        name="Willow-Vane",
        species="Spore-Willow",
        plant_mutations=["Carnivorous Jaws", "Spore Cloud and/or Shooting Seeds"],
        mental_mutations=["Weather Manipulation"],
    )
    backstory_prompt = build_backstory_prompt(plant, game_data.backstory)
    assert "Base Plant Species: Spore-Willow" in backstory_prompt
    assert "Botanical / Vegetable Mutations:" in backstory_prompt
    assert "Base Animal Species:" not in backstory_prompt

    portrait_prompt = build_portrait_prompt(plant)
    assert "Botanical / Vegetable Mutations to depict clearly:" in portrait_prompt
    assert "gnarled bark or woven vine anatomy" in portrait_prompt
    assert "Carnivorous Jaws" in portrait_prompt
    assert "Spore-Willow" in portrait_prompt


# ---------------------------------------------------------------------------
# 2. Sentient Plant Combat Arena Vegetable Mutations
# ---------------------------------------------------------------------------


def test_sentient_plant_combat_vegetable_mutations(game_data):
    plant = _make_plant_explorer(
        game_data,
        plant_mutations=[
            "Carnivorous Jaws",
            "Explosive and/or Radiated Fruit or Seeds",
            "Adaptation",
            "Spore Cloud and/or Shooting Seeds",
            "Regeneration",
        ],
        current_hp=20,
        max_hp=40,
    )
    session = start_combat(game_data, "badder", character=plant, rng=random.Random(10))
    active_names = {p["name"] for p in session["combat_modifiers"]["active_physical_powers"]}
    assert "Carnivorous Jaws" in active_names
    assert "Explosive and/or Radiated Fruit or Seeds" in active_names
    assert "Adaptation" in active_names
    assert "Spore Cloud and/or Shooting Seeds" in active_names
    assert "Regeneration" in active_names

    jaws_res = resolve_player_physical_power(
        game_data, plant, "Carnivorous Jaws", target_ac=10, target_hp=30, rng=random.Random(1)
    )
    assert jaws_res["canonical_name"] == "Carnivorous Jaws"
    assert jaws_res["blocked_reason"] is None

    fruit_res = resolve_player_physical_power(
        game_data,
        plant,
        "Explosive Fruit",
        target_ac=10,
        target_hp=30,
        living_monsters=[
            {"index": 1, "current_hp": 25, "alive": True},
            {"index": 2, "current_hp": 25, "alive": True},
        ],
        rng=random.Random(2),
    )
    assert fruit_res["hit"] is True
    assert fruit_res["cooldown_turns"] == 2
    assert len(fruit_res["affected_monsters"]) == 2

    adapt_res = resolve_player_physical_power(
        game_data, plant, "Adaptation", target_ac=10, target_hp=30, rng=random.Random(3)
    )
    assert adapt_res["hit"] is True
    assert adapt_res["barrier_hp_gained"] == 15
    assert adapt_res["power_marked_used"] is True

    spore_res = resolve_player_physical_power(
        game_data,
        plant,
        "Spore Cloud",
        target_ac=10,
        target_hp=30,
        living_monsters=[{"index": 1, "current_hp": 20, "alive": True}],
        rng=random.Random(4),
    )
    assert spore_res["hit"] is True
    assert spore_res["target_tear_gas_turns"] == 2
    assert spore_res["target_stunned_turns"] == 1

    regen_res = resolve_player_physical_power(
        game_data, plant, "Regeneration", rng=random.Random(5)
    )
    assert regen_res["hit"] is True
    assert regen_res["healed_hp"] >= 2
    assert regen_res["new_character_hp"] == 20 + regen_res["healed_hp"]


# ---------------------------------------------------------------------------
# 3. Field Gear & Utility Mutation Activation API
# ---------------------------------------------------------------------------


def test_field_gear_and_utility_mutation_activation(client: TestClient, game_data):
    blaster = EquippedWeapon(
        id="mark-v-blaster",
        name="Mark V Blaster",
        weapon_class=12,
        damage_dice="6d6",
        is_ranged=True,
        is_powered=True,
        shots_remaining=1,
        max_shots=10,
    )
    plant = _make_plant_explorer(
        game_data,
        name="Fern-Scout",
        plant_mutations=["Adaptation"],
        mental_mutations=["Weather Manipulation", "Radar/Sonar", "Empathy"],
        inventory=[
            InventoryItem(name="Ultra-Violet & Infra-Red Goggles", quantity=1),
            InventoryItem(name="Communication Sender", quantity=1),
            InventoryItem(name="Energy Cell Charger", quantity=1),
            InventoryItem(name="Sustenance Dose", quantity=1),
            InventoryItem(name="Control Baton", quantity=1),
        ],
        equipped_weapons=[blaster],
        current_hp=18,
        max_hp=40,
    )
    saved = _save_char_via_api(client, plant)
    char_id = saved["id"]

    start_resp = client.post("/api/expedition/start", json={"char_id": char_id, "seed": 77})
    assert start_resp.status_code == 200
    assert any(a["id"] == "photosynthesis" for a in start_resp.json()["field_abilities"])

    # Set weather to acid_drizzle so Weather Manipulation proves clearing to clear_sky.
    exp_state = start_resp.json()["expedition"]
    exp_state["weather"] = {"id": "acid_drizzle", "label": "Stinging Acid Drizzle"}
    exp_state["day"] = 1
    exp_state["watch"] = 2
    # Clear scouted flags on outer hexes so UV/IR goggles reveals new hexes cleanly.
    for hx in exp_state["hexes"]:
        if hx["q"] != 0 or hx["r"] != 0:
            hx["scouted"] = False
            hx["visited"] = False
    put_resp = client.put(f"/api/characters/{char_id}", json={"expedition_state": exp_state})
    assert put_resp.status_code == 200

    # 1. UV/IR Goggles reveals radius-2 hexes
    goggles_resp = client.post(
        "/api/expedition/use-field-gear",
        json={"char_id": char_id, "ability_id": "uv-ir-goggles", "seed": 1},
    )
    assert goggles_resp.status_code == 200, goggles_resp.text
    assert goggles_resp.json()["revealed_count"] > 0

    # 2. Communication Sender reveals an unrevealed POI hex
    comm_resp = client.post(
        "/api/expedition/use-field-gear",
        json={"char_id": char_id, "ability_id": "communication-sender", "seed": 2},
    )
    assert comm_resp.status_code == 200, comm_resp.text
    assert comm_resp.json()["parley_bonus_next"] == 2

    # 3. Energy Cell Charger recharges depleted Mark V Blaster (unlimited at Haven!)
    chg_resp = client.post(
        "/api/expedition/use-field-gear",
        json={"char_id": char_id, "ability_id": "energy-cell-charger", "seed": 3},
    )
    assert chg_resp.status_code == 200, chg_resp.text
    assert chg_resp.json()["recharged_weapon"] == "Mark V Blaster"
    eq_w = chg_resp.json()["character"]["equipped_weapons"][0]
    assert eq_w["shots_remaining"] == 10

    # Second use when full charges +1 Chemical Energy Cell into inventory
    chg_resp2 = client.post(
        "/api/expedition/use-field-gear",
        json={"char_id": char_id, "ability_id": "energy-cell-charger", "seed": 4},
    )
    assert chg_resp2.status_code == 200, chg_resp2.text
    assert chg_resp2.json()["cell_added"] is True

    # 4. Weather Manipulation clears acid_drizzle straight to clear_sky
    wx_resp = client.post(
        "/api/expedition/use-field-gear",
        json={"char_id": char_id, "ability_id": "weather-manipulation", "seed": 5},
    )
    assert wx_resp.status_code == 200, wx_resp.text
    assert wx_resp.json()["expedition"]["weather"]["id"] == "clear_sky"

    # 5. Photosynthesis heals Sentient Plant 1d6 HP once per daylight day
    photo_resp = client.post(
        "/api/expedition/use-field-gear",
        json={"char_id": char_id, "ability_id": "photosynthesis", "seed": 6},
    )
    assert photo_resp.status_code == 200, photo_resp.text
    assert photo_resp.json()["healed_hp"] >= 1
    hp_after_photo = photo_resp.json()["character"]["current_hp"]

    photo_again = client.post(
        "/api/expedition/use-field-gear",
        json={"char_id": char_id, "ability_id": "photosynthesis", "seed": 7},
    )
    assert photo_again.status_code == 400

    # 6. Sustenance Dose consumes 1 dose, heals 2d6 HP, and adds +2 Trail Rations
    sus_resp = client.post(
        "/api/expedition/use-field-gear",
        json={"char_id": char_id, "ability_id": "sustenance-dose", "seed": 8},
    )
    assert sus_resp.status_code == 200, sus_resp.text
    assert sus_resp.json()["rations_added"] == 2
    assert sus_resp.json()["character"]["current_hp"] > hp_after_photo
    inv_names = [i["name"].lower() for i in sus_resp.json()["character"]["inventory"]]
    assert "sustenance dose" not in inv_names
    assert any("trail rations" in n for n in inv_names)

    # Sentient Plant sunlit camp bonus outside Haven
    _, exp_char = start_expedition(game_data, plant.model_copy(update={"current_hp": 10}), seed=99, force_replace=True)
    wild_exp = exp_char.expedition_state
    assert wild_exp is not None
    wild_exp["current_q"] = 1
    wild_exp["current_r"] = 0
    for hx in wild_exp["hexes"]:
        if hx["q"] == 1 and hx["r"] == 0:
            hx["poi"] = None
    wild_exp["weather"] = {"id": "clear_sky", "label": "Clear Fallout Sky"}
    exp_char = exp_char.model_copy(update={"expedition_state": wild_exp})
    camp_res, _ = camp_and_rest(game_data, exp_char, rng=random.Random(11))
    assert "Sentient Plant sunlit recovery (+2 HP)" in camp_res["event"]["mechanics_line"]


def test_field_abilities_list_includes_mimicry_and_sensory(game_data):
    plant = _make_plant_explorer(
        game_data,
        mental_mutations=["Radar/Sonar", "Empathy"],
        plant_mutations=["Regeneration"],
    )
    abilities = {a["id"] for a in get_available_field_abilities(plant)}
    assert {"sensory-pulse", "mimicry-veil", "photosynthesis", "field-regeneration"} <= abilities


# ---------------------------------------------------------------------------
# 4. Rogue Robot Hijacking (Expedition & Combat Arena)
# ---------------------------------------------------------------------------


def test_robot_hijack_modes_control_baton_and_feedback(game_data):
    baton_holder = _make_plant_explorer(
        game_data,
        in_score=16,
        inventory=[InventoryItem(name="Control Baton", quantity=1)],
    )
    mode = resolve_robot_operational_mode({"operational_mode": "wild"}, rng=random.Random(1))
    assert mode == "wild"

    # Control Baton auto-overrides Stage I-IV programmed/controlled robots.
    res_auto, _ = attempt_robot_hijack(
        baton_holder,
        {"name": "Security Robotoid", "security_stage": 4},
        operational_mode="programmed",
        rng=random.Random(1),
    )
    assert res_auto["success"] is True
    assert res_auto["auto_override"] is True
    assert res_auto["can_recruit_companion"] is True
    assert res_auto["dc"] == 11

    # Wild mode adds +2 to DC (7 + 4 + 2 = 13) and disables auto-override.
    res_wild, _ = attempt_robot_hijack(
        baton_holder,
        {"name": "Rogue Security Bot", "security_stage": 4},
        operational_mode="wild",
        rng=random.Random(1),
    )
    assert res_wild["dc"] == 13
    assert res_wild["auto_override"] is False

    # Failure deals 1d6 feedback shock damage without mutating original sheet.
    rookie = _make_plant_explorer(game_data, in_score=6, current_hp=25, max_hp=25)
    for seed in range(50):
        res_fail, updated = attempt_robot_hijack(
            rookie,
            {"name": "Warbot", "security_stage": 5},
            operational_mode="wild",
            rng=random.Random(seed),
        )
        if not res_fail["success"]:
            assert 1 <= res_fail["feedback_damage"] <= 6
            assert updated.current_hp == 25 - res_fail["feedback_damage"]
            assert rookie.current_hp == 25
            break
    else:
        pytest.fail("Expected at least one failed hijack against Stage 5 wild Warbot")


def test_expedition_and_combat_robot_hijack_and_recruit(client: TestClient, game_data):
    explorer = _make_plant_explorer(
        game_data,
        name="Vex-Tech",
        inventory=[InventoryItem(name="Control Baton", quantity=1)],
        current_hp=30,
        max_hp=30,
    )
    saved = _save_char_via_api(client, explorer)
    char_id = saved["id"]

    # 1. Expedition hijack_robot -> bind_hijacked_robot
    start_resp = client.post("/api/expedition/start", json={"char_id": char_id, "seed": 55})
    assert start_resp.status_code == 200
    exp_state = start_resp.json()["expedition"]
    exp_state["pending_event"] = {
        "id": "evt-robot-test",
        "event_type": "robot",
        "title": "Security Robotoid",
        "terrain": "ruins",
        "terrain_label": "Ruins",
        "hex_coord": "(0, 0)",
        "day": 1,
        "watch": 1,
        "watch_label": "Dawn",
        "resolved": False,
        "operational_mode": "programmed",
        "security_stage": 4,
        "creature_slug": "security-robotoid",
        "robot": {
            "archetype": {
                "id": "security-robotoid",
                "name": "Security Robotoid",
                "category": "Security",
                "hit_points": 72,
                "armor_class": 2,
                "energy_screen_hp": 15,
            }
        },
        "choices": [
            {"id": "hijack_robot", "label": "⚡ Hijack / Override Robot", "style": "primary"},
            {"id": "fight_arena", "label": "Fight Robot in Combat Arena", "style": "danger"},
        ],
    }
    sheet_obj = CharacterSheet.model_validate(start_resp.json()["character"]).model_copy(
        update={"expedition_state": exp_state}
    )
    hijack_res, after_hijack = resolve_expedition_choice(
        game_data, sheet_obj, "hijack_robot", rng=random.Random(1)
    )
    assert hijack_res["outcome"] == "hijack_success"
    assert hijack_res["xp_awarded"] == 150
    assert any(
        "chemical energy cell" in i.name.lower() for i in after_hijack.inventory
    )
    bind_res, after_bind = resolve_expedition_choice(
        game_data, after_hijack, "bind_hijacked_robot", rng=random.Random(2)
    )
    assert bind_res["outcome"] == "hijacked_robot_bound"
    assert len(after_bind.companions) == 1
    assert "Security Robotoid" in after_bind.companions[0]["name"]

    # 2. Combat Arena start_combat robot metadata + POST /api/combat/hijack-robot
    combat_start = start_combat(game_data, "security-robotoid", character=explorer, custom_creature={
        "slug": "security-robotoid",
        "name": "Security Robotoid",
        "workshop_kind": "robot",
        "security_stage": 4,
        "stats": {"armor_class": "2", "hit_dice": "72 Hit Points", "number_appearing": "1"},
        "combat_profile": {
            "armor_class": 2,
            "hit_dice": 12,
            "mental_strength": 18,
            "morale": 12,
            "attacks": [{"name": "Paralysis Rod", "damage_dice": "2d6", "attack_type": "melee"}],
        },
    }, rng=random.Random(3))
    assert combat_start["hijack_eligible"] is True
    assert combat_start["operational_mode"] in ("programmed", "wild", "controlled")

    api_hijack = client.post(
        "/api/combat/hijack-robot",
        json={
            "char_id": char_id,
            "target_index": 1,
            "creature_slug": "security-robotoid",
            "operational_mode": "programmed",
            "security_stage": 4,
            "monsters": [
                {"index": 1, "label": "Security Robotoid #1", "current_hp": 40, "max_hp": 40, "alive": True},
                {"index": 2, "label": "Drone #2", "current_hp": 25, "max_hp": 25, "alive": True},
            ],
            "recruit_if_vacant": True,
            "seed": 9,
        },
    )
    assert api_hijack.status_code == 200, api_hijack.text
    hj = api_hijack.json()
    assert hj["success"] is True
    assert hj["auto_override"] is True
    assert hj["monsters"][0]["hijacked"] is True
    assert hj["monsters"][0]["alive"] is False
    assert hj["friendly_fire"] is not None
    assert hj["friendly_fire"]["damage"] >= 2
    assert hj["recruited_companion"] is not None
    assert len(hj["character"]["companions"]) == 1
