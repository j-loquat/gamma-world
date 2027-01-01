"""FastAPI router for Gamma World v2 Wasteland Hex Crawl & Survival Engine."""

from __future__ import annotations

import copy
import random
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.engine.character_store import CharacterStore, validate_char_id
from app.engine.characters import CharacterSheet, CharacterType
from app.engine.crt_diagnostics import (
    build_vault_hack_challenge,
    validate_vault_hack_token,
    verify_vault_hack_solution,
)
from app.engine.data_store import GameData
from app.engine.expedition import (
    ExpeditionAlreadyActiveError,
    ExpeditionConflictError,
    append_journal_entry,
    camp_and_rest,
    end_expedition,
    format_hex_coord,
    get_haven_outpost_state,
    perform_haven_action,
    record_expedition_combat_return,
    resolve_expedition_choice,
    scavenge_current_hex,
    start_expedition,
    travel_to_hex,
    trigger_campfire_moment,
)
from app.engine.expedition_flavor import (
    narrate_advanced_medical,
    narrate_antidote_treatment,
    narrate_mutation_manifest,
    narrate_poison_event,
    narrate_radiation_event,
)
from app.engine.experience import get_experience_status
from app.engine.field_gear import activate_field_ability, get_available_field_abilities
from app.engine.shared_haven import (
    SharedHavenStore,
    build_shared_haven_view,
    cancel_distress_beacon,
    complete_rescue_extraction,
)
from app.engine.solo_campaign import CampaignConflictError
from app.engine.survival import (
    apply_advanced_medical_device,
    apply_antidote_treatment,
    apply_poison_exposure,
    apply_radiation_exposure,
)
from app.engine.vault_delve import (
    extract_vault_delve,
    is_vault_delve_active,
    perform_vault_delve_action,
    start_vault_delve,
)
from app.engine.workshop import evaluate_robot_clearance, get_active_companion_robot
from app.engine.workshop_store import validate_workshop_slug
from app.engine.world_lore import ensure_expedition_living_fields

router = APIRouter(prefix="/api/expedition", tags=["expedition"])


class ExpeditionStartRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    sector_name: str | None = Field(default=None, max_length=120)
    force_replace: bool = False
    seed: int | None = None


class ExpeditionTravelRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    target_q: int = Field(..., ge=-20, le=20)
    target_r: int = Field(..., ge=-20, le=20)
    seed: int | None = None


class ExpeditionActionRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    seed: int | None = None


class UseFieldGearRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    ability_id: str = Field(..., min_length=1, max_length=80)
    seed: int | None = None


class ExpeditionResolveChoiceRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    choice_id: str = Field(..., min_length=1, max_length=64)
    seed: int | None = None


class ExpeditionEndRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    reason: str | None = Field(default=None, max_length=160)
    seed: int | None = None


class ExpeditionCombatReturnRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    outcome: Literal["victory", "fled", "defeat"]
    creature_name: str = Field(default="wasteland foe", max_length=120)
    xp_awarded: int = Field(default=0, ge=0)
    expedition_id: str | None = Field(default=None, max_length=64)
    encounter_id: str | None = Field(default=None, max_length=64)
    combat_id: str | None = Field(default=None, max_length=64)
    seed: int | None = None


class SurvivalRadiationRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    intensity: int = Field(..., ge=3, le=18)
    source: str = Field(default="Wasteland Radiation", max_length=120)
    immediate_manifest: bool = False
    use_anti_radiation_serum: bool = False
    prebuilt_matrix_result: dict[str, Any] | None = None
    seed: int | None = None


class SurvivalPoisonRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    intensity: int = Field(..., ge=3, le=18)
    source: str = Field(default="Wasteland Venom", max_length=120)
    paralytic: bool = False
    prebuilt_matrix_result: dict[str, Any] | None = None
    seed: int | None = None


class SurvivalAntidoteRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    antidote_intensity: int | None = Field(default=None, ge=3, le=18)
    use_cur_in_dose: bool = False
    hazard_id: str | None = Field(default=None, max_length=64)
    referee_override: bool = False
    seed: int | None = None


class SurvivalMedicalRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    device_mode: Literal[
        "rejuv_chamber",
        "stasis_chamber",
        "life_ray",
        "manifest_mutations",
    ]
    consume_from_inventory: bool = False
    referee_override: bool = False
    seed: int | None = None


class HavenActionRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    action: Literal[
        "talk_npc",
        "hear_rumor",
        "accept_contract",
        "claim_contract",
        "buy_supply",
        "sell_curiosity",
        "repair_companion",
        "rest_heal",
        "sell_all_curiosities",
        "recruit_companion",
        "dismiss_debrief",
        "use_curiosity",
    ]
    npc_id: str | None = Field(default=None, max_length=64)
    item_id: str | None = Field(default=None, max_length=64)
    inventory_index: int | None = Field(default=None, ge=0, le=500)
    contract_id: str | None = Field(default=None, max_length=64)
    tier: Literal["random", "utility", "medical_recon", "security"] = "random"
    companion_name: str | None = Field(default=None, max_length=120)
    seed: int | None = None


class CampfireMomentRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    mode: Literal["reflect", "star_chart"] = "reflect"
    seed: int | None = None


class VaultDelveStartRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    seed: int | None = None


class VaultDelveActionRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    choice_id: str = Field(..., min_length=1, max_length=64)
    crt_hack_token: str | None = Field(default=None, max_length=4096)
    seed: int | None = None


class VaultDelveHackStartRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    seed: int | None = None


class VaultDelveHackVerifyRequest(BaseModel):
    challenge_token: str = Field(..., min_length=1, max_length=4096)
    moves: list[int] = Field(default_factory=list, max_length=16)


class VaultDelveExtractRequest(BaseModel):
    char_id: str = Field(..., min_length=1, max_length=96)
    seed: int | None = None


def _get_game_data(request: Request) -> GameData:
    return request.app.state.game_data


def _get_store(request: Request) -> CharacterStore:
    return request.app.state.character_store


def _get_shared_haven_store(request: Request) -> SharedHavenStore | None:
    return getattr(request.app.state, "shared_haven_store", None)


def _settle_rescue_if_completed(
    request: Request,
    store: CharacterStore,
    result: dict[str, Any],
    rescuer: CharacterSheet,
) -> tuple[dict[str, Any], CharacterSheet]:
    beacon_id = str(result.get("rescue_completed_beacon_id") or "").strip()
    shared_store = _get_shared_haven_store(request)
    if not beacon_id or shared_store is None:
        return result, rescuer

    state = shared_store.load()
    beacon = next(
        (b for b in state["distress_beacons"] if str(b.get("beacon_id") or "") == beacon_id),
        None,
    )
    if beacon is None or beacon.get("status") not in ("active", "rescue_in_progress"):
        return result, rescuer

    fallen_char_id = str(beacon.get("fallen_char_id") or "").strip()
    if not fallen_char_id:
        return result, rescuer
    fallen_char = store.get_character(fallen_char_id)
    if fallen_char is None:
        return result, rescuer

    rescue_outcome, updated_state, updated_rescuer, updated_fallen = complete_rescue_extraction(
        state,
        rescuer,
        fallen_char,
        beacon_id,
    )
    saved_state = shared_store.save(updated_state)
    store.save_character(updated_fallen)
    saved_rescuer = store.save_character(updated_rescuer)
    merged = {
        **result,
        "rescue_outcome": rescue_outcome,
        "shared_haven": build_shared_haven_view(saved_state, saved_rescuer),
        "experience_status": get_experience_status(saved_rescuer),
    }
    return merged, saved_rescuer


def _cancel_beacon_if_needed(
    request: Request,
    result: dict[str, Any],
    char_id: str,
) -> dict[str, Any]:
    cancelled_beacon_id = str(result.get("cancelled_beacon_id") or "").strip()
    shared_store = _get_shared_haven_store(request)
    if not cancelled_beacon_id or shared_store is None:
        return result
    did_cancel, updated_state = cancel_distress_beacon(shared_store.load(), char_id)
    if did_cancel:
        shared_store.save(updated_state)
    return {**result, "beacon_cancelled": did_cancel}


def _get_crt_signing_key(request: Request) -> bytes:
    key = getattr(request.app.state, "crt_signing_key", None)
    if not isinstance(key, bytes) or len(key) < 16:
        raise HTTPException(status_code=500, detail="CRT signing key not initialized")
    return key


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


