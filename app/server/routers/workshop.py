"""Phase 4 FastAPI router: Mutant Creature & Plant Lab and Robotic Unit Workshop."""

from __future__ import annotations

import random
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.engine.character_store import CharacterStore, validate_char_id
from app.engine.data_store import GameData
from app.engine.workshop import (
    build_combat_creature_from_robot,
    build_custom_robot,
    generate_mutant_creature,
    list_plant_mutations,
    list_robot_archetypes,
    roll_companion_robot,
)
from app.engine.workshop_store import (
    WorkshopStore,
    assign_robot_to_character,
    repair_companion_on_character,
    validate_workshop_slug,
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


class SaveWorkshopCreationRequest(BaseModel):
    kind: Literal["mutant_creature", "robot"]
    data: dict[str, Any]
    name: str | None = Field(default=None, max_length=120)


class AssignRobotRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    robot_slug: str | None = Field(default=None, max_length=96)
    robot_data: dict[str, Any] | None = None


class RollCompanionRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    tier: Literal["random", "utility", "medical_recon", "security"] = "random"
    name: str | None = Field(default=None, max_length=120)
    seed: int | None = None


class RepairCompanionRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)


def _get_game_data(request: Request) -> GameData:
    return request.app.state.game_data


def _get_workshop_store(request: Request) -> WorkshopStore:
    store = getattr(request.app.state, "workshop_store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="Workshop store is not initialized.")
    return store


def _get_character_store(request: Request) -> CharacterStore:
    store = getattr(request.app.state, "character_store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="Character store is not initialized.")
    return store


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


@router.get("/saved")
async def api_list_saved_workshop_creations(
    request: Request,
    kind: Literal["mutant_creature", "robot"] | None = Query(default=None),
) -> dict[str, Any]:
    """List saved custom mutant creatures and/or robotic units."""
    store = _get_workshop_store(request)
    try:
        items = store.list_creatures(kind=kind)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"count": len(items), "items": items}


@router.get("/saved/{slug}")
async def api_get_saved_workshop_creation(
    request: Request,
    slug: str,
) -> dict[str, Any]:
    """Return a single saved combat-ready workshop creation by slug."""
    store = _get_workshop_store(request)
    try:
        safe_slug = validate_workshop_slug(slug)
        item = store.get_creature(safe_slug)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Saved workshop creation not found") from exc
    if item is None:
        raise HTTPException(status_code=404, detail=f"Saved creation '{safe_slug}' not found")
    return item


@router.post("/saved")
async def api_save_workshop_creation(
    request: Request,
    payload: SaveWorkshopCreationRequest,
) -> dict[str, Any]:
    """Persist a generated mutant creature or robotic unit for Combat Arena and roster use."""
    store = _get_workshop_store(request)
    try:
        if payload.kind == "mutant_creature":
            return store.save_mutant_creature(payload.data, custom_name=payload.name)
        return store.save_robot(payload.data, custom_name=payload.name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/saved/{slug}")
async def api_delete_saved_workshop_creation(
    request: Request,
    slug: str,
) -> dict[str, Any]:
    """Delete a saved custom workshop creation by slug."""
    store = _get_workshop_store(request)
    try:
        safe_slug = validate_workshop_slug(slug)
        deleted = store.delete_creature(safe_slug)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Saved workshop creation not found") from exc
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Saved creation '{safe_slug}' not found")
    return {"deleted": True, "slug": safe_slug}


@router.post("/assign-robot")
async def api_assign_robot_companion(
    request: Request,
    payload: AssignRobotRequest,
) -> dict[str, Any]:
    """Assign a saved or custom robotic unit as a companion on a saved explorer."""
    char_store = _get_character_store(request)
    workshop_store = _get_workshop_store(request)
    data = _get_game_data(request)

    try:
        safe_char_id = validate_char_id(payload.char_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    character = char_store.get_character(safe_char_id)
    if character is None:
        raise HTTPException(status_code=404, detail=f"Character '{safe_char_id}' not found")

    robot_entry: dict[str, Any] | None = None
    if payload.robot_slug:
        try:
            safe_robot_slug = validate_workshop_slug(payload.robot_slug)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        robot_entry = workshop_store.get_creature(safe_robot_slug)
        if robot_entry is not None and robot_entry.get("workshop_kind") != "robot":
            raise HTTPException(
                status_code=400,
                detail=f"Workshop entry '{safe_robot_slug}' is not a robotic unit.",
            )
        if robot_entry is None and isinstance(data.robots, dict):
            archetype = next(
                (
                    arch
                    for arch in data.robots.get("archetypes", [])
                    if isinstance(arch, dict) and str(arch.get("id", "")).lower() == safe_robot_slug
                ),
                None,
            )
            if archetype is not None:
                robot_entry = build_combat_creature_from_robot(archetype, slug=safe_robot_slug)
        if robot_entry is None:
            raise HTTPException(
                status_code=404, detail=f"Robot '{safe_robot_slug}' not found"
            )
    elif payload.robot_data is not None:
        robot_entry = payload.robot_data
    else:
        raise HTTPException(
            status_code=400,
            detail="Either robot_slug or robot_data must be provided.",
        )

    try:
        companion_rec, updated_char = assign_robot_to_character(character, robot_entry)
        saved = char_store.save_character(updated_char)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "companion": companion_rec,
        "character": saved.model_dump(mode="json"),
    }


@router.delete("/assign-robot/{char_id}/{robot_slug}")
async def api_remove_robot_companion(
    request: Request,
    char_id: str,
    robot_slug: str,
) -> dict[str, Any]:
    """Remove an assigned companion robot from a saved explorer and persist the sheet."""
    char_store = _get_character_store(request)
    try:
        safe_char_id = validate_char_id(char_id)
        safe_robot_slug = validate_workshop_slug(robot_slug)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Character or robot not found") from exc

    character = char_store.get_character(safe_char_id)
    if character is None:
        raise HTTPException(status_code=404, detail=f"Character '{safe_char_id}' not found")

    removed: list[dict[str, Any]] = []
    remaining: list[dict[str, Any]] = []
    for comp in character.companions:
        if isinstance(comp, dict) and (
            comp.get("slug") == safe_robot_slug or comp.get("id") == safe_robot_slug
        ):
            removed.append(comp)
        else:
            remaining.append(comp)
    if not removed:
        raise HTTPException(
            status_code=404,
            detail=f"Companion robot '{safe_robot_slug}' not assigned to '{safe_char_id}'",
        )

    workshop_store = getattr(request.app.state, "workshop_store", None)
    if workshop_store is not None:
        workshop_store.update_robot_companion_state(safe_robot_slug, removed[-1])

    updated = character.model_copy(update={"companions": remaining})
    saved = char_store.save_character(updated)
    return saved.model_dump(mode="json")


@router.post("/roll-companion")
async def api_roll_companion_robot(
    request: Request,
    payload: RollCompanionRequest,
) -> dict[str, Any]:
    """Roll a balanced 1978 Gamma World field companion robot and attach it to a saved explorer."""
    char_store = _get_character_store(request)
    data = _get_game_data(request)

    try:
        safe_char_id = validate_char_id(payload.char_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    character = char_store.get_character(safe_char_id)
    if character is None:
        raise HTTPException(status_code=404, detail=f"Character '{safe_char_id}' not found")

    rng = random.Random(payload.seed) if payload.seed is not None else random.Random()
    try:
        rolled = roll_companion_robot(
            data=data,
            character=character,
            tier=payload.tier,
            name=payload.name,
            rng=rng,
        )
        companion_rec, updated_char = assign_robot_to_character(character, rolled)
        saved = char_store.save_character(updated_char)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "companion": companion_rec,
        "character": saved.model_dump(mode="json"),
    }


@router.post("/repair-companion")
async def api_repair_companion_robot(
    request: Request,
    payload: RepairCompanionRequest,
) -> dict[str, Any]:
    """Field-repair a surviving damaged companion robot using Domars."""
    char_store = _get_character_store(request)
    data = _get_game_data(request)

    try:
        safe_char_id = validate_char_id(payload.char_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    character = char_store.get_character(safe_char_id)
    if character is None:
        raise HTTPException(status_code=404, detail=f"Character '{safe_char_id}' not found")

    try:
        result, updated_char = repair_companion_on_character(character, data)
        saved = char_store.save_character(updated_char)
        workshop_store = getattr(request.app.state, "workshop_store", None)
        repaired_comp = result.get("companion")
        if workshop_store is not None and isinstance(repaired_comp, dict):
            comp_slug = str(repaired_comp.get("slug") or repaired_comp.get("id") or "").strip()
            if comp_slug:
                try:
                    safe_comp_slug = validate_workshop_slug(comp_slug)
                    workshop_store.update_robot_companion_state(safe_comp_slug, repaired_comp)
                except ValueError:
                    pass
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        **result,
        "character": saved.model_dump(mode="json"),
    }
