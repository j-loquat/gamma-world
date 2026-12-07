"""Character generation, roster CRUD, play-sheet updates, and dual-mode AI routes."""

from __future__ import annotations

import random
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.engine.character_store import (
    CharacterStore,
    CharacterUpdateRequest,
    validate_char_id,
)
from app.engine.characters import (
    CharacterSheet,
    CharacterSummary,
    FinalizeCharacterRequest,
    GenerateCharacterRequest,
    GenerateCharacterResponse,
    finalize_character,
    generate_character,
)
from app.engine.data_store import GameData
from app.engine.experience import (
    award_experience,
    get_experience_status,
    roll_experience_bonus,
)
from app.server.ai_bridge import build_character_prompt, generate_backstory_byok

router = APIRouter(prefix="/api/characters", tags=["characters"])


class SaveCharacterRequest(BaseModel):
    character: CharacterSheet
    portrait_base64: str | None = None


class PromptRequest(BaseModel):
    character: CharacterSheet
    kind: Literal["backstory", "portrait"] = "backstory"


class PromptResponse(BaseModel):
    kind: Literal["backstory", "portrait"]
    character_name: str
    prompt: str


class AiBackstoryRequest(BaseModel):
    character: CharacterSheet


class DeleteCharacterResponse(BaseModel):
    deleted: bool
    id: str


class RollExperienceBonusRequest(BaseModel):
    seed: int | None = None


class AwardExperienceRequest(BaseModel):
    amount: int = Field(..., ge=1, le=10_000_000)
    reason: str = Field(default="", max_length=240)


def _get_game_data(request: Request) -> GameData:
    return request.app.state.game_data


def _get_store(request: Request) -> CharacterStore:
    return request.app.state.character_store


@router.post("/generate", response_model=GenerateCharacterResponse)
async def api_generate_character(
    request: Request,
    payload: GenerateCharacterRequest,
) -> GenerateCharacterResponse:
    data = _get_game_data(request)
    rng = random.Random(payload.seed) if payload.seed is not None else random.Random()
    return generate_character(payload, data, rng=rng)


@router.post("/finalize", response_model=CharacterSheet)
async def api_finalize_character(
    request: Request,
    payload: FinalizeCharacterRequest,
) -> CharacterSheet:
    data = _get_game_data(request)
    try:
        return finalize_character(payload, data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/prompt", response_model=PromptResponse)
async def api_character_prompt(
    request: Request,
    payload: PromptRequest,
) -> PromptResponse:
    data = _get_game_data(request)
    prompt = build_character_prompt(
        payload.character,
        kind=payload.kind,
        world_backstory=data.backstory,
    )
    return PromptResponse(
        kind=payload.kind,
        character_name=payload.character.name or "Unnamed Wanderer",
        prompt=prompt,
    )


@router.post("/ai-backstory")
async def api_ai_backstory(
    request: Request,
    payload: AiBackstoryRequest,
) -> JSONResponse:
    data = _get_game_data(request)
    ok, result = await generate_backstory_byok(
        payload.character,
        world_backstory=data.backstory,
    )
    if not ok:
        return JSONResponse(status_code=503, content=result)
    return JSONResponse(status_code=200, content=result)


@router.get("", response_model=list[CharacterSummary])
async def api_list_characters(
    request: Request,
    q: str | None = Query(default=None, description="Search character name, type, or mutations"),
    character_type: str | None = Query(
        default=None,
        alias="type",
        description="Filter by character type",
    ),
) -> list[CharacterSummary]:
    store = _get_store(request)
    return store.list_characters(query=q, character_type=character_type)


@router.post("", response_model=CharacterSheet, status_code=201)
async def api_save_character(
    request: Request,
    payload: SaveCharacterRequest,
) -> CharacterSheet:
    store = _get_store(request)
    try:
        return store.save_character(payload.character, portrait_base64=payload.portrait_base64)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{char_id}", response_model=CharacterSheet)
async def api_get_character(request: Request, char_id: str) -> CharacterSheet:
    try:
        safe_id = validate_char_id(char_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Character not found") from exc

    store = _get_store(request)
    sheet = store.get_character(safe_id)
    if sheet is None:
        raise HTTPException(status_code=404, detail=f"Character '{safe_id}' not found")
    return sheet


@router.put("/{char_id}", response_model=CharacterSheet)
async def api_update_character(
    request: Request,
    char_id: str,
    payload: CharacterUpdateRequest,
) -> CharacterSheet:
    try:
        safe_id = validate_char_id(char_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Character not found") from exc

    store = _get_store(request)
    try:
        updated = store.update_character(safe_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if updated is None:
        raise HTTPException(status_code=404, detail=f"Character '{safe_id}' not found")
    return updated


@router.delete("/{char_id}", response_model=DeleteCharacterResponse)
async def api_delete_character(request: Request, char_id: str) -> dict[str, Any]:
    try:
        safe_id = validate_char_id(char_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Character not found") from exc

    store = _get_store(request)
    deleted = store.delete_character(safe_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Character '{safe_id}' not found")
    return {"deleted": True, "id": safe_id}


@router.get("/{char_id}/experience")
async def api_get_character_experience(request: Request, char_id: str) -> dict[str, Any]:
    """Return a saved character's 1978 XP milestone progress and pending bonus rolls."""
    try:
        safe_id = validate_char_id(char_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Character not found") from exc

    store = _get_store(request)
    sheet = store.get_character(safe_id)
    if sheet is None:
        raise HTTPException(status_code=404, detail=f"Character '{safe_id}' not found")
    return get_experience_status(sheet)


@router.post("/{char_id}/experience/roll-bonus")
async def api_roll_experience_bonus(
    request: Request,
    char_id: str,
    payload: RollExperienceBonusRequest | None = None,
) -> dict[str, Any]:
    """Roll 1d10 on the 1978 Experience Bonus Matrix for the next pending milestone."""
    try:
        safe_id = validate_char_id(char_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Character not found") from exc

    store = _get_store(request)
    sheet = store.get_character(safe_id)
    if sheet is None:
        raise HTTPException(status_code=404, detail=f"Character '{safe_id}' not found")

    data = _get_game_data(request)
    seed = payload.seed if payload is not None else None
    rng = random.Random(seed) if seed is not None else random.Random()

    try:
        bonus, updated = roll_experience_bonus(sheet, data=data, rng=rng)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return {
        "bonus": bonus,
        "experience_status": get_experience_status(saved),
        "character": saved.model_dump(mode="json"),
    }


@router.post("/{char_id}/experience/award")
async def api_award_experience(
    request: Request,
    char_id: str,
    payload: AwardExperienceRequest,
) -> dict[str, Any]:
    """Award positive experience points to a saved character and persist the updated sheet."""
    try:
        safe_id = validate_char_id(char_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Character not found") from exc

    store = _get_store(request)
    sheet = store.get_character(safe_id)
    if sheet is None:
        raise HTTPException(status_code=404, detail=f"Character '{safe_id}' not found")

    try:
        result, updated = award_experience(sheet, amount=payload.amount, reason=payload.reason)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return {
        "xp_awarded": result["xp_awarded"],
        "new_xp": saved.xp,
        "reason": result["reason"],
        "experience_status": get_experience_status(saved),
        "character": saved.model_dump(mode="json"),
    }
