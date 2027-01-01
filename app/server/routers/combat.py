"""Equipment Outfitter and Combat Arena API routes for Gamma World v2."""

from __future__ import annotations

import copy
import random
import uuid
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.engine.artifacts import roll_random_artifact
from app.engine.character_store import (
    CharacterStore,
    CharacterUpdateRequest,
    validate_char_id,
)
from app.engine.characters import (
    CharacterSheet,
    EquippedWeapon,
    InventoryItem,
    default_campaign_stats,
    has_total_carapace,
)
from app.engine.combat import (
    resolve_combat_aftermath,
    resolve_companion_robot_turn,
    resolve_incapacitated_turn,
    resolve_inventory_item_use,
    resolve_monster_turn,
    resolve_paralysis_recovery,
    resolve_player_mental_attack,
    resolve_player_physical_power,
    resolve_player_rest_turn,
    resolve_player_weapon_attack,
    start_combat,
)
from app.engine.combat_catalog import (
    compute_character_combat_modifiers,
    get_artifact_combat_rule,
)
from app.engine.combat_tactics import (
    resolve_combat_maneuver,
    resolve_terrain_prop,
)
from app.engine.creatures import get_creature
from app.engine.data_store import GameData
from app.engine.equipment import (
    equip_inventory_item_on_character,
    equip_item_on_character,
    get_outfitter_catalog,
    heal_character,
)
from app.engine.expedition import ExpeditionConflictError, record_expedition_combat_return
from app.engine.experience import get_experience_status
from app.engine.field_gear import (
    attempt_robot_hijack,
    recruit_hijacked_robot_as_companion,
)
from app.engine.inventory_state import InventoryConflictError
from app.engine.logistics import award_companion_bond_xp
from app.engine.workshop import build_combat_creature_from_robot
from app.engine.workshop_store import (
    is_robot_destroyed,
    sync_companion_combat_state,
    validate_workshop_slug,
)
from app.engine.world_lore import parse_salvage_domar_pouch, refresh_explorer_titles

router = APIRouter(prefix="/api/combat", tags=["combat"])


def _get_game_data(request: Request) -> GameData:
    return request.app.state.game_data


def _get_store(request: Request) -> CharacterStore:
    return request.app.state.character_store


def _make_rng(seed: int | None) -> random.Random:
    return random.Random(seed) if seed is not None else random.Random()


def _load_character_or_404(store: CharacterStore, char_id: str) -> CharacterSheet:
    try:
        safe_id = validate_char_id(char_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Character not found") from exc
    sheet = store.get_character(safe_id)
    if sheet is None:
        raise HTTPException(status_code=404, detail=f"Character '{safe_id}' not found")
    return sheet


def _resolve_creature_or_404(request: Request, slug: str) -> dict[str, Any]:
    """Resolve a creature slug from the official Bestiary first, then saved Workshop creations."""
    data = _get_game_data(request)
    official = get_creature(data, slug)
    if official is not None:
        return official

    workshop_store = getattr(request.app.state, "workshop_store", None)
    if workshop_store is not None:
        try:
            custom = workshop_store.get_creature(slug)
        except ValueError:
            custom = None
        if custom is not None:
            return custom

    robot_archetypes = (
        (data.robots or {}).get("archetypes", []) if isinstance(data.robots, dict) else []
    )
    slug_norm = slug.strip().lower()
    robot_match = next(
        (
            arch
            for arch in robot_archetypes
            if isinstance(arch, dict) and str(arch.get("id") or "").strip().lower() == slug_norm
        ),
        None,
    )
    if robot_match is not None:
        return build_combat_creature_from_robot(robot_match, slug=str(robot_match["id"]))

    raise HTTPException(status_code=404, detail=f"Creature '{slug}' not found")


def _get_destroyed_workshop_slugs(
    request: Request,
    character: CharacterSheet,
) -> set[str]:
    workshop_store = getattr(request.app.state, "workshop_store", None)
    if workshop_store is None or not character.companions:
        return set()
    destroyed: set[str] = set()
    for comp in character.companions:
        if not isinstance(comp, dict):
            continue
        comp_slug = str(comp.get("slug") or comp.get("id") or "").strip()
        if not comp_slug:
            continue
        try:
            safe_slug = validate_workshop_slug(comp_slug)
            stored = workshop_store.get_creature(safe_slug)
        except ValueError:
            continue
        if is_robot_destroyed(stored):
            destroyed.add(safe_slug)
    return destroyed


def _sync_companions_to_workshop(request: Request, character: CharacterSheet) -> None:
    workshop_store = getattr(request.app.state, "workshop_store", None)
    if workshop_store is None or not character.companions:
        return
    for comp in character.companions:
        if not isinstance(comp, dict):
            continue
        comp_slug = str(comp.get("slug") or comp.get("id") or "").strip()
        if not comp_slug:
            continue
        try:
            safe_slug = validate_workshop_slug(comp_slug)
            if is_robot_destroyed(comp):
                workshop_store.update_robot_companion_state(
                    safe_slug,
                    comp,
                    clear_assignment=True,
                )
            else:
                workshop_store.update_robot_companion_state(
                    safe_slug,
                    comp,
                    assigned_char_id=character.id,
                )
        except ValueError:
            pass


class EquipRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=120)
    action: Literal[
        "equip_weapon",
        "unequip_weapon",
        "equip_armor",
        "unequip_armor",
        "equip_shield",
        "unequip_shield",
        "toggle_shield",
    ]
    item_id: str | None = Field(default=None, max_length=120)
    item_uid: str | None = Field(default=None, max_length=64)
    expected_revision: int | None = Field(default=None, ge=0)
    spend_domars: bool = False
    referee_override: bool = False


class EquipInventoryRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=120)
    inventory_index: int | None = Field(default=None, ge=0, le=1000)
    item_uid: str | None = Field(default=None, max_length=64)
    expected_revision: int | None = Field(default=None, ge=0)


class HealRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=120)
    mode: Literal["rest_day", "medi_kit", "stim_dose"]
    referee_override: bool = False
    seed: int | None = None


class StartCombatRequest(BaseModel):
    creature_slug: str = Field(..., min_length=1, max_length=120)
    char_id: str | None = Field(default=None, max_length=120)
    wild: bool = False
    encounter_individuals: list[dict[str, Any]] | None = None
    custom_creature: dict[str, Any] | None = None
    terrain: str | None = Field(default=None, max_length=64)
    weather_id: str | None = Field(default=None, max_length=64)
    scene_image: str | None = Field(default=None, max_length=300)
    is_vault_delve: bool = False
    vault_room_role: str | None = Field(default=None, max_length=64)
    vehicle_context: dict[str, Any] | None = None
    seed: int | None = None


