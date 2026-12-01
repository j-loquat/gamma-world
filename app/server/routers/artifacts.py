"""FastAPI router for Gamma World v2 Artifact Examination Lab & Catalog."""

from __future__ import annotations

import random
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.engine.artifacts import (
    build_mystery_artifact_prompt,
    get_artifact_by_name_or_id,
    get_charts_metadata,
    get_currency_exchange,
    list_artifact_categories,
    list_artifacts,
    list_common_items,
    roll_random_artifact,
    roll_salvage,
    step_examination,
)
from app.engine.data_store import GameData

router = APIRouter(prefix="/api/artifacts", tags=["artifacts"])


class ArtifactConditionResponse(BaseModel):
    roll: int
    dice: list[int]
    condition: str
    chance_of_functioning: int


class ArtifactCategorySummary(BaseModel):
    id: str
    label: str
    count: int


class CommonItemEntry(BaseModel):
    item: str
    domars: int
    gold: int


class CurrencyExchangeInfo(BaseModel):
    domars_per_gold: int
    note: str


class ArtifactsCatalogResponse(BaseModel):
    items: list[dict[str, Any]]
    total: int
    categories: list[ArtifactCategorySummary]
    common_items: list[CommonItemEntry]
    currency_exchange: CurrencyExchangeInfo


class ChartsMetadataResponse(BaseModel):
    source: str
    rules: dict[str, Any]
    charts: dict[str, Any]


class RollSalvageRequest(BaseModel):
    seed: int | None = None


class RollSalvageResponse(BaseModel):
    roll: int
    description: str
    matched_item: dict[str, Any] | None = None
    condition: ArtifactConditionResponse


class RollRandomArtifactRequest(BaseModel):
    category: str | None = None
    seed: int | None = None


class RollRandomArtifactResponse(BaseModel):
    category: str
    category_label: str
    category_roll: int | None = None
    item_die: str
    item_roll: int
    item: dict[str, Any]
    condition: ArtifactConditionResponse


class ExamineStepRequest(BaseModel):
    chart_id: str = Field(..., min_length=1, max_length=4)
    current_node: str = Field(..., min_length=1, max_length=32)
    in_score: int = Field(..., ge=1, le=30)
    has_genius_capability: bool = False
    seed: int | None = None


class ExamineStepResponse(BaseModel):
    chart_id: str
    from_node: str
    from_label: str
    raw_roll: int
    in_score: int
    has_genius_capability: bool
    in_modifier: int
    genius_modifier: int
    modifier: int
    adjusted_roll: int
    outcome: str
    effect: str
    next_node: str
    next_label: str
    next_shape: str
    next_prompt: str
    terminal: bool
    mishap_short_out_chance_percent: int | None = None
    log_entry: str


class MysteryPromptRequest(BaseModel):
    item_name: str = Field(..., min_length=1, max_length=120)
    condition: str | None = None


class MysteryPromptResponse(BaseModel):
    chart: str
    condition: str
    prompt: str


def _get_game_data(request: Request) -> GameData:
    return request.app.state.game_data


@router.get("", response_model=ArtifactsCatalogResponse)
async def api_list_artifacts(
    request: Request,
    category: str | None = Query(default=None, description="Filter by artifact category id"),
    q: str | None = Query(default=None, description="Search artifact name, stats, or description"),
) -> dict[str, Any]:
    data = _get_game_data(request)
    items = list_artifacts(data, category=category, query=q)
    return {
        "items": items,
        "total": len(items),
        "categories": list_artifact_categories(data),
        "common_items": list_common_items(data),
        "currency_exchange": get_currency_exchange(data),
    }


@router.get("/charts", response_model=ChartsMetadataResponse)
async def api_get_charts(request: Request) -> dict[str, Any]:
    data = _get_game_data(request)
    return get_charts_metadata(data)


@router.post("/roll-salvage", response_model=RollSalvageResponse)
async def api_roll_salvage(
    request: Request,
    payload: RollSalvageRequest | None = None,
) -> dict[str, Any]:
    data = _get_game_data(request)
    seed = payload.seed if payload is not None else None
    rng = random.Random(seed) if seed is not None else random.Random()
    return roll_salvage(rng=rng, data=data)


@router.post("/roll-random", response_model=RollRandomArtifactResponse)
async def api_roll_random_artifact(
    request: Request,
    payload: RollRandomArtifactRequest | None = None,
) -> dict[str, Any]:
    data = _get_game_data(request)
    category = payload.category if payload is not None else None
    seed = payload.seed if payload is not None else None
    rng = random.Random(seed) if seed is not None else random.Random()
    try:
        return roll_random_artifact(data, category=category, rng=rng)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/examine/step", response_model=ExamineStepResponse)
async def api_examine_step(
    request: Request,
    payload: ExamineStepRequest,
) -> dict[str, Any]:
    data = _get_game_data(request)
    rng = random.Random(payload.seed) if payload.seed is not None else random.Random()
    try:
        return step_examination(
            data,
            chart_id=payload.chart_id,
            current_node=payload.current_node,
            in_score=payload.in_score,
            has_genius_capability=payload.has_genius_capability,
            rng=rng,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/mystery-prompt", response_model=MysteryPromptResponse)
async def api_mystery_prompt(
    request: Request,
    payload: MysteryPromptRequest,
) -> dict[str, Any]:
    data = _get_game_data(request)
    item = get_artifact_by_name_or_id(data, payload.item_name)
    if item is None:
        # Also allow robotic units from roll_tables
        artifacts_data = data.artifacts or {}
        robot_entries = (
            artifacts_data.get("roll_tables", {})
            .get("robotic_units", {})
            .get("entries", [])
        )
        target = payload.item_name.strip().lower()
        for entry in robot_entries:
            if (
                str(entry.get("name", "")).lower() == target
                or str(entry.get("robot_id", "")).lower() == target
            ):
                robot_id = str(entry.get("robot_id", ""))
                item = {
                    "id": robot_id,
                    "name": entry["name"],
                    "category": "robotic_units",
                    "chart": (
                        "C"
                        if robot_id in ("permanent-cybernetic-installation", "think-tank")
                        else "B"
                    ),
                }
                break

    if item is None:
        raise HTTPException(
            status_code=404,
            detail=f"Artifact '{payload.item_name}' not found",
        )

    condition_label = (payload.condition or "").strip() or "Fair"
    prompt = build_mystery_artifact_prompt(item, condition=condition_label)
    return {
        "chart": str(item.get("chart") or "A").upper(),
        "condition": condition_label,
        "prompt": prompt,
    }
