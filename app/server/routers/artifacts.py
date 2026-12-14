"""FastAPI router for Gamma World v2 Artifact Examination Lab & Catalog."""

from __future__ import annotations

import random
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.engine.artifacts import (
    build_mystery_artifact_prompt,
    get_artifact_by_name_or_id,
    get_charts_metadata,
    get_currency_exchange,
    get_trading_post_catalog,
    list_artifact_categories,
    list_artifacts,
    list_common_items,
    resolve_identified_relic_on_character,
    resolve_or_lock_relic_identity,
    roll_random_artifact,
    roll_salvage,
    step_examination,
    trade_item_on_character,
)
from app.engine.character_store import CharacterStore, validate_char_id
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
    has_molecular_understanding: bool = False
    char_id: str | None = Field(default=None, max_length=96)
    inventory_index: int | None = Field(default=None, ge=0)
    seed: int | None = None


class ExamineStepResponse(BaseModel):
    chart_id: str
    from_node: str
    from_label: str
    raw_roll: int
    in_score: int
    has_genius_capability: bool
    has_molecular_understanding: bool = False
    in_modifier: int
    genius_modifier: int
    molecular_modifier: int = 0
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
    revealed_artifact: dict[str, Any] | None = None


class InspectRelicRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    inventory_index: int = Field(..., ge=0)


class InspectRelicResponse(BaseModel):
    inventory_index: int
    relic_label: str
    chart: str
    condition: str
    condition_chance: int
    complexity: str
    mystery_prompt: str
    intelligence: int
    has_genius_capability: bool
    has_molecular_understanding: bool
    locked: bool = True


class MysteryPromptRequest(BaseModel):
    item_name: str = Field(..., min_length=1, max_length=120)
    condition: str | None = None


class MysteryPromptResponse(BaseModel):
    chart: str
    condition: str
    prompt: str


class TradingPostCatalogResponse(BaseModel):
    common_items: list[CommonItemEntry]
    artifacts: list[dict[str, Any]]
    currency_exchange: CurrencyExchangeInfo


class ClaimIdentifiedRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    item_id_or_name: str = Field(..., min_length=1, max_length=160)
    condition: str = Field(default="Fair", max_length=80)
    action: Literal["stash", "equip", "sell"] = "stash"
    inventory_index: int | None = Field(default=None, ge=0)
    relic_name: str | None = Field(default=None, max_length=160)
    expected_relic_name: str | None = Field(default=None, max_length=160)
    referee_override: bool = False


class ClaimIdentifiedResponse(BaseModel):
    action: str
    resolved_action: str
    item: dict[str, Any]
    condition: str
    condition_chance: int
    domars_earned: int
    new_domars: int
    xp_awarded: int = 0
    new_xp: int = 0
    experience_status: dict[str, Any] = Field(default_factory=dict)
    replaced_relic: str | None = None
    fallback_stashed: bool
    message: str
    character: dict[str, Any]


class TradeRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    action: Literal[
        "buy_common",
        "buy_artifact",
        "sell_inventory",
        "repair_inventory",
        "convert_gold",
    ]
    item_name: str | None = Field(default=None, max_length=160)
    inventory_index: int | None = Field(default=None, ge=0)
    quantity: int = Field(default=1, ge=1, le=999)


class TradeResponse(BaseModel):
    action: str
    message: str
    domars_delta: int
    new_domars: int
    new_gold: int
    item_name: str | None = None
    new_condition: str | None = None
    character: dict[str, Any]


def _get_game_data(request: Request) -> GameData:
    return request.app.state.game_data


def _get_character_store(request: Request) -> CharacterStore:
    return request.app.state.character_store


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