class PlayerAttackRequest(BaseModel):
    char_id: str | None = Field(default=None, max_length=120)
    character: CharacterSheet | None = None
    weapon_id: str | None = Field(default=None, max_length=120)
    weapon: EquippedWeapon | None = None
    target_ac: int = Field(..., ge=1, le=10)
    target_hp: int = Field(..., ge=0, le=9999)
    target_cn: int = Field(default=10, ge=3, le=18)
    target_energy_screen_hp: int = Field(default=0, ge=0, le=9999)
    melee_round: int = Field(default=1, ge=1, le=200)
    fatigue_round: int | None = Field(default=None, ge=1, le=500)
    fatigue_relief: int = Field(default=0, ge=0, le=50)
    ps_bonus: int = Field(default=0, ge=-10, le=20)
    dx_bonus: int = Field(default=0, ge=-10, le=20)
    target_immunities: list[str] | None = None
    target_name: str | None = Field(default=None, max_length=120)
    will_force_active: bool = False
    mental_physical_double: bool = False
    intuition_active: bool = True
    check_malfunction: bool = False
    save_ammo: bool = True
    range_band: Literal["melee", "mid", "long"] | None = None
    tactical_hit_bonus: int = Field(default=0, ge=-10, le=10)
    tactical_damage_bonus: int = Field(default=0, ge=-10, le=20)
    seed: int | None = None


class PlayerPhysicalRequest(BaseModel):
    char_id: str | None = Field(default=None, max_length=120)
    character: CharacterSheet | None = None
    mutation_name: str = Field(..., min_length=1, max_length=160)
    target_ac: int = Field(default=10, ge=1, le=10)
    target_hp: int = Field(default=10, ge=0, le=9999)
    target_cn: int = Field(default=10, ge=3, le=18)
    target_energy_screen_hp: int = Field(default=0, ge=0, le=9999)
    target_name: str | None = Field(default=None, max_length=120)
    target_immunities: list[str] | None = None
    living_monsters: list[dict[str, Any]] | None = None
    melee_round: int = Field(default=1, ge=1, le=200)
    used_powers: list[str] | None = None
    seed: int | None = None


class PlayerMentalRequest(BaseModel):
    char_id: str | None = Field(default=None, max_length=120)
    character: CharacterSheet | None = None
    mutation_name: str = Field(..., min_length=1, max_length=160)
    target_ms: int = Field(..., ge=3, le=18)
    target_hp: int = Field(..., ge=0, le=9999)
    target_energy_screen_hp: int = Field(default=0, ge=0, le=9999)
    melee_round: int = Field(default=1, ge=1, le=200)
    last_mental_blast_round: int | None = Field(default=None, ge=1, le=200)
    target_immunities: list[str] | None = None
    target_name: str | None = Field(default=None, max_length=120)
    used_powers: list[str] | None = None
    concentration_streak: int = Field(default=1, ge=1, le=20)
    living_monsters: list[dict[str, Any]] | None = None
    ms_bonus: int = Field(default=0, ge=-10, le=20)
    character_hp: int | None = Field(default=None, ge=-999, le=9999)
    character_max_hp: int | None = Field(default=None, ge=1, le=9999)
    tactical_hit_bonus: int = Field(default=0, ge=-10, le=10)
    seed: int | None = None


class MonsterTurnRequest(BaseModel):
    creature_slug: str = Field(..., min_length=1, max_length=120)
    living_monsters: list[dict[str, Any]] = Field(default_factory=list)
    total_initial_count: int = Field(..., ge=1, le=500)
    char_id: str | None = Field(default=None, max_length=120)
    character_name: str | None = Field(default=None, max_length=120)
    character_ac: int | None = Field(default=None, ge=-10, le=20)
    character_cn: int | None = Field(default=None, ge=3, le=18)
    character_hp: int | None = Field(default=None, ge=-999, le=9999)
    character_max_hp: int | None = Field(default=None, ge=1, le=9999)
    character_ms: int | None = Field(default=None, ge=3, le=18)
    force_field_hp: int = Field(default=0, ge=0, le=9999)
    vehicle_shield_hp: int = Field(default=0, ge=0, le=9999)
    vehicle_name: str | None = Field(default=None, max_length=120)
    absorption_hp: int = Field(default=0, ge=0, le=9999)
    leeched_hp: int = Field(default=0, ge=0, le=9999)
    character_bleeding: bool = False
    evasion_penalty: int = Field(default=0, ge=0, le=20)
    ac_buff_bonus: int = Field(default=0, ge=-10, le=10)
    light_wave_active: bool = False
    pain_reducer_active: bool = False
    anti_radiation_active: bool = False
    energy_cloak_active: bool = False
    has_total_carapace: bool | None = None
    has_physical_reflection: bool | None = None
    has_mental_reflection: bool | None = None
    has_hemophilia: bool | None = None
    has_no_poison_resistance: bool | None = None
    regen_per_turn: int | None = Field(default=None, ge=0, le=50)
    incoming_damage_mult: float | None = Field(default=None, gt=0.0, le=10.0)
    companion_robot: dict[str, Any] | None = None
    equipped_armor: dict[str, Any] | None = None
    energy_absorption_per_turn: int | None = Field(default=None, ge=0, le=9999)
    save_hp: bool = False
    range_band: Literal["melee", "mid", "long"] | None = None
    enemy_hit_penalty: int = Field(default=0, ge=0, le=10)
    tactical_ac_delta: int = Field(default=0, ge=-10, le=10)
    seed: int | None = None


class CombatManeuverRequest(BaseModel):
    char_id: str | None = Field(default=None, max_length=120)
    character_name: str | None = Field(default=None, max_length=120)
    character_dx: int | None = Field(default=None, ge=3, le=30)
    maneuver: str = Field(..., min_length=1, max_length=64)
    range_band: Literal["melee", "mid", "long"] = "mid"
    has_living_companion: bool = False
    terrain_label: str = Field(default="Wasteland", max_length=120)
    seed: int | None = None


class CombatTerrainPropRequest(BaseModel):
    prop_id: str = Field(..., min_length=1, max_length=80)
    terrain: str | None = Field(default=None, max_length=64)
    is_vault_delve: bool = False
    range_band: Literal["melee", "mid", "long"] = "mid"
    living_monsters: list[dict[str, Any]] = Field(default_factory=list)
    target_index: int = Field(default=0, ge=0, le=500)
    character_name: str = Field(default="Explorer", max_length=120)
    seed: int | None = None


class CompanionTurnRequest(BaseModel):
    companion_robot: dict[str, Any] | None = None
    living_monsters: list[dict[str, Any]] = Field(default_factory=list)
    target_index: int | None = None
    target_energy_screen_hp: int | None = Field(default=None, ge=0, le=9999)
    explorer_name: str = Field(default="Explorer", max_length=120)
    explorer_hp: int = Field(default=10, ge=-999, le=9999)
    explorer_max_hp: int = Field(default=10, ge=1, le=9999)
    medical_patch_used: bool = False
    seed: int | None = None


class HijackRobotRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=120)
    target_index: int = Field(default=0, ge=0, le=500)
    creature_slug: str | None = Field(default=None, max_length=120)
    operational_mode: str | None = Field(default=None, max_length=32)
    security_stage: int | None = Field(default=None, ge=1, le=5)
    monsters: list[dict[str, Any]] = Field(default_factory=list)
    custom_creature: dict[str, Any] | None = None
    recruit_if_vacant: bool = False
    arc_friendly_fire: bool = True
    seed: int | None = None


class SyncCompanionRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=120)
    companion_robot_state: dict[str, Any] | None = None


class UseInventoryRequest(BaseModel):
    char_id: str | None = Field(default=None, max_length=120)
    character: CharacterSheet | None = None
    inventory_index: int | None = Field(default=None, ge=0, le=1000)
    item_uid: str | None = Field(default=None, max_length=64)
    expected_revision: int | None = Field(default=None, ge=0)
    target_ac: int = Field(default=10, ge=1, le=10)
    target_hp: int = Field(default=10, ge=0, le=9999)
    target_cn: int = Field(default=10, ge=3, le=18)
    target_energy_screen_hp: int = Field(default=0, ge=0, le=9999)
    melee_round: int = Field(default=1, ge=1, le=200)
    ps_bonus: int = Field(default=0, ge=-10, le=20)
    dx_bonus: int = Field(default=0, ge=-10, le=20)
    target_immunities: list[str] | None = None
    target_name: str | None = Field(default=None, max_length=120)
    living_monsters: list[dict[str, Any]] | None = None
    active_conditions: list[str] | None = None
    current_combat_hp: int | None = Field(default=None, ge=-999, le=9999)
    check_malfunction: bool = False
    save_changes: bool = True
    seed: int | None = None


class ParalysisCheckRequest(BaseModel):
    char_id: str | None = Field(default=None, max_length=120)
    character_name: str | None = Field(default=None, max_length=120)
    character_cn: int | None = Field(default=None, ge=3, le=18)
    turns_remaining: int = Field(default=3, ge=1, le=50)
    melee_round: int = Field(default=1, ge=1, le=200)
    seed: int | None = None


class IncapacitatedTurnRequest(BaseModel):
    char_id: str | None = Field(default=None, max_length=120)
    character_name: str | None = Field(default=None, max_length=120)
    turns_remaining: int = Field(default=1, ge=1, le=50)
    melee_round: int = Field(default=1, ge=1, le=200)
    seed: int | None = None


class RestTurnRequest(BaseModel):
    char_id: str | None = Field(default=None, max_length=120)
    character_name: str | None = Field(default=None, max_length=120)
    weapon_id: str | None = Field(default=None, max_length=120)
    weapon: EquippedWeapon | None = None
    melee_round: int = Field(default=1, ge=1, le=200)
    fatigue_round: int = Field(default=1, ge=1, le=500)
    ps_bonus: int = Field(default=0, ge=-10, le=20)
    physical_strength: int | None = Field(default=None, ge=1, le=36)
    mental_physical_double: bool = False
    seed: int | None = None


class AftermathRequest(BaseModel):
    defeated_max_hps: list[int] = Field(default_factory=list)
    char_id: str | None = Field(default=None, max_length=120)
    combat_id: str | None = Field(default=None, max_length=64)
    expedition_id: str | None = Field(default=None, max_length=64)
    encounter_id: str | None = Field(default=None, max_length=64)
    sync_expedition_outcome: Literal["victory", "fled", "defeat"] | None = None
    creature_name: str | None = Field(default=None, max_length=120)
    remaining_hp: int | None = Field(default=None, ge=-999, le=9999)
    companion_robot_state: dict[str, Any] | None = None
    roll_salvage: bool = True
    save_to_character: bool = True
    seed: int | None = None


@router.get("/outfitter")
async def api_get_outfitter(request: Request) -> dict[str, Any]:
    """Return the 1978 Gamma World Equipment Outfitter catalog."""
    data = _get_game_data(request)
    return get_outfitter_catalog(data)


@router.post("/equip", response_model=CharacterSheet)
async def api_equip_item(
    request: Request,
    payload: EquipRequest,
) -> CharacterSheet:
    """Equip, unequip, or buy weapons, armor, or shield for a saved character."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)

    try:
        updated = equip_item_on_character(
            sheet,
            data,
            item_id=payload.item_id,
            action=payload.action,
            spend_domars=payload.spend_domars,
            item_uid=payload.item_uid,
            expected_revision=payload.expected_revision,
            referee_override=payload.referee_override,
        )
    except InventoryConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        return store.save_character(updated)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/equip-inventory")
async def api_equip_inventory_item(
    request: Request,
    payload: EquipInventoryRequest,
) -> dict[str, Any]:
    """Equip an owned weapon, armor, or shield directly from inventory onto a saved explorer."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)

    try:
        result, updated = equip_inventory_item_on_character(
            sheet,
            data,
            inventory_index=payload.inventory_index,
            item_uid=payload.item_uid,
            expected_revision=payload.expected_revision,
        )
    except InventoryConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        saved = store.save_character(updated)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        **result,
        "character": saved.model_dump(mode="json"),
    }


