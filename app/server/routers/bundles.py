"""FastAPI router for portable explorer/colony bundles and Illustrated Chronicle Zines."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.engine.bundles import (
    build_chronicle_zine_payload,
    export_colony_bundle,
    export_explorer_bundle,
    import_colony_bundle,
    import_explorer_bundle,
)
from app.engine.character_store import CharacterStore, validate_char_id
from app.engine.characters import CharacterSheet
from app.engine.data_store import GameData
from app.engine.shared_haven import SharedHavenStore, build_shared_haven_view
from app.server.ai_bridge import (
    build_chronicle_recap_prompt,
    generate_chronicle_recap_byok,
    is_byok_configured,
)

router = APIRouter(prefix="/api/bundles", tags=["bundles"])


class ExplorerBundleImportRequest(BaseModel):
    bundle: dict[str, Any]
    new_name: str | None = Field(default=None, max_length=120)


class ColonyBundleImportRequest(BaseModel):
    bundle: dict[str, Any]
    merge_mode: Literal["merge", "replace"] = "merge"


def _get_game_data(request: Request) -> GameData:
    return request.app.state.game_data


def _get_char_store(request: Request) -> CharacterStore:
    return request.app.state.character_store


def _get_shared_store(request: Request) -> SharedHavenStore:
    return request.app.state.shared_haven_store


def _load_character_or_404(store: CharacterStore, char_id: str) -> CharacterSheet:
    try:
        safe_id = validate_char_id(char_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Character not found") from exc
    sheet = store.get_character(safe_id)
    if sheet is None:
        raise HTTPException(status_code=404, detail=f"Character '{safe_id}' not found")
    return sheet


@router.get("/ai-status")
async def api_bundle_ai_status() -> dict[str, bool]:
    """Report whether optional BYOK Gemini API is configured without leaking any key."""
    return {"byok_configured": is_byok_configured()}


@router.post("/explorer/import", status_code=201)
async def api_import_explorer_bundle(
    request: Request,
    payload: ExplorerBundleImportRequest,
) -> dict[str, Any]:
    """Validate and import a portable explorer bundle as a new collision-free character."""
    store = _get_char_store(request)
    try:
        saved = import_explorer_bundle(
            store,
            payload.bundle,
            new_name=payload.new_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "imported": True,
        "character": saved.model_dump(mode="json"),
    }


@router.get("/explorer/{char_id}")
async def api_export_explorer_bundle(
    request: Request,
    char_id: str,
) -> dict[str, Any]:
    """Export an explorer sheet and optional portrait PNG as a portable JSON bundle."""
    store = _get_char_store(request)
    try:
        return export_explorer_bundle(store, char_id)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=404, detail="Character not found") from exc


@router.get("/colony")
async def api_export_colony_bundle(request: Request) -> dict[str, Any]:
    """Export the Broken Spindle Shared Haven colony locker bundle."""
    return export_colony_bundle(_get_shared_store(request))


@router.post("/colony/import")
async def api_import_colony_bundle(
    request: Request,
    payload: ColonyBundleImportRequest,
) -> dict[str, Any]:
    """Import a Broken Spindle Shared Haven colony locker bundle (merge or replace)."""
    shared_store = _get_shared_store(request)
    try:
        saved = import_colony_bundle(
            shared_store,
            payload.bundle,
            merge_mode=payload.merge_mode,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "imported": True,
        "merge_mode": payload.merge_mode,
        "shared_haven": build_shared_haven_view(saved),
    }


@router.get("/chronicle/{char_id}")
async def api_get_chronicle_zine(
    request: Request,
    char_id: str,
) -> dict[str, Any]:
    """Return the offline Illustrated Campaign Chronicle Zine payload and copy-paste recap prompt."""
    sheet = _load_character_or_404(_get_char_store(request), char_id)
    chronicle = build_chronicle_zine_payload(_get_game_data(request), sheet)
    return {
        "chronicle": chronicle,
        "recap_prompt": build_chronicle_recap_prompt(sheet, chronicle),
        "byok_configured": is_byok_configured(),
    }


@router.post("/chronicle/{char_id}/ai-recap")
async def api_generate_chronicle_ai_recap(
    request: Request,
    char_id: str,
) -> JSONResponse:
    """Optionally generate a pulp paperback Chronicle Zine recap via BYOK Gemini Flash."""
    sheet = _load_character_or_404(_get_char_store(request), char_id)
    chronicle = build_chronicle_zine_payload(_get_game_data(request), sheet)
    ok, result = await generate_chronicle_recap_byok(sheet, chronicle)
    if not ok:
        return JSONResponse(status_code=503, content=result)
    return JSONResponse(status_code=200, content=result)
