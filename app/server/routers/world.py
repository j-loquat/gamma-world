"""FastAPI router for the Gamma World 2471 World Atlas, Lore Codex, & Faction Standing."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from app.engine.character_store import CharacterStore, validate_char_id
from app.engine.data_store import GameData
from app.engine.world_lore import build_world_codex_payload

router = APIRouter(prefix="/api/world", tags=["world"])


def _get_game_data(request: Request) -> GameData:
    return request.app.state.game_data


def _get_store(request: Request) -> CharacterStore:
    return request.app.state.character_store


@router.get("/codex")
async def api_world_codex(
    request: Request,
    char_id: str | None = Query(default=None, description="Optional active explorer ID for live faction standing & unlocked lore"),
) -> dict[str, Any]:
    """Return the 2471 AD World Chronicle, 13 Cryptic Alliances standing, 24 Lore Slates, and Sector Atlas."""
    data = _get_game_data(request)
    store = _get_store(request)
    character = None
    if char_id:
        try:
            safe_id = validate_char_id(char_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail="Character not found") from exc
        character = store.get_character(safe_id)
        if character is None:
            raise HTTPException(status_code=404, detail=f"Character '{safe_id}' not found")
    return build_world_codex_payload(data, character)
