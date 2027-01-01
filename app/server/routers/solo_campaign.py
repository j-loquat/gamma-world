"""FastAPI router for unified solo campaign lifecycle (start, status, end)."""

from __future__ import annotations

import random
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.engine.character_store import CharacterStore, validate_char_id
from app.engine.characters import CharacterSheet
from app.engine.data_store import GameData
from app.engine.expedition import get_haven_outpost_state
from app.engine.shared_haven import (
    SharedHavenStore,
    build_shared_haven_view,
    cancel_distress_beacon,
)
from app.engine.solo_campaign import (
    DEFAULT_CAMPAIGN_PRESET_ID,
    CampaignConflictError,
    end_solo_campaign,
    get_active_campaign,
    get_campaign_presets_catalog,
    get_campaign_spine_status,
    get_faction_clocks_view,
    get_frontier_memory_view,
    get_haven_facility_catalog,
    has_active_campaign,
    perform_campaign_spine_action,
    perform_faction_clock_action,
    start_solo_campaign,
    upgrade_haven_facility,
)

router = APIRouter(prefix="/api/campaign", tags=["campaign"])


class StartCampaignRequest(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    preset_id: str | None = Field(default=None, max_length=80)
    seed: int | None = None
    seed_code: str | None = Field(default=None, max_length=80)
    ng_plus_tier: str = Field(default="standard", max_length=32)
    rules_modifiers: dict[str, bool] | None = None


class EndCampaignRequest(BaseModel):
    expected_revision: int | None = Field(default=None, ge=1)
    reason: str | None = Field(default=None, max_length=160)


class HavenUpgradeRequest(BaseModel):
    facility_id: str = Field(..., min_length=1, max_length=64)
    expected_revision: int | None = Field(default=None, ge=1)


class FactionClockActionRequest(BaseModel):
    clock_id: str = Field(..., min_length=1, max_length=64)
    action: str = Field(..., min_length=1, max_length=32)
    expected_revision: int | None = Field(default=None, ge=1)


class CampaignSpineActionRequest(BaseModel):
    action: str = Field(..., min_length=1, max_length=64)
    quest_id: str | None = Field(default=None, max_length=64)
    path: str | None = Field(default=None, max_length=64)
    alliance_id: str | None = Field(default=None, max_length=80)
    finale_choice: str | None = Field(default=None, max_length=64)
    expected_revision: int | None = Field(default=None, ge=1)


def _get_game_data(request: Request) -> GameData:
    return request.app.state.game_data


def _get_store(request: Request) -> CharacterStore:
    return request.app.state.character_store


def _get_shared_haven_store(request: Request) -> SharedHavenStore | None:
    return getattr(request.app.state, "shared_haven_store", None)


def _haven_with_shared(request: Request, data: GameData, sheet: CharacterSheet) -> dict[str, Any]:
    haven = get_haven_outpost_state(data, sheet)
    shared_store = _get_shared_haven_store(request)
    if shared_store is not None:
        haven["shared_haven"] = build_shared_haven_view(shared_store.load(), sheet)
    return haven


def _load_character_or_404(store: CharacterStore, char_id: str) -> CharacterSheet:
    try:
        safe_id = validate_char_id(char_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Character not found") from exc
    sheet = store.get_character(safe_id)
    if sheet is None:
        raise HTTPException(status_code=404, detail=f"Character '{safe_id}' not found")
    return sheet


@router.get("/presets")
async def api_get_campaign_presets(
    request: Request,
    char_id: str | None = None,
) -> dict[str, Any]:
    """Return all 4 Vintage 1978 campaign cartridges, NG+ tiers, and optional modifiers.

    Registered strictly before ``/{char_id}`` so ``/presets`` is never matched as an ID.
    """
    sheet: CharacterSheet | None = None
    if char_id:
        store = _get_store(request)
        sheet = _load_character_or_404(store, char_id)
    return get_campaign_presets_catalog(sheet)


@router.get("/{char_id}")
async def api_get_campaign_status(request: Request, char_id: str) -> dict[str, Any]:
    """Return active solo campaign state and mutually exclusive start/end flags."""
    store = _get_store(request)
    sheet = _load_character_or_404(store, char_id)
    active = has_active_campaign(sheet)
    campaign = get_active_campaign(sheet) if active else None
    return {
        "char_id": sheet.id or char_id,
        "active": active,
        "can_start": not active,
        "can_end": active,
        "campaign": campaign,
        "spine_status": get_campaign_spine_status(sheet),
        "facility_catalog": get_haven_facility_catalog(sheet),
        "faction_clocks": get_faction_clocks_view(sheet),
        "frontier_memory": get_frontier_memory_view(sheet),
        "character": sheet.model_dump(mode="json"),
    }


@router.post("/{char_id}/start")
async def api_start_campaign(
    request: Request,
    char_id: str,
    payload: StartCampaignRequest | None = None,
) -> dict[str, Any]:
    """Start a fresh solo campaign on a campaign-free explorer."""
    store = _get_store(request)
    data = _get_game_data(request)
    sheet = _load_character_or_404(store, char_id)

    title = payload.title if payload is not None else None
    preset_id = (
        payload.preset_id
        if (payload is not None and payload.preset_id)
        else DEFAULT_CAMPAIGN_PRESET_ID
    )
    ng_plus_tier = payload.ng_plus_tier if payload is not None else "standard"
    seed_code: str | int | None = None
    if payload is not None:
        if payload.seed_code is not None:
            seed_code = payload.seed_code
        elif payload.seed is not None:
            seed_code = payload.seed
    rules_modifiers = payload.rules_modifiers if payload is not None else None
    rng = random.Random(payload.seed) if (payload is not None and payload.seed is not None) else None

    try:
        result, updated = start_solo_campaign(
            sheet,
            title=title,
            preset_id=preset_id,
            ng_plus_tier=ng_plus_tier,
            seed_code=seed_code,
            rules_modifiers=rules_modifiers,
            rng=rng,
        )
    except CampaignConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    haven = _haven_with_shared(request, data, saved)
    return {
        **result,
        "haven": haven,
        "character": saved.model_dump(mode="json"),
    }


@router.post("/{char_id}/end")
async def api_end_campaign(
    request: Request,
    char_id: str,
    payload: EndCampaignRequest | None = None,
) -> dict[str, Any]:
    """End an explorer's active solo campaign and preserve permanent explorer data."""
    store = _get_store(request)
    sheet = _load_character_or_404(store, char_id)

    expected_revision = payload.expected_revision if payload is not None else None
    reason = payload.reason if payload is not None else None

    try:
        result, updated = end_solo_campaign(
            sheet,
            expected_revision=expected_revision,
            reason=reason,
        )
    except CampaignConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    shared_store = _get_shared_haven_store(request)
    if shared_store is not None and saved.id:
        cancelled, next_shared = cancel_distress_beacon(shared_store.load(), saved.id)
        if cancelled:
            shared_store.save(next_shared)
    return {
        **result,
        "character": saved.model_dump(mode="json"),
    }


@router.post("/{char_id}/haven-upgrade")
async def api_upgrade_haven_facility(
    request: Request,
    char_id: str,
    payload: HavenUpgradeRequest,
) -> dict[str, Any]:
    """Upgrade one of Haven Outpost's 5 facilities by 1 rank."""
    store = _get_store(request)
    data = _get_game_data(request)
    sheet = _load_character_or_404(store, char_id)

    try:
        result, updated = upgrade_haven_facility(
            sheet,
            payload.facility_id,
            expected_revision=payload.expected_revision,
        )
    except CampaignConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    haven = _haven_with_shared(request, data, saved)
    return {
        **result,
        "haven": haven,
        "character": saved.model_dump(mode="json"),
    }


@router.post("/{char_id}/clock-action")
async def api_faction_clock_action(
    request: Request,
    char_id: str,
    payload: FactionClockActionRequest,
) -> dict[str, Any]:
    """Run an Archive Hearth Disrupt or Support counter-op against a regional Faction Clock."""
    store = _get_store(request)
    data = _get_game_data(request)
    sheet = _load_character_or_404(store, char_id)

    try:
        result, updated = perform_faction_clock_action(
            sheet,
            payload.clock_id,
            payload.action,
            expected_revision=payload.expected_revision,
        )
    except CampaignConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    haven = _haven_with_shared(request, data, saved)
    return {
        **result,
        "haven": haven,
        "character": saved.model_dump(mode="json"),
    }


@router.post("/{char_id}/spine-action")
async def api_campaign_spine_action(
    request: Request,
    char_id: str,
    payload: CampaignSpineActionRequest,
) -> dict[str, Any]:
    """Execute one 4-Act Campaign Spine, NPC Story Chain, Convergence, or Finale action."""
    store = _get_store(request)
    data = _get_game_data(request)
    sheet = _load_character_or_404(store, char_id)

    try:
        result, updated = perform_campaign_spine_action(
            sheet,
            payload.action,
            quest_id=payload.quest_id,
            path=payload.path,
            alliance_id=payload.alliance_id,
            finale_choice=payload.finale_choice,
            expected_revision=payload.expected_revision,
        )
    except CampaignConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    haven = _haven_with_shared(request, data, saved)
    return {
        **result,
        "haven": haven,
        "character": saved.model_dump(mode="json"),
    }