@router.post("/inspect-relic", response_model=InspectRelicResponse)
async def api_inspect_owned_relic(
    request: Request,
    payload: InspectRelicRequest,
) -> dict[str, Any]:
    """Lock and return strictly non-spoiler examination data for an owned cloaked Ancient Relic."""
    try:
        safe_id = validate_char_id(payload.char_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Character not found") from exc

    data = _get_game_data(request)
    store = _get_character_store(request)
    character = store.get_character(safe_id)
    if character is None:
        raise HTTPException(status_code=404, detail=f"Character '{safe_id}' not found")

    try:
        public_info, _revealed, updated_character, changed = resolve_or_lock_relic_identity(
            character,
            data,
            payload.inventory_index,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if changed:
        store.save_character(updated_character)

    return public_info


@router.post("/examine/step", response_model=ExamineStepResponse)
async def api_examine_step(
    request: Request,
    payload: ExamineStepRequest,
) -> dict[str, Any]:
    data = _get_game_data(request)
    rng = random.Random(payload.seed) if payload.seed is not None else random.Random()
    has_genius = payload.has_genius_capability
    has_molecular = payload.has_molecular_understanding
    effective_chart = payload.chart_id
    revealed_payload: dict[str, Any] | None = None

    if payload.char_id:
        store = _get_character_store(request)
        sheet = None
        try:
            safe_id = validate_char_id(payload.char_id)
            sheet = store.get_character(safe_id)
        except ValueError as exc:
            if payload.inventory_index is not None:
                raise HTTPException(status_code=404, detail="Character not found") from exc

        if payload.inventory_index is not None and sheet is None:
            raise HTTPException(
                status_code=404, detail=f"Character '{payload.char_id}' not found"
            )

        if sheet is not None:
            mut_names = {
                m.name.strip().lower()
                for m in (*sheet.physical_mutations, *sheet.mental_mutations)
                if not m.is_defect
            }
            if any("genius capability" in n for n in mut_names):
                has_genius = True
            if any("molecular understanding" in n for n in mut_names):
                has_molecular = True

            if payload.inventory_index is not None:
                try:
                    public_info, locked_revealed, updated_char, changed = (
                        resolve_or_lock_relic_identity(
                            sheet,
                            data,
                            payload.inventory_index,
                        )
                    )
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
                if changed:
                    store.save_character(updated_char)
                effective_chart = str(public_info["chart"])
                revealed_payload = locked_revealed

    try:
        step_result = step_examination(
            data,
            chart_id=effective_chart,
            current_node=payload.current_node,
            in_score=payload.in_score,
            has_genius_capability=has_genius,
            has_molecular_understanding=has_molecular,
            rng=rng,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if (
        revealed_payload is not None
        and step_result.get("terminal")
        and (
            step_result.get("outcome") == "figured_out"
            or step_result.get("next_node") == "F"
        )
    ):
        step_result["revealed_artifact"] = revealed_payload
    else:
        step_result["revealed_artifact"] = None

    return step_result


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


@router.get("/market", response_model=TradingPostCatalogResponse)
async def api_get_trading_post_market(request: Request) -> dict[str, Any]:
    data = _get_game_data(request)
    return get_trading_post_catalog(data)


@router.post("/claim-identified", response_model=ClaimIdentifiedResponse)
async def api_claim_identified_artifact(
    request: Request,
    payload: ClaimIdentifiedRequest,
) -> dict[str, Any]:
    try:
        safe_id = validate_char_id(payload.char_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Character not found") from exc

    data = _get_game_data(request)
    store = _get_character_store(request)
    character = store.get_character(safe_id)
    if character is None:
        raise HTTPException(status_code=404, detail=f"Character '{safe_id}' not found")

    try:
        result, updated_character = resolve_identified_relic_on_character(
            character=character,
            data=data,
            item_id_or_name=payload.item_id_or_name,
            condition=payload.condition,
            action=payload.action,
            inventory_index=payload.inventory_index,
            relic_name=payload.relic_name,
            expected_relic_name=payload.expected_relic_name,
            referee_override=payload.referee_override,
            require_inventory_index=not payload.referee_override,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated_character)
    return {**result, "character": saved.model_dump(mode="json")}


@router.post("/trade", response_model=TradeResponse)
async def api_trade_artifact_economy(
    request: Request,
    payload: TradeRequest,
) -> dict[str, Any]:
    try:
        safe_id = validate_char_id(payload.char_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Character not found") from exc

    data = _get_game_data(request)
    store = _get_character_store(request)
    character = store.get_character(safe_id)
    if character is None:
        raise HTTPException(status_code=404, detail=f"Character '{safe_id}' not found")

    try:
        result, updated_character = trade_item_on_character(
            character=character,
            data=data,
            action=payload.action,
            item_name=payload.item_name,
            inventory_index=payload.inventory_index,
            quantity=payload.quantity,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated_character)
    return {**result, "character": saved.model_dump(mode="json")}
