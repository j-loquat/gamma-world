"""FastAPI router for Milestone 6 Haven Defense Sieges ("The Red Siren")."""

from __future__ import annotations

import random
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.engine.character_store import CharacterStore, validate_char_id
from app.engine.characters import CharacterSheet
from app.engine.data_store import GameData
from app.engine.expedition import get_haven_outpost_state
from app.engine.haven_siege import (
    abandon_haven_siege,
    get_haven_siege_status,
    perform_haven_siege_action,
    resolve_haven_siege_combat_return,
    start_haven_siege,
)
from app.engine.shared_haven import SharedHavenStore, build_shared_haven_view
from app.engine.solo_campaign import CampaignConflictError

router = APIRouter(prefix="/api/siege", tags=["siege"])


class StartSiegeRequest(BaseModel):
    clock_id: str | None = Field(default=None, max_length=64)
    seed: int | None = None


class SiegeActionRequest(BaseModel):
    choice_id: str = Field(..., min_length=1, max_length=64)
    seed: int | None = None


class SiegeCombatReturnRequest(BaseModel):
    outcome: Literal["victory", "fled", "defeat"]
    seed: int | None = None


def _get_game_data(request: Request) -> GameData:
    return request.app.state.game_data


def _get_store(request: Request) -> CharacterStore:
    return request.app.state.character_store


def _haven_with_shared(request: Request, data: GameData, sheet: CharacterSheet) -> dict[str, Any]:
    haven = get_haven_outpost_state(data, sheet)
    shared_store: SharedHavenStore | None = getattr(request.app.state, "shared_haven_store", None)
    if shared_store is not None:
        haven["shared_haven"] = build_shared_haven_view(shared_store.load(), sheet)
    return haven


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


@router.get("/{char_id}")
async def api_get_siege_status(request: Request, char_id: str) -> dict[str, Any]:
    """Return Haven Red Siren status, eligible threat clocks, active siege, and defense bonuses."""
    store = _get_store(request)
    data = _get_game_data(request)
    sheet = _load_character_or_404(store, char_id)
    return {
        "char_id": sheet.id or char_id,
        "siege_status": get_haven_siege_status(sheet),
        "haven": _haven_with_shared(request, data, sheet),
        "character": sheet.model_dump(mode="json"),
    }


@router.post("/{char_id}/start")
async def api_start_siege(
    request: Request,
    char_id: str,
    payload: StartSiegeRequest | None = None,
) -> dict[str, Any]:
    """Launch a 4-phase Haven Defense Siege against an eligible threat clock."""
    store = _get_store(request)
    data = _get_game_data(request)
    sheet = _load_character_or_404(store, char_id)
    clock_id = payload.clock_id if payload is not None else None
    rng = _make_rng(payload.seed if payload is not None else None)

    try:
        result, updated = start_haven_siege(sheet, clock_id=clock_id, rng=rng)
    except CampaignConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return {
        **result,
        "haven": _haven_with_shared(request, data, saved),
        "character": saved.model_dump(mode="json"),
    }


@router.post("/{char_id}/action")
async def api_siege_action(
    request: Request,
    char_id: str,
    payload: SiegeActionRequest,
) -> dict[str, Any]:
    """Resolve one phase action during an active Haven Defense Siege."""
    store = _get_store(request)
    data = _get_game_data(request)
    sheet = _load_character_or_404(store, char_id)
    rng = _make_rng(payload.seed)

    try:
        result, updated = perform_haven_siege_action(
            data,
            sheet,
            payload.choice_id,
            rng=rng,
        )
    except CampaignConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return {
        **result,
        "haven": _haven_with_shared(request, data, saved),
        "character": saved.model_dump(mode="json"),
    }


@router.post("/{char_id}/combat-return")
async def api_siege_combat_return(
    request: Request,
    char_id: str,
    payload: SiegeCombatReturnRequest,
) -> dict[str, Any]:
    """Finalize the Gatehouse Vanguard Combat Arena duel."""
    store = _get_store(request)
    data = _get_game_data(request)
    sheet = _load_character_or_404(store, char_id)
    rng = _make_rng(payload.seed)

    try:
        result, updated = resolve_haven_siege_combat_return(
            data,
            sheet,
            outcome=payload.outcome,
            rng=rng,
        )
    except CampaignConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return {
        **result,
        "haven": _haven_with_shared(request, data, saved),
        "character": saved.model_dump(mode="json"),
    }


@router.post("/{char_id}/abandon")
async def api_abandon_siege(request: Request, char_id: str) -> dict[str, Any]:
    """Abandon an active Haven Defense Siege, paying bounded tribute and dropping clock to 3/6."""
    store = _get_store(request)
    data = _get_game_data(request)
    sheet = _load_character_or_404(store, char_id)

    try:
        result, updated = abandon_haven_siege(sheet)
    except CampaignConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return {
        **result,
        "haven": _haven_with_shared(request, data, saved),
        "character": saved.model_dump(mode="json"),
    }
