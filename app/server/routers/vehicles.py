"""FastAPI router for Wasteland Motor Pool & Road-Warrior Convoys."""

from __future__ import annotations

import random
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.engine.character_store import CharacterStore, validate_char_id
from app.engine.characters import CharacterSheet
from app.engine.inventory_state import InventoryConflictError
from app.engine.vehicles import (
    buy_frontier_vehicle,
    commission_vehicle_from_inventory,
    decommission_vehicle_to_inventory,
    get_motor_pool_view,
    refuel_vehicle,
    repair_vehicle,
    select_active_vehicle,
)

router = APIRouter(prefix="/api/vehicles", tags=["vehicles"])


class CommissionVehicleRequest(BaseModel):
    item_uid: str | None = Field(default=None, max_length=64)
    inventory_index: int | None = Field(default=None, ge=0, le=1000)
    expected_inventory_revision: int | None = Field(default=None, ge=0)


class DecommissionVehicleRequest(BaseModel):
    vehicle_uid: str = Field(..., min_length=1, max_length=64)


class BuyFrontierVehicleRequest(BaseModel):
    catalog_id: str = Field(..., min_length=1, max_length=80)


class SelectVehicleRequest(BaseModel):
    vehicle_uid: str | None = Field(default=None, max_length=64)


class RefuelVehicleRequest(BaseModel):
    vehicle_uid: str | None = Field(default=None, max_length=64)
    use_inventory_item: bool = False


class RepairVehicleRequest(BaseModel):
    vehicle_uid: str | None = Field(default=None, max_length=64)
    tune_condition: bool = False
    seed: int | None = None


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


def _response_payload(result: dict[str, Any], saved: CharacterSheet) -> dict[str, Any]:
    payload: dict[str, Any] = {
        **result,
        "motor_pool": get_motor_pool_view(saved),
        "character": saved.model_dump(mode="json"),
    }
    if isinstance(saved.expedition_state, dict):
        payload["expedition"] = saved.expedition_state
    return payload


@router.get("/{char_id}")
async def api_get_motor_pool(request: Request, char_id: str) -> dict[str, Any]:
    """Return the explorer's Haven Motor Pool, active rig, pack vehicles, and fuel stocks."""
    store = _get_store(request)
    sheet = _load_character_or_404(store, char_id)
    payload: dict[str, Any] = {
        "char_id": sheet.id or char_id,
        "motor_pool": get_motor_pool_view(sheet),
        "character": sheet.model_dump(mode="json"),
    }
    if isinstance(sheet.expedition_state, dict):
        payload["expedition"] = sheet.expedition_state
    return payload


@router.post("/{char_id}/commission")
async def api_commission_vehicle(
    request: Request,
    char_id: str,
    payload: CommissionVehicleRequest,
) -> dict[str, Any]:
    """Commission an identified vehicle from pack inventory into the Haven Motor Pool."""
    store = _get_store(request)
    sheet = _load_character_or_404(store, char_id)
    try:
        result, updated = commission_vehicle_from_inventory(
            sheet,
            item_uid=payload.item_uid,
            inventory_index=payload.inventory_index,
            expected_inventory_revision=payload.expected_inventory_revision,
        )
    except InventoryConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return _response_payload(result, saved)


@router.post("/{char_id}/decommission")
async def api_decommission_vehicle(
    request: Request,
    char_id: str,
    payload: DecommissionVehicleRequest,
) -> dict[str, Any]:
    """Decommission a Motor Pool rig safely back into pack inventory."""
    store = _get_store(request)
    sheet = _load_character_or_404(store, char_id)
    try:
        result, updated = decommission_vehicle_to_inventory(sheet, payload.vehicle_uid)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return _response_payload(result, saved)


@router.post("/{char_id}/buy-frontier")
async def api_buy_frontier_vehicle(
    request: Request,
    char_id: str,
    payload: BuyFrontierVehicleRequest,
) -> dict[str, Any]:
    """Purchase a Frontier Outpost transport at Haven for Domars."""
    store = _get_store(request)
    sheet = _load_character_or_404(store, char_id)
    try:
        result, updated = buy_frontier_vehicle(sheet, payload.catalog_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return _response_payload(result, saved)


@router.post("/{char_id}/select")
async def api_select_vehicle(
    request: Request,
    char_id: str,
    payload: SelectVehicleRequest,
) -> dict[str, Any]:
    """Select an active Motor Pool rig for expedition deployment, or null to go on foot."""
    store = _get_store(request)
    sheet = _load_character_or_404(store, char_id)
    try:
        result, updated = select_active_vehicle(sheet, payload.vehicle_uid)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return _response_payload(result, saved)


@router.post("/{char_id}/refuel")
async def api_refuel_vehicle(
    request: Request,
    char_id: str,
    payload: RefuelVehicleRequest,
) -> dict[str, Any]:
    """Refuel a Motor Pool or deployed vehicle at Haven or from pack fuel/cells."""
    store = _get_store(request)
    sheet = _load_character_or_404(store, char_id)
    try:
        result, updated = refuel_vehicle(
            sheet,
            payload.vehicle_uid,
            use_inventory_item=payload.use_inventory_item,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return _response_payload(result, saved)


@router.post("/{char_id}/repair")
async def api_repair_vehicle(
    request: Request,
    char_id: str,
    payload: RepairVehicleRequest,
) -> dict[str, Any]:
    """Service a rig at Haven for Domars or run a field Jury-Rig repair (+1 watch)."""
    store = _get_store(request)
    sheet = _load_character_or_404(store, char_id)
    try:
        result, updated = repair_vehicle(
            sheet,
            payload.vehicle_uid,
            tune_condition=payload.tune_condition,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return _response_payload(result, saved)
