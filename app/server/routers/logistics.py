"""FastAPI router for character-scoped wasteland logistics, reloading, and companion bonds."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.engine.character_store import CharacterStore, validate_char_id
from app.engine.characters import CharacterSheet
from app.engine.inventory_state import InventoryConflictError
from app.engine.logistics import (
    build_logistics_status,
    install_companion_module,
    reload_explorer_gear,
)
from app.engine.solo_campaign import CampaignConflictError
from app.engine.workshop_store import validate_workshop_slug

router = APIRouter(prefix="/api/logistics", tags=["logistics"])


class ReloadGearRequest(BaseModel):
    target_kind: Literal["weapon", "companion_screen"] = "weapon"
    weapon_uid: str | None = Field(default=None, max_length=64)
    weapon_id: str | None = Field(default=None, max_length=120)
    source: Literal["cell", "ammo", "haven_bench"] = "cell"
    cell_uid: str | None = Field(default=None, max_length=64)
    expected_revision: int | None = Field(default=None, ge=0)


class InstallCompanionModuleRequest(BaseModel):
    module_id: str = Field(..., min_length=1, max_length=64)
    expected_revision: int | None = Field(default=None, ge=1)


def _get_store(request: Request) -> CharacterStore:
    return request.app.state.character_store


def _load_character_or_404(store: CharacterStore, char_id: str) -> CharacterSheet:
    try:
        safe_id = validate_char_id(char_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Character not found") from exc
    sheet = store.get_character(safe_id)
    if sheet is None:
        raise HTTPException(status_code=404, detail=f"Character '{safe_id}' not found")
    return sheet


def _sync_custom_robot(request: Request, companion: dict[str, Any] | None) -> None:
    workshop_store = getattr(request.app.state, "workshop_store", None)
    if workshop_store is None or not isinstance(companion, dict):
        return
    comp_slug = str(companion.get("slug") or companion.get("id") or "").strip()
    if not comp_slug:
        return
    try:
        safe_slug = validate_workshop_slug(comp_slug)
        workshop_store.update_robot_companion_state(safe_slug, companion)
    except ValueError:
        pass


@router.get("/{char_id}")
async def api_get_logistics_status(request: Request, char_id: str) -> dict[str, Any]:
    """Return character-scoped rations, cells, ammo, reloadable gear, and companion bond status."""
    store = _get_store(request)
    sheet = _load_character_or_404(store, char_id)
    return {
        "char_id": sheet.id or char_id,
        **build_logistics_status(sheet),
    }


@router.post("/{char_id}/reload")
async def api_reload_gear(
    request: Request,
    char_id: str,
    payload: ReloadGearRequest,
) -> dict[str, Any]:
    """Reload an equipped weapon or companion Energy Screen via cell, ammo clip, or Haven Solar Bench."""
    store = _get_store(request)
    sheet = _load_character_or_404(store, char_id)
    try:
        result, updated = reload_explorer_gear(
            sheet,
            target_kind=payload.target_kind,
            weapon_uid=payload.weapon_uid,
            weapon_id=payload.weapon_id,
            source=payload.source,
            cell_uid=payload.cell_uid,
            expected_revision=payload.expected_revision,
        )
    except InventoryConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    if payload.target_kind == "companion_screen" and saved.companions:
        for comp in saved.companions:
            if isinstance(comp, dict) and str(comp.get("status") or "active").lower() != "destroyed":
                _sync_custom_robot(request, comp)
                break
    return {
        **result,
        "logistics": build_logistics_status(saved),
        "character": saved.model_dump(mode="json"),
    }


@router.post("/{char_id}/companion/install-module")
async def api_install_companion_module(
    request: Request,
    char_id: str,
    payload: InstallCompanionModuleRequest,
) -> dict[str, Any]:
    """Permanently install a Robot Servicing Bay chassis module onto an active companion."""
    store = _get_store(request)
    sheet = _load_character_or_404(store, char_id)
    try:
        result, updated = install_companion_module(
            sheet,
            payload.module_id,
            expected_revision=payload.expected_revision,
        )
    except CampaignConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    _sync_custom_robot(request, result.get("companion"))
    return {
        **result,
        "logistics": build_logistics_status(saved),
        "character": saved.model_dump(mode="json"),
    }
