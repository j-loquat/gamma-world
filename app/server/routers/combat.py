"""Equipment Outfitter and Combat Arena API routes for Gamma World v2."""

from __future__ import annotations

import random
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.engine.character_store import (
    CharacterStore,
    CharacterUpdateRequest,
    validate_char_id,
)
from app.engine.characters import (
    CharacterSheet,
    EquippedWeapon,
    InventoryItem,
    has_total_carapace,
)
from app.engine.combat import (
    resolve_combat_aftermath,
    resolve_inventory_item_use,
    resolve_monster_turn,
    resolve_paralysis_recovery,
    resolve_player_mental_attack,
    resolve_player_weapon_attack,
    start_combat,
)
from app.engine.creatures import get_creature
from app.engine.data_store import GameData
from app.engine.equipment import (
    equip_item_on_character,
    get_outfitter_catalog,
    heal_character,
)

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


class EquipRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=120)
    action: Literal[
        "equip_weapon",
        "unequip_weapon",
        "equip_armor",
        "unequip_armor",
        "toggle_shield",
    ]
    item_id: str | None = Field(default=None, max_length=120)
    spend_domars: bool = False


class HealRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=120)
    mode: Literal["rest_day", "medi_kit", "stim_dose"]
    seed: int | None = None


class StartCombatRequest(BaseModel):
    creature_slug: str = Field(..., min_length=1, max_length=120)
    char_id: str | None = Field(default=None, max_length=120)
    wild: bool = False
    encounter_individuals: list[dict[str, Any]] | None = None
    seed: int | None = None


class PlayerAttackRequest(BaseModel):
    char_id: str | None = Field(default=None, max_length=120)
    character: CharacterSheet | None = None
    weapon_id: str | None = Field(default=None, max_length=120)
    weapon: EquippedWeapon | None = None
    target_ac: int = Field(..., ge=1, le=10)
    target_hp: int = Field(..., ge=0, le=9999)
    melee_round: int = Field(default=1, ge=1, le=200)
    ps_bonus: int = Field(default=0, ge=-10, le=20)
    dx_bonus: int = Field(default=0, ge=-10, le=20)
    target_immunities: list[str] | None = None
    target_name: str | None = Field(default=None, max_length=120)
    save_ammo: bool = True
    seed: int | None = None


class PlayerMentalRequest(BaseModel):
    char_id: str | None = Field(default=None, max_length=120)
    character: CharacterSheet | None = None
    mutation_name: str = Field(..., min_length=1, max_length=160)
    target_ms: int = Field(..., ge=3, le=18)
    target_hp: int = Field(..., ge=0, le=9999)
    melee_round: int = Field(default=1, ge=1, le=200)
    last_mental_blast_round: int | None = Field(default=None, ge=1, le=200)
    target_immunities: list[str] | None = None
    target_name: str | None = Field(default=None, max_length=120)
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
    character_ms: int | None = Field(default=None, ge=3, le=18)
    force_field_hp: int = Field(default=0, ge=0, le=9999)
    has_total_carapace: bool | None = None
    save_hp: bool = False
    seed: int | None = None


class UseInventoryRequest(BaseModel):
    char_id: str | None = Field(default=None, max_length=120)
    character: CharacterSheet | None = None
    inventory_index: int = Field(..., ge=0, le=1000)
    target_ac: int = Field(default=10, ge=1, le=10)
    target_hp: int = Field(default=10, ge=0, le=9999)
    melee_round: int = Field(default=1, ge=1, le=200)
    ps_bonus: int = Field(default=0, ge=-10, le=20)
    dx_bonus: int = Field(default=0, ge=-10, le=20)
    target_immunities: list[str] | None = None
    target_name: str | None = Field(default=None, max_length=120)
    save_changes: bool = True
    seed: int | None = None


class ParalysisCheckRequest(BaseModel):
    char_id: str | None = Field(default=None, max_length=120)
    character_name: str | None = Field(default=None, max_length=120)
    character_cn: int | None = Field(default=None, ge=3, le=18)
    turns_remaining: int = Field(default=3, ge=1, le=50)
    melee_round: int = Field(default=1, ge=1, le=200)
    seed: int | None = None


class AftermathRequest(BaseModel):
    defeated_max_hps: list[int] = Field(default_factory=list)
    char_id: str | None = Field(default=None, max_length=120)
    remaining_hp: int | None = Field(default=None, ge=-999, le=9999)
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
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return store.save_character(updated)


