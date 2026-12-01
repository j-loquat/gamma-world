"""Referee Workbench API routes for Gamma World v2."""

from __future__ import annotations

import random
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.engine.data_store import GameData
from app.engine.encounters import (
    list_alliances,
    list_terrains,
    roll_alliance_encounter,
    roll_reaction,
    roll_terrain_encounter,
)
from app.engine.matrices import (
    resolve_mental_attack,
    resolve_physical_attack_m1,
    resolve_physical_attack_m2,
    resolve_poison,
    resolve_radiation,
)

router = APIRouter(prefix="/api/referee", tags=["referee"])


def _get_game_data(request: Request) -> GameData:
    return request.app.state.game_data


def _make_rng(seed: int | None) -> random.Random:
    return random.Random(seed) if seed is not None else random.Random()


class TerrainEncounterRequest(BaseModel):
    terrain: str = Field(..., min_length=1, max_length=64)
    seed: int | None = None


class ReactionRollRequest(BaseModel):
    charisma: int = Field(..., ge=3, le=18)
    pc_type: str = "PSH"
    npc_type: str = "PSH"
    offer_modifier: int = Field(default=0, ge=-5, le=5)
    seed: int | None = None


class AllianceCheckRequest(BaseModel):
    seed: int | None = None


class PhysicalCombatRequest(BaseModel):
    mode: Literal["matrix1", "matrix2"] = "matrix1"
    weapon_class: int | None = Field(default=None, ge=1, le=16)
    attacker_hd: int | str | None = None
    target_ac: int = Field(..., ge=1, le=10)
    dx_score: int = Field(default=10, ge=1, le=30)
    fatigue_penalty: int = Field(default=0, ge=-20, le=20)
    seed: int | None = None


class MentalCombatRequest(BaseModel):
    attacker_ms: int = Field(..., ge=3, le=18)
    defender_ms: int = Field(..., ge=3, le=18)
    seed: int | None = None


class PoisonHazardRequest(BaseModel):
    intensity: int = Field(..., ge=3, le=18)
    constitution: int = Field(..., ge=3, le=18)
    seed: int | None = None


class RadiationHazardRequest(BaseModel):
    intensity: int = Field(..., ge=3, le=18)
    constitution: int = Field(..., ge=3, le=18)
    roll_mutation_on_m: bool = True
    seed: int | None = None


@router.get("/reference")
async def get_referee_reference(
    request: Request,
    q: str | None = Query(default=None, description="Optional Cryptic Alliance filter"),
) -> dict[str, Any]:
    """Return reference metadata for terrains, alliances, weapon/armor classes, and matrices."""
    data = _get_game_data(request)
    if not isinstance(data.matrices, dict):
        raise HTTPException(status_code=503, detail="Matrices dataset is not loaded")

    matrices = data.matrices
    m1 = matrices["physical_attack_matrix_1"]
    m2 = matrices["physical_attack_matrix_2"]
    mental = matrices["mental_attack_matrix"]
    poison = matrices["poison_matrix"]
    radiation = matrices["radiation_matrix"]
    charisma = matrices["attribute_modifiers"]["charisma"]

    return {
        "terrains": list_terrains(data),
        "alliances": list_alliances(data, query=q),
        "alliance_encounter_chance": (
            data.alliances.get("encounter_chance", {})
            if isinstance(data.alliances, dict)
            else {}
        ),
        "weapon_classes": matrices.get("weapon_classes", []),
        "armor_classes": matrices.get("armor_classes", []),
        "fatigue_factors": matrices.get("fatigue_factors", {}),
        "hit_dice_brackets": m2.get("brackets", []),
        "character_types": ["PSH", "Humanoid", "Mutated Animal"],
        "matrices": {
            "source": matrices.get("source", ""),
            "physical_attack_matrix_1": {
                "die": m1.get("die", "1d20"),
                "notes": m1.get("notes", ""),
            },
            "physical_attack_matrix_2": {
                "die": m2.get("die", "1d20"),
                "notes": m2.get("notes", ""),
                "brackets": m2.get("brackets", []),
            },
            "mental_attack_matrix": {
                "die": mental.get("die", "1d20"),
                "legend": mental.get("legend", {}),
                "advancement_rule": mental.get("advancement_rule", ""),
            },
            "poison_matrix": {
                "legend": poison.get("legend", {}),
                "antidote_rule": poison.get("antidote_rule", ""),
                "notes": poison.get("notes", ""),
            },
            "radiation_matrix": {
                "legend": radiation.get("legend", {}),
                "notes": radiation.get("notes", ""),
            },
            "reaction_table_2d6": charisma.get("reaction_table_2d6", []),
        },
    }


