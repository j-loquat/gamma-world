"""FastAPI router for Broken Spindle Shared Haven Locker & Fallen Explorer Rescue Runs."""

from __future__ import annotations

import copy
import random
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.engine.character_store import CharacterStore, validate_char_id
from app.engine.characters import CharacterSheet
from app.engine.data_store import GameData
from app.engine.expedition import (
    ExpeditionAlreadyActiveError,
    start_rescue_expedition,
)
from app.engine.experience import get_experience_status
from app.engine.inventory_state import MAX_CURRENCY_VALUE, InventoryConflictError
from app.engine.shared_haven import (
    SharedHavenConflictError,
    SharedHavenStore,
    build_shared_haven_view,
    cancel_distress_beacon,
    deposit_item_to_locker,
    drop_distress_beacon,
    mark_beacon_rescue_started,
    transfer_locker_domars,
    withdraw_item_from_locker,
)

router = APIRouter(prefix="/api/shared-haven", tags=["shared-haven"])


class DepositItemRequest(BaseModel):
    item_uid: str | None = Field(default=None, max_length=64)
    inventory_index: int | None = Field(default=None, ge=0, le=500)
    quantity: int = Field(default=1, ge=1, le=99999)
    expected_inventory_revision: int | None = Field(default=None, ge=0)
    expected_locker_revision: int | None = Field(default=None, ge=0)


class WithdrawItemRequest(BaseModel):
    locker_item_uid: str = Field(..., min_length=1, max_length=64)
    quantity: int = Field(default=1, ge=1, le=99999)
    expected_locker_revision: int | None = Field(default=None, ge=0)


class TransferDomarsRequest(BaseModel):
    direction: Literal["deposit", "withdraw"]
    amount: int = Field(..., ge=1, le=MAX_CURRENCY_VALUE)
    expected_locker_revision: int | None = Field(default=None, ge=0)


class LaunchRescueRequest(BaseModel):
    beacon_id: str = Field(..., min_length=1, max_length=64)
    seed: int | None = None


def _get_game_data(request: Request) -> GameData:
    return request.app.state.game_data


def _get_char_store(request: Request) -> CharacterStore:
    return request.app.state.character_store


def _get_shared_store(request: Request) -> SharedHavenStore:
    return request.app.state.shared_haven_store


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


@router.get("")
async def api_get_shared_haven(
    request: Request,
    char_id: str | None = Query(default=None, max_length=96),
) -> dict[str, Any]:
    """Return the Broken Spindle Shared Locker items, Domars treasury, and active SOS beacons."""
    shared_store = _get_shared_store(request)
    sheet: CharacterSheet | None = None
    if char_id is not None and char_id.strip():
        sheet = _load_character_or_404(_get_char_store(request), char_id.strip())
    return build_shared_haven_view(shared_store.load(), sheet)