def _journal_context(character: CharacterSheet) -> tuple[int, int, str, str]:
    exp = character.expedition_state if isinstance(character.expedition_state, dict) else None
    if exp is None:
        return 1, 1, "Camp", "clear"
    day = int(exp.get("day", 1))
    watch = int(exp.get("watch", 1))
    cur_q = int(exp.get("current_q", 0))
    cur_r = int(exp.get("current_r", 0))
    terrain = "clear"
    for h in exp.get("hexes", []):
        if int(h.get("q", 999)) == cur_q and int(h.get("r", 999)) == cur_r:
            terrain = str(h.get("terrain") or "clear")
            break
    return day, watch, format_hex_coord(cur_q, cur_r), terrain


def _record_survival_journal(
    character: CharacterSheet,
    *,
    event_type: str,
    title: str,
    flavor: str,
    mechanics: str,
) -> CharacterSheet:
    day, watch, hex_coord, terrain = _journal_context(character)
    updated_journal = append_journal_entry(
        character,
        day=day,
        watch=watch,
        hex_coord=hex_coord,
        terrain=terrain,
        event_type=event_type,
        title=title,
        flavor=flavor,
        mechanics=mechanics,
    )
    return character.model_copy(update={"campaign_journal": updated_journal})


@router.get("/{char_id}")
async def api_get_expedition(request: Request, char_id: str) -> dict[str, Any]:
    """Return active expedition state, survival hazards, Haven Outpost snapshot, and campaign journal."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, char_id)
    expedition = (
        ensure_expedition_living_fields(copy.deepcopy(sheet.expedition_state))
        if isinstance(sheet.expedition_state, dict)
        else None
    )
    if expedition is not None:
        sheet = sheet.model_copy(update={"expedition_state": expedition})
    return {
        "char_id": sheet.id or char_id,
        "has_expedition": expedition is not None,
        "expedition": expedition,
        "haven": get_haven_outpost_state(data, sheet),
        "active_hazards": sheet.active_hazards,
        "campaign_journal": sheet.campaign_journal,
        "experience_status": get_experience_status(sheet),
        "field_abilities": get_available_field_abilities(sheet, expedition),
        "character": sheet.model_dump(mode="json"),
    }


@router.get("/{char_id}/haven")
async def api_get_haven_outpost(request: Request, char_id: str) -> dict[str, Any]:
    """Return Haven Outpost NPCs, rumors, contracts, supplies, curiosities, and companion repair info."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, char_id)
    haven = get_haven_outpost_state(data, sheet)
    shared_store = _get_shared_haven_store(request)
    if shared_store is not None:
        haven = {**haven, "shared_haven": build_shared_haven_view(shared_store.load(), sheet)}
    return haven


@router.post("/haven-action")
async def api_haven_action(
    request: Request,
    payload: HavenActionRequest,
) -> dict[str, Any]:
    """Execute a Haven Outpost service (talk NPC, hear rumor, accept/claim contract, buy supply, sell curiosity, repair)."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)
    try:
        result, updated = perform_haven_action(
            data,
            sheet,
            payload.action,
            npc_id=payload.npc_id,
            item_id=payload.item_id,
            inventory_index=payload.inventory_index,
            contract_id=payload.contract_id,
            tier=payload.tier,
            companion_name=payload.companion_name,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    if payload.action == "repair_companion" or (
        payload.action == "rest_heal" and result.get("companion_screen_recharged")
    ):
        workshop_store = getattr(request.app.state, "workshop_store", None)
        if workshop_store is not None and saved.companions:
            for comp in saved.companions:
                if not isinstance(comp, dict):
                    continue
                comp_slug = str(comp.get("slug") or comp.get("id") or "").strip()
                if comp_slug:
                    try:
                        safe_comp_slug = validate_workshop_slug(comp_slug)
                        workshop_store.update_robot_companion_state(safe_comp_slug, comp)
                    except ValueError:
                        pass
    return {
        **result,
        "character": saved.model_dump(mode="json"),
    }


@router.post("/campfire-moment")
async def api_campfire_moment(
    request: Request,
    payload: CampfireMomentRequest,
) -> dict[str, Any]:
    """Trigger an explorer campfire reflection or wasteland star-chart Vault compass check."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)
    try:
        result, updated = trigger_campfire_moment(
            data,
            sheet,
            mode=payload.mode,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated) if payload.mode == "reflect" else updated
    return {
        **result,
        "character": saved.model_dump(mode="json"),
    }


