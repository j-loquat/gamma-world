"""FastAPI application factory for Gamma World v2."""

from __future__ import annotations

import random
import re
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import __version__
from app.engine.campaign_store import CampaignStore
from app.engine.character_store import CharacterStore
from app.engine.creatures import get_creature, list_creatures, roll_creature_encounter
from app.engine.data_store import GameData, load_game_data
from app.engine.dice import parse_and_roll
from app.engine.shared_haven import SharedHavenStore
from app.engine.workshop_store import WorkshopStore
from app.server.config import Settings, load_settings
from app.server.routers.artifacts import router as artifacts_router
from app.server.routers.bundles import router as bundles_router
from app.server.routers.characters import router as characters_router
from app.server.routers.combat import router as combat_router
from app.server.routers.expedition import router as expedition_router
from app.server.routers.logistics import router as logistics_router
from app.server.routers.referee import router as referee_router
from app.server.routers.shared_haven import router as shared_haven_router
from app.server.routers.siege import router as siege_router
from app.server.routers.solo_campaign import router as solo_campaign_router
from app.server.routers.vehicles import router as vehicles_router
from app.server.routers.workshop import router as workshop_router
from app.server.routers.world import router as world_router

_SAFE_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def validate_safe_id(value: str) -> str:
    """Validate that an ID or slug contains only safe lowercase alphanumeric/hyphen chars."""
    if not value or not _SAFE_SLUG_RE.match(value):
        raise HTTPException(status_code=404, detail="Resource not found")
    return value


def safe_resolve_under(base_dir: Path, relative_name: str) -> Path:
    """Resolve ``relative_name`` strictly within ``base_dir``, blocking path traversal."""
    if not relative_name or "/" in relative_name or "\\" in relative_name or ".." in relative_name:
        raise HTTPException(status_code=400, detail="Invalid path")
    resolved_base = base_dir.resolve()
    candidate = (resolved_base / relative_name).resolve()
    try:
        candidate.relative_to(resolved_base)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Path escapes allowed directory") from exc
    return candidate


class HealthResponse(BaseModel):
    status: str
    version: str
    creature_count: int
    loaded_datasets: list[str]


class CreatureAbility(BaseModel):
    name: str
    description: str


class CreatureStats(BaseModel):
    armor_class: str
    movement: str
    hit_dice: str
    number_appearing: str


class CreatureResponse(BaseModel):
    slug: str
    name: str
    base_species: str
    image_url: str
    stats: CreatureStats
    special_abilities: list[CreatureAbility]
    description: str


class EncounterRollRequest(BaseModel):
    seed: int | None = None
    wild: bool = False


class IndividualRoll(BaseModel):
    index: int
    hp: int
    rolls: list[int]


class EncounterRollResponse(BaseModel):
    slug: str
    name: str
    number_appearing_expr: str
    hit_dice_expr: str
    wild: bool
    has_wild_variant: bool
    count: int
    is_fixed_hp: bool
    individuals: list[IndividualRoll]
    total_hp: int


class DiceRollRequest(BaseModel):
    expression: str = Field(..., min_length=1, max_length=100)
    seed: int | None = None


class DiceRollResponse(BaseModel):
    expression: str
    total: int
    rolls: list[int]
    modifier: int
    detail: str