@router.post("/heal")
async def api_heal_character(
    request: Request,
    payload: HealRequest,
) -> dict[str, Any]:
    """Heal a saved character via Rest (1d6), Stim Dose (+3 PS/+1 DX), or Medi-Kit (3d6)."""
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)

    try:
        result = heal_character(
            sheet,
            mode=payload.mode,
            rng=_make_rng(payload.seed),
            referee_override=payload.referee_override,
            require_stim_inventory=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    update_kwargs: dict[str, Any] = {"current_hp": result["current_hp"]}
    if result.get("medi_kit_consumed") or result.get("stim_dose_consumed"):
        update_kwargs["inventory"] = sheet.inventory
    saved = store.update_character(
        sheet.id or payload.char_id,
        CharacterUpdateRequest(**update_kwargs),
    )
    return {
        **result,
        "character": saved.model_dump(mode="json") if saved is not None else None,
    }


def _resolve_custom_flora_or_creature(
    request: Request,
    payload: StartCombatRequest,
    character: CharacterSheet | None,
) -> dict[str, Any]:
    """Resolve an official/workshop/robot creature, Mutant Flora, Nemesis, or Siege Vanguard."""
    slug_norm = payload.creature_slug.strip().lower()
    candidate = payload.custom_creature
    if candidate is None and character is not None:
        if isinstance(character.expedition_state, dict):
            pending = character.expedition_state.get("pending_event")
            if (
                isinstance(pending, dict)
                and str(pending.get("creature_slug") or "").strip().lower() == slug_norm
                and isinstance(pending.get("custom_creature"), dict)
            ):
                candidate = pending["custom_creature"]
        if candidate is None and isinstance(character.solo_campaign, dict):
            active_siege = character.solo_campaign.get("active_siege")
            vanguard = active_siege.get("vanguard_creature") if isinstance(active_siege, dict) else None
            if (
                isinstance(vanguard, dict)
                and str(vanguard.get("slug") or "").strip().lower() == slug_norm
            ):
                candidate = vanguard
    if isinstance(candidate, dict) and (
        slug_norm.startswith("mutant-flora-")
        or slug_norm.startswith("nemesis-")
        or slug_norm.startswith("siege-vanguard-")
        or bool(candidate.get("is_mutant_flora"))
        or bool(candidate.get("is_nemesis"))
        or bool(candidate.get("is_siege_vanguard"))
    ):
        safe_name = str(candidate.get("name") or "").strip()[:120]
        raw_stats = candidate.get("stats")
        if safe_name and isinstance(raw_stats, dict):
            return copy.deepcopy(candidate)
    return _resolve_creature_or_404(request, payload.creature_slug)


@router.post("/start")
async def api_start_combat(
    request: Request,
    payload: StartCombatRequest,
) -> dict[str, Any]:
    """Roll an encounter and initialize a Combat Arena session."""
    data = _get_game_data(request)
    store = _get_store(request)

    character: CharacterSheet | None = None
    if payload.char_id:
        character = _load_character_or_404(store, payload.char_id)

    creature = _resolve_custom_flora_or_creature(request, payload, character)

    try:
        return start_combat(
            data,
            creature_slug=payload.creature_slug,
            character=character,
            wild=payload.wild,
            encounter_individuals=payload.encounter_individuals,
            rng=_make_rng(payload.seed),
            custom_creature=creature,
            terrain=payload.terrain,
            weather_id=payload.weather_id,
            scene_image=payload.scene_image,
            is_vault_delve=payload.is_vault_delve,
            vault_room_role=payload.vault_room_role,
            vehicle_context=payload.vehicle_context,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/player-attack")
async def api_player_attack(
    request: Request,
    payload: PlayerAttackRequest,
) -> dict[str, Any]:
    """Resolve a player weapon attack on Physical Attack Matrix I."""
    data = _get_game_data(request)
    store = _get_store(request)

    stored_sheet: CharacterSheet | None = None
    if payload.char_id:
        stored_sheet = _load_character_or_404(store, payload.char_id)
        character = stored_sheet
    elif payload.character is not None:
        character = payload.character
    else:
        raise HTTPException(
            status_code=400,
            detail="Either char_id or character must be provided.",
        )

    weapon = payload.weapon
    if weapon is None and payload.weapon_id:
        target_id = payload.weapon_id.strip().lower()
        weapon = next(
            (w for w in character.equipped_weapons if w.id.lower() == target_id),
            None,
        )
        if weapon is None and character.equipped_armor is not None:
            armor_rule = (
                get_artifact_combat_rule(character.equipped_armor.id)
                or get_artifact_combat_rule(character.equipped_armor.name)
            )
            built_in = armor_rule.get("built_in_weapon") if armor_rule else None
            if isinstance(built_in, dict) and str(built_in.get("id", "")).strip().lower() == target_id:
                weapon = EquippedWeapon.model_validate(built_in)
    if weapon is None:
        raise HTTPException(
            status_code=400,
            detail="Provide weapon or a weapon_id matching an equipped weapon on the character.",
        )

    result = resolve_player_weapon_attack(
        data,
        character=character,
        weapon=weapon,
        target_ac=payload.target_ac,
        target_hp=payload.target_hp,
        target_cn=payload.target_cn,
        melee_round=payload.melee_round,
        fatigue_round=payload.fatigue_round,
        fatigue_relief=payload.fatigue_relief,
        ps_bonus=payload.ps_bonus,
        dx_bonus=payload.dx_bonus,
        target_immunities=payload.target_immunities,
        target_name=payload.target_name or "the target",
        will_force_active=payload.will_force_active,
        mental_physical_double=payload.mental_physical_double,
        intuition_active=payload.intuition_active,
        target_energy_screen_hp=payload.target_energy_screen_hp,
        check_malfunction=payload.check_malfunction,
        range_band=payload.range_band,
        tactical_hit_bonus=payload.tactical_hit_bonus,
        tactical_damage_bonus=payload.tactical_damage_bonus,
        rng=_make_rng(payload.seed),
    )

    if (
        stored_sheet is not None
        and payload.save_ammo
        and result["shots_remaining"] != weapon.shots_remaining
    ):
        if weapon.item_uid:
            updated_weapons = [
                w.model_copy(update={"shots_remaining": result["shots_remaining"]})
                if w.item_uid == weapon.item_uid
                else w
                for w in stored_sheet.equipped_weapons
            ]
        else:
            updated_one = False
            updated_weapons = []
            for w in stored_sheet.equipped_weapons:
                if not updated_one and w.id == weapon.id:
                    updated_weapons.append(
                        w.model_copy(update={"shots_remaining": result["shots_remaining"]})
                    )
                    updated_one = True
                else:
                    updated_weapons.append(w)
        store.update_character(
            stored_sheet.id or payload.char_id or "",
            CharacterUpdateRequest(equipped_weapons=updated_weapons),
        )

    return result


@router.post("/player-physical")
async def api_player_physical(
    request: Request,
    payload: PlayerPhysicalRequest,
) -> dict[str, Any]:
    """Resolve an active 1978 Gamma World physical mutation power (attack or buff)."""
    data = _get_game_data(request)
    store = _get_store(request)

    if payload.char_id:
        character = _load_character_or_404(store, payload.char_id)
    elif payload.character is not None:
        character = payload.character
    else:
        raise HTTPException(
            status_code=400,
            detail="Either char_id or character must be provided.",
        )

    return resolve_player_physical_power(
        data,
        character=character,
        mutation_name=payload.mutation_name,
        target_ac=payload.target_ac,
        target_hp=payload.target_hp,
        target_cn=payload.target_cn,
        target_name=payload.target_name or "the target",
        target_immunities=payload.target_immunities,
        living_monsters=payload.living_monsters,
        melee_round=payload.melee_round,
        used_powers=payload.used_powers,
        target_energy_screen_hp=payload.target_energy_screen_hp,
        rng=_make_rng(payload.seed),
    )


@router.post("/player-mental")
async def api_player_mental(
    request: Request,
    payload: PlayerMentalRequest,
) -> dict[str, Any]:
    """Resolve a player mental mutation attack on the Mental Attack Matrix."""
    data = _get_game_data(request)
    store = _get_store(request)

    if payload.char_id:
        character = _load_character_or_404(store, payload.char_id)
    elif payload.character is not None:
        character = payload.character
    else:
        raise HTTPException(
            status_code=400,
            detail="Either char_id or character must be provided.",
        )

    return resolve_player_mental_attack(
        data,
        character=character,
        mutation_name=payload.mutation_name,
        target_ms=payload.target_ms,
        target_hp=payload.target_hp,
        melee_round=payload.melee_round,
        last_mental_blast_round=payload.last_mental_blast_round,
        target_immunities=payload.target_immunities,
        target_name=payload.target_name or "the target",
        used_powers=payload.used_powers,
        concentration_streak=payload.concentration_streak,
        living_monsters=payload.living_monsters,
        ms_bonus=payload.ms_bonus,
        character_hp=payload.character_hp,
        character_max_hp=payload.character_max_hp,
        target_energy_screen_hp=payload.target_energy_screen_hp,
        tactical_hit_bonus=payload.tactical_hit_bonus,
        rng=_make_rng(payload.seed),
    )


@router.post("/monster-turn")
async def api_monster_turn(
    request: Request,
    payload: MonsterTurnRequest,
) -> dict[str, Any]:
    """Resolve living monsters' attacks (Matrix II), conditions, hazards, and 1978 Morale."""
    data = _get_game_data(request)
    store = _get_store(request)

    creature = _resolve_creature_or_404(request, payload.creature_slug)

    stored_sheet: CharacterSheet | None = None
    stored_mods: dict[str, Any] | None = None
    if payload.char_id:
        stored_sheet = _load_character_or_404(store, payload.char_id)
        stored_mods = compute_character_combat_modifiers(stored_sheet)

    char_ac = (
        payload.character_ac
        if payload.character_ac is not None
        else (stored_sheet.armor_class if stored_sheet is not None else None)
    )
    char_cn = (
        payload.character_cn
        if payload.character_cn is not None
        else (stored_sheet.attributes.constitution if stored_sheet is not None else None)
    )
    char_hp = (
        payload.character_hp
        if payload.character_hp is not None
        else (stored_sheet.current_hp if stored_sheet is not None else None)
    )

    if char_ac is None or char_cn is None or char_hp is None:
        raise HTTPException(
            status_code=400,
            detail="Provide char_id or explicit character_ac, character_cn, and character_hp.",
        )

    char_max_hp = (
        payload.character_max_hp
        if payload.character_max_hp is not None
        else (stored_sheet.max_hp if stored_sheet is not None else None)
    )

    char_ms = (
        payload.character_ms
        if payload.character_ms is not None
        else (
            int(stored_mods["effective_ms"])
            if stored_mods is not None
            else (stored_sheet.attributes.mental_strength if stored_sheet is not None else 10)
        )
    )

    carapace_defense = (
        payload.has_total_carapace
        if payload.has_total_carapace is not None
        else (has_total_carapace(stored_sheet.physical_mutations) if stored_sheet is not None else False)
    )

    phys_refl = (
        payload.has_physical_reflection
        if payload.has_physical_reflection is not None
        else (bool(stored_mods["has_physical_reflection"]) if stored_mods is not None else None)
    )
    ment_refl = (
        payload.has_mental_reflection
        if payload.has_mental_reflection is not None
        else (bool(stored_mods["has_mental_reflection"]) if stored_mods is not None else None)
    )
    hemophilia = (
        payload.has_hemophilia
        if payload.has_hemophilia is not None
        else (bool(stored_mods["has_hemophilia"]) if stored_mods is not None else None)
    )
    no_poison_res = (
        payload.has_no_poison_resistance
        if payload.has_no_poison_resistance is not None
        else (bool(stored_mods["has_no_poison_resistance"]) if stored_mods is not None else None)
    )
    regen = (
        payload.regen_per_turn
        if payload.regen_per_turn is not None
        else (int(stored_mods["regen_per_turn"]) if stored_mods is not None else None)
    )
    dmg_mult = (
        payload.incoming_damage_mult
        if payload.incoming_damage_mult is not None
        else (float(stored_mods["incoming_damage_mult"]) if stored_mods is not None else None)
    )

    char_name = (
        payload.character_name
        or (stored_sheet.name if stored_sheet is not None else "the explorer")
    )

    eff_equipped_armor = (
        payload.equipped_armor
        if payload.equipped_armor is not None
        else (stored_sheet.equipped_armor if stored_sheet is not None else None)
    )
    eff_energy_abs = (
        payload.energy_absorption_per_turn
        if payload.energy_absorption_per_turn is not None
        else (
            int(stored_mods.get("energy_absorption_per_turn", 0))
            if stored_mods is not None and payload.equipped_armor is None
            else None
        )
    )

    result = resolve_monster_turn(
        data,
        creature=creature,
        living_monsters=payload.living_monsters,
        total_initial_count=payload.total_initial_count,
        character_ac=char_ac,
        character_cn=char_cn,
        character_hp=char_hp,
        has_total_carapace_defense=carapace_defense,
        character_ms=char_ms,
        force_field_hp=payload.force_field_hp,
        vehicle_shield_hp=payload.vehicle_shield_hp,
        vehicle_name=payload.vehicle_name,
        character_name=char_name,
        absorption_hp=payload.absorption_hp,
        leeched_hp=payload.leeched_hp,
        character_max_hp=char_max_hp,
        character_bleeding=payload.character_bleeding,
        evasion_penalty=payload.evasion_penalty,
        ac_buff_bonus=payload.ac_buff_bonus,
        light_wave_active=payload.light_wave_active,
        pain_reducer_active=payload.pain_reducer_active,
        anti_radiation_active=payload.anti_radiation_active,
        energy_cloak_active=payload.energy_cloak_active,
        has_physical_reflection=phys_refl,
        has_mental_reflection=ment_refl,
        has_hemophilia=hemophilia,
        has_no_poison_resistance=no_poison_res,
        regen_per_turn=regen,
        incoming_damage_mult=dmg_mult,
        companion_robot=payload.companion_robot,
        equipped_armor=eff_equipped_armor,
        energy_absorption_per_turn=eff_energy_abs,
        range_band=payload.range_band,
        enemy_hit_penalty=payload.enemy_hit_penalty,
        tactical_ac_delta=payload.tactical_ac_delta,
        rng=_make_rng(payload.seed),
    )

    if stored_sheet is not None and payload.save_hp:
        store.update_character(
            stored_sheet.id or payload.char_id or "",
            CharacterUpdateRequest(current_hp=result["new_character_hp"]),
        )

    return result


@router.post("/maneuver")
async def api_combat_maneuver(
    request: Request,
    payload: CombatManeuverRequest,
) -> dict[str, Any]:
    """Resolve a tactical combat maneuver (Advance/Charge, Take Cover, Aim Steady, Fall Back)."""
    store = _get_store(request)
    stored_sheet: CharacterSheet | None = None
    if payload.char_id:
        stored_sheet = _load_character_or_404(store, payload.char_id)

    char_name = (
        payload.character_name
        or (stored_sheet.name if stored_sheet is not None else "Explorer")
    )
    char_dx = (
        payload.character_dx
        if payload.character_dx is not None
        else (stored_sheet.attributes.dexterity if stored_sheet is not None else 10)
    )
    try:
        return resolve_combat_maneuver(
            maneuver=payload.maneuver,
            range_band=payload.range_band,
            character_name=char_name,
            character_dx=char_dx,
            has_living_companion=payload.has_living_companion,
            terrain_label=payload.terrain_label,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/terrain-prop")
async def api_combat_terrain_prop(
    payload: CombatTerrainPropRequest,
) -> dict[str, Any]:
    """Trigger a 1-use biome battlefield prop during tactical combat."""
    try:
        return resolve_terrain_prop(
            prop_id=payload.prop_id,
            terrain=payload.terrain,
            is_vault_delve=payload.is_vault_delve,
            range_band=payload.range_band,
            living_monsters=payload.living_monsters,
            target_index=payload.target_index,
            character_name=payload.character_name,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/companion-turn")
async def api_companion_turn(
    request: Request,
    payload: CompanionTurnRequest,
) -> dict[str, Any]:
    """Resolve an active companion robot's automatic turn (attack or emergency Medical Patch)."""
    data = _get_game_data(request)
    return resolve_companion_robot_turn(
        data,
        companion_robot=payload.companion_robot,
        living_monsters=payload.living_monsters,
        target_index=payload.target_index,
        explorer_name=payload.explorer_name,
        explorer_hp=payload.explorer_hp,
        explorer_max_hp=payload.explorer_max_hp,
        medical_patch_used=payload.medical_patch_used,
        target_energy_screen_hp=payload.target_energy_screen_hp,
        rng=_make_rng(payload.seed),
    )


@router.post("/hijack-robot")
async def api_hijack_robot(
    request: Request,
    payload: HijackRobotRequest,
) -> dict[str, Any]:
    """Attempt to hijack or override a hostile robotic unit inside the Combat Arena."""
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)
    rng = _make_rng(payload.seed)

    robot_creature: dict[str, Any]
    if isinstance(payload.custom_creature, dict):
        robot_creature = copy.deepcopy(payload.custom_creature)
    elif payload.creature_slug:
        robot_creature = copy.deepcopy(_resolve_creature_or_404(request, payload.creature_slug))
    else:
        robot_creature = {
            "name": "Robotic Unit",
            "slug": "hijacked-robot",
            "security_stage": payload.security_stage or 2,
        }

    op_mode = str(
        payload.operational_mode or robot_creature.get("operational_mode") or "programmed"
    )
    sec_stage = (
        payload.security_stage
        if payload.security_stage is not None
        else (
            int(robot_creature["security_stage"])
            if robot_creature.get("security_stage") is not None
            else 2
        )
    )

    hijack_res, updated_char = attempt_robot_hijack(
        sheet,
        robot_creature,
        operational_mode=op_mode,
        security_stage=sec_stage,
        rng=rng,
    )
    updated_monsters = copy.deepcopy(payload.monsters)
    friendly_fire: dict[str, Any] | None = None
    recruited_companion: dict[str, Any] | None = None
    log_entries: list[dict[str, Any]] = []

    if hijack_res["success"]:
        if updated_monsters:
            target_idx = next(
                (
                    i
                    for i, m in enumerate(updated_monsters)
                    if int(m.get("index", i + 1)) == payload.target_index
                ),
                payload.target_index if payload.target_index < len(updated_monsters) else 0,
            )
            if 0 <= target_idx < len(updated_monsters):
                updated_monsters[target_idx]["current_hp"] = 0
                updated_monsters[target_idx]["alive"] = False
                updated_monsters[target_idx]["hijacked"] = True

            if payload.arc_friendly_fire:
                other_idx = next(
                    (
                        i
                        for i, m in enumerate(updated_monsters)
                        if i != target_idx
                        and m.get("alive", True)
                        and int(m.get("current_hp", m.get("hp", 0)) or 0) > 0
                    ),
                    None,
                )
                if other_idx is not None:
                    arc_dmg = sum(rng.randint(1, 6) for _ in range(2))
                    other_hp = int(
                        updated_monsters[other_idx].get(
                            "current_hp", updated_monsters[other_idx].get("hp", 0)
                        )
                    )
                    new_other_hp = max(0, other_hp - arc_dmg)
                    updated_monsters[other_idx]["current_hp"] = new_other_hp
                    updated_monsters[other_idx]["alive"] = new_other_hp > 0
                    other_label = str(
                        updated_monsters[other_idx].get("label") or f"Foe #{other_idx + 1}"
                    )
                    friendly_fire = {
                        "target_label": other_label,
                        "damage": arc_dmg,
                        "new_hp": new_other_hp,
                        "defeated": new_other_hp <= 0,
                    }

        if payload.recruit_if_vacant and hijack_res["can_recruit_companion"]:
            try:
                recruited_companion, updated_char = recruit_hijacked_robot_as_companion(
                    updated_char, robot_creature
                )
            except ValueError:
                recruited_companion = None

        saved = store.save_character(updated_char)
        log_entries.append(
            {
                "tone": "ok",
                "flavor": hijack_res["flavor_line"],
                "mechanics": hijack_res["mechanics_line"],
                "text": hijack_res["mechanics_line"],
            }
        )
        if friendly_fire is not None:
            ff_text = (
                f"Hijacked unit arcs {friendly_fire['damage']} friendly-fire damage into "
                f"{friendly_fire['target_label']} (HP -> {friendly_fire['new_hp']})!"
            )
            log_entries.append(
                {"tone": "ok", "flavor": ff_text, "mechanics": ff_text, "text": ff_text}
            )
        if recruited_companion is not None:
            rec_text = f"Bound {recruited_companion['name']} as Companion Robot!"
            log_entries.append(
                {"tone": "ok", "flavor": rec_text, "mechanics": rec_text, "text": rec_text}
            )
        return {
            **hijack_res,
            "monsters": updated_monsters,
            "friendly_fire": friendly_fire,
            "recruited_companion": recruited_companion,
            "hijack_cooldown": 0,
            "log": [e["text"] for e in log_entries],
            "log_entries": log_entries,
            "character": saved.model_dump(mode="json"),
        }

    saved = store.save_character(updated_char)
    log_entries.append(
        {
            "tone": "danger",
            "flavor": hijack_res["flavor_line"],
            "mechanics": hijack_res["mechanics_line"],
            "text": hijack_res["mechanics_line"],
        }
    )
    return {
        **hijack_res,
        "monsters": updated_monsters,
        "friendly_fire": None,
        "recruited_companion": None,
        "hijack_cooldown": 2,
        "log": [e["text"] for e in log_entries],
        "log_entries": log_entries,
        "character": saved.model_dump(mode="json"),
    }


@router.post("/sync-companion")
async def api_sync_companion_state(
    request: Request,
    payload: SyncCompanionRequest,
) -> dict[str, Any]:
    """Persist a companion robot's combat HP, kills, or destruction on Flee/Save or Defeat."""
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)
    destroyed_slugs = _get_destroyed_workshop_slugs(request, sheet)
    updated = sync_companion_combat_state(
        sheet,
        payload.companion_robot_state,
        destroyed_slugs=destroyed_slugs,
    )
    saved = store.save_character(updated)
    _sync_companions_to_workshop(request, saved)
    return {"character": saved.model_dump(mode="json")}


@router.post("/use-inventory")
async def api_use_inventory_item(
    request: Request,
    payload: UseInventoryRequest,
) -> dict[str, Any]:
    """Use a throwable, medical item, defensive device, weapon, or armor directly from character inventory."""
    data = _get_game_data(request)
    store = _get_store(request)

    stored_sheet: CharacterSheet | None = None
    if payload.char_id:
        stored_sheet = _load_character_or_404(store, payload.char_id)
        character = stored_sheet
    elif payload.character is not None:
        character = payload.character
    else:
        raise HTTPException(
            status_code=400,
            detail="Either char_id or character must be provided.",
        )

    try:
        result, updated_char = resolve_inventory_item_use(
            data,
            character=character,
            inventory_index=payload.inventory_index,
            item_uid=payload.item_uid,
            expected_revision=payload.expected_revision,
            target_ac=payload.target_ac,
            target_hp=payload.target_hp,
            target_cn=payload.target_cn,
            melee_round=payload.melee_round,
            ps_bonus=payload.ps_bonus,
            dx_bonus=payload.dx_bonus,
            target_immunities=payload.target_immunities,
            target_name=payload.target_name or "the target",
            living_monsters=payload.living_monsters,
            active_conditions=payload.active_conditions,
            target_energy_screen_hp=payload.target_energy_screen_hp,
            current_combat_hp=payload.current_combat_hp,
            check_malfunction=payload.check_malfunction,
            rng=_make_rng(payload.seed),
        )
    except InventoryConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if stored_sheet is not None and payload.save_changes:
        try:
            saved = store.save_character(updated_char)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        result["character"] = saved.model_dump(mode="json")

    return result


@router.post("/paralysis-check")
async def api_paralysis_check(
    request: Request,
    payload: ParalysisCheckRequest,
) -> dict[str, Any]:
    """Roll a per-round Constitution recovery check (1d20 <= CN) for a paralyzed explorer."""
    store = _get_store(request)
    stored_sheet: CharacterSheet | None = None
    if payload.char_id:
        stored_sheet = _load_character_or_404(store, payload.char_id)

    char_name = (
        payload.character_name
        or (stored_sheet.name if stored_sheet is not None else "Explorer")
    )
    char_cn = (
        payload.character_cn
        if payload.character_cn is not None
        else (stored_sheet.attributes.constitution if stored_sheet is not None else 10)
    )
    return resolve_paralysis_recovery(
        character_name=char_name,
        character_cn=char_cn,
        turns_remaining=payload.turns_remaining,
        melee_round=payload.melee_round,
        rng=_make_rng(payload.seed),
    )


@router.post("/incapacitated-turn")
async def api_incapacitated_turn(
    request: Request,
    payload: IncapacitatedTurnRequest,
) -> dict[str, Any]:
    """Advance one turn of Death Field / shock incapacitation and report recovery."""
    store = _get_store(request)
    stored_sheet: CharacterSheet | None = None
    if payload.char_id:
        stored_sheet = _load_character_or_404(store, payload.char_id)

    char_name = (
        payload.character_name
        or (stored_sheet.name if stored_sheet is not None else "Explorer")
    )
    return resolve_incapacitated_turn(
        character_name=char_name,
        turns_remaining=payload.turns_remaining,
        melee_round=payload.melee_round,
        rng=_make_rng(payload.seed),
    )


@router.post("/rest-turn")
async def api_rest_turn(
    request: Request,
    payload: RestTurnRequest,
) -> dict[str, Any]:
    """Sit out an attack to catch breath (1978 p.21: -1 weapon fatigue) and take a +1 AC defensive guard."""
    data = _get_game_data(request)
    store = _get_store(request)
    stored_sheet: CharacterSheet | None = None
    if payload.char_id:
        stored_sheet = _load_character_or_404(store, payload.char_id)

    char_name = (
        payload.character_name
        or (stored_sheet.name if stored_sheet is not None else "Explorer")
    )
    base_ps = (
        payload.physical_strength
        if payload.physical_strength is not None
        else (stored_sheet.attributes.physical_strength if stored_sheet is not None else 10)
    )
    effective_ps = min(36, (base_ps + payload.ps_bonus) * (2 if payload.mental_physical_double else 1))

    weapon = payload.weapon
    if weapon is None and payload.weapon_id and stored_sheet is not None:
        target_id = payload.weapon_id.strip().lower()
        weapon = next(
            (w for w in stored_sheet.equipped_weapons if w.id.lower() == target_id),
            None,
        )

    return resolve_player_rest_turn(
        data,
        character_name=char_name,
        melee_round=payload.melee_round,
        fatigue_round=payload.fatigue_round,
        weapon=weapon,
        physical_strength=effective_ps,
        mental_physical_double=payload.mental_physical_double,
        rng=_make_rng(payload.seed),
    )


@router.post("/aftermath")
async def api_combat_aftermath(
    request: Request,
    payload: AftermathRequest,
) -> dict[str, Any]:
    """Award 1978 XP and optional salvage, optionally persisting to a saved character."""
    data = _get_game_data(request)
    store = _get_store(request)

    clean_combat_id = (payload.combat_id or "").strip()
    target_sheet: CharacterSheet | None = None
    claimed_ids: list[str] = []
    haven_state: dict[str, Any] = {}
    if payload.char_id and payload.save_to_character:
        target_sheet = _load_character_or_404(store, payload.char_id)
        haven_state = (
            copy.deepcopy(target_sheet.haven_state)
            if isinstance(target_sheet.haven_state, dict)
            else {}
        )
        claimed_ids = [
            str(cid).strip()
            for cid in (haven_state.get("claimed_combat_ids") or [])
            if str(cid).strip()
        ]
        if clean_combat_id and clean_combat_id in claimed_ids:
            raise HTTPException(
                status_code=409,
                detail="Combat aftermath for this encounter has already been claimed.",
            )

    xp_sheet = target_sheet if target_sheet is not None else (
        _load_character_or_404(store, payload.char_id) if payload.char_id else None
    )
    aftermath = resolve_combat_aftermath(
        data,
        defeated_max_hps=payload.defeated_max_hps,
        roll_salvage_loot=payload.roll_salvage,
        rng=_make_rng(payload.seed),
        character=xp_sheet,
    )

    meta_rng = (
        random.Random(int(payload.seed) ^ 0x51F3)
        if payload.seed is not None
        else random.Random()
    )
    salvage = aftermath.get("salvage")
    domars_found = 0
    added_inv_index: int | None = None
    relic_name: str | None = None

    if isinstance(salvage, dict):
        matched = salvage.get("matched_item")
        pouch_domars = (
            None
            if matched
            else parse_salvage_domar_pouch(str(salvage.get("description") or ""), rng=meta_rng)
        )
        if pouch_domars is not None:
            domars_found = pouch_domars
            aftermath["domars_found"] = domars_found
            aftermath["log_line"] = (
                f"Combat victory! Earned {aftermath['xp_awarded']} XP from "
                f"{aftermath['defeated_count']} defeated foe(s). "
                f"Recovered a weathered coin stash holding +{domars_found} Domars!"
            )
        elif not matched and meta_rng.random() < 0.30:
            # Upgrade ~30% of non-pouch combat salvage into a cloaked Ancient Relic so Artifact Lab shines
            random_art = roll_random_artifact(data, rng=meta_rng)
            salvage["matched_item"] = random_art["item"]
            salvage["condition"] = random_art["condition"]
            chart_label = str(random_art["item"].get("chart") or "A").upper()
            cond = str(random_art["condition"]["condition"])
            aftermath["log_line"] = (
                f"Combat victory! Earned {aftermath['xp_awarded']} XP from "
                f"{aftermath['defeated_count']} defeated foe(s). "
                f"Salvage (d100={salvage['roll']}): Unidentified Ancient Relic "
                f"(Chart {chart_label}, Condition: {cond}) — examine in Artifact Lab to identify."
            )

    saved_sheet: CharacterSheet | None = None
    expedition_return_synced = False
    expedition_return: dict[str, Any] | None = None
    expedition_return_conflict: str | None = None
    if target_sheet is not None:
        sheet = target_sheet
        inventory = list(sheet.inventory)
        new_domars = int(sheet.domars) + domars_found

        if isinstance(salvage, dict) and domars_found == 0:
            matched = salvage.get("matched_item")
            cond = salvage["condition"]["condition"]
            if matched:
                chart_label = str(matched.get("chart") or "A").strip().upper()
                artifact_id = str(matched.get("id") or "").strip()
                item_name = f"Unidentified Ancient Relic (Chart {chart_label}, d100={salvage['roll']})"
                relic_name = item_name
                item_notes = (
                    f"Combat salvage · Condition: {cond} "
                    f"({salvage['condition']['chance_of_functioning']}% works). "
                    f"Examine in Artifact Lab to identify."
                )
                inventory.append(
                    InventoryItem(
                        name=item_name,
                        quantity=1,
                        notes=item_notes,
                        relic_artifact_id=artifact_id[:120],
                        relic_condition=str(cond)[:80],
                        relic_chart=chart_label[:8],
                    )
                )
            else:
                item_name = str(salvage["description"])[:160]
                item_notes = f"Combat salvage (d100={salvage['roll']}, Condition: {cond})."
                inventory.append(
                    InventoryItem(
                        name=item_name,
                        quantity=1,
                        notes=item_notes,
                    )
                )
            added_inv_index = len(inventory) - 1

        new_hp = (
            payload.remaining_hp
            if payload.remaining_hp is not None
            else sheet.current_hp
        )
        stats = {**default_campaign_stats(), **(sheet.campaign_stats or {})}
        stats["combats_won"] = int(stats.get("combats_won", 0)) + 1
        if domars_found > 0:
            stats["domars_earned"] = int(stats.get("domars_earned", 0)) + domars_found

        exp_state = sheet.expedition_state if isinstance(sheet.expedition_state, dict) else None
        j_day = int(exp_state.get("day", 1)) if exp_state else 1
        j_watch = int(exp_state.get("watch", 1)) if exp_state else 1
        watch_labels = {1: "Dawn", 2: "Morning", 3: "Midday", 4: "Afternoon", 5: "Dusk", 6: "Night"}
        j_hex = (
            f"({int(exp_state.get('current_q', 0))}, {int(exp_state.get('current_r', 0))})"
            if exp_state
            else "Arena"
        )
        journal_entry = {
            "id": f"jrnl-{uuid.uuid4().hex[:8]}",
            "day": j_day,
            "watch": j_watch,
            "watch_label": watch_labels.get(j_watch, "Midday"),
            "hex_coord": j_hex,
            "terrain": "clear",
            "event_type": "combat",
            "title": f"Combat Victory (+{int(aftermath['xp_awarded'])} XP)",
            "flavor": str(aftermath["log_line"]),
            "mechanics": (
                f"Defeated {aftermath['defeated_count']} foe(s); HP {new_hp}/{sheet.max_hp}"
                + (f"; +{domars_found} Domars" if domars_found > 0 else "")
                + (f"; recovered {relic_name}" if relic_name else "")
                + "."
            ),
        }
        updated_journal = [journal_entry, *list(sheet.campaign_journal or [])][:120]

        if clean_combat_id:
            claimed_ids.append(clean_combat_id)
            haven_state["claimed_combat_ids"] = claimed_ids[-40:]

        updated = sheet.model_copy(
            update={
                "xp": sheet.xp + int(aftermath["xp_awarded"]),
                "domars": new_domars,
                "current_hp": new_hp,
                "inventory": inventory,
                "campaign_stats": stats,
                "campaign_journal": updated_journal,
                "haven_state": haven_state,
            }
        )
        if payload.companion_robot_state is not None:
            destroyed_slugs = _get_destroyed_workshop_slugs(request, updated)
            updated = sync_companion_combat_state(
                updated,
                payload.companion_robot_state,
                destroyed_slugs=destroyed_slugs,
            )
        companion_bond_update: dict[str, Any] | None = None
        if payload.sync_expedition_outcome in (None, "victory"):
            companion_bond_update, updated = award_companion_bond_xp(
                updated,
                15,
                reason=f"Victory over {payload.creature_name or 'wasteland foe'}",
            )
        if payload.sync_expedition_outcome is not None:
            try:
                exp_return_res, updated = record_expedition_combat_return(
                    updated,
                    outcome=payload.sync_expedition_outcome,
                    creature_name=payload.creature_name or "wasteland foe",
                    xp_awarded=int(aftermath.get("xp_awarded") or 0),
                    expedition_id=payload.expedition_id,
                    encounter_id=payload.encounter_id,
                    combat_id=clean_combat_id or None,
                    rng=_make_rng(payload.seed),
                    data=data,
                )
                expedition_return_synced = True
                expedition_return = exp_return_res
            except ExpeditionConflictError as exc:
                expedition_return_conflict = str(exc)
        updated = refresh_explorer_titles(updated)
        saved_sheet = store.save_character(updated)
        if payload.companion_robot_state is not None:
            _sync_companions_to_workshop(request, saved_sheet)

    response: dict[str, Any] = {
        **aftermath,
        "combat_id": clean_combat_id or None,
        "domars_found": domars_found,
        "inventory_index": added_inv_index,
        "relic_name": relic_name,
        "companion_bond_update": companion_bond_update if target_sheet is not None else None,
        "saved": saved_sheet is not None,
        "character": saved_sheet.model_dump(mode="json") if saved_sheet is not None else None,
    }
    if payload.sync_expedition_outcome is not None and target_sheet is not None:
        response["expedition_return_synced"] = expedition_return_synced
        if expedition_return is not None:
            response["expedition_return"] = expedition_return
        if expedition_return_conflict is not None:
            response["expedition_return_conflict"] = expedition_return_conflict
    if saved_sheet is not None:
        response["experience_status"] = get_experience_status(saved_sheet)
    return response