@router.post("/start")
async def api_start_expedition(
    request: Request,
    payload: ExpeditionStartRequest,
) -> dict[str, Any]:
    """Generate a new 37-hex wasteland sector map and begin an expedition."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)
    try:
        result, updated = start_expedition(
            data,
            sheet,
            sector_name=payload.sector_name,
            force_replace=payload.force_replace,
            seed=payload.seed,
            rng=_make_rng(payload.seed),
        )
    except ExpeditionAlreadyActiveError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return {
        **result,
        "experience_status": get_experience_status(saved),
        "character": saved.model_dump(mode="json"),
    }


@router.post("/travel")
async def api_travel_to_hex(
    request: Request,
    payload: ExpeditionTravelRequest,
) -> dict[str, Any]:
    """Move to an adjacent hex, advance the watch, reveal fog, and roll an event."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)
    try:
        result, updated = travel_to_hex(
            data,
            sheet,
            payload.target_q,
            payload.target_r,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return {
        **result,
        "experience_status": get_experience_status(saved),
        "character": saved.model_dump(mode="json"),
    }


@router.post("/scavenge")
async def api_scavenge_hex(
    request: Request,
    payload: ExpeditionActionRequest,
) -> dict[str, Any]:
    """Scavenge the explorer's current hex for relics, Domars, supplies, or danger."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)
    try:
        result, updated = scavenge_current_hex(
            data,
            sheet,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return {
        **result,
        "experience_status": get_experience_status(saved),
        "character": saved.model_dump(mode="json"),
    }


@router.post("/camp")
async def api_camp_and_rest(
    request: Request,
    payload: ExpeditionActionRequest,
) -> dict[str, Any]:
    """Camp overnight, advancing survival timers, recovering HP, and checking for ambush."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)
    try:
        result, updated = camp_and_rest(
            data,
            sheet,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return {
        **result,
        "experience_status": get_experience_status(saved),
        "character": saved.model_dump(mode="json"),
    }


@router.post("/use-field-gear")
async def api_use_field_gear(
    request: Request,
    payload: UseFieldGearRequest,
) -> dict[str, Any]:
    """Activate an owned non-combat Field Artifact, Utility Mutation, or Sentient Plant innate power."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)
    try:
        result, updated = activate_field_ability(
            data,
            sheet,
            payload.ability_id,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return {
        **result,
        "haven": get_haven_outpost_state(data, saved),
        "experience_status": get_experience_status(saved),
        "character": saved.model_dump(mode="json"),
    }


@router.post("/resolve-choice")
async def api_resolve_choice(
    request: Request,
    payload: ExpeditionResolveChoiceRequest,
) -> dict[str, Any]:
    """Resolve an active expedition choice (breach_vault, parley, evade, rejuv, etc.)."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)
    try:
        result, updated = resolve_expedition_choice(
            data,
            sheet,
            payload.choice_id,
            rng=_make_rng(payload.seed),
        )
    except CampaignConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if result.get("rescue_completed_beacon_id"):
        result, saved = _settle_rescue_if_completed(request, store, result, updated)
    else:
        saved = store.save_character(updated)
    return {
        **result,
        "character": saved.model_dump(mode="json"),
    }


@router.post("/vault-delve/start")
async def api_vault_delve_start(
    request: Request,
    payload: VaultDelveStartRequest,
) -> dict[str, Any]:
    """Enter (or resume) the 4-room Tombs of the Ancients delve on the current Vault hex."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)
    try:
        result, updated = start_vault_delve(
            data,
            sheet,
            rng=_make_rng(payload.seed),
        )
    except ExpeditionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return {
        **result,
        "character": saved.model_dump(mode="json"),
    }


@router.post("/vault-delve/hack/start")
async def api_vault_delve_hack_start(
    request: Request,
    payload: VaultDelveHackStartRequest,
) -> dict[str, Any]:
    """Start a Retro-CRT Vault Stage I-V relay parity lock puzzle for the current delve room."""
    store = _get_store(request)
    signing_key = _get_crt_signing_key(request)
    sheet = _load_character_or_404(store, payload.char_id)
    expedition = sheet.expedition_state if isinstance(sheet.expedition_state, dict) else None
    if not is_vault_delve_active(expedition):
        raise HTTPException(
            status_code=400,
            detail="No active Tomb of the Ancients delve in progress.",
        )
    delve = expedition["active_delve"]
    cur_idx = int(delve.get("current_room_index", 0))
    rooms = delve.get("rooms") or []
    if cur_idx < 0 or cur_idx >= len(rooms):
        raise HTTPException(status_code=400, detail="Invalid Vault room index.")
    room = rooms[cur_idx]
    delve_id = str(delve.get("delve_id") or "").strip()
    room_code = str(room.get("code") or "").strip().upper()
    security_stage = max(1, min(5, int(delve.get("security_stage") or 2)))
    clearance = evaluate_robot_clearance(sheet, security_stage)
    is_psh = sheet.character_type == CharacterType.PSH or bool(clearance.get("is_psh"))
    comp = get_active_companion_robot(sheet)
    companion_name = str(comp.get("name") or "").strip() or None if comp else None
    try:
        return build_vault_hack_challenge(
            delve_id=delve_id,
            room_code=room_code,
            security_stage=security_stage,
            in_score=int(sheet.attributes.intelligence),
            is_psh=is_psh,
            companion_name=companion_name,
            signing_key=signing_key,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/vault-delve/hack/verify")
async def api_vault_delve_hack_verify(
    request: Request,
    payload: VaultDelveHackVerifyRequest,
) -> dict[str, Any]:
    """Verify submitted relay switch moves and issue a signed Vault tech override bonus token."""
    signing_key = _get_crt_signing_key(request)
    try:
        return verify_vault_hack_solution(
            challenge_token=payload.challenge_token,
            moves=payload.moves,
            signing_key=signing_key,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/vault-delve/action")
async def api_vault_delve_action(
    request: Request,
    payload: VaultDelveActionRequest,
) -> dict[str, Any]:
    """Resolve a room choice inside the active Tombs of the Ancients delve."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)
    crt_hack_bonus = 0
    if payload.crt_hack_token and payload.choice_id.strip().lower() == "tech_override":
        signing_key = _get_crt_signing_key(request)
        expedition = sheet.expedition_state if isinstance(sheet.expedition_state, dict) else None
        if not is_vault_delve_active(expedition):
            raise HTTPException(
                status_code=400,
                detail="No active Tomb of the Ancients delve in progress.",
            )
        delve = expedition["active_delve"]
        cur_idx = int(delve.get("current_room_index", 0))
        rooms = delve.get("rooms") or []
        if cur_idx < 0 or cur_idx >= len(rooms):
            raise HTTPException(status_code=400, detail="Invalid Vault room index.")
        room = rooms[cur_idx]
        try:
            crt_hack_bonus = validate_vault_hack_token(
                hack_token=payload.crt_hack_token,
                delve_id=str(delve.get("delve_id") or ""),
                room_code=str(room.get("code") or ""),
                signing_key=signing_key,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        result, updated = perform_vault_delve_action(
            data,
            sheet,
            payload.choice_id,
            crt_hack_bonus=crt_hack_bonus,
            rng=_make_rng(payload.seed),
        )
    except (ExpeditionConflictError, CampaignConflictError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return {
        **result,
        "character": saved.model_dump(mode="json"),
    }


@router.post("/vault-delve/extract")
async def api_vault_delve_extract(
    request: Request,
    payload: VaultDelveExtractRequest,
) -> dict[str, Any]:
    """Withdraw early (saving room progress) or extract safely after R3 to complete the Vault."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)
    try:
        result, updated = extract_vault_delve(
            data,
            sheet,
            rng=_make_rng(payload.seed),
        )
    except ExpeditionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    return {
        **result,
        "character": saved.model_dump(mode="json"),
    }


@router.post("/end")
async def api_end_expedition(
    request: Request,
    payload: ExpeditionEndRequest,
) -> dict[str, Any]:
    """End the active expedition cleanly while keeping all character progress, gear, and journal."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)
    try:
        result, updated = end_expedition(
            sheet,
            reason=payload.reason,
            rng=_make_rng(payload.seed),
            data=data,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved = store.save_character(updated)
    result = _cancel_beacon_if_needed(request, result, saved.id or payload.char_id)
    return {
        **result,
        "character": saved.model_dump(mode="json"),
    }


@router.post("/combat-return")
async def api_expedition_combat_return(
    request: Request,
    payload: ExpeditionCombatReturnRequest,
) -> dict[str, Any]:
    """Record a Victory, Flee, or Defeat return from an expedition-wrapped Combat Arena battle."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)
    try:
        result, updated = record_expedition_combat_return(
            sheet,
            outcome=payload.outcome,
            creature_name=payload.creature_name,
            xp_awarded=payload.xp_awarded,
            expedition_id=payload.expedition_id,
            encounter_id=payload.encounter_id,
            combat_id=payload.combat_id,
            rng=_make_rng(payload.seed),
            data=data,
        )
    except ExpeditionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if result.get("rescue_completed_beacon_id"):
        result, saved = _settle_rescue_if_completed(request, store, result, updated)
    else:
        saved = store.save_character(updated)
    result = _cancel_beacon_if_needed(request, result, saved.id or payload.char_id)
    return {
        **result,
        "character": saved.model_dump(mode="json"),
    }


@router.post("/survival/radiation")
async def api_survival_radiation(
    request: Request,
    payload: SurvivalRadiationRequest,
) -> dict[str, Any]:
    """Resolve 1978 radiation exposure against a saved character and persist effects."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)
    rng = _make_rng(payload.seed)
    try:
        result, updated = apply_radiation_exposure(
            data,
            sheet,
            payload.intensity,
            source=payload.source,
            immediate_manifest=payload.immediate_manifest,
            use_anti_radiation_serum=payload.use_anti_radiation_serum,
            prebuilt_matrix_result=payload.prebuilt_matrix_result,
            rng=rng,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    flavor_outcome = "defect" if result["outcome"] == "mutational_defect" else str(result["outcome"])
    rolled_mut = result.get("rolled_mutation")
    flavor_line = narrate_radiation_event(
        updated.name or "Explorer",
        payload.intensity,
        flavor_outcome,
        damage=int(result.get("damage_taken") or 0),
        mutation_name=rolled_mut.get("name") if isinstance(rolled_mut, dict) else None,
        is_defect=bool(rolled_mut.get("is_defect")) if isinstance(rolled_mut, dict) else False,
        blocked_by_serum=bool(result.get("blocked_by_serum", False)),
        rng=rng,
    )
    updated = _record_survival_journal(
        updated,
        event_type="radiation",
        title=f"Radiation Exposure (Intensity {payload.intensity})",
        flavor=flavor_line,
        mechanics=str(result["summary"]),
    )
    saved = store.save_character(updated)
    return {
        **result,
        "flavor_line": flavor_line,
        "character": saved.model_dump(mode="json"),
    }


@router.post("/survival/poison")
async def api_survival_poison(
    request: Request,
    payload: SurvivalPoisonRequest,
) -> dict[str, Any]:
    """Resolve 1978 poison exposure (including 2-round Antidote Window) and persist effects."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)
    rng = _make_rng(payload.seed)
    try:
        result, updated = apply_poison_exposure(
            data,
            sheet,
            payload.intensity,
            source=payload.source,
            paralytic=payload.paralytic,
            prebuilt_matrix_result=payload.prebuilt_matrix_result,
            rng=rng,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    flavor_outcome = (
        "death_window" if result["outcome"] == "paralytic" else str(result["outcome"])
    )
    flavor_line = narrate_poison_event(
        updated.name or "Explorer",
        payload.intensity,
        flavor_outcome,
        damage=int(result.get("damage_taken") or 0),
        source=payload.source,
        rng=rng,
    )
    updated = _record_survival_journal(
        updated,
        event_type="poison",
        title=f"Poison Exposure (Intensity {payload.intensity})",
        flavor=flavor_line,
        mechanics=str(result["summary"]),
    )
    saved = store.save_character(updated)
    return {
        **result,
        "flavor_line": flavor_line,
        "character": saved.model_dump(mode="json"),
    }


@router.post("/survival/antidote")
async def api_survival_antidote(
    request: Request,
    payload: SurvivalAntidoteRequest,
) -> dict[str, Any]:
    """Treat an active poison hazard with Cur-In Dose or intensity-matched Antidote."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)
    rng = _make_rng(payload.seed)
    try:
        result, updated = apply_antidote_treatment(
            data,
            sheet,
            antidote_intensity=payload.antidote_intensity,
            use_cur_in_dose=payload.use_cur_in_dose,
            hazard_id=payload.hazard_id,
            require_inventory=True,
            referee_override=payload.referee_override,
            rng=rng,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    flavor_line = narrate_antidote_treatment(
        updated.name or "Explorer",
        succeeded=bool(result.get("succeeded", False)),
        converted_damage=int(result.get("converted_damage") or 0),
        matched=bool(result.get("matched_intensity", True)),
        used_cur_in=bool(result.get("used_cur_in", False)),
        rng=rng,
    )

    # Resolve any active expedition poison event so UI stays cleanly synced.
    if isinstance(updated.expedition_state, dict):
        exp = copy.deepcopy(updated.expedition_state)
        pending = exp.get("pending_event")
        if isinstance(pending, dict) and pending.get("event_type") == "poison":
            pending["resolved"] = True
            pending["choices"] = []
            pending["flavor_line"] = flavor_line
            pending["mechanics_line"] = str(result["summary"])
            updated = updated.model_copy(update={"expedition_state": exp})

    updated = _record_survival_journal(
        updated,
        event_type="medical",
        title="Cur-In Dose Treatment" if result.get("used_cur_in") else "Antidote Treatment",
        flavor=flavor_line,
        mechanics=str(result["summary"]),
    )
    saved = store.save_character(updated)
    return {
        **result,
        "flavor_line": flavor_line,
        "character": saved.model_dump(mode="json"),
    }


@router.post("/survival/medical")
async def api_survival_medical(
    request: Request,
    payload: SurvivalMedicalRequest,
) -> dict[str, Any]:
    """Operate an Ancient medical device or force pending radiation mutations to manifest."""
    data = _get_game_data(request)
    store = _get_store(request)
    sheet = _load_character_or_404(store, payload.char_id)
    rng = _make_rng(payload.seed)
    try:
        result, updated = apply_advanced_medical_device(
            data,
            sheet,
            payload.device_mode,
            consume_from_inventory=payload.consume_from_inventory,
            referee_override=payload.referee_override,
            rng=rng,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    explorer_name = updated.name or "Explorer"
    if payload.device_mode == "manifest_mutations":
        manifested = result.get("manifested_mutations") or []
        if manifested:
            first = manifested[0]
            flavor_line = narrate_mutation_manifest(
                explorer_name,
                str(first.get("name") or "Unknown Mutation"),
                str(first.get("category") or "physical"),
                is_defect=bool(first.get("is_defect", False)),
                rng=rng,
            )
        else:
            flavor_line = str(result["summary"])
        title = "Radiation Mutations Manifested"
    else:
        flavor_line = narrate_advanced_medical(
            explorer_name,
            payload.device_mode,
            healed_hp=int(result.get("hp_restored") or 0),
            cured_count=len(result.get("hazards_cleared") or []),
            revived=bool(result.get("revived", False)),
            entering_stasis=bool(result.get("entering_stasis", True)),
            rng=rng,
        )
        title_map = {
            "rejuv_chamber": "Rejuv-Chamber Treatment",
            "stasis_chamber": "Stasis Chamber Protocol",
            "life_ray": "Ancient Life Ray",
        }
        title = title_map.get(payload.device_mode, "Ancient Medical Protocol")

    updated = _record_survival_journal(
        updated,
        event_type="medical",
        title=title,
        flavor=flavor_line,
        mechanics=str(result["summary"]),
    )
    saved = store.save_character(updated)
    return {
        **result,
        "flavor_line": flavor_line,
        "character": saved.model_dump(mode="json"),
    }