@router.post("/heal")
async def api_heal_character(
    request: Request,
    payload: HealRequest,
) -> dict[str, Any]:
    """Heal a saved character via Rest (1d6), Stim Dose (2d6), or Medi-Kit (3d6)."""
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)

    try:
        result = heal_character(sheet, mode=payload.mode, rng=_make_rng(payload.seed))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.update_character(
        sheet.id or payload.char_id,
        CharacterUpdateRequest(current_hp=result["current_hp"]),
    )
    return {
        **result,
        "character": saved.model_dump(mode="json") if saved is not None else None,
    }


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

    try:
        return start_combat(
            data,
            creature_slug=payload.creature_slug,
            character=character,
            wild=payload.wild,
            encounter_individuals=payload.encounter_individuals,
            rng=_make_rng(payload.seed),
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
        melee_round=payload.melee_round,
        ps_bonus=payload.ps_bonus,
        dx_bonus=payload.dx_bonus,
        target_immunities=payload.target_immunities,
        target_name=payload.target_name or "the target",
        rng=_make_rng(payload.seed),
    )

    if (
        stored_sheet is not None
        and payload.save_ammo
        and result["shots_remaining"] != weapon.shots_remaining
    ):
        updated_weapons = [
            w.model_copy(update={"shots_remaining": result["shots_remaining"]})
            if w.id == weapon.id
            else w
            for w in stored_sheet.equipped_weapons
        ]
        store.update_character(
            stored_sheet.id or payload.char_id or "",
            CharacterUpdateRequest(equipped_weapons=updated_weapons),
        )

    return result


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
        rng=_make_rng(payload.seed),
    )


@router.post("/monster-turn")
async def api_monster_turn(
    request: Request,
    payload: MonsterTurnRequest,
) -> dict[str, Any]:
    """Resolve living monsters' attacks (Matrix II), hazards, and 1978 Morale."""
    data = _get_game_data(request)
    store = _get_store(request)

    creature = get_creature(data, payload.creature_slug)
    if creature is None:
        raise HTTPException(
            status_code=404,
            detail=f"Creature '{payload.creature_slug}' not found",
        )

    stored_sheet: CharacterSheet | None = None
    if payload.char_id:
        stored_sheet = _load_character_or_404(store, payload.char_id)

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

    char_ms = (
        payload.character_ms
        if payload.character_ms is not None
        else (stored_sheet.attributes.mental_strength if stored_sheet is not None else 10)
    )

    carapace_defense = (
        payload.has_total_carapace
        if payload.has_total_carapace is not None
        else (has_total_carapace(stored_sheet.physical_mutations) if stored_sheet is not None else False)
    )

    char_name = (
        payload.character_name
        or (stored_sheet.name if stored_sheet is not None else "the explorer")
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
        character_name=char_name,
        rng=_make_rng(payload.seed),
    )

    if stored_sheet is not None and payload.save_hp:
        store.update_character(
            stored_sheet.id or payload.char_id or "",
            CharacterUpdateRequest(current_hp=result["new_character_hp"]),
        )

    return result


@router.post("/use-inventory")
async def api_use_inventory_item(
    request: Request,
    payload: UseInventoryRequest,
) -> dict[str, Any]:
    """Use a throwable, Medi-Kit, Stim Dose, weapon, or armor directly from character inventory."""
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
            target_ac=payload.target_ac,
            target_hp=payload.target_hp,
            melee_round=payload.melee_round,
            ps_bonus=payload.ps_bonus,
            dx_bonus=payload.dx_bonus,
            target_immunities=payload.target_immunities,
            target_name=payload.target_name or "the target",
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if stored_sheet is not None and payload.save_changes:
        saved = store.save_character(updated_char)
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


@router.post("/aftermath")
async def api_combat_aftermath(
    request: Request,
    payload: AftermathRequest,
) -> dict[str, Any]:
    """Award 1978 XP and optional salvage, optionally persisting to a saved character."""
    data = _get_game_data(request)
    store = _get_store(request)

    aftermath = resolve_combat_aftermath(
        data,
        defeated_max_hps=payload.defeated_max_hps,
        roll_salvage_loot=payload.roll_salvage,
        rng=_make_rng(payload.seed),
    )

    saved_sheet: CharacterSheet | None = None
    if payload.char_id and payload.save_to_character:
        sheet = _load_character_or_404(store, payload.char_id)
        inventory = list(sheet.inventory)
        salvage = aftermath.get("salvage")
        if salvage:
            matched = salvage.get("matched_item")
            cond = salvage["condition"]["condition"]
            if matched:
                chart_label = matched.get("chart") or "A"
                item_name = f"Unidentified Ancient Relic (Chart {chart_label}, d100={salvage['roll']})"
                item_notes = (
                    f"Combat salvage · Condition: {cond} "
                    f"({salvage['condition']['chance_of_functioning']}% works). "
                    f"Examine in Artifact Lab to identify."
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
        new_hp = (
            payload.remaining_hp
            if payload.remaining_hp is not None
            else sheet.current_hp
        )
        updated = sheet.model_copy(
            update={
                "xp": sheet.xp + int(aftermath["xp_awarded"]),
                "current_hp": new_hp,
                "inventory": inventory,
            }
        )
        saved_sheet = store.save_character(updated)

    return {
        **aftermath,
        "saved": saved_sheet is not None,
        "character": saved_sheet.model_dump(mode="json") if saved_sheet is not None else None,
    }