@router.post("/encounter")
async def api_roll_terrain_encounter(
    request: Request,
    payload: TerrainEncounterRequest,
) -> dict[str, Any]:
    """Roll a random wilderness encounter for one of the 7 terrains."""
    data = _get_game_data(request)
    try:
        return roll_terrain_encounter(
            data,
            terrain=payload.terrain,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/reaction")
async def api_roll_reaction(
    request: Request,
    payload: ReactionRollRequest,
) -> dict[str, Any]:
    """Roll an NPC/creature reaction check with Charisma and inter-type modifiers."""
    data = _get_game_data(request)
    try:
        return roll_reaction(
            data,
            charisma=payload.charisma,
            pc_type=payload.pc_type,
            npc_type=payload.npc_type,
            offer_modifier=payload.offer_modifier,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/alliance-check")
async def api_roll_alliance_check(
    request: Request,
    payload: AllianceCheckRequest | None = None,
) -> dict[str, Any]:
    """Check the 75%/day Cryptic Alliance encounter table."""
    data = _get_game_data(request)
    seed = payload.seed if payload is not None else None
    try:
        return roll_alliance_encounter(data, rng=_make_rng(seed))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/combat/physical")
async def api_resolve_physical_combat(
    request: Request,
    payload: PhysicalCombatRequest,
) -> dict[str, Any]:
    """Resolve Physical Attack Matrix I (armed) or Matrix II (unarmed creature)."""
    data = _get_game_data(request)
    rng = _make_rng(payload.seed)
    try:
        if payload.mode == "matrix1":
            if payload.weapon_class is None:
                raise ValueError("weapon_class is required when mode is 'matrix1'")
            return resolve_physical_attack_m1(
                data,
                weapon_class=payload.weapon_class,
                target_ac=payload.target_ac,
                dx_score=payload.dx_score,
                fatigue_penalty=payload.fatigue_penalty,
                rng=rng,
            )
        if payload.attacker_hd is None:
            raise ValueError("attacker_hd is required when mode is 'matrix2'")
        return resolve_physical_attack_m2(
            data,
            attacker_hd=payload.attacker_hd,
            target_ac=payload.target_ac,
            rng=rng,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/combat/mental")
async def api_resolve_mental_combat(
    request: Request,
    payload: MentalCombatRequest,
) -> dict[str, Any]:
    """Resolve a psionic attack on the Mental Attack Matrix."""
    data = _get_game_data(request)
    try:
        return resolve_mental_attack(
            data,
            attacker_ms=payload.attacker_ms,
            defender_ms=payload.defender_ms,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/hazard/poison")
async def api_resolve_poison(
    request: Request,
    payload: PoisonHazardRequest,
) -> dict[str, Any]:
    """Resolve a Poison Matrix check."""
    data = _get_game_data(request)
    try:
        return resolve_poison(
            data,
            intensity=payload.intensity,
            constitution=payload.constitution,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/hazard/radiation")
async def api_resolve_radiation(
    request: Request,
    payload: RadiationHazardRequest,
) -> dict[str, Any]:
    """Resolve a Radiation Matrix check, optionally rolling a mutation on M."""
    data = _get_game_data(request)
    try:
        return resolve_radiation(
            data,
            intensity=payload.intensity,
            constitution=payload.constitution,
            roll_mutation_on_m=payload.roll_mutation_on_m,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
