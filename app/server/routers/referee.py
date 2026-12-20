"""Referee Workbench API routes for Gamma World v2."""

from __future__ import annotations

import random
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.engine.campaign_store import (
    CampaignStore,
    PacketConflictError,
    SessionPrepPacket,
    SessionPrepSummary,
    validate_packet_slug,
)
from app.engine.character_store import CharacterStore, validate_char_id
from app.engine.data_store import GameData
from app.engine.encounters import (
    list_alliances,
    list_terrains,
    roll_alliance_encounter,
    roll_reaction,
    roll_terrain_encounter,
)
from app.engine.experience import award_experience, get_experience_status
from app.engine.matrices import (
    resolve_mental_attack,
    resolve_physical_attack_m1,
    resolve_physical_attack_m2,
    resolve_poison,
    resolve_radiation,
)
from app.engine.referee_prep import (
    export_prep_packet_markdown,
    generate_encounter_card,
    generate_tabletop_npc,
    generate_treasure_hoard,
    generate_wasteland_location,
    get_full_reference_matrices,
    resolve_group_hazard,
    roll_quick_mutations,
    summarize_group_hazard_results,
)
from app.engine.survival import (
    apply_poison_exposure,
    apply_radiation_exposure,
    get_character_hazard_traits,
)

router = APIRouter(prefix="/api/referee", tags=["referee"])


def _get_game_data(request: Request) -> GameData:
    return request.app.state.game_data