@router.post("/{char_id}/deposit-item")
async def api_deposit_item(
    request: Request,
    char_id: str,
    payload: DepositItemRequest,
) -> dict[str, Any]:
    """Deposit an owned pack item into the colony locker while preserving all fidelity fields."""
    char_store = _get_char_store(request)
    shared_store = _get_shared_store(request)
    sheet = _load_character_or_404(char_store, char_id)
    try:
        result, updated_state, updated_char = deposit_item_to_locker(
            shared_store.load(),
            sheet,
            item_uid=payload.item_uid,
            inventory_index=payload.inventory_index,
            quantity=payload.quantity,
            expected_inventory_revision=payload.expected_inventory_revision,
            expected_locker_revision=payload.expected_locker_revision,
        )
    except (SharedHavenConflictError, InventoryConflictError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved_state = shared_store.save(updated_state)
    saved_char = char_store.save_character(updated_char)
    return {
        **result,
        "shared_haven": build_shared_haven_view(saved_state, saved_char),
        "character": saved_char.model_dump(mode="json"),
    }


@router.post("/{char_id}/withdraw-item")
async def api_withdraw_item(
    request: Request,
    char_id: str,
    payload: WithdrawItemRequest,
) -> dict[str, Any]:
    """Withdraw a stored item from the colony locker into an explorer's pack."""
    char_store = _get_char_store(request)
    shared_store = _get_shared_store(request)
    sheet = _load_character_or_404(char_store, char_id)
    try:
        result, updated_state, updated_char = withdraw_item_from_locker(
            shared_store.load(),
            sheet,
            locker_item_uid=payload.locker_item_uid,
            quantity=payload.quantity,
            expected_locker_revision=payload.expected_locker_revision,
        )
    except (SharedHavenConflictError, InventoryConflictError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved_state = shared_store.save(updated_state)
    saved_char = char_store.save_character(updated_char)
    return {
        **result,
        "shared_haven": build_shared_haven_view(saved_state, saved_char),
        "character": saved_char.model_dump(mode="json"),
    }


@router.post("/{char_id}/domars")
async def api_transfer_domars(
    request: Request,
    char_id: str,
    payload: TransferDomarsRequest,
) -> dict[str, Any]:
    """Deposit or withdraw Domars between an explorer's purse and the colony treasury."""
    char_store = _get_char_store(request)
    shared_store = _get_shared_store(request)
    sheet = _load_character_or_404(char_store, char_id)
    try:
        result, updated_state, updated_char = transfer_locker_domars(
            shared_store.load(),
            sheet,
            direction=payload.direction,
            amount=payload.amount,
            expected_locker_revision=payload.expected_locker_revision,
        )
    except SharedHavenConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved_state = shared_store.save(updated_state)
    saved_char = char_store.save_character(updated_char)
    return {
        **result,
        "shared_haven": build_shared_haven_view(saved_state, saved_char),
        "character": saved_char.model_dump(mode="json"),
    }


@router.post("/{char_id}/drop-beacon")
async def api_drop_beacon(request: Request, char_id: str) -> dict[str, Any]:
    """Emit an idempotent SOS distress beacon from a fallen or stasis-locked explorer."""
    char_store = _get_char_store(request)
    shared_store = _get_shared_store(request)
    sheet = _load_character_or_404(char_store, char_id)
    try:
        result, updated_state, updated_char = drop_distress_beacon(
            shared_store.load(),
            sheet,
        )
    except SharedHavenConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved_state = (
        shared_store.save(updated_state)
        if not result.get("already_active")
        else updated_state
    )
    saved_char = char_store.save_character(updated_char)
    return {
        **result,
        "shared_haven": build_shared_haven_view(saved_state, saved_char),
        "character": saved_char.model_dump(mode="json"),
    }


@router.post("/{char_id}/cancel-beacon")
async def api_cancel_beacon(request: Request, char_id: str) -> dict[str, Any]:
    """Cancel an explorer's active SOS distress beacon cleanly."""
    char_store = _get_char_store(request)
    shared_store = _get_shared_store(request)
    sheet = _load_character_or_404(char_store, char_id)

    current_state = shared_store.load()
    cancelled, updated_state = cancel_distress_beacon(current_state, sheet.id or char_id)
    saved_state = shared_store.save(updated_state) if cancelled else current_state

    saved_char = sheet
    if isinstance(sheet.expedition_state, dict) and sheet.expedition_state.get("distress_beacon_id"):
        exp = copy.deepcopy(sheet.expedition_state)
        exp.pop("distress_beacon_id", None)
        saved_char = char_store.save_character(
            sheet.model_copy(deep=True, update={"expedition_state": exp})
        )

    return {
        "cancelled": cancelled,
        "shared_haven": build_shared_haven_view(saved_state, saved_char),
        "character": saved_char.model_dump(mode="json"),
    }


@router.post("/{char_id}/launch-rescue")
async def api_launch_rescue(
    request: Request,
    char_id: str,
    payload: LaunchRescueRequest,
) -> dict[str, Any]:
    """Launch a rescue expedition for another explorer's active SOS beacon."""
    data = _get_game_data(request)
    char_store = _get_char_store(request)
    shared_store = _get_shared_store(request)
    rescuer = _load_character_or_404(char_store, char_id)

    try:
        beacon, updated_state = mark_beacon_rescue_started(
            shared_store.load(),
            payload.beacon_id,
            rescuer,
        )
        result, updated_rescuer = start_rescue_expedition(
            data,
            rescuer,
            beacon,
            rng=_make_rng(payload.seed),
        )
    except (SharedHavenConflictError, ExpeditionAlreadyActiveError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved_state = shared_store.save(updated_state)
    saved_rescuer = char_store.save_character(updated_rescuer)
    return {
        **result,
        "beacon": beacon,
        "shared_haven": build_shared_haven_view(saved_state, saved_rescuer),
        "experience_status": get_experience_status(saved_rescuer),
        "character": saved_rescuer.model_dump(mode="json"),
    }
