"""Phase 4 FastAPI router: Mutant Creature & Plant Lab and Robotic Unit Workshop."""

from __future__ import annotations

import random
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.engine.data_store import GameData
from app.engine.workshop import (
    build_custom_robot,
    generate_mutant_creature,
    list_plant_mutations,
    list_robot_archetypes,
)

router = APIRouter(prefix="/api/workshop", tags=["workshop"])


class MutantCreatureRequest(BaseModel):
    base_type: Literal["animal", "plant", "humanoid"] = "animal"
    generations: int | None = Field(default=None, ge=1, le=10)
    base_species: str | None = Field(default=None, max_length=120)
    seed: int | None = None


class PlantMutationsResponse(BaseModel):
    count: int
    total: int
    mutations: list[dict[str, Any]]


class BuildRobotRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    power_source: str = Field(..., min_length=1)
    sensors: list[str] = Field(..., min_length=1)
    control_mode: str = Field(..., min_length=1)
    construction: list[str] = Field(..., min_length=1)
    movement_kph: float = Field(..., ge=0, le=500)
    weapons: list[str] = Field(default_factory=list)
    security_stage: int = Field(default=1, ge=1, le=5)
    seed: int | None = None


def _get_game_data(request: Request) -> GameData:
    return request.app.state.game_data


@router.post("/mutant-creature")
async def api_generate_mutant_creature(
    request: Request,
    payload: MutantCreatureRequest,
) -> dict[str, Any]:
    """Generate a 1978 Gamma World 1E mutant animal, sentient plant, or humanoid."""
    data = _get_game_data(request)
    rng = random.Random(payload.seed) if payload.seed is not None else random.Random()
    try:
        return generate_mutant_creature(
            data=data,
            base_type=payload.base_type,
            generations=payload.generations,
            base_species=payload.base_species,
            rng=rng,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/plant-mutations", response_model=PlantMutationsResponse)
async def api_list_plant_mutations(
    request: Request,
    q: str | None = Query(default=None, max_length=120),
) -> PlantMutationsResponse:
    """List or search all 44 plant/vegetable mutations from plant_mutations.json."""
    data = _get_game_data(request)
    items = list_plant_mutations(data, query=q)
    return PlantMutationsResponse(
        count=len(items),
        total=len(data.plant_mutations),
        mutations=items,
    )


@router.get("/robots")
async def api_list_robots(request: Request) -> dict[str, Any]:
    """Return all 18 robotic archetypes, 5-Stage I.D. hierarchy, 7 color keys, and Design Checklist."""
    data = _get_game_data(request)
    try:
        return list_robot_archetypes(data)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/robots/build")
async def api_build_custom_robot(
    request: Request,
    payload: BuildRobotRequest,
) -> dict[str, Any]:
    """Build a custom 1978 robotic unit from Design Checklist selections."""
    data = _get_game_data(request)
    rng = random.Random(payload.seed) if payload.seed is not None else random.Random()
    try:
        return build_custom_robot(
            data=data,
            name=payload.name,
            power_source=payload.power_source,
            sensors=payload.sensors,
            control_mode=payload.control_mode,
            construction=payload.construction,
            movement_kph=payload.movement_kph,
            weapons=payload.weapons,
            security_stage=payload.security_stage,
            rng=rng,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