def _get_campaign_store(request: Request) -> CampaignStore:
    store = getattr(request.app.state, "campaign_store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="Campaign store is not initialized")
    return store


def _get_character_store(request: Request) -> CharacterStore:
    store = getattr(request.app.state, "character_store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="Character store is not initialized")
    return store


def _make_rng(seed: int | None) -> random.Random:
    return random.Random(seed) if seed is not None else random.Random()


class TerrainEncounterRequest(BaseModel):
    terrain: str = Field(..., min_length=1, max_length=64)
    seed: int | None = None


class ReactionRollRequest(BaseModel):
    charisma: int = Field(..., ge=3, le=18)
    pc_type: str = "PSH"
    npc_type: str = "PSH"
    offer_modifier: int = Field(default=0, ge=-5, le=5)
    seed: int | None = None


class AllianceCheckRequest(BaseModel):
    seed: int | None = None


class PhysicalCombatRequest(BaseModel):
    mode: Literal["matrix1", "matrix2"] = "matrix1"
    weapon_class: int | None = Field(default=None, ge=1, le=16)
    attacker_hd: int | str | None = None
    target_ac: int = Field(..., ge=1, le=10)
    dx_score: int = Field(default=10, ge=1, le=30)
    fatigue_penalty: int = Field(default=0, ge=-20, le=20)
    seed: int | None = None


class MentalCombatRequest(BaseModel):
    attacker_ms: int = Field(..., ge=3, le=18)
    defender_ms: int = Field(..., ge=3, le=18)
    seed: int | None = None


class PoisonHazardRequest(BaseModel):
    intensity: int = Field(..., ge=3, le=18)
    constitution: int = Field(..., ge=3, le=18)
    seed: int | None = None


class RadiationHazardRequest(BaseModel):
    intensity: int = Field(..., ge=3, le=18)
    constitution: int = Field(..., ge=3, le=18)
    roll_mutation_on_m: bool = True
    seed: int | None = None


@router.get("/reference")
async def get_referee_reference(
    request: Request,
    q: str | None = Query(default=None, description="Optional Cryptic Alliance filter"),
) -> dict[str, Any]:
    """Return reference metadata for terrains, alliances, weapon/armor classes, and matrices."""
    data = _get_game_data(request)
    if not isinstance(data.matrices, dict):
        raise HTTPException(status_code=503, detail="Matrices dataset is not loaded")

    matrices = data.matrices
    m1 = matrices["physical_attack_matrix_1"]
    m2 = matrices["physical_attack_matrix_2"]
    mental = matrices["mental_attack_matrix"]
    poison = matrices["poison_matrix"]
    radiation = matrices["radiation_matrix"]
    charisma = matrices["attribute_modifiers"]["charisma"]

    return {
        "terrains": list_terrains(data),
        "alliances": list_alliances(data, query=q),
        "alliance_encounter_chance": (
            data.alliances.get("encounter_chance", {})
            if isinstance(data.alliances, dict)
            else {}
        ),
        "weapon_classes": matrices.get("weapon_classes", []),
        "armor_classes": matrices.get("armor_classes", []),
        "fatigue_factors": matrices.get("fatigue_factors", {}),
        "hit_dice_brackets": m2.get("brackets", []),
        "character_types": ["PSH", "Humanoid", "Mutated Animal"],
        "matrices": {
            "source": matrices.get("source", ""),
            "physical_attack_matrix_1": {
                "die": m1.get("die", "1d20"),
                "notes": m1.get("notes", ""),
            },
            "physical_attack_matrix_2": {
                "die": m2.get("die", "1d20"),
                "notes": m2.get("notes", ""),
                "brackets": m2.get("brackets", []),
            },
            "mental_attack_matrix": {
                "die": mental.get("die", "1d20"),
                "legend": mental.get("legend", {}),
                "advancement_rule": mental.get("advancement_rule", ""),
            },
            "poison_matrix": {
                "legend": poison.get("legend", {}),
                "antidote_rule": poison.get("antidote_rule", ""),
                "notes": poison.get("notes", ""),
            },
            "radiation_matrix": {
                "legend": radiation.get("legend", {}),
                "notes": radiation.get("notes", ""),
            },
            "reaction_table_2d6": charisma.get("reaction_table_2d6", []),
        },
    }


@router.post("/encounter")
async def api_roll_terrain_encounter(
    request: Request,
    payload: TerrainEncounterRequest,
) -> dict[str, Any]:
    """Roll a random wilderness encounter for one of the 7 terrains."""
    data = _get_game_data(request)
    try:
        return roll_terrain_encounter(
            data,
            terrain=payload.terrain,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/reaction")
async def api_roll_reaction(
    request: Request,
    payload: ReactionRollRequest,
) -> dict[str, Any]:
    """Roll an NPC/creature reaction check with Charisma and inter-type modifiers."""
    data = _get_game_data(request)
    try:
        return roll_reaction(
            data,
            charisma=payload.charisma,
            pc_type=payload.pc_type,
            npc_type=payload.npc_type,
            offer_modifier=payload.offer_modifier,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/alliance-check")
async def api_roll_alliance_check(
    request: Request,
    payload: AllianceCheckRequest | None = None,
) -> dict[str, Any]:
    """Check the 75%/day Cryptic Alliance encounter table."""
    data = _get_game_data(request)
    seed = payload.seed if payload is not None else None
    try:
        return roll_alliance_encounter(data, rng=_make_rng(seed))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/combat/physical")
async def api_resolve_physical_combat(
    request: Request,
    payload: PhysicalCombatRequest,
) -> dict[str, Any]:
    """Resolve Physical Attack Matrix I (armed) or Matrix II (unarmed creature)."""
    data = _get_game_data(request)
    rng = _make_rng(payload.seed)
    try:
        if payload.mode == "matrix1":
            if payload.weapon_class is None:
                raise ValueError("weapon_class is required when mode is 'matrix1'")
            return resolve_physical_attack_m1(
                data,
                weapon_class=payload.weapon_class,
                target_ac=payload.target_ac,
                dx_score=payload.dx_score,
                fatigue_penalty=payload.fatigue_penalty,
                rng=rng,
            )
        if payload.attacker_hd is None:
            raise ValueError("attacker_hd is required when mode is 'matrix2'")
        return resolve_physical_attack_m2(
            data,
            attacker_hd=payload.attacker_hd,
            target_ac=payload.target_ac,
            rng=rng,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/combat/mental")
async def api_resolve_mental_combat(
    request: Request,
    payload: MentalCombatRequest,
) -> dict[str, Any]:
    """Resolve a psionic attack on the Mental Attack Matrix."""
    data = _get_game_data(request)
    try:
        return resolve_mental_attack(
            data,
            attacker_ms=payload.attacker_ms,
            defender_ms=payload.defender_ms,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/hazard/poison")
async def api_resolve_poison(
    request: Request,
    payload: PoisonHazardRequest,
) -> dict[str, Any]:
    """Resolve a Poison Matrix check."""
    data = _get_game_data(request)
    try:
        return resolve_poison(
            data,
            intensity=payload.intensity,
            constitution=payload.constitution,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/hazard/radiation")
async def api_resolve_radiation(
    request: Request,
    payload: RadiationHazardRequest,
) -> dict[str, Any]:
    """Resolve a Radiation Matrix check, optionally rolling a mutation on M."""
    data = _get_game_data(request)
    try:
        return resolve_radiation(
            data,
            intensity=payload.intensity,
            constitution=payload.constitution,
            roll_mutation_on_m=payload.roll_mutation_on_m,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ==================== Tabletop Referee Screen & Campaign Prep ====================


class EncounterCardRequest(BaseModel):
    terrain: str = Field(..., min_length=1, max_length=64)
    party_size: int = Field(default=4, ge=1, le=20)
    include_salvage: bool = True
    seed: int | None = None


class GroupHazardTarget(BaseModel):
    char_id: str | None = Field(default=None, max_length=96)
    name: str | None = Field(default=None, max_length=120)
    constitution: int | None = Field(default=None, ge=3, le=30)
    anti_rad_serum: bool = False


class GroupHazardRequest(BaseModel):
    hazard_type: Literal["poison", "radiation"]
    intensity: int = Field(..., ge=3, le=18)
    targets: list[GroupHazardTarget] = Field(..., min_length=1, max_length=50)
    source: str = Field(default="Tabletop Hazard", max_length=160)
    paralytic: bool = False
    immediate_manifest: bool = False
    apply_to_sheets: bool = False
    seed: int | None = None


class QuickMutationRequest(BaseModel):
    category: str = Field(default="physical", min_length=1, max_length=32)
    count: int = Field(default=1, ge=1, le=5)
    seed: int | None = None


class BatchXpRequest(BaseModel):
    char_ids: list[str] = Field(..., min_length=1, max_length=20)
    amount: int = Field(..., ge=1, le=10_000_000)
    reason: str = Field(default="Session Experience", max_length=240)


class PrepLocationRequest(BaseModel):
    kind: str = Field(default="random", min_length=1, max_length=64)
    terrain: str = Field(default="ruins", min_length=1, max_length=64)
    seed: int | None = None


class PrepHoardRequest(BaseModel):
    tier: str = Field(default="ruin_locker", min_length=1, max_length=64)
    seed: int | None = None


class PrepNpcRequest(BaseModel):
    archetype: str = Field(default="random", min_length=1, max_length=64)
    alliance_slug: str | None = Field(default=None, max_length=96)
    seed: int | None = None


class SessionPrepPacketCreateRequest(BaseModel):
    slug: str | None = Field(default=None, max_length=64)
    title: str = Field(..., min_length=1, max_length=160)
    campaign_name: str = Field(default="", max_length=160)
    session_number: int = Field(default=1, ge=1, le=9999)
    sector_notes: str = Field(default="", max_length=20000)
    locations: list[dict[str, Any]] = Field(default_factory=list)
    encounters: list[dict[str, Any]] = Field(default_factory=list)
    npcs: list[dict[str, Any]] = Field(default_factory=list)
    hoards: list[dict[str, Any]] = Field(default_factory=list)
    handouts: list[dict[str, Any]] = Field(default_factory=list)
    referee_notes: str = Field(default="", max_length=20000)


class SessionPrepPacketUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    campaign_name: str | None = Field(default=None, max_length=160)
    session_number: int | None = Field(default=None, ge=1, le=9999)
    expected_revision: int | None = Field(default=None, ge=0)
    sector_notes: str | None = Field(default=None, max_length=20000)
    locations: list[dict[str, Any]] | None = None
    encounters: list[dict[str, Any]] | None = None
    npcs: list[dict[str, Any]] | None = None
    hoards: list[dict[str, Any]] | None = None
    handouts: list[dict[str, Any]] | None = None
    referee_notes: str | None = Field(default=None, max_length=20000)


@router.get("/matrices")
async def api_get_full_matrices(request: Request) -> dict[str, Any]:
    """Return full 1978 Gamma World lookup grids and quick-reference tables."""
    data = _get_game_data(request)
    try:
        return get_full_reference_matrices(data)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/encounter-card")
async def api_generate_encounter_card(
    request: Request,
    payload: EncounterCardRequest,
) -> dict[str, Any]:
    """Generate a tabletop encounter card with individual HP checkboxes, distance, surprise & salvage."""
    data = _get_game_data(request)
    try:
        return generate_encounter_card(
            data,
            terrain=payload.terrain,
            party_size=payload.party_size,
            include_salvage=payload.include_salvage,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/group-hazard")
async def api_resolve_group_hazard(
    request: Request,
    payload: GroupHazardRequest,
) -> dict[str, Any]:
    """Resolve a 1978 Poison or Radiation Matrix exposure across 1-50 tabletop targets."""
    data = _get_game_data(request)
    rng = _make_rng(payload.seed)
    char_store: CharacterStore | None = getattr(request.app.state, "character_store", None)

    resolved_targets: list[dict[str, Any]] = []
    target_sheet_names: list[str | None] = []
    for idx, target in enumerate(payload.targets, start=1):
        cn = target.constitution
        raw_name = target.name.strip() if isinstance(target.name, str) else ""
        name = raw_name or None
        char_id = target.char_id.strip() if isinstance(target.char_id, str) and target.char_id.strip() else None
        sheet_name: str | None = None
        no_poison_resistance = False
        poison_immune = False
        radiation_immune = False

        if char_id and char_store is not None:
            try:
                safe_id = validate_char_id(char_id)
                sheet = char_store.get_character(safe_id)
                if sheet is not None:
                    if raw_name and raw_name.lower() != sheet.name.strip().lower():
                        raise HTTPException(
                            status_code=400,
                            detail=(
                                f"Target name '{raw_name}' does not match saved character "
                                f"'{sheet.name}' ({safe_id}). Unlink the saved character or "
                                "select the matching explorer."
                            ),
                        )
                    if cn is None:
                        cn = int(sheet.attributes.constitution)
                    name = sheet.name
                    sheet_name = sheet.name
                    char_id = safe_id
                    traits = get_character_hazard_traits(sheet)
                    no_poison_resistance = traits["has_no_poison_resistance"]
                    poison_immune = traits["has_poison_immunity"]
                    radiation_immune = traits["has_radiation_immunity"]
            except ValueError:
                pass

        if cn is None:
            raise HTTPException(
                status_code=400,
                detail=f"Target #{idx} requires 'constitution' or a valid saved 'char_id'.",
            )

        target_sheet_names.append(sheet_name)
        resolved_targets.append(
            {
                "char_id": char_id,
                "name": name or f"Target #{idx}",
                "constitution": cn,
                "anti_rad_serum": target.anti_rad_serum,
                "no_poison_resistance": no_poison_resistance,
                "poison_immune": poison_immune,
                "radiation_immune": radiation_immune,
            }
        )

    try:
        if len(resolved_targets) <= 10:
            result = resolve_group_hazard(
                data,
                hazard_type=payload.hazard_type,
                intensity=payload.intensity,
                targets=resolved_targets,
                paralytic=payload.paralytic,
                rng=rng,
            )
        else:
            # resolve_group_hazard enforces a 10-target cap per call; batch deterministically.
            combined_results: list[dict[str, Any]] = []
            for start in range(0, len(resolved_targets), 10):
                chunk = resolved_targets[start : start + 10]
                chunk_res = resolve_group_hazard(
                    data,
                    hazard_type=payload.hazard_type,
                    intensity=payload.intensity,
                    targets=chunk,
                    paralytic=payload.paralytic,
                    rng=rng,
                )
                for chunk_entry in chunk_res["results"]:
                    chunk_entry["index"] = len(combined_results) + 1
                    combined_results.append(chunk_entry)
            result = {
                "hazard_type": payload.hazard_type,
                "intensity": payload.intensity,
                "paralytic": bool(payload.paralytic),
                "target_count": len(combined_results),
                "results": combined_results,
                "summary": summarize_group_hazard_results(
                    payload.hazard_type,
                    payload.intensity,
                    combined_results,
                ),
            }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    for idx, entry in enumerate(result["results"]):
        resolved_name = target_sheet_names[idx] if idx < len(target_sheet_names) else None
        if resolved_name is not None:
            entry["name"] = resolved_name
            entry["sheet_name"] = resolved_name

    sheets_updated: list[dict[str, Any]] = []
    sheets_skipped: list[dict[str, Any]] = []

    if payload.apply_to_sheets:
        store = _get_character_store(request)
        for entry in result["results"]:
            raw_cid = entry.get("char_id")
            if not raw_cid:
                entry["applied_to_sheet"] = False
                continue
            try:
                safe_id = validate_char_id(str(raw_cid))
            except ValueError:
                entry["applied_to_sheet"] = False
                sheets_skipped.append({"char_id": str(raw_cid), "reason": "Invalid character ID"})
                continue

            sheet = store.get_character(safe_id)
            if sheet is None:
                entry["applied_to_sheet"] = False
                sheets_skipped.append({"char_id": safe_id, "reason": "Character not found"})
                continue

            entry["name"] = sheet.name
            entry["sheet_name"] = sheet.name

            try:
                if payload.hazard_type == "radiation":
                    if entry.get("anti_rad_serum"):
                        has_serum = any(
                            item.quantity > 0
                            and item.name.strip().lower() == "anti-radiation serum"
                            for item in sheet.inventory
                        )
                        if has_serum:
                            surv_res, updated = apply_radiation_exposure(
                                data,
                                sheet,
                                payload.intensity,
                                source=payload.source,
                                immediate_manifest=payload.immediate_manifest,
                                use_anti_radiation_serum=True,
                                rng=rng,
                            )
                            saved = store.save_character(updated)
                            entry["name"] = saved.name
                            entry["sheet_name"] = saved.name
                            entry["applied_to_sheet"] = True
                            entry["outcome"] = "immune"
                            entry["result_code"] = "SERUM"
                            entry["damage_total"] = 0
                            entry["fatal"] = False
                            entry["is_death"] = False
                            entry["mutation_triggered"] = False
                            entry["rolled_mutation"] = None
                            entry["new_hp"] = saved.current_hp
                            entry["max_hp"] = saved.max_hp
                            entry["survival_summary"] = surv_res["summary"]
                            entry["note"] = surv_res["summary"]
                            sheets_updated.append(
                                {
                                    "char_id": saved.id,
                                    "name": saved.name,
                                    "sheet_name": saved.name,
                                    "outcome": "immune",
                                    "new_hp": saved.current_hp,
                                    "max_hp": saved.max_hp,
                                    "summary": surv_res["summary"],
                                }
                            )
                        else:
                            override_note = (
                                "Neutralized by tabletop Anti-Radiation Serum "
                                "(not in digital inventory; HP unchanged)."
                            )
                            entry["name"] = sheet.name
                            entry["sheet_name"] = sheet.name
                            entry["applied_to_sheet"] = True
                            entry["outcome"] = "immune"
                            entry["result_code"] = "SERUM"
                            entry["damage_total"] = 0
                            entry["fatal"] = False
                            entry["is_death"] = False
                            entry["mutation_triggered"] = False
                            entry["rolled_mutation"] = None
                            entry["new_hp"] = sheet.current_hp
                            entry["max_hp"] = sheet.max_hp
                            entry["survival_summary"] = override_note
                            entry["note"] = override_note
                            sheets_updated.append(
                                {
                                    "char_id": sheet.id,
                                    "name": sheet.name,
                                    "sheet_name": sheet.name,
                                    "outcome": "immune",
                                    "new_hp": sheet.current_hp,
                                    "max_hp": sheet.max_hp,
                                    "summary": override_note,
                                }
                            )
                    else:
                        surv_res, updated = apply_radiation_exposure(
                            data,
                            sheet,
                            payload.intensity,
                            source=payload.source,
                            immediate_manifest=payload.immediate_manifest,
                            prebuilt_matrix_result=entry.get("matrix_result"),
                            rng=rng,
                        )
                        saved = store.save_character(updated)
                        surv_outcome = str(surv_res["outcome"])
                        is_fatal = bool(surv_res.get("is_death", False))
                        mut_triggered = surv_outcome in ("mutation", "mutational_defect")
                        entry["name"] = saved.name
                        entry["sheet_name"] = saved.name
                        entry["applied_to_sheet"] = True
                        entry["outcome"] = surv_outcome
                        entry["damage_total"] = int(surv_res.get("damage_taken") or 0)
                        entry["fatal"] = is_fatal
                        entry["is_death"] = is_fatal
                        entry["mutation_triggered"] = mut_triggered
                        entry["rolled_mutation"] = surv_res.get("rolled_mutation")
                        if surv_outcome == "immune":
                            entry["result_code"] = "IMMUNE"
                            entry["label"] = "Immune to Radiation"
                        elif surv_outcome == "mutational_defect":
                            entry["label"] = "Mutational Defect"
                        entry["new_hp"] = saved.current_hp
                        entry["max_hp"] = saved.max_hp
                        entry["survival_summary"] = surv_res["summary"]
                        entry["note"] = surv_res["summary"]
                        sheets_updated.append(
                            {
                                "char_id": saved.id,
                                "name": saved.name,
                                "sheet_name": saved.name,
                                "outcome": surv_outcome,
                                "new_hp": saved.current_hp,
                                "max_hp": saved.max_hp,
                                "summary": surv_res["summary"],
                            }
                        )
                else:
                    surv_res, updated = apply_poison_exposure(
                        data,
                        sheet,
                        payload.intensity,
                        source=payload.source,
                        paralytic=payload.paralytic,
                        prebuilt_matrix_result=entry.get("matrix_result"),
                        rng=rng,
                    )
                    saved = store.save_character(updated)
                    surv_outcome = str(surv_res["outcome"])
                    escalated = bool(surv_res.get("escalated_no_poison_resistance", False))
                    entry["name"] = saved.name
                    entry["sheet_name"] = saved.name
                    entry["applied_to_sheet"] = True
                    entry["escalated_no_poison_resistance"] = escalated
                    entry["antidote_window_rounds"] = int(
                        surv_res.get("antidote_window_rounds") or 0
                    )
                    entry["hazard_added"] = surv_res.get("hazard_added")
                    if surv_outcome == "paralytic":
                        display_outcome = "paralyzed"
                        entry["outcome"] = "paralyzed"
                        entry["fatal"] = False
                        entry["is_death"] = False
                        entry["damage_total"] = 0
                        entry["damage_dice"] = None
                        entry["damage_rolls"] = []
                        esc_suffix = " (escalated by No Resistance to Poison)" if escalated else ""
                        entry["label"] = (
                            f"Paralyzed (3 melee rounds — paralytic poison){esc_suffix}"
                        )
                    elif surv_outcome == "death_window":
                        display_outcome = "death"
                        entry["outcome"] = "death"
                        entry["result_code"] = "D"
                        entry["fatal"] = True
                        entry["is_death"] = True
                        entry["damage_total"] = 0
                        entry["damage_dice"] = None
                        entry["damage_rolls"] = []
                        if escalated:
                            entry["label"] = (
                                "Lethal — 2-round Antidote Window (escalated by No Resistance to Poison)"
                            )
                    elif surv_outcome == "immune":
                        display_outcome = "immune"
                        entry["outcome"] = "immune"
                        entry["result_code"] = "IMMUNE"
                        entry["label"] = "Immune to Poison"
                        entry["fatal"] = False
                        entry["is_death"] = False
                        entry["damage_total"] = 0
                        entry["damage_dice"] = None
                        entry["damage_rolls"] = []
                    elif surv_outcome == "damage":
                        display_outcome = "damage"
                        entry["outcome"] = "damage"
                        entry["fatal"] = False
                        entry["is_death"] = False
                        entry["damage_total"] = int(surv_res.get("damage_taken") or 0)
                    else:
                        display_outcome = "no_effect"
                        entry["outcome"] = "no_effect"
                        entry["fatal"] = False
                        entry["is_death"] = False
                        entry["damage_total"] = 0
                        entry["damage_dice"] = None
                        entry["damage_rolls"] = []

                    entry["new_hp"] = saved.current_hp
                    entry["max_hp"] = saved.max_hp
                    entry["survival_summary"] = surv_res["summary"]
                    entry["note"] = surv_res["summary"]
                    sheets_updated.append(
                        {
                            "char_id": saved.id,
                            "name": saved.name,
                            "sheet_name": saved.name,
                            "outcome": display_outcome,
                            "new_hp": saved.current_hp,
                            "max_hp": saved.max_hp,
                            "summary": surv_res["summary"],
                        }
                    )
            except ValueError as exc:
                entry["applied_to_sheet"] = False
                sheets_skipped.append({"char_id": safe_id, "reason": str(exc)})

        result["summary"] = summarize_group_hazard_results(
            payload.hazard_type,
            payload.intensity,
            result["results"],
        )

    return {
        **result,
        "applied_to_sheets": bool(payload.apply_to_sheets),
        "sheets_updated": sheets_updated,
        "sheets_skipped": sheets_skipped,
    }


@router.post("/quick-mutation")
async def api_roll_quick_mutations(
    request: Request,
    payload: QuickMutationRequest,
) -> dict[str, Any]:
    """Roll 1-5 distinct 1978 Physical, Mental, Plant, or Defect mutations."""
    data = _get_game_data(request)
    try:
        rolled = roll_quick_mutations(
            data,
            category=payload.category,
            count=payload.count,
            rng=_make_rng(payload.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "category": payload.category.strip().lower(),
        "count": len(rolled),
        "mutations": rolled,
    }


@router.post("/batch-xp")
async def api_award_batch_xp(
    request: Request,
    payload: BatchXpRequest,
) -> dict[str, Any]:
    """Award session XP to multiple saved party characters and report newly unlocked milestones."""
    store = _get_character_store(request)
    seen: set[str] = set()
    ordered_ids: list[str] = []
    for raw_id in payload.char_ids:
        cleaned = raw_id.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            ordered_ids.append(cleaned)

    awarded: list[dict[str, Any]] = []
    missing_ids: list[str] = []

    for cid in ordered_ids:
        try:
            safe_id = validate_char_id(cid)
        except ValueError:
            missing_ids.append(cid)
            continue

        sheet = store.get_character(safe_id)
        if sheet is None:
            missing_ids.append(safe_id)
            continue

        before_status = get_experience_status(sheet)
        before_earned = set(before_status["earned_milestones"])
        try:
            award_res, updated = award_experience(sheet, payload.amount, reason=payload.reason)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        saved = store.save_character(updated)
        after_status = award_res["experience_status"]
        after_earned = set(after_status["earned_milestones"])
        newly_unlocked = sorted(after_earned - before_earned)

        awarded.append(
            {
                "char_id": saved.id,
                "name": saved.name,
                "previous_xp": sheet.xp,
                "xp_awarded": payload.amount,
                "new_xp": saved.xp,
                "newly_unlocked_milestones": newly_unlocked,
                "experience_status": after_status,
            }
        )

    if not awarded:
        raise HTTPException(status_code=404, detail="No matching saved characters found")

    return {
        "xp_awarded": payload.amount,
        "reason": payload.reason.strip(),
        "awarded_count": len(awarded),
        "results": awarded,
        "missing_char_ids": missing_ids,
    }


@router.post("/prep/location")
async def api_prep_location(
    request: Request,
    payload: PrepLocationRequest | None = None,
) -> dict[str, Any]:
    """Generate a 1978 Gamma World settlement, Mech-Land, fortification, or spaceport."""
    data = _get_game_data(request)
    req = payload if payload is not None else PrepLocationRequest()
    try:
        return generate_wasteland_location(
            data,
            kind=req.kind,
            terrain=req.terrain,
            rng=_make_rng(req.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/prep/hoard")
async def api_prep_hoard(
    request: Request,
    payload: PrepHoardRequest | None = None,
) -> dict[str, Any]:
    """Generate a 1978 treasure hoard with spoiler-free offline artifact read-alouds."""
    data = _get_game_data(request)
    req = payload if payload is not None else PrepHoardRequest()
    try:
        return generate_treasure_hoard(
            data,
            tier=req.tier,
            rng=_make_rng(req.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/prep/npc")
async def api_prep_npc(
    request: Request,
    payload: PrepNpcRequest | None = None,
) -> dict[str, Any]:
    """Generate a ready-to-run 1978 tabletop NPC with stats, mutations, alliance, and hook."""
    data = _get_game_data(request)
    req = payload if payload is not None else PrepNpcRequest()
    try:
        return generate_tabletop_npc(
            data,
            archetype=req.archetype,
            alliance_slug=req.alliance_slug,
            rng=_make_rng(req.seed),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/packets", response_model=list[SessionPrepSummary])
async def api_list_packets(request: Request) -> list[SessionPrepSummary]:
    """List all saved tabletop Referee session prep packets."""
    store = _get_campaign_store(request)
    return store.list_packets()


@router.get("/packets/{slug}", response_model=SessionPrepPacket)
async def api_get_packet(request: Request, slug: str) -> SessionPrepPacket:
    """Fetch a single saved session prep packet by slug."""
    try:
        safe_slug = validate_packet_slug(slug)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Session packet not found") from exc

    store = _get_campaign_store(request)
    packet = store.get_packet(safe_slug)
    if packet is None:
        raise HTTPException(status_code=404, detail=f"Session packet '{safe_slug}' not found")
    return packet


@router.post("/packets", response_model=SessionPrepPacket, status_code=201)
async def api_create_packet(
    request: Request,
    payload: SessionPrepPacketCreateRequest,
) -> SessionPrepPacket:
    """Create and persist a new tabletop Referee session prep packet."""
    store = _get_campaign_store(request)
    try:
        packet = SessionPrepPacket(
            slug=(payload.slug or "").strip(),
            title=payload.title,
            campaign_name=payload.campaign_name,
            session_number=payload.session_number,
            sector_notes=payload.sector_notes,
            locations=payload.locations,
            encounters=payload.encounters,
            npcs=payload.npcs,
            hoards=payload.hoards,
            handouts=payload.handouts,
            referee_notes=payload.referee_notes,
        )
        return store.save_packet(packet)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/packets/{slug}", response_model=SessionPrepPacket)
async def api_update_packet(
    request: Request,
    slug: str,
    payload: SessionPrepPacketUpdateRequest,
) -> SessionPrepPacket:
    """Update an existing saved session prep packet."""
    try:
        safe_slug = validate_packet_slug(slug)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Session packet not found") from exc

    store = _get_campaign_store(request)
    existing = store.get_packet(safe_slug)
    if existing is None:
        raise HTTPException(status_code=404, detail=f"Session packet '{safe_slug}' not found")

    updates: dict[str, Any] = {}
    for field in payload.model_fields_set:
        if field == "expected_revision":
            continue
        value = getattr(payload, field)
        if value is not None:
            updates[field] = value

    try:
        merged = existing.model_copy(update=updates)
        return store.save_packet(merged, expected_revision=payload.expected_revision)
    except PacketConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/packets/{slug}")
async def api_delete_packet(request: Request, slug: str) -> dict[str, Any]:
    """Delete a saved session prep packet by slug."""
    try:
        safe_slug = validate_packet_slug(slug)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Session packet not found") from exc

    store = _get_campaign_store(request)
    deleted = store.delete_packet(safe_slug)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Session packet '{safe_slug}' not found")
    return {"deleted": True, "slug": safe_slug}


@router.get("/packets/{slug}/export")
async def api_export_packet(request: Request, slug: str) -> dict[str, Any]:
    """Export a saved session prep packet as printable Referee + Player Handouts Markdown."""
    try:
        safe_slug = validate_packet_slug(slug)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Session packet not found") from exc

    store = _get_campaign_store(request)
    packet = store.get_packet(safe_slug)
    if packet is None:
        raise HTTPException(status_code=404, detail=f"Session packet '{safe_slug}' not found")

    markdown = export_prep_packet_markdown(packet.model_dump(mode="json"))
    return {
        "slug": packet.slug,
        "title": packet.title,
        "markdown": markdown,
    }