def _get_game_data(request: Request) -> GameData:
    return request.app.state.game_data


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the Gamma World v2 FastAPI application."""
    resolved_settings = settings if settings is not None else load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = resolved_settings
        app.state.game_data = load_game_data(resolved_settings.data_dir)
        app.state.character_store = CharacterStore(
            characters_dir=resolved_settings.characters_dir,
            legacy_characters_dir=resolved_settings.legacy_characters_dir,
            game_data=app.state.game_data,
            images_dir=resolved_settings.images_dir,
        )
        app.state.workshop_store = WorkshopStore(resolved_settings.workshop_dir)
        campaigns_dir = getattr(
            resolved_settings,
            "campaigns_dir",
            resolved_settings.repo_root / "campaigns",
        )
        app.state.campaign_store = CampaignStore(campaigns_dir)
        app.state.shared_haven_store = SharedHavenStore(
            resolved_settings.characters_dir / "_colony" / "shared_haven.json"
        )
        app.state.crt_signing_key = secrets.token_bytes(32)
        yield

    app = FastAPI(
        title="Gamma World 1e Companion (v2)",
        version=__version__,
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def revalidate_web_assets(request: Request, call_next: Any) -> Any:
        response = await call_next(request)
        if request.url.path == "/" or request.url.path.startswith("/web/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    # Mount ONLY explicit asset and web directories — never the repository root.
    portraits_dir = resolved_settings.characters_dir / "portraits"
    portraits_dir.mkdir(parents=True, exist_ok=True)
    app.mount(
        "/assets/portraits",
        StaticFiles(directory=str(portraits_dir)),
        name="portraits",
    )
    if resolved_settings.images_dir.is_dir():
        app.mount(
            "/assets/images",
            StaticFiles(directory=str(resolved_settings.images_dir)),
            name="images",
        )
    if resolved_settings.web_dir.is_dir():
        app.mount(
            "/web",
            StaticFiles(directory=str(resolved_settings.web_dir)),
            name="web",
        )

    app.include_router(characters_router)
    app.include_router(bundles_router)
    app.include_router(artifacts_router)
    app.include_router(workshop_router)
    app.include_router(referee_router)
    app.include_router(combat_router)
    app.include_router(expedition_router)
    app.include_router(logistics_router)
    app.include_router(solo_campaign_router)
    app.include_router(shared_haven_router)
    app.include_router(siege_router)
    app.include_router(vehicles_router)
    app.include_router(world_router)

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        index_path = resolved_settings.web_dir / "index.html"
        if not index_path.is_file():
            raise HTTPException(status_code=404, detail="Web shell not found")
        return FileResponse(index_path)

    @app.get("/api/health", response_model=HealthResponse)
    async def health(request: Request) -> dict[str, Any]:
        data = _get_game_data(request)
        return {
            "status": "ok",
            "version": __version__,
            "creature_count": len(data.creatures),
            "loaded_datasets": list(data.loaded_datasets),
        }

    @app.get("/api/creatures", response_model=list[CreatureResponse])
    async def api_list_creatures(
        request: Request,
        q: str | None = Query(default=None, description="Search name, species, or abilities"),
        species: str | None = Query(default=None, description="Filter by exact base_species"),
    ) -> list[dict[str, Any]]:
        data = _get_game_data(request)
        return list_creatures(data, query=q, species=species)

    @app.get("/api/creatures/{slug}", response_model=CreatureResponse)
    async def api_get_creature(request: Request, slug: str) -> dict[str, Any]:
        safe_slug = validate_safe_id(slug)
        data = _get_game_data(request)
        creature = get_creature(data, safe_slug)
        if creature is None:
            raise HTTPException(status_code=404, detail=f"Creature '{safe_slug}' not found")
        return creature

    @app.post("/api/creatures/{slug}/roll-encounter", response_model=EncounterRollResponse)
    async def api_roll_creature_encounter(
        request: Request,
        slug: str,
        payload: EncounterRollRequest | None = None,
    ) -> dict[str, Any]:
        safe_slug = validate_safe_id(slug)
        data = _get_game_data(request)
        creature = get_creature(data, safe_slug)
        if creature is None:
            raise HTTPException(status_code=404, detail=f"Creature '{safe_slug}' not found")

        seed = payload.seed if payload is not None else None
        wild = payload.wild if payload is not None else False
        rng = random.Random(seed) if seed is not None else random.Random()
        return roll_creature_encounter(creature, rng=rng, wild=wild)

    @app.post("/api/dice/roll", response_model=DiceRollResponse)
    async def api_roll_dice(payload: DiceRollRequest) -> dict[str, Any]:
        rng = random.Random(payload.seed) if payload.seed is not None else random.Random()
        try:
            result = parse_and_roll(payload.expression, rng=rng)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return result.to_dict()

    return app
